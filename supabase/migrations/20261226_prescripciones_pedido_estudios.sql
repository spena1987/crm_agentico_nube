-- Migración aditiva: soporte de `pedido_estudios` en prescripciones_electronicas
-- y vínculo no único `prescripcion_id` en pedidos_estudios_oftalmo (1 fila por estudio por lote).

DO $$
DECLARE
    r RECORD;
BEGIN
    FOR r IN
        SELECT c.conname
        FROM pg_constraint c
        WHERE c.conrelid = 'public.prescripciones_electronicas'::regclass
          AND c.contype = 'c'
          AND pg_get_constraintdef(c.oid) ILIKE '%tipo%'
    LOOP
        EXECUTE format('ALTER TABLE public.prescripciones_electronicas DROP CONSTRAINT IF EXISTS %I', r.conname);
    END LOOP;
END $$;

ALTER TABLE public.prescripciones_electronicas
    ADD CONSTRAINT prescripciones_electronicas_tipo_check
    CHECK (tipo IN ('receta', 'indicacion', 'certificado', 'receta_anteojos', 'pedido_estudios'));

ALTER TABLE public.prescripciones_electronicas
    ADD COLUMN IF NOT EXISTS datos_estudios_json JSONB NULL;

ALTER TABLE public.pedidos_estudios_oftalmo
    ADD COLUMN IF NOT EXISTS prescripcion_id UUID NULL
    REFERENCES public.prescripciones_electronicas(id) ON DELETE SET NULL;

-- Índice parcial NO ÚNICO: pedidos_estudios_oftalmo guarda 1 fila por estudio agrupadas por lote_id.
CREATE INDEX IF NOT EXISTS idx_pedidos_estudios_oftalmo_prescripcion_id
    ON public.pedidos_estudios_oftalmo (prescripcion_id)
    WHERE prescripcion_id IS NOT NULL;
