-- Fase 1: Índices de rendimiento para webhooks de WhatsApp (mensajes JSONB),
-- 12 foreign keys sin índice detectadas por Supabase Advisors y limpieza de índice duplicado.

-- 1. Búsquedas de webhooks WhatsApp en mensajes por wamid / whatsapp_message_id
CREATE INDEX IF NOT EXISTS idx_mensajes_metadata_wamid
  ON public.mensajes ((metadata_json->>'wamid'))
  WHERE metadata_json->>'wamid' IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_mensajes_metadata_wa_msg_id
  ON public.mensajes ((metadata_json->>'whatsapp_message_id'))
  WHERE metadata_json->>'whatsapp_message_id' IS NOT NULL;

-- 2. Foreign keys sin índice (Supabase get_advisors)
CREATE INDEX IF NOT EXISTS idx_consultas_oftalmo_enmiendas_prof_user_id
  ON public.consultas_oftalmo_enmiendas (profesional_user_id);

CREATE INDEX IF NOT EXISTS idx_hce_estudios_pack_items_estudio_id
  ON public.hce_estudios_pack_items (estudio_id);

CREATE INDEX IF NOT EXISTS idx_hce_notas_internas_anula_nota_id
  ON public.hce_notas_internas (anula_nota_id);

CREATE INDEX IF NOT EXISTS idx_prescripciones_elec_anulado_por_id
  ON public.prescripciones_electronicas (anulado_por_id);

CREATE INDEX IF NOT EXISTS idx_prescripciones_elec_creado_por_id
  ON public.prescripciones_electronicas (creado_por_id);

CREATE INDEX IF NOT EXISTS idx_prescripciones_elec_firmado_medico_id
  ON public.prescripciones_electronicas (firmado_por_medico_id);

CREATE INDEX IF NOT EXISTS idx_prescripciones_elec_prestador_asig_id
  ON public.prescripciones_electronicas (prestador_asignado_id);

CREATE INDEX IF NOT EXISTS idx_prescripciones_elec_prestador_orig_id
  ON public.prescripciones_electronicas (prestador_original_id);

CREATE INDEX IF NOT EXISTS idx_prescripciones_elec_reasignado_por_id
  ON public.prescripciones_electronicas (reasignado_por_id);

CREATE INDEX IF NOT EXISTS idx_prescripciones_elec_reemplaza_a_id
  ON public.prescripciones_electronicas (reemplaza_a_id);

CREATE INDEX IF NOT EXISTS idx_turnos_quirofano_ind_postqx_presc_id
  ON public.turnos_quirofano (indicaciones_postqx_prescripcion_id);

CREATE INDEX IF NOT EXISTS idx_usuarios_perfil_medico_titular_id
  ON public.usuarios_perfil (medico_titular_id);

-- 3. Eliminar índice duplicado en pedidos_estudios_oftalmo (conservar idx_pedidos_estudios_oftalmo_lote_id)
DROP INDEX IF EXISTS public.idx_pedidos_estudios_lote;
