import io
import os
import sys
from unittest.mock import MagicMock, patch

import pytest
from fastapi import HTTPException
from pypdf import PdfReader

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.services.indicaciones_pdf_service import (
    formatear_texto_receta_anteojos,
    generar_pdf_receta_anteojos_a5,
    normalizar_datos_opticos,
)
from app.services import prescripciones_service as ps


def test_normalizar_y_formatear_datos_opticos():
    raw = {
        "fecha": "2026-12-13",
        "lejos": {
            "od": {"esf": "-1.50", "cil": "-0.75", "eje": "90", "dnp": "32"},
            "oi": {"esf": "", "cil": "", "eje": "", "dnp": "31"},
        },
        "cerca": {
            "od": {"esf": "+1.00", "cil": "-0.75", "eje": "90", "dnp": "30"},
            "oi": {"esf": "+2.50", "cil": "", "eje": "", "dnp": "29"},
        },
        "tipo_cristal": "Multifocales / Progresivos",
        "diagnostico": "Astigmatismo miópico bilateral",
        "diagnostico_auto": "Astigmatismo miópico + Presbicia",
        "nota_optica": "Altura pupilar 18mm",
        "observaciones": "Antirreflejo + Blue Light",
    }
    norm = normalizar_datos_opticos(raw)
    assert norm["diagnostico"] == "Astigmatismo miópico bilateral"
    assert norm["nota_optica"] == "Altura pupilar 18mm"
    assert norm["cerca"] is not None

    txt = formatear_texto_receta_anteojos(raw, max_chars=1800)
    assert "PRESCRIPCIÓN ÓPTICA DE ANTEOJOS" in txt
    assert "Diagnóstico: Astigmatismo miópico bilateral" in txt
    assert "OD: Esf -1.50 | Cil -0.75 x 90° | DNP 32" in txt
    assert "OI: Esf Neutro | DNP 31" in txt
    assert "Nota óptica: Altura pupilar 18mm" in txt
    assert "Indicaciones ópticas: Antirreflejo + Blue Light" in txt

    long_obs = "X" * 2500
    txt_trunc = formatear_texto_receta_anteojos({**raw, "observaciones": long_obs}, max_chars=1800)
    assert len(txt_trunc) <= 1800
    assert txt_trunc.endswith("...")


def test_generar_pdf_receta_anteojos_a5_qr_y_fallback_unico():
    paciente = {
        "nombre": "Juan Perez",
        "dni": "30111222",
        "nro_hc": "242646",
        "obra_social": "Swiss Medical",
        "plan_cobertura": "",
        "nro_afiliado": None,
    }
    profesional = {"nombre": "Dra. Camila Tarifeño", "matricula": "3355"}
    datos = {
        "fecha": "2026-12-13",
        "lejos": {
            "od": {"esf": "-1.25", "cil": "-0.50", "eje": "180", "dnp": "31"},
            "oi": {"esf": "-1.00", "cil": "", "eje": "", "dnp": "31"},
        },
        "cerca": None,
        "tipo_cristal": "Monofocales",
        "diagnostico_auto": "Miopía",
        "observaciones": "Filtro UV",
    }

    with patch("app.services.indicaciones_pdf_service.load_settings", return_value={}):
        pdf_elec = generar_pdf_receta_anteojos_a5(
            paciente=paciente,
            datos_opticos=datos,
            profesional=profesional,
            link_electronico="https://qbi2.example.org/rx/abc123",
            es_fallback_local=False,
        )
        reader_elec = PdfReader(io.BytesIO(pdf_elec))
        assert len(reader_elec.pages) == 1
        page_text = reader_elec.pages[0].extract_text()
        assert "Prescripción Electrónica Verificable" in page_text
        assert "Medir centros" in page_text

        pdf_fb = generar_pdf_receta_anteojos_a5(
            paciente=paciente,
            datos_opticos=datos,
            profesional=profesional,
            link_electronico=None,
            es_fallback_local=True,
            fallback_motivo="Timeout validador QBI2",
        )
        reader_fb = PdfReader(io.BytesIO(pdf_fb))
        assert len(reader_fb.pages) == 1
        fb_text = reader_fb.pages[0].extract_text()
        assert "CONTINGENCIA LOCAL" in fb_text
        assert "Timeout validador QBI2" in fb_text


def test_resolver_pdf_indicacion_anteojos_y_storage_versionado():
    row = {
        "id": "11111111-1111-1111-1111-111111111111",
        "tipo": "receta_anteojos",
        "estado": "emitida_electronica",
        "paciente_id": "22222222-2222-2222-2222-222222222222",
        "prestador_asignado_id": "33333333-3333-3333-3333-333333333333",
        "datos_opticos_json": {
            "fecha": "2026-12-13",
            "lejos": {"od": {"esf": "-1.00"}, "oi": {"esf": "-1.00"}},
            "tipo_cristal": "Monofocales",
        },
        "os_plan": "OSDE",
        "nro_afiliado": "123456",
    }
    mock_sb = MagicMock()
    mock_sb.table.return_value.select.return_value.eq.return_value.limit.return_value.execute.side_effect = [
        MagicMock(data=[{"nombre": "Ana Gomez", "dni": "28999000", "obra_social": "OSDE", "nro_hc": "9988"}]),
        MagicMock(data=[{"nombre_apellido": "Dr. Test", "matricula": "1234", "firma_url": ""}]),
    ]
    with patch.object(ps, "supabase", mock_sb), patch(
        "app.services.indicaciones_pdf_service.load_settings", return_value={}
    ), patch.object(ps, "_descargar_pdf_desde_link") as mock_dl:
        pdf_bytes = ps._resolver_pdf_indicacion(
            row,
            link_electronico="https://qbi2.example.org/rx/xyz",
            es_electronica=True,
        )
        mock_dl.assert_not_called()
        assert pdf_bytes and pdf_bytes.startswith(b"%PDF")


def test_config_pim_id_anteojos_safe_env():
    from app.services.config_service import get_prescripciones_config

    with patch("app.services.config_service.load_settings", return_value={}), patch.dict(
        os.environ, {"GECLISA_PIM_ID_ANTEOJOS": "invalid_int"}
    ):
        cfg = get_prescripciones_config()
        assert cfg["geclisa_pim_id_anteojos"] == 55

    with patch("app.services.config_service.load_settings", return_value={}), patch.dict(
        os.environ, {"GECLISA_PIM_ID_ANTEOJOS": "77"}
    ):
        cfg = get_prescripciones_config()
        assert cfg["geclisa_pim_id_anteojos"] == 77


def test_crear_borrador_receta_anteojos_rechaza_campos_vacios():
    mock_sb = MagicMock()
    mock_sb.table.return_value.select.return_value.eq.return_value.limit.return_value.execute.return_value = MagicMock(
        data=[]
    )
    base_payload = {
        "tipo": "receta_anteojos",
        "_allow_receta_anteojos": True,
        "origen": "historia_clinica",
        "paciente_id": "22222222-2222-2222-2222-222222222222",
        "prestador_asignado_id": "33333333-3333-3333-3333-333333333333",
        "idempotency_key": "11111111-1111-1111-1111-111111111111",
    }

    with patch.object(ps, "supabase", mock_sb):
        # 1. Sin graduación en lejos ni cerca
        with pytest.raises(HTTPException) as exc1:
            ps.crear_borrador(
                {
                    **base_payload,
                    "datos_opticos": {
                        "lejos": {"od": {}, "oi": {}},
                        "tipo_cristal": "Monofocales",
                        "diagnostico": "Miopía",
                        "nota_optica": "Medir centros",
                    },
                },
                creador_id="44444444-4444-4444-4444-444444444444",
            )
        assert exc1.value.status_code == 422

        # 2. Con graduación pero diagnóstico vacío
        with pytest.raises(HTTPException) as exc2:
            ps.crear_borrador(
                {
                    **base_payload,
                    "datos_opticos": {
                        "lejos": {"od": {"esf": "-1.00"}, "oi": {}},
                        "tipo_cristal": "Monofocales",
                        "diagnostico": "",
                        "nota_optica": "Medir centros",
                    },
                },
                creador_id="44444444-4444-4444-4444-444444444444",
            )
        assert exc2.value.status_code == 422

        # 3. Con graduación pero nota_optica vacía
        with pytest.raises(HTTPException) as exc3:
            ps.crear_borrador(
                {
                    **base_payload,
                    "datos_opticos": {
                        "lejos": {"od": {"esf": "-1.00"}, "oi": {}},
                        "tipo_cristal": "Monofocales",
                        "diagnostico": "Miopía",
                        "nota_optica": "",
                    },
                },
                creador_id="44444444-4444-4444-4444-444444444444",
            )
        assert exc3.value.status_code == 422


def test_reconciliar_qbi2_backoff_recupera_en_segundo_intento():
    with patch("app.services.prescripciones_service.time.sleep") as mock_sleep, patch.object(
        ps.geclisa_client,
        "obtener_link_prescripcion_indicacion",
        side_effect=[None, {"link": "https://qbi2.example.org/rx/recovered"}],
    ):
        link = ps._reconciliar_qbi2_backoff(9001, "tok", delays=(3, 5, 8))
        assert link == "https://qbi2.example.org/rx/recovered"
        assert mock_sleep.call_count == 2


def test_timeout_qbi2_deja_error_emision_y_forzar_fallback_funciona():
    import requests as req_lib

    physician = MagicMock()
    physician.prestador_id = "33333333-3333-3333-3333-333333333333"
    physician.usuario_perfil_id = "44444444-4444-4444-4444-444444444444"
    physician.sexo = "M"
    physician.id_refeps = "REFEPS123"
    physician.geclisa_pre_id = 10
    physician.geclisa_username = "doc"
    physician.nombre_completo = "Dr. Test"

    row = {
        "id": "11111111-1111-1111-1111-111111111111",
        "tipo": "receta_anteojos",
        "estado": "borrador_pendiente",
        "version": 1,
        "paciente_id": "22222222-2222-2222-2222-222222222222",
        "geclisa_im_id": 9001,
        "geclisa_pim_id": 55,
    }
    mock_sb = MagicMock()
    mock_sb.table.return_value.update.return_value.eq.return_value.execute.return_value = MagicMock(
        data=[{**row, "estado": "error_emision", "version": 2}]
    )

    with patch.object(ps, "supabase", mock_sb), patch.object(
        ps.geclisa_client,
        "emitir_prescripcion_electronica_indicacion",
        side_effect=req_lib.exceptions.Timeout("QBI2 timeout"),
    ), patch.object(ps, "_reconciliar_qbi2_backoff", return_value=None):
        res = ps._emitir_indicacion_o_certificado_geclisa(
            row=row,
            pac_ctx={"sexo_paciente": "F"},
            ficha_id=123,
            esp_id=37,
            physician=physician,
            token="tok",
            cfg={"electronicas_enabled": True},
        )
        assert res["estado"] == "error_emision"

    row_err = {**row, "estado": "error_emision", "version": 2}
    mock_sb_fb = MagicMock()
    mock_sb_fb.table.return_value.select.return_value.eq.return_value.limit.return_value.execute.side_effect = [
        MagicMock(data=[row_err]),
        MagicMock(data=[{**row_err, "estado": "emitida_fallback_local", "version": 3}]),
    ]
    mock_sb_fb.table.return_value.update.return_value.eq.return_value.execute.return_value = MagicMock(
        data=[{**row_err, "estado": "emitida_fallback_local", "version": 3}]
    )
    with patch.object(ps, "supabase", mock_sb_fb), patch.object(
        ps, "_resolver_pdf_indicacion", return_value=b"%PDF-1.4"
    ), patch.object(
        ps, "_upload_pdf_to_storage", return_value="recetas-anteojos/111_emitida_fallback_local.pdf"
    ), patch.object(
        ps, "despachar_prescripcion_whatsapp", return_value={"success": True, "wamid": "wamid.1"}
    ) as mock_wa, patch.object(
        ps.geclisa_physician_session_manager, "get_active_token", return_value="tok"
    ):
        fb_res = ps.forzar_fallback_local(
            prescripcion_id=row["id"],
            expected_version=2,
            enviar_whatsapp=True,
            physician=physician,
        )
        assert fb_res["prescripcion"]["estado"] == "emitida_fallback_local"
        mock_wa.assert_called_once()
