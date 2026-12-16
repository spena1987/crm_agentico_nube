"""
Router BFF para el módulo "Mis Pacientes" (Perfil Profesional Médico).
Todas las operaciones requieren sesión médica autenticada en Geclisa (sin fallback técnico)
y validan `prestadores.geclisa_pre_id` desde el perfil autenticado.
"""

from concurrent.futures import ThreadPoolExecutor
import logging
import threading
import time
from typing import Any, Callable, Dict, Optional, Tuple

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel
import requests

from app.auth import PhysicianContext, require_module_permission, resolve_authenticated_physician
from app.services.geclisa_auth_service import geclisa_physician_session_manager
from app.services.geclisa_client import GeclisaUnauthorizedError, geclisa_client

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/mis-pacientes", tags=["Mis Pacientes"])

_CATALOG_CACHE_TTL = 300.0
_catalog_cache_lock = threading.Lock()
_servicios_cache: Dict[int, Tuple[float, Any]] = {}
_static_catalogs_cache: Dict[int, Tuple[float, Dict[str, Any]]] = {}


def _get_servicios_cached(pre_id: int, token: str) -> Any:
    now = time.time()
    with _catalog_cache_lock:
        entry = _servicios_cache.get(pre_id)
        if entry and entry[0] > now:
            return entry[1]
    data = geclisa_client.get_mis_pacientes_servicios(pre_id, token_override=token)
    with _catalog_cache_lock:
        _servicios_cache[pre_id] = (time.time() + _CATALOG_CACHE_TTL, data)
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
    payload: Optional[Dict[str, Any]] = None


class ValidarAperturaHcRequest(BaseModel):
    me_id: int
    turno_id: Optional[int] = None


# ------------------------------------------------------------------
# Dependencias y helpers
# ------------------------------------------------------------------


_perm_ver = require_module_permission("mis-pacientes", "ver")
_perm_gestionar = require_module_permission("mis-pacientes", "gestionar_estado")
_perm_filtros = require_module_permission("mis-pacientes", "configurar_filtros")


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
        now = time.time()
        with _catalog_cache_lock:
            static_entry = _static_catalogs_cache.get(pre_id)
        static_valid = static_entry is not None and static_entry[0] > now

        with ThreadPoolExecutor(max_workers=5) as pool:
            fut_cron = pool.submit(geclisa_client.get_prestadores_cronogramas_vigentes, token)
            if static_valid:
                static_data = static_entry[1]
                cronogramas = fut_cron.result()
                return {
                    "pre_id": pre_id,
                    **static_data,
                    "cronogramas": cronogramas,
                }

            fut_serv = pool.submit(geclisa_client.get_mis_pacientes_servicios, pre_id, token)
            fut_cons = pool.submit(geclisa_client.get_mis_pacientes_consultorios, pre_id, token)
            fut_ubic = pool.submit(geclisa_client.get_mis_pacientes_ubicaciones, pre_id, token)
            fut_priv = pool.submit(geclisa_client.get_niveles_privacidad, token)

            servicios = fut_serv.result()
            consultorios = fut_cons.result()
            ubicaciones = fut_ubic.result()
            niveles_privacidad = fut_priv.result()
            cronogramas = fut_cron.result()

        static_data = {
            "servicios": servicios,
            "consultorios": consultorios,
            "ubicaciones": ubicaciones,
            "niveles_privacidad": niveles_privacidad,
        }
        with _catalog_cache_lock:
            _servicios_cache[pre_id] = (time.time() + _CATALOG_CACHE_TTL, servicios)
            _static_catalogs_cache[pre_id] = (time.time() + _CATALOG_CACHE_TTL, static_data)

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


@router.get("/turnos")
def obtener_turnos_por_dia(
    fecha: Optional[str] = Query(default=None),
    serv_id: Optional[int] = Query(default=None),
    cons_id: Optional[int] = Query(default=None),
    ubic_id: Optional[int] = Query(default=None),
    ocultar_turnos_libres: bool = Query(default=False),
    ocultar_atendidos_no_recep: bool = Query(default=False),
    solo_sin_diagnostico: bool = Query(default=False),
    pre_id: Optional[int] = Query(default=None),
    ctx: Tuple[PhysicianContext, str] = Depends(_require_physician_geclisa_session),
):
    physician, token = ctx
    target_pre_id = _assert_same_pre_id(physician, pre_id)

    def _fetch_turnos():
        if serv_id is not None:
            return geclisa_client.get_mis_pacientes_turnos_por_dia(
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

        # Geclisa Centrovisión devuelve [] si no se especifica servId; consultar servicios del prestador en paralelo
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

        def _fetch_for_serv(sid: int):
            return sid, geclisa_client.get_mis_pacientes_turnos_por_dia(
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

        combined = []
        seen_keys = set()
        with ThreadPoolExecutor(max_workers=min(4, len(serv_ids))) as pool:
            chunks = list(pool.map(_fetch_for_serv, serv_ids))
        for sid, chunk in chunks:
            if isinstance(chunk, list):
                for item in chunk:
                    tid = item.get("turnoId") if isinstance(item, dict) else None
                    key = (tid, sid) if tid else id(item)
                    if key not in seen_keys:
                        seen_keys.add(key)
                        combined.append(item)
        combined.sort(key=lambda x: str((x or {}).get("hsIni") or (x or {}).get("hora") or "99:99"))

        # Enriquecer con turFechaAtendido / turHoraAtendido cuando haya turnos finalizados
        if any(isinstance(t, dict) and t.get("atendido") is True for t in combined):
            try:
                from datetime import datetime
                fecha_ref = (fecha or datetime.now().strftime("%Y-%m-%d")).split("T")[0]
                agenda_det = geclisa_client.obtener_agenda_prestador(target_pre_id, fecha_ref)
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

        return combined

    return _execute_geclisa(
        physician,
        "turnos_por_dia",
        "/api/mis-pacientes/turnos-por-dia",
        _fetch_turnos,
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
    return _execute_geclisa(
        physician,
        "marcar_en_curso",
        "/api/mis-pacientes/marcar-paciente-en-curso",
        lambda: geclisa_client.marcar_paciente_en_curso(geclisa_body, token_override=token),
        turno_id=geclisa_body.get("turnoId"),
        me_id=geclisa_body.get("meId"),
    )


@router.post("/en-curso/cerrar")
def cerrar_paciente_en_curso(
    pre_id: Optional[int] = Query(default=None),
    _: str = Depends(_perm_gestionar),
    ctx: Tuple[PhysicianContext, str] = Depends(_require_physician_geclisa_session),
):
    physician, token = ctx
    target_pre_id = _assert_same_pre_id(physician, pre_id)
    return _execute_geclisa(
        physician,
        "cerrar_en_curso",
        f"/api/mis-pacientes/cerrar-paciente-en-curso/{target_pre_id}",
        lambda: geclisa_client.cerrar_paciente_en_curso(target_pre_id, token_override=token),
    )


@router.post("/atendido")
def marcar_paciente_atendido(
    body: TurnoEstadoActionRequest,
    _: str = Depends(_perm_gestionar),
    ctx: Tuple[PhysicianContext, str] = Depends(_require_physician_geclisa_session),
):
    physician, token = ctx
    _assert_same_pre_id(physician, body.pre_id)
    geclisa_body = _build_marcar_atendido_body(body)
    _require_me_id(geclisa_body.get("meId"), "marcar como atendido")
    return _execute_geclisa(
        physician,
        "marcar_atendido",
        "/api/mis-pacientes/marcar-atendido",
        lambda: geclisa_client.marcar_atendido(geclisa_body, token_override=token),
        turno_id=geclisa_body["turnoId"],
        me_id=geclisa_body["meId"],
    )


@router.post("/no-atendido")
def marcar_paciente_no_atendido(
    body: TurnoEstadoActionRequest,
    _: str = Depends(_perm_gestionar),
    ctx: Tuple[PhysicianContext, str] = Depends(_require_physician_geclisa_session),
):
    physician, token = ctx
    _assert_same_pre_id(physician, body.pre_id)
    geclisa_body = _build_marcar_atendido_body(body)
    _require_me_id(geclisa_body.get("meId"), "marcar como no atendido")
    return _execute_geclisa(
        physician,
        "marcar_no_atendido",
        "/api/mis-pacientes/marcar-no-atendido",
        lambda: geclisa_client.marcar_no_atendido(geclisa_body, token_override=token),
        turno_id=geclisa_body["turnoId"],
        me_id=geclisa_body["meId"],
    )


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
