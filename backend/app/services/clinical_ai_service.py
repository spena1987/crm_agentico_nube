import asyncio
import io
import json
import logging
import os
import re
from typing import Any, Callable, Dict, List, Optional, Tuple

from google import genai
from google.genai import types
from pypdf import PdfReader

from app.schemas.clinical_ai import (
    ClinicalAnalysisResponse,
    ClinicalSynthesisOutput,
    ExtractedStudyPayload,
    ExtractedStudyResult,
    EyeFindings,
    FailedStudy,
    StudyRef,
)

logger = logging.getLogger(__name__)

# Límites operativos y presupuestos de latencia (ver docs/designs/asistente_diagnostico_oftalmologico_ia.md)
MAX_STUDIES_PER_REQUEST = 4
MAX_PDF_BYTES = 10 * 1024 * 1024  # 10 MB (margen seguro bajo límite REST 20 MB post-base64)
MAX_PDF_PAGES = 10
MAX_CONCURRENT_EXTRACTIONS = 4

DOWNLOAD_CONTEXT_TIMEOUT_S = 3.0
STAGE1_TIMEOUT_S = 7.0
STAGE2_TIMEOUT_S = 6.0
STAGE2_FALLBACK_TIMEOUT_S = 3.0
GLOBAL_TIMEOUT_S = 19.0

DEFAULT_EXTRACTION_MODEL = "gemini-3.5-flash"
DEFAULT_REASONING_MODEL = "gemini-2.5-pro"

# Patrones para detectar inversión de lateralidad OD/OI en etiquetas literales
_OI_LABEL_RE = re.compile(r"\b(oi|os|o\.?i\.?|o\.?s\.?|izquierdo|izq|left|le)\b", re.IGNORECASE)
_OD_LABEL_RE = re.compile(r"\b(od|o\.?d\.?|derecho|der|right|re)\b", re.IGNORECASE)

# Allowlist estricta sin PII para enviar contexto de HistoriaOftalmoService a Etapa 2
_ALLOWED_HISTORIA_FIELDS = (
    "antecedentes_oculares",
    "antecedentes_generales",
    "medicacion_habitual",
    "alergias",
    "cirugias_previas",
)


class ClinicalAiError(Exception):
    """Error base del servicio de IA clínica."""


class PdfTooLargeError(ClinicalAiError):
    """El PDF supera el límite inline permitido (HTTP 413)."""


class PdfInvalidError(ClinicalAiError):
    """El PDF es inválido o supera el máximo de páginas (HTTP 422)."""


class QuotaExhaustedError(ClinicalAiError):
    """La API de Gemini devolvió 429 ResourceExhausted sin margen de fallback."""


def is_clinical_ai_enabled() -> bool:
    return os.getenv("CLINICAL_AI_ENABLED", "false").strip().lower() in {"1", "true", "yes", "on"}


def is_vertex_guardrail_blocked() -> bool:
    """
    Guardrail fail-closed: en producción solo se permite operar con Vertex AI habilitado
    (GOOGLE_GENAI_USE_VERTEXAI=true), evitando envíos de datos reales a AI Studio.
    """
    env = os.getenv("ENVIRONMENT", os.getenv("RAILWAY_ENVIRONMENT", "development")).strip().lower()
    is_prod = env in {"prod", "production"}
    use_vertex = os.getenv("GOOGLE_GENAI_USE_VERTEXAI", "false").strip().lower() in {"1", "true", "yes", "on"}
    return is_prod and not use_vertex


def get_extraction_model_name() -> str:
    return os.getenv("GEMINI_EXTRACTION_MODEL", DEFAULT_EXTRACTION_MODEL).strip() or DEFAULT_EXTRACTION_MODEL


def get_reasoning_model_name() -> str:
    return os.getenv("GEMINI_REASONING_MODEL", DEFAULT_REASONING_MODEL).strip() or DEFAULT_REASONING_MODEL


def get_genai_client() -> genai.Client:
    """
    Inicializa el cliente nativo del SDK `google-genai`.
    - En desarrollo/modelado usa `GEMINI_API_KEY` (AI Studio).
    - En producción conmuta nativamente mediante `GOOGLE_GENAI_USE_VERTEXAI=true`,
      `GOOGLE_CLOUD_PROJECT` y `GOOGLE_CLOUD_LOCATION`.
    """
    use_vertex = os.getenv("GOOGLE_GENAI_USE_VERTEXAI", "false").strip().lower() in {"1", "true", "yes", "on"}
    if use_vertex:
        return genai.Client()
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise ClinicalAiError("Cliente Gemini no configurado. Verifique GEMINI_API_KEY o GOOGLE_GENAI_USE_VERTEXAI.")
    return genai.Client(api_key=api_key)


def _is_quota_error(err: Exception) -> bool:
    msg = str(err).lower()
    return "429" in msg or "resource_exhausted" in msg or "resourceexhausted" in msg or "quota" in msg


def _calcular_edad(fecha_nacimiento: Optional[str]) -> Optional[int]:
    if not fecha_nacimiento:
        return None
    try:
        from datetime import date

        raw = str(fecha_nacimiento).strip()[:10]
        parts = raw.split("-")
        if len(parts) != 3:
            return None
        year, month, day = int(parts[0]), int(parts[1]), int(parts[2])
        today = date.today()
        return today.year - year - ((today.month, today.day) < (month, day))
    except Exception:
        return None


def extract_non_pii_context(hc_data: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Aplica una allowlist estricta sin identificadores directos (nombre, DNI, teléfono, email)
    ni texto libre de evoluciones previas.
    """
    if not hc_data or not isinstance(hc_data, dict):
        return {}

    paciente = hc_data.get("paciente") or {}
    historia = hc_data.get("historia") or {}

    context: Dict[str, Any] = {}
    edad = paciente.get("edad")
    if edad is None:
        edad = _calcular_edad(paciente.get("fecha_nacimiento"))
    if edad is not None:
        context["edad"] = edad

    sexo = paciente.get("sexo") or paciente.get("genero")
    if sexo:
        context["sexo"] = sexo

    for field in _ALLOWED_HISTORIA_FIELDS:
        val = historia.get(field)
        if val:
            context[field] = val

    return context


def validate_pdf_bytes(pdf_bytes: bytes) -> int:
    """
    Valida que el PDF cumpla con el tamaño inline (<= 10 MB) y el máximo de páginas (<= 10).
    Retorna la cantidad de páginas.
    """
    if not pdf_bytes:
        raise PdfInvalidError("El archivo PDF está vacío.")
    if len(pdf_bytes) > MAX_PDF_BYTES:
        raise PdfTooLargeError(
            f"El PDF supera el límite máximo inline de {MAX_PDF_BYTES // (1024 * 1024)} MB."
        )
    if not pdf_bytes.lstrip().startswith(b"%PDF"):
        raise PdfInvalidError("El archivo seleccionado no es un PDF válido.")
    try:
        reader = PdfReader(io.BytesIO(pdf_bytes))
        num_pages = len(reader.pages)
    except Exception as err:
        raise PdfInvalidError(f"No se pudo leer la estructura del PDF: {type(err).__name__}") from err

    if num_pages < 1:
        raise PdfInvalidError("El PDF no contiene páginas.")
    if num_pages > MAX_PDF_PAGES:
        raise PdfInvalidError(
            f"El PDF tiene {num_pages} páginas; el máximo permitido es {MAX_PDF_PAGES}."
        )
    return num_pages


def apply_laterality_consistency_check(result: ExtractedStudyResult) -> ExtractedStudyResult:
    """
    Regla determinista post-extracción: si `raw_laterality_label_detected` contradice
    el ojo asignado (`od` vs `oi`), conserva el valor pero marca `legible=False`,
    `laterality_mismatch=True` y añade una advertencia en `legibility_warnings`.
    """
    warnings = list(result.legibility_warnings)

    for metric in result.od.metrics:
        label = (metric.raw_laterality_label_detected or "").strip()
        if label and _OI_LABEL_RE.search(label) and not _OD_LABEL_RE.search(label):
            metric.legible = False
            metric.laterality_mismatch = True
            warnings.append(
                f"Posible inversión de lateralidad en OD (pág. {metric.page}): "
                f"etiqueta literal '{label}' en métrica '{metric.name}'."
            )

    for metric in result.oi.metrics:
        label = (metric.raw_laterality_label_detected or "").strip()
        if label and _OD_LABEL_RE.search(label) and not _OI_LABEL_RE.search(label):
            metric.legible = False
            metric.laterality_mismatch = True
            warnings.append(
                f"Posible inversión de lateralidad en OI (pág. {metric.page}): "
                f"etiqueta literal '{label}' en métrica '{metric.name}'."
            )

    result.legibility_warnings = warnings
    return result


def _build_extraction_prompt(study_type: str) -> str:
    return (
        "Extrae de forma fiel las métricas numéricas y hallazgos tabulares de este estudio oftalmológico en PDF "
        f"(tipo indicado: {study_type}; si es 'auto', identifícalo entre 'pentacam', 'oct' o 'specular_microscopy').\n"
        "Reglas estrictas:\n"
        "1. Separa estrictamente ojo derecho ('od') y ojo izquierdo ('oi').\n"
        "2. Si un ojo no aparece en el reporte, establece su status en 'no_informado' y metrics=[]. Nunca dupliques valores.\n"
        "3. Para cada métrica incluye el número de página (base 1), la unidad y la etiqueta literal de lateralidad leída en la imagen (`raw_laterality_label_detected`, ej. 'OD', 'OS', 'OI', 'RE', 'LE').\n"
        "4. Si un valor, signo negativo o eje es borroso o ambiguo, marca `legible=false` y describe el motivo en `legibility_warnings`.\n"
        "5. No incluyas nombre, DNI, fecha de nacimiento ni datos personales del paciente."
    )


def _build_reasoning_prompt(
    extracted_studies: List[ExtractedStudyResult],
    failed_studies: List[FailedStudy],
    clinical_context: Dict[str, Any],
    consulta_notes: Optional[str],
) -> str:
    # Marcar métricas con mismatch o ilegibles para que Etapa 2 no base conclusiones en ellas
    sanitized_studies = [s.model_dump() for s in extracted_studies]
    failed_payload = [f.model_dump() for f in failed_studies]

    parts = [
        "Actúa como asistente de soporte a la decisión clínica oftalmológica para un médico especialista.",
        "Analiza únicamente los datos verificables provistos abajo y redacta sugerencias editables.",
        "REGLAS:\n"
        "- No bases conclusiones firmes en métricas con `legible=false` o `laterality_mismatch=true`; menciona que requieren verificación directa en el PDF.\n"
        "- Si hay estudios en `failed_studies`, indica explícitamente que la evaluación es parcial.\n"
        "- No emitas un diagnóstico definitivo ni afirmes que reemplaza la evaluación clínica.\n"
        "- Responde en español clínico conciso.",
        f"\nCONTEXTO CLÍNICO (sin PII):\n{json.dumps(clinical_context, ensure_ascii=False)}",
    ]
    if consulta_notes and consulta_notes.strip():
        parts.append(f"\nNOTA BREVE DE CONSULTA (ingresada por el médico):\n{consulta_notes.strip()[:1000]}")
    parts.append(f"\nESTUDIOS EXTRAÍDOS (OD/OI):\n{json.dumps(sanitized_studies, ensure_ascii=False)}")
    if failed_payload:
        parts.append(f"\nESTUDIOS NO PROCESADOS:\n{json.dumps(failed_payload, ensure_ascii=False)}")
    return "\n".join(parts)


def _parse_json_model(response: Any, model_cls: Any) -> Any:
    parsed = getattr(response, "parsed", None)
    if isinstance(parsed, model_cls):
        return parsed
    text = (getattr(response, "text", None) or "").strip()
    if not text:
        raise ClinicalAiError("Respuesta vacía del modelo Gemini.")
    return model_cls.model_validate_json(text)


async def extract_study_metrics(
    study: StudyRef,
    pdf_bytes: bytes,
    client: genai.Client,
    semaphore: asyncio.Semaphore,
    model_name: Optional[str] = None,
) -> ExtractedStudyResult:
    """Ejecuta Etapa 1 (extracción estructurada) sobre un único PDF."""
    model = model_name or get_extraction_model_name()
    prompt = _build_extraction_prompt(study.study_type)
    pdf_part = types.Part.from_bytes(data=pdf_bytes, mime_type="application/pdf")

    config = types.GenerateContentConfig(
        temperature=0.0,
        media_resolution=types.MediaResolution.MEDIA_RESOLUTION_HIGH,
        response_mime_type="application/json",
        response_schema=ExtractedStudyPayload,
    )

    async with semaphore:
        response = await asyncio.wait_for(
            client.aio.models.generate_content(
                model=model,
                contents=[pdf_part, prompt],
                config=config,
            ),
            timeout=STAGE1_TIMEOUT_S,
        )

    payload: ExtractedStudyPayload = _parse_json_model(response, ExtractedStudyPayload)
    result = ExtractedStudyResult(
        as_id=study.as_id,
        am_id=study.am_id,
        study_type=payload.study_type if study.study_type == "auto" else study.study_type,
        od=payload.od or EyeFindings(),
        oi=payload.oi or EyeFindings(),
        legibility_warnings=list(payload.legibility_warnings or []),
    )
    return apply_laterality_consistency_check(result)


async def _run_reasoning_call(
    client: genai.Client,
    model: str,
    prompt: str,
    timeout_s: float,
) -> ClinicalSynthesisOutput:
    config = types.GenerateContentConfig(
        temperature=0.2,
        response_mime_type="application/json",
        response_schema=ClinicalSynthesisOutput,
    )
    response = await asyncio.wait_for(
        client.aio.models.generate_content(
            model=model,
            contents=prompt,
            config=config,
        ),
        timeout=timeout_s,
    )
    return _parse_json_model(response, ClinicalSynthesisOutput)


async def _download_single_study(
    study: StudyRef,
    download_fn: Callable[[int, int], Tuple[bytes, str, str]],
) -> Tuple[StudyRef, Optional[bytes], Optional[FailedStudy]]:
    try:
        content, _content_type, _filename = await asyncio.wait_for(
            asyncio.to_thread(download_fn, study.as_id, study.am_id),
            timeout=DOWNLOAD_CONTEXT_TIMEOUT_S,
        )
        validate_pdf_bytes(content)
        return study, content, None
    except PdfTooLargeError as err:
        return study, None, FailedStudy(as_id=study.as_id, am_id=study.am_id, stage="validation", reason=str(err))
    except PdfInvalidError as err:
        return study, None, FailedStudy(as_id=study.as_id, am_id=study.am_id, stage="validation", reason=str(err))
    except asyncio.TimeoutError:
        return study, None, FailedStudy(as_id=study.as_id, am_id=study.am_id, stage="download", reason="Timeout descargando PDF desde Geclisa.")
    except Exception as err:
        logger.warning(f"[ClinicalAI] Error descargando estudio as_id={study.as_id}: {type(err).__name__}")
        return study, None, FailedStudy(as_id=study.as_id, am_id=study.am_id, stage="download", reason="No se pudo descargar el PDF desde Geclisa.")


async def analyze_studies(
    paciente_id: str,
    studies: List[StudyRef],
    consulta_notes: Optional[str] = None,
    *,
    client: Optional[genai.Client] = None,
    download_fn: Optional[Callable[[int, int], Tuple[bytes, str, str]]] = None,
    get_historia_fn: Optional[Callable[[str], Dict[str, Any]]] = None,
) -> ClinicalAnalysisResponse:
    """
    Orquesta el pipeline de 2 etapas bajo `asyncio.timeout(19)`:
    1. Descarga de PDFs + lectura HCE en paralelo (`<= 3 s`).
    2. Etapa 1: extracción paralela por PDF (`<= 7 s`, semáforo global de 4).
    3. Etapa 2: razonamiento en texto puro (`<= 6 s`) con fallback a Flash (`<= 3 s`).
    """
    if len(studies) > MAX_STUDIES_PER_REQUEST:
        raise PdfInvalidError(f"Máximo {MAX_STUDIES_PER_REQUEST} estudios por análisis.")

    extraction_model = get_extraction_model_name()
    reasoning_model = get_reasoning_model_name()
    genai_client = client or get_genai_client()

    if download_fn is None:
        from app.services.geclisa_client import GeclisaClient

        geclisa = GeclisaClient()
        download_fn = geclisa.descargar_archivo_historia_clinica

    if get_historia_fn is None:
        from app.services.historia_oftalmo_service import HistoriaOftalmoService

        get_historia_fn = HistoriaOftalmoService.get_or_create_historia

    semaphore = asyncio.Semaphore(MAX_CONCURRENT_EXTRACTIONS)

    async def _fetch_hce() -> Dict[str, Any]:
        try:
            hc_data = await asyncio.wait_for(
                asyncio.to_thread(get_historia_fn, paciente_id),
                timeout=DOWNLOAD_CONTEXT_TIMEOUT_S,
            )
            return extract_non_pii_context(hc_data)
        except Exception as err:
            logger.warning(f"[ClinicalAI] Degradando sin contexto HCE: {type(err).__name__}")
            return {}

    async with asyncio.timeout(GLOBAL_TIMEOUT_S):
        # Fase 0: Descargas + lectura HCE en paralelo
        download_tasks = [_download_single_study(s, download_fn) for s in studies]
        hce_task = _fetch_hce()
        download_results, clinical_context = await asyncio.gather(
            asyncio.gather(*download_tasks),
            hce_task,
        )

        valid_inputs: List[Tuple[StudyRef, bytes]] = []
        failed_studies: List[FailedStudy] = []
        for study_ref, pdf_bytes, fail in download_results:
            if fail is not None or pdf_bytes is None:
                if fail is not None:
                    failed_studies.append(fail)
            else:
                valid_inputs.append((study_ref, pdf_bytes))

        # Si todos fallaron en descarga/validación, omitir Etapa 2
        extracted_studies: List[ExtractedStudyResult] = []
        quota_error_seen = False

        if valid_inputs:
            stage1_results = await asyncio.gather(
                *(
                    extract_study_metrics(s, pdf_bytes, genai_client, semaphore, model_name=extraction_model)
                    for s, pdf_bytes in valid_inputs
                ),
                return_exceptions=True,
            )
            for (study_ref, _pdf_bytes), outcome in zip(valid_inputs, stage1_results):
                if isinstance(outcome, ExtractedStudyResult):
                    extracted_studies.append(outcome)
                elif isinstance(outcome, asyncio.TimeoutError):
                    failed_studies.append(
                        FailedStudy(
                            as_id=study_ref.as_id,
                            am_id=study_ref.am_id,
                            stage="extraction",
                            reason="Timeout en extracción de métricas.",
                        )
                    )
                else:
                    if isinstance(outcome, Exception) and _is_quota_error(outcome):
                        quota_error_seen = True
                    logger.warning(
                        f"[ClinicalAI] Error en Etapa 1 as_id={study_ref.as_id}: {type(outcome).__name__}"
                    )
                    failed_studies.append(
                        FailedStudy(
                            as_id=study_ref.as_id,
                            am_id=study_ref.am_id,
                            stage="extraction",
                            reason="No se pudieron extraer métricas del PDF.",
                        )
                    )

        if not extracted_studies:
            if quota_error_seen:
                raise QuotaExhaustedError("Cuota de Gemini agotada (429).")
            return ClinicalAnalysisResponse(
                extracted_studies=[],
                failed_studies=failed_studies,
                differential_diagnoses=[],
                therapeutic_approaches=[],
                draft_evolution="",
                draft_conclusions="",
                model_used_extraction=extraction_model,
                model_used_reasoning=reasoning_model,
                degraded_fallback=False,
                reasoning_error="Sin métricas extraídas para razonar.",
            )

        # Etapa 2: Razonamiento en texto puro con fallback a Flash
        prompt = _build_reasoning_prompt(
            extracted_studies=extracted_studies,
            failed_studies=failed_studies,
            clinical_context=clinical_context,
            consulta_notes=consulta_notes,
        )

        degraded_fallback = False
        used_reasoning_model = reasoning_model
        reasoning_error: Optional[str] = None
        synthesis = ClinicalSynthesisOutput()

        try:
            synthesis = await _run_reasoning_call(
                genai_client, reasoning_model, prompt, STAGE2_TIMEOUT_S
            )
        except Exception as primary_err:
            logger.warning(
                f"[ClinicalAI] Fallback en Etapa 2 por {type(primary_err).__name__}"
            )
            degraded_fallback = True
            used_reasoning_model = extraction_model
            try:
                synthesis = await _run_reasoning_call(
                    genai_client, extraction_model, prompt, STAGE2_FALLBACK_TIMEOUT_S
                )
            except Exception as fallback_err:
                if _is_quota_error(fallback_err) or _is_quota_error(primary_err):
                    raise QuotaExhaustedError("Cuota de Gemini agotada en razonamiento (429).") from fallback_err
                logger.warning(
                    f"[ClinicalAI] Fallo en fallback de Etapa 2: {type(fallback_err).__name__}"
                )
                reasoning_error = "No se pudo completar la síntesis clínica dentro del tiempo límite."

        return ClinicalAnalysisResponse(
            extracted_studies=extracted_studies,
            failed_studies=failed_studies,
            differential_diagnoses=synthesis.differential_diagnoses,
            therapeutic_approaches=synthesis.therapeutic_approaches,
            draft_evolution=synthesis.draft_evolution,
            draft_conclusions=synthesis.draft_conclusions,
            model_used_extraction=extraction_model,
            model_used_reasoning=used_reasoning_model,
            degraded_fallback=degraded_fallback,
            reasoning_error=reasoning_error,
        )
