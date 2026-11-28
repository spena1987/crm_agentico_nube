-- ============================================================================
-- Ampliación Quirúrgica: Encuestas D+1 Quirófano y D+30 Resultados Quirúrgicos
-- Fecha: 2026-11-29
-- ============================================================================

-- 1. Exclusión clínica puntual en public.turnos_quirofano
ALTER TABLE public.turnos_quirofano
    ADD COLUMN IF NOT EXISTS excluir_encuesta BOOLEAN NOT NULL DEFAULT false,
    ADD COLUMN IF NOT EXISTS excluir_encuesta_motivo TEXT NULL;

-- 2. Tabla maestra minimalista de prácticas habilitadas por código
CREATE TABLE IF NOT EXISTS public.encuestas_practicas_codigo_config (
    practica_codigo TEXT PRIMARY KEY,
    habilitar_d1 BOOLEAN NOT NULL DEFAULT false,
    habilitar_d30 BOOLEAN NOT NULL DEFAULT false,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

ALTER TABLE public.encuestas_practicas_codigo_config ENABLE ROW LEVEL SECURITY;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_policies
        WHERE schemaname = 'public'
          AND tablename = 'encuestas_practicas_codigo_config'
          AND policyname = 'encuestas_practicas_codigo_config_service_only'
    ) THEN
        CREATE POLICY encuestas_practicas_codigo_config_service_only
            ON public.encuestas_practicas_codigo_config
            FOR ALL
            TO service_role
            USING (true)
            WITH CHECK (true);
    END IF;
END
$$;

-- 3. Evolución de public.encuestas_envios (fecha_envio_programada + plantilla D+30)
ALTER TABLE public.encuestas_envios
    ADD COLUMN IF NOT EXISTS fecha_envio_programada DATE NULL,
    ADD COLUMN IF NOT EXISTS tipo_plantilla TEXT NOT NULL DEFAULT 'generica',
    ADD COLUMN IF NOT EXISTS template_params JSONB NULL;

UPDATE public.encuestas_envios
SET fecha_envio_programada = fecha_atencion
WHERE fecha_envio_programada IS NULL;

ALTER TABLE public.encuestas_envios
    ALTER COLUMN fecha_envio_programada SET DEFAULT CURRENT_DATE,
    ALTER COLUMN fecha_envio_programada SET NOT NULL;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'public.encuestas_envios'::regclass
          AND conname = 'encuestas_envios_tipo_plantilla_check'
    ) THEN
        ALTER TABLE public.encuestas_envios
            ADD CONSTRAINT encuestas_envios_tipo_plantilla_check
            CHECK (tipo_plantilla IN ('generica', 'quirofano_d30'));
    END IF;

    IF EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'public.encuestas_envios'::regclass
          AND conname = 'uq_encuestas_envios_fecha_tel'
    ) THEN
        ALTER TABLE public.encuestas_envios
            DROP CONSTRAINT uq_encuestas_envios_fecha_tel;
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'public.encuestas_envios'::regclass
          AND conname = 'uq_encuestas_envios_fecha_envio_tel'
    ) THEN
        ALTER TABLE public.encuestas_envios
            ADD CONSTRAINT uq_encuestas_envios_fecha_envio_tel
            UNIQUE (fecha_envio_programada, telefono_e164);
    END IF;
END
$$;

CREATE INDEX IF NOT EXISTS idx_encuestas_envios_cola_prioridad
    ON public.encuestas_envios (estado_cola, tipo_plantilla, fecha_envio_programada, created_at);

-- 4. Evolución de public.encuestas_envios_turnos (soporte híbrido Geclisa BIGINT + Quirófano UUID)
ALTER TABLE public.encuestas_envios_turnos
    ADD COLUMN IF NOT EXISTS origen TEXT NOT NULL DEFAULT 'geclisa',
    ADD COLUMN IF NOT EXISTS flujo_tipo TEXT NOT NULL DEFAULT 'post_atencion',
    ADD COLUMN IF NOT EXISTS turno_quirofano_id UUID NULL REFERENCES public.turnos_quirofano(id) ON DELETE CASCADE,
    ADD COLUMN IF NOT EXISTS metadata_quirurgica JSONB NULL;

ALTER TABLE public.encuestas_envios_turnos
    ALTER COLUMN turno_id DROP NOT NULL,
    ALTER COLUMN servicio_id DROP NOT NULL;

DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'public.encuestas_envios_turnos'::regclass
          AND conname = 'encuestas_envios_turnos_turno_id_key'
    ) THEN
        ALTER TABLE public.encuestas_envios_turnos
            DROP CONSTRAINT encuestas_envios_turnos_turno_id_key;
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'public.encuestas_envios_turnos'::regclass
          AND conname = 'encuestas_envios_turnos_origen_check'
    ) THEN
        ALTER TABLE public.encuestas_envios_turnos
            ADD CONSTRAINT encuestas_envios_turnos_origen_check
            CHECK (origen IN ('geclisa', 'quirofano'));
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'public.encuestas_envios_turnos'::regclass
          AND conname = 'encuestas_envios_turnos_flujo_tipo_check'
    ) THEN
        ALTER TABLE public.encuestas_envios_turnos
            ADD CONSTRAINT encuestas_envios_turnos_flujo_tipo_check
            CHECK (flujo_tipo IN ('post_atencion', 'quirofano_d1', 'quirofano_d30'));
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'public.encuestas_envios_turnos'::regclass
          AND conname = 'encuestas_envios_turnos_id_excluyente_check'
    ) THEN
        ALTER TABLE public.encuestas_envios_turnos
            ADD CONSTRAINT encuestas_envios_turnos_id_excluyente_check
            CHECK (
                (origen = 'geclisa' AND turno_id IS NOT NULL AND turno_quirofano_id IS NULL)
                OR
                (origen = 'quirofano' AND turno_quirofano_id IS NOT NULL AND turno_id IS NULL)
            );
    END IF;
END
$$;

CREATE UNIQUE INDEX IF NOT EXISTS idx_encuestas_envios_turnos_geclisa_uq
    ON public.encuestas_envios_turnos (turno_id)
    WHERE turno_id IS NOT NULL;

CREATE UNIQUE INDEX IF NOT EXISTS idx_encuestas_envios_turnos_quirofano_uq
    ON public.encuestas_envios_turnos (turno_quirofano_id, flujo_tipo)
    WHERE turno_quirofano_id IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_encuestas_envios_turnos_asesoria_d30
    ON public.encuestas_envios_turnos ((metadata_quirurgica->>'asesoria_id'))
    WHERE flujo_tipo = 'quirofano_d30';

-- 5. Configuración en public.configuracion_sistema (migrar legado surveymonkey_url_cirugias)
UPDATE public.configuracion_sistema
SET valor = (
    (valor - 'surveymonkey_url_cirugias')
    || jsonb_build_object(
        'surveymonkey_url_quirofano_d1',
        COALESCE(
            NULLIF(valor->>'surveymonkey_url_quirofano_d1', ''),
            NULLIF(valor->>'surveymonkey_url_cirugias', ''),
            ''
        ),
        'surveymonkey_url_quirofano_d30',
        COALESCE(valor->>'surveymonkey_url_quirofano_d30', ''),
        'template_name_quirofano_d30',
        COALESCE(NULLIF(valor->>'template_name_quirofano_d30', ''), 'encuesta_resultados_cirugia_30d_v1'),
        'template_language_quirofano_d30',
        COALESCE(NULLIF(valor->>'template_language_quirofano_d30', ''), 'es_AR')
    )
)
WHERE clave = 'encuestas_config';

-- 6. RPCs actualizadas
CREATE OR REPLACE FUNCTION public.crear_envio_encuesta_con_turnos(
    p_token TEXT,
    p_fecha_atencion DATE,
    p_telefono_e164 TEXT,
    p_expires_at TIMESTAMPTZ,
    p_turnos JSONB,
    p_fecha_envio_programada DATE DEFAULT NULL,
    p_tipo_plantilla TEXT DEFAULT 'generica',
    p_template_params JSONB DEFAULT NULL
)
RETURNS UUID
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
    v_envio_id UUID;
    v_existing_tipo TEXT;
    v_is_new BOOLEAN := false;
    v_turnos_count INTEGER := 0;
    v_item JSONB;
    v_fecha_envio DATE;
    v_tipo_plantilla TEXT;
    v_origen TEXT;
BEGIN
    IF p_turnos IS NULL OR jsonb_typeof(p_turnos) <> 'array' OR jsonb_array_length(p_turnos) = 0 THEN
        RETURN NULL;
    END IF;

    v_fecha_envio := COALESCE(p_fecha_envio_programada, CURRENT_DATE);
    v_tipo_plantilla := COALESCE(NULLIF(p_tipo_plantilla, ''), 'generica');

    SELECT id, tipo_plantilla INTO v_envio_id, v_existing_tipo
    FROM public.encuestas_envios
    WHERE fecha_envio_programada = v_fecha_envio
      AND telefono_e164 = p_telefono_e164;

    IF v_envio_id IS NOT NULL AND v_existing_tipo <> v_tipo_plantilla THEN
        RETURN NULL;
    END IF;

    IF v_envio_id IS NULL THEN
        INSERT INTO public.encuestas_envios (
            token,
            fecha_atencion,
            fecha_envio_programada,
            telefono_e164,
            estado_cola,
            tipo_plantilla,
            template_params,
            expires_at
        )
        VALUES (
            p_token,
            p_fecha_atencion,
            v_fecha_envio,
            p_telefono_e164,
            'pendiente',
            v_tipo_plantilla,
            p_template_params,
            p_expires_at
        )
        ON CONFLICT (fecha_envio_programada, telefono_e164) DO NOTHING
        RETURNING id INTO v_envio_id;

        IF v_envio_id IS NOT NULL THEN
            v_is_new := true;
        ELSE
            SELECT id, tipo_plantilla INTO v_envio_id, v_existing_tipo
            FROM public.encuestas_envios
            WHERE fecha_envio_programada = v_fecha_envio
              AND telefono_e164 = p_telefono_e164;
            IF v_existing_tipo <> v_tipo_plantilla THEN
                RETURN NULL;
            END IF;
        END IF;
    END IF;

    FOR v_item IN SELECT * FROM jsonb_array_elements(p_turnos)
    LOOP
        v_origen := COALESCE(NULLIF(v_item->>'origen', ''), 'geclisa');
        IF v_origen = 'quirofano' THEN
            INSERT INTO public.encuestas_envios_turnos (
                envio_id,
                origen,
                flujo_tipo,
                turno_id,
                turno_quirofano_id,
                ficha_id,
                unidad_negocio,
                servicio_id,
                servicio_nombre,
                sede_canonica,
                profesional_canonico,
                fecha_turno,
                horario_turno,
                metadata_quirurgica
            )
            VALUES (
                v_envio_id,
                'quirofano',
                COALESCE(NULLIF(v_item->>'flujo_tipo', ''), 'quirofano_d1'),
                NULL,
                (v_item->>'turno_quirofano_id')::UUID,
                NULL,
                COALESCE(NULLIF(v_item->>'unidad_negocio', ''), 'cirugias'),
                NULLIF(v_item->>'servicio_id', '')::INTEGER,
                COALESCE(NULLIF(v_item->>'servicio_nombre', ''), 'Cirugía'),
                v_item->>'sede_canonica',
                v_item->>'profesional_canonico',
                (v_item->>'fecha_turno')::DATE,
                COALESCE(NULLIF(v_item->>'horario_turno', ''), '00:00'),
                v_item->'metadata_quirurgica'
            )
            ON CONFLICT (turno_quirofano_id, flujo_tipo) WHERE turno_quirofano_id IS NOT NULL DO NOTHING;
        ELSE
            INSERT INTO public.encuestas_envios_turnos (
                envio_id,
                origen,
                flujo_tipo,
                turno_id,
                turno_quirofano_id,
                ficha_id,
                unidad_negocio,
                servicio_id,
                servicio_nombre,
                sede_canonica,
                profesional_canonico,
                fecha_turno,
                horario_turno
            )
            VALUES (
                v_envio_id,
                'geclisa',
                COALESCE(NULLIF(v_item->>'flujo_tipo', ''), 'post_atencion'),
                (v_item->>'turno_id')::BIGINT,
                NULL,
                NULLIF(v_item->>'ficha_id', '')::BIGINT,
                COALESCE(NULLIF(v_item->>'unidad_negocio', ''), 'consultas'),
                NULLIF(v_item->>'servicio_id', '')::INTEGER,
                v_item->>'servicio_nombre',
                v_item->>'sede_canonica',
                v_item->>'profesional_canonico',
                (v_item->>'fecha_turno')::DATE,
                v_item->>'horario_turno'
            )
            ON CONFLICT (turno_id) WHERE turno_id IS NOT NULL DO NOTHING;
        END IF;
    END LOOP;

    SELECT COUNT(*) INTO v_turnos_count
    FROM public.encuestas_envios_turnos
    WHERE envio_id = v_envio_id;

    IF v_turnos_count = 0 AND v_is_new THEN
        DELETE FROM public.encuestas_envios WHERE id = v_envio_id;
        RETURN NULL;
    END IF;

    RETURN v_envio_id;
END;
$$;

CREATE OR REPLACE FUNCTION public.claim_encuestas_envios_pendientes(
    p_limit INTEGER
)
RETURNS SETOF public.encuestas_envios
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
BEGIN
    UPDATE public.encuestas_envios
    SET estado_cola = CASE WHEN intentos >= 3 THEN 'fallido' ELSE 'pendiente' END,
        claimed_at = NULL,
        wa_status = CASE WHEN intentos >= 3 THEN 'failed' ELSE wa_status END,
        wa_error_message = CASE
            WHEN intentos >= 3 THEN COALESCE(wa_error_message, 'Excedido límite de reintentos tras expiración de reserva')
            ELSE wa_error_message
        END
    WHERE estado_cola = 'enviando'
      AND claimed_at < now() - interval '10 minutes';

    RETURN QUERY
    WITH candidatos AS (
        SELECT id
        FROM public.encuestas_envios
        WHERE estado_cola = 'pendiente'
        ORDER BY (CASE WHEN tipo_plantilla = 'generica' THEN 0 ELSE 1 END),
                 fecha_envio_programada ASC,
                 created_at ASC
        LIMIT GREATEST(COALESCE(p_limit, 0), 0)
        FOR UPDATE SKIP LOCKED
    )
    UPDATE public.encuestas_envios e
    SET estado_cola = 'enviando',
        claimed_at = now()
    FROM candidatos c
    WHERE e.id = c.id
    RETURNING e.*;
END;
$$;

CREATE OR REPLACE FUNCTION public.registrar_clic_encuesta_turno(
    p_token TEXT,
    p_item_id BIGINT DEFAULT NULL,
    p_turno_id BIGINT DEFAULT NULL
)
RETURNS TABLE (ok BOOLEAN, estado TEXT, click_count INTEGER)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
    v_envio_id UUID;
    v_expires_at TIMESTAMPTZ;
    v_new_count INTEGER;
BEGIN
    SELECT id, expires_at
    INTO v_envio_id, v_expires_at
    FROM public.encuestas_envios
    WHERE token = p_token;

    IF v_envio_id IS NULL THEN
        RETURN QUERY SELECT false, 'no_encontrado'::TEXT, 0;
        RETURN;
    END IF;

    IF v_expires_at <= now() THEN
        RETURN QUERY SELECT false, 'expirado'::TEXT, 0;
        RETURN;
    END IF;

    UPDATE public.encuestas_envios_turnos t
    SET click_count = t.click_count + 1,
        clicked_at = COALESCE(t.clicked_at, now())
    WHERE t.envio_id = v_envio_id
      AND (
          (p_item_id IS NOT NULL AND t.id = p_item_id)
          OR (p_item_id IS NULL AND p_turno_id IS NOT NULL AND t.turno_id = p_turno_id)
      )
    RETURNING t.click_count INTO v_new_count;

    IF v_new_count IS NULL THEN
        RETURN QUERY SELECT false, 'turno_invalido'::TEXT, 0;
        RETURN;
    END IF;

    RETURN QUERY SELECT true, 'ok'::TEXT, v_new_count;
END;
$$;

REVOKE ALL ON FUNCTION public.crear_envio_encuesta_con_turnos(TEXT, DATE, TEXT, TIMESTAMPTZ, JSONB, DATE, TEXT, JSONB) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.crear_envio_encuesta_con_turnos(TEXT, DATE, TEXT, TIMESTAMPTZ, JSONB, DATE, TEXT, JSONB) TO service_role;

REVOKE ALL ON FUNCTION public.claim_encuestas_envios_pendientes(INTEGER) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.claim_encuestas_envios_pendientes(INTEGER) TO service_role;

REVOKE ALL ON FUNCTION public.registrar_clic_encuesta_turno(TEXT, BIGINT, BIGINT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.registrar_clic_encuesta_turno(TEXT, BIGINT, BIGINT) TO service_role;
