-- ============================================================================
-- Migración aditiva: Nota de resolución, flujo pendiente_devolucion
-- e intentos de contacto para Pendientes Administrativos Médicos.
-- Rama: feat/notificaciones-pedidos-medicos
-- ============================================================================

-- 1. Nuevas columnas aditivas en public.pedidos_medicos
ALTER TABLE public.pedidos_medicos
    ADD COLUMN IF NOT EXISTS nota_resolucion TEXT NULL
        CHECK (nota_resolucion IS NULL OR char_length(trim(nota_resolucion)) <= 1000),
    ADD COLUMN IF NOT EXISTS comunicado_por_usuario_id UUID NULL
        REFERENCES public.usuarios_perfil(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS comunicado_at TIMESTAMPTZ NULL,
    ADD COLUMN IF NOT EXISTS intentos_contacto INT NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS ultimo_intento_contacto_at TIMESTAMPTZ NULL,
    ADD COLUMN IF NOT EXISTS ultimo_intento_contacto_nota TEXT NULL;

-- 2. Actualizar CHECK constraints inline dinámicamente por pg_constraint
DO $$
DECLARE
    v_conname TEXT;
BEGIN
    FOR v_conname IN
        SELECT c.conname
        FROM pg_constraint c
        WHERE c.conrelid = 'public.pedidos_medicos'::regclass
          AND c.contype = 'c'
          AND pg_get_constraintdef(c.oid) ILIKE '%estado%'
          AND pg_get_constraintdef(c.oid) ILIKE '%observado%'
    LOOP
        EXECUTE format('ALTER TABLE public.pedidos_medicos DROP CONSTRAINT %I', v_conname);
    END LOOP;

    ALTER TABLE public.pedidos_medicos
        ADD CONSTRAINT chk_pedidos_medicos_estado
        CHECK (estado IN ('pendiente', 'observado', 'pendiente_devolucion', 'hecho', 'cancelado'));

    FOR v_conname IN
        SELECT c.conname
        FROM pg_constraint c
        WHERE c.conrelid = 'public.pedidos_medicos_auditoria'::regclass
          AND c.contype = 'c'
          AND pg_get_constraintdef(c.oid) ILIKE '%evento%'
    LOOP
        EXECUTE format('ALTER TABLE public.pedidos_medicos_auditoria DROP CONSTRAINT %I', v_conname);
    END LOOP;

    ALTER TABLE public.pedidos_medicos_auditoria
        ADD CONSTRAINT chk_pedidos_medicos_auditoria_evento
        CHECK (
            evento IN (
                'creado',
                'cambio_estado',
                'reasignado',
                'reenviado',
                'intento_contacto',
                'whatsapp_enviado',
                'whatsapp_fallido',
                'whatsapp_simulado'
            )
        );
END $$;

-- 3. Índice parcial de soporte para cola de devoluciones y aging por resuelto_at
CREATE INDEX IF NOT EXISTS idx_pedidos_medicos_devolucion_resuelto
    ON public.pedidos_medicos (resuelto_at DESC)
    WHERE estado = 'pendiente_devolucion';

-- 4. Reemplazar RPC transicionar_pedido_medico (DROP firma anterior para evitar sobrecarga PGRST203)
DROP FUNCTION IF EXISTS public.transicionar_pedido_medico(UUID, TEXT, UUID, TEXT, TEXT, TEXT, TEXT, TEXT);

CREATE OR REPLACE FUNCTION public.transicionar_pedido_medico(
    p_pedido_id UUID,
    p_nuevo_estado TEXT,
    p_actor_usuario_id UUID,
    p_motivo TEXT DEFAULT NULL,
    p_detalle_corregido TEXT DEFAULT NULL,
    p_wa_estado TEXT DEFAULT NULL,
    p_wa_telefono_destino TEXT DEFAULT NULL,
    p_wa_aviso_texto TEXT DEFAULT NULL,
    p_nota_resolucion TEXT DEFAULT NULL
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
    v_nota_trim TEXT;
    v_audit_motivo TEXT;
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
    v_nota_trim := NULLIF(trim(COALESCE(p_nota_resolucion, '')), '');

    -- Validar máquina de estados
    IF v_estado_anterior = 'pendiente' AND p_nuevo_estado IN ('hecho', 'observado', 'pendiente_devolucion', 'cancelado') THEN
        v_evento := 'cambio_estado';
    ELSIF v_estado_anterior = 'observado' AND p_nuevo_estado = 'pendiente' THEN
        v_evento := 'reenviado';
    ELSIF v_estado_anterior = 'observado' AND p_nuevo_estado = 'cancelado' THEN
        v_evento := 'cambio_estado';
    ELSIF v_estado_anterior = 'pendiente_devolucion' AND p_nuevo_estado = 'pendiente' THEN
        v_evento := 'reenviado';
    ELSIF v_estado_anterior = 'pendiente_devolucion' AND p_nuevo_estado IN ('hecho', 'cancelado') THEN
        v_evento := 'cambio_estado';
    ELSE
        RAISE EXCEPTION 'INVALID_TRANSITION: % -> % no permitida', v_estado_anterior, p_nuevo_estado USING ERRCODE = 'P0001';
    END IF;

    IF p_nuevo_estado IN ('observado', 'cancelado')
       OR (v_estado_anterior = 'pendiente_devolucion' AND p_nuevo_estado = 'pendiente') THEN
        IF v_motivo_trim IS NULL OR char_length(v_motivo_trim) < 3 OR char_length(v_motivo_trim) > 280 THEN
            RAISE EXCEPTION 'INVALID_MOTIVO: motivo obligatorio (3-280 caracteres)' USING ERRCODE = '22023';
        END IF;
    END IF;

    IF v_nota_trim IS NOT NULL AND char_length(v_nota_trim) > 1000 THEN
        RAISE EXCEPTION 'INVALID_NOTA: nota de resolución excede 1000 caracteres' USING ERRCODE = '22023';
    END IF;

    v_audit_motivo := COALESCE(v_motivo_trim, CASE WHEN v_nota_trim IS NOT NULL THEN left(v_nota_trim, 280) ELSE NULL END);

    UPDATE public.pedidos_medicos
    SET
        estado = p_nuevo_estado,
        detalle = CASE
            WHEN v_estado_anterior = 'observado' AND p_nuevo_estado = 'pendiente' AND v_detalle_trim IS NOT NULL
                THEN v_detalle_trim
            ELSE detalle
        END,
        nota_resolucion = CASE
            WHEN v_estado_anterior = 'pendiente' AND p_nuevo_estado IN ('hecho', 'pendiente_devolucion')
                THEN COALESCE(v_nota_trim, nota_resolucion)
            ELSE nota_resolucion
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
            WHEN v_estado_anterior = 'pendiente' AND p_nuevo_estado IN ('hecho', 'pendiente_devolucion')
                THEN p_actor_usuario_id
            ELSE resuelto_por_usuario_id
        END,
        resuelto_at = CASE
            WHEN v_estado_anterior = 'pendiente' AND p_nuevo_estado IN ('hecho', 'pendiente_devolucion')
                THEN now()
            ELSE resuelto_at
        END,
        comunicado_por_usuario_id = CASE
            WHEN v_estado_anterior = 'pendiente_devolucion' AND p_nuevo_estado = 'hecho'
                THEN p_actor_usuario_id
            ELSE comunicado_por_usuario_id
        END,
        comunicado_at = CASE
            WHEN v_estado_anterior = 'pendiente_devolucion' AND p_nuevo_estado = 'hecho'
                THEN now()
            ELSE comunicado_at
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
        v_audit_motivo
    );

    RETURN v_row;
END;
$$;

-- 5. Nueva RPC atómica para registrar intentos de contacto sin cerrar el pedido
CREATE OR REPLACE FUNCTION public.registrar_intento_contacto_pedido(
    p_pedido_id UUID,
    p_actor_usuario_id UUID,
    p_nota TEXT DEFAULT NULL
)
RETURNS public.pedidos_medicos
LANGUAGE plpgsql
SECURITY DEFINER
AS $$
DECLARE
    v_row public.pedidos_medicos%ROWTYPE;
    v_nota_trim TEXT;
BEGIN
    SELECT * INTO v_row
    FROM public.pedidos_medicos
    WHERE id = p_pedido_id
    FOR UPDATE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'NOT_FOUND: pedido % no encontrado', p_pedido_id USING ERRCODE = 'P0002';
    END IF;

    IF v_row.estado <> 'pendiente_devolucion' THEN
        RAISE EXCEPTION 'INVALID_TRANSITION: solo se pueden registrar intentos de contacto en estado pendiente_devolucion' USING ERRCODE = 'P0001';
    END IF;

    v_nota_trim := NULLIF(trim(COALESCE(p_nota, '')), '');
    IF v_nota_trim IS NOT NULL AND char_length(v_nota_trim) > 280 THEN
        RAISE EXCEPTION 'INVALID_MOTIVO: la nota de intento excede 280 caracteres' USING ERRCODE = '22023';
    END IF;

    UPDATE public.pedidos_medicos
    SET
        intentos_contacto = COALESCE(intentos_contacto, 0) + 1,
        ultimo_intento_contacto_at = now(),
        ultimo_intento_contacto_nota = v_nota_trim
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
        'intento_contacto',
        'pendiente_devolucion',
        'pendiente_devolucion',
        p_actor_usuario_id,
        v_nota_trim
    );

    RETURN v_row;
END;
$$;
