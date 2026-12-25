import json
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
import pytest

from app.auth import PhysicianContext
from app.routers.mis_pacientes_router import (
    _perm_filtros,
    _perm_gestionar,
    _perm_ver,
    router as mis_pacientes_router,
)
from app.services.geclisa_auth_service import GeclisaPhysicianSessionManager
from app.services.geclisa_client import GeclisaClient, GeclisaUnauthorizedError


def _make_physician(pre_id: int = 969) -> PhysicianContext:
    return PhysicianContext(
        usuario_perfil_id="11111111-1111-1111-1111-111111111111",
        nombre_completo="Dr. Sabatini Luciano",
        rol_codigo="medico",
        prestador_id="22222222-2222-2222-2222-222222222222",
        geclisa_pre_id=pre_id,
        geclisa_username="lsabatini",
        id_refeps="12345",
        sexo="M",
        esp_id_default=37,
        matricula="MP1234",
    )


def _build_test_app() -> FastAPI:
    app = FastAPI()
    app.include_router(mis_pacientes_router)
    app.dependency_overrides[_perm_ver] = lambda: "11111111-1111-1111-1111-111111111111"
    app.dependency_overrides[_perm_gestionar] = lambda: "11111111-1111-1111-1111-111111111111"
    app.dependency_overrides[_perm_filtros] = lambda: "11111111-1111-1111-1111-111111111111"
    return app


def test_missing_geclisa_session_returns_401_required():
    app = _build_test_app()
    client = TestClient(app)
    with patch("app.routers.mis_pacientes_router.resolve_authenticated_physician", return_value=_make_physician()), \
         patch("app.routers.mis_pacientes_router.geclisa_physician_session_manager.get_active_token", return_value=None):
        resp = client.get("/api/mis-pacientes/turnos")
    assert resp.status_code == 401
    assert resp.json()["detail"]["code"] == "GECLISA_SESSION_REQUIRED"


def test_geclisa_401_invalidates_session_and_returns_expired():
    app = _build_test_app()
    client = TestClient(app)
    with patch("app.routers.mis_pacientes_router.resolve_authenticated_physician", return_value=_make_physician()), \
         patch("app.routers.mis_pacientes_router.geclisa_physician_session_manager.get_active_token", return_value="tok-123"), \
         patch("app.routers.mis_pacientes_router.geclisa_physician_session_manager.invalidate_session") as mock_inv, \
         patch("app.routers.mis_pacientes_router.geclisa_client.get_mis_pacientes_turnos_por_dia", side_effect=GeclisaUnauthorizedError("401")):
        resp = client.get("/api/mis-pacientes/turnos")
    assert resp.status_code == 401
    assert resp.json()["detail"]["code"] == "GECLISA_SESSION_EXPIRED"
    mock_inv.assert_called_once_with("11111111-1111-1111-1111-111111111111")


def test_cross_prestador_pre_id_is_rejected_with_403():
    app = _build_test_app()
    client = TestClient(app)
    with patch("app.routers.mis_pacientes_router.resolve_authenticated_physician", return_value=_make_physician(969)), \
         patch("app.routers.mis_pacientes_router.geclisa_physician_session_manager.get_active_token", return_value="tok-123"):
        resp = client.get("/api/mis-pacientes/turnos?pre_id=999")
    assert resp.status_code == 403


def test_rbac_denies_without_permission():
    app = FastAPI()
    app.include_router(mis_pacientes_router)

    def _deny():
        raise HTTPException(status_code=403, detail="Forbidden")

    app.dependency_overrides[_perm_ver] = _deny
    client = TestClient(app)
    resp = client.get("/api/mis-pacientes/turnos")
    assert resp.status_code == 403


def test_mutations_enforce_token_override_and_allow_retry_false():
    gc = GeclisaClient()
    with pytest.raises(GeclisaUnauthorizedError):
        gc._request_with_physician_token("POST", "/api/mis-pacientes/marcar-atendido", "")

    mock_resp = SimpleNamespace(status_code=200, text=json.dumps({"ok": True}), json=lambda: {"ok": True}, raise_for_status=lambda: None)
    with patch.object(gc, "_do_request", return_value=mock_resp) as mock_req:
        gc.marcar_atendido({"turnoId": 10}, token_override="med-jwt")
        gc.marcar_no_atendido({"turnoId": 10}, token_override="med-jwt")
        gc.marcar_paciente_en_curso({"turnoId": 10}, token_override="med-jwt")
        gc.cerrar_paciente_en_curso(969, token_override="med-jwt")
        gc.guardar_config_turnos_profesional(969, True, False, token_override="med-jwt")
        gc.actualizar_nivel_privacidad({"nivelPrivacidadId": 1}, token_override="med-jwt")

    assert mock_req.call_count == 6
    for call in mock_req.call_args_list:
        assert call.kwargs["allow_retry"] is False
        assert call.kwargs["headers"]["Authorization"] == "Bearer med-jwt"


def test_session_manager_encrypted_redis_roundtrip(monkeypatch):
    monkeypatch.setenv("GECLISA_SESSION_SECRET", "super-secret-key-for-tests")
    store = {}
    fake_redis = MagicMock()
    fake_redis.setex.side_effect = lambda k, ttl, v: store.__setitem__(k, v)
    fake_redis.get.side_effect = lambda k: store.get(k)
    fake_redis.delete.side_effect = lambda k: store.pop(k, None)

    with patch.object(GeclisaPhysicianSessionManager, "_init_redis_client", return_value=fake_redis):
        mgr1 = GeclisaPhysicianSessionManager()
        mgr2 = GeclisaPhysicianSessionManager()

    with patch("app.services.geclisa_client.geclisa_client._do_request") as mock_req, \
         patch("app.services.geclisa_client.geclisa_client.obtener_usuario_actual", return_value={"usuarioNom": "lsabatini", "usuarioId": 77}):
        mock_req.return_value = SimpleNamespace(
            status_code=200,
            json=lambda: {"access_token": "jwt-physician-abc", "expires_in": 3600},
        )
        status = mgr1.login("prof-1", "prest-1", "lsabatini", "lsabatini", "pass")

    assert status["activa"] is True
    # Another worker instance (mgr2) can read the encrypted session from shared Redis
    assert mgr2.get_active_token("prof-1") == "jwt-physician-abc"
    assert b"jwt-physician-abc" not in list(store.values())[0]
    mgr2.invalidate_session("prof-1")
    assert mgr1.get_active_token("prof-1") is None


def test_state_mutations_require_me_id():
    app = _build_test_app()
    client = TestClient(app)
    with patch("app.routers.mis_pacientes_router.resolve_authenticated_physician", return_value=_make_physician()), \
         patch("app.routers.mis_pacientes_router.geclisa_physician_session_manager.get_active_token", return_value="tok-123"):
        r1 = client.post("/api/mis-pacientes/en-curso/marcar", json={"turno_id": 10, "me_id": 0})
        r2 = client.post("/api/mis-pacientes/atendido", json={"turno_id": 10, "me_id": 0})
        r3 = client.post("/api/mis-pacientes/no-atendido", json={"turno_id": 10, "me_id": 0})
    assert r1.status_code == 400
    assert r2.status_code == 400
    assert r3.status_code == 400


def test_validar_apertura_hc_blocks_on_validar_carga_and_allows_clean():
    app = _build_test_app()
    client = TestClient(app)
    with patch("app.routers.mis_pacientes_router.resolve_authenticated_physician", return_value=_make_physician()), \
         patch("app.routers.mis_pacientes_router.geclisa_physician_session_manager.get_active_token", return_value="tok-123"), \
         patch("app.routers.mis_pacientes_router.geclisa_client.validar_carga_atencion", return_value={"puedeCargar": False, "mensaje": "Bloqueado"}):
        r_block = client.post("/api/mis-pacientes/validar-apertura-hc", json={"me_id": 137286, "turno_id": 10})
    assert r_block.status_code == 200
    assert r_block.json()["permitido"] is False
    assert r_block.json()["bloqueo"] == "VALIDAR_CARGA"

    with patch("app.routers.mis_pacientes_router.resolve_authenticated_physician", return_value=_make_physician()), \
         patch("app.routers.mis_pacientes_router.geclisa_physician_session_manager.get_active_token", return_value="tok-123"), \
         patch("app.routers.mis_pacientes_router.geclisa_client.validar_carga_atencion", return_value={"puedeCargar": True}):
        r_ok = client.post("/api/mis-pacientes/validar-apertura-hc", json={"me_id": 137286, "turno_id": 10})
    assert r_ok.status_code == 200
    assert r_ok.json()["permitido"] is True


def test_turnos_redis_cache_hit_and_serv_id_filter():
    app = _build_test_app()
    client = TestClient(app)
    cached_agenda = [
        {"turnoId": 1, "hsIni": "08:00", "_serv_id": 10},
        {"turnoId": 2, "hsIni": "08:30", "_serv_id": 20},
    ]

    with patch("app.routers.mis_pacientes_router.resolve_authenticated_physician", return_value=_make_physician()), \
         patch("app.routers.mis_pacientes_router.geclisa_physician_session_manager.get_active_token", return_value="tok-123"), \
         patch("app.routers.mis_pacientes_router._redis_get_json", return_value=cached_agenda), \
         patch("app.routers.mis_pacientes_router.geclisa_client.get_mis_pacientes_turnos_por_dia", side_effect=AssertionError("No debe llamar Geclisa en cache hit")):
        r_all = client.get("/api/mis-pacientes/turnos?fecha=2026-12-17")
        r_serv = client.get("/api/mis-pacientes/turnos?fecha=2026-12-17&serv_id=20")

    assert r_all.status_code == 200
    assert len(r_all.json()) == 2
    assert r_serv.status_code == 200
    assert [t["turnoId"] for t in r_serv.json()] == [2]


def test_cerrar_en_curso_invalidates_turnos_redis_cache():
    app = _build_test_app()
    client = TestClient(app)
    deleted_keys = []

    class _FakeRedisScan:
        def scan_iter(self, match=None, count=100):
            assert match == "mp:turnos:969:*"
            return iter(["mp:turnos:969:2026-12-17:0:0", "mp:turnos:969:2026-12-17:1:0"])

        def delete(self, *keys):
            deleted_keys.extend(keys)

    with patch("app.routers.mis_pacientes_router.resolve_authenticated_physician", return_value=_make_physician()), \
         patch("app.routers.mis_pacientes_router.geclisa_physician_session_manager.get_active_token", return_value="tok-123"), \
         patch("app.routers.mis_pacientes_router.geclisa_client.cerrar_paciente_en_curso", return_value={"success": True}), \
         patch("app.routers.mis_pacientes_router.get_geclisa_redis_client", return_value=_FakeRedisScan()):
        resp = client.post("/api/mis-pacientes/en-curso/cerrar")

    assert resp.status_code == 200
    assert len(deleted_keys) == 2


def test_bulkhead_full_returns_503_immediately():
    from app.services.geclisa_client import GeclisaBulkheadFull

    app = _build_test_app()
    client = TestClient(app)
    with patch("app.routers.mis_pacientes_router.resolve_authenticated_physician", return_value=_make_physician()), \
         patch("app.routers.mis_pacientes_router.geclisa_physician_session_manager.get_active_token", return_value="tok-123"), \
         patch("app.routers.mis_pacientes_router._redis_get_json", return_value=None), \
         patch("app.routers.mis_pacientes_router._get_servicios_cached", side_effect=GeclisaBulkheadFull("saturado")):
        resp = client.get("/api/mis-pacientes/turnos?fecha=2026-12-17")

    assert resp.status_code == 503
    assert resp.json()["detail"]["code"] == "GECLISA_SATURATED"


def test_turno_detalle_calcula_dias_anticipacion_calendario():
    app = _build_test_app()
    client = TestClient(app)

    # Mismo día => 0 días
    with patch("app.routers.mis_pacientes_router.resolve_authenticated_physician", return_value=_make_physician(969)), \
         patch("app.routers.mis_pacientes_router.geclisa_physician_session_manager.get_active_token", return_value="tok-123"), \
         patch("app.routers.mis_pacientes_router.geclisa_client.get_turno_detalle", return_value={
             "preId": 969,
             "turFecha": "2026-12-16T00:00:00",
             "turFechaSol": "2026-12-16T08:15:00",
             "pacNroAfiliado": " 123456 ",
             "pacEdad": 35,
             "pacSexo": "F",
         }):
        r0 = client.get("/api/mis-pacientes/turno/100/detalle")
    assert r0.status_code == 200
    assert r0.json()["dias_anticipacion"] == 0
    assert r0.json()["nro_afiliado"] == "123456"

    # Día siguiente (20:16 -> 00:00) => 1 día calendario
    with patch("app.routers.mis_pacientes_router.resolve_authenticated_physician", return_value=_make_physician(969)), \
         patch("app.routers.mis_pacientes_router.geclisa_physician_session_manager.get_active_token", return_value="tok-123"), \
         patch("app.routers.mis_pacientes_router.geclisa_client.get_turno_detalle", return_value={
             "preId": 969,
             "turFecha": "2026-12-16T00:00:00",
             "turFechaSol": "2026-12-15T20:16:15.897",
         }):
        r1 = client.get("/api/mis-pacientes/turno/101/detalle")
    assert r1.status_code == 200
    assert r1.json()["dias_anticipacion"] == 1

    # Fallback a fecAlta cuando falta turFechaSol => 10 días
    with patch("app.routers.mis_pacientes_router.resolve_authenticated_physician", return_value=_make_physician(969)), \
         patch("app.routers.mis_pacientes_router.geclisa_physician_session_manager.get_active_token", return_value="tok-123"), \
         patch("app.routers.mis_pacientes_router.geclisa_client.get_turno_detalle", return_value={
             "preId": 969,
             "turFecha": "2026-12-25T00:00:00",
             "turFechaSol": None,
             "fecAlta": "2026-12-15T10:00:00",
         }):
        r10 = client.get("/api/mis-pacientes/turno/102/detalle")
    assert r10.status_code == 200
    assert r10.json()["dias_anticipacion"] == 10

    # Fechas ausentes => None
    with patch("app.routers.mis_pacientes_router.resolve_authenticated_physician", return_value=_make_physician(969)), \
         patch("app.routers.mis_pacientes_router.geclisa_physician_session_manager.get_active_token", return_value="tok-123"), \
         patch("app.routers.mis_pacientes_router.geclisa_client.get_turno_detalle", return_value={"preId": 969}):
        rn = client.get("/api/mis-pacientes/turno/103/detalle")
    assert rn.status_code == 200
    assert rn.json()["dias_anticipacion"] is None


def test_turno_detalle_rechaza_otro_prestador_y_401():
    app = _build_test_app()
    client = TestClient(app)

    with patch("app.routers.mis_pacientes_router.resolve_authenticated_physician", return_value=_make_physician(969)), \
         patch("app.routers.mis_pacientes_router.geclisa_physician_session_manager.get_active_token", return_value="tok-123"), \
         patch("app.routers.mis_pacientes_router.geclisa_client.get_turno_detalle", return_value={"preId": 999}):
        r403 = client.get("/api/mis-pacientes/turno/104/detalle")
    assert r403.status_code == 403

    with patch("app.routers.mis_pacientes_router.resolve_authenticated_physician", return_value=_make_physician(969)), \
         patch("app.routers.mis_pacientes_router.geclisa_physician_session_manager.get_active_token", return_value="tok-123"), \
         patch("app.routers.mis_pacientes_router.geclisa_client.get_turno_detalle", side_effect=GeclisaUnauthorizedError("401")):
        r401 = client.get("/api/mis-pacientes/turno/105/detalle")
    assert r401.status_code == 401
    assert r401.json()["detail"]["code"] == "GECLISA_SESSION_EXPIRED"


def test_enrich_financiador_sigla_uses_ram_and_redis_cache():
    from app.routers import mis_pacientes_router as mpr

    mpr._siglas_cache["data"] = {}
    mpr._siglas_cache["expires_at"] = 0.0

    turnos = [
        {"turnoId": 1, "financiador": "  organización de servicios directos empresarios  "},
        {"turnoId": 2, "financiador": "OBRA SOCIAL DESCONOCIDA"},
    ]
    fake_map = {
        "ORGANIZACIÓN DE SERVICIOS DIRECTOS EMPRESARIOS": "OSDE",
    }
    with patch("app.routers.mis_pacientes_router._redis_get_json", return_value=fake_map) as mock_redis:
        mpr._enrich_financiador_sigla(turnos)
        # Segunda llamada debe leer desde RAM sin volver a Redis
        mpr._enrich_financiador_sigla(turnos)

    assert turnos[0]["financiadorSigla"] == "OSDE"
    assert "financiadorSigla" not in turnos[1]
    assert mock_redis.call_count == 1
    mpr._siglas_cache["data"] = {}
    mpr._siglas_cache["expires_at"] = 0.0


def test_sync_obras_sociales_upserts_without_sigla_override():
    app = _build_test_app()
    client = TestClient(app)

    fake_table = MagicMock()
    fake_supa = MagicMock()
    fake_supa.table.return_value = fake_table
    fake_table.upsert.return_value.execute.return_value = SimpleNamespace(data=[])

    geclisa_items = [
        {"id": 8089, "nombre": "ORGANIZACIÓN DE SERVICIOS DIRECTOS EMPRESARIOS", "sigla": "OSDE", "codigo": "25"},
        {"id": 8065, "nombre": "DEPARTAMENTO DE ASISTENCIA MEDICO SOCIAL UNIVERSITARIO", "sigla": "DAMSU", "codigo": "1"},
    ]

    with patch("app.routers.mis_pacientes_router.resolve_authenticated_physician", return_value=_make_physician()), \
         patch("app.routers.mis_pacientes_router.geclisa_physician_session_manager.get_active_token", return_value="tok-123"), \
         patch("app.routers.mis_pacientes_router.geclisa_client.get_obras_sociales_all", return_value=geclisa_items), \
         patch("app.db.supabase", fake_supa), \
         patch("app.routers.mis_pacientes_router.get_geclisa_redis_client", return_value=None):
        resp = client.post("/api/mis-pacientes/obras-sociales/sync")

    assert resp.status_code == 200
    assert resp.json() == {"synced": 2}
    upsert_rows = fake_table.upsert.call_args.args[0]
    assert all("sigla_override" not in r for r in upsert_rows)
    assert upsert_rows[0]["sigla"] == "OSDE"
    assert upsert_rows[1]["sigla"] == "DAMSU"


def _make_actor(perms, pre_id=None, rol="recepcion"):
    from app.auth import MisPacientesActorContext

    return MisPacientesActorContext(
        usuario_perfil_id="33333333-3333-3333-3333-333333333333",
        nombre_completo="Secretaria Mesa",
        rol_codigo=rol,
        permisos=set(perms),
        geclisa_pre_id=pre_id,
    )


def test_dilatacion_slot_key_prefers_turno_id_and_handles_zero():
    import app.routers.mis_pacientes_router as mpr

    assert mpr._build_dilatacion_slot_key(123, 456) == "turno:123"
    assert mpr._build_dilatacion_slot_key(0, 456) == "me:456"
    assert mpr._build_dilatacion_slot_key(None, 789) == "me:789"
    assert mpr._build_dilatacion_slot_key(0, 0) is None
    assert mpr._build_dilatacion_slot_key(None, None) is None


def test_dilatacion_post_validation_rejects_missing_ids():
    app = _build_test_app()
    client = TestClient(app)
    actor = _make_actor([("mis-pacientes", "gestionar_dilatacion")])
    with patch("app.routers.mis_pacientes_router.resolve_authenticated_rbac_actor", return_value=actor):
        resp = client.post(
            "/api/mis-pacientes/dilatacion",
            json={
                "fecha": "2026-12-25",
                "geclisa_pre_id": 928,
                "turno_id": 0,
                "me_id": 0,
                "estado": "DILATANDO",
                "paciente_nombre": "Perez, Ana",
            },
        )
    assert resp.status_code == 422


def test_dilatacion_post_calls_rpc_for_secretaria_without_pre_id():
    app = _build_test_app()
    client = TestClient(app)
    actor = _make_actor([("mis-pacientes", "gestionar_dilatacion")], pre_id=None)

    fake_supa = MagicMock()
    expected_row = {
        "id": "uuid-1",
        "fecha": "2026-12-25",
        "slot_key": "me:555",
        "geclisa_pre_id": 928,
        "estado": "DILATADO",
    }
    fake_supa.rpc.return_value.execute.return_value = SimpleNamespace(data=expected_row)

    with patch("app.routers.mis_pacientes_router.resolve_authenticated_rbac_actor", return_value=actor), \
         patch("app.db.supabase", fake_supa):
        resp = client.post(
            "/api/mis-pacientes/dilatacion",
            json={
                "fecha": "2026-12-25",
                "geclisa_pre_id": 928,
                "me_id": 555,
                "estado": "DILATADO",
                "paciente_nombre": "Lopez, Juan",
            },
        )

    assert resp.status_code == 200
    assert resp.json()["slot_key"] == "me:555"
    rpc_name, rpc_params = fake_supa.rpc.call_args.args
    assert rpc_name == "set_turno_dilatacion"
    assert rpc_params["p_slot_key"] == "me:555"
    assert rpc_params["p_estado"] == "DILATADO"
    assert rpc_params["p_turno_id"] is None
    assert rpc_params["p_me_id"] == 555


def test_dilatacion_writer_denies_readonly_ver_without_gestionar():
    app = _build_test_app()
    client = TestClient(app)
    readonly_actor = _make_actor([("mis-pacientes", "ver")], pre_id=None)
    with patch("app.routers.mis_pacientes_router.resolve_authenticated_rbac_actor", return_value=readonly_actor):
        resp = client.post(
            "/api/mis-pacientes/dilatacion",
            json={
                "fecha": "2026-12-25",
                "geclisa_pre_id": 928,
                "turno_id": 10,
                "estado": "DILATANDO",
                "paciente_nombre": "Perez, Ana",
            },
        )
    assert resp.status_code == 403


def test_dilatacion_get_returns_items_from_supabase():
    app = _build_test_app()
    client = TestClient(app)
    actor = _make_actor([("mis-pacientes", "ver")])

    fake_supa = MagicMock()
    chain = fake_supa.table.return_value.select.return_value.eq.return_value.not_.is_.return_value.order.return_value
    chain.execute.return_value = SimpleNamespace(data=[{"slot_key": "turno:1", "estado": "DILATANDO"}])

    with patch("app.routers.mis_pacientes_router.resolve_authenticated_rbac_actor", return_value=actor), \
         patch("app.db.supabase", fake_supa):
        resp = client.get("/api/mis-pacientes/dilatacion?fecha=2026-12-25")

    assert resp.status_code == 200
    assert resp.json() == {"items": [{"slot_key": "turno:1", "estado": "DILATANDO"}]}


def test_prestadores_endpoint_returns_list():
    import app.routers.mis_pacientes_router as mpr

    app = _build_test_app()
    client = TestClient(app)
    actor = _make_actor([("mis-pacientes", "ver_agenda_otros")])
    mpr._prestadores_cache["data"] = []
    mpr._prestadores_cache["expires_at"] = 0.0

    fake_supa = MagicMock()
    chain = fake_supa.table.return_value.select.return_value.eq.return_value.not_.is_.return_value.order.return_value
    chain.execute.return_value = SimpleNamespace(
        data=[{"geclisa_pre_id": 928, "nombre_apellido": "Mauro, Silvana"}]
    )

    with patch("app.routers.mis_pacientes_router.resolve_authenticated_rbac_actor", return_value=actor), \
         patch("app.routers.mis_pacientes_router._redis_get_json", return_value=None), \
         patch("app.routers.mis_pacientes_router._redis_set_json"), \
         patch("app.db.supabase", fake_supa):
        resp = client.get("/api/mis-pacientes/prestadores")

    assert resp.status_code == 200
    assert resp.json() == {"items": [{"geclisa_pre_id": 928, "nombre": "Mauro, Silvana"}]}
    mpr._prestadores_cache["data"] = []
    mpr._prestadores_cache["expires_at"] = 0.0


def test_turnos_readonly_for_ver_agenda_otros_requires_pre_id_and_uses_tech_token():
    app = _build_test_app()
    client = TestClient(app)
    actor = _make_actor([("mis-pacientes", "ver"), ("mis-pacientes", "ver_agenda_otros")], pre_id=None)

    with patch("app.routers.mis_pacientes_router.resolve_authenticated_rbac_actor", return_value=actor):
        resp_missing = client.get("/api/mis-pacientes/turnos?fecha=2026-12-25")
    assert resp_missing.status_code == 400

    with patch("app.routers.mis_pacientes_router.resolve_authenticated_rbac_actor", return_value=actor), \
         patch("app.routers.mis_pacientes_router.geclisa_client._obtener_token", return_value="tech-tok"), \
         patch("app.routers.mis_pacientes_router._fetch_turnos_core", return_value=[{"turnoId": 10}]) as mock_fetch:
        resp_ok = client.get("/api/mis-pacientes/turnos?fecha=2026-12-25&pre_id=928")

    assert resp_ok.status_code == 200
    assert resp_ok.json() == {"items": [{"turnoId": 10}], "readOnly": True}
    assert mock_fetch.call_args.kwargs["token"] == "tech-tok"
    assert mock_fetch.call_args.kwargs["target_pre_id"] == 928


def test_atendido_autoclear_matches_turno_and_me_id_and_is_best_effort():
    app = _build_test_app()
    client = TestClient(app)

    fake_supa = MagicMock()
    update_chain = fake_supa.table.return_value.update.return_value.eq.return_value.not_.is_.return_value
    update_chain.or_.return_value.execute.return_value = SimpleNamespace(data=[])

    with patch("app.routers.mis_pacientes_router.resolve_authenticated_physician", return_value=_make_physician(928)), \
         patch("app.routers.mis_pacientes_router.geclisa_physician_session_manager.get_active_token", return_value="med-tok"), \
         patch("app.routers.mis_pacientes_router.geclisa_client.marcar_atendido", return_value={"ok": True}), \
         patch("app.routers.mis_pacientes_router._invalidate_turnos_cache_for_physician"), \
         patch("app.db.supabase", fake_supa):
        resp = client.post(
            "/api/mis-pacientes/atendido",
            json={"turno_id": 77, "me_id": 88, "fecha": "2026-12-25"},
        )

    assert resp.status_code == 200
    update_chain.or_.assert_called_once_with("slot_key.eq.turno:77,me_id.eq.88")
    upd_payload = fake_supa.table.return_value.update.call_args.args[0]
    assert upd_payload["estado"] is None
    assert upd_payload["cleared_reason"] == "atendido"

    # Si Supabase falla, igual devuelve 200 de Geclisa
    fake_supa_fail = MagicMock()
    fake_supa_fail.table.side_effect = RuntimeError("db down")
    with patch("app.routers.mis_pacientes_router.resolve_authenticated_physician", return_value=_make_physician(928)), \
         patch("app.routers.mis_pacientes_router.geclisa_physician_session_manager.get_active_token", return_value="med-tok"), \
         patch("app.routers.mis_pacientes_router.geclisa_client.marcar_atendido", return_value={"ok": True}), \
         patch("app.routers.mis_pacientes_router._invalidate_turnos_cache_for_physician"), \
         patch("app.db.supabase", fake_supa_fail):
        resp_fail = client.post(
            "/api/mis-pacientes/atendido",
            json={"turno_id": 77, "me_id": 88, "fecha": "2026-12-25"},
        )
    assert resp_fail.status_code == 200


def test_agenda_otros_prestadores_filtra_por_dia_y_vigencia():
    import app.routers.mis_pacientes_router as mpr

    app = _build_test_app()
    client = TestClient(app)
    actor = _make_actor([("mis-pacientes", "ver_agenda_otros")])
    mpr._cronogramas_fecha_cache.clear()
    mpr._prestadores_crono_cache["data"] = []
    mpr._prestadores_crono_cache["expires_at"] = 0.0

    crono_rows = [
        {
            "croId": 1,
            "matricula": 7330,
            "prestador": "MAURO SILVANA",
            "servicio": "CONSULTAS",
            "consultorio": "MENDOZA",
            "dia": "Martes",
            "hsIni": "09:00",
            "hsFin": "13:00",
            "fecIni": "01/01/2025",
            "fecFin": "31/12/2999",
        },
        {
            "croId": 2,
            "matricula": 16,
            "prestador": "SOTO BALDEON LUIS",
            "servicio": "ESTUDIOS VARIOS",
            "consultorio": "LUJAN DE CUYO",
            "dia": "Sábado",
            "hsIni": "09:00",
            "hsFin": "12:00",
            "fecIni": "01/01/2025",
            "fecFin": "31/12/2999",
        },
        {
            "croId": 3,
            "matricula": 9999,
            "prestador": "VENCIDO TEST",
            "servicio": "CONSULTAS",
            "consultorio": "MENDOZA",
            "dia": "Martes",
            "hsIni": "10:00",
            "hsFin": "12:00",
            "fecIni": "01/01/2020",
            "fecFin": "01/01/2021",
        },
    ]
    prest_crono = [
        {"preId": 928, "preNom": "MAURO, SILVANA", "preMatp": "7330"},
        {"preId": 1001, "preNom": "SOTO BALDEON, LUIS", "preMatp": "16"},
    ]

    with patch("app.routers.mis_pacientes_router.resolve_authenticated_rbac_actor", return_value=actor), \
         patch("app.routers.mis_pacientes_router.geclisa_client._obtener_token", return_value="tech-tok"), \
         patch("app.routers.mis_pacientes_router._redis_get_json", return_value=None), \
         patch("app.routers.mis_pacientes_router._redis_set_json"), \
         patch("app.routers.mis_pacientes_router.geclisa_client.get_cronogramas_turnos", return_value=crono_rows), \
         patch("app.routers.mis_pacientes_router.geclisa_client.get_prestadores_cronogramas_vigentes", return_value=prest_crono):
        resp = client.get("/api/mis-pacientes/agenda-otros/prestadores?fecha=2026-12-29")

    assert resp.status_code == 200
    body = resp.json()
    assert body["dia"] == "Martes"
    assert len(body["items"]) == 1
    assert body["items"][0]["geclisa_pre_id"] == 928
    assert body["items"][0]["servicios"] == ["CONSULTAS"]
    assert body["items"][0]["consultorios"] == ["MENDOZA"]
    assert body["servicios"] == ["CONSULTAS"]
    assert body["consultorios"] == ["MENDOZA"]
    mpr._cronogramas_fecha_cache.clear()
    mpr._prestadores_crono_cache["data"] = []
    mpr._prestadores_crono_cache["expires_at"] = 0.0


def test_detalle_turno_permite_ver_agenda_otros_con_token_tecnico():
    app = _build_test_app()
    client = TestClient(app)
    actor = _make_actor([("mis-pacientes", "ver"), ("mis-pacientes", "ver_agenda_otros")], pre_id=None)

    sample = {
        "preId": 928,
        "turFecha": "2026-12-29T00:00:00",
        "turFechaSol": "2026-12-20T10:00:00",
        "pacNroAfiliado": "123456",
        "pacEdad": 40,
        "pacSexo": "F",
    }
    with patch("app.routers.mis_pacientes_router.resolve_authenticated_rbac_actor", return_value=actor), \
         patch("app.routers.mis_pacientes_router.geclisa_client._obtener_token", return_value="tech-tok"), \
         patch("app.routers.mis_pacientes_router.geclisa_client.get_turno_detalle", return_value=sample) as mock_det:
        resp = client.get("/api/mis-pacientes/turno/500/detalle")

    assert resp.status_code == 200
    assert resp.json()["dias_anticipacion"] == 9
    assert resp.json()["nro_afiliado"] == "123456"
    assert mock_det.call_args.kwargs["token_override"] == "tech-tok"


def test_turnos_ver_agenda_otros_mapea_circuit_breaker_a_503_y_propaga_500():
    app = _build_test_app()
    client = TestClient(app)
    actor = _make_actor([("mis-pacientes", "ver"), ("mis-pacientes", "ver_agenda_otros")], pre_id=None)

    with patch("app.routers.mis_pacientes_router.resolve_authenticated_rbac_actor", return_value=actor), \
         patch("app.routers.mis_pacientes_router.geclisa_client._obtener_token", return_value="tech-tok"), \
         patch("app.routers.mis_pacientes_router._fetch_turnos_core", side_effect=ConnectionError("circuit breaker")):
        resp_503 = client.get("/api/mis-pacientes/turnos?fecha=2026-12-25&pre_id=928")
    assert resp_503.status_code == 503

    with patch(
        "app.routers.mis_pacientes_router.resolve_authenticated_rbac_actor",
        side_effect=HTTPException(status_code=500, detail="DB error"),
    ):
        resp_500 = client.get("/api/mis-pacientes/turnos?fecha=2026-12-25&pre_id=928")
    assert resp_500.status_code == 500




