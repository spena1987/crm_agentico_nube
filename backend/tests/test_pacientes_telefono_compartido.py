"""
Tests para validar soporte de teléfonos compartidos entre familiares/hermanos
sin sobrescritura ni fusión destructiva de expedientes formales de Geclisa.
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
        self._filters = []
        self._payload = None
        self._limit = None

    def select(self, *_args, **_kwargs):
        self._op = "select"
        return self

    def insert(self, payload):
        self._op = "insert"
        self._payload = deepcopy(payload)
        return self

    def update(self, payload):
        self._op = "update"
        self._payload = deepcopy(payload)
        return self

    def delete(self):
        self._op = "delete"
        return self

    def eq(self, col, val):
        self._filters.append((col, val))
        return self

    def limit(self, n):
        self._limit = n
        return self

    def execute(self):
        rows = self._store.setdefault(self._table, [])
        if self._op == "insert":
            new_row = deepcopy(self._payload)
            if "id" not in new_row:
                new_row["id"] = f"{self._table}-{len(rows) + 1}"
            rows.append(new_row)
            return _FakeResult([deepcopy(new_row)])

        matched = [
            r for r in rows
            if all(r.get(col) == val for col, val in self._filters)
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

        if self._op == "delete":
            self._store[self._table] = [r for r in rows if r not in matched]
            return _FakeResult([deepcopy(r) for r in matched])

        return _FakeResult([])


class _FakeSupabase:
    def __init__(self, initial_store=None):
        self.store = initial_store if initial_store is not None else {
            "pacientes": [],
            "presupuestos": [],
            "conversaciones": [],
            "mensajes": [],
            "asesorias_quirurgicas": [],
            "turnos_quirofano": [],
            "estudios_tecnicos": [],
        }

    def table(self, name):
        return _FakeTableQuery(self.store, name)


class TestPacientesTelefonoCompartido(unittest.TestCase):
    def test_dos_hermanos_con_mismo_telefono_crean_dos_fichas(self):
        fake_sb = _FakeSupabase()
        jose = {
            "nombre_completo": "MOLINA RIZZO, JOSE JOAQUIN",
            "dni": "59079571",
            "ficha_id": 357879,
            "nro_hc": "527929",
            "telefono": "5492612403879",
        }
        ana = {
            "nombre_completo": "MOLINA RIZZO, ANA TERESITA",
            "dni": "58017829",
            "ficha_id": 370657,
            "nro_hc": "531903",
            "telefono": "5492612403879",
        }

        with patch.object(db, "supabase", fake_sb):
            pac_jose = db.crear_o_actualizar_paciente_geclisa(jose)
            pac_ana = db.crear_o_actualizar_paciente_geclisa(ana)

        self.assertIsNotNone(pac_jose)
        self.assertIsNotNone(pac_ana)
        self.assertNotEqual(pac_jose["id"], pac_ana["id"])
        self.assertEqual(len(fake_sb.store["pacientes"]), 2)
        fichas = {p["geclisa_ficha_id"] for p in fake_sb.store["pacientes"]}
        self.assertEqual(fichas, {357879, 370657})

    def test_contacto_provisional_sin_dni_ni_ficha_si_se_reutiliza(self):
        fake_sb = _FakeSupabase()
        fake_sb.store["pacientes"].append({
            "id": "prov-1",
            "nombre": "Paciente 3879",
            "telefono": "5492612403879",
            "dni": None,
            "geclisa_ficha_id": None,
        })
        jose = {
            "nombre_completo": "MOLINA RIZZO, JOSE JOAQUIN",
            "dni": "59079571",
            "ficha_id": 357879,
            "nro_hc": "527929",
            "telefono": "5492612403879",
        }

        with patch.object(db, "supabase", fake_sb):
            pac = db.crear_o_actualizar_paciente_geclisa(jose)

        self.assertEqual(pac["id"], "prov-1")
        self.assertEqual(len(fake_sb.store["pacientes"]), 1)
        self.assertEqual(fake_sb.store["pacientes"][0]["geclisa_ficha_id"], 357879)

    def test_vincular_no_fusiona_ni_elimina_otra_ficha_formal_geclisa(self):
        fake_sb = _FakeSupabase()
        fake_sb.store["pacientes"].extend([
            {
                "id": "pac-jose",
                "nombre": "MOLINA RIZZO, JOSE JOAQUIN",
                "dni": "59079571",
                "geclisa_ficha_id": 357879,
                "telefono": "5492612403879",
            },
            {
                "id": "pac-ana",
                "nombre": "MOLINA RIZZO, ANA TERESITA",
                "dni": "58017829",
                "geclisa_ficha_id": 370657,
                "telefono": "5492612403879",
            },
        ])
        fake_sb.store["asesorias_quirurgicas"].append({
            "id": "qx-ana",
            "paciente_id": "pac-ana",
            "codigo_caso": "QX-26-1394",
        })

        with patch.object(db, "supabase", fake_sb):
            res = db.vincular_o_fusionar_paciente_con_geclisa(
                paciente_temporal_id="pac-ana",
                datos_geclisa={
                    "nombre_completo": "MOLINA RIZZO, JOSE JOAQUIN",
                    "dni": "59079571",
                    "geclisa_ficha_id": 357879,
                    "nro_hc": "527929",
                },
                telefono_whatsapp="5492612403879",
            )

        self.assertEqual(res["id"], "pac-jose")
        self.assertEqual(len(fake_sb.store["pacientes"]), 2)
        self.assertEqual(fake_sb.store["asesorias_quirurgicas"][0]["paciente_id"], "pac-ana")


if __name__ == "__main__":
    unittest.main()
