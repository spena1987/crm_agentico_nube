from typing import List, Literal, Optional, Union

from pydantic import BaseModel, Field, field_validator


StudyType = Literal["biometry", "pentacam", "oct", "specular_microscopy", "other", "auto"]
PersistedStudyType = Literal["biometry", "pentacam", "oct", "specular_microscopy", "other"]
StudyDateSource = Literal["pdf", "manual"]
ClinicalStudyStatus = Literal["no_verificado", "verificado"]
MetricSourceOrigin = Literal["ai", "human_corrected"]
EyeSide = Literal["OD", "OI"]
EyeStatus = Literal["ok", "no_informado", "ilegible"]
FailureStage = Literal["download", "validation", "extraction"]
ConfidenceLevel = Literal["baja", "media", "alta"]
ClinicalAiJobStatus = Literal["queued", "processing", "completed", "failed", "cancelled"]


class StudyRef(BaseModel):
    as_id: int = Field(..., gt=0, description="Identificador del archivo adjunto en Geclisa")
    am_id: int = Field(default=1, gt=0, description="Índice de archivo múltiple en Geclisa")
    study_type: StudyType = Field(default="auto", description="Tipo de estudio oftalmológico")


class EyeMetricItem(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    value: Union[float, str]
    unit: Optional[str] = Field(default=None, max_length=40)
    page: int = Field(default=1, ge=1)
    raw_laterality_label_detected: Optional[str] = Field(default=None, max_length=40)
    legible: bool = True
    laterality_mismatch: bool = False
    metric_code: str = Field(default="unmapped", max_length=80)
    value_numeric: Optional[float] = None
    value_text: Optional[str] = None


class EyeFindings(BaseModel):
    status: EyeStatus = "no_informado"
    metrics: List[EyeMetricItem] = Field(default_factory=list)


class ExtractedStudyPayload(BaseModel):
    """Esquema enviado a Gemini Structured Outputs en Etapa 1."""

    study_type: StudyType = "auto"
    study_date: Optional[str] = Field(
        default=None,
        description="Fecha real impresa en el estudio en formato YYYY-MM-DD si es legible",
    )
    od: EyeFindings = Field(default_factory=EyeFindings)
    oi: EyeFindings = Field(default_factory=EyeFindings)
    legibility_warnings: List[str] = Field(default_factory=list)


class ExtractedStudyResult(ExtractedStudyPayload):
    as_id: int
    am_id: int = 1
    analysis_id: Optional[str] = None
    study_date_source: Optional[StudyDateSource] = None
    conclusion_individual: str = ""
    persistence_error: Optional[str] = None


class FailedStudy(BaseModel):
    as_id: int
    am_id: int = 1
    stage: FailureStage
    reason: str


class DifferentialDiagnosis(BaseModel):
    diagnosis: str = Field(..., min_length=1, max_length=200)
    confidence: ConfidenceLevel = "media"
    supporting_evidence: List[str] = Field(default_factory=list)


class TherapeuticApproach(BaseModel):
    action: str = Field(..., min_length=1, max_length=250)
    rationale: str = Field(..., min_length=1, max_length=500)


class StudyConclusionItem(BaseModel):
    study_idx: int = Field(..., ge=0, description="Índice 0..N-1 del estudio en el prompt de Etapa 2")
    conclusion: str = Field(default="", max_length=1200)


class ClinicalSynthesisOutput(BaseModel):
    """Esquema enviado a Gemini Structured Outputs en Etapa 2."""

    differential_diagnoses: List[DifferentialDiagnosis] = Field(default_factory=list)
    therapeutic_approaches: List[TherapeuticApproach] = Field(default_factory=list)
    draft_evolution: str = ""
    draft_conclusions: str = ""
    per_study_conclusions: List[StudyConclusionItem] = Field(default_factory=list)


class ClinicalAnalysisRequest(BaseModel):
    paciente_id: str = Field(..., min_length=1, max_length=120)
    consulta_id: Optional[str] = Field(default=None, max_length=120)
    studies: List[StudyRef] = Field(..., min_length=1, max_length=4)
    consulta_notes: Optional[str] = Field(default=None, max_length=1000)

    @field_validator("studies")
    @classmethod
    def validate_unique_studies(cls, v: List[StudyRef]) -> List[StudyRef]:
        seen = set()
        unique: List[StudyRef] = []
        for item in v:
            key = (item.as_id, item.am_id)
            if key not in seen:
                seen.add(key)
                unique.append(item)
        return unique


class ClinicalAnalysisResponse(BaseModel):
    extracted_studies: List[ExtractedStudyResult] = Field(default_factory=list)
    failed_studies: List[FailedStudy] = Field(default_factory=list)
    differential_diagnoses: List[DifferentialDiagnosis] = Field(default_factory=list)
    therapeutic_approaches: List[TherapeuticApproach] = Field(default_factory=list)
    draft_evolution: str = ""
    draft_conclusions: str = ""
    model_used_extraction: str
    model_used_reasoning: str
    degraded_fallback: bool = False
    reasoning_error: Optional[str] = None


class ClinicalAiJobProgress(BaseModel):
    stage: str = "queued"
    completed_studies: int = 0
    total_studies: int = 0
    current_study_as_id: Optional[int] = None
    message: Optional[str] = None


class ClinicalAiJobCreateResponse(BaseModel):
    job_id: str
    status: ClinicalAiJobStatus
    paciente_id: str
    consulta_id: Optional[str] = None


class ClinicalAiJobStatusResponse(BaseModel):
    job_id: str
    status: ClinicalAiJobStatus
    paciente_id: str
    consulta_id: Optional[str] = None
    progress: ClinicalAiJobProgress = Field(default_factory=ClinicalAiJobProgress)
    result: Optional[ClinicalAnalysisResponse] = None
    error: Optional[str] = None
    created_at: str
    updated_at: str


class ClinicalAiJobRecord(ClinicalAiJobStatusResponse):
    owner_physician_id: str


class ClinicalStudyAnalysisSummary(BaseModel):
    id: str
    paciente_id: str
    geclisa_as_id: int
    geclisa_am_id: int = 1
    study_type: PersistedStudyType
    study_date: Optional[str] = None
    study_date_source: Optional[StudyDateSource] = None
    status: ClinicalStudyStatus
    is_current: bool = True
    metrics_count: int = 0
    alerts_count: int = 0
    has_human_corrections: bool = False
    has_pending_draft: bool = False
    pending_draft_analysis_id: Optional[str] = None
    degraded_fallback: bool = False
    verified_by: Optional[str] = None
    verified_at: Optional[str] = None
    updated_at: str


class ClinicalStudyMetricItem(BaseModel):
    id: str
    analysis_id: str
    eye: EyeSide
    metric_code: str = "unmapped"
    raw_name: str
    value_numeric: Optional[float] = None
    value_text: str
    unit: Optional[str] = None
    page: Optional[int] = None
    raw_laterality_label_detected: Optional[str] = None
    legible: bool = True
    laterality_mismatch: bool = False
    out_of_range: bool = False
    source_origin: MetricSourceOrigin = "ai"
    original_ai_value_text: Optional[str] = None
    original_ai_unit: Optional[str] = None
    original_ai_eye: Optional[str] = None
    corrected_by: Optional[str] = None
    corrected_at: Optional[str] = None


class ClinicalStudyAnalysisDetail(BaseModel):
    id: str
    paciente_id: str
    geclisa_as_id: int
    geclisa_am_id: int = 1
    study_type: PersistedStudyType
    study_date: Optional[str] = None
    study_date_source: Optional[StudyDateSource] = None
    status: ClinicalStudyStatus
    is_current: bool = True
    supersedes_analysis_id: Optional[str] = None
    conclusion_individual: str = ""
    legibility_warnings: List[str] = Field(default_factory=list)
    model_used_extraction: Optional[str] = None
    model_used_reasoning: Optional[str] = None
    degraded_fallback: bool = False
    original_ai_study_type: Optional[str] = None
    original_ai_study_date: Optional[str] = None
    original_ai_conclusion_individual: Optional[str] = None
    corrected_by: Optional[str] = None
    corrected_at: Optional[str] = None
    verified_by: Optional[str] = None
    verified_at: Optional[str] = None
    laterality_acknowledged_by: Optional[str] = None
    laterality_acknowledged_at: Optional[str] = None
    created_at: str
    updated_at: str
    metrics: List[ClinicalStudyMetricItem] = Field(default_factory=list)


class ClinicalStudyMetricPatch(BaseModel):
    id: str = Field(..., min_length=1)
    eye: Optional[EyeSide] = None
    value_text: Optional[str] = Field(default=None, max_length=120)
    unit: Optional[str] = Field(default=None, max_length=40)
    laterality_mismatch: Optional[bool] = None


class ClinicalStudyAnalysisPatchRequest(BaseModel):
    expected_updated_at: str = Field(..., min_length=1)
    study_type: Optional[PersistedStudyType] = None
    study_date: Optional[str] = Field(default=None, max_length=10)
    study_date_provided: bool = False
    conclusion_individual: Optional[str] = Field(default=None, max_length=2000)
    metrics: List[ClinicalStudyMetricPatch] = Field(default_factory=list)
    acknowledged_laterality_metric_ids: List[str] = Field(default_factory=list)


class ClinicalStudyVerifyRequest(BaseModel):
    expected_updated_at: str = Field(..., min_length=1)
    acknowledged_laterality_metric_ids: List[str] = Field(default_factory=list)


class VerifiedMetricItem(BaseModel):
    metric_id: str
    analysis_id: str
    paciente_id: str
    geclisa_as_id: int
    geclisa_am_id: int = 1
    study_type: PersistedStudyType
    study_date: Optional[str] = None
    eye: EyeSide
    metric_code: str
    raw_name: str
    value_numeric: Optional[float] = None
    value_text: str
    unit: Optional[str] = None
    page: Optional[int] = None
    source_origin: MetricSourceOrigin = "ai"
    verified_by: Optional[str] = None
    verified_at: Optional[str] = None
