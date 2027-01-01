import json
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.auth import PhysicianContext
from app.routers import ambient_voice_router as router_mod
from app.schemas.ambient_voice import VoiceJobAcceptedResponse, VoiceJobResponse

VALID_WEBM = b"\x1a\x45\xdf\xa3" + b"\x00" * 64


def _make_app() -> FastAPI:
    app = FastAPI()
    app.include_router(router_mod.router)
    return app


def _doc(uid: str = "doc-1") -> PhysicianContext:
    return PhysicianContext(
        usuario_perfil_id=uid,
        nombre_completo="Dr. Prueba",
        rol_codigo="medico",
        prestador_id="prest-1",
        geclisa_pre_id=10,
        geclisa_username="drprueba",
        id_refeps="12345",
        sexo="M",
        esp_id_default=1,
        matricula="MP1234",
    )


def _mock_supabase_consulta(row=None):
    mock_sb = MagicMock()
    exec_res = MagicMock()
    exec_res.data = [row] if row else []
    (
        mock_sb.table.return_value.select.return_value.eq.return_value.eq.return_value.limit.return_value.execute.return_value
    ) = exec_res
    return mock_sb


@pytest.fixture
def client():
    return TestClient(_make_app())


def test_feature_flag_disabled_returns_503(client, monkeypatch):
    monkeypatch.setenv("CLINICAL_VOICE_AI_ENABLED", "false")
    r = client.get("/api/clinical-ai/voice/jobs/job-1")
    assert r.status_code == 503


def test_vertex_guardrail_blocks_prod_without_vertex(client, monkeypatch):
    monkeypatch.setenv("CLINICAL_VOICE_AI_ENABLED", "true")
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("GOOGLE_GENAI_USE_VERTEXAI", "false")
    r = client.get("/api/clinical-ai/voice/jobs/job-1")
    assert r.status_code == 503


def test_post_process_empty_segments_returns_422(client, monkeypatch):
    monkeypatch.setenv("CLINICAL_VOICE_AI_ENABLED", "true")
    monkeypatch.setenv("APP_ENV", "development")
    with patch.object(router_mod, "resolve_authenticated_physician", return_value=_doc()), patch.object(
        router_mod, "ensure_redis_ready_if_required"
    ):
        r = client.post(
            "/api/clinical-ai/voice/sessions/sess-1/process",
            data={
                "paciente_id": "pac-1",
                "consulta_id": "con-1",
                "segments_meta": "[]",
            },
        )
    assert r.status_code == 422


def test_post_process_invalid_magic_bytes_returns_415(client, monkeypatch):
    monkeypatch.setenv("CLINICAL_VOICE_AI_ENABLED", "true")
    monkeypatch.setenv("APP_ENV", "development")
    with patch.object(router_mod, "resolve_authenticated_physician", return_value=_doc()), patch.object(
        router_mod, "ensure_redis_ready_if_required"
    ):
        r = client.post(
            "/api/clinical-ai/voice/sessions/sess-1/process",
            data={
                "paciente_id": "pac-1",
                "consulta_id": "con-1",
                "segments_meta": json.dumps([{"seq": 0, "duration_ms": 1000, "paused_before_ms": 0}]),
            },
            files=[("segments", ("s0.webm", b"not-valid-webm-data", "audio/webm;codecs=opus"))],
        )
    assert r.status_code == 415


def test_post_process_too_large_returns_413(client, monkeypatch):
    monkeypatch.setenv("CLINICAL_VOICE_AI_ENABLED", "true")
    monkeypatch.setenv("APP_ENV", "development")
    big = b"\x1a\x45\xdf\xa3" + b"\x00" * (12 * 1024 * 1024 + 100)
    with patch.object(router_mod, "resolve_authenticated_physician", return_value=_doc()), patch.object(
        router_mod, "ensure_redis_ready_if_required"
    ):
        r = client.post(
            "/api/clinical-ai/voice/sessions/sess-1/process",
            data={
                "paciente_id": "pac-1",
                "consulta_id": "con-1",
                "segments_meta": json.dumps([{"seq": 0, "duration_ms": 1000, "paused_before_ms": 0}]),
            },
            files=[("segments", ("s0.webm", big, "audio/webm"))],
        )
    assert r.status_code == 413


def test_post_process_consulta_mismatch_returns_403(client, monkeypatch):
    monkeypatch.setenv("CLINICAL_VOICE_AI_ENABLED", "true")
    monkeypatch.setenv("APP_ENV", "development")
    mock_sb = _mock_supabase_consulta(row=None)
    with patch.object(router_mod, "resolve_authenticated_physician", return_value=_doc()), patch.object(
        router_mod, "ensure_redis_ready_if_required"
    ), patch("app.db.supabase", mock_sb):
        r = client.post(
            "/api/clinical-ai/voice/sessions/sess-1/process",
            data={
                "paciente_id": "pac-1",
                "consulta_id": "con-wrong",
                "segments_meta": json.dumps([{"seq": 0, "duration_ms": 1000, "paused_before_ms": 0}]),
            },
            files=[("segments", ("s0.webm", VALID_WEBM, "audio/webm"))],
        )
    assert r.status_code == 403


def test_post_process_locked_consulta_returns_409(client, monkeypatch):
    monkeypatch.setenv("CLINICAL_VOICE_AI_ENABLED", "true")
    monkeypatch.setenv("APP_ENV", "development")
    expired_grace = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    mock_sb = _mock_supabase_consulta(
        row={"id": "con-1", "paciente_id": "pac-1", "estado_legal": "SIGNED", "grace_until": expired_grace}
    )
    with patch.object(router_mod, "resolve_authenticated_physician", return_value=_doc()), patch.object(
        router_mod, "ensure_redis_ready_if_required"
    ), patch("app.db.supabase", mock_sb):
        r = client.post(
            "/api/clinical-ai/voice/sessions/sess-1/process",
            data={
                "paciente_id": "pac-1",
                "consulta_id": "con-1",
                "segments_meta": json.dumps([{"seq": 0, "duration_ms": 1000, "paused_before_ms": 0}]),
            },
            files=[("segments", ("s0.webm", VALID_WEBM, "audio/webm"))],
        )
    assert r.status_code == 409


def test_post_process_semaphore_full_returns_429(client, monkeypatch):
    monkeypatch.setenv("CLINICAL_VOICE_AI_ENABLED", "true")
    monkeypatch.setenv("APP_ENV", "development")
    from fastapi import HTTPException

    async def _raise_429():
        raise HTTPException(
            status_code=429,
            detail="Saturado",
            headers={"Retry-After": "10"},
        )

    with patch.object(router_mod, "resolve_authenticated_physician", return_value=_doc()), patch.object(
        router_mod, "ensure_redis_ready_if_required"
    ), patch.object(router_mod, "acquire_worker_slot", side_effect=_raise_429):
        r = client.post(
            "/api/clinical-ai/voice/sessions/sess-1/process",
            data={"paciente_id": "pac-1", "consulta_id": "con-1", "segments_meta": "[]"},
            files=[("segments", ("s0.webm", VALID_WEBM, "audio/webm"))],
        )
    assert r.status_code == 429
    assert r.headers.get("Retry-After") == "10"


def test_post_process_accepts_202_and_get_and_delete(client, monkeypatch):
    monkeypatch.setenv("CLINICAL_VOICE_AI_ENABLED", "true")
    monkeypatch.setenv("APP_ENV", "development")
    mock_sb = _mock_supabase_consulta(
        row={"id": "con-1", "paciente_id": "pac-1", "estado_legal": "DRAFT", "grace_until": None}
    )
    accepted = VoiceJobAcceptedResponse(job_id="job-1", session_id="sess-1", status="queued")
    job_resp = VoiceJobResponse(
        job_id="job-1",
        session_id="sess-1",
        paciente_id="pac-1",
        consulta_id="con-1",
        status="processing",
        error=None,
        draft=None,
    )

    with patch.object(router_mod, "resolve_authenticated_physician", return_value=_doc()) as mock_auth, patch.object(
        router_mod, "ensure_redis_ready_if_required"
    ), patch("app.db.supabase", mock_sb), patch.object(
        router_mod, "create_or_reuse_job", return_value=(accepted, True)
    ), patch.object(router_mod, "spawn_voice_job_task") as mock_spawn, patch.object(
        router_mod, "get_job_for_physician", return_value=job_resp
    ), patch.object(router_mod, "cancel_session_for_physician") as mock_cancel:
        r_post = client.post(
            "/api/clinical-ai/voice/sessions/sess-1/process",
            data={
                "paciente_id": "pac-1",
                "consulta_id": "con-1",
                "segments_meta": json.dumps([{"seq": 0, "duration_ms": 5000, "paused_before_ms": 0}]),
            },
            files=[("segments", ("s0.webm", VALID_WEBM, "audio/webm"))],
        )
        assert r_post.status_code == 202
        assert r_post.json()["job_id"] == "job-1"
        mock_spawn.assert_called_once()
        # Verifica allowed_permissions
        assert mock_auth.call_args.kwargs["allowed_permissions"] == router_mod.ALLOWED_VOICE_PERMISSIONS

        r_get = client.get("/api/clinical-ai/voice/jobs/job-1")
        assert r_get.status_code == 200
        assert r_get.json()["status"] == "processing"

        r_del = client.delete("/api/clinical-ai/voice/sessions/sess-1")
        assert r_del.status_code == 204
        mock_cancel.assert_called_once_with("sess-1", "doc-1")
