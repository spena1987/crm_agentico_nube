import asyncio
import logging
from typing import Iterable, List, Optional, Set

from fastapi import APIRouter, HTTPException, Query, Request

from app.auth import resolve_authenticated_physician
from app.schemas.clinical_ai import (
    ClinicalAiJobCreateResponse,
    ClinicalAiJobStatusResponse,
    ClinicalAnalysisRequest,
    ClinicalAnalysisResponse,
    ClinicalStudyAnalysisDetail,
    ClinicalStudyAnalysisPatchRequest,
    ClinicalStudyAnalysisSummary,
    ClinicalStudyVerifyRequest,
    VerifiedMetricItem,
)
from app.services.clinical_study_persistence import (
    delete_draft_analysis,
    get_analysis_detail,
    list_patient_analyses,
    list_verified_metrics,
    patch_analysis,
    verify_analysis,
)
from app.services.clinical_ai_service import (
    ClinicalAiError,
    PdfInvalidError,
    PdfTooLargeError,
    QuotaExhaustedError,
    acquire_clinical_ai_slot,
    analyze_studies,
    cancel_clinical_ai_job,
    create_clinical_ai_job,
    ensure_clinical_ai_redis_ready,
    get_clinical_ai_job_for_physician,
    is_clinical_ai_enabled,
    is_vertex_guardrail_blocked,
    register_active_job_task,
    release_clinical_ai_slot,
    run_clinical_ai_job,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/clinical-ai", tags=["Clinical AI"])


def _extract_as_ids_from_geclisa_list(items: Iterable[dict]) -> Set[int]:
    ids: Set[int] = set()
    for item in items or []:
        if not isinstance(item, dict):
            continue
        raw = item.get("asId") or item.get("as_id") or item.get("id")
        if raw is not None:
            try:
                ids.add(int(raw))
            except (TypeError, ValueError):
                continue
    return ids


async def _verify_studies_ownership(paciente_id: str, as_ids: Set[int]) -> None:
    """
    Valida que todos los `as_id` solicitados pertenezcan al `paciente_id` (prevención de IDOR).
    Consulta `geclisa_client.listar_archivos_historia_clinica(ficha_id)` y/o `estudios_oftalmo.geclisa_as_id`.
    """
    if not as_ids:
        return

    allowed_ids: Set[int] = set()

    try:
        from app.db import supabase

        p_res = await asyncio.to_thread(
            lambda: supabase.table("pacientes").select("geclisa_ficha_id").eq("id", paciente_id).limit(1).execute()
        )
        ficha_id = (p_res.data[0].get("geclisa_ficha_id") if p_res.data else None)

        if ficha_id:
            from app.services.geclisa_client import geclisa_client

            archivos = await asyncio.to_thread(geclisa_client.listar_archivos_historia_clinica, int(ficha_id))
            allowed_ids.update(_extract_as_ids_from_geclisa_list(archivos))

        est_res = await asyncio.to_thread(
            lambda: supabase.table("estudios_oftalmo").select("geclisa_as_id").eq("paciente_id", paciente_id).execute()
        )
        for row in est_res.data or []:
            raw = row.get("geclisa_as_id")
            if raw is not None:
                try:
                    allowed_ids.add(int(raw))
                except (TypeError, ValueError):
                    continue
    except Exception as err:
        logger.warning(f"[ClinicalAI] Error verificando pertenencia IDOR: {type(err).__name__}")
        raise HTTPException(status_code=503, detail="No se pudo verificar la pertenencia de los estudios.")

    if not as_ids.issubset(allowed_ids):
        raise HTTPException(
            status_code=403,
            detail="Uno o más estudios no pertenecen al paciente indicado.",
        )


@router.post("/analyze", response_model=ClinicalAnalysisResponse)
async def analyze_clinical_studies(
    payload: ClinicalAnalysisRequest,
    request: Request,
) -> ClinicalAnalysisResponse:
    if not is_clinical_ai_enabled():
        raise HTTPException(
            status_code=503,
            detail="El asistente de IA clínica no está habilitado.",
        )

    if is_vertex_guardrail_blocked():
        logger.error(
            "[ClinicalAI] Bloqueado fail-closed: ENVIRONMENT=production sin GOOGLE_GENAI_USE_VERTEXAI=true."
        )
        raise HTTPException(
            status_code=503,
            detail="Configuración de proveedor IA no autorizada para entorno productivo.",
        )

    resolve_authenticated_physician(
        request,
        allowed_permissions=[
            ("historias_clinicas", "editar"),
            ("historias-clinicas", "editar"),
            ("prescripciones", "firmar_emitir"),
        ],
    )

    requested_as_ids = {s.as_id for s in payload.studies}
    await _verify_studies_ownership(payload.paciente_id, requested_as_ids)

    try:
        return await analyze_studies(
            paciente_id=payload.paciente_id,
            studies=payload.studies,
            consulta_notes=payload.consulta_notes,
        )
    except PdfTooLargeError as err:
        raise HTTPException(status_code=413, detail=str(err))
    except PdfInvalidError as err:
        raise HTTPException(status_code=422, detail=str(err))
    except QuotaExhaustedError as err:
        raise HTTPException(
            status_code=429,
            detail=str(err),
            headers={"Retry-After": "30"},
        )
    except asyncio.TimeoutError:
        raise HTTPException(
            status_code=504,
            detail="El análisis excedió el tiempo máximo permitido.",
        )
    except ClinicalAiError as err:
        raise HTTPException(status_code=502, detail=str(err))


def _ensure_clinical_ai_preconditions() -> None:
    if not is_clinical_ai_enabled():
        raise HTTPException(
            status_code=503,
            detail="El asistente de IA clínica no está habilitado.",
        )
    if is_vertex_guardrail_blocked():
        logger.error(
            "[ClinicalAI] Bloqueado fail-closed: ENVIRONMENT=production sin GOOGLE_GENAI_USE_VERTEXAI=true."
        )
        raise HTTPException(
            status_code=503,
            detail="Configuración de proveedor IA no autorizada para entorno productivo.",
        )


def _resolve_clinical_ai_physician(request: Request):
    return resolve_authenticated_physician(
        request,
        allowed_permissions=[
            ("historias_clinicas", "editar"),
            ("historias-clinicas", "editar"),
            ("prescripciones", "firmar_emitir"),
        ],
    )


async def _verify_consulta_patient_binding(paciente_id: str, consulta_id: str) -> None:
    try:
        from app.db import supabase

        res = await asyncio.to_thread(
            lambda: supabase.table("consultas_oftalmo")
            .select("id, paciente_id")
            .eq("id", consulta_id)
            .limit(1)
            .execute()
        )
        row = res.data[0] if res.data else None
        if not row or str(row.get("paciente_id")) != str(paciente_id):
            raise HTTPException(status_code=403, detail="La consulta no pertenece al paciente indicado.")
    except HTTPException:
        raise
    except Exception as err:
        logger.warning(f"[ClinicalAI] Error validando consulta_id={consulta_id}: {type(err).__name__}")
        raise HTTPException(status_code=503, detail="No se pudo verificar la consulta indicada.")


@router.post("/jobs", response_model=ClinicalAiJobCreateResponse, status_code=202)
async def create_clinical_ai_analysis_job(
    payload: ClinicalAnalysisRequest,
    request: Request,
) -> ClinicalAiJobCreateResponse:
    _ensure_clinical_ai_preconditions()
    ensure_clinical_ai_redis_ready()

    physician = _resolve_clinical_ai_physician(request)
    requested_as_ids = {s.as_id for s in payload.studies}
    await _verify_studies_ownership(payload.paciente_id, requested_as_ids)
    if payload.consulta_id:
        await _verify_consulta_patient_binding(payload.paciente_id, payload.consulta_id)

    await acquire_clinical_ai_slot()
    try:
        record = await create_clinical_ai_job(
            owner_physician_id=physician.usuario_perfil_id,
            paciente_id=payload.paciente_id,
            consulta_id=payload.consulta_id,
            total_studies=len(payload.studies),
        )
        task = asyncio.create_task(
            run_clinical_ai_job(
                record,
                payload.studies,
                consulta_notes=payload.consulta_notes,
            )
        )
        register_active_job_task(record.job_id, task)
    except Exception:
        release_clinical_ai_slot()
        raise

    return ClinicalAiJobCreateResponse(
        job_id=record.job_id,
        status=record.status,
        paciente_id=record.paciente_id,
        consulta_id=record.consulta_id,
    )


@router.get("/jobs/{job_id}", response_model=ClinicalAiJobStatusResponse)
async def get_clinical_ai_analysis_job(
    job_id: str,
    request: Request,
) -> ClinicalAiJobStatusResponse:
    _ensure_clinical_ai_preconditions()
    physician = _resolve_clinical_ai_physician(request)
    return await get_clinical_ai_job_for_physician(job_id, physician.usuario_perfil_id)


@router.delete("/jobs/{job_id}", response_model=ClinicalAiJobStatusResponse)
async def delete_clinical_ai_analysis_job(
    job_id: str,
    request: Request,
) -> ClinicalAiJobStatusResponse:
    _ensure_clinical_ai_preconditions()
    physician = _resolve_clinical_ai_physician(request)
    return await cancel_clinical_ai_job(job_id, physician.usuario_perfil_id)


# ====================================================================
# Endpoints de persistencia, edición y verificación médica (Fase 1)
# Nota: NO exigen CLINICAL_AI_ENABLED ni Vertex AI para que los datos
# ya persistidos sigan siendo legibles y verificables si se apaga IA.
# ====================================================================


async def _verify_patient_exists(paciente_id: str) -> None:
    try:
        from app.db import supabase

        res = await asyncio.to_thread(
            lambda: supabase.table("pacientes")
            .select("id")
            .eq("id", paciente_id)
            .limit(1)
            .execute()
        )
        if not res.data:
            raise HTTPException(status_code=404, detail="Paciente no encontrado.")
    except HTTPException:
        raise
    except Exception as err:
        logger.warning(f"[ClinicalAI] Error verificando paciente {paciente_id}: {type(err).__name__}")
        raise HTTPException(status_code=503, detail="No se pudo verificar el paciente indicado.")


@router.get("/patients/{paciente_id}/analyses", response_model=List[ClinicalStudyAnalysisSummary])
async def get_patient_study_analyses(
    paciente_id: str,
    request: Request,
) -> List[ClinicalStudyAnalysisSummary]:
    _resolve_clinical_ai_physician(request)
    await _verify_patient_exists(paciente_id)
    return await list_patient_analyses(paciente_id)


@router.get("/analyses/{analysis_id}", response_model=ClinicalStudyAnalysisDetail)
async def get_study_analysis_detail(
    analysis_id: str,
    request: Request,
) -> ClinicalStudyAnalysisDetail:
    _resolve_clinical_ai_physician(request)
    detail = await get_analysis_detail(analysis_id)
    await _verify_patient_exists(detail.paciente_id)
    return detail


@router.patch("/analyses/{analysis_id}", response_model=ClinicalStudyAnalysisDetail)
async def patch_study_analysis(
    analysis_id: str,
    payload: ClinicalStudyAnalysisPatchRequest,
    request: Request,
) -> ClinicalStudyAnalysisDetail:
    physician = _resolve_clinical_ai_physician(request)
    detail = await get_analysis_detail(analysis_id)
    await _verify_patient_exists(detail.paciente_id)
    return await patch_analysis(analysis_id, payload, physician.usuario_perfil_id)


@router.delete("/analyses/{analysis_id}")
async def delete_study_analysis_draft(
    analysis_id: str,
    request: Request,
):
    _resolve_clinical_ai_physician(request)
    detail = await get_analysis_detail(analysis_id)
    await _verify_patient_exists(detail.paciente_id)
    return await delete_draft_analysis(analysis_id)


@router.post("/analyses/{analysis_id}/verify", response_model=ClinicalStudyAnalysisDetail)
async def verify_study_analysis(
    analysis_id: str,
    payload: ClinicalStudyVerifyRequest,
    request: Request,
) -> ClinicalStudyAnalysisDetail:
    physician = _resolve_clinical_ai_physician(request)
    detail = await get_analysis_detail(analysis_id)
    await _verify_patient_exists(detail.paciente_id)
    return await verify_analysis(analysis_id, payload, physician.usuario_perfil_id)


@router.get("/patients/{paciente_id}/verified-metrics", response_model=List[VerifiedMetricItem])
async def get_patient_verified_metrics(
    paciente_id: str,
    request: Request,
    study_type: Optional[str] = Query(default=None),
    metric_codes: Optional[str] = Query(default=None, description="Lista separada por comas"),
    latest_only: bool = Query(default=False),
    exclude_unmapped: bool = Query(default=False),
    limit: int = Query(default=200, ge=1, le=1000),
) -> List[VerifiedMetricItem]:
    _resolve_clinical_ai_physician(request)
    await _verify_patient_exists(paciente_id)
    parsed_codes = (
        [c.strip().lower() for c in metric_codes.split(",") if c.strip()]
        if metric_codes
        else None
    )
    return await list_verified_metrics(
        paciente_id,
        study_type=study_type,
        metric_codes=parsed_codes,
        latest_only=latest_only,
        exclude_unmapped=exclude_unmapped,
        limit=limit,
    )
