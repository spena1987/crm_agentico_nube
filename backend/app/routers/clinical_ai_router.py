import asyncio
import logging
from typing import Iterable, Set

from fastapi import APIRouter, HTTPException, Request

from app.auth import resolve_authenticated_physician
from app.schemas.clinical_ai import ClinicalAnalysisRequest, ClinicalAnalysisResponse
from app.services.clinical_ai_service import (
    ClinicalAiError,
    PdfInvalidError,
    PdfTooLargeError,
    QuotaExhaustedError,
    analyze_studies,
    is_clinical_ai_enabled,
    is_vertex_guardrail_blocked,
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
            from app.services.geclisa_client import GeclisaClient

            geclisa = GeclisaClient()
            archivos = await asyncio.to_thread(geclisa.listar_archivos_historia_clinica, int(ficha_id))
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
