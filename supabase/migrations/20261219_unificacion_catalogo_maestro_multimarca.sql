-- Migración aditiva e idempotente: Unificación multimarca del catálogo maestro LIO y trazabilidad GS1-128
-- Fase 1 de docs/designs/unificacion_multimarca_lio_geclisa.md

-- 1. Función IMMUTABLE de validación GS1 Mod-10 para GTIN-14
CREATE OR REPLACE FUNCTION public.fn_es_gtin14_mod10_valido(p_gtin text)
RETURNS boolean
LANGUAGE plpgsql
IMMUTABLE
AS $$
DECLARE
    v_sum integer;
    v_expected integer;
BEGIN
    IF p_gtin IS NULL OR p_gtin !~ '^[0-9]{14}$' THEN
        RETURN false;
    END IF;

    v_sum :=
        substring(p_gtin, 1, 1)::int * 3 +
        substring(p_gtin, 2, 1)::int * 1 +
        substring(p_gtin, 3, 1)::int * 3 +
        substring(p_gtin, 4, 1)::int * 1 +
        substring(p_gtin, 5, 1)::int * 3 +
        substring(p_gtin, 6, 1)::int * 1 +
        substring(p_gtin, 7, 1)::int * 3 +
        substring(p_gtin, 8, 1)::int * 1 +
        substring(p_gtin, 9, 1)::int * 3 +
        substring(p_gtin, 10, 1)::int * 1 +
        substring(p_gtin, 11, 1)::int * 3 +
        substring(p_gtin, 12, 1)::int * 1 +
        substring(p_gtin, 13, 1)::int * 3;

    v_expected := (10 - (v_sum % 10)) % 10;
    RETURN v_expected = substring(p_gtin, 14, 1)::int;
END;
$$;

-- 2. Columnas mínimas de validación e identidad externa en catalogo_maestro_gtin
ALTER TABLE public.catalogo_maestro_gtin
    ADD COLUMN IF NOT EXISTS estado_validacion varchar NOT NULL DEFAULT 'VALIDO',
    ADD COLUMN IF NOT EXISTS codigo_raw text,
    ADD COLUMN IF NOT EXISTS motivo_rechazo varchar,
    ADD COLUMN IF NOT EXISTS geclisa_te_id integer;

-- Permitir gtin_14 NULL solo para filas en PENDIENTE_REVISION / DESCARTADO sin GTIN válido
ALTER TABLE public.catalogo_maestro_gtin
    ALTER COLUMN gtin_14 DROP NOT NULL;

-- Eliminar defaults clínicos que contaminaban importaciones no-Alcon
ALTER TABLE public.catalogo_maestro_gtin
    ALTER COLUMN constante_a DROP DEFAULT,
    ALTER COLUMN acd_estimado DROP DEFAULT;

-- 3. Reclasificar filas heredadas de LIO sin familia asignada (evita bloquear VALIDATE CONSTRAINT)
UPDATE public.catalogo_maestro_gtin
SET estado_validacion = 'PENDIENTE_DATOS_CLINICOS',
    updated_at = now()
WHERE categoria = 'LIO'
  AND modelo_lio_id IS NULL
  AND estado_validacion = 'VALIDO';

-- 4. Constraints (NOT VALID -> VALIDATE CONSTRAINT)
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'chk_catalogo_estado_validacion') THEN
        ALTER TABLE public.catalogo_maestro_gtin
            ADD CONSTRAINT chk_catalogo_estado_validacion
            CHECK (estado_validacion IN ('VALIDO', 'PENDIENTE_REVISION', 'PENDIENTE_DATOS_CLINICOS', 'DESCARTADO')) NOT VALID;
    END IF;
    ALTER TABLE public.catalogo_maestro_gtin VALIDATE CONSTRAINT chk_catalogo_estado_validacion;

    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'chk_catalogo_gtin_14_mod10') THEN
        ALTER TABLE public.catalogo_maestro_gtin
            ADD CONSTRAINT chk_catalogo_gtin_14_mod10
            CHECK (gtin_14 IS NULL OR public.fn_es_gtin14_mod10_valido(gtin_14)) NOT VALID;
    END IF;
    ALTER TABLE public.catalogo_maestro_gtin VALIDATE CONSTRAINT chk_catalogo_gtin_14_mod10;

    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'chk_catalogo_gtin_req_activo') THEN
        ALTER TABLE public.catalogo_maestro_gtin
            ADD CONSTRAINT chk_catalogo_gtin_req_activo
            CHECK (estado_validacion NOT IN ('VALIDO', 'PENDIENTE_DATOS_CLINICOS') OR gtin_14 IS NOT NULL) NOT VALID;
    END IF;
    ALTER TABLE public.catalogo_maestro_gtin VALIDATE CONSTRAINT chk_catalogo_gtin_req_activo;

    -- Excepción legítima: lentes ICL / fáquicas / sulcus no siempre usan constante A SRK/T
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'chk_catalogo_lio_datos_clinicos') THEN
        ALTER TABLE public.catalogo_maestro_gtin
            ADD CONSTRAINT chk_catalogo_lio_datos_clinicos
            CHECK (
                categoria <> 'LIO'
                OR estado_validacion <> 'VALIDO'
                OR (
                    modelo_lio_id IS NOT NULL
                    AND dioptria IS NOT NULL
                    AND (
                        constante_a IS NOT NULL
                        OR coalesce(tipo_optica, '') ILIKE '%ICL%'
                        OR coalesce(tipo_optica, '') ILIKE '%fáquic%'
                        OR coalesce(tipo_optica, '') ILIKE '%faquic%'
                        OR coalesce(tipo_optica, '') ILIKE '%sulcus%'
                    )
                )
            ) NOT VALID;
    END IF;
    ALTER TABLE public.catalogo_maestro_gtin VALIDATE CONSTRAINT chk_catalogo_lio_datos_clinicos;
END;
$$;

-- 5. Constraint UNIQUE no parcial sobre geclisa_ele_id (compatible con PostgREST; NULLs no colisionan)
-- Nota: catalogo_maestro_gtin_gtin_14_key UNIQUE (gtin_14) ya existe en producción.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'uq_catalogo_geclisa_ele_id') THEN
        ALTER TABLE public.catalogo_maestro_gtin
            ADD CONSTRAINT uq_catalogo_geclisa_ele_id UNIQUE (geclisa_ele_id);
    END IF;
END;
$$;

CREATE INDEX IF NOT EXISTS idx_catalogo_estado_categoria_activo
    ON public.catalogo_maestro_gtin (estado_validacion, categoria, activo);

-- 6. RLS: no exponer públicamente la cola interna PENDIENTE_REVISION / DESCARTADO
DROP POLICY IF EXISTS "Lectura publica catalogo GTIN" ON public.catalogo_maestro_gtin;
CREATE POLICY "Lectura publica catalogo GTIN"
    ON public.catalogo_maestro_gtin
    FOR SELECT
    USING (estado_validacion = 'VALIDO' OR auth.role() = 'authenticated' OR auth.role() = 'service_role');

-- 7. Trazabilidad pasiva GS1 en turnos_quirofano (sin validación externa ANMAT aún)
ALTER TABLE public.turnos_quirofano
    ADD COLUMN IF NOT EXISTS lio_scan_payload_raw text,
    ADD COLUMN IF NOT EXISTS lio_scan_vencimiento_origen varchar,
    ADD COLUMN IF NOT EXISTS lio_scan_confirmado_por uuid,
    ADD COLUMN IF NOT EXISTS lio_scan_confirmado_at timestamptz;
