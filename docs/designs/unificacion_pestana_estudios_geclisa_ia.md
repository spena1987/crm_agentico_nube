# Unificación de la Pestaña Estudios con Archivos Geclisa y Análisis IA Integrado

* **Author:** malko
* **Date:** 2027-01-02

## Overview

Hoy el médico debe entrar a `Ficha Geclisa -> Archivos Geclisa` para ejecutar el análisis de IA sobre PDFs de Geclisa, mientras la pestaña `Estudios` (`TabEstudios`) muestra únicamente filas de `estudios_oftalmo` en Supabase (quedando en `0` en pacientes como `CORNEJO, DIEGO MARTIN` que tienen 4 estudios en Geclisa).

Esta propuesta convierte a **`Estudios` (`TabEstudios`)** en la única superficie operativa de trabajo con estudios: fusiona en vivo `estudios_oftalmo` con `GET /api/geclisa/pacientes/{fichaId}/archivos` (deduplicados por `geclisa_as_id`, sin duplicar filas en Supabase), reemplaza el visor PDF no autenticado por un visor único con blob autenticado, y ofrece tanto un botón **`Analizar IA`** individual (junto a **`Ver`**) como selección múltiple por checkbox (hasta 4 estudios), ambos permitiendo ingresar una nota/prompt clínico opcional (`consulta_notes`) y ajustar `study_type` antes de disparar el job. **`Archivos Geclisa`** (`TabGeclisaLegado`) queda como vista histórica de solo lectura (sin formulario de IA, conservando `Ver` y la tarjeta `IA · Sin verificar` / `Verificado` compartida).

## Analysis

### Contradicciones e Ideas de Diseño (`egm-inventive-catalyst` & `egm-zoom-out`)

1. **Botón rápido en 1 clic vs. prompt/nota clínica y `study_type` previo:**
   * No construir dos UIs separadas (individual vs. batch). El backend y `useClinicalAiAnalysis` ya aceptan `1..4` estudios con `consulta_notes` y `study_type` por estudio en el mismo job asíncrono.
   * **Resolución:** Un **único modal/popover compacto de lanzamiento** que recibe `selectedStudies` (`length = 1` desde el botón `Analizar IA` de la tarjeta, o `1..4` desde los checkboxes + barra inferior). Incluye `consulta_notes` etiquetada explícitamente como **(opcional)** con chips rápidos (ej. *Comparar evolución*, *Evaluar preop*, *Signos de alarma*), selector de `study_type` pre-cargado (por defecto `auto`), y advertencia si algún estudio seleccionado tiene un borrador `no_verificado` con correcciones humanas (`has_human_corrections = true`).
2. **Lista única de tarjetas vs. síntesis combinada Etapa 2 (`Aplicar borrador a la consulta`):**
   * Hoy `ClinicalAiStudyAssistant.tsx` no es solo un selector: renderiza la síntesis global Etapa 2 (`differential_diagnoses`, `therapeutic_approaches`, `draft_evolution`, `draft_conclusions`, `requiresAcknowledge` y el botón **`Aplicar borrador a la consulta`**). Además, `ModalHistoriaClinica.tsx` solo pasa `consultaId` y `onApplyDraftToConsulta` a `TabGeclisaLegado` (L1806–1844), no a `TabEstudios` (L1699–1706).
   * **Resolución:** Quitar `ClinicalAiStudyAssistant` de `TabGeclisaLegado` **reubicando** el panel colapsable de **Síntesis Clínica IA** (resultados de Etapa 2 + `Aplicar borrador a la consulta`) dentro de `TabEstudios`, y pasando `consultaId` y `onApplyDraftToConsulta` desde `ModalHistoriaClinica.tsx`.
3. **Fusión en vivo con Geclisa vs. latencia, caídas y contador `Estudios N`:**
   * **Resolución:** Carga desacoplada (*local-first*): renderizar `estudios_oftalmo` de inmediato y consultar Geclisa en paralelo con `AbortController` scoped por `paciente_id` (evitando fugas cross-patient al cambiar rápido de paciente). Si Geclisa falla o tarda, mostrar banner no bloqueante (*"No se pudieron cargar archivos de Geclisa. Reintentar"*) sin ocultar los estudios locales. Elevar el fetch/cache de `archivosGeclisa` y `analysesByAsId` a `ModalHistoriaClinica.tsx` (un solo hook/estado compartido) para no duplicar requests al alternar entre `Estudios` y `Archivos Geclisa` y mantener consistente el contador `Estudios N`.

### Hallazgos Críticos de Seguridad, Integridad y Bugs Existentes (`egm-design` & `egm-zoom-out`)

* **Visores PDF con fallos de autenticación y memory leak:**
  * `TabEstudios.tsx` usa `<a href={est.archivo_url} target="_blank">` (L213–223) y `window.open('${BACKEND_URL}/api/geclisa/archivos/${asId}/ver', '_blank')` (L266), que **no envían `Authorization`**.
  * `TabGeclisaLegado.tsx` tiene un fallback `<iframe src={blobUrl || '${BACKEND_URL}/api/geclisa/archivos/${archivoVisor.as_id}/ver'} />` (L559–563) que dispara un request sin token mientras `blobUrl` es `null`, y solo llama `URL.revokeObjectURL(blobUrl)` cuando `!archivoVisor` (fuga de RAM al cambiar directo de archivo o desmontar).
  * **Mitigación:** Extraer un único componente `ModalVisorPdfGeclisa` que haga `fetch` con `getAuthHeaders()`, nunca renderice `<iframe>` sin `blobUrl`, y revoque el `objectURL` en el cleanup del `useEffect` al cambiar `as_id` o desmontar (con caché LRU acotado scoped por `paciente_id:as_id` si se reutiliza).
* **Asimetría al eliminar:**
  * Nunca mostrar botón `Eliminar` en tarjetas de origen `Geclisa` (sistema externo de solo lectura).
  * En tarjetas `CRM` (`estudios_oftalmo`), explicitar en confirmación que solo elimina el registro del CRM (y si tiene `geclisa_as_id`, aclarar que el archivo original de Geclisa seguirá apareciendo en vivo).
  * El descarte de un análisis IA (`Descartar borrador`) sigue separado dentro de `StudyAnalysisVerificationModal`.
* **Seguridad de `consulta_notes` (prompt injection / PII):**
  * Inyectar `consulta_notes` **solo en Etapa 2** (no en Etapa 1) encerrado en delimitadores de datos no confiables, con límite duro de longitud (`maxLength` frontend + backend ya limita `2000` chars) y aviso breve de no incluir DNI/nombre/teléfono.
* **Redirección de `ClinicalAiFloatingBar`:**
  * Actualizar `handleOpenHce` (`ClinicalAiFloatingBar.tsx:26–32`) para abrir `initialTab: 'estudios'` (quitando `initialSubTab: 'archivos'`), y aclarar el texto/contexto (`"Abrir HCE · Estudios"` o pestaña resaltada).

### Ergonomía UX (`egm-comprehension`)

* **Badges explícitos en cada tarjeta de `TabEstudios`:** origen (`Geclisa` / `CRM`), formato (`PDF` / `IMG`), y estado de análisis (`StudyAnalysisStatusCard`: `IA · Sin verificar`, `Verificado`, `Verificado · Nuevo borrador`).
* **Archivos no-PDF:** mantener `Analizar IA` y checkbox visibles pero `disabled`, con tooltip explicando que el análisis IA solo admite PDF por el momento.
* **Barra flotante de selección múltiple:** visible cuando hay `>= 1` estudio seleccionado, mostrando **`N / 4 seleccionados`**, botón `Limpiar selección` y botón `Analizar seleccionados con IA` (que abre el mismo modal con `consulta_notes` opcional y `study_type` por estudio). Al llegar a `4 / 4`, deshabilitar únicamente los checkboxes no seleccionados con tooltip. Agregar `padding-bottom` al listado para no tapar la última fila.
* **`TabGeclisaLegado` (Archivos Geclisa):** banner superior fijo *"Vista de consulta histórica (solo lectura). Para analizar estudios con IA o combinarlos, ir a Estudios."* con botón directo a `TabEstudios`.

### Resultado Final Ideal (IFR)

Un único catálogo de estudios en **`Estudios`** donde el médico ve todos los archivos de Geclisa y del CRM sin duplicados, abre cualquier PDF con un visor autenticado único, dispara análisis IA de 1 o hasta 4 estudios con nota clínica opcional desde un solo modal de lanzamiento, revisa métricas/conclusiones persistidas en `StudyAnalysisVerificationModal`, y aplica borradores globales de Etapa 2 a la consulta desde el mismo lugar.

## Goals vs. Non-Goals

* **In-Scope Goals:**
  * Fusionar en vivo `estudios_oftalmo` + archivos Geclisa en `TabEstudios` deduplicados por `geclisa_as_id`, con degradación parcial si Geclisa falla o tarda.
  * Elevar/compartir el estado de `archivosGeclisa` y `analysesByAsId` en `ModalHistoriaClinica.tsx` para evitar fetches duplicados y alinear el contador `Estudios N`.
  * Extraer `ModalVisorPdfGeclisa` autenticado único (sin `target="_blank"`, sin `<iframe src>` sin token, con `URL.revokeObjectURL` correcto).
  * Un único modal/popover de lanzamiento IA para `1..4` estudios con `consulta_notes` opcional (con chips rápidos) y `study_type` por estudio.
  * Botón **`Analizar IA`** al lado de **`Ver`** + checkbox multi-selección (`N / 4 seleccionados`) en cada tarjeta PDF de `TabEstudios`.
  * Reubicar el panel de resultados globales de Etapa 2 (`differential_diagnoses`, `therapeutic_approaches`, `draft_evolution`, `draft_conclusions` y `Aplicar borrador a la consulta`) dentro de `TabEstudios`.
  * Dejar `TabGeclisaLegado` (Archivos Geclisa) como consulta legado de solo lectura con banner hacia `TabEstudios`, manteniendo `Ver` y `StudyAnalysisStatusCard`.
  * Actualizar `ClinicalAiFloatingBar` para abrir `initialTab: 'estudios'`.
* **Out-of-Scope Non-Goals:**
  * Copiar o sincronizar filas automáticamente desde Geclisa hacia `estudios_oftalmo` en Supabase.
  * Persistir la síntesis global combinada de Etapa 2 en una nueva tabla SQL (sigue viviendo en el job de `ClinicalAiContext` como hoy).
  * Soportar análisis IA de imágenes puras (`JPG`/`PNG`).
  * Modificar la lógica de persistencia o catálogo canónico de Fase 1 (salvo delimitador anti-injection en `consulta_notes` si se agrega).

## Alternatives Weighed

* **Copiar/sincronizar archivos de Geclisa dentro de `estudios_oftalmo` en Supabase:** descartado porque genera duplicados, resurrección de filas eliminadas y problemas de sincronización cuando Geclisa renombra o agrega archivos.
* **Dos flujos de UI separados (disparo directo individual + formulario batch):** descartado porque duplica lógica de estado, `STUDY_TYPE_OPTIONS` y confirmación de `has_human_corrections`; el backend ya soporta `1..4` estudios con el mismo contrato.
* **Quitar `ClinicalAiStudyAssistant` sin reubicar la síntesis Etapa 2:** descartado porque rompe el flujo de diagnósticos diferenciales, conductas y `Aplicar borrador a la consulta`.

## Key Decisions & Staging for Next Steps

* **Decisiones clave:**
  1. Fusión en vivo por `geclisa_as_id` con carga desacoplada (*local-first*) y `AbortController` por `paciente_id`.
  2. Estado compartido en `ModalHistoriaClinica.tsx` para `archivosGeclisa` y `analysesByAsId`.
  3. Un único `ModalVisorPdfGeclisa` autenticado reutilizado en `TabEstudios`, `TabGeclisaLegado` y `StudyAnalysisVerificationModal`.
  4. Un único modal de lanzamiento IA (`1..4` estudios) con `consulta_notes` opcional + `study_type`.
  5. `TabGeclisaLegado` estrictamente solo lectura con banner hacia `Estudios`.
  6. `Eliminar` prohibido en tarjetas solo-Geclisa.
* **Staging propuesto:**
  1. Extraer `ModalVisorPdfGeclisa.tsx` y corregir el cleanup de `URL.revokeObjectURL` + fallback de `iframe`.
  2. Elevar carga de `archivosGeclisa` y `analysesByAsId` (con degradación parcial y `AbortController`) a `ModalHistoriaClinica.tsx`.
  3. Construir `ClinicalAiLaunchModal.tsx` (1..4 estudios, `consulta_notes` opcional + chips, `study_type`, warning `has_human_corrections`) y el panel colapsable de síntesis Etapa 2 en `TabEstudios`.
  4. Actualizar `TabEstudios.tsx` (fusión, badges, botón `Analizar IA`, checkboxes `N / 4`, barra flotante), simplificar `TabGeclisaLegado.tsx` a solo lectura, y redirigir `ClinicalAiFloatingBar.tsx` a `initialTab: 'estudios'`.
