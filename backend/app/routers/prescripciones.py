"""
Router REST FastAPI para Prescripciones Electrónicas (Geclisa API v3.25 — Ley 27.553).
"""

import logging
from typing import Any, Callable, Dict, List, Optional, TypeVar

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field

from app.auth import (
    PrescriptionActorContext,
    require_any_module_permission,
    require_module_permission,
    resolve_authenticated_physician,
    resolve_authenticated_rbac_actor,
)
from app.services.geclisa_auth_service import GeclisaAuthError, geclisa_physician_session_manager
from app.services.geclisa_client import geclisa_client
from app.services import prescripciones_service as svc

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/prescripciones", tags=["Prescripciones Electrónicas"])
_T = TypeVar("_T")


def _run_endpoint(action: str, fn: Callable[[], _T]) -> _T:
    """Convierte excepciones no controladas en HTTPException para preservar cabeceras CORS."""
    try:
        return fn()
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception(f"[Prescripciones] Error no controlado en {action}: {exc}")
        raise HTTPException(status_code=500, detail=f"Error interno al {action}: {exc}") from exc


class SesionGeclisaLoginRequest(BaseModel):
    username: str = Field(..., min_length=1)
    password: str = Field(..., min_length=1)


class SesionGeclisaDelegadaLoginRequest(BaseModel):
    prestador_id: str = Field(..., min_length=8)
    username: str = Field(..., min_length=1)
    password: str = Field(..., min_length=1)


class SesionGeclisaDelegadaLogoutRequest(BaseModel):
    prestador_id: str = Field(..., min_length=8)


class OjoOpticoInput(BaseModel):
    esf: Optional[str] = None
    cil: Optional[str] = None
    eje: Optional[str] = None
    dnp: Optional[str] = None


class SeccionOpticaInput(BaseModel):
    od: OjoOpticoInput = Field(default_factory=OjoOpticoInput)
    oi: OjoOpticoInput = Field(default_factory=OjoOpticoInput)


class DatosOpticosInput(BaseModel):
    fecha: Optional[str] = None
    lejos: SeccionOpticaInput = Field(default_factory=SeccionOpticaInput)
    cerca: Optional[SeccionOpticaInput] = None
    tipo_cristal: Optional[str] = None
    diagnostico: Optional[str] = None
    diagnostico_auto: Optional[str] = None
    nota_optica: Optional[str] = None
    observaciones: Optional[str] = None


class BorradorCreateRequest(BaseModel):
    tipo: str
    origen: str
    paciente_id: str
    prestador_asignado_id: str
    idempotency_key: str = Field(..., min_length=8)
    consulta_id: Optional[str] = None
    asesoria_id: Optional[str] = None
    turno_quirofano_id: Optional[str] = None
    reemplaza_a_id: Optional[str] = None
    grupo_lote_id: Optional[str] = None
    geclisa_ficha_id: Optional[int] = None
    geclisa_pim_id: Optional[int] = None
    titulo_documento: Optional[str] = None
    diagnostico: Optional[str] = None
    plan_id: Optional[int] = None
    os_plan: Optional[str] = None
    nro_afiliado: Optional[str] = None
    esp_id: Optional[int] = 37
    detalle_medicamentos: List[Dict[str, Any]] = Field(default_factory=list)
    texto_indicacion: Optional[str] = None
    datos_opticos: Optional[DatosOpticosInput] = None
    datos_estudios_json: Optional[Dict[str, Any]] = None


class BorradorUpdateRequest(BaseModel):
    expected_version: int
    prestador_asignado_id: Optional[str] = None
    geclisa_pim_id: Optional[int] = None
    titulo_documento: Optional[str] = None
    diagnostico: Optional[str] = None
    plan_id: Optional[int] = None
    os_plan: Optional[str] = None
    nro_afiliado: Optional[str] = None
    esp_id: Optional[int] = None
    detalle_medicamentos: Optional[List[Dict[str, Any]]] = None
    texto_indicacion: Optional[str] = None
    datos_opticos: Optional[DatosOpticosInput] = None
    datos_estudios_json: Optional[Dict[str, Any]] = None
    idempotency_key: Optional[str] = None


class EmitirDirectoRequest(BaseModel):
    tipo: str
    origen: str = "historia_clinica"
    paciente_id: str
    idempotency_key: str = Field(..., min_length=8)
    consulta_id: Optional[str] = None
    asesoria_id: Optional[str] = None
    turno_quirofano_id: Optional[str] = None
    reemplaza_a_id: Optional[str] = None
    grupo_lote_id: Optional[str] = None
    geclisa_ficha_id: Optional[int] = None
    geclisa_pim_id: Optional[int] = None
    titulo_documento: Optional[str] = None
    diagnostico: Optional[str] = None
    plan_id: Optional[int] = None
    os_plan: Optional[str] = None
    nro_afiliado: Optional[str] = None
    esp_id: Optional[int] = None
    detalle_medicamentos: List[Dict[str, Any]] = Field(default_factory=list)
    texto_indicacion: Optional[str] = None
    datos_opticos: Optional[DatosOpticosInput] = None
    datos_estudios_json: Optional[Dict[str, Any]] = None
    origen_receta_oftalmo_id: Optional[str] = None
    enviar_whatsapp: bool = True
    telefono_confirmado: Optional[str] = None
    prestador_id: Optional[str] = None
    confirmar_duplicado: bool = False


class FirmarBorradorRequest(BaseModel):
    expected_version: int
    enviar_whatsapp: bool = True
    telefono_confirmado: Optional[str] = None
    confirmado_reasignacion: bool = False


class AnularPrescripcionRequest(BaseModel):
    expected_version: int
    motivo: str = Field(..., min_length=3)
    notificar_whatsapp: bool = True


class EnviarWhatsappRequest(BaseModel):
    telefono_confirmado: Optional[str] = None


def _get_actor_uid(request: Request) -> str:
    user_state = getattr(request.state, "user", None) or {}
    uid = (user_state.get("sub") or user_state.get("id") or "").strip()
    if not uid:
        raise HTTPException(status_code=401, detail="Usuario no autenticado.")
    return uid


# ------------------------------------------------------------------
# Sesión Geclisa por médico
# ------------------------------------------------------------------

_SHARED_PHYSICIAN_SESSION_PERMS = [
    ("prescripciones", "firmar_emitir"),
    ("mis-pacientes", "ver"),
]

_DELEGATED_PRESCRIPTION_PERMS = [
    ("prescripciones", "emitir_delegado"),
    ("prescripciones", "anular_delegado"),
]


def _extract_ip(request: Request) -> Optional[str]:
    xff = (request.headers.get("x-forwarded-for") or "").strip()
    if xff:
        return xff.split(",")[0].strip()[:64]
    if request.client and request.client.host:
        return str(request.client.host)[:64]
    return None


@router.post("/sesion-geclisa/login")
def login_sesion_geclisa(payload: SesionGeclisaLoginRequest, request: Request):
    try:
        physician = resolve_authenticated_physician(
            request,
            allowed_permissions=_SHARED_PHYSICIAN_SESSION_PERMS,
        )
        return geclisa_physician_session_manager.login(
            usuario_perfil_id=physician.usuario_perfil_id,
            prestador_id=physician.prestador_id,
            expected_geclisa_username=physician.geclisa_username,
            username=payload.username,
            password=payload.password,
        )
    except HTTPException:
        # Fallback para coordinadores autorizados de Camino C sin fila en prestadores
        actor_rbac = resolve_authenticated_rbac_actor(
            request,
            allowed_permissions=_DELEGATED_PRESCRIPTION_PERMS,
            allow_admin_bypass=False,
        )
        expected_user = ""
        try:
            from app.db import supabase as _sb
            if _sb:
                up_res = _sb.table("usuarios_perfil").select("geclisa_username").eq("id", actor_rbac.usuario_perfil_id).limit(1).execute()
                if up_res.data:
                    expected_user = str(up_res.data[0].get("geclisa_username") or "").strip()
        except Exception:
            expected_user = ""
        try:
            return geclisa_physician_session_manager.login(
                usuario_perfil_id=actor_rbac.usuario_perfil_id,
                prestador_id=actor_rbac.prestador_id or "",
                expected_geclisa_username=expected_user,
                username=payload.username,
                password=payload.password,
                allow_unlinked_coordinator=True,
            )
        except GeclisaAuthError as exc:
            raise HTTPException(status_code=exc.status_code, detail=str(exc))
    except GeclisaAuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc))


@router.get("/sesion-geclisa/estado")
def estado_sesion_geclisa(request: Request):
    actor_rbac = resolve_authenticated_rbac_actor(
        request,
        allowed_permissions=_SHARED_PHYSICIAN_SESSION_PERMS + _DELEGATED_PRESCRIPTION_PERMS,
        allow_admin_bypass=False,
    )
    return geclisa_physician_session_manager.get_session_status(actor_rbac.usuario_perfil_id)


@router.post("/sesion-geclisa/logout")
def logout_sesion_geclisa(request: Request):
    actor_rbac = resolve_authenticated_rbac_actor(
        request,
        allowed_permissions=_SHARED_PHYSICIAN_SESSION_PERMS + _DELEGATED_PRESCRIPTION_PERMS,
        allow_admin_bypass=False,
    )
    geclisa_physician_session_manager.invalidate_session(actor_rbac.usuario_perfil_id)
    return {"activa": False}


# ------------------------------------------------------------------
# Delegación híbrida (Camino C + Camino B)
# ------------------------------------------------------------------

@router.get("/delegacion/estado-prestadores")
def estado_prestadores_delegacion(request: Request):
    actor_rbac = resolve_authenticated_rbac_actor(
        request,
        allowed_permissions=_DELEGATED_PRESCRIPTION_PERMS,
        allow_admin_bypass=False,
    )
    return _run_endpoint(
        "consultar estado de prestadores delegados",
        lambda: {"items": svc.obtener_estado_preflight_delegado(actor_rbac.usuario_perfil_id)},
    )


@router.post("/sesion-geclisa-delegada/login")
def login_sesion_geclisa_delegada(payload: SesionGeclisaDelegadaLoginRequest, request: Request):
    actor_rbac = resolve_authenticated_rbac_actor(
        request,
        allowed_permissions=_DELEGATED_PRESCRIPTION_PERMS,
        allow_admin_bypass=False,
    )
    ip = _extract_ip(request)
    physician = svc.cargar_physician_context_por_id(payload.prestador_id, require_delegation_opt_in=True)
    try:
        status = geclisa_physician_session_manager.login_delegated_physician(
            prestador_id=physician.prestador_id,
            expected_geclisa_username=physician.geclisa_username,
            username=payload.username,
            password=payload.password,
            loaded_by_usuario_id=actor_rbac.usuario_perfil_id,
        )
        svc.registrar_auditoria_delegada(
            accion="login_sesion_delegada",
            operador_usuario_id=actor_rbac.usuario_perfil_id,
            prestador_id=physician.prestador_id,
            modo_emision="delegada_sesion_redis",
            resultado="ok",
            http_status=200,
            ip_origen=ip,
        )
        return status
    except GeclisaAuthError as exc:
        svc.registrar_auditoria_delegada(
            accion="login_sesion_delegada",
            operador_usuario_id=actor_rbac.usuario_perfil_id,
            prestador_id=physician.prestador_id,
            modo_emision="delegada_sesion_redis",
            resultado="error",
            http_status=exc.status_code,
            detalle_error=str(exc),
            ip_origen=ip,
        )
        raise HTTPException(status_code=exc.status_code, detail=str(exc))


@router.post("/sesion-geclisa-delegada/logout")
def logout_sesion_geclisa_delegada(payload: SesionGeclisaDelegadaLogoutRequest, request: Request):
    actor_rbac = resolve_authenticated_rbac_actor(
        request,
        allowed_permissions=_DELEGATED_PRESCRIPTION_PERMS,
        allow_admin_bypass=False,
    )
    geclisa_physician_session_manager.invalidate_delegated_physician(payload.prestador_id)
    svc.registrar_auditoria_delegada(
        accion="logout_sesion_delegada",
        operador_usuario_id=actor_rbac.usuario_perfil_id,
        prestador_id=payload.prestador_id,
        modo_emision="delegada_sesion_redis",
        resultado="ok",
        http_status=200,
        ip_origen=_extract_ip(request),
    )
    return {"activa": False}


# ------------------------------------------------------------------
# Catálogos y pre-chequeo
# ------------------------------------------------------------------

@router.get("/medicamentos/buscar")
def buscar_medicamentos(
    q: str = Query(..., min_length=2),
    por_droga: bool = Query(default=False),
    os_id: Optional[int] = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=50),
    _: str = Depends(require_module_permission("prescripciones", "ver")),
):
    try:
        return geclisa_client.buscar_medicamentos(
            descripcion=q,
            por_droga=por_droga,
            os_id=os_id,
            page_number=page,
            page_size=page_size,
        )
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Error consultando vademécum Geclisa: {exc}")


@router.get("/medicamentos/duraciones")
def listar_duraciones_medicacion(
    _: str = Depends(require_module_permission("prescripciones", "ver")),
):
    return _run_endpoint(
        "listar duraciones de medicación",
        lambda: {"items": geclisa_client.listar_duraciones_medicacion()},
    )


@router.get("/medicamentos/frecuencias")
def listar_frecuencias_medicacion(
    _: str = Depends(require_module_permission("prescripciones", "ver")),
):
    return _run_endpoint(
        "listar frecuencias de medicación",
        lambda: {"items": geclisa_client.listar_frecuencias_medicacion()},
    )


@router.get("/habilitacion")
def verificar_habilitacion(
    paciente_dni: Optional[str] = Query(default=None),
    os_id: Optional[int] = Query(default=None),
    prestador_id: Optional[str] = Query(default=None),
    force_refresh: bool = Query(default=False),
    _: str = Depends(require_module_permission("prescripciones", "ver")),
):
    return svc.consultar_habilitacion(
        paciente_dni=paciente_dni,
        os_id=os_id,
        prestador_id=prestador_id,
        force_refresh=force_refresh,
    )


@router.get("/plantillas")
def listar_plantillas(
    tipo: Optional[str] = Query(default=None),
    user_id: str = Depends(require_module_permission("prescripciones", "ver")),
):
    return {"plantillas": svc.listar_plantillas_prescripcion(tipo=tipo, usuario_id=user_id)}


# ------------------------------------------------------------------
# Prescripciones, borradores, bandeja de firma, PDF y anulación
# ------------------------------------------------------------------

@router.get("")
def listar_prescripciones_api(
    paciente_id: Optional[str] = Query(default=None),
    consulta_id: Optional[str] = Query(default=None),
    asesoria_id: Optional[str] = Query(default=None),
    estado: Optional[str] = Query(default=None),
    prestador_id: Optional[str] = Query(default=None),
    include_legacy: bool = Query(default=True),
    _: str = Depends(require_module_permission("prescripciones", "ver")),
):
    return _run_endpoint(
        "listar prescripciones",
        lambda: svc.listar_prescripciones(
            paciente_id=paciente_id,
            consulta_id=consulta_id,
            asesoria_id=asesoria_id,
            estado=estado,
            prestador_id=prestador_id,
            include_legacy=include_legacy,
        ),
    )


@router.get("/bandeja-firma")
def bandeja_firma_api(
    request: Request,
    prestador_id: Optional[str] = Query(default=None),
    solo_mias: bool = Query(default=False),
    _: str = Depends(require_module_permission("prescripciones", "ver")),
):
    def _exec():
        target_prest = prestador_id
        if solo_mias and not target_prest:
            try:
                phys = resolve_authenticated_physician(request)
                target_prest = phys.prestador_id
            except HTTPException:
                target_prest = None
        data = svc.listar_prescripciones(
            estado="borrador_pendiente",
            prestador_id=target_prest,
            include_legacy=False,
        )
        items = data["prescripciones"]
        return {"items": items, "total": len(items)}

    return _run_endpoint("consultar bandeja de firma", _exec)


@router.post("/borradores", status_code=201)
def crear_borrador_api(
    payload: BorradorCreateRequest,
    request: Request,
    _: str = Depends(require_module_permission("prescripciones", "crear_borrador")),
):
    uid = _get_actor_uid(request)
    created = _run_endpoint(
        "crear borrador",
        lambda: svc.crear_borrador(payload.model_dump(), creador_id=uid),
    )
    return {"prescripcion": created}


@router.put("/borradores/{prescripcion_id}")
def actualizar_borrador_api(
    prescripcion_id: str,
    payload: BorradorUpdateRequest,
    request: Request,
    _: str = Depends(require_module_permission("prescripciones", "crear_borrador")),
):
    uid = _get_actor_uid(request)
    updated = _run_endpoint(
        "actualizar borrador",
        lambda: svc.actualizar_borrador(prescripcion_id, payload.model_dump(exclude_unset=True), actor_id=uid),
    )
    return {"prescripcion": updated}


def _resolve_actor_for_operation(
    request: Request,
    target_prestador_id: Optional[str],
    tipo_documento: str,
    accion: str,  # "emitir" | "anular"
) -> PrescriptionActorContext:
    ip = _extract_ip(request)
    deleg_perm = ("prescripciones", "emitir_delegado" if accion == "emitir" else "anular_delegado")
    actor_rbac = resolve_authenticated_rbac_actor(
        request,
        allowed_permissions=[("prescripciones", "firmar_emitir"), deleg_perm],
        allow_admin_bypass=False,
    )
    is_direct_physician = actor_rbac.has_perm("prescripciones", "firmar_emitir") and bool(actor_rbac.prestador_id)
    is_deleg_user = actor_rbac.has_perm(*deleg_perm)

    # Caso 1: flujo directo del propio médico (sin target_prestador_id o coincide con el suyo)
    if is_direct_physician and (not target_prestador_id or str(target_prestador_id) == str(actor_rbac.prestador_id)):
        physician = resolve_authenticated_physician(request)
        return PrescriptionActorContext(
            operador_usuario_id=physician.usuario_perfil_id,
            operador_nombre=physician.nombre_completo,
            es_delegada=False,
            modo_emision="directa_medico",
            physician=physician,
            ip_origen=ip,
        )

    # Caso 2: usuario sin permiso delegado intentando operar sobre otro prestador -> 403 explícito
    if not is_deleg_user:
        raise HTTPException(
            status_code=403,
            detail=f"No tenés permiso ({deleg_perm[0]}:{deleg_perm[1]}) para operar en nombre de otro prestador.",
        )

    if not target_prestador_id:
        raise HTTPException(
            status_code=422,
            detail="Debés seleccionar un prestador (prestador_id) para operar en modo delegado.",
        )

    physician = svc.cargar_physician_context_por_id(str(target_prestador_id), require_delegation_opt_in=True)
    modo = "delegada_nativa" if tipo_documento == "receta" else "delegada_sesion_redis"
    return PrescriptionActorContext(
        operador_usuario_id=actor_rbac.usuario_perfil_id,
        operador_nombre=actor_rbac.nombre_completo,
        es_delegada=True,
        modo_emision=modo,
        physician=physician,
        ip_origen=ip,
    )


@router.post("/emitir")
def emitir_directo_api(payload: EmitirDirectoRequest, request: Request):
    actor = _resolve_actor_for_operation(
        request=request,
        target_prestador_id=payload.prestador_id,
        tipo_documento=payload.tipo,
        accion="emitir",
    )
    return _run_endpoint(
        "emitir prescripción",
        lambda: svc.emitir_directo(payload.model_dump(), physician=actor.physician, actor=actor),
    )


@router.post("/{prescripcion_id}/firmar")
def firmar_borrador_api(prescripcion_id: str, payload: FirmarBorradorRequest, request: Request):
    from app.db import supabase as _sb
    target_prest = None
    doc_tipo = "indicacion"
    if _sb:
        r = _sb.table("prescripciones_electronicas").select("prestador_asignado_id, tipo").eq("id", prescripcion_id).limit(1).execute()
        if r.data:
            target_prest = r.data[0].get("prestador_asignado_id")
            doc_tipo = r.data[0].get("tipo") or doc_tipo
    actor = _resolve_actor_for_operation(
        request=request,
        target_prestador_id=target_prest,
        tipo_documento=doc_tipo,
        accion="emitir",
    )
    return _run_endpoint(
        "firmar borrador",
        lambda: svc.firmar_borrador(
            prescripcion_id=prescripcion_id,
            expected_version=payload.expected_version,
            enviar_whatsapp=payload.enviar_whatsapp,
            physician=actor.physician,
            telefono_confirmado=payload.telefono_confirmado,
            confirmado_reasignacion=payload.confirmado_reasignacion,
            actor=actor,
        ),
    )


@router.post("/{prescripcion_id}/forzar-fallback")
def forzar_fallback_api(prescripcion_id: str, payload: FirmarBorradorRequest, request: Request):
    physician = resolve_authenticated_physician(request)
    return _run_endpoint(
        "autorizar contingencia local",
        lambda: svc.forzar_fallback_local(
            prescripcion_id=prescripcion_id,
            expected_version=payload.expected_version,
            enviar_whatsapp=payload.enviar_whatsapp,
            physician=physician,
            telefono_confirmado=payload.telefono_confirmado,
        ),
    )


@router.post("/{prescripcion_id}/anular")
def anular_prescripcion_api(prescripcion_id: str, payload: AnularPrescripcionRequest, request: Request):
    from app.db import supabase as _sb
    target_prest = None
    doc_tipo = "indicacion"
    if _sb:
        r = _sb.table("prescripciones_electronicas").select("firmado_por_medico_id, prestador_asignado_id, tipo").eq("id", prescripcion_id).limit(1).execute()
        if r.data:
            target_prest = r.data[0].get("firmado_por_medico_id") or r.data[0].get("prestador_asignado_id")
            doc_tipo = r.data[0].get("tipo") or doc_tipo
    actor = _resolve_actor_for_operation(
        request=request,
        target_prestador_id=target_prest,
        tipo_documento=doc_tipo,
        accion="anular",
    )
    return _run_endpoint(
        "anular prescripción",
        lambda: svc.anular_prescripcion(
            prescripcion_id=prescripcion_id,
            expected_version=payload.expected_version,
            motivo=payload.motivo,
            notificar_whatsapp=payload.notificar_whatsapp,
            physician=actor.physician,
            actor=actor,
        ),
    )


@router.post("/{prescripcion_id}/enviar-whatsapp")
def enviar_whatsapp_api(
    prescripcion_id: str,
    payload: EnviarWhatsappRequest,
    request: Request,
    operador_nombre: str = Depends(
        require_any_module_permission(
            [("prescripciones", "crear_borrador"), ("prescripciones", "firmar_emitir")]
        )
    ),
):
    uid = _get_actor_uid(request)
    return _run_endpoint(
        "enviar WhatsApp",
        lambda: svc.despachar_prescripcion_whatsapp(
            prescripcion_id=prescripcion_id,
            telefono_override=payload.telefono_confirmado,
            operador_id=uid,
            operador_nombre=operador_nombre,
        ),
    )


@router.get("/{prescripcion_id}/preview-borrador")
def preview_borrador_pdf_api(
    prescripcion_id: str,
    _: str = Depends(require_module_permission("prescripciones", "ver")),
):
    pdf_bytes, filename = _run_endpoint(
        "generar vista previa de borrador",
        lambda: svc.generar_preview_borrador_pdf(prescripcion_id),
    )
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'inline; filename="{filename}"',
            "Cache-Control": "no-store",
        },
    )


@router.get("/{prescripcion_id}/pdf")
def descargar_pdf_api(
    prescripcion_id: str,
    request: Request,
    _: str = Depends(require_module_permission("prescripciones", "ver")),
):
    uid = _get_actor_uid(request)
    pdf_bytes, filename = svc.obtener_pdf_bytes(prescripcion_id, usuario_perfil_id=uid)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{filename}"'},
    )
