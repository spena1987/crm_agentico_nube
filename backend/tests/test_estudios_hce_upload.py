import io
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from fastapi import HTTPException
from PIL import Image
from pypdf import PdfReader, PdfWriter
from starlette.datastructures import Headers, UploadFile

from app.services import estudios_tecnicos_service as svc
from app.services.geclisa_client import GeclisaClient


def _make_pdf_bytes(pages: int = 1) -> bytes:
    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=200, height=200)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def _make_png_bytes(color=(10, 120, 140), size=(64, 64)) -> bytes:
    img = Image.new("RGB", size, color)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _make_upload(filename: str, content: bytes, content_type: str) -> UploadFile:
    return UploadFile(
        file=io.BytesIO(content),
        filename=filename,
        headers=Headers({"content-type": content_type}),
    )


def _make_request(user_id=None, name="Dra. Test"):
    state = SimpleNamespace()
    if user_id:
        state.user = {"sub": user_id, "nombre_completo": name}
    return SimpleNamespace(state=state, headers={})


def test_validate_fecha_iso_art_accepts_past_and_rejects_future_or_malformed():
    hoy = svc.get_argentina_now().date().isoformat()
    assert svc._validate_fecha_iso_art(hoy) == hoy
    assert svc._validate_fecha_iso_art("2024-01-15") == "2024-01-15"

    with pytest.raises(HTTPException) as exc_fmt:
        svc._validate_fecha_iso_art("15/01/2024")
    assert exc_fmt.value.status_code == 400

    with pytest.raises(HTTPException) as exc_fut:
        svc._validate_fecha_iso_art("2099-01-01")
    assert exc_fut.value.status_code == 400


def test_consolidate_mixed_pdf_and_images_preserves_order():
    pdf1 = _make_pdf_bytes(pages=2)
    img1 = _make_png_bytes(color=(255, 0, 0))
    pdf2 = _make_pdf_bytes(pages=1)

    merged, fname, mime = svc._consolidate_or_optimize_files_in_ram(
        [
            ("doc1.pdf", pdf1, "application/pdf"),
            ("foto.png", img1, "image/png"),
            ("doc2.pdf", pdf2, "application/pdf"),
        ],
        unificar_en_pdf=True,
        base_filename="Estudio_OCT_OD_PEREZ_12345678",
    )
    assert mime == "application/pdf"
    assert fname.endswith(".pdf")
    reader = PdfReader(io.BytesIO(merged))
    assert len(reader.pages) == 4


def test_geclisa_adjuntar_fallback_fails_closed_on_ambiguous_titles():
    client = GeclisaClient()
    fake_resp = MagicMock()
    fake_resp.status_code = 200
    fake_resp.content = b"true"
    fake_resp.json.return_value = True
    fake_resp.raise_for_status.return_value = None

    with (
        patch.object(client, "_obtener_token", return_value="tok"),
        patch.object(client, "_do_request", return_value=fake_resp),
        patch.object(
            client,
            "listar_archivos_historia_clinica",
            return_value=[
                {"id": 1, "asId": 101, "titulo": "Estudio - OCT (OD)", "fecha": "2026-05-01T00:00:00", "preId": 55},
                {"id": 2, "asId": 102, "titulo": "Estudio - OCT (OD)", "fecha": "2026-05-01T00:00:00", "preId": 55},
            ],
        ),
        patch("app.services.geclisa_client.log_event"),
    ):
        res = client.adjuntar_archivo_historia_clinica(
            ficha_id=1234,
            file_bytes=b"%PDF-1.4",
            filename="oct.pdf",
            titulo="Estudio - OCT (OD)",
            pre_id=55,
            fecha_iso="2026-05-01",
        )
    assert res["success"] is True
    assert res["as_id"] is None


def test_geclisa_eliminar_treats_bare_404_as_not_found_success():
    client = GeclisaClient()
    fake_404 = MagicMock()
    fake_404.status_code = 404
    fake_404.text = ""

    with (
        patch.object(client, "_obtener_token", return_value="tok"),
        patch.object(client, "_do_request", return_value=fake_404),
        patch("app.services.geclisa_client.log_event"),
    ):
        res = client.eliminar_archivo_historia_clinica(archivo_id=999, as_id=999)

    assert res["success"] is True
    assert res["not_found"] is True
    assert res["status_code"] == 404


@pytest.mark.asyncio
async def test_enviar_hce_requires_auth_and_ficha_id():
    up = _make_upload("test.pdf", _make_pdf_bytes(), "application/pdf")

    with pytest.raises(HTTPException) as exc_ficha:
        await svc.enviar_y_archivar_estudio_oftalmologico(
            request=_make_request("u-1"),
            files=[up],
            dni="12345678",
            nombre_paciente="PEREZ, JUAN",
            telefono="",
            geclisa_ficha_id=0,
            tipo_estudio="OCT",
            ojo="AO",
            observaciones="",
            fecha_iso=None,
            origen="hce",
        )
    assert exc_ficha.value.status_code == 400

    up2 = _make_upload("test.pdf", _make_pdf_bytes(), "application/pdf")
    with pytest.raises(HTTPException) as exc_auth:
        await svc.enviar_y_archivar_estudio_oftalmologico(
            request=_make_request(None),
            files=[up2],
            dni="12345678",
            nombre_paciente="PEREZ, JUAN",
            telefono="",
            geclisa_ficha_id=1234,
            tipo_estudio="OCT",
            ojo="AO",
            observaciones="",
            fecha_iso=None,
            origen="hce",
        )
    assert exc_auth.value.status_code == 401


@pytest.mark.asyncio
async def test_enviar_hce_ignores_form_overrides_and_compensates_on_db_failure():
    up = _make_upload("test.pdf", _make_pdf_bytes(), "application/pdf")
    fake_sb = MagicMock()
    # Dedup query returns empty
    fake_sb.table.return_value.select.return_value.eq.return_value.eq.return_value.eq.return_value.neq.return_value.limit.return_value.execute.return_value = SimpleNamespace(data=[])
    # Insert fails
    fake_sb.table.return_value.insert.return_value.execute.side_effect = RuntimeError("db boom")

    with (
        patch.object(svc, "supabase", fake_sb),
        patch.object(svc, "_resolve_tecnico_credentials", return_value=(77, "Dra. Real")) as mock_creds,
        patch.object(
            svc.geclisa_client,
            "adjuntar_archivo_historia_clinica",
            return_value={"success": True, "as_id": 5555},
        ) as mock_up,
        patch.object(
            svc.geclisa_client,
            "eliminar_archivo_historia_clinica",
            return_value={"success": True, "status_code": 200, "not_found": False},
        ) as mock_del,
        patch.object(svc, "log_event"),
    ):
        svc._RECENT_ESTUDIOS_CACHE.clear()
        with pytest.raises(HTTPException) as exc_500:
            await svc.enviar_y_archivar_estudio_oftalmologico(
                request=_make_request("real-user-id", "Dra. Real"),
                files=[up],
                dni="12345678",
                nombre_paciente="PEREZ, JUAN",
                telefono="",
                geclisa_ficha_id=1234,
                tipo_estudio="OCT",
                ojo="OD",
                observaciones="",
                fecha_iso="2025-11-10",
                origen="hce",
                enviar_whatsapp=True,
                aplicar_caratula=True,
                usuario_id="spoofed-user",
                tecnico_pre_id=999,
                grilla_2x2=False,
                unificar_en_pdf=False,
                guardar_en_geclisa=True,
                geclisa_pac_id=None,
                client_request_id="req-compensate-1",
            )

    assert exc_500.value.status_code == 500
    mock_creds.assert_called_once_with(usuario_id="real-user-id", tecnico_pre_id=None, usuario_nombre="Dra. Real")
    assert mock_up.call_args.kwargs["fecha_iso"] == "2025-11-10"
    assert mock_up.call_args.kwargs["pre_id"] == 77
    mock_del.assert_called_once_with(archivo_id=5555, as_id=5555)


@pytest.mark.asyncio
async def test_anular_hce_enforces_author_rbac_and_fail_closed_geclisa():
    est_row = {
        "id": "est-1",
        "paciente_id": "pac-1",
        "origen": "hce",
        "estado": "activo",
        "geclisa_as_id": 4444,
        "tecnico_usuario_id": "author-uuid",
    }
    fake_sb = MagicMock()
    fake_sb.table.return_value.select.return_value.eq.return_value.limit.return_value.execute.return_value = SimpleNamespace(data=[est_row])

    # Non-author trying to spoof is_admin=True & usuario_id='author-uuid'
    with patch.object(svc, "supabase", fake_sb):
        with pytest.raises(HTTPException) as exc_403:
            await svc.anular_estudio_oftalmologico(
                request=_make_request("other-user-uuid", "Otro"),
                estudio_id="est-1",
                payload=svc.AnularEstudioPayload(
                    motivo="error carga",
                    is_admin=True,
                    usuario_id="author-uuid",
                ),
            )
    assert exc_403.value.status_code == 403

    # Author, but Geclisa returns 500 -> fail closed 502, RPC not called
    with (
        patch.object(svc, "supabase", fake_sb),
        patch.object(svc, "_resolve_tecnico_credentials", return_value=(77, "Autor")),
        patch.object(
            svc.geclisa_client,
            "eliminar_archivo_historia_clinica",
            return_value={"success": False, "status_code": 500, "not_found": False, "error": "HTTP 500"},
        ),
    ):
        with pytest.raises(HTTPException) as exc_502:
            await svc.anular_estudio_oftalmologico(
                request=_make_request("author-uuid", "Autor"),
                estudio_id="est-1",
                payload=svc.AnularEstudioPayload(
                    motivo="error carga",
                    eliminar_de_geclisa=False,
                    notificar_whatsapp=True,
                ),
            )
    assert exc_502.value.status_code == 502
    fake_sb.rpc.assert_not_called()


@pytest.mark.asyncio
async def test_anular_hce_calls_transactional_rpc_when_geclisa_succeeds():
    est_row = {
        "id": "est-2",
        "paciente_id": "pac-1",
        "origen": "hce",
        "estado": "activo",
        "geclisa_as_id": 4445,
        "tecnico_usuario_id": "author-uuid",
    }
    fake_sb = MagicMock()
    fake_sb.table.return_value.select.return_value.eq.return_value.limit.return_value.execute.return_value = SimpleNamespace(data=[est_row])
    fake_sb.rpc.return_value.execute.return_value = SimpleNamespace(
        data={"estudio": {**est_row, "estado": "anulado"}, "archived_analyses_count": 1}
    )

    with (
        patch.object(svc, "supabase", fake_sb),
        patch.object(svc, "_resolve_tecnico_credentials", return_value=(77, "Autor")),
        patch.object(
            svc.geclisa_client,
            "eliminar_archivo_historia_clinica",
            return_value={"success": True, "status_code": 200, "not_found": False},
        ),
        patch.object(svc, "log_event"),
    ):
        res = await svc.anular_estudio_oftalmologico(
            request=_make_request("author-uuid", "Autor"),
            estudio_id="est-2",
            payload=svc.AnularEstudioPayload(
                motivo="estudio duplicado",
                eliminar_de_geclisa=False,
                notificar_whatsapp=True,
            ),
        )

    assert res["success"] is True
    assert res["geclisa_purgado"] is True
    assert res["whatsapp_notificado"] is False
    assert res["archived_analyses_count"] == 1
    fake_sb.rpc.assert_called_once()


@pytest.mark.asyncio
async def test_editar_rejects_hce_studies_with_403():
    est_row = {
        "id": "est-hce-1",
        "origen": "hce",
        "estado": "activo",
    }
    fake_sb = MagicMock()
    fake_sb.table.return_value.select.return_value.eq.return_value.limit.return_value.execute.return_value = SimpleNamespace(data=[est_row])

    with patch.object(svc, "supabase", fake_sb):
        with pytest.raises(HTTPException) as exc_403:
            await svc.editar_estudio_oftalmologico(
                estudio_id="est-hce-1",
                payload=svc.EditarEstudioPayload(tipo_estudio="Pentacam"),
            )
    assert exc_403.value.status_code == 403


def test_resolve_user_and_credentials_never_use_email_as_display_name():
    req = SimpleNamespace(
        state=SimpleNamespace(user={"sub": "u-smauro", "email": "smauro@interno.centrovision.local"}),
        headers={},
    )
    uid, uname = svc._resolve_authenticated_user(req)
    assert uid == "u-smauro"
    assert uname == ""

    fake_sb = MagicMock()
    fake_sb.table.return_value.select.return_value.eq.return_value.limit.return_value.execute.return_value = SimpleNamespace(
        data=[{
            "nombre_completo": "smauro@interno.centrovision.local",
            "geclisa_pre_id": 928,
            "geclisa_prestador_nombre": "MAURO, SUSANA",
        }]
    )
    with patch.object(svc, "supabase", fake_sb):
        pre_id, nombre = svc._resolve_tecnico_credentials(
            usuario_id="u-smauro",
            tecnico_pre_id=None,
            usuario_nombre="smauro@interno.centrovision.local",
        )
    assert pre_id == 928
    assert nombre == "MAURO, SUSANA"
    assert "@" not in nombre


def test_geclisa_listar_archivos_fixes_latin1_utf8_mojibake():
    client = GeclisaClient()
    mojibake_clinicos = "Clínicos".encode("utf-8").decode("latin-1")
    fake_resp = MagicMock()
    fake_resp.status_code = 200
    fake_resp.raise_for_status.return_value = None
    fake_resp.json.return_value = [
        {"asId": 1, "acNombre": mojibake_clinicos, "titulo": "Estudio Clínico", "preNombre": "PEÑA, JUAN"},
        {"asId": 2, "acNombre": "Clínicos", "titulo": "OCT", "preNombre": "MAURO, SUSANA"},
    ]

    with (
        patch.object(client, "_obtener_token", return_value="tok"),
        patch.object(client, "_do_request", return_value=fake_resp),
    ):
        items = client.listar_archivos_historia_clinica(242646)

    assert items[0]["acNombre"] == "Clínicos"
    assert items[0]["titulo"] == "Estudio Clínico"
    assert items[1]["acNombre"] == "Clínicos"


def test_validate_fecha_iso_art_midnight_boundary():
    from datetime import datetime, timezone, timedelta
    # Simula 22:30 ART del 2027-01-02 (que en UTC ya es 2027-01-03 01:30)
    fake_art_now = datetime(2027, 1, 2, 22, 30, tzinfo=timezone(timedelta(hours=-3)))
    with patch.object(svc, "get_argentina_now", return_value=fake_art_now):
        assert svc._validate_fecha_iso_art("2027-01-02") == "2027-01-02"
        with pytest.raises(HTTPException) as exc:
            svc._validate_fecha_iso_art("2027-01-03")
        assert exc.value.status_code == 400


@pytest.mark.asyncio
async def test_enviar_hce_rejects_batch_over_19_mib():
    oversized = b"0" * (19 * 1024 * 1024 + 1)
    up = _make_upload("big.pdf", oversized, "application/pdf")
    with patch.object(svc, "_resolve_tecnico_credentials", return_value=(928, "MAURO, SUSANA")):
        with pytest.raises(HTTPException) as exc_400:
            await svc.enviar_y_archivar_estudio_oftalmologico(
                request=_make_request("u-smauro", "MAURO, SUSANA"),
                files=[up],
                dni="33516799",
                nombre_paciente="PEÑA, JUAN SEBASTIAN",
                telefono="",
                geclisa_ficha_id=242646,
                tipo_estudio="OCT",
                ojo="AO",
                observaciones="",
                fecha_iso="2027-01-02",
                origen="hce",
                enviar_whatsapp=False,
                aplicar_caratula=False,
                guardar_en_geclisa=True,
                unificar_en_pdf=False,
                grilla_2x2=False,
                geclisa_pac_id=None,
                client_request_id="req-big-1",
            )
    assert exc_400.value.status_code == 400


@pytest.mark.asyncio
async def test_anular_hce_fails_closed_on_missing_auth_or_null_author():
    with pytest.raises(HTTPException) as exc_401:
        await svc.anular_estudio_oftalmologico(
            request=_make_request(None),
            estudio_id="est-x",
            payload=svc.AnularEstudioPayload(motivo="error carga"),
        )
    assert exc_401.value.status_code == 401

    est_null_author = {
        "id": "est-null",
        "paciente_id": "pac-1",
        "origen": "hce",
        "estado": "activo",
        "geclisa_as_id": 7777,
        "tecnico_usuario_id": None,
    }
    fake_sb = MagicMock()
    fake_sb.table.return_value.select.return_value.eq.return_value.limit.return_value.execute.return_value = SimpleNamespace(
        data=[est_null_author]
    )
    with patch.object(svc, "supabase", fake_sb):
        with pytest.raises(HTTPException) as exc_403:
            await svc.anular_estudio_oftalmologico(
                request=_make_request("someone-id", "Alguien"),
                estudio_id="est-null",
                payload=svc.AnularEstudioPayload(motivo="error carga", is_admin=True),
            )
    assert exc_403.value.status_code == 403

