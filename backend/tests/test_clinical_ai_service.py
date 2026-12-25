import asyncio
import io
import os
import sys
from unittest.mock import AsyncMock, MagicMock

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.schemas.clinical_ai import (
    ClinicalSynthesisOutput,
    DifferentialDiagnosis,
    ExtractedStudyPayload,
    ExtractedStudyResult,
    EyeFindings,
    EyeMetricItem,
    StudyRef,
    TherapeuticApproach,
)
from app.services.clinical_ai_service import (
    MAX_PDF_BYTES,
    PdfInvalidError,
    PdfTooLargeError,
    QuotaExhaustedError,
    analyze_studies,
    apply_laterality_consistency_check,
    extract_non_pii_context,
    is_vertex_guardrail_blocked,
    validate_pdf_bytes,
)


def _make_pdf_bytes(num_pages: int = 1) -> bytes:
    """Genera un PDF mínimo válido en memoria usando pypdf."""
    from pypdf import PdfWriter

    writer = PdfWriter()
    for _ in range(num_pages):
        writer.add_blank_page(width=200, height=200)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def _mock_gemini_client(stage1_outcomes, stage2_outcomes=None):
    """Construye un mock mínimo compatible con `client.aio.models.generate_content`."""
    client = MagicMock()
    calls = {"stage1": 0, "stage2": 0}

    async def fake_generate_content(model, contents, config):
        # Etapa 1 recibe una lista [pdf_part, prompt]; Etapa 2 recibe string
        if isinstance(contents, list):
            idx = calls["stage1"]
            calls["stage1"] += 1
            item = stage1_outcomes[idx] if idx < len(stage1_outcomes) else stage1_outcomes[-1]
            if isinstance(item, Exception):
                raise item
            res = MagicMock()
            res.parsed = item
            res.text = item.model_dump_json()
            return res
        else:
            idx = calls["stage2"]
            calls["stage2"] += 1
            item = (stage2_outcomes or [])[idx]
            if isinstance(item, Exception):
                raise item
            res = MagicMock()
            res.parsed = item
            res.text = item.model_dump_json()
            return res

    client.aio.models.generate_content = AsyncMock(side_effect=fake_generate_content)
    return client


def test_extract_non_pii_context_allowlist():
    hc_data = {
        "paciente": {
            "nombre": "Juan Pérez",
            "dni": "30111222",
            "telefono": "+5492615551234",
            "email": "juan@example.com",
            "edad": 42,
            "sexo": "M",
        },
        "historia": {
            "antecedentes_oculares": "Miopía",
            "antecedentes_generales": "HTA",
            "medicacion_habitual": "Losartán",
            "alergias": "Ninguna",
            "cirugias_previas": "Ninguna",
            "notas_libres_secretas": "No debe enviarse",
        },
        "consultas": [{"evolucion": "Texto libre con nombre Dr. López"}],
    }
    ctx = extract_non_pii_context(hc_data)
    assert ctx == {
        "edad": 42,
        "sexo": "M",
        "antecedentes_oculares": "Miopía",
        "antecedentes_generales": "HTA",
        "medicacion_habitual": "Losartán",
        "alergias": "Ninguna",
        "cirugias_previas": "Ninguna",
    }
    for forbidden in ("nombre", "dni", "telefono", "email", "notas_libres_secretas", "consultas"):
        assert forbidden not in ctx


def test_validate_pdf_bytes_valid_and_limits():
    valid_pdf = _make_pdf_bytes(2)
    assert validate_pdf_bytes(valid_pdf) == 2

    with pytest.raises(PdfInvalidError):
        validate_pdf_bytes(b"not a pdf")

    with pytest.raises(PdfTooLargeError):
        validate_pdf_bytes(b"%PDF-1.4" + b"0" * MAX_PDF_BYTES)

    too_many_pages = _make_pdf_bytes(11)
    with pytest.raises(PdfInvalidError):
        validate_pdf_bytes(too_many_pages)


def test_apply_laterality_consistency_check_flags_mismatch():
    result = ExtractedStudyResult(
        as_id=10,
        am_id=1,
        study_type="pentacam",
        od=EyeFindings(
            status="ok",
            metrics=[
                EyeMetricItem(
                    name="Kmax",
                    value=48.2,
                    unit="D",
                    page=1,
                    raw_laterality_label_detected="OS",
                )
            ],
        ),
        oi=EyeFindings(
            status="ok",
            metrics=[
                EyeMetricItem(
                    name="Pachy Min",
                    value=490,
                    unit="um",
                    page=1,
                    raw_laterality_label_detected="OD",
                )
            ],
        ),
    )
    checked = apply_laterality_consistency_check(result)
    assert checked.od.metrics[0].legible is False
    assert checked.od.metrics[0].laterality_mismatch is True
    assert checked.oi.metrics[0].legible is False
    assert checked.oi.metrics[0].laterality_mismatch is True
    assert len(checked.legibility_warnings) == 2


def test_vertex_guardrail_production(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("GOOGLE_GENAI_USE_VERTEXAI", "false")
    assert is_vertex_guardrail_blocked() is True

    monkeypatch.setenv("GOOGLE_GENAI_USE_VERTEXAI", "true")
    assert is_vertex_guardrail_blocked() is False

    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.setenv("GOOGLE_GENAI_USE_VERTEXAI", "false")
    assert is_vertex_guardrail_blocked() is False


def test_analyze_studies_happy_path_and_unilateral():
    pdf_bytes = _make_pdf_bytes(1)
    s1_payload = ExtractedStudyPayload(
        study_type="pentacam",
        od=EyeFindings(
            status="ok",
            metrics=[EyeMetricItem(name="Kmax", value=47.5, unit="D", page=1, raw_laterality_label_detected="OD")],
        ),
        oi=EyeFindings(status="no_informado", metrics=[]),
    )
    s2_payload = ClinicalSynthesisOutput(
        differential_diagnoses=[
            DifferentialDiagnosis(diagnosis="Sospecha de queratocono", confidence="media", supporting_evidence=["Kmax 47.5 D en OD"])
        ],
        therapeutic_approaches=[
            TherapeuticApproach(action="Control topográfico en 6 meses", rationale="Seguimiento de progresión")
        ],
        draft_evolution="Se evalúa Pentacam OD.",
        draft_conclusions="Control evolutivo.",
    )
    client = _mock_gemini_client([s1_payload], [s2_payload])

    res = asyncio.run(
        analyze_studies(
            paciente_id="pac-1",
            studies=[StudyRef(as_id=101, am_id=1, study_type="pentacam")],
            client=client,
            download_fn=lambda a, m: (pdf_bytes, "application/pdf", "pentacam.pdf"),
            get_historia_fn=lambda pid: {"paciente": {"edad": 25}, "historia": {}},
        )
    )
    assert len(res.extracted_studies) == 1
    assert res.extracted_studies[0].oi.status == "no_informado"
    assert res.failed_studies == []
    assert res.degraded_fallback is False
    assert res.reasoning_error is None
    assert res.differential_diagnoses[0].diagnosis == "Sospecha de queratocono"


def test_analyze_studies_partial_failure_and_stage2_fallback():
    pdf_bytes = _make_pdf_bytes(1)
    s1_payload = ExtractedStudyPayload(
        study_type="oct",
        od=EyeFindings(status="ok", metrics=[EyeMetricItem(name="RNFL", value=88, unit="um", page=1)]),
        oi=EyeFindings(status="no_informado", metrics=[]),
    )
    s2_fallback = ClinicalSynthesisOutput(
        differential_diagnoses=[],
        therapeutic_approaches=[],
        draft_evolution="Síntesis degradada.",
        draft_conclusions="Revisar PDFs.",
    )
    # Estudio 1 OK, Estudio 2 falla en descarga; Etapa 2 primario timeout -> fallback Flash OK
    client = _mock_gemini_client([s1_payload], [asyncio.TimeoutError(), s2_fallback])

    def fake_download(as_id, am_id):
        if as_id == 2:
            raise RuntimeError("boom")
        return pdf_bytes, "application/pdf", "oct.pdf"

    res = asyncio.run(
        analyze_studies(
            paciente_id="pac-2",
            studies=[StudyRef(as_id=1), StudyRef(as_id=2)],
            client=client,
            download_fn=fake_download,
            get_historia_fn=lambda pid: {},
        )
    )
    assert len(res.extracted_studies) == 1
    assert len(res.failed_studies) == 1
    assert res.failed_studies[0].stage == "download"
    assert res.degraded_fallback is True
    assert res.reasoning_error is None


def test_analyze_studies_total_stage1_failure_skips_stage2():
    client = _mock_gemini_client([RuntimeError("fail")])
    res = asyncio.run(
        analyze_studies(
            paciente_id="pac-3",
            studies=[StudyRef(as_id=10)],
            client=client,
            download_fn=lambda a, m: (_make_pdf_bytes(1), "application/pdf", "a.pdf"),
            get_historia_fn=lambda pid: {},
        )
    )
    assert res.extracted_studies == []
    assert len(res.failed_studies) == 1
    assert res.reasoning_error == "Sin métricas extraídas para razonar."


def test_analyze_studies_stage2_double_failure_preserves_extracted():
    pdf_bytes = _make_pdf_bytes(1)
    s1_payload = ExtractedStudyPayload(
        study_type="specular_microscopy",
        od=EyeFindings(status="ok", metrics=[EyeMetricItem(name="CD", value=2650, unit="cells/mm2", page=1)]),
        oi=EyeFindings(status="no_informado", metrics=[]),
    )
    client = _mock_gemini_client([s1_payload], [asyncio.TimeoutError(), asyncio.TimeoutError()])

    res = asyncio.run(
        analyze_studies(
            paciente_id="pac-4",
            studies=[StudyRef(as_id=50)],
            client=client,
            download_fn=lambda a, m: (pdf_bytes, "application/pdf", "esp.pdf"),
            get_historia_fn=lambda pid: {},
        )
    )
    assert len(res.extracted_studies) == 1
    assert res.degraded_fallback is True
    assert res.reasoning_error is not None


def test_analyze_studies_quota_429_raises():
    client = _mock_gemini_client([Exception("429 ResourceExhausted")])
    with pytest.raises(QuotaExhaustedError):
        asyncio.run(
            analyze_studies(
                paciente_id="pac-5",
                studies=[StudyRef(as_id=99)],
                client=client,
                download_fn=lambda a, m: (_make_pdf_bytes(1), "application/pdf", "a.pdf"),
                get_historia_fn=lambda pid: {},
            )
        )
