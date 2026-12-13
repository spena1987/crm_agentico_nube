-- Trazabilidad de sincronización con Geclisa (Indicaciones Médicas) para pedidos de estudios
ALTER TABLE public.pedidos_estudios_oftalmo
    ADD COLUMN IF NOT EXISTS geclisa_im_id INTEGER NULL,
    ADD COLUMN IF NOT EXISTS geclisa_sync_status TEXT NULL,
    ADD COLUMN IF NOT EXISTS geclisa_sincronizado_en TIMESTAMPTZ NULL,
    ADD COLUMN IF NOT EXISTS geclisa_error TEXT NULL;
