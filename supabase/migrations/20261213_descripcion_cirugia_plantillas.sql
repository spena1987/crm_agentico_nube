-- Migración: Plantillas de Descripción Quirúrgica y auto-completado en turnos_quirofano
-- Fecha: 2026-12-13

CREATE TABLE IF NOT EXISTS public.plantillas_descripcion_cirugia (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    nombre text NOT NULL UNIQUE,
    contenido text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);

ALTER TABLE public.nomenclador_practicas
    ADD COLUMN IF NOT EXISTS descripcion_cirugia_plantilla_id uuid REFERENCES public.plantillas_descripcion_cirugia(id) ON DELETE SET NULL;

CREATE INDEX IF NOT EXISTS idx_nomenclador_practicas_desc_cirugia_plantilla
    ON public.nomenclador_practicas(descripcion_cirugia_plantilla_id);

CREATE INDEX IF NOT EXISTS idx_nomenclador_practicas_codigo
    ON public.nomenclador_practicas(codigo);

ALTER TABLE public.turnos_quirofano
    ADD COLUMN IF NOT EXISTS descripcion_cirugia text;

-- Semilla inicial: 31 descripciones estándar extraídas de la hoja Listas de CATARATA_-_nuevo.xlsx
INSERT INTO public.plantillas_descripcion_cirugia (nombre, contenido)
VALUES
    ('ANILLO', 'Antisepsia local periocular (iodopovidona), campo con adhesivo
Anestesia tópica
Iodopovidona  al  5% en fornix conjuntival 3 minutos
Marcación de apex corneal
Colocación de segmento intracorneal
Atb local'),
    ('BLEFAROPLASTIA BILATERAL', 'Antisepsia local (iodopovidona) periocular
Campo con adhesivo
Anestesia local
Se realiza insición en piel previo marcado
Se extrae piel sobrante
Hemostasia
Se abre septum orbitario y grasa de bolsa
Se cierra piel con nylo 6/0
Atb local'),
    ('BOTOX', 'Se efectúan aplicaciones de toxina botulínica BOTOX (2.50 por inyección) sobre ceja y párpado'),
    ('CATARATA CON LIO PLEGABLE', 'Antisepsia local periocular (iodopovidona), campo con adhesivo
Anestesia tópica
Iodopovidona  al  5% en fornix conjuntival 3 min.
Paracentesis
Incisión 2.2 mm
Viscolástico intracamerular
Capsulorrexis circular contínua
Hidrodisección
Facoemulsificación en saco
Colocación de lio plegable
Aspiración de viscolástico
Atb intracamerular (moxifloxacina)
Cierre sin punto'),
    ('CAUTERIZACIÓN DE LAGRIMALES INFERIORES', 'Antisepsia local periocular (iodopovidona). Anestesia local. Dilato punto lagrimal, cauterización del punto lagrimal, atb local (quidex ungüento).'),
    ('CAUTERIZACION DE PESTAÑAS', 'Antisepsia local periocular (iodopovidona) .Anestesia en  párpado con Xylocaína. Se ubican las pestañas anómalas bajo microscopio quirúrgico. Se impacta el folículo con radiofrecuencia. Se coloca ungüento de ATB.'),
    ('CHALAZION', 'Antisepsia local (iodopovidona) periocular
Anestesia local
Apertura y drenaje de chalazion
Escisión de capsula
Hemostasia
Atb local y oclusión'),
    ('COLOCACION DE ICL', 'Antisepsia local (iodopovidona) periocular, campo con adhesivo
Iodopovidona al 5% en fonix conjuntival 3 minutos
Anestesia local asistida
Incisión corneal
Colocación de viscoelástico
Colocación de icl en cámara posterior
Lavado viscoelástico
Sutura nylon 10/0
Antibiótico local'),
    ('COLOCACION DE PUNTUM PLUG', 'Antisepsia local (iodopovidona) periocular
Anestesia Tópica
Dilato Puntos Lagrimales
Coloco Bajo Microscopio  puntum  plug
Atb Local'),
    ('COLOCACION DE TUBO DE JONES', 'Se anestesia la zona. Se abre piel con bisturí Nº 11.on bisturí. Se decola el periostio. Se rompe el hueso con Koher. Se pasa el deslizador del Tubo de Jones. Se pasa el Tubo de Jones. Se fija el tubo con un punto a la piel.'),
    ('COLOCACION DE VALVULA', 'Anestesia tópica. Iodopovidona al 5% en fornix durante 3 minutos. Antisepsia periocular (iodopovidona). Campo con adhesivo. Anestesia local asistida. Apertura de conjuntiva, tallado de tapa escleral, entrada a cámara anterior, colocación de válvula, cierre de cámara con nylon 10/0, cierre de conjuntiva con nylon 10/0. Atb local (quidex ungüento). Oclusión.'),
    ('COLOCACION INYECCIÓN DE AVASTIN', 'Antisepsia local (iodopovidona) periocular
Iodopovidona al 5% en fornix conjuntival 3 minutos
Anestesia local asistida
Inyecto 0.1 ml de Avastin  a 4 mm del limbo
Atb local'),
    ('COLOCACION INYECCIÓN DE EYLIA', 'Antisepsia local (iodopovidona) periocular
Iodopovidona al 5% en fornix conjuntival 3 minutos
Anestesia local asistida
Inyecto 0.1 ml de Eylia a 4 mm del limbo
Atb local'),
    ('COLOCACION INYECCIÓN DE LUCENTIS', 'Antisepsia local (iodopovidona) periocular
Iodopovidona al 5% en fornix conjuntival 3 minutos
Anestesia local asistida
Inyecto 0.1 ml de Lucentis a 4 mm del limbo
Atb local'),
    ('COLOCACION INYECCIÓN DE OZURDEX', 'Antisepsia local (iodopovidona) periocular
Iodopovidona al 5% en fornix conjuntival 3 minutos
Anestesia local asistida
Inyecto 0.1 ml de Ozurdex  a 4 mm del limbo
Atb local'),
    ('COLOCACIÓN SONDA DE CRAWFORD', 'Antisepsia local  (iodopovidona) periocular
Campo con adhesivo.
Anestesia general.
Dilato ambos puntos lagrimales.
Paso sonda por ambos canalículos y conducto
lacrimonasal hacia la nariz.
Anudo sonda
Atb local'),
    ('CROSS LINKING', 'Anestesia tópica.
Iodopovidona  al  5% en fornix conjuntival 3 minutos.
Antisepsia local periocular (iodopovidona), campo con adhesivo.
Extracción de epitelio corneal con alcohol al 70%.
Colocación de riboflavina  con/sin dextran al  0.10 % 
(1 gota cada 2 minutos durante 20 minutos)
Cross linking 18 mw durante 5 minutos.
Lavado lecho.
Lente de contacto.
Atb local (moxifloxacina + dexametasona)'),
    ('DACRIOCISTORRINOSTOMIA', 'Anstisepsia local periocular (iodopovidona). Anestesia gral. Anestesia local. Incisión de mucosa transnasal. Osteotomía transnasal. Apertura saco lagrimal. Intubación con silicona y fijación. Taponaje nasal. Se recomienda reposo por una hora. Paciente se retira con buena evolución.'),
    ('DERMOPIGMENTACION DE PARPADOS (DELINEADO SUPERIOR E INFERIOR)', 'Antisepsia local periocular (iodopovidona).Se anestesian los 4 párpados. Se realiza dermopigmentacion en la zona de insercion de pestañas de un ancho de 1,2 mm. Se colocan antibióticos locales en crema.'),
    ('ECTROPION', 'Antisepsia local periocular (iodopovidona). Anestesia local asistida. Se realiza cantotomia y  cantolisis. Se separa lamelar anterior de la posterior. Se cortan los retractores del tarso. Se limpia el borde libre del tarso. Se limpia la conjuntiva. Se sutura el tarso al periostio con nylon 5/0. Antibiótico local (quidex ungúento).'),
    ('ENTROPION', 'Antisepsia local periocular (iodopovidona). Anestesia local asistida. Se abre piel y orbicular. Se extrae piel y orbicular. Se sutura el borde parpebral a los retractores del párpado. Se sutura piel y orbicular con Nylon 6-0. Se coloca antibiótico local (quidex ungüento)'),
    ('ESCISIÓN DE LESIÓN DE CONJUNTIVA', 'Antisepsia con iodovopovidona
Anestesia tópica 
Iodopovidona al 5% en formix conjuntival 3 minutos
Anestesia local
Escisión de lesión de conjuntiva
Hemostasia
Atb. Local'),
    ('ESCISIÓN DE LESIÓN DE PÁRPADO', 'Antisepsia local (iodopovidona) periocular
Anestesia local
Escisión de lesión palpebral
Hemostasia
Atb local'),
    ('ESTRICTUROTOMIA', 'Antisepsia local periocular (iodopovidona). Anestesia local en el punto lagrimal. Se dilata el punto lagrimal con dilatador. Se introduce una rama de tijera de córnea en el lagrimal. Se extrae pared anterior del canalículo lagrimal. Se cauteriza. Antibiótico local (quidex ungüento)'),
    ('EXPLORACION VIA LAGRIMAL', 'Antisepsia local (iodopovidona) periocular
Anestesia Tópica
Dilato Puntos Lagrimales
Prueba de permeabilidad
Atb. Local'),
    ('PTERIGION CON INJERTO', 'ANTISEPSIA LOCAL (IODOPOVIDONA) PERIOCULAR
ANESTESIA TOPICA
IODOPOVIDONA AL 5% EN FORNIX CONJUNTIVAL 3 minutos
CAMPO CON ADHESIVO
ANESTESIA LOCAL
ESCISIÓN DE PTERIGION
FRESADO DE LECHO
PREPARACION DE INJERTO
SUTURA DE INJERTO CONJUNTIVAL CON NYLON 10/0
ATB Y OCLUSIÓN'),
    ('PTOSIS PALPEBRAL APONEUROTICA EN', 'Antisepsia local periocular (iodopovidona). Anestesia local asistida.Se marca el surco en los párpados. Se realiza incision en los párpados. Se abre con pinza y tijera hasta localizar el músculo el cual se recoloca con sutura nylon al tarso para su normal funcionamiento. Se cierra con puntos separados. Antibiótico local (quidex ungüento)'),
    ('PTOSIS SUSPENSORIA CON COLOCACION DE SILICON', 'Antisepsia local periocular (iodopovidona). Anestesia local asistida. Se marca el surco en el párpado. Se realizan las incisiones en las cejas y en la frente. Se pasa el elemento a las diferentes incisiones con Aguja de Wright. Se ajusta al nivel adecuado. Se coloca silicona. Se sutura la misma con nylon al Tarso. Se cierra con puntos separados. Antibiótico local (quidex ungüento)'),
    ('RECUBRIMIENTO CONJUNTIVAL', 'Antisepsia local periocular (iodopovidona). Anestesia local asistida. Se cubre cornea dañada con conjuntiva, se colocan puntos separados de nylon  10/0. Antibiótico  local .Se oclusiona por 24 hs.'),
    ('TARSORRAFIA', 'Anestesia tópica. Antisepsia periocular (iodopovidona). Campo con adhesivo.  Anestesia local asistida. Se abre tarso. Se libera piel. Se disecan los planos con tijera. Se suturan ambos tarsos superior e inferior con nylon 5/0. Se cierra por planos. Antibiótico local (quidex ungüento).'),
    ('TRABECULECTOMIA', 'Anestesia tópica. Iodopovidona al 5% en fornix durante 3 minutos. Antisepsia periocular (iodopovidona). Campo con adhesivo. Anestesia local asistida. Apertura de conjuntiva, tallado de tapa escleral, entrada a cámara anterior, iridectomía, cierre de cámara con nylon 10/0, cierre de conjuntiva con nylon 10/0. Atb local (quidex ungüento). Oclusión.')
ON CONFLICT (nombre) DO NOTHING;
