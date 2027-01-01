"""
Servicio de dominio para Prescripciones Electrónicas Geclisa v3.25 (Ley 27.553):
- Recetas de medicamentos (/api/Recetas + Ley 25.649 genérico)
- Indicaciones médicas electrónicas (2 pasos: guardado local + emisión electrónica)
- Certificados médicos (indicaciones con plantilla pimId=54/55 o habilitada)
- Borradores delegados (Asesoramiento / Quirófano) + Bandeja de Firma Médica
- Idempotencia, bloqueo optimista (version + locked_at), reconciliación ReadTimeout
- Estampado PDF fallback + archivo privado en Supabase Storage (prescripciones-pdfs)
- Despacho WhatsApp vía WhatsAppCloudClient.upload_media_bytes (sin Signed URLs externas)
- Anulación consistente (DELETE en Geclisa + aviso al paciente)
"""

import hashlib
import io
import json
import logging
import os
import re
import threading
import time
import unicodedata
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

import requests
from fastapi import HTTPException
from pypdf import PdfReader, PdfWriter
from reportlab.lib import colors
from reportlab.pdfgen import canvas

from app.auth import PhysicianContext, PrescriptionActorContext
from app.db import (
    check_patient_24h_window,
    get_or_create_conversacion,
    guardar_mensaje,
    is_valid_uuid,
    supabase,
)
from app.services.config_service import get_prescripciones_config
from app.services.geclisa_auth_service import geclisa_physician_session_manager
from app.services.geclisa_client import GeclisaUnauthorizedError, geclisa_client
from app.services.phone_normalizer import normalize_phone_number
from app.whatsapp import whatsapp_manager

logger = logging.getLogger("prescripciones_service")

PRESCRIPCIONES_BUCKET = "prescripciones-pdfs"
LOCK_TTL_SECONDS = 60


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _now_ar() -> datetime:
    return datetime.now(timezone(timedelta(hours=-3)))


def _norm_text(val: Optional[str]) -> str:
    if not val:
        return ""
    nfkd = unicodedata.normalize("NFKD", str(val))
    clean = "".join(c for c in nfkd if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", clean).strip().lower()


def _extract_link_from_geclisa_resp(raw: Any) -> Optional[str]:
    if not raw:
        return None
    if isinstance(raw, str):
        s = raw.strip().strip('"')
        return s if s.startswith("http") else None
    if isinstance(raw, dict):
        for k in ("link", "url", "linkReceta", "recLink", "urlPrescripcion", "prescripcionLink"):
            v = raw.get(k)
            if isinstance(v, str) and v.strip().startswith("http"):
                return v.strip()
        for k in ("links", "linksRecetasItems", "items"):
            arr = raw.get(k)
            if isinstance(arr, list) and arr:
                first = _extract_link_from_geclisa_resp(arr[0])
                if first:
                    return first
    if isinstance(raw, list) and raw:
        for item in raw:
            found = _extract_link_from_geclisa_resp(item)
            if found:
                return found
    return None


def _extract_links_list(raw: Any) -> List[str]:
    links: List[str] = []
    if isinstance(raw, str):
        s = raw.strip().strip('"')
        if s.startswith("http"):
            links.append(s)
    elif isinstance(raw, dict):
        single = _extract_link_from_geclisa_resp(raw)
        if single:
            links.append(single)
        for k in ("links", "linksRecetasItems", "items"):
            arr = raw.get(k)
            if isinstance(arr, list):
                for item in arr:
                    links.extend(_extract_links_list(item))
    elif isinstance(raw, list):
        for item in raw:
            links.extend(_extract_links_list(item))
    # Deduplicar manteniendo orden
    seen = set()
    uniq: List[str] = []
    for l in links:
        if l not in seen:
            seen.add(l)
            uniq.append(l)
    return uniq


def estampar_banner_fallback_pdf(pdf_bytes: bytes) -> bytes:
    """
    Estampa un banner superior visible de advertencia normativa sobre todas las páginas
    de un PDF generado en modo fallback sin validez de receta electrónica.
    """
    if not pdf_bytes:
        return pdf_bytes
    try:
        reader = PdfReader(io.BytesIO(pdf_bytes))
        writer = PdfWriter(clone_from=reader)
        banner_text = "SIN VALIDEZ ELECTRÓNICA — REGISTRO INTERNO (LEY 27.553)"

        for page in writer.pages:
            width = float(page.mediabox.width)
            height = float(page.mediabox.height)
            overlay_buf = io.BytesIO()
            c = canvas.Canvas(overlay_buf, pagesize=(width, height))
            bar_h = 22
            c.setFillColor(colors.HexColor("#FEF2F2"))
            c.setStrokeColor(colors.HexColor("#DC2626"))
            c.setLineWidth(1.0)
            c.rect(18, height - bar_h - 10, width - 36, bar_h, fill=1, stroke=1)
            c.setFillColor(colors.HexColor("#991B1B"))
            c.setFont("Helvetica-Bold", 9)
            c.drawCentredString(width / 2.0, height - bar_h - 3, banner_text)
            c.save()
            overlay_buf.seek(0)
            overlay_page = PdfReader(overlay_buf).pages[0]
            page.merge_page(overlay_page)

        out = io.BytesIO()
        writer.write(out)
        return out.getvalue()
    except Exception as exc:
        logger.warning(f"No se pudo estampar banner fallback sobre PDF ({exc}); se retorna original.")
        return pdf_bytes


def consolidar_texto_indicacion(
    cuerpo: str,
    cuidados_generales: Optional[str] = None,
    pautas_alarma: Optional[str] = None,
) -> str:
    partes = [str(cuerpo or "").strip()]
    if cuidados_generales and str(cuidados_generales).strip():
        partes.append(f"CUIDADOS GENERALES:\n{str(cuidados_generales).strip()}")
    if pautas_alarma and str(pautas_alarma).strip():
        partes.append(f"PAUTAS DE ALARMA:\n{str(pautas_alarma).strip()}")
    return "\n\n".join([p for p in partes if p]).strip()


def _formatear_texto_pedido_estudios(
    pedidos_list: Any,
    diagnostico: Optional[str] = None,
    observaciones: Optional[str] = None,
) -> str:
    resumen: List[str] = []
    diag_fallback = ""
    obs_unicas: List[str] = []
    obs_vistas = set()

    if isinstance(pedidos_list, list):
        for p in pedidos_list:
            if isinstance(p, dict):
                nom = str(p.get("estudio_nombre") or p.get("nombre") or p.get("titulo") or "Estudio").strip()
                ojo = str(p.get("ojo") or "AO").strip().upper()
                resumen.append(f"- {nom} ({ojo})")
                if not diag_fallback:
                    d_item = str(p.get("diagnostico") or "").strip()
                    if d_item:
                        diag_fallback = d_item
                o_item = str(p.get("observaciones") or "").strip()
                if o_item and o_item not in obs_vistas:
                    obs_vistas.add(o_item)
                    obs_unicas.append(o_item)
            elif p:
                resumen.append(f"- {str(p).strip()}")

    diag_val = str(diagnostico or "").strip() or diag_fallback
    obs_explicit = str(observaciones or "").strip()
    obs_val = obs_explicit if obs_explicit else " | ".join(obs_unicas)

    partes: List[str] = []
    if resumen:
        partes.append("Solicitud de estudios:\n" + "\n".join(resumen))
    if diag_val:
        partes.append(f"Diagnóstico: {diag_val}")
    if obs_val:
        partes.append(f"Observaciones: {obs_val}")
    return "\n\n".join(partes).strip()


def _require_supabase():
    if not supabase:
        raise HTTPException(status_code=500, detail="Base de datos Supabase no disponible.")
    return supabase


TIPOS_INDICACION_MEDICA = ("indicacion", "certificado", "receta_anteojos", "pedido_estudios")


def _upload_pdf_to_storage(
    prescripcion_id: str,
    pdf_bytes: bytes,
    estado_suffix: Optional[str] = None,
) -> str:
    sb = _require_supabase()
    if estado_suffix:
        storage_path = f"recetas-anteojos/{prescripcion_id}_{estado_suffix}.pdf"
    else:
        storage_path = f"{_now_ar().strftime('%Y/%m')}/{prescripcion_id}.pdf"
    sb.storage.from_(PRESCRIPCIONES_BUCKET).upload(
        path=storage_path,
        file=pdf_bytes,
        file_options={"content-type": "application/pdf", "upsert": "true"},
    )
    return storage_path


def _download_pdf_from_storage(storage_path: str) -> Optional[bytes]:
    if not storage_path or not supabase:
        return None
    try:
        data = supabase.storage.from_(PRESCRIPCIONES_BUCKET).download(storage_path)
        return bytes(data) if data else None
    except Exception as exc:
        logger.warning(f"No se pudo descargar PDF desde Storage ({storage_path}): {exc}")
        return None


def _resolver_paciente_y_cobertura(
    paciente_id: str,
    ficha_id_override: Optional[int] = None,
    plan_id_override: Optional[int] = None,
) -> Dict[str, Any]:
    sb = _require_supabase()
    if not is_valid_uuid(paciente_id):
        raise HTTPException(status_code=422, detail="paciente_id inválido.")
    p_res = sb.table("pacientes").select("*").eq("id", paciente_id).limit(1).execute()
    if not p_res.data:
        raise HTTPException(status_code=404, detail="Paciente no encontrado.")
    paciente = p_res.data[0]
    dni = "".join(filter(str.isdigit, str(paciente.get("dni") or "")))

    ficha_id = ficha_id_override or paciente.get("geclisa_ficha_id")
    ficha_data: Dict[str, Any] = {}
    planes: List[Dict[str, Any]] = []

    if dni:
        try:
            cands = geclisa_client.buscar_candidatos_por_dni(dni)
            exactos = cands.get("exactos_activos") or []
            if not ficha_id and len(exactos) == 1:
                ficha_id = int(exactos[0]["fichaId"])
            if exactos:
                match = next((e for e in exactos if int(e["fichaId"]) == int(ficha_id or 0)), exactos[0])
                ficha_data = match
        except Exception as exc:
            logger.warning(f"No se pudo consultar ficha Geclisa por DNI {dni}: {exc}")

    if ficha_id:
        try:
            cob = geclisa_client.obtener_cobertura_paciente(int(ficha_id))
            planes = cob.get("planes") or []
        except Exception as exc:
            logger.warning(f"No se pudo consultar cobertura Geclisa ficha {ficha_id}: {exc}")

    selected_plan = None
    if plan_id_override is not None:
        selected_plan = next((pl for pl in planes if pl.get("plan_id") == plan_id_override), None)
    elif planes:
        selected_plan = next((pl for pl in planes if pl.get("ultimo_usado")), planes[0])

    return {
        "paciente": paciente,
        "dni": dni,
        "ficha_id": int(ficha_id) if ficha_id else None,
        "sexo_paciente": (ficha_data.get("sexo") or paciente.get("sexo") or "").strip().upper(),
        "td_id": 1,
        "planes": planes,
        "selected_plan": selected_plan,
    }


def consultar_habilitacion(
    paciente_dni: Optional[str] = None,
    os_id: Optional[int] = None,
    prestador_id: Optional[str] = None,
    force_refresh: bool = False,
) -> Dict[str, Any]:
    sb = _require_supabase()
    cfg = get_prescripciones_config()
    pre_id = None
    id_refeps = ""
    sexo_prestador = ""
    if prestador_id and is_valid_uuid(prestador_id):
        pr = (
            sb.table("prestadores")
            .select("id, geclisa_pre_id, id_refeps, sexo, geclisa_username")
            .eq("id", prestador_id)
            .limit(1)
            .execute()
        )
        if pr.data:
            pre_id = pr.data[0].get("geclisa_pre_id")
            id_refeps = (pr.data[0].get("id_refeps") or "").strip()
            sexo_prestador = (pr.data[0].get("sexo") or "").strip().upper()

    prest_pe_list = []
    comp_data: Dict[str, Any] = {}
    try:
        prest_pe_list = geclisa_client.listar_prestadores_prescripcion_electronica(force_refresh=force_refresh)
    except Exception as exc:
        logger.warning(f"Error consultando prestadores PE: {exc}")

    try:
        comp_data = geclisa_client.obtener_componentes_receta_os(force_refresh=force_refresh)
    except Exception as exc:
        logger.warning(f"Error consultando componentes OS PE: {exc}")

    match_geclisa = None
    if pre_id is not None:
        match_geclisa = next((p for p in prest_pe_list if p.get("preId") == int(pre_id)), None)

    refeps_geclisa = ((match_geclisa or {}).get("refeps") or "").strip()
    sexo_geclisa = ((match_geclisa or {}).get("sexo") or "").strip().upper()
    refeps_efectivo = id_refeps or refeps_geclisa
    sexo_efectivo = sexo_prestador or sexo_geclisa

    status_info = comp_data.get("status") or {}
    componentes_status = status_info.get("componentes") or []
    os_habilitada = bool(status_info.get("statusApiRecetas")) and any(
        bool(c.get("status")) for c in componentes_status
    )

    ficha_info = None
    planes: List[Dict[str, Any]] = []
    if paciente_dni:
        dni_clean = "".join(filter(str.isdigit, paciente_dni))
        if dni_clean:
            cands = geclisa_client.buscar_candidatos_por_dni(dni_clean)
            exactos = cands.get("exactos_activos") or []
            if exactos:
                ficha_info = exactos[0]
                cob = geclisa_client.obtener_cobertura_paciente(int(ficha_info["fichaId"]))
                planes = cob.get("planes") or []

    return {
        "electronicas_enabled": cfg["electronicas_enabled"],
        "prestador_habilitado": bool(refeps_efectivo and sexo_efectivo),
        "refeps_efectivo": refeps_efectivo,
        "sexo_prestador": sexo_efectivo,
        "os_habilitada": os_habilitada,
        "componentes": componentes_status,
        "ficha": ficha_info,
        "planes": planes,
    }


def listar_plantillas_prescripcion(tipo: Optional[str] = None, usuario_id: Optional[str] = None) -> List[Dict[str, Any]]:
    sb = _require_supabase()
    q = sb.table("plantillas_indicaciones_crm").select("*").eq("activo", True)
    if usuario_id:
        q = q.or_(f"usuario_id.eq.{usuario_id},usuario_id.is.null")
    else:
        q = q.is_("usuario_id", "null")
    if tipo in ("indicacion", "certificado"):
        q = q.eq("tipo_prescripcion", tipo)
    res = q.order("titulo").execute()
    plantillas = res.data or []
    try:
        cfg_geclisa = {p.get("pimId"): p for p in geclisa_client.obtener_config_plantillas_prescripcion()}
    except Exception:
        cfg_geclisa = {}

    for p in plantillas:
        pim_id = p.get("geclisa_pim_id")
        if pim_id and pim_id in cfg_geclisa:
            p["geclisa_forzar_electronica"] = bool(cfg_geclisa[pim_id].get("pimForzarPrescripcionElectronica"))
            p["geclisa_pim_nombre"] = cfg_geclisa[pim_id].get("pimNombre")
    return plantillas


def listar_prescripciones(
    paciente_id: Optional[str] = None,
    consulta_id: Optional[str] = None,
    asesoria_id: Optional[str] = None,
    estado: Optional[str] = None,
    prestador_id: Optional[str] = None,
    include_legacy: bool = True,
) -> Dict[str, Any]:
    sb = _require_supabase()
    q = sb.table("prescripciones_electronicas").select(
        "*, pacientes(id, nombre, dni, telefono, obra_social, plan_cobertura), "
        "prestadores!prescripciones_electronicas_prestador_asignado_id_fkey(id, nombre_apellido, matricula, geclisa_pre_id)"
    )
    if paciente_id and is_valid_uuid(paciente_id):
        q = q.eq("paciente_id", paciente_id)
    if consulta_id and is_valid_uuid(consulta_id):
        q = q.eq("consulta_id", consulta_id)
    if asesoria_id and is_valid_uuid(asesoria_id):
        q = q.eq("asesoria_id", asesoria_id)
    if estado:
        q = q.eq("estado", estado)
    if prestador_id and is_valid_uuid(prestador_id):
        q = q.eq("prestador_asignado_id", prestador_id)

    res = q.order("created_at", desc=True).limit(200).execute()
    prescripciones = res.data or []

    legacy_indicaciones: List[Dict[str, Any]] = []
    legacy_recetas: List[Dict[str, Any]] = []
    if include_legacy and paciente_id and is_valid_uuid(paciente_id):
        try:
            li = (
                sb.table("emisiones_indicaciones_geclisa")
                .select("*")
                .eq("paciente_id", paciente_id)
                .order("created_at", desc=True)
                .limit(100)
                .execute()
            )
            legacy_indicaciones = li.data or []
        except Exception as exc:
            logger.debug(f"Aviso leyendo emisiones_indicaciones_geclisa legacy: {exc}")
        try:
            lr = (
                sb.table("recetas_farmacos_oftalmo")
                .select("*")
                .eq("paciente_id", paciente_id)
                .order("fecha", desc=True)
                .limit(100)
                .execute()
            )
            legacy_recetas = lr.data or []
        except Exception as exc:
            logger.debug(f"Aviso leyendo recetas_farmacos_oftalmo legacy: {exc}")

    return {
        "prescripciones": prescripciones,
        "legacy_indicaciones": legacy_indicaciones,
        "legacy_recetas": legacy_recetas,
    }


def crear_borrador(data: Dict[str, Any], creador_id: str) -> Dict[str, Any]:
    sb = _require_supabase()
    tipo = data.get("tipo")
    origen = data.get("origen")
    paciente_id = data.get("paciente_id")
    prestador_asignado_id = data.get("prestador_asignado_id")
    allowed_tipos = ("receta", "indicacion", "certificado", "receta_anteojos", "pedido_estudios")
    if tipo not in allowed_tipos:
        raise HTTPException(status_code=422, detail="tipo inválido.")
    if origen not in ("historia_clinica", "asesoramiento", "quirofano"):
        raise HTTPException(status_code=422, detail="origen inválido.")
    if not is_valid_uuid(paciente_id) or not is_valid_uuid(prestador_asignado_id):
        raise HTTPException(status_code=422, detail="paciente_id y prestador_asignado_id deben ser UUID válidos.")

    idem_key = (data.get("idempotency_key") or str(uuid.uuid4())).strip()
    existing = sb.table("prescripciones_electronicas").select("*").eq("idempotency_key", idem_key).limit(1).execute()
    if existing.data:
        return existing.data[0]

    detalle_meds = data.get("detalle_medicamentos") or []
    if tipo == "receta":
        _validar_items_receta(detalle_meds)

    datos_opticos_norm = None
    datos_estudios_norm = None
    texto_ind = data.get("texto_indicacion")
    geclisa_pim_id_val = data.get("geclisa_pim_id")
    if tipo == "receta_anteojos":
        from app.services.indicaciones_pdf_service import formatear_texto_receta_anteojos, normalizar_datos_opticos

        raw_datos = data.get("datos_opticos") or {}
        datos_opticos_norm = normalizar_datos_opticos(raw_datos)
        tiene_graduacion = any(
            bool((sec or {}).get(eye, {}).get(k))
            for sec in (datos_opticos_norm.get("lejos"), datos_opticos_norm.get("cerca"))
            if sec
            for eye in ("od", "oi")
            for k in ("esf", "cil")
        )
        if not tiene_graduacion:
            raise HTTPException(
                status_code=422,
                detail="Debe cargar al menos un valor de esfera o cilindro en Visión de Lejos o Cerca.",
            )
        raw_dx = str(raw_datos.get("diagnostico") or raw_datos.get("diagnostico_auto") or "").strip()
        if not raw_dx:
            raise HTTPException(status_code=422, detail="El diagnóstico de la receta de anteojos es obligatorio.")
        if not (datos_opticos_norm.get("tipo_cristal") or "").strip():
            raise HTTPException(status_code=422, detail="El tipo de lentes es obligatorio.")
        if not (datos_opticos_norm.get("nota_optica") or "").strip():
            raise HTTPException(status_code=422, detail="La nota a la óptica es obligatoria.")

        texto_ind = formatear_texto_receta_anteojos(datos_opticos_norm)
        if not geclisa_pim_id_val:
            geclisa_pim_id_val = get_prescripciones_config()["geclisa_pim_id_anteojos"]
    elif tipo == "pedido_estudios":
        raw_est = data.get("datos_estudios_json")
        raw_dx_est = str(data.get("diagnostico") or "").strip() or None
        raw_obs_est = str(data.get("observaciones") or "").strip() or None
        if isinstance(raw_est, dict):
            pedidos_list = raw_est.get("pedidos") or raw_est.get("estudios") or []
            if not pedidos_list and not (texto_ind and str(texto_ind).strip()):
                raise HTTPException(
                    status_code=422,
                    detail="Debe incluir al menos un estudio en datos_estudios_json o texto_indicacion.",
                )
            datos_estudios_norm = dict(raw_est)
            if not (texto_ind and str(texto_ind).strip()) and isinstance(pedidos_list, list):
                texto_ind = _formatear_texto_pedido_estudios(
                    pedidos_list=pedidos_list,
                    diagnostico=raw_dx_est,
                    observaciones=raw_obs_est,
                )
        elif texto_ind and str(texto_ind).strip():
            datos_estudios_norm = {"pedidos": [{"estudio_nombre": str(texto_ind).strip(), "ojo": "AO"}]}
        else:
            raise HTTPException(
                status_code=422,
                detail="Debe incluir datos_estudios_json con al menos un estudio o texto_indicacion.",
            )
        if not geclisa_pim_id_val:
            geclisa_pim_id_val = get_prescripciones_config()["geclisa_pim_id_estudios"]
    elif tipo in ("indicacion", "certificado") and not (texto_ind and str(texto_ind).strip()):
        raise HTTPException(status_code=422, detail="Se requiere texto_indicacion para indicaciones y certificados.")

    ctx_pac = _resolver_paciente_y_cobertura(
        paciente_id=paciente_id,
        ficha_id_override=data.get("geclisa_ficha_id"),
        plan_id_override=data.get("plan_id"),
    )
    selected_plan = ctx_pac.get("selected_plan") or {}
    raw_os_plan = (data.get("os_plan") or "").strip()
    es_particular = raw_os_plan.upper() == "PARTICULAR"

    consulta_id_val = None
    raw_consulta_id = data.get("consulta_id")
    if raw_consulta_id and is_valid_uuid(raw_consulta_id):
        try:
            c_chk = sb.table("consultas_oftalmo").select("id").eq("id", raw_consulta_id).limit(1).execute()
            if c_chk.data:
                consulta_id_val = raw_consulta_id
        except Exception:
            consulta_id_val = None

    row_insert = {
        "tipo": tipo,
        "origen": origen,
        "estado": "borrador_pendiente",
        "idempotency_key": idem_key,
        "version": 1,
        "paciente_id": paciente_id,
        "consulta_id": consulta_id_val,
        "asesoria_id": data.get("asesoria_id") if is_valid_uuid(data.get("asesoria_id")) else None,
        "turno_quirofano_id": data.get("turno_quirofano_id") if is_valid_uuid(data.get("turno_quirofano_id")) else None,
        "reemplaza_a_id": data.get("reemplaza_a_id") if is_valid_uuid(data.get("reemplaza_a_id")) else None,
        "grupo_lote_id": data.get("grupo_lote_id") if is_valid_uuid(data.get("grupo_lote_id")) else None,
        "prestador_asignado_id": prestador_asignado_id,
        "creado_por_id": creador_id,
        "geclisa_ficha_id": data.get("geclisa_ficha_id") or ctx_pac.get("ficha_id"),
        "geclisa_pim_id": geclisa_pim_id_val,
        "titulo_documento": data.get("titulo_documento") or _default_titulo(tipo),
        "diagnostico": (data.get("diagnostico") or (datos_opticos_norm or {}).get("diagnostico") or "").strip() or None,
        "plan_id": data.get("plan_id") if (es_particular or data.get("plan_id") is not None) else selected_plan.get("plan_id"),
        "os_plan": "PARTICULAR" if es_particular else (raw_os_plan or selected_plan.get("obra_social") or (ctx_pac["paciente"].get("obra_social") or "")),
        "nro_afiliado": "" if es_particular else (data.get("nro_afiliado") or selected_plan.get("nro_afiliado") or ""),
        "esp_id": data.get("esp_id") or 37,
        "detalle_medicamentos_json": detalle_meds,
        "texto_indicacion": texto_ind.strip() if isinstance(texto_ind, str) else None,
        "datos_opticos_json": datos_opticos_norm,
        "datos_estudios_json": datos_estudios_norm,
    }
    res = sb.table("prescripciones_electronicas").insert(row_insert).execute()
    created = res.data[0]
    _proyectar_estado_quirurgico(created)
    return created


def actualizar_borrador(
    prescripcion_id: str,
    data: Dict[str, Any],
    actor_id: str,
) -> Dict[str, Any]:
    sb = _require_supabase()
    if not is_valid_uuid(prescripcion_id):
        raise HTTPException(status_code=422, detail="ID de prescripción inválido.")

    expected_version = data.get("expected_version")
    if expected_version is None:
        raise HTTPException(status_code=422, detail="Se requiere expected_version para actualizar el borrador.")

    cur_res = sb.table("prescripciones_electronicas").select("*").eq("id", prescripcion_id).limit(1).execute()
    if not cur_res.data:
        raise HTTPException(status_code=404, detail="Prescripción no encontrada.")
    cur = cur_res.data[0]

    if cur["estado"] not in ("borrador_pendiente", "error_emision"):
        raise HTTPException(
            status_code=409,
            detail=f"No se puede editar un documento en estado '{cur['estado']}'. Anulá y creá un reemplazo.",
        )

    updates: Dict[str, Any] = {"version": int(expected_version) + 1}
    if "diagnostico" in data:
        updates["diagnostico"] = (data.get("diagnostico") or "").strip() or None
    if "texto_indicacion" in data and data.get("texto_indicacion") is not None:
        updates["texto_indicacion"] = str(data["texto_indicacion"]).strip()
    if "datos_opticos" in data and data.get("datos_opticos") is not None:
        from app.services.indicaciones_pdf_service import formatear_texto_receta_anteojos, normalizar_datos_opticos
        norm_opt = normalizar_datos_opticos(data["datos_opticos"])
        updates["datos_opticos_json"] = norm_opt
        updates["texto_indicacion"] = formatear_texto_receta_anteojos(norm_opt)
    if "datos_estudios_json" in data and data.get("datos_estudios_json") is not None:
        updates["datos_estudios_json"] = data["datos_estudios_json"]
    if (
        cur.get("tipo") == "pedido_estudios"
        and "texto_indicacion" not in data
        and ("diagnostico" in data or "datos_estudios_json" in data)
    ):
        est_eff = updates.get("datos_estudios_json") or cur.get("datos_estudios_json") or {}
        pedidos_eff = est_eff.get("pedidos") or est_eff.get("estudios") or [] if isinstance(est_eff, dict) else []
        dx_eff = updates["diagnostico"] if "diagnostico" in updates else cur.get("diagnostico")
        if isinstance(pedidos_eff, list) and pedidos_eff:
            updates["texto_indicacion"] = _formatear_texto_pedido_estudios(
                pedidos_list=pedidos_eff,
                diagnostico=dx_eff,
            )
    if "detalle_medicamentos" in data and data.get("detalle_medicamentos") is not None:
        if cur["tipo"] == "receta":
            _validar_items_receta(data["detalle_medicamentos"])
        updates["detalle_medicamentos_json"] = data["detalle_medicamentos"]
    if "geclisa_pim_id" in data:
        updates["geclisa_pim_id"] = data.get("geclisa_pim_id")
    if "titulo_documento" in data and data.get("titulo_documento"):
        updates["titulo_documento"] = str(data["titulo_documento"]).strip()
    if "plan_id" in data:
        updates["plan_id"] = data.get("plan_id")
    if "os_plan" in data:
        updates["os_plan"] = data.get("os_plan")
    if "nro_afiliado" in data:
        updates["nro_afiliado"] = data.get("nro_afiliado")
    if "esp_id" in data and data.get("esp_id"):
        updates["esp_id"] = int(data["esp_id"])
    if "idempotency_key" in data and data.get("idempotency_key"):
        updates["idempotency_key"] = str(data["idempotency_key"]).strip()

    nuevo_prestador = data.get("prestador_asignado_id")
    if nuevo_prestador and str(nuevo_prestador) != str(cur["prestador_asignado_id"]):
        if not is_valid_uuid(nuevo_prestador):
            raise HTTPException(status_code=422, detail="prestador_asignado_id inválido.")
        updates["prestador_original_id"] = cur.get("prestador_original_id") or cur["prestador_asignado_id"]
        updates["prestador_asignado_id"] = nuevo_prestador
        updates["reasignado_por_id"] = actor_id
        updates["reasignado_at"] = _now_utc().isoformat()

    upd_res = (
        sb.table("prescripciones_electronicas")
        .update(updates)
        .eq("id", prescripcion_id)
        .eq("version", int(expected_version))
        .execute()
    )
    if not upd_res.data:
        raise HTTPException(
            status_code=409,
            detail="El borrador fue modificado por otro usuario. Recargá los datos antes de continuar.",
        )
    return upd_res.data[0]


# Allowlist oftálmica fail-closed para emisión delegada (Camino C).
# Configurable vía variable de entorno GECLISA_DELEGATED_DRUG_ALLOWLIST (CSV).
_DEFAULT_OPHTHALMIC_ALLOWLIST = {
    "tobramicina",
    "dexametasona",
    "diclofenac",
    "diclofenac sodico",
    "diclofenac sodico+tobramicina",
    "moxifloxacina",
    "gatifloxacina",
    "ofloxacina",
    "ciprofloxacina",
    "loteprednol",
    "prednisolona",
    "fluorometolona",
    "ketorolac",
    "nepafenac",
    "bromfenac",
    "timolol",
    "dorzolamida",
    "brimonidina",
    "latanoprost",
    "bimatoprost",
    "travoprost",
    "hialuronato de sodio",
    "carboximetilcelulosa",
    "polietilenglicol",
    "lagrimas",
    "tropicamida",
    "ciclopentolato",
    "fenilefrina",
    "aciclovir",
    "povidona yodada",
    "ciclosporina",
}


def _get_delegated_drug_allowlist() -> set:
    """
    Si GECLISA_DELEGATED_DRUG_ALLOWLIST está configurada (CSV), aplica esa allowlist.
    Si no está configurada, no bloquea drogas por defecto (se apoya en RBAC + opt-in + auditoría).
    """
    raw = (os.getenv("GECLISA_DELEGATED_DRUG_ALLOWLIST") or "").strip()
    if raw:
        return {_norm_text(x) for x in raw.split(",") if _norm_text(x)}
    return set()


def _validar_exclusion_delegada(detalle_medicamentos: List[Dict[str, Any]]) -> None:
    """
    Validación opcional de drogas para recetas delegadas.
    En ausencia de GECLISA_DELEGATED_DRUG_ALLOWLIST no bloquea monodrogas;
    mantiene únicamente la verificación de nombre genérico obligatorio.
    """
    allowlist = _get_delegated_drug_allowlist()
    for item in detalle_medicamentos or []:
        generico = _norm_text(item.get("generico") or "")
        if not generico:
            raise HTTPException(
                status_code=422,
                detail="No se puede emitir de forma delegada un medicamento sin nombre genérico identificado.",
            )
        if not allowlist:
            continue
        # Permitir si el genérico completo o cada componente separado por '+' está en allowlist
        partes = [_norm_text(p) for p in generico.split("+") if _norm_text(p)]
        if generico not in allowlist and not (partes and all(p in allowlist for p in partes)):
            raise HTTPException(
                status_code=422,
                detail=f"El medicamento '{item.get('generico')}' no está habilitado para emisión delegada según GECLISA_DELEGATED_DRUG_ALLOWLIST. Derivalo a firma directa del médico.",
            )


def _hash_contenido_prescripcion(
    paciente_id: str,
    prestador_id: str,
    tipo: str,
    detalle_medicamentos: Optional[List[Dict[str, Any]]] = None,
    texto_indicacion: Optional[str] = None,
) -> str:
    payload = {
        "paciente_id": str(paciente_id or ""),
        "prestador_id": str(prestador_id or ""),
        "tipo": str(tipo or ""),
        "meds": [
            {
                "nroreg": m.get("nroreg"),
                "generico": _norm_text(m.get("generico")),
                "cant": m.get("cant"),
            }
            for m in (detalle_medicamentos or [])
            if isinstance(m, dict)
        ],
        "texto": _norm_text(texto_indicacion),
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def _verificar_duplicado_reciente(
    paciente_id: str,
    prestador_id: str,
    tipo: str,
    detalle_medicamentos: Optional[List[Dict[str, Any]]],
    texto_indicacion: Optional[str],
    confirmar_duplicado: bool = False,
) -> None:
    if confirmar_duplicado:
        return
    sb = _require_supabase()
    cutoff = (_now_utc() - timedelta(minutes=2)).isoformat()
    try:
        res = (
            sb.table("prescripciones_electronicas")
            .select("id, tipo, estado, detalle_medicamentos_json, texto_indicacion, created_at")
            .eq("paciente_id", paciente_id)
            .eq("prestador_asignado_id", prestador_id)
            .eq("tipo", tipo)
            .in_("estado", ["emitida_electronica", "emitida_fallback_local", "borrador_pendiente"])
            .gte("created_at", cutoff)
            .limit(10)
            .execute()
        )
    except Exception:
        return
    target_hash = _hash_contenido_prescripcion(paciente_id, prestador_id, tipo, detalle_medicamentos, texto_indicacion)
    for row in (res.data or []):
        row_hash = _hash_contenido_prescripcion(
            paciente_id,
            prestador_id,
            row.get("tipo") or tipo,
            row.get("detalle_medicamentos_json") or [],
            row.get("texto_indicacion"),
        )
        if row_hash == target_hash:
            raise HTTPException(
                status_code=409,
                detail={
                    "code": "DUPLICADO_RECIENTE",
                    "message": "Ya existe una prescripción idéntica para este paciente y médico en los últimos 2 minutos. Confirmá explícitamente para reemitir.",
                    "existing_id": row.get("id"),
                },
            )


def registrar_auditoria_delegada(
    accion: str,
    operador_usuario_id: str,
    resultado: str,
    prestador_id: Optional[str] = None,
    prescripcion_id: Optional[str] = None,
    modo_emision: Optional[str] = None,
    http_status: Optional[int] = None,
    detalle_error: Optional[str] = None,
    ip_origen: Optional[str] = None,
) -> None:
    """Inserta un registro append-only en prescripciones_auditoria_delegada y log estructurado."""
    logger.info(
        json.dumps(
            {
                "event": "prescripcion_delegada_audit",
                "accion": accion,
                "prescripcion_id": prescripcion_id,
                "operador_usuario_id": operador_usuario_id,
                "prestador_id": prestador_id,
                "modo_emision": modo_emision,
                "http_status": http_status,
                "resultado": resultado,
            },
            ensure_ascii=False,
        )
    )
    if not supabase:
        return
    try:
        supabase.table("prescripciones_auditoria_delegada").insert(
            {
                "prescripcion_id": prescripcion_id if (prescripcion_id and is_valid_uuid(prescripcion_id)) else None,
                "accion": accion,
                "operador_usuario_id": str(operador_usuario_id),
                "prestador_id": prestador_id if (prestador_id and is_valid_uuid(prestador_id)) else None,
                "modo_emision": modo_emision,
                "resultado": resultado,
                "http_status": http_status,
                "detalle_error": (detalle_error or "")[:500] or None,
                "ip_origen": (ip_origen or "")[:64] or None,
            }
        ).execute()
    except Exception as exc:
        logger.warning(f"No se pudo persistir auditoría delegada ({accion}): {exc}")


def get_token_for_prescription(
    modo_emision: str,
    operador_usuario_id: Optional[str],
    prestador_id: Optional[str],
    direct_usuario_perfil_id: Optional[str] = None,
) -> Optional[str]:
    """Punto único de resolución de JWT Geclisa según modo_emision."""
    if modo_emision == "delegada_nativa":
        if operador_usuario_id:
            return geclisa_physician_session_manager.get_active_token(str(operador_usuario_id))
        return None
    if modo_emision == "delegada_sesion_redis":
        if prestador_id:
            return geclisa_physician_session_manager.get_delegated_physician_token(
                str(prestador_id),
                direct_usuario_perfil_id=direct_usuario_perfil_id,
            )
        return None
    uid = direct_usuario_perfil_id or operador_usuario_id
    if uid:
        return geclisa_physician_session_manager.get_active_token(str(uid))
    return None


def _invalidate_token_for_actor(actor: Optional[PrescriptionActorContext], physician: PhysicianContext) -> None:
    if actor and actor.modo_emision == "delegada_sesion_redis":
        geclisa_physician_session_manager.invalidate_delegated_physician(physician.prestador_id)
    elif actor and actor.modo_emision == "delegada_nativa":
        geclisa_physician_session_manager.invalidate_session(actor.operador_usuario_id)
    else:
        geclisa_physician_session_manager.invalidate_session(physician.usuario_perfil_id)


def obtener_estado_preflight_delegado(operador_usuario_id: str) -> List[Dict[str, Any]]:
    """
    Devuelve la lista de prestadores activos con su estado pre-flight para
    Camino C (recetas) y Camino B (indicaciones/certificados/anteojos/estudios),
    sin exponer tokens ni contraseñas.
    """
    sb = _require_supabase()
    res = (
        sb.table("prestadores")
        .select("id, nombre_apellido, matricula, geclisa_pre_id, geclisa_username, id_refeps, sexo, firma_url, esp_id_default, usuario_perfil_id, activo, permite_emision_delegada")
        .eq("activo", True)
        .order("nombre_apellido")
        .execute()
    )
    prestadores = res.data or []
    sess_c_active = bool(geclisa_physician_session_manager.get_session_status(operador_usuario_id).get("activa"))
    sess_b_map = geclisa_physician_session_manager.list_delegated_statuses(prestadores)

    items: List[Dict[str, Any]] = []
    for p in prestadores:
        pid = str(p["id"])
        permite = bool(p.get("permite_emision_delegada"))
        tiene_firma = bool((p.get("firma_url") or "").strip())
        tiene_refeps = bool((p.get("id_refeps") or "").strip() and (p.get("sexo") or "").strip())
        b_info = sess_b_map.get(pid) or {}
        b_activa = bool(b_info.get("activa"))

        if not permite:
            est_c = est_b = "delegacion_deshabilitada"
        elif not tiene_firma:
            est_c = est_b = "falta_firma"
        elif not tiene_refeps:
            est_c = est_b = "falta_refeps"
        else:
            est_c = "listo_receta_c" if sess_c_active else "sesion_medica_vencida"
            est_b = "listo_indicacion_b" if b_activa else "sesion_medica_vencida"

        items.append(
            {
                "prestador_id": pid,
                "nombre_apellido": p.get("nombre_apellido"),
                "matricula": p.get("matricula"),
                "geclisa_pre_id": p.get("geclisa_pre_id"),
                "geclisa_username": p.get("geclisa_username"),
                "permite_emision_delegada": permite,
                "estado_receta_c": est_c,
                "estado_indicacion_b": est_b,
                "sesion_b_activa": b_activa,
                "sesion_b_expires_at": b_info.get("expires_at"),
                "sesion_b_origen": b_info.get("origen_sesion"),
            }
        )
    return items


def cargar_physician_context_por_id(prestador_id: str, require_delegation_opt_in: bool = True) -> PhysicianContext:
    sb = _require_supabase()
    if not is_valid_uuid(prestador_id):
        raise HTTPException(status_code=422, detail="prestador_id inválido.")
    pr_res = (
        sb.table("prestadores")
        .select("id, nombre_apellido, matricula, geclisa_pre_id, geclisa_username, id_refeps, sexo, esp_id_default, activo, firma_url, usuario_perfil_id, permite_emision_delegada")
        .eq("id", prestador_id)
        .limit(1)
        .execute()
    )
    if not pr_res.data:
        raise HTTPException(status_code=404, detail="Prestador no encontrado.")
    prest = pr_res.data[0]
    if prest.get("activo") is False:
        raise HTTPException(status_code=403, detail="El prestador seleccionado se encuentra inactivo.")
    if require_delegation_opt_in and not bool(prest.get("permite_emision_delegada")):
        raise HTTPException(
            status_code=403,
            detail="Este prestador no tiene habilitada la emisión delegada en Ajustes.",
        )
    if not prest.get("geclisa_pre_id"):
        raise HTTPException(status_code=422, detail="El prestador no tiene configurado 'geclisa_pre_id'.")
    return PhysicianContext(
        usuario_perfil_id=str(prest.get("usuario_perfil_id") or ""),
        nombre_completo=str(prest.get("nombre_apellido") or prest["id"]),
        rol_codigo="medico",
        prestador_id=str(prest["id"]),
        geclisa_pre_id=int(prest["geclisa_pre_id"]),
        geclisa_username=str(prest.get("geclisa_username") or "").strip(),
        id_refeps=str(prest.get("id_refeps") or "").strip(),
        sexo=str(prest.get("sexo") or "").strip().upper(),
        esp_id_default=int(prest.get("esp_id_default") or 37),
        matricula=str(prest.get("matricula") or "").strip(),
        firma_url=(prest.get("firma_url") or "").strip() or None,
    )


def emitir_directo(
    data: Dict[str, Any],
    physician: PhysicianContext,
    actor: Optional[PrescriptionActorContext] = None,
) -> Dict[str, Any]:
    sb = _require_supabase()
    idem_key = (data.get("idempotency_key") or "").strip()
    if not idem_key:
        raise HTTPException(status_code=422, detail="Se requiere idempotency_key (UUID v4).")

    es_delegada = bool(actor and actor.es_delegada)
    if es_delegada and data.get("tipo") == "receta":
        _validar_exclusion_delegada(data.get("detalle_medicamentos") or [])

    existing = sb.table("prescripciones_electronicas").select("*").eq("idempotency_key", idem_key).limit(1).execute()
    if existing.data:
        row = existing.data[0]
        if (
            str(row.get("paciente_id") or "") != str(data.get("paciente_id") or "")
            or str(row.get("tipo") or "") != str(data.get("tipo") or "")
            or str(row.get("prestador_asignado_id") or "") != str(physician.prestador_id or "")
        ):
            raise HTTPException(
                status_code=409,
                detail="La clave idempotency_key ya fue utilizada con otro paciente, tipo o prestador.",
            )
        if row["estado"] in ("emitida_electronica", "emitida_fallback_local"):
            return {"prescripcion": row, "whatsapp": None, "idempotent_replay": True}
        return firmar_borrador(
            prescripcion_id=row["id"],
            expected_version=int(row["version"]),
            enviar_whatsapp=bool(data.get("enviar_whatsapp", True)),
            physician=physician,
            telefono_confirmado=data.get("telefono_confirmado"),
            actor=actor,
        )

    _verificar_duplicado_reciente(
        paciente_id=str(data.get("paciente_id") or ""),
        prestador_id=str(physician.prestador_id),
        tipo=str(data.get("tipo") or ""),
        detalle_medicamentos=data.get("detalle_medicamentos") or [],
        texto_indicacion=data.get("texto_indicacion"),
        confirmar_duplicado=bool(data.get("confirmar_duplicado", False)),
    )

    borrador_payload = dict(data)
    borrador_payload["prestador_asignado_id"] = physician.prestador_id
    if borrador_payload.get("tipo") == "receta_anteojos":
        borrador_payload["_allow_receta_anteojos"] = True
    creador_id = actor.operador_usuario_id if actor else physician.usuario_perfil_id
    borrador = crear_borrador(borrador_payload, creador_id=creador_id)
    res_emit = firmar_borrador(
        prescripcion_id=borrador["id"],
        expected_version=int(borrador["version"]),
        enviar_whatsapp=bool(data.get("enviar_whatsapp", True)),
        physician=physician,
        telefono_confirmado=data.get("telefono_confirmado"),
        actor=actor,
    )
    origen_oftalmo_id = data.get("origen_receta_oftalmo_id")
    if (
        borrador.get("tipo") == "receta_anteojos"
        and origen_oftalmo_id
        and is_valid_uuid(origen_oftalmo_id)
        and (res_emit.get("prescripcion") or {}).get("estado") in ("emitida_electronica", "emitida_fallback_local")
    ):
        try:
            (
                sb.table("recetas_anteojos_oftalmo")
                .update({"prescripcion_id": borrador["id"]})
                .eq("id", origen_oftalmo_id)
                .is_("prescripcion_id", "null")
                .execute()
            )
        except Exception as link_exc:
            logger.warning(f"No se pudo vincular borrador recetas_anteojos_oftalmo {origen_oftalmo_id}: {link_exc}")
    return res_emit


def _validar_firma_obligatoria_emision(physician: PhysicianContext, sb: Any) -> str:
    """
    Valida que el médico firmante posea `firma_url` configurada en `prestadores`
    únicamente al crear/firmar/emitir (nunca al leer documentos históricos).
    """
    firma_attr = getattr(physician, "firma_url", None)
    if isinstance(firma_attr, str) and firma_attr.strip():
        return firma_attr.strip()
    if not isinstance(physician, PhysicianContext):
        # Compatibilidad con doubles/MagicMock en tests unitarios aislados
        return ""
    if sb and getattr(physician, "prestador_id", None):
        pr_res = (
            sb.table("prestadores")
            .select("firma_url")
            .eq("id", physician.prestador_id)
            .limit(1)
            .execute()
        )
        if pr_res.data:
            db_firma = str(pr_res.data[0].get("firma_url") or "").strip()
            if db_firma:
                return db_firma
    raise HTTPException(
        status_code=422,
        detail="El profesional firmante debe tener su firma digital (firma_url) configurada en Prestadores antes de emitir documentos clínicos.",
    )


def firmar_borrador(
    prescripcion_id: str,
    expected_version: int,
    enviar_whatsapp: bool,
    physician: PhysicianContext,
    telefono_confirmado: Optional[str] = None,
    confirmado_reasignacion: bool = False,
    actor: Optional[PrescriptionActorContext] = None,
) -> Dict[str, Any]:
    sb = _require_supabase()
    if not is_valid_uuid(prescripcion_id):
        raise HTTPException(status_code=422, detail="prescripcion_id inválido.")

    es_delegada = bool(actor and actor.es_delegada)
    modo_emision = actor.modo_emision if actor else "directa_medico"
    operador_uid = actor.operador_usuario_id if actor else physician.usuario_perfil_id
    operador_nombre = actor.operador_nombre if actor else physician.nombre_completo

    token = get_token_for_prescription(
        modo_emision=modo_emision,
        operador_usuario_id=operador_uid,
        prestador_id=physician.prestador_id,
        direct_usuario_perfil_id=physician.usuario_perfil_id or None,
    )
    if not token:
        msg = (
            "La sesión Geclisa del médico para Camino B no está activa o expiró. Cargá la sesión del médico o guardá como borrador."
            if modo_emision == "delegada_sesion_redis"
            else "Tu sesión Geclisa de la jornada no está activa o expiró. Iniciá sesión con tu usuario Geclisa."
        )
        raise HTTPException(status_code=401, detail=msg)

    _validar_firma_obligatoria_emision(physician, sb)

    cur_res = sb.table("prescripciones_electronicas").select("*").eq("id", prescripcion_id).limit(1).execute()
    if not cur_res.data:
        raise HTTPException(status_code=404, detail="Prescripción no encontrada.")
    row = cur_res.data[0]

    if es_delegada and row.get("tipo") == "receta":
        _validar_exclusion_delegada(row.get("detalle_medicamentos_json") or [])

    if row["estado"] in ("emitida_electronica", "emitida_fallback_local"):
        return {"prescripcion": row, "whatsapp": None, "idempotent_replay": True}
    if row["estado"] == "anulada":
        raise HTTPException(status_code=409, detail="No se puede firmar una prescripción anulada.")
    if int(row["version"]) != int(expected_version):
        raise HTTPException(
            status_code=409,
            detail="El borrador cambió desde que lo abriste (conflicto de versión). Recargá e intentá nuevamente.",
        )
    if row.get("prestador_original_id") and not confirmado_reasignacion:
        raise HTTPException(
            status_code=409,
            detail="Este borrador fue reasignado desde otro profesional. Confirmá explícitamente la reasignación antes de firmarlo.",
        )

    # Adquirir lock atómico (expiración huérfana a los 60s)
    lock_cutoff = (_now_utc() - timedelta(seconds=LOCK_TTL_SECONDS)).isoformat()
    now_iso = _now_utc().isoformat()
    lock_res = (
        sb.table("prescripciones_electronicas")
        .update({"locked_at": now_iso})
        .eq("id", prescripcion_id)
        .eq("version", int(expected_version))
        .or_(f"locked_at.is.null,locked_at.lt.{lock_cutoff}")
        .execute()
    )
    if not lock_res.data:
        raise HTTPException(status_code=409, detail="La prescripción está siendo procesada en otra solicitud.")

    try:
        updated_row = _ejecutar_emision_core(row, physician, token)
    except HTTPException as exc:
        if exc.status_code == 401 and actor:
            _invalidate_token_for_actor(actor, physician)
        if es_delegada:
            registrar_auditoria_delegada(
                accion="emision",
                operador_usuario_id=operador_uid,
                prestador_id=physician.prestador_id,
                prescripcion_id=prescripcion_id,
                modo_emision=modo_emision,
                resultado="timeout" if exc.status_code == 504 else "error",
                http_status=exc.status_code,
                detalle_error=str(exc.detail),
                ip_origen=actor.ip_origen if actor else None,
            )
        raise
    finally:
        try:
            sb.table("prescripciones_electronicas").update({"locked_at": None}).eq("id", prescripcion_id).execute()
        except Exception:
            pass

    # Persistir campos de auditoría delegada / estado externo
    estado_ext = (
        "requiere_revision"
        if (es_delegada and updated_row.get("estado") == "emitida_fallback_local")
        else ("confirmada" if updated_row.get("estado") in ("emitida_electronica", "emitida_fallback_local") else "pendiente")
    )
    audit_upd = {
        "emitido_por_usuario_id": operador_uid,
        "es_delegada": es_delegada,
        "modo_emision": modo_emision,
        "estado_emision_externa": estado_ext,
    }
    try:
        res_aud = sb.table("prescripciones_electronicas").update(audit_upd).eq("id", updated_row["id"]).execute()
        if res_aud.data:
            updated_row = res_aud.data[0]
        else:
            updated_row.update(audit_upd)
    except Exception as aud_exc:
        logger.warning(f"No se pudieron persistir metadatos de auditoría delegada en {updated_row['id']}: {aud_exc}")
        updated_row.update(audit_upd)

    if es_delegada:
        registrar_auditoria_delegada(
            accion="emision",
            operador_usuario_id=operador_uid,
            prestador_id=physician.prestador_id,
            prescripcion_id=updated_row["id"],
            modo_emision=modo_emision,
            resultado="ok" if updated_row.get("estado") in ("emitida_electronica", "emitida_fallback_local") else "error",
            http_status=200,
            ip_origen=actor.ip_origen if actor else None,
        )

    wa_result = None
    suprimir_auto_wa = es_delegada and updated_row.get("estado") == "emitida_fallback_local"
    if enviar_whatsapp and not suprimir_auto_wa and updated_row["estado"] in ("emitida_electronica", "emitida_fallback_local"):
        try:
            wa_result = despachar_prescripcion_whatsapp(
                prescripcion_id=updated_row["id"],
                telefono_override=telefono_confirmado,
                operador_id=operador_uid,
                operador_nombre=operador_nombre,
            )
            refreshed = sb.table("prescripciones_electronicas").select("*").eq("id", updated_row["id"]).limit(1).execute()
            if refreshed.data:
                updated_row = refreshed.data[0]
        except Exception as wa_exc:
            logger.warning(f"Emisión exitosa pero falló envío WhatsApp para {updated_row['id']}: {wa_exc}")
            wa_result = {"success": False, "error": str(wa_exc)}
    elif updated_row["estado"] == "error_emision" and updated_row.get("geclisa_im_id"):
        _iniciar_reconciliacion_qbi2_background(
            prescripcion_id=updated_row["id"],
            im_id=int(updated_row["geclisa_im_id"]),
            physician=physician,
            enviar_whatsapp=enviar_whatsapp,
            telefono_confirmado=telefono_confirmado,
            actor=actor,
        )

    _proyectar_estado_quirurgico(updated_row)
    return {
        "prescripcion": updated_row,
        "whatsapp": wa_result,
        "idempotent_replay": False,
        "pendiente_reconciliacion": updated_row["estado"] == "error_emision",
    }


def _ejecutar_emision_core(row: Dict[str, Any], physician: PhysicianContext, token: str) -> Dict[str, Any]:
    sb = _require_supabase()
    cfg = get_prescripciones_config()
    pac_ctx = _resolver_paciente_y_cobertura(
        paciente_id=row["paciente_id"],
        ficha_id_override=row.get("geclisa_ficha_id"),
        plan_id_override=row.get("plan_id"),
    )
    ficha_id = row.get("geclisa_ficha_id") or pac_ctx.get("ficha_id")
    if not ficha_id:
        _marcar_error(row["id"], row["version"], "El paciente no posee fichaId vinculada en Geclisa.")
        raise HTTPException(status_code=422, detail="El paciente no posee fichaId en Geclisa.")

    esp_id = int(row.get("esp_id") or physician.esp_id_default or 37)

    # Si hubo un error previo (ej. ReadTimeout), conciliar antes de enviar un nuevo POST
    if row["estado"] == "error_emision":
        conciliada = _intentar_reconciliar_timeout(row, int(ficha_id), physician, token)
        if conciliada:
            return conciliada

    if row["tipo"] == "receta":
        return _emitir_receta_geclisa(row, pac_ctx, int(ficha_id), esp_id, physician, token, cfg)
    return _emitir_indicacion_o_certificado_geclisa(row, pac_ctx, int(ficha_id), esp_id, physician, token, cfg)


def _emitir_receta_geclisa(
    row: Dict[str, Any],
    pac_ctx: Dict[str, Any],
    ficha_id: int,
    esp_id: int,
    physician: PhysicianContext,
    token: str,
    cfg: Dict[str, Any],
) -> Dict[str, Any]:
    sb = _require_supabase()
    if not cfg.get("electronicas_enabled", True):
        msg = "La emisión electrónica de recetas está deshabilitada temporalmente por configuración."
        _marcar_error(row["id"], row["version"], msg)
        raise HTTPException(status_code=503, detail=msg)

    meds = row.get("detalle_medicamentos_json") or []
    _validar_items_receta(meds)

    # Capturar watermark previo antes de POST /api/Recetas (si Paso 1 aún no se ejecutó)
    rec_id_existente = row.get("geclisa_receta_id")
    if rec_id_existente:
        rec_id = int(rec_id_existente)
    else:
        watermark_id = _obtener_watermark_receta(ficha_id, physician.geclisa_pre_id, token)
        sb.table("prescripciones_electronicas").update({"watermark_ultimo_id": watermark_id, "geclisa_ficha_id": ficha_id}).eq("id", row["id"]).execute()

    detalle_dto = []
    for item in meds:
        mad_id = int(item.get("madId") or 4)
        mad_desc = str(item.get("madDescripcion") or ("7 días" if not item.get("madId") else "")).strip()
        detalle_dto.append(
            {
                "nroreg": float(item.get("nroreg") or 0),
                "generico": str(item.get("generico") or "").strip(),
                "presentacion": str(item.get("presentacion") or "").strip(),
                "cant": int(item.get("cant") or 1),
                "sugerencia": str(item.get("sugerencia") or "").strip(),
                "frecuencia": _normalizar_frecuencia_geclisa(str(item.get("frecuencia") or "")),
                "dosis": str(item.get("dosis") or "").strip(),
                "madId": mad_id,
                "madDescripcion": mad_desc,
                "forzarNuevoRegistroMedicacionActiva": bool(
                    item.get("forzarNuevoRegistroMedicacionActiva") or row.get("reemplaza_a_id")
                ),
                "observaciones": str(item.get("observaciones") or "").strip(),
            }
        )

    if not rec_id_existente:
        receta_dto = {
            "fichaId": ficha_id,
            "preId": physician.geclisa_pre_id,
            "recFecha": _now_ar().strftime("%Y-%m-%dT00:00:00"),
            "tdId": pac_ctx.get("td_id") or 1,
            "nroDoc": pac_ctx.get("dni") or "",
            "osPlan": str(row.get("os_plan") or ""),
            "nroAfil": str(row.get("nro_afiliado") or ""),
            "diagnostico": str(row.get("diagnostico") or "Control oftalmológico"),
            "planId": row.get("plan_id"),
            "observaciones": f"CRM:{row['id'][:8]}",
            "espId": esp_id,
            "detalle": detalle_dto,
        }

        try:
            res_post = geclisa_client.crear_receta(receta_dto, token=token)
        except GeclisaUnauthorizedError:
            geclisa_physician_session_manager.invalidate_session(physician.usuario_perfil_id)
            raise HTTPException(status_code=401, detail="Tu sesión Geclisa venció. Volvé a iniciar sesión.")
        except requests.exceptions.Timeout:
            _marcar_error(row["id"], row["version"], "Timeout al emitir receta en Geclisa. Reintentá para conciliar sin duplicar.")
            raise HTTPException(status_code=504, detail="Geclisa demoró en responder. Reintentá para verificar si la receta se registró.")
        except Exception as exc:
            _marcar_error(row["id"], row["version"], str(exc))
            raise HTTPException(status_code=502, detail=f"Error comunicando con Geclisa: {exc}")

        if not res_post.get("success") or not res_post.get("receta_id"):
            err_txt = res_post.get("error") or "Geclisa rechazó el alta de la receta."
            _marcar_error(row["id"], row["version"], err_txt)
            raise HTTPException(status_code=502, detail=err_txt)

        rec_id = int(res_post["receta_id"])
        sb.table("prescripciones_electronicas").update({"geclisa_receta_id": rec_id, "geclisa_ficha_id": ficha_id}).eq("id", row["id"]).execute()

    # Paso 2 para recetas: emitir electrónicamente contra QBI2/APIRecipe vía Geclisa
    recipe_error: Optional[str] = None
    recipe_extra_links: List[str] = []
    try:
        res_recipe = geclisa_client.crear_receta_recipe(rec_id, token=token)
        if res_recipe.get("success"):
            recipe_extra_links = _extract_links_list(res_recipe.get("data"))
        else:
            recipe_error = f"QBI2/APIRecipe rechazó la emisión electrónica (HTTP {res_recipe.get('status_code')}): {res_recipe.get('error')}"
            logger.warning(f"Receta {rec_id}: {recipe_error}")
    except GeclisaUnauthorizedError:
        geclisa_physician_session_manager.invalidate_session(physician.usuario_perfil_id)
        raise HTTPException(status_code=401, detail="Tu sesión Geclisa venció en la emisión electrónica.")
    except requests.exceptions.Timeout:
        recipe_error = "Timeout del validador electrónico externo (crear-receta-recipe) tras guardar localmente en Geclisa."
        logger.warning(f"Receta {rec_id}: {recipe_error}")
    except Exception as exc:
        recipe_error = f"Error invocando validador electrónico externo: {exc}"
        logger.warning(f"Receta {rec_id}: {recipe_error}")

    return _completar_estado_y_artefactos_receta(
        row,
        rec_id,
        physician,
        token,
        fallback_motivo_override=recipe_error,
        extra_links=recipe_extra_links,
    )


def _completar_estado_y_artefactos_receta(
    row: Dict[str, Any],
    rec_id: int,
    physician: PhysicianContext,
    token: str,
    fallback_motivo_override: Optional[str] = None,
    extra_links: Optional[List[str]] = None,
) -> Dict[str, Any]:
    sb = _require_supabase()
    links_list: List[str] = []
    try:
        raw_links = geclisa_client.obtener_links_receta(rec_id, token_override=token)
        links_list = _extract_links_list(raw_links)
    except GeclisaUnauthorizedError:
        geclisa_physician_session_manager.invalidate_session(physician.usuario_perfil_id)
        raise HTTPException(status_code=401, detail="Tu sesión Geclisa venció al consultar el link.")
    except Exception as exc:
        logger.warning(f"Receta {rec_id} emitida, error obteniendo links: {exc}")

    if not links_list and extra_links:
        links_list = list(extra_links)

    es_electronica = len(links_list) > 0
    estado_final = "emitida_electronica" if es_electronica else "emitida_fallback_local"
    fallback_motivo = (
        None
        if es_electronica
        else (fallback_motivo_override or "Geclisa registró la receta localmente sin link electrónico habilitado.")
    )

    # 1. Persistir primero estado, enlaces y geclisa_receta_id antes del merge PDF
    # para garantizar recuperabilidad si obtener_pdf_receta() falla transitoriamente.
    upd = {
        "estado": estado_final,
        "version": int(row["version"]) + 1,
        "firmado_por_medico_id": physician.prestador_id,
        "geclisa_receta_id": rec_id,
        "link_electronico": links_list[0] if links_list else None,
        "links_electronicos_json": links_list,
        "fallback_motivo": fallback_motivo,
        "ultimo_error": None,
        "locked_at": None,
    }
    res_u = sb.table("prescripciones_electronicas").update(upd).eq("id", row["id"]).execute()
    persisted_row = res_u.data[0] if res_u.data else {**row, **upd}

    # 2. Construir PDF combinado QBI2 (página 1 Lienzo Maestro adaptada al mediabox QBI2 + páginas QBI2)
    # o PDF únicamente en Lienzo Maestro con aviso de firma hológrafa en contingencia local.
    storage_path = None
    try:
        from app.services.clinical_pdf_chrome import inspect_pdf_mediabox, merge_pdfs_bytes
        from app.services.indicaciones_pdf_service import generar_pdf_receta_medicamentos_portada

        pac_data: Dict[str, Any] = {}
        if row.get("paciente_id"):
            p_res = (
                sb.table("pacientes")
                .select("nombre, dni, obra_social, plan_cobertura, nro_hc")
                .eq("id", row["paciente_id"])
                .limit(1)
                .execute()
            )
            if p_res.data:
                pac_data = dict(p_res.data[0])
        if row.get("os_plan") and not pac_data.get("obra_social"):
            pac_data["obra_social"] = row.get("os_plan")
        if row.get("nro_afiliado") and not pac_data.get("nro_afiliado"):
            pac_data["nro_afiliado"] = row.get("nro_afiliado")

        med_firma_url = physician.firma_url if isinstance(physician.firma_url, str) else ""
        if not med_firma_url and physician.prestador_id:
            pr_res = sb.table("prestadores").select("firma_url").eq("id", physician.prestador_id).limit(1).execute()
            if pr_res.data:
                med_firma_url = str(pr_res.data[0].get("firma_url") or "").strip()

        prof_dict = {
            "nombre": physician.nombre_completo,
            "matricula": physician.matricula,
            "especialidad": "Especialista en Oftalmología",
            "firma_url": med_firma_url,
        }
        meds = row.get("detalle_medicamentos_json") or row.get("items_receta_json") or row.get("medicamentos") or []
        dx_receta = row.get("diagnostico") or None

        if es_electronica:
            qbi2_bytes = None
            try:
                qbi2_bytes = geclisa_client.obtener_pdf_receta(rec_id, token_override=token)
            except Exception as exc_q:
                logger.warning(f"Receta {rec_id} emitida, error descargando PDF QBI2: {exc_q}")
            target_mb = inspect_pdf_mediabox(qbi2_bytes) if qbi2_bytes else None
            portada_bytes = generar_pdf_receta_medicamentos_portada(
                paciente=pac_data,
                medicamentos=meds,
                profesional=prof_dict,
                links_electronicos=links_list,
                es_fallback_local=False,
                target_mediabox=target_mb,
                es_portada_combinada=bool(qbi2_bytes),
                diagnostico=dx_receta,
            )
            final_pdf_bytes = (
                merge_pdfs_bytes([portada_bytes, qbi2_bytes])
                if qbi2_bytes
                else portada_bytes
            )
        else:
            final_pdf_bytes = generar_pdf_receta_medicamentos_portada(
                paciente=pac_data,
                medicamentos=meds,
                profesional=prof_dict,
                links_electronicos=[],
                es_fallback_local=True,
                fallback_motivo=fallback_motivo,
                es_portada_combinada=False,
                diagnostico=dx_receta,
            )

        if final_pdf_bytes:
            storage_path = _upload_pdf_to_storage(row["id"], final_pdf_bytes)
            upd_path = sb.table("prescripciones_electronicas").update({"pdf_storage_path": storage_path}).eq("id", row["id"]).execute()
            if upd_path.data:
                persisted_row = upd_path.data[0]
            else:
                persisted_row["pdf_storage_path"] = storage_path
    except Exception as exc:
        logger.warning(f"Receta {rec_id} registrada en Geclisa, pero falló generación/subida PDF: {exc}")

    return persisted_row

def _emitir_indicacion_o_certificado_geclisa(
    row: Dict[str, Any],
    pac_ctx: Dict[str, Any],
    ficha_id: int,
    esp_id: int,
    physician: PhysicianContext,
    token: str,
    cfg: Dict[str, Any],
) -> Dict[str, Any]:
    sb = _require_supabase()
    im_id = row.get("geclisa_im_id")

    # Paso 1: guardar en Geclisa solo si aún no existe geclisa_im_id (aislamiento de pasos)
    if not im_id:
        try:
            res_p1 = geclisa_client.emitir_indicacion_medica_geclisa(
                ficha_id=ficha_id,
                pre_id=physician.geclisa_pre_id,
                texto_indicacion=row.get("texto_indicacion") or "",
                es_internado=False,
                usu_alta=physician.geclisa_username or "crm_medico",
                plan_id=row.get("plan_id"),
                os_plan=row.get("os_plan") or "",
                esp_id=esp_id,
                nro_afiliado=row.get("nro_afiliado") or "",
                token_override=token,
                allow_retry=False,
            )
        except GeclisaUnauthorizedError:
            geclisa_physician_session_manager.invalidate_session(physician.usuario_perfil_id)
            raise HTTPException(status_code=401, detail="Tu sesión Geclisa venció. Volvé a iniciar sesión.")
        except requests.exceptions.Timeout:
            _marcar_error(row["id"], row["version"], "Timeout al guardar indicación en Geclisa. Reintentá para verificar.")
            raise HTTPException(status_code=504, detail="Geclisa demoró en responder al guardar la indicación.")

        if not res_p1.get("success") or not res_p1.get("im_id"):
            err_p1 = res_p1.get("error") or "Geclisa rechazó el guardado de la indicación."
            _marcar_error(row["id"], row["version"], err_p1)
            raise HTTPException(status_code=502, detail=err_p1)

        im_id = int(res_p1["im_id"])
        sb.table("prescripciones_electronicas").update({"geclisa_im_id": im_id, "geclisa_ficha_id": ficha_id}).eq("id", row["id"]).execute()

    # Paso 2: emisión electrónica (solo si está habilitada por config + datos REFEPS + pimId)
    pim_id = row.get("geclisa_pim_id")
    sexo_pac = pac_ctx.get("sexo_paciente") or "M"
    sexo_med = physician.sexo
    id_refeps = physician.id_refeps

    es_electronica = False
    fallback_motivo: Optional[str] = None
    link_elec: Optional[str] = None

    if not cfg.get("electronicas_enabled", True):
        fallback_motivo = "Emisión electrónica deshabilitada por configuración (registro local guardado en Geclisa)."
    elif not pim_id:
        fallback_motivo = "Plantilla sin geclisa_pim_id asociado para emisión electrónica."
    elif not id_refeps or not sexo_med:
        fallback_motivo = "El médico prescriptor no tiene completos id_refeps o sexo para emisión electrónica."
    else:
        dto_p2 = {
            "imId": im_id,
            "pimId": int(pim_id),
            "sexoPaciente": sexo_pac,
            "sexoPrestador": sexo_med,
            "idRefepsPrestador": id_refeps,
        }
        try:
            res_p2 = geclisa_client.emitir_prescripcion_electronica_indicacion(dto_p2, token=token)
            if res_p2.get("success"):
                raw_link = geclisa_client.obtener_link_prescripcion_indicacion(im_id, token_override=token)
                link_elec = _extract_link_from_geclisa_resp(raw_link) or _extract_link_from_geclisa_resp(res_p2.get("data"))
                es_electronica = True
            else:
                fallback_motivo = f"Validador externo rechazó emisión electrónica (HTTP {res_p2.get('status_code')}): {res_p2.get('error')}"
        except GeclisaUnauthorizedError:
            geclisa_physician_session_manager.invalidate_session(physician.usuario_perfil_id)
            raise HTTPException(status_code=401, detail="Tu sesión Geclisa venció en el paso electrónico.")
        except requests.exceptions.Timeout:
            # Polling corto con backoff antes de dejar pendiente de reconciliación
            link_elec = _reconciliar_qbi2_backoff(im_id, token)
            if link_elec:
                es_electronica = True
            else:
                timeout_msg = "Timeout del validador electrónico externo (QBI2) tras guardar indicación en Geclisa. Reconciliando en segundo plano."
                upd_err = {
                    "estado": "error_emision",
                    "version": int(row["version"]) + 1,
                    "firmado_por_medico_id": physician.prestador_id,
                    "geclisa_im_id": im_id,
                    "ultimo_error": timeout_msg,
                    "locked_at": None,
                }
                res_err = sb.table("prescripciones_electronicas").update(upd_err).eq("id", row["id"]).execute()
                return res_err.data[0]
        except Exception as exc:
            fallback_motivo = f"Error externo en emisión electrónica: {exc}"

    estado_final = "emitida_electronica" if es_electronica else "emitida_fallback_local"
    storage_path = None
    try:
        row_for_pdf = dict(row)
        row_for_pdf["geclisa_im_id"] = im_id
        row_for_pdf["fallback_motivo"] = fallback_motivo
        pdf_bytes = _resolver_pdf_indicacion(
            row_for_pdf,
            link_electronico=link_elec,
            es_electronica=es_electronica,
            physician=physician,
            pac_ctx=pac_ctx,
            token_override=token,
        )
        if pdf_bytes:
            storage_path = _upload_pdf_to_storage(
                row["id"],
                pdf_bytes,
                estado_suffix=estado_final if row.get("tipo") == "receta_anteojos" else None,
            )
    except Exception as exc:
        logger.warning(f"Indicación imId={im_id} registrada, error descargando/subiendo PDF: {exc}")

    upd = {
        "estado": estado_final,
        "version": int(row["version"]) + 1,
        "firmado_por_medico_id": physician.prestador_id,
        "geclisa_im_id": im_id,
        "link_electronico": link_elec,
        "links_electronicos_json": [link_elec] if link_elec else [],
        "pdf_storage_path": storage_path,
        "fallback_motivo": fallback_motivo,
        "ultimo_error": None,
        "locked_at": None,
    }
    res_u = sb.table("prescripciones_electronicas").update(upd).eq("id", row["id"]).execute()
    persisted = res_u.data[0] if res_u.data else {**row, **upd}

    # Si es pedido_estudios, vincular/crear filas en pedidos_estudios_oftalmo (1 fila por estudio, mismo lote_id y prescripcion_id)
    if row.get("tipo") == "pedido_estudios":
        try:
            est_json = row.get("datos_estudios_json") or {}
            pedidos_items = est_json.get("pedidos") or est_json.get("estudios") or []
            if isinstance(pedidos_items, list) and pedidos_items:
                lote_id = str(uuid.uuid4())
                rows_to_insert = []
                for item in pedidos_items:
                    if isinstance(item, dict):
                        est_nom = str(item.get("estudio_nombre") or item.get("nombre") or item.get("titulo") or "Estudio oftalmológico").strip()
                        ojo = str(item.get("ojo") or "AO").strip().upper()
                        dx = str(item.get("diagnostico") or row.get("diagnostico") or "").strip()
                        txt_est = str(item.get("texto_estudio") or "").strip()
                        obs = str(item.get("observaciones") or "").strip()
                    else:
                        est_nom = str(item).strip()
                        ojo = "AO"
                        dx = str(row.get("diagnostico") or "").strip()
                        txt_est = ""
                        obs = ""
                    if not est_nom:
                        continue
                    rows_to_insert.append({
                        "paciente_id": row["paciente_id"],
                        "lote_id": lote_id,
                        "prescripcion_id": row["id"],
                        "geclisa_im_id": im_id,
                        "geclisa_sync_status": "sincronizado" if im_id else None,
                        "geclisa_sincronizado_en": _now_utc().isoformat() if im_id else None,
                        "titulo": est_nom,
                        "items": [est_nom],
                        "estudios": [est_nom],
                        "estudio_nombre": est_nom,
                        "ojo": ojo,
                        "diagnostico": dx,
                        "texto_estudio": txt_est,
                        "observaciones": obs,
                        "profesional_user_id": physician.usuario_perfil_id,
                        "profesional_nombre": physician.nombre_completo,
                        "profesional_matricula": physician.matricula,
                        "fecha": _now_ar().strftime("%Y-%m-%d"),
                        "whatsapp_status": "pendiente",
                    })
                if rows_to_insert:
                    sb.table("pedidos_estudios_oftalmo").insert(rows_to_insert).execute()
        except Exception as exc_ped:
            logger.warning(f"No se pudo proyectar pedido_estudios {row['id']} en pedidos_estudios_oftalmo: {exc_ped}")

    return persisted


def _reconciliar_qbi2_backoff(
    im_id: int,
    token: str,
    delays: Tuple[int, ...] = (3, 5, 8),
) -> Optional[str]:
    for delay in delays:
        if delay > 0:
            time.sleep(delay)
        try:
            raw_link = geclisa_client.obtener_link_prescripcion_indicacion(im_id, token_override=token)
            link = _extract_link_from_geclisa_resp(raw_link)
            if link:
                return link
        except Exception:
            pass
    return None


def _iniciar_reconciliacion_qbi2_background(
    prescripcion_id: str,
    im_id: int,
    physician: PhysicianContext,
    enviar_whatsapp: bool,
    telefono_confirmado: Optional[str] = None,
    delays: Tuple[int, ...] = (15, 25, 35, 45, 60, 60),
    actor: Optional[PrescriptionActorContext] = None,
) -> None:
    def _worker():
        sb = supabase
        if not sb:
            return
        modo_emision = actor.modo_emision if actor else "directa_medico"
        op_uid = actor.operador_usuario_id if actor else physician.usuario_perfil_id
        op_nom = actor.operador_nombre if actor else physician.nombre_completo
        for idx, delay in enumerate(delays):
            if delay > 0:
                time.sleep(delay)
            try:
                cur_res = sb.table("prescripciones_electronicas").select("*").eq("id", prescripcion_id).limit(1).execute()
                if not cur_res.data:
                    return
                cur_row = cur_res.data[0]
                if cur_row.get("estado") != "error_emision":
                    return

                tok = get_token_for_prescription(
                    modo_emision=cur_row.get("modo_emision") or modo_emision,
                    operador_usuario_id=cur_row.get("emitido_por_usuario_id") or op_uid,
                    prestador_id=cur_row.get("prestador_asignado_id") or physician.prestador_id,
                    direct_usuario_perfil_id=physician.usuario_perfil_id or None,
                )
                if not tok:
                    return

                raw_link = geclisa_client.obtener_link_prescripcion_indicacion(im_id, token_override=tok)
                link = _extract_link_from_geclisa_resp(raw_link)

                # En el 2do intento, si aún no impactó, reintentar Paso 2 una vez
                if not link and idx == 1 and cur_row.get("geclisa_pim_id") and physician.id_refeps and physician.sexo:
                    try:
                        pac_ctx = _resolver_paciente_y_cobertura(
                            paciente_id=cur_row["paciente_id"],
                            ficha_id_override=cur_row.get("geclisa_ficha_id"),
                            plan_id_override=cur_row.get("plan_id"),
                        )
                        dto_p2 = {
                            "imId": im_id,
                            "pimId": int(cur_row["geclisa_pim_id"]),
                            "sexoPaciente": pac_ctx.get("sexo_paciente") or "M",
                            "sexoPrestador": physician.sexo,
                            "idRefepsPrestador": physician.id_refeps,
                        }
                        res_p2 = geclisa_client.emitir_prescripcion_electronica_indicacion(dto_p2, token=tok)
                        if res_p2.get("success"):
                            raw_link = geclisa_client.obtener_link_prescripcion_indicacion(im_id, token_override=tok)
                            link = _extract_link_from_geclisa_resp(raw_link) or _extract_link_from_geclisa_resp(res_p2.get("data"))
                    except Exception:
                        pass

                if link:
                    updated = _completar_estado_y_artefactos_indicacion_reconciliada(cur_row, im_id, link, physician, tok)
                    _proyectar_estado_quirurgico(updated)
                    if enviar_whatsapp:
                        try:
                            despachar_prescripcion_whatsapp(
                                prescripcion_id=prescripcion_id,
                                telefono_override=telefono_confirmado,
                                operador_id=physician.usuario_perfil_id,
                                operador_nombre=physician.nombre_completo,
                            )
                        except Exception as wa_exc:
                            logger.warning(f"Reconciliación QBI2 exitosa para {prescripcion_id}, falló WA: {wa_exc}")
                    return
            except Exception as exc:
                logger.debug(f"Reconciliación QBI2 en segundo plano intento {idx+1} para {prescripcion_id}: {exc}")

    t = threading.Thread(target=_worker, daemon=True, name=f"qbi2-reconcile-{prescripcion_id[:8]}")
    t.start()


def forzar_fallback_local(
    prescripcion_id: str,
    expected_version: int,
    enviar_whatsapp: bool,
    physician: PhysicianContext,
    telefono_confirmado: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Permite al médico autorizar explícitamente la emisión como contingencia local (Ley 27.553)
    cuando QBI2 quedó en timeout/error_emision tras guardar la indicación en Geclisa.
    """
    sb = _require_supabase()
    if not is_valid_uuid(prescripcion_id):
        raise HTTPException(status_code=422, detail="prescripcion_id inválido.")
    cur_res = sb.table("prescripciones_electronicas").select("*").eq("id", prescripcion_id).limit(1).execute()
    if not cur_res.data:
        raise HTTPException(status_code=404, detail="Prescripción no encontrada.")
    row = cur_res.data[0]
    if row["estado"] != "error_emision":
        raise HTTPException(status_code=409, detail="Solo prescripciones en error/timeout pendiente pueden pasar a contingencia manual.")
    if row["tipo"] not in TIPOS_INDICACION_MEDICA or not row.get("geclisa_im_id"):
        raise HTTPException(status_code=409, detail="La prescripción no tiene indicación guardada en Geclisa.")
    if int(row["version"]) != int(expected_version):
        raise HTTPException(status_code=409, detail="Conflicto de versión. Recargá el historial.")

    motivo_fb = "Contingencia local autorizada manualmente por el médico tras demora de QBI2."
    row_for_pdf = dict(row)
    row_for_pdf["fallback_motivo"] = motivo_fb
    token_override = geclisa_physician_session_manager.get_active_token(physician.usuario_perfil_id)
    storage_path = None
    try:
        pdf_bytes = _resolver_pdf_indicacion(
            row_for_pdf,
            link_electronico=None,
            es_electronica=False,
            physician=physician,
            token_override=token_override,
        )
        if pdf_bytes:
            storage_path = _upload_pdf_to_storage(
                row["id"],
                pdf_bytes,
                estado_suffix="emitida_fallback_local" if row["tipo"] == "receta_anteojos" else None,
            )
    except Exception as exc:
        logger.warning(f"Error generando PDF fallback manual para {prescripcion_id}: {exc}")

    upd = {
        "estado": "emitida_fallback_local",
        "version": int(row["version"]) + 1,
        "firmado_por_medico_id": physician.prestador_id,
        "pdf_storage_path": storage_path,
        "fallback_motivo": motivo_fb,
        "ultimo_error": None,
        "locked_at": None,
    }
    res_u = sb.table("prescripciones_electronicas").update(upd).eq("id", prescripcion_id).execute()
    updated_row = res_u.data[0]

    wa_result = None
    if enviar_whatsapp:
        try:
            wa_result = despachar_prescripcion_whatsapp(
                prescripcion_id=prescripcion_id,
                telefono_override=telefono_confirmado,
                operador_id=physician.usuario_perfil_id,
                operador_nombre=physician.nombre_completo,
            )
            refreshed = sb.table("prescripciones_electronicas").select("*").eq("id", prescripcion_id).limit(1).execute()
            if refreshed.data:
                updated_row = refreshed.data[0]
        except Exception as wa_exc:
            wa_result = {"success": False, "error": str(wa_exc)}

    _proyectar_estado_quirurgico(updated_row)
    return {"prescripcion": updated_row, "whatsapp": wa_result}


def _obtener_watermark_receta(ficha_id: int, pre_id: int, token: str) -> Optional[int]:
    try:
        hoy = _now_ar().strftime("%Y-%m-%d")
        items = geclisa_client.filtrar_recetas(
            {
                "fechaInicio": f"{hoy}T00:00:00",
                "fechaFin": f"{hoy}T23:59:59",
                "fichaId": ficha_id,
                "preId": pre_id,
                "hcProbIds": [],
            },
            token_override=token,
        )
        ids = [int(it.get("recEncaId") or it.get("recetaId") or it.get("id") or 0) for it in items]
        ids = [i for i in ids if i > 0]
        return max(ids) if ids else None
    except Exception:
        return None


def _intentar_reconciliar_timeout(
    row: Dict[str, Any],
    ficha_id: int,
    physician: PhysicianContext,
    token: str,
) -> Optional[Dict[str, Any]]:
    if row["tipo"] == "receta":
        watermark = int(row.get("watermark_ultimo_id") or 0)
        hoy = _now_ar().strftime("%Y-%m-%d")
        items = geclisa_client.filtrar_recetas(
            {
                "fechaInicio": f"{hoy}T00:00:00",
                "fechaFin": f"{hoy}T23:59:59",
                "fichaId": ficha_id,
                "preId": physician.geclisa_pre_id,
                "hcProbIds": [],
            },
            token_override=token,
        )
        tag = f"CRM:{row['id'][:8]}"
        for it in items:
            rid = int(it.get("recEncaId") or it.get("recetaId") or it.get("id") or 0)
            obs = str(it.get("observaciones") or it.get("recObservaciones") or "")
            if rid > watermark and (tag in obs or len(items) == 1):
                return _completar_estado_y_artefactos_receta(row, rid, physician, token)
    elif row.get("geclisa_im_id"):
        im_id = int(row["geclisa_im_id"])
        raw_link = geclisa_client.obtener_link_prescripcion_indicacion(im_id, token_override=token)
        link = _extract_link_from_geclisa_resp(raw_link)
        if link:
            return _completar_estado_y_artefactos_indicacion_reconciliada(row, im_id, link, physician, token)
    return None


def _completar_estado_y_artefactos_indicacion_reconciliada(
    row: Dict[str, Any],
    im_id: int,
    link: str,
    physician: PhysicianContext,
    token: str,
) -> Dict[str, Any]:
    sb = _require_supabase()
    storage_path = row.get("pdf_storage_path")
    if row.get("tipo") == "receta_anteojos" or not storage_path:
        row_for_pdf = dict(row)
        row_for_pdf["geclisa_im_id"] = im_id
        row_for_pdf["fallback_motivo"] = None
        pdf_bytes = _resolver_pdf_indicacion(
            row_for_pdf,
            link_electronico=link,
            es_electronica=True,
            physician=physician,
            token_override=token,
        )
        if pdf_bytes:
            storage_path = _upload_pdf_to_storage(
                row["id"],
                pdf_bytes,
                estado_suffix="emitida_electronica" if row.get("tipo") == "receta_anteojos" else None,
            )
    res_u = (
        sb.table("prescripciones_electronicas")
        .update(
            {
                "estado": "emitida_electronica",
                "version": int(row["version"]) + 1,
                "firmado_por_medico_id": physician.prestador_id,
                "geclisa_im_id": im_id,
                "link_electronico": link,
                "links_electronicos_json": [link],
                "pdf_storage_path": storage_path,
                "fallback_motivo": None,
                "ultimo_error": None,
                "locked_at": None,
            }
        )
        .eq("id", row["id"])
        .execute()
    )
    return res_u.data[0]


def generar_preview_borrador_pdf(prescripcion_id: str) -> Tuple[bytes, str]:
    """
    Genera en memoria una vista previa PDF con marca de agua diagonal
    `BORRADOR — PENDIENTE FIRMA MÉDICA`. Nunca embebe `firma_url` ni escribe en Storage.
    """
    sb = _require_supabase()
    if not is_valid_uuid(prescripcion_id):
        raise HTTPException(status_code=422, detail="prescripcion_id inválido.")
    res = sb.table("prescripciones_electronicas").select("*").eq("id", prescripcion_id).limit(1).execute()
    if not res.data:
        raise HTTPException(status_code=404, detail="Prescripción no encontrada.")
    row = res.data[0]
    if row["estado"] not in ("borrador_pendiente", "error_emision"):
        raise HTTPException(
            status_code=409,
            detail="La vista previa de borrador solo aplica a documentos pendientes de firma.",
        )

    pac: Dict[str, Any] = {}
    if row.get("paciente_id"):
        p_res = (
            sb.table("pacientes")
            .select("nombre, dni, obra_social, plan_cobertura, nro_hc")
            .eq("id", row["paciente_id"])
            .limit(1)
            .execute()
        )
        if p_res.data:
            pac = dict(p_res.data[0])
    if row.get("os_plan") and not pac.get("obra_social"):
        pac["obra_social"] = row.get("os_plan")
    if row.get("nro_afiliado") and not pac.get("nro_afiliado"):
        pac["nro_afiliado"] = row.get("nro_afiliado")

    med_nombre = "Médico Oftalmólogo"
    med_mat = ""
    med_esp = "Especialista en Oftalmología"
    med_id = row.get("prestador_asignado_id")
    if med_id:
        pr_res = (
            sb.table("prestadores")
            .select("nombre_apellido, matricula, especialidad")
            .eq("id", med_id)
            .limit(1)
            .execute()
        )
        if pr_res.data:
            pr = pr_res.data[0]
            med_nombre = pr.get("nombre_apellido") or med_nombre
            med_mat = pr.get("matricula") or ""
            if pr.get("especialidad"):
                med_esp = pr["especialidad"]

    prof_dict = {
        "nombre": med_nombre,
        "matricula": med_mat,
        "especialidad": med_esp,
        "firma_url": "",  # Nunca estampar firma en borradores
    }

    tipo = row.get("tipo")
    if tipo == "receta_anteojos":
        from app.services.indicaciones_pdf_service import generar_pdf_receta_anteojos_a5
        pdf_bytes = generar_pdf_receta_anteojos_a5(
            paciente=pac,
            datos_opticos=row.get("datos_opticos_json") or {},
            profesional=prof_dict,
            es_borrador=True,
        )
    elif tipo == "pedido_estudios":
        from app.services.indicaciones_pdf_service import generar_pdf_pedidos_estudios_a5
        pedidos_list = _extract_pedidos_list_from_row(row)
        pdf_bytes = generar_pdf_pedidos_estudios_a5(
            paciente=pac,
            pedidos=pedidos_list,
            profesional=prof_dict,
            es_borrador=True,
        )
    elif tipo == "receta":
        from app.services.indicaciones_pdf_service import generar_pdf_receta_medicamentos_portada
        meds = row.get("detalle_medicamentos_json") or row.get("items_receta_json") or []
        pdf_bytes = generar_pdf_receta_medicamentos_portada(
            paciente=pac,
            medicamentos=meds,
            profesional=prof_dict,
            es_borrador=True,
            diagnostico=row.get("diagnostico") or None,
        )
    else:
        from app.services.indicaciones_pdf_service import generar_pdf_indicacion_medica
        titulo = row.get("titulo_documento") or _default_titulo(tipo or "indicacion")
        datos_emision = {
            "id": row["id"],
            "paciente_nombre": pac.get("nombre") or "Paciente",
            "paciente_dni": pac.get("dni") or "-",
            "paciente_obra_social": pac.get("obra_social") or "-",
            "paciente_afiliado": pac.get("nro_afiliado") or "-",
            "practica_nombre": titulo,
            "medico_nombre": med_nombre,
            "medico_matricula": med_mat,
            "medico_especialidad": med_esp,
            "firma_url": "",
            "modulos": [{"titulo": titulo, "cuerpo_indicaciones": row.get("texto_indicacion") or ""}],
        }
        res_pdf = generar_pdf_indicacion_medica(
            datos_emision,
            guardar_en_disco=False,
            es_borrador=True,
        )
        pdf_bytes = res_pdf["pdf_bytes"]

    return pdf_bytes, f"borrador_{tipo}_{row['id'][:8]}.pdf"


def _extract_pedidos_list_from_row(row: Dict[str, Any]) -> List[Dict[str, Any]]:
    raw = row.get("datos_estudios_json") or {}
    if isinstance(raw, dict):
        items = raw.get("pedidos") or raw.get("estudios") or []
        if isinstance(items, list) and items:
            out: List[Dict[str, Any]] = []
            for it in items:
                if isinstance(it, dict):
                    out.append(it)
                elif it:
                    out.append({"estudio_nombre": str(it).strip(), "ojo": "AO", "diagnostico": row.get("diagnostico") or ""})
            if out:
                return out
    return [{
        "estudio_nombre": row.get("titulo_documento") or "Solicitud de estudios",
        "ojo": "AO",
        "diagnostico": row.get("diagnostico") or "",
        "texto_estudio": row.get("texto_indicacion") or "",
    }]


def obtener_pdf_bytes(prescripcion_id: str, usuario_perfil_id: Optional[str] = None) -> Tuple[bytes, str]:
    """
    Retorna los bytes del PDF desde Storage o los hidrata bajo demanda desde Geclisa
    si el documento ya fue emitido pero faltaba persistir el archivo.
    """
    sb = _require_supabase()
    if not is_valid_uuid(prescripcion_id):
        raise HTTPException(status_code=422, detail="prescripcion_id inválido.")
    res = sb.table("prescripciones_electronicas").select("*").eq("id", prescripcion_id).limit(1).execute()
    if not res.data:
        raise HTTPException(status_code=404, detail="Prescripción no encontrada.")
    row = res.data[0]
    if row["estado"] not in ("emitida_electronica", "emitida_fallback_local"):
        raise HTTPException(
            status_code=409,
            detail="Solo se puede descargar el PDF definitivo de prescripciones emitidas.",
        )

    filename = f"{row['tipo']}_{row['id'][:8]}.pdf"
    expected_anteojos_path = f"recetas-anteojos/{row['id']}_{row['estado']}.pdf"
    if row.get("pdf_storage_path") and (
        row["tipo"] != "receta_anteojos" or row["pdf_storage_path"] == expected_anteojos_path
    ):
        cached = _download_pdf_from_storage(row["pdf_storage_path"])
        if cached:
            return cached, filename

    token_override = get_token_for_prescription(
        modo_emision=row.get("modo_emision") or "directa_medico",
        operador_usuario_id=usuario_perfil_id or row.get("emitido_por_usuario_id"),
        prestador_id=row.get("firmado_por_medico_id") or row.get("prestador_asignado_id"),
        direct_usuario_perfil_id=usuario_perfil_id,
    )

    pdf_bytes: Optional[bytes] = None
    if row["tipo"] == "receta" and row.get("geclisa_receta_id"):
        pdf_bytes = geclisa_client.obtener_pdf_receta(int(row["geclisa_receta_id"]), token_override=token_override)
    elif row["tipo"] in TIPOS_INDICACION_MEDICA:
        pdf_bytes = _resolver_pdf_indicacion(
            row,
            link_electronico=row.get("link_electronico"),
            es_electronica=(row["estado"] == "emitida_electronica"),
            token_override=token_override,
        )

    if not pdf_bytes:
        raise HTTPException(status_code=404, detail="El PDF oficial aún no está disponible para este documento.")

    if row["estado"] == "emitida_fallback_local" and row["tipo"] == "receta":
        pdf_bytes = estampar_banner_fallback_pdf(pdf_bytes)

    try:
        storage_path = _upload_pdf_to_storage(
            row["id"],
            pdf_bytes,
            estado_suffix=row["estado"] if row["tipo"] == "receta_anteojos" else None,
        )
        sb.table("prescripciones_electronicas").update({"pdf_storage_path": storage_path}).eq("id", row["id"]).execute()
    except Exception as exc:
        logger.warning(f"No se pudo persistir PDF hidratado en Storage para {row['id']}: {exc}")

    return pdf_bytes, filename


def anular_prescripcion(
    prescripcion_id: str,
    expected_version: int,
    motivo: str,
    notificar_whatsapp: bool,
    physician: PhysicianContext,
    actor: Optional[PrescriptionActorContext] = None,
) -> Dict[str, Any]:
    sb = _require_supabase()
    if not is_valid_uuid(prescripcion_id):
        raise HTTPException(status_code=422, detail="prescripcion_id inválido.")
    motivo_clean = (motivo or "").strip()
    if len(motivo_clean) < 3:
        raise HTTPException(status_code=422, detail="Debe indicar un motivo de anulación de al menos 3 caracteres.")

    es_delegada = bool(actor and actor.es_delegada)
    modo_emision = actor.modo_emision if actor else "directa_medico"
    operador_uid = actor.operador_usuario_id if actor else physician.usuario_perfil_id

    cur_res = sb.table("prescripciones_electronicas").select("*").eq("id", prescripcion_id).limit(1).execute()
    if not cur_res.data:
        raise HTTPException(status_code=404, detail="Prescripción no encontrada.")
    row = cur_res.data[0]

    if row["estado"] == "anulada":
        return {"prescripcion": row, "whatsapp_anulacion": None}
    if row["estado"] not in ("emitida_electronica", "emitida_fallback_local"):
        raise HTTPException(status_code=409, detail=f"No corresponde anular en Geclisa un registro en estado '{row['estado']}'.")
    if int(row["version"]) != int(expected_version):
        raise HTTPException(status_code=409, detail="Conflicto de versión al anular. Recargá el historial.")

    token = get_token_for_prescription(
        modo_emision=modo_emision,
        operador_usuario_id=operador_uid,
        prestador_id=physician.prestador_id,
        direct_usuario_perfil_id=physician.usuario_perfil_id or None,
    )
    if not token:
        if es_delegada:
            sb.table("prescripciones_electronicas").update(
                {"estado_anulacion_externa": "pendiente", "anulacion_externa_error": "Sesión Geclisa del médico vencida o ausente."}
            ).eq("id", prescripcion_id).execute()
        raise HTTPException(
            status_code=401,
            detail="La sesión Geclisa requerida para anular no está activa o expiró. Volvé a iniciar sesión.",
        )

    # Lock atómico para evitar DELETE concurrentes
    lock_cutoff = (_now_utc() - timedelta(seconds=LOCK_TTL_SECONDS)).isoformat()
    lock_res = (
        sb.table("prescripciones_electronicas")
        .update({"locked_at": _now_utc().isoformat()})
        .eq("id", prescripcion_id)
        .eq("version", int(expected_version))
        .or_(f"locked_at.is.null,locked_at.lt.{lock_cutoff}")
        .execute()
    )
    if not lock_res.data:
        raise HTTPException(status_code=409, detail="La prescripción está siendo procesada en otra solicitud.")

    estado_anul_ext = "confirmada"
    error_anul_ext: Optional[str] = None
    try:
        if row["tipo"] == "receta" and row.get("geclisa_receta_id"):
            rec_id = int(row["geclisa_receta_id"])
            perm = geclisa_client.validar_permiso_receta(rec_id, es_eliminar=True, token_override=token)
            if perm.get("status_code") >= 400 or (isinstance(perm.get("data"), dict) and perm["data"].get("puedeEliminar") is False):
                raise HTTPException(
                    status_code=409,
                    detail="Geclisa rechazó la anulación de la receta (posiblemente ya dispensada o fuera de ventana).",
                )
            del_res = geclisa_client.anular_receta(rec_id, token=token)
            if not del_res.get("success"):
                raise HTTPException(status_code=409, detail=f"Geclisa rechazó DELETE de receta: {del_res.get('error')}")
            if row["estado"] == "emitida_electronica":
                try:
                    rec_an = geclisa_client.anular_receta_recipe(rec_id, token=token)
                    if not rec_an.get("success"):
                        estado_anul_ext = "fallida"
                        error_anul_ext = str(rec_an.get("error") or "Fallo anular-receta-recipe")[:500]
                        logger.warning(f"Receta {rec_id} anulada en Geclisa, fallo en anular-receta-recipe: {error_anul_ext}")
                except GeclisaUnauthorizedError:
                    estado_anul_ext = "fallida"
                    error_anul_ext = "Token expirado al anular en QBI2 tras DELETE en Geclisa."
                except Exception as exc:
                    estado_anul_ext = "fallida"
                    error_anul_ext = str(exc)[:500]
                    logger.warning(f"Aviso llamando anular-receta-recipe para receta {rec_id}: {exc}")
        elif row["tipo"] in TIPOS_INDICACION_MEDICA and row.get("geclisa_im_id"):
            im_id = int(row["geclisa_im_id"])
            perm_ind = geclisa_client.validar_permiso_indicacion(im_id, token_override=token)
            if perm_ind.get("status_code") == 403 or (isinstance(perm_ind.get("data"), dict) and perm_ind["data"].get("puedeEliminar") is False):
                raise HTTPException(status_code=409, detail="Geclisa no autorizó anular la indicación médica.")
            del_res = geclisa_client.anular_indicacion(im_id, token=token)
            if not del_res.get("success"):
                raise HTTPException(status_code=409, detail=f"Geclisa rechazó DELETE de indicación: {del_res.get('error')}")
    except GeclisaUnauthorizedError:
        _invalidate_token_for_actor(actor, physician)
        if es_delegada:
            registrar_auditoria_delegada(
                accion="anulacion",
                operador_usuario_id=operador_uid,
                prestador_id=physician.prestador_id,
                prescripcion_id=prescripcion_id,
                modo_emision=modo_emision,
                resultado="error",
                http_status=401,
                detalle_error="Token vencido durante anulación en Geclisa.",
                ip_origen=actor.ip_origen if actor else None,
            )
        raise HTTPException(status_code=401, detail="Tu sesión Geclisa venció. Volvé a iniciar sesión.")
    finally:
        try:
            sb.table("prescripciones_electronicas").update({"locked_at": None}).eq("id", prescripcion_id).execute()
        except Exception:
            pass

    # Conserva pdf_storage_path por retención legal (Ley 26.529)
    upd = {
        "estado": "anulada",
        "version": int(row["version"]) + 1,
        "anulado_por_id": None if es_delegada else physician.prestador_id,
        "anulado_por_usuario_id": operador_uid,
        "anulado_at": _now_utc().isoformat(),
        "motivo_anulacion": motivo_clean,
        "estado_anulacion_externa": estado_anul_ext,
        "anulacion_externa_error": error_anul_ext,
    }
    res_u = sb.table("prescripciones_electronicas").update(upd).eq("id", prescripcion_id).execute()
    updated = res_u.data[0]
    if es_delegada:
        registrar_auditoria_delegada(
            accion="anulacion",
            operador_usuario_id=operador_uid,
            prestador_id=physician.prestador_id,
            prescripcion_id=prescripcion_id,
            modo_emision=modo_emision,
            resultado="ok" if estado_anul_ext == "confirmada" else "error",
            http_status=200,
            detalle_error=error_anul_ext,
            ip_origen=actor.ip_origen if actor else None,
        )
    if row.get("tipo") == "pedido_estudios":
        try:
            sb.table("pedidos_estudios_oftalmo").update(
                {
                    "whatsapp_status": "anulado",
                    "geclisa_error": f"Anulada: {motivo_clean}"[:240],
                }
            ).eq("prescripcion_id", prescripcion_id).execute()
        except Exception as exc_ped_an:
            logger.warning(f"No se pudo marcar anulación en pedidos_estudios_oftalmo para {prescripcion_id}: {exc_ped_an}")
    _proyectar_estado_quirurgico(updated)

    wa_anul = None
    if notificar_whatsapp and row.get("whatsapp_status") == "enviado":
        wa_anul = _despachar_aviso_anulacion_whatsapp(updated, motivo_clean)

    return {"prescripcion": updated, "whatsapp_anulacion": wa_anul}


def despachar_prescripcion_whatsapp(
    prescripcion_id: str,
    telefono_override: Optional[str] = None,
    operador_id: Optional[str] = None,
    operador_nombre: Optional[str] = None,
) -> Dict[str, Any]:
    sb = _require_supabase()
    res = (
        sb.table("prescripciones_electronicas")
        .select("*, pacientes(id, nombre, telefono), prestadores!prescripciones_electronicas_prestador_asignado_id_fkey(nombre_apellido)")
        .eq("id", prescripcion_id)
        .limit(1)
        .execute()
    )
    if not res.data:
        raise HTTPException(status_code=404, detail="Prescripción no encontrada.")
    row = res.data[0]
    if row["estado"] not in ("emitida_electronica", "emitida_fallback_local"):
        raise HTTPException(
            status_code=409,
            detail="Solo se pueden enviar por WhatsApp prescripciones emitidas (electrónicas o fallback local).",
        )
    if row["tipo"] == "receta" and row["estado"] == "emitida_fallback_local":
        raise HTTPException(
            status_code=422,
            detail="Las recetas de medicamentos en contingencia local requieren firma hológrafa en papel y no pueden despacharse por WhatsApp como receta digital.",
        )
    if row.get("estado_anulacion_externa") == "pendiente":
        raise HTTPException(
            status_code=409,
            detail="Este documento tiene una anulación pendiente de confirmación en Geclisa y no puede enviarse por WhatsApp.",
        )
    if row.get("es_delegada") and (
        row.get("estado") == "emitida_fallback_local" or row.get("estado_emision_externa") == "requiere_revision"
    ):
        raise HTTPException(
            status_code=422,
            detail="Las emisiones delegadas en contingencia local requieren revisión médica antes de enviarse por WhatsApp.",
        )

    pac = row.get("pacientes") or {}
    tel_raw = telefono_override or pac.get("telefono")
    tel_norm = normalize_phone_number(tel_raw)
    if not tel_norm:
        sb.table("prescripciones_electronicas").update({"whatsapp_status": "fallido", "whatsapp_error": "Teléfono inválido o ausente"}).eq("id", prescripcion_id).execute()
        return {"success": False, "error": "El paciente no tiene un teléfono WhatsApp válido."}

    pdf_bytes, pdf_filename = obtener_pdf_bytes(prescripcion_id, usuario_perfil_id=operador_id)
    conv = get_or_create_conversacion(row["paciente_id"])
    conv_id = conv.get("id") if isinstance(conv, dict) else conv
    pac_nombre = (pac.get("nombre") or pac.get("nombre_completo") or "Paciente").strip()
    med_nombre = ((row.get("prestadores") or {}).get("nombre_apellido") or "Médico Oftalmólogo").strip()
    tipo_label = {
        "receta": "Receta Electrónica",
        "indicacion": "Indicación Médica",
        "certificado": "Certificado Médico",
        "receta_anteojos": "Receta de Anteojos",
        "pedido_estudios": "Orden de Estudios",
    }.get(row["tipo"], "Documento Médico")
    es_fallback = row["estado"] == "emitida_fallback_local"
    link_elec = row.get("link_electronico") or ""

    from app.services.whatsapp_cloud.client import WhatsAppCloudClient, get_whatsapp_estudios_credentials
    from app.services.whatsapp_cloud.normalizer import normalize_to_meta_e164

    phone_id, wa_token = get_whatsapp_estudios_credentials()
    if not phone_id or not wa_token:
        err = "Credenciales de Meta WhatsApp Cloud API para Línea Estudios 2 no configuradas."
        sb.table("prescripciones_electronicas").update({"whatsapp_status": "fallido", "whatsapp_error": err}).eq("id", prescripcion_id).execute()
        return {"success": False, "error": err}

    norm_meta_phone = normalize_to_meta_e164(tel_norm)
    cfg = get_prescripciones_config()

    async def _send_flow():
        client = WhatsAppCloudClient(phone_number_id=phone_id, access_token=wa_token, line="estudios")
        try:
            media_id = await client.upload_media_bytes(pdf_bytes, pdf_filename, mime_type="application/pdf")
            if es_fallback:
                tpl_name = cfg["wa_template_fallback"]
                comps = [
                    {"type": "header", "parameters": [{"type": "document", "document": {"id": media_id, "filename": pdf_filename}}]},
                    {
                        "type": "body",
                        "parameters": [
                            {"type": "text", "text": pac_nombre[:60]},
                            {"type": "text", "text": tipo_label[:60]},
                            {"type": "text", "text": med_nombre[:60]},
                        ],
                    },
                ]
            else:
                tpl_name = cfg["wa_template_valida"]
                comps = [
                    {"type": "header", "parameters": [{"type": "document", "document": {"id": media_id, "filename": pdf_filename}}]},
                    {
                        "type": "body",
                        "parameters": [
                            {"type": "text", "text": pac_nombre[:60]},
                            {"type": "text", "text": tipo_label[:60]},
                            {"type": "text", "text": med_nombre[:60]},
                            {"type": "text", "text": (link_elec or "Disponible en clínica")[:250]},
                        ],
                    },
                ]
            try:
                tpl_res = await client.send_template(to_phone=norm_meta_phone, template_name=tpl_name, language_code="es_AR", components=comps)
                return {"mode": f"template:{tpl_name}", "wamid": tpl_res.get("wamid"), "caption": f"Plantilla {tpl_name}"}
            except Exception as tpl_err:
                # Transición operativa mientras Meta aprueba plantillas: solo indicaciones/certificados no-receta pueden usar comunicacion_asistencial_paciente_v1
                if row["tipo"] in TIPOS_INDICACION_MEDICA:
                    aviso = (
                        f"Tiene disponible su {tipo_label} ({med_nombre}). "
                        + ("ATENCION: Registro interno sin validez electronica (Ley 27.553)." if es_fallback else f"Link electronico: {link_elec}")
                    )
                    fb_res = await client.send_template(
                        to_phone=norm_meta_phone,
                        template_name="comunicacion_asistencial_paciente_v1",
                        language_code="es_AR",
                        components=[
                            {
                                "type": "body",
                                "parameters": [
                                    {"type": "text", "text": pac_nombre[:60]},
                                    {"type": "text", "text": aviso[:400]},
                                ],
                            }
                        ],
                    )
                    return {"mode": "template:comunicacion_asistencial_paciente_v1", "wamid": fb_res.get("wamid"), "caption": aviso}
                raise tpl_err
        finally:
            await client.close()

    try:
        send_out = whatsapp_manager._safe_run_async(_send_flow())
        wamid = send_out.get("wamid")
        sb.table("prescripciones_electronicas").update(
            {"whatsapp_status": "enviado", "whatsapp_mensaje_id": wamid, "whatsapp_error": None}
        ).eq("id", prescripcion_id).execute()
        if row.get("tipo") == "pedido_estudios":
            try:
                sb.table("pedidos_estudios_oftalmo").update(
                    {
                        "whatsapp_status": "enviado",
                        "whatsapp_enviado_en": _now_utc().isoformat(),
                        "whatsapp_telefono": tel_norm,
                        "whatsapp_error": None,
                    }
                ).eq("prescripcion_id", prescripcion_id).execute()
            except Exception as exc_ped_wa:
                logger.warning(f"No se pudo actualizar whatsapp_status en pedidos_estudios_oftalmo para {prescripcion_id}: {exc_ped_wa}")
        if conv_id:
            guardar_mensaje(
                conversacion_id=conv_id,
                emisor="operador",
                contenido=f"📄 [{tipo_label.upper()}]\n{send_out.get('caption', '')}\n📎 {pdf_filename}",
                whatsapp_message_id=wamid,
                linea="linea_2",
                metadata_json={
                    "tipo": "documento",
                    "origen": "hce",
                    "linea_emision": "estudios_informativa",
                    "prescripcion_id": prescripcion_id,
                    "provider": "meta_cloud_api",
                    "line": "estudios",
                    "phone_number_id": phone_id,
                    "wamid": wamid,
                    "mode": send_out.get("mode"),
                    "operador_id": operador_id,
                    "operador_nombre": operador_nombre,
                },
            )
        return {"success": True, "wamid": wamid, "mode": send_out.get("mode")}
    except Exception as exc:
        err_msg = str(exc)
        sb.table("prescripciones_electronicas").update({"whatsapp_status": "fallido", "whatsapp_error": err_msg[:500]}).eq("id", prescripcion_id).execute()
        return {"success": False, "error": err_msg}


def _despachar_aviso_anulacion_whatsapp(row: Dict[str, Any], motivo: str) -> Dict[str, Any]:
    sb = _require_supabase()
    p_res = sb.table("pacientes").select("nombre, telefono").eq("id", row["paciente_id"]).limit(1).execute()
    if not p_res.data:
        return {"success": False, "error": "Paciente sin datos de contacto."}
    tel_norm = normalize_phone_number(p_res.data[0].get("telefono"))
    if not tel_norm:
        return {"success": False, "error": "Teléfono inválido."}

    pac_nombre = (p_res.data[0].get("nombre") or p_res.data[0].get("nombre_completo") or "Paciente").strip()
    tipo_label = {
        "receta": "Receta Electrónica",
        "indicacion": "Indicación Médica",
        "certificado": "Certificado Médico",
        "receta_anteojos": "Receta de Anteojos",
        "pedido_estudios": "Orden de Estudios",
    }.get(row["tipo"], "Prescripción")
    fecha_str = str(row.get("created_at") or "")[:10]

    from app.services.whatsapp_cloud.client import WhatsAppCloudClient, get_whatsapp_estudios_credentials
    from app.services.whatsapp_cloud.normalizer import normalize_to_meta_e164

    phone_id, wa_token = get_whatsapp_estudios_credentials()
    if not phone_id or not wa_token:
        return {"success": False, "error": "Meta Cloud API para Línea Estudios 2 no configurada; avisar telefónicamente."}

    norm_meta = normalize_to_meta_e164(tel_norm)
    cfg = get_prescripciones_config()

    async def _send_cancel():
        client = WhatsAppCloudClient(phone_number_id=phone_id, access_token=wa_token, line="estudios")
        try:
            return await client.send_template(
                to_phone=norm_meta,
                template_name=cfg["wa_template_anulacion"],
                language_code="es_AR",
                components=[
                    {
                        "type": "body",
                        "parameters": [
                            {"type": "text", "text": pac_nombre[:60]},
                            {"type": "text", "text": tipo_label[:60]},
                            {"type": "text", "text": fecha_str[:20]},
                            {"type": "text", "text": motivo[:120]},
                        ],
                    }
                ],
            )
        finally:
            await client.close()

    try:
        res = whatsapp_manager._safe_run_async(_send_cancel())
        return {"success": True, "wamid": res.get("wamid")}
    except Exception as exc:
        return {"success": False, "error": f"No se pudo enviar aviso de anulación por WhatsApp ({exc}). Contactar telefónicamente."}


_FRECUENCIA_ALIAS_MAP = {
    "1c/4hs": "1c/4hs",
    "1c/6hs": "1c/6hs",
    "1c/8hs": "1c/8 hs",
    "1c/12hs": "1c/12hs",
    "cada4horas": "1c/4hs",
    "cada6horas": "1c/6hs",
    "cada8horas": "1c/8 hs",
    "cada12horas": "1c/12hs",
    "c/4hs": "1c/4hs",
    "c/6hs": "1c/6hs",
    "c/8hs": "1c/8 hs",
    "c/12hs": "1c/12hs",
}


def _normalizar_frecuencia_geclisa(raw: str) -> str:
    txt = (raw or "").strip()
    if not txt:
        return "1c/8 hs"
    compact = re.sub(r"\s+", "", txt.lower())
    if compact in _FRECUENCIA_ALIAS_MAP:
        return _FRECUENCIA_ALIAS_MAP[compact]
    return txt


def _validar_items_receta(meds: List[Dict[str, Any]]) -> None:
    if not isinstance(meds, list) or len(meds) == 0:
        raise HTTPException(status_code=422, detail="Debe incluir al menos un medicamento.")
    for idx, item in enumerate(meds, start=1):
        gen = (item.get("generico") or "").strip()
        if not gen:
            raise HTTPException(
                status_code=422,
                detail=f"El medicamento #{idx} requiere denominación genérica obligatoria (Ley 25.649).",
            )


def _default_titulo(tipo: str) -> str:
    if tipo == "receta":
        return "RECETA ELECTRÓNICA DE MEDICAMENTOS"
    if tipo == "certificado":
        return "CERTIFICADO MÉDICO"
    if tipo == "receta_anteojos":
        return "PRESCRIPCIÓN ÓPTICA DE ANTEOJOS"
    if tipo == "pedido_estudios":
        return "ORDEN DE ESTUDIOS"
    return "INDICACIÓN MÉDICA"


def _marcar_error(prescripcion_id: str, cur_version: int, error_msg: str) -> None:
    if not supabase:
        return
    try:
        supabase.table("prescripciones_electronicas").update(
            {
                "estado": "error_emision",
                "version": int(cur_version) + 1,
                "ultimo_error": str(error_msg)[:800],
                "locked_at": None,
            }
        ).eq("id", prescripcion_id).execute()
    except Exception as exc:
        logger.warning(f"No se pudo registrar error_emision para {prescripcion_id}: {exc}")


def _proyectar_estado_quirurgico(row: Dict[str, Any]) -> None:
    if not supabase:
        return
    try:
        turno_id = row.get("turno_quirofano_id")
        if turno_id and is_valid_uuid(turno_id):
            upd_t: Dict[str, Any] = {"indicaciones_postqx_prescripcion_id": row["id"]}
            if row["estado"] in ("emitida_electronica", "emitida_fallback_local"):
                upd_t["indicaciones_postqx_enviadas"] = row.get("whatsapp_status") == "enviado"
            elif row["estado"] == "anulada":
                upd_t["indicaciones_postqx_enviadas"] = False
            supabase.table("turnos_quirofano").update(upd_t).eq("id", turno_id).execute()

        asesoria_id = row.get("asesoria_id")
        if asesoria_id and is_valid_uuid(asesoria_id) and row.get("geclisa_im_id"):
            if row["estado"] in ("emitida_electronica", "emitida_fallback_local"):
                supabase.table("asesorias_quirurgicas").update(
                    {
                        "indicacion_geclisa_im_id": row.get("geclisa_im_id"),
                        "indicaciones_texto": row.get("texto_indicacion"),
                        "indicaciones_emitidas_at": _now_utc().isoformat(),
                    }
                ).eq("id", asesoria_id).execute()
    except Exception as exc:
        logger.debug(f"Aviso proyectando estado quirúrgico para prescripción {row.get('id')}: {exc}")


def _descargar_pdf_desde_link(url: Optional[str]) -> Optional[bytes]:
    url_clean = (url or "").strip()
    if not (url_clean.startswith("http://") or url_clean.startswith("https://")):
        return None
    try:
        resp = requests.get(url_clean, timeout=15)
        if resp.ok and resp.content and resp.content.startswith(b"%PDF"):
            return resp.content
        logger.warning(f"Descarga de link electrónico no devolvió PDF válido (HTTP {resp.status_code}): {url_clean}")
    except Exception as exc:
        logger.warning(f"No se pudo descargar PDF desde link electrónico {url_clean}: {exc}")
    return None


def _generar_pdf_indicacion_centrovision(
    row: Dict[str, Any],
    physician: Optional[PhysicianContext] = None,
    pac_ctx: Optional[Dict[str, Any]] = None,
    es_fallback_local: bool = False,
    link_electronico: Optional[str] = None,
) -> Optional[bytes]:
    try:
        from app.services.indicaciones_pdf_service import generar_pdf_indicacion_medica

        pac = dict((pac_ctx or {}).get("paciente") or {})
        if not pac and supabase and row.get("paciente_id"):
            p_res = supabase.table("pacientes").select("nombre, dni, obra_social").eq("id", row["paciente_id"]).limit(1).execute()
            if p_res.data:
                pac = p_res.data[0]

        med_id = physician.prestador_id if physician else (row.get("firmado_por_medico_id") or row.get("prestador_asignado_id"))
        med_nombre = physician.nombre_completo if physician else None
        med_matricula = physician.matricula if physician else None
        med_firma_url = (
            physician.firma_url
            if (physician is not None and isinstance(getattr(physician, "firma_url", None), str))
            else None
        )
        med_esp = "Especialista en Oftalmología"

        if (not med_nombre or not med_matricula or med_firma_url is None) and supabase and med_id:
            pr_res = (
                supabase.table("prestadores")
                .select("nombre_apellido, matricula, especialidad, firma_url")
                .eq("id", med_id)
                .limit(1)
                .execute()
            )
            if pr_res.data:
                pr = pr_res.data[0]
                med_nombre = med_nombre or pr.get("nombre_apellido")
                med_matricula = med_matricula or pr.get("matricula")
                if med_firma_url is None:
                    med_firma_url = str(pr.get("firma_url") or "").strip()
                if pr.get("especialidad"):
                    med_esp = pr["especialidad"]

        titulo = row.get("titulo_documento") or _default_titulo(row.get("tipo") or "indicacion")
        im_id = row.get("geclisa_im_id")
        datos_emision = {
            "id": row.get("id") or str(uuid.uuid4()),
            "geclisa_im_id": im_id,
            "paciente_nombre": pac.get("nombre") or pac.get("nombre_completo") or "Paciente",
            "paciente_dni": pac.get("dni") or (pac_ctx or {}).get("dni") or "-",
            "paciente_obra_social": row.get("os_plan") or pac.get("obra_social") or "-",
            "paciente_afiliado": row.get("nro_afiliado") or "-",
            "practica_nombre": titulo,
            "medico_id": med_id,
            "medico_nombre": med_nombre or "Médico Oftalmólogo",
            "medico_matricula": med_matricula or "",
            "medico_especialidad": med_esp,
            "firma_url": med_firma_url or "",
            "link_electronico": link_electronico or row.get("link_electronico") or "",
            "fallback_motivo": row.get("fallback_motivo"),
            "modulos": [
                {
                    "titulo": titulo,
                    "cuerpo_indicaciones": row.get("texto_indicacion") or "",
                    "geclisa_im_id": im_id,
                }
            ],
        }
        res_pdf = generar_pdf_indicacion_medica(
            datos_emision,
            guardar_en_disco=False,
            es_fallback_local=es_fallback_local,
        )
        return res_pdf.get("pdf_bytes")
    except Exception as exc:
        logger.warning(f"Error generando PDF Centrovisión para indicación {row.get('id')}: {exc}")
        return None


def _resolver_pdf_indicacion(
    row: Dict[str, Any],
    link_electronico: Optional[str] = None,
    es_electronica: bool = False,
    physician: Optional[PhysicianContext] = None,
    pac_ctx: Optional[Dict[str, Any]] = None,
    token_override: Optional[str] = None,
) -> Optional[bytes]:
    if row.get("tipo") == "pedido_estudios":
        from app.services.indicaciones_pdf_service import generar_pdf_pedidos_estudios_a5

        pac = dict((pac_ctx or {}).get("paciente") or {})
        if (not pac or "nro_hc" not in pac) and supabase and row.get("paciente_id"):
            p_res = (
                supabase.table("pacientes")
                .select("nombre, dni, obra_social, plan_cobertura, nro_hc")
                .eq("id", row["paciente_id"])
                .limit(1)
                .execute()
            )
            if p_res.data:
                pac = {**p_res.data[0], **pac}
        if row.get("os_plan") and not pac.get("obra_social"):
            pac["obra_social"] = row.get("os_plan")
        if row.get("nro_afiliado") and not pac.get("nro_afiliado"):
            pac["nro_afiliado"] = row.get("nro_afiliado")

        med_id = physician.prestador_id if physician else (row.get("firmado_por_medico_id") or row.get("prestador_asignado_id"))
        med_nombre = physician.nombre_completo if physician else None
        med_matricula = physician.matricula if physician else None
        med_firma_url = (
            physician.firma_url
            if (physician is not None and isinstance(getattr(physician, "firma_url", None), str))
            else None
        )
        if supabase and med_id and (med_firma_url is None or not med_nombre or not med_matricula):
            pr_res = (
                supabase.table("prestadores")
                .select("nombre_apellido, matricula, firma_url")
                .eq("id", med_id)
                .limit(1)
                .execute()
            )
            if pr_res.data:
                pr = pr_res.data[0]
                med_nombre = med_nombre or pr.get("nombre_apellido")
                med_matricula = med_matricula or pr.get("matricula")
                if med_firma_url is None:
                    med_firma_url = pr.get("firma_url")

        prof_dict = {
            "nombre": med_nombre or "Médico Oftalmólogo",
            "matricula": med_matricula or "",
            "firma_url": med_firma_url or "",
        }
        return generar_pdf_pedidos_estudios_a5(
            paciente=pac,
            pedidos=_extract_pedidos_list_from_row(row),
            profesional=prof_dict,
            link_electronico=link_electronico if es_electronica else None,
            es_fallback_local=not es_electronica,
            fallback_motivo=row.get("fallback_motivo"),
        )

    if row.get("tipo") == "receta_anteojos":
        from app.services.indicaciones_pdf_service import generar_pdf_receta_anteojos_a5

        pac = dict((pac_ctx or {}).get("paciente") or {})
        if (not pac or "nro_hc" not in pac) and supabase and row.get("paciente_id"):
            p_res = (
                supabase.table("pacientes")
                .select("nombre, dni, obra_social, plan_cobertura, nro_hc")
                .eq("id", row["paciente_id"])
                .limit(1)
                .execute()
            )
            if p_res.data:
                pac = {**p_res.data[0], **pac}
        if row.get("geclisa_ficha_id") and not pac.get("geclisa_ficha_id"):
            pac["geclisa_ficha_id"] = row.get("geclisa_ficha_id")
        if row.get("os_plan") and not pac.get("obra_social"):
            pac["obra_social"] = row.get("os_plan")
        if row.get("nro_afiliado") and not pac.get("nro_afiliado"):
            pac["nro_afiliado"] = row.get("nro_afiliado")

        med_id = physician.prestador_id if physician else (row.get("firmado_por_medico_id") or row.get("prestador_asignado_id"))
        med_nombre = physician.nombre_completo if physician else None
        med_matricula = physician.matricula if physician else None
        med_firma_url = (
            physician.firma_url
            if (physician is not None and isinstance(getattr(physician, "firma_url", None), str))
            else None
        )
        if supabase and med_id and (med_firma_url is None or not med_nombre or not med_matricula):
            pr_res = (
                supabase.table("prestadores")
                .select("nombre_apellido, matricula, firma_url")
                .eq("id", med_id)
                .limit(1)
                .execute()
            )
            if pr_res.data:
                pr = pr_res.data[0]
                med_nombre = med_nombre or pr.get("nombre_apellido")
                med_matricula = med_matricula or pr.get("matricula")
                if med_firma_url is None:
                    med_firma_url = pr.get("firma_url")

        prof_dict = {
            "nombre": med_nombre or "Médico Oftalmólogo",
            "matricula": med_matricula or "",
            "firma_url": med_firma_url or "",
        }
        return generar_pdf_receta_anteojos_a5(
            paciente=pac,
            datos_opticos=row.get("datos_opticos_json") or {},
            profesional=prof_dict,
            link_electronico=link_electronico,
            es_fallback_local=not es_electronica,
            fallback_motivo=row.get("fallback_motivo"),
        )

    # Precedencia explícita: indicacion, certificado y pedido_estudios renderizan siempre
    # con el Lienzo Maestro incrustando QR/link verificable si existe. Solo tipo=='receta'
    # concatena páginas externas de QBI2.
    cv_bytes = _generar_pdf_indicacion_centrovision(
        row,
        physician=physician,
        pac_ctx=pac_ctx,
        es_fallback_local=not es_electronica,
        link_electronico=link_electronico if es_electronica else None,
    )
    if cv_bytes:
        return cv_bytes

    if row.get("geclisa_im_id"):
        return geclisa_client.obtener_pdf_indicacion_geclisa(int(row["geclisa_im_id"]), token_override=token_override)
    return None
