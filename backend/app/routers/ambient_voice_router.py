from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Request, Response

from app.auth import resolve_authenticated_physician
from app.schemas.ambient_voice import VoiceJobAcceptedResponse, VoiceJobResponse
from app.services.ambient_voice_service import (
    acquire_worker_slot,
    cancel_session_for_physician,
    create_or_reuse_job,
    ensure_redis_ready_if_required,
    get_job_for_physician,
    is_voice_ai_enabled,
    is_voice_guardrail_blocked,
    parse_ambient_voice_multipart,
    release_worker_slot,
    spawn_voice_job_task,
)

router = APIRouter(prefix="/api/clinical-ai/voice", tags=["Clinical AI Voice"])

ALLOWED_VOICE_PERMISSIONS = [
    ("historias_clinicas", "editar"),
    ("historias-clinicas", "editar"),
    ("prescripciones", "firmar_emitir"),
]


def _check_feature_and_guardrails() -> None:
    if not is_voice_ai_enabled():
        raise HTTPException(
            status_code=503,
            detail="El asistente de grabación ambiental está deshabilitado (CLINICAL_VOICE_AI_ENABLED=false).",
        )
    if is_voice_guardrail_blocked():
        raise HTTPException(
            status_code=503,
            detail="Guardrail de privacidad activo: en producción requiere GOOGLE_GENAI_USE_VERTEXAI=true.",
        )
    ensure_redis_ready_if_required()


def _validate_consulta_ownership_and_lock(paciente_id: str, consulta_id: str) -> None:
    """
    Valida que (paciente_id, consulta_id) exista y pertenezca al mismo paciente (403 si no),
    y que la consulta no esté bloqueada definitivamente (409 si AMENDED o SIGNED fuera de gracia).
    """
    from app.db import supabase

    if not supabase:
        raise HTTPException(status_code=500, detail="Base de datos no disponible.")

    res = (
        supabase.table("consultas_oftalmo")
        .select("id, paciente_id, estado_legal, grace_until")
        .eq("id", consulta_id)
        .eq("paciente_id", paciente_id)
        .limit(1)
        .execute()
    )
    if not res.data:
        raise HTTPException(
            status_code=403,
            detail="La consulta indicada no pertenece al paciente o no existe.",
        )

    row = res.data[0]
    estado_legal = str(row.get("estado_legal") or "DRAFT").strip().upper()
    if estado_legal == "AMENDED":
        raise HTTPException(
            status_code=409,
            detail="La consulta tiene enmiendas y está bloqueada para modificaciones automáticas.",
        )
    if estado_legal == "SIGNED":
        grace_until_raw = row.get("grace_until")
        if not grace_until_raw:
            raise HTTPException(
                status_code=409,
                detail="La consulta está firmada definitivamente y no admite borradores.",
            )
        try:
            grace_dt = datetime.fromisoformat(str(grace_until_raw).replace("Z", "+00:00"))
            if grace_dt.tzinfo is None:
                grace_dt = grace_dt.replace(tzinfo=timezone.utc)
        except Exception:
            raise HTTPException(
                status_code=409,
                detail="La ventana de gracia de la consulta firmada es inválida.",
            )
        if datetime.now(timezone.utc) >= grace_dt:
            raise HTTPException(
                status_code=409,
                detail="La consulta firmada ya superó su ventana de gracia.",
            )


@router.post(
    "/sessions/{session_id}/process",
    response_model=VoiceJobAcceptedResponse,
    status_code=202,
)
async def process_ambient_voice_session(session_id: str, request: Request):
    _check_feature_and_guardrails()
    physician = resolve_authenticated_physician(
        request, allowed_permissions=ALLOWED_VOICE_PERMISSIONS
    )

    # Backpressure fail-fast antes de leer el multipart
    await acquire_worker_slot()
    slot_transferred = False
    try:
        parsed = await parse_ambient_voice_multipart(request)
        _validate_consulta_ownership_and_lock(parsed.paciente_id, parsed.consulta_id)

        accepted, should_spawn = create_or_reuse_job(
            session_id=session_id,
            paciente_id=parsed.paciente_id,
            consulta_id=parsed.consulta_id,
            owner_physician_id=physician.usuario_perfil_id,
        )

        if should_spawn:
            spawn_voice_job_task(
                job_id=accepted.job_id,
                paciente_id=parsed.paciente_id,
                segments=parsed.segments,
                segments_meta=parsed.segments_meta,
                total_audio_bytes=parsed.total_audio_bytes,
            )
            slot_transferred = True
        else:
            parsed.segments.clear()

        return accepted
    finally:
        if not slot_transferred:
            release_worker_slot()


@router.get("/jobs/{job_id}", response_model=VoiceJobResponse)
async def get_ambient_voice_job(job_id: str, request: Request):
    _check_feature_and_guardrails()
    physician = resolve_authenticated_physician(
        request, allowed_permissions=ALLOWED_VOICE_PERMISSIONS
    )
    return get_job_for_physician(job_id, physician.usuario_perfil_id)


@router.delete("/sessions/{session_id}", status_code=204)
async def delete_ambient_voice_session(session_id: str, request: Request):
    _check_feature_and_guardrails()
    physician = resolve_authenticated_physician(
        request, allowed_permissions=ALLOWED_VOICE_PERMISSIONS
    )
    cancel_session_for_physician(session_id, physician.usuario_perfil_id)
    return Response(status_code=204)
