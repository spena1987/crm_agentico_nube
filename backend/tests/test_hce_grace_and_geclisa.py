from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch
import pytest

from app.services.historia_oftalmo_service import (
    HistoriaOftalmoService,
    formatear_evolucion_texto_geclisa,
    _compute_consulta_sha256_v2,
)


def test_formatear_evolucion_texto_geclisa_omits_header_and_ee():
    consulta = {
        "fecha": "2026-12-13",
        "profesional_nombre": "Dra. Piera (Dr. Parmeggiani)",
        "motivo_consulta": "Control de rutina",
        "derivado_por": "Dr. Externo",
        "ocupacion": "Programador",
        "agudeza_visual": {
            "od": {"sc": "20/20", "cc": "20/20", "amb": True},
            "oi": {"sc": "20/25 -1", "dif": True},
        },
        "refraccion": {
            "od": {"esf": "-1.00", "cil": "-0.50", "eje": "90", "ee": -1.25},
        },
        "biomicroscopia": {"modo": "ao", "od": "Córnea clara", "oi": "Córnea clara"},
        "fondo_ojo": {"modo": "ao", "od": "Papila normal", "oi": "Papila normal"},
    }
    paciente = {"nombre": "Juan Perez", "dni": "30111222", "geclisa_ficha_id": 12345}

    texto = formatear_evolucion_texto_geclisa(consulta, paciente)

    assert "=== CONSULTA OFTALMOLÓGICA ===" not in texto
    assert "Fecha:" not in texto
    assert "Paciente:" not in texto
    assert "Derivado por:" not in texto
    assert "Ocupación:" not in texto
    assert "EE:" not in texto
    assert texto.startswith("Motivo de consulta: Control de rutina")
    assert "[AV]" in texto
    assert "OD [amb]: SC 20/20 | CC 20/20" in texto
    assert "OI [dif]: SC 20/25 -1" in texto
    assert "[RX SUBJETIVA]" in texto
    assert "[BMC]" in texto
    assert "[FO]" in texto


def test_compute_sha256_v2_deterministic():
    c_data = {
        "fecha": "2026-12-13",
        "motivo_consulta": "Control de rutina",
        "agudeza_visual": {"od": {"sc": "20/20", "amb": False}},
    }
    h1 = _compute_consulta_sha256_v2("c1", "p1", c_data, "Dr. A", "MP 1", "2026-12-13T10:00:00+00:00")
    h2 = _compute_consulta_sha256_v2("c1", "p1", c_data, "Dr. A", "MP 1", "2026-12-13T10:00:00+00:00")
    assert h1 == h2
    c_data["agudeza_visual"]["od"]["sc"] = "20/25"
    h3 = _compute_consulta_sha256_v2("c1", "p1", c_data, "Dr. A", "MP 1", "2026-12-13T10:00:00+00:00")
    assert h1 != h3


def test_save_consulta_blocks_expired_grace_window():
    expired_iso = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    mock_sb = MagicMock()
    # 1. historias_clinicas_oftalmo lookup
    h_exec = MagicMock(data=[{"id": "hist-1"}])
    # 2. consultas_oftalmo lookup
    c_exec = MagicMock(data=[{
        "id": "11111111-1111-1111-1111-111111111111",
        "estado_legal": "SIGNED",
        "grace_until": expired_iso,
        "profesional_user_id": "user-1",
    }])

    def table_side_effect(name):
        tbl = MagicMock()
        if name == "historias_clinicas_oftalmo":
            tbl.select.return_value.eq.return_value.limit.return_value.execute.return_value = h_exec
        elif name == "consultas_oftalmo":
            tbl.select.return_value.eq.return_value.limit.return_value.execute.return_value = c_exec
        return tbl

    mock_sb.table.side_effect = table_side_effect

    with patch("app.services.historia_oftalmo_service.supabase", mock_sb):
        with pytest.raises(ValueError, match="Venció el plazo de edición"):
            HistoriaOftalmoService.save_consulta(
                "pac-1",
                {"id": "11111111-1111-1111-1111-111111111111", "motivo_consulta": "Control"},
                user_payload={"sub": "user-1"},
            )


def test_save_consulta_requires_user_within_grace_window():
    future_iso = (datetime.now(timezone.utc) + timedelta(hours=12)).isoformat()
    mock_sb = MagicMock()
    h_exec = MagicMock(data=[{"id": "hist-1"}])
    c_exec = MagicMock(data=[{
        "id": "11111111-1111-1111-1111-111111111111",
        "estado_legal": "SIGNED",
        "grace_until": future_iso,
        "profesional_user_id": "user-1",
    }])

    def table_side_effect(name):
        tbl = MagicMock()
        if name == "historias_clinicas_oftalmo":
            tbl.select.return_value.eq.return_value.limit.return_value.execute.return_value = h_exec
        elif name == "consultas_oftalmo":
            tbl.select.return_value.eq.return_value.limit.return_value.execute.return_value = c_exec
        return tbl

    mock_sb.table.side_effect = table_side_effect

    with patch("app.services.historia_oftalmo_service.supabase", mock_sb):
        with pytest.raises(PermissionError, match="Sesión requerida"):
            HistoriaOftalmoService.save_consulta(
                "pac-1",
                {"id": "11111111-1111-1111-1111-111111111111", "motivo_consulta": "Control"},
                user_payload=None,
            )
