import os
import pytest
import jwt
from fastapi.testclient import TestClient

# Configurar variables para pruebas
os.environ["SUPABASE_JWT_SECRET"] = "super-secret-jwt-key-for-test-2026-audit"
os.environ["WEBHOOK_SECRET"] = "test_webhook_token_123"

# Recargar auth con las nuevas variables
from app.auth import decode_supabase_jwt, SUPABASE_JWT_SECRET
from app.main import app

client = TestClient(app)

def generate_test_jwt(user_id: str = "test-user-uuid-123", email: str = "doctor@test.com", role: str = "authenticated"):
    payload = {
        "sub": user_id,
        "email": email,
        "role": role,
        "aud": "authenticated",
        "exp": 9999999999
    }
    return jwt.encode(payload, os.environ["SUPABASE_JWT_SECRET"], algorithm="HS256")

def test_unauthenticated_request_is_blocked_with_401():
    """Verifica que cualquier llamada a /api/* sin token Bearer sea rechazada con 401."""
    response = client.get("/api/quirofanos")
    assert response.status_code == 401
    data = response.json()
    assert "detail" in data
    assert "no autorizado" in data["detail"].lower()

def test_invalid_token_is_rejected_with_401():
    """Verifica que un token malformado o firmado con clave incorrecta devuelva 401."""
    response = client.get(
        "/api/turnos-quirofano",
        headers={"Authorization": "Bearer token.completamente.invalido"}
    )
    assert response.status_code == 401
    detail = response.json().get("detail", "").lower()
    assert any(w in detail for w in ("inválido", "invalido", "token", "válida", "valida", "revocado", "revocada"))

def test_public_consent_endpoint_is_accessible_without_auth():
    """Verifica que las rutas de consentimiento público para pacientes no exijan token Bearer."""
    response = client.get("/api/consentimiento-publico/test-token-inexistente")
    # No debe retornar 401; retornará 404 (token no encontrado) o 200, demostrando que la ruta es pública
    assert response.status_code != 401

def test_webhook_unauthorized_without_secret():
    """Verifica que el webhook entrante de WhatsApp rechace peticiones sin la clave secreta con 403."""
    response = client.post(
        "/api/whatsapp/webhook/incoming",
        json={"event": "TEST"}
    )
    assert response.status_code == 403
    assert "inválida" in response.json().get("detail", "").lower() or "ausente" in response.json().get("detail", "").lower()

def test_webhook_authorized_with_secret():
    """Verifica que el webhook entrante permita el paso cuando se envía la clave autorizada en headers."""
    response = client.post(
        "/api/whatsapp/webhook/incoming",
        json={"event": "TEST"},
        headers={"apikey": "test_webhook_token_123"}
    )
    # No debe ser 403
    assert response.status_code != 403

def test_authenticated_request_with_valid_jwt_passes():
    """Verifica que una petición con token Bearer válido atraviese el middleware de seguridad."""
    valid_token = generate_test_jwt()
    response = client.get(
        "/api/quirofanos",
        headers={"Authorization": f"Bearer {valid_token}"}
    )
    # Debe ser 200 OK
    assert response.status_code == 200

def test_public_presupuesto_pdf_accessible_without_auth():
    """Verifica que las rutas de streaming de PDFs de presupuestos no exijan token Bearer (HTTP 401)."""
    # Prueba con ruta estándar /api/presupuestos/{id}/pdf
    response1 = client.get("/api/presupuestos/bab55874-bc1d-4317-84e6-4e09f3a5de06/pdf")
    assert response1.status_code != 401

    # Prueba con ruta alternativa de WhatsApp Cloud /api/presupuestos/pdf/{id}
    response2 = client.get("/api/presupuestos/pdf/bab55874-bc1d-4317-84e6-4e09f3a5de06")
    assert response2.status_code != 401

def test_protected_presupuesto_mutations_still_require_auth():
    """Verifica que las mutaciones de presupuestos (POST/PUT/DELETE) continúen exigiendo token Bearer."""
    response = client.post("/api/presupuestos/crear-rapido", json={})
    assert response.status_code == 401
    assert "no autorizado" in response.json().get("detail", "").lower()

def test_cors_reflects_vercel_origin_without_wildcard():
    """
    Verifica que las peticiones originadas desde dominios de Vercel (producción o preview)
    reflejen exactamente el dominio de origen en Access-Control-Allow-Origin en vez del comodín '*',
    cumpliendo con la especificación de credenciales W3C CORS para evitar 'Failed to fetch'.
    """
    test_origin = "https://crm-agentico-nube-tn4d.vercel.app"
    valid_token = generate_test_jwt()
    response = client.get(
        "/api/quirofanos",
        headers={
            "Authorization": f"Bearer {valid_token}",
            "Origin": test_origin
        }
    )
    assert response.status_code == 200
    allow_origin = response.headers.get("access-control-allow-origin")
    assert allow_origin == test_origin
    assert allow_origin != "*"
    assert response.headers.get("access-control-allow-credentials") == "true"

def test_cors_headers_present_on_unauthorized_401():
    """
    Verifica que cuando el middleware rechaza con 401 por falta de token,
    la respuesta contenga las cabeceras Access-Control-Allow-Origin correspondientes
    para que el navegador no enmascare el 401 con 'Failed to fetch'.
    """
    test_origin = "https://crm-agentico-nube-tn4d.vercel.app"
    response = client.get(
        "/api/quirofanos",
        headers={"Origin": test_origin}
    )
    assert response.status_code == 401
    assert response.headers.get("access-control-allow-origin") == test_origin


def test_anon_token_is_rejected_with_401():
    """
    Verifica que un token con role='anon' (tanto firmado como sin firma) sea rechazado con 401
    y no pueda usarse como bypass de autenticación en rutas /api/*.
    """
    import base64
    import json

    anon_signed = generate_test_jwt(user_id="anon-user", email="anon@test.com", role="anon")
    res_signed = client.get(
        "/api/quirofanos",
        headers={"Authorization": f"Bearer {anon_signed}"}
    )
    assert res_signed.status_code == 401

    header = base64.urlsafe_b64encode(json.dumps({"alg": "HS256", "typ": "JWT"}).encode()).rstrip(b"=").decode()
    payload = base64.urlsafe_b64encode(
        json.dumps({"iss": "supabase", "role": "anon", "exp": 9999999999}).encode()
    ).rstrip(b"=").decode()
    anon_unsigned = f"{header}.{payload}.invalidsig"
    res_unsigned = client.get(
        "/api/quirofanos",
        headers={"Authorization": f"Bearer {anon_unsigned}"}
    )
    assert res_unsigned.status_code == 401


def test_forged_unsigned_project_token_is_rejected_with_401():
    """
    Verifica que un JWT forjado con iss='supabase' pero firma inválida o ausente
    sea rechazado con 401 (sin fallback de confianza por claims no verificados).
    """
    import base64
    import json

    header = base64.urlsafe_b64encode(json.dumps({"alg": "HS256", "typ": "JWT"}).encode()).rstrip(b"=").decode()
    payload = base64.urlsafe_b64encode(
        json.dumps({
            "iss": "supabase",
            "aud": "authenticated",
            "role": "authenticated",
            "sub": "forged-admin-id",
            "exp": 9999999999
        }).encode()
    ).rstrip(b"=").decode()
    forged_token = f"{header}.{payload}.forgedsig"
    res = client.get(
        "/api/quirofanos",
        headers={"Authorization": f"Bearer {forged_token}"}
    )
    assert res.status_code == 401


def test_prescripciones_endpoints_require_auth():
    """Verifica que /api/prescripciones y la descarga de PDF exijan autenticación Bearer (401)."""
    assert client.get("/api/prescripciones").status_code == 401
    assert client.get("/api/prescripciones/00000000-0000-0000-0000-000000000001/pdf").status_code == 401
    assert client.post("/api/prescripciones/emitir", json={}).status_code == 401
    assert client.post("/api/prescripciones/borradores", json={}).status_code == 401


def test_prescripciones_mutations_reject_non_authorized_user_with_403():
    """Un JWT válido sin vínculo de médico ni permiso debe ser rechazado con 403 en /emitir."""
    valid_token = generate_test_jwt()
    res = client.post(
        "/api/prescripciones/emitir",
        json={"tipo": "receta", "paciente_id": "00000000-0000-0000-0000-000000000001", "idempotency_key": "12345678"},
        headers={"Authorization": f"Bearer {valid_token}"},
    )
    assert res.status_code == 403

