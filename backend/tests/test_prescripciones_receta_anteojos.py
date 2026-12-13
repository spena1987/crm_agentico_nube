import io
import os
import sys
from unittest.mock import MagicMock, patch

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
        "diagnostico_auto": "Astigmatismo miópico + Presbicia",
        "observaciones": "Antirreflejo + Blue Light",
    }
    norm = normalizar_datos_opticos(raw)
    assert norm["diagnostico"] == "Astigmatismo miópico + Presbicia"
    assert norm["cerca"] is not None

    txt = formatear_texto_receta_anteojos(raw, max_chars=1800)
    assert "PRESCRIPCIÓN ÓPTICA DE ANTEOJOS" in txt
    assert "OD: Esf -1.50 | Cil -0.75 x 90° | DNP 32" in txt
    assert "OI: Esf Neutro | DNP 31" in txt
    assert "Nota óptica: Medir centros" in txt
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
