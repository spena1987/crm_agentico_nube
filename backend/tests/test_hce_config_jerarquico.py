import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.services import historia_oftalmo_service as svc_mod
from app.services.historia_oftalmo_service import (
    ConflictError,
    DEFAULT_HCE_AJUSTES_GLOBALES,
    DEFAULT_ORDEN_MAESTRO_CUADROS,
    HistoriaOftalmoService,
)
from scripts.seed_hce_catalogos_pdf import merge_catalogo_items


class _FakeQuery:
    def __init__(self, rows):
        self._rows = rows
        self._eq_filters = {}
        self._op = "select"
        self._payload = None

    def select(self, *_args, **_kwargs):
        self._op = "select"
        return self

    def eq(self, col, val):
        self._eq_filters[col] = val
        return self

    def limit(self, *_args, **_kwargs):
        return self

    def update(self, payload):
        self._op = "update"
        self._payload = payload
        return self

    def insert(self, payload):
        self._op = "insert"
        self._payload = payload
        return self

    def execute(self):
        res = MagicMock()
        if self._op == "select":
            matched = [
                r for r in self._rows
                if all(r.get(k) == v for k, v in self._eq_filters.items())
            ]
            res.data = [dict(r) for r in matched]
            return res
        if self._op == "update":
            updated = []
            for r in self._rows:
                if all(r.get(k) == v for k, v in self._eq_filters.items()):
                    r.update(self._payload)
                    updated.append(dict(r))
            res.data = updated
            return res
        if self._op == "insert":
            self._rows.append(dict(self._payload))
            res.data = [dict(self._payload)]
            return res
        res.data = []
        return res


class _FakeSupabase:
    def __init__(self, tables):
        self._tables = tables

    def table(self, name):
        return _FakeQuery(self._tables.setdefault(name, []))


def test_get_hce_config_returns_defaults_when_ajustes_empty(monkeypatch):
    fake_db = _FakeSupabase({
        "hce_config_catalogos": [
            {"clave": "motivos", "items": [{"id": "m1", "label": "Control", "activo": True, "orden": 1}], "updated_at": "2026-12-01T00:00:00Z"}
        ],
        "hce_ajustes_globales": [],
    })
    monkeypatch.setattr(svc_mod, "supabase", fake_db)

    out = HistoriaOftalmoService.get_hce_config()
    assert "motivos" in out["catalogos"]
    assert out["ajustes_hce"]["hce_cuadros_base"]["orden_maestro"] == DEFAULT_ORDEN_MAESTRO_CUADROS
    assert out["ajustes_updated_at"]["hce_cuadros_base"] is None
    assert out["ajustes_updated_at"]["hce_motivo_categorias"] is None
    assert out["ajustes_updated_at"]["hce_cascada_clinica"] is None
    assert out["edit_window_hours"] == 24


def test_save_hce_ajuste_global_validations(monkeypatch):
    fake_db = _FakeSupabase({"hce_ajustes_globales": []})
    monkeypatch.setattr(svc_mod, "supabase", fake_db)

    # Allowlist
    with pytest.raises(ValueError, match="inválida"):
        HistoriaOftalmoService.save_hce_ajuste_global("otra_clave", {})

    # orden_maestro incompleto
    with pytest.raises(ValueError, match="16 claves"):
        HistoriaOftalmoService.save_hce_ajuste_global(
            "hce_cuadros_base",
            {"orden_maestro": ["motivo_observaciones"], "cuadros_basicos": []},
        )

    # motivo_observaciones fuera de índice 0
    bad_order = list(DEFAULT_ORDEN_MAESTRO_CUADROS)
    bad_order[0], bad_order[1] = bad_order[1], bad_order[0]
    with pytest.raises(ValueError, match="posición 0"):
        HistoriaOftalmoService.save_hce_ajuste_global(
            "hce_cuadros_base",
            {"orden_maestro": bad_order, "cuadros_basicos": []},
        )

    # motivo_observaciones prohibido en cuadros_excluir
    with pytest.raises(ValueError, match="no está permitido"):
        HistoriaOftalmoService.save_hce_ajuste_global(
            "hce_motivo_categorias",
            {"categorias": {"Controles": {"cuadros_extra": [], "cuadros_excluir": ["motivo_observaciones"], "es_postop": False}}},
        )

    # string en lugar de lista
    with pytest.raises(ValueError, match="lista"):
        HistoriaOftalmoService.save_hce_ajuste_global(
            "hce_motivo_categorias",
            {"categorias": {"Controles": {"cuadros_extra": "biomicroscopia", "cuadros_excluir": [], "es_postop": False}}},
        )


def test_save_hce_ajuste_global_optimistic_locking_and_first_write_race(monkeypatch):
    fake_db = _FakeSupabase({"hce_ajustes_globales": []})
    monkeypatch.setattr(svc_mod, "supabase", fake_db)

    # Primera escritura OK
    saved = HistoriaOftalmoService.save_hce_ajuste_global(
        "hce_cascada_clinica",
        {"motivo_a_dx": {"Glaucoma": ["Glaucoma"]}, "dx_a_conducta": {}},
        expected_updated_at=None,
        user_id="u1",
    )
    assert saved["clave"] == "hce_cascada_clinica"
    assert saved["updated_at"]

    # Primera escritura concurrente con expected_updated_at=None sobre fila ya existente -> 409
    with pytest.raises(ConflictError):
        HistoriaOftalmoService.save_hce_ajuste_global(
            "hce_cascada_clinica",
            {"motivo_a_dx": {}, "dx_a_conducta": {}},
            expected_updated_at=None,
            user_id="u2",
        )

    # Timestamp desactualizado -> 409
    with pytest.raises(ConflictError):
        HistoriaOftalmoService.save_hce_ajuste_global(
            "hce_cascada_clinica",
            {"motivo_a_dx": {}, "dx_a_conducta": {}},
            expected_updated_at="2020-01-01T00:00:00+00:00",
            user_id="u2",
        )

    # Timestamp correcto -> OK
    upd = HistoriaOftalmoService.save_hce_ajuste_global(
        "hce_cascada_clinica",
        {"motivo_a_dx": {"Controles": ["Consulta general y refracción"]}, "dx_a_conducta": {}},
        expected_updated_at=saved["updated_at"],
        user_id="u2",
    )
    assert upd["valor"]["motivo_a_dx"] == {"Controles": ["Consulta general y refracción"]}


def test_save_hce_config_motivos_herencia_validation(monkeypatch):
    fake_db = _FakeSupabase({"hce_config_catalogos": []})
    monkeypatch.setattr(svc_mod, "supabase", fake_db)

    with pytest.raises(ValueError, match="herencia_modo inválido"):
        HistoriaOftalmoService.save_hce_config(
            "motivos",
            [{"id": "m1", "label": "Test", "activo": True, "orden": 1, "herencia_modo": "otro"}],
        )

    with pytest.raises(ValueError, match="lista"):
        HistoriaOftalmoService.save_hce_config(
            "motivos",
            [{"id": "m1", "label": "Test", "activo": True, "orden": 1, "cuadros_extra": "fondo_ojo"}],
        )

    # herencia_modo None (legacy) permitido
    ok = HistoriaOftalmoService.save_hce_config(
        "motivos",
        [{"id": "m1", "label": "Legacy", "activo": True, "orden": 1, "cuadros_default": ["agudeza_visual"]}],
    )
    assert ok["items"][0]["label"] == "Legacy"


def test_put_ajuste_global_endpoint_rbac_requires_auth():
    from fastapi.testclient import TestClient
    from app.main import app

    client = TestClient(app)
    resp = client.put(
        "/api/oftalmo/config/ajustes/hce_cascada_clinica",
        json={"valor": DEFAULT_HCE_AJUSTES_GLOBALES["hce_cascada_clinica"], "expected_updated_at": None},
    )
    assert resp.status_code in (401, 403)


def test_seed_merge_idempotent_and_materializes_legacy():
    existing = [
        {
            "id": "mot_fb_1",
            "label": "Quiere operarse de cataratas",
            "activo": True,
            "orden": 1,
            "cuadros_default": ["agudeza_visual", "biomicroscopia"],
        },
        {
            "id": "mot_fb_2",
            "label": "Ojo rojo",
            "activo": False,  # desactivado intencionalmente
            "orden": 2,
            "cuadros_default": ["biomicroscopia"],
        },
        {
            "id": "mot_fb_3",
            "label": "Control postoperatorio",
            "activo": True,
            "orden": 3,
            "cuadros_default": ["agudeza_visual"],
        },
    ]
    pdf_entries = [
        ("Ojo rojo", "Molestias oculares"),
        ("Control de rutina / control anual", "Controles"),
    ]

    merged1, stats1 = merge_catalogo_items("motivos", existing, pdf_entries)
    assert stats1["added"] == 1  # Ojo rojo NO se duplica aunque esté inactivo
    assert stats1["updated_group"] == 1  # Ojo rojo completa grupo
    assert stats1["materialized_legacy"] == 3  # los 3 legacy materializan cuadros implícitos

    cat_item = next(i for i in merged1 if i["id"] == "mot_fb_1")
    assert "lentes_anteriores" in cat_item["cuadros_default"]
    assert "examen_sensoriomotor" in cat_item["cuadros_default"]
    assert "conducta" in cat_item["cuadros_default"]

    rojo_item = next(i for i in merged1 if i["id"] == "mot_fb_2")
    assert rojo_item["activo"] is False
    assert rojo_item["grupo"] == "Molestias oculares"
    assert "conducta" in rojo_item["cuadros_default"]

    postop_item = next(i for i in merged1 if i["id"] == "mot_fb_3")
    assert "datos_cirugia_postop" in postop_item["cuadros_default"]
    assert "conducta" in postop_item["cuadros_default"]

    new_item = next(i for i in merged1 if i["label"] == "Control de rutina / control anual")
    assert new_item["herencia_modo"] == "inherit"
    assert len(new_item["cuadros_default"]) > 0

    # Segunda corrida debe ser 100% idempotente
    merged2, stats2 = merge_catalogo_items("motivos", merged1, pdf_entries)
    assert stats2["added"] == 0
    assert stats2["updated_group"] == 0
    assert stats2["materialized_legacy"] == 0
    assert len(merged2) == len(merged1)
