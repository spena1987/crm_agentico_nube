import sys
from pathlib import Path
from unittest.mock import patch

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.main import obtener_quirofano_paciente_hce


def test_obtener_quirofano_paciente_hce_deduplica_ordena_y_filtra_completadas():
    turnos_mock = [
        {
            "id": "t-viejo-operado",
            "paciente_id": "pac-1",
            "asesoria_id": "as-1",
            "fecha_cirugia": "2026-10-10",
            "hora_inicio": "08:30",
            "ojo": "OD",
            "practica_nombre": "Facoemulsificación OD",
            "cirujano_nombre": "Dr. Uno",
            "estado": "operado",
            "parte_quirurgico_pdf_url": None,
        },
        {
            "id": "t-nuevo-confirmado",
            "paciente_id": "pac-1",
            "asesoria_id": "as-2",
            "fecha_cirugia": "2026-12-20",
            "hora_inicio": "10:00",
            "ojo": "OI",
            "practica_nombre": "Facoemulsificación OI",
            "cirujano_nombre": "Dr. Uno",
            "estado": "confirmado",
            "parte_quirurgico_pdf_url": None,
        },
        {
            "id": "t-con-protocolo",
            "paciente_id": "pac-1",
            "asesoria_id": None,
            "fecha_cirugia": "2026-11-15",
            "hora_inicio": "09:00",
            "ojo": "OD",
            "practica_nombre": None,
            "asesorias_quirurgicas": {"practica_nombre": "Vitrectomía OD"},
            "cirujano_nombre": "Dr. Dos",
            "estado": "confirmado",
            "parte_quirurgico_pdf_url": "https://cdn.example/protocolo.pdf",
        },
        {
            "id": "t-cancelado",
            "paciente_id": "pac-1",
            "asesoria_id": None,
            "fecha_cirugia": "2026-09-01",
            "hora_inicio": "08:00",
            "ojo": "OI",
            "practica_nombre": "Faco Cancelada",
            "estado": "cancelado",
            "parte_quirurgico_pdf_url": None,
        },
    ]

    asesorias_mock = [
        {"id": "as-1", "practica_nombre": "Faco OD", "created_at": "2026-10-01T10:00:00Z"},
        {"id": "as-2", "practica_nombre": "Faco OI", "created_at": "2026-12-01T10:00:00Z"},
        {
            "id": "as-3-sin-turno",
            "practica_nombre": "Refractiva LASIK",
            "fecha_definitiva_cirugia": "2027-01-10",
            "created_at": "2026-12-10T10:00:00Z",
        },
        {
            "id": "as-4-sin-turno-vieja",
            "practica_nombre": "Pterigión",
            "fecha_definitiva_cirugia": None,
            "created_at": "2026-08-05T10:00:00Z",
        },
    ]

    with (
        patch("app.main.get_turnos_quirofano", return_value=turnos_mock) as mock_get_turnos,
        patch("app.main.get_asesorias_by_paciente", return_value=asesorias_mock) as mock_get_asesorias,
    ):
        res = obtener_quirofano_paciente_hce(
            paciente_id="pac-1",
            current_user={"id": "doc-1"},
        )

    mock_get_turnos.assert_called_once_with(paciente_id="pac-1", incluir_cancelados=True)
    mock_get_asesorias.assert_called_once_with("pac-1")

    assert res["success"] is True
    assert res["paciente_id"] == "pac-1"

    # Turnos ordenados de más reciente a más antiguo
    assert [t["id"] for t in res["turnos"]] == [
        "t-nuevo-confirmado",
        "t-con-protocolo",
        "t-viejo-operado",
        "t-cancelado",
    ]

    # Solo asesorías sin turno, ordenadas de más reciente a más antiguo
    assert [a["id"] for a in res["asesorias_sin_turno"]] == [
        "as-3-sin-turno",
        "as-4-sin-turno-vieja",
    ]

    # Solo cirugías completadas (operado o con parte_quirurgico_pdf_url)
    assert [c["turno_id"] for c in res["cirugias_completadas"]] == [
        "t-con-protocolo",
        "t-viejo-operado",
    ]
    assert res["cirugias_completadas"][0]["cx_realizada"] == "Vitrectomía OD"
    assert res["cirugias_completadas"][1]["cx_realizada"] == "Facoemulsificación OD"
