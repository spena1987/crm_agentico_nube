import os
import sys
from unittest.mock import MagicMock, patch

import pytest
from fastapi import HTTPException

BACKEND_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if BACKEND_ROOT not in sys.path:
    sys.path.insert(0, BACKEND_ROOT)

from app.services import historia_oftalmo_service as hos
from app.services.historia_oftalmo_service import HistoriaOftalmoService


class FakeTableOp:
    def __init__(self, table_name, recorder, fail_tables=None):
        self.table_name = table_name
        self.recorder = recorder
        self.fail_tables = fail_tables or set()
        self.payload = None

    def update(self, payload):
        self.payload = payload
        return self

    def eq(self, col, val):
        return self

    def execute(self):
        self.recorder.append((self.table_name, self.payload))
        if self.table_name in self.fail_tables:
            raise RuntimeError(f"Simulated DB error on {self.table_name}")
        return MagicMock(data=[self.payload] if self.payload is not None else [])


class FakeSupabase:
    def __init__(self, fail_tables=None):
        self.calls = []
        self.fail_tables = fail_tables or set()

    def table(self, name):
        return FakeTableOp(name, self.calls, self.fail_tables)


def test_sin_permiso_solo_paciente_lanza_permission_error_sin_escribir():
    sb = FakeSupabase()
    with (
        patch.object(hos, "supabase", sb),
        patch.object(hos, "verificar_permiso_usuario", return_value=False) as mock_perm,
        patch.object(hos, "log_event") as mock_log,
    ):
        with pytest.raises(PermissionError):
            HistoriaOftalmoService.save_antecedentes(
                "pac-1",
                {"email": "nuevo@example.com", "obra_social": "OSDE", "nombre_completo": "TEST"},
                user_payload={"sub": "med-1"},
            )

    mock_perm.assert_called_once_with({"sub": "med-1"}, "pacientes", "editar")
    assert sb.calls == []
    assert any(c.kwargs.get("accion") == "FILIACION_DENEGADA_RBAC" for c in mock_log.call_args_list)


def test_user_payload_none_fail_closed_contra_helper_real():
    sb = FakeSupabase()
    with patch.object(hos, "supabase", sb), patch.object(hos, "log_event"):
        with pytest.raises(PermissionError):
            HistoriaOftalmoService.save_antecedentes(
                "pac-1",
                {"paciente": {"email": "nuevo@example.com"}},
                user_payload=None,
            )
    assert sb.calls == []


def test_sin_permiso_payload_mixto_guarda_hc_y_descarta_paciente():
    sb = FakeSupabase()
    with (
        patch.object(hos, "supabase", sb),
        patch.object(hos, "verificar_permiso_usuario", return_value=False),
        patch.object(hos, "log_event"),
    ):
        res = HistoriaOftalmoService.save_antecedentes(
            "pac-1",
            {
                "historia": {"alergias": "Penicilina"},
                "paciente": {"email": "hack@example.com", "obra_social": "FAKE"},
            },
            user_payload={"sub": "med-1"},
        )

    assert res["success"] is True
    assert res["paciente_actualizado"] is False
    tablas = [c[0] for c in sb.calls]
    assert tablas == ["historias_clinicas_oftalmo"]
    assert sb.calls[0][1]["alergias"] == "Penicilina"


def test_con_permiso_normaliza_fecha_nacimiento_vacia_a_none_y_actualiza_email():
    sb = FakeSupabase()
    with (
        patch.object(hos, "supabase", sb),
        patch.object(hos, "verificar_permiso_usuario", return_value=True),
        patch.object(hos, "log_event"),
    ):
        res = HistoriaOftalmoService.save_antecedentes(
            "pac-1",
            {
                "paciente": {
                    "email": "paciente@example.com",
                    "fecha_nacimiento": "   ",
                }
            },
            user_payload={"sub": "rec-1"},
        )

    assert res["success"] is True
    assert res["paciente_actualizado"] is True
    assert len(sb.calls) == 1
    assert sb.calls[0][0] == "pacientes"
    assert sb.calls[0][1]["email"] == "paciente@example.com"
    assert sb.calls[0][1]["fecha_nacimiento"] is None


def test_con_permiso_error_en_pacientes_update_devuelve_false():
    sb = FakeSupabase(fail_tables={"pacientes"})
    with (
        patch.object(hos, "supabase", sb),
        patch.object(hos, "verificar_permiso_usuario", return_value=True),
        patch.object(hos, "log_event"),
    ):
        res = HistoriaOftalmoService.save_antecedentes(
            "pac-1",
            {"paciente": {"email": "paciente@example.com", "nro_afiliado": "123"}},
            user_payload={"sub": "rec-1"},
        )

    assert res["success"] is True
    assert res["paciente_actualizado"] is False


def test_solo_campos_clinicos_no_invoca_verificar_permiso_lazy_rbac():
    sb = FakeSupabase()
    with (
        patch.object(hos, "supabase", sb),
        patch.object(hos, "verificar_permiso_usuario") as mock_perm,
        patch.object(hos, "log_event"),
    ):
        res = HistoriaOftalmoService.save_antecedentes(
            "pac-1",
            {"historia": {"ocupacion": "Arquitecto"}},
            user_payload={"sub": "med-1"},
        )

    assert res["success"] is True
    assert res["paciente_actualizado"] is False
    mock_perm.assert_not_called()
    assert [c[0] for c in sb.calls] == ["historias_clinicas_oftalmo"]


def test_endpoint_traduce_permission_error_a_http_403():
    from app import main as main_mod

    with patch.object(
        main_mod.HistoriaOftalmoService,
        "save_antecedentes",
        side_effect=PermissionError("No posee permiso"),
    ):
        with pytest.raises(HTTPException) as exc_info:
            main_mod.save_antecedentes_oftalmo_endpoint(
                "pac-1",
                payload={"paciente": {"email": "x@example.com"}},
                current_user={"sub": "med-1"},
            )
    assert exc_info.value.status_code == 403
