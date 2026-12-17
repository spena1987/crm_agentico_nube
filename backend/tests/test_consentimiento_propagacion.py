"""
Test unitario para verificar que al firmar un consentimiento sobre un turno cancelado/reemplazado,
la firma digital y el pdf_url se propagan automáticamente al turno activo de la misma asesoría.
"""

import os
import sys
import unittest
from copy import deepcopy
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import db


class _FakeResult:
    def __init__(self, data):
        self.data = data


class _FakeTableQuery:
    def __init__(self, store, table_name):
        self._store = store
        self._table = table_name
        self._op = "select"
        self._payload = None
        self._eq_filters = []
        self._neq_filters = []
        self._limit = None

    def select(self, *_args, **_kwargs):
        self._op = "select"
        return self

    def update(self, payload):
        self._op = "update"
        self._payload = deepcopy(payload)
        return self

    def eq(self, col, val):
        self._eq_filters.append((col, val))
        return self

    def neq(self, col, val):
        self._neq_filters.append((col, val))
        return self

    def limit(self, n):
        self._limit = n
        return self

    def execute(self):
        rows = self._store.get(self._table, [])
        matched = [
            r for r in rows
            if all(r.get(c) == v for c, v in self._eq_filters)
            and all(r.get(c) != v for c, v in self._neq_filters)
        ]
        if self._op == "select":
            if self._limit is not None:
                matched = matched[: self._limit]
            return _FakeResult([deepcopy(r) for r in matched])
        if self._op == "update":
            updated = []
            for r in matched:
                r.update(deepcopy(self._payload))
                updated.append(deepcopy(r))
            return _FakeResult(updated)
        return _FakeResult([])


class _FakeSupabase:
    def __init__(self, store):
        self.store = store

    def table(self, name):
        return _FakeTableQuery(self.store, name)


class TestConsentimientoPropagacion(unittest.TestCase):
    def test_firma_en_turno_cancelado_propaga_a_turno_activo_de_misma_asesoria(self):
        store = {
            "turnos_quirofano": [
                {
                    "id": "turno-cancelado",
                    "asesoria_id": "as-1",
                    "estado": "cancelado",
                    "ojo": "AO",
                    "consentimiento_estado": "enviado_whatsapp",
                    "consentimiento_pdf_url": None,
                },
                {
                    "id": "turno-activo",
                    "asesoria_id": "as-1",
                    "estado": "en_espera",
                    "ojo": "AO",
                    "consentimiento_estado": "pendiente_envio",
                    "consentimiento_pdf_url": None,
                },
            ],
            "asesorias_quirurgicas": [
                {
                    "id": "as-1",
                    "paciente_id": "pac-1",
                    "ojo": "AO",
                    "checklist_prequirurgico": {},
                }
            ],
        }
        fake_sb = _FakeSupabase(store)
        turno_token = {
            "id": "turno-cancelado",
            "asesoria_id": "as-1",
            "ojo": "AO",
            "practica_nombre": "REFRACTIVA LASER BILATERAL",
            "pacientes": {"nombre": "VIDELA, SOFIA BELEN", "dni": "44010805"},
        }

        with (
            patch.object(db, "supabase", fake_sb),
            patch.object(db, "get_consentimiento_by_token", return_value=turno_token),
            patch.object(db, "get_configuracion_quirofano", return_value={"plantillas_consentimiento": []}),
            patch.object(db, "get_practica_resumen_operativo", return_value=None),
            patch("app.services.pdf_service.generar_pdf_consentimiento_informado", return_value="consentimiento_test.pdf"),
        ):
            res = db.registrar_firma_consentimiento(
                token="tok-viejo",
                firma_base64="data:image/png;base64,AAA",
                ip_origen="127.0.0.1",
                user_agent="pytest",
            )

        self.assertTrue(res["success"])
        turno_activo = next(t for t in store["turnos_quirofano"] if t["id"] == "turno-activo")
        self.assertEqual(turno_activo["consentimiento_estado"], "firmado_digital")
        self.assertEqual(turno_activo["consentimiento_pdf_url"], "/static/consentimiento_test.pdf")
        self.assertTrue(store["asesorias_quirurgicas"][0]["checklist_prequirurgico"]["consentimiento_firmado"])


if __name__ == "__main__":
    unittest.main()
