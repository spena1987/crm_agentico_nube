import os
import time
import jwt
import pytest
from unittest.mock import MagicMock, patch
from fastapi.testclient import TestClient

os.environ.setdefault("SUPABASE_JWT_SECRET", "super-secret-jwt-key-for-test-2026-audit")

from app import auth, db, main
from app.services.geclisa_client import GeclisaClient, es_ficha_geclisa_valida


def _auth_header():
    token = jwt.encode(
        {
            "sub": "test-user-estabilidad",
            "email": "test@centrovision.com",
            "role": "authenticated",
            "aud": "authenticated",
            "exp": int(time.time()) + 3600,
        },
        os.environ["SUPABASE_JWT_SECRET"],
        algorithm="HS256",
    )
    return {"Authorization": f"Bearer {token}"}


def test_draft_id_evoluciones_no_toca_bd_y_retorna_400_en_post():
    draft_id = "draft-1795627040658-lk1kt"
    assert db.es_borrador_o_nulo(draft_id) is True

    mock_sb = MagicMock()
    with patch.object(db, "supabase", mock_sb):
        evs = db.get_evoluciones_by_asesoria(draft_id)
        assert evs == []
        mock_sb.table.assert_not_called()

        with pytest.raises(ValueError):
            db.crear_evolucion_asesoria(
                {
                    "asesoria_id": draft_id,
                    "paciente_id": "11111111-1111-1111-1111-111111111111",
                    "contenido": "Intento de evolución sobre borrador",
                }
            )
        mock_sb.table.assert_not_called()

    client = TestClient(main.app)
    headers = _auth_header()

    r_get = client.get(f"/api/asesorias-quirurgicas/{draft_id}/evoluciones", headers=headers)
    assert r_get.status_code == 200
    assert r_get.json()["evoluciones"] == []

    r_post = client.post(
        f"/api/asesorias-quirurgicas/{draft_id}/evoluciones",
        json={
            "paciente_id": "11111111-1111-1111-1111-111111111111",
            "contenido": "Nota sobre borrador",
        },
        headers=headers,
    )
    assert r_post.status_code == 400


def test_cambiar_estado_presupuesto_no_sobrescribe_checklist_si_falla_lectura():
    mock_sb = MagicMock()
    captured_updates = []

    presupuesto_row = {
        "id": "22222222-2222-2222-2222-222222222222",
        "asesoria_id": "33333333-3333-3333-3333-333333333333",
        "paciente_id": "44444444-4444-4444-4444-444444444444",
        "total": 150000.0,
        "estado": "aprobado",
    }

    p_tbl = MagicMock()
    p_tbl.update.return_value.eq.return_value.execute.return_value = MagicMock(data=[presupuesto_row])

    as_tbl = MagicMock()
    # Tanto el SELECT de columnas específicas como el fallback SELECT * fallan
    as_tbl.select.return_value.eq.return_value.execute.side_effect = RuntimeError("column error")
    as_tbl.select.return_value.eq.return_value.limit.return_value.execute.side_effect = RuntimeError("fallback error")

    def _capture_update(payload):
        captured_updates.append(payload)
        upd_m = MagicMock()
        upd_m.eq.return_value.execute.return_value = MagicMock(data=[{"id": presupuesto_row["asesoria_id"], **payload}])
        return upd_m

    as_tbl.update.side_effect = _capture_update

    ev_tbl = MagicMock()
    ev_tbl.select.return_value.eq.return_value.ilike.return_value.gte.return_value.limit.return_value.execute.return_value = MagicMock(data=[])
    ev_tbl.insert.return_value.execute.return_value = MagicMock(data=[{"id": "ev-1"}])

    def _table_side_effect(name):
        if name == "presupuestos":
            return p_tbl
        if name == "asesorias_quirurgicas":
            return as_tbl
        if name == "asesoria_evoluciones":
            return ev_tbl
        return MagicMock()

    mock_sb.table.side_effect = _table_side_effect

    with patch.object(db, "supabase", mock_sb):
        db.cambiar_estado_presupuesto(
            presupuesto_id=presupuesto_row["id"],
            nuevo_estado="aprobado",
            asesoria_id=presupuesto_row["asesoria_id"],
            origen="TEST_UNITARIO",
        )

    assert len(captured_updates) >= 1
    assert all("checklist_prequirurgico" not in upd for upd in captured_updates)


def test_validacion_ficha_geclisa_int32_rechaza_telefonos():
    assert es_ficha_geclisa_valida(123456) is True
    assert es_ficha_geclisa_valida("987654") is True
    assert es_ficha_geclisa_valida(5492612477169) is False
    assert es_ficha_geclisa_valida("5492612477169") is False
    assert es_ficha_geclisa_valida(2147483648) is False
    assert es_ficha_geclisa_valida(0) is False
    assert es_ficha_geclisa_valida(-5) is False
    assert es_ficha_geclisa_valida(None) is False
    assert es_ficha_geclisa_valida("abc") is False

    client = GeclisaClient()
    with patch.object(client, "_do_request") as mock_req:
        res = client.obtener_turnos_pendientes_ficha(5492612477169)
        assert res["success"] is True
        assert res["turnos"] == []
        mock_req.assert_not_called()


def test_prune_auth_caches_evicts_expired_entries():
    old_valid = dict(auth._AUTH_TOKEN_CACHE)
    old_invalid = dict(auth._AUTH_INVALID_TOKEN_CACHE)
    try:
        auth._AUTH_TOKEN_CACHE.clear()
        auth._AUTH_INVALID_TOKEN_CACHE.clear()
        now = time.time()
        for i in range(auth._AUTH_CACHE_MAX_ENTRIES + 50):
            auth._AUTH_TOKEN_CACHE[f"exp-{i}"] = ({"sub": str(i)}, now - 10)
            auth._AUTH_INVALID_TOKEN_CACHE[f"inv-{i}"] = now - 10
        auth._AUTH_TOKEN_CACHE["fresh-token"] = ({"sub": "active"}, now + 300)

        auth._prune_auth_caches(now)
        assert "fresh-token" in auth._AUTH_TOKEN_CACHE
        assert len(auth._AUTH_TOKEN_CACHE) == 1
        assert len(auth._AUTH_INVALID_TOKEN_CACHE) == 0
    finally:
        auth._AUTH_TOKEN_CACHE.clear()
        auth._AUTH_TOKEN_CACHE.update(old_valid)
        auth._AUTH_INVALID_TOKEN_CACHE.clear()
        auth._AUTH_INVALID_TOKEN_CACHE.update(old_invalid)


def test_purgar_logs_y_inbox_antiguos_batches():
    from types import SimpleNamespace
    from app import db

    deleted_calls = []
    select_batches = {
        "system_logs": [[{"id": "l1"}, {"id": "l2"}], []],
        "whatsapp_webhook_inbox": [[{"id": "w1"}], [{"id": "f1"}]],
    }

    class _FakeQuery:
        def __init__(self, tabla):
            self.tabla = tabla
            self.mode = None
            self.in_ids = None

        def select(self, *_args):
            self.mode = "select"
            return self

        def delete(self):
            self.mode = "delete"
            return self

        def lt(self, *_args):
            return self

        def in_(self, col, vals):
            if self.mode == "delete" and col == "id":
                self.in_ids = list(vals)
            return self

        def limit(self, *_args):
            return self

        def execute(self):
            if self.mode == "select":
                q = select_batches[self.tabla]
                return SimpleNamespace(data=q.pop(0) if q else [])
            if self.mode == "delete":
                deleted_calls.append((self.tabla, self.in_ids))
                return SimpleNamespace(data=[])
            return SimpleNamespace(data=[])

    fake_sb = SimpleNamespace(table=lambda name: _FakeQuery(name))
    with patch.object(db, "supabase", fake_sb):
        res = db.purgar_logs_y_inbox_antiguos(dias_logs=3, dias_inbox=7, dias_inbox_fallidos=30, batch_size=2, max_batches=5)

    assert res == {"system_logs": 2, "inbox_processed": 1, "inbox_failed": 1}
    assert ("system_logs", ["l1", "l2"]) in deleted_calls
    assert ("whatsapp_webhook_inbox", ["w1"]) in deleted_calls
    assert ("whatsapp_webhook_inbox", ["f1"]) in deleted_calls


def test_get_pipeline_quirurgico_projects_explicit_columns_and_preserves_checklist():
    from types import SimpleNamespace
    from app import db

    select_exprs = []
    caso_row = {
        "id": "as-1",
        "codigo_caso": "QX-26-0001",
        "ojo": "OD",
        "paciente_id": "pac-1",
        "presupuesto_id": None,
        "practica_codigo": "FACO",
        "practica_nombre": "Facoemulsificación",
        "medico_cirujano_nombre": "Dr. Test",
        "medico_derivador_nombre": "Dra. Der",
        "cobertura_obra_social": "OSDE",
        "monto_extra": 0,
        "moneda_extra": "ARS",
        "fecha_probable_cirugia": None,
        "fecha_definitiva_cirugia": None,
        "estado": "en_asesoramiento",
        "situacion_paciente": None,
        "motivo_cancelacion": None,
        "proxima_accion_fecha": None,
        "proxima_accion_texto": None,
        "ultimo_contacto_at": None,
        "snooze_hasta": None,
        "checklist_prequirurgico": {"_recordatorio_qx": {"estado": "enviado", "enviado_at": "2026-12-18T10:00:00Z"}},
        "created_at": "2026-12-18T09:00:00Z",
        "updated_at": "2026-12-18T09:00:00Z",
        "pacientes": {"id": "pac-1", "nombre": "Juan Test", "dni": "30111222"},
    }

    def _fake_paginated(builder_fn):
        q = builder_fn()
        if q.tabla == "asesorias_quirurgicas":
            return [dict(caso_row)]
        return []

    class _FakeTable:
        def __init__(self, tabla):
            self.tabla = tabla

        def select(self, expr, **_kwargs):
            if self.tabla == "asesorias_quirurgicas":
                select_exprs.append(expr)
            return self

        def neq(self, *_args):
            return self

        def eq(self, *_args):
            return self

        def order(self, *_args, **_kwargs):
            return self

    fake_sb = SimpleNamespace(table=lambda name: _FakeTable(name))
    with (
        patch.object(db, "supabase", fake_sb),
        patch.object(db, "_fetch_all_paginated", side_effect=_fake_paginated),
    ):
        out = db.get_pipeline_quirurgico()

    assert len(select_exprs) == 1
    assert not select_exprs[0].startswith("*")
    assert "es_critico" not in select_exprs[0]
    assert "checklist_prequirurgico" in select_exprs[0]
    assert "lio_calculo_opciones" not in select_exprs[0]
    casos_etapa = out["etapas"]["en_asesoramiento"]
    assert len(casos_etapa) == 1
    assert casos_etapa[0]["recordatorio_qx"]["estado"] == "enviado"

