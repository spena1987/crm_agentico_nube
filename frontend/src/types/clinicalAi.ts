export type StudyType = 'biometry' | 'pentacam' | 'oct' | 'specular_microscopy' | 'other' | 'auto'
export type PersistedStudyType = 'biometry' | 'pentacam' | 'oct' | 'specular_microscopy' | 'other'
export type StudyDateSource = 'pdf' | 'manual'
export type ClinicalStudyStatus = 'no_verificado' | 'verificado'
export type MetricSourceOrigin = 'ai' | 'human_corrected'
export type EyeSide = 'OD' | 'OI'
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
  metric_code?: string
  value_numeric?: number | null
  value_text?: string | null
}

export interface EyeFindings {
  status: EyeStatus
  metrics: EyeMetricItem[]
}

export interface ExtractedStudyResult {
  as_id: number
  am_id: number
  study_type: StudyType
  study_date?: string | null
  study_date_source?: StudyDateSource | null
  analysis_id?: string | null
  conclusion_individual?: string
  persistence_error?: string | null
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

export interface ClinicalStudyAnalysisSummary {
  id: string
  paciente_id: string
  geclisa_as_id: number
  geclisa_am_id: number
  study_type: PersistedStudyType
  study_date?: string | null
  study_date_source?: StudyDateSource | null
  status: ClinicalStudyStatus
  is_current: boolean
  metrics_count: number
  alerts_count: number
  has_human_corrections: boolean
  has_pending_draft: boolean
  pending_draft_analysis_id?: string | null
  degraded_fallback: boolean
  verified_by?: string | null
  verified_at?: string | null
  updated_at: string
}

export interface ClinicalStudyMetricItem {
  id: string
  analysis_id: string
  eye: EyeSide
  metric_code: string
  raw_name: string
  value_numeric?: number | null
  value_text: string
  unit?: string | null
  page?: number | null
  raw_laterality_label_detected?: string | null
  legible: boolean
  laterality_mismatch: boolean
  out_of_range: boolean
  source_origin: MetricSourceOrigin
  original_ai_value_text?: string | null
  original_ai_unit?: string | null
  original_ai_eye?: string | null
  corrected_by?: string | null
  corrected_at?: string | null
}

export interface ClinicalStudyAnalysisDetail {
  id: string
  paciente_id: string
  geclisa_as_id: number
  geclisa_am_id: number
  study_type: PersistedStudyType
  study_date?: string | null
  study_date_source?: StudyDateSource | null
  status: ClinicalStudyStatus
  is_current: boolean
  supersedes_analysis_id?: string | null
  conclusion_individual: string
  legibility_warnings: string[]
  model_used_extraction?: string | null
  model_used_reasoning?: string | null
  degraded_fallback: boolean
  original_ai_study_type?: string | null
  original_ai_study_date?: string | null
  original_ai_conclusion_individual?: string | null
  corrected_by?: string | null
  corrected_at?: string | null
  verified_by?: string | null
  verified_at?: string | null
  laterality_acknowledged_by?: string | null
  laterality_acknowledged_at?: string | null
  created_at: string
  updated_at: string
  metrics: ClinicalStudyMetricItem[]
}

export interface ClinicalStudyMetricPatch {
  id: string
  eye?: EyeSide
  value_text?: string
  unit?: string
  laterality_mismatch?: boolean
}

export interface ClinicalStudyAnalysisPatchRequest {
  expected_updated_at: string
  study_type?: PersistedStudyType
  study_date?: string | null
  study_date_provided?: boolean
  conclusion_individual?: string
  metrics?: ClinicalStudyMetricPatch[]
  acknowledged_laterality_metric_ids?: string[]
}

export interface ClinicalStudyVerifyRequest {
  expected_updated_at: string
  acknowledged_laterality_metric_ids?: string[]
}

export interface VerifiedMetricItem {
  metric_id: string
  analysis_id: string
  paciente_id: string
  geclisa_as_id: number
  geclisa_am_id: number
  study_type: PersistedStudyType
  study_date?: string | null
  eye: EyeSide
  metric_code: string
  raw_name: string
  value_numeric?: number | null
  value_text: string
  unit?: string | null
  page?: number | null
  source_origin: MetricSourceOrigin
  verified_by?: string | null
  verified_at?: string | null
}
