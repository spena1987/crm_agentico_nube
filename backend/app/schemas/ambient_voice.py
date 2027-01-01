from typing import List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


VoiceJobStatus = Literal["queued", "processing", "completed", "failed", "cancelled"]
EyeSide = Literal["OD", "OI", "AO", "no_especificado"]


class SegmentMeta(BaseModel):
    model_config = ConfigDict(extra="ignore")

    seq: int = Field(..., ge=0)
    duration_ms: int = Field(..., ge=0)
    paused_before_ms: int = Field(default=0, ge=0)


class DetectedNumericFinding(BaseModel):
    model_config = ConfigDict(extra="ignore")

    label: str
    value: str
    eye: EyeSide = "no_especificado"


class AmbientVoiceDraftOutput(BaseModel):
    """Esquema estricto enviado a Gemini como response_schema (sin metadatos de servidor)."""

    model_config = ConfigDict(extra="ignore")

    draft_evolution: str
    suggested_dx_presuntivo: Optional[str] = None
    differential_diagnoses: List[str] = Field(default_factory=list)
    detected_numeric_findings: List[DetectedNumericFinding] = Field(default_factory=list)


class AmbientVoiceDraft(AmbientVoiceDraftOutput):
    """Borrador completo enriquecido con metadatos del backend."""

    geclisa_context_available: bool = False
    segments_count: int = 0
    model_used: str = ""
    ephemeral_cleanup_confirmed: bool = True


class VoiceJobAcceptedResponse(BaseModel):
    job_id: str
    session_id: str
    status: VoiceJobStatus


class VoiceJobResponse(BaseModel):
    job_id: str
    session_id: str
    paciente_id: str
    consulta_id: str
    status: VoiceJobStatus
    error: Optional[str] = None
    draft: Optional[AmbientVoiceDraft] = None


class VoiceJobRecord(VoiceJobResponse):
    """Modelo interno persistido en Redis (solo texto temporal, nunca audio)."""

    owner_physician_id: str
    created_at: str
    expires_at: str
