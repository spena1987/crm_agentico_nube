import pytest
from app.services.indicaciones_service import resolver_plantilla_sugerida
from app.services.indicaciones_pdf_service import generar_pdf_indicacion_medica, render_texto_variables


def test_resolver_sugerencia_bonanno_cataratas(monkeypatch):
    """
    Verifica que la Opción C resuelva prioritariamente la plantilla del cirujano
    cuando coincide el apellido con una técnica quirúrgica.
    """
    mock_plantillas = [
        {
            "pimId": 105,
            "pimNombre": "Indicaciones Dr. Bonanno - Cirugía de Cataratas",
            "pimTexto": "Instilar gotas cada 4 horas..."
        }
    ]
    monkeypatch.setattr(
        "app.services.indicaciones_service.geclisa_client.listar_plantillas_indicaciones_geclisa",
        lambda: mock_plantillas
    )
    res = resolver_plantilla_sugerida(
        practica_nombre="Facoemulsificación de Cataratas con LIO",
        medico_nombre="Dr. Leonardo Bonanno"
    )
    assert res["success"] is True
    sug = res["sugerencia"]
    assert sug is not None
    assert "BONANNO" in sug["titulo"].upper() or "CATARATA" in sug["titulo"].upper()


def test_render_variables_dinamicas():
    """Verifica el reemplazo correcto de variables {{paciente}}, {{ojo}}, etc."""
    template = "Paciente: {{paciente}}, Ojo intervenido: {{ojo}}, Cirujano: {{cirujano}}."
    vars_dict = {
        "paciente": "Carlos Tévez",
        "ojo": "Ojo Derecho (OD)",
        "cirujano": "Dr. Parmeggiani"
    }
    resultado = render_texto_variables(template, vars_dict)
    assert "Carlos Tévez" in resultado
    assert "Ojo Derecho (OD)" in resultado
    assert "Dr. Parmeggiani" in resultado


def test_generar_pdf_indicacion_medica_buffer():
    """Verifica que el generador ReportLab produzca un PDF válido no vacío."""
    datos = {
        "paciente_nombre": "Ana Frank",
        "paciente_dni": "12345678",
        "practica_nombre": "Cirugía Refractiva LASIK",
        "ojo": "OI",
        "medico_nombre": "Dra. Gabriela Pagano",
        "medico_matricula": "9988",
        "cuerpo_indicaciones": "Instilar gotas antibióticas según protocolo.",
        "medicamentos": [
            {"droga": "Gatifloxacina", "dosis": "1 gota", "frecuencia": "c/ 3 hs", "duracion": "5 días", "instrucciones": "Agitar"}
        ],
        "cuidados_generales": "Uso de gafas de sol.",
        "pautas_alarma": "Dolor severo."
    }
    pdf_res = generar_pdf_indicacion_medica(datos, guardar_en_disco=False)
    assert pdf_res["pdf_bytes"] is not None
    assert len(pdf_res["pdf_bytes"]) > 1000
    assert pdf_res["pdf_bytes"].startswith(b"%PDF")


def test_resolver_sugerencia_sin_fallback_arbitrario(monkeypatch):
    """
    Verifica que una práctica sin coincidencia ni protocolo
    NO asigne un fallback arbitrario de cataratas, sino que devuelva sugerencia=None y requiere_seleccion_manual=True.
    """
    mock_plantillas = [
        {
            "pimId": 105,
            "pimNombre": "Indicaciones Dr. Bonanno - Cirugía de Cataratas",
            "pimTexto": "Instilar gotas cada 4 horas..."
        }
    ]
    monkeypatch.setattr(
        "app.services.indicaciones_service.geclisa_client.listar_plantillas_indicaciones_geclisa",
        lambda: mock_plantillas
    )
    res = resolver_plantilla_sugerida(
        practica_nombre="Inyeccion Intravitrea Desconocida Procedimiento Raro 999",
        medico_nombre="Dr. Medico Inventado 999"
    )
    assert res["success"] is True
    assert res["sugerencia"] is None
    assert res["requiere_seleccion_manual"] is True


def test_emitir_indicacion_con_texto_override_sin_error_sug_data(monkeypatch):
    """
    Verifica que al emitir una indicación con texto personalizado (texto_override)
    NO ocurra UnboundLocalError por 'sug_data'.
    """
    from unittest.mock import MagicMock
    from app.services.indicaciones_service import emitir_indicaciones_expediente
    import uuid

    fake_id = str(uuid.uuid4())
    mock_sb = MagicMock()
    mock_table = MagicMock()
    mock_select = MagicMock()
    mock_eq = MagicMock()
    mock_limit = MagicMock()

    mock_asesoria = {
        "id": fake_id,
        "paciente_id": "pac-123",
        "practica_nombre": "REFRACTIVA LASER BILATERAL",
        "practica_codigo": "34031",
        "medico_cirujano_id": 10,
        "medico_cirujano_nombre": "BONANNO, PABLO ANTONIO",
        "medico_cirujano_matricula": "12345",
        "pacientes": {
            "id": "pac-123",
            "nombre": "ARRIETA DAVILA, KAREN YEMINA",
            "dni": "35123456",
            "telefono": "",
            "geclisa_ficha_id": 9999
        }
    }

    mock_limit.execute.return_value = MagicMock(data=[mock_asesoria])
    mock_eq.limit.return_value = mock_limit
    mock_select.eq.return_value = mock_eq
    mock_table.select.return_value = mock_select
    mock_table.insert.return_value.execute.return_value = MagicMock(data=[{"id": "emi-1"}])
    mock_table.update.return_value.eq.return_value.execute.return_value = MagicMock(data=[{"id": fake_id}])
    mock_sb.table.return_value = mock_table

    monkeypatch.setattr("app.services.indicaciones_service.supabase", mock_sb)
    monkeypatch.setattr(
        "app.services.indicaciones_service.generar_pdf_indicacion_medica",
        lambda *args, **kwargs: {"url": "/api/pdf/1", "file_path": "/tmp/1.pdf", "emision_id": "emi-1"}
    )
    monkeypatch.setattr(
        "app.services.indicaciones_service.geclisa_client.emitir_indicacion_medica_geclisa",
        lambda *args, **kwargs: {"success": True, "im_id": 777}
    )

    resultado = emitir_indicaciones_expediente(
        asesoria_id=fake_id,
        enviar_whatsapp=False,
        texto_override="Orden médica para refractiva láser bilateral.",
        tipo_documento="orden_medica"
    )

    assert resultado["success"] is True
    assert resultado["emision_id"] == "emi-1"
    assert resultado["geclisa_im_id"] == 777


def test_append_version_emision_bloqueado_por_prescripcion_electronica(monkeypatch):
    """Si la emisión legacy está vinculada a una prescripción electrónica emitida, debe devolver 409."""
    import uuid
    from types import SimpleNamespace
    from app.services import indicaciones_service as ind_svc

    emision_id = str(uuid.uuid4())

    class _MockQuery:
        def __init__(self, table):
            self.table = table

        def select(self, *args, **kwargs):
            return self

        def eq(self, *args, **kwargs):
            return self

        def neq(self, *args, **kwargs):
            return self

        def limit(self, *args, **kwargs):
            return self

        def execute(self):
            if self.table == "emisiones_indicaciones_geclisa":
                return SimpleNamespace(data=[{"id": emision_id, "version_actual": 1}])
            if self.table == "prescripciones_electronicas":
                return SimpleNamespace(data=[{"id": str(uuid.uuid4()), "estado": "emitida_electronica"}])
            return SimpleNamespace(data=[])

    class _MockSb:
        def table(self, name):
            return _MockQuery(name)

    monkeypatch.setattr(ind_svc, "supabase", _MockSb())

    res = ind_svc._append_version_emision(
        emision_id=emision_id,
        texto_indicaciones="Cambio de colirio",
    )
    assert res["success"] is False
    assert res.get("status_code") == 409
    assert res.get("conflict") is True


def test_generar_pdf_indicacion_medica_fallback_local_banner():
    """El PDF generado con es_fallback_local=True debe advertir que carece de validez electrónica."""
    import io
    from pypdf import PdfReader

    datos = {
        "paciente_nombre": "Ana Frank",
        "paciente_dni": "12345678",
        "practica_nombre": "Cirugía Refractiva LASIK",
        "ojo": "OI",
        "medico_nombre": "Dra. Gabriela Pagano",
        "medico_matricula": "9988",
        "cuerpo_indicaciones": "Instilar gotas antibióticas según protocolo.",
    }
    pdf_res = generar_pdf_indicacion_medica(datos, guardar_en_disco=False, es_fallback_local=True)
    assert pdf_res["pdf_bytes"] is not None
    txt = "\n".join(page.extract_text() or "" for page in PdfReader(io.BytesIO(pdf_res["pdf_bytes"])).pages)
    assert "SIN VALIDACIÓN ELECTRÓNICA" in txt.upper()
    assert "Validado clínicamente" not in txt


def test_generar_pdf_ordenes_medicas_multiples_se_separan_en_hojas():
    """Dos pedidos médicos separados por '---' deben imprimirse en formularios/hojas independientes."""
    import io
    from pypdf import PdfReader

    datos = {
        "paciente_nombre": "CAPRERA, SERGIO ALBERTO",
        "paciente_dni": "17513723",
        "practica_nombre": "COLOCACION INYECCION INTRAVITREA CON AVASTIN",
        "ojo": "OI",
        "medico_nombre": "GRAS, HERNAN",
        "medico_matricula": "7307",
        "tipo_documento": "orden_medica",
        "titulo_documento": "ORDEN MÉDICA DE PROCEDIMIENTO",
        "fecha": "01/12/2026",
        "geclisa_im_id": 605931,
        "geclisa_im_ids": [605931, 605932],
        "cuerpo_indicaciones": (
            "Solicito:\n\nColocación de Inyección intravítrea con Avastin ojo izquierdo\n\n"
            "Diagnóstico:\nDMAE AO\n\n---\n\n"
            "Solicito:\n\nOCT Digital Bilateral\n\nDiagnóstico:\nDegeneración Macular"
        ),
    }
    pdf_res = generar_pdf_indicacion_medica(datos, guardar_en_disco=False)
    pages = PdfReader(io.BytesIO(pdf_res["pdf_bytes"])).pages
    assert len(pages) == 2

    p1 = pages[0].extract_text() or ""
    p2 = pages[1].extract_text() or ""
    assert "Avastin" in p1
    assert "OCT Digital Bilateral" not in p1
    assert "#605931" in p1

    assert "OCT Digital Bilateral" in p2
    assert "Avastin" not in p2
    assert "#605932" in p2


def test_emitir_indicaciones_desdobla_ordenes_y_envia_fecha_emision_a_geclisa(monkeypatch):
    """
    Al emitir una orden con dos pedidos separados por '---', debe:
    1) Desdoblarlos en 2 emisiones independientes a Geclisa con fecha_str=fecha_db.
    2) Persistir modulos_emitidos_json con ambos geclisa_im_id y generar un PDF de 2 hojas.
    """
    from types import SimpleNamespace
    import uuid
    import app.services.indicaciones_service as ind_svc

    asesoria_id = str(uuid.uuid4())
    paciente_id = str(uuid.uuid4())
    inserted_emisiones = []
    geclisa_calls = []

    class _MockQuery:
        def __init__(self, table):
            self.table = table
            self._op = "select"
            self._payload = None

        def select(self, *args, **kwargs):
            self._op = "select"
            return self

        def eq(self, *args, **kwargs):
            return self

        def limit(self, *args, **kwargs):
            return self

        def insert(self, payload):
            self._op = "insert"
            self._payload = payload
            return self

        def update(self, payload):
            self._op = "update"
            self._payload = payload
            return self

        def execute(self):
            if self.table == "asesorias_quirurgicas" and self._op == "select":
                return SimpleNamespace(data=[{
                    "id": asesoria_id,
                    "paciente_id": paciente_id,
                    "practica_codigo": "34081",
                    "practica_nombre": "COLOCACION INYECCION INTRAVITREA CON AVASTIN",
                    "ojo": "OI",
                    "medico_cirujano_id": 945,
                    "medico_cirujano_nombre": "GRAS, HERNAN",
                    "medico_cirujano_matricula": "7307",
                    "cobertura_obra_social": "SANCOR",
                    "pacientes": {
                        "id": paciente_id,
                        "nombre": "CAPRERA, SERGIO ALBERTO",
                        "dni": "017513723",
                        "geclisa_ficha_id": 318623,
                        "telefono": "",
                    },
                }])
            if self.table == "emisiones_indicaciones_geclisa" and self._op == "insert":
                inserted_emisiones.append(self._payload)
                return SimpleNamespace(data=[self._payload])
            return SimpleNamespace(data=[{}])

    class _MockSb:
        def table(self, name):
            return _MockQuery(name)

    monkeypatch.setattr(ind_svc, "supabase", _MockSb())
    monkeypatch.setattr(ind_svc, "_resolver_baseline_servidor", lambda **kwargs: ([], None, "mock"))

    ids_seq = iter([605931, 605932])

    def _mock_emitir_geclisa(**kwargs):
        geclisa_calls.append(kwargs)
        return {"success": True, "im_id": next(ids_seq)}

    monkeypatch.setattr(ind_svc.geclisa_client, "emitir_indicacion_medica_geclisa", _mock_emitir_geclisa)

    res = ind_svc.emitir_indicaciones_expediente(
        asesoria_id=asesoria_id,
        enviar_whatsapp=False,
        tipo_documento="orden_medica",
        fecha_emision="2026-12-01",
        texto_override=(
            "Solicito:\nColocación de Inyección intravítrea con Avastin ojo izquierdo\n\n"
            "---\n\n"
            "Solicito:\nOCT Digital Bilateral"
        ),
    )

    assert res["success"] is True
    assert res["geclisa_im_ids"] == [605931, 605932]
    assert len(geclisa_calls) == 2
    assert all(c["fecha_str"] == "2026-12-01" for c in geclisa_calls)
    assert len(inserted_emisiones) == 1
    mods = inserted_emisiones[0]["modulos_emitidos_json"]
    assert len(mods) == 2
    assert mods[0]["geclisa_im_id"] == 605931
    assert mods[1]["geclisa_im_id"] == 605932
