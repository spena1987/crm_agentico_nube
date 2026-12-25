-- Fase 1: Tabla public.turnos_dilatacion, RPC atomica set_turno_dilatacion, RLS, Realtime y permisos RBAC

CREATE TABLE IF NOT EXISTS public.turnos_dilatacion (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    fecha date NOT NULL,
    slot_key text NOT NULL,
    turno_id bigint NULL,
    me_id bigint NULL,
    ficha_id bigint NULL,
    geclisa_pre_id integer NOT NULL,
    estado text NULL CHECK (estado IS NULL OR estado IN ('DILATANDO', 'DILATAR_CON_CICLO', 'DILATADO')),
    iniciado_at timestamptz NULL,
    dilatado_at timestamptz NULL,
    cleared_at timestamptz NULL,
    cleared_reason text NULL,
    paciente_nombre text NOT NULL,
    hora_turno text NULL,
    prestador_nombre text NULL,
    ubic_id integer NULL,
    ubicacion_nombre text NULL,
    cons_id integer NULL,
    consultorio_nombre text NULL,
    updated_by uuid NULL REFERENCES public.usuarios_perfil(id) ON DELETE SET NULL,
    updated_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT uq_turnos_dilatacion_fecha_slot UNIQUE (fecha, slot_key)
);

-- Indice parcial para la bandeja activa de secretarias
CREATE INDEX IF NOT EXISTS idx_turnos_dilatacion_activos
    ON public.turnos_dilatacion (fecha, geclisa_pre_id)
    WHERE estado IS NOT NULL;

-- Indice secundario para auto-clear por me_id (walk-ins que luego reciben turnoId)
CREATE INDEX IF NOT EXISTS idx_turnos_dilatacion_fecha_me_activos
    ON public.turnos_dilatacion (fecha, me_id)
    WHERE estado IS NOT NULL AND me_id IS NOT NULL;

-- Funcion atomica para transiciones de dilatacion y merge seguro del snapshot
CREATE OR REPLACE FUNCTION public.set_turno_dilatacion(
    p_fecha date,
    p_slot_key text,
    p_geclisa_pre_id integer,
    p_estado text,
    p_turno_id bigint DEFAULT NULL,
    p_me_id bigint DEFAULT NULL,
    p_ficha_id bigint DEFAULT NULL,
    p_paciente_nombre text DEFAULT NULL,
    p_hora_turno text DEFAULT NULL,
    p_prestador_nombre text DEFAULT NULL,
    p_ubic_id integer DEFAULT NULL,
    p_ubicacion_nombre text DEFAULT NULL,
    p_cons_id integer DEFAULT NULL,
    p_consultorio_nombre text DEFAULT NULL,
    p_updated_by uuid DEFAULT NULL
)
RETURNS public.turnos_dilatacion
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $function$
DECLARE
    v_now timestamptz := now();
    v_existing public.turnos_dilatacion;
    v_row public.turnos_dilatacion;
    v_estado text := NULLIF(upper(btrim(COALESCE(p_estado, ''))), '');
    v_paciente_clean text := NULLIF(btrim(COALESCE(p_paciente_nombre, '')), '');
BEGIN
    IF v_estado IS NOT NULL AND v_estado NOT IN ('DILATANDO', 'DILATAR_CON_CICLO', 'DILATADO') THEN
        RAISE EXCEPTION 'Estado de dilatacion invalido: %', p_estado USING ERRCODE = '22023';
    END IF;

    SELECT * INTO v_existing
    FROM public.turnos_dilatacion
    WHERE fecha = p_fecha AND slot_key = p_slot_key
    FOR UPDATE;

    IF NOT FOUND AND v_paciente_clean IS NULL THEN
        RAISE EXCEPTION 'paciente_nombre es obligatorio al crear un registro de dilatacion' USING ERRCODE = '22023';
    END IF;

    INSERT INTO public.turnos_dilatacion AS t (
        fecha,
        slot_key,
        turno_id,
        me_id,
        ficha_id,
        geclisa_pre_id,
        estado,
        iniciado_at,
        dilatado_at,
        cleared_at,
        cleared_reason,
        paciente_nombre,
        hora_turno,
        prestador_nombre,
        ubic_id,
        ubicacion_nombre,
        cons_id,
        consultorio_nombre,
        updated_by,
        updated_at
    )
    VALUES (
        p_fecha,
        p_slot_key,
        p_turno_id,
        p_me_id,
        p_ficha_id,
        p_geclisa_pre_id,
        v_estado,
        CASE WHEN v_estado IS NOT NULL THEN v_now ELSE NULL END,
        CASE WHEN v_estado = 'DILATADO' THEN v_now ELSE NULL END,
        CASE WHEN v_estado IS NULL THEN v_now ELSE NULL END,
        CASE WHEN v_estado IS NULL THEN 'manual' ELSE NULL END,
        COALESCE(v_paciente_clean, 'Sin nombre'),
        NULLIF(btrim(p_hora_turno), ''),
        NULLIF(btrim(p_prestador_nombre), ''),
        p_ubic_id,
        NULLIF(btrim(p_ubicacion_nombre), ''),
        p_cons_id,
        NULLIF(btrim(p_consultorio_nombre), ''),
        p_updated_by,
        v_now
    )
    ON CONFLICT (fecha, slot_key) DO UPDATE SET
        turno_id = COALESCE(EXCLUDED.turno_id, t.turno_id),
        me_id = COALESCE(EXCLUDED.me_id, t.me_id),
        ficha_id = COALESCE(EXCLUDED.ficha_id, t.ficha_id),
        geclisa_pre_id = COALESCE(EXCLUDED.geclisa_pre_id, t.geclisa_pre_id),
        estado = v_estado,
        iniciado_at = CASE
            WHEN v_estado IN ('DILATANDO', 'DILATAR_CON_CICLO') THEN
                CASE WHEN t.estado IS NULL OR t.iniciado_at IS NULL THEN v_now ELSE t.iniciado_at END
            WHEN v_estado = 'DILATADO' THEN
                COALESCE(t.iniciado_at, v_now)
            ELSE
                t.iniciado_at
        END,
        dilatado_at = CASE
            WHEN v_estado IN ('DILATANDO', 'DILATAR_CON_CICLO') THEN NULL
            WHEN v_estado = 'DILATADO' THEN
                CASE WHEN t.estado = 'DILATADO' AND t.dilatado_at IS NOT NULL THEN t.dilatado_at ELSE v_now END
            ELSE
                t.dilatado_at
        END,
        cleared_at = CASE WHEN v_estado IS NULL THEN v_now ELSE NULL END,
        cleared_reason = CASE WHEN v_estado IS NULL THEN 'manual' ELSE NULL END,
        paciente_nombre = COALESCE(v_paciente_clean, t.paciente_nombre),
        hora_turno = COALESCE(NULLIF(btrim(EXCLUDED.hora_turno), ''), t.hora_turno),
        prestador_nombre = COALESCE(NULLIF(btrim(EXCLUDED.prestador_nombre), ''), t.prestador_nombre),
        ubic_id = COALESCE(EXCLUDED.ubic_id, t.ubic_id),
        ubicacion_nombre = COALESCE(NULLIF(btrim(EXCLUDED.ubicacion_nombre), ''), t.ubicacion_nombre),
        cons_id = COALESCE(EXCLUDED.cons_id, t.cons_id),
        consultorio_nombre = COALESCE(NULLIF(btrim(EXCLUDED.consultorio_nombre), ''), t.consultorio_nombre),
        updated_by = COALESCE(EXCLUDED.updated_by, t.updated_by),
        updated_at = v_now
    RETURNING * INTO v_row;

    RETURN v_row;
END;
$function$;

REVOKE ALL ON FUNCTION public.set_turno_dilatacion(
    date, text, integer, text, bigint, bigint, bigint, text, text, text, integer, text, integer, text, uuid
) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.set_turno_dilatacion(
    date, text, integer, text, bigint, bigint, bigint, text, text, text, integer, text, integer, text, uuid
) TO service_role;

-- RLS: solo SELECT para authenticated con permiso; sin escritura directa ni DELETE duros
ALTER TABLE public.turnos_dilatacion ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "turnos_dilatacion_select_rbac" ON public.turnos_dilatacion;
CREATE POLICY "turnos_dilatacion_select_rbac"
    ON public.turnos_dilatacion
    FOR SELECT
    TO authenticated
    USING (
        (SELECT public.usuario_tiene_permiso('mis-pacientes', 'ver'))
        OR (SELECT public.usuario_tiene_permiso('mis-pacientes', 'gestionar_dilatacion'))
    );

REVOKE ALL ON public.turnos_dilatacion FROM anon;
REVOKE INSERT, UPDATE, DELETE ON public.turnos_dilatacion FROM authenticated;
GRANT SELECT ON public.turnos_dilatacion TO authenticated;
GRANT ALL ON public.turnos_dilatacion TO service_role;

-- Realtime con REPLICA IDENTITY DEFAULT (sin REPLICA IDENTITY FULL para proteger Disk IO)
ALTER TABLE public.turnos_dilatacion REPLICA IDENTITY DEFAULT;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_publication_tables
        WHERE pubname = 'supabase_realtime'
          AND schemaname = 'public'
          AND tablename = 'turnos_dilatacion'
    ) THEN
        ALTER PUBLICATION supabase_realtime ADD TABLE public.turnos_dilatacion;
    END IF;
END $$;

-- Permisos RBAC nuevos
DO $$
DECLARE
    v_rol_medico_id uuid;
    v_rol_recepcion_id uuid;
BEGIN
    SELECT id INTO v_rol_medico_id FROM public.roles WHERE lower(codigo) = 'medico' LIMIT 1;
    IF v_rol_medico_id IS NOT NULL THEN
        INSERT INTO public.rol_permisos (rol_id, modulo_codigo, accion, permitido)
        VALUES (v_rol_medico_id, 'mis-pacientes', 'gestionar_dilatacion', true)
        ON CONFLICT (rol_id, modulo_codigo, accion)
        DO UPDATE SET permitido = EXCLUDED.permitido;
    END IF;

    SELECT id INTO v_rol_recepcion_id FROM public.roles WHERE lower(codigo) = 'recepcion' LIMIT 1;
    IF v_rol_recepcion_id IS NOT NULL THEN
        INSERT INTO public.rol_permisos (rol_id, modulo_codigo, accion, permitido)
        VALUES
            (v_rol_recepcion_id, 'mis-pacientes', 'ver', false),
            (v_rol_recepcion_id, 'mis-pacientes', 'gestionar_dilatacion', false),
            (v_rol_recepcion_id, 'mis-pacientes', 'ver_agenda_otros', false)
        ON CONFLICT (rol_id, modulo_codigo, accion)
        DO NOTHING;
    END IF;

    -- Asegurar permisos explicitos en rol_permisos para admin/superadmin
    INSERT INTO public.rol_permisos (rol_id, modulo_codigo, accion, permitido)
    SELECT r.id, v.modulo_codigo, v.accion, true
    FROM public.roles r
    CROSS JOIN (
        VALUES
            ('mis-pacientes', 'ver'),
            ('mis-pacientes', 'gestionar_dilatacion'),
            ('mis-pacientes', 'ver_agenda_otros')
    ) AS v(modulo_codigo, accion)
    WHERE lower(r.codigo) IN ('admin', 'superadmin')
    ON CONFLICT (rol_id, modulo_codigo, accion)
    DO UPDATE SET permitido = EXCLUDED.permitido;
END $$;
