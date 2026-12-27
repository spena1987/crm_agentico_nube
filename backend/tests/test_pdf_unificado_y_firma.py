import io
import os
import sys
import types
from unittest.mock import MagicMock, patch

import pytest
from fastapi import HTTPException
from pypdf import PdfReader
from reportlab.lib.pagesizes import A4, letter
from reportlab.pdfgen import canvas as rl_canvas
from reportlab.platypus import Paragraph, SimpleDocTemplate, PageBreak
from reportlab.lib.styles import getSampleStyleSheet

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.auth import PhysicianContext
from app.services import clinical_pdf_chrome as chrome
from app.services import config_service
from app.services import historia_oftalmo_service as hce_mod
from app.services import prescripciones_service as ps
from app.services.indicaciones_pdf_service import (
    generar_pdf_pedidos_estudios_a5,
    generar_pdf_receta_medicamentos_portada,
)


def _make_dummy_pdf(width: float = 595.28, height: float = 841.89, text: str = "QBI2 OFFICIAL PAGE") -> bytes:
    buf = io.BytesIO()
    c = rl_canvas.Canvas(buf, pagesize=(width, height))
    c.drawString(50, height - 60, text)
    c.showPage()
    c.save()
    return buf.getvalue()


def test_load_lienzo_config_forces_mostrar_firma_and_resolves_logo():
    mock_settings = {
        "clinica": {"nombre": "Clínica Fallback", "logo_url": "https://cdn.example.com/clinica.png"},
        "lienzo_indicaciones": {"mostrar_firma": False, "logo_url": ""},
    }
    cfg = chrome.load_lienzo_config(
        override={"mostrar_firma": False},
        settings_loader=lambda: mock_settings,
    )
    assert cfg["mostrar_firma"] is True
    assert cfg["logo_url"] == "https://cdn.example.com/clinica.png"

    cfg_override_logo = chrome.load_lienzo_config(
        override={"logo_url": "https://cdn.example.com/lienzo.png", "mostrar_firma": False},
        settings_loader=lambda: mock_settings,
    )
    assert cfg_override_logo["mostrar_firma"] is True
    assert cfg_override_logo["logo_url"] == "https://cdn.example.com/lienzo.png"


def test_config_service_apply_inheritance_forces_mostrar_firma():
    s = {"clinica": {}, "lienzo_indicaciones": {"mostrar_firma": False}}
    out = config_service.apply_inheritance(s)
    assert out["lienzo_indicaciones"]["mostrar_firma"] is True


def test_resolve_page_geometry_variants():
    g_a5 = chrome.resolve_page_geometry("media_a4_horizontal")
    assert g_a5["is_compact"] is True
    assert pytest.approx(g_a5["page_size"][0], 0.1) == 595.28
    assert pytest.approx(g_a5["page_size"][1], 0.1) == 420.94

    g_a4 = chrome.resolve_page_geometry("a4")
    assert g_a4["is_compact"] is False
    assert g_a4["page_size"] == A4

    g_letter = chrome.resolve_page_geometry("letter")
    assert g_letter["is_compact"] is False
    assert g_letter["page_size"] == letter

    g_custom = chrome.resolve_page_geometry("media_a4_horizontal", target_mediabox=(595.0, 842.0))
    assert g_custom["is_compact"] is False
    assert g_custom["page_size"] == (595.0, 842.0)


def test_numbered_canvas_with_and_without_page_numbers():
    styles = getSampleStyleSheet()

    def _build(show_numbers: bool) -> bytes:
        buf = io.BytesIO()
        doc = SimpleDocTemplate(buf, pagesize=A4)
        story = [Paragraph("Page 1", styles["Normal"]), PageBreak(), Paragraph("Page 2", styles["Normal"])]
        doc.build(
            story,
            canvasmaker=lambda *a, **kw: chrome.NumberedCanvas(*a, show_page_numbers=show_numbers, **kw),
        )
        return buf.getvalue()

    reader_with = PdfReader(io.BytesIO(_build(True)))
    assert "Página 1 de 2" in reader_with.pages[0].extract_text()
    assert "Página 2 de 2" in reader_with.pages[1].extract_text()

    reader_without = PdfReader(io.BytesIO(_build(False)))
    assert "Página 1 de 2" not in reader_without.pages[0].extract_text()


def test_fetch_signature_rejects_disallowed_origin_strict():
    chrome.clear_signature_cache()
    with pytest.raises(HTTPException) as exc:
        chrome.fetch_signature_image_bytes("https://evil.example.com/sig.png", strict=True)
    assert exc.value.status_code == 502

    assert chrome.fetch_signature_image_bytes("https://evil.example.com/sig.png", strict=False) is None


def test_build_signature_block_suppresses_image_in_fallback_and_borrador():
    prof = {"nombre": "Dr. House", "matricula": "9999", "firma_url": "https://evil.example.com/sig.png"}
    with patch.object(chrome, "fetch_signature_image_bytes") as mock_fetch:
        chrome.build_signature_block(prof, 500, es_fallback_local=True, strict_signature=True)
        chrome.build_signature_block(prof, 500, es_borrador=True, strict_signature=True)
        mock_fetch.assert_not_called()


def test_obtener_prestador_por_cirujano_resolves_uuid_preserving_signature():
    import inspect
    from app import db as db_mod

    sig = inspect.signature(db_mod.obtener_prestador_por_cirujano)
    assert list(sig.parameters.keys()) == ["medico_id", "medico_nombre"]

    target_uuid = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
    expected_row = {"id": target_uuid, "nombre_apellido": "Dr. UUID", "matricula": "7777", "firma_url": "https://x.supabase.co/storage/v1/object/public/firmas/a.png"}

    mock_sb = MagicMock()
    mock_sb.table.return_value.select.return_value.eq.return_value.limit.return_value.execute.return_value = MagicMock(
        data=[expected_row]
    )
    with patch.object(db_mod, "supabase", mock_sb):
        res = db_mod.obtener_prestador_por_cirujano(medico_id=target_uuid)
        assert res == expected_row
        mock_sb.table.return_value.select.return_value.eq.assert_called_with("id", target_uuid)


def test_generar_pdf_lote_estudios_passes_firma_url_without_titular_inheritance():
    class _FakeQ:
        def __init__(self, rows):
            self._rows = rows

        def select(self, *_a, **_kw):
            return self

        def eq(self, *_a, **_kw):
            return self

        def order(self, *_a, **_kw):
            return self

        def limit(self, *_a, **_kw):
            return self

        def execute(self):
            return types.SimpleNamespace(data=self._rows)

    class _FakeSB:
        def table(self, name):
            if name == "pedidos_estudios_oftalmo":
                return _FakeQ([{
                    "id": "ped-1",
                    "lote_id": "lote-1",
                    "paciente_id": "pac-1",
                    "profesional_user_id": "residente-1",
                    "profesional_nombre": "Dra. Residente",
                    "profesional_matricula": "1111",
                    "estudio_nombre": "OCT",
                    "ojo": "AO",
                    "fecha": "2026-12-26",
                }])
            if name == "pacientes":
                return _FakeQ([{"id": "pac-1", "nombre": "Juan Perez", "dni": "30111222"}])
            if name == "usuarios_perfil":
                return _FakeQ([{"id": "residente-1", "nombre_completo": "Dra. Residente", "geclisa_matricula": "1111", "medico_titular_id": "titular-1"}])
            if name == "prestadores":
                return _FakeQ([{"firma_url": "https://demo.supabase.co/storage/v1/object/public/firmas/residente.png", "matricula": "1111"}])
            return _FakeQ([])

    captured = {}

    def _fake_pdf(paciente, pedidos, profesional=None, **_kw):
        captured["profesional"] = profesional
        return b"%PDF-1.4 fake"

    with patch.object(hce_mod, "supabase", _FakeSB()), patch(
        "app.services.indicaciones_pdf_service.generar_pdf_pedidos_estudios_a5",
        side_effect=_fake_pdf,
    ):
        hce_mod.HistoriaOftalmoService.generar_pdf_lote_estudios("lote-1")
        assert captured["profesional"]["firma_url"] == "https://demo.supabase.co/storage/v1/object/public/firmas/residente.png"


def test_combined_qbi2_pdf_persists_links_before_merge_and_adapts_mediabox():
    physician = PhysicianContext(
        usuario_perfil_id="u-1",
        nombre_completo="Dra. Camila",
        rol_codigo="medico",
        prestador_id="p-1",
        geclisa_pre_id=10,
        geclisa_username="camila",
        id_refeps="REF1",
        sexo="F",
        esp_id_default=37,
        matricula="3355",
        firma_url="",
    )
    row = {
        "id": "11111111-1111-1111-1111-111111111111",
        "tipo": "receta",
        "estado": "borrador_pendiente",
        "version": 1,
        "paciente_id": "22222222-2222-2222-2222-222222222222",
        "items_receta_json": [{"droga": "Timolol 0.5%", "dosis": "1 gota", "frecuencia": "Cada 12 hs", "duracion": "30 días"}],
    }
    qbi2_a4 = _make_dummy_pdf(595.28, 841.89, "QBI2 OFFICIAL BARCODE PAGE")
    call_order = []

    mock_sb = MagicMock()
    db_state = dict(row)

    def _update_side_effect(payload):
        if "links_electronicos_json" in payload:
            call_order.append("persist_links")
        if "pdf_storage_path" in payload:
            call_order.append("persist_pdf_path")
        db_state.update(payload)
        m = MagicMock()
        m.eq.return_value.execute.return_value = MagicMock(data=[dict(db_state)])
        return m

    mock_sb.table.return_value.update.side_effect = _update_side_effect
    mock_sb.table.return_value.select.return_value.eq.return_value.limit.return_value.execute.return_value = MagicMock(
        data=[{"nombre": "Ana Gomez", "dni": "28999000", "nro_hc": "101"}]
    )

    uploaded_holder = {}

    def _fake_upload(_pid, pdf_bytes, **_kw):
        call_order.append("upload_pdf")
        uploaded_holder["bytes"] = pdf_bytes
        return f"recetas/{_pid}.pdf"

    with patch.object(ps, "supabase", mock_sb), patch.object(
        ps.geclisa_client,
        "obtener_links_receta",
        return_value=["https://qbi2.example.org/rx/1", "https://qbi2.example.org/rx/2"],
    ), patch.object(
        ps.geclisa_client,
        "obtener_pdf_receta",
        return_value=qbi2_a4,
    ), patch.object(
        ps, "_upload_pdf_to_storage", side_effect=_fake_upload
    ), patch(
        "app.services.indicaciones_pdf_service.load_settings", return_value={}
    ):
        res = ps._completar_estado_y_artefactos_receta(row, 500, physician, "tok")

    assert res["estado"] == "emitida_electronica"
    assert call_order == ["persist_links", "upload_pdf", "persist_pdf_path"]

    reader = PdfReader(io.BytesIO(uploaded_holder["bytes"]))
    assert len(reader.pages) == 2
    # Page 1 adapted to QBI2 A4 portrait mediabox
    assert pytest.approx(float(reader.pages[0].mediabox.height), 1.0) == 841.89
    cover_text = reader.pages[0].extract_text()
    assert "Timolol" in cover_text
    assert "qbi2.example.org/rx/1" in cover_text
    assert "qbi2.example.org/rx/2" in cover_text
    assert "Página 1 de 1" not in cover_text
    assert "QBI2 OFFICIAL BARCODE PAGE" in reader.pages[1].extract_text()


def test_whatsapp_blocks_only_receta_in_fallback_local():
    row_receta_fb = {
        "id": "11111111-1111-1111-1111-111111111111",
        "tipo": "receta",
        "estado": "emitida_fallback_local",
        "paciente_id": "22222222-2222-2222-2222-222222222222",
        "pacientes": {"telefono": "5492614000000", "nombre": "Juan"},
    }
    mock_sb = MagicMock()
    mock_sb.table.return_value.select.return_value.eq.return_value.limit.return_value.execute.return_value = MagicMock(
        data=[row_receta_fb]
    )
    with patch.object(ps, "supabase", mock_sb):
        with pytest.raises(HTTPException) as exc:
            ps.despachar_prescripcion_whatsapp(row_receta_fb["id"])
        assert exc.value.status_code == 422


def test_obtener_pdf_bytes_returns_409_for_borrador_and_allows_historical_without_firma():
    borrador = {
        "id": "11111111-1111-1111-1111-111111111111",
        "tipo": "indicacion",
        "estado": "borrador_pendiente",
    }
    mock_sb = MagicMock()
    mock_sb.table.return_value.select.return_value.eq.return_value.limit.return_value.execute.return_value = MagicMock(
        data=[borrador]
    )
    with patch.object(ps, "supabase", mock_sb):
        with pytest.raises(HTTPException) as exc:
            ps.obtener_pdf_bytes(borrador["id"])
        assert exc.value.status_code == 409

    historica = {
        "id": "11111111-1111-1111-1111-111111111112",
        "tipo": "indicacion",
        "estado": "emitida_electronica",
        "pdf_storage_path": "indicaciones/hist.pdf",
    }
    mock_sb_h = MagicMock()
    mock_sb_h.table.return_value.select.return_value.eq.return_value.limit.return_value.execute.return_value = MagicMock(
        data=[historica]
    )
    with patch.object(ps, "supabase", mock_sb_h), patch.object(
        ps, "_download_pdf_from_storage", return_value=b"%PDF-1.4 hist"
    ):
        pdf_bytes, _fname = ps.obtener_pdf_bytes(historica["id"])
        assert pdf_bytes == b"%PDF-1.4 hist"


def test_resolver_pdf_indicacion_uses_lienzo_maestro_not_qbi2_bypass():
    row = {
        "id": "11111111-1111-1111-1111-111111111113",
        "tipo": "indicacion",
        "estado": "emitida_electronica",
        "paciente_id": "22222222-2222-2222-2222-222222222222",
        "prestador_asignado_id": "33333333-3333-3333-3333-333333333333",
        "texto_indicacion": "Colocar gotas cada 6 horas.",
    }
    mock_sb = MagicMock()
    mock_sb.table.return_value.select.return_value.eq.return_value.limit.return_value.execute.side_effect = [
        MagicMock(data=[{"nombre": "Ana Gomez", "dni": "28999000", "obra_social": "OSDE"}]),
        MagicMock(data=[{"nombre_apellido": "Dr. Test", "matricula": "1234", "especialidad": "Oftalmología", "firma_url": ""}]),
    ]
    with patch.object(ps, "supabase", mock_sb), patch(
        "app.services.indicaciones_pdf_service.load_settings", return_value={}
    ), patch.object(ps, "_descargar_pdf_desde_link") as mock_dl:
        pdf_bytes = ps._resolver_pdf_indicacion(
            row,
            link_electronico="https://qbi2.example.org/ind/123",
            es_electronica=True,
        )
        mock_dl.assert_not_called()
        assert pdf_bytes and pdf_bytes.startswith(b"%PDF")


# ---------------------------------------------------------------------------
# Slice 2 Tests — pedido_estudios, preview-borrador, RBAC 403 legacy
# ---------------------------------------------------------------------------

def test_crear_borrador_accepts_receta_anteojos_and_pedido_estudios():
    mock_sb = MagicMock()
    mock_sb.table.return_value.select.return_value.eq.return_value.limit.return_value.execute.return_value = MagicMock(
        data=[]
    )
    mock_sb.table.return_value.insert.side_effect = lambda row: MagicMock(
        execute=lambda: MagicMock(data=[{"id": "99999999-9999-9999-9999-999999999999", **row}])
    )

    with patch.object(ps, "supabase", mock_sb), patch.object(
        ps,
        "_resolver_paciente_y_cobertura",
        return_value={"paciente": {"obra_social": "OSDE"}, "selected_plan": {}, "ficha_id": 123},
    ), patch.object(ps, "_proyectar_estado_quirurgico"):
        # 1. receta_anteojos without internal _allow_receta_anteojos flag
        res_opt = ps.crear_borrador(
            {
                "tipo": "receta_anteojos",
                "origen": "historia_clinica",
                "paciente_id": "22222222-2222-2222-2222-222222222222",
                "prestador_asignado_id": "33333333-3333-3333-3333-333333333333",
                "idempotency_key": "aaaaaaaa-1111-1111-1111-111111111111",
                "datos_opticos": {
                    "lejos": {"od": {"esf": "-1.50"}, "oi": {"esf": "-1.25"}},
                    "tipo_cristal": "Monofocales",
                    "diagnostico": "Miopía",
                    "nota_optica": "Medir centros",
                },
            },
            creador_id="44444444-4444-4444-4444-444444444444",
        )
        assert res_opt["tipo"] == "receta_anteojos"
        assert res_opt["estado"] == "borrador_pendiente"

        # 2. pedido_estudios with datos_estudios_json
        res_est = ps.crear_borrador(
            {
                "tipo": "pedido_estudios",
                "origen": "historia_clinica",
                "paciente_id": "22222222-2222-2222-2222-222222222222",
                "prestador_asignado_id": "33333333-3333-3333-3333-333333333333",
                "idempotency_key": "bbbbbbbb-1111-1111-1111-111111111111",
                "datos_estudios_json": {
                    "pedidos": [
                        {"estudio_nombre": "OCT Macular", "ojo": "AO"},
                        {"estudio_nombre": "CVC 24-2", "ojo": "OD"},
                    ]
                },
            },
            creador_id="44444444-4444-4444-4444-444444444444",
        )
        assert res_est["tipo"] == "pedido_estudios"
        assert res_est["datos_estudios_json"]["pedidos"][0]["estudio_nombre"] == "OCT Macular"
        assert "OCT Macular" in res_est["texto_indicacion"]


def test_generar_preview_borrador_pdf_watermarked_and_409_emitida():
    borrador = {
        "id": "11111111-1111-1111-1111-111111111111",
        "tipo": "pedido_estudios",
        "estado": "borrador_pendiente",
        "paciente_id": "22222222-2222-2222-2222-222222222222",
        "prestador_asignado_id": "33333333-3333-3333-3333-333333333333",
        "datos_estudios_json": {"pedidos": [{"estudio_nombre": "OCT", "ojo": "AO"}]},
    }
    mock_sb = MagicMock()
    mock_sb.table.return_value.select.return_value.eq.return_value.limit.return_value.execute.side_effect = [
        MagicMock(data=[borrador]),
        MagicMock(data=[{"nombre": "Ana Gomez", "dni": "28999000", "obra_social": "OSDE", "nro_hc": "55"}]),
        MagicMock(data=[{"nombre_apellido": "Dr. Test", "matricula": "1234", "especialidad": "Oftalmología"}]),
    ]
    with patch.object(ps, "supabase", mock_sb), patch(
        "app.services.indicaciones_pdf_service.load_settings", return_value={}
    ), patch.object(ps, "_upload_pdf_to_storage") as mock_upload:
        pdf_bytes, fname = ps.generar_preview_borrador_pdf(borrador["id"])
        mock_upload.assert_not_called()
        assert fname.startswith("borrador_pedido_estudios_")
        text = PdfReader(io.BytesIO(pdf_bytes)).pages[0].extract_text()
        assert "BORRADOR" in text

    # 409 for already emitted
    emitida = {**borrador, "estado": "emitida_electronica"}
    mock_sb_em = MagicMock()
    mock_sb_em.table.return_value.select.return_value.eq.return_value.limit.return_value.execute.return_value = MagicMock(
        data=[emitida]
    )
    with patch.object(ps, "supabase", mock_sb_em):
        with pytest.raises(HTTPException) as exc:
            ps.generar_preview_borrador_pdf(emitida["id"])
        assert exc.value.status_code == 409

    # 404 when missing
    mock_sb_404 = MagicMock()
    mock_sb_404.table.return_value.select.return_value.eq.return_value.limit.return_value.execute.return_value = MagicMock(
        data=[]
    )
    with patch.object(ps, "supabase", mock_sb_404):
        with pytest.raises(HTTPException) as exc404:
            ps.generar_preview_borrador_pdf(borrador["id"])
        assert exc404.value.status_code == 404


def test_legacy_and_pedidos_estudios_return_403_for_non_physicians():
    from app import main as main_mod
    from starlette.requests import Request

    def _make_req(path: str) -> Request:
        return Request({"type": "http", "method": "POST", "path": path, "headers": []})

    non_physician_exc = HTTPException(status_code=403, detail="No es médico.")

    with patch("app.auth.resolve_authenticated_physician", side_effect=non_physician_exc):
        with pytest.raises(HTTPException) as e1:
            main_mod.save_pedidos_estudios_endpoint("pac-1", _make_req("/api/oftalmo/pac-1/pedidos-estudios"), {}, {})
        assert e1.value.status_code == 403

        with pytest.raises(HTTPException) as e2:
            main_mod.emitir_indicaciones_expediente_api("as-1", _make_req("/api/expediente-quirurgico/as-1/emitir-indicaciones"), {})
        assert e2.value.status_code == 403

        with pytest.raises(HTTPException) as e3:
            main_mod.enviar_indicaciones_postqx_api("t-1", _make_req("/api/turnos-quirofano/t-1/enviar-indicaciones-postqx"), {})
        assert e3.value.status_code == 403

        with pytest.raises(HTTPException) as e4:
            main_mod.reeditar_indicacion_api("em-1", _make_req("/api/indicaciones/emisiones/em-1/reeditar"), {"texto_indicaciones": "x"})
        assert e4.value.status_code == 403


def test_preview_pdf_endpoint_sets_no_store_and_draft_watermark():
    from app import main as main_mod
    from starlette.requests import Request

    req = Request({"type": "http", "method": "POST", "path": "/api/indicaciones/preview-pdf", "headers": []})
    with patch("app.services.indicaciones_pdf_service.load_settings", return_value={}):
        resp = main_mod.preview_pdf_indicacion_api(
            req,
            {
                "es_borrador": True,
                "datos_emision": {
                    "paciente_nombre": "Juan Perez",
                    "paciente_dni": "30111222",
                    "practica_nombre": "OCT",
                    "modulos": [{"titulo": "OCT", "cuerpo_indicaciones": "Control."}],
                },
            },
        )
    assert resp.headers.get("Cache-Control") == "no-store"
    text = PdfReader(io.BytesIO(resp.body)).pages[0].extract_text()
    assert "BORRADOR" in text


# ---------------------------------------------------------------------------
# Slice 3 Tests — Track B (Evolución y Resumen HC, RBAC, IDOR, auditoría)
# ---------------------------------------------------------------------------

def test_generar_pdf_evolucion_hc_and_resumen_hc_with_attribution_and_folio():
    from app.services.indicaciones_pdf_service import (
        generar_pdf_evolucion_hc,
        generar_pdf_resumen_hc,
    )

    paciente = {
        "id": "22222222-2222-2222-2222-222222222222",
        "nombre": "PEÑA, JUAN SEBASTIAN",
        "dni": "33516799",
        "nro_hc": "242646",
        "obra_social": "SWISS MEDICAL",
    }
    c1 = {
        "id": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
        "fecha": "2026-01-10",
        "tipo_consulta": "consulta",
        "motivos_consulta": ["Control anual"],
        "profesional_nombre": "Dra. Camila Tarifeño",
        "profesional_matricula": "3355",
        "agudeza_visual": {"od": {"sc": "10/10"}, "oi": {"sc": "8/10"}},
        "observaciones_consulta": "OBS_SECRETA_UNO",
        "conducta": {"dx_presuntivo": "Miopía leve", "plan_cx": "Control en 1 año"},
    }
    c2 = {
        "id": "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb",
        "fecha": "2026-06-20",
        "tipo_consulta": "control",
        "motivos_consulta": ["Control cataratas"],
        "profesional_nombre": "Dr. Hernán Gras",
        "profesional_matricula": "5432",
        "observaciones_consulta": "OBS_SECRETA_DOS",
        "conducta": {"dx_presuntivo": "Catarata incipiente"},
    }

    with patch(
        "app.services.indicaciones_pdf_service.load_settings",
        return_value={"lienzo_indicaciones": {"tamano_hoja": "a4"}},
    ):
        evo_pdf = generar_pdf_evolucion_hc(paciente, c1)
        evo_reader = PdfReader(io.BytesIO(evo_pdf))
        assert len(evo_reader.pages) == 1
        assert pytest.approx(float(evo_reader.pages[0].mediabox.height), 1.0) == 841.89
        evo_text = evo_reader.pages[0].extract_text()
        assert "Dra. Camila Tarifeño" in evo_text
        assert "3355" in evo_text
        assert "Página 1 de 1" in evo_text
        assert "Miopía leve" in evo_text

        # Filter sections: exclude 'obs'
        res_pdf = generar_pdf_resumen_hc(paciente, [c2, c1], secciones_resumen=["av", "dx"])
        res_reader = PdfReader(io.BytesIO(res_pdf))
        res_text = "\n".join(p.extract_text() for p in res_reader.pages)
        assert "Dra. Camila Tarifeño" in res_text
        assert "Dr. Hernán Gras" in res_text
        assert "Miopía leve" in res_text
        assert "OBS_SECRETA_UNO" not in res_text
        assert "OBS_SECRETA_DOS" not in res_text
        assert "Página 1 de" in res_text
        # Chronological order: c1 (10/01/2026) appears before c2 (20/06/2026)
        assert res_text.find("10/01/2026") < res_text.find("20/06/2026")


def test_track_b_endpoints_rbac_idor_audit_and_no_store():
    from app import main as main_mod
    from starlette.requests import Request
    from app.auth import MisPacientesActorContext

    pac_id = "22222222-2222-2222-2222-222222222222"
    con_id = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
    req_evo = Request({"type": "http", "method": "POST", "path": f"/api/oftalmo/{pac_id}/pdf-evolucion/{con_id}", "headers": []})
    req_res = Request({"type": "http", "method": "POST", "path": f"/api/oftalmo/{pac_id}/pdf-resumen-hc", "headers": []})

    # 1. RBAC 403 when actor lacks permission
    with patch("app.auth.resolve_authenticated_rbac_actor", side_effect=HTTPException(status_code=403, detail="Sin permiso")):
        with pytest.raises(HTTPException) as exc1:
            main_mod.exportar_evolucion_hc_pdf_endpoint(pac_id, con_id, req_evo)
        assert exc1.value.status_code == 403

        with pytest.raises(HTTPException) as exc2:
            main_mod.exportar_resumen_hc_pdf_endpoint(pac_id, req_res, main_mod.PdfResumenHcRequest(secciones_resumen=["av"]))
        assert exc2.value.status_code == 403

    actor = MisPacientesActorContext(
        usuario_perfil_id="u-1",
        nombre_completo="Admin Test",
        rol_codigo="admin",
        permisos={("historias_clinicas", "ver")},
    )

    # 2. IDOR 404 when consulta does not belong to paciente
    mock_sb_idor = MagicMock()
    mock_sb_idor.table.return_value.select.return_value.eq.return_value.limit.return_value.execute.return_value = MagicMock(
        data=[{"id": pac_id, "nombre": "Juan"}]
    )
    mock_sb_idor.table.return_value.select.return_value.eq.return_value.eq.return_value.limit.return_value.execute.return_value = MagicMock(
        data=[]
    )
    with patch("app.auth.resolve_authenticated_rbac_actor", return_value=actor), patch.object(
        main_mod, "supabase", mock_sb_idor
    ):
        with pytest.raises(HTTPException) as exc_idor:
            main_mod.exportar_evolucion_hc_pdf_endpoint(pac_id, con_id, req_evo)
        assert exc_idor.value.status_code == 404

    # 3. Happy path logs EXPORTAR_HC_PDF and sets Cache-Control: no-store
    mock_sb_ok = MagicMock()
    mock_sb_ok.table.return_value.select.return_value.eq.return_value.limit.return_value.execute.return_value = MagicMock(
        data=[{"id": pac_id, "nombre": "Juan", "dni": "30111222"}]
    )
    mock_sb_ok.table.return_value.select.return_value.eq.return_value.order.return_value.execute.return_value = MagicMock(
        data=[{"id": con_id, "fecha": "2026-05-01", "profesional_nombre": "Dra. Test", "profesional_matricula": "111"}]
    )
    with patch("app.auth.resolve_authenticated_rbac_actor", return_value=actor), patch.object(
        main_mod, "supabase", mock_sb_ok
    ), patch.object(
        main_mod.HistoriaOftalmoService, "registrar_audit_log"
    ) as mock_audit, patch(
        "app.services.indicaciones_pdf_service.load_settings", return_value={}
    ):
        resp = main_mod.exportar_resumen_hc_pdf_endpoint(
            pac_id,
            req_res,
            main_mod.PdfResumenHcRequest(secciones_resumen=["av", "dx"]),
        )
        assert resp.headers.get("Cache-Control") == "no-store"
        assert resp.body.startswith(b"%PDF")
        mock_audit.assert_called_once()
        assert mock_audit.call_args.kwargs["accion"] == "EXPORTAR_HC_PDF"


# ---------------------------------------------------------------------------
# Post-PR #8 Fixes — Firma 2x, portada medicamentos, pedido_estudios QBI2 pimId=55
# ---------------------------------------------------------------------------

def test_signature_block_doubles_size_without_overflow():
    import base64
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGBA", (300, 100), (0, 0, 0, 0)).save(buf, format="PNG")
    raw_png = buf.getvalue()

    with patch.object(chrome, "fetch_signature_image_bytes", return_value=raw_png):
        kt = chrome.build_signature_block(
            {"nombre": "MAURO, SUSANA", "matricula": "7330", "firma_url": "https://demo.supabase.co/storage/v1/object/public/firmas/s.png"},
            content_width=551.28,  # media_a4_horizontal
        )
        outer_tbl = kt._content[1]
        sig_inner_tbl = outer_tbl._cellvalues[0][1]
        sig_w = sig_inner_tbl._colWidths[0]
        rl_img = sig_inner_tbl._cellvalues[0][0]
        assert pytest.approx(rl_img.drawWidth, 0.1) == 204.0  # 300x100 proportional inside 220x68
        assert rl_img.drawHeight == 68
        assert sig_w >= 228  # 220 + 8pt horizontal padding (no clipping)


def test_combined_qbi2_pdf_reads_detalle_medicamentos_json_and_diagnostico_and_plan():
    physician = PhysicianContext(
        usuario_perfil_id="u-1",
        nombre_completo="MAURO, SUSANA",
        rol_codigo="medico",
        prestador_id="p-1",
        geclisa_pre_id=10,
        geclisa_username="smauro",
        id_refeps="REF1",
        sexo="F",
        esp_id_default=37,
        matricula="7330",
        firma_url="",
    )
    row = {
        "id": "11111111-1111-1111-1111-111111111111",
        "tipo": "receta",
        "estado": "borrador_pendiente",
        "version": 1,
        "paciente_id": "22222222-2222-2222-2222-222222222222",
        "diagnostico": "Conjuntivitis bacteriana aguda",
        "detalle_medicamentos_json": [
            {
                "nroreg": 31683,
                "generico": "gatifloxacina - 0.3% sol.oft.x 5 ml",
                "presentacion": "frasco gotero x 5 ml",
                "sugerencia": "GATIMICIN",
                "cant": 1,
                "dosis": "1 gota",
                "frecuencia": "Cada 6 hs",
                "madDescripcion": "7 días",
                "observaciones": "Agitar antes de aplicar",
            }
        ],
    }
    qbi2_a4 = _make_dummy_pdf(595.28, 841.89, "QBI2 OFFICIAL BARCODE PAGE")
    db_state = dict(row)
    mock_sb = MagicMock()

    def _update_side_effect(payload):
        db_state.update(payload)
        m = MagicMock()
        m.eq.return_value.execute.return_value = MagicMock(data=[dict(db_state)])
        return m

    mock_sb.table.return_value.update.side_effect = _update_side_effect
    mock_sb.table.return_value.select.return_value.eq.return_value.limit.return_value.execute.return_value = MagicMock(
        data=[{"nombre": "PEÑA, JUAN", "dni": "33516799", "obra_social": "SWISS MEDICAL", "plan_cobertura": "OBLIGATORIO", "nro_hc": "421256"}]
    )

    uploaded = {}
    with patch.object(ps, "supabase", mock_sb), patch.object(
        ps.geclisa_client, "obtener_links_receta", return_value=["https://prescriptions.qbitos.com/rx1"]
    ), patch.object(
        ps.geclisa_client, "obtener_pdf_receta", return_value=qbi2_a4
    ), patch.object(
        ps, "_upload_pdf_to_storage", side_effect=lambda _pid, b, **_kw: uploaded.setdefault("bytes", b) and "r.pdf"
    ), patch("app.services.indicaciones_pdf_service.load_settings", return_value={}):
        ps._completar_estado_y_artefactos_receta(row, 500, physician, "tok")

    cover_text = PdfReader(io.BytesIO(uploaded["bytes"])).pages[0].extract_text()
    assert "Ver detalle en las páginas oficiales" not in cover_text
    assert "gatifloxacina" in cover_text
    assert "GATIMICIN" in cover_text
    assert "1 gota" in cover_text
    assert "Cada 6 hs" in cover_text
    assert "7 días" in cover_text
    assert "Conjuntivitis bacteriana aguda" in cover_text
    assert "OBLIGATORIO" in cover_text


def test_pedido_estudios_auto_assigns_pim_id_55_and_renders_qr_every_page():
    from app.services.indicaciones_pdf_service import generar_pdf_pedidos_estudios_a5

    mock_sb = MagicMock()
    mock_sb.table.return_value.select.return_value.eq.return_value.limit.return_value.execute.return_value = MagicMock(data=[])
    mock_sb.table.return_value.insert.side_effect = lambda row: MagicMock(
        execute=lambda: MagicMock(data=[{"id": "99999999-9999-9999-9999-999999999999", **row}])
    )

    with patch.object(ps, "supabase", mock_sb), patch.object(
        ps, "_resolver_paciente_y_cobertura", return_value={"paciente": {"obra_social": "OSDE"}, "selected_plan": {}, "ficha_id": 123}
    ), patch.object(ps, "_proyectar_estado_quirurgico"):
        res = ps.crear_borrador(
            {
                "tipo": "pedido_estudios",
                "origen": "historia_clinica",
                "paciente_id": "22222222-2222-2222-2222-222222222222",
                "prestador_asignado_id": "33333333-3333-3333-3333-333333333333",
                "idempotency_key": "cccccccc-1111-1111-1111-111111111111",
                "datos_estudios_json": {"pedidos": [{"estudio_nombre": "OCT", "ojo": "AO"}]},
            },
            creador_id="44444444-4444-4444-4444-444444444444",
        )
        assert res["geclisa_pim_id"] == 55

    with patch("app.services.indicaciones_pdf_service.load_settings", return_value={}):
        pdf_bytes = generar_pdf_pedidos_estudios_a5(
            paciente={"nombre": "Juan Perez", "dni": "33516799", "nro_hc": "421256"},
            pedidos=[
                {"estudio_nombre": "Topografía corneal", "ojo": "AO", "diagnostico": "Catarata"},
                {"estudio_nombre": "Meibografía", "ojo": "AO", "diagnostico": "Catarata"},
            ],
            profesional={"nombre": "MAURO, SUSANA", "matricula": "7330", "firma_url": ""},
            link_electronico="https://prescriptions.qbitos.com/ESTUDIO123",
        )
    reader = PdfReader(io.BytesIO(pdf_bytes))
    assert len(reader.pages) == 2
    for page in reader.pages:
        txt = page.extract_text()
        assert "Prescripción Electrónica Verificable" in txt
        assert "ESTUDIO123" in txt


def test_resolve_profesional_perfil_prefers_prestador_nombre_over_username():
    class _FakeQ:
        def __init__(self, rows):
            self._rows = rows

        def select(self, *_a, **_kw):
            return self

        def eq(self, *_a, **_kw):
            return self

        def limit(self, *_a, **_kw):
            return self

        def execute(self):
            return types.SimpleNamespace(data=self._rows)

    class _FakeSB:
        def table(self, name):
            if name == "usuarios_perfil":
                return _FakeQ([{"id": "u-1", "nombre_completo": "smauro", "geclisa_matricula": "7330", "geclisa_pre_id": 10, "medico_titular_id": None}])
            if name == "prestadores":
                return _FakeQ([{"nombre_apellido": "MAURO, SUSANA", "matricula": "7330", "firma_url": "https://demo.supabase.co/storage/v1/object/public/firmas/s.png"}])
            return _FakeQ([])

    with patch.object(hce_mod, "supabase", _FakeSB()):
        info = hce_mod.HistoriaOftalmoService._resolve_profesional_perfil("u-1")
        assert info["nombre"] == "MAURO, SUSANA"
