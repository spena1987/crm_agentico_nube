# Unificación de Diseños de PDF Clínicos y Firma Electrónica Médica Obligatoria

* **Author:** malko
* **Status:** Approved
* **Date:** 2026-12-26

--------------------------------------------------------------------------------

## Overview

Este diseño especifica la unificación visual y funcional de todos los documentos clínicos emitidos al paciente desde Historia Clínica, Asesoramiento y Quirófano bajo una capa compartida ReportLab gobernada por `lienzo_indicaciones` en Ajustes (colores, logo, institución, subtítulo, tamaño de hoja configurado, pie y QR).

La iniciativa retira por completo la impresión HTML en blanco y negro del navegador (`PrintTemplates.tsx`), establece un **PDF combinado** para recetas electrónicas de medicamentos vía QBI2 (página 1 en Lienzo Maestro con QR y link verificable Ley 27.553 + páginas siguientes del PDF oficial QBI2), y separa dos flujos con reglas claras:

* **Track A — Documentos Prescriptivos (firma electrónica médica obligatoria):** Recetas de Anteojos, Recetas de Medicamentos, Pedidos de Estudios, Indicaciones Médicas (HCE, Asesoramiento, Quirófano) y Certificados. Los usuarios sin perfil médico no pueden descargar ni despachar PDFs finales sin firma; sus preparaciones ingresan como borradores pendientes a `BandejaFirmaMedicaDrawer`.
* **Track B — Exportaciones Documentales de HC (sin Bandeja de Firma):** Ficha de Evolución y Resumen Cronológico de HC comparten el mismo marco visual compartido de `lienzo_indicaciones`, incorporan foliado (`Página X de Y`) y atribución de médico/matrícula por cada evolución (Ley 26.529), y no requieren paso por `BandejaFirmaMedicaDrawer` ni QBI2.

### Glosario

* **Geclisa:** sistema de gestión clínica externo que provee turnos, fichas de pacientes y conectividad con QBI2.
* **QBI2:** plataforma de receta electrónica integrada con Geclisa que emite enlaces verificables y PDFs oficiales con códigos de barras 1D para farmacias.
* **Ley 27.553:** normativa argentina de Recetas Electrónicas o Digitales (exige firma digital/electrónica, matrícula, QR y enlace verificable; la contingencia en papel requiere firma hológrafa).
* **Ley 26.529:** normativa argentina de Derechos del Paciente e Historia Clínica (garantiza acceso a copias de HC, integridad cronológica y atribución de profesional interviniente).

## The Problem

La auditoría del código actual identificó cinco defectos concretos que generan diseños dispares y documentos emitidos sin firma:

1. **Cuatro motores visuales divergentes:** conviven `generar_pdf_indicacion_medica` (que lee `lienzo_indicaciones`), los generadores A5 de Pedidos de Estudios y Receta de Anteojos (con `#0E7C86`, `"CENTROVISIÓN"` y A5 fijo), `PrintTemplates.tsx` (HTML en blanco y negro sin firma ni matrícula), y el PDF externo de Geclisa/QBI2 para medicamentos.
2. **Defectos de resolución de firma en backend:** `HistoriaOftalmoService.generar_pdf_lote_estudios()` (`historia_oftalmo_service.py:1766–1778`) nunca consulta ni envía `firma_url` a `generar_pdf_pedidos_estudios_a5()`; `obtener_prestador_por_cirujano()` (`db.py:11780–11787`) solo intenta `int(medico_id)` y falla cuando recibe un UUID `prestador_id`; `PhysicianContext` (`backend/app/auth.py:395`) no incluye `firma_url`; y `_generar_pdf_indicacion_centrovision()` (`prescripciones_service.py:1831`) omite el lookup en `prestadores` cuando `physician` ya viene poblado.
3. **Lectura errónea de `logo_url` y tamaño rígido:** `generar_pdf_pedidos_estudios_a5` (`indicaciones_pdf_service.py:791`) y `generar_pdf_receta_anteojos_a5` (`indicaciones_pdf_service.py:1221`) buscan `settings.get("logo_url")` (clave inexistente en raíz) en lugar de `lienzo_indicaciones.logo_url`, y usan coordenadas fijas de A5 apaisada.
4. **Doble escritura y toggle `mostrar_firma` en Ajustes:** `IndicacionesTemplateDesignerCard.tsx` envía `POST /api/settings` y además ejecuta un `upsert` directo a Supabase desde el navegador (salteando la caché de 30 s de `config_service.py`). Además, permite desactivar `mostrar_firma` y filas previas en DB podrían conservar `mostrar_firma: false`.
5. **Huecos en el circuito de firma obligatoria:** `prescripciones_electronicas.tipo` solo admite `('receta', 'indicacion', 'certificado', 'receta_anteojos')` (no soporta `pedido_estudios`); `crear_borrador()` rechaza `receta_anteojos` salvo desde `emitir_directo()`; `BorradorCreateRequest`/`BorradorUpdateRequest` no declaran `datos_opticos` ni `datos_estudios_json`; `obtener_pdf_bytes()` (`prescripciones_service.py:1358–1420`) solo rechaza `estado == "anulada"`, permitiendo que `borrador_pendiente` se renderice sin marca de agua y se cachee en Storage; `POST /api/oftalmo/{paciente_id}/pedidos-estudios` (`main.py:11290–11310`) no restringe no médicos y atrapa `HTTPException` en `except Exception`; y Quirófano/Asesoramiento mantienen rutas legacy (`emisiones_indicaciones_geclisa` + `/static/indicacion_*.pdf`) que emiten con token de servicio sin sesión médica.

## Goals

* Extraer una capa compartida ReportLab (`clinical_pdf_chrome.py`) con marco visual compartido (`NumberedCanvas` + `draw_clinical_chrome`) y bloques `KeepTogether` reutilizada por Indicaciones, Certificados, Pedidos de Estudios, Recetas de Anteojos, Medicamentos (portada/contingencia), Ficha de Evolución y Resumen Cronológico de HC, respetando `lienzo_indicaciones.tamano_hoja`.
* Corregir la resolución de firma y branding: arreglar UUID en `obtener_prestador_por_cirujano()` manteniendo su firma `(medico_id=None, medico_nombre=None)`, agregar `firma_url` a `PhysicianContext` (con caché corta en memoria y allowlist de origen), pasar `firma_url` en `generar_pdf_lote_estudios()` y `_generar_pdf_indicacion_centrovision()`, leer `lienzo_indicaciones.logo_url`, forzar `mostrar_firma=True` en configuración (suprimiendo la imagen de firma en `es_fallback_local` y `es_borrador`), y eliminar la doble escritura directa a Supabase en `IndicacionesTemplateDesignerCard.tsx`.
* Emitir Medicamentos electrónicos (QBI2) como **PDF combinado**: página 1 en Lienzo Maestro (adaptada al `mediabox` de QBI2 para evitar recorte de códigos de barras 1D, con QR y todos los links verificables Ley 27.553) concatenada con las páginas oficiales de QBI2. Persistir `link_electronico` / `links_electronicos_json` **antes** del merge. En contingencia sin QBI2, estampar aviso de firma hológrafa en papel, suprimir `firma_url` y bloquear el despacho WhatsApp (`422`) únicamente para `tipo == 'receta'`.
* Retirar `PrintTemplates.tsx` de `ModalHistoriaClinica.tsx` y reconectar `ModalImpresionEditable.tsx` únicamente como selector de checkboxes `secciones_resumen` para Track B + `printPdfBlob()` (sin texto libre clínico editable ni `autorizar_oct`).
* Extender `prescripciones_electronicas` para soportar `pedido_estudios` (con `datos_estudios_json JSONB NULL` e índice parcial **no único** en `pedidos_estudios_oftalmo`), exponer `datos_opticos`/`datos_estudios_json` en los requests de borradores y habilitar borradores de `receta_anteojos` y `pedido_estudios` en `BandejaFirmaMedicaDrawer` reutilizando su `handleBatchSign()` existente.
* Cerrar `GET /api/prescripciones/{id}/pdf` con HTTP `409 Conflict` para borradores y proteger `POST /api/oftalmo/{paciente_id}/pedidos-estudios` y rutas legacy de Quirófano/Asesoramiento con HTTP `403` para no médicos (convirtiendo las llamadas de médicos en adaptadores hacia `prescripciones_service.emitir_directo()`).
* Aplicar el requisito obligatorio de `firma_url` exclusivamente al crear/firmar/emitir (HTTP `422` si falta en DB; HTTP `502` si falla descarga/decodificación en Track A), sin bloquear jamás lecturas ni descargas de documentos históricos (Ley 26.529).

## Non-Goals

* Unificar o modificar Presupuestos (`plantilla_presupuesto`), Consentimientos Informados o Parte Quirúrgico (`pdf_service.py`).
* Re-renderizar retroactivamente PDFs históricos ya firmados y almacenados en Supabase Storage (`prescripciones-pdfs`) o en disco (`/static/indicacion_*.pdf`).
* Exigir `BandejaFirmaMedicaDrawer` o validación QBI2 para `Ficha de Evolución` y `Resumen Cronológico de HC`.
* Agregar un endpoint backend `POST /api/prescripciones/firmar-lote`: `BandejaFirmaMedicaDrawer.tsx:177–247` ya implementa firma múltiple con `expected_version`, `confirmado_reasignacion`, progreso en vivo y re-autenticación `401`.
* Agregar configuraciones visuales independientes por tipo de documento en `IndicacionesTemplateDesignerCard.tsx`.

## Open Questions

* Ninguna bloqueante: las decisiones estructurales (PDF combinado para Medicamentos QBI2, separación Track A vs. Track B, retiro de `PrintTemplates.tsx`, conservación de `ModalImpresionEditable.tsx` solo para `secciones_resumen` y extensión de `BandejaFirmaMedicaDrawer`) fueron confirmadas.

## Critical User Journeys (CUJs)

### CUJ 1: Unificación Visual bajo Lienzo Maestro (Ajustes)

* **Given**: Un administrador modifica el color primario, logo, subtítulo, pie de página o tamaño de hoja (`media_a4_horizontal`, `a4` o `letter`) en `IndicacionesTemplateDesignerCard.tsx` y guarda.
* **When**: Se generan nuevos PDFs de Anteojos, Pedidos de Estudios, Indicaciones, Medicamentos, Ficha de Evolución o Resumen HC.
* **Then**: Todos los nuevos PDFs reflejan la nueva configuración de `lienzo_indicaciones` guardada a través de `POST /api/settings` (sin doble escritura directa a Supabase) y muestran el bloque de firma en documentos prescriptivos. Los PDFs históricos ya almacenados permanecen intactos.

### CUJ 2: Receta Electrónica de Medicamentos QBI2 (PDF Combinado y Contingencia)

* **Given**: Un médico con sesión Geclisa activa y `prestadores.firma_url` cargada emite una receta electrónica de medicamentos.
* **When**: Geclisa/QBI2 responde con `link_electronico` / `links_electronicos_json` y el PDF oficial de la receta.
* **Then**: El sistema persiste primero los enlaces, inspecciona el `mediabox` de QBI2, genera una página 1 en Lienzo Maestro adaptada a ese tamaño (con QR, todos los links verificables Ley 27.553, firma y matrícula, sin `"Página X de Y"`) y la concatena con las páginas oficiales de QBI2. Si QBI2 no valida la receta, se emite contingencia local sin imagen `firma_url`, con línea de firma hológrafa en papel, banner visible y bloqueo de despacho por WhatsApp (`422`).

### CUJ 3: Preparación No Médica → Bandeja de Firma Médica

* **Given**: Una asesora, recepcionista o residente supervisado (sin firma propia autorizada para emitir directo) prepara una indicación en Quirófano o Asesoramiento, una receta de anteojos o un pedido de estudios.
* **When**: Intenta guardar, previsualizar o despachar el documento.
* **Then**: El backend impide emitir, descargar (`GET /api/prescripciones/{id}/pdf` devuelve `409`) o enviar por WhatsApp el PDF final sin firma y bloquea las rutas legacy (`403`). Permite una vista previa en memoria vía `GET /api/prescripciones/{id}/preview-borrador` con marca de agua `"BORRADOR — PENDIENTE FIRMA MÉDICA"` (sin imagen `firma_url`, sin escribir en Storage) y crea un borrador en `prescripciones_electronicas` visible en `BandejaFirmaMedicaDrawer`. Cuando el médico titular firma (individual o mediante `handleBatchSign()`), se genera y guarda el PDF definitivo firmado y queda habilitado para impresión o envío por WhatsApp.

### CUJ 4: Emisión Directa por Médico desde Historia Clínica

* **Given**: Un médico autenticado emite un Pedido de Estudios, una Receta de Anteojos o una Indicación/Certificado desde `ModalHistoriaClinica.tsx`.
* **When**: El prestador posee `firma_url` y matrícula configuradas (o, si carece de `firma_url`, intenta emitir).
* **Then**: Con firma válida, el backend resuelve al médico desde el JWT autenticado (`PhysicianContext`, nunca desde el payload cliente), genera el PDF firmado bajo `lienzo_indicaciones`, lo almacena de forma inmutable y el frontend dispara impresión en un clic. Si falta `firma_url` en `prestadores`, responde HTTP `422` indicando cómo cargarla (y `502` si la descarga/decodificación de la imagen falla), sin afectar descargas de documentos históricos.

### CUJ 5: Track B — Ficha de Evolución y Resumen Cronológico sin `PrintTemplates.tsx`

* **Given**: Un usuario autorizado necesita imprimir una Ficha de Evolución o un Resumen Cronológico de HC desde `ModalHistoriaClinica.tsx`.
* **When**: Presiona imprimir (y, para el resumen, selecciona qué `secciones_resumen` incluir en `ModalImpresionEditable.tsx`).
* **Then**: El backend valida RBAC y acceso al paciente (registrando auditoría `EXPORTAR_HC_PDF`), genera un PDF multipágina en memoria con el marco visual compartido de `lienzo_indicaciones`, respetando `tamano_hoja`, con foliado `Página X de Y`, orden cronológico y atribución de médico/matrícula por cada evolución (Ley 26.529), sin pasar por `BandejaFirmaMedicaDrawer` ni QBI2. `PrintTemplates.tsx` ya no existe en el proyecto.

## Technical Plan (Architecture)

La arquitectura unifica la identidad visual mediante una capa compartida fina (`clinical_pdf_chrome.py`) en lugar de un megagenerador monolítico, reutiliza las librerías ya instaladas (`reportlab==4.1.0`, `pypdf>=4.0.0`, `qrcode[pil]>=7.4.2`) y centraliza la firma electrónica médica en `prescripciones_electronicas` / `BandejaFirmaMedicaDrawer`.

```text
Ajustes (IndicacionesTemplateDesignerCard)
        |  POST /api/settings (sin upsert directo desde browser)
        v
configuracion_sistema.lienzo_indicaciones (mostrar_firma = True forzado)
        |
        v
+-----------------------------------------------------------------------+
|                clinical_pdf_chrome.py (Capa Compartida)               |
|  load_lienzo_config() · resolve_page_geometry() · NumberedCanvas      |
|  build_patient_card() · draw_clinical_chrome() · merge_pdfs_bytes()   |
|  KeepTogether: build_signature_block / compliance_zone / contingency  |
+----+------------+------------+-------------+------------------+-------+
     |            |            |             |                  |
     v            v            v             v                  v
Indicaciones  Pedidos de   Anteojos   Medicamentos (QBI2)  Evolución /
y Certif.     Estudios                Pág. 1 Lienzo        Resumen HC
(Track A)     (Track A)    (Track A)  (mediabox QBI2)      (Track B)
                                      + QR/Links Ley 27553 Foliado +
     |            |            |      + Pág. 2..N QBI2     Atribución
     +------------+------------+-------------+             por médico
                       |
                       v
      prescripciones_electronicas (firma JWT + prestadores.firma_url)
      Storage privado: prescripciones-pdfs (snapshot inmutable, Track A)
      BandejaFirmaMedicaDrawer (handleBatchSign() existente)
```

### Capa Compartida (`backend/app/services/clinical_pdf_chrome.py`)

El detalle de firma de funciones se mantiene en la sección *Detailed Implementation Plan (Item 1)* para evitar duplicación. A nivel arquitectónico separa tres responsabilidades claras:

1. **Marco de página (`NumberedCanvas` + `draw_clinical_chrome`):** `NumberedCanvas` ejecuta doble pasada liviana para calcular `Página X de Y` (deshabilitable en la portada combinada de QBI2); `draw_clinical_chrome` dibuja exclusivamente elementos repetitivos por página (encabezado con logo/institución/subtítulo, fecha y HC#, pie configurable, numeración y marca de agua diagonal `"BORRADOR — PENDIENTE FIRMA MÉDICA"` cuando `es_borrador=True`).
2. **Bloques de fin de documento (`KeepTogether` flowables):** `build_signature_block()` (suprime la imagen `firma_url` si `es_fallback_local=True` o `es_borrador=True`, dejando nombre, matrícula y línea en blanco para firma hológrafa en contingencia), `build_compliance_zone()` (QR y lista de todos los enlaces verificables Ley 27.553) y `build_contingency_banner()` (conservando la subcadena `"CONTINGENCIA LOCAL"`).
3. **Resolución de `firma_url` y composición:** fetch con allowlist de origen (bucket configurado de Supabase Storage), caché corta en memoria (TTL configurable) para evitar latencia repetida, fallo cerrado (`422` si falta en DB, `502` si falla descarga/decodificación en Track A) y `merge_pdfs_bytes()` vía `pypdf.PdfWriter`.

### Builders de Documentos Clínicos

1. **Indicaciones y Certificados (`generar_pdf_indicacion_medica`):** conserva la división multipágina actual y migra su encabezado/pie/tarjeta a `clinical_pdf_chrome.py` manteniendo su título canónico por tipo (`ORDEN MÉDICA`, `INDICACIONES QUIRÚRGICAS`, `CERTIFICADO MÉDICO`). Precedencia explícita en `_resolver_pdf_indicacion()` (`prescripciones_service.py:1941–1944`): para `indicacion`, `certificado` y `pedido_estudios`, el PDF oficial se renderiza siempre con Lienzo Maestro (`_generar_pdf_indicacion_centrovision()`) incrustando el QR/link de QBI2 si existiese; solo `tipo == 'receta'` concatena las páginas externas de QBI2.
2. **Pedidos de Estudios (`generar_pdf_pedidos_estudios_a5`):** conserva 1 orden por página, elimina `#0E7C86` y `"CENTROVISIÓN"` fijos, aplica `lienzo_indicaciones`, usa `resolve_page_geometry(tamano_hoja)` y recibe `firma_url` resuelta del médico firmante.
3. **Receta de Anteojos (`generar_pdf_receta_anteojos_a5`):** documento de **una sola página** con tablas ópticas Lejos/Cerca y `'Medir centros'`, bajo `lienzo_indicaciones` + QR/link QBI2 o banner de contingencia (sin concatenación externa de PDF QBI2).
4. **Receta de Medicamentos QBI2 (PDF combinado):** primero persiste `link_electronico` / `links_electronicos_json` en `prescripciones_electronicas` (de modo que ante fallo transitorio de `obtener_pdf_receta()` la receta sea recuperable). Luego lee el `mediabox` del PDF oficial de QBI2 con `pypdf`, adapta el tamaño/orientación de la página 1 en Lienzo Maestro al de QBI2 (evitando recortes de códigos de barras 1D al imprimir), lista todos los enlaces de `links_electronicos_json`, omite `"Página X de Y"` en la portada combinada y concatena con `merge_pdfs_bytes()`. Si QBI2 no valida la receta (`emitida_fallback_local`), genera únicamente el PDF en Lienzo Maestro sin imagen `firma_url`, con línea de firma hológrafa en papel y banner `"CONTINGENCIA LOCAL — REQUIERE FIRMA HOLÓGRAFA Y SELLO EN PAPEL (NO VÁLIDO DIGITAL)"`. **Solo `tipo == 'receta'`** en `emitida_fallback_local` bloquea el despacho por WhatsApp (HTTP `422`). `estampar_banner_fallback_pdf()` queda restringido únicamente a PDFs externos de terceros.
5. **Track B — Ficha de Evolución y Resumen Cronológico de HC (`generar_pdf_evolucion_hc`, `generar_pdf_resumen_hc`):** usa el mismo marco visual compartido y `tamano_hoja` configurado en Ajustes, con foliado `Página X de Y`, orden cronológico y atribución explícita de médico/matrícula por cada evolución (Ley 26.529). No almacena snapshot en Storage ni exige `BandejaFirmaMedicaDrawer` ni QBI2.

### Migración SQL, Firma Unificada y Contratos de API

* **`supabase/migrations/20261226_prescripciones_pedido_estudios.sql`:**
  * Localizar dinámicamente mediante `pg_constraint` el `CHECK` constraint sobre `tipo` en `public.prescripciones_electronicas` y recrearlo incluyendo `'pedido_estudios'` junto a `('receta', 'indicacion', 'certificado', 'receta_anteojos')`.
  * Agregar `datos_estudios_json JSONB NULL` en `public.prescripciones_electronicas` como payload canónico del borrador/emisión.
  * Agregar `prescripcion_id UUID NULL REFERENCES public.prescripciones_electronicas(id) ON DELETE SET NULL` en `public.pedidos_estudios_oftalmo` con índice parcial **no único** (`WHERE prescripcion_id IS NOT NULL`), ya que `pedidos_estudios_oftalmo` guarda **1 fila por estudio** agrupadas por `lote_id`.
* **Flujo de emisión para `pedido_estudios`:**
  * `prescripciones_electronicas` es la única fuente de verdad de firma y snapshot PDF. Al firmar/emitir un `pedido_estudios`, se crean/vinculan las filas de `pedidos_estudios_oftalmo` del lote con el mismo `prescripcion_id` y se sincroniza `geclisa_pim_id` si el médico posee sesión Geclisa activa (en ausencia de validación Geclisa, permanece en contingencia local sin `firma_url` embebida).
  * `BorradorCreateRequest` y `BorradorUpdateRequest` (`backend/app/routers/prescripciones.py:38–73`) incorporan `datos_opticos: Optional[dict] = None` y `datos_estudios_json: Optional[dict] = None`.
* **Identidad y firma obligatoria (`auth.py`, `db.py`, `prescripciones_service.py`):**
  * Agregar `firma_url: Optional[str] = None` a `PhysicianContext` (`backend/app/auth.py:395`), poblándola en `resolve_authenticated_physician()`.
  * Corregir `obtener_prestador_por_cirujano(medico_id=None, medico_nombre=None)` (`db.py:11780–11787`) preservando su firma exacta (también invocada en `pdf_service.py:1621` y `notificacion_prestadores_service.py:204`): intentar lookup por UUID (`prestadores.id`), luego `int(medico_id)` (`geclisa_pre_id`) y luego `ilike` sobre `nombre_apellido`.
  * Incluir `firma_url` en `_generar_pdf_indicacion_centrovision()`, `_resolve_profesional_perfil()` y `generar_pdf_lote_estudios()`.
  * **Residentes supervisados (sin herencia silenciosa):** eliminar cualquier copia automática de `firma_url` desde `medico_titular_id`. Un residente supervisado crea un `borrador_pendiente` asignado a `medico_titular_id` en `BandejaFirmaMedicaDrawer` para que el titular firme bajo su propio JWT.
  * `obtener_pdf_bytes()` (`GET /api/prescripciones/{id}/pdf`) falla cerrado con **HTTP `409 Conflict`** cuando `estado not in ("emitida_electronica", "emitida_fallback_local")`, evitando envenenar Storage con borradores sin marca de agua.
* **Bloqueo de rutas legacy y unificación de ledger:**
  * Proteger `POST /api/oftalmo/{paciente_id}/pedidos-estudios` (`main.py:11290–11310`) exigiendo perfil médico (`403` para no médicos) y re-lanzando `HTTPException` antes de `except Exception`.
  * En `POST /api/expediente-quirurgico/{asesoria_id}/emitir-indicaciones`, `POST /api/turnos-quirofano/{turno_id}/enviar-indicaciones-postqx` y `PUT /api/indicaciones/emisiones/{emision_id}/reeditar`: responder HTTP `403` a no médicos indicando usar `POST /api/prescripciones/borradores`; cuando las invoque un médico, delegar internamente a `prescripciones_service.emitir_directo()` para mantener un único ledger inmutable.
* **Contratos exactos de endpoints nuevos / actualizados:**
  * `GET /api/prescripciones/{id}/preview-borrador` — Permiso: `prescripciones:ver`. Renderiza en memoria (`es_borrador=True`, sin imagen `firma_url`, sin escribir en Storage). Headers: `Content-Type: application/pdf`, `Cache-Control: no-store`. Errores: `404` si no existe, `409` si ya está emitida/anulada.
  * `POST /api/indicaciones/preview-pdf` — Cuando el solicitante no es médico autenticado o solicita vista previa de borrador, renderiza con marca de agua diagonal `"BORRADOR — PENDIENTE FIRMA MÉDICA"` y sin imagen `firma_url`. Header: `Cache-Control: no-store`.
  * `POST /api/oftalmo/{paciente_id}/pdf-evolucion/{consulta_id}` — Track B. Sin body requerido. Permisos: roles con lectura de HC (`historias_clinicas:ver` / médico / administración autorizada) + validación IDOR sobre `paciente_id`/`consulta_id`. Registra evento de auditoría `EXPORTAR_HC_PDF`. Respuesta: `application/pdf` (`Cache-Control: no-store`).
  * `POST /api/oftalmo/{paciente_id}/pdf-resumen-hc` — Track B. Body: `{ "secciones_resumen": string[] }` (sin texto libre clínico editable ni `autorizar_oct`, preservando integridad bajo Ley 26.529). Mismos permisos, validación IDOR y auditoría `EXPORTAR_HC_PDF`. Respuesta: `application/pdf` (`Cache-Control: no-store`).

### Retiro de `PrintTemplates.tsx` y Reconexión de `ModalImpresionEditable.tsx`

* **Conservar `ModalImpresionEditable.tsx`** únicamente como modal selector de checkboxes `secciones_resumen` para `POST /api/oftalmo/{paciente_id}/pdf-resumen-hc` + `printPdfBlob()`. Se eliminan del modal el texto libre clínico editable y la opción `autorizar_oct` (que corresponde a una orden de estudio en Track A).
* **Eliminar únicamente `PrintTemplates.tsx`.**
* Actualizar todos los call sites de impresión en `frontend/src/`: `ModalHistoriaClinica.tsx`, `DrawerAccionesRapidas.tsx` (`L1709, L1715`), `TabRecetasAnteojos.tsx` (`L1567`), `TabPedidosEstudios.tsx` (`L1611/1625`), `TabRecetasMedicamentos.tsx` y `TabIndicaciones.tsx`.
* Nuevo helper `printPdfBlob(blob)` en `frontend/src/lib/printPdfBlob.ts`: crea `blob:` URL, carga en `<iframe>` oculto, ejecuta `contentWindow.print()`, difiere `URL.revokeObjectURL` hasta `afterprint` + timeout de seguridad de 60 s, y ofrece fallback `window.open(url, '_blank')` si el navegador/visor embebido impide imprimir desde iframe.

### Estrategia de entrega en 3 cortes incrementales

* **Slice 1 (Marco visual compartido + bugs de firma/logo + PDF combinado QBI2):** `clinical_pdf_chrome.py`, `PhysicianContext.firma_url`, fixes en `db.py` / `config_service.py` / `indicaciones_pdf_service.py` / `prescripciones_service.py` / `historia_oftalmo_service.py` y limpieza de doble escritura + toggle `mostrar_firma` en `IndicacionesTemplateDesignerCard.tsx`.
* **Slice 2 (Firma médica obligatoria + Bandeja unificada):** migración SQL `pedido_estudios`, `datos_opticos`/`datos_estudios_json` en requests de borrador, `409` en `obtener_pdf_bytes` para borradores, `preview-borrador` en memoria, bloqueo `403` en `pedidos-estudios` y rutas legacy (con delegación a `emitir_directo()` para médicos), y habilitación de `pedido_estudios`/`receta_anteojos` en `BandejaFirmaMedicaDrawer.tsx` reutilizando `handleBatchSign()`.
* **Slice 3 (Track B + retiro de `PrintTemplates.tsx`):** endpoints y builders de Evolución/Resumen HC con RBAC/IDOR/auditoría, helper `printPdfBlob`, reconexión de `ModalImpresionEditable.tsx` solo para `secciones_resumen`, actualización de los 6 componentes consumidores y eliminación de `PrintTemplates.tsx`.

## Alternatives Considered

### Alternative A: Reemplazar el PDF oficial de QBI2 para medicamentos por un PDF propio únicamente con QR

* **Pros**: Un único formato visual homogéneo en todas las páginas de la receta de medicamentos.
* **Cons**: Riesgo de rechazo en farmacias que escanean códigos de barras 1D del PDF nativo de QBI2 y pérdida de trazabilidad 1:1 cuando una prescripción multi-droga genera múltiples enlaces en `links_electronicos_json`.
* **Reason for Rejection**: Rechazada por el autor: se eligió el PDF combinado (página 1 en Lienzo Maestro adaptada al `mediabox` de QBI2 con QR + links Ley 27.553 seguida por las páginas oficiales de QBI2).

### Alternative B: Construir un único megagenerador `generar_pdf_maestro()` parametrizado para los 7 tipos

* **Pros**: Un solo punto de entrada con lógica condicional para cada tipo de documento.
* **Cons**: `indicaciones_pdf_service.py` ya supera las 1.400 líneas; concentrar allí los 7 diseños acoplaría tablas ópticas, recetas multi-droga, estudios y resúmenes cronológicos en una función difícil de mantener.
* **Reason for Rejection**: Sobre-ingeniería. La composición mediante helpers compartidos en `clinical_pdf_chrome.py` reduce duplicación manteniendo cada builder acotado y legible.

### Alternative C: Mantener `PrintTemplates.tsx` para Ficha de Evolución o Resumen HC

* **Pros**: Evita crear builders backend para Evolución y Resumen HC en esta fase.
* **Cons**: Mantiene la divergencia visual (HTML blanco y negro del navegador vs. PDFs del Lienzo Maestro) y conserva dos caminos de impresión en `ModalHistoriaClinica.tsx`.
* **Reason for Rejection**: Rechazada por el autor: toda impresión clínica saldrá del backend con la identidad visual de `lienzo_indicaciones`.

### Alternative D: Exigir `BandejaFirmaMedicaDrawer` / QBI2 para Ficha de Evolución y Resumen HC

* **Pros**: Aplica el mismo flujo de aprobación a todos los documentos sin distinción.
* **Cons**: Ficha de Evolución y Resumen HC son exportaciones documentales bajo Ley 26.529 que pueden contener evoluciones de varios médicos; QBI2 no las firma y exigir paso por bandeja bloquearía al personal administrativo al entregar copias al paciente.
* **Reason for Rejection**: Rechazada por el autor: se separa Track A (prescriptivo, firma obligatoria) de Track B (documental de HC, foliado y atribución por evolución sin bandeja).

### Alternative E: Bloquear descargas históricas cuando falte `firma_url`

* **Pros**: Garantiza que ninguna descarga pueda salir sin imagen de firma.
* **Cons**: Registros históricos en `pedidos_estudios_oftalmo`, `recetas_farmacos_oftalmo` o `emisiones_indicaciones_geclisa` pueden carecer de `firma_url` o `profesional_user_id`; bloquear su lectura incumpliría el acceso legal a la HC (Ley 26.529).
* **Reason for Rejection**: La validación obligatoria de `firma_url` aplica únicamente al crear, firmar o emitir documentos nuevos, preservando la lectura de históricos.

### Alternative F: Agregar un nuevo endpoint `POST /api/prescripciones/firmar-lote`

* **Pros**: Centralizaría un bucle de firma en el backend.
* **Cons**: `BandejaFirmaMedicaDrawer.tsx:177–247` ya implementa selección múltiple y `handleBatchSign()` con `expected_version`, `confirmado_reasignacion`, barra de progreso en vivo y manejo de re-autenticación `401` de Geclisa; duplicarlo degradaría la UX y arriesgaría omitir controles optimistas.
* **Reason for Rejection**: Cortado por YAGNI; se reutiliza `handleBatchSign()`.

## Non-Functional Requirements

* **Cumplimiento legal (Ley 27.553 y Ley 26.529):** el PDF combinado de medicamentos preserva el PDF oficial de QBI2 y sus códigos de barras 1D; la contingencia local suprime `firma_url`, advierte firma hológrafa en papel y bloquea despacho por WhatsApp (`422`) para `tipo == 'receta'`. Los borradores nunca escriben en Storage ni muestran `firma_url`. Los PDFs firmados de **Track A** se almacenan una sola vez en `prescripciones-pdfs` (inmutabilidad histórica ante cambios futuros en `lienzo_indicaciones`). Las lecturas históricas jamás se bloquean por falta de `firma_url`. Track B incluye foliado `Página X de Y`, atribución de médico/matrícula por cada evolución y auditoría `EXPORTAR_HC_PDF` sin permitir texto libre editable que altere el registro clínico.
* **Seguridad y RBAC:** la identidad del médico firmante proviene exclusivamente del JWT autenticado (`PhysicianContext`); residentes supervisados no heredan `firma_url` silenciosamente. Rutas legacy y `POST /api/oftalmo/{paciente_id}/pedidos-estudios` bloquean con `403` a usuarios no médicos. `GET /api/prescripciones/{id}/pdf` devuelve `409` para borradores. La descarga de `firma_url` aplica allowlist de origen (bucket de Supabase Storage) para prevenir SSRF. Track B valida permisos y acceso al paciente (prevención IDOR).
* **Rendimiento, caché y dependencias:** cero dependencias nuevas (`reportlab`, `pypdf` y `qrcode` ya están instalados en `backend/requirements.txt`). Renderizado en memoria sin headless browser; las reimpresiones de **Track A** se sirven desde `prescripciones-pdfs` en Storage, mientras que **Track B** se genera bajo demanda con `Cache-Control: no-store`. Tras `POST /api/settings`, existe una ventana de consistencia eventual de hasta 30 s en entornos con más de un worker debido a la caché en memoria de `config_service.py`.
* **Rollout y rollback:** despliegue progresivo Slice 1 → Slice 2 → Slice 3. La migración SQL es aditiva y retrocompatible; los archivos históricos en `/static/indicacion_*.pdf` siguen disponibles para solo lectura.

## Future Improvements

* **Protocolos quirúrgicos institucionales pre-aprobados**: Si el volumen de firmas en Quirófano/Asesoramiento genera demoras, permitir plantillas bloqueadas firmadas de forma versionada por Dirección Médica (solo interpolando paciente/fecha/cirugía), degradando a firma médica en vivo ante cualquier edición clínica.
* **Extensión a Presupuestos, Consentimientos y Parte Quirúrgico**: Migrar posteriormente los generadores de `pdf_service.py` al mismo sistema de identidad visual.
* **Exportación asíncrona de Resúmenes HC extensos**: Encolar en background la generación de PDFs cuando un paciente supere 50 evoluciones.

## Detailed Implementation Plan

### Slice 1 — Marco Visual Compartido, Correcciones de Firma/Logo y PDF Combinado QBI2

#### 1. `backend/app/services/clinical_pdf_chrome.py` (Create)
* **Type / Scope**: Módulo Python ReportLab + `pypdf`.
* **Proposed Changes**:
  * `load_lienzo_config(override=None)`: lee `lienzo_indicaciones` desde `config_service.load_settings()`, resuelve `logo_url` (`lienzo_indicaciones.logo_url` → fallback `clinica.logo_url`) y fuerza `mostrar_firma = True`.
  * `resolve_page_geometry(tamano_hoja, target_mediabox=None)`: calcula dinámicamente `page_size`, márgenes, ancho útil y coordenadas para `media_a4_horizontal`, `a4` y `letter` (o adapta la portada al `mediabox` de QBI2 cuando `target_mediabox` está presente).
  * `fetch_signature_image_bytes(firma_url)`: valida origen contra allowlist del bucket Supabase Storage, cachea bytes en memoria con TTL corto y falla cerrado (`502` si error de red o decodificación en Track A).
  * `NumberedCanvas`: subclase de `reportlab.pdfgen.canvas.Canvas` con doble pasada para `Página X de Y` (opcionalmente omitida en portada combinada QBI2).
  * `draw_clinical_chrome(canvas, doc, cfg, meta, es_borrador=False)`: callback `onPage` exclusivamente para marco de página (encabezado, pie configurable, numeración y marca de agua diagonal `"BORRADOR — PENDIENTE FIRMA MÉDICA"`).
  * Flowables `KeepTogether`: `build_patient_card(paciente, content_width, styles)`, `build_signature_block(...)` (omite imagen `firma_url` si `es_fallback_local=True` o `es_borrador=True`, dejando línea de firma hológrafa), `build_compliance_zone(links_electronicos, ...)` (QR + todos los links Ley 27.553) y `build_contingency_banner(...)` (conserva `"CONTINGENCIA LOCAL"`).
  * `merge_pdfs_bytes(parts)`: concatenación en memoria con `pypdf.PdfWriter`.

#### 2. `backend/app/auth.py` (Modify)
* **Type / Scope**: Contexto de autenticación médica.
* **Proposed Changes**: Agregar `firma_url: Optional[str] = None` a `PhysicianContext` (`L395`) y poblarlo en `resolve_authenticated_physician()`.

#### 3. `backend/app/db.py` (Modify)
* **Type / Scope**: Helper de consulta Supabase.
* **Proposed Changes**: Corregir `obtener_prestador_por_cirujano(medico_id=None, medico_nombre=None)` (`L11780–11787`), preservando la firma exacta (usada también en `pdf_service.py:1621` y `notificacion_prestadores_service.py:204`), para intentar búsqueda por UUID (`prestadores.id`) antes de `int(medico_id)` (`geclisa_pre_id`) o `ilike` sobre `nombre_apellido`.

#### 4. `backend/app/services/config_service.py` (Modify)
* **Type / Scope**: Configuración global.
* **Proposed Changes**: Forzar `lienzo_indicaciones.mostrar_firma = True` en `apply_inheritance()` y `save_settings()` para neutralizar valores `false` históricos en `configuracion_sistema`.

#### 5. `backend/app/services/indicaciones_pdf_service.py` (Modify)
* **Type / Scope**: Generadores ReportLab.
* **Proposed Changes**:
  * Migrar `generar_pdf_indicacion_medica`, `generar_pdf_pedidos_estudios_a5` (`L791`) y `generar_pdf_receta_anteojos_a5` (`L1221`) a `clinical_pdf_chrome.py`, eliminando `#0E7C86`, `"CENTROVISIÓN"`, `settings.get("logo_url")` y coordenadas A5 rígidas.
  * Agregar `generar_pdf_receta_medicamentos_portada()` adaptando `page_size` al `mediabox` de QBI2, listando todos los links de `links_electronicos_json`, omitiendo `"Página X de Y"` en portada combinada y suprimiendo `firma_url` en contingencia local.
  * Limitar `estampar_banner_fallback_pdf()` únicamente a PDFs externos de terceros para evitar doble banner.

#### 6. `backend/app/services/historia_oftalmo_service.py` (Modify)
* **Type / Scope**: Servicio HCE.
* **Proposed Changes**: En `_resolve_profesional_perfil()` y `generar_pdf_lote_estudios()` (`L1766–1778`), resolver y pasar `firma_url` desde `prestadores` del médico firmante (sin herencia silenciosa para residentes).

#### 7. `backend/app/services/prescripciones_service.py` (Modify)
* **Type / Scope**: Servicio de prescripciones electrónicas.
* **Proposed Changes**:
  * En `_generar_pdf_indicacion_centrovision()` (`L1831`), utilizar `physician.firma_url` desde `PhysicianContext` (y consultar `prestadores` solo si no se pasó `physician`).
  * Corregir precedencia en `_resolver_pdf_indicacion()` (`L1941–1944`): solo `tipo == 'receta'` concatena PDF externo QBI2; `indicacion`, `certificado` y `pedido_estudios` renderizan siempre en Lienzo Maestro.
  * En `_completar_estado_y_artefactos_receta()`, persistir `link_electronico` / `links_electronicos_json` **antes** del merge, leer `mediabox` de QBI2 y generar el **PDF combinado** vía `merge_pdfs_bytes`. En contingencia local sin QBI2, generar portada sin `firma_url`, con línea hológrafa, banner `"CONTINGENCIA LOCAL"` y bloquear `despachar_prescripcion_whatsapp` (`422`) solo para `tipo == 'receta'`.
  * En `obtener_pdf_bytes()` (`L1358–1420`), devolver HTTP `409 Conflict` cuando `estado not in ("emitida_electronica", "emitida_fallback_local")`. Exigir `firma_url` (`422` si falta, `502` si descarga/decode falla) únicamente al crear/firmar/emitir; nunca bloquear lecturas de documentos emitidos históricos.
  * Eliminar llamadas duplicadas a `estampar_banner_fallback_pdf()` (`L1059`, `L1402`) sobre PDFs propios de Lienzo Maestro.

#### 8. `frontend/src/components/settings/IndicacionesTemplateDesignerCard.tsx` (Modify)
* **Type / Scope**: Diseñador de Lienzo Maestro en Ajustes.
* **Proposed Changes**: Eliminar el `upsert` directo a Supabase desde el navegador (dejar solo `POST /api/settings`), bloquear el toggle `mostrar_firma` con aviso legal y aclarar que el diseño aplica a todos los documentos clínicos.

### Slice 2 — Migración `pedido_estudios`, Bandeja de Firma Unificada y Bloqueo Legacy

#### 9. `supabase/migrations/20261226_prescripciones_pedido_estudios.sql` (Create)
* **Type / Scope**: Migración SQL aditiva.
* **Proposed Changes**:
  * Lookup dinámico en `pg_constraint` para extender el `CHECK` de `prescripciones_electronicas.tipo` con `'pedido_estudios'`.
  * Agregar `datos_estudios_json JSONB NULL` en `public.prescripciones_electronicas`.
  * Agregar `prescripcion_id UUID NULL REFERENCES public.prescripciones_electronicas(id) ON DELETE SET NULL` en `public.pedidos_estudios_oftalmo` con índice parcial **no único** (`WHERE prescripcion_id IS NOT NULL`).

#### 10. `backend/app/services/prescripciones_service.py` y `backend/app/routers/prescripciones.py` (Modify)
* **Type / Scope**: Servicio y router de prescripciones.
* **Proposed Changes**:
  * Agregar `datos_opticos: Optional[dict] = None` y `datos_estudios_json: Optional[dict] = None` a `BorradorCreateRequest` y `BorradorUpdateRequest` (`routers/prescripciones.py:38–73`).
  * Habilitar `'receta_anteojos'` y `'pedido_estudios'` en `crear_borrador()`, `TIPOS_INDICACION_MEDICA` y `_resolver_pdf_indicacion()`, sincronizando filas de `pedidos_estudios_oftalmo` (`prescripcion_id`) y `geclisa_pim_id` al emitir.
  * Agregar `GET /api/prescripciones/{id}/preview-borrador` (en memoria, `es_borrador=True`, sin `firma_url`, sin escribir en Storage, `Cache-Control: no-store`, permiso `prescripciones:ver`).

#### 11. `backend/app/services/indicaciones_service.py` y `backend/app/main.py` (Modify)
* **Type / Scope**: Rutas legacy de Quirófano/Asesoramiento y Pedidos de Estudios.
* **Proposed Changes**:
  * Proteger `POST /api/oftalmo/{paciente_id}/pedidos-estudios` (`main.py:11290–11310`) con `403` para no médicos, re-lanzando `HTTPException` antes de `except Exception`.
  * En `POST /api/expediente-quirurgico/{id}/emitir-indicaciones`, `POST /api/turnos-quirofano/{id}/enviar-indicaciones-postqx` y `PUT /api/indicaciones/emisiones/{id}/reeditar`: responder HTTP `403` a usuarios no médicos; si invoca un médico, delegar internamente a `prescripciones_service.emitir_directo()`.
  * En `POST /api/indicaciones/preview-pdf`: estampar marca de agua borrador sin `firma_url` cuando corresponda y devolver `Cache-Control: no-store`.

#### 12. `frontend/src/lib/prescripcionesApi.ts` y `frontend/src/components/prescripciones/BandejaFirmaMedicaDrawer.tsx` (Modify)
* **Type / Scope**: Cliente API y bandeja de firma médica.
* **Proposed Changes**: Soportar `pedido_estudios` y borradores de `receta_anteojos` (incluyendo `datos_opticos` / `datos_estudios_json`), preview borrador y reutilizar el `handleBatchSign()` existente (`L177–247`) sin crear un endpoint `firmar-lote`.

#### 13. `frontend/src/components/quirofano/SeccionIndicacionesExpediente.tsx`, `frontend/src/components/quirofano/ModalEnviarIndicacionesQuirofano.tsx`, `frontend/src/components/historia-clinica/TabPedidosEstudios.tsx` y `frontend/src/components/historia-clinica/TabRecetasAnteojos.tsx` (Modify)
* **Type / Scope**: Emisores de documentos Track A.
* **Proposed Changes**: Para usuarios no médicos o residentes supervisados, ocultar emisión directa y enviar siempre a `crearBorrador()` + preview borrador; para médicos titulares, emitir firmado directamente.

### Slice 3 — Track B (Evolución y Resumen HC) y Retiro de `PrintTemplates.tsx`

#### 14. `backend/app/services/indicaciones_pdf_service.py` y `backend/app/main.py` (Modify)
* **Type / Scope**: Builders y endpoints Track B.
* **Proposed Changes**: Agregar `generar_pdf_evolucion_hc()` y `generar_pdf_resumen_hc()` (marco visual compartido de `lienzo_indicaciones`, `tamano_hoja` configurado, `NumberedCanvas` `Página X de Y`, atribución médico/matrícula por evolución) y endpoints `POST /api/oftalmo/{paciente_id}/pdf-evolucion/{consulta_id}` y `POST /api/oftalmo/{paciente_id}/pdf-resumen-hc` (solo `secciones_resumen`, RBAC + IDOR + auditoría `EXPORTAR_HC_PDF`, `Cache-Control: no-store`).

#### 15. `frontend/src/lib/printPdfBlob.ts` (Create)
* **Type / Scope**: Utilidad frontend de impresión.
* **Proposed Changes**: Helper de impresión en 1 clic mediante `<iframe>` oculto + `contentWindow.print()`, difiriendo `URL.revokeObjectURL` (`afterprint` + timeout de 60 s) y fallback `window.open(url, '_blank')`.

#### 16. `frontend/src/components/ModalHistoriaClinica.tsx`, `frontend/src/components/historia-clinica/DrawerAccionesRapidas.tsx`, `frontend/src/components/historia-clinica/TabRecetasAnteojos.tsx`, `frontend/src/components/historia-clinica/TabPedidosEstudios.tsx`, `frontend/src/components/historia-clinica/TabRecetasMedicamentos.tsx`, `frontend/src/components/historia-clinica/TabIndicaciones.tsx` y `frontend/src/components/historia-clinica/print/ModalImpresionEditable.tsx` (Modify)
* **Type / Scope**: Integración de impresión en HCE.
* **Proposed Changes**: Conservar `ModalImpresionEditable.tsx` reconectado a `POST /api/oftalmo/{paciente_id}/pdf-resumen-hc` solo con checkboxes `secciones_resumen` (eliminar texto libre clínico editable y `autorizar_oct`). Actualizar todos los call sites de `handleImprimir` (`DrawerAccionesRapidas.tsx:1709,1715`, `TabRecetasAnteojos.tsx:1567`, `TabPedidosEstudios.tsx:1611/1625`, `TabRecetasMedicamentos.tsx`, `TabIndicaciones.tsx`, `ModalHistoriaClinica.tsx`) para usar endpoints PDF + `printPdfBlob()`.

#### 17. `frontend/src/components/historia-clinica/print/PrintTemplates.tsx` (Delete)
* **Type / Scope**: Limpieza de impresión HTML legacy.
* **Proposed Changes**: Eliminar únicamente `PrintTemplates.tsx` tras migrar todos sus consumidores.

### Tests

#### 18. `backend/tests/test_pdf_unificado_y_firma.py` (Create) y actualización de `backend/tests/test_prescripciones_receta_anteojos.py` (Modify)
* **Type / Scope**: Tests unitarios (`pytest`).
* **Proposed Changes**:
  * En `test_pdf_unificado_y_firma.py`: cubrir `clinical_pdf_chrome.py` (3 tamaños de hoja, `mostrar_firma=True`, `logo_url`, `NumberedCanvas`, `merge_pdfs_bytes`), supresión de `firma_url` en `es_fallback_local`/`es_borrador`, `PhysicianContext.firma_url` (caché + allowlist + `422`/`502`), `obtener_prestador_por_cirujano` con UUID preservando firma, `generar_pdf_lote_estudios` con `firma_url`, PDF combinado QBI2 (adaptación de `mediabox`, persistencia previa al merge, multi-link, bloqueo WhatsApp solo para `tipo == 'receta'`), `409` en `obtener_pdf_bytes` para borradores, `preview-borrador` en memoria (`Cache-Control: no-store`), `pedido_estudios` multi-fila con `prescripcion_id` no único, `403` en `pedidos-estudios` y rutas legacy para no médicos, identidad derivada exclusivamente del JWT y builders Track B (RBAC, IDOR, auditoría `EXPORTAR_HC_PDF`, foliado).
  * En `test_prescripciones_receta_anteojos.py`: actualizar/compatibilizar mocks de `"app.services.indicaciones_pdf_service.load_settings"` (L78, L128), verificar preservación de `"CONTINGENCIA LOCAL"` (L106) y ajustar casos con `firma_url: ""` (L125, L274).

### Verification Plan

* `pytest backend/tests/test_pdf_unificado_y_firma.py backend/tests/test_hce_estudios_packs_y_pdf.py backend/tests/test_prescripciones_receta_anteojos.py backend/tests/test_flujos_clinicos_criticos.py -v`
* `npx tsc --noEmit` y `npm run build` en `frontend/`
* Verificar que no queden imports de `PrintTemplates` en `frontend/src/`.
* Chequeo estático de que `IndicacionesTemplateDesignerCard.tsx` no invoca Supabase directamente desde el navegador.
* Verificación manual de CUJ 1–5 (incluyendo impresión 1-clic en A5 horizontal y A4, y preview borrador sin escritura en Storage).

--------------------------------------------------------------------------------

*Drafted with EGM*
