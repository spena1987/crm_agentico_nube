-- Fase 1: Retirar de supabase_realtime las tablas sin suscriptores activos en frontend
-- (system_logs al pasar /logs a recarga manual, whatsapp_sessions de Baileys y tablas administrativas estáticas).

DO $$
DECLARE
    tbl TEXT;
    tablas TEXT[] := ARRAY[
        'system_logs',
        'whatsapp_sessions',
        'configuracion_quirofano',
        'configuracion_quirurgica',
        'items_presupuesto',
        'optica_campanas',
        'optica_oportunidades_geclisa',
        'quirofano_bloqueos',
        'quirofanos'
    ];
BEGIN
    FOREACH tbl IN ARRAY tablas LOOP
        IF EXISTS (
            SELECT 1
            FROM pg_publication_tables
            WHERE pubname = 'supabase_realtime'
              AND schemaname = 'public'
              AND tablename = tbl
        ) THEN
            EXECUTE format('ALTER PUBLICATION supabase_realtime DROP TABLE public.%I', tbl);
        END IF;
    END LOOP;
END
$$;
