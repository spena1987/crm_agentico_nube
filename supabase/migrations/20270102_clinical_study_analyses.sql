-- Fase 1: Persistencia, verificación médica y catálogo canónico de estudios
-- oftalmológicos analizados por IA (clave Geclisa).
-- Migración idempotente para Supabase / PostgreSQL.

CREATE OR REPLACE FUNCTION public.clinical_study_set_updated_at()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
  NEW.updated_at := now();
  RETURN NEW;
END;
$$;

CREATE TABLE IF NOT EXISTS public.clinical_study_analyses (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  paciente_id uuid NOT NULL REFERENCES public.pacientes(id) ON DELETE CASCADE,
  geclisa_as_id integer NOT NULL,
  geclisa_am_id integer NOT NULL DEFAULT 1,
  study_type text NOT NULL CHECK (
    study_type IN ('biometry', 'pentacam', 'oct', 'specular_microscopy', 'other')
  ),
  study_date date NULL,
  study_date_source text NULL CHECK (
    study_date_source IN ('pdf', 'manual')
  ),
  status text NOT NULL DEFAULT 'no_verificado' CHECK (
    status IN ('no_verificado', 'verificado')
  ),
  is_current boolean NOT NULL DEFAULT true,
  supersedes_analysis_id uuid NULL REFERENCES public.clinical_study_analyses(id) ON DELETE SET NULL,
  conclusion_individual text NOT NULL DEFAULT '',
  legibility_warnings jsonb NOT NULL DEFAULT '[]'::jsonb,
  model_used_extraction text NULL,
  model_used_reasoning text NULL,
  degraded_fallback boolean NOT NULL DEFAULT false,
  job_id text NULL,
  original_ai_study_type text NULL,
  original_ai_study_date date NULL,
  original_ai_conclusion_individual text NULL,
  corrected_by uuid NULL REFERENCES public.usuarios_perfil(id) ON DELETE SET NULL,
  corrected_at timestamptz NULL,
  verified_by uuid NULL REFERENCES public.usuarios_perfil(id) ON DELETE SET NULL,
  verified_at timestamptz NULL,
  laterality_acknowledged_by uuid NULL REFERENCES public.usuarios_perfil(id) ON DELETE SET NULL,
  laterality_acknowledged_at timestamptz NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT chk_study_date_source_paired CHECK ((study_date IS NULL) = (study_date_source IS NULL)),
  CONSTRAINT chk_supersedes_not_self CHECK (supersedes_analysis_id IS DISTINCT FROM id)
);

CREATE TABLE IF NOT EXISTS public.clinical_study_metrics (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  analysis_id uuid NOT NULL REFERENCES public.clinical_study_analyses(id) ON DELETE CASCADE,
  eye text NOT NULL CHECK (eye IN ('OD', 'OI')),
  metric_code text NOT NULL,
  raw_name text NOT NULL,
  value_numeric double precision NULL,
  value_text text NOT NULL,
  unit text NULL,
  page integer NULL,
  raw_laterality_label_detected text NULL,
  legible boolean NOT NULL DEFAULT true,
  laterality_mismatch boolean NOT NULL DEFAULT false,
  source_origin text NOT NULL DEFAULT 'ai' CHECK (source_origin IN ('ai', 'human_corrected')),
  original_ai_value_text text NULL,
  original_ai_unit text NULL,
  original_ai_eye text NULL,
  corrected_by uuid NULL REFERENCES public.usuarios_perfil(id) ON DELETE SET NULL,
  corrected_at timestamptz NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

-- Índices únicos parciales e índices de lectura
CREATE UNIQUE INDEX IF NOT EXISTS uq_csa_current_draft
  ON public.clinical_study_analyses (paciente_id, geclisa_as_id, geclisa_am_id)
  WHERE status = 'no_verificado' AND is_current = true;

CREATE UNIQUE INDEX IF NOT EXISTS uq_csa_current_verified
  ON public.clinical_study_analyses (paciente_id, geclisa_as_id, geclisa_am_id)
  WHERE status = 'verificado' AND is_current = true;

CREATE UNIQUE INDEX IF NOT EXISTS uq_csa_job_study
  ON public.clinical_study_analyses (job_id, geclisa_as_id, geclisa_am_id)
  WHERE job_id IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_csa_patient_status_date
  ON public.clinical_study_analyses (paciente_id, status, is_current, study_date DESC NULLS LAST);

CREATE INDEX IF NOT EXISTS idx_csm_analysis_eye_code
  ON public.clinical_study_metrics (analysis_id, eye, metric_code);

-- Triggers updated_at
DROP TRIGGER IF EXISTS trg_csa_set_updated_at ON public.clinical_study_analyses;
CREATE TRIGGER trg_csa_set_updated_at
  BEFORE UPDATE ON public.clinical_study_analyses
  FOR EACH ROW EXECUTE FUNCTION public.clinical_study_set_updated_at();

DROP TRIGGER IF EXISTS trg_csm_set_updated_at ON public.clinical_study_metrics;
CREATE TRIGGER trg_csm_set_updated_at
  BEFORE UPDATE ON public.clinical_study_metrics
  FOR EACH ROW EXECUTE FUNCTION public.clinical_study_set_updated_at();

-- RLS: acceso exclusivo desde FastAPI vía service_role tras validar autorización
ALTER TABLE public.clinical_study_analyses ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.clinical_study_metrics ENABLE ROW LEVEL SECURITY;

-- Vista de lectura exclusiva de métricas verificadas vigentes
CREATE OR REPLACE VIEW public.v_verified_clinical_metrics
WITH (security_invoker = true) AS
SELECT
  m.id AS metric_id,
  m.analysis_id,
  a.paciente_id,
  a.geclisa_as_id,
  a.geclisa_am_id,
  a.study_type,
  a.study_date,
  m.eye,
  m.metric_code,
  m.raw_name,
  m.value_numeric,
  m.value_text,
  m.unit,
  m.page,
  m.source_origin,
  a.verified_by,
  a.verified_at
FROM public.clinical_study_metrics m
JOIN public.clinical_study_analyses a
  ON a.id = m.analysis_id
WHERE a.status = 'verificado'
  AND a.is_current = true;

-- RPC atómica: persistencia/re-análisis IA con advisory lock por clave canónica
CREATE OR REPLACE FUNCTION public.upsert_clinical_study_analysis(
  p_paciente_id uuid,
  p_geclisa_as_id integer,
  p_geclisa_am_id integer,
  p_study_type text,
  p_study_date date,
  p_study_date_source text,
  p_conclusion_individual text,
  p_legibility_warnings jsonb,
  p_model_used_extraction text,
  p_model_used_reasoning text,
  p_degraded_fallback boolean,
  p_job_id text,
  p_metrics jsonb
)
RETURNS uuid
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
  v_am_id integer := COALESCE(p_geclisa_am_id, 1);
  v_existing_job_id uuid;
  v_verified_id uuid;
  v_analysis_id uuid;
  v_metric jsonb;
BEGIN
  PERFORM pg_advisory_xact_lock(
    hashtext(p_paciente_id::text || ':' || p_geclisa_as_id::text || ':' || v_am_id::text)
  );

  -- Idempotencia por job_id
  IF p_job_id IS NOT NULL AND p_job_id <> '' THEN
    SELECT id INTO v_existing_job_id
    FROM public.clinical_study_analyses
    WHERE job_id = p_job_id
      AND geclisa_as_id = p_geclisa_as_id
      AND geclisa_am_id = v_am_id
    LIMIT 1;
    IF v_existing_job_id IS NOT NULL THEN
      RETURN v_existing_job_id;
    END IF;
  END IF;

  -- Consultar si existe versión verificada vigente bajo lock
  SELECT id INTO v_verified_id
  FROM public.clinical_study_analyses
  WHERE paciente_id = p_paciente_id
    AND geclisa_as_id = p_geclisa_as_id
    AND geclisa_am_id = v_am_id
    AND status = 'verificado'
    AND is_current = true
  LIMIT 1;

  -- Reemplazar cualquier borrador no_verificado vigente previo
  DELETE FROM public.clinical_study_analyses
  WHERE paciente_id = p_paciente_id
    AND geclisa_as_id = p_geclisa_as_id
    AND geclisa_am_id = v_am_id
    AND status = 'no_verificado'
    AND is_current = true;

  INSERT INTO public.clinical_study_analyses (
    paciente_id,
    geclisa_as_id,
    geclisa_am_id,
    study_type,
    study_date,
    study_date_source,
    status,
    is_current,
    supersedes_analysis_id,
    conclusion_individual,
    legibility_warnings,
    model_used_extraction,
    model_used_reasoning,
    degraded_fallback,
    job_id
  )
  VALUES (
    p_paciente_id,
    p_geclisa_as_id,
    v_am_id,
    p_study_type,
    p_study_date,
    CASE WHEN p_study_date IS NULL THEN NULL ELSE COALESCE(p_study_date_source, 'pdf') END,
    'no_verificado',
    true,
    v_verified_id,
    COALESCE(p_conclusion_individual, ''),
    COALESCE(p_legibility_warnings, '[]'::jsonb),
    p_model_used_extraction,
    p_model_used_reasoning,
    COALESCE(p_degraded_fallback, false),
    NULLIF(p_job_id, '')
  )
  RETURNING id INTO v_analysis_id;

  IF p_metrics IS NOT NULL AND jsonb_typeof(p_metrics) = 'array' THEN
    FOR v_metric IN SELECT * FROM jsonb_array_elements(p_metrics)
    LOOP
      INSERT INTO public.clinical_study_metrics (
        analysis_id,
        eye,
        metric_code,
        raw_name,
        value_numeric,
        value_text,
        unit,
        page,
        raw_laterality_label_detected,
        legible,
        laterality_mismatch,
        source_origin
      )
      VALUES (
        v_analysis_id,
        v_metric->>'eye',
        COALESCE(v_metric->>'metric_code', 'unmapped'),
        COALESCE(v_metric->>'raw_name', ''),
        CASE
          WHEN v_metric->>'value_numeric' IS NULL OR v_metric->>'value_numeric' = ''
            THEN NULL
          ELSE (v_metric->>'value_numeric')::double precision
        END,
        COALESCE(v_metric->>'value_text', ''),
        NULLIF(v_metric->>'unit', ''),
        CASE
          WHEN v_metric->>'page' IS NULL OR v_metric->>'page' = ''
            THEN NULL
          ELSE (v_metric->>'page')::integer
        END,
        NULLIF(v_metric->>'raw_laterality_label_detected', ''),
        COALESCE((v_metric->>'legible')::boolean, true),
        COALESCE((v_metric->>'laterality_mismatch')::boolean, false),
        'ai'
      );
    END LOOP;
  END IF;

  RETURN v_analysis_id;
END;
$$;

-- RPC atómica: aprobación médica a estado 'verificado'
CREATE OR REPLACE FUNCTION public.verify_clinical_study_analysis(
  p_analysis_id uuid,
  p_physician_id uuid,
  p_expected_updated_at timestamptz,
  p_acknowledged_metric_ids uuid[] DEFAULT ARRAY[]::uuid[]
)
RETURNS timestamptz
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
  v_row public.clinical_study_analyses%ROWTYPE;
  v_unacked_count integer;
  v_ack_ids uuid[] := COALESCE(p_acknowledged_metric_ids, ARRAY[]::uuid[]);
  v_new_updated_at timestamptz;
BEGIN
  SELECT * INTO v_row
  FROM public.clinical_study_analyses
  WHERE id = p_analysis_id
  FOR UPDATE;

  IF NOT FOUND THEN
    RAISE EXCEPTION 'NOT_FOUND: Análisis no encontrado';
  END IF;

  PERFORM pg_advisory_xact_lock(
    hashtext(v_row.paciente_id::text || ':' || v_row.geclisa_as_id::text || ':' || v_row.geclisa_am_id::text)
  );

  IF v_row.status <> 'no_verificado' OR NOT v_row.is_current THEN
    RAISE EXCEPTION 'CONFLICT: Solo se puede aprobar un borrador no_verificado vigente';
  END IF;

  IF p_expected_updated_at IS NOT NULL
     AND date_trunc('milliseconds', v_row.updated_at) <> date_trunc('milliseconds', p_expected_updated_at) THEN
    RAISE EXCEPTION 'CONFLICT: El análisis fue modificado por otro usuario';
  END IF;

  SELECT COUNT(*) INTO v_unacked_count
  FROM public.clinical_study_metrics
  WHERE analysis_id = p_analysis_id
    AND laterality_mismatch = true
    AND NOT (id = ANY(v_ack_ids));

  IF v_unacked_count > 0 THEN
    RAISE EXCEPTION 'UNPROCESSABLE: Existen métricas con alerta de lateralidad sin confirmar';
  END IF;

  -- Desactivar versión verificada vigente previa (si existe)
  UPDATE public.clinical_study_analyses
  SET is_current = false
  WHERE paciente_id = v_row.paciente_id
    AND geclisa_as_id = v_row.geclisa_as_id
    AND geclisa_am_id = v_row.geclisa_am_id
    AND status = 'verificado'
    AND is_current = true
    AND id <> p_analysis_id;

  UPDATE public.clinical_study_analyses
  SET
    status = 'verificado',
    is_current = true,
    verified_by = p_physician_id,
    verified_at = now(),
    laterality_acknowledged_by = CASE
      WHEN array_length(v_ack_ids, 1) > 0 THEN p_physician_id
      ELSE laterality_acknowledged_by
    END,
    laterality_acknowledged_at = CASE
      WHEN array_length(v_ack_ids, 1) > 0 THEN now()
      ELSE laterality_acknowledged_at
    END
  WHERE id = p_analysis_id
  RETURNING updated_at INTO v_new_updated_at;

  RETURN v_new_updated_at;
END;
$$;
