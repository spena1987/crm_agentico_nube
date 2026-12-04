"""
FastAPI Router para Meta WhatsApp Cloud API (Graph API v21+).
Contempla Handshake de verificación (GET), recepción con validación HMAC-SHA256 (POST)
y endpoints de despacho de mensajes con plantillas o botones interactivos.
"""

import os
import json
import logging
from datetime import datetime, timezone
from typing import Optional, Dict, Any, List
from dotenv import load_dotenv
from fastapi import APIRouter, Request, Response, HTTPException, status, Query, Header, BackgroundTasks, Depends
from pydantic import BaseModel, Field

load_dotenv()

from app.services.whatsapp_cloud.security import verify_meta_signature
from app.services.whatsapp_cloud.client import (
    WhatsAppCloudClient,
    ConversationWindowClosedError,
    RateLimitExceededError,
    get_whatsapp_app_secret
)
from app.services.whatsapp_cloud.worker import process_meta_webhook_payload, record_outbound_audit_message
from app.services.whatsapp_cloud.inbox import enqueue_webhook_event, process_inbox_event
from app.services.whatsapp_cloud.normalizer import normalize_to_meta_e164

from app.services.whatsapp_cloud.templates import templates_router

logger = logging.getLogger("whatsapp_cloud_router")

router = APIRouter(prefix="/api/whatsapp/cloud", tags=["WhatsApp Cloud API"])
router.include_router(templates_router)

# Configuraciones desde variables de entorno
META_APP_SECRET = os.getenv("META_WA_APP_SECRET", "")
META_VERIFY_TOKEN = os.getenv("META_WA_VERIFY_TOKEN", "medcrm_meta_verify_token_2026")
DEFAULT_PHONE_NUMBER_ID = os.getenv("META_WA_PHONE_NUMBER_ID", "")
DEFAULT_ACCESS_TOKEN = os.getenv("META_WA_ACCESS_TOKEN", "")


# ---------------------------------------------------------------------
# Schemas para solicitudes directas desde el CRM
# ---------------------------------------------------------------------

class TemplateSendRequest(BaseModel):
    to_phone: str = Field(..., description="Número de teléfono en formato local o internacional")
    template_name: str = Field(..., description="Nombre de la plantilla en Meta Business Manager")
    language_code: str = Field(default="es_AR")
    components: Optional[List[Dict[str, Any]]] = Field(default=None)
    conversacion_id: Optional[str] = Field(default=None, description="UUID de la conversación en public.conversaciones")
    operador_id: Optional[str] = Field(default=None, description="UUID del operador que envía")
    operador_nombre: Optional[str] = Field(default=None, description="Nombre legible del operador")
    rendered_content: Optional[str] = Field(default=None, description="Texto completo de la plantilla renderizada para el chat")
    category: Optional[str] = Field(default="UTILITY", description="Categoría de Meta: UTILITY, AUTHENTICATION o MARKETING")


class TextSendRequest(BaseModel):
    to_phone: str
    text: str
    preview_url: bool = False


class InteractiveButtonRequest(BaseModel):
    to_phone: str
    body_text: str
    buttons: List[Dict[str, str]]
    header_text: Optional[str] = None
    footer_text: Optional[str] = "Clínica Médica"


class DocumentSendRequest(BaseModel):
    to_phone: str
    document_url: str
    filename: Optional[str] = None
    caption: Optional[str] = None


# ---------------------------------------------------------------------
# 1. Webhook Handshake & Ingestion
# ---------------------------------------------------------------------

@router.get("/webhook", status_code=status.HTTP_200_OK)
@router.get("/webhooks/whatsapp", status_code=status.HTTP_200_OK)
async def verify_webhook_handshake(
    hub_mode: Optional[str] = Query(None, alias="hub.mode"),
    hub_verify_token: Optional[str] = Query(None, alias="hub.verify_token"),
    hub_challenge: Optional[str] = Query(None, alias="hub.challenge")
):
    """
    Handshake de verificación requerido por Meta al configurar el Webhook en App Dashboard.
    """
    expected_token = os.getenv("META_WA_VERIFY_TOKEN", META_VERIFY_TOKEN)
    if hub_mode == "subscribe" and hub_verify_token == expected_token:
        logger.info("[Meta Handshake] Webhook de Meta verificado exitosamente.")
        return Response(content=hub_challenge or "", media_type="text/plain")

    logger.warning(f"[Meta Handshake] Intento de verificación no autorizado. Mode={hub_mode}")
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Verification token mismatch")


@router.post("/webhook", status_code=status.HTTP_200_OK)
@router.post("/webhooks/whatsapp", status_code=status.HTTP_200_OK)
async def receive_webhook_event(
    request: Request,
    background_tasks: BackgroundTasks,
    x_hub_signature_256: Optional[str] = Header(None, alias="X-Hub-Signature-256")
):
    """
    Recepción asíncrona de eventos de Meta (mensajes entrantes, status updates).
    Valida firma HMAC-SHA256, encola para procesamiento asíncrono y responde 200 OK en < 100ms.
    """
    raw_body = await request.body()
    app_secret = get_whatsapp_app_secret()
    allow_unverified = os.getenv("ALLOW_UNVERIFIED_META_WEBHOOK", "").strip().lower() in ("1", "true", "yes")

    # Fail-closed por defecto: exigir secreto HMAC configurado salvo bypass explícito de desarrollo
    if not app_secret:
        if not allow_unverified:
            logger.error("[Meta Security] Webhook rechazado (fail-closed): META_WA_APP_SECRET no configurado.")
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Webhook signature verification secret is not configured."
            )
    else:
        if not verify_meta_signature(app_secret, raw_body, x_hub_signature_256):
            logger.warning("[Meta Security] Payload rechazado: firma HMAC-SHA256 inválida.")
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid HMAC signature")

    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except Exception:
        logger.error("[Meta Webhook] Error decodificando payload JSON.")
        return Response(content="INVALID_JSON", status_code=status.HTTP_400_BAD_REQUEST)

    # Persistir evento crudo en cola durable antes de responder 200 OK y despachar si no es duplicado
    enq = enqueue_webhook_event(raw_body, payload)
    if not enq.get("duplicate"):
        background_tasks.add_task(process_inbox_event, enq.get("event_id"), payload)

    # Registro de auditoría inmediata en system_logs
    try:
        from app.services.logger_service import log_event
        event_summary = []
        sender_phone = None
        for entry in payload.get("entry", []):
            for change in entry.get("changes", []):
                val = change.get("value", {})
                for m in val.get("messages", []):
                    sender_phone = m.get("from")
                    m_type = m.get("type", "unknown")
                    m_id = m.get("id", "")
                    event_summary.append(f"msg:{m_type}:{m_id[:16]}")
                for st in val.get("statuses", []):
                    event_summary.append(f"status:{st.get('status')}:{st.get('id', '')[:16]}")

        if event_summary:
            log_event(
                nivel="INFO",
                modulo="WHATSAPP",
                accion="WEBHOOK_META_RECIBIDO",
                mensaje=f"Webhook Meta recibido ({len(event_summary)} eventos): {', '.join(event_summary[:4])}",
                detalles={
                    "event_count": len(event_summary),
                    "summary": event_summary[:10],
                    "sender": sender_phone,
                    "verified": bool(app_secret)
                }
            )
    except Exception as log_err:
        logger.warning(f"[Meta Webhook] Error registrando log_event: {log_err}")

    # Retorno inmediato a Meta
    return Response(content="EVENT_RECEIVED", status_code=status.HTTP_200_OK)


# ---------------------------------------------------------------------
# 2. Outbound Message Dispatch Endpoints
# ---------------------------------------------------------------------

def get_client() -> WhatsAppCloudClient:
    from app.services.whatsapp_cloud.client import get_whatsapp_cloud_credentials
    phone_id, token = get_whatsapp_cloud_credentials()
    if not phone_id or not token:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Credenciales de Meta WhatsApp Cloud API no configuradas en el servidor ni en base de datos"
        )
    return WhatsAppCloudClient(phone_number_id=phone_id, access_token=token)


@router.post("/send-template")
async def send_template_message(req: TemplateSendRequest, background_tasks: BackgroundTasks):
    """
    Despacha un mensaje de plantilla pre-aprobada (ideal para recordatorios de turnos).
    Registra de forma garantizada e inmediata en `public.mensajes` y actualiza `public.conversaciones`
    usando credenciales de Service Role en el backend (inmune a RLS).
    """
    client = get_client()
    normalized_to = normalize_to_meta_e164(req.to_phone)
    try:
        result = await client.send_template(
            to_phone=normalized_to,
            template_name=req.template_name,
            language_code=req.language_code,
            components=req.components
        )
        wamid = result.get("wamid")
        target_conv_id = req.conversacion_id

        if wamid:
            background_tasks.add_task(
                record_outbound_audit_message,
                to_phone=normalized_to,
                wamid=wamid,
                message_type="template",
                content_text=f"[TEMPLATE: {req.template_name}]",
                payload=req.model_dump(),
                billing_category="utility"
            )

            # Persistencia garantizada en public.mensajes y public.conversaciones del CRM Institucional
            try:
                from app.db import supabase, guardar_mensaje
                if supabase:
                    if not target_conv_id:
                        # Buscar si existe una conversación abierta para este paciente
                        pac_res = supabase.table("pacientes").select("id").eq("telefono", normalized_to).limit(1).execute()
                        if pac_res.data:
                            pac_id = pac_res.data[0]["id"]
                            c_find = supabase.table("conversaciones").select("id").eq("paciente_id", pac_id).order("updated_at", desc=True).limit(1).execute()
                            if c_find.data:
                                target_conv_id = c_find.data[0]["id"]

                    if target_conv_id:
                        meta_tpl: Dict[str, Any] = {
                            "tipo": "template",
                            "template_name": req.template_name,
                            "category": req.category or "UTILITY",
                            "wamid": wamid,
                            "delivery_status": "enviado",
                            "provider": "meta_cloud_api"
                        }
                        if req.operador_id:
                            meta_tpl["operador_id"] = req.operador_id
                        if req.operador_nombre:
                            meta_tpl["operador_nombre"] = req.operador_nombre

                        msg_content = req.rendered_content or f"📄 [PLANTILLA OFICIAL: {req.template_name}]"
                        guardar_mensaje(
                            conversacion_id=target_conv_id,
                            emisor="operador",
                            contenido=msg_content,
                            whatsapp_message_id=wamid,
                            metadata_json=meta_tpl
                        )

                        now_iso = datetime.now(timezone.utc).isoformat()
                        c_upd_payload = {
                            "ultimo_mensaje": f"📄 {req.template_name}",
                            "ultimo_mensaje_at": now_iso,
                            "updated_at": now_iso,
                            "bot_disabled": True
                        }
                        supabase.table("conversaciones").update(c_upd_payload).eq("id", target_conv_id).execute()
                        logger.info(f"Plantilla {req.template_name} registrada en public.mensajes para conv {target_conv_id}")
            except Exception as db_save_err:
                logger.error(f"Error registrando plantilla en public.mensajes: {db_save_err}", exc_info=True)

        return {"status": "success", "wamid": wamid, "to": normalized_to, "conversacion_id": target_conv_id}
    except Exception as e:
        logger.error(f"[Outbound Template Error] {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))


@router.post("/send-text")
async def send_free_text_message(req: TextSendRequest, background_tasks: BackgroundTasks):
    """
    Envía texto libre si la conversación está dentro de la ventana de 24 horas.
    """
    client = get_client()
    normalized_to = normalize_to_meta_e164(req.to_phone)
    try:
        result = await client.send_free_text(
            to_phone=normalized_to,
            text=req.text,
            preview_url=req.preview_url
        )
        wamid = result.get("wamid")
        if wamid:
            background_tasks.add_task(
                record_outbound_audit_message,
                to_phone=normalized_to,
                wamid=wamid,
                message_type="text",
                content_text=req.text,
                payload=req.model_dump(),
                billing_category="service"
            )
        return {"status": "success", "wamid": wamid, "to": normalized_to}
    except ConversationWindowClosedError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Ventana de 24 horas cerrada para este paciente. Requiere envío de plantilla homologada."
        )
    except Exception as e:
        logger.error(f"[Outbound Text Error] {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))


@router.post("/send-interactive")
async def send_interactive_buttons_message(req: InteractiveButtonRequest, background_tasks: BackgroundTasks):
    """
    Envía botones interactivos (Confirmar / Cancelar turno).
    """
    client = get_client()
    normalized_to = normalize_to_meta_e164(req.to_phone)
    try:
        result = await client.send_interactive_buttons(
            to_phone=normalized_to,
            body_text=req.body_text,
            buttons=req.buttons,
            header_text=req.header_text,
            footer_text=req.footer_text
        )
        wamid = result.get("wamid")
        if wamid:
            background_tasks.add_task(
                record_outbound_audit_message,
                to_phone=normalized_to,
                wamid=wamid,
                message_type="interactive",
                content_text=req.body_text,
                payload=req.model_dump(),
                billing_category="service"
            )
        return {"status": "success", "wamid": wamid, "to": normalized_to}
    except Exception as e:
        logger.error(f"[Outbound Interactive Error] {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))


@router.post("/send-document")
async def send_document_message(req: DocumentSendRequest, background_tasks: BackgroundTasks):
    """
    Envía un archivo PDF / Documento clínico directamente al paciente por WhatsApp.
    """
    client = get_client()
    normalized_to = normalize_to_meta_e164(req.to_phone)
    try:
        result = await client.send_document(
            to_phone=normalized_to,
            document_url=req.document_url,
            filename=req.filename,
            caption=req.caption
        )
        wamid = result.get("wamid")
        if wamid:
            background_tasks.add_task(
                record_outbound_audit_message,
                to_phone=normalized_to,
                wamid=wamid,
                message_type="document",
                content_text=f"[DOCUMENTO: {req.filename or 'archivo.pdf'}] {req.caption or ''}".strip(),
                payload=req.model_dump(),
                billing_category="service"
            )
        return {"status": "success", "wamid": wamid, "to": normalized_to}
    except Exception as e:
        logger.error(f"[Outbound Document Error] {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))

