-- ============================================================================
-- Fase 3: Script operativo de mantenimiento (VENTANA: viernes >= 16:00 o fin de semana)
-- IMPORTANTE: NO mover a supabase/migrations/.
-- Ejecutar con psql en modo autocommit (fuera de BEGIN/COMMIT) porque
-- CREATE INDEX CONCURRENTLY, DROP INDEX CONCURRENTLY y VACUUM fallan en transacción.
-- ============================================================================

-- 1. Purga histórica inicial en lotes acotados (repetir cada bloque hasta 0 filas afectadas,
--    con pausa breve entre corridas para no saturar WAL / Disk IO).
DELETE FROM public.system_logs
WHERE id IN (
    SELECT id FROM public.system_logs
    WHERE created_at < now() - interval '3 days'
    LIMIT 1000
);

DELETE FROM public.whatsapp_webhook_inbox
WHERE id IN (
    SELECT id FROM public.whatsapp_webhook_inbox
    WHERE status = 'processed'
      AND received_at < now() - interval '7 days'
    LIMIT 1000
);

DELETE FROM public.whatsapp_webhook_inbox
WHERE id IN (
    SELECT id FROM public.whatsapp_webhook_inbox
    WHERE status IN ('failed', 'dead_letter')
      AND received_at < now() - interval '30 days'
    LIMIT 1000
);

-- 2. Auditoría previa de índices sin uso (idx_scan = 0) antes de cualquier DROP INDEX CONCURRENTLY.
--    Excluye PRIMARY KEY, UNIQUE y restricciones de clave/exclusión.
--    Guardar la salida de indexdef antes de dropear cualquier índice para rollback inmediato.
SELECT
    s.schemaname,
    s.relname AS tabla,
    s.indexrelname AS indice,
    pg_size_pretty(pg_relation_size(s.indexrelid)) AS tamano,
    pg_get_indexdef(s.indexrelid) AS indexdef_rollback
FROM pg_stat_user_indexes s
JOIN pg_index i ON i.indexrelid = s.indexrelid
WHERE s.schemaname = 'public'
  AND s.idx_scan = 0
  AND NOT i.indisprimary
  AND NOT i.indisunique
  AND NOT EXISTS (
      SELECT 1 FROM pg_constraint c WHERE c.conindid = s.indexrelid
  )
ORDER BY pg_relation_size(s.indexrelid) DESC;

-- 3. Índices de soporte para purga, ordenamiento del Pipeline y envíos de óptica (sin bloqueo prolongado).
CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_system_logs_created_at
    ON public.system_logs (created_at);

CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_whatsapp_webhook_inbox_status_received_at
    ON public.whatsapp_webhook_inbox (status, received_at);

CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_asesorias_quirurgicas_created_at_desc
    ON public.asesorias_quirurgicas (created_at DESC);

CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_optica_envios_programados_pendientes
    ON public.optica_envios_programados (estado, programado_para)
    WHERE estado IN ('pendiente', 'programado');

-- 4. Actualización de estadísticas y reutilización de espacio (sin VACUUM FULL).
VACUUM (ANALYZE) public.system_logs;
VACUUM (ANALYZE) public.whatsapp_webhook_inbox;
