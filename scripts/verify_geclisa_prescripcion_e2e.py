#!/usr/bin/env python3
"""
Sonda controlada de verificación contra Geclisa API v3.25 para prescripciones electrónicas.
Modo por defecto: solo lectura (inspecciona token, QBI2, plantillas, REFEPS, vademécum y DNI 33516799).
Modo escritura (--execute-write): prueba emisión controlada con credenciales de médico piloto,
descarga PDF/link, opcionalmente envía WhatsApp de prueba y ejecuta DELETE obligatorio de limpieza.
"""

import argparse
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Optional

import requests
from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT_DIR / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

load_dotenv(ROOT_DIR / ".env")

EXPECTED_CENTROVISION_URL = "http://apigeclisa.centrovision.com.ar:88"


def _resolve_base_url() -> str:
    env_url = (os.getenv("GECLISA_API_BASE_URL") or "").strip().strip("'\"").rstrip("/")
    if env_url != EXPECTED_CENTROVISION_URL:
        print(
            f"[WARN] GECLISA_API_BASE_URL='{env_url or '<unset>'}' difiere de '{EXPECTED_CENTROVISION_URL}'. "
            f"Usando '{EXPECTED_CENTROVISION_URL}' para esta sonda."
        )
        return EXPECTED_CENTROVISION_URL
    return env_url


def _get_token(base_url: str, username: str, password: str) -> Dict[str, Any]:
    resp = requests.post(
        f"{base_url}/connect/token",
        data={
            "userName": username,
            "password": password,
            "grant_type": "password",
            "client_id": "geclisaWeb",
        },
        timeout=15,
    )
    resp.raise_for_status()
    return resp.json()


def run_read_probe(base_url: str, dni: str) -> int:
    user = (os.getenv("GECLISA_USERNAME") or "").strip().strip("'\"")
    pwd = (os.getenv("GECLISA_PASSWORD") or "").strip().strip("'\"")
    if not user or not pwd:
        print("[ERROR] Faltan GECLISA_USERNAME o GECLISA_PASSWORD en .env")
        return 1

    tok_data = _get_token(base_url, user, pwd)
    token = tok_data["access_token"]
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
    print(f"[OK] Token servicio obtenido. expires_in={tok_data.get('expires_in')}s, has_refresh={'refresh_token' in tok_data}")

    # 1. Usuario actual
    r_user = requests.get(f"{base_url}/api/Usuarios/current", headers=headers, timeout=15)
    print(f"[OK] GET /api/Usuarios/current ({r_user.status_code}): {r_user.text[:250]}")

    # 2. Estado componentes receta electronica
    r_status = requests.get(f"{base_url}/api/ObrasSociales/componentes-recetas-electronicas-status", headers=headers, timeout=15)
    print(f"[OK] GET /api/ObrasSociales/componentes-recetas-electronicas-status ({r_status.status_code}): {r_status.text[:400]}")

    # 3. Prestadores REFEPS / sexo
    r_prest = requests.get(
        f"{base_url}/api/Prestadores/prescripcion-electronica",
        params={"search": "", "exportarTodos": "true"},
        headers=headers,
        timeout=20,
    )
    if r_prest.status_code == 200:
        plist = r_prest.json()
        with_refeps = [p for p in plist if (p.get("refeps") or "").strip()]
        with_sexo = [p for p in plist if (p.get("sexo") or "").strip()]
        print(f"[INFO] Prestadores PE total={len(plist)}, con_refeps={len(with_refeps)}, con_sexo={len(with_sexo)}")
    else:
        print(f"[WARN] Prestadores PE status={r_prest.status_code}")

    # 4. Plantillas prescripcion indicacion config
    r_plant = requests.get(f"{base_url}/api/IndicacionesMedicas/plantillas-prescripcion-indicacion-config", headers=headers, timeout=15)
    if r_plant.status_code == 200:
        pls = r_plant.json()
        forced = [p for p in pls if p.get("pimForzarPrescripcionElectronica") or "cert" in (p.get("pimNombre") or "").lower()]
        print(f"[OK] Plantillas config total={len(pls)}, forzadas/certificados={json.dumps(forced, ensure_ascii=False)}")

    # 5. Medicamentos/Buscar
    r_med = requests.get(
        f"{base_url}/api/Medicamentos/Buscar",
        params={"Descripcion": "TOBRAMICINA", "PageNumber": 1, "PageSize": 3},
        headers=headers,
        timeout=15,
    )
    print(f"[OK] GET /api/Medicamentos/Buscar ({r_med.status_code}): {r_med.text[:400]}")

    # 6. Paciente de prueba DNI
    from app.services.geclisa_client import geclisa_client

    geclisa_client.base_url = base_url
    cands = geclisa_client.buscar_candidatos_por_dni(dni)
    print(f"[OK] Candidatos DNI {dni}: {json.dumps(cands, ensure_ascii=False)[:600]}")
    exactos = cands.get("exactos_activos") or []
    if exactos:
        fid = int(exactos[0]["fichaId"])
        cob = geclisa_client.obtener_cobertura_paciente(fid)
        print(f"[OK] Cobertura fichaId={fid}: {json.dumps(cob, ensure_ascii=False)[:600]}")

    return 0


def run_write_probe(
    base_url: str,
    dni: str,
    username: str,
    password: str,
    pre_id: int,
    esp_id: int,
    td_id: int,
    nroreg: int,
    generico: str,
    presentacion: str,
    sugerencia: str,
    plan_id: Optional[int],
    os_plan: str,
    nro_afiliado: str,
    test_phone: Optional[str],
) -> int:
    tok_data = _get_token(base_url, username, password)
    token = tok_data["access_token"]
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}

    r_u = requests.get(f"{base_url}/api/Usuarios/current", headers=headers, timeout=15)
    r_u.raise_for_status()
    u_info = r_u.json()
    print(f"[OK] Médico autenticado en Geclisa: {json.dumps(u_info, ensure_ascii=False)}")

    from app.services.geclisa_client import geclisa_client

    geclisa_client.base_url = base_url
    cands = geclisa_client.buscar_candidatos_por_dni(dni)
    exactos = cands.get("exactos_activos") or []
    if not exactos:
        print(f"[ERROR] No se encontró ficha activa para DNI {dni}")
        return 1
    ficha_id = int(exactos[0]["fichaId"])

    tz_ar = timezone(timedelta(hours=-3))
    now_ar = datetime.now(tz_ar)
    receta_payload = {
        "fichaId": ficha_id,
        "preId": pre_id,
        "recFecha": now_ar.strftime("%Y-%m-%dT00:00:00"),
        "tdId": td_id,
        "nroDoc": dni,
        "osPlan": os_plan,
        "nroAfil": nro_afiliado,
        "diagnostico": "CONTROL OFTALMOLOGICO DE PRUEBA (SONDA E2E)",
        "planId": plan_id,
        "observaciones": "Registro de verificacion tecnica - anular tras validar",
        "espId": esp_id,
        "detalle": [
            {
                "nroreg": nroreg,
                "generico": generico,
                "presentacion": presentacion,
                "cant": 1,
                "sugerencia": sugerencia,
                "frecuencia": "Cada 8 horas",
                "dosis": "1 gota",
                "observaciones": "Sonda E2E",
            }
        ],
    }

    print("[INFO] Enviando POST /api/Recetas (allow_retry=False, timeout=15s)...")
    r_post = requests.post(f"{base_url}/api/Recetas", json=receta_payload, headers=headers, timeout=15)
    print(f"[RESP] POST /api/Recetas -> HTTP {r_post.status_code}: {r_post.text[:800]}")
    if r_post.status_code not in (200, 201):
        return 1

    body = r_post.json() if r_post.text else {}
    rec_id = body if isinstance(body, int) else (body.get("recEncaId") or body.get("id") or body.get("recetaId"))
    print(f"[OK] recEncaId={rec_id}")
    if not rec_id:
        return 1

    try:
        r_links = requests.get(f"{base_url}/api/Recetas/links/{rec_id}", headers=headers, timeout=15)
        print(f"[OK] GET /api/Recetas/links/{rec_id} ({r_links.status_code}): {r_links.text[:400]}")

        r_pdf = requests.get(f"{base_url}/api/Recetas/reporte-pdf/{rec_id}", headers=headers, timeout=20)
        print(f"[OK] GET /api/Recetas/reporte-pdf/{rec_id} ({r_pdf.status_code}): bytes={len(r_pdf.content)}")

        if test_phone and r_pdf.status_code == 200 and r_pdf.content:
            from app.services.whatsapp_cloud.client import WhatsAppCloudClient

            wa = WhatsAppCloudClient()
            up = wa.upload_media_bytes(r_pdf.content, "application/pdf", filename=f"receta_prueba_{rec_id}.pdf")
            media_id = up.get("id") if isinstance(up, dict) else None
            print(f"[OK] Meta upload_media_bytes: media_id={media_id}")
            if media_id:
                wa_res = wa.send_document_by_id(
                    to_phone=test_phone,
                    media_id=media_id,
                    filename=f"receta_prueba_{rec_id}.pdf",
                    caption=f"Prueba E2E Geclisa receta #{rec_id} (será anulada): {r_links.text[:200]}",
                )
                print(f"[OK] WhatsApp send_document_by_id: {json.dumps(wa_res, ensure_ascii=False)[:300]}")
    finally:
        # Limpieza obligatoria en Geclisa
        r_perm = requests.get(
            f"{base_url}/api/Recetas/validar-permiso/{rec_id}",
            params={"esEliminar": "true", "duplica": "false"},
            headers=headers,
            timeout=15,
        )
        print(f"[CLEANUP] validar-permiso/{rec_id} ({r_perm.status_code}): {r_perm.text[:200]}")
        r_del = requests.delete(f"{base_url}/api/Recetas/{rec_id}", headers=headers, timeout=15)
        print(f"[CLEANUP] DELETE /api/Recetas/{rec_id} ({r_del.status_code}): {r_del.text[:200]}")

    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Sonda Geclisa v3.25 para prescripciones electrónicas")
    parser.add_argument("--dni", default="33516799", help="DNI del paciente de prueba (default: 33516799)")
    parser.add_argument("--execute-write", action="store_true", help="Ejecuta prueba controlada de alta + limpieza DELETE")
    parser.add_argument("--username", help="Usuario Geclisa del médico prescriptor")
    parser.add_argument("--password", help="Contraseña Geclisa del médico prescriptor")
    parser.add_argument("--pre-id", type=int, help="preId del médico en Geclisa")
    parser.add_argument("--esp-id", type=int, default=37, help="espId Geclisa (default: 37 Oftalmología)")
    parser.add_argument("--td-id", type=int, default=1, help="tdId tipo documento (default: 1 DNI)")
    parser.add_argument("--nroreg", type=int, default=31683, help="nroreg medicamento de prueba")
    parser.add_argument("--generico", default="diclofenac sodico+tobramicina")
    parser.add_argument("--presentacion", default="gts.oft.x 5 ml")
    parser.add_argument("--sugerencia", default="TOBRATLAS")
    parser.add_argument("--plan-id", type=int, default=39)
    parser.add_argument("--os-plan", default="MEDICUS - VOLUNTARIO")
    parser.add_argument("--nro-afiliado", default="1")
    parser.add_argument("--test-phone", help="Teléfono controlado para probar envío WhatsApp")
    args = parser.parse_args()

    base_url = _resolve_base_url()
    if not args.execute_write:
        return run_read_probe(base_url, args.dni)

    if not args.username or not args.password or not args.pre_id:
        print("[ERROR] --execute-write requiere --username, --password y --pre-id")
        return 1

    return run_write_probe(
        base_url=base_url,
        dni=args.dni,
        username=args.username,
        password=args.password,
        pre_id=args.pre_id,
        esp_id=args.esp_id,
        td_id=args.td_id,
        nroreg=args.nroreg,
        generico=args.generico,
        presentacion=args.presentacion,
        sugerencia=args.sugerencia,
        plan_id=args.plan_id,
        os_plan=args.os_plan,
        nro_afiliado=args.nro_afiliado,
        test_phone=args.test_phone,
    )


if __name__ == "__main__":
    raise SystemExit(main())
