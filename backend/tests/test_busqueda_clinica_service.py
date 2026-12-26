import os
import sys
from unittest.mock import MagicMock, patch

import pytest
import requests

BACKEND_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if BACKEND_ROOT not in sys.path:
    sys.path.insert(0, BACKEND_ROOT)

from app.services import busqueda_clinica_service as bcs
from app.services.geclisa_client import GeclisaBulkheadFull, GeclisaClient


class FakeSupabaseQuery:
    def __init__(self, rows):
        self._rows = rows
        self.calls = []

    def select(self, cols):
        self.calls.append(("select", cols))
        return self

    def eq(self, col, val):
        self.calls.append(("eq", col, val))
        return self

    def or_(self, expr):
        self.calls.append(("or_", expr))
        return self

    def ilike(self, col, pattern):
        self.calls.append(("ilike", col, pattern))
        return self

    def order(self, col, desc=False):
        self.calls.append(("order", col, desc))
        return self

    def limit(self, n):
        self.calls.append(("limit", n))
        return self

    def execute(self):
        return MagicMock(data=list(self._rows))


class FakeSupabase:
    def __init__(self, rows):
        self.query = FakeSupabaseQuery(rows)

    def table(self, name):
        assert name == "pacientes"
        return self.query


def test_normalizar_termino_comas_dni_y_modos():
    t_coma = bcs.normalizar_termino("  PEÑA,   JUAN  ")
    assert t_coma["normalized_text"] == "PEÑA JUAN"
    assert t_coma["modo"] == "completo"
    assert t_coma["is_numeric"] is False
    assert t_coma["tokens"] == ["PEÑA", "JUAN"]

    t_dni = bcs.normalizar_termino("33.516.799")
    assert t_dni["is_numeric"] is True
    assert t_dni["digits"] == "33516799"
    assert t_dni["modo"] == "completo"

    t_corto_txt = bcs.normalizar_termino("GON")
    assert t_corto_txt["modo"] == "muy_corto"

    t_corto_hc = bcs.normalizar_termino("421")
    assert t_corto_hc["is_numeric"] is True
    assert t_corto_hc["modo"] == "hc_exacta"


def test_buscar_en_crm_zeros_guard_y_like_en_nro_hc():
    sb = FakeSupabase([])
    info_zero = bcs.normalizar_termino("0000")
    bcs._buscar_en_crm(sb, info_zero)
    or_clauses = [c[1] for c in sb.query.calls if c[0] == "or_"]
    assert len(or_clauses) == 1
    assert "dni.eq.," not in or_clauses[0]
    assert not or_clauses[0].endswith(",")
    assert "nro_hc.like.0000%" in or_clauses[0]

    sb2 = FakeSupabase([])
    info_dni = bcs.normalizar_termino("33516799")
    bcs._buscar_en_crm(sb2, info_dni)
    or_expr = [c[1] for c in sb2.query.calls if c[0] == "or_"][0]
    assert "dni.eq.33516799" in or_expr
    assert "dni.eq.033516799" in or_expr
    assert "nro_hc.like.33516799%" in or_expr
    assert "geclisa_ficha_id" not in or_expr


def test_modo_muy_corto_no_consulta_crm_ni_geclisa():
    sb = MagicMock()
    gc = MagicMock()
    res = bcs.buscar_pacientes_clinico("PAZ", sb, gc)
    assert res["modo"] == "muy_corto"
    assert res["geclisa_status"] == "skipped"
    assert res["total"] == 0
    assert res["mensaje"]
    sb.table.assert_not_called()
    gc.buscar_paciente_por_nro_hc_exacto.assert_not_called()
    gc.buscar_pacientes_paginado.assert_not_called()


def test_modo_hc_exacta_solo_llama_nro_hc_exacto():
    sb = FakeSupabase([
        {"id": "1", "nombre": "PEREZ, ANA", "dni": "12345678", "nro_hc": "421", "geclisa_ficha_id": 10}
    ])
    gc = MagicMock()
    gc.buscar_paciente_por_nro_hc_exacto.return_value = {
        "status": "ok",
        "items": [],
        "total_items": 0,
        "error": None,
    }
    with patch.object(bcs, "_redis_get_json", return_value=None), patch.object(bcs, "_redis_set_json") as mock_set:
        res = bcs.buscar_pacientes_clinico("421", sb, gc)

    assert res["modo"] == "hc_exacta"
    assert res["geclisa_status"] == "ok"
    assert res["total"] == 1
    gc.buscar_paciente_por_nro_hc_exacto.assert_called_once_with("421")
    gc.buscar_pacientes_paginado.assert_not_called()
    mock_set.assert_called_once()


def test_modo_completo_numerico_secuencial_y_fallo_parcial_no_cachea():
    order = []
    gc = MagicMock()

    def fake_exacto(hc):
        order.append("exacto")
        return {
            "status": "ok",
            "items": [{
                "id": "geclisa_242646",
                "nombre": "PEÑA, JUAN",
                "dni": "33516799",
                "nro_hc": "4212",
                "geclisa_ficha_id": 242646,
                "origen": "geclisa",
                "ya_en_crm": False,
                "requiere_enriquecimiento": True,
            }],
            "total_items": 1,
            "error": None,
        }

    def fake_pag(q, page_size=15):
        order.append("paginado")
        return {"status": "timeout", "items": [], "total_items": 0, "has_more": False, "error": "timeout"}

    gc.buscar_paciente_por_nro_hc_exacto.side_effect = fake_exacto
    gc.buscar_pacientes_paginado.side_effect = fake_pag

    sb = FakeSupabase([])
    with patch.object(bcs, "_redis_get_json", return_value=None), patch.object(bcs, "_redis_set_json") as mock_set:
        res = bcs.buscar_pacientes_clinico("4212", sb, gc)

    assert order == ["exacto", "paginado"]
    assert res["geclisa_status"] == "timeout"
    assert res["geclisa_warning"]
    assert res["total"] == 1
    assert res["resultados"][0]["nro_hc"] == "4212"
    mock_set.assert_not_called()


def test_dedup_ranking_centinela_y_tope_20():
    crm = [
        {"id": "c1", "nombre": "ZETA, ALAN", "dni": "00000000", "nro_hc": "421200", "geclisa_ficha_id": 100, "origen": "crm"},
        {"id": "c2", "nombre": "ALFA, ANA", "dni": "33516799", "nro_hc": None, "geclisa_ficha_id": 200, "origen": "crm"},
    ]
    geclisa = [
        # Mismo ficha_id que c2 -> se fusiona y completa nro_hc en c2
        {"id": "geclisa_200", "nombre": "ALFA, ANA", "dni": "33516799", "nro_hc": "4212", "geclisa_ficha_id": 200, "origen": "geclisa"},
        # DNI centinela 00000000 distinto ficha_id -> NO debe colapsarse con c1
        {"id": "geclisa_101", "nombre": "OTRO, PAC", "dni": "00000000", "nro_hc": "999999", "geclisa_ficha_id": 101, "origen": "geclisa"},
    ] + [
        {"id": f"geclisa_{300+i}", "nombre": f"PAC {i:02d}", "dni": f"40000{i:03d}", "nro_hc": f"5000{i:02d}", "geclisa_ficha_id": 300 + i, "origen": "geclisa"}
        for i in range(25)
    ]

    info = bcs.normalizar_termino("4212")
    ranked = bcs._deduplicar_y_rankear(crm, geclisa, info)
    assert len(ranked) == 20
    # Match exacto nro_hc (4212) primero (c2 enriquecido con nro_hc)
    assert ranked[0]["id"] == "c2"
    assert ranked[0]["nro_hc"] == "4212"
    # Prefijo nro_hc (421200) antes que el resto
    assert ranked[1]["id"] == "c1"
    # DNI centinela no colapsado
    assert any(it.get("geclisa_ficha_id") == 101 for it in ranked)


def test_geclisa_client_circuit_patient_search_aislado_y_no_llama_get_headers():
    client = GeclisaClient()
    client._circuit_open_until = 0.0
    client._patient_search_circuit_open_until = 9999999999.0

    with patch.object(client, "_get_headers") as mock_headers:
        res_hc = client.buscar_paciente_por_nro_hc_exacto("4212")
        res_pag = client.buscar_pacientes_paginado("PEÑA, JUAN")

    assert res_hc["status"] == "circuit_open"
    assert res_pag["status"] == "circuit_open"
    mock_headers.assert_not_called()
    assert client._is_circuit_open("default") is False


def test_geclisa_client_mapeo_status_excepciones():
    client = GeclisaClient()
    assert client._map_search_exception_status(GeclisaBulkheadFull("full")) == "bulkhead_full"
    assert client._map_search_exception_status(requests.exceptions.ReadTimeout("timeout")) == "timeout"
    assert client._map_search_exception_status(requests.exceptions.ConnectionError("circuit breaker activo")) == "circuit_open"
    assert client._map_search_exception_status(RuntimeError("boom")) == "degraded"


def test_cache_hit_redis_devuelve_from_cache_true():
    sb = FakeSupabase([])
    gc = MagicMock()
    cached_payload = {
        "items": [],
        "total_geclisa": 0,
        "hay_mas_geclisa": False,
        "geclisa_status": "ok",
        "geclisa_warning": None,
        "from_cache": False,
    }
    with patch.object(bcs, "_redis_get_json", return_value=cached_payload):
        res = bcs.buscar_pacientes_clinico("MASCHERONI", sb, gc)

    assert res["from_cache"] is True
    assert res["geclisa_status"] == "ok"
    gc.buscar_pacientes_paginado.assert_not_called()
