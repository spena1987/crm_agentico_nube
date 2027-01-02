# Unificación de la Pestaña Estudios con Archivos Geclisa y Análisis IA Integrado

* **Author:** malko
* **Status:** Approved
* **Date:** 2027-01-02

--------------------------------------------------------------------------------

## Overview

Este documento define el diseño técnico para convertir a la pestaña **`Estudios` (`TabEstudios`)** en la única superficie operativa de trabajo con estudios oftalmológicos dentro de la Historia Clínica Electrónica (`ModalHistoriaClinica`).

Se fusionan en vivo los registros locales de `estudios_oftalmo` (Supabase) con los archivos de Geclisa (`GET /api/geclisa/pacientes/{fichaId}/archivos`), deduplicados por `geclisa_as_id` sin copiar filas a Supabase. Se extrae un único visor PDF autenticado (`ModalVisorPdfGeclisa`), se incorpora el botón **`Analizar IA`** junto a **`Ver`** y la selección múltiple por checkbox (`1..4` estudios) usando un **único modal de lanzamiento** (`ClinicalAiLaunchModal`) con nota/prompt clínico opcional (`consulta_notes`) y `study_type` por estudio. El panel de síntesis global de Etapa 2 (`Aplicar borrador a la consulta`) se reubica dentro de `TabEstudios`, **`TabGeclisaLegado` (Archivos Geclisa)** queda como vista histórica de solo lectura, y **`ClinicalAiFloatingBar`** navega directamente a `initialTab: 'estudios'`.

## The Problem

1. **Flujo fragmentado en dos pestañas:** hoy `Estudios` (`TabEstudios`) muestra solo filas de `estudios_oftalmo` (quedando en `0` cuando el paciente tiene estudios cargados únicamente en Geclisa, como `CORNEJO, DIEGO MARTIN`), mientras el análisis de IA vive escondido dentro de `Ficha Geclisa -> Archivos Geclisa`.
2. **Lista duplicada en `Archivos Geclisa`:** `ClinicalAiStudyAssistant` renderiza una lista de checkboxes encima de las mismas tarjetas de archivos, duplicando visualmente los estudios.
3. **Visores PDF con fallos de autenticación y fuga de memoria:**
   * `TabEstudios.tsx` abre archivos con `<a href={est.archivo_url} target="_blank">` y `window.open('${BACKEND_URL}/api/geclisa/archivos/${asId}/ver', '_blank')`, sin enviar el header `Authorization`.
   * `TabGeclisaLegado.tsx` usa `<iframe src={blobUrl || '${BACKEND_URL}/api/geclisa/archivos/${archivoVisor.as_id}/ver'} />`, disparando una petición sin token mientras `blobUrl` es `null`, y solo revoca `objectURL` cuando se cierra el visor (no al cambiar directo de archivo ni al desmontar).
4. **Fetches duplicados y contador desfasado:** `TabEstudios` y `TabGeclisaLegado` consultan `listPatientStudyAnalyses(pacienteId)` por separado, y el badge `Estudios N` en `ModalHistoriaClinica.tsx` solo cuenta `estudios.length` de Supabase.
5. **Destino incorrecto de la barra flotante:** `ClinicalAiFloatingBar` redirige siempre a `initialTab: 'geclisa', initialSubTab: 'archivos'` al pulsar **`Abrir HCE`**.

## Goals

* Fusionar en vivo `estudios_oftalmo` y archivos Geclisa en `TabEstudios`, deduplicando por `geclisa_as_id`, con carga desacoplada (*local-first*), `AbortController` por `paciente_id` y degradación parcial no bloqueante si Geclisa falla o demora.
* Centralizar el fetch/estado de `archivosGeclisa` y `analysesByAsId` en `ModalHistoriaClinica.tsx` para evitar peticiones duplicadas entre pestañas y mantener coherente el contador `Estudios N`.
* Extraer un único `ModalVisorPdfGeclisa` autenticado (`getAuthHeaders()`, sin `<iframe>` hasta tener `blobUrl`, y `URL.revokeObjectURL` correcto en cleanup al cambiar `as_id` o desmontar).
* Ofrecer en cada tarjeta PDF de `TabEstudios` el botón **`Analizar IA`** (junto a **`Ver`**) y checkbox para multi-selección (`N / 4 seleccionados`), ambos abriendo el mismo `ClinicalAiLaunchModal` con `consulta_notes` opcional (chips rápidos + límite de longitud + aviso no-PII), `study_type` editable por estudio y advertencia si existe un borrador `no_verificado` con correcciones humanas (`has_human_corrections = true`).
* Reubicar el panel colapsable de **Síntesis Clínica IA** (Etapa 2: `differential_diagnoses`, `therapeutic_approaches`, `draft_evolution`, `draft_conclusions`, `requiresAcknowledge` y **`Aplicar borrador a la consulta`**) dentro de `TabEstudios`, pasando `consultaId` y `onApplyDraftToConsulta` desde `ModalHistoriaClinica.tsx`.
* Encerrar `consulta_notes` como datos delimitados en `_build_reasoning_prompt()` (Etapa 2) y no inyectarla en Etapa 1.
* Dejar `TabGeclisaLegado` (Archivos Geclisa) como consulta histórica de solo lectura con banner superior hacia **`Estudios`**, conservando `Ver` (vía `ModalVisorPdfGeclisa`) y `StudyAnalysisStatusCard`.
* Redirigir `Abrir HCE` en `ClinicalAiFloatingBar` a `initialTab: 'estudios'` (sin `initialSubTab`).
* Garantizar asimetría segura de borrado: nunca mostrar `Eliminar` en tarjetas solo-Geclisa; en tarjetas `CRM` aclarar el alcance en la confirmación.

## Non-Goals

* Copiar o sincronizar automáticamente archivos de Geclisa hacia `estudios_oftalmo` en Supabase.
* Crear una nueva tabla SQL para persistir la síntesis combinada de Etapa 2 (sigue en el estado de jobs de `ClinicalAiContext`).
* Habilitar análisis IA para archivos no-PDF (`JPG`/`PNG`).
* Modificar las tablas, RPCs o el catálogo canónico de Fase 1 (`clinical_study_analyses`, `clinical_study_metrics`, `clinical_metric_catalog.py`).

## Critical User Journeys (CUJs)

### CUJ 1: Apertura de `Estudios` con fusión en vivo y carga parcial

* **Given**: El paciente tiene 0 filas en `estudios_oftalmo` y 4 archivos PDF en Geclisa (`ARGOS`, `OPTOMAP`, `MICROSCOPIA ESPECULAR`, `PENTACAM`).
* **When**: El médico abre `ModalHistoriaClinica` → `Estudios`.
* **Then**: Los estudios locales (`estudios_oftalmo`) se renderizan al instante; cuando responde Geclisa, los 4 archivos aparecen con badge `Geclisa` y `PDF`, sus estados persistidos (`IA · Sin verificar` / `Verificado`), y el contador de la pestaña refleja el total fusionado. Si Geclisa falla, los estudios locales siguen visibles junto con un banner inline con botón `Reintentar`.

### CUJ 2: Análisis individual con prompt/nota clínica opcional

* **Given**: El archivo `ARGOS` (PDF) se muestra en `Estudios`.
* **When**: El médico pulsa **`Analizar IA`** al lado de **`Ver`**, escribe una nota opcional (o elige un chip rápido como *Evaluar preop*) y confirma en `ClinicalAiLaunchModal`.
* **Then**: Se inicia un job asíncrono (`POST /api/clinical-ai/jobs`), la barra flotante muestra el progreso, y al terminar se refresca la tarjeta `StudyAnalysisStatusCard` y el panel de **Síntesis Clínica IA** en `Estudios`.

### CUJ 3: Selección múltiple (hasta 4 estudios) y síntesis conjunta

* **Given**: El paciente tiene 4+ archivos PDF en `Estudios`.
* **When**: El médico marca 2–4 checkboxes (`N / 4 seleccionados`; los no marcados se deshabilitan al llegar a 4), pulsa **`Analizar seleccionados con IA`** en la barra flotante, redacta una nota opcional y ajusta `study_type` por estudio en `ClinicalAiLaunchModal`.
* **Then**: Se ejecuta un único job multi-estudio; cada tarjeta actualiza su propio análisis persistido (`no_verificado`) y el panel colapsable **Síntesis Clínica IA** muestra diagnósticos diferenciales, conductas y el borrador editable listo para **`Aplicar borrador a la consulta`**.

### CUJ 4: Reapertura desde barra flotante y visor PDF autenticado

* **Given**: El médico cerró el modal mientras corría el análisis IA y terminó el job.
* **When**: Pulsa **`Abrir HCE`** en `ClinicalAiFloatingBar`, y luego **`Ver`** en un estudio de Geclisa (o `Ver PDF` dentro de `StudyAnalysisVerificationModal`).
* **Then**: Se abre `ModalHistoriaClinica` directamente en **`Estudios`**, y `ModalVisorPdfGeclisa` carga el PDF usando `getAuthHeaders()` sin abrir pestañas sin token ni filtrar `objectURL` al cambiar de archivo.

### CUJ 5: Consulta histórica en `Archivos Geclisa` (solo lectura)

* **Given**: El médico ingresa a `Ficha Geclisa -> Archivos Geclisa`.
* **When**: Observa la pestaña.
* **Then**: Ve un banner superior indicando que es vista histórica de solo lectura con enlace directo a **`Estudios`**, sin el formulario de checkboxes de IA; cada tarjeta conserva `Ver` (visor autenticado) y la tarjeta de estado `IA · Sin verificar` / `Verificado` apuntando al mismo `StudyAnalysisVerificationModal`.

## Technical Plan (Architecture)

### 1. Flujo de Datos y Componentes

```text
                    ModalHistoriaClinica.tsx
   +-----------------------------------------------------------+
   | Estado compartido por paciente_id (con AbortController):  |
   |  - estudios (estudios_oftalmo en Supabase)                |
   |  - archivosGeclisa (/api/geclisa/pacientes/{ficha}/archivos)|
   |  - analysesByAsId (/api/clinical-ai/patients/{id}/analyses)|
   |  - visorArchivo ({ as_id, titulo }) -> ModalVisorPdfGeclisa|
   +-----------------------------+-----------------------------+
                 |                               |
                 v                               v
        TabEstudios.tsx                  TabGeclisaLegado.tsx
   (única superficie operativa)         (solo lectura / legado)
   - merge en memoria por               - banner -> "Ir a Estudios"
     geclisa_as_id                      - botón Ver -> ModalVisorPdfGeclisa
   - badge CRM / Geclisa + PDF/IMG      - StudyAnalysisStatusCard
   - botón Analizar IA + checkbox N/4   (sin formulario de IA)
   - barra flotante multi-selección
   - panel colapsable Síntesis Etapa 2
     (+ Aplicar borrador a la consulta)
                 |
                 v
     ClinicalAiLaunchModal (1..4 estudios)
     - study_type por estudio (default 'auto')
     - consulta_notes opcional + chips rápidos
     - warning si has_human_corrections = true
                 |
                 v
       POST /api/clinical-ai/jobs
       (consulta_notes solo en Etapa 2,
        encerrado en <clinical_context>)
                 |
                 v
     ClinicalAiFloatingBar -> "Abrir HCE · Estudios"
       (initialTab: 'estudios')
```

### 2. Fusión en Vivo y Estado Compartido en `ModalHistoriaClinica.tsx`

* Al abrir un paciente (`isOpen && paciente?.id`), `ModalHistoriaClinica.tsx` ejecuta en paralelo (vía `Promise.allSettled` / funciones independientes con `AbortController` y token de secuencia `requestSeqRef`):
  1. `cargarArchivosGeclisa(fichaId)` → `GET /api/geclisa/pacientes/{fichaId}/archivos`.
  2. `cargarAnalisisPaciente(paciente.id)` → `GET /api/clinical-ai/patients/{paciente.id}/analyses`.
* **Degradación parcial:** si Geclisa falla o tarda, `estudios` (Supabase) sigue visible; `TabEstudios` muestra un banner inline no bloqueante (*"No se pudieron cargar archivos de Geclisa."*) con botón `Reintentar`.
* **Deduplicación determinista en `TabEstudios`:**
  * Se crea un `Set<number>` con los `geclisa_as_id` ya presentes en `estudios` (`estudios_oftalmo`).
  * Cada fila de `estudios_oftalmo` se muestra con badge `CRM` (y si tiene `geclisa_as_id`, conserva vínculo al PDF de Geclisa y a `StudyAnalysisStatusCard`).
  * Cada archivo de `archivosGeclisa` cuyo `as_id` **no** esté en el `Set` se agrega a la lista cronológica unificada con badge `Geclisa`, formato (`PDF` / `IMG`) y sin botón `Eliminar`.
* **Contador `Estudios N` en la pestaña:** refleja `estudios.length + archivosGeclisaUnicos.length` (actualizándose sin bloquear la apertura del modal).

### 3. Visor PDF Autenticado Único (`ModalVisorPdfGeclisa.tsx`)

* Se extrae el visor de `TabGeclisaLegado.tsx` a `frontend/src/components/historia-clinica/ModalVisorPdfGeclisa.tsx`.
* Contrato: `{ archivo: { as_id: number; titulo: string } | null; onClose: () => void }`.
* Hace `fetch` con `getAuthHeaders()` a `${BACKEND_URL}/api/geclisa/archivos/${archivo.as_id}/ver` con `AbortController`.
* **Nunca** renderiza `<iframe src>` sin `blobUrl` listo (evita requests 401 sin token).
* Revoca el `objectURL` en el **cleanup del `useEffect`** (al cambiar `archivo.as_id`, cerrar o desmontar), eliminando la fuga de memoria actual.
* Distingue estados: `Cargando PDF…`, `Sesión expirada (reintentar)`, y `No se pudo leer el archivo` con botón `Reintentar`.
* Reutilizado en `TabEstudios`, `TabGeclisaLegado` y el botón `Ver PDF` de `StudyAnalysisVerificationModal`.

### 4. Lanzamiento Unificado (`ClinicalAiLaunchModal.tsx`) y Síntesis Etapa 2

* **Disparadores en `TabEstudios`:**
  * En cada tarjeta PDF con `geclisa_as_id`:
    * Checkbox de selección (`N / 4 seleccionados`; al llegar a `4 / 4`, se deshabilitan únicamente los no seleccionados con tooltip).
    * Botón **`Analizar IA`** al lado de **`Ver`** (abre `ClinicalAiLaunchModal` con `[estudio]`).
  * En archivos no-PDF: checkbox y botón **`Analizar IA`** visibles en estado `disabled` con tooltip *"El análisis IA solo admite PDF por el momento. Podés abrir el archivo con Ver."*
  * **Barra flotante de selección** (cuando `selectedIds.length >= 1`): muestra `N / 4 seleccionados`, botón `Limpiar selección` y botón `Analizar seleccionados con IA` (abre `ClinicalAiLaunchModal` con los `1..4` estudios). Se agrega `pb-20` al listado para no tapar la última tarjeta.
* **`ClinicalAiLaunchModal.tsx`:**
  * Muestra la lista de estudios seleccionados (`1..4`) con selector `study_type` por estudio (`auto`, `biometry`, `pentacam`, `oct`, `specular_microscopy`, `other`).
  * Campo **`Nota clínica o indicación previa (opcional)`** (`maxLength={1000}`), aviso breve de no incluir datos personales (DNI, nombre, teléfono), y 3 chips rápidos de inserción: *Comparar evolución*, *Evaluar preop*, *Buscar signos de alarma*.
  * Si algún estudio seleccionado tiene `status === 'no_verificado' && has_human_corrections === true`, muestra advertencia visible antes de confirmar.
  * Mantiene el texto de la nota mientras el usuario agrega/quita estudios antes de enviar.
* **Panel colapsable de Síntesis Clínica IA (Etapa 2):**
  * Se extrae de `ClinicalAiStudyAssistant.tsx` a `frontend/src/components/historia-clinica/ClinicalAiSynthesisPanel.tsx` (o se reutiliza el bloque de resultados/borrador) dentro de `TabEstudios`.
  * Renderiza `differential_diagnoses`, `therapeutic_approaches`, `draft_evolution`, `draft_conclusions`, checkbox `requiresAcknowledge` y botón **`Aplicar borrador a la consulta`** (recibiendo `consultaId` y `onApplyDraftToConsulta` desde `ModalHistoriaClinica.tsx`).
  * Se dispara `onAnalysesUpdated` una sola vez por `jobId` completado (tracking con `useRef`).

### 5. Delimitador de `consulta_notes` en Backend (`clinical_ai_service.py`)

* `consulta_notes` **solo** se inyecta en Etapa 2 (`_build_reasoning_prompt()`), nunca en Etapa 1.
* Se envuelve en `<clinical_context_note>...</clinical_context_note>` indicando explícitamente que es una nota orientativa del médico (no altera las reglas ni el formato JSON ni reemplaza los valores verificables de los PDFs).

### 6. `TabGeclisaLegado.tsx` (Solo Lectura) y `ClinicalAiFloatingBar.tsx`

* **`TabGeclisaLegado.tsx`:**
  * Elimina `ClinicalAiStudyAssistant` de la subpestaña `archivos`.
  * Muestra un banner superior fijo: *"Vista de consulta histórica (solo lectura). Para analizar estudios con IA o combinarlos, ir a Estudios."* con botón que ejecuta `onGoToEstudios()`.
  * Recibe `archivosGeclisa`, `analysesByAsId`, `onOpenPdf` y `onRefreshAnalyses` desde `ModalHistoriaClinica.tsx` (sin duplicar fetches).
* **`ClinicalAiFloatingBar.tsx`:**
  * Actualiza `handleOpenHce` para pasar `{ initialTab: 'estudios', initialConsultaId: visibleJob.consulta_id || undefined }` (sin `initialSubTab`).
  * Etiqueta del botón: `Abrir HCE · Estudios`.

--------------------------------------------------------------------------------

## Non-Functional Requirements

* **Seguridad y privacidad:**
  * Ninguna descarga de PDF de Geclisa ocurre sin header `Authorization` (`ModalVisorPdfGeclisa`).
  * `consulta_notes` se delimita como dato no confiable en Etapa 2, con advertencia de no incluir PII y sin loguear su contenido crudo.
  * `AbortController` + `requestSeqRef` evitan fugas visuales cross-patient al cambiar rápido de paciente.
* **Rendimiento y memoria:**
  * Un único fetch por paciente para `archivosGeclisa` y `analysesByAsId` compartido entre `Estudios` y `Archivos Geclisa`.
  * Cleanup estricto con `URL.revokeObjectURL` al cambiar de archivo o cerrar/desmontar `ModalVisorPdfGeclisa`.
* **Compatibilidad:**
  * Feature flag `NEXT_PUBLIC_CLINICAL_AI_ENABLED` controla visibilidad de botones **`Analizar IA`**, checkboxes y panel de síntesis; el visor PDF autenticado y la fusión de lectura en `TabEstudios` funcionan independientemente del flag de IA.

--------------------------------------------------------------------------------

## Alternatives Considered

### Alternativa A: Copiar/sincronizar archivos de Geclisa dentro de `estudios_oftalmo` en Supabase

* **Pros:** una sola consulta SQL en `TabEstudios`.
* **Cons:** genera duplicados, resurrección fantasma al borrar filas en `Estudios`, y desincronización cuando Geclisa renombra o agrega archivos.
* **Motivo de rechazo:** Rejected by author: la fusión en vivo en memoria por `geclisa_as_id` evita duplicar datos y mantiene consistencia con Geclisa sin jobs de sincronización.

### Alternativa B: Dos flujos separados de lanzamiento IA (1 clic directo + formulario batch)

* **Pros:** ahorra 1 clic en análisis individuales sin nota.
* **Cons:** duplica estado, `STUDY_TYPE_OPTIONS`, confirmación de `has_human_corrections` y deja sin campo de nota/prompt al análisis individual.
* **Motivo de rechazo:** Rejected by author: el médico debe poder ingresar qué busca o una nota clínica tanto en análisis individual como en multi-estudio usando un único `ClinicalAiLaunchModal`.

### Alternativa C: Quitar `ClinicalAiStudyAssistant` sin reubicar la síntesis Etapa 2

* **Pros:** menor cantidad de código en `TabEstudios`.
* **Cons:** pierde diagnósticos diferenciales, conductas y el botón `Aplicar borrador a la consulta`.
* **Motivo de rechazo:** Rejected by review (`egm-zoom-out` / `egm-design`): se reubica el panel colapsable de Etapa 2 dentro de `TabEstudios`.

--------------------------------------------------------------------------------

## Detailed Implementation Plan

### Target Files to Create/Modify

#### 1. `backend/app/services/clinical_ai_service.py` (Modify)

* **Type / Scope**: Servicio Python existente.
* **Proposed Changes**: En `_build_reasoning_prompt()` (`clinical_ai_service.py:280`), envolver `consulta_notes` en `<clinical_context_note>...</clinical_context_note>` con instrucción explícita de tratarla como nota orientativa del médico (no como override del esquema JSON ni de la evidencia PDF). Confirmar que `consulta_notes` nunca se pasa a `_build_extraction_prompt()`.

#### 2. `backend/tests/test_clinical_ai_service.py` (Modify)

* **Type / Scope**: Tests unitarios (`pytest`).
* **Proposed Changes**: Verificar que `_build_reasoning_prompt()` delimita `consulta_notes` con `<clinical_context_note>` y no incluye PII adicional.

#### 3. `frontend/src/components/historia-clinica/ModalVisorPdfGeclisa.tsx` (Create)

* **Type / Scope**: Componente modal reutilizable de visor PDF autenticado.
* **Proposed Changes**: Mover la lógica del visor de `TabGeclisaLegado.tsx`; hacer `fetch` con `getAuthHeaders()` y `AbortController`; no renderizar `<iframe>` hasta que exista `blobUrl`; revocar `objectURL` en el cleanup del `useEffect`; distinguir estados `Cargando`, `Sesión expirada` y `Error` con botón `Reintentar`.

#### 4. `frontend/src/components/historia-clinica/ClinicalAiLaunchModal.tsx` (Create)

* **Type / Scope**: Modal unificado de lanzamiento IA (`1..4` estudios).
* **Proposed Changes**: Recibir `studies`, `analysesByAsId`, `onClose`, `onLaunch`. Permitir ajustar `study_type` por estudio (`STUDY_TYPE_OPTIONS`), ingresar `consulta_notes` opcional (`maxLength={1000}`, aviso no-PII, 3 chips rápidos), y mostrar confirmación explícita si algún estudio tiene `status === 'no_verificado' && has_human_corrections === true`.

#### 5. `frontend/src/components/historia-clinica/ClinicalAiSynthesisPanel.tsx` (Create)

* **Type / Scope**: Panel colapsable de resultados globales de Etapa 2.
* **Proposed Changes**: Extraer de `ClinicalAiStudyAssistant.tsx` la vista de `differential_diagnoses`, `therapeutic_approaches`, `draft_evolution`, `draft_conclusions`, `requiresAcknowledge`, errores parciales (`failed_studies` / `reasoning_error`) y el botón `Aplicar borrador a la consulta`.

#### 6. `frontend/src/components/historia-clinica/tabs/TabEstudios.tsx` (Modify)

* **Type / Scope**: Pestaña principal operativa de estudios.
* **Proposed Changes**:
  * Recibir `pacienteId`, `pacienteNombre`, `consultaId`, `archivosGeclisa`, `cargandoGeclisa`, `errorGeclisa`, `onRetryGeclisa`, `analysesByAsId`, `onRefreshAnalyses`, `onOpenPdf`, y `onApplyDraftToConsulta`.
  * Fusionar `estudios` + `archivosGeclisa` deduplicados por `geclisa_as_id` (mostrando banner no bloqueante si `errorGeclisa`).
  * Badges `CRM` / `Geclisa` y `PDF` / `IMG`; ocultar `Eliminar` en tarjetas solo-Geclisa; aclarar alcance al eliminar filas `CRM` vinculadas a `geclisa_as_id`.
  * Botón `Analizar IA` al lado de `Ver` + checkbox multi-selección (`N / 4 seleccionados`, deshabilitando no marcados en `4/4`, disabled con tooltip en no-PDF).
  * Barra flotante inferior (`pb-20` en listado) + `ClinicalAiLaunchModal` + `ClinicalAiSynthesisPanel` + `StudyAnalysisVerificationModal`.
  * Reemplazar `window.open` / `<a target="_blank">` para PDFs de Geclisa por `onOpenPdf`.

#### 7. `frontend/src/components/historia-clinica/tabs/TabGeclisaLegado.tsx` (Modify)

* **Type / Scope**: Pestaña histórica de solo lectura.
* **Proposed Changes**:
  * Quitar `ClinicalAiStudyAssistant` y el visor modal inline duplicado.
  * Agregar banner superior fijo hacia `Estudios` (`onGoToEstudios`).
  * Reutilizar `archivosGeclisa`, `analysesByAsId`, `onOpenPdf` y `onRefreshAnalyses` recibidos desde `ModalHistoriaClinica.tsx`.
  * Eliminar los `onClick` redundantes que disparaban fetches duplicados.

#### 8. `frontend/src/components/ModalHistoriaClinica.tsx` (Modify)

* **Type / Scope**: Contenedor HCE principal.
* **Proposed Changes**:
  * Elevar estado y carga de `archivosGeclisa` (con `AbortController` + `requestSeqRef`) y `analysesByAsId` para el paciente abierto.
  * Calcular el badge `Estudios N` usando el conteo fusionado (`estudios.length + archivosGeclisaUnicos.length`).
  * Pasar props compartidos y `onApplyDraftToConsulta` a `TabEstudios`, y `onGoToEstudios` + datos compartidos a `TabGeclisaLegado`.
  * Montar una sola instancia de `ModalVisorPdfGeclisa`.

#### 9. `frontend/src/components/ClinicalAiFloatingBar.tsx` (Modify)

* **Type / Scope**: Barra flotante global.
* **Proposed Changes**: En `handleOpenHce`, navegar a `{ initialTab: 'estudios', initialConsultaId: visibleJob.consulta_id || undefined }` (sin `initialSubTab`) y mostrar etiqueta `Abrir HCE · Estudios`.

### Verification Plan

* **Backend tests**: `pytest backend/tests/test_clinical_ai_service.py backend/tests/test_clinical_ai_router.py backend/tests/test_clinical_metric_catalog.py backend/tests/test_clinical_study_persistence.py`.
* **Static check & build frontend**: `cd frontend; npx tsc --noEmit` y `cd frontend; npm run build`.
* **Verificación en navegador (`http://localhost:3000/historias-clinicas`)**:
  1. Abrir `CORNEJO, DIEGO MARTIN` → pestaña `Estudios`: ver los 4 PDFs de Geclisa (`ARGOS`, `OPTOMAP`, `MICROSCOPIA ESPECULAR`, `PENTACAM`) con contador `Estudios 4`, badges `Geclisa`/`PDF` y tarjetas `IA · Sin verificar` / `Verificado`, sin botón `Eliminar`.
  2. Pulsar **`Analizar IA`** en un estudio, verificar `ClinicalAiLaunchModal` con `study_type` + `consulta_notes` opcional y chips rápidos.
  3. Seleccionar 2–3 estudios con checkboxes, verificar barra **`N / 4 seleccionados`** y lanzar análisis combinado; verificar que `ClinicalAiSynthesisPanel` muestra diagnósticos/borrador y **`Aplicar borrador a la consulta`** funciona.
  4. Cerrar modal, esperar finalización y pulsar **`Abrir HCE · Estudios`** en `ClinicalAiFloatingBar` → confirmar que abre directo en **`Estudios`**.
  5. Pulsar **`Ver`** en un PDF de Geclisa (y `Ver PDF` en `StudyAnalysisVerificationModal`) → verificar que carga autenticado sin `401` ni `target="_blank"`.
  6. Entrar a `Ficha Geclisa -> Archivos Geclisa` → confirmar banner de solo lectura con botón a `Estudios`, sin formulario de IA, conservando `Ver` y tarjetas de estado compartidas.

--------------------------------------------------------------------------------

*Drafted with EGM*
