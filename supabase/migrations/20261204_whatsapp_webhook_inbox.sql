-- Cola persistente y Dead-Letter Queue para eventos entrantes del Webhook de Meta WhatsApp Cloud API
CREATE TABLE IF NOT EXISTS public.whatsapp_webhook_inbox (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    event_hash text NOT NULL UNIQUE,
    payload jsonb NOT NULL,
    status text NOT NULL DEFAULT 'pending',
    attempts integer NOT NULL DEFAULT 0,
    max_attempts integer NOT NULL DEFAULT 5,
    last_error text,
    next_retry_at timestamptz NOT NULL DEFAULT now(),
    received_at timestamptz NOT NULL DEFAULT now(),
    processed_at timestamptz
);

CREATE INDEX IF NOT EXISTS idx_wa_webhook_inbox_retry
    ON public.whatsapp_webhook_inbox (status, next_retry_at)
    WHERE status IN ('pending', 'failed', 'processing');

ALTER TABLE public.whatsapp_webhook_inbox ENABLE ROW LEVEL SECURITY;
