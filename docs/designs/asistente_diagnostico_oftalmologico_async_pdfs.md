# Analizador Clínico de Estudios (Fase 1): Pipeline Asíncrono para PDFs de hasta 50 Páginas y 50 MB

* **Author:** malko
* **Date:** 2027-01-01
* **Status:** RFC

## Overview

El Analizador Clínico de Estudios Oftalmológicos (Fase 1) actualmente opera de forma síncrona (`POST /api/clinical-ai/analyze`) con límites rígidos de **10 páginas y 10 MB** por PDF. En la práctica clínica, estudios individuales como OCT o Pentacam superan ese umbral (por ejemplo, el estudio `#199541` tiene 15 páginas) y pueden llegar hasta **50 páginas y 50 MB**, con muchas páginas de imágenes/mapas redundantes y tablas numéricas concentradas.

El objetivo de esta mejora es permitir al médico seleccionar hasta **4 estudios individuales simultáneos de hasta 50 páginas y 50 MB cada uno**, ejecutar el análisis en segundo plano mediante **jobs asíncronos en Redis**, y permitirle **cerrar el modal de Historia Clínica y seguir atendiendo** otros pacientes mientras recibe una notificación global cuando el borrador esté listo, preservando la lateralidad `OD`/`OI`, la compatibilidad con Vertex AI en producción y la ausencia de PII en el contexto clínico.

---

## Analysis

### 1. Bloqueante crítico en producción: `files.upload` no funciona en Vertex AI
* En el SDK `google-genai`, `client.files.upload()` solo está soportado en Gemini Developer API (AI Studio, usado en desarrollo local). En producción (`GOOGLE_GENAI_USE_VERTEXAI=true`, exigido de forma fail-closed por `is_vertex_guardrail_blocked()`), `files.upload()` no está disponible.
* Vertex AI solo admite dos formas de entrada multimodal para PDFs:
  1. **Bytes inline** (`types.Part.from_bytes`) hasta un total de **20 MB por request** (~14–15 MB útiles de PDF tras el margen de prompt y esquema JSON).
  2. **Google Cloud Storage (`gs://`)** (`types.Part.from_uri`), que exige crear y operar un bucket GCS, credenciales IAM en Railway, borrado explícito en `finally` y regla de ciclo de vida de 24 h.
* **Resolución inventiva (Segmentación inline):** En lugar de depender de GCS + Files API, `pypdf` (ya instalado en el backend) puede dividir cualquier PDF `> 14 MB` o `> 15 páginas` en sub-PDFs de ~8–10 páginas (`< 14 MB` cada uno) y enviarlos **inline**, usando exactamente el mismo código tanto en AI Studio como en Vertex AI y sin nueva infraestructura cloud.

### 2. Consumo de RAM en Railway y cuotas de tokens (TPM/RPM)
* **Riesgo de OOM en Railway:** 4 estudios × 50 MB equivalen a **200 MB** de buffers en memoria por cada job concurrente, más buffers de `pypdf` y serialización. En contenedores estándar de Railway (512 MB–1 GB), 2 o 3 análisis simultáneos pueden provocar un `OOMKill`. Se requiere descarga/procesamiento acotado (no retener los 4 PDFs completos simultáneamente si no hace falta) y un semáforo estricto por worker (por ejemplo `Semaphore(2)` con `429 Retry-After`, replicando el patrón de `ambient_voice_service.py`).
* **Explosión de tokens:** 4 estudios × 50 páginas = **200 páginas**. Enviarlas todas a `MEDIA_RESOLUTION_HIGH` consume entre 50.000 y 220.000+ tokens de entrada en una sola consulta, arriesgando `429 ResourceExhausted` en Vertex AI. Se propone **triaje híbrido por página**: usar `MEDIA_RESOLUTION_HIGH` en bloques/páginas con texto numérico denso y `MEDIA_RESOLUTION_MEDIUM` o `LOW` en páginas puramente gráficas, manteniendo respaldo visual completo si el PDF es escaneado sin texto embebido.

### 3. Lateralidad `OD`/`OI` al fragmentar PDFs
* Dividir un PDF en bloques de páginas puede separar un encabezado de ojo (`OD` / `OS`) de sus valores en la página siguiente.
* Mitigación: incluir solapamiento de 1 página entre bloques consecutivos o propagar los metadatos de encabezado detectados en la página 1, y ejecutar siempre `apply_laterality_consistency_check()` sobre el resultado unificado.

### 4. Ciclo de vida asíncrono y UX fuera del modal
* **Reutilización del patrón de Fase 2:** `ambient_voice_service.py` y `ambient_voice_router.py` ya implementan `202 Accepted`, claves efímeras en Redis con `SET NX`, tombstone de cancelación (`CANCEL_TOMBSTONE_TTL_SECONDS`), validación fail-closed de `REDIS_URL` en producción/multi-worker y verificación de propiedad por médico (`owner_physician_id`).
* **Estado global en frontend:** Mover el estado de `useClinicalAiAnalysis.ts` (hoy atado al ciclo de vida del modal con `AbortController`) a un `ClinicalAiProvider` en `AppLayoutWrapper.tsx`, con una barra/píldora flotante (similar a `AmbientRecordingBar`) que avise al médico cuando el análisis termine.
* **Aislamiento entre pacientes:** Cada job debe quedar vinculado a `(paciente_id, consulta_id, job_id)`. Si el médico abre la HCE de otro paciente mientras el job corre, nunca debe ver ni aplicar el borrador del paciente anterior; al tocar la notificación, se abre la HCE del paciente correcto.

---

## Goals vs. Non-Goals

* **In-Scope Goals:**
  * Soportar hasta 4 estudios por análisis de hasta 50 páginas y 50 MB cada uno.
  * Ejecutar el pipeline de forma asíncrona mediante jobs efímeros en Redis (`TTL` corto de 30–60 min) con polling desde un contexto global en el frontend.
  * Notificar al médico en cualquier pantalla cuando el análisis finalice y permitirle volver a la HCE del paciente correspondiente para revisar y aplicar el borrador.
  * Mantener compatibilidad total con Vertex AI en producción y el guardrail sin PII en contexto clínico.

* **Out-of-Scope Non-Goals:**
  * Persistir PDFs o borradores de IA a largo plazo en Supabase/Postgres.
  * Montar colas externas adicionales (Celery/RabbitMQ); se reutiliza FastAPI `asyncio` + Redis.
  * Auto-guardar o firmar evoluciones clínicas sin revisión explícita del médico.
  * Soportar `files.upload` de AI Studio como ruta de producción.

---

## Alternatives Weighed

* **Alternativa A: Bucket GCS (prod) + Gemini Files API (dev) + PDF completo sin dividir.**
  * *Rechazada inicialmente por complejidad operativa:* requiere aprovisionar y asegurar un bucket GCS en GCP, gestionar credenciales IAM en Railway, mantener dos rutas de subida/borrado distintas y pagar el máximo de tokens al enviar las 50 páginas sin triaje.
* **Alternativa B: Segmentación inline con `pypdf` (`< 14 MB` por bloque) + resolución adaptativa + jobs asíncronos en Redis.**
  * *Opción principal propuesta:* cero infraestructura nueva en la nube, idéntico flujo en desarrollo y Vertex AI, reduce tokens en páginas redundantes y reutiliza el patrón ya validado de Fase 2. Requiere contemplar el caso borde de un bloque de pocas páginas con imágenes de altísima resolución (>14 MB), mitigado reduciendo el tamaño de bloque o re-muestreando imágenes pesadas.
* **Alternativa C: Solo pasar a job asíncrono manteniendo tope inline de 20 MB sin segmentación.**
  * *Rechazada por alcance:* resuelve los timeouts HTTP y el cierre del modal, pero no cubre el requisito de estudios de hasta 50 MB / 50 páginas.

---

## Key Decisions & Staging for Next Steps

1. **Segmentación inline sin GCS (Decidido):** Se adopta **Alternativa B** (`pypdf` en bloques `< 14 MB` enviados inline + downscaling puntual si una página aislada excede el límite), evitando crear y mantener un bucket GCS en Vertex AI.
2. **Soporte mixto texto vectorial / escaneado (Pendiente de verificación en equipos):** Se implementará detección automática por página: triaje de resolución cuando exista texto vectorial embebido y respaldo visual completo cuando el PDF sea puramente escaneado, sin descartar páginas de forma silenciosa.
3. **Presupuesto de concurrencia en Railway (Decidido):** Se comparte la instancia Redis (`REDIS_URL`) con Fase 2 y se aplica semáforo por worker (`Semaphore(2)`) con descarga acotada para evitar picos de RAM (`OOM`).
4. **TTL y re-hidratación (Decidido):** Los resultados completados se conservan en Redis con **TTL de 30–60 minutos** y el `job_id` activo se persiste en `localStorage` (asociado a `paciente_id` y `consulta_id`) para re-hidratar el estado si el médico recarga la pestaña.
