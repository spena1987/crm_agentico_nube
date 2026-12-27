import logging
import os
import math
import uuid
import time
import hashlib
import json
import secrets
from datetime import datetime, date, timezone, timedelta, timedelta
from typing import Dict, Any, List, Optional, Union
from app.db import supabase
from app.auth import verificar_permiso_usuario
from app.services.logger_service import log_event
from app.services.geclisa_client import GeclisaClient

logger = logging.getLogger(__name__)

class ConflictError(Exception):
    """Conflicto de concurrencia optimista (HTTP 409)."""
    pass

HCE_CONFIG_CLAVES = {
    "motivos", "diagnosticos_presuntivos", "conductas", "antOc", "antGr",
    "medic", "complic", "explico", "valores", "cirugias", "uso_lentes", "catarata",
    "alineacion", "estereopsis", "packs_estudios"
}

CUADRO_KEYS_VALIDOS = {
    "motivo_observaciones", "datos_cirugia_postop", "complicaciones_postop",
    "satisfaccion_postop", "agudeza_visual", "refraccion", "lentes_anteriores",
    "arm_cicloplejia", "queratometria", "presion_intraocular", "lentes_contacto",
    "examen_sensoriomotor", "superficie_ocular", "biomicroscopia", "fondo_ojo", "conducta"
}

HCE_AJUSTES_GLOBALES_CLAVES = {
    "hce_cuadros_base",
    "hce_motivo_categorias",
    "hce_cascada_clinica",
}

DEFAULT_ORDEN_MAESTRO_CUADROS = [
    "motivo_observaciones",
    "datos_cirugia_postop",
    "agudeza_visual",
    "refraccion",
    "lentes_anteriores",
    "arm_cicloplejia",
    "queratometria",
    "presion_intraocular",
    "superficie_ocular",
    "biomicroscopia",
    "fondo_ojo",
    "lentes_contacto",
    "examen_sensoriomotor",
    "complicaciones_postop",
    "satisfaccion_postop",
    "conducta",
]

DEFAULT_CUADROS_BASICOS = [
    "agudeza_visual",
    "refraccion",
    "arm_cicloplejia",
    "queratometria",
    "presion_intraocular",
    "biomicroscopia",
    "fondo_ojo",
    "conducta",
]

DEFAULT_HCE_AJUSTES_GLOBALES: Dict[str, Dict[str, Any]] = {
    "hce_cuadros_base": {
        "orden_maestro": list(DEFAULT_ORDEN_MAESTRO_CUADROS),
        "cuadros_basicos": list(DEFAULT_CUADROS_BASICOS),
    },
    "hce_motivo_categorias": {
        "categorias": {},
    },
    "hce_cascada_clinica": {
        "motivo_a_dx": {},
        "dx_a_conducta": {},
    },
}

HERENCIA_MODOS_VALIDOS = {"inherit", "extend", "custom"}

def _safe_float(val: Any) -> Optional[float]:
    if val is None:
        return None
    s = str(val).strip().replace(",", ".")
    try:
        f = float(s)
        return f if not math.isnan(f) else None
    except ValueError:
        return None

def calc_equivalente_esferico(esf: Any, cil: Any) -> Optional[float]:
    f_esf = _safe_float(esf)
    f_cil = _safe_float(cil)
    if f_esf is None and f_cil is None:
        return None
    esf_val = f_esf or 0.0
    cil_val = f_cil or 0.0
    return round(esf_val + (cil_val / 2.0), 2)

def calc_cilindro_corneal(k1: Any, k2: Any) -> Optional[float]:
    f_k1 = _safe_float(k1)
    f_k2 = _safe_float(k2)
    if f_k1 is None or f_k2 is None:
        return None
    return round(-abs(f_k1 - f_k2), 2)

def calc_dias_postop(fecha_cx_str: Optional[str], fecha_visita_str: Optional[str]) -> str:
    if not fecha_cx_str or not fecha_visita_str:
        return ""
    try:
        f_cx = datetime.strptime(fecha_cx_str[:10], "%Y-%m-%d").date()
        f_v = datetime.strptime(fecha_visita_str[:10], "%Y-%m-%d").date()
        diff = (f_v - f_cx).days
        if diff == 0:
            return "el mismo día"
        elif diff == 1:
            return "1 día"
        elif diff < 0:
            return "cirugía posterior (revisar)"
        elif diff < 30:
            return f"{diff} días"
        elif diff < 365:
            meses = round(diff / 30.44, 1)
            return f"{diff} días ({meses} meses)"
        else:
            anios = round(diff / 365.25, 1)
            return f"{diff} días ({anios} años)"
    except Exception:
        return ""

def _compute_consulta_sha256_v2(
    consulta_id: str,
    paciente_id: str,
    c_data: Dict[str, Any],
    profesional_nombre: str,
    profesional_matricula: str,
    signed_at_iso: str
) -> str:
    canonical_record = {
        "consulta_id": str(consulta_id),
        "paciente_id": str(paciente_id),
        "fecha": str(c_data.get("fecha")),
        "profesional_nombre": profesional_nombre,
        "profesional_matricula": profesional_matricula,
        "motivo_consulta": c_data.get("motivo_consulta") or "",
        "motivos_consulta": c_data.get("motivos_consulta") or [],
        "cuadros_activos": c_data.get("cuadros_activos") or [],
        "observaciones_consulta": c_data.get("observaciones_consulta") or "",
        "agudeza_visual": c_data.get("agudeza_visual") or {},
        "refraccion": c_data.get("refraccion") or {},
        "lentes_anteriores": c_data.get("lentes_anteriores") or {},
        "arm_cicloplejia": c_data.get("arm_cicloplejia") or {},
        "queratometria": c_data.get("queratometria") or {},
        "presion_intraocular": c_data.get("presion_intraocular") or {},
        "lentes_contacto": c_data.get("lentes_contacto") or {},
        "examen_sensoriomotor": c_data.get("examen_sensoriomotor") or {},
        "superficie_ocular": c_data.get("superficie_ocular") or {},
        "biomicroscopia": c_data.get("biomicroscopia") or {},
        "fondo_ojo": c_data.get("fondo_ojo") or {},
        "conducta": c_data.get("conducta") or {},
        "datos_postop": c_data.get("datos_postop") or {},
        "signed_at": signed_at_iso
    }
    canonical_json = json.dumps(canonical_record, sort_keys=True, default=str)
    return hashlib.sha256(canonical_json.encode("utf-8")).hexdigest()

def _parse_iso_dt(val: Any) -> Optional[datetime]:
    if not val:
        return None
    if isinstance(val, datetime):
        return val if val.tzinfo else val.replace(tzinfo=timezone.utc)
    s = str(val).strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(s)
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except Exception:
        return None

def formatear_evolucion_texto_geclisa(consulta: Dict[str, Any], paciente: Dict[str, Any]) -> str:
    """
    Compila la evolución clínica en texto plano abreviado para Geclisa,
    iniciando desde Motivo de consulta, omitiendo cabecera/EE y usando abreviaturas estándar.
    """
    tipo = consulta.get("tipo", "consulta")
    pop_raw = consulta.get("datos_postop") or {}
    cuadros_act = consulta.get("cuadros_activos") or []
    tiene_postop = (
        tipo == "postop"
        or any(bool(v) for v in pop_raw.values())
        or ("datos_cirugia_postop" in cuadros_act)
    )
    fecha = consulta.get("fecha") or str(date.today())

    lineas = []

    motivo = (consulta.get("motivo_consulta") or "").strip()
    if not motivo and isinstance(consulta.get("motivos_consulta"), list):
        motivo = ", ".join(str(m) for m in consulta["motivos_consulta"] if m)
    if motivo:
        lineas.append(f"Motivo de consulta: {motivo}")

    obs = (consulta.get("observaciones_consulta") or "").strip()
    if obs:
        lineas.append(f"Obs: {obs}")

    # 1. AV (Agudeza Visual)
    av = consulta.get("agudeza_visual") or {}
    av_od = av.get("od") or {}
    av_oi = av.get("oi") or {}
    av_ao = av.get("ao") or {}
    av_items = []
    if any(av_od.get(k) for k in ("sc", "cc", "est", "csc")):
        parts = []
        if av_od.get("sc"): parts.append(f"SC {av_od['sc']}")
        if av_od.get("cc"): parts.append(f"CC {av_od['cc']}")
        if av_od.get("est"): parts.append(f"Est {av_od['est']}")
        if av_od.get("csc"): parts.append(f"CSC {av_od['csc']}")
        tags = [t for t, flag in (("amb", av_od.get("amb")), ("dif", av_od.get("dif"))) if flag]
        tag_str = f" [{','.join(tags)}]" if tags else ""
        av_items.append(f"OD{tag_str}: {' | '.join(parts)}")
    if any(av_oi.get(k) for k in ("sc", "cc", "est", "csc")):
        parts = []
        if av_oi.get("sc"): parts.append(f"SC {av_oi['sc']}")
        if av_oi.get("cc"): parts.append(f"CC {av_oi['cc']}")
        if av_oi.get("est"): parts.append(f"Est {av_oi['est']}")
        if av_oi.get("csc"): parts.append(f"CSC {av_oi['csc']}")
        tags = [t for t, flag in (("amb", av_oi.get("amb")), ("dif", av_oi.get("dif"))) if flag]
        tag_str = f" [{','.join(tags)}]" if tags else ""
        av_items.append(f"OI{tag_str}: {' | '.join(parts)}")
    if any(av_ao.get(k) for k in ("sc", "cc", "est", "csc")):
        parts = []
        if av_ao.get("sc"): parts.append(f"SC {av_ao['sc']}")
        if av_ao.get("cc"): parts.append(f"CC {av_ao['cc']}")
        if av_ao.get("csc"): parts.append(f"CSC {av_ao['csc']}")
        av_items.append(f"AO: {' | '.join(parts)}")
    cerca_ao = av.get("cerca_ao") or {}
    cerca_od = av.get("cerca_od") or {}
    cerca_oi = av.get("cerca_oi") or {}
    if any(cerca_od.values()) or any(cerca_oi.values()):
        av_items.append(f"Cerca OD: SC {cerca_od.get('sc','-')} / CC lejos {cerca_od.get('cl','-')} / CC cerca {cerca_od.get('cc','-')}")
        av_items.append(f"Cerca OI: SC {cerca_oi.get('sc','-')} / CC lejos {cerca_oi.get('cl','-')} / CC cerca {cerca_oi.get('cc','-')}")
    elif any(cerca_ao.values()):
        av_items.append(f"Cerca AO: SC {cerca_ao.get('sc','-')} / CC lejos {cerca_ao.get('cl','-')} / CC cerca {cerca_ao.get('cc','-')}")

    if av_items:
        lineas.append("\n[AV]")
        lineas.extend([f"  • {item}" for item in av_items])

    # 2. Refracción Subjetiva (sin EE)
    rx = consulta.get("refraccion") or {}
    rx_od = rx.get("od") or {}
    rx_oi = rx.get("oi") or {}
    rx_items = []
    if any(rx_od.get(k) for k in ("esf", "cil", "eje", "add")):
        add_str = f" | Add: {rx_od.get('add')}" if rx_od.get('add') else ""
        rx_items.append(f"OD: {rx_od.get('esf','')} {rx_od.get('cil','')} x {rx_od.get('eje','')}°{add_str}".strip())
    if any(rx_oi.get(k) for k in ("esf", "cil", "eje", "add")):
        add_str = f" | Add: {rx_oi.get('add')}" if rx_oi.get('add') else ""
        rx_items.append(f"OI: {rx_oi.get('esf','')} {rx_oi.get('cil','')} x {rx_oi.get('eje','')}°{add_str}".strip())
    if rx_items:
        lineas.append("\n[RX SUBJETIVA]")
        lineas.extend([f"  • {item}" for item in rx_items])

    # 3. Queratometría
    k = consulta.get("queratometria") or {}
    k_od = k.get("od") or {}
    k_oi = k.get("oi") or {}
    k_items = []
    if any(k_od.values()):
        cil_c = f" | Cil: {k_od.get('cil')}" if k_od.get('cil') else ""
        k_items.append(f"OD: K1 {k_od.get('k1','-')} / K2 {k_od.get('k2','-')} x {k_od.get('eje','-')}°{cil_c}")
    if any(k_oi.values()):
        cil_c = f" | Cil: {k_oi.get('cil')}" if k_oi.get('cil') else ""
        k_items.append(f"OI: K1 {k_oi.get('k1','-')} / K2 {k_oi.get('k2','-')} x {k_oi.get('eje','-')}°{cil_c}")
    if k_items:
        lineas.append("\n[K]")
        lineas.extend([f"  • {item}" for item in k_items])

    # 4. PIO
    pio = consulta.get("presion_intraocular") or {}
    pio_od = pio.get("od") or {}
    pio_oi = pio.get("oi") or {}
    pio_items = []
    if any(pio_od.values()) or any(pio_oi.values()):
        tto = f" (Tto: {pio.get('tto')})" if pio.get("tto") else ""
        pio_items.append(f"OD: Apl {pio_od.get('apl','-')} / Aire {pio_od.get('aire','-')} mmHg")
        pio_items.append(f"OI: Apl {pio_oi.get('apl','-')} / Aire {pio_oi.get('aire','-')} mmHg{tto}")
    if pio_items:
        lineas.append("\n[PIO]")
        lineas.extend([f"  • {item}" for item in pio_items])

    # 5. BMC
    bio = consulta.get("biomicroscopia") or {}
    bio_items = []
    if bio.get("modo") == "ao" and bio.get("od"):
        bio_items.append(f"AO: {bio.get('od')}")
    else:
        if bio.get("od"):
            cat = f" (Cat: {bio.get('cat_od')})" if bio.get('cat_od') else ""
            bio_items.append(f"OD: {bio.get('od')}{cat}")
        if bio.get("oi"):
            cat = f" (Cat: {bio.get('cat_oi')})" if bio.get('cat_oi') else ""
            bio_items.append(f"OI: {bio.get('oi')}{cat}")
    if bio.get("dilata"):
        bio_items.append(f"Dilatación: {bio.get('dilata')}")
    if bio_items:
        lineas.append("\n[BMC]")
        lineas.extend([f"  • {item}" for item in bio_items])

    # 6. FO
    fo = consulta.get("fondo_ojo") or {}
    fo_items = []
    if fo.get("modo") == "ao" and fo.get("od"):
        fo_items.append(f"AO: {fo.get('od')}")
    else:
        if fo.get("od"):
            fo_items.append(f"OD: {fo.get('od')}")
        if fo.get("oi"):
            fo_items.append(f"OI: {fo.get('oi')}")
    if fo_items:
        lineas.append("\n[FO]")
        lineas.extend([f"  • {item}" for item in fo_items])

    # 7. Datos Postoperatorios (si aplica)
    if tiene_postop:
        pop = consulta.get("datos_postop") or {}
        pop_items = []
        if pop.get("cx_realizada"):
            pop_items.append(f"Cirugía: {pop.get('cx_realizada')} ({pop.get('ojo','AO')})")
        if pop.get("fecha_cx"):
            dias = pop.get("dias_postop") or calc_dias_postop(pop.get("fecha_cx"), fecha)
            pop_items.append(f"Fecha Cx: {pop.get('fecha_cx')} (Tiempo posquirúrgico: {dias})")
        if pop.get("cirujano"):
            pop_items.append(f"Cirujano: {pop.get('cirujano')}")
        if pop.get("evolucion"):
            pop_items.append(f"Evolución: {pop.get('evolucion')}")
        if pop.get("satisfaccion"):
            pop_items.append(f"Satisfacción: {pop.get('satisfaccion')}")
        compl = pop.get("complicaciones") or []
        if compl:
            det = f" - {pop.get('complic_detalle')}" if pop.get("complic_detalle") else ""
            pop_items.append(f"Complicaciones: {', '.join(compl)}{det}")
        if pop_items:
            lineas.append("\n[CONTROL POSQUIRÚRGICO]")
            lineas.extend([f"  • {item}" for item in pop_items])

    # 8. Conducta y Diagnóstico
    conducta = consulta.get("conducta") or {}
    c_items = []
    if conducta.get("dx_presuntivo"):
        c_items.append(f"Diagnóstico: {conducta.get('dx_presuntivo')}")
    if conducta.get("plan_cx"):
        ojo_txt = f" ({conducta.get('plan_ojo')})" if conducta.get('plan_ojo') else ""
        c_items.append(f"Plan quirúrgico: {conducta.get('plan_cx')}{ojo_txt}")
    if conducta.get("plan_cx2"):
        c_items.append(f"Segundo procedimiento: {conducta.get('plan_cx2')}")
    if conducta.get("explico"):
        c_items.append(f"Explicado al paciente: {', '.join(conducta.get('explico'))}")
    if c_items:
        lineas.append("\n[DIAGNÓSTICO Y CONDUCTA]")
        lineas.extend([f"  • {item}" for item in c_items])

    # 9. Indicaciones y Próximo Control
    indicaciones = (consulta.get("indicaciones_texto") or "").strip()
    if indicaciones:
        lineas.append(f"\n[INDICACIONES]\n{indicaciones}")
    prox = (consulta.get("proximo_control") or "").strip()
    if prox:
        lineas.append(f"Próximo control: {prox}")

    # 10. Adendas / Enmiendas Foliadas (Ley 26.529 Art. 15)
    enmiendas = consulta.get("enmiendas") or []
    if enmiendas and isinstance(enmiendas, list):
        lineas.append("\n--- ADENDAS / ENMIENDAS FOLIADAS (Ley 26.529 Art. 15) ---")
        for idx, enm in enumerate(enmiendas, start=1):
            enm_fecha = str(enm.get("created_at") or "")[:19].replace("T", " ")
            enm_prof = enm.get("profesional_nombre") or "Profesional Médico"
            enm_mat = f" (Mat. {enm.get('profesional_matricula')})" if enm.get("profesional_matricula") else ""
            enm_motivo = (enm.get("motivo_enmienda") or "").strip()
            enm_texto = (enm.get("texto_adenda") or "").strip()
            lineas.append(f"  [{idx}] Fecha: {enm_fecha} | Profesional: {enm_prof}{enm_mat}")
            if enm_motivo:
                lineas.append(f"      Motivo: {enm_motivo}")
            if enm_texto:
                lineas.append(f"      Adenda: {enm_texto}")

    lineas.append("\n------------------------------------------------------------")
    lineas.append("[Registrado digitalmente vía CRM Oftalmológico]")
    return "\n".join(lineas)

class HistoriaOftalmoService:
    @staticmethod
    def get_or_create_historia(paciente_id: str) -> Dict[str, Any]:
        try:
            p_res = supabase.table("pacientes").select("*").eq("id", paciente_id).limit(1).execute()
            if not p_res.data or len(p_res.data) == 0:
                raise ValueError(f"Paciente con ID {paciente_id} no encontrado.")
            paciente = p_res.data[0]

            hc_res = supabase.table("historias_clinicas_oftalmo").select("*").eq("paciente_id", paciente_id).limit(1).execute()
            if not hc_res.data or len(hc_res.data) == 0:
                initial_hc = {
                    "paciente_id": paciente_id,
                    "antecedentes_oculares": [],
                    "antecedentes_generales": [],
                    "medicacion_habitual": [],
                    "medicacion_otra": "",
                    "alergias": "",
                    "observaciones_permanentes": "",
                    "extra_catalogos": {}
                }

                created_res = supabase.table("historias_clinicas_oftalmo").insert(initial_hc).execute()
                historia = created_res.data[0]
            else:
                historia = hc_res.data[0]

            consultas_res = supabase.table("consultas_oftalmo").select("*").eq("paciente_id", paciente_id).order("fecha", desc=True).order("created_at", desc=True).execute()
            consultas = consultas_res.data or []

            # Obtener enmiendas / adendas foliadas asociadas (Ley 26.529 Art. 15)
            try:
                enm_res = supabase.table("consultas_oftalmo_enmiendas").select("*").eq("paciente_id", paciente_id).order("created_at", desc=False).execute()
                enm_map = {}
                for e in (enm_res.data or []):
                    enm_map.setdefault(e.get("consulta_id"), []).append(e)
                for c in consultas:
                    c["enmiendas"] = enm_map.get(c.get("id"), [])
                    if c["enmiendas"] and c.get("estado_legal") != "AMENDED":
                        c["estado_legal"] = "AMENDED"
                    elif c.get("geclisa_hc_id") and c.get("estado_legal") in (None, "", "DRAFT"):
                        c["estado_legal"] = "SIGNED"
                    elif not c.get("estado_legal"):
                        c["estado_legal"] = "DRAFT"
            except Exception as enm_err:
                logger.debug(f"Aviso al cargar enmiendas para paciente {paciente_id}: {enm_err}")
                for c in consultas:
                    c["enmiendas"] = []
                    if c.get("geclisa_hc_id") and c.get("estado_legal") in (None, "", "DRAFT"):
                        c["estado_legal"] = "SIGNED"
                    elif not c.get("estado_legal"):
                        c["estado_legal"] = "DRAFT"

            # Auto-vincular estudios oftalmológicos enviados por técnicos cuando el paciente aún no existía en public.pacientes
            try:
                p_dni_clean = "".join(filter(str.isdigit, str(paciente.get("dni") or "")))
                p_ficha_id = paciente.get("geclisa_ficha_id")
                if p_ficha_id:
                    supabase.table("estudios_oftalmo").update({"paciente_id": paciente_id}).is_("paciente_id", "null").eq("geclisa_ficha_id", int(p_ficha_id)).execute()
                if p_dni_clean and len(p_dni_clean) >= 6:
                    supabase.table("estudios_oftalmo").update({"paciente_id": paciente_id}).is_("paciente_id", "null").eq("dni_paciente", p_dni_clean).execute()
            except Exception as link_est_err:
                logger.debug(f"No se pudieron auto-vincular estudios previos para paciente {paciente_id}: {link_est_err}")

            estudios_res = supabase.table("estudios_oftalmo").select("*").eq("paciente_id", paciente_id).order("fecha", desc=True).execute()
            estudios = estudios_res.data or []

            recetas_ant_res = supabase.table("recetas_anteojos_oftalmo").select("*").eq("paciente_id", paciente_id).order("fecha", desc=True).execute()
            recetas_anteojos = recetas_ant_res.data or []

            recetas_farm_res = supabase.table("recetas_farmacos_oftalmo").select("*").eq("paciente_id", paciente_id).order("fecha", desc=True).execute()
            recetas_farmacos = recetas_farm_res.data or []

            pedidos_res = (
                supabase.table("pedidos_estudios_oftalmo")
                .select("*")
                .eq("paciente_id", paciente_id)
                .order("fecha", desc=True)
                .order("created_at", desc=True)
                .execute()
            )
            pedidos_estudios = pedidos_res.data or []

            prescripciones_electronicas = []
            try:
                pe_res = (
                    supabase.table("prescripciones_electronicas")
                    .select("*, prestadores!prescripciones_electronicas_prestador_asignado_id_fkey(id, nombre_apellido, matricula, geclisa_pre_id)")
                    .eq("paciente_id", paciente_id)
                    .order("created_at", desc=True)
                    .limit(100)
                    .execute()
                )
                prescripciones_electronicas = pe_res.data or []
            except Exception as pe_err:
                logger.debug(f"Aviso consultando prescripciones_electronicas para {paciente_id}: {pe_err}")

            # Coexistencia: Obtener evoluciones vivas de Geclisa para el Timeline Híbrido
            evoluciones_geclisa = []
            ficha_id = paciente.get("geclisa_ficha_id")
            if ficha_id:
                try:
                    geclisa = GeclisaClient()
                    resumen_gec = geclisa.obtener_historia_clinica_resumen(int(ficha_id))
                    if resumen_gec and resumen_gec.get("encontrado"):
                        raw_evs = resumen_gec.get("evoluciones_recientes") or []
                        crm_hc_ids = {c.get("geclisa_hc_id") for c in consultas if c.get("geclisa_hc_id")}
                        for ev in raw_evs:
                            h_id = ev.get("hc_id")
                            ev["es_crm"] = h_id in crm_hc_ids
                            ev["origen"] = "crm" if h_id in crm_hc_ids else "geclisa_escritorio"
                            evoluciones_geclisa.append(ev)
                except Exception as ex_gec:
                    logger.warning(f"No se pudieron consultar evoluciones de Geclisa para ficha {ficha_id}: {ex_gec}")

            return {
                "success": True,
                "paciente": paciente,
                "historia": historia,
                "consultas": consultas,
                "evoluciones_geclisa": evoluciones_geclisa,
                "estudios": estudios,
                "recetas_anteojos": recetas_anteojos,
                "recetas_farmacos": recetas_farmacos,
                "pedidos_estudios": pedidos_estudios,
                "prescripciones_electronicas": prescripciones_electronicas,
            }
        except Exception as e:
            logger.error(f"Error en get_or_create_historia para paciente {paciente_id}: {e}")
            raise

    @staticmethod
    def save_antecedentes(
        paciente_id: str,
        data: Dict[str, Any],
        user_payload: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        try:
            historia_src = data.get("historia") if isinstance(data.get("historia"), dict) else data
            paciente_src = data.get("paciente") if isinstance(data.get("paciente"), dict) else data

            hc_keys = [
                "antecedentes_oculares",
                "antecedentes_generales",
                "medicacion_habitual",
                "medicacion_otra",
                "alergias",
                "ocupacion",
                "extra_catalogos"
            ]
            hc_update: Dict[str, Any] = {"updated_at": "now()"}
            for hk in hc_keys:
                if hk in historia_src and historia_src[hk] is not None:
                    hc_update[hk] = historia_src[hk]
            tiene_campos_hc = len(hc_update) > 1

            paciente_fields: Dict[str, Any] = {}
            for k in ["nombre", "dni", "nro_hc", "fecha_nacimiento", "sexo", "telefono", "email", "obra_social", "plan_cobertura", "nro_afiliado", "direccion"]:
                if k in paciente_src and paciente_src[k] is not None:
                    if k == "fecha_nacimiento" and isinstance(paciente_src[k], str) and not paciente_src[k].strip():
                        paciente_fields[k] = None
                    else:
                        paciente_fields[k] = paciente_src[k]
            if "nombre_completo" in paciente_src and paciente_src["nombre_completo"] and "nombre" not in paciente_fields:
                paciente_fields["nombre"] = paciente_src["nombre_completo"]

            # Lazy RBAC antes de cualquier escritura para no mutar updated_at en rechazos 403
            if paciente_fields:
                if not verificar_permiso_usuario(user_payload, "pacientes", "editar"):
                    uid = (user_payload or {}).get("sub") or (user_payload or {}).get("id") or "anon"
                    campos_intentados = list(paciente_fields.keys())
                    logger.warning(
                        f"Intento denegado de editar filiación (pacientes:editar) paciente={paciente_id} user={uid} campos={campos_intentados}"
                    )
                    log_event(
                        nivel="WARNING",
                        modulo="HISTORIA_CLINICA",
                        accion="FILIACION_DENEGADA_RBAC",
                        mensaje=f"Edición de filiación denegada por RBAC para paciente {paciente_id}",
                        detalles={
                            "paciente_id": paciente_id,
                            "user_id": uid,
                            "campos": campos_intentados,
                        },
                    )
                    if not tiene_campos_hc:
                        raise PermissionError(
                            "No posee permiso 'pacientes:editar' para modificar datos filiatorios o cobertura."
                        )
                    paciente_fields = {}

            res = None
            if tiene_campos_hc:
                res = supabase.table("historias_clinicas_oftalmo").update(hc_update).eq("paciente_id", paciente_id).execute()

            paciente_actualizado = False
            if paciente_fields:
                try:
                    supabase.table("pacientes").update(paciente_fields).eq("id", paciente_id).execute()
                    paciente_actualizado = True
                except Exception as pac_err:
                    logger.warning(f"Aviso actualizando paciente {paciente_id} (reintentando sin nro_afiliado): {pac_err}")
                    fallback_fields = {k: v for k, v in paciente_fields.items() if k != "nro_afiliado"}
                    if fallback_fields:
                        try:
                            supabase.table("pacientes").update(fallback_fields).eq("id", paciente_id).execute()
                            paciente_actualizado = True
                        except Exception as pac_err2:
                            logger.warning(f"No se pudo actualizar paciente {paciente_id}: {pac_err2}")

            log_event(
                nivel="INFO",
                modulo="HISTORIA_CLINICA",
                accion="ACTUALIZAR_ANTECEDENTES",
                mensaje=f"Antecedentes actualizados para paciente {paciente_id}",
                detalles={"paciente_id": paciente_id, "paciente_actualizado": paciente_actualizado}
            )
            return {
                "success": True,
                "historia": res.data[0] if (res and res.data) else hc_update,
                "paciente_actualizado": paciente_actualizado,
            }
        except PermissionError:
            raise
        except Exception as e:
            logger.error(f"Error en save_antecedentes para paciente {paciente_id}: {e}")
            raise

    @staticmethod
    def get_edit_window_hours() -> int:
        try:
            res = supabase.table("hce_ajustes_globales").select("valor").eq("clave", "edit_window_hours").limit(1).execute()
            if res.data:
                val = res.data[0].get("valor") or {}
                hrs = int(val.get("hours", 24))
                return max(0, min(72, hrs))
        except Exception as err:
            logger.warning(f"No se pudo leer edit_window_hours, usando 24h: {err}")
        return 24

    @staticmethod
    def set_edit_window_hours(hours: int, user_id: Optional[str] = None) -> Dict[str, Any]:
        hrs = int(hours)
        if hrs < 0 or hrs > 72:
            raise ValueError("La ventana de edición debe estar entre 0 y 72 horas.")
        now_iso = datetime.now(timezone.utc).isoformat()
        payload = {
            "clave": "edit_window_hours",
            "valor": {"hours": hrs},
            "updated_at": now_iso,
            "updated_by": user_id
        }
        curr = supabase.table("hce_ajustes_globales").select("clave").eq("clave", "edit_window_hours").limit(1).execute()
        if curr.data:
            supabase.table("hce_ajustes_globales").update(payload).eq("clave", "edit_window_hours").execute()
        else:
            supabase.table("hce_ajustes_globales").insert(payload).execute()
        return {"hours": hrs, "updated_at": now_iso}

    @staticmethod
    def _resolve_profesional_perfil(user_id: Optional[str]) -> Dict[str, Any]:
        info: Dict[str, Any] = {
            "nombre": "",
            "matricula": "",
            "geclisa_pre_id": None,
            "medico_titular_id": None,
            "titular_geclisa_pre_id": None,
            "firma_url": "",
        }
        if not user_id:
            return info
        try:
            u_res = (
                supabase.table("usuarios_perfil")
                .select("id, nombre_completo, geclisa_matricula, geclisa_pre_id, medico_titular_id")
                .eq("id", user_id)
                .limit(1)
                .execute()
            )
            if not u_res.data:
                return info
            u = u_res.data[0]
            nombre = (u.get("nombre_completo") or "").strip()
            info["matricula"] = u.get("geclisa_matricula") or ""
            info["geclisa_pre_id"] = u.get("geclisa_pre_id")
            titular_id = u.get("medico_titular_id")
            info["medico_titular_id"] = titular_id
            if titular_id:
                t_res = (
                    supabase.table("usuarios_perfil")
                    .select("id, nombre_completo, geclisa_pre_id")
                    .eq("id", titular_id)
                    .limit(1)
                    .execute()
                )
                if t_res.data:
                    t = t_res.data[0]
                    t_nom = (t.get("nombre_completo") or "").strip()
                    info["titular_geclisa_pre_id"] = t.get("geclisa_pre_id")
                    if nombre and t_nom:
                        nombre = f"{nombre} ({t_nom})"
            info["nombre"] = nombre

            # Resolver prestador prioritariamente (evita imprimir username `smauro` en lugar de `MAURO, SUSANA`)
            try:
                p_res = (
                    supabase.table("prestadores")
                    .select("firma_url, matricula, nombre_apellido")
                    .eq("usuario_perfil_id", user_id)
                    .limit(1)
                    .execute()
                )
                if p_res.data:
                    pr = p_res.data[0]
                    info["firma_url"] = str(pr.get("firma_url") or "").strip()
                    if pr.get("matricula"):
                        info["matricula"] = pr.get("matricula") or info["matricula"]
                    if pr.get("nombre_apellido"):
                        pr_nom = str(pr.get("nombre_apellido") or "").strip()
                        if pr_nom:
                            info["nombre"] = pr_nom
            except Exception as p_err:
                logger.debug(f"No se pudo resolver prestador/firma_url para {user_id}: {p_err}")
        except Exception as err:
            logger.debug(f"No se pudo resolver perfil profesional {user_id}: {err}")
        return info

    @staticmethod
    def _is_user_admin(user_id: Optional[str]) -> bool:
        if not user_id:
            return False
        try:
            u_res = supabase.table("usuarios_perfil").select("rol_id, roles(nombre, permisos)").eq("id", user_id).limit(1).execute()
            if u_res.data:
                rol = u_res.data[0].get("roles") or {}
                rol_nombre = str(rol.get("nombre") or "").lower()
                if "admin" in rol_nombre or "super" in rol_nombre:
                    return True
                permisos = rol.get("permisos") or {}
                ajustes_perm = permisos.get("ajustes") or {}
                if isinstance(ajustes_perm, dict) and ajustes_perm.get("editar"):
                    return True
        except Exception:
            pass
        return False

    @staticmethod
    def _is_strict_admin(user_id: Optional[str]) -> bool:
        if not user_id:
            return False
        try:
            u_res = supabase.table("usuarios_perfil").select("rol_id, roles(codigo, nombre)").eq("id", user_id).limit(1).execute()
            if u_res.data:
                rol = u_res.data[0].get("roles") or {}
                codigo = str(rol.get("codigo") or "").strip().lower()
                nombre = str(rol.get("nombre") or "").strip().lower()
                if codigo in ("admin", "superadmin") or "admin" in nombre or "super" in nombre:
                    return True
        except Exception:
            pass
        return False

    @staticmethod
    def save_consulta(
        paciente_id: str,
        consulta_data: Dict[str, Any],
        user_payload: Optional[Dict[str, Any]] = None,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None
    ) -> Dict[str, Any]:
        try:
            historia_id = consulta_data.get("historia_id")
            if not historia_id:
                h_res = supabase.table("historias_clinicas_oftalmo").select("id").eq("paciente_id", paciente_id).limit(1).execute()
                if h_res.data:
                    historia_id = h_res.data[0]["id"]
                else:
                    h_created = HistoriaOftalmoService.get_or_create_historia(paciente_id)
                    historia_id = h_created["historia"]["id"]

            refraccion = dict(consulta_data.get("refraccion") or {})
            rx_od = dict(refraccion.get("od") or {})
            rx_oi = dict(refraccion.get("oi") or {})
            rx_od["ee"] = calc_equivalente_esferico(rx_od.get("esf"), rx_od.get("cil"))
            rx_oi["ee"] = calc_equivalente_esferico(rx_oi.get("esf"), rx_oi.get("cil"))
            refraccion["od"] = rx_od
            refraccion["oi"] = rx_oi

            querato = dict(consulta_data.get("queratometria") or {})
            k_od = dict(querato.get("od") or {})
            k_oi = dict(querato.get("oi") or {})
            cil_od = calc_cilindro_corneal(k_od.get("k1"), k_od.get("k2"))
            if cil_od is not None:
                k_od["cil"] = cil_od
            cil_oi = calc_cilindro_corneal(k_oi.get("k1"), k_oi.get("k2"))
            if cil_oi is not None:
                k_oi["cil"] = cil_oi
            querato["od"] = k_od
            querato["oi"] = k_oi

            datos_postop = dict(consulta_data.get("datos_postop") or {})
            fecha_visita = consulta_data.get("fecha") or str(date.today())
            if datos_postop.get("fecha_cx"):
                datos_postop["dias_postop"] = calc_dias_postop(datos_postop.get("fecha_cx"), fecha_visita)

            motivos_consulta_raw = consulta_data.get("motivos_consulta")
            motivos_consulta = None
            motivo_texto = (consulta_data.get("motivo_consulta") or "").strip()
            if isinstance(motivos_consulta_raw, list):
                motivos_consulta = [str(m).strip() for m in motivos_consulta_raw if str(m or "").strip()]
                if motivos_consulta:
                    motivo_texto = ", ".join(motivos_consulta)

            registro = {
                "historia_id": historia_id,
                "paciente_id": paciente_id,
                "tipo": consulta_data.get("tipo", "consulta"),
                "fecha": fecha_visita,
                "profesional_nombre": consulta_data.get("profesional_nombre", ""),
                "motivo_consulta": motivo_texto,
                "derivado_por": consulta_data.get("derivado_por", ""),
                "ocupacion": consulta_data.get("ocupacion", ""),
                "observaciones_consulta": consulta_data.get("observaciones_consulta", ""),
                "agudeza_visual": consulta_data.get("agudeza_visual") or {},
                "refraccion": refraccion,
                "lentes_anteriores": consulta_data.get("lentes_anteriores") or {},
                "estabilidad_refractiva": consulta_data.get("estabilidad_refractiva", ""),
                "arm_cicloplejia": consulta_data.get("arm_cicloplejia") or {},
                "queratometria": querato,
                "presion_intraocular": consulta_data.get("presion_intraocular") or {},
                "lentes_contacto": consulta_data.get("lentes_contacto") or {},
                "examen_sensoriomotor": consulta_data.get("examen_sensoriomotor") or {},
                "superficie_ocular": consulta_data.get("superficie_ocular") or {},
                "biomicroscopia": consulta_data.get("biomicroscopia") or {},
                "fondo_ojo": consulta_data.get("fondo_ojo") or {},
                "conducta": consulta_data.get("conducta") or {},
                "datos_postop": datos_postop,
                "indicaciones_texto": consulta_data.get("indicaciones_texto", ""),
                "proximo_control": consulta_data.get("proximo_control", ""),
                "videos_enviados": consulta_data.get("videos_enviados") or [],
                "updated_at": "now()"
            }
            if motivos_consulta is not None:
                registro["motivos_consulta"] = motivos_consulta
            if consulta_data.get("cuadros_activos") is not None:
                registro["cuadros_activos"] = consulta_data.get("cuadros_activos")

            consulta_id = consulta_data.get("id")
            is_valid_uuid = False
            if consulta_id:
                try:
                    uuid.UUID(str(consulta_id))
                    is_valid_uuid = True
                except (ValueError, TypeError, AttributeError):
                    is_valid_uuid = False

            user_id = (user_payload.get("sub") or user_payload.get("id")) if user_payload else None
            if user_id and not (registro.get("profesional_nombre") or "").strip():
                prof_info = HistoriaOftalmoService._resolve_profesional_perfil(user_id)
                if prof_info["nombre"]:
                    registro["profesional_nombre"] = prof_info["nombre"]

            is_grace_update = False
            grace_diff: Dict[str, Any] = {}

            if consulta_id and is_valid_uuid:
                exists_res = (
                    supabase.table("consultas_oftalmo")
                    .select("*")
                    .eq("id", consulta_id)
                    .limit(1)
                    .execute()
                )
                if exists_res.data:
                    curr_row = exists_res.data[0]
                    curr_estado = curr_row.get("estado_legal")
                    if curr_estado == "AMENDED":
                        raise ValueError("Operación denegada: La consulta médica tiene adendas y es inmutable (Ley 26.529).")
                    if curr_estado == "SIGNED":
                        grace_dt = _parse_iso_dt(curr_row.get("grace_until"))
                        now_utc = datetime.now(timezone.utc)
                        if not grace_dt or now_utc >= grace_dt:
                            raise ValueError("Operación denegada: Venció el plazo de edición de la consulta firmada (Ley 26.529). Confeccione una adenda.")
                        if not user_id:
                            raise PermissionError("Sesión requerida para editar una consulta dentro de la ventana de gracia.")
                        autor_id = curr_row.get("profesional_user_id")
                        autor_perfil = HistoriaOftalmoService._resolve_profesional_perfil(autor_id)
                        es_autor = bool(autor_id and str(autor_id) == str(user_id))
                        es_titular = bool(autor_perfil.get("medico_titular_id") and str(autor_perfil["medico_titular_id"]) == str(user_id))
                        if not (es_autor or es_titular or HistoriaOftalmoService._is_user_admin(user_id)):
                            raise ValueError("No tenés permisos para modificar esta evolución cerrada.")
                        is_grace_update = True

                    expected_upd = consulta_data.get("expected_updated_at")
                    if expected_upd and curr_row.get("updated_at") and str(curr_row.get("updated_at")) != str(expected_upd):
                        raise ConflictError("La consulta fue modificada por otro usuario. Recargá antes de guardar.")

                    if is_grace_update:
                        # Preservar identidad profesional y recalcular SHA-256 v2
                        prof_nom = curr_row.get("profesional_nombre") or registro.get("profesional_nombre") or ""
                        prof_mat = curr_row.get("profesional_matricula") or ""
                        signed_at_iso = str(curr_row.get("signed_at") or "")
                        merged_for_hash = {**curr_row, **registro}
                        new_sha = _compute_consulta_sha256_v2(
                            consulta_id=str(consulta_id),
                            paciente_id=str(paciente_id),
                            c_data=merged_for_hash,
                            profesional_nombre=prof_nom,
                            profesional_matricula=prof_mat,
                            signed_at_iso=signed_at_iso
                        )
                        registro["profesional_nombre"] = prof_nom
                        registro["signature_sha256"] = new_sha
                        registro["signature_version"] = 2
                        for k, new_v in registro.items():
                            if k in ("updated_at", "signature_sha256", "signature_version"):
                                continue
                            old_v = curr_row.get(k)
                            if old_v != new_v:
                                grace_diff[k] = {"antes": old_v, "despues": new_v}

                    res = supabase.table("consultas_oftalmo").update(registro).eq("id", consulta_id).execute()
                else:
                    draft_chk = supabase.table("consultas_oftalmo").select("id").eq("paciente_id", paciente_id).eq("estado_legal", "DRAFT").limit(1).execute()
                    if draft_chk.data:
                        raise ConflictError("Ya existe una evolución en borrador pendiente de firma para este paciente. Firmala o descartala antes de crear otra.")
                    registro["id"] = consulta_id
                    registro["estado_legal"] = "DRAFT"
                    if user_id:
                        registro["profesional_user_id"] = user_id
                    registro["created_at"] = "now()"
                    res = supabase.table("consultas_oftalmo").insert(registro).execute()
                saved_consulta = res.data[0] if res.data else {**registro, "id": consulta_id}
            else:
                draft_chk = supabase.table("consultas_oftalmo").select("id").eq("paciente_id", paciente_id).eq("estado_legal", "DRAFT").limit(1).execute()
                if draft_chk.data:
                    raise ConflictError("Ya existe una evolución en borrador pendiente de firma para este paciente. Firmala o descartala antes de crear otra.")
                registro["estado_legal"] = "DRAFT"
                if user_id:
                    registro["profesional_user_id"] = user_id
                registro["created_at"] = "now()"
                res = supabase.table("consultas_oftalmo").insert(registro).execute()
                saved_consulta = res.data[0] if res.data else registro
                consulta_id = saved_consulta.get("id")

            conducta = consulta_data.get("conducta") or {}
            valores_pasar = conducta.get("valores_pasar") or []
            plan_cx = conducta.get("plan_cx") or ""
            if valores_pasar or (plan_cx and plan_cx not in ["Observación / control", "Todavía no operar", "No candidato"]):
                try:
                    HistoriaOftalmoService.conectar_asesoria_quirurgica(
                        paciente_id=paciente_id,
                        consulta_id=consulta_id,
                        plan_cx=plan_cx,
                        valores_pasar=valores_pasar
                    )
                except Exception as ases_err:
                    logger.warning(f"No se pudo vincular asesoría quirúrgica: {ases_err}")

            HistoriaOftalmoService.registrar_audit_log(
                paciente_id=paciente_id,
                entidad="CONSULTA",
                entidad_id=consulta_id,
                accion="UPDATE_GRACE" if is_grace_update else ("UPDATE_DRAFT" if (exists_res.data if consulta_id and is_valid_uuid else False) else "CREATE_DRAFT"),
                usuario_id=user_id,
                ip_address=ip_address,
                user_agent=user_agent,
                detalles={
                    "tipo": registro.get("tipo"),
                    "fecha": registro.get("fecha"),
                    **({"diff": grace_diff} if is_grace_update and grace_diff else {})
                }
            )

            return {"success": True, "consulta": saved_consulta}
        except Exception as e:
            logger.error(f"Error en save_consulta: {e}")
            raise

    @staticmethod
    def delete_consulta(
        consulta_id: str,
        user_payload: Optional[Dict[str, Any]] = None,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None
    ) -> Dict[str, Any]:
        try:
            # 1. Verificar inmutabilidad legal (Ley 26.529 Art. 15)
            c_res = supabase.table("consultas_oftalmo").select("id, paciente_id, estado_legal, geclisa_hc_id").eq("id", consulta_id).limit(1).execute()
            if not c_res.data:
                return {"success": True, "deleted_id": consulta_id}

            c_row = c_res.data[0]
            if c_row.get("estado_legal") in ["SIGNED", "AMENDED"]:
                raise ValueError("Operación denegada: No es legalmente admisible eliminar una consulta médica firmada o cerrada (Ley 26.529). Debe registrar una adenda o enmienda foliada.")

            # Coexistencia: Verificar si tiene un hcId en Geclisa para darlo de baja si está permitido
            ghc_id = c_row.get("geclisa_hc_id")
            if ghc_id and int(ghc_id) > 0:
                try:
                    geclisa = GeclisaClient()
                    val = geclisa.validar_editar_eliminar_hc(int(ghc_id))
                    if val.get("permitido", True):
                        geclisa.eliminar_hc(int(ghc_id))
                        logger.info(f"Evolución hcId {ghc_id} eliminada en Geclisa correctamente.")
                    else:
                        logger.warning(f"Geclisa no permitió eliminar hcId {ghc_id}: {val.get('motivo')}")
                except Exception as ex_del_gec:
                    logger.warning(f"Error intentando dar de baja en Geclisa hcId {ghc_id}: {ex_del_gec}")

            supabase.table("consultas_oftalmo").delete().eq("id", consulta_id).execute()

            paciente_id = c_row.get("paciente_id")
            if paciente_id:
                HistoriaOftalmoService.registrar_audit_log(
                    paciente_id=paciente_id,
                    entidad="CONSULTA",
                    entidad_id=consulta_id,
                    accion="DELETE_DRAFT",
                    usuario_id=user_payload.get("sub") or user_payload.get("id") if user_payload else None,
                    ip_address=ip_address,
                    user_agent=user_agent,
                    detalles={"geclisa_hc_id": ghc_id}
                )

            return {"success": True, "deleted_id": consulta_id}
        except Exception as e:
            logger.error(f"Error eliminando consulta {consulta_id}: {e}")
            raise

    @staticmethod
    def sincronizar_con_geclisa(consulta_id: str, usuario_actual: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """
        Sincroniza la consulta oftalmológica inyectándola como evolución clínica de texto libre
        directamente en la Historia Clínica nativa de Geclisa (POST /api/Pantallas/texto-libre/HC).
        - Si no tiene geclisa_hc_id: Inserta nuevo registro y almacena el hcId retornado por Geclisa.
        - Si ya tiene geclisa_hc_id: Valida con Geclisa y actualiza la evolución existente sin duplicar.
        """
        try:
            try:
                uuid.UUID(str(consulta_id))
            except (ValueError, TypeError, AttributeError):
                return {
                    "success": False,
                    "sincronizado": False,
                    "error": f"ID de consulta inválido ('{consulta_id}'). Asegúrese de guardar la consulta antes de sincronizar."
                }

            c_res = supabase.table("consultas_oftalmo").select("*, pacientes(*)").eq("id", consulta_id).limit(1).execute()
            if not c_res.data:
                raise ValueError("Consulta no encontrada")
            c = c_res.data[0]
            paciente = c.get("pacientes") or {}
            ficha_id = paciente.get("geclisa_ficha_id")
            if not ficha_id:
                return {
                    "success": False,
                    "sincronizado": False,
                    "motivo": "El paciente no tiene un número de Ficha asignado en Geclisa."
                }

            geclisa = GeclisaClient()
            existing_hc_id = c.get("geclisa_hc_id")
            estado_legal = str(c.get("estado_legal") or "DRAFT").upper()
            paciente_id = str(c.get("paciente_id") or paciente.get("id") or "")

            # Resolver sesión médica personal en Geclisa (sub -> id)
            lookup_uid = (
                (usuario_actual.get("sub") or usuario_actual.get("id"))
                if usuario_actual else None
            ) or c.get("profesional_user_id")
            physician_token = None
            if lookup_uid:
                try:
                    from app.services.geclisa_auth_service import geclisa_physician_session_manager
                    physician_token = geclisa_physician_session_manager.get_active_token(str(lookup_uid))
                except Exception as tok_err:
                    logger.debug(f"No se pudo obtener token médico Geclisa para {lookup_uid}: {tok_err}")

            # Determinar si corresponde reemplazo seguro (insertar nueva -> actualizar Supabase -> intentar borrar vieja)
            # Aplica únicamente a consultas SIGNED con geclisa_hc_id previo (no a AMENDED, preservando trazabilidad Ley 26.529).
            is_signed_replacement = bool(existing_hc_id and int(existing_hc_id) > 0 and estado_legal == "SIGNED")

            if is_signed_replacement:
                grace_until_raw = c.get("grace_until")
                if grace_until_raw:
                    try:
                        grace_dt = datetime.fromisoformat(str(grace_until_raw).replace("Z", "+00:00"))
                        if grace_dt.tzinfo is None:
                            grace_dt = grace_dt.replace(tzinfo=timezone.utc)
                        if datetime.now(timezone.utc) > grace_dt:
                            return {
                                "success": False,
                                "sincronizado": False,
                                "status_code": 409,
                                "motivo": "La ventana editable de esta evolución ya venció. Realice una enmienda/adenda.",
                            }
                    except Exception as g_err:
                        logger.warning(f"No se pudo parsear grace_until '{grace_until_raw}': {g_err}")

            # Coexistencia y validación previa SOLO cuando NO es reemplazo insert-first (ej. AMENDED o borrador legado)
            if existing_hc_id and int(existing_hc_id) > 0 and not is_signed_replacement:
                val = geclisa.validar_editar_eliminar_hc(int(existing_hc_id), token_override=physician_token)
                if not val.get("permitido", True):
                    return {
                        "success": False,
                        "sincronizado": False,
                        "motivo": val.get("motivo") or "Geclisa no permite modificar esta evolución clínica según sus reglas de negocio."
                    }

            # Cargar adendas / enmiendas foliadas para incluirlas en la evolución de Geclisa (Ley 26.529 Art. 15)
            try:
                enm_res = supabase.table("consultas_oftalmo_enmiendas").select("*").eq("consulta_id", consulta_id).order("created_at", desc=False).execute()
                c["enmiendas"] = enm_res.data or []
            except Exception as enm_err:
                logger.debug(f"No se pudieron cargar enmiendas al sincronizar consulta {consulta_id} con Geclisa: {enm_err}")
                c["enmiendas"] = []

            # Compilar evolución en texto clínico estructurado y legible
            texto_evolucion = formatear_evolucion_texto_geclisa(consulta=c, paciente=paciente)
            import hashlib
            prev_text_sha256 = hashlib.sha256((texto_evolucion or "").encode("utf-8")).hexdigest()

            # Extraer fecha y hora
            fecha_str = c.get("fecha") or str(date.today())
            hora_str = None
            if c.get("created_at"):
                try:
                    hora_str = c["created_at"][11:16]
                except Exception:
                    hora_str = None

            # Prestador médico: primero JWT si trae, sino usuarios_perfil del usuario/autor (con fallback al titular)
            pre_id = None
            me_id = None
            if usuario_actual:
                pre_id = usuario_actual.get("geclisa_pre_id") or usuario_actual.get("pre_id")
                me_id = usuario_actual.get("geclisa_me_id") or usuario_actual.get("me_id")
            if not pre_id and lookup_uid:
                prof_info = HistoriaOftalmoService._resolve_profesional_perfil(lookup_uid)
                pre_id = prof_info.get("geclisa_pre_id") or prof_info.get("titular_geclisa_pre_id")

            if is_signed_replacement:
                old_hc_id = int(existing_hc_id)
                res_geclisa = geclisa.grabar_texto_libre_hc(
                    ficha_id=int(ficha_id),
                    evolucion=texto_evolucion,
                    fecha_evolucion=fecha_str,
                    hora_evolucion=hora_str,
                    hc_id=None,
                    pre_id=pre_id,
                    me_id=me_id,
                    tev_cod="HC",
                    token_override=physician_token,
                    exclude_hc_id=old_hc_id,
                )
                if not res_geclisa.get("success"):
                    return {
                        "success": False,
                        "sincronizado": False,
                        "error": res_geclisa.get("error", "Error desconocido de Geclisa al grabar nueva evolución."),
                    }

                new_hc_id = res_geclisa.get("hc_id")
                insert_used_physician_token = bool(res_geclisa.get("used_physician_token", bool(physician_token)))
                now_iso = datetime.now(timezone.utc).isoformat()

                if not new_hc_id or int(new_hc_id) == old_hc_id:
                    HistoriaOftalmoService.registrar_audit_log(
                        paciente_id=paciente_id,
                        entidad="CONSULTA",
                        entidad_id=str(consulta_id),
                        accion="REINYECTAR_GECLISA",
                        usuario_id=str(lookup_uid) if lookup_uid else None,
                        usuario_nombre=(usuario_actual or {}).get("nombre_completo") or c.get("profesional_nombre"),
                        detalles={
                            "old_hc_id": old_hc_id,
                            "new_hc_id": new_hc_id,
                            "delete_status": "skipped_unverified_new_id",
                            "insert_used_physician_token": insert_used_physician_token,
                            "delete_used_physician_token": False,
                            "prev_text_sha256": prev_text_sha256,
                        },
                    )
                    return {
                        "success": True,
                        "sincronizado": True,
                        "geclisa_hc_id": old_hc_id,
                        "old_geclisa_hc_id": old_hc_id,
                        "duplicado_en_geclisa": True,
                        "es_actualizacion": True,
                        "warning": f"Se inyectó la nueva evolución en Geclisa, pero no se pudo verificar el nuevo hcId (se conservó #{old_hc_id} para evitar pérdida de datos). Revise posibles duplicados en Geclisa.",
                        "mensaje": "Evolución re-inyectada en Geclisa con advertencia de verificación.",
                    }

                new_hc_id_int = int(new_hc_id)
                update_data = {
                    "sincronizado_geclisa_at": now_iso,
                    "geclisa_hc_id": new_hc_id_int,
                }
                db_updated = False
                try:
                    upd_res = (
                        supabase.table("consultas_oftalmo")
                        .update(update_data)
                        .eq("id", consulta_id)
                        .eq("geclisa_hc_id", old_hc_id)
                        .execute()
                    )
                    db_updated = bool(upd_res.data)
                except Exception as up_err:
                    logger.error(f"Error actualizando geclisa_hc_id condicional en Supabase ({consulta_id}): {up_err}")

                if not db_updated:
                    HistoriaOftalmoService.registrar_audit_log(
                        paciente_id=paciente_id,
                        entidad="CONSULTA",
                        entidad_id=str(consulta_id),
                        accion="REINYECTAR_GECLISA",
                        usuario_id=str(lookup_uid) if lookup_uid else None,
                        usuario_nombre=(usuario_actual or {}).get("nombre_completo") or c.get("profesional_nombre"),
                        detalles={
                            "old_hc_id": old_hc_id,
                            "new_hc_id": new_hc_id_int,
                            "delete_status": "skipped_db_update_conflict",
                            "insert_used_physician_token": insert_used_physician_token,
                            "delete_used_physician_token": False,
                            "prev_text_sha256": prev_text_sha256,
                        },
                    )
                    return {
                        "success": True,
                        "sincronizado": True,
                        "geclisa_hc_id": new_hc_id_int,
                        "old_geclisa_hc_id": old_hc_id,
                        "duplicado_en_geclisa": True,
                        "es_actualizacion": True,
                        "warning": f"Se creó la evolución #{new_hc_id_int} en Geclisa, pero no se pudo actualizar la referencia previa (#{old_hc_id}) en el CRM. No se eliminó #{old_hc_id} para evitar pérdida de datos.",
                        "mensaje": f"Evolución creada (#{new_hc_id_int}) en Geclisa con advertencia de sincronización local.",
                    }

                # Solo ahora validar y eliminar la evolución anterior (sin fallback técnico si el médico tenía sesión)
                val_del = geclisa.validar_editar_eliminar_hc(old_hc_id, token_override=physician_token)
                delete_status = "deleted"
                delete_error = None
                delete_used_physician_token = bool(physician_token)
                duplicado = False
                warning_msg = None

                if not val_del.get("permitido", True):
                    delete_status = "blocked_by_geclisa_validation"
                    delete_error = val_del.get("motivo") or "Geclisa no permite eliminar la evolución previa."
                    duplicado = True
                else:
                    del_res = geclisa.eliminar_hc(
                        old_hc_id,
                        token_override=physician_token,
                        allow_technical_fallback=not bool(physician_token),
                    )
                    delete_used_physician_token = bool(del_res.get("used_physician_token", bool(physician_token)))
                    if not del_res.get("success"):
                        delete_status = "delete_failed"
                        delete_error = del_res.get("error") or "Error al eliminar la evolución previa."
                        duplicado = True

                if duplicado:
                    warning_msg = (
                        f"Se creó la nueva evolución #{new_hc_id_int} en Geclisa, pero no se pudo eliminar la anterior "
                        f"(#{old_hc_id}): {delete_error}. Si corresponde, elimine manualmente #{old_hc_id} en Geclisa."
                    )

                HistoriaOftalmoService.registrar_audit_log(
                    paciente_id=paciente_id,
                    entidad="CONSULTA",
                    entidad_id=str(consulta_id),
                    accion="REINYECTAR_GECLISA",
                    usuario_id=str(lookup_uid) if lookup_uid else None,
                    usuario_nombre=(usuario_actual or {}).get("nombre_completo") or c.get("profesional_nombre"),
                    detalles={
                        "old_hc_id": old_hc_id,
                        "new_hc_id": new_hc_id_int,
                        "delete_status": delete_status,
                        "delete_error": delete_error,
                        "insert_used_physician_token": insert_used_physician_token,
                        "delete_used_physician_token": delete_used_physician_token,
                        "prev_text_sha256": prev_text_sha256,
                    },
                )

                resp_payload = {
                    "success": True,
                    "sincronizado": True,
                    "geclisa_hc_id": new_hc_id_int,
                    "old_geclisa_hc_id": old_hc_id,
                    "es_actualizacion": True,
                    "duplicado_en_geclisa": duplicado,
                    "mensaje": (
                        f"Evolución reemplazada en Geclisa (#{old_hc_id} → #{new_hc_id_int})."
                        if not duplicado
                        else f"Nueva evolución creada en Geclisa (#{new_hc_id_int}). Quedó pendiente eliminar #{old_hc_id}."
                    ),
                }
                if warning_msg:
                    resp_payload["warning"] = warning_msg
                return resp_payload

            # Flujo normal para registros nuevos o AMENDED (sin borrar evolución previa)
            res_geclisa = geclisa.grabar_texto_libre_hc(
                ficha_id=int(ficha_id),
                evolucion=texto_evolucion,
                fecha_evolucion=fecha_str,
                hora_evolucion=hora_str,
                hc_id=existing_hc_id,
                pre_id=pre_id,
                me_id=me_id,
                tev_cod="HC",
                token_override=physician_token,
            )

            if not res_geclisa.get("success"):
                return {
                    "success": False,
                    "sincronizado": False,
                    "error": res_geclisa.get("error", "Error desconocido de Geclisa al grabar evolución.")
                }

            assigned_hc_id = res_geclisa.get("hc_id") or existing_hc_id
            now_iso = datetime.now(timezone.utc).isoformat()

            update_data = {
                "sincronizado_geclisa_at": now_iso
            }
            if assigned_hc_id:
                update_data["geclisa_hc_id"] = int(assigned_hc_id)

            try:
                supabase.table("consultas_oftalmo").update(update_data).eq("id", consulta_id).execute()
            except Exception as up_err:
                logger.warning(f"Reintentando actualización de consulta {consulta_id} en Supabase tras error: {up_err}")
                try:
                    time.sleep(0.5)
                    supabase.table("consultas_oftalmo").update(update_data).eq("id", consulta_id).execute()
                except Exception as up_err2:
                    logger.error(f"No se pudo actualizar consulta {consulta_id} en Supabase: {up_err2}")

            return {
                "success": True,
                "sincronizado": True,
                "geclisa_hc_id": assigned_hc_id,
                "es_actualizacion": bool(existing_hc_id),
                "mensaje": f"Evolución {'actualizada' if existing_hc_id else 'creada'} e inyectada en la Historia Clínica nativa de Geclisa con éxito (hcId: {assigned_hc_id})."
            }
        except Exception as e:
            logger.error(f"Error sincronizando consulta {consulta_id} con Geclisa: {e}")
            return {"success": False, "sincronizado": False, "error": str(e)}

    @staticmethod
    def conectar_asesoria_quirurgica(paciente_id: str, consulta_id: str, plan_cx: str, valores_pasar: List[str]):
        try:
            ases_res = supabase.table("asesorias_quirurgicas").select("id, estado").eq("paciente_id", paciente_id).in_("estado", ["asesoria_pendiente", "presupuesto_presentado", "esperando_decision"]).limit(1).execute()
            valores_txt = ", ".join(valores_pasar) if valores_pasar else "Estándar"
            notas_asesoria = f"Indicación médica: {plan_cx}. Valores requeridos: {valores_txt}."
            if ases_res.data:
                ases_id = ases_res.data[0]["id"]
                supabase.table("asesorias_quirurgicas").update({
                    "tipo_procedimiento": plan_cx or "Cirugía Oftalmológica",
                    "notas": notas_asesoria,
                    "updated_at": "now()"
                }).eq("id", ases_id).execute()
            else:
                supabase.table("asesorias_quirurgicas").insert({
                    "paciente_id": paciente_id,
                    "estado": "asesoria_pendiente",
                    "tipo_procedimiento": plan_cx or "Cirugía Oftalmológica",
                    "notas": notas_asesoria,
                    "created_at": "now()",
                    "updated_at": "now()"
                }).execute()
        except Exception as e:
            logger.warning(f"Error conectando con asesoría quirúrgica: {e}")

    @staticmethod
    def add_estudio(paciente_id: str, data: Dict[str, Any]) -> Dict[str, Any]:
        item = {
            "paciente_id": paciente_id,
            "consulta_id": data.get("consulta_id"),
            "tipo": data.get("tipo") or data.get("tipo_estudio") or "",
            "ojo": data.get("ojo", "AO"),
            "fecha": data.get("fecha") or str(date.today()),
            "notas": data.get("notas") if data.get("notas") is not None else (data.get("informe") or ""),
            "archivo_url": data.get("archivo_url", ""),
            "archivo_nombre": data.get("archivo_nombre", ""),
            "created_at": "now()"
        }
        res = supabase.table("estudios_oftalmo").insert(item).execute()
        return {"success": True, "estudio": res.data[0] if res.data else item}

    @staticmethod
    def delete_estudio(estudio_id: str) -> Dict[str, Any]:
        supabase.table("estudios_oftalmo").delete().eq("id", estudio_id).execute()
        return {"success": True, "deleted_id": estudio_id}

    @staticmethod
    def save_receta_anteojos(paciente_id: str, data: Dict[str, Any]) -> Dict[str, Any]:
        receta_id = data.get("id")
        lejos = data.get("lejos") or {}
        cerca = data.get("cerca") or {}
        od = data.get("od") or lejos.get("od") or {}
        oi = data.get("oi") or lejos.get("oi") or {}
        item = {
            "paciente_id": paciente_id,
            "consulta_id": data.get("consulta_id"),
            "fecha": data.get("fecha") or str(date.today()),
            "tipo_lente": data.get("tipo_lente") or data.get("tipo_cristal") or data.get("tipo", ""),
            "tipo_cristal": data.get("tipo_cristal") or data.get("tipo_lente", ""),
            "od_esfera": od.get("esf", ""),
            "od_cilindro": od.get("cil", ""),
            "od_eje": od.get("eje", ""),
            "od_adicion": od.get("add") or cerca.get("od", {}).get("esf", ""),
            "oi_esfera": oi.get("esf", ""),
            "oi_cilindro": oi.get("cil", ""),
            "oi_eje": oi.get("eje", ""),
            "oi_adicion": oi.get("add") or cerca.get("oi", {}).get("esf", ""),
            "dnp": data.get("dnp") or od.get("dnp", ""),
            "tratamiento": data.get("tratamiento", ""),
            "indicaciones_optico": data.get("indicaciones_optico") or data.get("observaciones") or data.get("notas", ""),
            "observaciones": data.get("observaciones") or data.get("indicaciones_optico", ""),
            "lejos": lejos,
            "cerca": cerca
        }
        if receta_id:
            res = supabase.table("recetas_anteojos_oftalmo").update(item).eq("id", receta_id).execute()
        else:
            item["created_at"] = "now()"
            res = supabase.table("recetas_anteojos_oftalmo").insert(item).execute()
        return {"success": True, "receta": res.data[0] if res.data else item}

    @staticmethod
    def delete_receta_anteojos(receta_id: str) -> Dict[str, Any]:
        chk = supabase.table("recetas_anteojos_oftalmo").select("prescripcion_id").eq("id", receta_id).limit(1).execute()
        if chk.data and chk.data[0].get("prescripcion_id"):
            return {
                "success": False,
                "error": "Esta receta ya fue emitida en Geclisa/QBI2 y no puede eliminarse físicamente; utilizá Anular en Geclisa.",
            }
        supabase.table("recetas_anteojos_oftalmo").delete().eq("id", receta_id).execute()
        return {"success": True, "deleted_id": receta_id}

    @staticmethod
    def save_receta_farmacos(paciente_id: str, data: Dict[str, Any]) -> Dict[str, Any]:
        receta_id = data.get("id")
        item = {
            "paciente_id": paciente_id,
            "consulta_id": data.get("consulta_id"),
            "fecha": data.get("fecha") or str(date.today()),
            "diagnostico": data.get("diagnostico") or "",
            "items": data.get("items") or [],
            "indicaciones_generales": data.get("indicaciones_generales") or data.get("nota", "")
        }
        if receta_id:
            res = supabase.table("recetas_farmacos_oftalmo").update(item).eq("id", receta_id).execute()
        else:
            item["created_at"] = "now()"
            res = supabase.table("recetas_farmacos_oftalmo").insert(item).execute()
        return {"success": True, "receta": res.data[0] if res.data else item}

    @staticmethod
    def delete_receta_farmacos(receta_id: str) -> Dict[str, Any]:
        supabase.table("recetas_farmacos_oftalmo").delete().eq("id", receta_id).execute()
        return {"success": True, "deleted_id": receta_id}

    @staticmethod
    def _attach_pack_items(packs: List[Dict[str, Any]], maestro_by_id: Dict[str, Dict[str, Any]], filter_inactive_studies: bool = True) -> List[Dict[str, Any]]:
        if not packs:
            return []
        pack_ids = [str(p["id"]) for p in packs if p.get("id")]
        items_by_pack: Dict[str, List[Dict[str, Any]]] = {pid: [] for pid in pack_ids}
        if pack_ids:
            it_res = supabase.table("hce_estudios_pack_items").select("pack_id, estudio_id, orden").in_("pack_id", pack_ids).order("orden").execute()
            for it in (it_res.data or []):
                pid = str(it.get("pack_id"))
                eid = str(it.get("estudio_id"))
                est = maestro_by_id.get(eid)
                if filter_inactive_studies and (not est or est.get("activo") is False):
                    continue
                if pid in items_by_pack:
                    items_by_pack[pid].append({"estudio_id": eid, "orden": it.get("orden", 0), "estudio": est})
        out: List[Dict[str, Any]] = []
        for p in packs:
            pid = str(p.get("id"))
            linked = items_by_pack.get(pid, [])
            out.append({
                **p,
                "estudios_ids": [x["estudio_id"] for x in linked],
                "estudios": [x["estudio"] for x in linked if x.get("estudio")],
            })
        return out

    @staticmethod
    def get_estudios_config_efectivos(user_id: Optional[str]) -> Dict[str, Any]:
        maestro_res = supabase.table("hce_estudios_maestro").select("*").order("orden").execute()
        all_maestro = maestro_res.data or []
        maestro_by_id = {str(e["id"]): e for e in all_maestro if e.get("id")}
        estudios_activos = [e for e in all_maestro if e.get("activo") is not False]

        hereda_titular = True
        medico_titular_id = None
        if user_id:
            try:
                u_res = supabase.table("usuarios_perfil").select("id, medico_titular_id, hereda_packs_titular").eq("id", user_id).limit(1).execute()
                if u_res.data:
                    u_row = u_res.data[0]
                    medico_titular_id = u_row.get("medico_titular_id")
                    if u_row.get("hereda_packs_titular") is not None:
                        hereda_titular = bool(u_row.get("hereda_packs_titular"))
            except Exception:
                pass

        def _fetch_packs_for(prestador_id: Optional[str]) -> List[Dict[str, Any]]:
            q = supabase.table("hce_estudios_packs").select("*")
            if prestador_id is None:
                q = q.is_("prestador_usuario_id", "null")
            else:
                q = q.eq("prestador_usuario_id", prestador_id)
            return q.order("orden").execute().data or []

        origen_packs = "generales"
        raw_packs: List[Dict[str, Any]] = []

        if user_id and not hereda_titular:
            own_rows = _fetch_packs_for(str(user_id))
            if len(own_rows) >= 1:
                raw_packs = [r for r in own_rows if r.get("activo") is not False]
                origen_packs = "propios"
            elif medico_titular_id:
                raw_packs = []
                origen_packs = "propios_vacio"
            else:
                raw_packs = [r for r in _fetch_packs_for(None) if r.get("activo") is not False]
                origen_packs = "generales"
        elif user_id and hereda_titular and medico_titular_id:
            titular_rows = _fetch_packs_for(str(medico_titular_id))
            if len(titular_rows) >= 1:
                raw_packs = [r for r in titular_rows if r.get("activo") is not False]
                origen_packs = "titular"
            else:
                raw_packs = [r for r in _fetch_packs_for(None) if r.get("activo") is not False]
                origen_packs = "generales"
        elif user_id:
            own_rows = _fetch_packs_for(str(user_id))
            if len(own_rows) >= 1:
                raw_packs = [r for r in own_rows if r.get("activo") is not False]
                origen_packs = "propios"
            else:
                raw_packs = [r for r in _fetch_packs_for(None) if r.get("activo") is not False]
                origen_packs = "generales"
        else:
            raw_packs = [r for r in _fetch_packs_for(None) if r.get("activo") is not False]
            origen_packs = "generales"

        packs_efectivos = HistoriaOftalmoService._attach_pack_items(raw_packs, maestro_by_id, filter_inactive_studies=True)
        return {
            "success": True,
            "estudios_maestro": estudios_activos,
            "packs_efectivos": packs_efectivos,
            "origen_packs": origen_packs,
        }

    @staticmethod
    def get_estudios_config_admin() -> Dict[str, Any]:
        maestro_res = supabase.table("hce_estudios_maestro").select("*").order("orden").execute()
        all_maestro = maestro_res.data or []
        maestro_by_id = {str(e["id"]): e for e in all_maestro if e.get("id")}

        packs_res = supabase.table("hce_estudios_packs").select("*").order("orden").execute()
        all_packs = HistoriaOftalmoService._attach_pack_items(packs_res.data or [], maestro_by_id, filter_inactive_studies=False)

        med_res = supabase.table("usuarios_perfil").select("id, nombre_completo, medico_titular_id, hereda_packs_titular, activo").eq("activo", True).order("nombre_completo").execute()
        maestro_updated_at = max([str(e.get("updated_at") or "") for e in all_maestro], default="") or None
        packs_updated_at = max([str(p.get("updated_at") or "") for p in all_packs], default="") or None
        return {
            "success": True,
            "estudios_maestro": all_maestro,
            "packs": all_packs,
            "prestadores": med_res.data or [],
            "maestro_updated_at": maestro_updated_at,
            "packs_updated_at": packs_updated_at,
        }

    @staticmethod
    def save_estudios_maestro(items: List[Dict[str, Any]], expected_updated_at: Optional[str] = None, user_id: Optional[str] = None) -> Dict[str, Any]:
        curr_res = supabase.table("hce_estudios_maestro").select("id, updated_at").execute()
        curr_rows = curr_res.data or []
        curr_max_ts = max([str(r.get("updated_at") or "") for r in curr_rows], default="") or None
        if expected_updated_at and curr_max_ts and str(curr_max_ts) != str(expected_updated_at):
            raise ConflictError("El catálogo maestro de estudios fue modificado por otro administrador. Recargá antes de guardar.")

        now_iso = datetime.now(timezone.utc).isoformat()
        existing_ids = {str(r["id"]) for r in curr_rows if r.get("id")}
        saved: List[Dict[str, Any]] = []

        for idx, it in enumerate(items):
            nombre = str(it.get("nombre") or "").strip()
            if not nombre:
                raise ValueError("Cada estudio debe tener un nombre no vacío")
            item_id = str(it.get("id") or "").strip()
            payload = {
                "nombre": nombre,
                "texto_default": str(it.get("texto_default") or ""),
                "orden": int(it.get("orden") if it.get("orden") is not None else idx + 1),
                "activo": bool(it.get("activo", True)),
                "updated_at": now_iso,
                "updated_by": user_id,
            }
            if item_id and item_id in existing_ids:
                res = supabase.table("hce_estudios_maestro").update(payload).eq("id", item_id).execute()
                saved.append(res.data[0] if res.data else {"id": item_id, **payload})
            else:
                res = supabase.table("hce_estudios_maestro").insert(payload).execute()
                if res.data:
                    saved.append(res.data[0])

        return {"success": True, "estudios_maestro": saved, "updated_at": now_iso}

    @staticmethod
    def save_estudios_packs(
        prestador_usuario_id: Optional[str],
        packs: List[Dict[str, Any]],
        hereda_packs_titular: Optional[bool] = None,
        expected_updated_at: Optional[str] = None,
        user_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        q_curr = supabase.table("hce_estudios_packs").select("id, updated_at")
        if prestador_usuario_id:
            q_curr = q_curr.eq("prestador_usuario_id", prestador_usuario_id)
        else:
            q_curr = q_curr.is_("prestador_usuario_id", "null")
        curr_rows = q_curr.execute().data or []
        curr_max_ts = max([str(r.get("updated_at") or "") for r in curr_rows], default="") or None
        if expected_updated_at and curr_max_ts and str(curr_max_ts) != str(expected_updated_at):
            raise ConflictError("Los packs fueron modificados por otro administrador. Recargá antes de guardar.")

        if prestador_usuario_id and hereda_packs_titular is not None:
            supabase.table("usuarios_perfil").update({"hereda_packs_titular": bool(hereda_packs_titular)}).eq("id", prestador_usuario_id).execute()

        now_iso = datetime.now(timezone.utc).isoformat()
        existing_ids = {str(r["id"]) for r in curr_rows if r.get("id")}
        incoming_ids: set = set()
        saved_packs: List[Dict[str, Any]] = []

        for idx, pk in enumerate(packs):
            nombre = str(pk.get("nombre") or "").strip()
            if not nombre:
                raise ValueError("Cada pack debe tener un nombre no vacío")
            pk_id = str(pk.get("id") or "").strip()
            payload = {
                "prestador_usuario_id": prestador_usuario_id or None,
                "nombre": nombre,
                "diagnostico_default": str(pk.get("diagnostico_default") or ""),
                "observaciones_default": str(pk.get("observaciones_default") or ""),
                "orden": int(pk.get("orden") if pk.get("orden") is not None else idx + 1),
                "activo": bool(pk.get("activo", True)),
                "updated_at": now_iso,
                "updated_by": user_id,
            }
            if pk_id and pk_id in existing_ids:
                res = supabase.table("hce_estudios_packs").update(payload).eq("id", pk_id).execute()
                row_saved = res.data[0] if res.data else {"id": pk_id, **payload}
                final_id = pk_id
            else:
                res = supabase.table("hce_estudios_packs").insert(payload).execute()
                row_saved = res.data[0] if res.data else payload
                final_id = str(row_saved.get("id") or "")
            if final_id:
                incoming_ids.add(final_id)
                supabase.table("hce_estudios_pack_items").delete().eq("pack_id", final_id).execute()
                est_ids = [str(eid) for eid in (pk.get("estudios_ids") or []) if eid]
                if est_ids:
                    rows_items = [{"pack_id": final_id, "estudio_id": eid, "orden": i + 1} for i, eid in enumerate(est_ids)]
                    supabase.table("hce_estudios_pack_items").insert(rows_items).execute()
            saved_packs.append(row_saved)

        for old_id in existing_ids:
            if old_id not in incoming_ids:
                supabase.table("hce_estudios_packs").delete().eq("id", old_id).execute()

        return {"success": True, "packs": saved_packs, "updated_at": now_iso}

    @staticmethod
    def save_pedidos_estudios(
        paciente_id: str,
        pedidos: Union[List[Dict[str, Any]], Dict[str, Any]],
        user_payload: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        enviar_whatsapp = False
        telefono_confirmado: Optional[str] = None
        if isinstance(pedidos, dict) and "pedidos" in pedidos:
            enviar_whatsapp = bool(pedidos.get("enviar_whatsapp", False))
            telefono_confirmado = pedidos.get("telefono_confirmado")
            raw_list = pedidos.get("pedidos") or []
            lista = raw_list if isinstance(raw_list, list) else [raw_list]
        else:
            lista = pedidos if isinstance(pedidos, list) else [pedidos]

        user_id = (user_payload or {}).get("user_id") or (user_payload or {}).get("id") or (user_payload or {}).get("sub")
        prof_info = HistoriaOftalmoService._resolve_profesional_perfil(str(user_id)) if user_id else {}
        prof_nombre = prof_info.get("nombre") or (user_payload or {}).get("nombre") or ""
        prof_mat = prof_info.get("matricula") or ""

        saved: List[Dict[str, Any]] = []
        lote_id = str(uuid.uuid4())
        for p in lista:
            estudios_list = p.get("estudios") or p.get("items") or []
            est_nombre = str(p.get("estudio_nombre") or (estudios_list[0] if estudios_list else "") or p.get("titulo") or "Pedido de estudios").strip()
            texto_est = str(p.get("texto_estudio") or "").strip()
            obs_med = str(p.get("observaciones") or p.get("nota") or "").strip()
            item = {
                "paciente_id": paciente_id,
                "consulta_id": p.get("consulta_id"),
                "lote_id": p.get("lote_id") or lote_id,
                "fecha": p.get("fecha") or str(date.today()),
                "grupo_preset": p.get("grupo_preset") or p.get("grupo", ""),
                "titulo": p.get("titulo") or est_nombre,
                "items": estudios_list if estudios_list else [est_nombre],
                "estudios": estudios_list if estudios_list else [est_nombre],
                "ojo": p.get("ojo") or "AO",
                "diagnostico": p.get("diagnostico") or p.get("dx", ""),
                "observaciones": obs_med,
                "estudio_nombre": est_nombre,
                "texto_estudio": texto_est,
                "profesional_user_id": str(user_id) if user_id else None,
                "profesional_nombre": prof_nombre or None,
                "profesional_matricula": prof_mat or None,
                "created_at": "now()"
            }
            res = supabase.table("pedidos_estudios_oftalmo").insert(item).execute()
            if res.data:
                saved.append(res.data[0])
            else:
                saved.append(item)

        effective_lote = (saved[0].get("lote_id") if saved else None) or lote_id
        geclisa_res = None
        if saved:
            geclisa_res = HistoriaOftalmoService.sincronizar_lote_estudios_geclisa(
                lote_id=str(effective_lote),
                user_payload=user_payload,
            )
            by_id = {str(r.get("id")): r for r in (geclisa_res.get("rows") or []) if r.get("id")}
            for row in saved:
                upd = by_id.get(str(row.get("id")))
                if upd:
                    row["geclisa_im_id"] = upd.get("geclisa_im_id")
                    row["geclisa_sync_status"] = upd.get("geclisa_sync_status")
                    row["geclisa_sincronizado_en"] = upd.get("geclisa_sincronizado_en")
                    row["geclisa_error"] = upd.get("geclisa_error")

        wa_result = None
        if enviar_whatsapp and saved:
            wa_result = HistoriaOftalmoService.enviar_lote_estudios_whatsapp(
                lote_id=str(effective_lote),
                telefono_override=telefono_confirmado,
                user_payload=user_payload,
            )
            if wa_result and wa_result.get("success"):
                for row in saved:
                    row["whatsapp_status"] = "enviado"
                    row["whatsapp_telefono"] = wa_result.get("telefono")
            elif wa_result:
                for row in saved:
                    row["whatsapp_status"] = "error"
                    row["whatsapp_error"] = wa_result.get("error")

        return {
            "success": True,
            "lote_id": effective_lote,
            "pedidos": saved,
            "pedido": saved[0] if saved else None,
            "whatsapp": wa_result,
            "geclisa": geclisa_res,
        }

    @staticmethod
    def _fetch_lote_y_paciente(lote_id: str) -> tuple:
        res_ped = supabase.table("pedidos_estudios_oftalmo").select("*").eq("lote_id", lote_id).order("created_at").execute()
        lote_rows = res_ped.data or []
        if not lote_rows:
            res_single = supabase.table("pedidos_estudios_oftalmo").select("*").eq("id", lote_id).limit(1).execute()
            lote_rows = res_single.data or []
        if not lote_rows:
            raise ValueError(f"Lote de pedidos de estudios {lote_id} no encontrado.")
        paciente_id = lote_rows[0]["paciente_id"]
        pac_res = supabase.table("pacientes").select("*").eq("id", paciente_id).limit(1).execute()
        paciente = pac_res.data[0] if pac_res.data else {"id": paciente_id, "nombre": "Paciente"}
        return lote_rows, paciente

    @staticmethod
    def generar_pdf_lote_estudios(lote_id: str) -> tuple:
        from app.services.indicaciones_pdf_service import generar_pdf_pedidos_estudios_a5
        lote_rows, paciente = HistoriaOftalmoService._fetch_lote_y_paciente(lote_id)
        prof_uid = lote_rows[0].get("profesional_user_id")
        prof_info = HistoriaOftalmoService._resolve_profesional_perfil(str(prof_uid)) if prof_uid else {}
        prof_dict = {
            "nombre": lote_rows[0].get("profesional_nombre") or prof_info.get("nombre") or "",
            "matricula": lote_rows[0].get("profesional_matricula") or prof_info.get("matricula") or "",
            "firma_url": prof_info.get("firma_url") or "",
        }
        pdf_bytes = generar_pdf_pedidos_estudios_a5(paciente=paciente, pedidos=lote_rows, profesional=prof_dict)
        filename = f"orden_estudios_{str(lote_id)[:8]}.pdf"
        return pdf_bytes, filename, lote_rows, paciente, prof_dict

    @staticmethod
    def enviar_lote_estudios_whatsapp(
        lote_id: str,
        telefono_override: Optional[str] = None,
        user_payload: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        import os
        from app.db import check_patient_24h_window, get_or_create_conversacion, guardar_mensaje, normalize_phone_number
        from app.services.whatsapp_cloud.client import WhatsAppCloudClient, get_whatsapp_estudios_credentials
        from app.services.whatsapp_cloud.normalizer import normalize_to_meta_e164
        from app.whatsapp import whatsapp_manager

        try:
            pdf_bytes, pdf_filename, lote_rows, paciente, prof_dict = HistoriaOftalmoService.generar_pdf_lote_estudios(lote_id)
        except Exception as e:
            return {"success": False, "error": str(e)}

        raw_tel = (telefono_override or paciente.get("telefono") or "").strip()
        tel_norm = normalize_phone_number(raw_tel)
        if not tel_norm:
            err = "El paciente no tiene un número de teléfono válido para WhatsApp."
            supabase.table("pedidos_estudios_oftalmo").update({"whatsapp_status": "error", "whatsapp_error": err}).eq("lote_id", lote_id).execute()
            return {"success": False, "error": err}

        phone_id, wa_token = get_whatsapp_estudios_credentials()
        if not phone_id or not wa_token:
            err = "Credenciales de Meta WhatsApp Cloud API para Línea Estudios no configuradas."
            supabase.table("pedidos_estudios_oftalmo").update({"whatsapp_status": "error", "whatsapp_error": err}).eq("lote_id", lote_id).execute()
            return {"success": False, "error": err}

        norm_meta_phone = normalize_to_meta_e164(tel_norm)
        pac_nombre = (paciente.get("nombre_completo") or paciente.get("nombre") or "Paciente").strip()
        estudios_nombres = [str(r.get("estudio_nombre") or r.get("titulo") or "Estudio") for r in lote_rows]
        resumen_est = ", ".join(estudios_nombres)[:120]
        fecha_txt = str(lote_rows[0].get("fecha") or date.today())[:10]
        tpl_name = os.getenv("WHATSAPP_ESTUDIOS_TEMPLATE_NAME", "entrega_estudio_oftalmologico_pdf")
        practica_param = f"Órdenes de estudios ({fecha_txt}): {resumen_est}"[:120]

        ventana_abierta = False
        try:
            win = check_patient_24h_window(tel_norm)
            ventana_abierta = bool(win.get("is_open") if isinstance(win, dict) else win)
        except Exception:
            ventana_abierta = False

        async def _send_flow():
            client = WhatsAppCloudClient(phone_number_id=phone_id, access_token=wa_token, line="estudios")
            try:
                media_id = await client.upload_media_bytes(pdf_bytes, pdf_filename, mime_type="application/pdf")
                if ventana_abierta:
                    try:
                        direct_res = await client.send_document_by_id(
                            to_phone=norm_meta_phone,
                            media_id=media_id,
                            filename=pdf_filename,
                            caption=f"Órdenes de estudios oftalmológicos ({len(lote_rows)}): {resumen_est}"
                        )
                        return {"mode": "direct_24h", "wamid": direct_res.get("wamid")}
                    except Exception as dir_err:
                        if "131047" not in str(dir_err):
                            raise

                comps = [
                    {"type": "header", "parameters": [{"type": "document", "document": {"id": media_id, "filename": pdf_filename}}]},
                    {
                        "type": "body",
                        "parameters": [
                            {"type": "text", "text": pac_nombre[:60]},
                            {"type": "text", "text": practica_param},
                        ],
                    },
                ]
                try:
                    tpl_res = await client.send_template(to_phone=norm_meta_phone, template_name=tpl_name, language_code="es_AR", components=comps)
                    return {"mode": f"template:{tpl_name}", "wamid": tpl_res.get("wamid")}
                except Exception as tpl_err:
                    logger.warning(f"Plantilla '{tpl_name}' falló en Meta ({tpl_err}). Activando fallback asistencial...")
                    aviso_fb = f"Tiene disponibles sus órdenes de estudios oftalmológicos ({fecha_txt}): {resumen_est}."[:400]
                    fb_res = await client.send_template(
                        to_phone=norm_meta_phone,
                        template_name="comunicacion_asistencial_paciente_v1",
                        language_code="es_AR",
                        components=[
                            {
                                "type": "body",
                                "parameters": [
                                    {"type": "text", "text": pac_nombre[:60]},
                                    {"type": "text", "text": aviso_fb},
                                ],
                            }
                        ],
                    )
                    return {"mode": "template:comunicacion_asistencial_paciente_v1", "wamid": fb_res.get("wamid")}
            finally:
                await client.close()

        try:
            send_out = whatsapp_manager._safe_run_async(_send_flow())
            wamid = send_out.get("wamid")
            now_iso = datetime.now(timezone.utc).isoformat()
            supabase.table("pedidos_estudios_oftalmo").update({
                "whatsapp_status": "enviado",
                "whatsapp_enviado_en": now_iso,
                "whatsapp_telefono": norm_meta_phone,
                "whatsapp_error": None,
            }).eq("lote_id", lote_id).execute()

            conv = get_or_create_conversacion(paciente["id"])
            conv_id = conv.get("id") if isinstance(conv, dict) else conv
            if conv_id:
                op_id = (user_payload or {}).get("user_id") or (user_payload or {}).get("id")
                guardar_mensaje(
                    conversacion_id=conv_id,
                    emisor="operador",
                    contenido=f"📄 [ÓRDENES DE ESTUDIOS ({len(lote_rows)})]\n{resumen_est}\n📎 {pdf_filename}",
                    whatsapp_message_id=wamid,
                    linea="linea_2",
                    metadata_json={
                        "tipo": "documento",
                        "origen": "hce",
                        "linea_emision": "estudios_informativa",
                        "lote_id": lote_id,
                        "provider": "meta_cloud_api",
                        "line": "estudios",
                        "wamid": wamid,
                        "mode": send_out.get("mode"),
                        "operador_id": op_id,
                    },
                )
            return {"success": True, "wamid": wamid, "telefono": norm_meta_phone, "mode": send_out.get("mode")}
        except Exception as exc:
            err_msg = str(exc)[:500]
            supabase.table("pedidos_estudios_oftalmo").update({
                "whatsapp_status": "error",
                "whatsapp_telefono": norm_meta_phone,
                "whatsapp_error": err_msg,
            }).eq("lote_id", lote_id).execute()
            return {"success": False, "error": err_msg, "telefono": norm_meta_phone}


    @staticmethod
    def sincronizar_lote_estudios_geclisa(
        lote_id: str,
        user_payload: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        Inserta 1 Indicación Médica en Geclisa (POST /api/IndicacionesMedicas) por cada estudio del lote
        que aún no tenga geclisa_im_id. Usa sesión personal del médico si está activa o token de servicio.
        """
        from app.services.geclisa_client import geclisa_client

        try:
            lote_rows, paciente = HistoriaOftalmoService._fetch_lote_y_paciente(lote_id)
        except Exception as e:
            return {"success": False, "error": str(e), "rows": []}

        ficha_id = paciente.get("geclisa_ficha_id")
        if not ficha_id:
            err = "El paciente no tiene geclisa_ficha_id vinculado."
            supabase.table("pedidos_estudios_oftalmo").update({
                "geclisa_sync_status": "error",
                "geclisa_error": err,
            }).eq("lote_id", lote_id).is_("geclisa_im_id", "null").execute()
            return {"success": False, "error": err, "rows": []}

        prof_uid = (
            (user_payload or {}).get("user_id")
            or (user_payload or {}).get("id")
            or lote_rows[0].get("profesional_user_id")
        )
        prof_info = HistoriaOftalmoService._resolve_profesional_perfil(str(prof_uid)) if prof_uid else {}
        pre_id = prof_info.get("geclisa_pre_id") or (user_payload or {}).get("me_id")
        if not pre_id:
            err = "El profesional no tiene geclisa_pre_id configurado en su perfil ni en su titular."
            supabase.table("pedidos_estudios_oftalmo").update({
                "geclisa_sync_status": "error",
                "geclisa_error": err,
            }).eq("lote_id", lote_id).is_("geclisa_im_id", "null").execute()
            return {"success": False, "error": err, "rows": []}

        token_override: Optional[str] = None
        if prof_uid:
            try:
                from app.services.geclisa_auth_service import geclisa_physician_session_manager
                sess_tok = geclisa_physician_session_manager.get_active_token(str(prof_uid))
                if sess_tok:
                    token_override = sess_tok
            except Exception:
                token_override = None

        ojo_map = {"AO": "Ambos ojos", "OD": "Ojo derecho", "OI": "Ojo izquierdo"}
        usu_alta = prof_info.get("nombre") or (user_payload or {}).get("nombre") or "crm_medico"
        now_iso = datetime.now(timezone.utc).isoformat()
        updated_rows: List[Dict[str, Any]] = []
        errors: List[str] = []

        for row in lote_rows:
            if row.get("geclisa_im_id"):
                updated_rows.append(row)
                continue

            est_nombre = str(row.get("estudio_nombre") or row.get("titulo") or "Estudio oftalmológico").strip()
            ojo_txt = ojo_map.get(str(row.get("ojo") or "AO").upper(), "Ambos ojos")
            dx_txt = str(row.get("diagnostico") or "").strip()
            det_txt = str(row.get("texto_estudio") or "").strip()
            obs_txt = str(row.get("observaciones") or "").strip()

            lines = [f"SOLICITUD DE ESTUDIO: {est_nombre}", f"Ojo: {ojo_txt}"]
            if dx_txt:
                lines.append(f"Diagnóstico: {dx_txt}")
            if det_txt:
                lines.append(f"Detalle: {det_txt}")
            if obs_txt:
                lines.append(f"Observaciones: {obs_txt}")
            texto_indicacion = "\n".join(lines)

            try:
                res = geclisa_client.emitir_indicacion_medica_geclisa(
                    ficha_id=int(ficha_id),
                    pre_id=int(pre_id),
                    texto_indicacion=texto_indicacion,
                    es_internado=False,
                    usu_alta=str(usu_alta)[:40],
                    os_plan=str(paciente.get("obra_social") or ""),
                    nro_afiliado=str(paciente.get("nro_afiliado") or ""),
                    token_override=token_override,
                    allow_retry=True,
                )
            except Exception as ex:
                res = {"success": False, "error": str(ex)}

            row_id = row.get("id")
            if res.get("success") and res.get("im_id"):
                im_id = int(res["im_id"])
                patch = {
                    "geclisa_im_id": im_id,
                    "geclisa_sync_status": "sincronizado",
                    "geclisa_sincronizado_en": now_iso,
                    "geclisa_error": None,
                }
                if row_id:
                    supabase.table("pedidos_estudios_oftalmo").update(patch).eq("id", row_id).execute()
                updated_rows.append({**row, **patch})
            else:
                err_msg = str(res.get("error") or "Geclisa rechazó el guardado de la indicación.")[:500]
                errors.append(f"{est_nombre}: {err_msg}")
                patch = {
                    "geclisa_sync_status": "error",
                    "geclisa_error": err_msg,
                }
                if row_id:
                    supabase.table("pedidos_estudios_oftalmo").update(patch).eq("id", row_id).execute()
                updated_rows.append({**row, **patch})

        return {
            "success": len(errors) == 0,
            "error": " | ".join(errors) if errors else None,
            "rows": updated_rows,
        }

    @staticmethod
    def delete_pedidos_estudios(lote_o_id: str) -> Dict[str, Any]:
        try:
            existing = supabase.table("pedidos_estudios_oftalmo").select("id, geclisa_im_id").or_(f"id.eq.{lote_o_id},lote_id.eq.{lote_o_id}").execute().data or []
            im_ids = [int(r["geclisa_im_id"]) for r in existing if r.get("geclisa_im_id")]
            if im_ids:
                from app.services.geclisa_client import geclisa_client
                svc_token = geclisa_client._get_headers().get("Authorization", "").replace("Bearer ", "").strip()
                for im_id in im_ids:
                    try:
                        if svc_token:
                            geclisa_client.anular_indicacion(im_id, token=svc_token)
                    except Exception as ex_anular:
                        logger.warning(f"No se pudo anular indicación Geclisa im_id={im_id} al borrar pedido: {ex_anular}")
        except Exception as ex_fetch:
            logger.warning(f"Aviso verificando geclisa_im_id antes de borrar {lote_o_id}: {ex_fetch}")

        supabase.table("pedidos_estudios_oftalmo").delete().or_(f"id.eq.{lote_o_id},lote_id.eq.{lote_o_id}").execute()
        return {"success": True, "deleted": lote_o_id}

    # ====================================================================
    # MÉTODOS DE TRAZABILIDAD LEGAL, FIRMA ELECTRÓNICA Y ENMIENDAS (Leyes 26.529, 25.326, 27.553)
    # ====================================================================

    @staticmethod
    def registrar_audit_log(
        paciente_id: str,
        entidad: str,
        entidad_id: Optional[str],
        accion: str,
        usuario_id: Optional[str] = None,
        usuario_nombre: Optional[str] = None,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None,
        detalles: Optional[Dict[str, Any]] = None
    ) -> None:
        """
        Registra un evento inmutable de auditoría para trazabilidad de HCE según Ley 25.326 (Habeas Data).
        """
        try:
            log_item = {
                "paciente_id": paciente_id,
                "entidad": entidad,
                "entidad_id": entidad_id,
                "accion": accion,
                "usuario_id": usuario_id,
                "usuario_nombre": usuario_nombre,
                "ip_address": ip_address,
                "user_agent": user_agent,
                "detalles": detalles or {},
                "created_at": "now()"
            }
            supabase.table("hce_audit_logs").insert(log_item).execute()
        except Exception as audit_err:
            logger.warning(f"No se pudo registrar HCE audit log: {audit_err}")

    @staticmethod
    def sign_consulta(
        consulta_id: str,
        user_payload: Optional[Dict[str, Any]] = None,
        profesional_override: Optional[Dict[str, str]] = None,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Firma electrónicamente una consulta médica cerrándola de forma inmutable.
        Genera un hash SHA-256 canónico de los datos clínicos e inyecta la evolución en Geclisa (1-clic).
        Cumple con Ley 26.529 (Inmutabilidad), Ley 25.326 (Habeas Data) y Ley 27.553 (Firma/Identificación).
        """
        try:
            c_res = supabase.table("consultas_oftalmo").select("*").eq("id", consulta_id).limit(1).execute()
            if not c_res.data:
                raise ValueError(f"Consulta {consulta_id} no encontrada.")

            c_data = c_res.data[0]
            if c_data.get("estado_legal") in ["SIGNED", "AMENDED"]:
                return {"success": True, "already_signed": True, "consulta": c_data}

            paciente_id = c_data.get("paciente_id")

            # 1. Determinar datos del profesional actuante (incluyendo formato Colaborador (Titular))
            user_id = (user_payload.get("sub") or user_payload.get("id")) if user_payload else None
            profesional_nombre = c_data.get("profesional_nombre") or ""
            profesional_matricula = c_data.get("profesional_matricula") or ""

            prof_info = HistoriaOftalmoService._resolve_profesional_perfil(user_id or c_data.get("profesional_user_id"))
            if prof_info.get("nombre"):
                profesional_nombre = prof_info["nombre"]
            if prof_info.get("matricula"):
                profesional_matricula = prof_info["matricula"]

            if profesional_override:
                if profesional_override.get("nombre"):
                    profesional_nombre = profesional_override["nombre"]
                if profesional_override.get("matricula"):
                    profesional_matricula = profesional_override["matricula"]

            if not profesional_nombre:
                profesional_nombre = "Médico Oftalmólogo Responsable"

            # 2. Generar Hash Criptográfico SHA-256 canónico v2 + calcular ventana de gracia
            now_dt = datetime.now(timezone.utc)
            now_iso = now_dt.isoformat()
            edit_hours = HistoriaOftalmoService.get_edit_window_hours()
            grace_until_iso = (now_dt + timedelta(hours=edit_hours)).isoformat()

            signature_sha256 = _compute_consulta_sha256_v2(
                consulta_id=str(consulta_id),
                paciente_id=str(paciente_id),
                c_data=c_data,
                profesional_nombre=profesional_nombre,
                profesional_matricula=profesional_matricula,
                signed_at_iso=now_iso
            )

            # 3. Guardar estado legal firmado
            update_fields = {
                "estado_legal": "SIGNED",
                "signed_at": now_iso,
                "grace_until": grace_until_iso,
                "profesional_user_id": user_id or c_data.get("profesional_user_id"),
                "profesional_nombre": profesional_nombre,
                "profesional_matricula": profesional_matricula,
                "signature_sha256": signature_sha256,
                "signature_version": 2,
                "geclisa_sync_status": "SYNCING",
                "updated_at": "now()"
            }
            res_upd = supabase.table("consultas_oftalmo").update(update_fields).eq("id", consulta_id).execute()
            signed_consulta = res_upd.data[0] if res_upd.data else {**c_data, **update_fields}

            # 4. Sincronización automática unificada con Geclisa (1-Clic)
            sync_result = {}
            try:
                sync_result = HistoriaOftalmoService.sincronizar_con_geclisa(
                    consulta_id,
                    usuario_actual=user_payload
                )
                status_sync = "SYNCED" if sync_result.get("success") else "ERROR"
                supabase.table("consultas_oftalmo").update({"geclisa_sync_status": status_sync}).eq("id", consulta_id).execute()
                signed_consulta["geclisa_sync_status"] = status_sync
                if sync_result.get("geclisa_hc_id"):
                    signed_consulta["geclisa_hc_id"] = sync_result["geclisa_hc_id"]
            except Exception as sync_ex:
                logger.warning(f"Aviso: Falló sincronización con Geclisa al firmar consulta {consulta_id}: {sync_ex}")
                supabase.table("consultas_oftalmo").update({"geclisa_sync_status": "ERROR"}).eq("id", consulta_id).execute()
                signed_consulta["geclisa_sync_status"] = "ERROR"

            # 5. Registro inmutable en HCE Audit Log (Ley 25.326)
            HistoriaOftalmoService.registrar_audit_log(
                paciente_id=paciente_id,
                entidad="CONSULTA",
                entidad_id=consulta_id,
                accion="SIGN",
                usuario_id=user_id,
                usuario_nombre=profesional_nombre,
                ip_address=ip_address,
                user_agent=user_agent,
                detalles={
                    "signature_sha256": signature_sha256,
                    "signed_at": now_iso,
                    "profesional_matricula": profesional_matricula,
                    "geclisa_sync": sync_result.get("success", False)
                }
            )

            return {
                "success": True,
                "consulta": signed_consulta,
                "signature_sha256": signature_sha256,
                "geclisa_result": sync_result
            }
        except Exception as e:
            logger.error(f"Error firmando consulta {consulta_id}: {e}")
            raise

    @staticmethod
    def add_enmienda(
        consulta_id: str,
        motivo_enmienda: str,
        texto_adenda: str,
        user_payload: Optional[Dict[str, Any]] = None,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Registra una adenda/enmienda formal foliada a una consulta médica firmada (Ley 26.529 Art. 15).
        No altera los datos clínicos originales del asiento médico.
        """
        try:
            c_res = supabase.table("consultas_oftalmo").select("id, paciente_id, estado_legal, profesional_nombre, profesional_matricula, geclisa_hc_id, geclisa_sync_status").eq("id", consulta_id).limit(1).execute()
            if not c_res.data:
                raise ValueError(f"Consulta {consulta_id} no encontrada.")

            c_data = c_res.data[0]
            paciente_id = c_data.get("paciente_id")

            user_id = user_payload.get("sub") or user_payload.get("id") if user_payload else None
            prof_nombre = c_data.get("profesional_nombre") or "Profesional Médico"
            prof_mat = c_data.get("profesional_matricula") or ""

            if user_id:
                try:
                    u_res = supabase.table("usuarios_perfil").select("id, nombre_completo, geclisa_matricula").eq("id", user_id).limit(1).execute()
                    if u_res.data:
                        u = u_res.data[0]
                        prof_nombre = u.get("nombre_completo") or prof_nombre
                        prof_mat = u.get("geclisa_matricula") or prof_mat
                except Exception:
                    pass

            now_iso = datetime.now(timezone.utc).isoformat()
            hash_raw = f"{consulta_id}:{paciente_id}:{motivo_enmienda}:{texto_adenda}:{now_iso}"
            enm_sha256 = hashlib.sha256(hash_raw.encode("utf-8")).hexdigest()

            enmienda_record = {
                "consulta_id": consulta_id,
                "paciente_id": paciente_id,
                "profesional_user_id": user_id,
                "profesional_nombre": prof_nombre,
                "profesional_matricula": prof_mat,
                "motivo_enmienda": motivo_enmienda,
                "texto_adenda": texto_adenda,
                "signature_sha256": enm_sha256,
                "created_at": now_iso
            }

            res = supabase.table("consultas_oftalmo_enmiendas").insert(enmienda_record).execute()
            saved_enmienda = res.data[0] if res.data else enmienda_record

            # Actualizar estado de la consulta a AMENDED
            supabase.table("consultas_oftalmo").update({"estado_legal": "AMENDED"}).eq("id", consulta_id).execute()

            # Re-sincronizar con Geclisa si la consulta ya estaba sincronizada para reflejar la adenda foliada
            geclisa_sync_res = None
            if c_data.get("geclisa_hc_id") or c_data.get("geclisa_sync_status") == "SYNCED":
                try:
                    geclisa_sync_res = HistoriaOftalmoService.sincronizar_con_geclisa(consulta_id, usuario_actual=user_payload)
                except Exception as gec_sync_err:
                    logger.warning(f"Aviso al re-sincronizar adenda con Geclisa para consulta {consulta_id}: {gec_sync_err}")

            # Registrar audit log
            HistoriaOftalmoService.registrar_audit_log(
                paciente_id=paciente_id,
                entidad="ENMIENDA",
                entidad_id=saved_enmienda.get("id"),
                accion="AMEND",
                usuario_id=user_id,
                usuario_nombre=prof_nombre,
                ip_address=ip_address,
                user_agent=user_agent,
                detalles={
                    "consulta_id": consulta_id,
                    "motivo_enmienda": motivo_enmienda,
                    "signature_sha256": enm_sha256,
                    "geclisa_resync": bool(geclisa_sync_res and geclisa_sync_res.get("success"))
                }
            )

            return {"success": True, "enmienda": saved_enmienda, "geclisa_sync": geclisa_sync_res}
        except Exception as e:
            logger.error(f"Error agregando enmienda a consulta {consulta_id}: {e}")
            raise

    @staticmethod
    def get_enmiendas(consulta_id: str) -> Dict[str, Any]:
        """Obtiene las adendas/enmiendas foliadas cronológicas de una consulta."""
        try:
            res = supabase.table("consultas_oftalmo_enmiendas").select("*").eq("consulta_id", consulta_id).order("created_at", desc=False).execute()
            return {"success": True, "enmiendas": res.data or []}
        except Exception as e:
            logger.error(f"Error obteniendo enmiendas para consulta {consulta_id}: {e}")
            raise

    @staticmethod
    def get_audit_logs(paciente_id: str, limit: int = 50) -> Dict[str, Any]:
        """Obtiene el historial de auditoría de HCE para un paciente (Ley 25.326)."""
        try:
            res = supabase.table("hce_audit_logs").select("*").eq("paciente_id", paciente_id).order("created_at", desc=True).limit(limit).execute()
            return {"success": True, "logs": res.data or []}
        except Exception as e:
            logger.error(f"Error obteniendo audit logs para paciente {paciente_id}: {e}")
            raise

    # ====================================================================
    # FASE 3: CONECTORES TRANSACCIONALES WHATSAPP, WORKLIST Y LINKS EFÍMEROS
    # ====================================================================

    @staticmethod
    async def despachar_resumen_whatsapp(
        paciente_id: str,
        consulta_id: str,
        texto_mensaje: str,
        user_payload: Optional[Dict[str, Any]] = None,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Despacha el resumen/epicrisis de la consulta médica al WhatsApp del paciente
        vía Meta WhatsApp Cloud API. Si la ventana de 24h está cerrada, despacha
        automáticamente mediante la plantilla oficial 'comunicacion_asistencial_paciente_v1'.
        """
        import re
        try:
            # 1. Obtener datos del paciente
            p_res = supabase.table("pacientes").select("id, nombre, telefono, dni").eq("id", paciente_id).limit(1).execute()
            if not p_res.data:
                raise ValueError(f"Paciente {paciente_id} no encontrado.")
            pac = p_res.data[0]
            telefono = pac.get("telefono")
            if not telefono:
                raise ValueError("El paciente no tiene un número de celular configurado.")

            user_id = user_payload.get("sub") or user_payload.get("id") if user_payload else None
            user_name = "Médico Oftalmólogo"
            if user_id:
                try:
                    u_res = supabase.table("usuarios_perfil").select("nombre_completo").eq("id", user_id).limit(1).execute()
                    if u_res.data and u_res.data[0].get("nombre_completo"):
                        user_name = u_res.data[0]["nombre_completo"]
                except Exception:
                    pass

            # 2. Verificar estado real de ventana de 24h en patient_conversations
            ventana_abierta = False
            try:
                pc_res = (
                    supabase.table("patient_conversations")
                    .select("window_expires_at")
                    .eq("paciente_id", paciente_id)
                    .order("window_expires_at", desc=True)
                    .limit(1)
                    .execute()
                )
                if pc_res.data and pc_res.data[0].get("window_expires_at"):
                    dt_exp = datetime.fromisoformat(str(pc_res.data[0]["window_expires_at"]).replace("Z", "+00:00"))
                    if dt_exp.tzinfo is None:
                        dt_exp = dt_exp.replace(tzinfo=timezone.utc)
                    ventana_abierta = dt_exp > datetime.now(timezone.utc)
            except Exception as pc_err:
                logger.warning(f"No se pudo verificar ventana 24h para {paciente_id}: {pc_err}")

            res_wa: Dict[str, Any] = {}
            modo_envio = "texto_libre_24h"
            template_usada: Optional[str] = None
            usar_plantilla = not ventana_abierta

            if ventana_abierta:
                from app.whatsapp import whatsapp_manager
                res_wa = whatsapp_manager.enviar_mensaje(
                    telefono_o_jid=telefono,
                    texto=texto_mensaje,
                    emisor="medico",
                    usuario_id=user_id,
                    usuario_nombre=user_name
                )
                err_low = str(res_wa.get("error") or "").lower()
                if res_wa.get("error") and not res_wa.get("enviado_real") and (
                    "window" in err_low or "131047" in err_low or "re-engagement" in err_low
                ):
                    usar_plantilla = True

            if usar_plantilla:
                from app.services.whatsapp_cloud.client import get_whatsapp_cloud_credentials, WhatsAppCloudClient
                from app.services.whatsapp_cloud.normalizer import normalize_to_meta_e164
                from app.services.phone_normalizer import normalize_phone_number
                from app.db import get_or_create_conversacion

                meta_phone_id, meta_token = get_whatsapp_cloud_credentials()
                if not meta_phone_id or not meta_token:
                    res_wa = {"error": "Credenciales de Meta WhatsApp Cloud API no configuradas.", "enviado_real": False}
                else:
                    tel_norm = normalize_phone_number(telefono)
                    meta_phone = normalize_to_meta_e164(tel_norm)
                    param_nombre = re.sub(r"\s+", " ", str(pac.get("nombre") or "Paciente")).strip()[:80] or "Paciente"

                    # Compactar cuerpo para parámetro {{2}} de comunicacion_asistencial_paciente_v1 (límite Meta 1024 chars, sin saltos excesivos)
                    cuerpo_limpio = str(texto_mensaje or "").strip()
                    cuerpo_limpio = re.sub(r"^Hola\s+\*?[^,\n]+\*?,\s*te compartimos el resumen de tu consulta oftalmol[oó]gica de hoy:\s*", "", cuerpo_limpio, flags=re.IGNORECASE)
                    cuerpo_limpio = re.sub(r"Ante cualquier duda o molestia, estamos a tu disposici[oó]n\..*$", "", cuerpo_limpio, flags=re.IGNORECASE | re.DOTALL)
                    cuerpo_limpio = re.sub(r"[\r\n\t]+", " | ", cuerpo_limpio)
                    cuerpo_limpio = re.sub(r"\s{2,}", " ", cuerpo_limpio).strip(" |")
                    if len(cuerpo_limpio) > 950:
                        cuerpo_limpio = cuerpo_limpio[:947].rstrip() + "..."
                    if not cuerpo_limpio:
                        cuerpo_limpio = "Resumen de tu consulta oftalmológica de hoy disponible."

                    template_usada = "comunicacion_asistencial_paciente_v1"
                    modo_envio = "plantilla_meta"
                    wa_client = WhatsAppCloudClient(phone_number_id=meta_phone_id, access_token=meta_token)
                    try:
                        tpl_res = await wa_client.send_template(
                            to_phone=meta_phone,
                            template_name=template_usada,
                            language_code="es_AR",
                            components=[{
                                "type": "body",
                                "parameters": [
                                    {"type": "text", "text": param_nombre},
                                    {"type": "text", "text": cuerpo_limpio},
                                ],
                            }],
                        )
                        wamid_tpl = tpl_res.get("wamid") or ""
                        res_wa = {"wamid": wamid_tpl, "enviado_real": True}

                        # Persistir mensaje en historial CRM + auditoría
                        contenido_guardado = (
                            f"[PLANTILLA OFICIAL: {template_usada}]\n"
                            f"Hola {param_nombre}, le escribimos desde el centro de atención médica de Centrovisión "
                            f"en relación a su gestión de asesoramiento:\n\n{cuerpo_limpio}"
                        )
                        if wamid_tpl:
                            try:
                                from app.services.whatsapp_cloud.worker import record_outbound_audit_message
                                await record_outbound_audit_message(
                                    wamid=wamid_tpl,
                                    to_phone=meta_phone,
                                    message_type="template",
                                    content_text=contenido_guardado,
                                    payload={"to": meta_phone, "template": template_usada, "origen": "hce_resumen", "wamid": wamid_tpl},
                                )
                            except Exception:
                                pass

                        try:
                            conv = get_or_create_conversacion(paciente_id)
                            if conv and conv.get("id"):
                                conv_id = conv["id"]
                                now_msg = datetime.now(timezone.utc).isoformat()
                                supabase.table("mensajes").insert({
                                    "conversacion_id": conv_id,
                                    "emisor": "medico",
                                    "contenido": contenido_guardado,
                                    "whatsapp_message_id": wamid_tpl or None,
                                    "metadata_json": {
                                        "origen": "hce_resumen",
                                        "tipo": "template",
                                        "template_name": template_usada,
                                        "provider": "meta_cloud_api",
                                        "wamid": wamid_tpl,
                                        "whatsapp_message_id": wamid_tpl,
                                        "delivery_status": "enviado",
                                        "operador_id": user_id,
                                        "operador_nombre": user_name,
                                    },
                                }).execute()
                                supabase.table("conversaciones").update({
                                    "ultimo_mensaje": contenido_guardado[:240],
                                    "ultimo_mensaje_at": now_msg,
                                    "updated_at": now_msg,
                                }).eq("id", conv_id).execute()
                        except Exception as msg_err:
                            logger.warning(f"No se pudo guardar plantilla de resumen en chat CRM: {msg_err}")
                    except Exception as tpl_err:
                        logger.error(f"Error enviando plantilla {template_usada} para resumen HCE: {tpl_err}")
                        res_wa = {"error": str(tpl_err), "enviado_real": False}
                    finally:
                        await wa_client.close()

            wamid = res_wa.get("wamid") or res_wa.get("id") or ""
            error_wa = res_wa.get("error")

            # 3. Registrar timestamp en la consulta
            now_iso = datetime.now(timezone.utc).isoformat()
            supabase.table("consultas_oftalmo").update({
                "resumen_enviado_at": now_iso
            }).eq("id", consulta_id).execute()

            # 4. Programar Triggers de Seguimiento Clínico si aplica
            try:
                c_res = supabase.table("consultas_oftalmo").select("tipo, datos_postop, conducta").eq("id", consulta_id).limit(1).execute()
                if c_res.data:
                    c_data = c_res.data[0]
                    tipo = c_data.get("tipo")
                    datos_postop = c_data.get("datos_postop") or {}
                    conducta = c_data.get("conducta") or {}
                    
                    # Si es postop o tiene cirugía programada, programar seguimiento a las 24 hs
                    if tipo == "postop" or datos_postop.get("fecha_cx") or conducta.get("plan_cx"):
                        fecha_24h = (datetime.now(timezone.utc) + timedelta(hours=24)).isoformat()
                        supabase.table("hce_scheduled_triggers").insert({
                            "paciente_id": paciente_id,
                            "consulta_id": consulta_id,
                            "tipo_trigger": "CONTROL_POSTOP_24H",
                            "fecha_programada": fecha_24h,
                            "estado": "PENDING",
                            "payload_mensaje": {
                                "tipo": "postop_24h",
                                "paciente_nombre": pac.get("nombre"),
                                "telefono": telefono
                            }
                        }).execute()
            except Exception as trig_err:
                logger.warning(f"Aviso programando triggers automáticos: {trig_err}")

            # 5. Registrar en audit log
            HistoriaOftalmoService.registrar_audit_log(
                paciente_id=paciente_id,
                entidad="CONSULTA",
                entidad_id=consulta_id,
                accion="SHARE_WA",
                usuario_id=user_id,
                usuario_nombre=user_name,
                ip_address=ip_address,
                user_agent=user_agent,
                detalles={
                    "telefono": telefono,
                    "wamid": wamid,
                    "error": error_wa,
                    "enviado_real": res_wa.get("enviado_real", True)
                }
            )

            if error_wa and not res_wa.get("enviado_real", False):
                return {
                    "success": False,
                    "error": error_wa,
                    "telefono": telefono,
                    "requiere_wa_me": "window" in str(error_wa).lower() or "template" in str(error_wa).lower()
                }

            return {
                "success": True,
                "wamid": wamid,
                "telefono": telefono,
                "resumen_enviado_at": now_iso,
                "modo_envio": modo_envio,
                "template_name": template_usada,
            }
        except Exception as e:
            logger.error(f"Error despachando resumen WhatsApp para paciente {paciente_id}: {e}")
            raise

    @staticmethod
    def crear_token_descarga_estudio(
        estudio_id: str,
        ttl_horas: int = 72,
        user_payload: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """
        Genera un token efímero seguro (con TTL) para descarga de estudios médicos según Ley 25.326.
        Requiere validación de factor DNI para acceso del paciente sin login.
        """
        try:
            est_res = supabase.table("estudios_oftalmo").select("*").eq("id", estudio_id).limit(1).execute()
            if not est_res.data:
                raise ValueError(f"Estudio {estudio_id} no encontrado.")
            est = est_res.data[0]
            paciente_id = est.get("paciente_id")
            if not paciente_id:
                raise ValueError("El estudio no tiene un paciente asociado.")

            # Obtener últimos 4 dígitos de DNI del paciente (o últimos 4 dígitos del teléfono si carece de DNI)
            p_res = supabase.table("pacientes").select("id, dni, nombre, telefono").eq("id", paciente_id).limit(1).execute()
            p_row = p_res.data[0] if p_res.data else {}
            dni_raw = str(p_row.get("dni") or est.get("dni_paciente") or "")
            dni_digits = "".join(filter(str.isdigit, dni_raw))
            tel_raw = str(p_row.get("telefono") or est.get("telefono_destino") or "")
            tel_digits = "".join(filter(str.isdigit, tel_raw))

            if len(dni_digits) >= 4:
                dni_last4 = dni_digits[-4:]
                dni_last4_hint = " últimos 4 dígitos de su DNI"
            elif len(tel_digits) >= 4:
                dni_last4 = tel_digits[-4:]
                dni_last4_hint = " últimos 4 dígitos de su teléfono celular (sin DNI registrado)"
            else:
                dni_last4 = "1234"
                dni_last4_hint = " código temporal 1234 (sin DNI ni teléfono registrado)"

            token_hash = secrets.token_urlsafe(32)
            now = datetime.now(timezone.utc)
            expires_at = (now + timedelta(hours=ttl_horas)).isoformat()

            share_item = {
                "token_hash": token_hash,
                "paciente_id": paciente_id,
                "estudio_id": estudio_id,
                "consulta_id": est.get("consulta_id"),
                "archivo_url": est.get("archivo_url") or "",
                "archivo_nombre": est.get("archivo_nombre") or est.get("nombre_archivo") or "informe_estudio.pdf",
                "mime_type": est.get("mime_type") or "application/pdf",
                "dni_last4": dni_last4,
                "expires_at": expires_at,
                "accesos_count": 0,
                "max_accesos": 10,
                "created_at": "now()"
            }
            ins_res = supabase.table("hce_document_share_tokens").insert(share_item).execute()

            return {
                "success": True,
                "token": token_hash,
                "expires_at": expires_at,
                "dni_last4": dni_last4,
                "dni_last4_hint": dni_last4_hint.strip(),
                "archivo_nombre": share_item["archivo_nombre"],
                "paciente_nombre": p_row.get("nombre") or "",
                "telefono": p_row.get("telefono") or ""
            }
        except Exception as e:
            logger.error(f"Error creando token de descarga de estudio {estudio_id}: {e}")
            raise

    @staticmethod
    def validar_y_obtener_estudio_token(token_hash: str, dni_last4_input: Optional[str] = None) -> Dict[str, Any]:
        """
        Valida el token efímero y el 2do factor (últimos 4 dígitos del DNI).
        """
        try:
            tok_res = supabase.table("hce_document_share_tokens").select("*").eq("token_hash", token_hash).limit(1).execute()
            if not tok_res.data:
                raise ValueError("El enlace de descarga es inválido o ha sido revocado.")

            token_data = tok_res.data[0]
            expires_at_str = token_data.get("expires_at")
            if expires_at_str:
                exp_dt = datetime.fromisoformat(expires_at_str.replace("Z", "+00:00"))
                if datetime.now(timezone.utc) > exp_dt:
                    raise ValueError("El enlace seguro ha expirado por motivos de privacidad (Ley 25.326). Solicite uno nuevo a la clínica.")

            if token_data.get("accesos_count", 0) >= token_data.get("max_accesos", 10):
                raise ValueError("Se ha alcanzado el límite máximo de descargas para este enlace.")

            # Validación de DNI de 4 dígitos
            if dni_last4_input:
                clean_in = "".join(filter(str.isdigit, str(dni_last4_input)))[-4:]
                if clean_in != token_data.get("dni_last4"):
                    raise ValueError("Los últimos 4 dígitos del DNI ingresados no son correctos.")

            # Registrar acceso
            supabase.table("hce_document_share_tokens").update({
                "accesos_count": token_data.get("accesos_count", 0) + 1,
                "ultimo_acceso_at": "now()"
            }).eq("id", token_data["id"]).execute()

            return {
                "success": True,
                "archivo_url": token_data["archivo_url"],
                "archivo_nombre": token_data["archivo_nombre"],
                "mime_type": token_data["mime_type"],
                "paciente_id": token_data["paciente_id"]
            }
        except Exception as e:
            logger.error(f"Error validando token de descarga {token_hash}: {e}")
            raise

    @staticmethod
    def get_worklist_estudios(estado: str = "PENDIENTE", limit: int = 50) -> Dict[str, Any]:
        """
        Obtiene la lista de trabajo (Worklist) de estudios complementarios solicitados en consultorio
        para los técnicos de diagnóstico.
        """
        try:
            q = supabase.table("pedidos_estudios_oftalmo").select("*, pacientes(id, nombre, dni, telefono, obra_social, plan_cobertura)")
            if estado and estado != "TODOS":
                q = q.eq("estado", estado)
            res = q.order("fecha", desc=True).order("created_at", desc=True).limit(limit).execute()
            return {"success": True, "pedidos": res.data or []}
        except Exception as e:
            logger.error(f"Error obteniendo worklist de estudios: {e}")
            raise

    @staticmethod
    def completar_pedido_worklist(
        pedido_id: str,
        estudio_id: str,
        user_payload: Optional[Dict[str, Any]] = None,
        notificar_whatsapp: bool = True
    ) -> Dict[str, Any]:
        """
        Marca un pedido de estudio como COMPLETADO en la Worklist del técnico,
        lo vincula al estudio digitalizado y opcionalmente notifica al paciente con link efímero.
        """
        try:
            user_id = user_payload.get("sub") or user_payload.get("id") if user_payload else None
            user_name = "Técnico de Estudios"
            if user_id:
                try:
                    u_res = supabase.table("usuarios_perfil").select("nombre_completo").eq("id", user_id).limit(1).execute()
                    if u_res.data and u_res.data[0].get("nombre_completo"):
                        user_name = u_res.data[0]["nombre_completo"]
                except Exception:
                    pass

            now_iso = datetime.now(timezone.utc).isoformat()
            upd = {
                "estado": "COMPLETADO",
                "estudio_oftalmo_id": estudio_id,
                "completado_at": now_iso,
                "tecnico_usuario_id": user_id,
                "tecnico_nombre": user_name
            }
            res = supabase.table("pedidos_estudios_oftalmo").update(upd).eq("id", pedido_id).execute()
            pedido = res.data[0] if res.data else upd

            # Si se solicita notificación por WhatsApp
            notif_res = {}
            if notificar_whatsapp and pedido.get("paciente_id"):
                try:
                    tok_data = HistoriaOftalmoService.crear_token_descarga_estudio(estudio_id=estudio_id, ttl_horas=72)
                    tel = tok_data.get("telefono")
                    if tel:
                        p_nom = tok_data.get("paciente_nombre") or "Paciente"
                        doc_nom = tok_data.get("archivo_nombre") or "informe de estudio"
                        token = tok_data.get("token")
                        base_url = (
                            os.getenv("FRONTEND_URL")
                            or os.getenv("NEXT_PUBLIC_API_URL")
                            or "https://crm-agentico-nube.vercel.app"
                        ).rstrip("/")
                        msg = (
                            f"Hola *{p_nom}*, tu estudio oftalmológico (*{doc_nom}*) ya se encuentra disponible.\n\n"
                            f"Puedes acceder al informe seguro en el siguiente enlace:\n"
                            f"{base_url}/api/oftalmo/estudios/descargar/{token}\n\n"
                            f"*(Por tu seguridad, el sistema te solicitará los últimos 4 dígitos de tu DNI para validar tu identidad - Enlace válido por 72 hs).*"
                        )
                        from app.whatsapp import whatsapp_manager
                        notif_res = whatsapp_manager.enviar_mensaje(telefono_o_jid=tel, texto=msg, emisor="tecnico")
                except Exception as ex_notif:
                    logger.warning(f"Aviso notificando al paciente sobre estudio completado: {ex_notif}")

            return {"success": True, "pedido": pedido, "notificacion": notif_res}
        except Exception as e:
            logger.error(f"Error completando pedido worklist {pedido_id}: {e}")
            raise

    @staticmethod
    def get_mensajes_hce(paciente_id: str) -> List[Dict[str, Any]]:
        """
        Obtiene los mensajes del paciente donde se identifiquen comunicaciones clínicas de la HCE:
        - Conversaciones vinculadas a paciente_id o a su teléfono.
        - Filtra mensajes donde metadata_json->>'origen' = 'hce', o 'modulo' = 'historia_oftalmo',
          o tipo_comunicacion no nulo, o enviados por médico/plantilla asistencial clínica/estudios.
        - Retorna lista cronológica (antiguos a recientes) normalizada para el frontend.
        """
        try:
            if not supabase:
                return []

            # 1. Obtener datos del paciente (para tener también su teléfono)
            p_res = supabase.table("pacientes").select("id, nombre, telefono").eq("id", paciente_id).limit(1).execute()
            telefono_pac = None
            if p_res.data:
                telefono_pac = p_res.data[0].get("telefono")

            # 2. Buscar IDs de conversaciones vinculadas
            conv_ids = set()
            c_res = supabase.table("conversaciones").select("id").eq("paciente_id", paciente_id).execute()
            if c_res.data:
                for c in c_res.data:
                    if c.get("id"):
                        conv_ids.add(c["id"])

            if telefono_pac:
                try:
                    from app.services.phone_normalizer import normalize_phone_number
                    norm_tel = normalize_phone_number(telefono_pac)
                    if norm_tel:
                        ct_res = supabase.table("conversaciones").select("id").eq("telefono", norm_tel).execute()
                        if ct_res.data:
                            for c in ct_res.data:
                                if c.get("id"):
                                    conv_ids.add(c["id"])
                except Exception as ex_t:
                    logger.debug(f"Aviso buscando conversación por teléfono de paciente {paciente_id}: {ex_t}")

            if not conv_ids:
                return []

            # 3. Consultar mensajes de las conversaciones encontradas con filtro PostgREST HCE/Línea 2
            m_res = (
                supabase.table("mensajes")
                .select("*")
                .in_("conversacion_id", list(conv_ids))
                .or_(
                    "linea.eq.linea_2,"
                    "metadata_json->>line.eq.estudios,"
                    "metadata_json->>origen.eq.hce,"
                    "metadata_json->>modulo.eq.historia_oftalmo,"
                    "metadata_json->>linea_emision.in.(estudios_informativa,estudios),"
                    "metadata_json->>tipo_comunicacion.not.is.null"
                )
                .order("created_at", desc=False)
                .limit(300)
                .execute()
            )
            if not m_res.data:
                return []

            mensajes_hce = []
            for msg in m_res.data:
                meta = msg.get("metadata_json") or {}
                if not isinstance(meta, dict):
                    meta = {}

                origen = meta.get("origen")
                modulo = meta.get("modulo")
                tipo_com = meta.get("tipo_comunicacion")
                tpl_name = meta.get("template_name") or meta.get("template")
                linea = meta.get("linea_emision")
                emisor_raw = (msg.get("emisor") or "").lower()

                tiene_campos_clinicos = bool(
                    meta.get("emision_indicacion_id")
                    or meta.get("estudio_id")
                    or meta.get("receta_id")
                    or meta.get("consulta_id")
                    or meta.get("cirujano_nombre")
                    or meta.get("fecha_cirugia")
                    or meta.get("video_url")
                )

                es_hce = (
                    msg.get("linea") == "linea_2"
                    or meta.get("line") == "estudios"
                    or origen == "hce"
                    or modulo == "historia_oftalmo"
                    or tipo_com is not None
                    or linea in ["estudios_informativa", "estudios"]
                    or tpl_name == "comunicacion_asistencial_paciente_v1"
                    or "prequirurg" in str(tpl_name).lower()
                    or tiene_campos_clinicos
                    or (
                        emisor_raw in ["medico", "doctor"]
                        and (
                            linea in ["estudios_informativa", "estudios"]
                            or origen == "hce"
                            or modulo == "historia_oftalmo"
                            or tiene_campos_clinicos
                        )
                    )
                )

                if not es_hce:
                    continue

                estado = (
                    meta.get("delivery_status")
                    or meta.get("status")
                    or ("read" if meta.get("read") else ("delivered" if meta.get("delivered") else "sent"))
                )

                if not tipo_com:
                    if meta.get("consulta_id"):
                        tipo_com = "resumen_consulta"
                    elif meta.get("emision_indicacion_id"):
                        tipo_com = "indicacion_medica"
                    elif meta.get("estudio_id"):
                        tipo_com = "estudio"
                    elif meta.get("receta_id"):
                        tipo_com = "receta"
                    elif "prequirurg" in (msg.get("contenido") or "").lower() or "prequirurg" in str(tpl_name).lower():
                        tipo_com = "prequirurgico"
                    else:
                        tipo_com = "aviso_asistencial"

                # Severidad MEDIA: asegurar que tipo_comunicacion se propague también dentro de metadata_json
                meta["tipo_comunicacion"] = tipo_com

                cirujano_nom = meta.get("cirujano_nombre") or meta.get("medico_nombre")
                medico_nom = (
                    meta.get("medico_nombre")
                    or cirujano_nom
                    or meta.get("operador_nombre")
                    or ("Médico Oftalmólogo" if emisor_raw in ["medico", "doctor"] else "Centrovisión Asistencial")
                )
                if not cirujano_nom and emisor_raw in ["medico", "doctor"]:
                    cirujano_nom = medico_nom

                meta["medico_nombre"] = medico_nom
                meta["cirujano_nombre"] = cirujano_nom

                item = {
                    "id": str(msg.get("id")),
                    "fecha": msg.get("created_at"),
                    "created_at": msg.get("created_at"),
                    "emisor": "medico" if emisor_raw in ["medico", "doctor", "operador"] else emisor_raw,
                    "contenido": msg.get("contenido") or "",
                    "estado": estado,
                    "delivery_status": estado,
                    "tipo_comunicacion": tipo_com,
                    "medico_nombre": medico_nom,
                    "medico_usuario_id": meta.get("medico_usuario_id") or meta.get("operador_id"),
                    "linea_emision": linea or "estudios_informativa",
                    "wamid": msg.get("whatsapp_message_id") or meta.get("wamid"),
                    "video_url": meta.get("video_url"),
                    "cirujano_nombre": cirujano_nom,
                    "fecha_cirugia": meta.get("fecha_cirugia"),
                    "template_name": tpl_name,
                    "metadata_json": meta
                }
                mensajes_hce.append(item)

            return mensajes_hce
        except Exception as e:
            logger.error(f"Error obteniendo mensajes HCE de paciente {paciente_id}: {e}")
            raise

    @staticmethod
    async def despachar_comunicacion_hce(
        paciente_id: str,
        tipo_comunicacion: str = "aviso_asistencial",
        texto: Optional[str] = None,
        template_name: Optional[str] = None,
        components: Optional[List[Dict[str, Any]]] = None,
        texto_libre_adicional: Optional[str] = None,
        variables_personalizadas: Optional[Dict[str, str]] = None,
        video_url: Optional[str] = None,
        cirujano_nombre: Optional[str] = None,
        medico_nombre: Optional[str] = None,
        fecha_cirugia: Optional[str] = None,
        user_payload: Optional[Dict[str, Any]] = None,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Despacha una comunicación clínica asistencial desde la HCE hacia el paciente
        utilizando la Línea 2 de Estudios (Canal Transaccional Informativo no-reply).
        Soporta despacho dinámico de cualquier plantilla homologada de Meta (UTILITY) con formulario
        inteligente de variables, components oficiales de Meta y texto libre adicional para notas/consejos médicos.
        Soporta también envío directo de texto (ventana 24h) y fallback automático a plantilla oficial
        si la ventana de 24h está cerrada.
        Registra el mensaje completo en public.mensajes con metadata_json enriquecida y en hce_audit_logs.
        """
        import re
        from app.db import get_or_create_conversacion, guardar_mensaje
        from app.services.phone_normalizer import normalize_phone_number
        from app.services.whatsapp_cloud.normalizer import normalize_to_meta_e164
        from app.services.whatsapp_cloud.client import (
            WhatsAppCloudClient,
            ConversationWindowClosedError,
            MetaAPIError
        )

        try:
            # 1. Validar y obtener datos del paciente
            p_res = supabase.table("pacientes").select("id, nombre, telefono, dni").eq("id", paciente_id).limit(1).execute()
            if not p_res.data:
                raise ValueError(f"Paciente {paciente_id} no encontrado.")
            pac = p_res.data[0]
            pac_nombre = (pac.get("nombre") or "Estimado/a").strip()
            raw_telefono = pac.get("telefono")
            if not raw_telefono:
                raise ValueError("El paciente no tiene un número de celular registrado.")

            # Normalizar teléfono
            tel_norm = normalize_phone_number(raw_telefono)
            if not tel_norm:
                raise ValueError(f"Número telefónico '{raw_telefono}' inválido para WhatsApp.")
            meta_phone = normalize_to_meta_e164(tel_norm)
            if not meta_phone:
                raise ValueError(f"No se pudo convertir el teléfono '{tel_norm}' a formato internacional Meta E.164.")

            # 2. Conversación en CRM
            conv_id = None
            try:
                conv = get_or_create_conversacion(paciente_id)
                if conv:
                    conv_id = conv.get("id")
            except Exception as e_c:
                logger.warning(f"Aviso obteniendo conversación para paciente {paciente_id}: {e_c}")

            # 3. Determinar datos del profesional actuante
            profesional_nombre = cirujano_nombre or medico_nombre
            cirujano_nombre = profesional_nombre
            medico_nombre = profesional_nombre

            user_id = user_payload.get("sub") or user_payload.get("id") if user_payload else None
            user_name = cirujano_nombre or medico_nombre or "Médico Oftalmólogo"
            if user_id:
                try:
                    u_res = supabase.table("usuarios_perfil").select("nombre_completo").eq("id", user_id).limit(1).execute()
                    if u_res.data and u_res.data[0].get("nombre_completo"):
                        user_name = u_res.data[0]["nombre_completo"]
                except Exception:
                    pass

            if not cirujano_nombre:
                cirujano_nombre = user_name
            if not medico_nombre:
                medico_nombre = user_name

            # Helpers de sanitización
            def _sanitizar_texto_asistencial_meta(raw_text: str, max_chars: int = 950) -> str:
                if not raw_text:
                    return ""
                t = str(raw_text).replace("\r\n", "\n").replace("\r", "\n").replace("\t", " ")
                t = re.sub(r"\n{3,}", "\n\n", t)
                t = re.sub(r" {4,}", " ", t)
                return t.strip()[:max_chars]

            def _sanitizar_parametro_lineal(val: Optional[str], default: str = "", max_chars: int = 120) -> str:
                s = str(val if val is not None else default).strip()
                s = re.sub(r"[\r\n\t]+", " ", s)
                s = re.sub(r" {2,}", " ", s)
                return s.strip()[:max_chars]

            # Parámetros sanitizados base
            pac_nom_param = _sanitizar_parametro_lineal(pac_nombre.title(), default="Estimado/a", max_chars=60)
            cirujano_param = _sanitizar_parametro_lineal(cirujano_nombre or user_name, default="Médico Oftalmólogo", max_chars=60)
            fecha_param = _sanitizar_parametro_lineal(fecha_cirugia, default="a coordinar", max_chars=30)
            video_param = _sanitizar_parametro_lineal(video_url, default="https://centrovision.com.ar", max_chars=200)

            # 4. Inicializar WhatsAppCloudClient en Línea 2 (Estudios / Transaccional Informativa) — Fail-Closed
            wa_client = WhatsAppCloudClient(line="estudios")
            linea_usada = "estudios_informativa"
            if not wa_client.phone_number_id:
                raise ValueError("Línea 2 de WhatsApp (Estudios) no configurada.")

            wamid = None
            used_template = template_name
            modo_envio = "texto_libre"
            final_components: List[Dict[str, Any]] = []
            tpl_row: Optional[Dict[str, Any]] = None

            es_caso_prequirurgico = (
                tipo_comunicacion in ["prequirurgico", "prequirurgico_video"]
                or template_name in ["indicaciones_prequirurgicas_video_v1", "prequirurgico_video_indicaciones_v1"]
                or (texto and "prequirurg" in str(texto).lower())
            )

            try:
                # -------------------------------------------------------------
                # CASO 1: Despacho de Plantilla Oficial de Meta (Homologada HCE)
                # -------------------------------------------------------------
                if template_name:
                    modo_envio = "plantilla_hce"
                    used_template = template_name

                    # Consultar metadatos y mappings de la plantilla en BD
                    try:
                        tpl_res = supabase.table("whatsapp_templates").select("*").eq("name", template_name).limit(1).execute()
                        if tpl_res.data and len(tpl_res.data) > 0:
                            tpl_row = tpl_res.data[0]
                    except Exception as ex_t:
                        logger.debug(f"[HCE WhatsApp] Aviso consultando plantilla '{template_name}': {ex_t}")

                    mappings = (tpl_row.get("variable_mappings") if tpl_row else {}) or {}
                    body_text_tpl = (tpl_row.get("body_text") if tpl_row else "") or ""
                    vars_dict = dict(variables_personalizadas or {})

                    # Inyectar texto libre adicional / observaciones en plantillas asistenciales específicas
                    clean_tl = (texto_libre_adicional or "").strip()
                    txt_efectivo = clean_tl or (texto or "").strip()

                    if txt_efectivo:
                        if template_name == "prequirurgico_video_indicaciones_v1":
                            vars_dict["4"] = txt_efectivo
                            vars_dict["observaciones_texto_libre"] = txt_efectivo
                        elif template_name == "recordatorio_cirugia_preparacion_v1":
                            cur_v5 = vars_dict.get("5") or vars_dict.get("preparacion_texto") or ""
                            if cur_v5 and txt_efectivo not in cur_v5:
                                vars_dict["5"] = f"{cur_v5} - Consejos: {txt_efectivo}"
                                vars_dict["preparacion_texto"] = vars_dict["5"]
                            elif not cur_v5:
                                vars_dict["5"] = txt_efectivo
                                vars_dict["preparacion_texto"] = txt_efectivo
                        elif template_name == "comunicacion_asistencial_paciente_v1":
                            cur_v2 = vars_dict.get("2") or vars_dict.get("mensaje_asistencial") or ""
                            if cur_v2 and txt_efectivo not in cur_v2:
                                vars_dict["2"] = f"{cur_v2}\n{txt_efectivo}"
                                vars_dict["mensaje_asistencial"] = vars_dict["2"]
                            elif not cur_v2:
                                vars_dict["2"] = txt_efectivo
                                vars_dict["mensaje_asistencial"] = vars_dict["2"]
                        else:
                            # Mapear a variable libre si existe
                            for k, v in mappings.items():
                                if v in ("preparacion_texto", "mensaje_asistencial", "texto_libre", "notas_adicionales", "consejos", "observaciones_texto_libre"):
                                    cur_val = vars_dict.get(k) or ""
                                    if cur_val and txt_efectivo not in cur_val:
                                        vars_dict[k] = f"{cur_val} • {txt_efectivo}"
                                    else:
                                        vars_dict[k] = txt_efectivo
                                    break

                    # Resolver componentes
                    if components and len(components) > 0:
                        for comp in components:
                            c_dict = dict(comp)
                            if c_dict.get("type", "").lower() == "body" and "parameters" in c_dict:
                                params = list(c_dict["parameters"])
                                if template_name == "prequirurgico_video_indicaciones_v1":
                                    while len(params) < 4:
                                        params.append({"type": "text", "text": ""})
                                    p1_txt = str(params[0].get("text") or "").strip()
                                    if not p1_txt or p1_txt.startswith("{{"):
                                        params[0]["text"] = pac_nom_param
                                    p2_txt = str(params[1].get("text") or "").strip()
                                    if not p2_txt or p2_txt.startswith("{{"):
                                        params[1]["text"] = cirujano_param
                                    p3_txt = str(params[2].get("text") or "").strip()
                                    if not p3_txt or p3_txt.startswith("{{"):
                                        params[2]["text"] = video_param
                                    p4_txt = str(params[3].get("text") or "").strip()
                                    if not p4_txt or p4_txt.startswith("{{"):
                                        params[3]["text"] = _sanitizar_texto_asistencial_meta(txt_efectivo or "Para mañana: Venir con acompañante y ropa cómoda. Esta noche cená tranquilo/a y dormí bien.", max_chars=950)
                                    else:
                                        params[3]["text"] = _sanitizar_texto_asistencial_meta(p4_txt, max_chars=950)
                                elif clean_tl:
                                    if template_name == "recordatorio_cirugia_preparacion_v1":
                                        while len(params) < 5:
                                            params.append({"type": "text", "text": ""})
                                        p5_txt = str(params[4].get("text") or "").strip()
                                        if p5_txt and clean_tl not in p5_txt:
                                            params[4]["text"] = f"{p5_txt} - Consejos: {clean_tl}"
                                        elif not p5_txt:
                                            params[4]["text"] = clean_tl
                                    elif template_name == "comunicacion_asistencial_paciente_v1":
                                        while len(params) < 2:
                                            params.append({"type": "text", "text": ""})
                                        p2_txt = str(params[1].get("text") or "").strip()
                                        if p2_txt and clean_tl not in p2_txt:
                                            params[1]["text"] = f"{p2_txt}\n{clean_tl}"
                                        elif not p2_txt:
                                            params[1]["text"] = clean_tl or texto or ""
                                c_dict["parameters"] = params
                            final_components.append(c_dict)
                    else:
                        # Construir components dinámicamente a partir de variables detectadas
                        detected_vars = sorted(list(set(re.findall(r"\{\{(\d+)\}\}", body_text_tpl))), key=lambda x: int(x))
                        if not detected_vars and template_name in ("indicaciones_prequirurgicas_video_v1", "prequirurgico_video_indicaciones_v1"):
                            detected_vars = ["1", "2", "3", "4"]
                        elif not detected_vars and template_name == "comunicacion_asistencial_paciente_v1":
                            detected_vars = ["1", "2"]

                        body_params = []
                        for v_idx in detected_vars:
                            mapped_field = mappings.get(v_idx, "")
                            val = vars_dict.get(v_idx) or (vars_dict.get(mapped_field) if mapped_field else None)

                            if not val:
                                if mapped_field == "paciente_nombre" or v_idx == "1":
                                    val = pac_nom_param
                                elif mapped_field in ("medico_nombre", "cirujano_nombre") or (template_name == "prequirurgico_video_indicaciones_v1" and v_idx == "2"):
                                    val = cirujano_param
                                elif mapped_field in ("turno_fecha", "fecha_cirugia"):
                                    val = fecha_param
                                elif mapped_field == "turno_hora":
                                    val = "09:00"
                                elif mapped_field == "practica_nombre":
                                    val = "Consulta Oftalmológica"
                                elif mapped_field == "enlace_consentimiento":
                                    val = "https://centrovision.com.ar"
                                elif mapped_field == "preparacion_texto":
                                    val = clean_tl or "Concurrir con 6 horas de ayuno y acompañante."
                                elif mapped_field == "mensaje_asistencial":
                                    val = clean_tl or texto or "Indicaciones asistenciales del profesional."
                                elif mapped_field in ("video_url", "enlace_video") or (template_name == "prequirurgico_video_indicaciones_v1" and v_idx == "3"):
                                    val = video_param
                                elif mapped_field in ("observaciones_texto_libre", "observaciones") or (template_name == "prequirurgico_video_indicaciones_v1" and v_idx == "4"):
                                    val = txt_efectivo or "Para mañana: Venir con acompañante y ropa cómoda. Esta noche cená tranquilo/a y dormí bien."
                                else:
                                    val = txt_efectivo if (v_idx == detected_vars[-1] and txt_efectivo) else f"Dato {v_idx}"

                            if mapped_field in ("preparacion_texto", "mensaje_asistencial", "observaciones_texto_libre", "observaciones") or (template_name == "prequirurgico_video_indicaciones_v1" and v_idx == "4"):
                                clean_p = _sanitizar_texto_asistencial_meta(str(val), max_chars=950)
                            else:
                                clean_p = _sanitizar_parametro_lineal(str(val), default="", max_chars=120)
                            body_params.append({"type": "text", "text": clean_p})

                        final_components.append({
                            "type": "body",
                            "parameters": body_params
                        })

                    # Despacho oficial por Meta Graph API
                    res_meta = await wa_client.send_template(
                        to_phone=meta_phone,
                        template_name=used_template,
                        language_code="es_AR",
                        components=final_components
                    )
                    wamid = res_meta.get("wamid")

                    # Si se proveyó texto libre adicional y la plantilla no tenía slot para contenerlo,
                    # intentar despacho coordinado dentro de la ventana de conversación si está activa
                    if clean_tl:
                        ya_inyectado = (
                            (template_name in ("recordatorio_cirugia_preparacion_v1", "comunicacion_asistencial_paciente_v1", "prequirurgico_video_indicaciones_v1"))
                            or any(clean_tl in str(p.get("text", "")) for c in final_components for p in c.get("parameters", []))
                        )
                        if not ya_inyectado:
                            try:
                                await wa_client.send_free_text(
                                    to_phone=meta_phone,
                                    text=f"📌 *Información y Consejos Adicionales:*\n{clean_tl}"
                                )
                            except Exception as ex_free:
                                logger.info(f"[HCE WhatsApp] Texto libre adicional coordinado no enviado (ventana de 24h no activa): {ex_free}")

                # -------------------------------------------------------------
                # CASO 2: Despacho de Texto Libre (Ventana 24h) + Fallback
                # -------------------------------------------------------------
                else:
                    try:
                        res_free = await wa_client.send_free_text(
                            to_phone=meta_phone,
                            text=texto or "",
                            preview_url=bool(video_url or (texto and "http" in texto))
                        )
                        wamid = res_free.get("wamid")
                        modo_envio = "texto_libre_24h"
                    except ConversationWindowClosedError:
                        if es_caso_prequirurgico:
                            logger.info(f"[HCE WhatsApp] Ventana de 24h cerrada para {meta_phone}. Activando plantilla prequirúrgica homologada 'prequirurgico_video_indicaciones_v1'...")
                            modo_envio = "fallback_plantilla_prequirurgica_24h"
                            used_template = "prequirurgico_video_indicaciones_v1"
                            fb_comp = [
                                {
                                    "type": "body",
                                    "parameters": [
                                        {"type": "text", "text": pac_nom_param},
                                        {"type": "text", "text": cirujano_param},
                                        {"type": "text", "text": video_param},
                                        {"type": "text", "text": _sanitizar_texto_asistencial_meta(texto or clean_tl or "Para mañana: Venir con acompañante y ropa cómoda. Esta noche cená tranquilo/a y dormí bien.", max_chars=950)}
                                    ]
                                }
                            ]
                            try:
                                res_tpl = await wa_client.send_template(
                                    to_phone=meta_phone,
                                    template_name=used_template,
                                    language_code="es_AR",
                                    components=fb_comp
                                )
                                wamid = res_tpl.get("wamid")
                            except Exception as ex_fb_1:
                                logger.warning(f"[HCE WhatsApp] Fallback primario '{used_template}' falló: {ex_fb_1}. Intentando fallback alternativo...")
                                used_template = "indicaciones_prequirurgicas_video_v1"
                                fb_comp_alt = [
                                    {
                                        "type": "body",
                                        "parameters": [
                                            {"type": "text", "text": pac_nom_param},
                                            {"type": "text", "text": cirujano_param},
                                            {"type": "text", "text": fecha_param},
                                            {"type": "text", "text": video_param}
                                        ]
                                    }
                                ]
                                res_tpl = await wa_client.send_template(
                                    to_phone=meta_phone,
                                    template_name=used_template,
                                    language_code="es_AR",
                                    components=fb_comp_alt
                                )
                                wamid = res_tpl.get("wamid")
                        else:
                            logger.info(f"[HCE WhatsApp] Ventana de 24h cerrada para {meta_phone}. Activando fallback a 'comunicacion_asistencial_paciente_v1'...")
                            modo_envio = "fallback_plantilla_24h"
                            used_template = "comunicacion_asistencial_paciente_v1"
                            fb_comp = [
                                {
                                    "type": "body",
                                    "parameters": [
                                        {"type": "text", "text": pac_nom_param},
                                        {"type": "text", "text": _sanitizar_texto_asistencial_meta(texto or "", max_chars=950)}
                                    ]
                                }
                            ]
                            res_tpl = await wa_client.send_template(
                                to_phone=meta_phone,
                                template_name=used_template,
                                language_code="es_AR",
                                components=fb_comp
                            )
                            wamid = res_tpl.get("wamid")

            finally:
                await wa_client.close()

            # 5. Renderizar contenido textual final completo para guardar en public.mensajes
            contenido_mensaje_final = texto or ""
            if used_template and tpl_row and tpl_row.get("body_text"):
                contenido_mensaje_final = tpl_row["body_text"]
                b_params = []
                for comp in (final_components if final_components else components or []):
                    if comp.get("type", "").lower() == "body":
                        b_params = [p.get("text", "") for p in comp.get("parameters", [])]
                        break
                for p_i, p_val in enumerate(b_params, start=1):
                    contenido_mensaje_final = contenido_mensaje_final.replace(f"{{{{{p_i}}}}}", str(p_val))

            if texto_libre_adicional and texto_libre_adicional not in contenido_mensaje_final:
                contenido_mensaje_final = f"{contenido_mensaje_final}\n\n📌 *Información y Consejos Adicionales:*\n{texto_libre_adicional}".strip()

            if not contenido_mensaje_final:
                contenido_mensaje_final = texto or f"Plantilla enviada: {used_template}"

            # 6. Auditar mensaje en tabla whatsapp_messages (Worker de WhatsApp Cloud)
            if wamid:
                try:
                    from app.services.whatsapp_cloud.worker import record_outbound_audit_message
                    await record_outbound_audit_message(
                        wamid=wamid,
                        to_phone=meta_phone,
                        message_type="template" if used_template else "text",
                        content_text=contenido_mensaje_final,
                        payload={
                            "to": meta_phone,
                            "tipo_comunicacion": tipo_comunicacion,
                            "template": used_template,
                            "texto_libre_adicional": texto_libre_adicional,
                            "variables": variables_personalizadas or {},
                            "video_url": video_url,
                            "cirujano_nombre": cirujano_nombre,
                            "medico_nombre": medico_nombre,
                            "wamid": wamid
                        }
                    )
                except Exception as ex_audit:
                    logger.debug(f"Aviso registrando auditoría outbound de whatsapp_messages: {ex_audit}")

            # 7. Registrar en public.mensajes vinculado a la conversación del CRM
            meta_json = {
                "origen": "hce",
                "modulo": "historia_oftalmo",
                "tipo": "template" if used_template else "text",
                "template_name": used_template,
                "texto_libre_adicional": texto_libre_adicional,
                "variables": variables_personalizadas or {},
                "medico_nombre": medico_nombre,
                "cirujano_nombre": cirujano_nombre,
                "medico_usuario_id": user_id,
                "linea_emision": linea_usada,
                "wamid": wamid,
                "tipo_comunicacion": tipo_comunicacion,
                "modo_envio": modo_envio,
                "video_url": video_url,
                "fecha_cirugia": fecha_cirugia,
                "delivery_status": "sent"
            }

            saved_msg = None
            if conv_id:
                try:
                    saved_msg = guardar_mensaje(
                        conversacion_id=conv_id,
                        emisor="operador",
                        contenido=contenido_mensaje_final,
                        whatsapp_message_id=wamid,
                        linea="linea_2",
                        metadata_json={**meta_json, "line": "estudios"},
                    )
                except Exception as ex_save:
                    logger.warning(f"Error guardando mensaje en public.mensajes: {ex_save}")

            # 8. Registrar evento médico-legal en hce_audit_logs
            HistoriaOftalmoService.registrar_audit_log(
                paciente_id=paciente_id,
                entidad="COMUNICACION_HCE",
                entidad_id=wamid or conv_id,
                accion="SEND_WHATSAPP_HCE",
                usuario_id=user_id,
                usuario_nombre=user_name,
                ip_address=ip_address,
                user_agent=user_agent,
                detalles={
                    "telefono": meta_phone,
                    "tipo_comunicacion": tipo_comunicacion,
                    "modo_envio": modo_envio,
                    "template_name": used_template,
                    "wamid": wamid,
                    "texto_libre_adicional": texto_libre_adicional,
                    "variables": variables_personalizadas or {},
                    "video_url": video_url,
                    "cirujano_nombre": cirujano_nombre,
                    "medico_nombre": medico_nombre,
                    "fecha_cirugia": fecha_cirugia,
                    "linea_emision": linea_usada
                }
            )

            return {
                "success": True,
                "wamid": wamid,
                "telefono": meta_phone,
                "tipo_comunicacion": tipo_comunicacion,
                "modo_envio": modo_envio,
                "template_usada": used_template,
                "template_name": used_template,
                "texto_libre_adicional": texto_libre_adicional,
                "variables": variables_personalizadas,
                "cirujano_nombre": cirujano_nombre,
                "medico_nombre": medico_nombre,
                "linea_emision": linea_usada,
                "mensaje_id": saved_msg.get("id") if isinstance(saved_msg, dict) else None
            }

        except ValueError:
            raise
        except MetaAPIError as me:
            logger.error(f"[HCE WhatsApp] Error de Meta API para paciente {paciente_id}: {me}")
            raise ValueError(f"Meta WhatsApp API Error [{me.code}]: {me.message}")
        except Exception as e:
            logger.error(f"[HCE WhatsApp] Error despachando comunicación HCE para paciente {paciente_id}: {e}")
            raise

        except ValueError:
            raise
        except MetaAPIError as me:
            logger.error(f"[HCE WhatsApp] Error de Meta API para paciente {paciente_id}: {me}")
            raise ValueError(f"Meta WhatsApp API Error [{me.code}]: {me.message}")
        except Exception as e:
            logger.error(f"[HCE WhatsApp] Error despachando comunicación HCE para paciente {paciente_id}: {e}")
            raise

    @staticmethod
    def get_plantillas_comunicacion() -> List[Dict[str, Any]]:
        """
        Retorna el catálogo asistencial de acciones rápidas y plantillas de comunicación para la HCE.
        """
        return [
            {
                "id": "prequirurgico_video",
                "nombre": "Recordatorio Prequirúrgico (con Video)",
                "categoria": "prequirurgico",
                "descripcion": "Indicaciones previas a cirugía con recomendaciones de ayuno, acompañamiento y enlace a video explicativo.",
                "texto_base": (
                    "🏥 *Centrovisión Oftalmología - Indicaciones Prequirúrgicas*\n\n"
                    "Estimado/a {paciente_nombre},\n"
                    "Le acercamos las pautas preparatorias para su procedimiento quirúrgico con {cirujano_nombre} programado para el día {fecha_cirugia}:\n\n"
                    "📋 *Pautas Generales:*\n"
                    "• Concurrir con 6 horas de ayuno total de sólidos y líquidos.\n"
                    "• Asistir con un adulto acompañante responsable.\n"
                    "• Ropa cómoda con botones o cierre frontal.\n"
                    "• Rostro completamente limpio, sin maquillaje, cremas ni perfume.\n"
                    "• Tomar su medicación habitual con un sorbo mínimo de agua (salvo suspensión indicada expresamente).\n\n"
                    "🎥 *Video Explicativo de la Cirugía:*\n"
                    "{video_url}\n\n"
                    "Por favor, mire atentamente el video antes de concurrir."
                ),
                "variables_requeridas": ["paciente_nombre", "cirujano_nombre", "fecha_cirugia", "video_url"],
                "video_sugerido": "https://centrovision.com.ar/videos/prequirurgico-catarata.mp4"
            },
            {
                "id": "postoperatorio_inmediato",
                "nombre": "Pautas Postoperatorias Inmediatas",
                "categoria": "postoperatorio",
                "descripcion": "Indicaciones de las primeras 24/48 horas posteriores a cirugía ocular.",
                "texto_base": (
                    "🏥 *Centrovisión Oftalmología - Pautas Postoperatorias*\n\n"
                    "Estimado/a {paciente_nombre},\n"
                    "Esperamos que se encuentre bien tras su cirugía. Le recordamos los cuidados clave para las primeras horas:\n\n"
                    "🛡️ *Cuidados Esenciales:*\n"
                    "• No frotarse ni tocarse el ojo operado bajo ninguna circunstancia.\n"
                    "• Mantener el protector ocular oclusor para dormir.\n"
                    "• Iniciar las gotas recetadas en el horario indicado respetando 5 minutos entre cada frasco.\n"
                    "• Reposo relativo (no realizar esfuerzos físicos, agacharse de golpe ni levantar peso).\n\n"
                    "Si presenta dolor intenso, disminución brusca de la visión o secreción purulenta, comuníquese de inmediato a nuestra guardia."
                ),
                "variables_requeridas": ["paciente_nombre"]
            },
            {
                "id": "video_educativo",
                "nombre": "Envío de Video Educativo",
                "categoria": "video_educativo",
                "descripcion": "Material audiovisual explicativo para comprensión de patología o tratamiento.",
                "texto_base": (
                    "👁️ *Centrovisión Oftalmología - Material Educativo*\n\n"
                    "Estimado/a {paciente_nombre},\n"
                    "El equipo médico ha preparado el siguiente video explicativo sobre su tratamiento de {procedimiento_nombre}:\n\n"
                    "🎥 {video_url}\n\n"
                    "Le recomendamos verlo detenidamente para comprender el procedimiento y evacuar dudas en su próximo control."
                ),
                "variables_requeridas": ["paciente_nombre", "procedimiento_nombre", "video_url"]
            },
            {
                "id": "mensaje_asistencial",
                "nombre": "Aviso Asistencial Personalizado",
                "categoria": "mensaje_asistencial",
                "descripcion": "Mensaje libre redactado ad-hoc por el profesional médico.",
                "texto_base": (
                    "Estimado/a {paciente_nombre},\n\n"
                    "{mensaje_personalizado}\n\n"
                    "Saludos cordiales,\n"
                    "{cirujano_nombre} - Centrovisión Oftalmología"
                ),
                "variables_requeridas": ["paciente_nombre", "mensaje_personalizado", "cirujano_nombre"]
            }
        ]

    @staticmethod
    def verify_consulta_signature(consulta: Dict[str, Any]) -> bool:
        stored_sig = consulta.get("signature_sha256")
        if not stored_sig:
            return False
        version = consulta.get("signature_version") or 1
        base = {
            "consulta_id": str(consulta.get("id") or ""),
            "paciente_id": str(consulta.get("paciente_id") or ""),
            "fecha": str(consulta.get("fecha")),
            "profesional_nombre": consulta.get("profesional_nombre") or "",
            "profesional_matricula": consulta.get("profesional_matricula") or "",
            "motivo_consulta": consulta.get("motivo_consulta") or "",
            "agudeza_visual": consulta.get("agudeza_visual") or {},
            "refraccion": consulta.get("refraccion") or {},
            "biomicroscopia": consulta.get("biomicroscopia") or {},
            "fondo_ojo": consulta.get("fondo_ojo") or {},
            "presion_intraocular": consulta.get("presion_intraocular") or {},
            "conducta": consulta.get("conducta") or {},
            "signed_at": consulta.get("signed_at") or ""
        }
        if int(version) >= 2:
            base.update({
                "motivos_consulta": consulta.get("motivos_consulta") or [],
                "cuadros_activos": consulta.get("cuadros_activos") or [],
                "observaciones_consulta": consulta.get("observaciones_consulta") or "",
                "lentes_anteriores": consulta.get("lentes_anteriores") or {},
                "arm_cicloplejia": consulta.get("arm_cicloplejia") or {},
                "queratometria": consulta.get("queratometria") or {},
                "lentes_contacto": consulta.get("lentes_contacto") or {},
                "examen_sensoriomotor": consulta.get("examen_sensoriomotor") or {},
                "superficie_ocular": consulta.get("superficie_ocular") or {},
                "datos_postop": consulta.get("datos_postop") or {},
            })
        canonical_json = json.dumps(base, sort_keys=True, default=str)
        return hashlib.sha256(canonical_json.encode("utf-8")).hexdigest() == stored_sig

    @staticmethod
    def _validate_cuadro_list(value: Any, field_name: str, forbid_motivo_obs: bool = False) -> List[str]:
        if not isinstance(value, list):
            raise ValueError(f"'{field_name}' debe ser una lista")
        seen = set()
        out: List[str] = []
        for k in value:
            if not isinstance(k, str) or k not in CUADRO_KEYS_VALIDOS:
                raise ValueError(f"CuadroKey inválido en '{field_name}': {k}")
            if forbid_motivo_obs and k == "motivo_observaciones":
                raise ValueError(f"'motivo_observaciones' no está permitido en '{field_name}'")
            if k in seen:
                raise ValueError(f"CuadroKey duplicado en '{field_name}': {k}")
            seen.add(k)
            out.append(k)
        return out

    @staticmethod
    def _validate_hce_ajuste_global(clave: str, valor: Any) -> Dict[str, Any]:
        if clave not in HCE_AJUSTES_GLOBALES_CLAVES:
            raise ValueError(f"Clave de ajuste global inválida: {clave}")
        if not isinstance(valor, dict):
            raise ValueError("El campo 'valor' debe ser un objeto")

        if clave == "hce_cuadros_base":
            orden_maestro = HistoriaOftalmoService._validate_cuadro_list(valor.get("orden_maestro"), "orden_maestro")
            if len(orden_maestro) != len(CUADRO_KEYS_VALIDOS):
                raise ValueError("'orden_maestro' debe contener las 16 claves de cuadros clínicos sin duplicados")
            if orden_maestro[0] != "motivo_observaciones":
                raise ValueError("'motivo_observaciones' debe ocupar la posición 0 en 'orden_maestro'")
            cuadros_basicos = HistoriaOftalmoService._validate_cuadro_list(
                valor.get("cuadros_basicos"), "cuadros_basicos", forbid_motivo_obs=True
            )
            return {
                "orden_maestro": orden_maestro,
                "cuadros_basicos": cuadros_basicos,
            }

        if clave == "hce_motivo_categorias":
            categorias = valor.get("categorias")
            if not isinstance(categorias, dict):
                raise ValueError("'categorias' debe ser un objeto")
            clean_cats: Dict[str, Any] = {}
            for cat_name, rule in categorias.items():
                if not isinstance(cat_name, str) or not cat_name.strip():
                    raise ValueError("Cada categoría debe tener un nombre no vacío")
                if not isinstance(rule, dict):
                    raise ValueError(f"La regla de categoría '{cat_name}' debe ser un objeto")
                extra = HistoriaOftalmoService._validate_cuadro_list(
                    rule.get("cuadros_extra", []), f"categorias.{cat_name}.cuadros_extra"
                )
                excluir = HistoriaOftalmoService._validate_cuadro_list(
                    rule.get("cuadros_excluir", []),
                    f"categorias.{cat_name}.cuadros_excluir",
                    forbid_motivo_obs=True,
                )
                es_postop = rule.get("es_postop", False)
                if not isinstance(es_postop, bool):
                    raise ValueError(f"'categorias.{cat_name}.es_postop' debe ser booleano")
                clean_cats[cat_name.strip()] = {
                    "cuadros_extra": extra,
                    "cuadros_excluir": excluir,
                    "es_postop": es_postop,
                }
            return {"categorias": clean_cats}

        # clave == "hce_cascada_clinica"
        clean_cascada: Dict[str, Dict[str, List[str]]] = {}
        for map_key in ("motivo_a_dx", "dx_a_conducta"):
            raw_map = valor.get(map_key, {})
            if not isinstance(raw_map, dict):
                raise ValueError(f"'{map_key}' debe ser un objeto")
            clean_map: Dict[str, List[str]] = {}
            for k, v in raw_map.items():
                if not isinstance(k, str) or not k.strip():
                    raise ValueError(f"Clave inválida en '{map_key}'")
                if not isinstance(v, list) or not all(isinstance(s, str) for s in v):
                    raise ValueError(f"'{map_key}.{k}' debe ser una lista de textos")
                clean_map[k.strip()] = [s.strip() for s in v if s.strip()]
            clean_cascada[map_key] = clean_map
        return clean_cascada

    @staticmethod
    def get_hce_config() -> Dict[str, Any]:
        res = supabase.table("hce_config_catalogos").select("clave, items, updated_at").execute()
        catalogos: Dict[str, Any] = {}
        for row in (res.data or []):
            catalogos[row["clave"]] = {
                "items": row.get("items") or [],
                "updated_at": row.get("updated_at")
            }

        ajustes_hce: Dict[str, Any] = {
            k: json.loads(json.dumps(v)) for k, v in DEFAULT_HCE_AJUSTES_GLOBALES.items()
        }
        ajustes_updated_at: Dict[str, Optional[str]] = {
            k: None for k in HCE_AJUSTES_GLOBALES_CLAVES
        }
        edit_window_hours = 24
        try:
            aj_res = (
                supabase.table("hce_ajustes_globales")
                .select("clave, valor, updated_at")
                .execute()
            )
            for row in (aj_res.data or []):
                c = row.get("clave")
                if c in HCE_AJUSTES_GLOBALES_CLAVES:
                    val = row.get("valor")
                    if isinstance(val, dict):
                        ajustes_hce[c] = val
                    ajustes_updated_at[c] = row.get("updated_at")
                elif c == "edit_window_hours":
                    val = row.get("valor") or {}
                    try:
                        hrs = int(val.get("hours", 24))
                        edit_window_hours = max(0, min(72, hrs))
                    except (TypeError, ValueError):
                        edit_window_hours = 24
        except Exception as err:
            logger.warning(f"No se pudo leer hce_ajustes_globales en get_hce_config, usando defaults: {err}")

        return {
            "catalogos": catalogos,
            "ajustes_hce": ajustes_hce,
            "ajustes_updated_at": ajustes_updated_at,
            "edit_window_hours": edit_window_hours,
        }

    @staticmethod
    def save_hce_ajuste_global(
        clave: str,
        valor: Dict[str, Any],
        expected_updated_at: Optional[str] = None,
        user_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        clean_valor = HistoriaOftalmoService._validate_hce_ajuste_global(clave, valor)

        curr_res = (
            supabase.table("hce_ajustes_globales")
            .select("valor, updated_at")
            .eq("clave", clave)
            .limit(1)
            .execute()
        )
        if curr_res.data:
            curr_row = curr_res.data[0]
            curr_updated_at = curr_row.get("updated_at")
            if expected_updated_at is None or str(curr_updated_at) != str(expected_updated_at):
                raise ConflictError("La configuración fue modificada por otro usuario. Recargá antes de guardar.")

        now_iso = datetime.now(timezone.utc).isoformat()
        payload = {
            "clave": clave,
            "valor": clean_valor,
            "updated_at": now_iso,
            "updated_by": user_id,
        }
        if curr_res.data:
            upd = supabase.table("hce_ajustes_globales").update(payload).eq("clave", clave).execute()
            saved = upd.data[0] if upd.data else payload
        else:
            ins = supabase.table("hce_ajustes_globales").insert(payload).execute()
            saved = ins.data[0] if ins.data else payload

        return {
            "clave": clave,
            "valor": saved.get("valor", clean_valor),
            "updated_at": saved.get("updated_at", now_iso),
        }

    @staticmethod
    def save_hce_config(
        clave: str,
        items: List[Dict[str, Any]],
        expected_updated_at: Optional[str] = None,
        user_id: Optional[str] = None
    ) -> Dict[str, Any]:
        if clave not in HCE_CONFIG_CLAVES:
            raise ValueError(f"Clave de catálogo inválida: {clave}")

        for item in items:
            if not isinstance(item, dict) or not str(item.get("label") or "").strip():
                raise ValueError("Cada ítem debe incluir un label no vacío")
            if clave == "motivos":
                if item.get("cuadros_default") is not None:
                    HistoriaOftalmoService._validate_cuadro_list(item["cuadros_default"], "cuadros_default")
                herencia_modo = item.get("herencia_modo")
                if herencia_modo is not None and herencia_modo not in HERENCIA_MODOS_VALIDOS:
                    raise ValueError(f"herencia_modo inválido: {herencia_modo}")
                if item.get("cuadros_extra") is not None:
                    HistoriaOftalmoService._validate_cuadro_list(item["cuadros_extra"], "cuadros_extra")
                if item.get("cuadros_excluir") is not None:
                    HistoriaOftalmoService._validate_cuadro_list(
                        item["cuadros_excluir"], "cuadros_excluir", forbid_motivo_obs=True
                    )

        curr_res = supabase.table("hce_config_catalogos").select("items, updated_at").eq("clave", clave).limit(1).execute()
        existing_items: List[Dict[str, Any]] = []
        if curr_res.data:
            curr_row = curr_res.data[0]
            if expected_updated_at and curr_row.get("updated_at") and str(curr_row.get("updated_at")) != str(expected_updated_at):
                raise ConflictError("La configuración fue modificada por otro usuario. Recargá antes de guardar.")
            existing_items = curr_row.get("items") or []

        # Preservar baja lógica: ningún ítem previo se elimina físicamente
        incoming_ids = {str(it.get("id")) for it in items if it.get("id")}
        merged_items = list(items)
        max_orden = max([int(it.get("orden") or 0) for it in merged_items], default=0)
        for old_it in existing_items:
            old_id = str(old_it.get("id") or "")
            if old_id and old_id not in incoming_ids:
                max_orden += 1
                merged_items.append({**old_it, "activo": False, "orden": max_orden})

        now_iso = datetime.now(timezone.utc).isoformat()
        payload = {
            "clave": clave,
            "items": merged_items,
            "updated_at": now_iso,
            "updated_by": user_id
        }
        if curr_res.data:
            upd = supabase.table("hce_config_catalogos").update(payload).eq("clave", clave).execute()
            saved = upd.data[0] if upd.data else payload
        else:
            ins = supabase.table("hce_config_catalogos").insert(payload).execute()
            saved = ins.data[0] if ins.data else payload
        return {"clave": clave, "items": saved.get("items", merged_items), "updated_at": saved.get("updated_at", now_iso)}

    @staticmethod
    def get_notas_internas(paciente_id: str, limit: int = 50, offset: int = 0) -> Dict[str, Any]:
        notas_res = (
            supabase.table("hce_notas_internas")
            .select("*")
            .eq("paciente_id", paciente_id)
            .order("created_at", desc=True)
            .execute()
        )
        notas = [{**n, "legacy": False} for n in (notas_res.data or [])]

        legacy_res = (
            supabase.table("consultas_oftalmo")
            .select("id, fecha, created_at, profesional_nombre, notas_internas")
            .eq("paciente_id", paciente_id)
            .execute()
        )
        for c in (legacy_res.data or []):
            txt = (c.get("notas_internas") or "").strip()
            if not txt:
                continue
            ts = c.get("created_at") or (f"{c.get('fecha')}T00:00:00+00:00" if c.get("fecha") else "")
            notas.append({
                "id": f"legacy_{c['id']}",
                "paciente_id": paciente_id,
                "consulta_id": c["id"],
                "profesional_user_id": None,
                "profesional_nombre": c.get("profesional_nombre") or "Registro histórico",
                "texto": txt,
                "anula_nota_id": None,
                "created_at": ts,
                "legacy": True
            })

        notas.sort(key=lambda x: str(x.get("created_at") or ""), reverse=True)
        total = len(notas)
        sliced = notas[offset:offset + limit]
        return {"notas": sliced, "total": total, "limit": limit, "offset": offset}

    @staticmethod
    def add_nota_interna(
        paciente_id: str,
        texto: str,
        user_payload: Optional[Dict[str, Any]] = None,
        consulta_id: Optional[str] = None,
        anula_nota_id: Optional[str] = None
    ) -> Dict[str, Any]:
        clean_txt = (texto or "").strip()
        if not clean_txt:
            raise ValueError("El texto de la nota interna no puede estar vacío")

        u = user_payload or {}
        user_id = u.get("sub") or u.get("id")
        prof_nombre = (
            u.get("nombre_completo")
            or u.get("full_name")
            or (u.get("user_metadata") or {}).get("nombre_completo")
            or u.get("email")
            or "Profesional en sesión"
        )
        record = {
            "paciente_id": paciente_id,
            "consulta_id": consulta_id,
            "profesional_user_id": user_id,
            "profesional_nombre": prof_nombre,
            "texto": clean_txt,
            "anula_nota_id": anula_nota_id,
        }
        res = supabase.table("hce_notas_internas").insert(record).execute()
        created = res.data[0] if res.data else record
        created["legacy"] = False
        return {"nota": created}

    @staticmethod
    def resumir_dictado_ia(texto_transcripcion: str) -> Dict[str, str]:
        from app.services.copilot_service import _generar_con_gemini

        clean_txt = (texto_transcripcion or "").strip()
        if not clean_txt:
            raise ValueError("La transcripción no puede estar vacía")
        if len(clean_txt) > 8000:
            raise ValueError("La transcripción supera el límite de 8000 caracteres")

        prompt = (
            "Sos asistente de oftalmología en Argentina. Te paso la transcripción de una consulta. "
            "No incluyas nombres propios ni DNI en el resumen. "
            "Devolvé únicamente un objeto JSON válido con dos claves exactas:\n"
            '- "resumen": resumen clínico breve en español rioplatense en tercera persona (máximo 120 palabras), sin inventar datos.\n'
            '- "carga_rapida_texto": valores clínicos detectados en líneas con formato exacto '
            '("od 20/20 sc", "oi 20/40 cc", "rx od -2.00 -0.75 x 180", "arm oi -1.25 -0.50 x 90", '
            '"k od 43.50 45.00 90", "pio od 14 aplanacion", "paq od 540", "bmc: ...", "fo: ...", "dx: ...", "ind: ..."). '
            "Si no hay valores, cadena vacía.\n\n"
            f"TRANSCRIPCIÓN:\n{clean_txt}"
        )
        raw = _generar_con_gemini(prompt)
        match = json.loads(raw[raw.find("{"):raw.rfind("}") + 1])
        return {
            "resumen": str(match.get("resumen") or ""),
            "carga_rapida_texto": str(match.get("carga_rapida_texto") or "")
        }


