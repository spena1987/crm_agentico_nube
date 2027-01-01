-- ============================================================================
-- Migración aditiva: Pendientes Administrativos Médicos y Auditoría
-- Rama: feat/notificaciones-pedidos-medicos
-- NOTA: Ninguna tabla nueva se agrega a la publicación `supabase_realtime`
--       para evitar presión adicional de WAL / Disk I/O.
-- ============================================================================

-- 1. Seed previo del módulo RBAC en public.modulos (cumple FK desde rol_permisos)
INSERT INTO public.modulos (codigo, nombre, orden, activo, icono)
VALUES ('pendientes-medicos', 'Pendientes Médicos', 18, true, 'ClipboardCheck')
ON CONFLICT (codigo) DO UPDATE
SET nombre = EXCLUDED.nombre,
    orden = EXCLUDED.orden,
    activo = EXCLUDED.activo,
    icono = EXCLUDED.icono;

-- 2. Permisos semilla para el rol admin (idempotente)
INSERT INTO public.rol_permisos (rol_id, modulo_codigo, accion, permitido)
SELECT r.id, 'pendientes-medicos', p.accion, true
FROM public.roles r
CROSS JOIN (
    VALUES
        ('ver'),
        ('crear'),
        ('resolver'),
        ('reasignar'),
        ('ver_todos'),
        ('configurar_catalogo')
) AS p(accion)
WHERE r.codigo = 'admin'
ON CONFLICT (rol_id, modulo_codigo, accion) DO NOTHING;

INSERT INTO public.rol_permisos (rol_id, modulo_codigo, accion, permitido)
SELECT r.id, 'ajustes', 'ver_tipos_pedido_medico', true
FROM public.roles r
WHERE r.codigo = 'admin'
ON CONFLICT (rol_id, modulo_codigo, accion) DO NOTHING;

-- 3. Catálogo de tipos de pedido médico (administrable desde Ajustes)
CREATE TABLE IF NOT EXISTS public.tipos_pedido_medico (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    codigo TEXT UNIQUE NOT NULL,
    nombre TEXT NOT NULL,
    permite_whatsapp BOOLEAN NOT NULL DEFAULT true,
    whatsapp_mensaje_default TEXT NULL,
    orden INT NOT NULL DEFAULT 100,
    activo BOOLEAN NOT NULL DEFAULT true,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

INSERT INTO public.tipos_pedido_medico (codigo, nombre, permite_whatsapp, whatsapp_mensaje_default, orden, activo)
VALUES
    ('historia_clinica', 'Historia Clínica', true, 'Tu solicitud de Historia Clínica ya se encuentra lista.', 10, true),
    ('receta_lentes', 'Receta de Lentes', true, 'Tu receta de lentes ya fue confeccionada por el equipo médico.', 20, true),
    ('receta_medicacion', 'Receta de Medicación', true, 'Tu receta médica ya fue confeccionada por el equipo médico.', 30, true),
    ('cambio_pedido_estudio', 'Cambio de Pedido de Estudio', true, 'Tu pedido de estudio actualizado ya se encuentra disponible.', 40, true),
    ('ticket_refraccion', 'Ticket de Refracción', true, 'Tu ticket de refracción ya se encuentra disponible.', 50, true),
    ('calculo_lio', 'Cálculo de LIO', false, NULL, 60, true),
    ('calculo_anillos', 'Cálculo de Anillos', false, NULL, 70, true),
    ('ver_estudios_llamar', 'Ver Estudios y Llamar al Paciente', false, NULL, 80, true)
ON CONFLICT (codigo) DO NOTHING;

-- 4. Tabla principal de pedidos administrativos médicos
CREATE TABLE IF NOT EXISTS public.pedidos_medicos (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    paciente_id UUID NOT NULL REFERENCES public.pacientes(id),
    turno_id TEXT NULL,
    tipo_pedido_id UUID NOT NULL REFERENCES public.tipos_pedido_medico(id),
    medico_asignado_id UUID NOT NULL REFERENCES public.prestadores(id),
    creado_por_usuario_id UUID NOT NULL REFERENCES public.usuarios_perfil(id),
    detalle TEXT NOT NULL CHECK (char_length(trim(detalle)) BETWEEN 1 AND 1000),
    estado TEXT NOT NULL DEFAULT 'pendiente' CHECK (estado IN ('pendiente', 'observado', 'hecho', 'cancelado')),
    motivo_observacion TEXT NULL CHECK (motivo_observacion IS NULL OR char_length(trim(motivo_observacion)) BETWEEN 3 AND 280),
    motivo_cancelacion TEXT NULL CHECK (motivo_cancelacion IS NULL OR char_length(trim(motivo_cancelacion)) BETWEEN 3 AND 280),
    wa_estado TEXT NOT NULL DEFAULT 'no_aplica' CHECK (wa_estado IN ('no_aplica', 'pendiente', 'enviado', 'fallido', 'simulado_test')),
    wa_telefono_destino TEXT NULL,
    wa_aviso_texto TEXT NULL,
    wa_intento_at TIMESTAMPTZ NULL,
    wa_mensaje_id TEXT NULL,
    wa_error TEXT NULL,
    wa_enviado_at TIMESTAMPTZ NULL,
    resuelto_por_usuario_id UUID NULL REFERENCES public.usuarios_perfil(id) ON DELETE SET NULL,
    resuelto_at TIMESTAMPTZ NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- 5. Tabla append-only de auditoría de estados y reasignaciones
CREATE TABLE IF NOT EXISTS public.pedidos_medicos_auditoria (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    pedido_id UUID NOT NULL REFERENCES public.pedidos_medicos(id) ON DELETE RESTRICT,
    evento TEXT NOT NULL CHECK (
        evento IN (
            'creado',
            'cambio_estado',
            'reasignado',
            'reenviado',
            'whatsapp_enviado',
            'whatsapp_fallido',
            'whatsapp_simulado'
        )
    ),
    estado_anterior TEXT NULL,
    estado_nuevo TEXT NULL,
    medico_anterior_id UUID NULL REFERENCES public.prestadores(id) ON DELETE SET NULL,
    medico_nuevo_id UUID NULL REFERENCES public.prestadores(id) ON DELETE SET NULL,
    actor_usuario_id UUID NOT NULL REFERENCES public.usuarios_perfil(id),
    motivo TEXT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- 6. Índices compuestos y parcial de soporte
CREATE INDEX IF NOT EXISTS idx_pedidos_medicos_medico_estado_created
    ON public.pedidos_medicos (medico_asignado_id, estado, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_pedidos_medicos_paciente_created
    ON public.pedidos_medicos (paciente_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_pedidos_medicos_estado_created
    ON public.pedidos_medicos (estado, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_pedidos_medicos_auditoria_pedido_created
    ON public.pedidos_medicos_auditoria (pedido_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_prescripciones_borrador_prestador
    ON public.prescripciones_electronicas (prestador_asignado_id)
    WHERE estado = 'borrador_pendiente';

-- 7. Trigger updated_at
CREATE OR REPLACE FUNCTION public.set_pendientes_medicos_updated_at()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    NEW.updated_at := now();
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_tipos_pedido_medico_updated_at ON public.tipos_pedido_medico;
CREATE TRIGGER trg_tipos_pedido_medico_updated_at
    BEFORE UPDATE ON public.tipos_pedido_medico
    FOR EACH ROW
    EXECUTE FUNCTION public.set_pendientes_medicos_updated_at();

DROP TRIGGER IF EXISTS trg_pedidos_medicos_updated_at ON public.pedidos_medicos;
CREATE TRIGGER trg_pedidos_medicos_updated_at
    BEFORE UPDATE ON public.pedidos_medicos
    FOR EACH ROW
    EXECUTE FUNCTION public.set_pendientes_medicos_updated_at();

-- 8. RLS deny-all para acceso directo de clientes (acceso exclusivo vía FastAPI service_role)
ALTER TABLE public.tipos_pedido_medico ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS "Deny direct client access on tipos_pedido_medico" ON public.tipos_pedido_medico;
CREATE POLICY "Deny direct client access on tipos_pedido_medico"
    ON public.tipos_pedido_medico
    AS RESTRICTIVE
    FOR ALL
    TO authenticated, anon
    USING (false)
    WITH CHECK (false);

ALTER TABLE public.pedidos_medicos ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS "Deny direct client access on pedidos_medicos" ON public.pedidos_medicos;
CREATE POLICY "Deny direct client access on pedidos_medicos"
    ON public.pedidos_medicos
    AS RESTRICTIVE
    FOR ALL
    TO authenticated, anon
    USING (false)
    WITH CHECK (false);

ALTER TABLE public.pedidos_medicos_auditoria ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS "Deny direct client access on pedidos_medicos_auditoria" ON public.pedidos_medicos_auditoria;
CREATE POLICY "Deny direct client access on pedidos_medicos_auditoria"
    ON public.pedidos_medicos_auditoria
    AS RESTRICTIVE
    FOR ALL
    TO authenticated, anon
    USING (false)
    WITH CHECK (false);

-- 9. RPCs SQL atómicas (transacción única estado + auditoría / reasignación / lock WA)
CREATE OR REPLACE FUNCTION public.transicionar_pedido_medico(
    p_pedido_id UUID,
    p_nuevo_estado TEXT,
    p_actor_usuario_id UUID,
    p_motivo TEXT DEFAULT NULL,
    p_detalle_corregido TEXT DEFAULT NULL,
    p_wa_estado TEXT DEFAULT NULL,
    p_wa_telefono_destino TEXT DEFAULT NULL,
    p_wa_aviso_texto TEXT DEFAULT NULL
)
RETURNS public.pedidos_medicos
LANGUAGE plpgsql
SECURITY DEFINER
AS $$
DECLARE
    v_row public.pedidos_medicos%ROWTYPE;
    v_estado_anterior TEXT;
    v_evento TEXT;
    v_motivo_trim TEXT;
    v_detalle_trim TEXT;
BEGIN
    SELECT * INTO v_row
    FROM public.pedidos_medicos
    WHERE id = p_pedido_id
    FOR UPDATE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'NOT_FOUND: pedido % no encontrado', p_pedido_id USING ERRCODE = 'P0002';
    END IF;

    v_estado_anterior := v_row.estado;
    v_motivo_trim := NULLIF(trim(COALESCE(p_motivo, '')), '');
    v_detalle_trim := NULLIF(trim(COALESCE(p_detalle_corregido, '')), '');

    -- Validar máquina de estados
    IF v_estado_anterior = 'pendiente' AND p_nuevo_estado IN ('hecho', 'observado', 'cancelado') THEN
        v_evento := 'cambio_estado';
    ELSIF v_estado_anterior = 'observado' AND p_nuevo_estado = 'pendiente' THEN
        v_evento := 'reenviado';
    ELSIF v_estado_anterior = 'observado' AND p_nuevo_estado = 'cancelado' THEN
        v_evento := 'cambio_estado';
    ELSE
        RAISE EXCEPTION 'INVALID_TRANSITION: % -> % no permitida', v_estado_anterior, p_nuevo_estado USING ERRCODE = 'P0001';
    END IF;

    IF p_nuevo_estado IN ('observado', 'cancelado') THEN
        IF v_motivo_trim IS NULL OR char_length(v_motivo_trim) < 3 OR char_length(v_motivo_trim) > 280 THEN
            RAISE EXCEPTION 'INVALID_MOTIVO: motivo obligatorio (3-280 caracteres)' USING ERRCODE = '22023';
        END IF;
    END IF;

    UPDATE public.pedidos_medicos
    SET
        estado = p_nuevo_estado,
        detalle = CASE
            WHEN v_estado_anterior = 'observado' AND p_nuevo_estado = 'pendiente' AND v_detalle_trim IS NOT NULL
                THEN v_detalle_trim
            ELSE detalle
        END,
        motivo_observacion = CASE
            WHEN p_nuevo_estado = 'observado' THEN v_motivo_trim
            WHEN v_estado_anterior = 'observado' AND p_nuevo_estado = 'pendiente' THEN NULL
            ELSE motivo_observacion
        END,
        motivo_cancelacion = CASE
            WHEN p_nuevo_estado = 'cancelado' THEN v_motivo_trim
            ELSE motivo_cancelacion
        END,
        resuelto_por_usuario_id = CASE
            WHEN p_nuevo_estado = 'hecho' THEN p_actor_usuario_id
            ELSE resuelto_por_usuario_id
        END,
        resuelto_at = CASE
            WHEN p_nuevo_estado = 'hecho' THEN now()
            ELSE resuelto_at
        END,
        wa_estado = CASE
            WHEN p_nuevo_estado = 'hecho' AND p_wa_estado = 'pendiente' THEN 'pendiente'
            ELSE wa_estado
        END,
        wa_telefono_destino = CASE
            WHEN p_nuevo_estado = 'hecho' AND p_wa_estado = 'pendiente' THEN p_wa_telefono_destino
            ELSE wa_telefono_destino
        END,
        wa_aviso_texto = CASE
            WHEN p_nuevo_estado = 'hecho' AND p_wa_estado = 'pendiente' THEN p_wa_aviso_texto
            ELSE wa_aviso_texto
        END,
        wa_intento_at = CASE
            WHEN p_nuevo_estado = 'hecho' AND p_wa_estado = 'pendiente' THEN now()
            ELSE wa_intento_at
        END
    WHERE id = p_pedido_id
    RETURNING * INTO v_row;

    INSERT INTO public.pedidos_medicos_auditoria (
        pedido_id,
        evento,
        estado_anterior,
        estado_nuevo,
        actor_usuario_id,
        motivo
    )
    VALUES (
        p_pedido_id,
        v_evento,
        v_estado_anterior,
        p_nuevo_estado,
        p_actor_usuario_id,
        v_motivo_trim
    );

    RETURN v_row;
END;
$$;

CREATE OR REPLACE FUNCTION public.reasignar_pedido_medico(
    p_pedido_id UUID,
    p_nuevo_medico_id UUID,
    p_actor_usuario_id UUID,
    p_motivo TEXT DEFAULT NULL
)
RETURNS public.pedidos_medicos
LANGUAGE plpgsql
SECURITY DEFINER
AS $$
DECLARE
    v_row public.pedidos_medicos%ROWTYPE;
    v_medico_anterior UUID;
    v_motivo_trim TEXT;
BEGIN
    SELECT * INTO v_row
    FROM public.pedidos_medicos
    WHERE id = p_pedido_id
    FOR UPDATE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'NOT_FOUND: pedido % no encontrado', p_pedido_id USING ERRCODE = 'P0002';
    END IF;

    IF v_row.estado NOT IN ('pendiente', 'observado') THEN
        RAISE EXCEPTION 'INVALID_TRANSITION: no se puede reasignar un pedido en estado %', v_row.estado USING ERRCODE = 'P0001';
    END IF;

    v_medico_anterior := v_row.medico_asignado_id;
    v_motivo_trim := NULLIF(trim(COALESCE(p_motivo, '')), '');

    UPDATE public.pedidos_medicos
    SET medico_asignado_id = p_nuevo_medico_id
    WHERE id = p_pedido_id
    RETURNING * INTO v_row;

    INSERT INTO public.pedidos_medicos_auditoria (
        pedido_id,
        evento,
        estado_anterior,
        estado_nuevo,
        medico_anterior_id,
        medico_nuevo_id,
        actor_usuario_id,
        motivo
    )
    VALUES (
        p_pedido_id,
        'reasignado',
        v_row.estado,
        v_row.estado,
        v_medico_anterior,
        p_nuevo_medico_id,
        p_actor_usuario_id,
        v_motivo_trim
    );

    RETURN v_row;
END;
$$;

CREATE OR REPLACE FUNCTION public.adquirir_lock_reintento_whatsapp(
    p_pedido_id UUID
)
RETURNS SETOF public.pedidos_medicos
LANGUAGE sql
SECURITY DEFINER
AS $$
    UPDATE public.pedidos_medicos
    SET
        wa_estado = 'pendiente',
        wa_intento_at = now(),
        wa_error = NULL
    WHERE id = p_pedido_id
      AND estado = 'hecho'
      AND (
          wa_estado = 'fallido'
          OR (wa_estado = 'pendiente' AND wa_intento_at < now() - INTERVAL '2 minutes')
      )
    RETURNING *;
$$;
