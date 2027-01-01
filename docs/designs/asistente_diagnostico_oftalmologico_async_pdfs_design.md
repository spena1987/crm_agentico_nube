# Analizador Clínico de Estudios (Fase 1): Pipeline Asíncrono para PDFs de hasta 50 Páginas y 50 MB

* **Author:** malko
* **Status:** Proposed
* **Date:** 2027-01-01

--------------------------------------------------------------------------------

## Overview

El Analizador Clínico de Estudios Oftalmológicos (Fase 1) asiste al médico extrayendo métricas numéricas (`OD`/`OI`) desde PDFs de estudios almacenados en Geclisa y generando diagnósticos diferenciales y borradores de evolución editables. Hoy el flujo es síncrono (`POST /api/clinical-ai/analyze`) y rechaza archivos de más de **10 páginas o 10 MB**, además de abortar la petición si el médico cierra el modal de Historia Clínica (`ModalHistoriaClinica`).

Este diseño reemplaza la ejecución síncrona por un **pipeline asíncrono basado en jobs efímeros en Redis** con **segmentación inline de PDFs (`pypdf`)** y un **contexto global de notificaciones en el frontend**. Con esto, el médico puede lanzar el análisis de hasta **4 estudios simultáneos de hasta 50 páginas y 50 MB cada uno**, cerrar el modal para seguir atendiendo a otros pacientes y recibir un aviso cuando el borrador esté listo para revisar y aplicar.

## The Problem

En la operación clínica real, estudios individuales como OCT macular/papilar o Pentacam superan con frecuencia el límite actual de 10 páginas (por ejemplo, el estudio `#199541` tiene 15 páginas y `2.80 MB`) y pueden alcanzar hasta **50 páginas y 50 MB**. Además:

1. **Bloqueo por validación y timeouts HTTP:** Rechazar archivos mayores a 10 páginas/10 MB obliga al médico a abrir manualmente cada PDF externo, y esperar 30–60 s en una única petición HTTP síncrona expone el flujo a cortes de proxy en Railway/edge.
2. **Incompatibilidad de `files.upload` en Vertex AI:** En producción (`GOOGLE_GENAI_USE_VERTEXAI=true`), el SDK `google-genai` no soporta `client.files.upload()`. Solo acepta bytes inline (`<= 20 MB` totales por llamada) o URIs de Google Cloud Storage (`gs://`), lo que exige aprovisionar un bucket GCS si no se segmenta el archivo.
3. **Fricción de flujo en consultorio:** Hoy `useClinicalAiAnalysis` cancela el análisis mediante `AbortController` cuando el modal de HCE se desmonta, impidiendo que el médico siga atendiendo mientras los estudios pesados se procesan.

## Goals

* Soportar hasta **4 estudios individuales simultáneos** por análisis, cada uno de hasta **50 páginas y 50 MB**.
* Mantener **cero infraestructura cloud adicional** (sin bucket GCS), dividiendo PDFs pesados en bloques `< 14 MB` enviados inline y compatibles de forma idéntica con AI Studio (dev) y Vertex AI (prod).
* Desacoplar la ejecución del análisis de la petición HTTP mediante jobs asíncronos en Redis (`202 Accepted` + polling), con TTL de **30–60 minutos** y `Semaphore(2)` por worker para evitar `OOM` en Railway.
* Permitir que el médico cierre `ModalHistoriaClinica`, atienda otros pacientes o recargue la pestaña (re-hidratación vía `localStorage`) y reciba una notificación global cuando el resultado esté disponible, sin mezclar borradores entre pacientes.
* Preservar la precisión de lateralidad `OD`/`OI` mediante solapamiento de 1 página entre bloques y validación determinista (`apply_laterality_consistency_check`), manteniendo el guardrail sin PII en el contexto clínico.

## Non-Goals

* Persistir PDFs descargados o borradores de IA a largo plazo en Supabase/Postgres.
* Incorporar brokers externos como Celery o RabbitMQ (se reutiliza FastAPI `asyncio` + Redis como en Fase 2).
* Auto-guardar o firmar evoluciones clínicas sin revisión y confirmación explícita del médico.
* Implementar compresión destructiva que degrade ejes, signos negativos o decimales en estudios escaneados.

## Open Questions

* **Question 1 (Naturaleza exacta de los PDFs en equipos de la clínica):** Falta confirmar qué proporción de estudios pesados de Geclisa (Pentacam, OCT, microscopía especular) exportan texto vectorial seleccionable frente a PDFs puramente escaneados como imagen. El diseño contempla detección automática por página para cubrir ambos casos sin descartar páginas de forma silenciosa.

## Critical User Journeys (CUJs)

### CUJ 1: Análisis de estudios largos sin bloquear la atención en consultorio

* **Given**: El médico abre `ModalHistoriaClinica` del Paciente A, selecciona hasta 4 estudios de Geclisa (uno de ellos de 35 páginas y 28 MB) y hace clic en *"Analizar con IA"*.
* **When**: El backend acepta el job (`202 Accepted`), el médico cierra el modal del Paciente A y abre la HCE del Paciente B.
* **Then**: El análisis del Paciente A continúa en segundo plano; una barra/píldora flotante global muestra el progreso sin interferir en la HCE del Paciente B. Al finalizar, la barra notifica que el borrador del Paciente A está listo y, al hacer clic, abre la HCE del Paciente A con el borrador cargado para revisión.

### CUJ 2: Procesamiento de PDF con mezcla de páginas redundantes y tablas críticas

* **Given**: Un estudio único de 45 páginas (`40 MB`) contiene principalmente mapas de colores redundantes y tablas numéricas concentradas en algunas páginas.
* **When**: El pipeline divide el PDF en bloques `< 14 MB` con solapamiento de 1 página, aplica triaje de resolución según presencia de texto numérico o respaldo visual completo si es escaneado, y ejecuta Etapa 1 y Etapa 2.
* **Then**: Se extraen las métricas `OD`/`OI` sin duplicación ni pérdida de lateralidad, se valida consistencia determinista y se genera la síntesis clínica dentro del presupuesto de memoria del worker.

### CUJ 3: Recuperación tras recarga de pestaña o error parcial

* **Given**: Hay un job activo o recién completado en Redis (dentro del TTL de 30–60 min) y el `job_id` está guardado en `localStorage` asociado a `(paciente_id, consulta_id)`.
* **When**: El médico recarga el navegador (F5) o vuelve a abrir la aplicación dentro del mismo equipo.
* **Then**: `ClinicalAiProvider` re-hidrata el estado consultando `GET /api/clinical-ai/jobs/{job_id}` (verificando propiedad del médico); si un estudio falló (ej. página ilegible o timeout de descarga en Geclisa), los demás estudios completan el análisis y se informa el detalle en `failed_studies`.

## Technical Plan (Architecture)

La arquitectura reutiliza el patrón asíncrono ya probado en Fase 2 (`ambient_voice_service.py` + `AmbientVoiceContext.tsx`), adaptándolo al procesamiento de PDFs pesados en memoria acotada.

### 1. Flujo de datos de extremo a extremo

```mermaid
flowchart LR
    UI["ModalHistoriaClinica / ClinicalAiPanel"] -->|"POST /api/clinical-ai/jobs"| API["clinical_ai_router.py (202 Accepted)"]
    API -->|"SET NX + TTL 3600s"| REDIS[("Redis Ephemeral Store")]
    API -->|"asyncio.create_task (Semaphore=2)"| WORKER["clinical_ai_service.py Worker"]
    WORKER -->|"1 estudio por vez (<=50MB/50pág)"| GECLISA["Geclisa PDF Download"]
    GECLISA -->|"pypdf split (<14MB/bloque, overlap 1 pág)"| TRIAGE["Triaje Texto vs Escaneado"]
    TRIAGE -->|"Inline Bytes + thinking=MINIMAL"| S1["Etapa 1: gemini-helium"]
    S1 -->|"Merge + apply_laterality_consistency_check"| S2["Etapa 2: gemini-4-neon (thinking=LOW)"]
    S2 -->|"Actualiza resultado (TTL 3600s)"| REDIS
    CTX["ClinicalAiProvider (AppLayoutWrapper)"] -->|"Polling GET /jobs/{job_id} + localStorage"| API
    CTX -->|"Aviso global fuera del modal"| BAR["ClinicalAiFloatingBar"]
```

### 2. Ciclo de vida del Job y Contratos API (Backend)

* **Endpoints nuevos en `clinical_ai_router.py`:**
  * `POST /api/clinical-ai/jobs` → Valida feature flag (`CLINICAL_AI_ENABLED`), guardrail Vertex AI, ownership de estudios (`_verify_studies_ownership`) y disponibilidad de Redis (`is_redis_required()` en producción/multi-worker). Adquiere cupo de backpressure (`Semaphore(2)` por worker; si está saturado devuelve `429 Retry-After`), registra el job en Redis con estado `queued` y responde `202 Accepted` con `{ job_id, status, paciente_id, consulta_id }`.
  * `GET /api/clinical-ai/jobs/{job_id}` → Verifica que `job.owner_physician_id == current_physician.id` (prevención de IDOR, `404` si no existe o no pertenece al médico). Devuelve `{ job_id, status, progress, paciente_id, consulta_id, result, error }`.
  * `DELETE /api/clinical-ai/jobs/{job_id}` → Marca tombstone de cancelación en Redis (`clinical_ai:cancel:{job_id}`, TTL 600 s) para abortar limpiamente entre etapas sin re-escribir resultados tras cancelar.
* **Compatibilidad hacia atrás:** `POST /api/clinical-ai/analyze` se mantiene operativo para estudios chicos o integraciones existentes, delegando internamente en la misma lógica de validación/extracción.
* **Modelo en Redis (`clinical_ai:job:{job_id}`):** TTL de **3600 s** (60 min, configurable por env `CLINICAL_AI_JOB_TTL_SECONDS`, rango recomendado 30–60 min). Incluye progreso granular (`progress: { stage, completed_studies, total_studies, current_study_as_id }`).

### 3. Ingesta de PDFs hasta 50 MB / 50 Páginas sin GCS y sin OOM

* **Validación ampliada:** `MAX_PDF_BYTES = 50 * 1024 * 1024` (50 MB) y `MAX_PDF_PAGES = 50`.
* **Descarga acotada en RAM:** A diferencia del flujo actual que descarga los 4 PDFs en `asyncio.gather` reteniendo hasta 200 MB simultáneos en memoria, el worker procesa la descarga + segmentación **de a 1 estudio por vez** (o máximo 2 en paralelo si tamaño total < 20 MB) y libera `pdf_bytes` inmediatamente tras generar los sub-PDFs y extraer Etapa 1.
* **Segmentación inline (`pypdf`):**
  * Si un PDF tiene `<= 15 páginas` y `<= 14 MB`: se envía en un único bloque inline (sin dividir).
  * Si supera cualquiera de los dos umbrales: se particiona en bloques de hasta **10 páginas** cuyo tamaño serializado no supere **14 MB** (ajustando dinámicamente a 5 o 2 páginas si un bloque supera 14 MB), con **solapamiento de 1 página** entre bloques consecutivos para no perder encabezados `OD`/`OI`.
  * **Caso borde (> 14 MB en una sola página):** si una página aislada supera 14 MB (imagen sin compresión), se re-muestrea/comprime la imagen con `Pillow` hasta quedar `< 14 MB`; si aun así no es posible, ese estudio falla limpiamente en `failed_studies` sin abortar los demás.
* **Triaje híbrido texto/escaneado y fusión:**
  * Cada bloque se inspecciona con `pypdf` (`extract_text()`). Si contiene texto numérico denso o es un PDF escaneado sin texto embebido (`len(text.strip()) < 40` por página), se usa `MEDIA_RESOLUTION_HIGH`; si un bloque contiene solo imágenes/mapas redundantes junto a texto no numérico, se usa `MEDIA_RESOLUTION_MEDIUM` para reducir consumo de TPM.
  * Los resultados de todos los bloques de un estudio se fusionan deduplicando métricas repetidas por la página solapada `(eye, name, value, page)` y ejecutando `apply_laterality_consistency_check()` al final.
  * **Timeouts por etapa en worker asíncrono:** `STAGE1_CHUNK_TIMEOUT_S = 35.0`, `STAGE2_TIMEOUT_S = 30.0`, `GLOBAL_JOB_TIMEOUT_S = 240.0` (fuera del ciclo HTTP, sin riesgo de corte de proxy).

### 4. Contexto Global y Notificaciones en Frontend

* **Nuevo `ClinicalAiContext.tsx` (`AppLayoutWrapper.tsx`):**
  * Mantiene un diccionario de jobs activos/recientes indexado por `job_id`, persistiendo `{ job_id, paciente_id, paciente_nombre, consulta_id, created_at }` en `localStorage` (`crm_clinical_ai_jobs_v1`) para re-hidratar tras recargas de pestaña.
  * Hace polling a `GET /api/clinical-ai/jobs/{job_id}` cada **3 s** mientras haya jobs en estado `queued` o `processing` (deteniéndose al completar, fallar o cancelar, y limpiando en logout desde `AuthContext.tsx`).
* **Notificación global (`ClinicalAiFloatingBar.tsx`):**
  * Visible en toda la app cuando hay un análisis corriendo o recién completado fuera del modal del paciente.
  * Al hacer clic en *"Revisar resultado"*, abre el modal HCE del `paciente_id` correspondiente (reutilizando `GlobalHceModalContext`) y posiciona al médico en el panel de IA con el resultado listo.
* **Aislamiento estricto por paciente:** `ClinicalAiPanel.tsx` solo consume del contexto el job cuyo `paciente_id` (y `consulta_id` si aplica) coincida exactamente con el paciente abierto en `ModalHistoriaClinica.tsx`.

## Non-Functional Requirements

* **Seguridad y Privacidad:** Sin PII en Etapa 2 (`extract_non_pii_context`); PDFs nunca se escriben en disco ni en Supabase/GCS; acceso a jobs restringido por `owner_physician_id`; limpieza de `localStorage` al cerrar sesión en `AuthContext.tsx`.
* **Rendimiento y Cuota:** `Semaphore(2)` por worker evita `OOM` en Railway; triaje de resolución reduce tokens TPM; el polling de 3 s solo corre mientras existan jobs activos.

## Alternatives Considered

### Alternative A: Bucket GCS (producción) + Gemini Files API (desarrollo) + PDF completo sin dividir

* **Pros**: Permite subir PDFs de hasta 50 MB en una sola llamada multimodal sin lógica de particionado ni fusión de métricas entre bloques.
* **Cons**: Exige aprovisionar y securizar un bucket GCS en el proyecto de Vertex AI, configurar credenciales IAM en Railway, mantener dos rutas de ingesta y limpieza distintas (GCS en prod vs. `files.upload` en AI Studio), agregar políticas de ciclo de vida ante caídas antes del `finally`, y enviar las 50 páginas completas a resolución alta.
* **Reason for Rejection**: Rejected by author: se priorizó evitar nueva infraestructura cloud en GCP y usar segmentación inline uniforme entre desarrollo y producción.

### Alternative B: Solo ejecución asíncrona con tope inline de 20 MB sin segmentación

* **Pros**: Implementación más corta; resuelve los timeouts de proxy HTTP y permite cerrar el modal de Historia Clínica mientras corre el análisis.
* **Cons**: No cubre estudios individuales entre 15 MB y 50 MB ni el volumen de hasta 50 páginas sin riesgo de exceder el límite inline de 20 MB por request en Vertex AI.
* **Reason for Rejection**: Rejected by author: no cumple el requisito operativo de soportar archivos de hasta 50 páginas y 50 MB.

--------------------------------------------------------------------------------

## Detailed Implementation Plan

### Target Files to Create/Modify

#### 1. `backend/app/schemas/clinical_ai.py` (Modify)

* **Type / Scope**: Python Pydantic Schemas.
* **Proposed Changes**: Agregar `consulta_id: Optional[str] = None` en `ClinicalAnalysisRequest` y definir los contratos de job asíncrono: `ClinicalAiJobCreateResponse` (`job_id`, `status`, `paciente_id`, `consulta_id`), `ClinicalAiJobProgress` (`stage`, `completed_studies`, `total_studies`, `current_study_as_id`) y `ClinicalAiJobStatusResponse` (`job_id`, `status`, `progress`, `paciente_id`, `consulta_id`, `result`, `error`, `created_at`, `updated_at`).
* **Rationale**: Tipar de forma estricta la respuesta `202 Accepted` y el payload de polling `GET /jobs/{job_id}` compartido entre backend y frontend.

#### 2. `backend/app/services/clinical_ai_service.py` (Modify)

* **Type / Scope**: Python Async Service.
* **Proposed Changes**:
  * Ampliar `MAX_PDF_BYTES = 50 * 1024 * 1024` (50 MB) y `MAX_PDF_PAGES = 50`. Definir `MAX_INLINE_CHUNK_BYTES = 14 * 1024 * 1024`, `CHUNK_TARGET_PAGES = 10`, `CHUNK_OVERLAP_PAGES = 1`, `CLINICAL_AI_JOB_TTL_SECONDS = 3600` y `_worker_semaphore = asyncio.Semaphore(2)`.
  * Agregar segmentación inline con `pypdf` (`_split_pdf_into_inline_chunks`) generando bloques `<= 14 MB` con solapamiento de 1 página; incluir `_downscale_oversized_page` con `Pillow` como fallback si una página aislada supera `14 MB`.
  * Agregar `_classify_chunk_resolution` para asignar `MEDIA_RESOLUTION_HIGH` en páginas con texto numérico o escaneadas sin texto embebido, y `MEDIA_RESOLUTION_MEDIUM` en bloques puramente gráficos redundantes.
  * Agregar `_merge_chunk_results` para deduplicar métricas solapadas y ejecutar `apply_laterality_consistency_check()`.
  * Procesar descarga y extracción de estudios con memoria acotada (liberando `pdf_bytes` tras cada estudio) bajo timeouts de worker (`STAGE1_CHUNK_TIMEOUT_S = 35.0`, `STAGE2_TIMEOUT_S = 30.0`, `GLOBAL_JOB_TIMEOUT_S = 240.0`).
  * Implementar gestión efímera en Redis (`create_clinical_ai_job`, `run_clinical_ai_job`, `get_clinical_ai_job_for_physician`, `cancel_clinical_ai_job`) con `SET NX`, tombstone de cancelación, verificación de `owner_physician_id` y guardrail `is_redis_required()` en producción/multi-worker.
* **Rationale**: Concentra el pipeline de segmentación sin GCS, prevención de `OOM` en Railway y ciclo de vida asíncrono en Redis.

#### 3. `backend/app/routers/clinical_ai_router.py` (Modify)

* **Type / Scope**: FastAPI Router.
* **Proposed Changes**: Exponer `POST /api/clinical-ai/jobs` (`202 Accepted` + `429 Retry-After` ante saturación), `GET /api/clinical-ai/jobs/{job_id}` (`404` si no existe o no pertenece al médico) y `DELETE /api/clinical-ai/jobs/{job_id}` (cancelación con tombstone), reutilizando `_verify_studies_ownership()` y `get_current_physician`. Mantener `POST /api/clinical-ai/analyze` para compatibilidad hacia atrás.
* **Rationale**: Desacoplar la vida del análisis del ciclo de la petición HTTP sin abrir brechas IDOR.

#### 4. `backend/requirements.txt` & `.env.example` (Modify)

* **Type / Scope**: Dependencies & Configuration.
* **Proposed Changes**: Verificar/fijar `Pillow` junto a `pypdf` en `backend/requirements.txt` y documentar `CLINICAL_AI_JOB_TTL_SECONDS=3600` en `.env.example`.
* **Rationale**: Garantizar disponibilidad del fallback de re-muestreo de imágenes y documentar la variable de TTL.

#### 5. `backend/tests/test_clinical_ai_service.py` & `backend/tests/test_clinical_ai_router.py` (Modify)

* **Type / Scope**: Pytest Unit & Router Tests.
* **Proposed Changes**: Actualizar tests de límites (50 MB / 50 páginas) y agregar cobertura para segmentación con solapamiento y deduplicación, triaje texto vs. escaneado, creación/polling/cancelación de jobs en Redis mockeado, aislamiento por `owner_physician_id` (`404`) y backpressure (`429`).
* **Rationale**: Validar regresiones de lateralidad, seguridad IDOR y manejo de errores parciales.

#### 6. `frontend/src/types/clinicalAi.ts` (Modify)

* **Type / Scope**: TypeScript Types.
* **Proposed Changes**: Agregar `ClinicalAiJobStatus`, `ClinicalAiJobProgress`, `ClinicalAiJobStatusResponse` y `StoredClinicalAiJobRef`.
* **Rationale**: Mantener tipado estricto entre la API de jobs y el contexto global.

#### 7. `frontend/src/context/ClinicalAiContext.tsx` (Create)

* **Type / Scope**: React Context Provider.
* **Proposed Changes**: Crear `ClinicalAiProvider` con estado de jobs activos/completados indexado por `job_id`, persistencia en `localStorage` (`crm_clinical_ai_jobs_v1`) asociada a `(paciente_id, paciente_nombre, consulta_id)`, polling cada 3 s mientras existan jobs `queued`/`processing` y acciones `startJob`, `cancelJob`, `dismissJob`, `clearAllJobs`.
* **Rationale**: Mantener vivo el seguimiento de análisis cuando el médico cierra `ModalHistoriaClinica` o recarga la pestaña.

#### 8. `frontend/src/components/ClinicalAiFloatingBar.tsx` (Create)

* **Type / Scope**: React UI Component.
* **Proposed Changes**: Crear píldora/barra flotante global (análoga a `AmbientRecordingBar.tsx`) que muestre progreso de jobs activos y notificación de resultados listos con acción directa para abrir la HCE del paciente correspondiente vía `GlobalHceModalContext`.
* **Rationale**: Avisar al médico mientras atiende otros pacientes sin interrumpir su flujo.

#### 9. `frontend/src/components/AppLayoutWrapper.tsx` & `frontend/src/context/AuthContext.tsx` (Modify)

* **Type / Scope**: App Shell & Auth Cleanup.
* **Proposed Changes**: Montar `ClinicalAiProvider` y `ClinicalAiFloatingBar` en `AppLayoutWrapper.tsx`; invocar la limpieza de `crm_clinical_ai_jobs_v1` en `localStorage` al cerrar sesión en `AuthContext.tsx`.
* **Rationale**: Disponibilidad global de notificaciones y limpieza de referencias de sesión al hacer logout.

#### 10. `frontend/src/hooks/useClinicalAiAnalysis.ts`, `frontend/src/components/historia-clinica/ClinicalAiPanel.tsx` & `frontend/src/components/ModalHistoriaClinica.tsx` (Modify)

* **Type / Scope**: Feature Hook & Modal UI.
* **Proposed Changes**: Conectar `useClinicalAiAnalysis` a `ClinicalAiContext` filtrando estrictamente por `(pacienteId, consultaId)` para evitar contaminación entre pacientes; mostrar progreso granular por etapa y permitir cancelar o iniciar nuevos análisis sin `AbortController` ligado al desmontaje del modal.
* **Rationale**: Integrar la UI de HCE con el ciclo asíncrono global manteniendo aislamiento por paciente.

### Verification Plan

* **Unit & Router Tests**: `pytest backend/tests/test_clinical_ai_service.py backend/tests/test_clinical_ai_router.py` (cobertura de segmentación, lateralidad, Redis jobs, IDOR y `429`).
* **Typecheck & Frontend Build**: `cd frontend && npx tsc --noEmit && npm run build`.
* **E2E Manual Verification**: Probar estudio `#199541` (15 páginas, `2.80 MB`) desde `ModalHistoriaClinica`, cerrar el modal durante el procesamiento, abrir otro paciente, verificar aviso en `ClinicalAiFloatingBar`, recargar con F5 para validar re-hidratación desde `localStorage` y confirmar aplicación del borrador en el paciente original.

--------------------------------------------------------------------------------

*Drafted with EGM*
