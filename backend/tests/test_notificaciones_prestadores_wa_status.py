import os
import sys
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from app import db
from app.services import notificacion_prestadores_service as svc_mod
from app.services.whatsapp_cloud import worker


class TestNotificacionesPrestadoresWaStatus(unittest.IsolatedAsyncioTestCase):
    def test_verificar_envio_previo_permite_reintento_en_failed_y_omite_delivered(self):
        logs_map = {
            "10": {"prestador_id": "10", "estado": "ENVIADO", "wa_status": "delivered"},
            "11": {"prestador_id": "11", "estado": "ENVIADO", "wa_status": "failed"},
            "12": {"prestador_id": "12", "estado": "ERROR_META", "wa_status": "failed"},
        }
        with patch.object(db, "obtener_ultimos_logs_por_fecha_cirugia", return_value=logs_map):
            self.assertTrue(db.verificar_envio_previo_prestador("2026-12-01", "2026-12-01", "10"))
            self.assertFalse(db.verificar_envio_previo_prestador("2026-12-01", "2026-12-01", "11"))
            self.assertFalse(db.verificar_envio_previo_prestador("2026-12-01", "2026-12-01", "12"))
            self.assertFalse(db.verificar_envio_previo_prestador("2026-12-01", "2026-12-01", "99"))

    async def test_worker_allowlist_fail_closed_y_sync_estudios(self):
        mock_sb = MagicMock()
        with (
            patch("app.services.whatsapp_cloud.client.get_whatsapp_cloud_credentials", return_value=("line1_id", "tok1")),
            patch("app.services.whatsapp_cloud.client.get_whatsapp_estudios_credentials", return_value=("est_id", "tok2")),
            patch("app.services.whatsapp_cloud.client.get_whatsapp_optica_credentials", return_value=("opt_id", "tok3")),
            patch("app.services.optica_vortix_service.handle_optica_line_status_update", new=AsyncMock(return_value=False)),
            patch.object(db, "actualizar_estado_wa_log_prestador", return_value=True) as mock_upd,
            patch.object(worker, "supabase", mock_sb),
        ):
            # phone_number_id vacío -> fail-closed (no llama actualizar_estado_wa_log_prestador)
            await worker.handle_status_update({"id": "wamid.1", "status": "delivered"}, "")
            mock_upd.assert_not_called()

            # phone_number_id de line1 -> no debe consultar notificaciones_prestadores_logs
            await worker.handle_status_update({"id": "wamid.2", "status": "delivered"}, "line1_id")
            mock_upd.assert_not_called()

            # phone_number_id de estudios con failed -> sincroniza con error_data/message
            await worker.handle_status_update(
                {
                    "id": "wamid.3",
                    "status": "failed",
                    "timestamp": "1764579600",
                    "errors": [{"code": 131026, "message": "Message undeliverable"}],
                },
                "est_id",
            )
            mock_upd.assert_called_once()
            kwargs = mock_upd.call_args.kwargs
            self.assertEqual(kwargs["wamid"], "wamid.3")
            self.assertEqual(kwargs["status_name"], "failed")
            self.assertEqual(kwargs["error_code"], "131026")
            self.assertEqual(kwargs["error_message"], "Message undeliverable")

    async def test_despachar_individual_y_cierre_wa_client(self):
        agrupados = {
            "p1": {
                "prestador_id": "p1",
                "nombre": "DR UNO",
                "telefono": "+5492615111111",
                "roles": ["Cirujano Principal"],
                "cirugias": [{"id": "t1"}],
                "estado": "LISTO_PARA_ENVIO",
            },
            "p2": {
                "prestador_id": "p2",
                "nombre": "DR DOS",
                "telefono": "+5492615222222",
                "roles": ["Médico Derivador"],
                "cirugias": [{"id": "t2"}],
                "estado": "LISTO_PARA_ENVIO",
            },
        }
        mock_client = MagicMock()
        mock_client.upload_media_bytes = AsyncMock(return_value="media_123")
        mock_client.send_template = AsyncMock(return_value={"wamid": "wamid.p2"})
        mock_client.close = AsyncMock()

        with (
            patch.object(svc_mod, "get_configuracion_notificaciones_prestadores", return_value={"linea_waba": "estudios"}),
            patch.object(svc_mod.NotificacionPrestadoresService, "obtener_cirugias_por_fecha", return_value=[{"id": "t1"}, {"id": "t2"}]),
            patch.object(svc_mod.NotificacionPrestadoresService, "clasificar_y_agrupar_destinatarios", return_value=agrupados),
            patch.object(svc_mod, "WhatsAppCloudClient", return_value=mock_client),
            patch.object(svc_mod, "generar_pdf_agenda_prestadores", return_value=(b"%PDF-1.4", "sha256abc")),
            patch.object(svc_mod, "registrar_log_notificacion_prestador") as mock_log,
        ):
            res = await svc_mod.NotificacionPrestadoresService.despachar_agendas_fecha(
                fecha_cirugia="2026-12-01",
                forzar_reenvio=True,
                prestador_keys=["p2"],
            )

        self.assertEqual(res["enviados"], 1)
        self.assertEqual(res["total"], 1)
        mock_client.send_template.assert_awaited_once()
        mock_client.close.assert_awaited_once()
        logged = mock_log.call_args.args[0]
        self.assertEqual(logged["prestador_id"], "p2")
        self.assertEqual(logged["wa_status"], "sent")
        self.assertEqual(logged["meta_wamid"], "wamid.p2")


if __name__ == "__main__":
    unittest.main()
