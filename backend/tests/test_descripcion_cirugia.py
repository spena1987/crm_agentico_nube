import sys
from pathlib import Path
from unittest.mock import patch

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app import db  # noqa: E402
from app.services import markdown_utils, pdf_service  # noqa: E402


class _FakeResp:
    def __init__(self, data):
        self.data = data


class _FakeQuery:
    def __init__(self, table_name: str, tables_data: dict, calls: list):
        self.table_name = table_name
        self.tables_data = tables_data
        self.calls = calls
        self._op = "select"
        self._payload = None
        self._filters = []
        self._limit = None

    def select(self, *args, **kwargs):
        self._op = "select"
        return self

    def insert(self, payload):
        self._op = "insert"
        self._payload = payload
        return self

    def update(self, payload):
        self._op = "update"
        self._payload = payload
        return self

    def delete(self):
        self._op = "delete"
        return self

    def eq(self, col, val):
        self._filters.append(("eq", col, val))
        return self

    def in_(self, col, vals):
        self._filters.append(("in", col, list(vals)))
        return self

    @property
    def not_(self):
        return self

    def is_(self, col, val):
        self._filters.append(("not_is", col, val))
        return self

    def order(self, *args, **kwargs):
        return self

    def limit(self, n):
        self._limit = n
        return self

    def execute(self):
        self.calls.append((self._op, self.table_name, self._payload, list(self._filters)))
        if self._op == "insert":
            row = dict(self._payload) if isinstance(self._payload, dict) else dict(self._payload[0])
            row.setdefault("id", f"{self.table_name}-new-1")
            return _FakeResp([row])
        if self._op == "update":
            rows = self.tables_data.get(self.table_name, [])
            if rows:
                updated = dict(rows[0])
                updated.update(self._payload or {})
                return _FakeResp([updated])
            return _FakeResp([{"id": "updated-1", **(self._payload or {})}])

        rows = list(self.tables_data.get(self.table_name, []))
        for kind, col, val in self._filters:
            if kind == "eq":
                rows = [r for r in rows if r.get(col) == val]
            elif kind == "in":
                rows = [r for r in rows if r.get(col) in val]
            elif kind == "not_is" and val == "null":
                rows = [r for r in rows if r.get(col) is not None]
        if self._limit is not None:
            rows = rows[: self._limit]
        return _FakeResp(rows)


class _FakeSupabase:
    def __init__(self, tables_data: dict):
        self.tables_data = tables_data
        self.calls = []

    def table(self, name: str):
        return _FakeQuery(name, self.tables_data, self.calls)


def test_resolver_por_codigo_y_fallback_nombre():
    fake_sb = _FakeSupabase(
        {
            "nomenclador_practicas": [
                {
                    "id": "p-ars",
                    "codigo": " 20101 ",
                    "nombre": "Facoemulsificación con LIO",
                    "activo": True,
                    "descripcion_cirugia_plantilla_id": "tpl-1",
                    "plantillas_descripcion_cirugia": {
                        "id": "tpl-1",
                        "nombre": "CATARATA CON LIO PLEGABLE",
                        "contenido": "Paso 1\nPaso 2",
                    },
                }
            ]
        }
    )
    with patch.object(db, "supabase", fake_sb):
        res_cod = db.resolver_descripcion_cirugia_por_practica(practica_codigo="20101")
        assert res_cod["encontrada"] is True
        assert res_cod["contenido"] == "Paso 1\nPaso 2"

        res_nom = db.resolver_descripcion_cirugia_por_practica(practica_nombre="facoemulsificacion con lio")
        assert res_nom["encontrada"] is True
        assert res_nom["plantilla_nombre"] == "CATARATA CON LIO PLEGABLE"

        res_none = db.resolver_descripcion_cirugia_por_practica(practica_codigo="99999", practica_nombre="Inexistente")
        assert res_none["encontrada"] is False
        assert res_none["contenido"] is None


def test_crear_turno_autocompleta_y_respeta_string_vacio_explicito():
    fake_sb = _FakeSupabase(
        {
            "nomenclador_practicas": [
                {
                    "id": "p-1",
                    "codigo": "20101",
                    "nombre": "Catarata",
                    "activo": True,
                    "descripcion_cirugia_plantilla_id": "tpl-1",
                    "plantillas_descripcion_cirugia": {
                        "id": "tpl-1",
                        "nombre": "CATARATA",
                        "contenido": "Antisepsia\nCierre sin punto",
                    },
                }
            ]
        }
    )
    with patch.object(db, "supabase", fake_sb):
        creado_auto = db.crear_turno_quirofano(
            {
                "paciente_id": "pac-1",
                "quirofano_id": "q-1",
                "fecha_cirugia": "2026-12-20",
                "hora_inicio": "09:00",
                "practica_codigo": "20101",
                "practica_nombre": "Catarata",
            }
        )
        assert creado_auto["descripcion_cirugia"] == "Antisepsia\nCierre sin punto"

        creado_vacio = db.crear_turno_quirofano(
            {
                "paciente_id": "pac-1",
                "quirofano_id": "q-1",
                "fecha_cirugia": "2026-12-20",
                "hora_inicio": "09:30",
                "practica_codigo": "20101",
                "practica_nombre": "Catarata",
                "descripcion_cirugia": "",
            }
        )
        assert creado_vacio["descripcion_cirugia"] == ""


def test_actualizar_notas_invalida_cache_y_no_propaga_descripcion_a_asesoria():
    fake_sb = _FakeSupabase(
        {
            "turnos_quirofano": [
                {
                    "id": "t-1",
                    "asesoria_id": "as-1",
                    "observaciones_intraoperatorias": "",
                    "descripcion_cirugia": "",
                }
            ]
        }
    )
    with patch.object(db, "supabase", fake_sb):
        res = db.actualizar_notas_intraoperatorias_turno(
            "t-1",
            notas="Sin complicaciones",
            descripcion_cirugia="Incisión 2.2 mm",
        )
        assert res["success"] is True

    turno_updates = [c for c in fake_sb.calls if c[0] == "update" and c[1] == "turnos_quirofano"]
    assert len(turno_updates) == 1
    assert turno_updates[0][2]["parte_quirurgico_pdf_url"] is None
    assert turno_updates[0][2]["descripcion_cirugia"] == "Incisión 2.2 mm"

    asesoria_updates = [c for c in fake_sb.calls if c[0] == "update" and c[1] == "asesorias_quirurgicas"]
    assert len(asesoria_updates) == 1
    assert "descripcion_cirugia" not in asesoria_updates[0][2]
    assert asesoria_updates[0][2]["observaciones_intraoperatorias"] == "Sin complicaciones"


def test_pdf_protocolo_escapa_xml_y_renderiza_sin_errores(tmp_path: Path):
    formatted = markdown_utils.formatear_texto_pdf("Incisión < 2.2 mm & I&A\nCierre")
    assert formatted == "Incisión &lt; 2.2 mm &amp; I&amp;A<br/>Cierre"

    out_pdf = tmp_path / "protocolo_test.pdf"
    turno = {
        "id": "t-pdf-1",
        "practica_nombre": "Faco & Implante <LIO>",
        "practica_codigo": "20101",
        "ojo": "OD",
        "fecha_cirugia": "2026-12-13",
        "hora_inicio": "10:00",
        "duracion_minutos": 20,
        "cirujano_nombre": "Pérez, Juan",
        "lleva_lente": True,
        "lente_tipo": "AcrySof <IQ> & Toric",
        "lente_dioptria": "+21.5",
        "observaciones": "Ayuno > 8hs & dilatación",
        "descripcion_cirugia": "Antisepsia & campo\n\nIncisión < 2.2 mm\nCierre sin punto",
        "observaciones_intraoperatorias": "Sin complicaciones & buena cámara",
    }
    paciente = {"apellido_nombre": "Gómez, Ana", "dni": "30111222", "obra_social": "OSDE"}

    with patch.object(pdf_service, "PDF_DIR", str(tmp_path)), patch.object(db, "obtener_prestador_por_cirujano", return_value=None):
        result_path = pdf_service.generar_pdf_parte_quirurgico(turno, paciente)

    generated_file = tmp_path / result_path
    assert generated_file.exists()
    assert generated_file.stat().st_size > 1000
