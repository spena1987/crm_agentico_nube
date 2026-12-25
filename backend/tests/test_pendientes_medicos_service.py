import os
import sys
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.auth import MisPacientesActorContext
from app.schemas.pendientes_medicos import (
    PedidoEstadoUpdate,
    PedidoMedicoCreate,
    PedidoReasignarRequest,
    TipoPedidoCreate,
    TipoPedidoUpdate,
)
from app.services import pendientes_medicos_service as svc


def _make_actor(
    uid="11111111-1111-1111-1111-111111111111",
    rol="medico",
    perms=None,
    prestador_id="22222222-2222-2222-2222-222222222222",
):
    return MisPacientesActorContext(
        usuario_perfil_id=uid,
        nombre_completo="Actor Test",
        rol_codigo=rol,
        permisos=set(perms or []),
        prestador_id=prestador_id,
    )


class FakeQuery:
    def __init__(self, data=None, count=None):
        self._data = data if data is not None else []
        self._count = count if count is not None else len(self._data)

    def select(self, *args, **kwargs):
        return self

    def insert(self, payload):
        row = dict(payload) if isinstance(payload, dict) else dict(payload[0])
        row.setdefault("id", "99999999-9999-9999-9999-999999999999")
        row.setdefault("created_at", datetime.now(timezone.utc).isoformat())
        self._data = [row]
        return self

    def update(self, payload):
        if self._data:
            self._data = [{**self._data[0], **payload}]
        return self

    def eq(self, *args, **kwargs):
        return self

    def in_(self, *args, **kwargs):
        return self

    def lt(self, *args, **kwargs):
        return self

    def gte(self, *args, **kwargs):
        return self

    def lte(self, *args, **kwargs):
        return self

    def or_(self, *args, **kwargs):
        return self

    def order(self, *args, **kwargs):
        return self

    def limit(self, *args, **kwargs):
        return self

    def range(self, *args, **kwargs):
        return self

    def execute(self):
        return MagicMock(data=self._data, count=self._count)


class FakeSupabase:
    def __init__(self, tables=None, rpc_results=None, rpc_error=None):
        self.tables = tables or {}
        self.rpc_results = rpc_results or {}
        self.rpc_error = rpc_error
        self.rpc_calls = []

    def table(self, name):
        val = self.tables.get(name, [])
        if isinstance(val, FakeQuery):
            return val
        return FakeQuery(data=val if isinstance(val, list) else [])

    def rpc(self, fn_name, params):
        self.rpc_calls.append((fn_name, params))
        mock_exec = MagicMock()
        if self.rpc_error:
            mock_exec.execute.side_effect = self.rpc_error
        else:
            mock_exec.execute.return_value = MagicMock(data=self.rpc_results.get(fn_name, []))
        return mock_exec


def test_calcular_aging_ar_mismo_dia_y_dia_anterior():
    hoy_iso = datetime.now(timezone.utc).isoformat()
    dias, demorado = svc.calcular_aging_ar(hoy_iso, "pendiente")
    assert dias == 0
    assert demorado is False

    ayer_iso = (datetime.now(timezone.utc) - timedelta(days=2)).isoformat()
    dias2, demorado2 = svc.calcular_aging_ar(ayer_iso, "pendiente")
    assert dias2 >= 1
    assert demorado2 is True

    # Estados terminales no marcan demora
    dias_h, dem_h = svc.calcular_aging_ar(ayer_iso, "hecho")
    assert dias_h == 0
    assert dem_h is False


def test_is_phone_allowed_fail_closed(monkeypatch):
    monkeypatch.setenv("APP_ENV", "staging")
    monkeypatch.delenv("RAILWAY_ENVIRONMENT_NAME", raising=False)
    monkeypatch.delenv("WHATSAPP_TEST_ALLOWLIST", raising=False)
    assert svc.is_phone_allowed_in_env("5492615551234") is False

    monkeypatch.setenv("WHATSAPP_TEST_ALLOWLIST", "5492615551234")
    with patch.object(svc, "_normalize_phone_safe", side_effect=lambda p: p.strip().replace("+", "")):
        assert svc.is_phone_allowed_in_env("5492615551234") is True
        assert svc.is_phone_allowed_in_env("5492619999999") is False

    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.delenv("WHATSAPP_TEST_ALLOWLIST", raising=False)
    assert svc.is_phone_allowed_in_env("5492619999999") is True

    monkeypatch.delenv("APP_ENV", raising=False)
    monkeypatch.setenv("RAILWAY_ENVIRONMENT_NAME", "rama_pruebas")
    assert svc.is_phone_allowed_in_env("5492619999999") is False

    monkeypatch.setenv("RAILWAY_ENVIRONMENT_NAME", "production")
    assert svc.is_phone_allowed_in_env("5492619999999") is True


def test_crear_pedido_404_tipo_inactivo():
    sb = FakeSupabase(
        tables={
            "pacientes": [{"id": "pac-1"}],
            "tipos_pedido_medico": [{"id": "tipo-1", "activo": False}],
        }
    )
    actor = _make_actor(perms=[("pendientes-medicos", "crear")])
    with patch.object(svc, "_get_sb", return_value=sb):
        with pytest.raises(HTTPException) as exc:
            svc.crear_pedido(
                actor,
                PedidoMedicoCreate(
                    paciente_id="pac-1",
                    tipo_pedido_id="tipo-1",
                    medico_asignado_id="med-1",
                    detalle="Pedido de prueba",
                ),
            )
    assert exc.value.status_code == 404


def test_crear_pedido_deduplicacion_30s():
    existing_row = {
        "id": "ped-dup",
        "paciente_id": "pac-1",
        "tipo_pedido_id": "tipo-1",
        "medico_asignado_id": "med-1",
        "creado_por_usuario_id": "u-1",
        "detalle": "Receta lentes",
        "estado": "pendiente",
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    sb = FakeSupabase(
        tables={
            "pacientes": [{"id": "pac-1", "nombre": "Juan"}],
            "tipos_pedido_medico": [{"id": "tipo-1", "activo": True, "nombre": "Receta"}],
            "prestadores": [{"id": "med-1", "activo": True, "nombre_apellido": "Dra. Test"}],
            "pedidos_medicos": [existing_row],
            "usuarios_perfil": [{"id": "u-1", "nombre_completo": "Recep"}],
        }
    )
    actor = _make_actor(perms=[("pendientes-medicos", "crear")])
    with patch.object(svc, "_get_sb", return_value=sb):
        out = svc.crear_pedido(
            actor,
            PedidoMedicoCreate(
                paciente_id="pac-1",
                tipo_pedido_id="tipo-1",
                medico_asignado_id="med-1",
                detalle="Receta lentes",
            ),
        )
    assert out["id"] == "ped-dup"


def test_transicionar_observado_requiere_motivo():
    pedido = {
        "id": "ped-1",
        "estado": "pendiente",
        "medico_asignado_id": "med-1",
        "creado_por_usuario_id": "rec-1",
        "tipo_pedido_id": "tipo-1",
        "paciente_id": "pac-1",
    }
    sb = FakeSupabase(tables={"pedidos_medicos": [pedido]})
    actor = _make_actor(prestador_id="med-1", perms=[("pendientes-medicos", "resolver")])
    with patch.object(svc, "_get_sb", return_value=sb):
        with pytest.raises(HTTPException) as exc:
            svc.transicionar_pedido(actor, "ped-1", PedidoEstadoUpdate(estado="observado", motivo="ok"))
    assert exc.value.status_code == 422


def test_transicionar_resolver_otro_medico_403():
    pedido = {
        "id": "ped-1",
        "estado": "pendiente",
        "medico_asignado_id": "med-otro",
        "creado_por_usuario_id": "rec-1",
        "tipo_pedido_id": "tipo-1",
        "paciente_id": "pac-1",
    }
    sb = FakeSupabase(tables={"pedidos_medicos": [pedido]})
    actor = _make_actor(prestador_id="med-1", perms=[("pendientes-medicos", "resolver")])
    with patch.object(svc, "_get_sb", return_value=sb):
        with pytest.raises(HTTPException) as exc:
            svc.transicionar_pedido(actor, "ped-1", PedidoEstadoUpdate(estado="hecho"))
    assert exc.value.status_code == 403


def test_transicionar_hecho_con_whatsapp_sin_telefono_422():
    pedido = {
        "id": "ped-1",
        "estado": "pendiente",
        "medico_asignado_id": "med-1",
        "creado_por_usuario_id": "rec-1",
        "tipo_pedido_id": "tipo-1",
        "paciente_id": "pac-1",
    }
    sb = FakeSupabase(
        tables={
            "pedidos_medicos": [pedido],
            "tipos_pedido_medico": [{"id": "tipo-1", "nombre": "Receta", "permite_whatsapp": True, "whatsapp_mensaje_default": "Lista"}],
            "pacientes": [{"id": "pac-1", "telefono": None}],
        }
    )
    actor = _make_actor(prestador_id="med-1", perms=[("pendientes-medicos", "resolver")])
    with patch.object(svc, "_get_sb", return_value=sb):
        with pytest.raises(HTTPException) as exc:
            svc.transicionar_pedido(actor, "ped-1", PedidoEstadoUpdate(estado="hecho", enviar_whatsapp=True))
    assert exc.value.status_code == 422


def test_transicionar_rpc_invalid_transition_409():
    pedido = {
        "id": "ped-1",
        "estado": "hecho",
        "medico_asignado_id": "med-1",
        "creado_por_usuario_id": "rec-1",
        "tipo_pedido_id": "tipo-1",
        "paciente_id": "pac-1",
    }
    sb = FakeSupabase(
        tables={"pedidos_medicos": [pedido]},
        rpc_error=RuntimeError("INVALID_TRANSITION: hecho -> observado no permitida"),
    )
    actor = _make_actor(prestador_id="med-1", perms=[("pendientes-medicos", "resolver")])
    with patch.object(svc, "_get_sb", return_value=sb):
        with pytest.raises(HTTPException) as exc:
            svc.transicionar_pedido(actor, "ped-1", PedidoEstadoUpdate(estado="observado", motivo="motivo valido"))
    assert exc.value.status_code == 409


def test_preparar_reintento_whatsapp_lock_409():
    pedido = {
        "id": "ped-1",
        "estado": "hecho",
        "wa_estado": "pendiente",
        "wa_telefono_destino": "5492615551234",
        "medico_asignado_id": "med-1",
    }
    sb = FakeSupabase(tables={"pedidos_medicos": [pedido]}, rpc_results={"adquirir_lock_reintento_whatsapp": []})
    actor = _make_actor(perms=[("pendientes-medicos", "crear")])
    with patch.object(svc, "_get_sb", return_value=sb):
        with pytest.raises(HTTPException) as exc:
            svc.preparar_reintento_whatsapp(actor, "ped-1")
    assert exc.value.status_code == 409


def test_despachar_whatsapp_simulado_cuando_no_permitido(monkeypatch):
    monkeypatch.setenv("APP_ENV", "staging")
    monkeypatch.delenv("WHATSAPP_TEST_ALLOWLIST", raising=False)

    pedido = {
        "id": "ped-1",
        "estado": "hecho",
        "paciente_id": "pac-1",
        "wa_telefono_destino": "5492615551234",
        "wa_aviso_texto": "Lista",
    }
    sb = FakeSupabase(tables={"pedidos_medicos": [pedido]})
    with patch.object(svc, "_get_sb", return_value=sb), \
         patch.object(svc, "_normalize_phone_safe", return_value="5492615551234"):
        res = svc.despachar_whatsapp_pedido("ped-1", "actor-1")
    assert res["status"] == "simulado_test"


def test_despachar_whatsapp_enviado_linea_2(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")

    pedido = {
        "id": "ped-1",
        "estado": "hecho",
        "paciente_id": "pac-1",
        "wa_telefono_destino": "5492615551234",
        "wa_aviso_texto": "Tu receta ya está lista.",
    }
    sb = FakeSupabase(
        tables={
            "pedidos_medicos": [pedido],
            "pacientes": [{"id": "pac-1", "nombre": "Juan Pérez"}],
        }
    )

    mock_client_instance = MagicMock()
    mock_client_instance.send_template = AsyncMock(return_value={"wamid": "wamid.123"})

    with patch.object(svc, "_get_sb", return_value=sb), \
         patch.object(svc, "_normalize_phone_safe", return_value="5492615551234"), \
         patch("app.services.whatsapp_cloud.client.get_whatsapp_estudios_credentials", return_value=("phone-id-2", "token-2")), \
         patch("app.services.whatsapp_cloud.client.WhatsAppCloudClient", return_value=mock_client_instance), \
         patch("app.whatsapp.whatsapp_manager._safe_run_async", side_effect=lambda coro: {"wamid": "wamid.123"}), \
         patch("app.db.get_or_create_conversacion", return_value={"id": "conv-1"}), \
         patch("app.db.guardar_mensaje") as mock_guardar:
        res = svc.despachar_whatsapp_pedido("ped-1", "actor-1")

    assert res["status"] == "enviado"
    assert res["wamid"] == "wamid.123"
    mock_guardar.assert_called_once()
    assert mock_guardar.call_args.kwargs["linea"] == "linea_2"


def test_listar_pedidos_sin_ver_todos_403():
    sb = FakeSupabase()
    actor = _make_actor(prestador_id="med-1", perms=[("pendientes-medicos", "ver")])
    with patch.object(svc, "_get_sb", return_value=sb):
        with pytest.raises(HTTPException) as exc:
            svc.listar_pedidos(actor, vista="seguimiento_todos")
    assert exc.value.status_code == 403


def test_obtener_resumen_hibrido():
    sb = FakeSupabase(
        tables={
            "pedidos_medicos": FakeQuery(data=[{"id": "1"}], count=2),
            "prescripciones_electronicas": FakeQuery(data=[{"id": "2"}], count=3),
        }
    )
    actor = _make_actor(
        prestador_id="med-1",
        perms=[
            ("pendientes-medicos", "ver"),
            ("pendientes-medicos", "crear"),
            ("prescripciones", "ver"),
        ],
    )
    with patch.object(svc, "_get_sb", return_value=sb):
        res = svc.obtener_resumen_pendientes(actor)
    assert res["pendientes_medicos"] == 2
    assert res["firmas_pendientes"] == 3
    assert res["observados_recepcion"] == 2
    assert res["devoluciones_pendientes"] == 2
    assert res["total_badge"] == 9


def test_calcular_aging_pendiente_devolucion_usa_resuelto_at():
    hace_3_dias = (datetime.now(timezone.utc) - timedelta(days=3)).isoformat()
    hoy = datetime.now(timezone.utc).isoformat()
    dias, demorado = svc.calcular_aging_ar(hace_3_dias, "pendiente_devolucion", resuelto_at_str=hoy)
    assert dias == 0
    assert demorado is False

    hace_2_dias = (datetime.now(timezone.utc) - timedelta(days=2)).isoformat()
    dias2, demorado2 = svc.calcular_aging_ar(hace_3_dias, "pendiente_devolucion", resuelto_at_str=hace_2_dias)
    assert dias2 >= 1
    assert demorado2 is True


def test_transicionar_pendiente_devolucion_bloquea_whatsapp_422():
    pedido = {
        "id": "ped-1",
        "estado": "pendiente",
        "medico_asignado_id": "med-1",
        "creado_por_usuario_id": "rec-1",
        "tipo_pedido_id": "tipo-1",
        "paciente_id": "pac-1",
    }
    sb = FakeSupabase(tables={"pedidos_medicos": [pedido]})
    actor = _make_actor(prestador_id="med-1", perms=[("pendientes-medicos", "resolver")])
    with patch.object(svc, "_get_sb", return_value=sb):
        with pytest.raises(HTTPException) as exc:
            svc.transicionar_pedido(
                actor,
                "ped-1",
                PedidoEstadoUpdate(estado="pendiente_devolucion", enviar_whatsapp=True),
            )
    assert exc.value.status_code == 422


def test_transicionar_pendiente_devolucion_a_hecho_por_recepcion():
    pedido = {
        "id": "ped-1",
        "estado": "pendiente_devolucion",
        "medico_asignado_id": "med-otro",
        "creado_por_usuario_id": "rec-otra",
        "tipo_pedido_id": "tipo-1",
        "paciente_id": "pac-1",
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    updated_row = {**pedido, "estado": "hecho", "comunicado_por_usuario_id": "rec-1"}
    sb = FakeSupabase(
        tables={
            "pedidos_medicos": [pedido],
            "pacientes": [{"id": "pac-1", "nombre": "Ana"}],
            "tipos_pedido_medico": [{"id": "tipo-1", "nombre": "Ver Estudios"}],
            "prestadores": [{"id": "med-otro", "nombre_apellido": "Dra. Test"}],
            "usuarios_perfil": [{"id": "rec-otra", "nombre_completo": "Recep"}],
        },
        rpc_results={"transicionar_pedido_medico": [updated_row]},
    )
    actor = _make_actor(uid="rec-1", rol="recepcion", prestador_id=None, perms=[("pendientes-medicos", "crear")])
    with patch.object(svc, "_get_sb", return_value=sb):
        out, should_wa = svc.transicionar_pedido(actor, "ped-1", PedidoEstadoUpdate(estado="hecho"))
    assert out["estado"] == "hecho"
    assert should_wa is False
    assert sb.rpc_calls[0][0] == "transicionar_pedido_medico"


def test_transicionar_pendiente_devolucion_a_pendiente_requiere_motivo():
    pedido = {
        "id": "ped-1",
        "estado": "pendiente_devolucion",
        "medico_asignado_id": "med-1",
        "creado_por_usuario_id": "rec-1",
        "tipo_pedido_id": "tipo-1",
        "paciente_id": "pac-1",
    }
    sb = FakeSupabase(tables={"pedidos_medicos": [pedido]})
    actor = _make_actor(uid="rec-1", rol="recepcion", prestador_id=None, perms=[("pendientes-medicos", "crear")])
    with patch.object(svc, "_get_sb", return_value=sb):
        with pytest.raises(HTTPException) as exc:
            svc.transicionar_pedido(actor, "ped-1", PedidoEstadoUpdate(estado="pendiente", motivo="no"))
    assert exc.value.status_code == 422


def test_registrar_intento_contacto_rpc():
    from app.schemas.pendientes_medicos import IntentoContactoRequest

    pedido = {
        "id": "ped-1",
        "estado": "pendiente_devolucion",
        "medico_asignado_id": "med-1",
        "creado_por_usuario_id": "rec-1",
        "tipo_pedido_id": "tipo-1",
        "paciente_id": "pac-1",
        "intentos_contacto": 0,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    updated_row = {**pedido, "intentos_contacto": 1, "ultimo_intento_contacto_nota": "No atiende"}
    sb = FakeSupabase(
        tables={
            "pedidos_medicos": [pedido],
            "pacientes": [{"id": "pac-1", "nombre": "Ana"}],
            "tipos_pedido_medico": [{"id": "tipo-1", "nombre": "Ver Estudios"}],
            "prestadores": [{"id": "med-1", "nombre_apellido": "Dra. Test"}],
            "usuarios_perfil": [{"id": "rec-1", "nombre_completo": "Recep"}],
        },
        rpc_results={"registrar_intento_contacto_pedido": [updated_row]},
    )
    actor = _make_actor(uid="rec-1", rol="recepcion", prestador_id=None, perms=[("pendientes-medicos", "crear")])
    with patch.object(svc, "_get_sb", return_value=sb):
        out = svc.registrar_intento_contacto(actor, "ped-1", IntentoContactoRequest(nota="No atiende"))
    assert out["intentos_contacto"] == 1
    assert out["ultimo_intento_contacto_nota"] == "No atiende"


def test_transicionar_pendiente_devolucion_a_hecho_con_nota_comunicacion():
    pedido = {
        "id": "ped-1",
        "estado": "pendiente_devolucion",
        "medico_asignado_id": "med-otro",
        "creado_por_usuario_id": "rec-otra",
        "tipo_pedido_id": "tipo-1",
        "paciente_id": "pac-1",
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    updated_row = {
        **pedido,
        "estado": "hecho",
        "comunicado_por_usuario_id": "rec-1",
        "nota_comunicacion": "Hablé con el paciente, retira mañana.",
    }
    sb = FakeSupabase(
        tables={
            "pedidos_medicos": [pedido],
            "pacientes": [{"id": "pac-1", "nombre": "Ana"}],
            "tipos_pedido_medico": [{"id": "tipo-1", "nombre": "Ver Estudios"}],
            "prestadores": [{"id": "med-otro", "nombre_apellido": "Dra. Test"}],
            "usuarios_perfil": [
                {"id": "rec-otra", "nombre_completo": "Recep Creadora"},
                {"id": "rec-1", "nombre_completo": "Recep Cierre"},
            ],
        },
        rpc_results={"transicionar_pedido_medico": [updated_row]},
    )
    actor = _make_actor(uid="rec-1", rol="recepcion", prestador_id=None, perms=[("pendientes-medicos", "crear")])
    with patch.object(svc, "_get_sb", return_value=sb):
        out, should_wa = svc.transicionar_pedido(
            actor,
            "ped-1",
            PedidoEstadoUpdate(estado="hecho", nota_comunicacion="  Hablé con el paciente, retira mañana.  "),
        )
    assert out["estado"] == "hecho"
    assert out["nota_comunicacion"] == "Hablé con el paciente, retira mañana."
    assert out["comunicado_por_nombre"] == "Recep Cierre"
    assert should_wa is False
    rpc_name, rpc_params = sb.rpc_calls[0]
    assert rpc_name == "transicionar_pedido_medico"
    assert rpc_params["p_nota_comunicacion"] == "Hablé con el paciente, retira mañana."


def test_transicionar_pendiente_devolucion_sin_nota_omite_param_rpc():
    pedido = {
        "id": "ped-1",
        "estado": "pendiente_devolucion",
        "medico_asignado_id": "med-otro",
        "creado_por_usuario_id": "rec-otra",
        "tipo_pedido_id": "tipo-1",
        "paciente_id": "pac-1",
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    updated_row = {**pedido, "estado": "hecho", "comunicado_por_usuario_id": "rec-1"}
    sb = FakeSupabase(
        tables={
            "pedidos_medicos": [pedido],
            "pacientes": [{"id": "pac-1", "nombre": "Ana"}],
            "tipos_pedido_medico": [{"id": "tipo-1", "nombre": "Ver Estudios"}],
            "prestadores": [{"id": "med-otro", "nombre_apellido": "Dra. Test"}],
            "usuarios_perfil": [{"id": "rec-otra", "nombre_completo": "Recep"}],
        },
        rpc_results={"transicionar_pedido_medico": [updated_row]},
    )
    actor = _make_actor(uid="rec-1", rol="recepcion", prestador_id=None, perms=[("pendientes-medicos", "crear")])
    with patch.object(svc, "_get_sb", return_value=sb):
        svc.transicionar_pedido(actor, "ped-1", PedidoEstadoUpdate(estado="hecho", nota_comunicacion="   "))
    _, rpc_params = sb.rpc_calls[0]
    assert "p_nota_comunicacion" not in rpc_params


def test_handle_rpc_error_invalid_nota_422():
    exc = svc._handle_rpc_error(Exception("INVALID_NOTA: nota de comunicación excede 1000 caracteres"))
    assert exc.status_code == 422


def test_ver_todos_solo_lectura_bloquea_transiciones_403():
    from app.schemas.pendientes_medicos import IntentoContactoRequest

    pedido = {
        "id": "ped-1",
        "estado": "pendiente_devolucion",
        "medico_asignado_id": "med-otro",
        "creado_por_usuario_id": "rec-1",
        "tipo_pedido_id": "tipo-1",
        "paciente_id": "pac-1",
        "wa_telefono_destino": "5492615551234",
    }
    sb = FakeSupabase(tables={"pedidos_medicos": [pedido]})
    actor = _make_actor(
        uid="auditor-1",
        rol="supervisor",
        prestador_id=None,
        perms=[("pendientes-medicos", "ver"), ("pendientes-medicos", "ver_todos")],
    )
    with patch.object(svc, "_get_sb", return_value=sb):
        for target_estado in ("hecho", "pendiente", "cancelado"):
            with pytest.raises(HTTPException) as exc:
                svc.transicionar_pedido(actor, "ped-1", PedidoEstadoUpdate(estado=target_estado, motivo="motivo valido"))
            assert exc.value.status_code == 403

        with pytest.raises(HTTPException) as exc_int:
            svc.registrar_intento_contacto(actor, "ped-1", IntentoContactoRequest(nota="intento"))
        assert exc_int.value.status_code == 403

        with pytest.raises(HTTPException) as exc_wa:
            svc.preparar_reintento_whatsapp(actor, "ped-1")
        assert exc_wa.value.status_code == 403


def test_admin_sin_prestador_puede_resolver_y_cancelar():
    pedido = {
        "id": "ped-1",
        "estado": "pendiente",
        "medico_asignado_id": "med-otro",
        "creado_por_usuario_id": "rec-1",
        "tipo_pedido_id": "tipo-1",
        "paciente_id": "pac-1",
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    updated_hecho = {**pedido, "estado": "hecho"}
    updated_cancelado = {**pedido, "estado": "cancelado"}
    actor = _make_actor(
        uid="admin-1",
        rol="admin",
        prestador_id=None,
        perms=[("pendientes-medicos", "ver"), ("pendientes-medicos", "resolver"), ("pendientes-medicos", "crear")],
    )
    sb1 = FakeSupabase(
        tables={
            "pedidos_medicos": [pedido],
            "pacientes": [{"id": "pac-1", "nombre": "Ana"}],
            "tipos_pedido_medico": [{"id": "tipo-1", "nombre": "Receta"}],
            "prestadores": [{"id": "med-otro", "nombre_apellido": "Dra. Test"}],
            "usuarios_perfil": [{"id": "rec-1", "nombre_completo": "Recep"}],
        },
        rpc_results={"transicionar_pedido_medico": [updated_hecho]},
    )
    with patch.object(svc, "_get_sb", return_value=sb1):
        out, _ = svc.transicionar_pedido(actor, "ped-1", PedidoEstadoUpdate(estado="hecho"))
    assert out["estado"] == "hecho"

    sb2 = FakeSupabase(
        tables={
            "pedidos_medicos": [pedido],
            "pacientes": [{"id": "pac-1", "nombre": "Ana"}],
            "tipos_pedido_medico": [{"id": "tipo-1", "nombre": "Receta"}],
            "prestadores": [{"id": "med-otro", "nombre_apellido": "Dra. Test"}],
            "usuarios_perfil": [{"id": "rec-1", "nombre_completo": "Recep"}],
        },
        rpc_results={"transicionar_pedido_medico": [updated_cancelado]},
    )
    with patch.object(svc, "_get_sb", return_value=sb2):
        out2, _ = svc.transicionar_pedido(actor, "ped-1", PedidoEstadoUpdate(estado="cancelado", motivo="Error carga"))
    assert out2["estado"] == "cancelado"


def test_recepcion_con_crear_puede_cancelar_pedido_de_otra_recepcionista():
    pedido = {
        "id": "ped-1",
        "estado": "observado",
        "medico_asignado_id": "med-otro",
        "creado_por_usuario_id": "rec-otra",
        "tipo_pedido_id": "tipo-1",
        "paciente_id": "pac-1",
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    updated = {**pedido, "estado": "cancelado"}
    sb = FakeSupabase(
        tables={
            "pedidos_medicos": [pedido],
            "pacientes": [{"id": "pac-1", "nombre": "Ana"}],
            "tipos_pedido_medico": [{"id": "tipo-1", "nombre": "Receta"}],
            "prestadores": [{"id": "med-otro", "nombre_apellido": "Dra. Test"}],
            "usuarios_perfil": [{"id": "rec-otra", "nombre_completo": "Recep A"}],
        },
        rpc_results={"transicionar_pedido_medico": [updated]},
    )
    actor = _make_actor(uid="rec-b", rol="recepcion", prestador_id=None, perms=[("pendientes-medicos", "crear")])
    with patch.object(svc, "_get_sb", return_value=sb):
        out, _ = svc.transicionar_pedido(actor, "ped-1", PedidoEstadoUpdate(estado="cancelado", motivo="Ya resuelto"))
    assert out["estado"] == "cancelado"


def test_recepcion_con_crear_puede_ver_auditoria_de_otro_creador():
    pedido = {
        "id": "ped-1",
        "medico_asignado_id": "med-otro",
        "creado_por_usuario_id": "rec-a",
    }
    sb = FakeSupabase(
        tables={
            "pedidos_medicos": [pedido],
            "pedidos_medicos_auditoria": [
                {
                    "id": "aud-1",
                    "pedido_id": "ped-1",
                    "evento": "creado",
                    "actor_usuario_id": "rec-a",
                    "created_at": datetime.now(timezone.utc).isoformat(),
                }
            ],
            "usuarios_perfil": [{"id": "rec-a", "nombre_completo": "Recep A"}],
        }
    )
    actor = _make_actor(uid="rec-b", rol="recepcion", prestador_id=None, perms=[("pendientes-medicos", "crear")])
    with patch.object(svc, "_get_sb", return_value=sb):
        items = svc.obtener_auditoria_pedido(actor, "ped-1")
    assert len(items) == 1
    assert items[0]["actor_nombre"] == "Recep A"


def test_sanitize_postgrest_search_y_busqueda_vacia():
    assert svc._sanitize_postgrest_search("PEÑA, JUAN") == "PEÑA JUAN"
    assert svc._sanitize_postgrest_search("a(b)%c*d\"e\\f") == "a b c d e f"
    assert svc._sanitize_postgrest_search(",,,%%%()") == ""

    sb = FakeSupabase(tables={"pacientes": [{"id": "pac-1"}]})
    actor = _make_actor(uid="rec-1", rol="recepcion", prestador_id=None, perms=[("pendientes-medicos", "ver"), ("pendientes-medicos", "crear")])
    with patch.object(svc, "_get_sb", return_value=sb):
        res = svc.listar_pedidos(actor, vista="observados", paciente_q=",,,%%%")
    assert res == {"items": [], "total": 0, "limit": 50, "offset": 0}


def test_crear_y_reasignar_medico_inactivo_422():
    sb = FakeSupabase(
        tables={
            "pacientes": [{"id": "pac-1"}],
            "tipos_pedido_medico": [{"id": "tipo-1", "activo": True}],
            "prestadores": [{"id": "med-inactivo", "activo": False}],
        }
    )
    actor = _make_actor(perms=[("pendientes-medicos", "crear"), ("pendientes-medicos", "reasignar")])
    with patch.object(svc, "_get_sb", return_value=sb):
        with pytest.raises(HTTPException) as exc_create:
            svc.crear_pedido(
                actor,
                PedidoMedicoCreate(
                    paciente_id="pac-1",
                    tipo_pedido_id="tipo-1",
                    medico_asignado_id="med-inactivo",
                    detalle="Detalle valido",
                ),
            )
        assert exc_create.value.status_code == 422

        with pytest.raises(HTTPException) as exc_reas:
            svc.reasignar_pedido(
                actor,
                "ped-1",
                PedidoReasignarRequest(medico_asignado_id="med-inactivo", motivo="cambio"),
            )
        assert exc_reas.value.status_code == 422


def test_resumen_demorados_separados_observados_y_devoluciones():
    counts_seq = [
        MagicMock(data=[], count=3),  # observados_recepcion
        MagicMock(data=[], count=2),  # demorados_observados
        MagicMock(data=[], count=4),  # devoluciones_pendientes
        MagicMock(data=[], count=1),  # demorados_devoluciones
    ]
    mock_sb = MagicMock()
    mock_table = MagicMock()
    mock_table.select.return_value = mock_table
    mock_table.eq.return_value = mock_table
    mock_table.lt.return_value = mock_table
    mock_table.execute.side_effect = counts_seq
    mock_sb.table.return_value = mock_table

    actor = _make_actor(uid="rec-1", rol="recepcion", prestador_id=None, perms=[("pendientes-medicos", "crear")])
    with patch.object(svc, "_get_sb", return_value=mock_sb):
        res = svc.obtener_resumen_pendientes(actor)

    assert res["observados_recepcion"] == 3
    assert res["demorados_observados"] == 2
    assert res["devoluciones_pendientes"] == 4
    assert res["demorados_devoluciones"] == 1
    assert res["demorados_count"] == 0
