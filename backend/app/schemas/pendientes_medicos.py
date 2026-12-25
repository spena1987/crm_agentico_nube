"""
Esquemas Pydantic v2 para el módulo de Pendientes Administrativos Médicos.
"""

from typing import List, Literal, Optional
from pydantic import BaseModel, Field

EstadoPedido = Literal["pendiente", "observado", "pendiente_devolucion", "hecho", "cancelado"]
WaEstadoPedido = Literal["no_aplica", "pendiente", "enviado", "fallido", "simulado_test"]
EventoAuditoria = Literal[
    "creado",
    "cambio_estado",
    "reasignado",
    "reenviado",
    "intento_contacto",
    "whatsapp_enviado",
    "whatsapp_fallido",
    "whatsapp_simulado",
]
VistaPedidos = Literal["mis_pendientes", "observados", "devoluciones", "seguimiento_todos"]


class TipoPedidoCreate(BaseModel):
    codigo: str = Field(..., min_length=2, max_length=64, pattern=r"^[a-z0-9_]+$")
    nombre: str = Field(..., min_length=2, max_length=120)
    permite_whatsapp: bool = True
    whatsapp_mensaje_default: Optional[str] = Field(default=None, max_length=400)
    orden: int = Field(default=100, ge=0, le=9999)
    activo: bool = True


class TipoPedidoUpdate(BaseModel):
    nombre: Optional[str] = Field(default=None, min_length=2, max_length=120)
    permite_whatsapp: Optional[bool] = None
    whatsapp_mensaje_default: Optional[str] = Field(default=None, max_length=400)
    orden: Optional[int] = Field(default=None, ge=0, le=9999)
    activo: Optional[bool] = None


class TipoPedidoResponse(BaseModel):
    id: str
    codigo: str
    nombre: str
    permite_whatsapp: bool
    whatsapp_mensaje_default: Optional[str] = None
    orden: int
    activo: bool
    created_at: Optional[str] = None
    updated_at: Optional[str] = None


class PedidoMedicoCreate(BaseModel):
    paciente_id: str = Field(..., min_length=1)
    tipo_pedido_id: str = Field(..., min_length=1)
    medico_asignado_id: str = Field(..., min_length=1)
    detalle: str = Field(..., min_length=1, max_length=1000)
    turno_id: Optional[str] = Field(default=None, max_length=128)


class PedidoEstadoUpdate(BaseModel):
    estado: EstadoPedido
    motivo: Optional[str] = Field(default=None, max_length=280)
    nota_resolucion: Optional[str] = Field(default=None, max_length=1000)
    nota_comunicacion: Optional[str] = Field(default=None, max_length=1000)
    detalle_corregido: Optional[str] = Field(default=None, max_length=1000)
    enviar_whatsapp: bool = False
    telefono_confirmado: Optional[str] = Field(default=None, max_length=40)


class IntentoContactoRequest(BaseModel):
    nota: Optional[str] = Field(default=None, max_length=280)


class PedidoReasignarRequest(BaseModel):
    medico_asignado_id: str = Field(..., min_length=1)
    motivo: Optional[str] = Field(default=None, max_length=280)


class ResumenPendientesResponse(BaseModel):
    pendientes_medicos: int = 0
    firmas_pendientes: int = 0
    observados_recepcion: int = 0
    devoluciones_pendientes: int = 0
    demorados_count: int = 0
    demorados_observados: int = 0
    demorados_devoluciones: int = 0
    total_badge: int = 0
    puede_ver_pedidos: bool = False
    puede_ver_firmas: bool = False
    puede_crear: bool = False
    puede_ver_observados: bool = False


class PedidoListadoItem(BaseModel):
    id: str
    paciente_id: str
    paciente_nombre: str = "Paciente"
    paciente_dni: Optional[str] = None
    paciente_telefono: Optional[str] = None
    turno_id: Optional[str] = None
    tipo_pedido_id: str
    tipo_codigo: Optional[str] = None
    tipo_nombre: str = "Pedido"
    tipo_permite_whatsapp: bool = False
    tipo_whatsapp_mensaje_default: Optional[str] = None
    medico_asignado_id: str
    medico_nombre: str = "Médico"
    creado_por_usuario_id: str
    creado_por_nombre: Optional[str] = None
    detalle: str
    estado: EstadoPedido
    motivo_observacion: Optional[str] = None
    motivo_cancelacion: Optional[str] = None
    nota_resolucion: Optional[str] = None
    nota_comunicacion: Optional[str] = None
    comunicado_por_usuario_id: Optional[str] = None
    comunicado_por_nombre: Optional[str] = None
    comunicado_at: Optional[str] = None
    intentos_contacto: int = 0
    ultimo_intento_contacto_at: Optional[str] = None
    ultimo_intento_contacto_nota: Optional[str] = None
    wa_estado: WaEstadoPedido = "no_aplica"
    wa_telefono_destino: Optional[str] = None
    wa_aviso_texto: Optional[str] = None
    wa_intento_at: Optional[str] = None
    wa_mensaje_id: Optional[str] = None
    wa_error: Optional[str] = None
    wa_enviado_at: Optional[str] = None
    resuelto_por_usuario_id: Optional[str] = None
    resuelto_at: Optional[str] = None
    dias_demora: int = 0
    es_demorado: bool = False
    created_at: str
    updated_at: Optional[str] = None


class PedidosPaginadosResponse(BaseModel):
    items: List[PedidoListadoItem]
    total: int
    limit: int
    offset: int


class AuditoriaEventoResponse(BaseModel):
    id: str
    pedido_id: str
    evento: EventoAuditoria
    estado_anterior: Optional[str] = None
    estado_nuevo: Optional[str] = None
    medico_anterior_id: Optional[str] = None
    medico_anterior_nombre: Optional[str] = None
    medico_nuevo_id: Optional[str] = None
    medico_nuevo_nombre: Optional[str] = None
    actor_usuario_id: str
    actor_nombre: Optional[str] = None
    motivo: Optional[str] = None
    created_at: str
