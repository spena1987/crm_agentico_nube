import { apiFetch } from './api'

export class GeclisaSessionError extends Error {
  code: 'GECLISA_SESSION_REQUIRED' | 'GECLISA_SESSION_EXPIRED'

  constructor(code: 'GECLISA_SESSION_REQUIRED' | 'GECLISA_SESSION_EXPIRED', message: string) {
    super(message)
    this.name = 'GeclisaSessionError'
    this.code = code
  }
}

export class ProfileUnlinkedError extends Error {
  constructor(message: string) {
    super(message)
    this.name = 'ProfileUnlinkedError'
  }
}

export class GeclisaDegradedError extends Error {
  constructor(message: string) {
    super(message)
    this.name = 'GeclisaDegradedError'
  }
}

export interface TurnoMisPacientes {
  turnoId?: number
  turId?: number
  id?: number
  meId?: number | null
  fichaId?: number | null
  ficId?: number | null
  preId?: number | null
  hora?: string
  horaTurno?: string
  fecha?: string
  pacienteNombre?: string
  nombreCompleto?: string
  paciente?: string
  apellidoNombre?: string
  dni?: string
  documento?: string
  nroDoc?: string
  obraSocial?: string
  cobertura?: string
  plan?: string
  prestacion?: string
  practica?: string
  servicio?: string
  consultorio?: string
  ubicacion?: string
  estado?: string
  estadoTurno?: string
  enCurso?: boolean
  atendido?: boolean
  noAtendido?: boolean
  observaciones?: string
  raw?: Record<string, any>
  [key: string]: any
}

export interface CatalogItem {
  id: number
  nombre: string
  raw?: Record<string, any>
}

export interface MisPacientesCatalogos {
  pre_id: number
  servicios: any[]
  consultorios: any[]
  ubicaciones: any[]
  cronogramas: any[]
  niveles_privacidad: any[]
}

export interface TurnosQueryParams {
  fecha?: string
  serv_id?: number
  cons_id?: number
  ubic_id?: number
  pre_id?: number
  ocultar_turnos_libres?: boolean
  ocultar_atendidos_no_recep?: boolean
  solo_sin_diagnostico?: boolean
}

export interface TurnosPorDiaResult {
  items: TurnoMisPacientes[]
  readOnly: boolean
}

export type EstadoDilatacion = 'DILATANDO' | 'DILATAR_CON_CICLO' | 'DILATADO'

export interface TurnoDilatacionRecord {
  id: string
  fecha: string
  slot_key: string
  turno_id: number | null
  me_id: number | null
  ficha_id: number | null
  geclisa_pre_id: number
  estado: EstadoDilatacion | null
  iniciado_at: string | null
  dilatado_at: string | null
  cleared_at: string | null
  cleared_reason: string | null
  paciente_nombre: string
  hora_turno: string | null
  prestador_nombre: string | null
  ubic_id: number | null
  ubicacion_nombre: string | null
  cons_id: number | null
  consultorio_nombre: string | null
  updated_by: string | null
  updated_at: string
}

export interface DilatacionMutationPayload {
  fecha: string
  geclisa_pre_id: number
  turno_id?: number | null
  me_id?: number | null
  ficha_id?: number | null
  estado: EstadoDilatacion | null
  paciente_nombre?: string | null
  hora_turno?: string | null
  prestador_nombre?: string | null
  ubic_id?: number | null
  ubicacion_nombre?: string | null
  cons_id?: number | null
  consultorio_nombre?: string | null
}

export interface PrestadorSelectorItem {
  geclisa_pre_id: number
  nombre: string
}

export interface AgendaOtrosPrestadorItem {
  geclisa_pre_id: number
  nombre: string
  servicios: string[]
  consultorios: string[]
  horarios: string[]
}

export interface AgendaOtrosCatalogoResponse {
  fecha: string
  dia: string
  items: AgendaOtrosPrestadorItem[]
  servicios: string[]
  consultorios: string[]
}

export interface TurnoEstadoActionPayload {
  turno_id?: number
  me_id?: number | null
  ficha_id?: number | null
  fecha?: string
  payload?: Record<string, any>
}

async function handleMisPacientesResponse<T>(res: Response): Promise<T> {
  let body: any = null
  try {
    body = await res.json()
  } catch {
    body = null
  }

  if (res.status === 401) {
    const code = body?.detail?.code
    if (code === 'GECLISA_SESSION_REQUIRED' || code === 'GECLISA_SESSION_EXPIRED') {
      throw new GeclisaSessionError(code, body?.detail?.message || 'Se requiere autenticación de Geclisa.')
    }
    throw new Error(body?.detail || 'No autenticado.')
  }

  if (res.status === 403) {
    const msg = typeof body?.detail === 'string' ? body.detail : 'Sin permiso para operar Mis Pacientes.'
    if (msg.includes('geclisa_pre_id') || msg.includes('prestadores')) {
      throw new ProfileUnlinkedError(msg)
    }
    throw new Error(msg)
  }

  if (res.status === 503) {
    const msg =
      typeof body?.detail === 'string'
        ? body.detail
        : body?.detail?.message || 'Geclisa está respondiendo lento o con alta demanda. Reintentá en unos segundos.'
    throw new GeclisaDegradedError(msg)
  }

  if (!res.ok) {
    const msg =
      typeof body?.detail === 'string'
        ? body.detail
        : body?.detail?.message || `Error HTTP ${res.status}`
    throw new Error(msg)
  }

  return body as T
}

export const misPacientesApi = {
  async getDatosIniciales(): Promise<any> {
    const res = await apiFetch('/api/mis-pacientes/datos-iniciales', { timeoutMs: 30000 })
    return handleMisPacientesResponse(res)
  },

  async getCatalogos(): Promise<MisPacientesCatalogos> {
    const res = await apiFetch('/api/mis-pacientes/catalogos', { timeoutMs: 30000 })
    return handleMisPacientesResponse<MisPacientesCatalogos>(res)
  },

  async getTurnosPorDiaResult(
    params: TurnosQueryParams,
    signal?: AbortSignal
  ): Promise<TurnosPorDiaResult> {
    const qs = new URLSearchParams()
    if (params.fecha) qs.set('fecha', params.fecha)
    if (params.serv_id != null) qs.set('serv_id', String(params.serv_id))
    if (params.cons_id != null) qs.set('cons_id', String(params.cons_id))
    if (params.ubic_id != null) qs.set('ubic_id', String(params.ubic_id))
    if (params.pre_id != null) qs.set('pre_id', String(params.pre_id))
    qs.set('ocultar_turnos_libres', String(Boolean(params.ocultar_turnos_libres)))
    qs.set('ocultar_atendidos_no_recep', String(Boolean(params.ocultar_atendidos_no_recep)))
    qs.set('solo_sin_diagnostico', String(Boolean(params.solo_sin_diagnostico)))

    const res = await apiFetch(`/api/mis-pacientes/turnos?${qs.toString()}`, {
      timeoutMs: 30000,
      signal,
    })
    const data = await handleMisPacientesResponse<any>(res)
    if (Array.isArray(data)) return { items: data, readOnly: false }
    if (Array.isArray(data?.items)) return { items: data.items, readOnly: Boolean(data?.readOnly) }
    if (Array.isArray(data?.turnos)) return { items: data.turnos, readOnly: Boolean(data?.readOnly) }
    if (Array.isArray(data?.data)) return { items: data.data, readOnly: Boolean(data?.readOnly) }
    return { items: [], readOnly: Boolean(data?.readOnly) }
  },

  async getTurnosPorDia(params: TurnosQueryParams, signal?: AbortSignal): Promise<TurnoMisPacientes[]> {
    const result = await this.getTurnosPorDiaResult(params, signal)
    return result.items
  },

  async getDilataciones(fecha: string, signal?: AbortSignal): Promise<TurnoDilatacionRecord[]> {
    const qs = new URLSearchParams({ fecha })
    const res = await apiFetch(`/api/mis-pacientes/dilatacion?${qs.toString()}`, {
      timeoutMs: 15000,
      signal,
    })
    const data = await handleMisPacientesResponse<{ items?: TurnoDilatacionRecord[] }>(res)
    return Array.isArray(data?.items) ? data.items : []
  },

  async setDilatacion(payload: DilatacionMutationPayload): Promise<TurnoDilatacionRecord> {
    const res = await apiFetch('/api/mis-pacientes/dilatacion', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    })
    return handleMisPacientesResponse<TurnoDilatacionRecord>(res)
  },

  async getPrestadores(): Promise<PrestadorSelectorItem[]> {
    const res = await apiFetch('/api/mis-pacientes/prestadores', { timeoutMs: 15000 })
    const data = await handleMisPacientesResponse<{ items?: PrestadorSelectorItem[] }>(res)
    return Array.isArray(data?.items) ? data.items : []
  },

  async getAgendaOtrosPrestadores(fecha: string): Promise<AgendaOtrosCatalogoResponse> {
    const qs = new URLSearchParams({ fecha })
    const res = await apiFetch(`/api/mis-pacientes/agenda-otros/prestadores?${qs.toString()}`, {
      timeoutMs: 20000,
    })
    return handleMisPacientesResponse<AgendaOtrosCatalogoResponse>(res)
  },

  async getPacienteEnCurso(): Promise<any> {
    const res = await apiFetch('/api/mis-pacientes/en-curso')
    return handleMisPacientesResponse(res)
  },

  async guardarFiltros(ocultarTurnosLibres: boolean, ocultarAtendidosNoRecep: boolean): Promise<any> {
    const res = await apiFetch('/api/mis-pacientes/filtros', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        ocultar_turnos_libres: ocultarTurnosLibres,
        ocultar_atendidos_no_recep: ocultarAtendidosNoRecep,
      }),
    })
    return handleMisPacientesResponse(res)
  },

  async actualizarPrivacidad(nivelPrivacidadId: number, payload?: Record<string, any>): Promise<any> {
    const res = await apiFetch('/api/mis-pacientes/privacidad', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ nivel_privacidad_id: nivelPrivacidadId, payload }),
    })
    return handleMisPacientesResponse(res)
  },

  async marcarEnCurso(body: TurnoEstadoActionPayload): Promise<any> {
    const res = await apiFetch('/api/mis-pacientes/en-curso/marcar', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    })
    return handleMisPacientesResponse(res)
  },

  async cerrarEnCurso(): Promise<any> {
    const res = await apiFetch('/api/mis-pacientes/en-curso/cerrar', {
      method: 'POST',
    })
    return handleMisPacientesResponse(res)
  },

  async marcarAtendido(body: TurnoEstadoActionPayload): Promise<any> {
    const res = await apiFetch('/api/mis-pacientes/atendido', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    })
    return handleMisPacientesResponse(res)
  },

  async marcarNoAtendido(body: TurnoEstadoActionPayload): Promise<any> {
    const res = await apiFetch('/api/mis-pacientes/no-atendido', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    })
    return handleMisPacientesResponse(res)
  },

  async validarAperturaHc(
    meId: number,
    turnoId?: number
  ): Promise<{ permitido: boolean; bloqueo?: string; mensaje?: string }> {
    const res = await apiFetch('/api/mis-pacientes/validar-apertura-hc', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ me_id: meId, turno_id: turnoId ?? null }),
    })
    return handleMisPacientesResponse(res)
  },

  async getTurnoDetalle(turnoId: number): Promise<TurnoDetalleResponse> {
    const res = await apiFetch(`/api/mis-pacientes/turno/${turnoId}/detalle`, {
      timeoutMs: 15000,
    })
    return handleMisPacientesResponse<TurnoDetalleResponse>(res)
  },
}

export interface TurnoDetalleResponse {
  turno_id: number
  fecha_turno: string | null
  fecha_otorgado: string | null
  dias_anticipacion: number | null
  nro_afiliado: string | null
  edad: number | null
  genero: string | null
  telefono: string | null
  correo: string | null
  observaciones: string | null
}
