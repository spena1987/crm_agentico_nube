-- ============================================================================
-- Migración Fase 1: Ventana de Gracia (24 hs), Atribución Colaborador->Titular,
-- Ocupación en Antecedentes y Catálogos Abiertos (Alineación / Estereopsis)
-- Fecha: 2026-12-13
-- ============================================================================

-- 1. Columna grace_until e índice parcial de borradores activos en consultas_oftalmo
ALTER TABLE public.consultas_oftalmo
    ADD COLUMN IF NOT EXISTS grace_until TIMESTAMPTZ NULL;

CREATE INDEX IF NOT EXISTS idx_consultas_oftalmo_draft_paciente
    ON public.consultas_oftalmo (paciente_id)
    WHERE estado_legal = 'DRAFT';

-- 2. Atribución Colaborador -> Médico Titular en usuarios_perfil
ALTER TABLE public.usuarios_perfil
    ADD COLUMN IF NOT EXISTS medico_titular_id UUID NULL REFERENCES public.usuarios_perfil(id) ON DELETE SET NULL;

-- 3. Ocupación persistida en historias_clinicas_oftalmo (barra fija de antecedentes)
ALTER TABLE public.historias_clinicas_oftalmo
    ADD COLUMN IF NOT EXISTS ocupacion TEXT NOT NULL DEFAULT '';

-- 4. Tabla de ajustes globales escalares (ej. edit_window_hours)
CREATE TABLE IF NOT EXISTS public.hce_ajustes_globales (
    clave TEXT PRIMARY KEY,
    valor JSONB NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_by UUID NULL
);

ALTER TABLE public.hce_ajustes_globales ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "hce_ajustes_globales_select_auth" ON public.hce_ajustes_globales;
CREATE POLICY "hce_ajustes_globales_select_auth"
    ON public.hce_ajustes_globales
    FOR SELECT
    TO authenticated
    USING (true);

DROP POLICY IF EXISTS "hce_ajustes_globales_write_service" ON public.hce_ajustes_globales;
CREATE POLICY "hce_ajustes_globales_write_service"
    ON public.hce_ajustes_globales
    FOR ALL
    TO service_role
    USING (true)
    WITH CHECK (true);

INSERT INTO public.hce_ajustes_globales (clave, valor)
VALUES ('edit_window_hours', '{"hours": 24}'::jsonb)
ON CONFLICT (clave) DO NOTHING;

-- 5. Trigger de inmutabilidad con ventana de gracia y whitelist de metadata Geclisa
CREATE OR REPLACE FUNCTION public.fn_proteger_consulta_firmada()
RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
    en_ventana_gracia BOOLEAN;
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

        -- Invariancia estricta de identidad y metadatos legales durante cualquier UPDATE post-cierre
        IF (
            NEW.paciente_id IS DISTINCT FROM OLD.paciente_id OR
            NEW.historia_id IS DISTINCT FROM OLD.historia_id OR
            NEW.signed_at IS DISTINCT FROM OLD.signed_at OR
            NEW.grace_until IS DISTINCT FROM OLD.grace_until OR
            NEW.profesional_user_id IS DISTINCT FROM OLD.profesional_user_id
        ) THEN
            RAISE EXCEPTION 'No se pueden alterar metadatos legales ni ventana de gracia de una consulta firmada';
        END IF;

        en_ventana_gracia := (
            OLD.estado_legal = 'SIGNED'
            AND NEW.estado_legal = 'SIGNED'
            AND OLD.grace_until IS NOT NULL
            AND now() < OLD.grace_until
        );

        IF NOT en_ventana_gracia THEN
            -- Fuera de ventana de gracia: solo se permiten transición SIGNED->AMENDED y columnas de sincronización Geclisa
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
                NEW.signature_sha256 IS DISTINCT FROM OLD.signature_sha256 OR
                NEW.signature_version IS DISTINCT FROM OLD.signature_version
            ) THEN
                RAISE EXCEPTION 'Consulta firmada/enmendada es inmutable en sus campos clínicos fuera de la ventana de edición';
            END IF;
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

-- 6. Catálogos abiertos (alineacion, estereopsis) y nuevos defaults en hce_config_catalogos
INSERT INTO public.hce_config_catalogos (clave, items)
VALUES
    ('alineacion', '[]'::jsonb),
    ('estereopsis', '[]'::jsonb)
ON CONFLICT (clave) DO NOTHING;

-- Agregar diagnósticos nuevos de forma idempotente si no existen
DO $$
DECLARE
    curr_dx jsonb;
    next_orden int;
BEGIN
    SELECT items INTO curr_dx FROM public.hce_config_catalogos WHERE clave = 'diagnosticos_presuntivos';
    IF curr_dx IS NOT NULL THEN
        SELECT COALESCE(MAX((elem->>'orden')::int), 0) INTO next_orden FROM jsonb_array_elements(curr_dx) elem;

        IF NOT EXISTS (
            SELECT 1 FROM jsonb_array_elements(curr_dx) elem
            WHERE lower(elem->>'label') = 'examen oftalmológico normal'
        ) THEN
            next_orden := next_orden + 1;
            curr_dx := curr_dx || jsonb_build_array(
                jsonb_build_object(
                    'id', 'dx_examen_normal',
                    'label', 'Examen oftalmológico normal',
                    'grupo', 'Generales',
                    'activo', true,
                    'orden', next_orden
                )
            );
        END IF;

        IF NOT EXISTS (
            SELECT 1 FROM jsonb_array_elements(curr_dx) elem
            WHERE lower(elem->>'label') = 'diabetes sin retinopatía diabética'
        ) THEN
            next_orden := next_orden + 1;
            curr_dx := curr_dx || jsonb_build_array(
                jsonb_build_object(
                    'id', 'dx_dm_sin_rd',
                    'label', 'Diabetes sin retinopatía diabética',
                    'grupo', 'Retina y Mácula',
                    'activo', true,
                    'orden', next_orden
                )
            );
        END IF;

        UPDATE public.hce_config_catalogos
        SET items = curr_dx, updated_at = now()
        WHERE clave = 'diagnosticos_presuntivos';
    END IF;
END $$;

-- Asegurar arm_cicloplejia, queratometria y conducta en Control de rutina sin pisar personalizaciones
DO $$
DECLARE
    curr_motivos jsonb;
    updated_motivos jsonb := '[]'::jsonb;
    m jsonb;
    cuadros jsonb;
    k text;
BEGIN
    SELECT items INTO curr_motivos FROM public.hce_config_catalogos WHERE clave = 'motivos';
    IF curr_motivos IS NOT NULL THEN
        FOR m IN SELECT * FROM jsonb_array_elements(curr_motivos)
        LOOP
            IF (m->>'id' = 'mot_control_rutina' OR lower(m->>'label') = 'control de rutina') THEN
                cuadros := COALESCE(m->'cuadros_default', '[]'::jsonb);
                FOREACH k IN ARRAY ARRAY['arm_cicloplejia', 'queratometria', 'conducta']
                LOOP
                    IF NOT (cuadros @> to_jsonb(k)) THEN
                        cuadros := cuadros || jsonb_build_array(k);
                    END IF;
                END LOOP;
                m := jsonb_set(m, '{cuadros_default}', cuadros);
            END IF;
            updated_motivos := updated_motivos || jsonb_build_array(m);
        END LOOP;

        UPDATE public.hce_config_catalogos
        SET items = updated_motivos, updated_at = now()
        WHERE clave = 'motivos';
    END IF;
END $$;
