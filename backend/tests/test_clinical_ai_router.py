import os
import sys
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.routers.clinical_ai_router import router
from app.schemas.clinical_ai import (
    ClinicalAiJobProgress,
    ClinicalAiJobRecord,
    ClinicalAiJobStatusResponse,
    ClinicalAnalysisResponse,
)
from app.services.clinical_ai_service import QuotaExhaustedError


def _mock_physician(uid: str = "doc-1"):
    return SimpleNamespace(usuario_perfil_id=uid)


def _create_app() -> FastAPI:
    app = FastAPI()
    app.include_router(router)
    return app


def test_router_disabled_returns_503(monkeypatch):
    monkeypatch.setenv("CLINICAL_AI_ENABLED", "false")
    client = TestClient(_create_app())
    res = client.post(
        "/api/clinical-ai/analyze",
        json={"paciente_id": "p1", "studies": [{"as_id": 10}]},
    )
    assert res.status_code == 503


def test_router_production_guardrail_blocks_ai_studio(monkeypatch):
    monkeypatch.setenv("CLINICAL_AI_ENABLED", "true")
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("GOOGLE_GENAI_USE_VERTEXAI", "false")
    client = TestClient(_create_app())
    res = client.post(
        "/api/clinical-ai/analyze",
        json={"paciente_id": "p1", "studies": [{"as_id": 10}]},
    )
    assert res.status_code == 503


def test_router_idor_rejected_with_403(monkeypatch):
    monkeypatch.setenv("CLINICAL_AI_ENABLED", "true")
    monkeypatch.setenv("ENVIRONMENT", "development")
    client = TestClient(_create_app())

    with (
        patch("app.routers.clinical_ai_router.resolve_authenticated_physician", return_value=object()),
        patch(
            "app.routers.clinical_ai_router._verify_studies_ownership",
            new=AsyncMock(side_effect=HTTPException(status_code=403, detail="IDOR")),
        ),
    ):
        res = client.post(
            "/api/clinical-ai/analyze",
            json={"paciente_id": "p1", "studies": [{"as_id": 999}]},
        )
    assert res.status_code == 403


def test_router_quota_429_sets_retry_after(monkeypatch):
    monkeypatch.setenv("CLINICAL_AI_ENABLED", "true")
    monkeypatch.setenv("ENVIRONMENT", "development")
    client = TestClient(_create_app())

    with (
        patch("app.routers.clinical_ai_router.resolve_authenticated_physician", return_value=object()),
        patch("app.routers.clinical_ai_router._verify_studies_ownership", new=AsyncMock(return_value=None)),
        patch(
            "app.routers.clinical_ai_router.analyze_studies",
            new=AsyncMock(side_effect=QuotaExhaustedError("429")),
        ),
    ):
        res = client.post(
            "/api/clinical-ai/analyze",
            json={"paciente_id": "p1", "studies": [{"as_id": 10}]},
        )
    assert res.status_code == 429
    assert res.headers.get("retry-after") == "30"


def test_router_happy_path(monkeypatch):
    monkeypatch.setenv("CLINICAL_AI_ENABLED", "true")
    monkeypatch.setenv("ENVIRONMENT", "development")
    client = TestClient(_create_app())

    mock_response = ClinicalAnalysisResponse(
        extracted_studies=[],
        failed_studies=[],
        differential_diagnoses=[],
        therapeutic_approaches=[],
        draft_evolution="Evolución sugerida",
        draft_conclusions="Conclusión sugerida",
        model_used_extraction="gemini-3.5-flash",
        model_used_reasoning="gemini-2.5-pro",
        degraded_fallback=False,
    )

    with (
        patch("app.routers.clinical_ai_router.resolve_authenticated_physician", return_value=object()),
        patch("app.routers.clinical_ai_router._verify_studies_ownership", new=AsyncMock(return_value=None)),
        patch(
            "app.routers.clinical_ai_router.analyze_studies",
            new=AsyncMock(return_value=mock_response),
        ),
    ):
        res = client.post(
            "/api/clinical-ai/analyze",
            json={"paciente_id": "p1", "studies": [{"as_id": 10, "am_id": 1, "study_type": "oct"}]},
        )
    assert res.status_code == 200
    data = res.json()
    assert data["draft_evolution"] == "Evolución sugerida"
    assert data["model_used_extraction"] == "gemini-3.5-flash"


def test_router_jobs_create_get_delete(monkeypatch):
    monkeypatch.setenv("CLINICAL_AI_ENABLED", "true")
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.setenv("WEB_CONCURRENCY", "1")
    client = TestClient(_create_app())

    fake_record = ClinicalAiJobRecord(
        job_id="job-123",
        owner_physician_id="doc-1",
        status="queued",
        paciente_id="p1",
        consulta_id=None,
        progress=ClinicalAiJobProgress(stage="queued", completed_studies=0, total_studies=1),
        created_at="2027-01-01T00:00:00+00:00",
        updated_at="2027-01-01T00:00:00+00:00",
    )
    fake_status = ClinicalAiJobStatusResponse.model_validate(
        fake_record.model_dump(exclude={"owner_physician_id"})
    )

    async def _noop_run(*args, **kwargs):
        return None

    with (
        patch("app.routers.clinical_ai_router.resolve_authenticated_physician", return_value=_mock_physician("doc-1")),
        patch("app.routers.clinical_ai_router._verify_studies_ownership", new=AsyncMock(return_value=None)),
        patch("app.routers.clinical_ai_router.ensure_clinical_ai_redis_ready", return_value=None),
        patch("app.routers.clinical_ai_router.acquire_clinical_ai_slot", new=AsyncMock(return_value=None)),
        patch("app.routers.clinical_ai_router.create_clinical_ai_job", new=AsyncMock(return_value=fake_record)),
        patch("app.routers.clinical_ai_router.run_clinical_ai_job", side_effect=_noop_run),
        patch("app.routers.clinical_ai_router.get_clinical_ai_job_for_physician", new=AsyncMock(return_value=fake_status)),
        patch("app.routers.clinical_ai_router.cancel_clinical_ai_job", new=AsyncMock(return_value=fake_status.model_copy(update={"status": "cancelled"}))),
    ):
        res_post = client.post(
            "/api/clinical-ai/jobs",
            json={"paciente_id": "p1", "studies": [{"as_id": 10}]},
        )
        assert res_post.status_code == 202
        assert res_post.json()["job_id"] == "job-123"

        res_get = client.get("/api/clinical-ai/jobs/job-123")
        assert res_get.status_code == 200
        assert res_get.json()["status"] == "queued"

        res_del = client.delete("/api/clinical-ai/jobs/job-123")
        assert res_del.status_code == 200
        assert res_del.json()["status"] == "cancelled"


def test_persisted_analyses_endpoints_work_when_ai_disabled(monkeypatch):
    monkeypatch.setenv("CLINICAL_AI_ENABLED", "false")
    app = FastAPI()
    app.include_router(router)
    client = TestClient(app)

    fake_summary = [
        {
            "id": "a1",
            "paciente_id": "p1",
            "geclisa_as_id": 193170,
            "geclisa_am_id": 1,
            "study_type": "biometry",
            "study_date": "2026-12-30",
            "study_date_source": "pdf",
            "status": "verificado",
            "is_current": True,
            "metrics_count": 2,
            "alerts_count": 0,
            "has_human_corrections": False,
            "has_pending_draft": False,
            "pending_draft_analysis_id": None,
            "degraded_fallback": False,
            "verified_by": "doc-1",
            "verified_at": "2027-01-01T10:00:00+00:00",
            "updated_at": "2027-01-01T10:00:00+00:00",
        }
    ]
    with (
        patch("app.routers.clinical_ai_router.resolve_authenticated_physician", return_value=_mock_physician("doc-1")),
        patch("app.routers.clinical_ai_router._verify_patient_exists", new=AsyncMock(return_value=None)),
        patch("app.routers.clinical_ai_router.list_patient_analyses", new=AsyncMock(return_value=fake_summary)),
        patch("app.routers.clinical_ai_router.list_verified_metrics", new=AsyncMock(return_value=[])),
    ):
        r1 = client.get("/api/clinical-ai/patients/p1/analyses")
        assert r1.status_code == 200
        assert r1.json()[0]["study_type"] == "biometry"

        r2 = client.get("/api/clinical-ai/patients/p1/verified-metrics?study_type=biometry&latest_only=true")
        assert r2.status_code == 200
        assert r2.json() == []


def test_apply_per_study_conclusions_uses_study_idx():
    from app.schemas.clinical_ai import ClinicalSynthesisOutput, ExtractedStudyResult, StudyConclusionItem
    from app.services.clinical_ai_service import _apply_per_study_conclusions

    studies = [
        ExtractedStudyResult(as_id=10, am_id=1, study_type="biometry"),
        ExtractedStudyResult(as_id=20, am_id=1, study_type="oct"),
    ]
    synthesis = ClinicalSynthesisOutput(
        per_study_conclusions=[
            StudyConclusionItem(study_idx=0, conclusion="Biometría normal OD/OI."),
            StudyConclusionItem(study_idx=99, conclusion="Índice inválido."),
        ]
    )
    _apply_per_study_conclusions(studies, synthesis)
    assert studies[0].conclusion_individual == "Biometría normal OD/OI."
    assert studies[1].conclusion_individual == ""
    assert any("study_idx=1" in w for w in studies[1].legibility_warnings)
