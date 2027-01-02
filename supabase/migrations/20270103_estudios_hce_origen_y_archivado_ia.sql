-- Subida de estudios desde HCE ("+ Nuevo Estudio") con sincronización a Geclisa
-- Migración idempotente para Supabase / PostgreSQL.

-- 1. Columnas de origen e idempotencia en public.estudios_oftalmo
ALTER TABLE public.estudios_oftalmo
  ADD COLUMN IF NOT EXISTS origen text NOT NULL DEFAULT 'estudios_tecnicos',
  ADD COLUMN IF NOT EXISTS client_request_id text NULL,
  ADD COLUMN IF NOT EXISTS content_hash text NULL;

DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1
    FROM pg_constraint
    WHERE conname = 'chk_estudios_oftalmo_origen'
      AND conrelid = 'public.estudios_oftalmo'::regclass
  ) THEN
    ALTER TABLE public.estudios_oftalmo
      ADD CONSTRAINT chk_estudios_oftalmo_origen
      CHECK (origen IN ('estudios_tecnicos', 'hce'));
  END IF;
END
$$;

CREATE INDEX IF NOT EXISTS idx_estudios_oftalmo_origen_created_at
  ON public.estudios_oftalmo (origen, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_estudios_oftalmo_hce_idempotency
  ON public.estudios_oftalmo (geclisa_ficha_id, origen, client_request_id)
  WHERE client_request_id IS NOT NULL AND estado <> 'anulado';

CREATE INDEX IF NOT EXISTS idx_estudios_oftalmo_content_hash
  ON public.estudios_oftalmo (geclisa_ficha_id, origen, content_hash, created_at DESC)
  WHERE content_hash IS NOT NULL AND estado <> 'anulado';

-- 2. Columnas de auditoría de archivado en public.clinical_study_analyses
-- Se reutiliza is_current = false (sin duplicar con una columna is_archived paralela)
ALTER TABLE public.clinical_study_analyses
  ADD COLUMN IF NOT EXISTS archived_reason text NULL,
  ADD COLUMN IF NOT EXISTS archived_by uuid NULL REFERENCES public.usuarios_perfil(id) ON DELETE SET NULL,
  ADD COLUMN IF NOT EXISTS archived_at timestamptz NULL;

-- 3. RPC transaccional para anular estudio y desactivar análisis IA vigentes
CREATE OR REPLACE FUNCTION public.anular_estudio_hce_y_archivar_ia(
  p_estudio_id uuid,
  p_motivo text,
  p_user_id uuid,
  p_user_nombre text,
  p_geclisa_purgado boolean
)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
  v_now timestamptz := now();
  v_est public.estudios_oftalmo%ROWTYPE;
  v_archived_count integer := 0;
BEGIN
  UPDATE public.estudios_oftalmo
     SET estado = 'anulado',
         motivo_anulacion = p_motivo,
         anulado_at = v_now,
         anulado_por_nombre = p_user_nombre,
         anulado_por_usuario_id = p_user_id,
         eliminado_geclisa = COALESCE(p_geclisa_purgado, false)
   WHERE id = p_estudio_id
     AND estado <> 'anulado'
  RETURNING * INTO v_est;

  IF NOT FOUND THEN
    RAISE EXCEPTION 'Estudio % no encontrado o ya anulado', p_estudio_id
      USING ERRCODE = 'P0002';
  END IF;

  IF v_est.paciente_id IS NOT NULL AND v_est.geclisa_as_id IS NOT NULL THEN
    UPDATE public.clinical_study_analyses
       SET is_current = false,
           archived_reason = p_motivo,
           archived_by = p_user_id,
           archived_at = v_now
     WHERE paciente_id = v_est.paciente_id
       AND geclisa_as_id = v_est.geclisa_as_id
       AND is_current = true;

    GET DIAGNOSTICS v_archived_count = ROW_COUNT;
  END IF;

  RETURN jsonb_build_object(
    'estudio', to_jsonb(v_est),
    'archived_analyses_count', v_archived_count
  );
END;
$$;

REVOKE ALL ON FUNCTION public.anular_estudio_hce_y_archivar_ia(uuid, text, uuid, text, boolean) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.anular_estudio_hce_y_archivar_ia(uuid, text, uuid, text, boolean) TO service_role;
