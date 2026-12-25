import os
import sys
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.auth import MisPacientesActorContext
from app.routers import pendientes_medicos_router as rtr


def _build_app():
    app = FastAPI()
    app.include_router(rtr.router)
    app.dependency_overrides[rtr._perm_ver_o_firmas] = lambda: "u-1"
    app.dependency_overrides[rtr._perm_ver] = lambda: "u-1"
    app.dependency_overrides[rtr._perm_crear] = lambda: "u-1"
    app.dependency_overrides[rtr._perm_reasignar] = lambda: "u-1"
    app.dependency_overrides[rtr._perm_configurar] = lambda: "u-1"
    app.dependency_overrides[rtr._perm_resolver_o_crear] = lambda: "u-1"
    app.dependency_overrides[rtr._perm_reintentar_wa] = lambda: "u-1"
    app.dependency_overrides[rtr._perm_leer_tipos] = lambda: "u-1"
    return app


def _actor(perms=None):
    return MisPacientesActorContext(
        usuario_perfil_id="u-1",
        nombre_completo="User Test",
        rol_codigo="medico",
        permisos=set(perms or [("pendientes-medicos", "ver")]),
        prestador_id="med-1",
    )


def test_get_resumen_endpoint():
    client = TestClient(_build_app())
    mock_resumen = {
        "pendientes_medicos": 2,
        "firmas_pendientes": 1,
        "observados_recepcion": 0,
        "demorados_count": 1,
        "total_badge": 3,
        "puede_ver_pedidos": True,
        "puede_ver_firmas": True,
        "puede_crear": False,
        "puede_ver_observados": False,
    }
    with patch.object(rtr, "_actor", return_value=_actor()), \
         patch.object(rtr, "obtener_resumen_pendientes", return_value=mock_resumen):
        resp = client.get("/api/pendientes-medicos/resumen")
    assert resp.status_code == 200
    assert resp.json()["total_badge"] == 3


def test_get_tipos_inactivos_sin_permiso_403():
    client = TestClient(_build_app())
    with patch.object(rtr, "_actor", return_value=_actor(perms=[("pendientes-medicos", "ver")])):
        resp = client.get("/api/pendientes-medicos/tipos?incluir_inactivos=true")
    assert resp.status_code == 403


def test_patch_estado_enqueues_background_whatsapp():
    client = TestClient(_build_app())
    updated = {"id": "ped-1", "estado": "hecho", "wa_estado": "pendiente"}
    with patch.object(rtr, "_actor", return_value=_actor(perms=[("pendientes-medicos", "resolver")])), \
         patch.object(rtr, "transicionar_pedido", return_value=(updated, True)), \
         patch.object(rtr, "despachar_whatsapp_pedido") as mock_bg:
        resp = client.patch(
            "/api/pendientes-medicos/pedidos/ped-1/estado",
            json={"estado": "hecho", "enviar_whatsapp": True},
        )
    assert resp.status_code == 200
    assert resp.json()["estado"] == "hecho"
    mock_bg.assert_called_once_with("ped-1", "u-1")


def test_post_reintentar_whatsapp_enqueues_background():
    client = TestClient(_build_app())
    updated = {"id": "ped-1", "estado": "hecho", "wa_estado": "pendiente"}
    with patch.object(rtr, "_actor", return_value=_actor(perms=[("pendientes-medicos", "crear")])), \
         patch.object(rtr, "preparar_reintento_whatsapp", return_value=updated), \
         patch.object(rtr, "despachar_whatsapp_pedido") as mock_bg:
        resp = client.post("/api/pendientes-medicos/pedidos/ped-1/reintentar-whatsapp")
    assert resp.status_code == 200
    mock_bg.assert_called_once_with("ped-1", "u-1")


def test_post_tipo_create():
    client = TestClient(_build_app())
    created = {
        "id": "t-1",
        "codigo": "certificado_extra",
        "nombre": "Certificado Extra",
        "permite_whatsapp": True,
        "orden": 90,
        "activo": True,
    }
    with patch.object(rtr, "crear_tipo_pedido", return_value=created):
        resp = client.post(
            "/api/pendientes-medicos/tipos",
            json={"codigo": "certificado_extra", "nombre": "Certificado Extra", "orden": 90},
        )
    assert resp.status_code == 201
    assert resp.json()["codigo"] == "certificado_extra"


def test_post_intento_contacto_endpoint():
    client = TestClient(_build_app())
    updated = {"id": "ped-1", "estado": "pendiente_devolucion", "intentos_contacto": 1}
    with patch.object(rtr, "_actor", return_value=_actor(perms=[("pendientes-medicos", "crear")])), \
         patch.object(rtr, "registrar_intento_contacto", return_value=updated) as mock_fn:
        resp = client.post(
            "/api/pendientes-medicos/pedidos/ped-1/intento-contacto",
            json={"nota": "No atiende al 1er llamado"},
        )
    assert resp.status_code == 200
    assert resp.json()["intentos_contacto"] == 1
    mock_fn.assert_called_once()
