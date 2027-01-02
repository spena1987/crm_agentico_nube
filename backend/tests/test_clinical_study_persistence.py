from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi import HTTPException

from app.schemas.clinical_ai import (
    ClinicalStudyAnalysisPatchRequest,
    ClinicalStudyMetricPatch,
    ClinicalStudyVerifyRequest,
    ExtractedStudyResult,
    EyeFindings,
    EyeMetricItem,
)
from app.services.clinical_study_persistence import (
    delete_draft_analysis,
    list_verified_metrics,
    patch_analysis,
    persist_analysis_results,
    verify_analysis,
)


class _FakeQuery:
    def __init__(self, data=None):
        self._data = data if data is not None else []

    def select(self, *_args, **_kwargs):
        return self

    def eq(self, *_args, **_kwargs):
        return self

    def in_(self, *_args, **_kwargs):
        return self

    def neq(self, *_args, **_kwargs):
        return self

    def order(self, *_args, **_kwargs):
        return self

    def limit(self, *_args, **_kwargs):
        return self

    def update(self, _payload):
        return self

    def delete(self):
        return self

    def execute(self):
        return SimpleNamespace(data=self._data)


@pytest.mark.asyncio
async def test_persist_analysis_results_partial_failure_does_not_abort_batch():
    sb = MagicMock()
    calls = {"n": 0}

    def _rpc(_name, payload):
        calls["n"] += 1
        if payload["p_geclisa_as_id"] == 2:
            raise RuntimeError("db error")
        return _FakeQuery("analysis-uuid-1")

    sb.rpc.side_effect = _rpc

    studies = [
        ExtractedStudyResult(
            as_id=1,
            am_id=1,
            study_type="biometry",
            study_date="2026-12-30",
            od=EyeFindings(status="ok", metrics=[EyeMetricItem(name="AL", value="24.1", unit="mm", metric_code="al")]),
        ),
        ExtractedStudyResult(
            as_id=2,
            am_id=1,
            study_type="oct",
            od=EyeFindings(status="ok", metrics=[]),
        ),
    ]

    result = await persist_analysis_results("pac-1", studies, job_id="job-1", supabase_client=sb)
    assert result[0].analysis_id == "analysis-uuid-1"
    assert result[0].persistence_error is None
    assert result[1].analysis_id is None
    assert result[1].persistence_error is not None


@pytest.mark.asyncio
async def test_patch_analysis_conflict_409():
    sb = MagicMock()
    row = {
        "id": "a1",
        "paciente_id": "pac-1",
        "geclisa_as_id": 193170,
        "geclisa_am_id": 1,
        "study_type": "biometry",
        "study_date": "2026-12-30",
        "study_date_source": "pdf",
        "status": "no_verificado",
        "is_current": True,
        "conclusion_individual": "",
        "legibility_warnings": [],
        "created_at": "2027-01-01T10:00:00+00:00",
        "updated_at": "2027-01-01T10:05:00+00:00",
    }

    def _table(name):
        if name == "clinical_study_analyses":
            return _FakeQuery([row])
        return _FakeQuery([])

    sb.table.side_effect = _table

    payload = ClinicalStudyAnalysisPatchRequest(expected_updated_at="2027-01-01T10:00:00+00:00")
    with pytest.raises(HTTPException) as exc:
        await patch_analysis("a1", payload, "doc-1", supabase_client=sb)
    assert exc.value.status_code == 409


@pytest.mark.asyncio
async def test_patch_analysis_rejects_foreign_metric_id():
    sb = MagicMock()
    row = {
        "id": "a1",
        "paciente_id": "pac-1",
        "geclisa_as_id": 193170,
        "geclisa_am_id": 1,
        "study_type": "biometry",
        "study_date": "2026-12-30",
        "study_date_source": "pdf",
        "status": "verificado",
        "is_current": True,
        "conclusion_individual": "",
        "legibility_warnings": [],
        "created_at": "2027-01-01T10:00:00+00:00",
        "updated_at": "2027-01-01T10:00:00+00:00",
    }
    sb.table.side_effect = lambda name: _FakeQuery([row]) if name == "clinical_study_analyses" else _FakeQuery([])

    payload = ClinicalStudyAnalysisPatchRequest(
        expected_updated_at="2027-01-01T10:00:00+00:00",
        metrics=[ClinicalStudyMetricPatch(id="foreign-metric-id", value_text="25.0")],
    )
    with pytest.raises(HTTPException) as exc:
        await patch_analysis("a1", payload, "doc-1", supabase_client=sb)
    assert exc.value.status_code == 403


@pytest.mark.asyncio
async def test_patch_verified_blocks_unresolved_laterality_mismatch():
    sb = MagicMock()
    row = {
        "id": "a1",
        "paciente_id": "pac-1",
        "geclisa_as_id": 193170,
        "geclisa_am_id": 1,
        "study_type": "biometry",
        "study_date": "2026-12-30",
        "study_date_source": "pdf",
        "status": "verificado",
        "is_current": True,
        "conclusion_individual": "",
        "legibility_warnings": [],
        "created_at": "2027-01-01T10:00:00+00:00",
        "updated_at": "2027-01-01T10:00:00+00:00",
    }
    metric_row = {
        "id": "m1",
        "analysis_id": "a1",
        "eye": "OD",
        "metric_code": "al",
        "raw_name": "AL",
        "value_numeric": 27.27,
        "value_text": "27.27",
        "unit": "mm",
        "page": 1,
        "legible": False,
        "laterality_mismatch": True,
        "source_origin": "ai",
    }
    sb.table.side_effect = (
        lambda name: _FakeQuery([row]) if name == "clinical_study_analyses" else _FakeQuery([metric_row])
    )

    payload = ClinicalStudyAnalysisPatchRequest(
        expected_updated_at="2027-01-01T10:00:00+00:00",
        metrics=[ClinicalStudyMetricPatch(id="m1", value_text="27.30")],
    )
    with pytest.raises(HTTPException) as exc:
        await patch_analysis("a1", payload, "doc-1", supabase_client=sb)
    assert exc.value.status_code == 422


@pytest.mark.asyncio
async def test_delete_draft_forbidden_when_verified():
    sb = MagicMock()
    row = {
        "id": "a1",
        "paciente_id": "pac-1",
        "geclisa_as_id": 193170,
        "geclisa_am_id": 1,
        "study_type": "biometry",
        "status": "verificado",
        "is_current": True,
        "conclusion_individual": "",
        "legibility_warnings": [],
        "created_at": "2027-01-01T10:00:00+00:00",
        "updated_at": "2027-01-01T10:00:00+00:00",
    }
    sb.table.side_effect = lambda name: _FakeQuery([row]) if name == "clinical_study_analyses" else _FakeQuery([])

    with pytest.raises(HTTPException) as exc:
        await delete_draft_analysis("a1", supabase_client=sb)
    assert exc.value.status_code == 409


@pytest.mark.asyncio
async def test_verify_analysis_maps_unprocessable_and_conflict():
    sb = MagicMock()
    row = {
        "id": "a1",
        "paciente_id": "pac-1",
        "geclisa_as_id": 193170,
        "geclisa_am_id": 1,
        "study_type": "biometry",
        "status": "no_verificado",
        "is_current": True,
        "conclusion_individual": "",
        "legibility_warnings": [],
        "created_at": "2027-01-01T10:00:00+00:00",
        "updated_at": "2027-01-01T10:00:00+00:00",
    }
    sb.table.side_effect = lambda name: _FakeQuery([row]) if name == "clinical_study_analyses" else _FakeQuery([])
    sb.rpc.return_value.execute.side_effect = RuntimeError("UNPROCESSABLE: Existen métricas con alerta")

    with pytest.raises(HTTPException) as exc:
        await verify_analysis(
            "a1",
            ClinicalStudyVerifyRequest(expected_updated_at="2027-01-01T10:00:00+00:00"),
            "doc-1",
            supabase_client=sb,
        )
    assert exc.value.status_code == 422


@pytest.mark.asyncio
async def test_list_verified_metrics_orders_and_filters_latest_only():
    sb = MagicMock()
    rows = [
        {
            "metric_id": "m1",
            "analysis_id": "a-old",
            "paciente_id": "pac-1",
            "geclisa_as_id": 100,
            "geclisa_am_id": 1,
            "study_type": "biometry",
            "study_date": "2025-01-10",
            "eye": "OD",
            "metric_code": "al",
            "raw_name": "AL",
            "value_numeric": 26.8,
            "value_text": "26.8",
            "unit": "mm",
            "page": 1,
            "source_origin": "ai",
            "verified_by": "doc-1",
            "verified_at": "2025-01-11T10:00:00+00:00",
        },
        {
            "metric_id": "m2",
            "analysis_id": "a-new",
            "paciente_id": "pac-1",
            "geclisa_as_id": 193170,
            "geclisa_am_id": 1,
            "study_type": "biometry",
            "study_date": "2026-12-30",
            "eye": "OD",
            "metric_code": "al",
            "raw_name": "AL",
            "value_numeric": 27.27,
            "value_text": "27.27",
            "unit": "mm",
            "page": 1,
            "source_origin": "ai",
            "verified_by": "doc-1",
            "verified_at": "2027-01-01T10:00:00+00:00",
        },
    ]
    sb.table.return_value = _FakeQuery(rows)

    res = await list_verified_metrics("pac-1", study_type="biometry", latest_only=True, supabase_client=sb)
    assert len(res) == 1
    assert res[0].analysis_id == "a-new"
    assert res[0].value_numeric == pytest.approx(27.27)
