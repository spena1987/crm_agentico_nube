import pytest
from unittest.mock import MagicMock, patch
from app.db import actualizar_asesoria_quirurgica

def test_actualizar_asesoria_quirurgica_persiste_todos_los_campos():
    """
    Verifica que actualizar_asesoria_quirurgica NO descarte practica_nombre,
    medico_cirujano_nombre, estado, ojo, fechas ni campos clínicos al actualizar en Supabase.
    """
    asesoria_id = "qx-26-0163-test"
    payload = {
        "practica_codigo": "34031",
        "practica_nombre": "Facoemulsificación con Implante de LIO",
        "medico_cirujano_id": 12,
        "medico_cirujano_nombre": "Dr. Juan Pérez",
        "medico_cirujano_matricula": "MN 12345",
        "medico_derivador_id": 5,
        "medico_derivador_nombre": "Dra. Ana López",
        "cobertura_obra_social": "OSDE 310",
        "estado": "en_analisis",
        "ojo": "OD",
        "situacion_paciente": "Paciente considerando fecha para noviembre",
        "fecha_probable_cirugia": "2026-11-15",
        "fecha_definitiva_cirugia": "",  # Vacío intencional para verificar sanitización a None
        "checklist_prequirurgico": {"_codigo_caso": "QX-26-0163", "estudios_completos": True},
        "monto_extra": 185000.5,
        "moneda_extra": "ars",
        "modalidad_bilateral": "escalonada"
    }

    with patch("app.db.supabase") as mock_sb:
        mock_table_asesorias = MagicMock()
        mock_update = MagicMock()
        mock_eq = MagicMock()
        
        # Simular retorno del UPDATE
        fila_actualizada = {
            "id": asesoria_id,
            "paciente_id": "pac-123",
            **payload,
            "fecha_definitiva_cirugia": None,
            "moneda_extra": "ARS",
            "updated_at": "2026-10-13T12:00:00Z"
        }
        mock_eq.execute.return_value = MagicMock(data=[fila_actualizada])
        mock_update.eq.return_value = mock_eq
        mock_table_asesorias.update.return_value = mock_update

        # Simular query de recarga full con select
        mock_select = MagicMock()
        mock_select_eq = MagicMock()
        mock_select_limit = MagicMock()
        mock_select_limit.execute.return_value = MagicMock(data=[{
            **fila_actualizada,
            "turnos_quirofano": []
        }])
        mock_select_eq.limit.return_value = mock_select_limit
        mock_select.eq.return_value = mock_select_eq
        mock_table_asesorias.select.return_value = mock_select

        # Mock para turnos_quirofano y configuracion_automatismos
        mock_table_turnos = MagicMock()
        mock_table_turnos.update.return_value.eq.return_value.neq.return_value.execute.return_value = MagicMock(data=[])
        mock_table_turnos.select.return_value.eq.return_value.neq.return_value.execute.return_value = MagicMock(data=[])

        def table_side_effect(tabla):
            if tabla == "asesorias_quirurgicas":
                return mock_table_asesorias
            elif tabla == "turnos_quirofano":
                return mock_table_turnos
            return MagicMock()

        mock_sb.table.side_effect = table_side_effect

        with patch("app.db.sincronizar_presupuesto_desde_caso_quirurgico"):
            with patch("app.db.get_configuracion_automatismos", return_value={"recontacto_humano_en_analisis_activo": False}):
                resultado = actualizar_asesoria_quirurgica(asesoria_id, payload)

        # 1. Comprobar que mock_table_asesorias.update fue llamado
        assert mock_table_asesorias.update.called
        datos_guardados = mock_table_asesorias.update.call_args_list[0][0][0]

        # 2. Verificar que los campos críticos están en los datos del UPDATE
        assert datos_guardados["practica_nombre"] == "Facoemulsificación con Implante de LIO"
        assert datos_guardados["practica_codigo"] == "34031"
        assert datos_guardados["medico_cirujano_nombre"] == "Dr. Juan Pérez"
        assert datos_guardados["medico_cirujano_id"] == 12
        assert datos_guardados["medico_derivador_nombre"] == "Dra. Ana López"
        assert datos_guardados["cobertura_obra_social"] == "OSDE 310"
        assert datos_guardados["estado"] == "en_analisis"
        assert datos_guardados["ojo"] == "OD"
        assert datos_guardados["situacion_paciente"] == "Paciente considerando fecha para noviembre"
        assert datos_guardados["fecha_probable_cirugia"] == "2026-11-15"
        assert datos_guardados["fecha_definitiva_cirugia"] is None  # Sanitizado desde ""
        assert datos_guardados["monto_extra"] == 185000.5
        assert datos_guardados["moneda_extra"] == "ARS"
        assert datos_guardados["modalidad_bilateral"] == "escalonada"
        assert isinstance(datos_guardados["checklist_prequirurgico"], dict)
        assert datos_guardados["updated_at"] == "now()"

        # 3. Comprobar resultado retornado
        assert resultado["practica_nombre"] == "Facoemulsificación con Implante de LIO"
        assert resultado["turnos_activos"] == []

def test_actualizar_asesoria_rechaza_practica_vacia_o_placeholder():
    """
    Verifica que no se permita persistir casos quirúrgicos sin práctica válida o con placeholders temporales.
    """
    with patch("app.db.supabase"):
        for placeholder in ["", "   ", "Nueva Cirugía / Procedimiento", "Práctica Quirúrgica a Determinar", "Cirugía / Procedimiento sin determinar"]:
            with pytest.raises(ValueError, match="La práctica quirúrgica es obligatoria"):
                actualizar_asesoria_quirurgica("qx-test", {"practica_nombre": placeholder})

def test_actualizar_asesoria_rechaza_medicos_vacios_o_placeholders():
    """
    Verifica que no se permita persistir casos quirúrgicos sin Médico Derivador ni Médico Cirujano válidos.
    """
    with patch("app.db.supabase"):
        for placeholder in ["", "   ", "Sin asignar", "a designar", "derivador sin asignar"]:
            with pytest.raises(ValueError, match="El Médico Derivador es obligatorio"):
                actualizar_asesoria_quirurgica("qx-test", {"medico_derivador_nombre": placeholder})

        for placeholder in ["", "   ", "Sin asignar", "Cirujano sin asignar", "a designar"]:
            with pytest.raises(ValueError, match="El Médico Cirujano \\(Qx\\) es obligatorio"):
                actualizar_asesoria_quirurgica("qx-test", {"medico_cirujano_nombre": placeholder})


def test_crear_asesoria_rechaza_campos_obligatorios_faltantes():
    """
    Verifica que crear_asesoria_quirurgica rechace payloads sin práctica, derivador o cirujano válidos.
    """
    from app.db import crear_asesoria_quirurgica
    with patch("app.db.supabase"):
        with pytest.raises(ValueError, match="La práctica quirúrgica es obligatoria"):
            crear_asesoria_quirurgica({
                "paciente_id": "pac-1",
                "practica_nombre": "Nueva Cirugía / Procedimiento",
                "medico_derivador_nombre": "Dra. López",
                "medico_cirujano_nombre": "Dr. Pérez",
            })
        with pytest.raises(ValueError, match="El Médico Derivador es obligatorio"):
            crear_asesoria_quirurgica({
                "paciente_id": "pac-1",
                "practica_nombre": "Facoemulsificación",
                "medico_derivador_nombre": "",
                "medico_cirujano_nombre": "Dr. Pérez",
            })
        with pytest.raises(ValueError, match="El Médico Cirujano \\(Qx\\) es obligatorio"):
            crear_asesoria_quirurgica({
                "paciente_id": "pac-1",
                "practica_nombre": "Facoemulsificación",
                "medico_derivador_nombre": "Dra. López",
                "medico_cirujano_nombre": "Sin asignar",
            })


def test_auto_transicion_a_programado_al_fijar_fecha_definitiva():
    """
    Verifica la nueva regla de máquina de estados:
    fijar fecha_definitiva_cirugia sin sala ni horario transiciona automáticamente
    de en_asesoramiento a 'confirmado' (y NO a 'programado' hasta asignar turno completo).
    """
    asesoria_id = "qx-auto-prog"
    payload = {
        "practica_nombre": "Facoemulsificación",
        "medico_derivador_nombre": "Dra. Ana López",
        "medico_cirujano_nombre": "Dr. Juan Pérez",
        "estado": "en_asesoramiento",
        "fecha_definitiva_cirugia": "2026-12-01",
        "checklist_prequirurgico": {
            "_lio_seleccion": {"estado": "tentativo", "lente_nombre": "Clareon Monofocal"}
        },
    }

    with patch("app.db.supabase") as mock_sb:
        mock_as = MagicMock()
        fila_prev = {"id": asesoria_id, "estado": "en_asesoramiento", "fecha_definitiva_cirugia": None, "turnos_quirofano": [], "checklist_prequirurgico": payload["checklist_prequirurgico"]}
        fila_upd = {"id": asesoria_id, "paciente_id": "pac-1", **payload, "estado": "confirmado"}
        mock_as.select.return_value.eq.return_value.limit.return_value.execute.side_effect = [
            MagicMock(data=[fila_prev]),
            MagicMock(data=[fila_upd]),
            MagicMock(data=[fila_upd]),
        ]
        mock_as.update.return_value.eq.return_value.execute.return_value = MagicMock(data=[fila_upd])

        mock_turnos = MagicMock()
        mock_turnos.select.return_value.eq.return_value.neq.return_value.execute.return_value = MagicMock(data=[])

        mock_sb.table.side_effect = lambda t: mock_as if t == "asesorias_quirurgicas" else (mock_turnos if t == "turnos_quirofano" else MagicMock())

        with patch("app.db.sincronizar_presupuesto_desde_caso_quirurgico"), \
             patch("app.db.get_configuracion_automatismos", return_value={"recontacto_humano_en_analisis_activo": False}):
            actualizar_asesoria_quirurgica(asesoria_id, payload)

        datos_guardados = mock_as.update.call_args_list[0][0][0]
        assert datos_guardados["estado"] == "confirmado"


def test_get_asesorias_confirmadas_pendientes_incluye_programados_sin_turno():
    """
    Verifica que get_asesorias_confirmadas_pendientes incluya casos en estado 'programado'
    sin turno activo en Quirófano y priorice fecha_definitiva_cirugia como fecha_sugerida.
    """
    from app.db import get_asesorias_confirmadas_pendientes

    with patch("app.db.supabase") as mock_sb:
        mock_as = MagicMock()
        mock_as.select.return_value.in_.return_value.order.return_value.execute.return_value = MagicMock(data=[{
            "id": "as-prog-1",
            "paciente_id": "pac-1",
            "practica_nombre": "Catarata con Facoemulsificación",
            "ojo": "OD",
            "estado": "programado",
            "fecha_probable_cirugia": "2026-11-20",
            "fecha_definitiva_cirugia": "2026-12-05",
            "checklist_prequirurgico": {},
            "pacientes": {"id": "pac-1", "nombre": "Peña, Sebastián"}
        }])
        mock_turnos = MagicMock()
        mock_turnos.select.return_value.neq.return_value.execute.return_value = MagicMock(data=[])

        mock_sb.table.side_effect = lambda t: mock_as if t == "asesorias_quirurgicas" else mock_turnos

        pendientes = get_asesorias_confirmadas_pendientes()
        assert len(pendientes) == 1
        assert pendientes[0]["id"] == "as-prog-1"
        assert pendientes[0]["fecha_sugerida"] == "2026-12-05"
