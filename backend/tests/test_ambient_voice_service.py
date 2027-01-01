import asyncio
import json
import logging
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException

from app.schemas.ambient_voice import (
    AmbientVoiceDraft,
    AmbientVoiceDraftOutput,
    SegmentMeta,
    VoiceJobRecord,
)
from app.services import ambient_voice_service as svc

VALID_WEBM = b"\x1a\x45\xdf\xa3" + b"\x00" * 64
VALID_MP4 = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 64
VALID_OGG = b"OggS" + b"\x00" * 64


class FakeRedis:
    def __init__(self):
        self.data = {}
        self.ttls = {}

    def get(self, key):
        return self.data.get(key)

    def set(self, key, value, nx=False, ex=None):
        if nx and key in self.data:
            return False
        self.data[key] = value
        if ex is not None:
            self.ttls[key] = ex
        return True

    def delete(self, *keys):
        for k in keys:
            self.data.pop(k, None)
            self.ttls.pop(k, None)


def test_schemas_separation_output_vs_full_draft():
    out_fields = set(AmbientVoiceDraftOutput.model_fields.keys())
    full_fields = set(AmbientVoiceDraft.model_fields.keys())
    assert out_fields == {
        "draft_evolution",
        "suggested_dx_presuntivo",
        "differential_diagnoses",
        "detected_numeric_findings",
    }
    assert full_fields - out_fields == {
        "geclisa_context_available",
        "segments_count",
        "model_used",
        "ephemeral_cleanup_confirmed",
    }


def test_normalize_mime_and_magic_bytes():
    assert svc.normalize_audio_mime("audio/webm;codecs=opus") == "audio/webm"
    assert svc.normalize_audio_mime(" AUDIO/MP4 ; charset=utf-8 ") == "audio/mp4"
    assert svc.validate_audio_magic_bytes(VALID_WEBM, "audio/webm") is True
    assert svc.validate_audio_magic_bytes(VALID_MP4, "audio/mp4") is True
    assert svc.validate_audio_magic_bytes(VALID_OGG, "audio/ogg") is True
    assert svc.validate_audio_magic_bytes(b"not-audio-at-all", "audio/webm") is False
    assert svc.validate_audio_magic_bytes(VALID_OGG, "audio/mp4") is False


@pytest.mark.parametrize("var_name", ["APP_ENV", "ENVIRONMENT", "RAILWAY_ENVIRONMENT"])
def test_vertex_guardrail_and_redis_required_in_prod(monkeypatch, var_name):
    for k in ("APP_ENV", "ENVIRONMENT", "RAILWAY_ENVIRONMENT", "GOOGLE_GENAI_USE_VERTEXAI", "WEB_CONCURRENCY"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv(var_name, "production")
    assert svc.is_production_environment() is True
    assert svc.is_voice_guardrail_blocked() is True
    assert svc.is_redis_required() is True

    monkeypatch.setenv("GOOGLE_GENAI_USE_VERTEXAI", "true")
    assert svc.is_voice_guardrail_blocked() is False


def test_redis_required_in_multi_worker_dev(monkeypatch):
    for k in ("APP_ENV", "ENVIRONMENT", "RAILWAY_ENVIRONMENT", "WEB_CONCURRENCY"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("APP_ENV", "development")
    assert svc.is_redis_required() is False
    monkeypatch.setenv("WEB_CONCURRENCY", "2")
    assert svc.is_redis_required() is True


def test_missing_redis_raises_503_when_required(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    with patch.object(svc, "get_geclisa_redis_client", return_value=None):
        with pytest.raises(HTTPException) as exc:
            svc.ensure_redis_ready_if_required()
        assert exc.value.status_code == 503


def test_set_nx_idempotency_and_retry_after_failed():
    fake_redis = FakeRedis()
    with patch.object(svc, "get_geclisa_redis_client", return_value=fake_redis):
        acc1, spawn1 = svc.create_or_reuse_job(
            session_id="sess-1",
            paciente_id="pac-1",
            consulta_id="con-1",
            owner_physician_id="doc-1",
        )
        assert spawn1 is True
        # Re-envío mismo médico mientras está queued -> reutiliza job
        acc2, spawn2 = svc.create_or_reuse_job(
            session_id="sess-1",
            paciente_id="pac-1",
            consulta_id="con-1",
            owner_physician_id="doc-1",
        )
        assert spawn2 is False
        assert acc2.job_id == acc1.job_id

        # Otro médico -> 403
        with pytest.raises(HTTPException) as exc:
            svc.create_or_reuse_job(
                session_id="sess-1",
                paciente_id="pac-1",
                consulta_id="con-1",
                owner_physician_id="doc-2",
            )
        assert exc.value.status_code == 403

        # Marcar job como failed -> permite reintento con nuevo job_id
        rec = svc._load_job_record(acc1.job_id)
        rec.status = "failed"
        svc._save_job_record(rec)

        acc3, spawn3 = svc.create_or_reuse_job(
            session_id="sess-1",
            paciente_id="pac-1",
            consulta_id="con-1",
            owner_physician_id="doc-1",
        )
        assert spawn3 is True
        assert acc3.job_id != acc1.job_id


def test_lease_expiration_transitions_to_failed():
    fake_redis = FakeRedis()
    past = (datetime.now(timezone.utc) - timedelta(minutes=10)).isoformat()
    rec = VoiceJobRecord(
        job_id="job-exp",
        session_id="sess-exp",
        paciente_id="pac-1",
        consulta_id="con-1",
        owner_physician_id="doc-1",
        status="processing",
        error=None,
        draft=None,
        created_at=past,
        expires_at=past,
    )
    fake_redis.set(svc._job_key("job-exp"), rec.model_dump_json(), ex=7200)
    with patch.object(svc, "get_geclisa_redis_client", return_value=fake_redis):
        res = svc.get_job_for_physician("job-exp", "doc-1")
        assert res.status == "failed"
        assert res.error is not None

        with pytest.raises(HTTPException) as exc:
            svc.get_job_for_physician("job-exp", "doc-otro")
        assert exc.value.status_code == 403


def test_cross_worker_cancel_tombstone_prevents_completed_write():
    fake_redis = FakeRedis()
    with patch.object(svc, "get_geclisa_redis_client", return_value=fake_redis), patch.object(
        svc, "_redis_delete_keys", side_effect=lambda *keys: fake_redis.delete(*keys)
    ):
        acc, _ = svc.create_or_reuse_job(
            session_id="sess-cancel",
            paciente_id="pac-1",
            consulta_id="con-1",
            owner_physician_id="doc-1",
        )
        rec = svc._load_job_record(acc.job_id)
        rec.status = "processing"
        svc._save_job_record(rec)

        # Cancelar sesión
        svc.cancel_session_for_physician("sess-cancel", "doc-1")

        # Sesión eliminada, job conservado como tombstone 'cancelled' (TTL 600 s)
        assert svc._session_key("sess-cancel") not in fake_redis.data
        assert svc._job_key(acc.job_id) in fake_redis.data
        assert fake_redis.ttls[svc._job_key(acc.job_id)] == svc.CANCEL_TOMBSTONE_TTL_SECONDS
        cancelled_rec = svc._load_job_record(acc.job_id)
        assert cancelled_rec.status == "cancelled"

        # Worker intenta escribir completed -> rechazado por tombstone
        wrote = svc._transition_job_if_processing(
            acc.job_id,
            new_status="completed",
            draft=AmbientVoiceDraft(draft_evolution="No debe guardarse"),
        )
        assert wrote is False
        assert svc._load_job_record(acc.job_id).status == "cancelled"


def test_geclisa_encontrado_false_and_budget_truncation():
    fake_geclisa = MagicMock()
    fake_geclisa.obtener_historia_clinica_resumen.return_value = {"encontrado": False}
    with patch("app.services.geclisa_client.geclisa_client", fake_geclisa):
        ok, text = svc._fetch_geclisa_summary_sync(12345)
        assert ok is False
        assert text == ""

    long_text = "A" * 15000
    truncated = svc._truncate(long_text, svc.BUDGET_GECLISA_CHARS)
    assert len(truncated) < 10100
    assert "truncado" in truncated


def test_serialized_payload_limit_check():
    big_seg = svc.ParsedAudioSegment(data=b"\x00" * (15 * 1024 * 1024), mime_type="audio/webm", filename="a.webm")
    est = svc._estimate_serialized_payload_bytes([big_seg], "prompt")
    assert est >= svc.MAX_SERIALIZED_PAYLOAD_BYTES


@pytest.mark.asyncio
async def test_run_voice_job_completes_without_phi_in_logs(caplog):
    fake_redis = FakeRedis()
    secret_phi = "Paciente Maria Perez DNI 30111222 glaucoma cronico"
    draft_json = AmbientVoiceDraftOutput(
        draft_evolution=secret_phi,
        suggested_dx_presuntivo="Glaucoma primario",
        differential_diagnoses=["Hipertensión ocular"],
        detected_numeric_findings=[{"label": "PIO", "value": "19 mmHg", "eye": "OD"}],
    ).model_dump_json()

    fake_response = MagicMock()
    fake_response.text = draft_json
    fake_client = MagicMock()
    fake_client.aio.models.generate_content = AsyncMock(return_value=fake_response)

    with patch.object(svc, "get_geclisa_redis_client", return_value=fake_redis), patch.object(
        svc, "_prefetch_clinical_context", AsyncMock(return_value=(True, "ctx"))
    ), patch.object(svc, "_create_genai_client", return_value=fake_client):
        acc, _ = svc.create_or_reuse_job(
            session_id="sess-ok",
            paciente_id="pac-1",
            consulta_id="con-1",
            owner_physician_id="doc-1",
        )
        await svc.acquire_worker_slot()
        with caplog.at_level(logging.INFO):
            await svc._run_voice_job(
                job_id=acc.job_id,
                paciente_id="pac-1",
                segments=[
                    svc.ParsedAudioSegment(data=VALID_WEBM, mime_type="audio/webm", filename="s0.webm")
                ],
                segments_meta=[SegmentMeta(seq=0, duration_ms=5000, paused_before_ms=0)],
                total_audio_bytes=len(VALID_WEBM),
            )

        res = svc.get_job_for_physician(acc.job_id, "doc-1")
        assert res.status == "completed"
        assert res.draft is not None
        assert res.draft.geclisa_context_available is True
        assert res.draft.segments_count == 1
        assert res.draft.ephemeral_cleanup_confirmed is True
        assert secret_phi not in caplog.text
