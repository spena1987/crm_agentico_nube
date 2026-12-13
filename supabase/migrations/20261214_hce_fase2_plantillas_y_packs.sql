-- Fase 2 HCE: Plantillas por médico y catálogo configurable de packs de estudios

-- 1. Soportar plantillas personales por médico en plantillas_indicaciones_crm
ALTER TABLE public.plantillas_indicaciones_crm
  ADD COLUMN IF NOT EXISTS usuario_id UUID NULL REFERENCES public.usuarios_perfil(id) ON DELETE SET NULL;

CREATE INDEX IF NOT EXISTS idx_plantillas_indicaciones_crm_usuario_id
  ON public.plantillas_indicaciones_crm (usuario_id);

-- 2. Catálogo abierto para packs de estudios (por ejemplo Estrabismo configurable en Ajustes)
INSERT INTO public.hce_config_catalogos (clave, items)
VALUES (
  'packs_estudios',
  jsonb_build_array(
    jsonb_build_object(
      'id', 'pack_estrabismo',
      'label', 'Estrabismo',
      'grupo', 'Packs Quirúrgicos',
      'activo', true,
      'orden', 1,
      'metadata', jsonb_build_object(
        'dx', 'Estrabismo',
        'ordenes', jsonb_build_array('Estudio sensoriomotor')
      )
    )
  )
)
ON CONFLICT (clave) DO NOTHING;
