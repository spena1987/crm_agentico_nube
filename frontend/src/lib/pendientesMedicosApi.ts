import { apiFetch } from '@/lib/api'

export type EstadoPedidoMedico =
  | 'pendiente'
  | 'observado'
  | 'pendiente_devolucion'
  | 'hecho'
  | 'cancelado'
export type WaEstadoPedido = 'no_aplica' | 'pendiente' | 'enviado' | 'fallido' | 'simulado_test'
export type VistaPedidos = 'mis_pendientes' | 'observados' | 'devoluciones' | 'seguimiento_todos'

export interface MedicoDestinatarioOption {
  id: string
  nombre_apellido: string
  rol?: string | null
  especialidad?: string | null
}

export interface TipoPedidoMedico {
  id: string
  codigo: string
  nombre: string
  permite_whatsapp: boolean
  whatsapp_mensaje_default: string | null
  orden: number
  activo: boolean
  created_at?: string | null
  updated_at?: string | null
}

export interface ResumenPendientes {
  pendientes_medicos: number
  firmas_pendientes: number
  lio_pendientes?: number
  observados_recepcion: number
  devoluciones_pendientes: number
  demorados_count: number
  demorados_observados: number
  demorados_devoluciones: number
  total_badge: number
  puede_ver_pedidos: boolean
  puede_ver_firmas: boolean
  puede_crear: boolean
  puede_ver_observados: boolean
}

export interface PendienteLioItem {
  id_compuesto: string
  turno_id?: string | null
  asesoria_id?: string | null
  paciente_id: string
  paciente_nombre: string
  paciente_dni?: string | null
  ojo: 'OD' | 'OI' | string
  origen: 'turno' | 'asesoria_sin_turno' | string
  estado_lio: 'pendiente' | 'borrador' | string
  practica_nombre: string
  cirujano_id?: string | number | null
  cirujano_nombre: string
  fecha_cirugia?: string | null
  lente_comercial_propuesto?: string | null
}

export interface PendientesLioResponse {
  items: PendienteLioItem[]
  total: number
  vista: 'mis_pendientes' | 'todos' | string
  puede_ver_todos: boolean
}

export interface PedidoMedicoItem {
  id: string
  paciente_id: string
  paciente_nombre: string
  paciente_dni?: string | null
  paciente_telefono?: string | null
  turno_id?: string | null
  tipo_pedido_id: string
  tipo_codigo?: string | null
  tipo_nombre: string
  tipo_permite_whatsapp: boolean
  tipo_whatsapp_mensaje_default?: string | null
  medico_asignado_id: string
  medico_nombre: string
  creado_por_usuario_id: string
  creado_por_nombre?: string | null
  detalle: string
  estado: EstadoPedidoMedico
  motivo_observacion?: string | null
  motivo_cancelacion?: string | null
  nota_resolucion?: string | null
  nota_comunicacion?: string | null
  comunicado_por_usuario_id?: string | null
  comunicado_por_nombre?: string | null
  comunicado_at?: string | null
  intentos_contacto?: number
  ultimo_intento_contacto_at?: string | null
  ultimo_intento_contacto_nota?: string | null
  wa_estado: WaEstadoPedido
  wa_telefono_destino?: string | null
  wa_aviso_texto?: string | null
  wa_intento_at?: string | null
  wa_mensaje_id?: string | null
  wa_error?: string | null
  wa_enviado_at?: string | null
  resuelto_por_usuario_id?: string | null
  resuelto_at?: string | null
  dias_demora: number
  es_demorado: boolean
  created_at: string
  updated_at?: string | null
}

export interface PedidosPaginadosResponse {
  items: PedidoMedicoItem[]
  total: number
  limit: number
  offset: number
}

export interface AuditoriaEventoItem {
  id: string
  pedido_id: string
  evento: string
  estado_anterior?: string | null
  estado_nuevo?: string | null
  medico_anterior_id?: string | null
  medico_anterior_nombre?: string | null
  medico_nuevo_id?: string | null
  medico_nuevo_nombre?: string | null
  actor_usuario_id: string
  actor_nombre?: string | null
  motivo?: string | null
  created_at: string
}

async function pmFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const resp = await apiFetch(`/api/pendientes-medicos${path}`, init)
  if (!resp.ok) {
    let detail = `Error ${resp.status}`
    try {
      const body = await resp.json()
      if (body?.detail) detail = typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail)
    } catch {
      // ignore json parse error
    }
    const err = new Error(detail) as Error & { status?: number }
    err.status = resp.status
    throw err
  }
  return resp.json() as Promise<T>
}

export const pendientesMedicosApi = {
  getResumen: () => pmFetch<ResumenPendientes>('/resumen'),

  listarPedidos: (params: {
    vista: VistaPedidos
    estado?: string
    medico_id?: string
    paciente_q?: string
    solo_demorados?: boolean
    fecha_desde?: string
    fecha_hasta?: string
    limit?: number
    offset?: number
  }) => {
    const qs = new URLSearchParams()
    qs.set('vista', params.vista)
    if (params.estado) qs.set('estado', params.estado)
    if (params.medico_id) qs.set('medico_id', params.medico_id)
    if (params.paciente_q) qs.set('paciente_q', params.paciente_q)
    if (params.solo_demorados) qs.set('solo_demorados', 'true')
    if (params.fecha_desde) qs.set('fecha_desde', params.fecha_desde)
    if (params.fecha_hasta) qs.set('fecha_hasta', params.fecha_hasta)
    if (params.limit) qs.set('limit', String(params.limit))
    if (params.offset) qs.set('offset', String(params.offset))
    return pmFetch<PedidosPaginadosResponse>(`/pedidos?${qs.toString()}`)
  },

  crearPedido: (payload: {
    paciente_id: string
    tipo_pedido_id: string
    medico_asignado_id: string
    detalle: string
    turno_id?: string | null
  }) =>
    pmFetch<PedidoMedicoItem>('/pedidos', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  actualizarEstado: (
    pedidoId: string,
    payload: {
      estado: EstadoPedidoMedico
      motivo?: string
      nota_resolucion?: string
      nota_comunicacion?: string
      detalle_corregido?: string
      enviar_whatsapp?: boolean
      telefono_confirmado?: string
    }
  ) =>
    pmFetch<PedidoMedicoItem>(`/pedidos/${pedidoId}/estado`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),

  registrarIntentoContacto: (pedidoId: string, nota?: string) =>
    pmFetch<PedidoMedicoItem>(`/pedidos/${pedidoId}/intento-contacto`, {
      method: 'POST',
      body: JSON.stringify({ nota: nota?.trim() || undefined }),
    }),

  reasignarPedido: (
    pedidoId: string,
    payload: { medico_asignado_id: string; motivo?: string }
  ) =>
    pmFetch<PedidoMedicoItem>(`/pedidos/${pedidoId}/reasignar`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),

  reintentarWhatsapp: (pedidoId: string) =>
    pmFetch<PedidoMedicoItem>(`/pedidos/${pedidoId}/reintentar-whatsapp`, {
      method: 'POST',
    }),

  getAuditoria: (pedidoId: string) =>
    pmFetch<{ items: AuditoriaEventoItem[] }>(`/pedidos/${pedidoId}/auditoria`),

  listarTipos: (incluirInactivos = false) =>
    pmFetch<{ items: TipoPedidoMedico[] }>(
      `/tipos${incluirInactivos ? '?incluir_inactivos=true' : ''}`
    ),

  listarMedicosActivos: async (): Promise<MedicoDestinatarioOption[]> => {
    const resp = await apiFetch('/api/prestadores?solo_activos=true')
    if (!resp.ok) {
      throw new Error(`No se pudo cargar el listado de médicos (${resp.status})`)
    }
    const data = await resp.json()
    const list: MedicoDestinatarioOption[] = Array.isArray(data?.prestadores)
      ? data.prestadores
      : []
    return list
      .filter((p) => p && p.id && p.nombre_apellido)
      .sort((a, b) =>
        String(a.nombre_apellido).localeCompare(String(b.nombre_apellido), 'es')
      )
  },

  crearTipo: (payload: {
    codigo: string
    nombre: string
    permite_whatsapp: boolean
    whatsapp_mensaje_default?: string | null
    orden?: number
    activo?: boolean
  }) =>
    pmFetch<TipoPedidoMedico>('/tipos', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  actualizarTipo: (
    tipoId: string,
    payload: Partial<Omit<TipoPedidoMedico, 'id' | 'codigo' | 'created_at' | 'updated_at'>>
  ) =>
    pmFetch<TipoPedidoMedico>(`/tipos/${tipoId}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),

  listarPendientesLio: (params?: {
    vista?: 'mis_pendientes' | 'todos'
    paciente_q?: string
    limit?: number
    offset?: number
  }) => {
    const sp = new URLSearchParams()
    if (params?.vista) sp.set('vista', params.vista)
    if (params?.paciente_q) sp.set('paciente_q', params.paciente_q)
    if (params?.limit) sp.set('limit', String(params.limit))
    if (params?.offset !== undefined) sp.set('offset', String(params.offset))
    const qs = sp.toString()
    return pmFetch<PendientesLioResponse>(`/lio${qs ? `?${qs}` : ''}`)
  },
}
