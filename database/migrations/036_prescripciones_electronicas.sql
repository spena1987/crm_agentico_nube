-- ============================================================================
-- MIGRACIÓN 036: PRESCRIPCIONES ELECTRÓNICAS GECLISA v3.25 (LEY 27.553)
-- Crea public.prescripciones_electronicas, extiende prestadores / plantillas /
-- turnos_quirofano, registra módulo RBAC 'prescripciones' y bucket privado
-- 'prescripciones-pdfs'.
-- ============================================================================

-- 1. Tabla unificada de prescripciones electrónicas (receta, indicación, certificado)
CREATE TABLE IF NOT EXISTS public.prescripciones_electronicas (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tipo TEXT NOT NULL CHECK (tipo IN ('receta', 'indicacion', 'certificado')),
    origen TEXT NOT NULL CHECK (origen IN ('historia_clinica', 'asesoramiento', 'quirofano')),
    estado TEXT NOT NULL DEFAULT 'borrador_pendiente' CHECK (
        estado IN (
            'borrador_pendiente',
            'emitida_electronica',
            'emitida_fallback_local',
            'error_emision',
            'anulada'
        )
    ),
    idempotency_key TEXT NOT NULL UNIQUE,
    version INTEGER NOT NULL DEFAULT 1,
    locked_at TIMESTAMPTZ,
    watermark_ultimo_id INTEGER,

    paciente_id UUID NOT NULL REFERENCES public.pacientes(id) ON DELETE RESTRICT,
    consulta_id UUID REFERENCES public.consultas_oftalmo(id) ON DELETE SET NULL,
    asesoria_id UUID REFERENCES public.asesorias_quirurgicas(id) ON DELETE SET NULL,
    turno_quirofano_id UUID REFERENCES public.turnos_quirofano(id) ON DELETE SET NULL,
    emision_legacy_id UUID REFERENCES public.emisiones_indicaciones_geclisa(id) ON DELETE SET NULL,
    reemplaza_a_id UUID REFERENCES public.prescripciones_electronicas(id) ON DELETE SET NULL,
    grupo_lote_id UUID,

    prestador_asignado_id UUID NOT NULL REFERENCES public.prestadores(id) ON DELETE RESTRICT,
    prestador_original_id UUID REFERENCES public.prestadores(id) ON DELETE SET NULL,
    reasignado_por_id UUID REFERENCES public.usuarios_perfil(id) ON DELETE SET NULL,
    reasignado_at TIMESTAMPTZ,
    creado_por_id UUID NOT NULL REFERENCES public.usuarios_perfil(id) ON DELETE RESTRICT,
    firmado_por_medico_id UUID REFERENCES public.prestadores(id) ON DELETE RESTRICT,
    anulado_por_id UUID REFERENCES public.prestadores(id) ON DELETE RESTRICT,

    geclisa_ficha_id INTEGER,
    geclisa_receta_id INTEGER,
    geclisa_im_id INTEGER,
    geclisa_pim_id INTEGER,

    titulo_documento TEXT,
    diagnostico TEXT,
    plan_id INTEGER,
    os_plan TEXT,
    nro_afiliado TEXT,
    esp_id INTEGER,
    detalle_medicamentos_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    texto_indicacion TEXT,

    link_electronico TEXT,
    links_electronicos_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    pdf_storage_path TEXT,
    fallback_motivo TEXT,
    ultimo_error TEXT,

    whatsapp_status TEXT NOT NULL DEFAULT 'pendiente' CHECK (
        whatsapp_status IN ('pendiente', 'enviado', 'fallido', 'no_requerido')
    ),
    whatsapp_mensaje_id TEXT,
    whatsapp_error TEXT,

    anulado_at TIMESTAMPTZ,
    motivo_anulacion TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc'::text, now()),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc'::text, now())
);

CREATE INDEX IF NOT EXISTS idx_presc_elec_bandeja
    ON public.prescripciones_electronicas (estado, prestador_asignado_id, created_at);
CREATE INDEX IF NOT EXISTS idx_presc_elec_paciente
    ON public.prescripciones_electronicas (paciente_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_presc_elec_consulta
    ON public.prescripciones_electronicas (consulta_id);
CREATE INDEX IF NOT EXISTS idx_presc_elec_asesoria
    ON public.prescripciones_electronicas (asesoria_id);
CREATE INDEX IF NOT EXISTS idx_presc_elec_turno_qx
    ON public.prescripciones_electronicas (turno_quirofano_id);
CREATE INDEX IF NOT EXISTS idx_presc_elec_emision_legacy
    ON public.prescripciones_electronicas (emision_legacy_id);

-- Trigger updated_at
CREATE OR REPLACE FUNCTION public.tg_prescripciones_electronicas_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = timezone('utc'::text, now());
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_prescripciones_electronicas_updated_at ON public.prescripciones_electronicas;
CREATE TRIGGER trg_prescripciones_electronicas_updated_at
    BEFORE UPDATE ON public.prescripciones_electronicas
    FOR EACH ROW
    EXECUTE FUNCTION public.tg_prescripciones_electronicas_updated_at();

-- 2. Extensiones sobre prestadores, plantillas_indicaciones_crm y turnos_quirofano
ALTER TABLE public.prestadores
    ADD COLUMN IF NOT EXISTS usuario_perfil_id UUID REFERENCES public.usuarios_perfil(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS geclisa_username TEXT,
    ADD COLUMN IF NOT EXISTS id_refeps TEXT,
    ADD COLUMN IF NOT EXISTS sexo TEXT CHECK (sexo IN ('M', 'F')),
    ADD COLUMN IF NOT EXISTS esp_id_default INTEGER DEFAULT 37;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conname = 'uq_prestadores_usuario_perfil_id'
    ) THEN
        ALTER TABLE public.prestadores
            ADD CONSTRAINT uq_prestadores_usuario_perfil_id UNIQUE (usuario_perfil_id);
    END IF;
END $$;

ALTER TABLE public.plantillas_indicaciones_crm
    ADD COLUMN IF NOT EXISTS tipo_prescripcion TEXT NOT NULL DEFAULT 'indicacion'
        CHECK (tipo_prescripcion IN ('indicacion', 'certificado')),
    ADD COLUMN IF NOT EXISTS soporta_prescripcion_electronica BOOLEAN NOT NULL DEFAULT false;

ALTER TABLE public.turnos_quirofano
    ADD COLUMN IF NOT EXISTS indicaciones_postqx_prescripcion_id UUID
        REFERENCES public.prescripciones_electronicas(id) ON DELETE SET NULL;

-- 3. Registro del módulo RBAC 'prescripciones' y permisos por roles reales
INSERT INTO public.modulos (codigo, nombre, orden, activo, icono)
VALUES ('prescripciones', 'Prescripciones Electrónicas', 17, true, 'FileSignature')
ON CONFLICT (codigo) DO UPDATE
SET nombre = EXCLUDED.nombre,
    orden = EXCLUDED.orden,
    activo = EXCLUDED.activo,
    icono = EXCLUDED.icono;

INSERT INTO public.rol_permisos (rol_id, modulo_codigo, accion, permitido)
SELECT r.id, 'prescripciones', p.accion, true
FROM public.roles r
CROSS JOIN (
    VALUES ('ver'), ('crear_borrador'), ('firmar_emitir')
) AS p(accion)
WHERE (
    (r.codigo = 'admin' AND p.accion = 'ver')
    OR (r.codigo = 'medico' AND p.accion IN ('ver', 'crear_borrador', 'firmar_emitir'))
    OR (r.codigo IN ('recepcion', 'monitor_quirofano', 'jefe_asesoramiento') AND p.accion IN ('ver', 'crear_borrador'))
    OR (r.codigo = 'auditor' AND p.accion = 'ver')
)
ON CONFLICT (rol_id, modulo_codigo, accion) DO UPDATE
SET permitido = EXCLUDED.permitido;

-- 4. RLS deny-all para acceso directo de clientes (acceso exclusivo vía FastAPI service_role)
ALTER TABLE public.prescripciones_electronicas ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "Deny direct client access on prescripciones_electronicas" ON public.prescripciones_electronicas;
CREATE POLICY "Deny direct client access on prescripciones_electronicas"
    ON public.prescripciones_electronicas
    AS RESTRICTIVE
    FOR ALL
    TO authenticated, anon
    USING (false)
    WITH CHECK (false);

-- 5. Bucket privado de Supabase Storage 'prescripciones-pdfs' (retención legal 10 años)
INSERT INTO storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
VALUES (
    'prescripciones-pdfs',
    'prescripciones-pdfs',
    false,
    10485760,
    ARRAY['application/pdf']::text[]
)
ON CONFLICT (id) DO UPDATE
SET public = false,
    file_size_limit = EXCLUDED.file_size_limit,
    allowed_mime_types = EXCLUDED.allowed_mime_types;

DROP POLICY IF EXISTS "Deny direct client access on prescripciones-pdfs" ON storage.objects;
CREATE POLICY "Deny direct client access on prescripciones-pdfs"
    ON storage.objects
    AS RESTRICTIVE
    FOR ALL
    TO authenticated, anon
    USING (bucket_id <> 'prescripciones-pdfs')
    WITH CHECK (bucket_id <> 'prescripciones-pdfs');
