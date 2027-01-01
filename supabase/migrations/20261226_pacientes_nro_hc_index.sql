-- Índice B-tree text_pattern_ops para acelerar búsquedas exactas y por prefijo (LIKE 'prefijo%') sobre nro_hc
CREATE INDEX IF NOT EXISTS idx_pacientes_nro_hc_pattern
    ON public.pacientes (nro_hc text_pattern_ops);
