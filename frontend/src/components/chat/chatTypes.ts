export interface OperadorAsignado {
  id: string
  nombre_completo: string
  email: string
  avatar_url?: string | null
  rol_id?: string | null
  roles?: {
    id: string
    codigo: string
    nombre: string
  } | null
}

export interface Paciente {
  id: string
  telefono: string
  nombre: string
  email: string | null
  geclisa_ficha_id?: number | null
  dni?: string | null
  obra_social?: string | null
  plan_cobertura?: string | null
  nro_hc?: string | null
  nro_afiliado?: string | null
  alertas_medicas?: string | null
  direccion?: string | null
}

export interface Conversacion {
  id: string
  paciente_id: string
  bot_disabled: boolean
  archivada?: boolean
  agente_asignado_codigo?: string
  asignado_a_usuario_id?: string | null
  estado_gestion?: 'SIN_ASIGNAR' | 'EN_GESTION' | 'RESUELTO' | string | null
  asignado_a?: OperadorAsignado | null
  ultimo_mensaje: string | null
  ultimo_mensaje_at?: string | null
  updated_at: string
  unread_count?: number
  metadata_json?: any
  pacientes: Paciente | Paciente[] | null
  is_window_open?: boolean
  window_expires_at?: string | null
  window_remaining_minutes?: number
  window_hours_left?: number
  window_minutes_left?: number
  last_inbound_at?: string | null
  wa_chat_id?: string | null
}

export interface Mensaje {
  id: string
  conversacion_id: string
  emisor: 'paciente' | 'bot' | 'operador'
  contenido: string
  metadata_json: any
  linea?: 'linea_1' | 'linea_2'
  created_at: string
}

export interface WAStatus {
  status: string
  is_logged_in: boolean
}

export const AUDIT_EVENT_TYPES = ['ASIGNACION_TOMADA', 'DERIVACION_INTERNA', 'CASO_FINALIZADO'] as const

export const getPatient = (conv?: Conversacion | null): Paciente | null => {
  if (!conv || !conv.pacientes) return null
  if (Array.isArray(conv.pacientes)) {
    return (conv.pacientes as Paciente[])[0] || null
  }
  return conv.pacientes as Paciente
}

export const getInitials = (name?: string): string => {
  if (!name) return 'P'
  const parts = name.trim().split(' ')
  if (parts.length >= 2) {
    return `${parts[0][0]}${parts[1][0]}`.toUpperCase()
  }
  return name.slice(0, 2).toUpperCase()
}

export const formatMessageSnippet = (content?: string | null): string => {
  if (!content) return 'Sin mensajes aún'
  if (content.includes('[IMAGEN]') || content.includes('[IMAGE]')) return '📷 Foto adjunta'
  if (content.includes('[DOCUMENTO]') || content.includes('[DOCUMENT]')) return '📄 Documento PDF'
  if (content.includes('[AUDIO]')) return '🎤 Nota de voz'
  if (content.includes('[VIDEO]')) return '🎥 Video'
  if (content.includes('[STICKER]')) return '✨ Sticker'
  return content
}

export const isAuditEventMessage = (msg: Mensaje): boolean => {
  const tipoEvento = String(msg?.metadata_json?.tipo_evento || '')
  return (AUDIT_EVENT_TYPES as readonly string[]).includes(tipoEvento)
}

export const isInternalNoteMessage = (msg: Mensaje): boolean => {
  if (isAuditEventMessage(msg)) return false
  return Boolean(
    msg?.metadata_json?.is_internal_note ||
      msg?.metadata_json?.es_nota_interna ||
      msg?.metadata_json?.tipo === 'nota_interna'
  )
}
