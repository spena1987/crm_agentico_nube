-- Migración: Emisión Delegada de Recetas e Indicaciones Electrónicas (Híbrido C + B)
-- Fecha: 2026-12-30
-- Descripción:
--   1. Columnas de auditoría separada y estado externo en public.prescripciones_electronicas
--   2. Opt-in explícito de delegación en public.prestadores (DEFAULT false)
--   3. Campo geclisa_username opcional en public.usuarios_perfil (Camino C sin fila en prestadores)
--   4. Tabla append-only public.prescripciones_auditoria_delegada con trigger bloqueante
--   5. Permisos RBAC prescripciones:emitir_delegado y prescripciones:anular_delegado (permitido = false por defecto)

BEGIN;

-- 1. Auditoría separada y estados externos en prescripciones_electronicas
ALTER TABLE public.prescripciones_electronicas
    ADD COLUMN IF NOT EXISTS emitido_por_usuario_id UUID NULL REFERENCES public.usuarios_perfil(id),
    ADD COLUMN IF NOT EXISTS anulado_por_usuario_id UUID NULL REFERENCES public.usuarios_perfil(id),
    ADD COLUMN IF NOT EXISTS es_delegada BOOLEAN NOT NULL DEFAULT false,
    ADD COLUMN IF NOT EXISTS modo_emision TEXT NOT NULL DEFAULT 'directa_medico',
    ADD COLUMN IF NOT EXISTS estado_emision_externa TEXT NOT NULL DEFAULT 'confirmada',
    ADD COLUMN IF NOT EXISTS estado_anulacion_externa TEXT NOT NULL DEFAULT 'no_aplica',
    ADD COLUMN IF NOT EXISTS anulacion_externa_error TEXT NULL;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'chk_prescripciones_modo_emision'
    ) THEN
        ALTER TABLE public.prescripciones_electronicas
            ADD CONSTRAINT chk_prescripciones_modo_emision
            CHECK (modo_emision IN ('directa_medico', 'delegada_nativa', 'delegada_sesion_redis'));
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'chk_prescripciones_estado_emision_externa'
    ) THEN
        ALTER TABLE public.prescripciones_electronicas
            ADD CONSTRAINT chk_prescripciones_estado_emision_externa
            CHECK (estado_emision_externa IN ('pendiente', 'confirmada', 'fallida', 'requiere_revision'));
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'chk_prescripciones_estado_anulacion_externa'
    ) THEN
        ALTER TABLE public.prescripciones_electronicas
            ADD CONSTRAINT chk_prescripciones_estado_anulacion_externa
            CHECK (estado_anulacion_externa IN ('no_aplica', 'pendiente', 'confirmada', 'fallida'));
    END IF;
END $$;

CREATE INDEX IF NOT EXISTS idx_prescripciones_emitido_por_usuario
    ON public.prescripciones_electronicas (emitido_por_usuario_id)
    WHERE emitido_por_usuario_id IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_prescripciones_anulado_por_usuario
    ON public.prescripciones_electronicas (anulado_por_usuario_id)
    WHERE anulado_por_usuario_id IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_prescripciones_delegada_estado_ext
    ON public.prescripciones_electronicas (estado_emision_externa, estado_anulacion_externa)
    WHERE es_delegada = true;

-- 2. Opt-in explícito de delegación en prestadores (DEFAULT false)
ALTER TABLE public.prestadores
    ADD COLUMN IF NOT EXISTS permite_emision_delegada BOOLEAN NOT NULL DEFAULT false,
    ADD COLUMN IF NOT EXISTS delegacion_habilitada_por UUID NULL REFERENCES public.usuarios_perfil(id),
    ADD COLUMN IF NOT EXISTS delegacion_habilitada_at TIMESTAMPTZ NULL;

-- 3. Campo opcional geclisa_username en usuarios_perfil para coordinadores (Camino C)
ALTER TABLE public.usuarios_perfil
    ADD COLUMN IF NOT EXISTS geclisa_username TEXT NULL;

-- 4. Tabla append-only de auditoría delegada
CREATE TABLE IF NOT EXISTS public.prescripciones_auditoria_delegada (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    prescripcion_id UUID NULL REFERENCES public.prescripciones_electronicas(id) ON DELETE SET NULL,
    accion TEXT NOT NULL CHECK (
        accion IN (
            'emision',
            'anulacion',
            'login_sesion_delegada',
            'logout_sesion_delegada',
            'cambio_flag_delegacion',
            'forzar_whatsapp'
        )
    ),
    operador_usuario_id UUID NOT NULL REFERENCES public.usuarios_perfil(id),
    prestador_id UUID NULL REFERENCES public.prestadores(id),
    modo_emision TEXT NULL,
    resultado TEXT NOT NULL CHECK (resultado IN ('ok', 'error', 'timeout')),
    http_status INTEGER NULL,
    detalle_error TEXT NULL,
    ip_origen TEXT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_presc_audit_delegada_presc_created
    ON public.prescripciones_auditoria_delegada (prescripcion_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_presc_audit_delegada_operador_created
    ON public.prescripciones_auditoria_delegada (operador_usuario_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_presc_audit_delegada_prestador_created
    ON public.prescripciones_auditoria_delegada (prestador_id, created_at DESC);

-- Inmutabilidad append-only a nivel PostgreSQL
CREATE OR REPLACE FUNCTION public.prevent_prescripciones_auditoria_delegada_mutation()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    RAISE EXCEPTION 'prescripciones_auditoria_delegada es una tabla inmutable (append-only).';
END;
$$;

DROP TRIGGER IF EXISTS trg_presc_audit_delegada_immutable ON public.prescripciones_auditoria_delegada;
CREATE TRIGGER trg_presc_audit_delegada_immutable
    BEFORE UPDATE OR DELETE ON public.prescripciones_auditoria_delegada
    FOR EACH ROW
    EXECUTE FUNCTION public.prevent_prescripciones_auditoria_delegada_mutation();

REVOKE UPDATE, DELETE ON public.prescripciones_auditoria_delegada FROM anon, authenticated;

ALTER TABLE public.prescripciones_auditoria_delegada ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "presc_audit_delegada_select_authenticated" ON public.prescripciones_auditoria_delegada;
CREATE POLICY "presc_audit_delegada_select_authenticated"
    ON public.prescripciones_auditoria_delegada
    FOR SELECT
    TO authenticated
    USING (true);

DROP POLICY IF EXISTS "presc_audit_delegada_insert_service" ON public.prescripciones_auditoria_delegada;
CREATE POLICY "presc_audit_delegada_insert_service"
    ON public.prescripciones_auditoria_delegada
    FOR INSERT
    TO service_role
    WITH CHECK (true);

-- 5. Sembrar permisos RBAC (permitido = false por defecto, opt-in desde Ajustes)
INSERT INTO public.rol_permisos (rol_id, modulo_codigo, accion, permitido)
SELECT r.id, 'prescripciones', a.accion, false
FROM public.roles r
CROSS JOIN (VALUES ('emitir_delegado'), ('anular_delegado')) AS a(accion)
WHERE NOT EXISTS (
    SELECT 1
    FROM public.rol_permisos rp
    WHERE rp.rol_id = r.id
      AND rp.modulo_codigo = 'prescripciones'
      AND rp.accion = a.accion
);

COMMIT;
