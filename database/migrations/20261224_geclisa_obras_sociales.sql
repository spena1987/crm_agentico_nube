-- Catálogo persistente de obras sociales de Geclisa y sus siglas/abreviaturas.
-- Permite lectura cacheada en RAM/Redis L2 sin consultar Geclisa en cada petición
-- y edición manual opcional mediante `sigla_override` (preservada en sincronizaciones).

CREATE TABLE IF NOT EXISTS public.geclisa_obras_sociales (
    geclisa_os_id INTEGER PRIMARY KEY,
    nombre TEXT NOT NULL,
    nombre_norm TEXT NOT NULL,
    sigla TEXT,
    sigla_override TEXT,
    codigo TEXT,
    activo BOOLEAN NOT NULL DEFAULT true,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_geclisa_obras_sociales_nombre_norm
    ON public.geclisa_obras_sociales (nombre_norm);
