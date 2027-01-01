from typing import List, Literal, Optional, Union

from pydantic import BaseModel, Field, field_validator


StudyType = Literal["pentacam", "oct", "specular_microscopy", "auto"]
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


class EyeFindings(BaseModel):
    status: EyeStatus = "no_informado"
    metrics: List[EyeMetricItem] = Field(default_factory=list)


class ExtractedStudyPayload(BaseModel):
    """Esquema enviado a Gemini Structured Outputs en Etapa 1."""

    study_type: StudyType = "auto"
    od: EyeFindings = Field(default_factory=EyeFindings)
    oi: EyeFindings = Field(default_factory=EyeFindings)
    legibility_warnings: List[str] = Field(default_factory=list)


class ExtractedStudyResult(ExtractedStudyPayload):
    as_id: int
    am_id: int = 1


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


class ClinicalSynthesisOutput(BaseModel):
    """Esquema enviado a Gemini Structured Outputs en Etapa 2."""

    differential_diagnoses: List[DifferentialDiagnosis] = Field(default_factory=list)
    therapeutic_approaches: List[TherapeuticApproach] = Field(default_factory=list)
    draft_evolution: str = ""
    draft_conclusions: str = ""


class ClinicalAnalysisRequest(BaseModel):
    paciente_id: str = Field(..., min_length=1, max_length=120)
    consulta_id: Optional[str] = Field(default=None, max_length=120)
    studies: List[StudyRef] = Field(..., min_length=1, max_length=4)
    consulta_notes: Optional[str] = Field(default=None, max_length=2000)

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
