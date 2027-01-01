"""
Router FastAPI para el Sistema Unificado de Pendientes Administrativos Médicos.
Prefijo: `/api/pendientes-medicos`
"""

from typing import Optional
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request

from app.auth import (
    require_any_module_permission,
    require_module_permission,
    resolve_authenticated_rbac_actor,
)
from app.schemas.pendientes_medicos import (
    IntentoContactoRequest,
    PedidoEstadoUpdate,
    PedidoMedicoCreate,
    PedidoReasignarRequest,
    TipoPedidoCreate,
    TipoPedidoUpdate,
    VistaPedidos,
)
from app.services.pendientes_medicos_service import (
    ADMIN_EXTRA_PERMS,
    MODULO_PENDIENTES,
    MODULO_PRESCRIPCIONES,
    actualizar_tipo_pedido,
    crear_pedido,
    crear_tipo_pedido,
    despachar_whatsapp_pedido,
    listar_pedidos,
    listar_pendientes_lio,
    listar_tipos_pedido,
    obtener_auditoria_pedido,
    obtener_resumen_pendientes,
    preparar_reintento_whatsapp,
    reasignar_pedido,
    registrar_intento_contacto,
    transicionar_pedido,
)

router = APIRouter(prefix="/api/pendientes-medicos", tags=["Pendientes Médicos"])

_perm_ver_o_firmas = require_any_module_permission(
    [(MODULO_PENDIENTES, "ver"), (MODULO_PRESCRIPCIONES, "ver")]
)
_perm_ver = require_module_permission(MODULO_PENDIENTES, "ver")
_perm_crear = require_module_permission(MODULO_PENDIENTES, "crear")
_perm_reasignar = require_module_permission(MODULO_PENDIENTES, "reasignar")
_perm_configurar = require_module_permission(MODULO_PENDIENTES, "configurar_catalogo")
_perm_resolver_o_crear = require_any_module_permission(
    [(MODULO_PENDIENTES, "resolver"), (MODULO_PENDIENTES, "crear")]
)
_perm_reintentar_wa = require_any_module_permission(
    [
        (MODULO_PENDIENTES, "crear"),
        (MODULO_PENDIENTES, "resolver"),
    ]
)
_perm_leer_tipos = require_any_module_permission(
    [
        (MODULO_PENDIENTES, "ver"),
        (MODULO_PENDIENTES, "crear"),
        (MODULO_PENDIENTES, "configurar_catalogo"),
    ]
)


def _actor(request: Request, allowed):
    return resolve_authenticated_rbac_actor(
        request,
        allowed_permissions=allowed,
        allow_admin_bypass=True,
        admin_extra_permissions=ADMIN_EXTRA_PERMS,
    )


@router.get("/resumen")
def get_resumen_api(request: Request, _: str = Depends(_perm_ver_o_firmas)):
    actor = _actor(request, [(MODULO_PENDIENTES, "ver"), (MODULO_PRESCRIPCIONES, "ver")])
    return obtener_resumen_pendientes(actor)


@router.get("/lio")
def listar_pendientes_lio_api(
    request: Request,
    vista: str = Query(default="mis_pendientes"),
    paciente_q: Optional[str] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    _: str = Depends(_perm_ver_o_firmas),
):
    actor = _actor(request, [(MODULO_PENDIENTES, "ver"), (MODULO_PRESCRIPCIONES, "ver")])
    return listar_pendientes_lio(
        actor=actor,
        vista=vista,
        paciente_q=paciente_q,
        limit=limit,
        offset=offset,
    )


@router.get("/pedidos")
def listar_pedidos_api(
    request: Request,
    vista: VistaPedidos = Query(default="mis_pendientes"),
    estado: Optional[str] = Query(default=None),
    medico_id: Optional[str] = Query(default=None),
    paciente_q: Optional[str] = Query(default=None),
    solo_demorados: bool = Query(default=False),
    fecha_desde: Optional[str] = Query(default=None),
    fecha_hasta: Optional[str] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    _: str = Depends(_perm_ver),
):
    actor = _actor(request, [(MODULO_PENDIENTES, "ver")])
    return listar_pedidos(
        actor=actor,
        vista=vista,
        estado=estado,
        medico_id=medico_id,
        paciente_q=paciente_q,
        solo_demorados=solo_demorados,
        fecha_desde=fecha_desde,
        fecha_hasta=fecha_hasta,
        limit=limit,
        offset=offset,
    )


@router.post("/pedidos", status_code=201)
def crear_pedido_api(
    request: Request,
    payload: PedidoMedicoCreate,
    _: str = Depends(_perm_crear),
):
    actor = _actor(request, [(MODULO_PENDIENTES, "crear")])
    return crear_pedido(actor, payload)


@router.patch("/pedidos/{pedido_id}/estado")
def actualizar_estado_pedido_api(
    request: Request,
    pedido_id: str,
    payload: PedidoEstadoUpdate,
    background_tasks: BackgroundTasks,
    _: str = Depends(_perm_resolver_o_crear),
):
    actor = _actor(request, [(MODULO_PENDIENTES, "resolver"), (MODULO_PENDIENTES, "crear")])
    updated, should_dispatch_wa = transicionar_pedido(actor, pedido_id, payload)
    if should_dispatch_wa:
        background_tasks.add_task(despachar_whatsapp_pedido, pedido_id, actor.usuario_perfil_id)
    return updated


@router.patch("/pedidos/{pedido_id}/reasignar")
def reasignar_pedido_api(
    request: Request,
    pedido_id: str,
    payload: PedidoReasignarRequest,
    _: str = Depends(_perm_reasignar),
):
    actor = _actor(request, [(MODULO_PENDIENTES, "reasignar")])
    return reasignar_pedido(actor, pedido_id, payload)


@router.post("/pedidos/{pedido_id}/reintentar-whatsapp")
def reintentar_whatsapp_api(
    request: Request,
    pedido_id: str,
    background_tasks: BackgroundTasks,
    _: str = Depends(_perm_reintentar_wa),
):
    actor = _actor(
        request,
        [
            (MODULO_PENDIENTES, "crear"),
            (MODULO_PENDIENTES, "resolver"),
        ],
    )
    updated = preparar_reintento_whatsapp(actor, pedido_id)
    background_tasks.add_task(despachar_whatsapp_pedido, pedido_id, actor.usuario_perfil_id)
    return updated


@router.post("/pedidos/{pedido_id}/intento-contacto")
def registrar_intento_contacto_api(
    request: Request,
    pedido_id: str,
    payload: IntentoContactoRequest,
    _: str = Depends(_perm_reintentar_wa),
):
    actor = _actor(
        request,
        [
            (MODULO_PENDIENTES, "crear"),
            (MODULO_PENDIENTES, "resolver"),
        ],
    )
    return registrar_intento_contacto(actor, pedido_id, payload)


@router.get("/pedidos/{pedido_id}/auditoria")
def get_auditoria_pedido_api(
    request: Request,
    pedido_id: str,
    _: str = Depends(_perm_ver),
):
    actor = _actor(request, [(MODULO_PENDIENTES, "ver")])
    return {"items": obtener_auditoria_pedido(actor, pedido_id)}


@router.get("/tipos")
def listar_tipos_api(
    request: Request,
    incluir_inactivos: bool = Query(default=False),
    _: str = Depends(_perm_leer_tipos),
):
    if incluir_inactivos:
        actor = _actor(
            request,
            [
                (MODULO_PENDIENTES, "ver"),
                (MODULO_PENDIENTES, "crear"),
                (MODULO_PENDIENTES, "configurar_catalogo"),
            ],
        )
        if not actor.has_perm(MODULO_PENDIENTES, "configurar_catalogo"):
            raise HTTPException(
                status_code=403,
                detail="Se requiere permiso 'pendientes-medicos:configurar_catalogo' para listar tipos inactivos.",
            )
    return {"items": listar_tipos_pedido(incluir_inactivos=incluir_inactivos)}


@router.post("/tipos", status_code=201)
def crear_tipo_api(
    payload: TipoPedidoCreate,
    _: str = Depends(_perm_configurar),
):
    return crear_tipo_pedido(payload)


@router.patch("/tipos/{tipo_id}")
def actualizar_tipo_api(
    tipo_id: str,
    payload: TipoPedidoUpdate,
    _: str = Depends(_perm_configurar),
):
    return actualizar_tipo_pedido(tipo_id, payload)
