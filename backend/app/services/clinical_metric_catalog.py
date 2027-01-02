"""Catálogo canónico y normalización determinista de indicadores oftalmológicos.

Módulo puro (sin I/O). Mapea alias heterogéneos de equipos a `metric_code`,
normaliza unidades, parsea `value_numeric` de forma estricta y expone rangos
plausibles de referencia clínica para resaltado visual en UI.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Dict, Optional, Tuple


@dataclass(frozen=True)
class MetricSpec:
    metric_code: str
    canonical_unit: Optional[str]
    aliases: Tuple[str, ...]
    min_plausible: Optional[float] = None
    max_plausible: Optional[float] = None


# Diccionario canónico con scoping explícito por `study_type`
METRIC_CATALOG: Dict[str, Tuple[MetricSpec, ...]] = {
    "biometry": (
        MetricSpec("al", "mm", ("al", "axial length", "al (axial length)", "longitud axial", "largo axial"), 15.0, 40.0),
        MetricSpec("cct", "µm", ("cct", "central corneal thickness", "cct (central corneal thickness)", "paquimetria", "pachy"), 300.0, 800.0),
        MetricSpec("ad", "mm", ("ad", "aqueous depth", "ad (aqueous depth)", "profundidad acuosa"), 0.5, 6.0),
        MetricSpec("acd", "mm", ("acd", "anterior chamber depth", "acd (anterior chamber depth)", "profundidad camara anterior"), 1.0, 6.0),
        MetricSpec("lt", "mm", ("lt", "lens thickness", "lt (lens thickness)", "espesor cristalino"), 1.5, 7.0),
        MetricSpec("ps", "mm", ("ps", "pupil size", "ps (pupil size)", "diametro pupilar", "pupila"), 1.0, 10.0),
        MetricSpec("cd", "mm", ("cd", "corneal diameter", "cd (corneal diameter)", "diametro corneal"), 8.0, 16.0),
        MetricSpec("wtw", "mm", ("wtw", "white to white", "blanco a blanco"), 8.0, 16.0),
        MetricSpec("k1", "D", ("k1", "flat k", "k1 (flat meridian)", "k plano"), 25.0, 65.0),
        MetricSpec("r1", "mm", ("r1", "r1 (flat meridian)", "flat radius"), 4.0, 15.0),
        MetricSpec("k1_axis", "°", ("k1 axis", "k1/r1 axis", "eje k1", "flat axis"), 0.0, 180.0),
        MetricSpec("k2", "D", ("k2", "steep k", "k2 (steep meridian)", "k curvo"), 25.0, 65.0),
        MetricSpec("r2", "mm", ("r2", "r2 (steep meridian)", "steep radius"), 4.0, 15.0),
        MetricSpec("k2_axis", "°", ("k2 axis", "k2/r2 axis", "eje k2", "steep axis"), 0.0, 180.0),
        MetricSpec("kav", "D", ("kav", "kav (spherical equivalent)", "km", "k mean", "mean k"), 25.0, 65.0),
        MetricSpec("rav", "mm", ("rav", "rav (spherical equivalent)", "mean radius"), 4.0, 15.0),
        MetricSpec("ast", "D", ("ast", "+ast", "astigmatism", "+ast (astigmatism)", "cyl", "cilindro"), -15.0, 15.0),
        MetricSpec("ast_axis", "°", ("ast axis", "+ast axis", "astigmatism axis", "eje astigmatismo"), 0.0, 180.0),
    ),
    "pentacam": (
        MetricSpec("k1", "D", ("k1", "k1 front", "k1 anterior", "flat k"), 25.0, 65.0),
        MetricSpec("k2", "D", ("k2", "k2 front", "k2 anterior", "steep k"), 25.0, 65.0),
        MetricSpec("kmax", "D", ("kmax", "k max", "kmax (front)", "k máx. (front)", "k max (front)"), 25.0, 85.0),
        MetricSpec("km", "D", ("km", "km anterior", "k mean", "mean k", "kav"), 25.0, 65.0),
        MetricSpec("ast", "D", ("ast", "+ast", "astig", "astigmatism", "astig anterior"), -15.0, 15.0),
        MetricSpec("ast_axis", "°", ("ast axis", "+ast axis", "axis", "eje (curvo) anterior", "eje anterior (curvo)"), 0.0, 180.0),
        MetricSpec("k1_post", "D", ("k1 posterior", "k1 back"), -10.0, -3.0),
        MetricSpec("k2_post", "D", ("k2 posterior", "k2 back"), -10.0, -3.0),
        MetricSpec("km_post", "D", ("km posterior", "km back"), -10.0, -3.0),
        MetricSpec("ast_post", "D", ("astig posterior", "ast posterior"), -5.0, 5.0),
        MetricSpec("ast_axis_post", "°", ("eje (curvo) posterior", "eje posterior (curvo)"), 0.0, 180.0),
        MetricSpec("rf_ant", "mm", ("rf anterior", "rf front"), 4.0, 15.0),
        MetricSpec("rs_ant", "mm", ("rs anterior", "rs front"), 4.0, 15.0),
        MetricSpec("rm_ant", "mm", ("rm anterior", "rm front"), 4.0, 15.0),
        MetricSpec("cct", "µm", ("cct", "pachy apex", "paquimetria central", "paquimetria apex", "paqui vértice n.", "paqui vertice n."), 300.0, 800.0),
        MetricSpec("pachy_thinnest", "µm", ("pachy thinnest", "thinnest loc", "thinnest", "paquimetria minima", "paqui. mín.", "paqui. min.", "paqui posición más fina", "paqui posicion mas fina", "posición más fina (paqui)", "posicion mas fina (paqui)", "c posición más fina", "c posicion mas fina"), 250.0, 800.0),
        MetricSpec("pachy_pupil", "µm", ("paqui centro pupila", "centro pupila (paqui)", "pachy pupil"), 300.0, 800.0),
        MetricSpec("acd", "mm", ("acd", "a.c. depth", "anterior chamber depth", "prof. cámara ant", "prof. camara ant", "prof. cámara ant (int.)", "prof. camara ant (int.)"), 1.0, 6.0),
        MetricSpec("acv", "mm³", ("acv", "chamber volume", "volumen cámara", "volumen camara"), 30.0, 400.0),
        MetricSpec("corneal_volume", "mm³", ("corneal volume", "volumen córnea", "volumen cornea"), 30.0, 100.0),
        MetricSpec("aca", "°", ("aca", "chamber angle", "angle", "ángulo", "angulo", "ángulo de cámara", "angulo de camara"), 5.0, 65.0),
        MetricSpec("pupil_diameter", "mm", ("diám. pupil", "diam. pupil", "pupil diameter"), 1.0, 10.0),
        MetricSpec("corneal_diameter", "mm", ("ø córnea", "ø cornea", "corneal diameter", "wtw"), 8.0, 16.0),
        MetricSpec("q_value_ant", None, ("q (30°) anterior", "q anterior", "q value"), -2.0, 2.0),
        MetricSpec("bad_d", None, ("bad d", "bad_d", "d index", "belin/ambrosio d"), -2.0, 25.0),
        MetricSpec("df", None, ("df",), -3.0, 25.0),
        MetricSpec("db", None, ("db",), -3.0, 25.0),
        MetricSpec("dp", None, ("dp",), -3.0, 25.0),
        MetricSpec("dt", None, ("dt",), -3.0, 25.0),
        MetricSpec("da", None, ("da",), -3.0, 25.0),
        MetricSpec("art_max", "µm", ("art max", "art_max", "artmax"), 50.0, 1500.0),
        MetricSpec("ppi_min", None, ("índice de progresión mín", "indice de progresion min"), 0.0, 5.0),
        MetricSpec("ppi_avg", None, ("índice de progresión media", "indice de progresion media", "índice medio de progresión", "indice medio de progresion"), 0.0, 5.0),
        MetricSpec("ppi_max", None, ("índice de progresión máx", "indice de progresion max", "índice máximo de progresión", "indice maximo de progresion"), 0.0, 5.0),
        MetricSpec("ele_front", "µm", ("ele.front.", "elevación (frontal)", "elevacion (frontal)"), -100.0, 200.0),
        MetricSpec("ele_post", "µm", ("ele.post.", "elevación (posterior)", "elevacion (posterior)"), -100.0, 200.0),
        MetricSpec("isv", None, ("isv",), 0.0, 250.0),
        MetricSpec("iva", None, ("iva",), 0.0, 3.0),
        MetricSpec("ki", None, ("ki",), 0.5, 2.0),
        MetricSpec("cki", None, ("cki",), 0.5, 2.0),
        MetricSpec("iha", None, ("iha",), 0.0, 100.0),
        MetricSpec("ihd", None, ("ihd",), 0.0, 1.0),
        MetricSpec("rmin", None, ("rmin",), 4.0, 12.0),
        MetricSpec("kisa", None, ("kisa",), 0.0, 5000.0),
        MetricSpec("pns", None, ("pns",), 0.0, 10.0),
        MetricSpec("tkc", None, ("tkc",), None, None),
        MetricSpec("rms_total", "µm", ("rms (tot.)", "rms (tot.) aberrometry"), 0.0, 20.0),
        MetricSpec("rms_hoa", "µm", ("rms hoa",), 0.0, 10.0),
        MetricSpec("rms_loa", "µm", ("rms loa",), 0.0, 20.0),
        MetricSpec("z40", "µm", ("z 40 (aberr. esf.)", "z40"), -2.0, 2.0),
    ),
    "oct": (
        MetricSpec("cmt", "µm", ("cmt", "cst", "foveal thickness", "espesor foveal", "central subfield thickness"), 80.0, 1200.0),
        MetricSpec("rnfl_avg", "µm", ("rnfl", "rnfl avg", "rnfl average", "cfnr promedio"), 20.0, 200.0),
        MetricSpec("rnfl_sup", "µm", ("rnfl sup", "rnfl superior", "cfnr superior"), 20.0, 250.0),
        MetricSpec("rnfl_inf", "µm", ("rnfl inf", "rnfl inferior", "cfnr inferior"), 20.0, 250.0),
        MetricSpec("gcc_avg", "µm", ("gcc", "gcc avg", "gcc average", "gcl avg"), 20.0, 150.0),
    ),
    "specular_microscopy": (
        MetricSpec("ecd", "cells/mm²", ("cd", "ecd", "cd (center)", "cell density", "densidad celular"), 200.0, 5000.0),
        MetricSpec("cv", "%", ("cv", "cv (center)", "coeficiente variacion", "coefficient of variation"), 5.0, 90.0),
        MetricSpec("hex", "%", ("hex", "hex (center)", "6a", "hexagonality", "hexagonalidad"), 5.0, 100.0),
        MetricSpec("cct", "µm", ("cct", "cct (center)", "ct", "central corneal thickness", "paquimetria"), 300.0, 800.0),
        MetricSpec("cell_area_avg", "µm²", ("avg", "avg (center)", "average cell area", "area promedio"), 100.0, 2500.0),
        MetricSpec("cell_count", "cells", ("n", "n (center)", "cell count", "recuento"), 1.0, 2000.0),
        MetricSpec("cell_area_min", "µm²", ("min", "min (center)"), 20.0, 2000.0),
        MetricSpec("cell_area_max", "µm²", ("max", "max (center)"), 100.0, 5000.0),
        MetricSpec("cell_area_sd", "µm²", ("sd", "sd (center)"), 0.0, 1000.0),
    ),
}

_UNIT_MAP: Dict[str, str] = {
    "um": "µm",
    "μm": "µm",
    "micron": "µm",
    "microns": "µm",
    "deg": "°",
    "degree": "°",
    "degrees": "°",
    "cel/mm2": "cells/mm²",
    "cells/mm2": "cells/mm²",
    "cels/mm2": "cells/mm²",
    "cél/mm2": "cells/mm²",
    "mm3": "mm³",
    "um2": "µm²",
    "μm2": "µm²",
}

_TRAILING_UNIT_RE = re.compile(
    r"\s*(?:cells/mm²|cells/mm2|cel/mm2|cél/mm2|µm²|μm²|um2|mm³|mm3|µm|μm|um|mm|°|deg|d|%)$",
    re.IGNORECASE,
)
_STRICT_NUMBER_RE = re.compile(r"^[+-]?(?:\d+(?:[.,]\d+)?|[.,]\d+)$")
_WS_RE = re.compile(r"\s+")
_PAREN_EYE_RE = re.compile(r"\b(od|oi|os|re|le)\b", re.IGNORECASE)


def _normalize_label(raw_name: str) -> str:
    txt = (raw_name or "").strip().lower()
    txt = _PAREN_EYE_RE.sub("", txt)
    txt = _WS_RE.sub(" ", txt).strip()
    return txt


def normalize_unit(unit: Optional[str]) -> Optional[str]:
    if unit is None:
        return None
    cleaned = unit.strip()
    if not cleaned:
        return None
    return _UNIT_MAP.get(cleaned.lower(), cleaned)


def parse_numeric_value(raw_value: object) -> Optional[float]:
    """
    Parseo numérico estricto:
    - Acepta int/float finitos directamente.
    - En strings, recorta espacios y sufijos de unidad conocidos.
    - Acepta signo `+`/`-` y `.` o `,` como separador decimal.
    - Devuelve `None` ante rangos (`> 3.0`), texto o valores ilegibles.
    """
    if raw_value is None or isinstance(raw_value, bool):
        return None
    if isinstance(raw_value, (int, float)):
        val = float(raw_value)
        if val != val:  # NaN
            return None
        return val
    txt = str(raw_value).strip()
    if not txt:
        return None
    txt = _TRAILING_UNIT_RE.sub("", txt).strip()
    if not _STRICT_NUMBER_RE.match(txt):
        return None
    normalized = txt.replace(",", ".")
    try:
        return float(normalized)
    except ValueError:
        return None


def get_metric_spec(metric_code: str, study_type: str) -> Optional[MetricSpec]:
    specs = METRIC_CATALOG.get(study_type) or ()
    for spec in specs:
        if spec.metric_code == metric_code:
            return spec
    return None


def normalize_metric_code(raw_name: str, study_type: str) -> Tuple[str, Optional[MetricSpec]]:
    """Resuelve `metric_code` canónico dentro del scope de `study_type`."""
    specs = METRIC_CATALOG.get(study_type)
    if not specs:
        return "unmapped", None

    cleaned = _normalize_label(raw_name)
    if not cleaned:
        return "unmapped", None

    # 1) Coincidencia exacta por código o alias
    for spec in specs:
        if cleaned == spec.metric_code or cleaned in spec.aliases:
            return spec.metric_code, spec

    # 2) Coincidencia quitando contenido entre paréntesis (ej. "K1 (Flat)" -> "k1")
    without_parens = _WS_RE.sub(" ", re.sub(r"\([^)]*\)", "", cleaned)).strip()
    if without_parens:
        for spec in specs:
            if without_parens == spec.metric_code or without_parens in spec.aliases:
                return spec.metric_code, spec

    return "unmapped", None


def is_out_of_plausible_range(
    value_numeric: Optional[float],
    metric_code: str,
    study_type: str,
) -> bool:
    if value_numeric is None or metric_code == "unmapped":
        return False
    spec = get_metric_spec(metric_code, study_type)
    if not spec:
        return False
    if spec.min_plausible is not None and value_numeric < spec.min_plausible:
        return True
    if spec.max_plausible is not None and value_numeric > spec.max_plausible:
        return True
    return False


def normalize_study_metrics(study: object) -> object:
    """
    Normaliza in-place (sobre copia) las métricas de un `ExtractedStudyResult`.
    Se ejecuta inmediatamente después de `_merge_chunk_results()` y antes de
    `_build_reasoning_prompt()`.
    """
    study_type = getattr(study, "study_type", "other")
    if study_type == "auto":
        study_type = "other"

    def _normalize_eye(eye_findings: object) -> None:
        metrics = getattr(eye_findings, "metrics", None) or []
        for m in metrics:
            code, spec = normalize_metric_code(m.name, study_type)
            raw_text = (
                m.value_text
                if getattr(m, "value_text", None) is not None
                else str(m.value)
            )
            num_val = parse_numeric_value(raw_text)
            norm_unit = normalize_unit(m.unit)
            if norm_unit is None and spec and spec.canonical_unit:
                norm_unit = spec.canonical_unit

            m.metric_code = code
            m.value_text = raw_text
            m.value_numeric = num_val
            m.unit = norm_unit

    if getattr(study, "od", None) is not None:
        _normalize_eye(study.od)
    if getattr(study, "oi", None) is not None:
        _normalize_eye(study.oi)
    return study
