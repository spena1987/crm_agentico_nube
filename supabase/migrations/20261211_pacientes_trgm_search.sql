-- Índices trigram para acelerar búsqueda multi-token en pacientes (nombre, dni, telefono)
CREATE EXTENSION IF NOT EXISTS pg_trgm;

CREATE INDEX IF NOT EXISTS idx_pacientes_nombre_trgm
    ON public.pacientes USING gin (nombre gin_trgm_ops);

CREATE INDEX IF NOT EXISTS idx_pacientes_dni_trgm
    ON public.pacientes USING gin (dni gin_trgm_ops);

CREATE INDEX IF NOT EXISTS idx_pacientes_telefono_trgm
    ON public.pacientes USING gin (telefono gin_trgm_ops);
