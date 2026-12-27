import io
import os
import sys
import uuid
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
import requests
from fastapi import HTTPException
from pypdf import PdfReader
from reportlab.pdfgen import canvas

os.environ.setdefault("SUPABASE_JWT_SECRET", "test-secret-prescripciones-2026")

from app.auth import PhysicianContext, resolve_authenticated_physician
from app.services.geclisa_auth_service import GeclisaAuthError, GeclisaPhysicianSessionManager
from app.services.geclisa_client import GeclisaClient, GeclisaUnauthorizedError
from app.services import prescripciones_service as svc


def _make_sample_pdf_bytes() -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    c.drawString(72, 720, "Documento de prueba Geclisa")
    c.save()
    return buf.getvalue()


def _make_physician_ctx() -> PhysicianContext:
    return PhysicianContext(
        usuario_perfil_id=str(uuid.uuid4()),
        nombre_completo="Dr. Test Oftalmólogo",
        rol_codigo="medico",
        prestador_id=str(uuid.uuid4()),
        geclisa_pre_id=945,
        geclisa_username="drtest",
        id_refeps="REF12345",
        sexo="M",
        esp_id_default=37,
        matricula="12345",
        firma_url="https://demo.supabase.co/storage/v1/object/public/firmas/drtest.png",
    )


class _FakeQuery:
    def __init__(self, table_name: str, store: dict):
        self.table_name = table_name
        self.store = store
        self._filters = []
        self._op = "select"
        self._payload = None

    def select(self, *args, **kwargs):
        self._op = "select"
        return self

    def insert(self, payload):
        self._op = "insert"
        self._payload = dict(payload)
        return self

    def update(self, payload):
        self._op = "update"
        self._payload = dict(payload)
        return self

    def eq(self, col, val):
        self._filters.append((col, "eq", val))
        return self

    def neq(self, col, val):
        self._filters.append((col, "neq", val))
        return self

    def or_(self, expr):
        return self

    def order(self, *args, **kwargs):
        return self

    def limit(self, n):
        return self

    def _matches(self, row):
        for col, op, val in self._filters:
            if op == "eq" and str(row.get(col)) != str(val):
                return False
            if op == "neq" and str(row.get(col)) == str(val):
                return False
        return True

    def execute(self):
        rows = self.store.setdefault(self.table_name, [])
        if self._op == "insert":
            new_row = dict(self._payload)
            new_row.setdefault("id", str(uuid.uuid4()))
            new_row.setdefault("created_at", "2026-12-06T10:00:00Z")
            new_row.setdefault("whatsapp_status", "pendiente")
            rows.append(new_row)
            return SimpleNamespace(data=[dict(new_row)])
        if self._op == "update":
            updated = []
            for r in rows:
                if self._matches(r):
                    r.update(self._payload)
                    updated.append(dict(r))
            return SimpleNamespace(data=updated)
        matched = [dict(r) for r in rows if self._matches(r)]
        return SimpleNamespace(data=matched)


class _FakeStorageBucket:
    def __init__(self, files_store: dict):
        self.files_store = files_store

    def upload(self, path: str, file: bytes, file_options: dict = None):
        self.files_store[path] = file
        return {"Key": path}

    def download(self, path: str):
        return self.files_store.get(path)


class _FakeSupabase:
    def __init__(self, store: dict):
        self.store = store
        self.files_store = {}
        self.storage = SimpleNamespace(from_=lambda b: _FakeStorageBucket(self.files_store))

    def table(self, name: str):
        return _FakeQuery(name, self.store)


# ----------------------------------------------------------------------
# 1. GeclisaPhysicianSessionManager & Identidad Cruzada
# ----------------------------------------------------------------------

def test_session_manager_login_validates_usuario_nom_and_stores_no_password():
    mgr = GeclisaPhysicianSessionManager()
    uid = str(uuid.uuid4())
    pid = str(uuid.uuid4())

    fake_resp = SimpleNamespace(
        status_code=200,
        json=lambda: {"access_token": "jwt-med-123", "expires_in": 2592000},
    )
    with patch("app.services.geclisa_client.geclisa_client._do_request", return_value=fake_resp), \
         patch("app.services.geclisa_client.geclisa_client.obtener_usuario_actual", return_value={"usuarioId": 99, "usuarioNom": "DRTEST"}):
        res = mgr.login(uid, pid, "drtest", "drtest", "super-secret-pass")
        assert res["activa"] is True
        assert res["geclisa_username"] == "DRTEST"
        assert mgr.get_active_token(uid) == "jwt-med-123"
        sess_obj = mgr._sessions[uid]
        assert "super-secret-pass" not in repr(sess_obj)


def test_session_manager_rejects_identity_mismatch_with_403():
    mgr = GeclisaPhysicianSessionManager()
    fake_resp = SimpleNamespace(
        status_code=200,
        json=lambda: {"access_token": "jwt-other", "expires_in": 3600},
    )
    with patch("app.services.geclisa_client.geclisa_client._do_request", return_value=fake_resp), \
         patch("app.services.geclisa_client.geclisa_client.obtener_usuario_actual", return_value={"usuarioId": 55, "usuarioNom": "otropac"}):
        with pytest.raises(GeclisaAuthError) as exc:
            mgr.login("u1", "p1", "drtest", "otropac", "pwd")
        assert exc.value.status_code == 403
        assert mgr.get_active_token("u1") is None


def test_session_manager_invalidate_on_logout_or_401():
    mgr = GeclisaPhysicianSessionManager()
    fake_resp = SimpleNamespace(status_code=200, json=lambda: {"access_token": "tok", "expires_in": 3600})
    with patch("app.services.geclisa_client.geclisa_client._do_request", return_value=fake_resp), \
         patch("app.services.geclisa_client.geclisa_client.obtener_usuario_actual", return_value={"usuarioId": 1, "usuarioNom": "drtest"}):
        mgr.login("u1", "p1", "drtest", "drtest", "pwd")
    assert mgr.get_active_token("u1") == "tok"
    mgr.invalidate_session("u1")
    assert mgr.get_active_token("u1") is None


# ----------------------------------------------------------------------
# 2. GeclisaClient._do_request: allow_retry=False sin IP fallback en ReadTimeout
# ----------------------------------------------------------------------

def test_geclisa_do_request_allow_retry_false_no_retry_and_no_ip_fallback_on_read_timeout():
    client = GeclisaClient()
    client.session = MagicMock()
    client.session.request.side_effect = requests.exceptions.ReadTimeout("read timed out")

    with pytest.raises(requests.exceptions.ReadTimeout):
        client._do_request(
            "POST",
            "http://apigeclisa.centrovision.com.ar:88/api/Recetas",
            json={"test": 1},
            timeout=15,
            allow_retry=False,
        )

    assert client.session.request.call_count == 1
    assert client._circuit_open_until == 0.0


def test_geclisa_crear_receta_raises_unauthorized_on_401():
    client = GeclisaClient()
    with patch.object(client, "_do_request", return_value=SimpleNamespace(status_code=401, text="Unauthorized")):
        with pytest.raises(GeclisaUnauthorizedError):
            client.crear_receta({"fichaId": 1}, token="expired-tok")


# ----------------------------------------------------------------------
# 3. RBAC: resolve_authenticated_physician bloquea admin sin prestador
# ----------------------------------------------------------------------

def test_resolve_authenticated_physician_blocks_admin_without_prestador():
    uid = str(uuid.uuid4())
    rol_id = str(uuid.uuid4())
    fake_sb = _FakeSupabase(
        {
            "usuarios_perfil": [{"id": uid, "nombre_completo": "Admin", "activo": True, "rol_id": rol_id, "roles": {"codigo": "admin"}}],
            "rol_permisos": [{"rol_id": rol_id, "modulo_codigo": "prescripciones", "accion": "firmar_emitir", "permitido": True}],
            "prestadores": [],
        }
    )
    req = SimpleNamespace(state=SimpleNamespace(user={"sub": uid, "role": "authenticated"}))
    with patch("app.db.supabase", fake_sb):
        with pytest.raises(HTTPException) as exc:
            resolve_authenticated_physician(req)
        assert exc.value.status_code == 403


# ----------------------------------------------------------------------
# 4. Estampado de banner fallback sobre PDF
# ----------------------------------------------------------------------

def test_estampar_banner_fallback_pdf_produces_valid_pdf():
    raw_pdf = _make_sample_pdf_bytes()
    stamped = svc.estampar_banner_fallback_pdf(raw_pdf)
    assert stamped and len(stamped) > len(raw_pdf) * 0.5
    reader = PdfReader(io.BytesIO(stamped))
    assert len(reader.pages) == 1
    extracted = reader.pages[0].extract_text() or ""
    assert "SIN VALIDEZ" in extracted.upper()


# ----------------------------------------------------------------------
# 5. Idempotencia, ReadTimeout reconciliation, Paso 1/2 y Anulación
# ----------------------------------------------------------------------

def test_emitir_directo_idempotency_replay_does_not_reemit():
    phys = _make_physician_ctx()
    pac_id = str(uuid.uuid4())
    idem_key = str(uuid.uuid4())
    fake_sb = _FakeSupabase(
        {
            "pacientes": [{"id": pac_id, "nombre_completo": "Juan Test", "dni": "33516799", "geclisa_ficha_id": 242646}],
            "prescripciones_electronicas": [
                {
                    "id": str(uuid.uuid4()),
                    "tipo": "receta",
                    "origen": "historia_clinica",
                    "estado": "emitida_electronica",
                    "idempotency_key": idem_key,
                    "version": 2,
                    "paciente_id": pac_id,
                    "prestador_asignado_id": phys.prestador_id,
                    "geclisa_receta_id": 555,
                    "link_electronico": "https://apirecipe.qbitos.com/r/555",
                }
            ],
        }
    )
    with patch.object(svc, "supabase", fake_sb), \
         patch.object(svc.geclisa_client, "crear_receta") as mock_crear:
        res = svc.emitir_directo(
            {
                "tipo": "receta",
                "origen": "historia_clinica",
                "paciente_id": pac_id,
                "idempotency_key": idem_key,
                "detalle_medicamentos": [{"nroreg": 31683, "generico": "tobramicina"}],
                "enviar_whatsapp": False,
            },
            physician=phys,
        )
        assert res["idempotent_replay"] is True
        assert res["prescripcion"]["geclisa_receta_id"] == 555
        mock_crear.assert_not_called()


def test_indicacion_paso1_paso2_isolation_and_fallback_stamp():
    phys = _make_physician_ctx()
    pac_id = str(uuid.uuid4())
    presc_id = str(uuid.uuid4())
    fake_sb = _FakeSupabase(
        {
            "pacientes": [{"id": pac_id, "nombre_completo": "Juan Test", "dni": "33516799", "geclisa_ficha_id": 242646, "sexo": "M"}],
            "prescripciones_electronicas": [
                {
                    "id": presc_id,
                    "tipo": "certificado",
                    "origen": "historia_clinica",
                    "estado": "borrador_pendiente",
                    "idempotency_key": str(uuid.uuid4()),
                    "version": 1,
                    "paciente_id": pac_id,
                    "prestador_asignado_id": phys.prestador_id,
                    "geclisa_ficha_id": 242646,
                    "geclisa_im_id": 888,  # Paso 1 ya persistido
                    "geclisa_pim_id": 55,
                    "texto_indicacion": "Certifico asistencia.",
                    "whatsapp_status": "pendiente",
                }
            ],
        }
    )
    sample_pdf = _make_sample_pdf_bytes()
    with patch.object(svc, "supabase", fake_sb), \
         patch.object(svc.geclisa_physician_session_manager, "get_active_token", return_value="med-tok"), \
         patch.object(svc.geclisa_client, "buscar_candidatos_por_dni", return_value={"exactos_activos": [{"fichaId": 242646, "sexo": "M"}]}), \
         patch.object(svc.geclisa_client, "obtener_cobertura_paciente", return_value={"planes": []}), \
         patch.object(svc.geclisa_client, "emitir_indicacion_medica_geclisa") as mock_p1, \
         patch.object(svc.geclisa_client, "emitir_prescripcion_electronica_indicacion", return_value={"success": False, "status_code": 400, "error": "OS no habilitada"}), \
         patch.object(svc.geclisa_client, "obtener_pdf_indicacion_geclisa", return_value=sample_pdf), \
         patch.object(svc, "get_prescripciones_config", return_value={"electronicas_enabled": True}):
        out = svc.firmar_borrador(presc_id, expected_version=1, enviar_whatsapp=False, physician=phys)
        # No debe duplicar Paso 1 porque geclisa_im_id=888 ya existía
        mock_p1.assert_not_called()
        assert out["prescripcion"]["estado"] == "emitida_fallback_local"
        assert out["prescripcion"]["pdf_storage_path"] is not None
        stored_bytes = fake_sb.files_store[out["prescripcion"]["pdf_storage_path"]]
        txt = (PdfReader(io.BytesIO(stored_bytes)).pages[0].extract_text() or "").upper()
        assert "CONTINGENCIA LOCAL" in txt


def test_receta_read_timeout_reconciles_on_retry():
    phys = _make_physician_ctx()
    pac_id = str(uuid.uuid4())
    presc_id = str(uuid.uuid4())
    fake_sb = _FakeSupabase(
        {
            "pacientes": [{"id": pac_id, "nombre_completo": "Juan Test", "dni": "33516799", "geclisa_ficha_id": 242646}],
            "prescripciones_electronicas": [
                {
                    "id": presc_id,
                    "tipo": "receta",
                    "origen": "historia_clinica",
                    "estado": "error_emision",
                    "idempotency_key": str(uuid.uuid4()),
                    "version": 2,
                    "watermark_ultimo_id": 100,
                    "paciente_id": pac_id,
                    "prestador_asignado_id": phys.prestador_id,
                    "geclisa_ficha_id": 242646,
                    "detalle_medicamentos_json": [{"nroreg": 31683, "generico": "tobramicina"}],
                    "whatsapp_status": "pendiente",
                }
            ],
        }
    )
    sample_pdf = _make_sample_pdf_bytes()
    with patch.object(svc, "supabase", fake_sb), \
         patch.object(svc.geclisa_physician_session_manager, "get_active_token", return_value="med-tok"), \
         patch.object(svc.geclisa_client, "buscar_candidatos_por_dni", return_value={"exactos_activos": [{"fichaId": 242646, "sexo": "M"}]}), \
         patch.object(svc.geclisa_client, "obtener_cobertura_paciente", return_value={"planes": []}), \
         patch.object(svc.geclisa_client, "filtrar_recetas", return_value=[{"recEncaId": 105, "observaciones": f"CRM:{presc_id[:8]}"}]), \
         patch.object(svc.geclisa_client, "crear_receta") as mock_post, \
         patch.object(svc.geclisa_client, "obtener_links_receta", return_value=["https://apirecipe.qbitos.com/r/105"]), \
         patch.object(svc.geclisa_client, "obtener_pdf_receta", return_value=sample_pdf):
        out = svc.firmar_borrador(presc_id, expected_version=2, enviar_whatsapp=False, physician=phys)
        mock_post.assert_not_called()
        assert out["prescripcion"]["estado"] == "emitida_electronica"
        assert out["prescripcion"]["geclisa_receta_id"] == 105


def test_anular_prescripcion_rejected_by_geclisa_keeps_vigente():
    phys = _make_physician_ctx()
    pac_id = str(uuid.uuid4())
    presc_id = str(uuid.uuid4())
    fake_sb = _FakeSupabase(
        {
            "prescripciones_electronicas": [
                {
                    "id": presc_id,
                    "tipo": "receta",
                    "origen": "historia_clinica",
                    "estado": "emitida_electronica",
                    "version": 2,
                    "paciente_id": pac_id,
                    "prestador_asignado_id": phys.prestador_id,
                    "geclisa_receta_id": 777,
                    "pdf_storage_path": "2026/12/x.pdf",
                    "whatsapp_status": "enviado",
                }
            ]
        }
    )
    with patch.object(svc, "supabase", fake_sb), \
         patch.object(svc.geclisa_physician_session_manager, "get_active_token", return_value="med-tok"), \
         patch.object(svc.geclisa_client, "validar_permiso_receta", return_value={"status_code": 200, "data": {"puedeEliminar": False}}):
        with pytest.raises(HTTPException) as exc:
            svc.anular_prescripcion(presc_id, expected_version=2, motivo="Error dosis", notificar_whatsapp=True, physician=phys)
        assert exc.value.status_code == 409
        assert fake_sb.store["prescripciones_electronicas"][0]["estado"] == "emitida_electronica"


def test_anular_prescripcion_preserves_storage_pdf_and_marks_anulada():
    phys = _make_physician_ctx()
    pac_id = str(uuid.uuid4())
    presc_id = str(uuid.uuid4())
    fake_sb = _FakeSupabase(
        {
            "prescripciones_electronicas": [
                {
                    "id": presc_id,
                    "tipo": "receta",
                    "origen": "historia_clinica",
                    "estado": "emitida_electronica",
                    "version": 2,
                    "paciente_id": pac_id,
                    "prestador_asignado_id": phys.prestador_id,
                    "geclisa_receta_id": 777,
                    "pdf_storage_path": "2026/12/x.pdf",
                    "whatsapp_status": "enviado",
                }
            ]
        }
    )
    with patch.object(svc, "supabase", fake_sb), \
         patch.object(svc.geclisa_physician_session_manager, "get_active_token", return_value="med-tok"), \
         patch.object(svc.geclisa_client, "validar_permiso_receta", return_value={"status_code": 200, "data": {"puedeEliminar": True}}), \
         patch.object(svc.geclisa_client, "anular_receta", return_value={"success": True, "status_code": 200}), \
         patch.object(svc.geclisa_client, "anular_receta_recipe", return_value={"success": True, "status_code": 200}) as mock_anular_recipe, \
         patch.object(svc, "_despachar_aviso_anulacion_whatsapp", return_value={"success": True, "wamid": "wamid.1"}) as mock_wa:
        res = svc.anular_prescripcion(presc_id, expected_version=2, motivo="Cambio esquema", notificar_whatsapp=True, physician=phys)
        assert res["prescripcion"]["estado"] == "anulada"
        assert res["prescripcion"]["pdf_storage_path"] == "2026/12/x.pdf"
        mock_anular_recipe.assert_called_once_with(777, token="med-tok")
        mock_wa.assert_called_once()


def test_crear_borrador_quirofano_proyecta_estado():
    phys = _make_physician_ctx()
    pac_id = str(uuid.uuid4())
    turno_id = str(uuid.uuid4())
    fake_sb = _FakeSupabase(
        {
            "pacientes": [{"id": pac_id, "nombre_completo": "Juan Test", "dni": "33516799", "geclisa_ficha_id": 242646}],
            "turnos_quirofano": [{"id": turno_id, "paciente_id": pac_id}],
        }
    )
    with patch.object(svc, "supabase", fake_sb), \
         patch.object(svc, "_resolver_paciente_y_cobertura", return_value={
             "paciente": {"id": pac_id, "obra_social": "MEDICUS"},
             "ficha_id": 242646,
             "selected_plan": {"plan_id": 39, "obra_social": "MEDICUS", "nro_afiliado": "999"},
         }):
        created = svc.crear_borrador(
            {
                "tipo": "indicacion",
                "origen": "quirofano",
                "paciente_id": pac_id,
                "turno_quirofano_id": turno_id,
                "prestador_asignado_id": phys.prestador_id,
                "titulo_documento": "INDICACIONES POSTQX",
                "texto_indicacion": "Instilar tobramicina 1 gota cada 4 hs.",
            },
            creador_id=str(uuid.uuid4()),
        )
        assert created["estado"] == "borrador_pendiente"
        assert created["origen"] == "quirofano"
        assert fake_sb.store["turnos_quirofano"][0]["indicaciones_postqx_prescripcion_id"] == created["id"]


def test_actualizar_borrador_reasigna_y_rechaza_version_desactualizada():
    phys_orig = str(uuid.uuid4())
    phys_new = str(uuid.uuid4())
    presc_id = str(uuid.uuid4())
    fake_sb = _FakeSupabase(
        {
            "prescripciones_electronicas": [
                {
                    "id": presc_id,
                    "tipo": "indicacion",
                    "origen": "asesoramiento",
                    "estado": "borrador_pendiente",
                    "version": 1,
                    "paciente_id": str(uuid.uuid4()),
                    "prestador_asignado_id": phys_orig,
                    "texto_indicacion": "Reposo 48 hs.",
                }
            ]
        }
    )
    with patch.object(svc, "supabase", fake_sb):
        updated = svc.actualizar_borrador(
            presc_id,
            {"expected_version": 1, "prestador_asignado_id": phys_new},
            actor_id=str(uuid.uuid4()),
        )
        assert updated["version"] == 2
        assert updated["prestador_asignado_id"] == phys_new
        assert updated["prestador_original_id"] == phys_orig

        with pytest.raises(HTTPException) as exc:
            svc.actualizar_borrador(
                presc_id,
                {"expected_version": 1, "texto_indicacion": "Texto viejo"},
                actor_id=str(uuid.uuid4()),
            )
        assert exc.value.status_code == 409


def test_firmar_borrador_reasignado_requiere_confirmacion():
    phys = _make_physician_ctx()
    presc_id = str(uuid.uuid4())
    fake_sb = _FakeSupabase(
        {
            "prescripciones_electronicas": [
                {
                    "id": presc_id,
                    "tipo": "indicacion",
                    "origen": "asesoramiento",
                    "estado": "borrador_pendiente",
                    "version": 2,
                    "paciente_id": str(uuid.uuid4()),
                    "prestador_asignado_id": phys.prestador_id,
                    "prestador_original_id": str(uuid.uuid4()),
                    "texto_indicacion": "Reposo 48 hs.",
                }
            ]
        }
    )
    with patch.object(svc, "supabase", fake_sb), \
         patch.object(svc.geclisa_physician_session_manager, "get_active_token", return_value="med-tok"):
        with pytest.raises(HTTPException) as exc:
            svc.firmar_borrador(
                presc_id,
                expected_version=2,
                enviar_whatsapp=False,
                physician=phys,
                confirmado_reasignacion=False,
            )
        assert exc.value.status_code == 409


def test_crear_borrador_consulta_id_inexistente_se_anula_y_existente_se_conserva():
    phys = _make_physician_ctx()
    pac_id = str(uuid.uuid4())
    existing_cid = str(uuid.uuid4())
    missing_cid = str(uuid.uuid4())
    fake_sb = _FakeSupabase(
        {
            "pacientes": [{"id": pac_id, "nombre": "Juan Test", "dni": "33516799"}],
            "consultas_oftalmo": [{"id": existing_cid}],
        }
    )
    with patch.object(svc, "supabase", fake_sb), \
         patch.object(svc, "_resolver_paciente_y_cobertura", return_value={
             "paciente": {"id": pac_id, "obra_social": "SWISS MEDICAL"},
             "ficha_id": 242646,
             "selected_plan": {},
         }):
        created_missing = svc.crear_borrador(
            {
                "tipo": "receta",
                "origen": "historia_clinica",
                "paciente_id": pac_id,
                "consulta_id": missing_cid,
                "prestador_asignado_id": phys.prestador_id,
                "detalle_medicamentos": [{"nroreg": 123, "generico": "ibuprofeno"}],
            },
            creador_id=str(uuid.uuid4()),
        )
        assert created_missing["consulta_id"] is None

        created_existing = svc.crear_borrador(
            {
                "tipo": "receta",
                "origen": "historia_clinica",
                "paciente_id": pac_id,
                "consulta_id": existing_cid,
                "prestador_asignado_id": phys.prestador_id,
                "detalle_medicamentos": [{"nroreg": 123, "generico": "ibuprofeno"}],
            },
            creador_id=str(uuid.uuid4()),
        )
        assert created_existing["consulta_id"] == existing_cid


def test_emitir_receta_envia_mad_id_y_mad_descripcion():
    phys = _make_physician_ctx()
    pac_id = str(uuid.uuid4())
    fake_sb = _FakeSupabase(
        {
            "pacientes": [{"id": pac_id, "nombre": "Juan Test", "dni": "33516799", "geclisa_ficha_id": 242646}],
        }
    )
    sample_pdf = _make_sample_pdf_bytes()
    captured_dto = {}

    def _fake_crear_receta(dto, token=None):
        captured_dto["payload"] = dto
        return {"success": True, "receta_id": 901}

    with patch.object(svc, "supabase", fake_sb), \
         patch.object(svc.geclisa_physician_session_manager, "get_active_token", return_value="med-tok"), \
         patch.object(svc, "_resolver_paciente_y_cobertura", return_value={
             "paciente": {"id": pac_id, "obra_social": "SWISS MEDICAL"},
             "ficha_id": 242646,
             "td_id": 1,
             "dni": "33516799",
             "selected_plan": {"plan_id": 39, "obra_social": "SWISS MEDICAL", "nro_afiliado": "800006"},
         }), \
         patch.object(svc, "_obtener_watermark_receta", return_value=900), \
         patch.object(svc.geclisa_client, "crear_receta", side_effect=_fake_crear_receta), \
         patch.object(svc.geclisa_client, "crear_receta_recipe", return_value={"success": True, "status_code": 200, "data": {}}) as mock_recipe, \
         patch.object(svc.geclisa_client, "obtener_links_receta", return_value=["https://apirecipe.qbitos.com/r/901"]), \
         patch.object(svc.geclisa_client, "obtener_pdf_receta", return_value=sample_pdf):
        out = svc.emitir_directo(
            {
                "tipo": "receta",
                "origen": "historia_clinica",
                "paciente_id": pac_id,
                "idempotency_key": str(uuid.uuid4()),
                "diagnostico": "Migraña",
                "detalle_medicamentos": [
                    {
                        "nroreg": 12345,
                        "generico": "Ibuprofeno",
                        "presentacion": "600 mg",
                        "cant": 1,
                        "dosis": "1 cápsula",
                        "frecuencia": "Cada 8 horas",
                        "madId": 3,
                        "madDescripcion": "5 días",
                    }
                ],
                "enviar_whatsapp": False,
            },
            physician=phys,
        )
        mock_recipe.assert_called_once_with(901, token="med-tok")
        assert out["prescripcion"]["estado"] == "emitida_electronica"
        det = captured_dto["payload"]["detalle"][0]
        assert det["madId"] == 3
        assert det["madDescripcion"] == "5 días"
        assert det["frecuencia"] == "1c/8 hs"
        assert det["forzarNuevoRegistroMedicacionActiva"] is False
        assert svc._normalizar_frecuencia_geclisa("1c/12hs") == "1c/12hs"
        assert svc._normalizar_frecuencia_geclisa("Cada 6 horas") == "1c/6hs"

        out2 = svc.emitir_directo(
            {
                "tipo": "receta",
                "origen": "historia_clinica",
                "paciente_id": pac_id,
                "idempotency_key": str(uuid.uuid4()),
                "diagnostico": "Migraña",
                "detalle_medicamentos": [
                    {
                        "nroreg": 12345,
                        "generico": "Ibuprofeno",
                        "presentacion": "600 mg",
                        "cant": 1,
                        "dosis": "1 cápsula",
                        "frecuencia": "1c/8 hs",
                        "madId": 3,
                        "madDescripcion": "5 días",
                        "forzarNuevoRegistroMedicacionActiva": True,
                    }
                ],
                "enviar_whatsapp": False,
            },
            physician=phys,
        )
        assert out2["prescripcion"]["estado"] == "emitida_electronica"
        assert captured_dto["payload"]["detalle"][0]["forzarNuevoRegistroMedicacionActiva"] is True


def test_emitir_receta_paso2_rechazo_qbi2_guarda_motivo_exacto():
    phys = _make_physician_ctx()
    pac_id = str(uuid.uuid4())
    fake_sb = _FakeSupabase(
        {
            "pacientes": [{"id": pac_id, "nombre": "Juan Test", "dni": "33516799", "geclisa_ficha_id": 242646}],
        }
    )
    sample_pdf = _make_sample_pdf_bytes()
    with patch.object(svc, "supabase", fake_sb), \
         patch.object(svc.geclisa_physician_session_manager, "get_active_token", return_value="med-tok"), \
         patch.object(svc, "_resolver_paciente_y_cobertura", return_value={
             "paciente": {"id": pac_id, "obra_social": "SWISS MEDICAL"},
             "ficha_id": 242646,
             "td_id": 1,
             "dni": "33516799",
             "selected_plan": {"plan_id": 23, "obra_social": "SWISS MEDICAL", "nro_afiliado": "800006"},
         }), \
         patch.object(svc, "_obtener_watermark_receta", return_value=900), \
         patch.object(svc.geclisa_client, "crear_receta", return_value={"success": True, "receta_id": 902}), \
         patch.object(svc.geclisa_client, "crear_receta_recipe", return_value={"success": False, "status_code": 400, "error": "Falta REFEPS del profesional"}), \
         patch.object(svc.geclisa_client, "obtener_links_receta", return_value=[]), \
         patch.object(svc.geclisa_client, "obtener_pdf_receta", return_value=sample_pdf):
        out = svc.emitir_directo(
            {
                "tipo": "receta",
                "origen": "historia_clinica",
                "paciente_id": pac_id,
                "idempotency_key": str(uuid.uuid4()),
                "diagnostico": "Migraña",
                "detalle_medicamentos": [
                    {
                        "nroreg": 12345,
                        "generico": "Ibuprofeno",
                        "presentacion": "600 mg",
                        "cant": 1,
                        "dosis": "1 cápsula",
                        "frecuencia": "1c/8 hs",
                        "madId": 4,
                        "madDescripcion": "7 días",
                    }
                ],
                "enviar_whatsapp": False,
            },
            physician=phys,
        )
        assert out["prescripcion"]["estado"] == "emitida_fallback_local"
        assert "Falta REFEPS del profesional" in (out["prescripcion"]["fallback_motivo"] or "")


def test_crear_borrador_particular_no_hereda_plan_por_defecto():
    phys = _make_physician_ctx()
    pac_id = str(uuid.uuid4())
    fake_sb = _FakeSupabase(
        {
            "pacientes": [{"id": pac_id, "nombre": "Juan Test", "dni": "33516799", "geclisa_ficha_id": 242646}],
        }
    )
    with patch.object(svc, "supabase", fake_sb), \
         patch.object(svc, "_resolver_paciente_y_cobertura", return_value={
             "paciente": {"id": pac_id, "obra_social": "SWISS MEDICAL S.A."},
             "ficha_id": 242646,
             "selected_plan": {"plan_id": 23, "obra_social": "SWISS MEDICAL S.A.", "nro_afiliado": "800061154099011010"},
         }):
        created = svc.crear_borrador(
            {
                "tipo": "receta",
                "origen": "historia_clinica",
                "paciente_id": pac_id,
                "prestador_asignado_id": phys.prestador_id,
                "plan_id": None,
                "os_plan": "PARTICULAR",
                "nro_afiliado": "",
                "detalle_medicamentos": [
                    {
                        "nroreg": 12345,
                        "generico": "Ibuprofeno",
                        "presentacion": "600 mg",
                        "cant": 1,
                        "dosis": "1 cápsula",
                        "frecuencia": "1c/8 hs",
                        "madId": 4,
                        "madDescripcion": "7 días",
                    }
                ],
            },
            creador_id=str(uuid.uuid4()),
        )
        assert created["plan_id"] is None
        assert created["os_plan"] == "PARTICULAR"
        assert created["nro_afiliado"] == ""


def test_despachar_prescripcion_whatsapp_usa_conversacion_id_de_dict():
    pac_id = str(uuid.uuid4())
    presc_id = str(uuid.uuid4())
    conv_uuid = str(uuid.uuid4())
    fake_sb = _FakeSupabase(
        {
            "prescripciones_electronicas": [
                {
                    "id": presc_id,
                    "tipo": "receta",
                    "estado": "emitida_electronica",
                    "paciente_id": pac_id,
                    "link_electronico": "https://prescriptions.qbitos.com/test.pdf",
                    "pacientes": {"id": pac_id, "nombre": "Juan Test", "telefono": "5492614703230"},
                    "prestadores": {"nombre_apellido": "Dra. Susana Mauro"},
                }
            ]
        }
    )
    captured = {}

    class _FakeWaClient:
        def __init__(self, phone_number_id, access_token, line="default"):
            captured["phone_number_id"] = phone_number_id
            captured["line"] = line

        async def upload_media_bytes(self, pdf_bytes, pdf_filename, mime_type="application/pdf"):
            return "media-123"

        async def send_template(self, to_phone, template_name, language_code="es_AR", components=None):
            captured["template_name"] = template_name
            return {"wamid": "wamid.test.1"}

        async def close(self):
            return None

    with patch.object(svc, "supabase", fake_sb), \
         patch.object(svc, "obtener_pdf_bytes", return_value=(b"%PDF-1.4", "receta_test.pdf")), \
         patch.object(svc, "get_or_create_conversacion", return_value={"id": conv_uuid}) as mock_conv, \
         patch.object(svc, "get_prescripciones_config", return_value={"wa_template_valida": "prescripcion_electronica_entrega_v1", "wa_template_fallback": "prescripcion_fallback_local_v1"}), \
         patch.object(svc, "guardar_mensaje") as mock_save_msg, \
         patch("app.services.whatsapp_cloud.client.get_whatsapp_estudios_credentials", return_value=("1414762618382779", "tok-1")), \
         patch("app.services.whatsapp_cloud.client.WhatsAppCloudClient", _FakeWaClient):
        out = svc.despachar_prescripcion_whatsapp(presc_id, telefono_override="5492614703230")
        assert out["success"] is True
        assert out["wamid"] == "wamid.test.1"
        assert captured["phone_number_id"] == "1414762618382779"
        assert captured["line"] == "estudios"
        assert captured["template_name"] == "prescripcion_electronica_entrega_v1"
        mock_conv.assert_called_once_with(pac_id)
        mock_save_msg.assert_called_once()
        assert mock_save_msg.call_args.kwargs["conversacion_id"] == conv_uuid
        assert mock_save_msg.call_args.kwargs["metadata_json"]["line"] == "estudios"
        assert mock_save_msg.call_args.kwargs["metadata_json"]["phone_number_id"] == "1414762618382779"


def test_resolver_pdf_indicacion_prioriza_qbitos_y_fallback_centrovision():
    phys = _make_physician_ctx()
    pac_id = str(uuid.uuid4())
    row = {
        "id": str(uuid.uuid4()),
        "tipo": "indicacion",
        "estado": "emitida_electronica",
        "paciente_id": pac_id,
        "prestador_asignado_id": phys.prestador_id,
        "geclisa_im_id": 612165,
        "titulo_documento": "INDICACIONES POSTQX",
        "texto_indicacion": "Reposo relativo 48 hs.",
    }
    qb_pdf = _make_sample_pdf_bytes()
    cv_pdf = _make_sample_pdf_bytes()

    with patch.object(svc, "_descargar_pdf_desde_link", return_value=qb_pdf) as mock_dl, \
         patch.object(svc, "_generar_pdf_indicacion_centrovision", return_value=cv_pdf) as mock_cv, \
         patch.object(svc.geclisa_client, "obtener_pdf_indicacion_geclisa") as mock_geclisa_pdf:
        res_elec = svc._resolver_pdf_indicacion(
            row,
            link_electronico="https://prescriptions.qbitos.com/abc.pdf",
            es_electronica=True,
            physician=phys,
        )
        # Diseño unificado (PR #8): indicaciones/certificados siempre renderizan con Lienzo Maestro
        # incrustando el link/QR verificable, sin bypass al PDF externo de QBI2.
        assert res_elec == cv_pdf
        mock_dl.assert_not_called()
        mock_cv.assert_called_once()
        assert mock_cv.call_args.kwargs["link_electronico"] == "https://prescriptions.qbitos.com/abc.pdf"
        mock_geclisa_pdf.assert_not_called()

    with patch.object(svc, "_descargar_pdf_desde_link") as mock_dl2, \
         patch.object(svc, "_generar_pdf_indicacion_centrovision", return_value=cv_pdf) as mock_cv2, \
         patch.object(svc.geclisa_client, "obtener_pdf_indicacion_geclisa") as mock_geclisa_pdf2:
        res_fb = svc._resolver_pdf_indicacion(
            row,
            link_electronico=None,
            es_electronica=False,
            physician=phys,
        )
        assert res_fb == cv_pdf
        mock_dl2.assert_not_called()
        mock_cv2.assert_called_once()
        mock_geclisa_pdf2.assert_not_called()


def test_pedido_estudios_texto_incluye_diagnostico_y_observaciones():
    txt = svc._formatear_texto_pedido_estudios(
        pedidos_list=[
            {
                "estudio_nombre": "Topografía corneal ORBSCAN y paquimetría",
                "ojo": "AO",
                "diagnostico": "Queratocono",
                "observaciones": "Solicito evaluación corneal.",
            },
            {
                "estudio_nombre": "OCT con mapa epitelial",
                "ojo": "AO",
                "diagnostico": "Queratocono",
                "observaciones": "Solicito evaluación corneal.",
            },
            {
                "estudio_nombre": "CVC (campo visual computarizado)",
                "ojo": "OD",
                "observaciones": "Solicito evaluación corneal. · Rx manifiesta: OD: -1.00",
            },
        ],
        diagnostico="Catarata",
    )
    assert "Solicitud de estudios:" in txt
    assert "- Topografía corneal ORBSCAN y paquimetría (AO)" in txt
    assert "- OCT con mapa epitelial (AO)" in txt
    assert "- CVC (campo visual computarizado) (OD)" in txt
    assert "Diagnóstico: Catarata" in txt
    assert "Observaciones: Solicito evaluación corneal. | Solicito evaluación corneal. · Rx manifiesta: OD: -1.00" in txt


def test_crear_y_actualizar_borrador_pedido_estudios_sincroniza_texto_qbi2():
    presc_id = str(uuid.uuid4())
    pac_id = str(uuid.uuid4())
    prest_id = str(uuid.uuid4())
    state = {}

    class _FakeTable:
        def __init__(self, name):
            self.name = name
            self._payload = None

        def select(self, *a, **k):
            return self

        def eq(self, *a, **k):
            return self

        def limit(self, *a, **k):
            return self

        def insert(self, payload):
            self._payload = dict(payload)
            self._payload["id"] = presc_id
            state.clear()
            state.update(self._payload)
            return self

        def update(self, payload):
            self._payload = dict(payload)
            state.update(self._payload)
            return self

        def execute(self):
            if self.name == "prescripciones_electronicas":
                if self._payload is not None:
                    return SimpleNamespace(data=[dict(state)])
                return SimpleNamespace(data=[dict(state)] if state else [])
            return SimpleNamespace(data=[])

    fake_sb = MagicMock()
    fake_sb.table.side_effect = lambda n: _FakeTable(n)

    with patch.object(svc, "_require_supabase", return_value=fake_sb), \
         patch.object(svc, "_resolver_paciente_y_cobertura", return_value={"paciente": {"id": pac_id}, "selected_plan": {}, "ficha_id": 12345}), \
         patch.object(svc, "get_prescripciones_config", return_value={"geclisa_pim_id_estudios": 55, "geclisa_pim_id_anteojos": 60}), \
         patch.object(svc, "_proyectar_estado_quirurgico"):
        created = svc.crear_borrador(
            {
                "tipo": "pedido_estudios",
                "origen": "historia_clinica",
                "paciente_id": pac_id,
                "prestador_asignado_id": prest_id,
                "diagnostico": "Queratocono",
                "datos_estudios_json": {
                    "pedidos": [
                        {
                            "estudio_nombre": "OCT con mapa epitelial",
                            "ojo": "AO",
                            "observaciones": "Control evolutivo.",
                        }
                    ]
                },
            },
            creador_id=str(uuid.uuid4()),
        )
        assert "Solicitud de estudios:" in created["texto_indicacion"]
        assert "- OCT con mapa epitelial (AO)" in created["texto_indicacion"]
        assert "Diagnóstico: Queratocono" in created["texto_indicacion"]
        assert "Observaciones: Control evolutivo." in created["texto_indicacion"]

        updated = svc.actualizar_borrador(
            prescripcion_id=presc_id,
            data={
                "expected_version": 1,
                "diagnostico": "Astigmatismo irregular",
            },
            actor_id=str(uuid.uuid4()),
        )
        assert "Diagnóstico: Astigmatismo irregular" in updated["texto_indicacion"]
        assert "Observaciones: Control evolutivo." in updated["texto_indicacion"]
