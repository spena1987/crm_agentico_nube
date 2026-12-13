import sys
import types
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from fastapi import HTTPException

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# Stub minimal modules if needed before importing services
from app.services import historia_oftalmo_service as svc_mod
from app.services.indicaciones_pdf_service import generar_pdf_pedidos_estudios_a5


class _FakeQuery:
    def __init__(self, rows):
        self._rows = list(rows)
        self._filters = []
        self._is_filters = []
        self._in_filters = []

    def select(self, *_args, **_kwargs):
        return self

    def eq(self, col, val):
        self._filters.append((col, val))
        return self

    def is_(self, col, val):
        self._is_filters.append((col, val))
        return self

    def in_(self, col, vals):
        self._in_filters.append((col, set(str(v) for v in vals)))
        return self

    def order(self, *_args, **_kwargs):
        return self

    def limit(self, n):
        self._limit = n
        return self

    def execute(self):
        out = []
        for r in self._rows:
            ok = True
            for c, v in self._filters:
                if str(r.get(c)) != str(v):
                    ok = False
                    break
            if ok:
                for c, v in self._is_filters:
                    if v == "null" and r.get(c) is not None:
                        ok = False
                        break
            if ok:
                for c, vs in self._in_filters:
                    if str(r.get(c)) not in vs:
                        ok = False
                        break
            if ok:
                out.append(dict(r))
        return types.SimpleNamespace(data=out)


class _FakeSupabase:
    def __init__(self, tables):
        self.tables = tables

    def table(self, name):
        return _FakeQuery(self.tables.get(name, []))


def test_resolve_effective_packs_matrix(monkeypatch):
    maestro = [
        {"id": "e1", "nombre": "OCT", "texto_default": "Txt OCT", "orden": 1, "activo": True},
        {"id": "e2", "nombre": "Inactivo", "texto_default": "", "orden": 2, "activo": False},
    ]
    packs = [
        {"id": "pg", "prestador_usuario_id": None, "nombre": "Pack General", "orden": 1, "activo": True},
        {"id": "pt", "prestador_usuario_id": "titular-1", "nombre": "Pack Titular", "orden": 1, "activo": True},
        {"id": "pi", "prestador_usuario_id": "colab-inact", "nombre": "Pack Inactivo", "orden": 1, "activo": False},
    ]
    pack_items = [
        {"pack_id": "pg", "estudio_id": "e1", "orden": 1},
        {"pack_id": "pt", "estudio_id": "e1", "orden": 1},
        {"pack_id": "pt", "estudio_id": "e2", "orden": 2},
    ]
    usuarios = [
        {"id": "colab-hereda", "medico_titular_id": "titular-1", "hereda_packs_titular": True},
        {"id": "colab-optout", "medico_titular_id": "titular-1", "hereda_packs_titular": False},
        {"id": "colab-inact", "medico_titular_id": "titular-1", "hereda_packs_titular": False},
        {"id": "sin-titular", "medico_titular_id": None, "hereda_packs_titular": True},
    ]
    fake_sb = _FakeSupabase({
        "hce_estudios_maestro": maestro,
        "hce_estudios_packs": packs,
        "hce_estudios_pack_items": pack_items,
        "usuarios_perfil": usuarios,
    })
    monkeypatch.setattr(svc_mod, "supabase", fake_sb)

    # 1. Hereda del titular y filtra estudio inactivo e2
    res_hereda = svc_mod.HistoriaOftalmoService.get_estudios_config_efectivos("colab-hereda")
    assert res_hereda["origen_packs"] == "titular"
    assert len(res_hereda["packs_efectivos"]) == 1
    assert res_hereda["packs_efectivos"][0]["nombre"] == "Pack Titular"
    assert res_hereda["packs_efectivos"][0]["estudios_ids"] == ["e1"]

    # 2. Opt-out explícito con 0 filas propias y titular asignado -> []
    res_optout = svc_mod.HistoriaOftalmoService.get_estudios_config_efectivos("colab-optout")
    assert res_optout["origen_packs"] == "propios_vacio"
    assert res_optout["packs_efectivos"] == []

    # 3. Propios todos desactivados -> [] (no cae a generales)
    res_inact = svc_mod.HistoriaOftalmoService.get_estudios_config_efectivos("colab-inact")
    assert res_inact["origen_packs"] == "propios"
    assert res_inact["packs_efectivos"] == []

    # 4. Sin titular y sin propios -> fallback a packs generales
    res_gen = svc_mod.HistoriaOftalmoService.get_estudios_config_efectivos("sin-titular")
    assert res_gen["origen_packs"] == "generales"
    assert len(res_gen["packs_efectivos"]) == 1
    assert res_gen["packs_efectivos"][0]["nombre"] == "Pack General"


def test_strict_admin_blocks_non_admin(monkeypatch):
    from app import main as main_mod
    monkeypatch.setattr(svc_mod.HistoriaOftalmoService, "_is_strict_admin", staticmethod(lambda uid: False))
    with pytest.raises(HTTPException) as exc:
        main_mod._require_strict_admin({"user_id": "medico-1"})
    assert exc.value.status_code == 403


def test_generar_pdf_pedidos_estudios_a5_multipage():
    paciente = {
        "nombre": "PEÑA, JUAN SEBASTIAN",
        "dni": "33516799",
        "nro_hc": "242646",
        "obra_social": "SWISS MEDICAL",
        "plan_cobertura": "SMG20",
        "nro_afiliado": "8000061154099",
    }
    pedidos = [
        {
            "fecha": "2026-12-13",
            "estudio_nombre": "OCT",
            "ojo": "AO",
            "diagnostico": "Glaucoma",
            "texto_estudio": "Evaluación de capa de fibras nerviosas.",
            "observaciones": "Solicito control comparativo.",
        },
        {
            "fecha": "2026-12-13",
            "estudio_nombre": "CVC (campo visual computarizado)",
            "ojo": "OD",
            "diagnostico": "Glaucoma",
            "texto_estudio": "Estrategia 24-2.",
            "observaciones": "Rx manifiesta: OD -1.25",
        },
    ]
    pdf_bytes = generar_pdf_pedidos_estudios_a5(
        paciente=paciente,
        pedidos=pedidos,
        profesional={"nombre": "Dra. Camila Tarifeño", "matricula": "3344"},
    )
    assert isinstance(pdf_bytes, (bytes, bytearray))
    assert pdf_bytes.startswith(b"%PDF-")
    # 2 pages -> ReportLab emits /Count 2
    assert b"/Count 2" in pdf_bytes


def test_enviar_lote_estudios_whatsapp_import_and_template_fallback(monkeypatch):
    import asyncio
    from app import db as db_mod
    from app import whatsapp as wa_mod
    from app.services.whatsapp_cloud import client as wa_client_mod

    monkeypatch.setattr(
        svc_mod.HistoriaOftalmoService,
        "generar_pdf_lote_estudios",
        staticmethod(lambda lote_id: (
            b"%PDF-1.4 test",
            "orden_estudios_1234.pdf",
            [{"id": "p1", "fecha": "2026-12-13", "estudio_nombre": "OCT", "ojo": "AO"}],
            {"id": "pac-1", "nombre": "Juan Perez", "telefono": "5492614000000"},
            {"nombre": "Dra. Test", "matricula": "1234"},
        )),
    )
    monkeypatch.setattr(svc_mod, "supabase", _FakeSupabase({"pedidos_estudios_oftalmo": []}))
    # Add update() support on _FakeQuery for this test
    _FakeQuery.update = lambda self, *_a, **_kw: self

    monkeypatch.setattr(db_mod, "check_patient_24h_window", lambda tel: {"is_open": False})
    monkeypatch.setattr(db_mod, "get_or_create_conversacion", lambda pid: "conv-1")
    monkeypatch.setattr(db_mod, "guardar_mensaje", lambda **kw: None)
    monkeypatch.setattr(wa_client_mod, "get_whatsapp_estudios_credentials", lambda: ("phone-id-1", "token-1"))

    called_templates = []

    class _FakeWaClient:
        def __init__(self, **kw):
            pass

        async def upload_media_bytes(self, *a, **kw):
            return "media-123"

        async def send_template(self, to_phone, template_name, language_code, components):
            called_templates.append((template_name, len(components)))
            if template_name == "entrega_estudio_oftalmologico_pdf":
                raise RuntimeError("132001 Template name does not exist")
            return {"wamid": "wamid-fallback-1"}

        async def close(self):
            pass

    monkeypatch.setattr(wa_client_mod, "WhatsAppCloudClient", _FakeWaClient)
    monkeypatch.setattr(wa_mod.whatsapp_manager, "_safe_run_async", lambda coro: asyncio.run(coro))

    res = svc_mod.HistoriaOftalmoService.enviar_lote_estudios_whatsapp("lote-1234")
    assert res["success"] is True
    assert res["mode"] == "template:comunicacion_asistencial_paciente_v1"
    assert called_templates[0][0] == "entrega_estudio_oftalmologico_pdf"
    assert called_templates[1][0] == "comunicacion_asistencial_paciente_v1"


def test_sincronizar_lote_estudios_geclisa_crea_uno_por_estudio(monkeypatch):
    from app.services import geclisa_client as gc_mod

    rows = [
        {"id": "r1", "lote_id": "lote-g1", "paciente_id": "pac-1", "estudio_nombre": "OCT", "ojo": "AO", "diagnostico": "Glaucoma", "texto_estudio": "Detalle OCT", "observaciones": "Obs 1", "geclisa_im_id": None},
        {"id": "r2", "lote_id": "lote-g1", "paciente_id": "pac-1", "estudio_nombre": "CVC", "ojo": "OD", "diagnostico": "Glaucoma", "texto_estudio": "", "observaciones": "", "geclisa_im_id": 999},
    ]
    monkeypatch.setattr(
        svc_mod.HistoriaOftalmoService,
        "_fetch_lote_y_paciente",
        staticmethod(lambda lid: (rows, {"id": "pac-1", "geclisa_ficha_id": 242646, "obra_social": "SWISS MEDICAL"})),
    )
    monkeypatch.setattr(
        svc_mod.HistoriaOftalmoService,
        "_resolve_profesional_perfil",
        staticmethod(lambda uid: {"nombre": "Dra. Camila", "geclisa_pre_id": 77}),
    )
    monkeypatch.setattr(svc_mod, "supabase", _FakeSupabase({"pedidos_estudios_oftalmo": rows}))
    _FakeQuery.update = lambda self, *_a, **_kw: self

    calls = []

    def _fake_emitir(**kwargs):
        calls.append(kwargs)
        return {"success": True, "im_id": 5001}

    monkeypatch.setattr(gc_mod.geclisa_client, "emitir_indicacion_medica_geclisa", _fake_emitir)

    res = svc_mod.HistoriaOftalmoService.sincronizar_lote_estudios_geclisa("lote-g1", user_payload={"user_id": "u1"})
    assert res["success"] is True
    # r2 already had geclisa_im_id=999 so only r1 is emitted (idempotent)
    assert len(calls) == 1
    assert calls[0]["ficha_id"] == 242646
    assert calls[0]["pre_id"] == 77
    assert "SOLICITUD DE ESTUDIO: OCT" in calls[0]["texto_indicacion"]
    assert "Ojo: Ambos ojos" in calls[0]["texto_indicacion"]
    assert res["rows"][0]["geclisa_im_id"] == 5001
    assert res["rows"][1]["geclisa_im_id"] == 999
