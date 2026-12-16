import pytest
from unittest.mock import MagicMock, patch
from app.db import (
    resolver_estado_caso_quirurgico,
    _resolver_contexto_bilateral,
    get_pipeline_quirurgico,
    get_asesorias_confirmadas_pendientes,
    reconciliar_pipeline_programados,
)


def _caso_base(**overrides):
    base = {
        "id": "as-1",
        "paciente_id": "pac-1",
        "practica_nombre": "Inyección Intravítrea",
        "ojo": "OD",
        "estado": "en_asesoramiento",
        "fecha_definitiva_cirugia": None,
        "checklist_prequirurgico": {},
    }
    base.update(overrides)
    return base


def test_estados_terminales_son_inmutables():
    for est in ("cancelado", "perdido", "descartado"):
        caso = _caso_base(estado=est, fecha_definitiva_cirugia="2026-12-10")
        assert resolver_estado_caso_quirurgico(caso, [{"estado": "programado", "fecha_cirugia": "2026-12-10", "quirofano_id": "q1", "hora_inicio": "09:00"}]) == est


def test_fecha_definitiva_sin_turno_pasa_a_confirmado_y_respeta_g3():
    # Sin requerir lente -> confirmado
    caso_ok = _caso_base(estado="en_asesoramiento", fecha_definitiva_cirugia="2026-12-10")
    assert resolver_estado_caso_quirurgico(caso_ok, []) == "confirmado"

    # Requiere lente (catarata) con LIO a_definir -> retenido en en_analisis por Gate G3
    caso_g3 = _caso_base(
        practica_nombre="Catarata con Facoemulsificación",
        estado="en_asesoramiento",
        fecha_definitiva_cirugia="2026-12-10",
        checklist_prequirurgico={"_lio_seleccion": {"estado": "a_definir"}},
    )
    assert resolver_estado_caso_quirurgico(caso_g3, []) == "en_analisis"


def test_turno_completo_promueve_a_programado_y_cancelacion_retrocede_a_confirmado():
    caso = _caso_base(estado="confirmado", fecha_definitiva_cirugia="2026-12-15")
    turno_valido = {
        "id": "t1",
        "ojo": "OD",
        "estado": "programado",
        "fecha_cirugia": "2026-12-15",
        "quirofano_id": "q1",
        "hora_inicio": "08:30:00",
    }
    assert resolver_estado_caso_quirurgico(caso, [turno_valido]) == "programado"

    # Turno sin sala/hora no cuenta como programado
    turno_incompleto = {"id": "t2", "ojo": "OD", "estado": "programado", "fecha_cirugia": "2026-12-15", "quirofano_id": None, "hora_inicio": None}
    assert resolver_estado_caso_quirurgico({**caso, "estado": "programado"}, [turno_incompleto]) == "confirmado"

    # Al quedar 0 turnos activos retrocede a confirmado
    assert resolver_estado_caso_quirurgico({**caso, "estado": "programado"}, []) == "confirmado"


def test_bilateral_escalonada_parcial_operado_1_y_completo():
    caso_bil = _caso_base(
        practica_nombre="Catarata con Facoemulsificación",
        ojo="AO",
        estado="confirmado",
        checklist_prequirurgico={
            "_meta_bilateral": {"modalidad": "escalonada", "orden": "OD_primero", "fecha_definitiva_2do_ojo": "2026-12-22"},
            "_lio_seleccion": {"estado": "confirmado", "lente_nombre": "Clareon"},
        },
    )
    t_od_prog = {"id": "t-od", "ojo": "OD", "estado": "programado", "fecha_cirugia": "2026-12-15", "quirofano_id": "q1", "hora_inicio": "07:00:00"}
    t_oi_prog = {"id": "t-oi", "ojo": "OI", "estado": "programado", "fecha_cirugia": "2026-12-21", "quirofano_id": "q1", "hora_inicio": "07:00:00"}

    # 1/2 ojos agendado -> programado + parcial
    ctx_1 = _resolver_contexto_bilateral(caso_bil, [t_od_prog])
    assert ctx_1["programacion_bilateral_estado"] == "parcial"
    assert resolver_estado_caso_quirurgico(caso_bil, [t_od_prog]) == "programado"

    # 1ro operado + 2do programado -> programado + completo (NO parcial)
    t_od_op = {**t_od_prog, "estado": "operado"}
    ctx_1op_2prog = _resolver_contexto_bilateral(caso_bil, [t_od_op, t_oi_prog])
    assert ctx_1op_2prog["programacion_bilateral_estado"] == "completo"
    assert resolver_estado_caso_quirurgico(caso_bil, [t_od_op, t_oi_prog]) == "programado"

    # 1ro operado + 2do sin turno -> vuelve a confirmado
    assert resolver_estado_caso_quirurgico({**caso_bil, "estado": "programado"}, [t_od_op]) == "confirmado"

    # Ambos operados -> operado
    t_oi_op = {**t_oi_prog, "estado": "operado"}
    assert resolver_estado_caso_quirurgico(caso_bil, [t_od_op, t_oi_op]) == "operado"


def test_get_pipeline_quirurgico_lista_ambos_turnos_y_presupuesto_aprobado():
    with patch("app.db.supabase") as mock_sb, \
         patch("app.db.get_configuracion_quirurgica", return_value={"sla_dias_alerta": 3, "sla_dias_critico": 6}):
        mock_as = MagicMock()
        mock_as.select.return_value.order.return_value.range.return_value.execute.return_value = MagicMock(data=[{
            "id": "as-bil-1",
            "paciente_id": "pac-1",
            "practica_nombre": "Catarata con Facoemulsificación",
            "ojo": "AO",
            "estado": "programado",
            "presupuesto_id": "p-1",
            "monto_extra": 5382000,
            "moneda_extra": "ARS",
            "checklist_prequirurgico": {"_meta_bilateral": {"modalidad": "escalonada", "orden": "OD_primero"}},
            "pacientes": {"id": "pac-1", "nombre": "VILLEGAS, RITA ADRIANA"},
        }])
        mock_turnos = MagicMock()
        mock_turnos.select.return_value.neq.return_value.order.return_value.range.return_value.execute.return_value = MagicMock(data=[
            {"id": "t2", "asesoria_id": "as-bil-1", "ojo": "OI", "fecha_cirugia": "2026-12-21", "hora_inicio": "07:00:00", "quirofano_id": "q1", "estado": "programado", "quirofanos": {"nombre": "Quirófano 1"}},
            {"id": "t1", "asesoria_id": "as-bil-1", "ojo": "OD", "fecha_cirugia": "2026-12-15", "hora_inicio": "07:00:00", "quirofano_id": "q1", "estado": "programado", "quirofanos": {"nombre": "Quirófano 1"}},
        ])
        mock_pptos = MagicMock()
        mock_pptos.select.return_value.eq.return_value.range.return_value.execute.return_value = MagicMock(data=[
            {"id": "p-1", "asesoria_id": "as-bil-1"}
        ])

        def _table(name):
            if name == "asesorias_quirurgicas":
                return mock_as
            if name == "turnos_quirofano":
                return mock_turnos
            if name == "presupuestos":
                return mock_pptos
            return MagicMock()

        mock_sb.table.side_effect = _table

        pipe = get_pipeline_quirurgico()
        prog = pipe["etapas"]["programado"]
        assert len(prog) == 1
        assert len(prog[0]["turnos_activos"]) == 2
        assert prog[0]["turnos_activos"][0]["fecha_cirugia"] == "2026-12-15"
        assert prog[0]["turnos_activos"][1]["fecha_cirugia"] == "2026-12-21"
        assert prog[0]["programacion_bilateral_estado"] == "completo"
        assert prog[0]["presupuesto_aprobado"] is True


def test_reconciliar_pipeline_programados_dry_run_y_ejecucion():
    with patch("app.db.supabase") as mock_sb:
        mock_as = MagicMock()
        mock_as.select.return_value.in_.return_value.execute.return_value = MagicMock(data=[
            {"id": "as-sin-turno", "codigo_caso": "QX-26-0001", "estado": "programado", "practica_nombre": "YAG Láser", "ojo": "OD", "fecha_definitiva_cirugia": "2026-12-10", "checklist_prequirurgico": {}},
            {"id": "as-con-turno", "codigo_caso": "QX-26-0002", "estado": "programado", "practica_nombre": "YAG Láser", "ojo": "OD", "fecha_definitiva_cirugia": "2026-12-11", "checklist_prequirurgico": {}},
        ])
        mock_turnos = MagicMock()
        mock_turnos.select.return_value.in_.return_value.neq.return_value.execute.return_value = MagicMock(data=[
            {"id": "t-ok", "asesoria_id": "as-con-turno", "ojo": "OD", "estado": "programado", "fecha_cirugia": "2026-12-11", "quirofano_id": "q1", "hora_inicio": "10:00:00"}
        ])
        mock_sb.table.side_effect = lambda t: mock_as if t == "asesorias_quirurgicas" else (mock_turnos if t == "turnos_quirofano" else MagicMock())

        res_dry = reconciliar_pipeline_programados(dry_run=True)
        assert res_dry["success"] is True
        assert res_dry["total_reconciliables"] == 1
        assert res_dry["a_confirmado"] == 1
        mock_as.update.assert_not_called()

        res_exec = reconciliar_pipeline_programados(dry_run=False, usuario_admin="admin@test")
        assert res_exec["total_reconciliables"] == 1
        mock_as.update.assert_called_once()
