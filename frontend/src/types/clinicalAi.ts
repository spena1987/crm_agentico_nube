export type StudyType = 'pentacam' | 'oct' | 'specular_microscopy' | 'auto'
export type EyeStatus = 'ok' | 'no_informado' | 'ilegible'
export type FailureStage = 'download' | 'validation' | 'extraction'
export type ConfidenceLevel = 'baja' | 'media' | 'alta'

export interface StudyRef {
  as_id: number
  am_id: number
  study_type: StudyType
}

export interface EyeMetricItem {
  name: string
  value: number | string
  unit?: string | null
  page: number
  raw_laterality_label_detected?: string | null
  legible: boolean
  laterality_mismatch: boolean
}

export interface EyeFindings {
  status: EyeStatus
  metrics: EyeMetricItem[]
}

export interface ExtractedStudyResult {
  as_id: number
  am_id: number
  study_type: StudyType
  od: EyeFindings
  oi: EyeFindings
  legibility_warnings: string[]
}

export interface FailedStudy {
  as_id: number
  am_id: number
  stage: FailureStage
  reason: string
}

export interface DifferentialDiagnosis {
  diagnosis: string
  confidence: ConfidenceLevel
  supporting_evidence: string[]
}

export interface TherapeuticApproach {
  action: string
  rationale: string
}

export interface ClinicalAnalysisRequest {
  paciente_id: string
  consulta_id?: string | null
  studies: StudyRef[]
  consulta_notes?: string
}

export interface ClinicalAnalysisResponse {
  extracted_studies: ExtractedStudyResult[]
  failed_studies: FailedStudy[]
  differential_diagnoses: DifferentialDiagnosis[]
  therapeutic_approaches: TherapeuticApproach[]
  draft_evolution: string
  draft_conclusions: string
  model_used_extraction: string
  model_used_reasoning: string
  degraded_fallback: boolean
  reasoning_error?: string | null
}

export type ClinicalAiStatus = 'idle' | 'loading' | 'success' | 'error'

export type ClinicalAiJobStatus =
  | 'queued'
  | 'processing'
  | 'completed'
  | 'failed'
  | 'cancelled'

export interface ClinicalAiJobProgress {
  stage: string
  completed_studies: number
  total_studies: number
  current_study_as_id?: number | null
  message?: string | null
}

export interface ClinicalAiJobCreateResponse {
  job_id: string
  status: ClinicalAiJobStatus
  paciente_id: string
  consulta_id?: string | null
}

export interface ClinicalAiJobStatusResponse {
  job_id: string
  status: ClinicalAiJobStatus
  paciente_id: string
  consulta_id?: string | null
  progress: ClinicalAiJobProgress
  result?: ClinicalAnalysisResponse | null
  error?: string | null
  created_at: string
  updated_at: string
}

export interface StoredClinicalAiJobRef {
  job_id: string
  physician_id: string
  paciente_id: string
  paciente_nombre: string
  consulta_id?: string | null
  created_at: string
}

export interface ClinicalAiTrackedJob extends ClinicalAiJobStatusResponse {
  paciente_nombre: string
}
