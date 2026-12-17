"""
Tests unitarios para paginación Tail-First de mensajes, cursor compuesto (before, before_id),
filtrado server-side (`q`) y sincronización incremental (`since`) en conversaciones.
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
        self._filters = []
        self._ilike_filters = []
        self._in_filters = []
        self._gt_filters = []
        self._lt_filters = []
        self._or_expr = None
        self._orders = []
        self._limit = None
        self._range = None

    def select(self, *_args, **_kwargs):
        return self

    def eq(self, col, val):
        self._filters.append((col, val))
        return self

    @property
    def not_(self):
        parent = self

        class _NotHelper:
            def is_(self, col, val):
                if val == "null":
                    parent._filters.append((f"__not_null__{col}", True))
                return parent

        return _NotHelper()

    def ilike(self, col, pattern):
        self._ilike_filters.append((col, pattern))
        return self

    def in_(self, col, vals):
        self._in_filters.append((col, set(vals)))
        return self

    def gt(self, col, val):
        self._gt_filters.append((col, val))
        return self

    def lt(self, col, val):
        self._lt_filters.append((col, val))
        return self

    def or_(self, expr):
        self._or_expr = expr
        return self

    def order(self, col, desc=False):
        self._orders.append((col, desc))
        return self

    def limit(self, n):
        self._limit = n
        return self

    def range(self, start, end):
        self._range = (start, end)
        return self

    def _matches_or(self, row):
        if not self._or_expr:
            return True
        expr = self._or_expr
        if self._table == "pacientes" and ".ilike.%" in expr:
            # Soporta tanto nombre/dni/telefono como dni/telefono
            parts = expr.split(",")
            return any(
                part.split(".ilike.%")[1].rstrip("%").lower() in str(row.get(part.split(".ilike.%")[0]) or "").lower()
                for part in parts
                if ".ilike.%" in part
            )
        if self._table == "mensajes" and "created_at.lt." in expr:
            # e.g. created_at.lt.2026-12-10T10:00:00,and(created_at.eq.2026-12-10T10:00:00,id.lt.m2)
            before_ts = expr.split("created_at.lt.")[1].split(",")[0]
            before_id = expr.split("id.lt.")[1].rstrip(")")
            ts = str(row.get("created_at") or "")
            rid = str(row.get("id") or "")
            return ts < before_ts or (ts == before_ts and rid < before_id)
        return True

    def execute(self):
        rows = [deepcopy(r) for r in self._store.get(self._table, [])]
        matched = []
        for r in rows:
            ok = True
            for col, val in self._filters:
                if col.startswith("__not_null__"):
                    real_col = col[len("__not_null__"):]
                    if r.get(real_col) is None:
                        ok = False
                        break
                elif r.get(col) != val:
                    ok = False
                    break
            if not ok:
                continue
            for col, pat in self._ilike_filters:
                needle = str(pat).strip("%").lower()
                if needle not in str(r.get(col) or "").lower():
                    ok = False
                    break
            if not ok:
                continue
            for col, vals in self._in_filters:
                if r.get(col) not in vals:
                    ok = False
                    break
            if not ok:
                continue
            for col, val in self._gt_filters:
                if str(r.get(col) or "") <= str(val):
                    ok = False
                    break
            if not ok:
                continue
            for col, val in self._lt_filters:
                if str(r.get(col) or "") >= str(val):
                    ok = False
                    break
            if not ok:
                continue
            if not self._matches_or(r):
                continue
            matched.append(r)

        for col, desc in reversed(self._orders):
            matched.sort(key=lambda r: str(r.get(col) or ""), reverse=desc)

        if self._range is not None:
            start, end = self._range
            matched = matched[start : end + 1]
        elif self._limit is not None:
            matched = matched[: self._limit]

        return _FakeResult(matched)


class _FakeSupabase:
    def __init__(self, store):
        self.store = store

    def table(self, name):
        return _FakeTableQuery(self.store, name)


class TestConversacionesPaginacion(unittest.TestCase):
    def test_mensajes_paginacion_tail_first_y_cursor_compuesto(self):
        store = {
            "mensajes": [
                {"id": "m1", "conversacion_id": "c1", "linea": "linea_1", "created_at": "2026-12-10T10:00:00+00:00", "contenido": "1"},
                {"id": "m2", "conversacion_id": "c1", "linea": "linea_1", "created_at": "2026-12-10T10:01:00+00:00", "contenido": "2"},
                {"id": "m3", "conversacion_id": "c1", "linea": "linea_1", "created_at": "2026-12-10T10:01:00+00:00", "contenido": "3"},
                {"id": "m4", "conversacion_id": "c1", "linea": "linea_1", "created_at": "2026-12-10T10:02:00+00:00", "contenido": "4"},
            ]
        }
        fake_sb = _FakeSupabase(store)
        with patch.object(db, "supabase", fake_sb):
            # Compatibilidad legacy (paginated=False sin limit)
            all_msgs = db.obtener_mensajes_conversacion("c1")
            self.assertEqual([m["id"] for m in all_msgs], ["m1", "m2", "m3", "m4"])

            # Primera página (últimos 2 mensajes, orden ASC)
            p1 = db.obtener_mensajes_conversacion("c1", limit=2, paginated=True)
            self.assertTrue(p1["has_more"])
            self.assertEqual([m["id"] for m in p1["items"]], ["m3", "m4"])
            self.assertEqual(p1["next_cursor"]["id"], "m3")

            # Segunda página usando cursor compuesto (mismo timestamp m2 y m3)
            p2 = db.obtener_mensajes_conversacion(
                "c1",
                limit=2,
                before=p1["next_cursor"]["created_at"],
                before_id=p1["next_cursor"]["id"],
                paginated=True,
            )
            self.assertFalse(p2["has_more"])
            self.assertEqual([m["id"] for m in p2["items"]], ["m1", "m2"])
            self.assertIsNone(p2["next_cursor"])

    def test_conversaciones_busqueda_q_y_since(self):
        store = {
            "pacientes": [
                {"id": "p1", "nombre": "ANA TERESITA", "dni": "58017829", "telefono": "5492612403879"},
                {"id": "p2", "nombre": "CARLOS GOMEZ", "dni": "20111222", "telefono": "5492615550000"},
            ],
            "conversaciones": [
                {
                    "id": "c1",
                    "paciente_id": "p1",
                    "archivada": True,
                    "estado_gestion": "RESUELTO",
                    "ultimo_mensaje": "Gracias",
                    "ultimo_mensaje_at": "2026-12-10T09:00:00+00:00",
                    "updated_at": "2026-12-10T09:00:00+00:00",
                    "unread_count": 0,
                    "metadata_json": {},
                },
                {
                    "id": "c2",
                    "paciente_id": "p2",
                    "archivada": False,
                    "estado_gestion": "SIN_ASIGNAR",
                    "ultimo_mensaje": "Hola",
                    "ultimo_mensaje_at": "2026-12-10T11:00:00+00:00",
                    "updated_at": "2026-12-10T11:00:00+00:00",
                    "unread_count": 1,
                    "metadata_json": {},
                },
            ],
            "usuarios_perfil": [],
            "patient_conversations": [],
        }
        fake_sb = _FakeSupabase(store)
        with patch.object(db, "supabase", fake_sb):
            # Búsqueda por q en cerradas (multi-token sin importar orden y teléfono con espacios/guiones)
            res_q = db.obtener_conversaciones(solo_archivadas=True, limit=20, q="teresita")
            self.assertEqual([c["id"] for c in res_q], ["c1"])

            res_multi = db.obtener_conversaciones(solo_archivadas=True, limit=20, q="teresita ana")
            self.assertEqual([c["id"] for c in res_multi], ["c1"])

            res_tel = db.obtener_conversaciones(solo_archivadas=True, limit=20, q="261 240-3879")
            self.assertEqual([c["id"] for c in res_tel], ["c1"])

            # Búsqueda sin coincidencias retorna lista vacía sin escanear conversaciones
            res_none = db.obtener_conversaciones(solo_archivadas=True, limit=20, q="inexistente_xyz")
            self.assertEqual(res_none, [])

            # Sync incremental por since
            res_since = db.obtener_conversaciones(incluir_archivadas=True, since="2026-12-10T10:00:00+00:00")
            self.assertEqual([c["id"] for c in res_since], ["c2"])


if __name__ == "__main__":
    unittest.main()
