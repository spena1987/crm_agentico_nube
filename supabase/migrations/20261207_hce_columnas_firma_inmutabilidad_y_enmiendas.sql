-- ============================================================================
-- Migración: Columnas de firma electrónica, inmutabilidad legal, enmiendas y auditoría HCE
-- (Aplica esquema faltante de migración 024 manteniendo trigger actualizado)
-- Fecha: 2026-12-07
-- ============================================================================

-- 0. Asegurar columna nro_afiliado en public.pacientes
ALTER TABLE public.pacientes
    ADD COLUMN IF NOT EXISTS nro_afiliado VARCHAR(100);

-- 1. Ampliar public.consultas_oftalmo con metadatos de firma e inmutabilidad legal
ALTER TABLE public.consultas_oftalmo
    ADD COLUMN IF NOT EXISTS estado_legal VARCHAR(20) DEFAULT 'DRAFT' NOT NULL,
    ADD COLUMN IF NOT EXISTS profesional_user_id UUID REFERENCES public.usuarios_perfil(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS profesional_matricula VARCHAR(50),
    ADD COLUMN IF NOT EXISTS signed_at TIMESTAMP WITH TIME ZONE,
    ADD COLUMN IF NOT EXISTS signature_sha256 VARCHAR(64),
    ADD COLUMN IF NOT EXISTS geclisa_sync_status VARCHAR(20) DEFAULT 'PENDING';

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'chk_consultas_oftalmo_estado_legal'
    ) THEN
        ALTER TABLE public.consultas_oftalmo
            ADD CONSTRAINT chk_consultas_oftalmo_estado_legal
            CHECK (estado_legal IN ('DRAFT', 'SIGNED', 'AMENDED'));
    END IF;
END $$;

CREATE INDEX IF NOT EXISTS idx_consultas_oftalmo_estado_legal ON public.consultas_oftalmo(estado_legal);
CREATE INDEX IF NOT EXISTS idx_consultas_oftalmo_profesional ON public.consultas_oftalmo(profesional_user_id);

-- 2. Tabla de Adendas / Enmiendas foliadas (Ley 26.529 Art. 15)
CREATE TABLE IF NOT EXISTS public.consultas_oftalmo_enmiendas (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    consulta_id UUID NOT NULL REFERENCES public.consultas_oftalmo(id) ON DELETE RESTRICT,
    paciente_id UUID NOT NULL REFERENCES public.pacientes(id) ON DELETE RESTRICT,
    profesional_user_id UUID REFERENCES public.usuarios_perfil(id) ON DELETE SET NULL,
    profesional_nombre VARCHAR(150) NOT NULL,
    profesional_matricula VARCHAR(50),
    motivo_enmienda TEXT NOT NULL,
    texto_adenda TEXT NOT NULL,
    signature_sha256 VARCHAR(64) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT timezone('utc'::text, now()) NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_consultas_enmiendas_consulta ON public.consultas_oftalmo_enmiendas(consulta_id);
CREATE INDEX IF NOT EXISTS idx_consultas_enmiendas_paciente ON public.consultas_oftalmo_enmiendas(paciente_id);
CREATE INDEX IF NOT EXISTS idx_consultas_enmiendas_created_at ON public.consultas_oftalmo_enmiendas(created_at DESC);

-- 3. Tabla inmutable de logs de auditoría HCE (Ley 25.326)
CREATE TABLE IF NOT EXISTS public.hce_audit_logs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    entidad VARCHAR(50) NOT NULL,
    entidad_id UUID,
    paciente_id UUID NOT NULL REFERENCES public.pacientes(id) ON DELETE CASCADE,
    usuario_id UUID REFERENCES public.usuarios_perfil(id) ON DELETE SET NULL,
    usuario_nombre VARCHAR(150),
    accion VARCHAR(30) NOT NULL,
    ip_address VARCHAR(45),
    user_agent TEXT,
    detalles JSONB DEFAULT '{}'::jsonb NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT timezone('utc'::text, now()) NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_hce_audit_paciente ON public.hce_audit_logs(paciente_id);
CREATE INDEX IF NOT EXISTS idx_hce_audit_entidad ON public.hce_audit_logs(entidad, entidad_id);
CREATE INDEX IF NOT EXISTS idx_hce_audit_usuario ON public.hce_audit_logs(usuario_id);
CREATE INDEX IF NOT EXISTS idx_hce_audit_created ON public.hce_audit_logs(created_at DESC);

-- 4. Reforzar trigger de inmutabilidad para proteger UPDATE y DELETE de consultas SIGNED / AMENDED
CREATE OR REPLACE FUNCTION public.fn_proteger_consulta_firmada()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    IF OLD.estado_legal IN ('SIGNED', 'AMENDED') THEN
        IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'Operación denegada: No es legalmente admisible eliminar una consulta médica firmada o cerrada (Ley 26.529). Debe registrar una adenda o enmienda foliada.';
        END IF;

        IF NEW.estado_legal NOT IN ('SIGNED', 'AMENDED') THEN
            RAISE EXCEPTION 'No se puede revertir el estado legal de una consulta firmada';
        END IF;
        IF OLD.estado_legal = 'AMENDED' AND NEW.estado_legal = 'SIGNED' THEN
            RAISE EXCEPTION 'No se puede revertir una consulta enmendada';
        END IF;

        IF (
            NEW.fecha IS DISTINCT FROM OLD.fecha OR
            NEW.tipo IS DISTINCT FROM OLD.tipo OR
            NEW.motivo_consulta IS DISTINCT FROM OLD.motivo_consulta OR
            NEW.motivos_consulta IS DISTINCT FROM OLD.motivos_consulta OR
            NEW.cuadros_activos IS DISTINCT FROM OLD.cuadros_activos OR
            NEW.derivado_por IS DISTINCT FROM OLD.derivado_por OR
            NEW.ocupacion IS DISTINCT FROM OLD.ocupacion OR
            NEW.agudeza_visual IS DISTINCT FROM OLD.agudeza_visual OR
            NEW.refraccion IS DISTINCT FROM OLD.refraccion OR
            NEW.lentes_anteriores IS DISTINCT FROM OLD.lentes_anteriores OR
            NEW.estabilidad_refractiva IS DISTINCT FROM OLD.estabilidad_refractiva OR
            NEW.arm_cicloplejia IS DISTINCT FROM OLD.arm_cicloplejia OR
            NEW.queratometria IS DISTINCT FROM OLD.queratometria OR
            NEW.presion_intraocular IS DISTINCT FROM OLD.presion_intraocular OR
            NEW.lentes_contacto IS DISTINCT FROM OLD.lentes_contacto OR
            NEW.examen_sensoriomotor IS DISTINCT FROM OLD.examen_sensoriomotor OR
            NEW.superficie_ocular IS DISTINCT FROM OLD.superficie_ocular OR
            NEW.biomicroscopia IS DISTINCT FROM OLD.biomicroscopia OR
            NEW.fondo_ojo IS DISTINCT FROM OLD.fondo_ojo OR
            NEW.conducta IS DISTINCT FROM OLD.conducta OR
            NEW.datos_postop IS DISTINCT FROM OLD.datos_postop OR
            NEW.indicaciones_texto IS DISTINCT FROM OLD.indicaciones_texto OR
            NEW.proximo_control IS DISTINCT FROM OLD.proximo_control OR
            NEW.observaciones_consulta IS DISTINCT FROM OLD.observaciones_consulta OR
            NEW.profesional_user_id IS DISTINCT FROM OLD.profesional_user_id OR
            NEW.signed_at IS DISTINCT FROM OLD.signed_at OR
            NEW.signature_sha256 IS DISTINCT FROM OLD.signature_sha256 OR
            NEW.signature_version IS DISTINCT FROM OLD.signature_version
        ) THEN
            RAISE EXCEPTION 'Consulta firmada/enmendada es inmutable en sus campos clínicos';
        END IF;
    END IF;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_consultas_oftalmo_inmutabilidad ON public.consultas_oftalmo;
CREATE TRIGGER trg_consultas_oftalmo_inmutabilidad
    BEFORE UPDATE OR DELETE ON public.consultas_oftalmo
    FOR EACH ROW
    EXECUTE FUNCTION public.fn_proteger_consulta_firmada();

-- 5. RLS para enmiendas y audit logs
ALTER TABLE public.consultas_oftalmo_enmiendas ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.hce_audit_logs ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "Permitir lectura enmiendas para usuarios autenticados" ON public.consultas_oftalmo_enmiendas;
CREATE POLICY "Permitir lectura enmiendas para usuarios autenticados"
    ON public.consultas_oftalmo_enmiendas FOR SELECT
    TO authenticated
    USING (true);

DROP POLICY IF EXISTS "Permitir insertar enmiendas para usuarios autenticados" ON public.consultas_oftalmo_enmiendas;
CREATE POLICY "Permitir insertar enmiendas para usuarios autenticados"
    ON public.consultas_oftalmo_enmiendas FOR INSERT
    TO authenticated
    WITH CHECK (true);

DROP POLICY IF EXISTS "Permitir lectura audit logs para usuarios autenticados" ON public.hce_audit_logs;
CREATE POLICY "Permitir lectura audit logs para usuarios autenticados"
    ON public.hce_audit_logs FOR SELECT
    TO authenticated
    USING (true);

DROP POLICY IF EXISTS "Permitir insertar audit logs para usuarios autenticados" ON public.hce_audit_logs;
CREATE POLICY "Permitir insertar audit logs para usuarios autenticados"
    ON public.hce_audit_logs FOR INSERT
    TO authenticated
    WITH CHECK (true);
