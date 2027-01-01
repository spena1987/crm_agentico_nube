export type VoiceJobStatus = 'queued' | 'processing' | 'completed' | 'failed' | 'cancelled'

export type EyeSide = 'OD' | 'OI' | 'AO' | 'no_especificado'

export interface SegmentMeta {
  seq: number
  duration_ms: number
  paused_before_ms: number
}

export interface DetectedNumericFinding {
  label: string
  value: string
  eye: EyeSide
}

export interface AmbientVoiceDraft {
  draft_evolution: string
  suggested_dx_presuntivo: string | null
  differential_diagnoses: string[]
  detected_numeric_findings: DetectedNumericFinding[]
  geclisa_context_available: boolean
  segments_count: number
  model_used: string
  ephemeral_cleanup_confirmed: boolean
}

export interface VoiceJobAcceptedResponse {
  job_id: string
  session_id: string
  status: VoiceJobStatus
}

export interface VoiceJobResponse {
  job_id: string
  session_id: string
  paciente_id: string
  consulta_id: string
  status: VoiceJobStatus
  error: string | null
  draft: AmbientVoiceDraft | null
}

export type LocalRecordingState =
  | 'idle'
  | 'recording'
  | 'paused'
  | 'uploading'
  | 'processing'
  | 'completed'
  | 'failed'

export interface AmbientSessionMeta {
  sessionId: string
  jobId: string | null
  pacienteId: string
  pacienteNombre: string
  pacienteDni: string | null
  consultaId: string
  physicianId: string
  state: LocalRecordingState
  accumulatedMs: number
  totalBytes: number
  segmentsCount: number
  createdAt: number
  updatedAt: number
  error: string | null
}

export interface AmbientSegmentRecord {
  id: string // `${sessionId}:${seq}`
  sessionId: string
  physicianId: string
  pacienteId: string
  consultaId: string
  seq: number
  durationMs: number
  pausedBeforeMs: number
  mimeType: string
  blob: Blob
  createdAt: number
}
