"""
Servicio de dominio para Pendientes Administrativos Médicos.
- Catálogo administrable `tipos_pedido_medico` (baja lógica, `codigo` inmutable)
- Contadores indexados directos en Postgres (`COUNT(*)`) sin Redis ni `supabase_realtime`
- Transiciones y reasignaciones atómicas vía RPC SQL (`transicionar_pedido_medico`, `reasignar_pedido_medico`)
- Despacho WhatsApp Línea 2 en BackgroundTasks con guardia fail-closed `WHATSAPP_TEST_ALLOWLIST`
- Lock SQL atómico para reintentos de WhatsApp (`adquirir_lock_reintento_whatsapp`)
"""

import logging
import os
import re
import time
import unicodedata
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple
from fastapi import HTTPException

from app.auth import MisPacientesActorContext
from app.schemas.pendientes_medicos import (
    IntentoContactoRequest,
    PedidoEstadoUpdate,
    PedidoMedicoCreate,
    PedidoReasignarRequest,
    TipoPedidoCreate,
    TipoPedidoUpdate,
)

logger = logging.getLogger("pendientes_medicos_service")

MODULO_PENDIENTES = "pendientes-medicos"
MODULO_PRESCRIPCIONES = "prescripciones"
ACCIONES_PENDIENTES = (
    "ver",
    "crear",
    "resolver",
    "reasignar",
    "ver_todos",
    "configurar_catalogo",
)
ADMIN_EXTRA_PERMS = [(MODULO_PENDIENTES, a) for a in ACCIONES_PENDIENTES] + [
    (MODULO_PRESCRIPCIONES, "ver"),
    (MODULO_PRESCRIPCIONES, "firmar_emitir"),
]

_AR_TZ = timezone(timedelta(hours=-3))
_TEMPLATE_NAME = "comunicacion_asistencial_paciente_v1"
_TEMPLATE_LANG = "es_AR"


def _get_sb():
    from app.db import supabase
    if not supabase:
        raise HTTPException(status_code=500, detail="Base de datos no disponible.")
    return supabase


def _now_ar() -> datetime:
    return datetime.now(_AR_TZ)


def _hoy_inicio_ar_utc_z() -> str:
    return (
        _now_ar()
        .replace(hour=0, minute=0, second=0, microsecond=0)
        .astimezone(timezone.utc)
        .strftime("%Y-%m-%dT%H:%M:%SZ")
    )


def _is_admin_actor(actor: MisPacientesActorContext) -> bool:
    return (actor.rol_codigo or "").strip().lower() in ("admin", "superadmin")


def _sanitize_postgrest_search(raw: Optional[str]) -> str:
    if not raw:
        return ""
    cleaned = re.sub(r'[,()%*\\"]+', " ", str(raw))
    return re.sub(r"\s+", " ", cleaned).strip()


def _parse_iso(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    try:
        raw = str(value).replace("Z", "+00:00")
        dt = datetime.fromisoformat(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except Exception:
        return None


def calcular_aging_ar(
    created_at_str: Optional[str],
    estado: str,
    resuelto_at_str: Optional[str] = None,
) -> Tuple[int, bool]:
    """Calcula días calendario de demora en zona horaria clínica (UTC-3)."""
    if estado not in ("pendiente", "observado", "pendiente_devolucion"):
        return 0, False
    ref_str = (resuelto_at_str or created_at_str) if estado == "pendiente_devolucion" else created_at_str
    dt = _parse_iso(ref_str)
    if not dt:
        return 0, False
    ref_ar = dt.astimezone(_AR_TZ).date()
    hoy_ar = _now_ar().date()
    dias = max(0, (hoy_ar - ref_ar).days)
    return dias, dias >= 1


def _handle_rpc_error(exc: Exception) -> HTTPException:
    msg = str(exc)
    if "NOT_FOUND" in msg:
        return HTTPException(status_code=404, detail="Pedido médico no encontrado.")
    if "INVALID_TRANSITION" in msg:
        return HTTPException(status_code=409, detail="El estado actual del pedido no permite esta operación.")
    if "INVALID_MOTIVO" in msg:
        return HTTPException(status_code=422, detail="El motivo es obligatorio y debe tener entre 3 y 280 caracteres.")
    if "INVALID_NOTA" in msg:
        return HTTPException(status_code=422, detail="La nota no puede superar los 1000 caracteres.")
    logger.error(f"[PendientesMedicos] Error en RPC SQL: {exc}")
    return HTTPException(status_code=500, detail="Error ejecutando la operación sobre el pedido.")


def _normalize_phone_safe(raw_phone: Optional[str]) -> Optional[str]:
    if not raw_phone or not str(raw_phone).strip():
        return None
    try:
        from app.services.whatsapp_cloud.normalizer import normalize_to_meta_e164
        norm = normalize_to_meta_e164(str(raw_phone).strip())
        return norm if norm and len(norm) >= 10 else None
    except Exception:
        return None


def is_phone_allowed_in_env(norm_phone: str) -> bool:
    """
    Guardia fail-closed de WhatsApp para entornos no productivos.
    - Si APP_ENV == 'production': permite todos los números (ignora WHATSAPP_TEST_ALLOWLIST).
    - En cualquier otro entorno (staging/development/unset): solo permite números
      presentes en WHATSAPP_TEST_ALLOWLIST (si está vacía o ausente, bloquea todo).
    """
    app_env = (os.getenv("APP_ENV") or os.getenv("RAILWAY_ENVIRONMENT_NAME") or "").strip().lower()
    if app_env == "production":
        return True

    raw_allowlist = (os.getenv("WHATSAPP_TEST_ALLOWLIST") or "").strip()
    if not raw_allowlist:
        return False

    allowed = set()
    for entry in raw_allowlist.split(","):
        norm_entry = _normalize_phone_safe(entry)
        if norm_entry:
            allowed.add(norm_entry)
    return norm_phone in allowed


# ------------------------------------------------------------------------------
# Catálogo de tipos de pedido
# ------------------------------------------------------------------------------

def listar_tipos_pedido(incluir_inactivos: bool = False) -> List[Dict[str, Any]]:
    sb = _get_sb()
    q = sb.table("tipos_pedido_medico").select("*")
    if not incluir_inactivos:
        q = q.eq("activo", True)
    res = q.order("orden", desc=False).order("nombre", desc=False).execute()
    return res.data or []


def crear_tipo_pedido(payload: TipoPedidoCreate) -> Dict[str, Any]:
    sb = _get_sb()
    existing = (
        sb.table("tipos_pedido_medico")
        .select("id")
        .eq("codigo", payload.codigo.strip().lower())
        .limit(1)
        .execute()
    )
    if existing.data:
        raise HTTPException(status_code=409, detail=f"Ya existe un tipo de pedido con código '{payload.codigo}'.")

    data = {
        "codigo": payload.codigo.strip().lower(),
        "nombre": payload.nombre.strip(),
        "permite_whatsapp": bool(payload.permite_whatsapp),
        "whatsapp_mensaje_default": (payload.whatsapp_mensaje_default or "").strip() or None,
        "orden": int(payload.orden),
        "activo": bool(payload.activo),
    }
    res = sb.table("tipos_pedido_medico").insert(data).execute()
    if not res.data:
        raise HTTPException(status_code=500, detail="No se pudo crear el tipo de pedido.")
    return res.data[0]


def actualizar_tipo_pedido(tipo_id: str, payload: TipoPedidoUpdate) -> Dict[str, Any]:
    sb = _get_sb()
    updates: Dict[str, Any] = {}
    if payload.nombre is not None:
        updates["nombre"] = payload.nombre.strip()
    if payload.permite_whatsapp is not None:
        updates["permite_whatsapp"] = bool(payload.permite_whatsapp)
    if payload.whatsapp_mensaje_default is not None:
        updates["whatsapp_mensaje_default"] = payload.whatsapp_mensaje_default.strip() or None
    if payload.orden is not None:
        updates["orden"] = int(payload.orden)
    if payload.activo is not None:
        updates["activo"] = bool(payload.activo)

    if not updates:
        raise HTTPException(status_code=422, detail="No se enviaron campos para actualizar.")

    res = sb.table("tipos_pedido_medico").update(updates).eq("id", tipo_id).execute()
    if not res.data:
        raise HTTPException(status_code=404, detail="Tipo de pedido no encontrado.")
    return res.data[0]


# ------------------------------------------------------------------------------
# Resumen / Contadores (COUNT(*) indexado directo en Postgres)
# ------------------------------------------------------------------------------

def obtener_resumen_pendientes(actor: MisPacientesActorContext) -> Dict[str, Any]:
    sb = _get_sb()
    puede_ver_pedidos = actor.has_perm(MODULO_PENDIENTES, "ver")
    puede_ver_firmas = actor.has_perm(MODULO_PRESCRIPCIONES, "ver")
    puede_crear = actor.has_perm(MODULO_PENDIENTES, "crear")
    puede_ver_todos = actor.has_perm(MODULO_PENDIENTES, "ver_todos")
    puede_ver_observados = puede_crear or puede_ver_todos

    pendientes_medicos = 0
    demorados_count = 0
    firmas_pendientes = 0
    observados_recepcion = 0
    devoluciones_pendientes = 0
    demorados_observados = 0
    demorados_devoluciones = 0

    hoy_inicio_ar = _hoy_inicio_ar_utc_z()

    if puede_ver_pedidos and actor.prestador_id:
        p_res = (
            sb.table("pedidos_medicos")
            .select("id", count="exact", head=True)
            .eq("medico_asignado_id", actor.prestador_id)
            .eq("estado", "pendiente")
            .execute()
        )
        pendientes_medicos = int(p_res.count or 0)

        if pendientes_medicos > 0:
            d_res = (
                sb.table("pedidos_medicos")
                .select("id", count="exact", head=True)
                .eq("medico_asignado_id", actor.prestador_id)
                .eq("estado", "pendiente")
                .lt("created_at", hoy_inicio_ar)
                .execute()
            )
            demorados_count = int(d_res.count or 0)

    if puede_ver_firmas and actor.prestador_id:
        f_res = (
            sb.table("prescripciones_electronicas")
            .select("id", count="exact", head=True)
            .eq("prestador_asignado_id", actor.prestador_id)
            .eq("estado", "borrador_pendiente")
            .execute()
        )
        firmas_pendientes = int(f_res.count or 0)

    if puede_ver_observados:
        o_res = (
            sb.table("pedidos_medicos")
            .select("id", count="exact", head=True)
            .eq("estado", "observado")
            .execute()
        )
        observados_recepcion = int(o_res.count or 0)

        if observados_recepcion > 0:
            do_res = (
                sb.table("pedidos_medicos")
                .select("id", count="exact", head=True)
                .eq("estado", "observado")
                .lt("created_at", hoy_inicio_ar)
                .execute()
            )
            demorados_observados = int(do_res.count or 0)

        dev_res = (
            sb.table("pedidos_medicos")
            .select("id", count="exact", head=True)
            .eq("estado", "pendiente_devolucion")
            .execute()
        )
        devoluciones_pendientes = int(dev_res.count or 0)

        if devoluciones_pendientes > 0:
            dd_res = (
                sb.table("pedidos_medicos")
                .select("id", count="exact", head=True)
                .eq("estado", "pendiente_devolucion")
                .lt("resuelto_at", hoy_inicio_ar)
                .execute()
            )
            demorados_devoluciones = int(dd_res.count or 0)

    total_badge = pendientes_medicos + firmas_pendientes + observados_recepcion + devoluciones_pendientes
    lio_pendientes = 0
    if actor.prestador_id or getattr(actor, "geclisa_pre_id", None) is not None:
        try:
            lio_pendientes = contar_pendientes_lio_actor(actor)
        except Exception as exc:
            logger.warning("No se pudo calcular lio_pendientes en resumen: %s", exc)
            lio_pendientes = 0
        total_badge += lio_pendientes

    return {
        "pendientes_medicos": pendientes_medicos,
        "firmas_pendientes": firmas_pendientes,
        "lio_pendientes": lio_pendientes,
        "observados_recepcion": observados_recepcion,
        "devoluciones_pendientes": devoluciones_pendientes,
        "demorados_count": demorados_count,
        "demorados_observados": demorados_observados,
        "demorados_devoluciones": demorados_devoluciones,
        "total_badge": total_badge,
        "puede_ver_pedidos": puede_ver_pedidos,
        "puede_ver_firmas": puede_ver_firmas,
        "puede_crear": puede_crear,
        "puede_ver_observados": puede_ver_observados,
    }


# ------------------------------------------------------------------------------
# Proyección en vivo de Pendientes de Cálculo de LIO (sin tabla espejo)
# ------------------------------------------------------------------------------

_LIO_RESUMEN_CACHE: Dict[str, Tuple[float, int]] = {}
_LIO_RESUMEN_TTL_SECONDS = 15.0
_ESTADOS_NO_ACTIVOS_LIO = ("cancelado", "suspendido", "operado", "realizado", "completado", "rechazado")


def invalidar_cache_lio_pendientes() -> None:
    """Invalida la caché TTL de conteo de pendientes de LIO por cirujano."""
    _LIO_RESUMEN_CACHE.clear()


def _norm_nombre_cirujano(raw: Optional[str]) -> str:
    txt = str(raw or "").strip().lower()
    if not txt:
        return ""
    txt = "".join(
        ch for ch in unicodedata.normalize("NFD", txt) if unicodedata.category(ch) != "Mn"
    )
    txt = re.sub(r"\b(dr|dra|med|prof)\.?\s+", " ", txt)
    txt = re.sub(r"[^a-z0-9, ]+", " ", txt)
    return re.sub(r"\s+", " ", txt).strip()


def _tokens_nombre(raw: Optional[str]) -> Tuple[str, set]:
    norm = _norm_nombre_cirujano(raw)
    if not norm:
        return "", set()
    clean_spaces = norm.replace(",", " ")
    tokens = {t for t in clean_spaces.split() if len(t) > 1}
    return clean_spaces, tokens


def _resolver_nombre_prestador_actor(sb, actor: MisPacientesActorContext) -> str:
    if not actor.prestador_id:
        return ""
    try:
        res = (
            sb.table("prestadores")
            .select("nombre_apellido")
            .eq("id", str(actor.prestador_id))
            .eq("activo", True)
            .limit(1)
            .execute()
        )
        if res.data:
            return str(res.data[0].get("nombre_apellido") or "")
    except Exception:
        pass
    return ""


def _coincide_cirujano_actor(
    cirujano_id: Any,
    cirujano_nombre: Optional[str],
    actor: MisPacientesActorContext,
    actor_nombre_prestador: str,
) -> bool:
    actor_geclisa_id = getattr(actor, "geclisa_pre_id", None)
    actor_prestador_id = str(actor.prestador_id) if actor.prestador_id else None

    # 1. ID determinístico: si el registro tiene cirujano_id, no caer al fallback textual.
    if cirujano_id not in (None, "", 0, "0"):
        cid_str = str(cirujano_id).strip()
        if actor_prestador_id and cid_str == actor_prestador_id:
            return True
        if actor_geclisa_id is not None and cid_str == str(actor_geclisa_id):
            return True
        return False

    # 2. Fallback transicional por nombre solo si ID es nulo y el actor es un prestador activo.
    if not actor_prestador_id or not actor_nombre_prestador:
        return False
    _, reg_tokens = _tokens_nombre(cirujano_nombre)
    _, act_tokens = _tokens_nombre(actor_nombre_prestador)
    if len(reg_tokens) >= 2 and reg_tokens == act_tokens:
        return True
    return False


def _ojos_para_registro(ojo_raw: Optional[str]) -> List[str]:
    u = str(ojo_raw or "OD").strip().upper()
    if u == "AO":
        return ["OD", "OI"]
    if u in ("OD", "OI"):
        return [u]
    return ["OD"]


def _extraer_estado_nodo_ojo(checklist: Any, ojo: str, fallback_calc: bool, fallback_opciones: Any) -> Tuple[str, bool]:
    ck = checklist if isinstance(checklist, dict) else {}
    nodo = ck.get(f"_lio_calculo_{ojo}")
    if isinstance(nodo, dict):
        if bool(nodo.get("lio_calculado")):
            return "sellado", True
        if len(nodo.get("opciones") or []) > 0:
            return "borrador", False
        return "pendiente", False
    if fallback_calc:
        return "sellado", True
    if isinstance(fallback_opciones, list) and len(fallback_opciones) > 0:
        return "borrador", False
    return "pendiente", False


def _recolectar_pendientes_lio(
    sb,
    actor: Optional[MisPacientesActorContext] = None,
    solo_mios: bool = False,
    incluir_datos_paciente: bool = False,
) -> List[Dict[str, Any]]:
    from app.db import (
        _caso_requiere_lente,
        _construir_lio_propuesto_desde_asesoria,
        obtener_lios_comerciales,
    )
    from app.main import (
        _cargar_indice_requiere_lente,
        requiere_calculo_lio,
    )

    codigos_req, nom_cache = _cargar_indice_requiere_lente()
    lios_cache = obtener_lios_comerciales() if incluir_datos_paciente else None
    actor_nombre_prestador = (
        _resolver_nombre_prestador_actor(sb, actor) if (solo_mios and actor and actor.prestador_id) else ""
    )

    turnos_cols = (
        "id, paciente_id, asesoria_id, ojo, estado, lleva_lente, lio_calculado, "
        "lio_calculo_opciones, practica_nombre, practica_codigo, cirujano_id, cirujano_nombre, "
        "fecha_cirugia, lente_tipo"
    )
    if incluir_datos_paciente:
        turnos_cols += ", pacientes(nombre, dni)"

    t_res = (
        sb.table("turnos_quirofano")
        .select(turnos_cols)
        .not_.in_("estado", list(_ESTADOS_NO_ACTIVOS_LIO))
        .execute()
    )
    turnos = t_res.data or []

    as_cols = (
        "id, paciente_id, ojo, estado, practica_nombre, practica_codigo, "
        "medico_cirujano_id, medico_cirujano_nombre, medico_derivador_nombre, "
        "fecha_definitiva_cirugia, lio_calculado, lio_calculo_opciones, "
        "checklist_prequirurgico"
    )
    if incluir_datos_paciente:
        as_cols += ", pacientes(nombre, dni)"

    a_res = (
        sb.table("asesorias_quirurgicas")
        .select(as_cols)
        .in_("estado", ["confirmado", "programado"])
        .execute()
    )
    asesorias = a_res.data or []
    asesorias_map = {str(a.get("id")): a for a in asesorias if a.get("id")}

    vistos = set()
    items: List[Dict[str, Any]] = []

    # 1. Turnos activos (prioridad sobre asesoría sin turno)
    for t in turnos:
        tid = str(t.get("id") or "")
        as_id = str(t.get("asesoria_id") or "") or None
        as_rel = asesorias_map.get(as_id) if as_id else None
        practica_nombre = t.get("practica_nombre") or (as_rel or {}).get("practica_nombre") or "Cirugía Oftalmológica"
        practica_codigo = t.get("practica_codigo") or (as_rel or {}).get("practica_codigo")

        req_lio = (
            bool(t.get("lleva_lente"))
            or bool(t.get("lente_tipo"))
            or requiere_calculo_lio(practica_nombre, practica_codigo=practica_codigo, codigos_requiere_lente=codigos_req)
            or (bool(as_rel) and _caso_requiere_lente(as_rel, nomenclador_cache=nom_cache))
        )
        if not req_lio:
            continue

        cir_id = t.get("cirujano_id") or (as_rel or {}).get("medico_cirujano_id")
        cir_nombre = (
            t.get("cirujano_nombre")
            or (as_rel or {}).get("medico_cirujano_nombre")
            or (as_rel or {}).get("medico_derivador_nombre")
            or ""
        )
        if solo_mios and actor and not _coincide_cirujano_actor(cir_id, cir_nombre, actor, actor_nombre_prestador):
            continue

        ck = (as_rel or {}).get("checklist_prequirurgico")
        pac = (t.get("pacientes") or {}) if incluir_datos_paciente else {}

        for ojo in _ojos_para_registro(t.get("ojo")):
            dedup_key = ("asesoria", as_id, ojo) if as_id else ("turno", tid, ojo)
            if dedup_key in vistos:
                continue
            vistos.add(dedup_key)

            estado_lio, esta_sellado = _extraer_estado_nodo_ojo(
                ck, ojo, bool(t.get("lio_calculado")), t.get("lio_calculo_opciones")
            )
            if esta_sellado:
                continue

            item: Dict[str, Any] = {
                "id_compuesto": f"turno:{tid}:{ojo}",
                "turno_id": tid,
                "asesoria_id": as_id,
                "paciente_id": t.get("paciente_id"),
                "ojo": ojo,
                "origen": "turno",
                "estado_lio": estado_lio,
                "practica_nombre": practica_nombre,
                "cirujano_id": cir_id,
                "cirujano_nombre": cir_nombre or "Sin asignar",
                "fecha_cirugia": t.get("fecha_cirugia"),
            }
            if incluir_datos_paciente:
                item["paciente_nombre"] = pac.get("nombre") or "Paciente"
                item["paciente_dni"] = pac.get("dni") or ""
                if as_rel:
                    prop, _ = _construir_lio_propuesto_desde_asesoria(as_rel, ojo, lios_cache=lios_cache)
                    item["lente_comercial_propuesto"] = prop.get("lente_nombre") if isinstance(prop, dict) else None
                else:
                    item["lente_comercial_propuesto"] = None
            items.append(item)

    # 2. Asesorías confirmadas/programadas sin turno para ese ojo
    for a in asesorias:
        as_id = str(a.get("id") or "")
        if not as_id:
            continue
        practica_nombre = a.get("practica_nombre") or "Cirugía Oftalmológica"
        practica_codigo = a.get("practica_codigo")
        req_lio = _caso_requiere_lente(a, nomenclador_cache=nom_cache) or requiere_calculo_lio(
            practica_nombre, practica_codigo=practica_codigo, codigos_requiere_lente=codigos_req
        )
        if not req_lio:
            continue

        cir_id = a.get("medico_cirujano_id")
        cir_nombre = a.get("medico_cirujano_nombre") or a.get("medico_derivador_nombre") or ""
        if solo_mios and actor and not _coincide_cirujano_actor(cir_id, cir_nombre, actor, actor_nombre_prestador):
            continue

        ck = a.get("checklist_prequirurgico")
        pac = (a.get("pacientes") or {}) if incluir_datos_paciente else {}

        for ojo in _ojos_para_registro(a.get("ojo")):
            dedup_key = ("asesoria", as_id, ojo)
            if dedup_key in vistos:
                continue
            vistos.add(dedup_key)

            estado_lio, esta_sellado = _extraer_estado_nodo_ojo(
                ck, ojo, bool(a.get("lio_calculado")), a.get("lio_calculo_opciones")
            )
            if esta_sellado:
                continue

            item = {
                "id_compuesto": f"asesoria:{as_id}:{ojo}",
                "turno_id": None,
                "asesoria_id": as_id,
                "paciente_id": a.get("paciente_id"),
                "ojo": ojo,
                "origen": "asesoria_sin_turno",
                "estado_lio": estado_lio,
                "practica_nombre": practica_nombre,
                "cirujano_id": cir_id,
                "cirujano_nombre": cir_nombre or "Sin asignar",
                "fecha_cirugia": a.get("fecha_definitiva_cirugia"),
            }
            if incluir_datos_paciente:
                item["paciente_nombre"] = pac.get("nombre") or "Paciente"
                item["paciente_dni"] = pac.get("dni") or ""
                prop, _ = _construir_lio_propuesto_desde_asesoria(a, ojo, lios_cache=lios_cache)
                item["lente_comercial_propuesto"] = prop.get("lente_nombre") if isinstance(prop, dict) else None
            items.append(item)

    return items


def contar_pendientes_lio_actor(actor: MisPacientesActorContext) -> int:
    if not actor.prestador_id and getattr(actor, "geclisa_pre_id", None) is None:
        return 0
    cache_key = f"{actor.prestador_id or ''}:{getattr(actor, 'geclisa_pre_id', '')}"
    now = time.monotonic()
    cached = _LIO_RESUMEN_CACHE.get(cache_key)
    if cached and (now - cached[0]) < _LIO_RESUMEN_TTL_SECONDS:
        return cached[1]
    sb = _get_sb()
    items = _recolectar_pendientes_lio(sb, actor=actor, solo_mios=True, incluir_datos_paciente=False)
    count = len(items)
    _LIO_RESUMEN_CACHE[cache_key] = (now, count)
    return count


def listar_pendientes_lio(
    actor: MisPacientesActorContext,
    vista: str = "mis_pendientes",
    paciente_q: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
) -> Dict[str, Any]:
    sb = _get_sb()
    puede_ver_todos = (
        actor.has_perm(MODULO_PENDIENTES, "ver_todos")
        or _is_admin_actor(actor)
        or actor.has_perm("calculo-lio", "ver")
    )
    vista_eff = "todos" if (vista == "todos" and puede_ver_todos) else "mis_pendientes"
    if vista_eff == "mis_pendientes" and not actor.prestador_id and getattr(actor, "geclisa_pre_id", None) is None:
        if puede_ver_todos:
            vista_eff = "todos"
        else:
            return {"items": [], "total": 0, "vista": vista_eff, "puede_ver_todos": False}

    items = _recolectar_pendientes_lio(
        sb,
        actor=actor,
        solo_mios=(vista_eff == "mis_pendientes"),
        incluir_datos_paciente=True,
    )

    q = (paciente_q or "").strip().lower()
    if q:
        items = [
            it for it in items
            if q in str(it.get("paciente_nombre") or "").lower()
            or q in str(it.get("paciente_dni") or "").lower()
            or q in str(it.get("practica_nombre") or "").lower()
            or q in str(it.get("cirujano_nombre") or "").lower()
        ]

    items.sort(key=lambda x: (str(x.get("fecha_cirugia") or "9999-12-31"), str(x.get("id_compuesto") or "")))
    total = len(items)
    paginated = items[offset : offset + limit]
    return {
        "items": paginated,
        "total": total,
        "vista": vista_eff,
        "puede_ver_todos": puede_ver_todos,
    }


# ------------------------------------------------------------------------------
# Lectura paginada y enriquecimiento
# ------------------------------------------------------------------------------

def _enrich_pedidos(sb, rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    if not rows:
        return []
    pac_ids = list({str(r["paciente_id"]) for r in rows if r.get("paciente_id")})
    tipo_ids = list({str(r["tipo_pedido_id"]) for r in rows if r.get("tipo_pedido_id")})
    med_ids = list({str(r["medico_asignado_id"]) for r in rows if r.get("medico_asignado_id")})
    user_ids = list(
        {
            str(r[k])
            for r in rows
            for k in ("creado_por_usuario_id", "resuelto_por_usuario_id", "comunicado_por_usuario_id")
            if r.get(k)
        }
    )

    pacientes_map: Dict[str, Dict[str, Any]] = {}
    if pac_ids:
        res = sb.table("pacientes").select("id, nombre, dni, telefono").in_("id", pac_ids).execute()
        for p in (res.data or []):
            pacientes_map[str(p["id"])] = p

    tipos_map: Dict[str, Dict[str, Any]] = {}
    if tipo_ids:
        res = (
            sb.table("tipos_pedido_medico")
            .select("id, codigo, nombre, permite_whatsapp, whatsapp_mensaje_default")
            .in_("id", tipo_ids)
            .execute()
        )
        for t in (res.data or []):
            tipos_map[str(t["id"])] = t

    meds_map: Dict[str, str] = {}
    if med_ids:
        res = sb.table("prestadores").select("id, nombre_apellido").in_("id", med_ids).execute()
        for m in (res.data or []):
            meds_map[str(m["id"])] = str(m.get("nombre_apellido") or "Médico")

    users_map: Dict[str, str] = {}
    if user_ids:
        res = sb.table("usuarios_perfil").select("id, nombre_completo, email").in_("id", user_ids).execute()
        for u in (res.data or []):
            users_map[str(u["id"])] = str(u.get("nombre_completo") or u.get("email") or "Usuario")

    enriched: List[Dict[str, Any]] = []
    for r in rows:
        pac = pacientes_map.get(str(r.get("paciente_id"))) or {}
        tipo = tipos_map.get(str(r.get("tipo_pedido_id"))) or {}
        dias, demorado = calcular_aging_ar(
            r.get("created_at"),
            str(r.get("estado") or ""),
            r.get("resuelto_at"),
        )
        enriched.append(
            {
                **r,
                "paciente_nombre": str(pac.get("nombre") or "Paciente"),
                "paciente_dni": pac.get("dni"),
                "paciente_telefono": pac.get("telefono"),
                "tipo_codigo": tipo.get("codigo"),
                "tipo_nombre": str(tipo.get("nombre") or "Pedido"),
                "tipo_permite_whatsapp": bool(tipo.get("permite_whatsapp", False)),
                "tipo_whatsapp_mensaje_default": tipo.get("whatsapp_mensaje_default"),
                "medico_nombre": meds_map.get(str(r.get("medico_asignado_id")), "Médico"),
                "creado_por_nombre": users_map.get(str(r.get("creado_por_usuario_id"))),
                "comunicado_por_nombre": users_map.get(str(r.get("comunicado_por_usuario_id")))
                if r.get("comunicado_por_usuario_id")
                else None,
                "dias_demora": dias,
                "es_demorado": demorado,
            }
        )
    return enriched


def listar_pedidos(
    actor: MisPacientesActorContext,
    vista: str = "mis_pendientes",
    estado: Optional[str] = None,
    medico_id: Optional[str] = None,
    paciente_q: Optional[str] = None,
    solo_demorados: bool = False,
    fecha_desde: Optional[str] = None,
    fecha_hasta: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
) -> Dict[str, Any]:
    sb = _get_sb()
    puede_ver_todos = actor.has_perm(MODULO_PENDIENTES, "ver_todos")
    puede_crear = actor.has_perm(MODULO_PENDIENTES, "crear")

    # Enforce de RBAC / ownership por vista
    if vista == "seguimiento_todos" and not puede_ver_todos:
        raise HTTPException(status_code=403, detail="Se requiere permiso 'pendientes-medicos:ver_todos' para seguimiento global.")
    if vista == "observados" and not (puede_crear or puede_ver_todos):
        raise HTTPException(status_code=403, detail="No tenés permiso para ver los pedidos observados.")
    if vista == "devoluciones" and not (puede_crear or puede_ver_todos):
        raise HTTPException(status_code=403, detail="No tenés permiso para ver las devoluciones pendientes.")
    if medico_id and not puede_ver_todos and medico_id != actor.prestador_id:
        raise HTTPException(status_code=403, detail="No tenés permiso para consultar pedidos de otro médico.")

    limit = max(1, min(int(limit), 100))
    offset = max(0, int(offset))

    q = sb.table("pedidos_medicos").select("*", count="exact")

    order_col = "created_at"
    if vista == "mis_pendientes":
        if not actor.prestador_id:
            return {"items": [], "total": 0, "limit": limit, "offset": offset}
        q = q.eq("medico_asignado_id", actor.prestador_id).eq("estado", "pendiente")
    elif vista == "observados":
        q = q.eq("estado", "observado")
        if medico_id:
            q = q.eq("medico_asignado_id", medico_id)
    elif vista == "devoluciones":
        q = q.eq("estado", "pendiente_devolucion")
        order_col = "resuelto_at"
        if medico_id:
            q = q.eq("medico_asignado_id", medico_id)
    else:  # seguimiento_todos
        if estado:
            q = q.eq("estado", estado)
        if medico_id:
            q = q.eq("medico_asignado_id", medico_id)
        if fecha_desde:
            q = q.gte("created_at", fecha_desde)
        else:
            default_desde = (_now_ar() - timedelta(days=30)).astimezone(timezone.utc).isoformat()
            q = q.gte("created_at", default_desde)
        if fecha_hasta:
            q = q.lte("created_at", fecha_hasta)

    if solo_demorados:
        hoy_inicio_ar = _hoy_inicio_ar_utc_z()
        if vista == "devoluciones":
            q = q.lt("resuelto_at", hoy_inicio_ar)
        elif vista in ("mis_pendientes", "observados"):
            q = q.lt("created_at", hoy_inicio_ar)
        else:
            if estado in ("hecho", "cancelado"):
                return {"items": [], "total": 0, "limit": limit, "offset": offset}
            elif estado == "pendiente_devolucion":
                q = q.lt("resuelto_at", hoy_inicio_ar)
            elif estado in ("pendiente", "observado"):
                q = q.lt("created_at", hoy_inicio_ar)
            else:
                q = q.or_(
                    f"and(estado.in.(pendiente,observado),created_at.lt.{hoy_inicio_ar}),"
                    f"and(estado.eq.pendiente_devolucion,resuelto_at.lt.{hoy_inicio_ar})"
                )

    if paciente_q and paciente_q.strip():
        term = _sanitize_postgrest_search(paciente_q)
        if not term:
            return {"items": [], "total": 0, "limit": limit, "offset": offset}
        p_res = (
            sb.table("pacientes")
            .select("id")
            .or_(f"nombre.ilike.%{term}%,dni.ilike.%{term}%")
            .limit(50)
            .execute()
        )
        matched_ids = [str(p["id"]) for p in (p_res.data or [])]
        if not matched_ids:
            return {"items": [], "total": 0, "limit": limit, "offset": offset}
        q = q.in_("paciente_id", matched_ids)

    res = q.order(order_col, desc=True).range(offset, offset + limit - 1).execute()
    rows = res.data or []
    total = int(res.count if res.count is not None else len(rows))
    return {
        "items": _enrich_pedidos(sb, rows),
        "total": total,
        "limit": limit,
        "offset": offset,
    }


# ------------------------------------------------------------------------------
# Creación, Transiciones y Reasignación
# ------------------------------------------------------------------------------

def crear_pedido(actor: MisPacientesActorContext, payload: PedidoMedicoCreate) -> Dict[str, Any]:
    sb = _get_sb()
    detalle_clean = payload.detalle.strip()
    if not detalle_clean:
        raise HTTPException(status_code=422, detail="El detalle del pedido no puede estar vacío.")

    # Validar paciente
    pac_res = sb.table("pacientes").select("id").eq("id", payload.paciente_id).limit(1).execute()
    if not pac_res.data:
        raise HTTPException(status_code=404, detail="Paciente no encontrado.")

    # Validar tipo activo
    tipo_res = (
        sb.table("tipos_pedido_medico")
        .select("id, activo")
        .eq("id", payload.tipo_pedido_id)
        .limit(1)
        .execute()
    )
    if not tipo_res.data:
        raise HTTPException(status_code=404, detail="Tipo de pedido no encontrado.")
    if tipo_res.data[0].get("activo") is False:
        raise HTTPException(status_code=404, detail="El tipo de pedido seleccionado se encuentra inactivo.")

    # Validar médico
    med_res = sb.table("prestadores").select("id, activo").eq("id", payload.medico_asignado_id).limit(1).execute()
    if not med_res.data:
        raise HTTPException(status_code=404, detail="Médico destinatario no encontrado.")
    if med_res.data[0].get("activo") is False:
        raise HTTPException(status_code=422, detail="El médico destinatario se encuentra inactivo.")

    # Deduplicación corta (30s) ante doble clic
    hace_30s = (datetime.now(timezone.utc) - timedelta(seconds=30)).isoformat()
    dup_res = (
        sb.table("pedidos_medicos")
        .select("*")
        .eq("paciente_id", payload.paciente_id)
        .eq("tipo_pedido_id", payload.tipo_pedido_id)
        .eq("medico_asignado_id", payload.medico_asignado_id)
        .eq("detalle", detalle_clean)
        .eq("estado", "pendiente")
        .gte("created_at", hace_30s)
        .limit(1)
        .execute()
    )
    if dup_res.data:
        return _enrich_pedidos(sb, [dup_res.data[0]])[0]

    insert_data = {
        "paciente_id": payload.paciente_id,
        "turno_id": (payload.turno_id or "").strip() or None,
        "tipo_pedido_id": payload.tipo_pedido_id,
        "medico_asignado_id": payload.medico_asignado_id,
        "creado_por_usuario_id": actor.usuario_perfil_id,
        "detalle": detalle_clean,
        "estado": "pendiente",
        "wa_estado": "no_aplica",
    }
    res = sb.table("pedidos_medicos").insert(insert_data).execute()
    if not res.data:
        raise HTTPException(status_code=500, detail="No se pudo crear el pedido.")

    row = res.data[0]
    sb.table("pedidos_medicos_auditoria").insert(
        {
            "pedido_id": row["id"],
            "evento": "creado",
            "estado_anterior": None,
            "estado_nuevo": "pendiente",
            "medico_nuevo_id": payload.medico_asignado_id,
            "actor_usuario_id": actor.usuario_perfil_id,
        }
    ).execute()

    return _enrich_pedidos(sb, [row])[0]


def _get_pedido_raw(sb, pedido_id: str) -> Dict[str, Any]:
    res = sb.table("pedidos_medicos").select("*").eq("id", pedido_id).limit(1).execute()
    if not res.data:
        raise HTTPException(status_code=404, detail="Pedido médico no encontrado.")
    return res.data[0]


def transicionar_pedido(
    actor: MisPacientesActorContext,
    pedido_id: str,
    payload: PedidoEstadoUpdate,
) -> Tuple[Dict[str, Any], bool]:
    """
    Ejecuta transición de estado atómica vía RPC SQL.
    Retorna `(pedido_enriquecido, debe_despachar_whatsapp)`.
    """
    sb = _get_sb()
    actual = _get_pedido_raw(sb, pedido_id)
    estado_actual = str(actual.get("estado") or "")
    nuevo_estado = payload.estado

    puede_resolver = actor.has_perm(MODULO_PENDIENTES, "resolver")
    puede_crear = actor.has_perm(MODULO_PENDIENTES, "crear")
    es_admin = _is_admin_actor(actor)
    es_medico_asignado = bool(actor.prestador_id and str(actual.get("medico_asignado_id")) == str(actor.prestador_id))

    # Validar ownership y permiso por par (estado_actual, nuevo_estado).
    # `ver_todos` es estrictamente solo lectura.
    if estado_actual == "pendiente" and nuevo_estado in ("hecho", "observado", "pendiente_devolucion"):
        if not (es_admin or (puede_resolver and es_medico_asignado)):
            raise HTTPException(
                status_code=403,
                detail="Solo el médico asignado (con permiso resolver) puede completar, observar o derivar este pedido.",
            )
    elif estado_actual == "pendiente_devolucion" and nuevo_estado == "hecho":
        if not (es_admin or puede_crear or (puede_resolver and es_medico_asignado)):
            raise HTTPException(
                status_code=403,
                detail="No tenés permiso para marcar esta devolución como comunicada.",
            )
    elif estado_actual == "pendiente_devolucion" and nuevo_estado == "pendiente":
        if not (es_admin or puede_crear):
            raise HTTPException(
                status_code=403,
                detail="No tenés permiso para devolver este pedido al médico.",
            )
    elif estado_actual == "observado" and nuevo_estado == "pendiente":
        if not (es_admin or puede_crear):
            raise HTTPException(status_code=403, detail="No tenés permiso para reenviar pedidos observados.")
    elif nuevo_estado == "cancelado":
        autorizado_cancelar = (
            es_admin
            or puede_crear
            or (puede_resolver and es_medico_asignado)
        )
        if not autorizado_cancelar:
            raise HTTPException(status_code=403, detail="No tenés permiso para cancelar este pedido.")
    elif nuevo_estado in ("hecho", "observado", "pendiente_devolucion"):
        if not (es_admin or puede_resolver or puede_crear):
            raise HTTPException(status_code=403, detail="No tenés permiso para ejecutar esta transición.")

    # Validar motivo obligatorio en observado / cancelado / pendiente_devolucion -> pendiente
    motivo_clean = (payload.motivo or "").strip() or None
    nota_clean = (payload.nota_resolucion or "").strip() or None
    nota_comunicacion_clean = (payload.nota_comunicacion or "").strip() or None
    if nuevo_estado in ("observado", "cancelado") or (
        estado_actual == "pendiente_devolucion" and nuevo_estado == "pendiente"
    ):
        if not motivo_clean or len(motivo_clean) < 3 or len(motivo_clean) > 280:
            raise HTTPException(
                status_code=422,
                detail="El motivo es obligatorio y debe tener entre 3 y 280 caracteres.",
            )

    if nuevo_estado == "pendiente_devolucion" and payload.enviar_whatsapp:
        raise HTTPException(
            status_code=422,
            detail="No se puede enviar WhatsApp automático al derivar a pendiente de devolución por recepción.",
        )

    # Preparar despacho WhatsApp si corresponde
    wa_estado_param: Optional[str] = None
    wa_tel_param: Optional[str] = None
    wa_aviso_param: Optional[str] = None
    should_dispatch_wa = False

    if nuevo_estado == "hecho" and payload.enviar_whatsapp:
        tipo_res = (
            sb.table("tipos_pedido_medico")
            .select("nombre, permite_whatsapp, whatsapp_mensaje_default")
            .eq("id", actual["tipo_pedido_id"])
            .limit(1)
            .execute()
        )
        tipo_row = tipo_res.data[0] if tipo_res.data else {}
        if not tipo_row.get("permite_whatsapp", False):
            raise HTTPException(status_code=422, detail="Este tipo de pedido no tiene habilitado el envío por WhatsApp.")

        pac_res = sb.table("pacientes").select("telefono").eq("id", actual["paciente_id"]).limit(1).execute()
        pac_tel = pac_res.data[0].get("telefono") if pac_res.data else None
        raw_tel = (payload.telefono_confirmado or "").strip() or pac_tel
        norm_tel = _normalize_phone_safe(raw_tel)
        if not norm_tel:
            raise HTTPException(
                status_code=422,
                detail="El paciente no tiene un número de teléfono válido para enviar WhatsApp.",
            )

        nombre_tipo = str(tipo_row.get("nombre") or "gestión médica")
        default_msg = (tipo_row.get("whatsapp_mensaje_default") or "").strip()
        aviso_texto = default_msg or f"Tu solicitud de {nombre_tipo} ya fue completada por el equipo médico."

        wa_estado_param = "pendiente"
        wa_tel_param = norm_tel
        wa_aviso_param = aviso_texto[:400]
        should_dispatch_wa = True

    rpc_params: Dict[str, Any] = {
        "p_pedido_id": pedido_id,
        "p_nuevo_estado": nuevo_estado,
        "p_actor_usuario_id": actor.usuario_perfil_id,
        "p_motivo": motivo_clean,
        "p_detalle_corregido": (payload.detalle_corregido or "").strip() or None,
        "p_wa_estado": wa_estado_param,
        "p_wa_telefono_destino": wa_tel_param,
        "p_wa_aviso_texto": wa_aviso_param,
        "p_nota_resolucion": nota_clean,
    }
    if nota_comunicacion_clean is not None:
        rpc_params["p_nota_comunicacion"] = nota_comunicacion_clean

    try:
        rpc_res = sb.rpc("transicionar_pedido_medico", rpc_params).execute()
    except Exception as exc:
        raise _handle_rpc_error(exc)

    updated = rpc_res.data[0] if isinstance(rpc_res.data, list) else rpc_res.data
    if not updated:
        raise HTTPException(status_code=500, detail="La transición no devolvió el pedido actualizado.")
    return _enrich_pedidos(sb, [updated])[0], should_dispatch_wa


def registrar_intento_contacto(
    actor: MisPacientesActorContext,
    pedido_id: str,
    payload: IntentoContactoRequest,
) -> Dict[str, Any]:
    sb = _get_sb()
    pedido = _get_pedido_raw(sb, pedido_id)

    puede_crear = actor.has_perm(MODULO_PENDIENTES, "crear")
    es_admin = _is_admin_actor(actor)
    es_medico = bool(actor.prestador_id and str(pedido.get("medico_asignado_id")) == str(actor.prestador_id))
    if not (es_admin or puede_crear or (actor.has_perm(MODULO_PENDIENTES, "resolver") and es_medico)):
        raise HTTPException(status_code=403, detail="No tenés permiso para registrar intentos de contacto.")

    try:
        rpc_res = sb.rpc(
            "registrar_intento_contacto_pedido",
            {
                "p_pedido_id": pedido_id,
                "p_actor_usuario_id": actor.usuario_perfil_id,
                "p_nota": (payload.nota or "").strip() or None,
            },
        ).execute()
    except Exception as exc:
        raise _handle_rpc_error(exc)

    updated = rpc_res.data[0] if isinstance(rpc_res.data, list) else rpc_res.data
    if not updated:
        raise HTTPException(status_code=500, detail="No se pudo registrar el intento de contacto.")
    return _enrich_pedidos(sb, [updated])[0]


def reasignar_pedido(
    actor: MisPacientesActorContext,
    pedido_id: str,
    payload: PedidoReasignarRequest,
) -> Dict[str, Any]:
    sb = _get_sb()
    med_res = sb.table("prestadores").select("id, activo").eq("id", payload.medico_asignado_id).limit(1).execute()
    if not med_res.data:
        raise HTTPException(status_code=404, detail="Médico destinatario no encontrado.")
    if med_res.data[0].get("activo") is False:
        raise HTTPException(status_code=422, detail="El médico destinatario se encuentra inactivo.")

    try:
        rpc_res = sb.rpc(
            "reasignar_pedido_medico",
            {
                "p_pedido_id": pedido_id,
                "p_nuevo_medico_id": payload.medico_asignado_id,
                "p_actor_usuario_id": actor.usuario_perfil_id,
                "p_motivo": (payload.motivo or "").strip() or None,
            },
        ).execute()
    except Exception as exc:
        raise _handle_rpc_error(exc)

    updated = rpc_res.data[0] if isinstance(rpc_res.data, list) else rpc_res.data
    if not updated:
        raise HTTPException(status_code=500, detail="La reasignación no devolvió el pedido actualizado.")
    return _enrich_pedidos(sb, [updated])[0]


def obtener_auditoria_pedido(actor: MisPacientesActorContext, pedido_id: str) -> List[Dict[str, Any]]:
    sb = _get_sb()
    pedido = _get_pedido_raw(sb, pedido_id)

    es_admin = _is_admin_actor(actor)
    puede_ver_todos = actor.has_perm(MODULO_PENDIENTES, "ver_todos")
    puede_crear = actor.has_perm(MODULO_PENDIENTES, "crear")
    es_medico = bool(actor.prestador_id and str(pedido.get("medico_asignado_id")) == str(actor.prestador_id))
    es_creador = str(pedido.get("creado_por_usuario_id")) == str(actor.usuario_perfil_id)
    if not (es_admin or puede_ver_todos or puede_crear or es_medico or es_creador):
        raise HTTPException(status_code=403, detail="No tenés permiso para consultar la auditoría de este pedido.")

    res = (
        sb.table("pedidos_medicos_auditoria")
        .select("*")
        .eq("pedido_id", pedido_id)
        .order("created_at", desc=True)
        .execute()
    )
    rows = res.data or []
    if not rows:
        return []

    user_ids = list({str(r["actor_usuario_id"]) for r in rows if r.get("actor_usuario_id")})
    med_ids = list(
        {
            str(r[k])
            for r in rows
            for k in ("medico_anterior_id", "medico_nuevo_id")
            if r.get(k)
        }
    )

    users_map: Dict[str, str] = {}
    if user_ids:
        u_res = sb.table("usuarios_perfil").select("id, nombre_completo, email").in_("id", user_ids).execute()
        for u in (u_res.data or []):
            users_map[str(u["id"])] = str(u.get("nombre_completo") or u.get("email") or "Usuario")

    meds_map: Dict[str, str] = {}
    if med_ids:
        m_res = sb.table("prestadores").select("id, nombre_apellido").in_("id", med_ids).execute()
        for m in (m_res.data or []):
            meds_map[str(m["id"])] = str(m.get("nombre_apellido") or "Médico")

    return [
        {
            **r,
            "actor_nombre": users_map.get(str(r.get("actor_usuario_id"))),
            "medico_anterior_nombre": meds_map.get(str(r.get("medico_anterior_id"))) if r.get("medico_anterior_id") else None,
            "medico_nuevo_nombre": meds_map.get(str(r.get("medico_nuevo_id"))) if r.get("medico_nuevo_id") else None,
        }
        for r in rows
    ]


# ------------------------------------------------------------------------------
# Reintento atómico y despacho WhatsApp (BackgroundTasks, fail-closed)
# ------------------------------------------------------------------------------

def preparar_reintento_whatsapp(actor: MisPacientesActorContext, pedido_id: str) -> Dict[str, Any]:
    sb = _get_sb()
    pedido = _get_pedido_raw(sb, pedido_id)

    es_admin = _is_admin_actor(actor)
    puede_crear = actor.has_perm(MODULO_PENDIENTES, "crear")
    es_medico = bool(actor.prestador_id and str(pedido.get("medico_asignado_id")) == str(actor.prestador_id))
    if not (es_admin or puede_crear or (actor.has_perm(MODULO_PENDIENTES, "resolver") and es_medico)):
        raise HTTPException(status_code=403, detail="No tenés permiso para reintentar el envío de WhatsApp.")

    if pedido.get("estado") != "hecho":
        raise HTTPException(status_code=409, detail="Solo se puede reintentar WhatsApp en pedidos resueltos ('hecho').")

    if not pedido.get("wa_telefono_destino"):
        raise HTTPException(status_code=422, detail="El pedido no tiene un teléfono destino registrado para reintentar.")

    rpc_res = sb.rpc("adquirir_lock_reintento_whatsapp", {"p_pedido_id": pedido_id}).execute()
    rows = rpc_res.data if isinstance(rpc_res.data, list) else ([rpc_res.data] if rpc_res.data else [])
    if not rows:
        raise HTTPException(
            status_code=409,
            detail="El envío ya está en curso o fue enviado recientemente. Esperá 2 minutos antes de reintentar.",
        )
    return _enrich_pedidos(sb, [rows[0]])[0]


def despachar_whatsapp_pedido(pedido_id: str, actor_usuario_id: str) -> Dict[str, Any]:
    """
    Ejecutado en FastAPI BackgroundTasks.
    Nunca revierte el estado 'hecho' del pedido ante errores de WhatsApp.
    """
    sb = _get_sb()
    try:
        res = sb.table("pedidos_medicos").select("*").eq("id", pedido_id).limit(1).execute()
        if not res.data:
            return {"status": "not_found"}
        pedido = res.data[0]
        if pedido.get("estado") != "hecho":
            return {"status": "skipped"}

        norm_phone = _normalize_phone_safe(pedido.get("wa_telefono_destino"))
        aviso_texto = (pedido.get("wa_aviso_texto") or "Tu solicitud médica ya se encuentra lista.")[:400]
        if not norm_phone:
            err = "Teléfono destino inválido o faltante."
            sb.table("pedidos_medicos").update({"wa_estado": "fallido", "wa_error": err}).eq("id", pedido_id).execute()
            sb.table("pedidos_medicos_auditoria").insert(
                {
                    "pedido_id": pedido_id,
                    "evento": "whatsapp_fallido",
                    "estado_anterior": "hecho",
                    "estado_nuevo": "hecho",
                    "actor_usuario_id": actor_usuario_id,
                    "motivo": err,
                }
            ).execute()
            return {"status": "fallido", "error": err}

        # Guardia fail-closed para entornos no productivos
        if not is_phone_allowed_in_env(norm_phone):
            motivo = f"Envío bloqueado por WHATSAPP_TEST_ALLOWLIST (entorno no productivo)."
            sb.table("pedidos_medicos").update(
                {"wa_estado": "simulado_test", "wa_error": motivo}
            ).eq("id", pedido_id).execute()
            sb.table("pedidos_medicos_auditoria").insert(
                {
                    "pedido_id": pedido_id,
                    "evento": "whatsapp_simulado",
                    "estado_anterior": "hecho",
                    "estado_nuevo": "hecho",
                    "actor_usuario_id": actor_usuario_id,
                    "motivo": motivo,
                }
            ).execute()
            return {"status": "simulado_test"}

        pac_res = sb.table("pacientes").select("nombre").eq("id", pedido["paciente_id"]).limit(1).execute()
        pac_nombre = str((pac_res.data[0].get("nombre") if pac_res.data else None) or "Paciente")[:60]

        from app.services.whatsapp_cloud.client import WhatsAppCloudClient, get_whatsapp_estudios_credentials
        from app.whatsapp import whatsapp_manager
        from app.db import get_or_create_conversacion, guardar_mensaje

        phone_id, wa_token = get_whatsapp_estudios_credentials()
        if not phone_id or not wa_token:
            raise RuntimeError("Credenciales de Meta WhatsApp Cloud API para Línea Estudios 2 no configuradas.")

        async def _send():
            client = WhatsAppCloudClient(phone_number_id=phone_id, access_token=wa_token, line="estudios")
            return await client.send_template(
                to_phone=norm_phone,
                template_name=_TEMPLATE_NAME,
                language_code=_TEMPLATE_LANG,
                components=[
                    {
                        "type": "body",
                        "parameters": [
                            {"type": "text", "text": pac_nombre},
                            {"type": "text", "text": aviso_texto},
                        ],
                    }
                ],
            )

        send_out = whatsapp_manager._safe_run_async(_send()) or {}
        wamid = send_out.get("wamid")
        now_iso = datetime.now(timezone.utc).isoformat()

        sb.table("pedidos_medicos").update(
            {
                "wa_estado": "enviado",
                "wa_mensaje_id": wamid,
                "wa_enviado_at": now_iso,
                "wa_error": None,
            }
        ).eq("id", pedido_id).execute()

        sb.table("pedidos_medicos_auditoria").insert(
            {
                "pedido_id": pedido_id,
                "evento": "whatsapp_enviado",
                "estado_anterior": "hecho",
                "estado_nuevo": "hecho",
                "actor_usuario_id": actor_usuario_id,
            }
        ).execute()

        try:
            conv = get_or_create_conversacion(pedido["paciente_id"])
            if conv and conv.get("id"):
                guardar_mensaje(
                    conversacion_id=conv["id"],
                    emisor="operador",
                    contenido=f"[PEDIDO MÉDICO LISTO]\n{aviso_texto}",
                    whatsapp_message_id=wamid,
                    linea="linea_2",
                    metadata_json={
                        "origen": "pendientes_medicos",
                        "pedido_id": pedido_id,
                        "template": _TEMPLATE_NAME,
                    },
                )
        except Exception as log_exc:
            logger.warning(f"[PendientesMedicos] WhatsApp enviado pero falló registro en mensajes para {pedido_id}: {log_exc}")

        return {"status": "enviado", "wamid": wamid}
    except Exception as exc:
        err_msg = str(exc)[:500]
        logger.warning(f"[PendientesMedicos] Falló envío WhatsApp para pedido {pedido_id}: {err_msg}")
        try:
            sb.table("pedidos_medicos").update(
                {"wa_estado": "fallido", "wa_error": err_msg}
            ).eq("id", pedido_id).execute()
            sb.table("pedidos_medicos_auditoria").insert(
                {
                    "pedido_id": pedido_id,
                    "evento": "whatsapp_fallido",
                    "estado_anterior": "hecho",
                    "estado_nuevo": "hecho",
                    "actor_usuario_id": actor_usuario_id,
                    "motivo": err_msg[:280],
                }
            ).execute()
        except Exception as inner_exc:
            logger.error(f"[PendientesMedicos] Error persistiendo fallo WhatsApp para {pedido_id}: {inner_exc}")
        return {"status": "fallido", "error": err_msg}
