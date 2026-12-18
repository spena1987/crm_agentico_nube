"""
Cola persistente (Inbox Pattern + Dead-Letter Queue) para eventos entrantes del Webhook de Meta WhatsApp Cloud API.
Evita la pérdida de eventos ante reinicios o despliegues de Railway mientras FastAPI procesa tareas en segundo plano.
"""

import asyncio
import hashlib
import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

from app.db import supabase
from app.services.whatsapp_cloud.worker import process_meta_webhook_payload

logger = logging.getLogger("whatsapp_webhook_inbox")

INBOX_TABLE = "whatsapp_webhook_inbox"
LEASE_SECONDS = 300


def _is_duplicate_error(err: Exception) -> bool:
    code = str(getattr(err, "code", "") or "")
    msg = str(err).lower()
    return code == "23505" or "23505" in msg or "duplicate key" in msg or "unique constraint" in msg


def enqueue_webhook_event(raw_body: bytes, payload: Dict[str, Any]) -> Dict[str, Any]:
    """
    Persiste de forma idempotente un evento crudo del webhook en `whatsapp_webhook_inbox`
    usando SHA-256 sobre `raw_body`.
    Retorna {"event_id": str | None, "duplicate": bool}.
    """
    event_hash = hashlib.sha256(raw_body or b"").hexdigest()
    if not supabase:
        return {"event_id": None, "duplicate": False}

    try:
        now_dt = datetime.now(timezone.utc)
        now_iso = now_dt.isoformat()
        lease_iso = (now_dt + timedelta(seconds=LEASE_SECONDS)).isoformat()
        res = (
            supabase.table(INBOX_TABLE)
            .insert(
                {
                    "event_hash": event_hash,
                    "payload": payload,
                    "status": "pending",
                    "attempts": 0,
                    "max_attempts": 5,
                    "next_retry_at": lease_iso,
                    "received_at": now_iso,
                }
            )
            .execute()
        )
        row = res.data[0] if res and res.data else {}
        return {"event_id": row.get("id"), "duplicate": False}
    except Exception as err:
        if _is_duplicate_error(err):
            logger.info("[WebhookInbox] Evento duplicado ignorado (hash=%s).", event_hash[:12])
            return {"event_id": None, "duplicate": True}
        logger.warning("[WebhookInbox] No se pudo persistir evento en cola (%s); continuando en memoria: %s", event_hash[:12], err)
        return {"event_id": None, "duplicate": False}


async def process_inbox_event(
    event_id: Optional[str],
    payload: Dict[str, Any],
    claim_processing: bool = False,
) -> bool:
    """
    Ejecuta `process_meta_webhook_payload` trazando estado en `whatsapp_webhook_inbox`.
    En ejecución inmediata (`claim_processing=False`) omite el SELECT+UPDATE a `processing`
    porque `enqueue_webhook_event` ya inicializó `next_retry_at` con el lease.
    """
    attempts_actual = 0
    max_attempts = 5
    now_dt = datetime.now(timezone.utc)

    if claim_processing and event_id and supabase:
        try:
            cur = (
                supabase.table(INBOX_TABLE)
                .select("attempts, max_attempts")
                .eq("id", event_id)
                .limit(1)
                .execute()
            )
            if cur and cur.data:
                attempts_actual = int(cur.data[0].get("attempts") or 0)
                max_attempts = int(cur.data[0].get("max_attempts") or 5)

            lease_until = (now_dt + timedelta(seconds=LEASE_SECONDS)).isoformat()
            supabase.table(INBOX_TABLE).update(
                {
                    "status": "processing",
                    "next_retry_at": lease_until,
                }
            ).eq("id", event_id).in_("status", ["pending", "failed", "processing"]).execute()
        except Exception as pre_err:
            logger.warning("[WebhookInbox] Error marcando processing para %s: %s", event_id, pre_err)

    try:
        await process_meta_webhook_payload(payload)
        if event_id and supabase:
            try:
                supabase.table(INBOX_TABLE).update(
                    {
                        "status": "processed",
                        "processed_at": datetime.now(timezone.utc).isoformat(),
                        "last_error": None,
                    }
                ).eq("id", event_id).execute()
            except Exception as done_err:
                logger.warning("[WebhookInbox] Error marcando processed para %s: %s", event_id, done_err)
        return True
    except Exception as proc_err:
        logger.error("[WebhookInbox] Error procesando evento %s: %s", event_id or "<inline>", proc_err, exc_info=True)
        if event_id and supabase:
            if not claim_processing:
                try:
                    cur = (
                        supabase.table(INBOX_TABLE)
                        .select("attempts, max_attempts")
                        .eq("id", event_id)
                        .limit(1)
                        .execute()
                    )
                    if cur and cur.data:
                        attempts_actual = int(cur.data[0].get("attempts") or 0)
                        max_attempts = int(cur.data[0].get("max_attempts") or 5)
                except Exception as read_err:
                    logger.warning("[WebhookInbox] Error leyendo attempts para %s: %s", event_id, read_err)
            new_attempts = attempts_actual + 1
            delay_sec = 30 * (2 ** min(max(new_attempts - 1, 0), 5))
            next_retry = (datetime.now(timezone.utc) + timedelta(seconds=delay_sec)).isoformat()
            new_status = "dead_letter" if new_attempts >= max_attempts else "failed"
            try:
                supabase.table(INBOX_TABLE).update(
                    {
                        "status": new_status,
                        "attempts": new_attempts,
                        "last_error": str(proc_err)[:1000],
                        "next_retry_at": next_retry,
                    }
                ).eq("id", event_id).execute()
            except Exception as upd_err:
                logger.warning("[WebhookInbox] Error actualizando fallo para %s: %s", event_id, upd_err)
        return False


async def reprocess_pending_webhook_events(batch_size: int = 20) -> int:
    """
    Recupera y reintenta eventos pendientes/fallidos o con lease vencido en `whatsapp_webhook_inbox`.
    """
    if not supabase:
        return 0

    try:
        now_iso = datetime.now(timezone.utc).isoformat()
        res = (
            supabase.table(INBOX_TABLE)
            .select("id, payload, attempts, max_attempts, status")
            .in_("status", ["pending", "failed", "processing"])
            .lte("next_retry_at", now_iso)
            .order("received_at")
            .limit(batch_size)
            .execute()
        )
        rows = (res.data or []) if res else []
    except Exception as q_err:
        logger.warning("[WebhookInbox] Error consultando eventos pendientes de recuperación: %s", q_err)
        return 0

    reprocessed = 0
    for row in rows:
        ev_id = row.get("id")
        ev_payload = row.get("payload")
        if isinstance(ev_payload, dict):
            await process_inbox_event(ev_id, ev_payload, claim_processing=True)
            reprocessed += 1
    return reprocessed


def get_webhook_inbox_stats() -> Dict[str, int]:
    """
    Retorna conteos agrupados por estado en `whatsapp_webhook_inbox`.
    """
    stats = {
        "pending": 0,
        "processing": 0,
        "processed": 0,
        "failed": 0,
        "dead_letter": 0,
    }
    if not supabase:
        return stats

    try:
        for st in list(stats.keys()):
            res = (
                supabase.table(INBOX_TABLE)
                .select("id", count="exact")
                .eq("status", st)
                .limit(1)
                .execute()
            )
            if res and getattr(res, "count", None) is not None:
                stats[st] = int(res.count)
            elif res and isinstance(res.data, list):
                stats[st] = len(res.data)
    except Exception as st_err:
        logger.warning("[WebhookInbox] Error calculando métricas de cola: %s", st_err)
    return stats


async def cron_recuperacion_webhooks_whatsapp():
    """
    Loop en segundo plano que recupera cada 60 segundos eventos pendientes o interrumpidos por reinicios.
    """
    await asyncio.sleep(15)
    while True:
        try:
            recuperados = await reprocess_pending_webhook_events(batch_size=20)
            if recuperados > 0:
                logger.info("[WebhookInbox] Recuperados %d eventos pendientes del webhook de Meta.", recuperados)
        except Exception as loop_err:
            logger.warning("[WebhookInbox] Error en ciclo de recuperación: %s", loop_err)
        await asyncio.sleep(60)
