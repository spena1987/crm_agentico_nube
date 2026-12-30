import { apiFetch, getAuthHeaders, BACKEND_URL } from './api'

export type TipoPrescripcion = 'receta' | 'indicacion' | 'certificado' | 'receta_anteojos' | 'pedido_estudios'

export interface OjoOptico {
  esf?: string
  cil?: string
  eje?: string
  dnp?: string
}

export interface DatosOpticos {
  fecha?: string
  lejos: {
    od: OjoOptico
    oi: OjoOptico
  }
  cerca?: {
    od: OjoOptico
    oi: OjoOptico
  } | null
  tipo_cristal?: string
  diagnostico?: string | null
  diagnostico_auto?: string | null
  nota_optica?: string | null
  observaciones?: string | null
}
export type OrigenPrescripcion = 'historia_clinica' | 'asesoramiento' | 'quirofano'
export type EstadoPrescripcion =
  | 'borrador_pendiente'
  | 'emitida_electronica'
  | 'emitida_fallback_local'
  | 'error_emision'
  | 'anulada'

export interface MedicamentoBuscarItem {
  nroreg: number | string
  generico: string
  presentacion: string
  sugerencia: string
  tipoCoincidencia?: string
}

export interface DuracionMedicacionItem {
  madId: number
  madDescripcion: string
  madDias?: number | null
  madObservaciones?: string | null
}

export interface FrecuenciaMedicacionItem {
  id: number
  value: string
  dispenser?: string | null
}

export interface RecetaMedicamentoPayloadItem {
  nroreg: number
  generico: string
  presentacion: string
  cant: number
  sugerencia: string
  frecuencia: string
  dosis: string
  madId?: number
  madDescripcion?: string
  forzarNuevoRegistroMedicacionActiva?: boolean
  observaciones?: string
}

export interface PlanCoberturaGeclisa {
  os_id?: number
  obra_social?: string
  os_sigla?: string
  plan_id?: number
  plan?: string
  nro_afiliado?: string
  ultimo_usado?: boolean
}

export interface HabilitacionResponse {
  electronicas_enabled: boolean
  prestador_habilitado: boolean
  refeps_efectivo?: string
  sexo_prestador?: string
  os_habilitada: boolean
  componentes?: Array<{ componentName: string; status: boolean; observacion?: string }>
  ficha?: {
    fichaId: number
    ficNombreApe?: string
    sexo?: string
    osId?: number
    planId?: number
  } | null
  planes: PlanCoberturaGeclisa[]
}

export interface SesionGeclisaEstado {
  activa: boolean
  geclisa_username: string | null
  geclisa_usuario_id?: number | null
  expires_at: string | null
  loaded_by_usuario_id?: string | null
  origen_sesion?: 'directa' | 'delegada'
}

export type EstadoPreflightDelegado =
  | 'listo_receta_c'
  | 'listo_indicacion_b'
  | 'sesion_medica_vencida'
  | 'falta_firma'
  | 'falta_refeps'
  | 'delegacion_deshabilitada'

export interface PrestadorDelegacionEstadoItem {
  prestador_id: string
  nombre_apellido: string
  matricula?: string | null
  geclisa_pre_id?: number | null
  geclisa_username?: string | null
  permite_emision_delegada: boolean
  estado_receta_c: EstadoPreflightDelegado
  estado_indicacion_b: EstadoPreflightDelegado
  sesion_b_activa: boolean
  sesion_b_expires_at?: string | null
  sesion_b_origen?: 'directa' | 'delegada' | null
}

export interface PrescripcionElectronica {
  id: string
  tipo: TipoPrescripcion
  origen: OrigenPrescripcion
  estado: EstadoPrescripcion
  idempotency_key: string
  version: number
  paciente_id: string
  consulta_id?: string | null
  asesoria_id?: string | null
  turno_quirofano_id?: string | null
  reemplaza_a_id?: string | null
  grupo_lote_id?: string | null
  prestador_asignado_id: string
  prestador_original_id?: string | null
  reasignado_at?: string | null
  firmado_por_medico_id?: string | null
  emitido_por_usuario_id?: string | null
  anulado_por_id?: string | null
  anulado_por_usuario_id?: string | null
  es_delegada?: boolean
  modo_emision?: 'directa_medico' | 'delegada_nativa' | 'delegada_sesion_redis'
  estado_emision_externa?: 'pendiente' | 'confirmada' | 'fallida' | 'requiere_revision'
  estado_anulacion_externa?: 'no_aplica' | 'pendiente' | 'confirmada' | 'fallida'
  anulacion_externa_error?: string | null
  geclisa_ficha_id?: number | null
  geclisa_receta_id?: number | null
  geclisa_im_id?: number | null
  geclisa_pim_id?: number | null
  titulo_documento?: string | null
  diagnostico?: string | null
  plan_id?: number | null
  os_plan?: string | null
  nro_afiliado?: string | null
  esp_id?: number | null
  detalle_medicamentos_json: RecetaMedicamentoPayloadItem[]
  texto_indicacion?: string | null
  datos_opticos_json?: DatosOpticos | null
  datos_estudios_json?: Record<string, any> | null
  link_electronico?: string | null
  links_electronicos_json?: string[]
  pdf_storage_path?: string | null
  fallback_motivo?: string | null
  ultimo_error?: string | null
  whatsapp_status: 'pendiente' | 'enviado' | 'fallido' | 'no_requerido'
  whatsapp_mensaje_id?: string | null
  whatsapp_error?: string | null
  anulado_at?: string | null
  motivo_anulacion?: string | null
  created_at: string
  updated_at?: string
  pacientes?: {
    id: string
    nombre?: string
    nombre_completo?: string
    dni?: string
    telefono?: string
    obra_social?: string
    plan_cobertura?: string
  }
  prestadores?: {
    id: string
    nombre_apellido?: string
    matricula?: string
    geclisa_pre_id?: number
  }
}

export function newIdempotencyKey(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID()
  }
  return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, (c) => {
    const r = (Math.random() * 16) | 0
    const v = c === 'x' ? r : (r & 0x3) | 0x8
    return v.toString(16)
  })
}

async function parseJsonOrThrow<T>(res: Response): Promise<T> {
  const text = await res.text()
  let body: any = {}
  try {
    body = text ? JSON.parse(text) : {}
  } catch {
    body = { detail: text || `HTTP ${res.status}` }
  }
  if (!res.ok) {
    const msg = body?.detail || body?.error || `Error HTTP ${res.status}`
    const err = new Error(typeof msg === 'string' ? msg : JSON.stringify(msg)) as Error & { status?: number }
    err.status = res.status
    throw err
  }
  return body as T
}

export const prescripcionesApi = {
  async getSesionEstado(): Promise<SesionGeclisaEstado> {
    const res = await apiFetch('/api/prescripciones/sesion-geclisa/estado')
    return parseJsonOrThrow<SesionGeclisaEstado>(res)
  },

  async loginSesionGeclisa(username: string, password: string): Promise<SesionGeclisaEstado> {
    const res = await apiFetch('/api/prescripciones/sesion-geclisa/login', {
      method: 'POST',
      body: JSON.stringify({ username, password }),
      retryOnNetworkError: false,
    })
    return parseJsonOrThrow<SesionGeclisaEstado>(res)
  },

  async logoutSesionGeclisa(): Promise<SesionGeclisaEstado> {
    const res = await apiFetch('/api/prescripciones/sesion-geclisa/logout', {
      method: 'POST',
      retryOnNetworkError: false,
    })
    return parseJsonOrThrow<SesionGeclisaEstado>(res)
  },

  async getEstadoPrestadoresDelegacion(): Promise<{ items: PrestadorDelegacionEstadoItem[] }> {
    const res = await apiFetch('/api/prescripciones/delegacion/estado-prestadores')
    return parseJsonOrThrow<{ items: PrestadorDelegacionEstadoItem[] }>(res)
  },

  async loginSesionDelegada(
    prestadorId: string,
    username: string,
    password: string
  ): Promise<SesionGeclisaEstado> {
    const res = await apiFetch('/api/prescripciones/sesion-geclisa-delegada/login', {
      method: 'POST',
      body: JSON.stringify({ prestador_id: prestadorId, username, password }),
      retryOnNetworkError: false,
    })
    return parseJsonOrThrow<SesionGeclisaEstado>(res)
  },

  async logoutSesionDelegada(prestadorId: string): Promise<SesionGeclisaEstado> {
    const res = await apiFetch('/api/prescripciones/sesion-geclisa-delegada/logout', {
      method: 'POST',
      body: JSON.stringify({ prestador_id: prestadorId }),
      retryOnNetworkError: false,
    })
    return parseJsonOrThrow<SesionGeclisaEstado>(res)
  },

  async buscarMedicamentos(
    q: string,
    porDroga = false,
    osId?: number | null,
    page = 1,
    pageSize = 20
  ): Promise<{ items: MedicamentoBuscarItem[]; totalCount: number; hasNextPage: boolean }> {
    const params = new URLSearchParams({ q, por_droga: String(porDroga), page: String(page), page_size: String(pageSize) })
    if (osId) params.set('os_id', String(osId))
    const res = await apiFetch(`/api/prescripciones/medicamentos/buscar?${params.toString()}`)
    return parseJsonOrThrow(res)
  },

  async listarDuracionesMedicacion(): Promise<{ items: DuracionMedicacionItem[] }> {
    const res = await apiFetch('/api/prescripciones/medicamentos/duraciones')
    return parseJsonOrThrow<{ items: DuracionMedicacionItem[] }>(res)
  },

  async listarFrecuenciasMedicacion(): Promise<{ items: FrecuenciaMedicacionItem[] }> {
    const res = await apiFetch('/api/prescripciones/medicamentos/frecuencias')
    return parseJsonOrThrow<{ items: FrecuenciaMedicacionItem[] }>(res)
  },

  async getHabilitacion(params: {
    paciente_dni?: string
    os_id?: number | null
    prestador_id?: string | null
    force_refresh?: boolean
  }): Promise<HabilitacionResponse> {
    const sp = new URLSearchParams()
    if (params.paciente_dni) sp.set('paciente_dni', params.paciente_dni)
    if (params.os_id) sp.set('os_id', String(params.os_id))
    if (params.prestador_id) sp.set('prestador_id', params.prestador_id)
    if (params.force_refresh) sp.set('force_refresh', 'true')
    const res = await apiFetch(`/api/prescripciones/habilitacion?${sp.toString()}`)
    return parseJsonOrThrow<HabilitacionResponse>(res)
  },

  async listarPlantillas(tipo?: 'indicacion' | 'certificado'): Promise<{ plantillas: any[] }> {
    const sp = tipo ? `?tipo=${encodeURIComponent(tipo)}` : ''
    const res = await apiFetch(`/api/prescripciones/plantillas${sp}`)
    return parseJsonOrThrow(res)
  },

  async listar(params: {
    paciente_id?: string
    consulta_id?: string
    asesoria_id?: string
    estado?: string
    include_legacy?: boolean
  }): Promise<{
    prescripciones: PrescripcionElectronica[]
    legacy_indicaciones: any[]
    legacy_recetas: any[]
  }> {
    const sp = new URLSearchParams()
    if (params.paciente_id) sp.set('paciente_id', params.paciente_id)
    if (params.consulta_id) sp.set('consulta_id', params.consulta_id)
    if (params.asesoria_id) sp.set('asesoria_id', params.asesoria_id)
    if (params.estado) sp.set('estado', params.estado)
    if (params.include_legacy !== undefined) sp.set('include_legacy', String(params.include_legacy))
    const res = await apiFetch(`/api/prescripciones?${sp.toString()}`)
    return parseJsonOrThrow(res)
  },

  async bandejaFirma(soloMias = false, prestadorId?: string): Promise<{ items: PrescripcionElectronica[]; total: number }> {
    const sp = new URLSearchParams({ solo_mias: String(soloMias) })
    if (prestadorId) sp.set('prestador_id', prestadorId)
    const res = await apiFetch(`/api/prescripciones/bandeja-firma?${sp.toString()}`)
    return parseJsonOrThrow(res)
  },

  async crearBorrador(payload: Record<string, any>): Promise<{ prescripcion: PrescripcionElectronica }> {
    const res = await apiFetch('/api/prescripciones/borradores', {
      method: 'POST',
      body: JSON.stringify(payload),
      retryOnNetworkError: false,
    })
    return parseJsonOrThrow(res)
  },

  async actualizarBorrador(id: string, payload: Record<string, any>): Promise<{ prescripcion: PrescripcionElectronica }> {
    const res = await apiFetch(`/api/prescripciones/borradores/${id}`, {
      method: 'PUT',
      body: JSON.stringify(payload),
      retryOnNetworkError: false,
    })
    return parseJsonOrThrow(res)
  },

  async emitirDirecto(payload: Record<string, any>): Promise<{ prescripcion: PrescripcionElectronica; whatsapp?: any; idempotent_replay?: boolean }> {
    const res = await apiFetch('/api/prescripciones/emitir', {
      method: 'POST',
      body: JSON.stringify(payload),
      timeoutMs: 80000,
      retryOnNetworkError: false,
    })
    return parseJsonOrThrow(res)
  },

  async firmarBorrador(
    id: string,
    payload: {
      expected_version: number
      enviar_whatsapp: boolean
      telefono_confirmado?: string
      confirmado_reasignacion?: boolean
    }
  ): Promise<{ prescripcion: PrescripcionElectronica; whatsapp?: any; idempotent_replay?: boolean; pendiente_reconciliacion?: boolean }> {
    const res = await apiFetch(`/api/prescripciones/${id}/firmar`, {
      method: 'POST',
      body: JSON.stringify(payload),
      timeoutMs: 80000,
      retryOnNetworkError: false,
    })
    return parseJsonOrThrow(res)
  },

  async forzarFallback(
    id: string,
    payload: {
      expected_version: number
      enviar_whatsapp: boolean
      telefono_confirmado?: string
    }
  ): Promise<{ prescripcion: PrescripcionElectronica; whatsapp?: any }> {
    const res = await apiFetch(`/api/prescripciones/${id}/forzar-fallback`, {
      method: 'POST',
      body: JSON.stringify(payload),
      timeoutMs: 30000,
      retryOnNetworkError: false,
    })
    return parseJsonOrThrow(res)
  },

  async anular(
    id: string,
    payload: { expected_version: number; motivo: string; notificar_whatsapp: boolean }
  ): Promise<{ prescripcion: PrescripcionElectronica; whatsapp_anulacion?: any }> {
    const res = await apiFetch(`/api/prescripciones/${id}/anular`, {
      method: 'POST',
      body: JSON.stringify(payload),
      timeoutMs: 45000,
      retryOnNetworkError: false,
    })
    return parseJsonOrThrow(res)
  },

  async enviarWhatsapp(id: string, telefonoConfirmado?: string): Promise<any> {
    const res = await apiFetch(`/api/prescripciones/${id}/enviar-whatsapp`, {
      method: 'POST',
      body: JSON.stringify({ telefono_confirmado: telefonoConfirmado || null }),
      timeoutMs: 45000,
      retryOnNetworkError: false,
    })
    return parseJsonOrThrow(res)
  },

  async abrirPreviewBorrador(id: string): Promise<void> {
    const headers = await getAuthHeaders()
    delete headers['Content-Type']
    const url = `${BACKEND_URL}/api/prescripciones/${id}/preview-borrador`
    const res = await fetch(url, { headers })
    if (!res.ok) {
      throw new Error(`No se pudo generar la vista previa del borrador (HTTP ${res.status}).`)
    }
    const blob = await res.blob()
    const objUrl = URL.createObjectURL(blob)
    window.open(objUrl, '_blank', 'noopener,noreferrer')
    setTimeout(() => URL.revokeObjectURL(objUrl), 60000)
  },

  async abrirPdf(id: string): Promise<void> {
    const headers = await getAuthHeaders()
    delete headers['Content-Type']
    const url = `${BACKEND_URL}/api/prescripciones/${id}/pdf`
    const res = await fetch(url, { headers })
    if (!res.ok) {
      throw new Error(`No se pudo descargar el PDF (HTTP ${res.status}).`)
    }
    const blob = await res.blob()
    const objUrl = URL.createObjectURL(blob)
    window.open(objUrl, '_blank', 'noopener,noreferrer')
    setTimeout(() => URL.revokeObjectURL(objUrl), 60000)
  },
}

export const ESTADO_PRESCRIPCION_BADGES: Record<
  EstadoPrescripcion,
  { label: string; className: string }
> = {
  borrador_pendiente: {
    label: 'Pendiente de firma médica',
    className:
      'bg-amber-50 text-amber-800 border-amber-200 dark:bg-amber-950/40 dark:text-amber-300 dark:border-amber-800',
  },
  emitida_electronica: {
    label: 'Emitida oficial (Geclisa)',
    className:
      'bg-emerald-50 text-emerald-700 border-emerald-200 dark:bg-emerald-950/40 dark:text-emerald-300 dark:border-emerald-800',
  },
  emitida_fallback_local: {
    label: 'Fallback local (sin validez electrónica)',
    className:
      'bg-orange-50 text-orange-800 border-orange-200 dark:bg-orange-950/40 dark:text-orange-300 dark:border-orange-800',
  },
  error_emision: {
    label: 'Error de emisión',
    className:
      'bg-red-50 text-red-700 border-red-200 dark:bg-red-950/40 dark:text-red-300 dark:border-red-800',
  },
  anulada: {
    label: 'Anulada',
    className:
      'bg-slate-100 text-slate-600 border-slate-300 dark:bg-slate-800 dark:text-slate-400 dark:border-slate-700',
  },
}

export function consolidarModulosATexto(
  modulos: Array<{
    titulo?: string
    cuerpo_indicaciones?: string
    medicamentos?: Array<{
      droga?: string
      dosis?: string
      frecuencia?: string
      duracion?: string
      instrucciones?: string
    }>
    cuidados_generales?: string
    pautas_alarma?: string
  }>
): string {
  const parts: string[] = []
  for (const mod of modulos) {
    const sub: string[] = []
    if (mod.titulo?.trim()) sub.push(`### ${mod.titulo.trim()}`)
    if (mod.cuerpo_indicaciones?.trim()) sub.push(mod.cuerpo_indicaciones.trim())
    if (Array.isArray(mod.medicamentos) && mod.medicamentos.length > 0) {
      const medsText = mod.medicamentos
        .filter((m) => m.droga || m.dosis || m.frecuencia)
        .map(
          (m) =>
            `- ${[m.droga, m.dosis, m.frecuencia, m.duracion, m.instrucciones]
              .filter(Boolean)
              .join(' | ')}`
        )
        .join('\n')
      if (medsText) sub.push(`Esquema de medicación:\n${medsText}`)
    }
    if (mod.cuidados_generales?.trim()) {
      sub.push(`Cuidados generales: ${mod.cuidados_generales.trim()}`)
    }
    if (mod.pautas_alarma?.trim()) {
      sub.push(`Pautas de alarma: ${mod.pautas_alarma.trim()}`)
    }
    if (sub.length > 0) parts.push(sub.join('\n'))
  }
  return parts.join('\n\n')
}

export function resolverPrestadorUuid(
  prestadores: Array<{ id?: string; geclisa_pre_id?: number | null; nombre_apellido?: string }>,
  medicoId?: string | number | null,
  medicoNombre?: string | null
): string | null {
  if (!Array.isArray(prestadores) || prestadores.length === 0) return null
  if (medicoId !== undefined && medicoId !== null && String(medicoId).trim() !== '') {
    const idStr = String(medicoId).trim()
    const byUuid = prestadores.find((p) => p.id === idStr)
    if (byUuid?.id) return byUuid.id
    const byGeclisa = prestadores.find(
      (p) => p.geclisa_pre_id !== null && p.geclisa_pre_id !== undefined && String(p.geclisa_pre_id) === idStr
    )
    if (byGeclisa?.id) return byGeclisa.id
  }
  if (medicoNombre?.trim()) {
    const norm = medicoNombre.trim().toLowerCase()
    const byName = prestadores.find(
      (p) => p.nombre_apellido && p.nombre_apellido.trim().toLowerCase().includes(norm)
    )
    if (byName?.id) return byName.id
  }
  return null
}
