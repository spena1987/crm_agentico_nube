import sys
import os
import pytest

BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from app.services import gs1_lio_validator as validator


def test_validar_gtin_14_mod10_rayone_valido():
    ok, norm, motivo, sug = validator.validar_gtin_14_mod10("05029867006203")
    assert ok is True
    assert norm == "05029867006203"
    assert motivo is None
    assert sug is None


def test_validar_gtin_14_mod10_rayone_15_digitos_sugiere_cero_medio():
    ok, norm, motivo, sug = validator.validar_gtin_14_mod10("050298670006203")
    assert ok is False
    assert norm is None
    assert motivo == "LONGITUD_INVALIDA"
    assert sug == "05029867006203"


def test_validar_gtin_14_mod10_check_digit_invalido():
    ok, norm, motivo, sug = validator.validar_gtin_14_mod10("05029867006204")
    assert ok is False
    assert norm is None
    assert motivo == "CHECK_DIGIT_INVALIDO"
    assert sug is None


def test_validar_gtin_14_mod10_no_numerico_y_vacio():
    ok1, _, m1, _ = validator.validar_gtin_14_mod10("ABC123")
    assert ok1 is False and m1 == "NO_NUMERICO"

    ok2, _, m2, _ = validator.validar_gtin_14_mod10("   ")
    assert ok2 is False and m2 == "VACIO"


def test_parse_gs1_rayone_barra_1_parentesis_con_espacios():
    res = validator.parse_gs1_string("(01) 0 5029867 00620 3")
    assert res["gtin_14"] == "05029867006203"
    assert res["gtin_valido"] is True
    assert res["tipo_fragmento"] == "SOLO_GTIN"
    assert res["es_valido"] is True


def test_parse_gs1_rayone_barra_2_parentesis():
    res = validator.parse_gs1_string("(21) 05630085661 (17) 310524")
    assert res["serie"] == "05630085661"
    assert res["vencimiento"] == "2031-05-24"
    assert res["vencimiento_origen"] == "GS1_DIRECTO"
    assert res["tipo_fragmento"] == "SOLO_TRACKING"
    assert res["es_valido"] is True


def test_parse_gs1_rayone_barra_2_stream_sin_fnc1_marca_inferido():
    res = validator.parse_gs1_string("210563008566117310524")
    assert res["serie"] == "05630085661"
    assert res["vencimiento"] == "2031-05-24"
    assert res["vencimiento_origen"] == "INFERIDO_SIN_FNC1"
    assert res["tipo_fragmento"] == "SOLO_TRACKING"


def test_parse_gs1_fragmento_lote_y_vencimiento():
    res = validator.parse_gs1_string("(10) LOT9988 (17) 301231")
    assert res["lote"] == "LOT9988"
    assert res["vencimiento"] == "2030-12-31"
    assert res["vencimiento_origen"] == "GS1_DIRECTO"
    assert res["tipo_fragmento"] == "SOLO_TRACKING"
    assert res["es_valido"] is True


def test_buscar_info_lio_no_cae_al_fallback_si_descartado(monkeypatch):
    class _FakeResp:
        def __init__(self, data):
            self.data = data

    class _FakeQuery:
        def __init__(self, table):
            self.table = table

        def select(self, *_a, **_k):
            return self

        def or_(self, *_a, **_k):
            return self

        def limit(self, *_a, **_k):
            return self

        def execute(self):
            if self.table == "catalogo_maestro_gtin":
                return _FakeResp([{
                    "id": "cat-1",
                    "gtin_14": "05029867006203",
                    "marca": "Rayner",
                    "nombre_producto": "RayOne EMV",
                    "estado_validacion": "DESCARTADO",
                    "activo": True,
                }])
            raise AssertionError(f"No debería consultar tabla fallback {self.table}")

    class _FakeSupabase:
        def table(self, name):
            return _FakeQuery(name)

    monkeypatch.setattr("app.db.supabase", _FakeSupabase())
    monkeypatch.setattr(
        validator.alcon_catalog_service,
        "buscar_por_gtin",
        lambda _g: (_ for _ in ()).throw(AssertionError("No debe caer a alcon_catalog_service")),
    )

    info = validator.buscar_info_lio_por_gtin("05029867006203")
    assert info is not None
    assert info["estado_validacion"] == "DESCARTADO"
    assert info["bloqueado"] is True
    assert info["origen"] == "catalogo_maestro_gtin"


def test_validar_blister_sin_vencimiento_retorna_vencimiento_no_leido(monkeypatch):
    monkeypatch.setattr(
        validator,
        "buscar_info_lio_por_gtin",
        lambda _g: {
            "gtin_14": "05029867006203",
            "marca": "Rayner",
            "modelo": "RayOne EMV",
            "nombre_producto": "RayOne EMV RAO200E",
            "dioptria": 22.5,
            "es_torico": False,
            "torico_valor": None,
            "constante_a": 118.6,
            "estado_validacion": "VALIDO",
            "bloqueado": False,
            "origen": "catalogo_maestro_gtin",
        },
    )
    monkeypatch.setattr(validator, "verificar_serie_duplicada_quirofano", lambda *a, **k: False)

    turno = {
        "id": "t-1",
        "lente_tipo": "RayOne EMV",
        "lente_dioptria": "+22.50 D",
        "es_torico": False,
        "ojo": "OD",
    }
    datos_gs1 = {
        "gtin_14": "05029867006203",
        "lote": "056300856",
        "serie": "61",
        "vencimiento": None,
        "vencimiento_origen": None,
        "esta_vencido": False,
    }
    res = validator.validar_lente_blister_contra_turno(turno, datos_gs1)
    assert res["estado_validacion"] == "VENCIMIENTO_NO_LEIDO"
    assert res["coincide"] is False
    assert res["requiere_confirmacion_manual"] is True


def test_validar_blister_inferido_sin_fnc1_exige_confirmacion(monkeypatch):
    monkeypatch.setattr(
        validator,
        "buscar_info_lio_por_gtin",
        lambda _g: {
            "gtin_14": "05029867006203",
            "marca": "Rayner",
            "modelo": "RayOne EMV",
            "nombre_producto": "RayOne EMV RAO200E",
            "dioptria": 22.5,
            "es_torico": False,
            "torico_valor": None,
            "constante_a": 118.6,
            "estado_validacion": "VALIDO",
            "bloqueado": False,
            "origen": "catalogo_maestro_gtin",
        },
    )
    monkeypatch.setattr(validator, "verificar_serie_duplicada_quirofano", lambda *a, **k: False)

    turno = {
        "id": "t-1",
        "lente_tipo": "RayOne EMV",
        "lente_dioptria": "+22.50 D",
        "es_torico": False,
        "ojo": "OD",
    }
    datos_gs1 = {
        "gtin_14": "05029867006203",
        "serie": "05630085661",
        "vencimiento": "2031-05-24",
        "vencimiento_origen": "INFERIDO_SIN_FNC1",
        "esta_vencido": False,
    }
    res = validator.validar_lente_blister_contra_turno(turno, datos_gs1)
    assert res["estado_validacion"] == "INFERIDO_SIN_FNC1"
    assert res["coincide"] is False
    assert res["requiere_confirmacion_manual"] is True


def test_circuit_scope_aislado_en_geclisa_client():
    import time
    from app.services.geclisa_client import GeclisaClient

    cli = GeclisaClient()
    cli._reset_circuit("default")
    cli._reset_circuit("catalog_sync")
    cli._set_circuit_open(time.time() + 30.0, circuit_scope="catalog_sync")

    assert cli._is_circuit_open("catalog_sync") is True
    assert cli._is_circuit_open("default") is False

    cli._reset_circuit("catalog_sync")
    assert cli._is_circuit_open("catalog_sync") is False


def test_preview_importacion_geclisa_clasifica_y_respeta_descartado(monkeypatch):
    from app import db as db_mod

    monkeypatch.setattr(
        db_mod,
        "_cargar_catalogo_indexado",
        lambda: (
            {
                200: {
                    "id": "loc-desc",
                    "gtin_14": None,
                    "codigo_raw": "99999",
                    "geclisa_ele_id": 200,
                    "geclisa_te_id": 12,
                    "estado_validacion": "DESCARTADO",
                    "marca": "Rayner",
                    "familia_nombre": None,
                    "dioptria": None,
                }
            },
            {},
        ),
    )

    elementos = [
        {"eleId": 100, "eleCod": "050298670006203", "eleNombre": "RayOne EMV +22.50"},
        {"eleId": 101, "eleCod": "05029867006203", "eleNombre": "RayOne EMV +22.50 OK"},
        {"eleId": 200, "eleCod": "99999", "eleNombre": "RayOne EMV Nombre Cambiado"},
    ]
    prev = db_mod.previsualizar_importacion_geclisa_catalogo_maestro(te_id=12, elementos_geclisa=elementos)
    by_id = {it["ele_id"]: it for it in prev["items"]}

    assert by_id[100]["clasificacion"] == "NUEVO_CODIGO_INVALIDO"
    assert by_id[100]["sugerencia_gtin"] == "05029867006203"
    assert by_id[101]["clasificacion"] == "NUEVO_PENDIENTE_DATOS"
    assert by_id[200]["clasificacion"] == "DESCARTADO_IGNORADO"
