-- ============================================================================
-- Migración: Configuración Global HCE, Notas Internas Append-Only y Evolución Dinámica
-- Fecha: 2026-12-07
-- ============================================================================

-- 1. Tabla de catálogos globales configurables desde /ajustes
CREATE TABLE IF NOT EXISTS public.hce_config_catalogos (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    clave text UNIQUE NOT NULL,
    items jsonb NOT NULL DEFAULT '[]'::jsonb,
    updated_at timestamptz NOT NULL DEFAULT now(),
    updated_by uuid NULL
);

ALTER TABLE public.hce_config_catalogos ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "hce_config_catalogos_select_auth" ON public.hce_config_catalogos;
CREATE POLICY "hce_config_catalogos_select_auth"
    ON public.hce_config_catalogos
    FOR SELECT
    TO authenticated
    USING (true);

DROP POLICY IF EXISTS "hce_config_catalogos_write_service" ON public.hce_config_catalogos;
CREATE POLICY "hce_config_catalogos_write_service"
    ON public.hce_config_catalogos
    FOR ALL
    TO service_role
    USING (true)
    WITH CHECK (true);

-- 2. Tabla append-only de Notas Internas por paciente
CREATE TABLE IF NOT EXISTS public.hce_notas_internas (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    paciente_id uuid NOT NULL REFERENCES public.pacientes(id) ON DELETE CASCADE,
    consulta_id uuid NULL,
    profesional_user_id uuid NULL,
    profesional_nombre text NOT NULL,
    texto text NOT NULL,
    anula_nota_id uuid NULL REFERENCES public.hce_notas_internas(id),
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_hce_notas_internas_paciente_fecha
    ON public.hce_notas_internas (paciente_id, created_at DESC);

ALTER TABLE public.hce_notas_internas ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS "hce_notas_internas_select_auth" ON public.hce_notas_internas;
CREATE POLICY "hce_notas_internas_select_auth"
    ON public.hce_notas_internas
    FOR SELECT
    TO authenticated
    USING (true);

DROP POLICY IF EXISTS "hce_notas_internas_insert_auth" ON public.hce_notas_internas;
CREATE POLICY "hce_notas_internas_insert_auth"
    ON public.hce_notas_internas
    FOR INSERT
    TO authenticated
    WITH CHECK (true);

-- Nota: Sin políticas de UPDATE ni DELETE para garantizar comportamiento append-only.

-- 3. Columnas para evolución dinámica e inmutabilidad en consultas_oftalmo
ALTER TABLE public.consultas_oftalmo
    ADD COLUMN IF NOT EXISTS motivos_consulta jsonb NULL,
    ADD COLUMN IF NOT EXISTS cuadros_activos jsonb NULL,
    ADD COLUMN IF NOT EXISTS signature_version integer NOT NULL DEFAULT 1;

-- 4. Trigger de inmutabilidad legal para consultas SIGNED / AMENDED
CREATE OR REPLACE FUNCTION public.fn_proteger_consulta_firmada()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    IF OLD.estado_legal IN ('SIGNED', 'AMENDED') THEN
        -- Permitir únicamente transición SIGNED -> AMENDED y actualización de metadata Geclisa
        IF NEW.estado_legal NOT IN ('SIGNED', 'AMENDED') THEN
            RAISE EXCEPTION 'No se puede revertir el estado legal de una consulta firmada';
        END IF;
        IF OLD.estado_legal = 'AMENDED' AND NEW.estado_legal = 'SIGNED' THEN
            RAISE EXCEPTION 'No se puede revertir una consulta enmendada';
        END IF;

        IF (
            NEW.motivo_consulta IS DISTINCT FROM OLD.motivo_consulta OR
            NEW.motivos_consulta IS DISTINCT FROM OLD.motivos_consulta OR
            NEW.cuadros_activos IS DISTINCT FROM OLD.cuadros_activos OR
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
            RAISE EXCEPTION 'Consulta firmada/enmendada es inmutable en sus campos clínicos';
        END IF;
    END IF;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_consultas_oftalmo_inmutabilidad ON public.consultas_oftalmo;
CREATE TRIGGER trg_consultas_oftalmo_inmutabilidad
    BEFORE UPDATE ON public.consultas_oftalmo
    FOR EACH ROW
    EXECUTE FUNCTION public.fn_proteger_consulta_firmada();

-- 5. Semilla idempotente de las 12 claves en hce_config_catalogos
INSERT INTO public.hce_config_catalogos (clave, items) VALUES
('motivos', '[
  {"id":"mot_control_rutina","label":"Control de rutina","grupo":"Controles","activo":true,"orden":1,"cuadros_default":["agudeza_visual","refraccion","presion_intraocular","biomicroscopia","fondo_ojo","conducta"]},
  {"id":"mot_control","label":"Control","grupo":"Controles","activo":true,"orden":2,"cuadros_default":["agudeza_visual","refraccion","presion_intraocular","biomicroscopia","fondo_ojo","conducta"]},
  {"id":"mot_control_anual","label":"Control anual","grupo":"Controles","activo":true,"orden":3,"cuadros_default":["agudeza_visual","refraccion","presion_intraocular","biomicroscopia","fondo_ojo","conducta"]},
  {"id":"mot_glaucoma","label":"Control de presión ocular / glaucoma","grupo":"Controles","activo":true,"orden":4,"cuadros_default":["agudeza_visual","presion_intraocular","biomicroscopia","fondo_ojo","conducta"]},
  {"id":"mot_diabetes","label":"Control de diabetes (fondo de ojo)","grupo":"Controles","activo":true,"orden":5,"cuadros_default":["agudeza_visual","presion_intraocular","biomicroscopia","fondo_ojo","conducta"]},
  {"id":"mot_queratocono","label":"Control de queratocono","grupo":"Controles","activo":true,"orden":6,"cuadros_default":["agudeza_visual","refraccion","arm_cicloplejia","queratometria","presion_intraocular","lentes_contacto","biomicroscopia","conducta"]},
  {"id":"mot_cataratas","label":"Control de cataratas","grupo":"Controles","activo":true,"orden":7,"cuadros_default":["agudeza_visual","refraccion","presion_intraocular","biomicroscopia","fondo_ojo","conducta"]},
  {"id":"mot_postop","label":"Control postoperatorio","grupo":"Controles","activo":true,"orden":8,"cuadros_default":["datos_cirugia_postop","agudeza_visual","refraccion","queratometria","presion_intraocular","biomicroscopia","fondo_ojo","complicaciones_postop","satisfaccion_postop","conducta"]},
  {"id":"mot_pediatrico","label":"Control pediátrico","grupo":"Niños y estrabismo","activo":true,"orden":9,"cuadros_default":["agudeza_visual","refraccion","arm_cicloplejia","examen_sensoriomotor","biomicroscopia","fondo_ojo","conducta"]},
  {"id":"mot_estrabismo","label":"Desviación ocular / estrabismo","grupo":"Niños y estrabismo","activo":true,"orden":10,"cuadros_default":["agudeza_visual","refraccion","arm_cicloplejia","examen_sensoriomotor","fondo_ojo","conducta"]},
  {"id":"mot_refractiva","label":"Quiere liberarse de los lentes","grupo":"Cirugía","activo":true,"orden":11,"cuadros_default":["agudeza_visual","refraccion","lentes_anteriores","arm_cicloplejia","queratometria","presion_intraocular","superficie_ocular","biomicroscopia","fondo_ojo","lentes_contacto","examen_sensoriomotor","conducta"]},
  {"id":"mot_op_cataratas","label":"Quiere operarse de cataratas","grupo":"Cirugía","activo":true,"orden":12,"cuadros_default":["agudeza_visual","refraccion","lentes_anteriores","arm_cicloplejia","queratometria","presion_intraocular","superficie_ocular","biomicroscopia","fondo_ojo","conducta"]},
  {"id":"mot_op_queratocono","label":"Quiere operarse de queratocono","grupo":"Cirugía","activo":true,"orden":13,"cuadros_default":["agudeza_visual","refraccion","lentes_anteriores","arm_cicloplejia","queratometria","presion_intraocular","lentes_contacto","biomicroscopia","fondo_ojo","conducta"]},
  {"id":"mot_presbicia","label":"Presbicia","grupo":"Cirugía","activo":true,"orden":14,"cuadros_default":["agudeza_visual","refraccion","lentes_anteriores","presion_intraocular","superficie_ocular","biomicroscopia","fondo_ojo","conducta"]},
  {"id":"mot_dism_av","label":"Disminución de agudeza visual","grupo":"Visión","activo":true,"orden":15,"cuadros_default":["agudeza_visual","refraccion","presion_intraocular","biomicroscopia","fondo_ojo","conducta"]},
  {"id":"mot_ojo_seco","label":"Ojo seco / ardor / lagrimeo","grupo":"Molestias oculares","activo":true,"orden":16,"cuadros_default":["agudeza_visual","superficie_ocular","biomicroscopia","conducta"]},
  {"id":"mot_segunda_opinion","label":"Segunda opinión","grupo":"Cirugía","activo":true,"orden":17,"cuadros_default":["agudeza_visual","refraccion","lentes_anteriores","arm_cicloplejia","queratometria","presion_intraocular","superficie_ocular","biomicroscopia","fondo_ojo","conducta"]}
]'::jsonb),
('diagnosticos_presuntivos', '[
  {"id":"dx_ametropia","label":"Ametropía","grupo":"Refractivos","activo":true,"orden":1},
  {"id":"dx_miopia","label":"Miopía","grupo":"Refractivos","activo":true,"orden":2},
  {"id":"dx_hipermetropia","label":"Hipermetropía","grupo":"Refractivos","activo":true,"orden":3},
  {"id":"dx_astigmatismo","label":"Astigmatismo","grupo":"Refractivos","activo":true,"orden":4},
  {"id":"dx_astig_miopico","label":"Astigmatismo miópico","grupo":"Refractivos","activo":true,"orden":5},
  {"id":"dx_presbicia","label":"Presbicia","grupo":"Refractivos","activo":true,"orden":6},
  {"id":"dx_ojo_seco","label":"Ojo seco","grupo":"Superficie y párpados","activo":true,"orden":7},
  {"id":"dx_blefaritis","label":"Blefaritis","grupo":"Superficie y párpados","activo":true,"orden":8},
  {"id":"dx_dgm","label":"Disfunción de glándulas de Meibomio","grupo":"Superficie y párpados","activo":true,"orden":9},
  {"id":"dx_conj_alergica","label":"Conjuntivitis alérgica","grupo":"Superficie y párpados","activo":true,"orden":10},
  {"id":"dx_queratocono","label":"Queratocono","grupo":"Córnea","activo":true,"orden":11,"alerta":true},
  {"id":"dx_sosp_queratocono","label":"Sospecha de queratocono","grupo":"Córnea","activo":true,"orden":12,"alerta":true},
  {"id":"dx_fuchs","label":"Distrofia de Fuchs","grupo":"Córnea","activo":true,"orden":13,"alerta":true},
  {"id":"dx_catarata","label":"Catarata","grupo":"Cristalino","activo":true,"orden":14},
  {"id":"dx_pseudofaquia","label":"Pseudofaquia","grupo":"Cristalino","activo":true,"orden":15},
  {"id":"dx_ocp","label":"Opacidad de cápsula posterior","grupo":"Cristalino","activo":true,"orden":16},
  {"id":"dx_glaucoma","label":"Glaucoma","grupo":"Glaucoma","activo":true,"orden":17,"alerta":true},
  {"id":"dx_hto","label":"Hipertensión ocular","grupo":"Glaucoma","activo":true,"orden":18,"alerta":true},
  {"id":"dx_ret_diab","label":"Retinopatía diabética","grupo":"Retina","activo":true,"orden":19,"alerta":true},
  {"id":"dx_dmae","label":"DMAE","grupo":"Retina","activo":true,"orden":20,"alerta":true},
  {"id":"dx_normal","label":"Examen normal","grupo":"Otros","activo":true,"orden":21}
]'::jsonb),
('conductas', '[
  {"id":"cond_obs","label":"Observación / control","grupo":"Seguimiento","activo":true,"orden":1},
  {"id":"cond_no_op","label":"Todavía no operar","grupo":"Seguimiento","activo":true,"orden":2},
  {"id":"cond_lasik","label":"LASIK","grupo":"Refractiva","activo":true,"orden":3},
  {"id":"cond_prk","label":"PRK","grupo":"Refractiva","activo":true,"orden":4},
  {"id":"cond_ref_def","label":"Cirugía refractiva a definir","grupo":"Refractiva","activo":true,"orden":5},
  {"id":"cond_icl","label":"ICL","grupo":"Refractiva","activo":true,"orden":6},
  {"id":"cond_icl_torico","label":"ICL tórico","grupo":"Refractiva","activo":true,"orden":7},
  {"id":"cond_faco_def","label":"Faco + lente a definir","grupo":"Catarata","activo":true,"orden":8},
  {"id":"cond_faco_mono","label":"Faco + monofocal básico","grupo":"Catarata","activo":true,"orden":9},
  {"id":"cond_faco_torico","label":"Faco + monofocal tórico","grupo":"Catarata","activo":true,"orden":10},
  {"id":"cond_faco_edof","label":"Faco + EDOF","grupo":"Catarata","activo":true,"orden":11},
  {"id":"cond_faco_trifocal","label":"Faco + trifocal","grupo":"Catarata","activo":true,"orden":12},
  {"id":"cond_facorrefractiva","label":"Cirugía facorrefractiva","grupo":"Catarata","activo":true,"orden":13},
  {"id":"cond_cxl","label":"Crosslinking","grupo":"Córnea","activo":true,"orden":14},
  {"id":"cond_anillos","label":"Anillos intraestromales","grupo":"Córnea","activo":true,"orden":15},
  {"id":"cond_yag","label":"Capsulotomía YAG","grupo":"Láser","activo":true,"orden":16},
  {"id":"cond_retoque","label":"Retoque","grupo":"Refractiva","activo":true,"orden":17},
  {"id":"cond_lc","label":"Adaptación de LC","grupo":"Óptica","activo":true,"orden":18},
  {"id":"cond_sup","label":"Tratar superficie ocular primero","grupo":"Superficie","activo":true,"orden":19},
  {"id":"cond_no_cand","label":"No candidato","grupo":"Seguimiento","activo":true,"orden":20}
]'::jsonb),
('cirugias', '[
  {"id":"cx_lasik","label":"LASIK","grupo":"Refractiva","activo":true,"orden":1},
  {"id":"cx_prk","label":"PRK","grupo":"Refractiva","activo":true,"orden":2},
  {"id":"cx_icl","label":"ICL","grupo":"Refractiva","activo":true,"orden":3},
  {"id":"cx_icl_t","label":"ICL tórico","grupo":"Refractiva","activo":true,"orden":4},
  {"id":"cx_faco_mono","label":"Faco + monofocal básico","grupo":"Catarata","activo":true,"orden":5},
  {"id":"cx_faco_tor","label":"Faco + monofocal tórico","grupo":"Catarata","activo":true,"orden":6},
  {"id":"cx_faco_edof","label":"Faco + EDOF","grupo":"Catarata","activo":true,"orden":7},
  {"id":"cx_faco_tri","label":"Faco + trifocal","grupo":"Catarata","activo":true,"orden":8},
  {"id":"cx_facoref","label":"Cirugía facorrefractiva","grupo":"Catarata","activo":true,"orden":9},
  {"id":"cx_cxl","label":"Crosslinking","grupo":"Córnea","activo":true,"orden":10},
  {"id":"cx_anillos","label":"Anillos intraestromales","grupo":"Córnea","activo":true,"orden":11},
  {"id":"cx_yag","label":"Capsulotomía YAG","grupo":"Láser","activo":true,"orden":12},
  {"id":"cx_retoque","label":"Retoque","grupo":"Refractiva","activo":true,"orden":13}
]'::jsonb),
('uso_lentes', '[
  {"id":"ul_todo","label":"Todo el día","activo":true,"orden":1},
  {"id":"ul_leer","label":"Todo el día, se los saca para leer","activo":true,"orden":2},
  {"id":"ul_lejos","label":"Solo para lejos (manejar, TV, cine)","activo":true,"orden":3},
  {"id":"ul_cerca","label":"Solo para cerca (leer, computadora)","activo":true,"orden":4},
  {"id":"ul_trabajar","label":"Solo para trabajar","activo":true,"orden":5},
  {"id":"ul_ocasional","label":"Ocasionalmente","activo":true,"orden":6},
  {"id":"ul_nunca","label":"No los usa nunca","activo":true,"orden":7}
]'::jsonb),
('catarata', '[
  {"id":"cat_no","label":"No","activo":true,"orden":1},
  {"id":"cat_inc","label":"Incipiente","activo":true,"orden":2},
  {"id":"cat_n1","label":"N1","activo":true,"orden":3},
  {"id":"cat_n2","label":"N2","activo":true,"orden":4},
  {"id":"cat_n3","label":"N3","activo":true,"orden":5},
  {"id":"cat_n4","label":"N4","activo":true,"orden":6},
  {"id":"cat_cort","label":"Cortical","activo":true,"orden":7},
  {"id":"cat_scp","label":"Subcapsular posterior","activo":true,"orden":8},
  {"id":"cat_mixta","label":"Mixta","activo":true,"orden":9},
  {"id":"cat_blanca","label":"Blanca / madura","activo":true,"orden":10},
  {"id":"cat_pseudo","label":"Pseudofaquia","activo":true,"orden":11}
]'::jsonb),
('antOc', '[
  {"id":"aoc_miopia","label":"Miopía","grupo":"Refractivos","activo":true,"orden":1},
  {"id":"aoc_hiper","label":"Hipermetropía","grupo":"Refractivos","activo":true,"orden":2},
  {"id":"aoc_astig","label":"Astigmatismo","grupo":"Refractivos","activo":true,"orden":3},
  {"id":"aoc_presb","label":"Presbicia","grupo":"Refractivos","activo":true,"orden":4},
  {"id":"aoc_ojo_seco","label":"Ojo seco","grupo":"Párpados y superficie","alerta":true,"activo":true,"orden":5},
  {"id":"aoc_queratocono","label":"Queratocono","grupo":"Córnea","alerta":true,"activo":true,"orden":6},
  {"id":"aoc_fuchs","label":"Distrofia de Fuchs","grupo":"Córnea","alerta":true,"activo":true,"orden":7},
  {"id":"aoc_catarata","label":"Catarata","grupo":"Cristalino","activo":true,"orden":8},
  {"id":"aoc_pseudofaquia","label":"Pseudofaquia","grupo":"Cristalino","activo":true,"orden":9},
  {"id":"aoc_glaucoma","label":"Glaucoma","grupo":"Glaucoma y presión","alerta":true,"activo":true,"orden":10},
  {"id":"aoc_lasik","label":"LASIK","grupo":"Cirugía refractiva previa","alerta":true,"activo":true,"orden":11},
  {"id":"aoc_prk","label":"PRK","grupo":"Cirugía refractiva previa","alerta":true,"activo":true,"orden":12}
]'::jsonb),
('antGr', '[
  {"id":"agr_dbt","label":"Diabetes","grupo":"Metabólicos y vasculares","alerta":true,"activo":true,"orden":1},
  {"id":"agr_hta","label":"Hipertensión arterial","grupo":"Metabólicos y vasculares","activo":true,"orden":2},
  {"id":"agr_tiroides","label":"Tiroidopatía","grupo":"Metabólicos y vasculares","alerta":true,"activo":true,"orden":3},
  {"id":"agr_autoinm","label":"Enfermedad autoinmune / colagenopatía","grupo":"Inmunológicos","alerta":true,"activo":true,"orden":4},
  {"id":"agr_atopia","label":"Atopía / rinitis","grupo":"Inmunológicos","activo":true,"orden":5},
  {"id":"agr_embarazo","label":"Embarazo / lactancia","grupo":"Otros","alerta":true,"activo":true,"orden":6}
]'::jsonb),
('medic', '[
  {"id":"med_tamsulosina","label":"Tamsulosina","grupo":"Riesgo quirúrgico directo","alerta":true,"activo":true,"orden":1},
  {"id":"med_anticoag","label":"Anticoagulados","grupo":"Riesgo quirúrgico directo","alerta":true,"activo":true,"orden":2},
  {"id":"med_hcq","label":"Hidroxicloroquina / cloroquina","grupo":"Toxicidad retiniana u óptica","alerta":true,"activo":true,"orden":3},
  {"id":"med_lagrimas","label":"Lágrimas / lubricantes","grupo":"Oftalmológica actual","activo":true,"orden":4},
  {"id":"med_hipotensor","label":"Hipotensor ocular","grupo":"Oftalmológica actual","alerta":true,"activo":true,"orden":5}
]'::jsonb),
('complic', '[
  {"id":"cmp_sin","label":"Sin complicaciones","grupo":"Retina y otros","activo":true,"orden":1},
  {"id":"cmp_haze","label":"Haze","grupo":"Córnea","alerta":true,"activo":true,"orden":2},
  {"id":"cmp_edema","label":"Edema corneal","grupo":"Córnea","alerta":true,"activo":true,"orden":3},
  {"id":"cmp_hto","label":"Hipertensión ocular","grupo":"Presión y cámara","alerta":true,"activo":true,"orden":4},
  {"id":"cmp_ocp","label":"Opacidad de cápsula posterior","grupo":"Cristalino / LIO","activo":true,"orden":5},
  {"id":"cmp_emc","label":"Edema macular cistoide","grupo":"Retina y otros","alerta":true,"activo":true,"orden":6}
]'::jsonb),
('explico', '[
  {"id":"exp_riesgos","label":"Riesgos y beneficios","grupo":"Conversado con el paciente","activo":true,"orden":1},
  {"id":"exp_alt","label":"Alternativas terapéuticas","grupo":"Conversado con el paciente","activo":true,"orden":2},
  {"id":"exp_halos","label":"Halos y glare nocturnos","grupo":"Conversado con el paciente","activo":true,"orden":3},
  {"id":"exp_ojo_seco","label":"Ojo seco postoperatorio","grupo":"Conversado con el paciente","activo":true,"orden":4},
  {"id":"exp_anteojos","label":"Anteojos residuales","grupo":"Conversado con el paciente","activo":true,"orden":5},
  {"id":"exp_tiempos","label":"Tiempos de recuperación","grupo":"Conversado con el paciente","activo":true,"orden":6}
]'::jsonb),
('valores', '[
  {"id":"val_faco_mono","label":"Faco + monofocal básico","grupo":"Catarata","activo":true,"orden":1},
  {"id":"val_faco_clareon","label":"Faco + Clareon","grupo":"Catarata","activo":true,"orden":2},
  {"id":"val_faco_multi","label":"Faco + multifocal","grupo":"Catarata","activo":true,"orden":3},
  {"id":"val_ref_conv","label":"Refractiva convencional","grupo":"Refractiva","activo":true,"orden":4},
  {"id":"val_ref_pers","label":"Refractiva personalizada","grupo":"Refractiva","activo":true,"orden":5},
  {"id":"val_ao","label":"AO","grupo":"Ojo","activo":true,"orden":6}
]'::jsonb)
ON CONFLICT (clave) DO NOTHING;

-- ============================================================================
-- ROLLBACK (comentado para referencia operativa):
-- DROP TRIGGER IF EXISTS trg_consultas_oftalmo_inmutabilidad ON public.consultas_oftalmo;
-- DROP FUNCTION IF EXISTS public.fn_proteger_consulta_firmada();
-- ALTER TABLE public.consultas_oftalmo
--   DROP COLUMN IF EXISTS motivos_consulta,
--   DROP COLUMN IF EXISTS cuadros_activos,
--   DROP COLUMN IF EXISTS signature_version;
-- DROP TABLE IF EXISTS public.hce_notas_internas;
-- DROP TABLE IF EXISTS public.hce_config_catalogos;
-- ============================================================================
