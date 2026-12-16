import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app import db, main  # noqa: E402


class _FakeQuery:
    def __init__(self, table_name: str, rows_by_table: dict, calls_log: list):
        self.table_name = table_name
        self.rows_by_table = rows_by_table
        self.calls_log = calls_log
        self._range = None
        self._filters = []

    def select(self, cols: str):
        self.calls_log.append((self.table_name, "select", cols))
        return self

    def eq(self, col: str, val):
        self._filters.append(("eq", col, val))
        return self

    def neq(self, col: str, val):
        self._filters.append(("neq", col, val))
        return self

    def in_(self, col: str, vals):
        self.calls_log.append((self.table_name, "in_", col, len(vals)))
        return self

    def gte(self, col: str, val):
        return self

    def lte(self, col: str, val):
        return self

    def order(self, col: str, desc: bool = False):
        return self

    def range(self, start: int, end: int):
        self._range = (start, end)
        self.calls_log.append((self.table_name, "range", start, end))
        return self

    def execute(self):
        rows = list(self.rows_by_table.get(self.table_name, []))
        if self._range is not None:
            start, end = self._range
            rows = rows[start : end + 1]
        return SimpleNamespace(data=rows)


class _FakeSupabase:
    def __init__(self, rows_by_table: dict, calls_log: list):
        self.rows_by_table = rows_by_table
        self.calls_log = calls_log

    def table(self, name: str):
        return _FakeQuery(name, self.rows_by_table, self.calls_log)


def test_get_pipeline_quirurgico_paginates_over_1000_presupuestos_without_80_id_chunks():
    presupuestos_rows = [
        {"id": f"p-{i}", "asesoria_id": f"a-{i}"}
        for i in range(1050)
    ]
    asesorias_rows = [
        {
            "id": "a-1049",
            "estado": "confirmado",
            "presupuesto_id": "p-1049",
            "monto_estimado": 1000,
            "moneda": "ARS",
            "pacientes": {"id": "pac-1", "nombre": "Test"},
        }
    ]
    rows_by_table = {
        "asesorias_quirurgicas": asesorias_rows,
        "turnos_quirofano": [],
        "presupuestos": presupuestos_rows,
    }
    calls_log = []
    fake_sb = _FakeSupabase(rows_by_table, calls_log)

    with patch.object(db, "supabase", fake_sb), patch.object(
        db, "get_configuracion_quirurgica", return_value={"sla_dias_alerta": 3, "sla_dias_critico": 6}
    ):
        res = db.get_pipeline_quirurgico()

    # No debe usar bucles in_ de 80 IDs sobre presupuestos
    assert not any(c[0] == "presupuestos" and c[1] == "in_" for c in calls_log)
    # Debe paginar con .range(0, 999) y .range(1000, 1999) para no truncar > 1000 filas
    presup_ranges = [c for c in calls_log if c[0] == "presupuestos" and c[1] == "range"]
    assert presup_ranges == [("presupuestos", "range", 0, 999), ("presupuestos", "range", 1000, 1999)]

    confirmados = res["etapas"]["confirmado"]
    assert len(confirmados) == 1
    assert confirmados[0]["presupuesto_aprobado"] is True


def test_listar_turnos_quirofano_applies_default_date_window():
    captured = {}

    def _fake_get_turnos(**kwargs):
        captured.update(kwargs)
        return []

    with patch.object(main, "get_turnos_quirofano", side_effect=_fake_get_turnos):
        res = main.listar_turnos_quirofano()

    assert res == {"success": True, "turnos": []}
    assert captured["fecha_desde"] is not None
    assert captured["fecha_hasta"] is not None
    assert captured["fecha_desde"] < captured["fecha_hasta"]


def test_get_turnos_quirofano_skips_lio_catalog_when_not_needed():
    rows_by_table = {
        "turnos_quirofano": [
            {
                "id": "t-1",
                "lio_propuesto": "SN60WF",
                "asesorias_quirurgicas": None,
                "checklist_prequirurgico": None,
            }
        ]
    }
    calls_log = []
    fake_sb = _FakeSupabase(rows_by_table, calls_log)

    with patch.object(db, "supabase", fake_sb), patch.object(
        db, "obtener_lios_comerciales", side_effect=AssertionError("No debe llamarse si lio_propuesto ya existe")
    ), patch.object(db, "_hidratar_lio_metadata_turno", side_effect=lambda r, lios_cache=None: r):
        res = db.get_turnos_quirofano(fecha_desde="2026-12-01", fecha_hasta="2026-12-31")

    assert len(res) == 1
    assert res[0]["id"] == "t-1"
