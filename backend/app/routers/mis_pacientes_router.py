"""
Router BFF para el módulo "Mis Pacientes" (Perfil Profesional Médico).
Todas las operaciones requieren sesión médica autenticada en Geclisa (sin fallback técnico)
y validan `prestadores.geclisa_pre_id` desde el perfil autenticado.
"""

from datetime import datetime, timezone
import logging
import re
import threading
import time
from typing import Any, Callable, Dict, List, Literal, Optional, Tuple
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
import requests

from app.auth import (
    MisPacientesActorContext,
    PhysicianContext,
    require_module_permission,
    resolve_authenticated_physician,
    resolve_authenticated_rbac_actor,
)
from app.services.geclisa_auth_service import geclisa_physician_session_manager
from app.services.geclisa_client import (
    GeclisaBulkheadFull,
    GeclisaUnauthorizedError,
    _redis_get_json,
    _redis_set_json,
    geclisa_client,
    get_geclisa_redis_client,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/mis-pacientes", tags=["Mis Pacientes"])

_CATALOG_CACHE_TTL = 300.0
_CRONO_CACHE_TTL = 900.0
_TURNOS_CACHE_TTL = 60
_SIGLAS_CACHE_TTL = 3600.0
_SIGLAS_REDIS_KEY = "mp:obras_sociales_siglas"
_PRESTADORES_REDIS_KEY = "mp:prestadores_activos"
_PRESTADORES_CRONO_REDIS_KEY = "mp:prestadores_crono_map"
_CLINIC_TZ = ZoneInfo("America/Argentina/Buenos_Aires")
_catalog_cache_lock = threading.Lock()
_crono_fetch_lock = threading.Lock()
_servicios_cache: Dict[int, Tuple[float, Any]] = {}
_static_catalogs_cache: Dict[int, Tuple[float, Dict[str, Any]]] = {}
_siglas_cache: Dict[str, Any] = {"expires_at": 0.0, "data": {}}
_prestadores_cache: Dict[str, Any] = {"expires_at": 0.0, "data": []}
_prestadores_crono_cache: Dict[str, Any] = {"expires_at": 0.0, "data": []}
_cronogramas_fecha_cache: Dict[str, Tuple[float, List[Dict[str, Any]]]] = {}

_WEEKDAYS_ES = ("Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo")


def _normalize_person_name(value: Any) -> str:
    return re.sub(r"[^A-Z0-9]+", " ", str(value or "").strip().upper()).strip()


def _parse_dmy_date(raw: Any) -> Optional[datetime]:
    txt = str(raw or "").strip()
    if not txt:
        return None
    for fmt in ("%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(txt.split("T")[0], fmt)
        except ValueError:
            continue
    return None


def _normalize_day_es(raw: Any) -> str:
    s = str(raw or "").strip().lower()
    return (
        s.replace("á", "a")
        .replace("é", "e")
        .replace("í", "i")
        .replace("ó", "o")
        .replace("ú", "u")
    )


def _clinic_today_iso() -> str:
    return datetime.now(_CLINIC_TZ).strftime("%Y-%m-%d")


def _normalize_positive_int(val: Any) -> Optional[int]:
    if val is None:
        return None
    try:
        iv = int(val)
        return iv if iv > 0 else None
    except (TypeError, ValueError):
        return None


def _build_dilatacion_slot_key(turno_id: Any, me_id: Any) -> Optional[str]:
    tid = _normalize_positive_int(turno_id)
    if tid is not None:
        return f"turno:{tid}"
    mid = _normalize_positive_int(me_id)
    if mid is not None:
        return f"me:{mid}"
    return None


def _normalize_os_name(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "").strip().upper())


def _get_obras_sociales_siglas_map() -> Dict[str, str]:
    """
    Lee siglas de obras sociales con estrategia híbrida:
    RAM del worker (TTL 1 h) -> Redis L2 -> Supabase `geclisa_obras_sociales`.
    Evita consultar Geclisa y minimiza lecturas a Supabase con 40+ usuarios concurrentes.
    """
    now = time.time()
    with _catalog_cache_lock:
        if _siglas_cache["expires_at"] > now and isinstance(_siglas_cache["data"], dict):
            return _siglas_cache["data"]

    redis_map = _redis_get_json(_SIGLAS_REDIS_KEY)
    if isinstance(redis_map, dict) and redis_map:
        with _catalog_cache_lock:
            _siglas_cache["data"] = redis_map
            _siglas_cache["expires_at"] = time.time() + _SIGLAS_CACHE_TTL
        return redis_map

    siglas_map: Dict[str, str] = {}
    try:
        from app.db import supabase

        if supabase is not None:
            res = (
                supabase.table("geclisa_obras_sociales")
                .select("nombre_norm, sigla, sigla_override")
                .eq("activo", True)
                .execute()
            )
            for row in res.data or []:
                n_norm = _normalize_os_name(row.get("nombre_norm"))
                eff = str(row.get("sigla_override") or row.get("sigla") or "").strip()
                if n_norm and eff:
                    siglas_map[n_norm] = eff
    except Exception as exc:
        logger.debug(f"No se pudieron leer siglas desde Supabase: {exc}")

    if siglas_map:
        _redis_set_json(_SIGLAS_REDIS_KEY, siglas_map, int(_SIGLAS_CACHE_TTL))
    with _catalog_cache_lock:
        _siglas_cache["data"] = siglas_map
        _siglas_cache["expires_at"] = time.time() + (_SIGLAS_CACHE_TTL if siglas_map else 60.0)
    return siglas_map


def _enrich_financiador_sigla(items: Any) -> None:
    if not isinstance(items, list) or not items:
        return
    siglas_map = _get_obras_sociales_siglas_map()
    if not siglas_map:
        return
    for item in items:
        if not isinstance(item, dict):
            continue
        if item.get("financiadorSigla"):
            continue
        fin_norm = _normalize_os_name(item.get("financiador") or item.get("obraSocial"))
        if fin_norm and fin_norm in siglas_map:
            item["financiadorSigla"] = siglas_map[fin_norm]


def _invalidate_turnos_cache_for_physician(pre_id: int) -> None:
    client = get_geclisa_redis_client()
    if client is None:
        return
    try:
        pattern = f"mp:turnos:{pre_id}:*"
        keys_to_delete: List[str] = []
        for k in client.scan_iter(match=pattern, count=100):
            keys_to_delete.append(k)
        if keys_to_delete:
            client.delete(*keys_to_delete)
    except Exception:
        pass


def _get_servicios_cached(pre_id: int, token: str) -> Any:
    redis_key = f"mp:servicios:{pre_id}"
    cached_redis = _redis_get_json(redis_key)
    if isinstance(cached_redis, list):
        return cached_redis
    now = time.time()
    with _catalog_cache_lock:
        entry = _servicios_cache.get(pre_id)
        if entry and entry[0] > now:
            return entry[1]
    data = geclisa_client.get_mis_pacientes_servicios(pre_id, token_override=token)
    with _catalog_cache_lock:
        _servicios_cache[pre_id] = (time.time() + _CATALOG_CACHE_TTL, data)
    _redis_set_json(redis_key, data, int(_CATALOG_CACHE_TTL))
    return data


# ------------------------------------------------------------------
# Schemas
# ------------------------------------------------------------------


class GuardarFiltrosRequest(BaseModel):
    ocultar_turnos_libres: bool = False
    ocultar_atendidos_no_recep: bool = False
    pre_id: Optional[int] = None


class ActualizarPrivacidadRequest(BaseModel):
    nivel_privacidad_id: Optional[int] = None
    payload: Optional[Dict[str, Any]] = None


class TurnoEstadoActionRequest(BaseModel):
    turno_id: Optional[int] = None
    me_id: Optional[int] = None
    ficha_id: Optional[int] = None
    pre_id: Optional[int] = None
    fecha: Optional[str] = None
    payload: Optional[Dict[str, Any]] = None


class DilatacionMutationRequest(BaseModel):
    fecha: str = Field(..., min_length=10, max_length=10, pattern=r"^\d{4}-\d{2}-\d{2}$")
    geclisa_pre_id: int = Field(..., gt=0)
    turno_id: Optional[int] = None
    me_id: Optional[int] = None
    ficha_id: Optional[int] = None
    estado: Optional[Literal["DILATANDO", "DILATAR_CON_CICLO", "DILATADO"]] = None
    paciente_nombre: Optional[str] = Field(default=None, max_length=200)
    hora_turno: Optional[str] = Field(default=None, max_length=20)
    prestador_nombre: Optional[str] = Field(default=None, max_length=200)
    ubic_id: Optional[int] = None
    ubicacion_nombre: Optional[str] = Field(default=None, max_length=160)
    cons_id: Optional[int] = None
    consultorio_nombre: Optional[str] = Field(default=None, max_length=160)


class ValidarAperturaHcRequest(BaseModel):
    me_id: int
    turno_id: Optional[int] = None


# ------------------------------------------------------------------
# Dependencias y helpers
# ------------------------------------------------------------------


_perm_ver = require_module_permission("mis-pacientes", "ver")
_perm_gestionar = require_module_permission("mis-pacientes", "gestionar_estado")
_perm_filtros = require_module_permission("mis-pacientes", "configurar_filtros")


def _require_dilatacion_reader(request: Request) -> MisPacientesActorContext:
    actor = resolve_authenticated_rbac_actor(
        request,
        allowed_permissions=[
            ("mis-pacientes", "ver"),
            ("mis-pacientes", "gestionar_dilatacion"),
        ],
    )
    return actor


def _require_dilatacion_writer(request: Request) -> MisPacientesActorContext:
    actor = resolve_authenticated_rbac_actor(
        request,
        allowed_permissions=[
            ("mis-pacientes", "gestionar_dilatacion"),
            ("mis-pacientes", "ver"),
        ],
    )
    if actor.has_perm("mis-pacientes", "gestionar_dilatacion"):
        return actor
    if actor.geclisa_pre_id is not None:
        return actor
    raise HTTPException(
        status_code=403,
        detail="No tenés permiso 'mis-pacientes:gestionar_dilatacion' para modificar estados de dilatación.",
    )


def _require_ver_agenda_otros(request: Request) -> MisPacientesActorContext:
    return resolve_authenticated_rbac_actor(
        request,
        allowed_permissions=[("mis-pacientes", "ver_agenda_otros")],
    )


def _autoclear_dilatacion_best_effort(
    *,
    fecha: Optional[str],
    turno_id: Any,
    me_id: Any,
    updated_by: Optional[str],
) -> None:
    fecha_key = (fecha or _clinic_today_iso()).split("T")[0]
    tid = _normalize_positive_int(turno_id)
    mid = _normalize_positive_int(me_id)
    if tid is None and mid is None:
        return

    try:
        from app.db import supabase

        if supabase is None:
            return
        now_iso = datetime.now(timezone.utc).isoformat()
        update_payload: Dict[str, Any] = {
            "estado": None,
            "cleared_at": now_iso,
            "cleared_reason": "atendido",
            "updated_at": now_iso,
        }
        if updated_by:
            update_payload["updated_by"] = updated_by

        turno_key = f"turno:{tid}" if tid is not None else None
        or_parts: List[str] = []
        if turno_key:
            or_parts.append(f"slot_key.eq.{turno_key}")
        if mid is not None:
            or_parts.append(f"me_id.eq.{mid}")

        query = (
            supabase.table("turnos_dilatacion")
            .update(update_payload)
            .eq("fecha", fecha_key)
            .not_.is_("estado", "null")
        )
        if len(or_parts) == 1:
            if turno_key:
                query = query.eq("slot_key", turno_key)
            else:
                query = query.eq("me_id", mid)
        else:
            query = query.or_(",".join(or_parts))
        query.execute()
    except Exception as exc:
        logger.warning(
            "dilatacion_autoclear_failed fecha=%s turno_id=%s me_id=%s err=%s",
            fecha_key,
            tid,
            mid,
            exc,
        )


def _require_physician_geclisa_session(
    request: Request,
    _: str = Depends(_perm_ver),
) -> Tuple[PhysicianContext, str]:
    physician = resolve_authenticated_physician(
        request,
        allowed_permissions=[("mis-pacientes", "ver")],
    )
    token = geclisa_physician_session_manager.get_active_token(physician.usuario_perfil_id)
    if not token:
        raise HTTPException(
            status_code=401,
            detail={
                "code": "GECLISA_SESSION_REQUIRED",
                "message": "Iniciá sesión en Geclisa para operar Mis Pacientes.",
            },
        )
    return physician, token


def _assert_same_pre_id(physician: PhysicianContext, requested_pre_id: Optional[int]) -> int:
    if requested_pre_id is not None and int(requested_pre_id) != physician.geclisa_pre_id:
        raise HTTPException(
            status_code=403,
            detail="No tenés permiso para operar sobre otro prestador.",
        )
    return physician.geclisa_pre_id


def _build_en_curso_body(req: TurnoEstadoActionRequest, pre_id: int) -> Dict[str, Any]:
    raw = req.payload or {}
    turno_id = req.turno_id if req.turno_id is not None else raw.get("turnoId") or raw.get("turId")
    me_id = req.me_id if req.me_id is not None else raw.get("meId")
    circ_id = raw.get("circTurEncaId")
    body: Dict[str, Any] = {"preId": int(pre_id)}
    if me_id is not None:
        body["meId"] = int(me_id)
    if turno_id is not None:
        body["turnoId"] = int(turno_id)
    if circ_id is not None:
        body["circTurEncaId"] = int(circ_id)
    return body


def _build_marcar_atendido_body(req: TurnoEstadoActionRequest) -> Dict[str, Any]:
    raw = req.payload or {}
    turno_id = req.turno_id if req.turno_id is not None else raw.get("turnoId") or raw.get("turId") or 0
    me_id = req.me_id if req.me_id is not None else raw.get("meId") or 0
    return {"turnoId": int(turno_id), "meId": int(me_id)}


def _execute_geclisa(
    physician: PhysicianContext,
    action_name: str,
    endpoint_label: str,
    fn: Callable[[], Any],
    *,
    turno_id: Optional[int] = None,
    me_id: Optional[int] = None,
) -> Any:
    try:
        result = fn()
        logger.info(
            "mis_pacientes_audit action=%s usuario_perfil_id=%s pre_id=%s turno_id=%s me_id=%s endpoint=%s status=200",
            action_name,
            physician.usuario_perfil_id,
            physician.geclisa_pre_id,
            turno_id,
            me_id,
            endpoint_label,
        )
        return result
    except GeclisaUnauthorizedError:
        geclisa_physician_session_manager.invalidate_session(physician.usuario_perfil_id)
        logger.warning(
            "mis_pacientes_audit action=%s usuario_perfil_id=%s pre_id=%s turno_id=%s me_id=%s endpoint=%s status=401",
            action_name,
            physician.usuario_perfil_id,
            physician.geclisa_pre_id,
            turno_id,
            me_id,
            endpoint_label,
        )
        raise HTTPException(
            status_code=401,
            detail={
                "code": "GECLISA_SESSION_EXPIRED",
                "message": "Tu sesión de Geclisa expiró. Volvé a iniciar sesión.",
            },
        )
    except GeclisaBulkheadFull:
        logger.warning(
            "mis_pacientes_audit action=%s usuario_perfil_id=%s pre_id=%s turno_id=%s me_id=%s endpoint=%s status=503 reason=bulkhead_full",
            action_name,
            physician.usuario_perfil_id,
            physician.geclisa_pre_id,
            turno_id,
            me_id,
            endpoint_label,
        )
        raise HTTPException(
            status_code=503,
            detail={
                "code": "GECLISA_SATURATED",
                "message": "Geclisa está respondiendo lento o con alta demanda. Reintentá en unos segundos.",
            },
        )
    except requests.exceptions.ConnectionError as exc:
        msg = str(exc)
        if "circuit breaker" in msg.lower():
            logger.warning(
                "mis_pacientes_audit action=%s usuario_perfil_id=%s pre_id=%s turno_id=%s me_id=%s endpoint=%s status=503 reason=circuit_open",
                action_name,
                physician.usuario_perfil_id,
                physician.geclisa_pre_id,
                turno_id,
                me_id,
                endpoint_label,
            )
            raise HTTPException(
                status_code=503,
                detail={
                    "code": "GECLISA_CIRCUIT_OPEN",
                    "message": "Geclisa no responde temporalmente. Reintentá en unos segundos.",
                },
            )
        raise HTTPException(status_code=502, detail=f"Error al comunicarse con Geclisa: {exc}")
    except requests.HTTPError as exc:
        status_code = exc.response.status_code if exc.response is not None else 502
        logger.warning(
            "mis_pacientes_audit action=%s usuario_perfil_id=%s pre_id=%s turno_id=%s me_id=%s endpoint=%s status=%s",
            action_name,
            physician.usuario_perfil_id,
            physician.geclisa_pre_id,
            turno_id,
            me_id,
            endpoint_label,
            status_code,
        )
        raise HTTPException(
            status_code=502 if status_code >= 500 else status_code,
            detail=f"Geclisa rechazó la operación ({endpoint_label}, HTTP {status_code}).",
        )
    except Exception as exc:
        logger.error(
            "mis_pacientes_audit action=%s usuario_perfil_id=%s pre_id=%s turno_id=%s me_id=%s endpoint=%s error=%s",
            action_name,
            physician.usuario_perfil_id,
            physician.geclisa_pre_id,
            turno_id,
            me_id,
            endpoint_label,
            str(exc),
        )
        raise HTTPException(status_code=502, detail=f"Error al comunicarse con Geclisa: {exc}")


# ------------------------------------------------------------------
# Endpoints de lectura y catálogos
# ------------------------------------------------------------------


@router.get("/datos-iniciales")
def obtener_datos_iniciales(
    ctx: Tuple[PhysicianContext, str] = Depends(_require_physician_geclisa_session),
):
    physician, token = ctx
    return _execute_geclisa(
        physician,
        "datos_iniciales",
        "/api/mis-pacientes/datos-iniciales",
        lambda: geclisa_client.get_mis_pacientes_datos_iniciales(token_override=token),
    )


@router.get("/catalogos")
def obtener_catalogos(
    ctx: Tuple[PhysicianContext, str] = Depends(_require_physician_geclisa_session),
):
    physician, token = ctx
    pre_id = physician.geclisa_pre_id

    def _fetch_all():
        redis_key = f"mp:catalogos:{pre_id}"
        static_data = _redis_get_json(redis_key)
        if not isinstance(static_data, dict):
            now = time.time()
            with _catalog_cache_lock:
                static_entry = _static_catalogs_cache.get(pre_id)
            if static_entry is not None and static_entry[0] > now:
                static_data = static_entry[1]
            else:
                servicios = geclisa_client.get_mis_pacientes_servicios(pre_id, token_override=token)
                consultorios = geclisa_client.get_mis_pacientes_consultorios(pre_id, token_override=token)
                ubicaciones = geclisa_client.get_mis_pacientes_ubicaciones(pre_id, token_override=token)
                niveles_privacidad = geclisa_client.get_niveles_privacidad(token_override=token)
                static_data = {
                    "servicios": servicios,
                    "consultorios": consultorios,
                    "ubicaciones": ubicaciones,
                    "niveles_privacidad": niveles_privacidad,
                }
                with _catalog_cache_lock:
                    _servicios_cache[pre_id] = (time.time() + _CATALOG_CACHE_TTL, servicios)
                    _static_catalogs_cache[pre_id] = (time.time() + _CATALOG_CACHE_TTL, static_data)
                _redis_set_json(f"mp:servicios:{pre_id}", servicios, int(_CATALOG_CACHE_TTL))
                _redis_set_json(redis_key, static_data, int(_CATALOG_CACHE_TTL))

        cronogramas = _get_prestadores_crono_cached(token)
        return {
            "pre_id": pre_id,
            **static_data,
            "cronogramas": cronogramas,
        }

    return _execute_geclisa(
        physician,
        "catalogos",
        "/api/mis-pacientes/catalogos",
        _fetch_all,
    )


def _fetch_turnos_core(
    *,
    target_pre_id: int,
    token: str,
    fecha: Optional[str],
    serv_id: Optional[int],
    cons_id: Optional[int],
    ubic_id: Optional[int],
    ocultar_turnos_libres: bool,
    ocultar_atendidos_no_recep: bool,
    solo_sin_diagnostico: bool,
) -> Any:
    fecha_key = (fecha or _clinic_today_iso()).split("T")[0]
    can_use_cache = cons_id is None and ubic_id is None and not solo_sin_diagnostico
    cache_key = f"mp:turnos:{target_pre_id}:{fecha_key}:{int(ocultar_turnos_libres)}:{int(ocultar_atendidos_no_recep)}"

    if can_use_cache:
        cached_agenda = _redis_get_json(cache_key)
        if isinstance(cached_agenda, list):
            _enrich_financiador_sigla(cached_agenda)
            if serv_id is None:
                return cached_agenda
            return [
                item
                for item in cached_agenda
                if isinstance(item, dict) and (item.get("_serv_id") == serv_id or item.get("servId") == serv_id)
            ]

    if not can_use_cache and serv_id is not None:
        raw_turnos = geclisa_client.get_mis_pacientes_turnos_por_dia(
            target_pre_id,
            token_override=token,
            fecha=fecha,
            serv_id=serv_id,
            cons_id=cons_id,
            ubic_id=ubic_id,
            ocultar_turnos_libres=ocultar_turnos_libres,
            ocultar_atendidos_no_recep=ocultar_atendidos_no_recep,
            solo_sin_diagnostico=solo_sin_diagnostico,
        )
        _enrich_financiador_sigla(raw_turnos)
        return raw_turnos

    # Geclisa Centrovisión devuelve [] si no se especifica servId; consultar servicios del prestador secuencialmente bajo el mamparo
    servicios = _get_servicios_cached(target_pre_id, token)
    serv_ids = [
        int(s["id"])
        for s in (servicios if isinstance(servicios, list) else [])
        if isinstance(s, dict) and s.get("id")
    ]
    if not serv_ids:
        return geclisa_client.get_mis_pacientes_turnos_por_dia(
            target_pre_id,
            token_override=token,
            fecha=fecha,
            cons_id=cons_id,
            ubic_id=ubic_id,
            ocultar_turnos_libres=ocultar_turnos_libres,
            ocultar_atendidos_no_recep=ocultar_atendidos_no_recep,
            solo_sin_diagnostico=solo_sin_diagnostico,
        )

    combined = []
    seen_keys = set()
    for sid in serv_ids:
        chunk = geclisa_client.get_mis_pacientes_turnos_por_dia(
            target_pre_id,
            token_override=token,
            fecha=fecha,
            serv_id=sid,
            cons_id=cons_id,
            ubic_id=ubic_id,
            ocultar_turnos_libres=ocultar_turnos_libres,
            ocultar_atendidos_no_recep=ocultar_atendidos_no_recep,
            solo_sin_diagnostico=solo_sin_diagnostico,
        )
        if isinstance(chunk, list):
            for item in chunk:
                if isinstance(item, dict):
                    item.setdefault("_serv_id", sid)
                tid = item.get("turnoId") if isinstance(item, dict) else None
                key = (tid, sid) if tid else id(item)
                if key not in seen_keys:
                    seen_keys.add(key)
                    combined.append(item)
    combined.sort(key=lambda x: str((x or {}).get("hsIni") or (x or {}).get("hora") or "99:99"))

    # Enriquecer con turFechaAtendido / turHoraAtendido cuando haya turnos finalizados (con caché Redis L2)
    if any(isinstance(t, dict) and t.get("atendido") is True for t in combined):
        try:
            agenda_cache_key = f"mp:turnos:{target_pre_id}:agenda_det:{fecha_key}"
            agenda_det = _redis_get_json(agenda_cache_key)
            if agenda_det is None:
                agenda_det = geclisa_client.obtener_agenda_prestador(target_pre_id, fecha_key)
                if isinstance(agenda_det, list):
                    _redis_set_json(agenda_cache_key, agenda_det, _TURNOS_CACHE_TTL)
            by_tid = {
                int(a["turno_id"]): (a.get("detalle_geclisa") or {})
                for a in (agenda_det if isinstance(agenda_det, list) else [])
                if isinstance(a, dict) and a.get("turno_id")
            }
            for item in combined:
                if not isinstance(item, dict):
                    continue
                tid = item.get("turnoId")
                if tid and int(tid) in by_tid:
                    det = by_tid[int(tid)]
                    if det.get("turHoraAtendido"):
                        item["horaAtendido"] = str(det["turHoraAtendido"]).strip()
                    if det.get("turFechaAtendido"):
                        item["fechaAtendido"] = det["turFechaAtendido"]
                    if det.get("turHoraEspera"):
                        item["horaEspera"] = str(det["turHoraEspera"]).strip()
                    if det.get("turFechaEspera"):
                        item["fechaEspera"] = det["turFechaEspera"]
        except Exception as enrich_exc:
            logger.debug(f"No se pudo enriquecer horaAtendido: {enrich_exc}")

    _enrich_financiador_sigla(combined)

    if can_use_cache:
        _redis_set_json(cache_key, combined, _TURNOS_CACHE_TTL)
        if serv_id is not None:
            return [
                item
                for item in combined
                if isinstance(item, dict) and (item.get("_serv_id") == serv_id or item.get("servId") == serv_id)
            ]

    return combined


@router.get("/turnos")
def obtener_turnos_por_dia(
    request: Request,
    fecha: Optional[str] = Query(default=None),
    serv_id: Optional[int] = Query(default=None),
    cons_id: Optional[int] = Query(default=None),
    ubic_id: Optional[int] = Query(default=None),
    ocultar_turnos_libres: bool = Query(default=False),
    ocultar_atendidos_no_recep: bool = Query(default=False),
    solo_sin_diagnostico: bool = Query(default=False),
    pre_id: Optional[int] = Query(default=None),
    _: str = Depends(_perm_ver),
):
    # Ruta multi-medico solo lectura (secretarias con mis-pacientes:ver_agenda_otros)
    actor: Optional[MisPacientesActorContext] = None
    try:
        actor = resolve_authenticated_rbac_actor(
            request,
            allowed_permissions=[("mis-pacientes", "ver_agenda_otros")],
        )
    except HTTPException as exc:
        if exc.status_code not in (401, 403):
            raise
        actor = None

    if actor is not None and actor.has_perm("mis-pacientes", "ver_agenda_otros"):
        is_cross_pre = pre_id is not None and (actor.geclisa_pre_id is None or int(pre_id) != actor.geclisa_pre_id)
        if is_cross_pre or actor.geclisa_pre_id is None:
            if pre_id is None or int(pre_id) <= 0:
                raise HTTPException(
                    status_code=400,
                    detail="Debe indicar un 'pre_id' válido para consultar la agenda de otro prestador.",
                )
            target_pre_id = int(pre_id)
            try:
                tech_token = geclisa_client._obtener_token()
                items = _fetch_turnos_core(
                    target_pre_id=target_pre_id,
                    token=tech_token,
                    fecha=fecha,
                    serv_id=serv_id,
                    cons_id=cons_id,
                    ubic_id=ubic_id,
                    ocultar_turnos_libres=ocultar_turnos_libres,
                    ocultar_atendidos_no_recep=ocultar_atendidos_no_recep,
                    solo_sin_diagnostico=solo_sin_diagnostico,
                )
            except GeclisaBulkheadFull as exc:
                raise HTTPException(status_code=503, detail=str(exc))
            except ConnectionError as exc:
                logger.warning("mis_pacientes_agenda_otros_circuit_open pre_id=%s err=%s", target_pre_id, exc)
                raise HTTPException(
                    status_code=503,
                    detail="Geclisa se encuentra temporalmente degradado. Reintentá en unos segundos.",
                )
            except GeclisaUnauthorizedError as exc:
                logger.error("mis_pacientes_agenda_otros_tech_unauth pre_id=%s err=%s", target_pre_id, exc)
                raise HTTPException(
                    status_code=503,
                    detail="No se pudo autenticar el servicio técnico con Geclisa.",
                )
            except Exception as exc:
                logger.error("mis_pacientes_agenda_otros_error pre_id=%s err=%s", target_pre_id, exc)
                raise HTTPException(status_code=502, detail="No se pudo consultar la agenda en Geclisa.")
            logger.info(
                "mis_pacientes_audit action=turnos_por_dia_readonly usuario_perfil_id=%s pre_id=%s endpoint=/api/mis-pacientes/turnos status=200",
                actor.usuario_perfil_id,
                target_pre_id,
            )
            return {"items": items if isinstance(items, list) else [], "readOnly": True}

    physician, token = _require_physician_geclisa_session(request, _)
    target_pre_id = _assert_same_pre_id(physician, pre_id)
    return _execute_geclisa(
        physician,
        "turnos_por_dia",
        "/api/mis-pacientes/turnos-por-dia",
        lambda: _fetch_turnos_core(
            target_pre_id=target_pre_id,
            token=token,
            fecha=fecha,
            serv_id=serv_id,
            cons_id=cons_id,
            ubic_id=ubic_id,
            ocultar_turnos_libres=ocultar_turnos_libres,
            ocultar_atendidos_no_recep=ocultar_atendidos_no_recep,
            solo_sin_diagnostico=solo_sin_diagnostico,
        ),
    )


@router.get("/en-curso")
def obtener_paciente_en_curso(
    pre_id: Optional[int] = Query(default=None),
    ctx: Tuple[PhysicianContext, str] = Depends(_require_physician_geclisa_session),
):
    physician, token = ctx
    target_pre_id = _assert_same_pre_id(physician, pre_id)
    return _execute_geclisa(
        physician,
        "paciente_en_curso",
        f"/api/mis-pacientes/paciente-en-curso/{target_pre_id}",
        lambda: geclisa_client.get_paciente_en_curso(target_pre_id, token_override=token),
    )


# ------------------------------------------------------------------
# Endpoints de mutación y deuda
# ------------------------------------------------------------------


@router.post("/filtros")
def guardar_filtros_profesional(
    body: GuardarFiltrosRequest,
    _: str = Depends(_perm_filtros),
    ctx: Tuple[PhysicianContext, str] = Depends(_require_physician_geclisa_session),
):
    physician, token = ctx
    target_pre_id = _assert_same_pre_id(physician, body.pre_id)
    return _execute_geclisa(
        physician,
        "guardar_filtros",
        "/api/Prestadores/config-turnos-patient-per-day-by-profesional",
        lambda: geclisa_client.guardar_config_turnos_profesional(
            target_pre_id,
            body.ocultar_turnos_libres,
            body.ocultar_atendidos_no_recep,
            token_override=token,
        ),
    )


@router.post("/privacidad")
def actualizar_nivel_privacidad(
    body: ActualizarPrivacidadRequest,
    _: str = Depends(_perm_filtros),
    ctx: Tuple[PhysicianContext, str] = Depends(_require_physician_geclisa_session),
):
    physician, token = ctx
    raw = body.payload or {}
    np_id = body.nivel_privacidad_id if body.nivel_privacidad_id is not None else raw.get("npId")
    if np_id is None:
        raise HTTPException(status_code=400, detail="Se requiere nivel_privacidad_id (npId).")
    payload = {"npId": int(np_id), "preId": int(physician.geclisa_pre_id)}
    return _execute_geclisa(
        physician,
        "actualizar_privacidad",
        "/api/mis-pacientes/actualizar-nivel-privacidad",
        lambda: geclisa_client.actualizar_nivel_privacidad(payload, token_override=token),
    )


def _require_me_id(me_id: Optional[int], action_label: str) -> int:
    if not me_id or int(me_id) <= 0:
        raise HTTPException(
            status_code=400,
            detail=f"El paciente debe estar recepcionado (en espera con meId) para {action_label}.",
        )
    return int(me_id)


@router.post("/en-curso/marcar")
def marcar_paciente_en_curso(
    body: TurnoEstadoActionRequest,
    _: str = Depends(_perm_gestionar),
    ctx: Tuple[PhysicianContext, str] = Depends(_require_physician_geclisa_session),
):
    physician, token = ctx
    target_pre_id = _assert_same_pre_id(physician, body.pre_id)
    geclisa_body = _build_en_curso_body(body, target_pre_id)
    _require_me_id(geclisa_body.get("meId"), "marcar en consultorio")
    res = _execute_geclisa(
        physician,
        "marcar_en_curso",
        "/api/mis-pacientes/marcar-paciente-en-curso",
        lambda: geclisa_client.marcar_paciente_en_curso(geclisa_body, token_override=token),
        turno_id=geclisa_body.get("turnoId"),
        me_id=geclisa_body.get("meId"),
    )
    _invalidate_turnos_cache_for_physician(target_pre_id)
    return res


@router.post("/en-curso/cerrar")
def cerrar_paciente_en_curso(
    pre_id: Optional[int] = Query(default=None),
    _: str = Depends(_perm_gestionar),
    ctx: Tuple[PhysicianContext, str] = Depends(_require_physician_geclisa_session),
):
    physician, token = ctx
    target_pre_id = _assert_same_pre_id(physician, pre_id)
    res = _execute_geclisa(
        physician,
        "cerrar_en_curso",
        f"/api/mis-pacientes/cerrar-paciente-en-curso/{target_pre_id}",
        lambda: geclisa_client.cerrar_paciente_en_curso(target_pre_id, token_override=token),
    )
    _invalidate_turnos_cache_for_physician(target_pre_id)
    return res


@router.post("/atendido")
def marcar_paciente_atendido(
    body: TurnoEstadoActionRequest,
    _: str = Depends(_perm_gestionar),
    ctx: Tuple[PhysicianContext, str] = Depends(_require_physician_geclisa_session),
):
    physician, token = ctx
    target_pre_id = _assert_same_pre_id(physician, body.pre_id)
    geclisa_body = _build_marcar_atendido_body(body)
    _require_me_id(geclisa_body.get("meId"), "marcar como atendido")
    res = _execute_geclisa(
        physician,
        "marcar_atendido",
        "/api/mis-pacientes/marcar-atendido",
        lambda: geclisa_client.marcar_atendido(geclisa_body, token_override=token),
        turno_id=geclisa_body["turnoId"],
        me_id=geclisa_body["meId"],
    )
    _invalidate_turnos_cache_for_physician(target_pre_id)
    _autoclear_dilatacion_best_effort(
        fecha=body.fecha,
        turno_id=geclisa_body.get("turnoId"),
        me_id=geclisa_body.get("meId"),
        updated_by=physician.usuario_perfil_id,
    )
    return res


@router.post("/no-atendido")
def marcar_paciente_no_atendido(
    body: TurnoEstadoActionRequest,
    _: str = Depends(_perm_gestionar),
    ctx: Tuple[PhysicianContext, str] = Depends(_require_physician_geclisa_session),
):
    physician, token = ctx
    target_pre_id = _assert_same_pre_id(physician, body.pre_id)
    geclisa_body = _build_marcar_atendido_body(body)
    _require_me_id(geclisa_body.get("meId"), "marcar como no atendido")
    res = _execute_geclisa(
        physician,
        "marcar_no_atendido",
        "/api/mis-pacientes/marcar-no-atendido",
        lambda: geclisa_client.marcar_no_atendido(geclisa_body, token_override=token),
        turno_id=geclisa_body["turnoId"],
        me_id=geclisa_body["meId"],
    )
    _invalidate_turnos_cache_for_physician(target_pre_id)
    return res


@router.post("/validar-apertura-hc")
def validar_apertura_hc(
    body: ValidarAperturaHcRequest,
    ctx: Tuple[PhysicianContext, str] = Depends(_require_physician_geclisa_session),
):
    physician, token = ctx
    me_id = _require_me_id(body.me_id, "validar apertura de Historia Clínica")

    def _run():
        carga = geclisa_client.validar_carga_atencion(
            me_id,
            token_override=token,
            turno_id=body.turno_id,
        )
        if isinstance(carga, dict) and carga.get("puedeCargar") is False:
            return {
                "permitido": False,
                "bloqueo": "VALIDAR_CARGA",
                "mensaje": carga.get("mensaje") or "Geclisa no habilita la carga de atención para este turno.",
                "validar_carga": carga,
            }
        return {"permitido": True, "validar_carga": carga}

    return _execute_geclisa(
        physician,
        "validar_apertura_hc",
        f"/api/Atenciones/validar-carga/{me_id}",
        _run,
        turno_id=body.turno_id,
        me_id=me_id,
    )


def _parse_iso_calendar_date(value: Any) -> Optional[Any]:
    from datetime import date as _date

    if not value or not isinstance(value, str):
        return None
    raw = value.strip().split("T")[0].split(" ")[0]
    try:
        return _date.fromisoformat(raw)
    except ValueError:
        return None


@router.get("/turno/{turno_id}/detalle")
def obtener_detalle_turno(
    request: Request,
    turno_id: int,
    _: str = Depends(_perm_ver),
):
    actor: Optional[MisPacientesActorContext] = None
    try:
        actor = resolve_authenticated_rbac_actor(
            request,
            allowed_permissions=[("mis-pacientes", "ver_agenda_otros")],
        )
    except HTTPException as exc:
        if exc.status_code not in (401, 403):
            raise
        actor = None

    allow_cross_pre = bool(actor is not None and actor.has_perm("mis-pacientes", "ver_agenda_otros"))
    if allow_cross_pre:
        try:
            tech_token = geclisa_client._obtener_token()
            data = geclisa_client.get_turno_detalle(turno_id, token_override=tech_token)
        except GeclisaBulkheadFull as exc:
            raise HTTPException(status_code=503, detail=str(exc))
        except ConnectionError as exc:
            logger.warning("mis_pacientes_detalle_circuit_open turno_id=%s err=%s", turno_id, exc)
            raise HTTPException(
                status_code=503,
                detail="Geclisa se encuentra temporalmente degradado. Reintentá en unos segundos.",
            )
        except GeclisaUnauthorizedError as exc:
            logger.error("mis_pacientes_detalle_tech_unauth turno_id=%s err=%s", turno_id, exc)
            raise HTTPException(
                status_code=503,
                detail="No se pudo autenticar el servicio técnico con Geclisa.",
            )
        except Exception as exc:
            logger.error("mis_pacientes_detalle_readonly_error turno_id=%s err=%s", turno_id, exc)
            raise HTTPException(status_code=502, detail="No se pudo obtener el detalle del turno en Geclisa.")
    else:
        physician, token = _require_physician_geclisa_session(request, _)
        data = _execute_geclisa(
            physician,
            "detalle_turno",
            f"/api/Turnos/{turno_id}",
            lambda: geclisa_client.get_turno_detalle(turno_id, token_override=token),
            turno_id=turno_id,
        )

    if not isinstance(data, dict):
        return {
            "turno_id": turno_id,
            "fecha_turno": None,
            "fecha_otorgado": None,
            "dias_anticipacion": None,
            "nro_afiliado": None,
            "edad": None,
            "genero": None,
            "telefono": None,
            "correo": None,
            "observaciones": None,
        }

    if not allow_cross_pre:
        raw_pre_id = data.get("preId")
        if raw_pre_id is not None and int(raw_pre_id) > 0 and int(raw_pre_id) != physician.geclisa_pre_id:
            raise HTTPException(
                status_code=403,
                detail="No tenés permiso para ver turnos de otro prestador.",
            )

    fecha_turno = data.get("turFecha")
    fecha_otorgado = data.get("turFechaSol") or data.get("fecAlta")
    d_turno = _parse_iso_calendar_date(fecha_turno)
    d_otorgado = _parse_iso_calendar_date(fecha_otorgado)
    dias_anticipacion = (d_turno - d_otorgado).days if (d_turno and d_otorgado) else None

    return {
        "turno_id": turno_id,
        "fecha_turno": fecha_turno,
        "fecha_otorgado": fecha_otorgado,
        "dias_anticipacion": dias_anticipacion,
        "nro_afiliado": str(data.get("pacNroAfiliado") or "").strip() or None,
        "edad": data.get("pacEdad") or None,
        "genero": str(data.get("pacSexo") or "").strip() or None,
        "telefono": str(data.get("pacCelular") or data.get("pacTelefono") or "").strip() or None,
        "correo": str(data.get("pacEmail") or "").strip() or None,
        "observaciones": str(data.get("turObs") or "").strip() or None,
    }


@router.post("/obras-sociales/sync")
def sincronizar_obras_sociales_siglas(
    _: str = Depends(_perm_filtros),
    ctx: Tuple[PhysicianContext, str] = Depends(_require_physician_geclisa_session),
):
    """
    Sincroniza `public.geclisa_obras_sociales` desde `GET /api/ObrasSociales/all`
    sin pisar `sigla_override`, e invalida el caché RAM/Redis L2.
    """
    physician, token = ctx
    items = _execute_geclisa(
        physician,
        "sync_obras_sociales",
        "/api/ObrasSociales/all",
        lambda: geclisa_client.get_obras_sociales_all(token_override=token),
    )
    if not isinstance(items, list):
        return {"synced": 0}

    from app.db import supabase

    if supabase is None:
        raise HTTPException(status_code=500, detail="Base de datos no disponible.")

    rows = []
    for it in items:
        if not isinstance(it, dict) or not it.get("id") or not it.get("nombre"):
            continue
        rows.append(
            {
                "geclisa_os_id": int(it["id"]),
                "nombre": str(it["nombre"]).strip(),
                "nombre_norm": _normalize_os_name(it["nombre"]),
                "sigla": str(it.get("sigla") or "").strip() or None,
                "codigo": str(it.get("codigo") or "").strip() or None,
                "activo": True,
            }
        )

    if rows:
        supabase.table("geclisa_obras_sociales").upsert(
            rows,
            on_conflict="geclisa_os_id",
        ).execute()

    with _catalog_cache_lock:
        _siglas_cache["data"] = {}
        _siglas_cache["expires_at"] = 0.0
    client = get_geclisa_redis_client()
    if client is not None:
        try:
            client.delete(_SIGLAS_REDIS_KEY)
        except Exception:
            pass

    return {"synced": len(rows)}


# ------------------------------------------------------------------
# Dilatación (Supabase) y selector multi-médico (read-only)
# ------------------------------------------------------------------


@router.get("/dilatacion")
def listar_dilatacion_por_fecha(
    fecha: Optional[str] = Query(default=None),
    actor: MisPacientesActorContext = Depends(_require_dilatacion_reader),
):
    fecha_key = (fecha or _clinic_today_iso()).split("T")[0]
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", fecha_key):
        raise HTTPException(status_code=422, detail="Formato de fecha inválido (esperado YYYY-MM-DD).")

    from app.db import supabase

    if supabase is None:
        raise HTTPException(status_code=500, detail="Base de datos no disponible.")

    res = (
        supabase.table("turnos_dilatacion")
        .select("*")
        .eq("fecha", fecha_key)
        .not_.is_("estado", "null")
        .order("iniciado_at", desc=False)
        .execute()
    )
    return {"items": res.data or []}


@router.post("/dilatacion")
def actualizar_estado_dilatacion(
    body: DilatacionMutationRequest,
    actor: MisPacientesActorContext = Depends(_require_dilatacion_writer),
):
    if not actor.has_perm("mis-pacientes", "gestionar_dilatacion"):
        if actor.geclisa_pre_id is None or int(body.geclisa_pre_id) != actor.geclisa_pre_id:
            raise HTTPException(
                status_code=403,
                detail="Solo podés actualizar dilatación de tus propios turnos.",
            )

    slot_key = _build_dilatacion_slot_key(body.turno_id, body.me_id)
    if not slot_key:
        raise HTTPException(
            status_code=422,
            detail="Debe indicar turno_id > 0 o me_id > 0 para identificar el turno.",
        )

    from app.db import supabase

    if supabase is None:
        raise HTTPException(status_code=500, detail="Base de datos no disponible.")

    rpc_params: Dict[str, Any] = {
        "p_fecha": body.fecha,
        "p_slot_key": slot_key,
        "p_geclisa_pre_id": int(body.geclisa_pre_id),
        "p_estado": body.estado,
        "p_turno_id": _normalize_positive_int(body.turno_id),
        "p_me_id": _normalize_positive_int(body.me_id),
        "p_ficha_id": _normalize_positive_int(body.ficha_id),
        "p_paciente_nombre": body.paciente_nombre,
        "p_hora_turno": body.hora_turno,
        "p_prestador_nombre": body.prestador_nombre,
        "p_ubic_id": _normalize_positive_int(body.ubic_id),
        "p_ubicacion_nombre": body.ubicacion_nombre,
        "p_cons_id": _normalize_positive_int(body.cons_id),
        "p_consultorio_nombre": body.consultorio_nombre,
        "p_updated_by": actor.usuario_perfil_id,
    }
    try:
        res = supabase.rpc("set_turno_dilatacion", rpc_params).execute()
    except Exception as exc:
        msg = str(exc)
        if "22023" in msg or "paciente_nombre" in msg:
            raise HTTPException(status_code=422, detail=msg)
        logger.error(
            "mis_pacientes_dilatacion_error usuario_perfil_id=%s slot_key=%s err=%s",
            actor.usuario_perfil_id,
            slot_key,
            exc,
        )
        raise HTTPException(status_code=500, detail="No se pudo actualizar el estado de dilatación.")

    row = res.data[0] if isinstance(res.data, list) and res.data else res.data
    logger.info(
        "mis_pacientes_dilatacion action=set usuario_perfil_id=%s pre_id=%s slot_key=%s estado=%s",
        actor.usuario_perfil_id,
        body.geclisa_pre_id,
        slot_key,
        body.estado,
    )
    return row


@router.get("/prestadores")
def listar_prestadores_activos(
    actor: MisPacientesActorContext = Depends(_require_ver_agenda_otros),
):
    now = time.time()
    with _catalog_cache_lock:
        if _prestadores_cache["expires_at"] > now and isinstance(_prestadores_cache["data"], list):
            return {"items": _prestadores_cache["data"]}

    redis_items = _redis_get_json(_PRESTADORES_REDIS_KEY)
    if isinstance(redis_items, list) and redis_items:
        with _catalog_cache_lock:
            _prestadores_cache["data"] = redis_items
            _prestadores_cache["expires_at"] = time.time() + _CATALOG_CACHE_TTL
        return {"items": redis_items}

    from app.db import supabase

    if supabase is None:
        raise HTTPException(status_code=500, detail="Base de datos no disponible.")

    res = (
        supabase.table("prestadores")
        .select("geclisa_pre_id, nombre_apellido")
        .eq("activo", True)
        .not_.is_("geclisa_pre_id", "null")
        .order("nombre_apellido")
        .execute()
    )
    items = [
        {
            "geclisa_pre_id": int(r["geclisa_pre_id"]),
            "nombre": str(r.get("nombre_apellido") or f"Prestador #{r['geclisa_pre_id']}").strip(),
        }
        for r in (res.data or [])
        if r.get("geclisa_pre_id")
    ]
    if items:
        _redis_set_json(_PRESTADORES_REDIS_KEY, items, int(_CATALOG_CACHE_TTL))
    with _catalog_cache_lock:
        _prestadores_cache["data"] = items
        _prestadores_cache["expires_at"] = time.time() + _CATALOG_CACHE_TTL
    return {"items": items}


def _get_prestadores_crono_cached(token: str) -> List[Dict[str, Any]]:
    now = time.time()
    with _catalog_cache_lock:
        if _prestadores_crono_cache["expires_at"] > now and _prestadores_crono_cache["data"]:
            return _prestadores_crono_cache["data"]

    redis_items = _redis_get_json(_PRESTADORES_CRONO_REDIS_KEY)
    if isinstance(redis_items, list) and redis_items:
        with _catalog_cache_lock:
            _prestadores_crono_cache["data"] = redis_items
            _prestadores_crono_cache["expires_at"] = time.time() + _CRONO_CACHE_TTL
        return redis_items

    with _crono_fetch_lock:
        now = time.time()
        with _catalog_cache_lock:
            if _prestadores_crono_cache["expires_at"] > now and _prestadores_crono_cache["data"]:
                return _prestadores_crono_cache["data"]
        raw = geclisa_client.get_prestadores_cronogramas_vigentes(token_override=token)
        items = raw if isinstance(raw, list) else []
        if items:
            _redis_set_json(_PRESTADORES_CRONO_REDIS_KEY, items, int(_CRONO_CACHE_TTL))
            with _catalog_cache_lock:
                _prestadores_crono_cache["data"] = items
                _prestadores_crono_cache["expires_at"] = time.time() + _CRONO_CACHE_TTL
        return items


def _get_cronogramas_turnos_cached(fecha_key: str, token: str) -> List[Dict[str, Any]]:
    now = time.time()
    with _catalog_cache_lock:
        entry = _cronogramas_fecha_cache.get(fecha_key)
        if entry and entry[0] > now:
            return entry[1]

    redis_key = f"mp:cronogramas_vig:{fecha_key}"
    redis_items = _redis_get_json(redis_key)
    if isinstance(redis_items, list):
        with _catalog_cache_lock:
            _cronogramas_fecha_cache[fecha_key] = (time.time() + _CRONO_CACHE_TTL, redis_items)
        return redis_items

    with _crono_fetch_lock:
        now = time.time()
        with _catalog_cache_lock:
            entry = _cronogramas_fecha_cache.get(fecha_key)
            if entry and entry[0] > now:
                return entry[1]
        raw = geclisa_client.get_cronogramas_turnos(fecha_key, token_override=token)
        items = raw if isinstance(raw, list) else []
        if items:
            _redis_set_json(redis_key, items, int(_CRONO_CACHE_TTL))
            with _catalog_cache_lock:
                _cronogramas_fecha_cache[fecha_key] = (time.time() + _CRONO_CACHE_TTL, items)
        return items


@router.get("/agenda-otros/prestadores")
def listar_prestadores_con_agenda(
    fecha: Optional[str] = Query(default=None),
    actor: MisPacientesActorContext = Depends(_require_ver_agenda_otros),
):
    """
    Devuelve unicamente los prestadores con horario/agenda vigente en la fecha seleccionada,
    junto con sus servicios y consultorios/sedes. Usa 2 llamadas globales cacheadas 15 min
    en RAM + Redis L2 (sin N+1 contra Geclisa).
    """
    fecha_key = (fecha or _clinic_today_iso()).split("T")[0]
    try:
        target_dt = datetime.strptime(fecha_key, "%Y-%m-%d")
    except ValueError:
        raise HTTPException(status_code=422, detail="Formato de fecha inválido (esperado YYYY-MM-DD).")

    target_day_norm = _normalize_day_es(_WEEKDAYS_ES[target_dt.weekday()])

    try:
        tech_token = geclisa_client._obtener_token()
        crono_rows = _get_cronogramas_turnos_cached(fecha_key, tech_token)
        prest_crono = _get_prestadores_crono_cached(tech_token)
    except GeclisaBulkheadFull as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except Exception as exc:
        logger.error("mis_pacientes_agenda_otros_crono_error fecha=%s err=%s", fecha_key, exc)
        raise HTTPException(status_code=502, detail="No se pudo obtener los cronogramas vigentes de Geclisa.")

    by_mat: Dict[str, Tuple[int, str]] = {}
    by_name: Dict[str, Tuple[int, str]] = {}
    for p in prest_crono:
        if not isinstance(p, dict) or not p.get("preId"):
            continue
        pid = int(p["preId"])
        pnom = re.sub(r"\s+", " ", str(p.get("preNom") or f"Prestador #{pid}")).strip()
        mat = str(p.get("preMatp") or "").strip()
        if mat:
            by_mat[mat] = (pid, pnom)
        n_norm = _normalize_person_name(pnom)
        if n_norm:
            by_name[n_norm] = (pid, pnom)

    grouped: Dict[int, Dict[str, Any]] = {}
    all_servicios = set()
    all_consultorios = set()

    for row in crono_rows:
        if not isinstance(row, dict):
            continue
        if _normalize_day_es(row.get("dia")) != target_day_norm:
            continue
        fec_ini = _parse_dmy_date(row.get("fecIni"))
        fec_fin = _parse_dmy_date(row.get("fecFin"))
        if fec_ini and target_dt < fec_ini:
            continue
        if fec_fin and target_dt > fec_fin:
            continue

        mat_str = str(row.get("matricula") or "").strip()
        p_raw_name = re.sub(r"\s+", " ", str(row.get("prestador") or "")).strip()
        match = by_mat.get(mat_str) if mat_str else None
        if not match and p_raw_name:
            match = by_name.get(_normalize_person_name(p_raw_name))
        if not match:
            continue

        pre_id, pre_nombre = match
        serv = re.sub(r"\s+", " ", str(row.get("servicio") or "")).strip()
        cons = re.sub(r"\s+", " ", str(row.get("consultorio") or "")).strip()
        hs_ini = str(row.get("hsIni") or "").strip()
        hs_fin = str(row.get("hsFin") or "").strip()
        horario = f"{hs_ini}-{hs_fin}" if hs_ini and hs_fin else hs_ini

        entry = grouped.setdefault(
            pre_id,
            {
                "geclisa_pre_id": pre_id,
                "nombre": pre_nombre,
                "servicios": set(),
                "consultorios": set(),
                "horarios": set(),
            },
        )
        if serv:
            entry["servicios"].add(serv)
            all_servicios.add(serv)
        if cons:
            entry["consultorios"].add(cons)
            all_consultorios.add(cons)
        if horario:
            entry["horarios"].add(horario)

    items = [
        {
            "geclisa_pre_id": v["geclisa_pre_id"],
            "nombre": v["nombre"],
            "servicios": sorted(v["servicios"]),
            "consultorios": sorted(v["consultorios"]),
            "horarios": sorted(v["horarios"]),
        }
        for v in grouped.values()
    ]
    items.sort(key=lambda x: x["nombre"])

    return {
        "fecha": fecha_key,
        "dia": _WEEKDAYS_ES[target_dt.weekday()],
        "items": items,
        "servicios": sorted(all_servicios),
        "consultorios": sorted(all_consultorios),
    }
