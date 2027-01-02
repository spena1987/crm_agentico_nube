# Persistencia, Verificación Médica y Catálogo Canónico de Estudios Oftalmológicos Analizados por IA

* **Author:** malko
* **Status:** Approved
* **Date:** 2027-01-02

--------------------------------------------------------------------------------

## Overview

Este documento define el diseño técnico de **Fase 1** para convertir los resultados del asistente de IA clínica de estudios oftalmológicos en registros persistentes, verificables y reutilizables dentro de Supabase.

La Fase 1 persiste y verifica estudios identificados por clave **Geclisa** (`paciente_id`, `geclisa_as_id`, `geclisa_am_id`), incorporando un catálogo canónico de indicadores (`metric_code`), conclusiones individuales por estudio y un ciclo explícito de verificación médica (`no_verificado` → `verificado`). Esta misma clave cubre tanto `TabGeclisaLegado` (Archivos Geclisa) como `TabEstudios` para cualquier registro de `estudios_oftalmo` vinculado a `geclisa_as_id`.

El alcance corrige también el caso `#193170`, en el que una biometría óptica fue clasificada como `oct` por ausencia de `biometry` en `StudyType` y en el prompt de extracción de Etapa 1.

> **Alcance diferido a Fase 2:** En el repositorio actual, `estudios_oftalmo.archivo_url` guarda referencias a Geclisa (`/api/geclisa/archivos/{geclisa_as_id}/ver`) con **0 bytes en Supabase Storage**. La ingesta de PDFs autónomos desde un bucket de Supabase Storage (`source_type = 'crm'` / `estudio_oftalmo_id`) queda diferida a Fase 2 hasta que exista almacenamiento binario propio para `estudios_oftalmo`.

### Glosario breve

* **Geclisa:** sistema de historia clínica/agenda externo consultado vía API.
* **`as_id` / `am_id`:** identificadores de archivo/estudio en Geclisa (`am_id` suele ser `1` cuando no se especifica).
* **HCE:** Historia Clínica Electrónica (`ModalHistoriaClinica.tsx`).
* **Cálculo LIO:** módulo de cálculo de lente intraocular consumidor futuro de métricas verificadas de biometría.
* **`estudios_oftalmo`:** tabla en Supabase con estudios asociados al paciente; vincula archivos de Geclisa mediante `geclisa_as_id` y `geclisa_archivo_id`.
* **`AD` / `PS` / `CD`:** siglas del biómetro óptico para *Aqueous Depth*, *Pupil Size* y *Corneal Diameter*.

--------------------------------------------------------------------------------

## The Problem

Hoy el análisis de estudios por IA (`POST /api/clinical-ai/jobs` y `POST /api/clinical-ai/analyze`) es efímero:

1. **Pérdida de datos tras expirar el TTL:** los resultados se almacenan en Redis/memoria según `CLINICAL_AI_JOB_TTL_SECONDS` (default 3600 s) y se pierden al expirar el TTL o reiniciarse el proceso en modo memoria.
2. **Sin ciclo de aprobación clínica:** no existe un estado que diferencie un valor extraído por IA (pendiente de revisión contra el PDF original) de un valor confirmado por el médico (`verificado`).
3. **Sin estructura reutilizable entre módulos:** los indicadores salen con nombres libres (`AL (Axial Length)`) y sin fecha real del estudio normalizada (`study_date`), lo que impide comparar evolución histórica o alimentar módulos como **Cálculo LIO**.
4. **Síntesis solo combinada:** la Etapa 2 devuelve un único bloque `draft_evolution` / `draft_conclusions` para toda la corrida, sin una conclusión individual asociada a cada estudio.
5. **Clasificación forzada incorrecta (`#193170`):** `StudyType` solo admite cuatro valores (`auto | pentacam | oct | specular_microscopy`). El prompt de Etapa 1 obliga a Gemini a elegir entre los tres tipos concretos (`pentacam`, `oct`, `specular_microscopy`), forzando que una biometría óptica con 17 parámetros biométricos (`AL`, `CCT`, `AD`, `ACD`, `LT`, `PS`, `CD`, `K1/R1`, `K1 Axis`, `K2/R2`, `K2 Axis`, `KAV/RAV`, `+AST`, `+AST Axis`) se etiquetara como `oct`.

--------------------------------------------------------------------------------

## Goals

* Persistir en Supabase cada análisis por clave Geclisa (`paciente_id`, `geclisa_as_id`, `geclisa_am_id`).
* Implementar el ciclo de vida `no_verificado` → `verificado` garantizando atomicidad e invariantes a nivel de base de datos (RPCs PL/pgSQL e índices únicos parciales):
  * re-analizar un estudio sin versión `verificado` reemplaza su borrador `no_verificado`;
  * un estudio `verificado` nunca se sobrescribe ni se elimina por un re-análisis (crea un borrador paralelo `no_verificado` con `supersedes_analysis_id`, y la versión aprobada pasa a `is_current = false` únicamente al aprobar el borrador nuevo);
  * editar manualmente (`PATCH`) un estudio `no_verificado` o `verificado` muta el registro en el lugar preservando los valores originales de IA para auditoría.
* Normalizar indicadores inmediatamente después de Etapa 1 mediante `clinical_metric_catalog.py` (`metric_code`, `eye`, `value_numeric`, `value_text`, unidad canónica y `study_date`).
* Ampliar `StudyType` a `auto | biometry | pentacam | oct | specular_microscopy | other` en backend, prompt de Etapa 1 y frontend, resolviendo `#193170`.
* Generar una conclusión individual por estudio (`conclusion_individual`) dentro de la única llamada de Etapa 2 (`_build_reasoning_prompt()`), usando mapeo determinista por índice entero (`study_idx`).
* Mostrar `StudyAnalysisStatusCard` junto a cada estudio en `TabGeclisaLegado` (Archivos Geclisa) y en `TabEstudios` (cuando el registro tenga `geclisa_as_id`), abriendo `StudyAnalysisVerificationModal` para revisar contra el PDF, corregir métricas/tipo/fecha/conclusión, descartar borradores o aprobar a `verificado`.
* Bloquear la aprobación a `verificado` (y la mutación de lateralidad en `PATCH` sobre `verificado`) mientras existan `laterality_mismatch = true` sin corregir o confirmar explícitamente.
* Exponer `v_verified_clinical_metrics` (`WITH (security_invoker = true)`) y `GET /api/clinical-ai/patients/{paciente_id}/verified-metrics` para consumidores futuros (por ejemplo, Cálculo LIO).
* Mantener operativos los endpoints de lectura, edición y verificación aun cuando `CLINICAL_AI_ENABLED` esté apagado.

--------------------------------------------------------------------------------

## Non-Goals

* Ingesta de PDFs autónomos almacenados en Supabase Storage (`source_type = 'crm'` / `estudio_oftalmo_id` sin `geclisa_as_id`) — diferido a Fase 2.
* Integrar automáticamente las métricas verificadas dentro del formulario o motor de cálculo de **Cálculo LIO** (solo se expone el contrato `verified-metrics`).
* Construir gráficos o tablas de evolución longitudinal entre fechas en la interfaz.
* Ejecutar re-análisis masivo en batch de estudios históricos de Geclisa.
* Procesar imágenes sueltas (`JPG`/`PNG`) fuera del pipeline PDF actual.

--------------------------------------------------------------------------------

## Critical User Journeys (CUJs)

### CUJ 1: Análisis inicial y persistencia como `no_verificado` (caso `#193170`)

* **Given**: El médico abre `ModalHistoriaClinica` → `TabGeclisaLegado` (Archivos Geclisa) y selecciona el PDF de biometría `#193170` con tipo `auto`.
* **When**: Ejecuta el análisis de IA y el job asíncrono finaliza.
* **Then**: El backend clasifica `#193170` como `biometry`, normaliza `AL`, `CCT`, `ACD`, `AD`, `LT`, `PS`, `CD`, `K1/R1`, `K2/R2`, `KAV/RAV`, `+AST` con sus unidades y `study_date`, genera la conclusión individual en Etapa 2 y persiste el estudio vía RPC `upsert_clinical_study_analysis` en estado `no_verificado`. Al lado del archivo aparece la tarjeta `IA · Sin verificar`, que sobrevive al cierre del modal y a la recarga del navegador.

### CUJ 2: Revisión, corrección y aprobación a `verificado`

* **Given**: Un estudio posee un análisis persistido en estado `no_verificado` o `verificado`.
* **When**: El médico hace clic en la tarjeta, contrasta con `Ver PDF`, corrige un valor o cambia `study_type`, y pulsa `Guardar cambios` o `Aprobar y verificar`.
* **Then**: `PATCH` muta el registro original en el lugar validando `expected_updated_at` (`409 Conflict` si hubo modificación concurrente), re-parsea `value_numeric` y normaliza `unit` en backend, re-valida `laterality_mismatch`, conserva `original_ai_value_text` / campos originales de cabecera y registra `source_origin = 'human_corrected'`, `corrected_by` y `corrected_at`. Al pulsar `Aprobar y verificar` (sin `laterality_mismatch` sin resolver/confirmar), la RPC `verify_clinical_study_analysis` marca `status = 'verificado'`, `verified_by`, `verified_at`, y la tarjeta pasa a verde (`Verificado`).

### CUJ 3: Re-análisis sobre estudio ya `verificado` y descarte de borrador

* **Given**: Un estudio ya tiene una versión vigente `verificado` (`is_current = true`).
* **When**: El médico ejecuta un nuevo análisis de IA sobre el mismo estudio.
* **Then**: La RPC `upsert_clinical_study_analysis` conserva intacto el registro `verificado` y crea/reemplaza un borrador paralelo `no_verificado` con `supersedes_analysis_id = verified.id`. La tarjeta muestra `Verificado · Nuevo borrador`, permitiendo abrir cualquiera de las dos versiones. Si el borrador no sirve, el médico puede descartarlo con `DELETE /api/clinical-ai/analyses/{id}`; si lo aprueba, la versión anterior pasa atómicamente a `is_current = false`.

### CUJ 4: Re-análisis sobre un borrador `no_verificado`

* **Given**: Un estudio tiene un análisis en estado `no_verificado` (sin versión verificada).
* **When**: El médico vuelve a analizar ese mismo estudio.
* **Then**: La RPC `upsert_clinical_study_analysis` reemplaza atómicamente el borrador anterior, evitando acumular borradores duplicados. Si el borrador previo contenía métricas `human_corrected`, la UI advierte antes de sobrescribirlas.

### CUJ 5: Consumo de métricas verificadas por otro módulo

* **Given**: Un paciente tiene estudios `verificado` y `no_verificado`.
* **When**: Un módulo consumidor (por ejemplo, Cálculo LIO) consulta `GET /api/clinical-ai/patients/{paciente_id}/verified-metrics?study_type=biometry&metric_codes=al,k1,k2,acd&latest_only=true`.
* **Then**: El endpoint devuelve únicamente métricas de análisis con `status = 'verificado'` y `is_current = true`, ordenadas por `study_date DESC NULLS LAST, verified_at DESC`.

--------------------------------------------------------------------------------

## Technical Plan (Architecture)

### 1. Flujo de Datos y Componentes

```text
  TabGeclisaLegado (as_id)     TabEstudios (con geclisa_as_id)
            \                               /
             v                             v
   ClinicalAiStudyAssistant -> POST /api/clinical-ai/jobs (o /analyze)
                                     |
                                     v
                     Descarga PDF desde Geclisa
            (geclisa_client.descargar_archivo_historia_clinica)
                                     |
                                     v
                    Etapa 1: Extracción Gemini
         (StudyType +biometry/other, study_date, raw_name)
                                     |
                                     v
          _merge_chunk_results() (resuelve detected_type)
           + apply_laterality_consistency_check()
           + clinical_metric_catalog.normalize_study_metrics()
                                     |
                                     v
        Etapa 2: _build_reasoning_prompt() (única llamada)
        draft_evolution + draft_conclusions
        + per_study_conclusions (clave study_idx: 0..N-1)
                                     |
                                     v
         clinical_study_persistence.persist_analysis_results()
              -> RPC upsert_clinical_study_analysis()
                                     |
                                     v
       Supabase: clinical_study_analyses + clinical_study_metrics
              (polling GET /jobs/{id} devuelve analysis_id)
                                     |
                  +------------------+------------------+
                  |                                     |
                  v                                     v
    StudyAnalysisStatusCard               v_verified_clinical_metrics
  + StudyAnalysisVerificationModal        (security_invoker = true)
  (GET /analyses, PATCH, DELETE, verify)   GET .../verified-metrics
```

### 2. Modelo de Datos en Supabase (`supabase/migrations/`)

#### `clinical_study_analyses`

| Columna | Tipo | Notas |
| :--- | :--- | :--- |
| `id` | `uuid PK DEFAULT gen_random_uuid()` | Identificador del análisis |
| `paciente_id` | `uuid NOT NULL FK -> pacientes(id) ON DELETE CASCADE` | Dueño del estudio |
| `geclisa_as_id` | `integer NOT NULL` | ID de archivo en Geclisa |
| `geclisa_am_id` | `integer NOT NULL DEFAULT 1` | ID secundario en Geclisa (`1` por defecto) |
| `study_type` | `text NOT NULL CHECK IN ('biometry','pentacam','oct','specular_microscopy','other')` | `auto` nunca se persiste |
| `study_date` | `date NULL` | Fecha real del estudio |
| `study_date_source` | `text NULL CHECK IN ('pdf','manual')` | Nulo si no se detectó fecha |
| `status` | `text NOT NULL CHECK IN ('no_verificado','verificado')` | Estado clínico |
| `is_current` | `boolean NOT NULL DEFAULT true` | Versión vigente para su estado |
| `supersedes_analysis_id` | `uuid NULL FK -> clinical_study_analyses(id) ON DELETE SET NULL` | `verificado` vigente al momento del re-análisis |
| `conclusion_individual` | `text NOT NULL DEFAULT ''` | Conclusión propia del estudio |
| `legibility_warnings` | `jsonb NOT NULL DEFAULT '[]'` | Advertencias de Etapa 1 / lateralidad / fallback Etapa 2 |
| `model_used_extraction` | `text NULL` | Trazabilidad de modelo |
| `model_used_reasoning` | `text NULL` | Trazabilidad de modelo |
| `degraded_fallback` | `boolean NOT NULL DEFAULT false` | Si Etapa 2 usó modelo fallback |
| `job_id` | `text NULL` | Trazabilidad e idempotencia por corrida |
| `original_ai_study_type` | `text NULL` | Preservado si `PATCH` cambia `study_type` |
| `original_ai_study_date` | `date NULL` | Preservado si `PATCH` cambia `study_date` |
| `original_ai_conclusion_individual` | `text NULL` | Preservado si `PATCH` cambia `conclusion_individual` |
| `corrected_by` | `uuid NULL FK -> usuarios_perfil(id) ON DELETE SET NULL` | Último médico que editó cabecera |
| `corrected_at` | `timestamptz NULL` | Última edición de cabecera |
| `verified_by` | `uuid NULL FK -> usuarios_perfil(id) ON DELETE SET NULL` | Médico que aprobó |
| `verified_at` | `timestamptz NULL` | Momento de aprobación |
| `laterality_acknowledged_by` | `uuid NULL FK -> usuarios_perfil(id) ON DELETE SET NULL` | Médico que confirmó mismatch de lateralidad |
| `laterality_acknowledged_at` | `timestamptz NULL` | Momento de confirmación |
| `created_at` | `timestamptz NOT NULL DEFAULT now()` | Fecha de creación |
| `updated_at` | `timestamptz NOT NULL DEFAULT now()` | Mantenido por trigger `set_updated_at` |

Restricciones e índices:
* `CHECK ((study_date IS NULL) = (study_date_source IS NULL))`.
* `CHECK (supersedes_analysis_id IS DISTINCT FROM id)`.
* Índice único parcial para borrador `no_verificado` activo:
  `(paciente_id, geclisa_as_id, geclisa_am_id) WHERE status = 'no_verificado' AND is_current = true`.
* Índice único parcial para versión `verificado` vigente:
  `(paciente_id, geclisa_as_id, geclisa_am_id) WHERE status = 'verificado' AND is_current = true`.
* Índice único parcial para idempotencia por job:
  `(job_id, geclisa_as_id, geclisa_am_id) WHERE job_id IS NOT NULL`.
* Índice de lectura: `(paciente_id, status, is_current, study_date DESC NULLS LAST)`.

#### `clinical_study_metrics`

| Columna | Tipo | Notas |
| :--- | :--- | :--- |
| `id` | `uuid PK DEFAULT gen_random_uuid()` | Identificador estable de fila (usado en `PATCH`) |
| `analysis_id` | `uuid NOT NULL FK -> clinical_study_analyses(id) ON DELETE CASCADE` | Análisis padre |
| `eye` | `text NOT NULL CHECK IN ('OD','OI')` | Ojo |
| `metric_code` | `text NOT NULL` | Código canónico o `unmapped` |
| `raw_name` | `text NOT NULL` | Nombre reportado por el equipo / Etapa 1 |
| `value_numeric` | `double precision NULL` | Parseado en backend (`NULL` si no es numérico) |
| `value_text` | `text NOT NULL` | Valor textual crudo o editado |
| `unit` | `text NULL` | Unidad normalizada según `clinical_metric_catalog.py` |
| `page` | `integer NULL` | Página origen en el PDF |
| `raw_laterality_label_detected` | `text NULL` | Etiqueta impresa detectada (`OD(R)`, `OS(L)`, etc.) |
| `legible` | `boolean NOT NULL DEFAULT true` | Legibilidad reportada |
| `laterality_mismatch` | `boolean NOT NULL DEFAULT false` | Alerta de lateralidad |
| `source_origin` | `text NOT NULL DEFAULT 'ai' CHECK IN ('ai','human_corrected')` | Origen actual |
| `original_ai_value_text` | `text NULL` | Copiado si es `NULL` al primer `PATCH` humano |
| `original_ai_unit` | `text NULL` | Copiado si es `NULL` al primer `PATCH` humano |
| `original_ai_eye` | `text NULL` | Copiado si es `NULL` al primer `PATCH` humano |
| `corrected_by` | `uuid NULL FK -> usuarios_perfil(id) ON DELETE SET NULL` | Último médico que corrigió |
| `corrected_at` | `timestamptz NULL` | Fecha de última corrección |
| `created_at` | `timestamptz NOT NULL DEFAULT now()` | Fecha de creación |
| `updated_at` | `timestamptz NOT NULL DEFAULT now()` | Mantenido por trigger `set_updated_at` |

Índice: `(analysis_id, eye, metric_code)`.

#### Seguridad (RLS) y vista `v_verified_clinical_metrics`

* Habilitar `ALTER TABLE ... ENABLE ROW LEVEL SECURITY` en `clinical_study_analyses` y `clinical_study_metrics`.
* El acceso de lectura y escritura de Fase 1 se realiza exclusivamente desde el backend FastAPI con `service_role`, después de validar autenticación y permisos con `_resolve_clinical_ai_physician()` y pertenencia al `paciente_id`. No se habilitan políticas de escritura directa desde el cliente anónimo/autenticado de Supabase.
* Vista `v_verified_clinical_metrics` creada con `WITH (security_invoker = true)`, uniendo `clinical_study_metrics m` y `clinical_study_analyses a` donde `a.status = 'verificado' AND a.is_current = true`, exponiendo `paciente_id`, `geclisa_as_id`, `geclisa_am_id`, `study_type`, `study_date`, `eye`, `metric_code`, `value_numeric`, `value_text`, `unit`, `verified_by`, `verified_at`.

### 3. Atomicidad con RPCs PL/pgSQL y Reglas de Mutación

Dado que PostgREST (`supabase-py`) ejecuta cada sentencia HTTP en su propia transacción, las operaciones multi-sentencia se encapsulan en **dos RPCs PL/pgSQL** con lock por clave canónica (`pg_advisory_xact_lock(hashtext(paciente_id || ':' || geclisa_as_id || ':' || geclisa_am_id))`):

1. **`upsert_clinical_study_analysis(...)` (re-análisis / guardado IA):**
   * Si ya existe una fila con el mismo `(job_id, geclisa_as_id, geclisa_am_id)`, devuelve su `id` sin duplicar (idempotencia).
   * Consulta bajo lock si existe un `verificado` vigente (`is_current = true`):
     * si **no** existe: elimina/reemplaza el borrador `no_verificado` previo y sus métricas;
     * si **sí** existe: mantiene intacto el `verificado` y crea/reemplaza el borrador paralelo `no_verificado` asignando `supersedes_analysis_id = verified.id`.
2. **`verify_clinical_study_analysis(analysis_id, physician_id, expected_updated_at, acknowledged_laterality_metric_ids)`:**
   * Toma lock sobre el análisis y su clave de origen.
   * Valida `status = 'no_verificado' AND is_current = true` (si no, aborta con error mapeado a `409 Conflict` para impedir reactivar registros históricos).
   * Valida `updated_at = expected_updated_at` (si difiere, lanza error mapeado a `409 Conflict`).
   * Verifica que cada métrica con `laterality_mismatch = true` perteneciente a `analysis_id` esté corregida o incluida en `acknowledged_laterality_metric_ids`. Si falta alguna, aborta con `422`.
   * Desactiva (`is_current = false`) cualquier fila previa con `status = 'verificado' AND is_current = true` para la misma clave `(paciente_id, geclisa_as_id, geclisa_am_id)`.
   * Marca `status = 'verificado'`, `is_current = true`, `verified_by`, `verified_at` (y `laterality_acknowledged_by/at` si hubo confirmación explícita).

**Edición humana directa (`PATCH /api/clinical-ai/analyses/{analysis_id}`):**
* Muta el registro original en el lugar, tanto si está en `no_verificado` como si ya está en `verificado`.
* Exige `expected_updated_at` (`409 Conflict` si cambió) y **siempre** actualiza `clinical_study_analyses.updated_at = now()` aunque solo cambien filas de `clinical_study_metrics`.
* Se ejecuta actualizando primero la cabecera con `WHERE id = :id AND updated_at = :expected_updated_at` (o mediante una RPC PL/pgSQL con el mismo advisory lock para atomicidad estricta).
* Si se edita `study_date`, fija `study_date_source = 'manual'`; si se limpia `study_date` a `NULL`, fija `study_date_source = NULL`.
* Valida pertenencia de cada `metric.id` al `analysis_id` (`WHERE analysis_id = :id`).
* Recalcula `value_numeric` y normaliza `unit` exclusivamente en backend usando `clinical_metric_catalog.py`.
* Si `value_text`, `unit` o `eye` cambian y los campos `original_ai_*` son `NULL`, copia los valores previos allí y marca `source_origin = 'human_corrected'`, `corrected_by`, `corrected_at`.
* Si cambia `study_type`, preserva `original_ai_study_type` (si es `NULL`) y re-ejecuta `normalize_study_metrics()` sobre filas `source_origin = 'ai'` para re-mapear `metric_code` sin llamar al LLM.
* Si el registro ya está `verificado`, re-valida `laterality_mismatch` antes de persistir; si se introduce un mismatch no resuelto ni incluido en `acknowledged_laterality_metric_ids`, devuelve `422` (si está incluido, actualiza `laterality_acknowledged_by/at`).

### 4. Catálogo Canónico (`clinical_metric_catalog.py`) y Fix `#193170`

* Ampliar `StudyType` en backend (`backend/app/schemas/clinical_ai.py`) y frontend (`frontend/src/types/clinicalAi.ts`) a:
  `auto | biometry | pentacam | oct | specular_microscopy | other`.
* Actualizar `_build_extraction_prompt()` en `backend/app/services/clinical_ai_service.py` para enumerar `biometry` (identificado por `AL`, `ACD`, `AD`, `LT`, `WTW`, `CD`, `K1`/`K2`/`R1`/`R2`/`KAV`/`RAV`/`+AST`) y permitir `other` en lugar de forzar `oct`. Solicitar además `study_date` en formato `YYYY-MM-DD` cuando figure impresa en el PDF.
* Módulo puro `backend/app/services/clinical_metric_catalog.py`:
  * Scoping explícito por `study_type`:
    * `biometry`: `al`, `cct`, `ad`, `acd`, `lt`, `ps`, `cd`, `k1`, `r1`, `k1_axis`, `k2`, `r2`, `k2_axis`, `kav`, `rav`, `ast`, `ast_axis`, `wtw` (`k1`/`r1`, `k2`/`r2` y `kav`/`rav` son códigos separados porque difieren en unidad: `D` vs `mm`).
    * `pentacam`: `k1`, `k2`, `kmax`, `km`, `ast`, `ast_axis`, `cct`, `pachy_thinnest`, `acd`, `acv`, `aca`, `bad_d`, `art_max`.
    * `oct`: `cmt`, `rnfl_avg`, `rnfl_sup`, `rnfl_inf`, `gcc_avg`.
    * `specular_microscopy`: `ecd`, `cv`, `hex`, `cct`, `cell_area_avg`.
    * `other`: todas las métricas caen en `unmapped` preservando `raw_name`.
  * **Reglas exactas de `parse_numeric_value(raw_value)`:** recorta espacios y sufijos de unidad conocidos; acepta signo `+`/`-`; acepta `.` o `,` como separador decimal (sin asumir separadores de miles ambiguos); devuelve `float` si el string completo matchea número decimal válido, o `None` ante rangos (`"> 3.0"`), texto o valores ilegibles.
  * **Unidades canónicas:** normaliza `um` → `µm`, `deg` → `°`, `cel/mm2` → `cells/mm²`, preservando el resto tal como llega del equipo.
  * **Rangos plausibles (`min_plausible`, `max_plausible`):** solo para resaltado visual de alerta en UI (no bloquean guardado), definidos en el mismo diccionario con fuente clínica oftalmológica estándar (ej. `al`: `15–40 mm`, `cct`: `300–800 µm`, `k1`/`k2`: `25–65 D`, `acd`: `1.0–6.0 mm`, `ecd`: `200–5000 cells/mm²`).
* **Orden en pipeline:** `normalize_study_metrics()` se ejecuta sobre `ExtractedStudyResult` **inmediatamente después de `_merge_chunk_results()`** (cuando `detected_type` ya está resuelto) y **antes de `_build_reasoning_prompt()`**.

### 5. Conclusión Individual por Estudio (Etapa 2)

* Se mantiene una única llamada a `_build_reasoning_prompt()` (`backend/app/services/clinical_ai_service.py:280`).
* Se agrega `per_study_conclusions: List[StudyConclusionItem]` a `ClinicalSynthesisOutput`, donde cada ítem usa:
  * `study_idx: int` (índice `0..N-1` asignado por backend antes de enviar los estudios al LLM);
  * `conclusion: str` (1 párrafo corto centrado en ese estudio).
* El backend reconcilia por `study_idx` sin depender de que el LLM copie UUIDs o `as_id`. Si falta un índice o viene fuera de rango, la `conclusion_individual` de ese estudio queda `""` y se agrega una advertencia en `legibility_warnings` sin descartar los demás estudios.

### 6. Contratos REST (`backend/app/routers/clinical_ai_router.py`)

* **Precondiciones desacopladas:** `_ensure_clinical_ai_preconditions()` (flag `CLINICAL_AI_ENABLED` + Vertex AI) se exige **únicamente** en `POST /jobs` y `POST /analyze`. Los endpoints de lectura/edición/verificación/descarte solo exigen autenticación, permiso y ownership del paciente (`_resolve_clinical_ai_physician()`).
* **`POST /api/clinical-ai/jobs` y `POST /api/clinical-ai/analyze`:** al completarse, `ExtractedStudyResult` (no `ExtractedStudyPayload`, que es exclusivo de Gemini Etapa 1) incluye `analysis_id`, `study_date`, `study_date_source`, `conclusion_individual` y `persistence_error: Optional[str]`. En `/jobs`, esos campos llegan al hacer polling en `GET /api/clinical-ai/jobs/{job_id}` (no en el `202` inicial). Si falla Supabase para un estudio, se registra `persistence_error` en ese ítem sin abortar los demás estudios del lote.
* **`GET /api/clinical-ai/patients/{paciente_id}/analyses`:** devuelve `List[ClinicalStudyAnalysisSummary]` (sin métricas OD/OI) para renderizar tarjetas en una sola request, incluyendo `has_pending_draft`, `pending_draft_analysis_id` y `has_human_corrections: bool` (para advertir antes de re-analizar sin llamadas N+1).
* **`GET /api/clinical-ai/analyses/{analysis_id}`:** valida `analysis.paciente_id` autorizado; devuelve `ClinicalStudyAnalysisDetail` (cabecera, métricas OD/OI con `id`, `conclusion_individual`, advertencias y metadatos de corrección/verificación).
* **`PATCH /api/clinical-ai/analyses/{analysis_id}`:** valida `analysis.paciente_id` autorizado, `expected_updated_at` (`409`) y pertenencia de cada `metric.id` al `analysis_id`. Muta en el lugar y devuelve el detalle actualizado.
* **`DELETE /api/clinical-ai/analyses/{analysis_id}`:** restringido a `status = 'no_verificado'` (devuelve `409` si es `verificado`). Permite descartar borradores paralelos defectuosos.
* **`POST /api/clinical-ai/analyses/{analysis_id}/verify`:** invoca la RPC `verify_clinical_study_analysis`. Valida `expected_updated_at` (`409`) y `acknowledged_laterality_metric_ids` (`422` si faltan).
* **`GET /api/clinical-ai/patients/{paciente_id}/verified-metrics`:** query params opcionales `study_type`, `metric_codes` (CSV), `latest_only: bool = false` (cuando es `true`, devuelve las métricas del estudio `verificado` más reciente por `study_type`), `exclude_unmapped: bool = false`, `limit: int = 200`. Orden determinista `study_date DESC NULLS LAST, verified_at DESC`.

### 7. Diseño de Interfaz en la HCE (Frontend)

* **`StudyAnalysisStatusCard.tsx`:** renderiza tarjeta junto a cada estudio analizado:
  * Sin análisis: no renderiza tarjeta (la selección para analizar ya vive en `ClinicalAiStudyAssistant`).
  * `no_verificado`: ámbar — `IA · Sin verificar` (N métricas, badge de alertas si existen).
  * `verificado`: verde — `Verificado` (fecha y tipo de estudio; si `has_pending_draft = true`, muestra `Verificado · Nuevo borrador` con dos acciones directas: abrir `Verificado` o revisar `Nuevo borrador`).
* **`StudyAnalysisVerificationModal.tsx`:** pop-up único reutilizable:
  * Encabezado editable: selector `study_type` (excluye `auto`), `study_date`, estado actual y botón `Ver PDF` (reutilizando `/api/geclisa/archivos/{as_id}/ver`).
  * Bloque editable `Conclusión individual del estudio`.
  * Tabla comparativa **OD | OI** alineada por `metric_code`, con edición inline de valor/unidad e ícono de corrección humana con tooltip de `original_ai_value_text`.
  * Resaltado en ámbar/rojo solo para excepciones (`legible=false`, `laterality_mismatch`, `unmapped`, fuera de rango plausible).
  * Casilla de confirmación explícita por cada métrica con `laterality_mismatch = true` para poblar `acknowledged_laterality_metric_ids` antes de habilitar `Aprobar y verificar`.
  * Acciones separadas: `Guardar cambios` (envía `PATCH` con `expected_updated_at`), `Aprobar y verificar` (si `no_verificado`), y `Descartar borrador` (si es borrador paralelo `no_verificado`).
  * Aviso previo si el usuario re-analiza un estudio que tiene un borrador `no_verificado` con métricas `human_corrected`.

--------------------------------------------------------------------------------

## Non-Functional Requirements

* **Seguridad y control de acceso (IDOR):**
  * Todos los endpoints nuevos validan JWT y permisos mediante `_resolve_clinical_ai_physician()`.
  * En rutas por `analysis_id`, el backend valida pertenencia de `analysis.paciente_id` y filtra métricas por `analysis_id` en toda mutación.
  * `v_verified_clinical_metrics` usa `WITH (security_invoker = true)` y ambas tablas tienen RLS habilitado.
* **Latencia y costo de tokens:**
  * Agregar `per_study_conclusions` dentro de `_build_reasoning_prompt()` evita roundtrips LLM adicionales y no repite el contexto de entrada en prompts separados.
  * `GET /api/clinical-ai/patients/{paciente_id}/analyses` devuelve solo resúmenes sin métricas OD/OI.
* **Rollout y compatibilidad:**
  * `POST /jobs` y `POST /analyze` mantienen `CLINICAL_AI_ENABLED` y `NEXT_PUBLIC_CLINICAL_AI_ENABLED`.
  * Endpoints CRUD/lectura/verificación permanecen accesibles incluso si se desactiva `CLINICAL_AI_ENABLED` para no bloquear el acceso a datos ya persistidos.

--------------------------------------------------------------------------------

## Alternatives Considered

### Alternativa A: Guardar JSON crudo en una columna `jsonb` de `estudios_oftalmo`

* **Pros:** no requiere crear tablas nuevas ni normalizar alias al inicio.
* **Cons:** no cubre archivos Geclisa sin fila en `estudios_oftalmo`; impide indexar por `metric_code`, `eye`, `study_date` y `status = 'verificado'`; complica preservar intacto un `verificado` ante re-análisis.
* **Motivo de rechazo:** Rejected by author: la comparación histórica y la precarga en otros módulos (Cálculo LIO) requieren indicadores normalizados con estado de verificación independiente.

### Alternativa B: Incluir ingesta desde Supabase Storage (`source_type = 'crm'`) en Fase 1

* **Pros:** unifica teóricamente Geclisa y archivos propios desde el día uno.
* **Cons:** `estudios_oftalmo` hoy guarda `/api/geclisa/archivos/{geclisa_as_id}/ver` con **0 bytes en Supabase Storage**; forzar una arquitectura dual obliga a refactorizar `as_id: int` en 7+ archivos sin existir todavía un bucket real.
* **Motivo de rechazo:** Rejected by review (`egm-review` Stage 8/9): se difiere a Fase 2 hasta que exista almacenamiento binario propio para `estudios_oftalmo`.

### Alternativa C: Múltiples llamadas Etapa 2 (una por estudio + una global)

* **Pros:** prompts más cortos y aislados por estudio.
* **Cons:** multiplica linealmente (`N×`) las llamadas LLM por estudio y aumenta el riesgo de timeout.
* **Motivo de rechazo:** Rejected by author: ampliar `ClinicalSynthesisOutput` con `per_study_conclusions` indexado por `study_idx` dentro de la única llamada `_build_reasoning_prompt()` resuelve las conclusiones individuales sin roundtrips adicionales.

### Alternativa D: Crear nueva versión `no_verificado` al editar manualmente un registro `verificado`

* **Pros:** mantiene el registro `verificado` inmutable incluso ante correcciones humanas.
* **Cons:** agrega fricción operativa (dos clics extra al corregir un valor puntual) y multiplica filas por correcciones menores.
* **Motivo de rechazo:** Rejected by author: la edición humana directa (`PATCH`) muta el registro original en el lugar, conservando `original_ai_*`, `source_origin = 'human_corrected'`, `corrected_by` y `corrected_at`.

--------------------------------------------------------------------------------

## Detailed Implementation Plan

### Target Files to Create/Modify

#### 1. `supabase/migrations/20270102_clinical_study_analyses.sql` (Create)

* **Type / Scope**: Migración SQL idempotente (Supabase / PostgreSQL).
* **Proposed Changes**:
  * Crear `clinical_study_analyses` y `clinical_study_metrics` con todos los `CHECK`, `FK` (`ON DELETE`), trigger `set_updated_at`, índices únicos parciales para `no_verificado`, `verificado` y `(job_id, geclisa_as_id, geclisa_am_id)`.
  * Crear RPCs PL/pgSQL `upsert_clinical_study_analysis(...)` y `verify_clinical_study_analysis(...)` con `pg_advisory_xact_lock`.
  * Habilitar RLS en ambas tablas (acceso exclusivo vía `service_role` desde FastAPI tras autorización).
  * Crear vista `v_verified_clinical_metrics` con `WITH (security_invoker = true)`.

#### 2. `backend/app/schemas/clinical_ai.py` (Modify)

* **Type / Scope**: Esquemas Pydantic.
* **Proposed Changes**:
  * Ampliar `StudyType` a `Literal["auto", "biometry", "pentacam", "oct", "specular_microscopy", "other"]`.
  * Extender `EyeMetricItem` con `metric_code: str = "unmapped"`, `value_numeric: Optional[float] = None`, `value_text: Optional[str] = None` (manteniendo `value` por compatibilidad, con precedencia explícita de `value_text`/`value_numeric` al persistir).
  * Mantener `ExtractedStudyPayload` exclusivo para Gemini Etapa 1 (agregando solo `study_date: Optional[str] = None`).
  * Extender `ExtractedStudyResult` (no `ExtractedStudyPayload`) con `analysis_id: Optional[str] = None`, `study_date: Optional[str] = None`, `study_date_source: Optional[Literal["pdf", "manual"]] = None`, `conclusion_individual: str = ""`, `persistence_error: Optional[str] = None`.
  * Agregar `StudyConclusionItem(study_idx: int, conclusion: str)` y `per_study_conclusions: List[StudyConclusionItem] = []` en `ClinicalSynthesisOutput`.
  * Definir esquemas completos: `ClinicalStudyAnalysisSummary`, `ClinicalStudyMetricItem`, `ClinicalStudyAnalysisDetail`, `ClinicalStudyMetricPatch(id: str, eye?, value_text?, unit?)`, `ClinicalStudyAnalysisPatchRequest(expected_updated_at, study_type?, study_date?, conclusion_individual?, metrics?, acknowledged_laterality_metric_ids?)`, `ClinicalStudyVerifyRequest(expected_updated_at, acknowledged_laterality_metric_ids?)`, `VerifiedMetricItem`.

#### 3. `backend/app/services/clinical_metric_catalog.py` (Create)

* **Type / Scope**: Servicio Python puro (sin I/O).
* **Proposed Changes**:
  * Diccionario canónico con scoping por `study_type` (`biometry`, `pentacam`, `oct`, `specular_microscopy`) con `aliases`, `canonical_unit`, `min_plausible` y `max_plausible` (valores clínicos de referencia para alerta visual UI).
  * `normalize_metric_code(raw_name, study_type)`, `normalize_unit(unit)`, `parse_numeric_value(raw_value)` y `normalize_study_metrics(study)`.
  * Cubrir explícitamente las etiquetas de `#193170` (`AL`, `CCT`, `AD`, `ACD`, `LT`, `PS`, `CD`, `K1`, `R1`, `K1 Axis`, `K2`, `R2`, `K2 Axis`, `KAV`, `RAV`, `+AST`, `+AST Axis`).
  * Para `study_type = 'other'`, todas las métricas caen en `unmapped` preservando `raw_name`.

#### 4. `backend/app/services/clinical_study_persistence.py` (Create)

* **Type / Scope**: Repositorio Supabase para persistencia y verificación.
* **Proposed Changes**:
  * `persist_analysis_results(paciente_id, extracted_results, metadata, job_id=None)`: invoca RPC `upsert_clinical_study_analysis` estudio por estudio; ante fallo de DB en un estudio captura el error, completa `persistence_error` y continúa con los demás.
  * `list_patient_analyses(paciente_id)`: devuelve `List[ClinicalStudyAnalysisSummary]` con `has_pending_draft` y `pending_draft_analysis_id`.
  * `get_analysis_detail(analysis_id)`: devuelve cabecera y métricas OD/OI.
  * `patch_analysis(analysis_id, payload, physician_id)`: valida `expected_updated_at` (`409`), pertenencia de cada `metric.id` al `analysis_id`, re-parsea `value_numeric`/`unit`, re-mapea `metric_code` en filas `ai` si cambia `study_type`, preserva `original_ai_*`, y re-valida `laterality_mismatch` si el registro ya es `verificado`.
  * `delete_draft_analysis(analysis_id)`: elimina solo si `status = 'no_verificado'` (`409` en caso contrario).
  * `verify_analysis(analysis_id, payload, physician_id)`: invoca RPC `verify_clinical_study_analysis`.
  * `list_verified_metrics(paciente_id, study_type=None, metric_codes=None, latest_only=False, exclude_unmapped=False, limit=200)`: consulta `v_verified_clinical_metrics` ordenado por `study_date DESC NULLS LAST, verified_at DESC`.

#### 5. `backend/app/services/clinical_ai_service.py` (Modify)

* **Type / Scope**: Orquestador Etapa 1 / Etapa 2 y jobs asíncronos.
* **Proposed Changes**:
  * Actualizar `_build_extraction_prompt()` para incluir `biometry`, `other` y `study_date`.
  * Ejecutar `normalize_study_metrics()` sobre `ExtractedStudyResult` inmediatamente después de `_merge_chunk_results()` y antes de `_build_reasoning_prompt()`.
  * Actualizar `_build_reasoning_prompt()` (`clinical_ai_service.py:280`) para solicitar `per_study_conclusions` con `study_idx: 0..N-1` y reconciliar en backend con fallback `""` + warning.
  * Invocar `persist_analysis_results()` al finalizar `run_clinical_ai_job()` y `analyze_studies()`, adjuntando `analysis_id` / `persistence_error` en `ExtractedStudyResult`.

#### 6. `backend/app/routers/clinical_ai_router.py` (Modify)

* **Type / Scope**: Endpoints REST FastAPI.
* **Proposed Changes**:
  * Mantener `_ensure_clinical_ai_preconditions()` únicamente en `POST /jobs` y `POST /analyze`.
  * Exponer `GET /patients/{paciente_id}/analyses`, `GET /analyses/{analysis_id}`, `PATCH /analyses/{analysis_id}`, `DELETE /analyses/{analysis_id}`, `POST /analyses/{analysis_id}/verify` y `GET /patients/{paciente_id}/verified-metrics` usando solo `_resolve_clinical_ai_physician()` + validación de `paciente_id`.

#### 7. `backend/tests/test_clinical_metric_catalog.py` (Create)

* **Type / Scope**: Tests unitarios (`pytest`).
* **Proposed Changes**: Validar alias de biometría (`#193170`), Pentacam, OCT, microscopía especular, `other` → `unmapped`, normalización de unidades, parseo decimal (`.` y `,`) y `None` en valores no numéricos.

#### 8. `backend/tests/test_clinical_study_persistence.py` (Create)

* **Type / Scope**: Tests unitarios (`pytest`).
* **Proposed Changes**: Validar idempotencia por `job_id`, reemplazo de `no_verificado`, preservación de `verificado`, `PATCH` in-place con `expected_updated_at` (`409`) y preservación de `original_ai_*`, bloqueo `422` de `verify` con `laterality_mismatch`, `DELETE` prohibido sobre `verificado`, y filtrado/orden de `list_verified_metrics`.

#### 9. `backend/tests/test_clinical_ai_router.py` (Modify)

* **Type / Scope**: Tests de router (`pytest`).
* **Proposed Changes**: Cubrir IDOR de los nuevos endpoints, funcionamiento con `CLINICAL_AI_ENABLED=false` para lectura/verificación, y mapeo `study_idx` de `per_study_conclusions`.

#### 10. `frontend/src/types/clinicalAi.ts` (Modify)

* **Type / Scope**: Tipos TypeScript.
* **Proposed Changes**: Ampliar `StudyType` (`biometry`, `other`), extender `ExtractedStudyResult` (`analysis_id`, `study_date`, `conclusion_individual`, `persistence_error`), y agregar tipos para `Summary`, `Detail`, `MetricItem`, `Patch`, `Verify`.

#### 11. `frontend/src/components/historia-clinica/types.ts` (Modify)

* **Type / Scope**: Tipos HCE.
* **Proposed Changes**: Declarar `geclisa_as_id?: number | null` y `geclisa_archivo_id?: number | null` en `EstudioOftalmo`.

#### 12. `frontend/src/lib/clinicalStudyAnalysesApi.ts` (Create)

* **Type / Scope**: Cliente HTTP frontend.
* **Proposed Changes**: Helpers tipados con `BACKEND_URL` y `getAuthHeaders()` para `GET .../analyses`, `GET /analyses/{id}`, `PATCH`, `DELETE`, `verify` y `verified-metrics`.

#### 13. `frontend/src/components/historia-clinica/StudyAnalysisStatusCard.tsx` (Create)

* **Type / Scope**: Componente UI reutilizable.
* **Proposed Changes**: Renderizar estados `IA · Sin verificar`, `Verificado` y `Verificado · Nuevo borrador` (con acciones para abrir `Verificado` o `Nuevo borrador`).

#### 14. `frontend/src/components/historia-clinica/StudyAnalysisVerificationModal.tsx` (Create)

* **Type / Scope**: Modal UI reutilizable.
* **Proposed Changes**: Inspección y edición inline de `study_type` (sin `auto`), `study_date`, `conclusion_individual` y métricas OD/OI (con `original_ai_value_text` en tooltip), resaltado de excepciones, casilla de confirmación explícita de `laterality_mismatch`, botón `Ver PDF`, y acciones `Guardar cambios` / `Aprobar y verificar` / `Descartar borrador`.

#### 15. `frontend/src/hooks/useClinicalAiAnalysis.ts` (Modify)

* **Type / Scope**: Hook existente.
* **Proposed Changes**: Exponer `jobId: string | null` en `UseClinicalAiAnalysisReturn` para que `ClinicalAiStudyAssistant.tsx` notifique una sola vez por job completado.

#### 16. `frontend/src/components/historia-clinica/ClinicalAiStudyAssistant.tsx` (Modify)

* **Type / Scope**: Componente UI existente.
* **Proposed Changes**: Agregar `Biometría óptica (IOL Master)` y `Otro` en `STUDY_TYPE_OPTIONS`; disparar `onAnalysesUpdated` una sola vez por `jobId` completado (tracking con `useRef` de IDs notificados); mostrar advertencia si se re-analiza un `no_verificado` con `has_human_corrections = true`.

#### 17. `frontend/src/components/historia-clinica/tabs/TabGeclisaLegado.tsx` (Modify)

* **Type / Scope**: Pestaña HCE existente.
* **Proposed Changes**: Cargar `listPatientAnalyses(paciente.id)` al entrar a `archivos`, renderizar `StudyAnalysisStatusCard` junto a cada archivo Geclisa y montar `StudyAnalysisVerificationModal` conectado al visor PDF existente (`archivoVisor`).

#### 18. `frontend/src/components/historia-clinica/tabs/TabEstudios.tsx` (Modify)

* **Type / Scope**: Pestaña HCE existente.
* **Proposed Changes**: Recibir `pacienteId` desde `ModalHistoriaClinica.tsx`, cargar resúmenes de análisis y renderizar `StudyAnalysisStatusCard` junto a estudios que tengan `geclisa_as_id`, abriendo el mismo `StudyAnalysisVerificationModal` con visor PDF de Geclisa (`/api/geclisa/archivos/{as_id}/ver`).

#### 19. `frontend/src/components/ModalHistoriaClinica.tsx` (Modify)

* **Type / Scope**: Modal HCE principal.
* **Proposed Changes**: Pasar `pacienteId={paciente.id}` a `TabEstudios` (`ModalHistoriaClinica.tsx:1774-1778`).

### Verification Plan

* **Migración SQL**: aplicar `supabase/migrations/20270102_clinical_study_analyses.sql` en entorno de desarrollo/staging y verificar constraints, índices únicos parciales (`no_verificado`, `verificado`, `job_id`), RPCs PL/pgSQL, RLS y `v_verified_clinical_metrics` (`security_invoker`).
* **Tests backend**: `pytest backend/tests/test_clinical_metric_catalog.py backend/tests/test_clinical_study_persistence.py backend/tests/test_clinical_ai_service.py backend/tests/test_clinical_ai_router.py`.
* **Verificación estática y build frontend**: `cd frontend; npx tsc --noEmit` y `cd frontend; npm run build`.
* **Validación end-to-end en navegador**:
  1. Analizar `#193170` con `auto` → confirmar clasificación `biometry`, persistencia `no_verificado` con conclusión individual y tarjeta `IA · Sin verificar` persistente tras recargar.
  2. Abrir el pop-up, verificar con `Ver PDF`, editar una métrica y guardar → confirmar `human_corrected` y `original_ai_value_text` preservado.
  3. Aprobar a `verificado` → confirmar tarjeta verde y presencia en `GET .../verified-metrics`.
  4. Editar directamente el registro `verificado` → confirmar mutación in-place sin nueva versión y con auditoría.
  5. Re-analizar con IA sobre el `verificado` → confirmar que el `verificado` se mantiene intacto en `/verified-metrics` y aparece `Verificado · Nuevo borrador`, probando tanto `Descartar borrador` como `Aprobar y verificar`.
  6. Probar lectura/edición en `GET .../analyses` con `CLINICAL_AI_ENABLED=false`.

--------------------------------------------------------------------------------

*Drafted with EGM*
