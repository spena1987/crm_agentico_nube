"""Pruebas focalizadas para el flujo unificado de LIO:
- resolve_effective_lio (sellado, borrador, pendiente, override activo)
- _procesar_lio_desde_quirofano con los 6 campos ópticos (incluyendo lente_incision_grados) y reversión
- Matching de cirujano (ID determinístico y fallback por nombre normalizado)
- División bilateral AO y deduplicación en proyección de pendientes LIO
"""

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from app.db import _procesar_lio_desde_quirofano, resolve_effective_lio
from app.services.pendientes_medicos_service import (
    _coincide_cirujano_actor,
    _extraer_estado_nodo_ojo,
    _ojos_para_registro,
    contar_pendientes_lio_actor,
    invalidar_cache_lio_pendientes,
)


def _actor(prestador_id=None, geclisa_pre_id=None):
    return SimpleNamespace(
        prestador_id=prestador_id,
        geclisa_pre_id=geclisa_pre_id,
        rol_codigo="medico",
        has_perm=lambda mod, act: True,
    )


def test_resolve_effective_lio_preserva_plan_y_muestra_override():
    nodo = {
        "lio_calculado": True,
        "lio_calculado_por": "dra.mauro",
        "lio_calculado_at": "2026-12-27T10:00:00+00:00",
        "opciones": [
            {
                "tipo_opcion": "principal",
                "modelo": "Clareon PanOptix (Alcon)",
                "dioptria": "+20.00",
                "es_torico": False,
                "lente_incision_grados": 120,
                "formula": "Barrett Universal II",
                "target_refractivo": "-0.25 D",
            }
        ],
        "override_quirofano": {
            "activo": True,
            "calculo_medico_original": {
                "modelo": "Clareon PanOptix (Alcon)",
                "dioptria": "+20.00",
                "es_torico": False,
                "lente_incision_grados": 120,
            },
            "lente_aplicado_quirofano": {
                "modelo": "Clareon PanOptix (Alcon)",
                "dioptria": "20.50",
                "es_torico": False,
                "lente_incision_grados": 135,
            },
            "modificado_por": "enfermeria@clinica.local",
            "modificado_at": "2026-12-27T11:00:00+00:00",
            "motivo": "Indicacion intraoperatoria",
        },
    }
    res = resolve_effective_lio(nodo)
    assert res["estado_lio"] == "sellado"
    assert res["is_overridden"] is True
    assert res["effective_lens"]["lente_dioptria"] == "20.50"
    assert res["effective_lens"]["lente_incision_grados"] == 135
    assert res["original_medical_plan"]["dioptria"] == "+20.00"
    assert res["audit"]["motivo"] == "Indicacion intraoperatoria"


def test_resolve_effective_lio_borrador_y_pendiente():
    assert resolve_effective_lio({"lio_calculado": False, "opciones": [{"modelo": "X"}]})["estado_lio"] == "borrador"
    assert resolve_effective_lio({})["estado_lio"] == "pendiente"


def test_procesar_lio_desde_quirofano_detecta_cambio_incision_y_revierte():
    calc_prev = {
        "lio_calculado": True,
        "lio_calculado_por": "dra.mauro",
        "lio_calculado_at": "2026-12-27T10:00:00+00:00",
        "origen_calculo": "medico",
        "opciones": [
            {
                "tipo_opcion": "principal",
                "modelo": "Clareon PanOptix (Alcon)",
                "dioptria": "+20.00",
                "es_torico": False,
                "lente_incision_grados": "120",
            }
        ],
        "override_quirofano": {"activo": False},
        "historial_overrides": [],
    }
    datos_cambio = {
        "lleva_lente": True,
        "lente_tipo": "Clareon PanOptix (Alcon)",
        "lente_dioptria": "20.00",
        "es_torico": False,
        "lente_incision_grados": 135,
        "usuario_operador": "instrumentadora@clinica.local",
        "motivo_override": "Cambio meridiano",
    }
    with patch("app.db._evaluar_discrepancia_comercial_clinica", return_value={"hay_discrepancia": False}):
        nuevo = _procesar_lio_desde_quirofano(calc_prev, datos_cambio, None, None, lios_cache=[])
        assert nuevo is not None
        assert nuevo["override_quirofano"]["activo"] is True
        assert nuevo["override_quirofano"]["calculo_medico_original"]["lente_incision_grados"] == "120"
        assert nuevo["override_quirofano"]["lente_aplicado_quirofano"]["lente_incision_grados"] == "135"

        # Revertir al meridiano original desactiva el override preservando el historial
        datos_revert = {**datos_cambio, "lente_incision_grados": 120}
        revertido = _procesar_lio_desde_quirofano(nuevo, datos_revert, None, None, lios_cache=[])
        assert revertido is not None
        assert revertido["override_quirofano"]["activo"] is False
        assert len(revertido["historial_overrides"]) == 2


def test_coincide_cirujano_actor_precedencia():
    actor = _actor(prestador_id="uuid-1", geclisa_pre_id=42)
    assert _coincide_cirujano_actor(42, "Otro Nombre", actor, "Mauro, Susana") is True
    assert _coincide_cirujano_actor(99, "Mauro, Susana", actor, "Mauro, Susana") is False
    assert _coincide_cirujano_actor(None, "Dra. Susana Mauro", actor, "Mauro, Susana") is True
    # Sin prestador_id no hay fallback por nombre
    actor_no_prest = _actor(prestador_id=None, geclisa_pre_id=None)
    assert _coincide_cirujano_actor(None, "Susana Mauro", actor_no_prest, "Mauro, Susana") is False


def test_bilateral_ao_split_y_estado_nodo():
    assert _ojos_para_registro("AO") == ["OD", "OI"]
    assert _ojos_para_registro("OD") == ["OD"]
    ck = {
        "_lio_calculo_OD": {"lio_calculado": True, "opciones": [{"modelo": "A"}]},
        "_lio_calculo_OI": {"lio_calculado": False, "opciones": []},
    }
    assert _extraer_estado_nodo_ojo(ck, "OD", False, []) == ("sellado", True)
    assert _extraer_estado_nodo_ojo(ck, "OI", False, []) == ("pendiente", False)


def test_contar_pendientes_lio_actor_omite_no_cirujano():
    invalidar_cache_lio_pendientes()
    actor = _actor(prestador_id=None, geclisa_pre_id=None)
    with patch("app.services.pendientes_medicos_service._get_sb") as mock_sb:
        assert contar_pendientes_lio_actor(actor) == 0
        mock_sb.assert_not_called()


def test_recolectar_pendientes_lio_imports_y_dedup_reales():
    from app.services.pendientes_medicos_service import _recolectar_pendientes_lio

    fake_turnos = [
        {
            "id": "t1",
            "paciente_id": "p1",
            "asesoria_id": "a1",
            "ojo": "OD",
            "estado": "confirmado",
            "lleva_lente": True,
            "lio_calculado": False,
            "lio_calculo_opciones": [],
            "practica_nombre": "Faco con LIO",
            "practica_codigo": "420101",
            "cirujano_id": 42,
            "cirujano_nombre": "Mauro, Susana",
            "fecha_cirugia": "2026-12-28",
            "lente_tipo": None,
            "pacientes": {"nombre": "Peña Juan", "dni": "33516799"},
        }
    ]
    fake_asesorias = [
        {
            "id": "a1",
            "paciente_id": "p1",
            "ojo": "AO",
            "estado": "confirmado",
            "practica_nombre": "Faco con LIO",
            "practica_codigo": "420101",
            "medico_cirujano_id": 42,
            "medico_cirujano_nombre": "Mauro, Susana",
            "medico_derivador_nombre": None,
            "fecha_definitiva_cirugia": None,
            "lio_calculado": False,
            "lio_calculo_opciones": [],
            "checklist_prequirurgico": {},
            "pacientes": {"nombre": "Peña Juan", "dni": "33516799"},
        }
    ]

    sb = MagicMock()
    def _table(name):
        tbl = MagicMock()
        if name == "turnos_quirofano":
            tbl.select.return_value.not_.in_.return_value.execute.return_value = SimpleNamespace(data=fake_turnos)
        elif name == "asesorias_quirurgicas":
            tbl.select.return_value.in_.return_value.execute.return_value = SimpleNamespace(data=fake_asesorias)
        else:
            tbl.select.return_value.execute.return_value = SimpleNamespace(data=[])
        return tbl
    sb.table.side_effect = _table

    actor = _actor(prestador_id="uuid-1", geclisa_pre_id=42)
    with patch("app.main._cargar_indice_requiere_lente", return_value=({"420101"}, {"by_codigo": {"420101": True}, "by_nombre": {}})), \
         patch("app.db.obtener_lios_comerciales", return_value=[]), \
         patch("app.db._construir_lio_propuesto_desde_asesoria", return_value=({"lente_nombre": "Clareon Vivity (Alcon)"}, "huella-1")):
        items = _recolectar_pendientes_lio(sb, actor=actor, solo_mios=True, incluir_datos_paciente=True)

    # OD viene del turno (deduplicado), OI viene de la asesoría sin turno
    assert {(i["origen"], i["ojo"]) for i in items} == {("turno", "OD"), ("asesoria_sin_turno", "OI")}
    assert all(i["lente_comercial_propuesto"] == "Clareon Vivity (Alcon)" for i in items)
