import os
import hmac
import hashlib
import json
from datetime import datetime, timezone
from unittest.mock import patch, AsyncMock, MagicMock

import jwt
import pytest
from fastapi.testclient import TestClient

os.environ["SUPABASE_JWT_SECRET"] = "super-secret-jwt-key-for-test-2026-audit"

from app.main import app, _dep_chat_read, _dep_chat_write, _dep_chat_delete, _dep_wa_admin


class _FakeQuery:
    def __init__(self, rows, table_name):
        self._rows = rows
        self._table_name = table_name
        self._op = "select"
        self._insert_data = None
        self._update_data = None
        self._filters = []
        self._order_col = None
        self._limit = None
        self._count_mode = None

    def select(self, *_args, **kwargs):
        self._op = "select"
        self._count_mode = kwargs.get("count")
        return self

    def insert(self, payload):
        self._op = "insert"
        self._insert_data = payload
        return self

    def update(self, payload):
        self._op = "update"
        self._update_data = payload
        return self

    def eq(self, col, val):
        self._filters.append(("eq", col, val))
        return self

    def in_(self, col, vals):
        self._filters.append(("in", col, set(vals)))
        return self

    def lte(self, col, val):
        self._filters.append(("lte", col, val))
        return self

    def order(self, col, **_kwargs):
        self._order_col = col
        return self

    def limit(self, n):
        self._limit = n
        return self

    def _matches(self, row):
        for kind, col, val in self._filters:
            rv = row.get(col)
            if kind == "eq" and rv != val:
                return False
            if kind == "in" and rv not in val:
                return False
            if kind == "lte" and (rv is None or str(rv) > str(val)):
                return False
        return True

    def execute(self):
        if self._op == "insert":
            item = dict(self._insert_data)
            if self._table_name == "whatsapp_webhook_inbox":
                if any(r.get("event_hash") == item.get("event_hash") for r in self._rows):
                    raise Exception("23505: duplicate key value violates unique constraint whatsapp_webhook_inbox_event_hash_key")
                item.setdefault("id", f"inbox-{len(self._rows) + 1}")
            else:
                item.setdefault("id", f"{self._table_name}-{len(self._rows) + 1}")
            item.setdefault("created_at", datetime.now(timezone.utc).isoformat())
            self._rows.append(item)
            return MagicMock(data=[dict(item)])

        matched = [r for r in self._rows if self._matches(r)]
        if self._op == "update":
            updated = []
            for r in matched:
                r.update(dict(self._update_data))
                updated.append(dict(r))
            return MagicMock(data=updated)

        if self._order_col:
            matched.sort(key=lambda r: str(r.get(self._order_col) or ""))
        total_count = len(matched)
        if self._limit is not None:
            matched = matched[: self._limit]
        res = MagicMock(data=[dict(r) for r in matched])
        res.count = total_count if self._count_mode == "exact" else None
        return res


class _FakeSupabase:
    def __init__(self, initial=None):
        self.tables = initial or {}

    def table(self, name):
        self.tables.setdefault(name, [])
        return _FakeQuery(self.tables[name], name)


@pytest.mark.asyncio
async def test_webhook_inbox_resiliencia_reintento_y_dead_letter():
    """
    Valida el ciclo completo del Inbox persistente de webhooks Meta:
    1) Deduplicación idempotente por SHA-256 (event_hash).
    2) Fallo transitorio -> status='failed', attempts=1 -> recuperación exitosa -> status='processed'.
    3) Fallos consecutivos hasta max_attempts -> transición a 'dead_letter'.
    """
    from app.services.whatsapp_cloud import inbox as inbox_mod

    fake_sb = _FakeSupabase({"whatsapp_webhook_inbox": []})
    payload_ok = {"entry": [{"id": "waba-1", "changes": [{"value": {"messages": [{"id": "wamid.1"}]}}]}]}
    raw_ok = json.dumps(payload_ok, sort_keys=True).encode("utf-8")

    with patch.object(inbox_mod, "supabase", fake_sb):
        # 1. Encolado idempotente
        res1 = inbox_mod.enqueue_webhook_event(raw_ok, payload_ok)
        assert res1["duplicate"] is False
        assert res1["event_id"] is not None

        res_dup = inbox_mod.enqueue_webhook_event(raw_ok, payload_ok)
        assert res_dup["duplicate"] is True
        assert res_dup["event_id"] is None

        # 2. Fallo transitorio y recuperación
        with patch.object(inbox_mod, "process_meta_webhook_payload", new_callable=AsyncMock) as mock_proc:
            mock_proc.side_effect = RuntimeError("Transient DB timeout")
            ok = await inbox_mod.process_inbox_event(res1["event_id"], payload_ok)
            assert ok is False

        row = fake_sb.tables["whatsapp_webhook_inbox"][0]
        assert row["status"] == "failed"
        assert row["attempts"] == 1
        assert "Transient DB timeout" in row["last_error"]

        # Simular vencimiento del backoff para reintento
        row["next_retry_at"] = "2020-01-01T00:00:00+00:00"
        with patch.object(inbox_mod, "process_meta_webhook_payload", new_callable=AsyncMock) as mock_proc:
            mock_proc.return_value = None
            recuperados = await inbox_mod.reprocess_pending_webhook_events()
            assert recuperados == 1

        assert row["status"] == "processed"
        assert row["processed_at"] is not None
        assert row["last_error"] is None

        # 3. Dead-Letter Queue tras agotar max_attempts
        payload_dlq = {"entry": [{"id": "waba-dlq"}]}
        raw_dlq = b'{"entry":[{"id":"waba-dlq"}]}'
        res_dlq = inbox_mod.enqueue_webhook_event(raw_dlq, payload_dlq)
        row_dlq = fake_sb.tables["whatsapp_webhook_inbox"][1]
        row_dlq["max_attempts"] = 2

        with patch.object(inbox_mod, "process_meta_webhook_payload", new_callable=AsyncMock) as mock_proc:
            mock_proc.side_effect = ValueError("Malformed payload")
            assert await inbox_mod.process_inbox_event(res_dlq["event_id"], payload_dlq) is False
            assert row_dlq["status"] == "failed"
            assert row_dlq["attempts"] == 1

            assert await inbox_mod.process_inbox_event(res_dlq["event_id"], payload_dlq) is False
            assert row_dlq["status"] == "dead_letter"
            assert row_dlq["attempts"] == 2

        stats = inbox_mod.get_webhook_inbox_stats()
        assert stats["processed"] == 1
        assert stats["dead_letter"] == 1
        assert stats["failed"] == 0


def test_e2e_webhook_hmac_tomar_derivar_nota_interna_y_finalizar():
    """
    Flujo E2E de extremo a extremo del módulo de WhatsApp:
    Webhook Meta (HMAC válido + enqueue) -> Tomar Caso (JWT) -> Derivar a Colega
    (bump + nota interna) -> Nota Interna privada -> Finalizar Caso.
    """
    lorena_id = "11111111-1111-1111-1111-111111111111"
    ana_id = "22222222-2222-2222-2222-222222222222"
    conv_id = "33333333-3333-3333-3333-333333333333"

    token_lorena = jwt.encode(
        {
            "sub": lorena_id,
            "email": "ladaro@centrovision.com.ar",
            "role": "authenticated",
            "aud": "authenticated",
            "exp": 9999999999,
        },
        os.environ["SUPABASE_JWT_SECRET"],
        algorithm="HS256",
    )
    headers_lorena = {"Authorization": f"Bearer {token_lorena}"}

    fake_sb = _FakeSupabase(
        {
            "whatsapp_webhook_inbox": [],
            "conversaciones": [
                {
                    "id": conv_id,
                    "paciente_id": "44444444-4444-4444-4444-444444444444",
                    "bot_disabled": False,
                    "archivada": False,
                    "asignado_a_usuario_id": None,
                    "estado_gestion": "SIN_ASIGNAR",
                    "ultimo_mensaje": "Hola, consulta cirugía",
                    "ultimo_mensaje_at": "2026-12-01T10:00:00+00:00",
                    "unread_count": 0,
                    "metadata_json": {},
                }
            ],
            "patient_conversations": [{"id": conv_id, "assigned_agent_id": None, "bot_mode": "AI_AGENT"}],
            "mensajes": [],
        }
    )

    secret = "test_meta_hmac_secret_fase3"
    webhook_body = json.dumps(
        {
            "entry": [
                {
                    "changes": [
                        {
                            "value": {
                                "messages": [
                                    {
                                        "id": "wamid.E2E_001",
                                        "from": "5492616401675",
                                        "type": "text",
                                        "text": {"body": "Hola, necesito consultar"},
                                    }
                                ]
                            }
                        }
                    ]
                }
            ]
        }
    ).encode("utf-8")
    sig = "sha256=" + hmac.new(secret.encode("utf-8"), webhook_body, hashlib.sha256).hexdigest()

    app.dependency_overrides[_dep_chat_read] = lambda: "Lorena Adaro"
    app.dependency_overrides[_dep_chat_write] = lambda: "Lorena Adaro"
    app.dependency_overrides[_dep_chat_delete] = lambda: "Lorena Adaro"
    app.dependency_overrides[_dep_wa_admin] = lambda: "Lorena Adaro"

    try:
        client = TestClient(app)

        # 1. Recepción webhook Meta firmado + persistencia en whatsapp_webhook_inbox
        with patch("app.services.whatsapp_cloud.router.get_whatsapp_app_secret", return_value=secret), \
             patch("app.services.whatsapp_cloud.inbox.supabase", fake_sb), \
             patch("app.services.whatsapp_cloud.router.process_inbox_event", new_callable=AsyncMock) as mock_bg:
            res_wh = client.post(
                "/api/whatsapp/cloud/webhook",
                content=webhook_body,
                headers={"Content-Type": "application/json", "X-Hub-Signature-256": sig},
            )
            assert res_wh.status_code == 200
            assert len(fake_sb.tables["whatsapp_webhook_inbox"]) == 1
            mock_bg.assert_called_once()

        with patch("app.db.supabase", fake_sb), patch("app.main.supabase", fake_sb):
            # 2. Lorena toma el caso (suplantación en body ignorada -> usa JWT lorena_id)
            res_tomar = client.post(
                f"/api/conversaciones/{conv_id}/tomar",
                headers=headers_lorena,
                json={"usuario_id": "otro-id-ignorado"},
            )
            assert res_tomar.status_code == 200
            conv = fake_sb.tables["conversaciones"][0]
            assert conv["asignado_a_usuario_id"] == lorena_id
            assert conv["estado_gestion"] == "EN_GESTION"
            assert conv["bot_disabled"] is True

            # 3. Lorena deriva a Ana Manita (actualiza unread_count >= 1, ultimo_mensaje_at y nota interna)
            res_derivar = client.post(
                f"/api/conversaciones/{conv_id}/derivar",
                headers=headers_lorena,
                json={
                    "nuevo_usuario_id": ana_id,
                    "nota_traspaso": "Ani por favor habla con el dr y escribime.",
                    "destino_nombre": "Ana Manita",
                },
            )
            assert res_derivar.status_code == 200
            assert conv["asignado_a_usuario_id"] == ana_id
            assert conv["unread_count"] >= 1
            assert conv["ultimo_mensaje_at"] != "2026-12-01T10:00:00+00:00"
            assert conv["metadata_json"]["derivado_por_nombre"] == "Lorena Adaro"

            # 4. Nota interna privada vía send-message (sin envío saliente a Meta)
            with patch("app.main.whatsapp_manager.enviar_mensaje") as mock_send_wa:
                res_nota = client.post(
                    "/api/whatsapp/send-message",
                    headers=headers_lorena,
                    json={
                        "conversacion_id": conv_id,
                        "mensaje": "Confirmado con quirófano para el martes.",
                        "is_internal_note": True,
                    },
                )
                assert res_nota.status_code == 200
                mock_send_wa.assert_not_called()

            # 5. Finalizar conversación
            res_fin = client.post(
                f"/api/conversaciones/{conv_id}/finalizar",
                headers=headers_lorena,
                json={},
            )
            assert res_fin.status_code == 200
            assert conv["estado_gestion"] == "RESUELTO"
            assert conv["archivada"] is True
            assert conv["asignado_a_usuario_id"] is None
            assert conv["bot_disabled"] is False

            # Verificar que todas las notas generadas tienen is_internal_note=True y tipo='nota_interna'
            notas = fake_sb.tables["mensajes"]
            assert len(notas) == 4
            eventos = [m["metadata_json"].get("tipo_evento") for m in notas]
            assert "ASIGNACION_TOMADA" in eventos
            assert "DERIVACION_INTERNA" in eventos
            assert "CASO_FINALIZADO" in eventos
            for m in notas:
                assert m["metadata_json"]["is_internal_note"] is True
                assert m["metadata_json"]["tipo"] == "nota_interna"
    finally:
        for dep in (_dep_chat_read, _dep_chat_write, _dep_chat_delete, _dep_wa_admin):
            app.dependency_overrides.pop(dep, None)
