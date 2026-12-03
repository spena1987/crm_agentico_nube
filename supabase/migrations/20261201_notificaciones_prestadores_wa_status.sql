-- Seguimiento de estados de entrega/lectura WhatsApp en notificaciones_prestadores_logs
ALTER TABLE public.notificaciones_prestadores_logs
  ADD COLUMN IF NOT EXISTS wa_status TEXT,
  ADD COLUMN IF NOT EXISTS wa_sent_at TIMESTAMPTZ,
  ADD COLUMN IF NOT EXISTS wa_delivered_at TIMESTAMPTZ,
  ADD COLUMN IF NOT EXISTS wa_read_at TIMESTAMPTZ,
  ADD COLUMN IF NOT EXISTS wa_failed_at TIMESTAMPTZ,
  ADD COLUMN IF NOT EXISTS wa_error_code TEXT,
  ADD COLUMN IF NOT EXISTS wa_error_message TEXT;

CREATE UNIQUE INDEX IF NOT EXISTS idx_notif_prest_logs_wamid
  ON public.notificaciones_prestadores_logs (meta_wamid)
  WHERE meta_wamid IS NOT NULL AND meta_wamid <> '';

CREATE INDEX IF NOT EXISTS idx_notif_prest_logs_fecha_created
  ON public.notificaciones_prestadores_logs (fecha_cirugia, created_at DESC);

CREATE OR REPLACE FUNCTION public.actualizar_wa_status_notificacion_prestador(
  p_wamid TEXT,
  p_status TEXT,
  p_event_at TIMESTAMPTZ DEFAULT NOW(),
  p_error_code TEXT DEFAULT NULL,
  p_error_message TEXT DEFAULT NULL
)
RETURNS BOOLEAN
LANGUAGE plpgsql
AS $$
DECLARE
  v_rank_new INTEGER;
  v_updated INTEGER := 0;
  v_ts TIMESTAMPTZ := COALESCE(p_event_at, NOW());
BEGIN
  IF p_wamid IS NULL OR btrim(p_wamid) = '' OR p_status IS NULL THEN
    RETURN FALSE;
  END IF;

  IF p_status = 'failed' THEN
    UPDATE public.notificaciones_prestadores_logs
    SET
      wa_status = 'failed',
      estado = 'ERROR_META',
      wa_failed_at = COALESCE(wa_failed_at, v_ts),
      wa_error_code = COALESCE(p_error_code, wa_error_code),
      wa_error_message = COALESCE(p_error_message, wa_error_message),
      error_detalle = COALESCE(
        CASE
          WHEN p_error_code IS NOT NULL AND p_error_message IS NOT NULL
            THEN '[' || p_error_code || '] ' || p_error_message
          ELSE COALESCE(p_error_message, p_error_code)
        END,
        error_detalle
      )
    WHERE meta_wamid = p_wamid;

    GET DIAGNOSTICS v_updated = ROW_COUNT;
    RETURN v_updated > 0;
  END IF;

  v_rank_new := CASE p_status
    WHEN 'sent' THEN 1
    WHEN 'delivered' THEN 2
    WHEN 'read' THEN 3
    ELSE 0
  END;

  IF v_rank_new = 0 THEN
    RETURN FALSE;
  END IF;

  UPDATE public.notificaciones_prestadores_logs
  SET
    wa_sent_at = CASE WHEN p_status = 'sent' THEN COALESCE(wa_sent_at, v_ts) ELSE wa_sent_at END,
    wa_delivered_at = CASE WHEN p_status = 'delivered' THEN COALESCE(wa_delivered_at, v_ts) ELSE wa_delivered_at END,
    wa_read_at = CASE WHEN p_status = 'read' THEN COALESCE(wa_read_at, v_ts) ELSE wa_read_at END,
    wa_status = CASE
      WHEN estado = 'ERROR_META' OR wa_status = 'failed' THEN wa_status
      WHEN (
        CASE wa_status
          WHEN 'sent' THEN 1
          WHEN 'delivered' THEN 2
          WHEN 'read' THEN 3
          ELSE 0
        END
      ) < v_rank_new THEN p_status
      ELSE wa_status
    END
  WHERE meta_wamid = p_wamid;

  GET DIAGNOSTICS v_updated = ROW_COUNT;
  RETURN v_updated > 0;
END;
$$;
