-- Catálogo maestro de estudios, packs por prestador médico, herencia y trazabilidad WhatsApp

-- 1. Catálogo Maestro de Estudios
CREATE TABLE IF NOT EXISTS public.hce_estudios_maestro (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    nombre TEXT NOT NULL,
    texto_default TEXT NOT NULL DEFAULT '',
    orden INTEGER NOT NULL DEFAULT 0,
    activo BOOLEAN NOT NULL DEFAULT true,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_by UUID NULL
);

CREATE INDEX IF NOT EXISTS idx_hce_estudios_maestro_activo_orden
    ON public.hce_estudios_maestro (activo, orden);

-- 2. Packs de Estudios (prestador_usuario_id NULL = Packs Generales de Clínica)
CREATE TABLE IF NOT EXISTS public.hce_estudios_packs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    prestador_usuario_id UUID NULL REFERENCES public.usuarios_perfil(id) ON DELETE CASCADE,
    nombre TEXT NOT NULL,
    diagnostico_default TEXT NOT NULL DEFAULT '',
    observaciones_default TEXT NOT NULL DEFAULT '',
    orden INTEGER NOT NULL DEFAULT 0,
    activo BOOLEAN NOT NULL DEFAULT true,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_by UUID NULL
);

CREATE INDEX IF NOT EXISTS idx_hce_estudios_packs_prestador_activo
    ON public.hce_estudios_packs (prestador_usuario_id, activo, orden);

-- 3. Tabla puente Pack -> Estudios (integridad referencial real)
CREATE TABLE IF NOT EXISTS public.hce_estudios_pack_items (
    pack_id UUID NOT NULL REFERENCES public.hce_estudios_packs(id) ON DELETE CASCADE,
    estudio_id UUID NOT NULL REFERENCES public.hce_estudios_maestro(id) ON DELETE RESTRICT,
    orden INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (pack_id, estudio_id)
);

-- RLS
ALTER TABLE public.hce_estudios_maestro ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.hce_estudios_packs ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.hce_estudios_pack_items ENABLE ROW LEVEL SECURITY;

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'hce_estudios_maestro' AND policyname = 'hce_estudios_maestro_select_auth') THEN
        CREATE POLICY hce_estudios_maestro_select_auth ON public.hce_estudios_maestro FOR SELECT TO authenticated USING (true);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'hce_estudios_maestro' AND policyname = 'hce_estudios_maestro_all_service') THEN
        CREATE POLICY hce_estudios_maestro_all_service ON public.hce_estudios_maestro FOR ALL TO service_role USING (true) WITH CHECK (true);
    END IF;

    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'hce_estudios_packs' AND policyname = 'hce_estudios_packs_select_auth') THEN
        CREATE POLICY hce_estudios_packs_select_auth ON public.hce_estudios_packs FOR SELECT TO authenticated USING (true);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'hce_estudios_packs' AND policyname = 'hce_estudios_packs_all_service') THEN
        CREATE POLICY hce_estudios_packs_all_service ON public.hce_estudios_packs FOR ALL TO service_role USING (true) WITH CHECK (true);
    END IF;

    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'hce_estudios_pack_items' AND policyname = 'hce_estudios_pack_items_select_auth') THEN
        CREATE POLICY hce_estudios_pack_items_select_auth ON public.hce_estudios_pack_items FOR SELECT TO authenticated USING (true);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'hce_estudios_pack_items' AND policyname = 'hce_estudios_pack_items_all_service') THEN
        CREATE POLICY hce_estudios_pack_items_all_service ON public.hce_estudios_pack_items FOR ALL TO service_role USING (true) WITH CHECK (true);
    END IF;
END $$;

-- 4. Switch explícito de herencia en usuarios_perfil
ALTER TABLE public.usuarios_perfil
    ADD COLUMN IF NOT EXISTS hereda_packs_titular BOOLEAN NOT NULL DEFAULT true;

-- 5. Columnas de snapshot histórico y trazabilidad WhatsApp en pedidos_estudios_oftalmo
ALTER TABLE public.pedidos_estudios_oftalmo
    ADD COLUMN IF NOT EXISTS profesional_user_id UUID NULL,
    ADD COLUMN IF NOT EXISTS profesional_nombre TEXT NULL,
    ADD COLUMN IF NOT EXISTS profesional_matricula TEXT NULL,
    ADD COLUMN IF NOT EXISTS estudio_nombre TEXT NULL,
    ADD COLUMN IF NOT EXISTS texto_estudio TEXT NULL,
    ADD COLUMN IF NOT EXISTS whatsapp_status TEXT NULL,
    ADD COLUMN IF NOT EXISTS whatsapp_enviado_en TIMESTAMPTZ NULL,
    ADD COLUMN IF NOT EXISTS whatsapp_telefono TEXT NULL,
    ADD COLUMN IF NOT EXISTS whatsapp_error TEXT NULL;

CREATE INDEX IF NOT EXISTS idx_pedidos_estudios_oftalmo_lote_id
    ON public.pedidos_estudios_oftalmo (lote_id);

-- 6. Sembrado inicial idempotente de estudios maestros y 8 packs generales de clínica
DO $$
DECLARE
    e_orbscan UUID;
    e_paq_us UUID;
    e_cvc UUID;
    e_eco UUID;
    e_ubm UUID;
    e_oct UUID;
    e_oct_ep UUID;
    e_oct_ca UUID;
    e_angio_oct UUID;
    e_optomap UUID;
    e_micro UUID;
    e_bio UUID;
    e_aberr UUID;
    e_hd UUID;
    e_meibo UUID;
    e_sens UUID;
    e_ret_no UUID;
    e_ecg UUID;
    e_lab UUID;

    p_id UUID;
BEGIN
    IF NOT EXISTS (SELECT 1 FROM public.hce_estudios_maestro LIMIT 1) THEN
        INSERT INTO public.hce_estudios_maestro (nombre, texto_default, orden) VALUES
            ('Topografía corneal ORBSCAN y paquimetría', '', 1) RETURNING id INTO e_orbscan;
        INSERT INTO public.hce_estudios_maestro (nombre, texto_default, orden) VALUES
            ('Paquimetría corneal ultrasónica', '', 2) RETURNING id INTO e_paq_us;
        INSERT INTO public.hce_estudios_maestro (nombre, texto_default, orden) VALUES
            ('CVC (campo visual computarizado)', '', 3) RETURNING id INTO e_cvc;
        INSERT INTO public.hce_estudios_maestro (nombre, texto_default, orden) VALUES
            ('Ecografía', '', 4) RETURNING id INTO e_eco;
        INSERT INTO public.hce_estudios_maestro (nombre, texto_default, orden) VALUES
            ('UBM', '', 5) RETURNING id INTO e_ubm;
        INSERT INTO public.hce_estudios_maestro (nombre, texto_default, orden) VALUES
            ('OCT', '', 6) RETURNING id INTO e_oct;
        INSERT INTO public.hce_estudios_maestro (nombre, texto_default, orden) VALUES
            ('OCT con mapa epitelial', '', 7) RETURNING id INTO e_oct_ep;
        INSERT INTO public.hce_estudios_maestro (nombre, texto_default, orden) VALUES
            ('OCT con mapa epitelial y cámara anterior con medición de ángulos, ACD y lens rise', '', 8) RETURNING id INTO e_oct_ca;
        INSERT INTO public.hce_estudios_maestro (nombre, texto_default, orden) VALUES
            ('AngioOCT', '', 9) RETURNING id INTO e_angio_oct;
        INSERT INTO public.hce_estudios_maestro (nombre, texto_default, orden) VALUES
            ('Retinografía panorámica Optomap', '', 10) RETURNING id INTO e_optomap;
        INSERT INTO public.hce_estudios_maestro (nombre, texto_default, orden) VALUES
            ('Microscopía especular', '', 11) RETURNING id INTO e_micro;
        INSERT INTO public.hce_estudios_maestro (nombre, texto_default, orden) VALUES
            ('Biometría óptica y cálculo de lente intraocular', '', 12) RETURNING id INTO e_bio;
        INSERT INTO public.hce_estudios_maestro (nombre, texto_default, orden) VALUES
            ('Aberrometría', '', 13) RETURNING id INTO e_aberr;
        INSERT INTO public.hce_estudios_maestro (nombre, texto_default, orden) VALUES
            ('HD Analyzer', '', 14) RETURNING id INTO e_hd;
        INSERT INTO public.hce_estudios_maestro (nombre, texto_default, orden) VALUES
            ('Meibografía', '', 15) RETURNING id INTO e_meibo;
        INSERT INTO public.hce_estudios_maestro (nombre, texto_default, orden) VALUES
            ('Estudio sensoriomotor', '', 16) RETURNING id INTO e_sens;
        INSERT INTO public.hce_estudios_maestro (nombre, texto_default, orden) VALUES
            ('Retinografía color de nervio óptico', '', 17) RETURNING id INTO e_ret_no;
        INSERT INTO public.hce_estudios_maestro (nombre, texto_default, orden) VALUES
            ('Electrocardiograma y riesgo quirúrgico', '', 18) RETURNING id INTO e_ecg;
        INSERT INTO public.hce_estudios_maestro (nombre, texto_default, orden) VALUES
            ('Análisis de sangre', '', 19) RETURNING id INTO e_lab;

        IF NOT EXISTS (SELECT 1 FROM public.hce_estudios_packs WHERE prestador_usuario_id IS NULL LIMIT 1) THEN
            -- 1. Catarata
            INSERT INTO public.hce_estudios_packs (prestador_usuario_id, nombre, diagnostico_default, observaciones_default, orden)
            VALUES (NULL, 'Catarata', 'Catarata', 'Solicito evaluación prequirúrgica.', 1) RETURNING id INTO p_id;
            INSERT INTO public.hce_estudios_pack_items (pack_id, estudio_id, orden) VALUES
                (p_id, e_orbscan, 1), (p_id, e_oct, 2), (p_id, e_micro, 3), (p_id, e_hd, 4), (p_id, e_bio, 5);

            -- 2. Facorrefractiva
            INSERT INTO public.hce_estudios_packs (prestador_usuario_id, nombre, diagnostico_default, observaciones_default, orden)
            VALUES (NULL, 'Facorrefractiva', 'Facorrefractiva', 'Solicito evaluación prequirúrgica.', 2) RETURNING id INTO p_id;
            INSERT INTO public.hce_estudios_pack_items (pack_id, estudio_id, orden) VALUES
                (p_id, e_orbscan, 1), (p_id, e_oct, 2), (p_id, e_micro, 3), (p_id, e_hd, 4), (p_id, e_bio, 5);

            -- 3. Refractiva láser
            INSERT INTO public.hce_estudios_packs (prestador_usuario_id, nombre, diagnostico_default, observaciones_default, orden)
            VALUES (NULL, 'Refractiva láser', 'Miopía / astigmatismo / hipermetropía', 'Solicito evaluación prequirúrgica.', 3) RETURNING id INTO p_id;
            INSERT INTO public.hce_estudios_pack_items (pack_id, estudio_id, orden) VALUES
                (p_id, e_orbscan, 1), (p_id, e_oct_ep, 2), (p_id, e_aberr, 3);

            -- 4. Queratocono
            INSERT INTO public.hce_estudios_packs (prestador_usuario_id, nombre, diagnostico_default, observaciones_default, orden)
            VALUES (NULL, 'Queratocono', 'Queratocono', 'Solicito evaluación corneal.', 4) RETURNING id INTO p_id;
            INSERT INTO public.hce_estudios_pack_items (pack_id, estudio_id, orden) VALUES
                (p_id, e_orbscan, 1), (p_id, e_oct_ep, 2), (p_id, e_micro, 3), (p_id, e_bio, 4);

            -- 5. ICL
            INSERT INTO public.hce_estudios_packs (prestador_usuario_id, nombre, diagnostico_default, observaciones_default, orden)
            VALUES (NULL, 'ICL', 'Miopía / astigmatismo / hipermetropía', 'Solicito evaluación prequirúrgica ICL.', 5) RETURNING id INTO p_id;
            INSERT INTO public.hce_estudios_pack_items (pack_id, estudio_id, orden) VALUES
                (p_id, e_orbscan, 1), (p_id, e_oct_ca, 2), (p_id, e_micro, 3), (p_id, e_bio, 4), (p_id, e_ubm, 5);

            -- 6. DR
            INSERT INTO public.hce_estudios_packs (prestador_usuario_id, nombre, diagnostico_default, observaciones_default, orden)
            VALUES (NULL, 'DR', 'Desprendimiento de retina / Patología retinal', 'Solicito evaluación retinal.', 6) RETURNING id INTO p_id;
            INSERT INTO public.hce_estudios_pack_items (pack_id, estudio_id, orden) VALUES
                (p_id, e_optomap, 1), (p_id, e_oct, 2), (p_id, e_bio, 3);

            -- 7. Glaucoma
            INSERT INTO public.hce_estudios_packs (prestador_usuario_id, nombre, diagnostico_default, observaciones_default, orden)
            VALUES (NULL, 'Glaucoma', 'Glaucoma', 'Solicito evaluación de glaucoma.', 7) RETURNING id INTO p_id;
            INSERT INTO public.hce_estudios_pack_items (pack_id, estudio_id, orden) VALUES
                (p_id, e_cvc, 1), (p_id, e_oct, 2), (p_id, e_paq_us, 3), (p_id, e_ret_no, 4);

            -- 8. Estrabismo
            INSERT INTO public.hce_estudios_packs (prestador_usuario_id, nombre, diagnostico_default, observaciones_default, orden)
            VALUES (NULL, 'Estrabismo', 'Estrabismo', 'Solicito evaluación sensoriomotora.', 8) RETURNING id INTO p_id;
            INSERT INTO public.hce_estudios_pack_items (pack_id, estudio_id, orden) VALUES
                (p_id, e_sens, 1);
        END IF;
    END IF;
END $$;
