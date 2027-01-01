import time
from unittest.mock import MagicMock

import pytest
from cryptography.fernet import Fernet
from fastapi import HTTPException

from app.auth import PhysicianContext, PrescriptionActorContext
from app.services import geclisa_auth_service as gas
from app.services import prescripciones_service as svc


class _FakeRedis:
    def __init__(self):
        self.store = {}

    def ping(self):
        return True

    def get(self, key):
        return self.store.get(key)

    def setex(self, key, ttl, value):
        self.store[key] = value

    def set(self, key, value, ex=None, xx=False):
        if xx and key not in self.store:
            return False
        self.store[key] = value
        return True

    def mget(self, keys):
        return [self.store.get(k) for k in keys]

    def delete(self, key):
        self.store.pop(key, None)

    def incr(self, key):
        v = int(self.store.get(key) or 0) + 1
        self.store[key] = str(v).encode("utf-8")
        return v

    def expire(self, key, ttl):
        return True


def _make_physician(prestador_id="p-928", pre_id=928, user_id="u-mauro"):
    return PhysicianContext(
        usuario_perfil_id=user_id,
        nombre_completo="MAURO, SUSANA",
        rol_codigo="medico",
        prestador_id=prestador_id,
        geclisa_pre_id=pre_id,
        geclisa_username="smauro",
        id_refeps="541014962492",
        sexo="F",
        esp_id_default=37,
        matricula="7330",
        firma_url="https://example.com/firma.png",
    )


def test_delegated_infra_fails_closed_without_secret(monkeypatch):
    mgr = gas.GeclisaPhysicianSessionManager()
    mgr._delegated_fernet = None
    mgr._redis_client = _FakeRedis()
    monkeypatch.delenv("GECLISA_SESSION_SECRET", raising=False)
    with pytest.raises(gas.GeclisaAuthError) as exc:
        mgr._require_delegated_infra()
    assert exc.value.status_code == 503


def test_delegated_infra_fails_closed_without_redis(monkeypatch):
    mgr = gas.GeclisaPhysicianSessionManager()
    secret = "a" * 40
    monkeypatch.setenv("GECLISA_SESSION_SECRET", secret)
    monkeypatch.delenv("REDIS_URL", raising=False)
    mgr._delegated_fernet = None
    mgr._redis_client = None
    mgr._redis_last_attempt = 0.0
    with pytest.raises(gas.GeclisaAuthError) as exc:
        mgr._require_delegated_infra()
    assert exc.value.status_code == 503


def test_delegated_login_rate_limit_429(monkeypatch):
    mgr = gas.GeclisaPhysicianSessionManager()
    fake_redis = _FakeRedis()
    mgr._redis_client = fake_redis
    monkeypatch.setenv("GECLISA_SESSION_SECRET", "s" * 40)
    mgr._delegated_fernet = mgr._init_dedicated_delegated_fernet()

    def _bad_auth(*args, **kwargs):
        raise gas.GeclisaAuthError("Credenciales inválidas", status_code=401)

    monkeypatch.setattr(mgr, "_authenticate_against_geclisa", _bad_auth)

    for _ in range(3):
        with pytest.raises(gas.GeclisaAuthError) as exc:
            mgr.login_delegated_physician("p-928", "smauro", "smauro", "wrong", "coord-1")
        assert exc.value.status_code == 401

    with pytest.raises(gas.GeclisaAuthError) as exc_429:
        mgr.login_delegated_physician("p-928", "smauro", "smauro", "wrong", "coord-1")
    assert exc_429.value.status_code == 429


def test_delegated_session_corrupt_ciphertext_invalidates(monkeypatch):
    mgr = gas.GeclisaPhysicianSessionManager()
    fake_redis = _FakeRedis()
    mgr._redis_client = fake_redis
    monkeypatch.setenv("GECLISA_SESSION_SECRET", "k" * 40)
    mgr._delegated_fernet = mgr._init_dedicated_delegated_fernet()
    key = mgr._delegated_redis_key("p-928")
    fake_redis.setex(key, 3600, b"corrupt-payload")
    assert mgr._load_delegated_session("p-928") is None
    assert fake_redis.get(key) is None


def test_delegated_throttle_does_not_resurrect_logged_out_key(monkeypatch):
    mgr = gas.GeclisaPhysicianSessionManager()
    fake_redis = _FakeRedis()
    mgr._redis_client = fake_redis
    monkeypatch.setenv("GECLISA_SESSION_SECRET", "x" * 40)
    mgr._delegated_fernet = mgr._init_dedicated_delegated_fernet()
    now = time.time()
    sess = gas.GeclisaPhysicianSession(
        usuario_perfil_id="coord-1",
        prestador_id="p-928",
        geclisa_username="smauro",
        geclisa_usuario_id=12,
        access_token="tok-123",
        login_at=now - 120,
        last_used_at=now - 120,
        jwt_expires_at=now + 3600,
        loaded_by_usuario_id="coord-1",
        max_shift_seconds=gas.DELEGATED_MAX_SHIFT_SECONDS,
        max_idle_seconds=gas.DELEGATED_MAX_IDLE_SECONDS,
    )
    mgr._save_delegated_session(sess)
    mgr.invalidate_delegated_physician("p-928")
    assert mgr.get_delegated_physician_token("p-928") is None


def test_get_token_for_prescription_routes_paths(monkeypatch):
    monkeypatch.setattr(
        svc.geclisa_physician_session_manager,
        "get_active_token",
        lambda uid: f"tok-c-{uid}",
    )
    monkeypatch.setattr(
        svc.geclisa_physician_session_manager,
        "get_delegated_physician_token",
        lambda pid, direct_usuario_perfil_id=None: f"tok-b-{pid}",
    )
    assert svc.get_token_for_prescription("delegada_nativa", "coord-1", "p-928") == "tok-c-coord-1"
    assert svc.get_token_for_prescription("delegada_sesion_redis", "coord-1", "p-928") == "tok-b-p-928"
    assert svc.get_token_for_prescription("directa_medico", "u-mauro", "p-928") == "tok-c-u-mauro"


def test_validar_exclusion_delegada_permite_todo_sin_allowlist(monkeypatch):
    monkeypatch.delenv("GECLISA_DELEGATED_DRUG_ALLOWLIST", raising=False)
    # Without env allowlist, paracetamol and ophthalmic drugs pass (RBAC + opt-in + audit control)
    svc._validar_exclusion_delegada([{"generico": "paracetamol"}])
    svc._validar_exclusion_delegada([{"generico": "diclofenac sodico+tobramicina"}])
    # Missing generic still fails closed
    with pytest.raises(HTTPException) as exc_empty:
        svc._validar_exclusion_delegada([{"generico": ""}])
    assert exc_empty.value.status_code == 422


def test_validar_exclusion_delegada_respeta_allowlist_configurada(monkeypatch):
    monkeypatch.setenv("GECLISA_DELEGATED_DRUG_ALLOWLIST", "diclofenac sodico,tobramicina")
    svc._validar_exclusion_delegada([{"generico": "diclofenac sodico+tobramicina"}])
    with pytest.raises(HTTPException) as exc:
        svc._validar_exclusion_delegada([{"generico": "clonazepam"}])
    assert exc.value.status_code == 422


def test_despachar_whatsapp_blocks_delegated_fallback_local(monkeypatch):
    fake_sb = MagicMock()
    row = {
        "id": "11111111-1111-1111-1111-111111111111",
        "tipo": "indicacion",
        "estado": "emitida_fallback_local",
        "es_delegada": True,
        "estado_emision_externa": "requiere_revision",
        "estado_anulacion_externa": "no_aplica",
    }
    fake_sb.table.return_value.select.return_value.eq.return_value.limit.return_value.execute.return_value.data = [row]
    monkeypatch.setattr(svc, "_require_supabase", lambda: fake_sb)
    with pytest.raises(HTTPException) as exc:
        svc.despachar_prescripcion_whatsapp(row["id"])
    assert exc.value.status_code == 422


def test_despachar_whatsapp_blocks_pending_external_cancellation(monkeypatch):
    fake_sb = MagicMock()
    row = {
        "id": "11111111-1111-1111-1111-111111111111",
        "tipo": "receta",
        "estado": "emitida_electronica",
        "es_delegada": True,
        "estado_emision_externa": "confirmada",
        "estado_anulacion_externa": "pendiente",
    }
    fake_sb.table.return_value.select.return_value.eq.return_value.limit.return_value.execute.return_value.data = [row]
    monkeypatch.setattr(svc, "_require_supabase", lambda: fake_sb)
    with pytest.raises(HTTPException) as exc:
        svc.despachar_prescripcion_whatsapp(row["id"])
    assert exc.value.status_code == 409


def test_list_delegated_statuses_mget(monkeypatch):
    mgr = gas.GeclisaPhysicianSessionManager()
    fake_redis = _FakeRedis()
    mgr._redis_client = fake_redis
    monkeypatch.setenv("GECLISA_SESSION_SECRET", "z" * 40)
    mgr._delegated_fernet = mgr._init_dedicated_delegated_fernet()
    now = time.time()
    sess = gas.GeclisaPhysicianSession(
        usuario_perfil_id="coord-1",
        prestador_id="p-928",
        geclisa_username="smauro",
        geclisa_usuario_id=12,
        access_token="tok-abc",
        login_at=now,
        last_used_at=now,
        jwt_expires_at=now + 3600,
        loaded_by_usuario_id="coord-1",
        max_shift_seconds=gas.DELEGATED_MAX_SHIFT_SECONDS,
        max_idle_seconds=gas.DELEGATED_MAX_IDLE_SECONDS,
    )
    mgr._save_delegated_session(sess)
    statuses = mgr.list_delegated_statuses([{"id": "p-928"}, {"id": "p-999"}])
    assert statuses["p-928"]["activa"] is True
    assert statuses["p-928"]["origen_sesion"] == "delegada"
    assert statuses["p-999"]["activa"] is False
