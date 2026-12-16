-- Migración idempotente RBAC para habilitar /mis-pacientes exclusivamente al rol médico
-- manteniendo /agenda-geclisa y asesoramiento-recepcion (RecepcionPacientesDia) intactos para recepción.

DO $$
DECLARE
    v_rol_medico_id UUID;
BEGIN
    SELECT id INTO v_rol_medico_id
    FROM public.roles
    WHERE lower(codigo) = 'medico'
    LIMIT 1;

    IF v_rol_medico_id IS NOT NULL THEN
        UPDATE public.roles
        SET landing_page = '/mis-pacientes'
        WHERE id = v_rol_medico_id;

        INSERT INTO public.rol_permisos (rol_id, modulo_codigo, accion, permitido)
        VALUES
            (v_rol_medico_id, 'mis-pacientes', 'ver', true),
            (v_rol_medico_id, 'mis-pacientes', 'gestionar_estado', true),
            (v_rol_medico_id, 'mis-pacientes', 'configurar_filtros', true)
        ON CONFLICT (rol_id, modulo_codigo, accion)
        DO UPDATE SET permitido = EXCLUDED.permitido;

        -- Ocultar agenda-geclisa y asesoramiento-recepcion únicamente al rol médico
        UPDATE public.rol_permisos
        SET permitido = false
        WHERE rol_id = v_rol_medico_id
          AND modulo_codigo IN ('agenda-geclisa', 'asesoramiento-recepcion');
    END IF;
END $$;
