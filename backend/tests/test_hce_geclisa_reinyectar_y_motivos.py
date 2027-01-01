from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from app.services.historia_oftalmo_service import HistoriaOftalmoService

VALID_CID = "11111111-1111-1111-1111-111111111111"
VALID_PID = "22222222-2222-2222-2222-222222222222"


def _make_consulta_row(estado_legal="SIGNED", geclisa_hc_id=100, grace_delta_hours=12):
    grace_until = (datetime.now(timezone.utc) + timedelta(hours=grace_delta_hours)).isoformat()
    return {
        "id": VALID_CID,
        "paciente_id": VALID_PID,
        "fecha": "2026-12-23",
        "created_at": "2026-12-23T10:00:00+00:00",
        "estado_legal": estado_legal,
        "grace_until": grace_until,
        "geclisa_hc_id": geclisa_hc_id,
        "motivos_consulta": ["Control anual", "Ojo seco"],
        "motivo_consulta": "Control anual, Ojo seco",
        "profesional_user_id": "33333333-3333-3333-3333-333333333333",
        "profesional_nombre": "Dra. Test",
        "pacientes": {"id": VALID_PID, "geclisa_ficha_id": 242646, "nombre": "Paciente Test"},
    }


def _mock_supabase(consulta_row, update_returns_data=True):
    sb = MagicMock()

    def _table(name):
        tbl = MagicMock()
        if name == "consultas_oftalmo":
            tbl.select.return_value.eq.return_value.limit.return_value.execute.return_value = SimpleNamespace(
                data=[consulta_row]
            )
            upd = tbl.update.return_value
            upd.eq.return_value.eq.return_value.execute.return_value = SimpleNamespace(
                data=[{"id": VALID_CID}] if update_returns_data else []
            )
            upd.eq.return_value.execute.return_value = SimpleNamespace(
                data=[{"id": VALID_CID}] if update_returns_data else []
            )
        elif name == "consultas_oftalmo_enmiendas":
            tbl.select.return_value.eq.return_value.order.return_value.execute.return_value = SimpleNamespace(data=[])
        else:
            tbl.insert.return_value.execute.return_value = SimpleNamespace(data=[{}])
        return tbl

    sb.table.side_effect = _table
    return sb


def test_signed_replacement_inserts_first_updates_db_then_deletes_old_with_physician_token():
    call_order = []
    fake_geclisa = MagicMock()
    fake_geclisa.grabar_texto_libre_hc.side_effect = lambda **kw: (
        call_order.append(("insert", kw.get("hc_id"), kw.get("token_override"), kw.get("exclude_hc_id")))
        or {"success": True, "hc_id": 101, "used_physician_token": True}
    )
    fake_geclisa.validar_editar_eliminar_hc.side_effect = lambda hc_id, token_override=None: (
        call_order.append(("validate_delete", hc_id, token_override))
        or {"permitido": True}
    )
    fake_geclisa.eliminar_hc.side_effect = lambda hc_id, token_override=None, allow_technical_fallback=True: (
        call_order.append(("delete", hc_id, token_override, allow_technical_fallback))
        or {"success": True, "hc_id": hc_id, "used_physician_token": True}
    )

    row = _make_consulta_row("SIGNED", 100, grace_delta_hours=12)
    with patch("app.services.historia_oftalmo_service.supabase", _mock_supabase(row)), \
         patch("app.services.historia_oftalmo_service.GeclisaClient", return_value=fake_geclisa), \
         patch("app.services.geclisa_auth_service.geclisa_physician_session_manager.get_active_token", return_value="phys-jwt"), \
         patch.object(HistoriaOftalmoService, "registrar_audit_log") as mock_audit:
        res = HistoriaOftalmoService.sincronizar_con_geclisa(
            VALID_CID, usuario_actual={"sub": "33333333-3333-3333-3333-333333333333", "geclisa_pre_id": 99}
        )

    assert res["success"] is True
    assert res["geclisa_hc_id"] == 101
    assert res["duplicado_en_geclisa"] is False
    assert call_order == [
        ("insert", None, "phys-jwt", 100),
        ("validate_delete", 100, "phys-jwt"),
        ("delete", 100, "phys-jwt", False),
    ]
    assert mock_audit.called
    assert mock_audit.call_args.kwargs["accion"] == "REINYECTAR_GECLISA"
    assert mock_audit.call_args.kwargs["detalles"]["prev_text_sha256"]


def test_signed_replacement_rejects_expired_grace_window_with_409():
    fake_geclisa = MagicMock()
    row = _make_consulta_row("SIGNED", 100, grace_delta_hours=-2)
    with patch("app.services.historia_oftalmo_service.supabase", _mock_supabase(row)), \
         patch("app.services.historia_oftalmo_service.GeclisaClient", return_value=fake_geclisa), \
         patch("app.services.geclisa_auth_service.geclisa_physician_session_manager.get_active_token", return_value="phys-jwt"):
        res = HistoriaOftalmoService.sincronizar_con_geclisa(
            VALID_CID, usuario_actual={"sub": "33333333-3333-3333-3333-333333333333", "geclisa_pre_id": 99}
        )

    assert res["success"] is False
    assert res["status_code"] == 409
    fake_geclisa.grabar_texto_libre_hc.assert_not_called()
    fake_geclisa.eliminar_hc.assert_not_called()


def test_signed_replacement_skips_delete_when_new_hc_id_missing_or_equal():
    fake_geclisa = MagicMock()
    fake_geclisa.grabar_texto_libre_hc.return_value = {"success": True, "hc_id": 100, "used_physician_token": True}
    row = _make_consulta_row("SIGNED", 100, grace_delta_hours=12)

    with patch("app.services.historia_oftalmo_service.supabase", _mock_supabase(row)), \
         patch("app.services.historia_oftalmo_service.GeclisaClient", return_value=fake_geclisa), \
         patch("app.services.geclisa_auth_service.geclisa_physician_session_manager.get_active_token", return_value="phys-jwt"), \
         patch.object(HistoriaOftalmoService, "registrar_audit_log"):
        res = HistoriaOftalmoService.sincronizar_con_geclisa(
            VALID_CID, usuario_actual={"sub": "33333333-3333-3333-3333-333333333333", "geclisa_pre_id": 99}
        )

    assert res["success"] is True
    assert res["duplicado_en_geclisa"] is True
    assert "warning" in res
    fake_geclisa.eliminar_hc.assert_not_called()


def test_signed_replacement_returns_duplicate_warning_if_delete_fails():
    fake_geclisa = MagicMock()
    fake_geclisa.grabar_texto_libre_hc.return_value = {"success": True, "hc_id": 101, "used_physician_token": True}
    fake_geclisa.validar_editar_eliminar_hc.return_value = {"permitido": True}
    fake_geclisa.eliminar_hc.return_value = {"success": False, "error": "HTTP 400 sin permisos", "used_physician_token": True}
    row = _make_consulta_row("SIGNED", 100, grace_delta_hours=12)

    with patch("app.services.historia_oftalmo_service.supabase", _mock_supabase(row)), \
         patch("app.services.historia_oftalmo_service.GeclisaClient", return_value=fake_geclisa), \
         patch("app.services.geclisa_auth_service.geclisa_physician_session_manager.get_active_token", return_value="phys-jwt"), \
         patch.object(HistoriaOftalmoService, "registrar_audit_log"):
        res = HistoriaOftalmoService.sincronizar_con_geclisa(
            VALID_CID, usuario_actual={"sub": "33333333-3333-3333-3333-333333333333", "geclisa_pre_id": 99}
        )

    assert res["success"] is True
    assert res["geclisa_hc_id"] == 101
    assert res["old_geclisa_hc_id"] == 100
    assert res["duplicado_en_geclisa"] is True
    assert "#101" in res["warning"] and "#100" in res["warning"]


def test_amended_consulta_does_not_delete_existing_hc():
    fake_geclisa = MagicMock()
    fake_geclisa.validar_editar_eliminar_hc.return_value = {"permitido": True}
    fake_geclisa.grabar_texto_libre_hc.return_value = {"success": True, "hc_id": 100, "used_physician_token": True}
    row = _make_consulta_row("AMENDED", 100, grace_delta_hours=-10)

    with patch("app.services.historia_oftalmo_service.supabase", _mock_supabase(row)), \
         patch("app.services.historia_oftalmo_service.GeclisaClient", return_value=fake_geclisa), \
         patch("app.services.geclisa_auth_service.geclisa_physician_session_manager.get_active_token", return_value="phys-jwt"):
        res = HistoriaOftalmoService.sincronizar_con_geclisa(
            VALID_CID, usuario_actual={"sub": "33333333-3333-3333-3333-333333333333", "geclisa_pre_id": 99}
        )

    assert res["success"] is True
    fake_geclisa.eliminar_hc.assert_not_called()
    assert fake_geclisa.grabar_texto_libre_hc.call_args.kwargs["hc_id"] == 100


def test_save_consulta_trims_and_recomputes_motivo_consulta_from_multiple_items():
    captured_payload = {}
    sb = MagicMock()

    def _table(name):
        tbl = MagicMock()
        if name == "historias_clinicas_oftalmo":
            tbl.select.return_value.eq.return_value.limit.return_value.execute.return_value = SimpleNamespace(
                data=[{"id": "h-1"}]
            )
        elif name == "consultas_oftalmo":
            tbl.select.return_value.eq.return_value.eq.return_value.limit.return_value.execute.return_value = SimpleNamespace(
                data=[]
            )

            def _insert(payload):
                captured_payload.update(payload)
                m = MagicMock()
                m.execute.return_value = SimpleNamespace(data=[{**payload, "id": VALID_CID, "updated_at": "2026-12-23T10:05:00Z"}])
                return m

            tbl.insert.side_effect = _insert
        return tbl

    sb.table.side_effect = _table

    with patch("app.services.historia_oftalmo_service.supabase", sb):
        saved = HistoriaOftalmoService.save_consulta(
            VALID_PID,
            {
                "fecha": "2026-12-23",
                "motivos_consulta": ["  Control anual ", "", "Ojo seco  "],
                "motivo_consulta": "Control anual",
            },
        )

    assert saved["consulta"]["motivos_consulta"] == ["Control anual", "Ojo seco"]
    assert saved["consulta"]["motivo_consulta"] == "Control anual, Ojo seco"
    assert captured_payload["motivos_consulta"] == ["Control anual", "Ojo seco"]
    assert captured_payload["motivo_consulta"] == "Control anual, Ojo seco"
