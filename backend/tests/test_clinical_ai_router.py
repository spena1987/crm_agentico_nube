import os
import sys
from unittest.mock import AsyncMock, patch

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.routers.clinical_ai_router import router
from app.schemas.clinical_ai import ClinicalAnalysisResponse
from app.services.clinical_ai_service import QuotaExhaustedError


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
