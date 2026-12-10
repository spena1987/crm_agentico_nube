-- Permitir teléfonos compartidos entre familiares (hermanos, menores, adultos mayores)
-- y garantizar unicidad real por geclisa_ficha_id cuando está informado.
ALTER TABLE public.pacientes DROP CONSTRAINT IF EXISTS pacientes_telefono_key;
DROP INDEX IF EXISTS public.pacientes_telefono_key;

CREATE INDEX IF NOT EXISTS idx_pacientes_telefono
    ON public.pacientes USING btree (telefono);

CREATE UNIQUE INDEX IF NOT EXISTS idx_pacientes_geclisa_ficha_id_unique
    ON public.pacientes USING btree (geclisa_ficha_id)
    WHERE geclisa_ficha_id IS NOT NULL;
