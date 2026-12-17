-- ============================================================================
-- MIGRACIÓN: AISLAMIENTO DE LÍNEA 2 WHATSAPP (HCE / ESTUDIOS) EN public.mensajes
-- Agrega columna aditiva `linea` ('linea_1' | 'linea_2') con DEFAULT 'linea_1'
-- sin mutar mensajes históricos, más índice compuesto para paginación Tail-First.
-- ============================================================================

SET lock_timeout = '5s';

ALTER TABLE public.mensajes
    ADD COLUMN IF NOT EXISTS linea TEXT NOT NULL DEFAULT 'linea_1';

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
          FROM pg_constraint c
          JOIN pg_class t ON t.oid = c.conrelid
          JOIN pg_namespace n ON n.oid = t.relnamespace
         WHERE n.nspname = 'public'
           AND t.relname = 'mensajes'
           AND c.conname = 'mensajes_linea_check'
    ) THEN
        ALTER TABLE public.mensajes
            ADD CONSTRAINT mensajes_linea_check
            CHECK (linea IN ('linea_1', 'linea_2')) NOT VALID;
    END IF;
END $$;

ALTER TABLE public.mensajes
    VALIDATE CONSTRAINT mensajes_linea_check;

RESET lock_timeout;

CREATE INDEX IF NOT EXISTS idx_mensajes_conv_linea_created_at
    ON public.mensajes (conversacion_id, linea, created_at, id);
