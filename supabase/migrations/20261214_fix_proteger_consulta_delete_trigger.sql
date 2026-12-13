-- Fix: en BEFORE DELETE sobre borradores (DRAFT), NEW es NULL y el trigger cancelaba silenciosamente el DELETE.
-- Debe retornar OLD cuando TG_OP = 'DELETE'.

CREATE OR REPLACE FUNCTION public.fn_proteger_consulta_firmada()
RETURNS TRIGGER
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

    IF TG_OP = 'DELETE' THEN
        RETURN OLD;
    END IF;
    RETURN NEW;
END;
$$;
