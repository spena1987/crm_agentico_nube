-- ============================================================================
-- Migración aditiva: nota_comunicacion para cierre de devoluciones por recepción
-- Rama: feat/notificaciones-pedidos-medicos
-- ============================================================================

-- 1. Columna aditiva en public.pedidos_medicos
ALTER TABLE public.pedidos_medicos
    ADD COLUMN IF NOT EXISTS nota_comunicacion TEXT NULL
        CHECK (nota_comunicacion IS NULL OR char_length(trim(nota_comunicacion)) <= 1000);

-- 2. Reemplazar RPC transicionar_pedido_medico (DROP firma de 9 params para evitar sobrecarga PGRST203)
DROP FUNCTION IF EXISTS public.transicionar_pedido_medico(UUID, TEXT, UUID, TEXT, TEXT, TEXT, TEXT, TEXT, TEXT);

CREATE OR REPLACE FUNCTION public.transicionar_pedido_medico(
    p_pedido_id UUID,
    p_nuevo_estado TEXT,
    p_actor_usuario_id UUID,
    p_motivo TEXT DEFAULT NULL,
    p_detalle_corregido TEXT DEFAULT NULL,
    p_wa_estado TEXT DEFAULT NULL,
    p_wa_telefono_destino TEXT DEFAULT NULL,
    p_wa_aviso_texto TEXT DEFAULT NULL,
    p_nota_resolucion TEXT DEFAULT NULL,
    p_nota_comunicacion TEXT DEFAULT NULL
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
    v_nota_com_trim TEXT;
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
    v_nota_com_trim := NULLIF(trim(COALESCE(p_nota_comunicacion, '')), '');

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

    IF v_nota_com_trim IS NOT NULL AND char_length(v_nota_com_trim) > 1000 THEN
        RAISE EXCEPTION 'INVALID_NOTA: nota de comunicación excede 1000 caracteres' USING ERRCODE = '22023';
    END IF;

    v_audit_motivo := CASE
        WHEN v_motivo_trim IS NOT NULL THEN v_motivo_trim
        WHEN v_estado_anterior = 'pendiente_devolucion' AND p_nuevo_estado = 'hecho' AND v_nota_com_trim IS NOT NULL THEN
            CASE WHEN char_length(v_nota_com_trim) > 280 THEN left(v_nota_com_trim, 277) || '...' ELSE v_nota_com_trim END
        WHEN v_nota_trim IS NOT NULL THEN
            CASE WHEN char_length(v_nota_trim) > 280 THEN left(v_nota_trim, 277) || '...' ELSE v_nota_trim END
        ELSE NULL
    END;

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
        nota_comunicacion = CASE
            WHEN v_estado_anterior = 'pendiente_devolucion' AND p_nuevo_estado = 'hecho'
                THEN COALESCE(v_nota_com_trim, nota_comunicacion)
            ELSE nota_comunicacion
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

NOTIFY pgrst, 'reload schema';
