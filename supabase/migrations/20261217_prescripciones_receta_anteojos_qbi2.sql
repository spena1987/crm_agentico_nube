-- ============================================================================
-- MIGRACIÓN: RECETAS DE ANTEOJOS EN PRESCRIPCIONES ELECTRÓNICAS (QBI2 + A5)
-- Extiende public.prescripciones_electronicas para soportar tipo = 'receta_anteojos'
-- y datos_opticos_json, y agrega prescripcion_id en public.recetas_anteojos_oftalmo
-- para vinculación atómica de borradores creados desde FormConsulta.
-- ============================================================================

DO $$
DECLARE
    v_constraint_name TEXT;
BEGIN
    SELECT c.conname
      INTO v_constraint_name
      FROM pg_constraint c
      JOIN pg_class t ON t.oid = c.conrelid
      JOIN pg_namespace n ON n.oid = t.relnamespace
     WHERE n.nspname = 'public'
       AND t.relname = 'prescripciones_electronicas'
       AND c.contype = 'c'
       AND pg_get_constraintdef(c.oid) ILIKE '%tipo%'
       AND pg_get_constraintdef(c.oid) ILIKE '%receta%'
       AND pg_get_constraintdef(c.oid) ILIKE '%indicacion%'
       AND pg_get_constraintdef(c.oid) ILIKE '%certificado%'
     LIMIT 1;

    IF v_constraint_name IS NOT NULL THEN
        EXECUTE format(
            'ALTER TABLE public.prescripciones_electronicas DROP CONSTRAINT %I',
            v_constraint_name
        );
    END IF;
END $$;

ALTER TABLE public.prescripciones_electronicas
    DROP CONSTRAINT IF EXISTS prescripciones_electronicas_tipo_check;

ALTER TABLE public.prescripciones_electronicas
    ADD CONSTRAINT prescripciones_electronicas_tipo_check
    CHECK (tipo IN ('receta', 'indicacion', 'certificado', 'receta_anteojos'));

ALTER TABLE public.prescripciones_electronicas
    ADD COLUMN IF NOT EXISTS datos_opticos_json JSONB NULL;

ALTER TABLE public.recetas_anteojos_oftalmo
    ADD COLUMN IF NOT EXISTS prescripcion_id UUID NULL
    REFERENCES public.prescripciones_electronicas(id) ON DELETE SET NULL;

CREATE UNIQUE INDEX IF NOT EXISTS uq_recetas_anteojos_oftalmo_prescripcion_id
    ON public.recetas_anteojos_oftalmo (prescripcion_id)
    WHERE prescripcion_id IS NOT NULL;
