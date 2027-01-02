import pytest

from app.schemas.clinical_ai import ExtractedStudyResult, EyeFindings, EyeMetricItem
from app.services.clinical_metric_catalog import (
    is_out_of_plausible_range,
    normalize_metric_code,
    normalize_study_metrics,
    normalize_unit,
    parse_numeric_value,
)


def test_parse_numeric_value_strict_rules():
    assert parse_numeric_value("27.27 mm") == pytest.approx(27.27)
    assert parse_numeric_value("27,27") == pytest.approx(27.27)
    assert parse_numeric_value("+0.8 D") == pytest.approx(0.8)
    assert parse_numeric_value("-1.25") == pytest.approx(-1.25)
    assert parse_numeric_value(504) == pytest.approx(504.0)
    assert parse_numeric_value("> 3.0") is None
    assert parse_numeric_value("ilegible") is None
    assert parse_numeric_value("") is None
    assert parse_numeric_value(None) is None
    assert parse_numeric_value(True) is None


def test_normalize_unit():
    assert normalize_unit("um") == "µm"
    assert normalize_unit("deg") == "°"
    assert normalize_unit("cel/mm2") == "cells/mm²"
    assert normalize_unit("mm") == "mm"
    assert normalize_unit("  ") is None


def test_biometry_193170_aliases_and_separate_k_r_codes():
    cases = [
        ("AL (Axial Length)", "al", "mm"),
        ("CCT (Central Corneal Thickness)", "cct", "µm"),
        ("AD (Aqueous Depth)", "ad", "mm"),
        ("ACD (Anterior Chamber Depth)", "acd", "mm"),
        ("LT (Lens Thickness)", "lt", "mm"),
        ("PS (Pupil Size)", "ps", "mm"),
        ("CD (Corneal Diameter)", "cd", "mm"),
        ("K1 (Flat Meridian)", "k1", "D"),
        ("R1 (Flat Meridian)", "r1", "mm"),
        ("K1 Axis", "k1_axis", "°"),
        ("K2 (Steep Meridian)", "k2", "D"),
        ("R2 (Steep Meridian)", "r2", "mm"),
        ("K2 Axis", "k2_axis", "°"),
        ("KAV (Spherical Equivalent)", "kav", "D"),
        ("RAV (Spherical Equivalent)", "rav", "mm"),
        ("+AST (Astigmatism)", "ast", "D"),
        ("+AST Axis", "ast_axis", "°"),
    ]
    for raw_name, expected_code, expected_unit in cases:
        code, spec = normalize_metric_code(raw_name, "biometry")
        assert code == expected_code, f"{raw_name} -> {code} (esperaba {expected_code})"
        assert spec is not None and spec.canonical_unit == expected_unit


def test_other_study_type_maps_all_to_unmapped():
    code, spec = normalize_metric_code("AL (Axial Length)", "other")
    assert code == "unmapped"
    assert spec is None


def test_normalize_study_metrics_populates_fields():
    study = ExtractedStudyResult(
        as_id=193170,
        am_id=1,
        study_type="biometry",
        od=EyeFindings(
            status="ok",
            metrics=[
                EyeMetricItem(name="AL (Axial Length)", value="27,27", unit="mm", page=1),
                EyeMetricItem(name="CCT (Central Corneal Thickness)", value="504", unit="um", page=1),
                EyeMetricItem(name="Indicador raro", value="> 3.0", unit=None, page=1),
            ],
        ),
        oi=EyeFindings(status="no_informado", metrics=[]),
    )
    normalized = normalize_study_metrics(study)
    al_m, cct_m, rare_m = normalized.od.metrics

    assert al_m.metric_code == "al"
    assert al_m.value_numeric == pytest.approx(27.27)
    assert al_m.value_text == "27,27"
    assert al_m.unit == "mm"

    assert cct_m.metric_code == "cct"
    assert cct_m.value_numeric == pytest.approx(504.0)
    assert cct_m.unit == "µm"

    assert rare_m.metric_code == "unmapped"
    assert rare_m.value_numeric is None
    assert rare_m.value_text == "> 3.0"


def test_plausible_range_flag():
    assert is_out_of_plausible_range(27.27, "al", "biometry") is False
    assert is_out_of_plausible_range(5.0, "al", "biometry") is True
    assert is_out_of_plausible_range(100.0, "unmapped", "biometry") is False


def test_spanish_pentacam_and_specular_aliases():
    pentacam_cases = [
        ("Km Anterior", "km"),
        ("K1 Anterior", "k1"),
        ("K2 Anterior", "k2"),
        ("K Máx. (Front)", "kmax"),
        ("Astig Anterior", "ast"),
        ("Eje (curvo) Anterior", "ast_axis"),
        ("Paqui Vértice N.", "cct"),
        ("Paqui. Mín.", "pachy_thinnest"),
        ("Prof. cámara ant (Int.)", "acd"),
        ("Volumen cámara", "acv"),
        ("Ángulo de Cámara", "aca"),
        ("Ø Córnea", "corneal_diameter"),
        ("Df", "df"),
        ("Z 40 (Aberr. Esf.)", "z40"),
    ]
    for raw_name, expected in pentacam_cases:
        code, _spec = normalize_metric_code(raw_name, "pentacam")
        assert code == expected, f"{raw_name} -> {code} (esperaba {expected})"

    assert normalize_metric_code("K1/R1 Axis", "biometry")[0] == "k1_axis"
    assert normalize_metric_code("K2/R2 Axis", "biometry")[0] == "k2_axis"
    assert normalize_metric_code("N", "specular_microscopy")[0] == "cell_count"
    assert normalize_metric_code("MIN", "specular_microscopy")[0] == "cell_area_min"
    assert normalize_metric_code("MAX", "specular_microscopy")[0] == "cell_area_max"
    assert normalize_metric_code("SD", "specular_microscopy")[0] == "cell_area_sd"
