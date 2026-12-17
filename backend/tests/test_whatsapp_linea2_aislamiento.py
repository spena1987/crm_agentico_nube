import asyncio
import os
import sys
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app import db
from app.services.historia_oftalmo_service import HistoriaOftalmoService
from app.services.whatsapp_cloud.worker import handle_estudios_line_inbound_message


def test_guardar_mensaje_linea2_no_actualiza_conversaciones():
    mock_sb = MagicMock()
    mensajes_tbl = MagicMock()
    conversaciones_tbl = MagicMock()
    mensajes_tbl.insert.return_value.execute.return_value = MagicMock(
        data=[{"id": "msg-2", "linea": "linea_2", "contenido": "Receta PDF"}]
    )

    def _table(name):
        return mensajes_tbl if name == "mensajes" else conversaciones_tbl

    mock_sb.table.side_effect = _table

    with patch.object(db, "supabase", mock_sb):
        res = db.guardar_mensaje(
            conversacion_id="conv-1",
            emisor="operador",
            contenido="Receta PDF",
            whatsapp_message_id="wamid.2",
            linea="linea_2",
            metadata_json={"line": "estudios"},
        )
        assert res["linea"] == "linea_2"
        inserted_payload = mensajes_tbl.insert.call_args[0][0]
        assert inserted_payload["linea"] == "linea_2"
        conversaciones_tbl.update.assert_not_called()


def test_guardar_mensaje_linea1_actualiza_conversaciones_y_valida_linea():
    mock_sb = MagicMock()
    mensajes_tbl = MagicMock()
    conversaciones_tbl = MagicMock()
    mensajes_tbl.insert.return_value.execute.return_value = MagicMock(
        data=[{"id": "msg-1", "linea": "linea_1", "contenido": "Hola"}]
    )

    def _table(name):
        return mensajes_tbl if name == "mensajes" else conversaciones_tbl

    mock_sb.table.side_effect = _table

    with patch.object(db, "supabase", mock_sb):
        with pytest.raises(ValueError):
            db.guardar_mensaje(conversacion_id="conv-1", emisor="operador", contenido="x", linea="linea_3")

        res = db.guardar_mensaje(
            conversacion_id="conv-1",
            emisor="operador",
            contenido="Hola",
            linea="linea_1",
        )
        assert res["linea"] == "linea_1"
        conversaciones_tbl.update.assert_called_once()


def test_obtener_mensajes_conversacion_filtra_linea1():
    mock_sb = MagicMock()
    q_chain = mock_sb.table.return_value.select.return_value.eq.return_value.eq.return_value
    q_chain.order.return_value.execute.return_value = MagicMock(data=[{"id": "m1", "linea": "linea_1"}])

    with patch.object(db, "supabase", mock_sb):
        rows = db.obtener_mensajes_conversacion("conv-1")
        assert len(rows) == 1
        mock_sb.table.return_value.select.return_value.eq.assert_called_with("conversacion_id", "conv-1")
        mock_sb.table.return_value.select.return_value.eq.return_value.eq.assert_called_with("linea", "linea_1")


def test_get_mensajes_hce_incluye_linea2_y_line_estudios_or():
    mock_sb = MagicMock()
    pac_tbl = MagicMock()
    pac_tbl.select.return_value.eq.return_value.limit.return_value.execute.return_value = MagicMock(
        data=[{"id": "pac-1", "nombre": "Juan", "telefono": "+5492614703230"}]
    )
    conv_tbl = MagicMock()
    conv_tbl.select.return_value.eq.return_value.execute.return_value = MagicMock(data=[{"id": "conv-1"}])
    msg_tbl = MagicMock()
    msg_tbl.select.return_value.in_.return_value.or_.return_value.order.return_value.limit.return_value.execute.return_value = MagicMock(
        data=[
            {
                "id": "m-rx",
                "created_at": "2026-12-16T05:00:00Z",
                "emisor": "operador",
                "contenido": "Receta anteojos",
                "linea": "linea_2",
                "metadata_json": {"line": "estudios"},
            },
            {
                "id": "m-legacy-est",
                "created_at": "2026-12-15T05:00:00Z",
                "emisor": "operador",
                "contenido": "Estudio",
                "linea": "linea_1",
                "metadata_json": {"line": "estudios"},
            },
        ]
    )

    def _table(name):
        if name == "pacientes":
            return pac_tbl
        if name == "conversaciones":
            return conv_tbl
        return msg_tbl

    mock_sb.table.side_effect = _table

    with patch("app.services.historia_oftalmo_service.supabase", mock_sb):
        res = HistoriaOftalmoService.get_mensajes_hce("pac-1")
        assert len(res) == 2
        msg_tbl.select.return_value.in_.return_value.or_.assert_called_once()


def test_despachar_comunicacion_hce_fail_closed_sin_linea2():
    mock_sb = MagicMock()
    mock_sb.table.return_value.select.return_value.eq.return_value.limit.return_value.execute.return_value = MagicMock(
        data=[{"id": "pac-1", "nombre": "Juan", "telefono": "+5492614703230"}]
    )
    fake_wa = MagicMock()
    fake_wa.phone_number_id = None

    with patch("app.services.historia_oftalmo_service.supabase", mock_sb), patch(
        "app.services.whatsapp_cloud.client.WhatsAppCloudClient", return_value=fake_wa
    ):
        with pytest.raises(ValueError, match="Línea 2"):
            asyncio.run(
                HistoriaOftalmoService.despachar_comunicacion_hce(
                    paciente_id="pac-1",
                    tipo_comunicacion="aviso_asistencial",
                    texto="Hola",
                )
            )


def test_worker_estudios_ignora_reaction_antes_de_mark_as_read():
    fake_wa = MagicMock()
    fake_wa.mark_as_read = AsyncMock()
    fake_wa.send_free_text = AsyncMock()
    fake_wa.close = AsyncMock()

    with patch(
        "app.services.whatsapp_cloud.client.get_whatsapp_estudios_credentials",
        return_value=("est-phone-1", "tok"),
    ), patch("app.services.whatsapp_cloud.client.WhatsAppCloudClient", return_value=fake_wa):
        asyncio.run(
            handle_estudios_line_inbound_message(
                {"id": "wamid.react", "from": "5492614703230", "type": "reaction"},
                "est-phone-1",
                "Juan",
            )
        )
        fake_wa.mark_as_read.assert_not_called()
        fake_wa.send_free_text.assert_not_called()
