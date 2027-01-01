# Asistente de Grabación Ambiental y Borrador Clínico para HCE Oftalmológica (Fase 2)

*   **Author:** malko
*   **Status:** Proposed
*   **Date:** 2027-01-01

> **Prerrequisito de rama:** La implementación se realizará sobre `feat/asistente-diagnostico-oftalmologico-ia`, la cual debe sincronizarse previamente con `main` (estando desactualizada respecto de `main` a la fecha de este documento).

--------------------------------------------------------------------------------

## Overview

Este diseño define un flujo independiente de grabación ambiental médico–paciente dentro de la historia clínica electrónica (`HCE`) oftalmológica del CRM. Coexiste sin reemplazar al dictado breve existente (`POST /api/oftalmo/dictado-resumir` / `HistoriaOftalmoService.resumir_dictado_ia`) y permanece desacoplado de la Fase 1 (análisis de estudios PDF en `Geclisa`, sistema de gestión clínica *on-premise*).

El módulo captura la conversación completa de la consulta mediante una barra flotante persistente capaz de continuar grabando hasta `60` minutos aunque el médico minimice `ModalHistoriaClinica.tsx` o cambie de pestaña. Opera exclusivamente con APIs gestionadas de Google (AI Studio en desarrollo; Vertex AI en producción). El audio es efímero: se envía *inline* en memoria (`<= 12 MB` binarios, `< 19 MB` serializados en Base64) a un único modelo multimodal de disponibilidad general (`GA`: *General Availability*, `GEMINI_VOICE_DRAFT_MODEL`) junto con un contexto clínico acotado de `Geclisa` y Supabase (sin RAG vectorial) para generar un borrador editable con referencias por ojo (`OD`: ojo derecho, `OI`: ojo izquierdo, `AO`: ambos ojos), agudeza visual (`AV`), presión intraocular (`PIO`), refracción (`Rx`), queratometría (`K`) y lentes intraoculares (`LIOs`).

## The Problem

Durante una consulta oftalmológica de 15 a 30+ minutos, el profesional alterna entre el diálogo con el paciente, el examen en lámpara de hendidura, pausas por dilatación pupilar (midriasis) y la navegación entre pestañas o fichas del CRM. Redactar manualmente la evolución clínica y sintetizar antecedentes consume tiempo de atención directa y genera fatiga de registro.

Una captura acoplada al estado del modal o enviada en una única solicitud HTTP síncrona introduce cuatro riesgos:
*   Perder toda la consulta si `ModalHistoriaClinica.tsx` se cierra o desmonta su estado, o si se corta la red en el minuto 25.
*   Corromper contenedores de audio (`WebM`/`MP4`) al concatenar fragmentos tras pausas o recargas, o superar el límite de `4.5 MB` si se proxea a través de Next.js/Vercel.
*   Retener audio en el navegador, en disco temporal (`/tmp`) o en almacenamiento externo (Google Files API retiene 48 h por defecto ante un `SIGKILL`).
*   Sobrescribir ediciones manuales del médico, cruzar datos entre dos pacientes o dos consultas distintas del mismo paciente, o alterar valores numéricos críticos (`AV`, `PIO`, `Rx`, `K`).

## Goals

*   **Continuidad de grabación ante cortes y cambios de vista:** Soportar consultas de 15 a 60 minutos mediante segmentos autocontenidos en cliente (`Pausar`/`Reanudar` para midriasis), barra flotante persistente dentro de `AuthenticatedShell` y respaldo temporal local en IndexedDB (aislado por `physicianId`) hasta que el job alcance `status === "completed"`.
*   **Transcripción y síntesis con vocabulario oftalmológico en un solo motor GA:** Usar un único modelo multimodal GA (`GEMINI_VOICE_DRAFT_MODEL`) con un glosario conciso de siglas y fármacos junto con nombres únicos de marcas y familias de `LIOs` obtenidos de `alcon_catalog_service`, cruzando el audio con un historial clínico acotado de `Geclisa` y Supabase (sin RAG vectorial).
*   **Eliminación de audio efímero en cliente (IndexedDB) y servidor (RAM):** Evitar persistencia de audio en disco o nube enviando segmentos *inline* en memoria (`<= 12 MB` binarios por consulta, sin persistencia en disco —parseo streaming en memoria o `/tmp` en `tmpfs`— ni Google Files API/GCS), y borrando IndexedDB tras `completed`, cancelación, *logout* o TTL local de 2 horas.
*   **Control humano obligatorio e integridad clínica:** Entregar siempre un borrador editable con modo *agregar al final (append)* por defecto, marcadores explícitos de incertidumbre (`[VERIFICAR OJO]`, `[INAUDIBLE]`), sin auto-rellenar campos numéricos críticos (`AV`, `PIO`, `Rx`, `K`), vinculado estrictamente a `(paciente_id, consulta_id)` y bloqueando la aplicación si `isBloqueadaDefinitiva` (`SIGNED` fuera de ventana de gracia o `AMENDED`).

## Non-Goals

*   **RAG vectorial para historial de un paciente:** No se implementará `EmbeddingGemma` ni una base de datos vectorial para recuperar evoluciones previas de la ficha individual.
*   **Doble motor ASR ni `ffmpeg` en backend (v1):** No se integrará `gemini-transcribe-1` (`v1beta`) ni segmentación server-side con `ffmpeg` en v1; se evaluará en una Fase 2b solo si el piloto empírico supera los umbrales de error definidos en `Verification Plan`.
*   **Google Files API, staging en GCS ni almacenamiento permanente de audio:** No se subirán audios a Files API, GCS, Supabase Storage ni `Geclisa`.
*   **Infraestructura GPU propia:** No se desplegará `MedGemma 2` en servidores propios.
*   **Checkbox bloqueante de consentimiento previo en UI:** No se exigirá un checkbox antes de iniciar la grabación (la barra incluye un indicador visual pasivo permanente de micrófono activo; el aviso y consentimiento verbal al paciente conforme a Ley 25.326 / Ley 26.529 se gestionan operativamente en consultorio).
*   **Auto-relleno silencioso de datos numéricos ni unificación con Fase 1 (PDFs):** No se modificarán automáticamente `AV`, `PIO`, `Rx` o `K`, ni se acoplará al endpoint `POST /api/clinical-ai/analyze`.

## Open Questions

*   **Question 1:** Además de `observaciones_consulta` y `conducta.dx_presuntivo`, ¿conviene habilitar otros campos opcionales de `ConsultaOftalmo` mediante checkboxes individuales (por ejemplo, `indicaciones_texto`)?

## Critical User Journeys (CUJs)

### CUJ 1: Consulta larga (25 min) con pausa por dilatación y minimización del modal

*   **Given:** El oftalmólogo tiene abierta una consulta editable (`DRAFT`) con `consultaActiva.id` válido en `ModalHistoriaClinica.tsx` y presiona iniciar grabación ambiental.
*   **When:** Pausa la grabación 15 minutos por dilatación pupilar, minimiza el modal para revisar otra sección del CRM, luego reanuda y finaliza la grabación.
*   **Then:** Cada reanudación abre un segmento autocontenido nuevo en la barra persistente (mostrando **Nombre + DNI** e indicador pasivo permanente de micrófono activo; clic en la barra reabre la HCE vía `useGlobalHceModal()`). Al finalizar, los segmentos se envían directo a FastAPI vía `apiFetch()`, el worker procesa de forma asíncrona con historial acotado de `Geclisa` y Supabase, entrega un borrador editable en `TabEvolucion.tsx` y, al confirmarse `completed`, se purga IndexedDB.

### CUJ 2: Corte de red o recarga accidental durante grabación o procesamiento

*   **Given:** Hay segmentos grabados en IndexedDB o un `job_id` activo en procesamiento y ocurre una recarga de página o corte transitorio de conexión.
*   **When:** El navegador vuelve a cargar la aplicación dentro de la sesión del mismo `physicianId`.
*   **Then:** El metadato local `{ sessionId, jobId, pacienteId, consultaId, physicianId }` permite retomar el *polling* del job en curso sin re-subir el audio (o reintentar el envío idempotente si aún no fue recibido). IndexedDB se purga al recibir `status === "completed"`, al presionar `Cancelar`, al cerrar sesión o cambiar de usuario, o al vencer el TTL de 2 horas.

### CUJ 3: Guardas de integridad clínica, cierre de consulta y multi-pestaña

*   **Given:** Existe una grabación activa o un borrador listo vinculado a `(paciente_id, consulta_id)`.
*   **When:** El médico abre una segunda pestaña del CRM, cambia a otra consulta o paciente, o la consulta original pasa a `SIGNED` fuera de ventana de gracia (`isBloqueadaDefinitiva`) o `AMENDED`.
*   **Then:** El lock multi-pestaña impide iniciar una segunda grabación simultánea; la UI bloquea aplicar el borrador en una tupla `(paciente_id, consulta_id)` distinta o en una consulta bloqueada (ofreciendo copiar al portapapeles); y ante un `409 Conflict` por `expected_updated_at`, `onApplyVoiceDraft` recarga la última versión de `observaciones_consulta` antes de aplicar *append* (sin pisar `AV` ni `PIO`), o exige re-confirmación visual si el modo era *Reemplazar*.

## Technical Plan (Architecture)

### 1. Topología de Componentes y Flujo de Datos

```mermaid
flowchart LR
    Shell["AppLayoutWrapper.tsx (AuthenticatedShell)"] --> Provider["AmbientVoiceProvider + AmbientRecordingBar"]
    Provider -->|"Segmentos autocontenidos (MediaRecorder Opus/MP4)"| IDB[("IndexedDB por physicianId (TTL 2 h)")]
    Provider -->|"POST /api/clinical-ai/voice/sessions/{session_id}/process (apiFetch → BACKEND_URL)"| Router["ambient_voice_router.py (Auth + IDOR + SET NX + Semaphore(2) + 202)"]
    Router <-->|"VoiceJobRecord + lease expires_at"| Redis[("Redis (TLS, TTL 2 h, solo texto)")]
    Router --> Worker["asyncio.Task cancelable (audio RAM <= 12 MB)"]
    Gec["geclisa_client.obtener_historia_clinica_resumen (timeout interno 12 s)"] -->|"Historial acotado"| Worker
    Supa["Supabase (pacientes, historias_clinicas_oftalmo, consultas_oftalmo LIMIT 8)"] -->|"Antecedentes y evoluciones"| Worker
    Worker <-->|"Audio inline + prompt + metadata / AmbientVoiceDraftOutput"| Model["GEMINI_VOICE_DRAFT_MODEL (GA)"]
    Worker <-->|"Verifica estado y guarda borrador"| Redis
    Provider -->|"Polling GET /api/clinical-ai/voice/jobs/{job_id} (3-5 s)"| Router
    Provider --> UI["TabEvolucion.tsx (Revisión editable)"]
    UI -->|"onApplyVoiceDraft (append / 409 refresh)"| Save["POST /api/oftalmo/{paciente_id}/consultas"]
```

### 2. Captura por Segmentos Autocontenidos y Barra Persistente (Frontend)

*   **Elevación autenticada:** `AmbientVoiceProvider` y `AmbientRecordingBar` se montan dentro de `AuthenticatedShell` en `frontend/src/components/AppLayoutWrapper.tsx` (junto a `GlobalHceModalProvider`, excluyendo rutas públicas como `/login`, `/consentimiento` y `/e/`).
*   **Elementos de la barra persistente (`AmbientRecordingBar`):** Muestra **Nombre + DNI** del paciente dueño de la grabación, cronómetro acumulado, indicador visual pasivo permanente de micrófono activo, controles `Pausar`/`Reanudar`, `Finalizar` y `Cancelar`. Al hacer clic en la barra con el modal minimizado, reabre la HCE del paciente grabado vía `useGlobalHceModal()`. Si no existe una `consultaActiva.id` válida, el botón de inicio permanece deshabilitado.
*   **Segmentos autocontenidos (sin `ffmpeg` ni corrupción de cabeceras):** Cada vez que el usuario inicia, reanuda tras una pausa (`Pausar`/`Reanudar`) o alcanza ~10 minutos continuos, el cliente cierra el `MediaRecorder` actual y abre uno nuevo generando un archivo independiente válido (`audio/webm;codecs=opus` mono a `24 kbps`, ~10.8 MB por 60 min; fallback `audio/mp4` en Safari). Cada segmento se guarda en IndexedDB (`crm_ambient_voice_v1`: stores `segments` y `sessions`), aislado por `physicianId` bajo `(sessionId, seq, pacienteId, consultaId, durationMs, pausedBeforeMs)`. Un acumulador de bytes en vivo en `ondataavailable` muestra alerta visual al `85%` del tope y detiene automáticamente la grabación preservando los segmentos válidos al alcanzar `12 MB`. *(Nota de compatibilidad: Safari/iOS puede suspender `MediaRecorder` en segundo plano o ignorar `audioBitsPerSecond`; el piloto valida soporte prioritario en navegadores desktop Chromium/Firefox.)*
*   **Exclusión multi-pestaña y degradación:** Lock entre pestañas con `navigator.locks` (fallback `BroadcastChannel`); `Wake Lock API` con re-adquisición en `visibilitychange`; ante `QuotaExceededError`, se detiene la grabación conservando los segmentos válidos ya persistidos y se alerta al médico; `beforeunload` si hay grabación activa.
*   **Tope y estado local:** Duración máxima acumulada de `60` minutos y tamaño binario total `<= 12 MB`. Se persiste `{ sessionId, jobId, pacienteId, consultaId, physicianId, state }` para retomar *polling* tras recarga.
*   **Disparadores de borrado en IndexedDB:** Los blobs de audio se eliminan ante: (1) `status === "completed"` recibido en el *polling* de `GET /api/clinical-ai/voice/jobs/{job_id}`, (2) cancelación explícita del usuario, (3) *logout* (`SIGNED_OUT` / `signOut` en `AuthContext.tsx`) o cambio de `physicianId`, o (4) barrido automático de sesiones mayores a `2` horas.

### 3. Transporte Único Directo y Procesamiento Asíncrono (Backend)

*   **Módulo independiente:** Nuevo servicio `backend/app/services/ambient_voice_service.py` y router `backend/app/routers/ambient_voice_router.py` (`APIRouter(prefix="/api/clinical-ai/voice")`). Coexiste con `resumir_dictado_ia` y no reutiliza `transcribir_audio_con_gemini` de `backend/app/agent.py`.
*   **Contrato único directo a FastAPI (evita límite de `4.5 MB` en Vercel):**
    1. `POST /api/clinical-ai/voice/sessions/{session_id}/process`: consumido mediante `apiFetch()` (`frontend/src/lib/api.ts`, `timeoutMs: 90000`, resuelve `BACKEND_URL`, refresca el JWT y elimina `Content-Type` para `FormData`). Valida `resolve_authenticated_physician` (mismos `allowed_permissions` que `GET` y `DELETE`). Antes de leer el cuerpo multipart, verifica `if sem.locked():` devolviendo `429 Too Many Requests` con `Retry-After: 10`, y luego ejecuta `await sem.acquire()`, transfiriendo `sem.release()` al `finally` de la `asyncio.Task` (o liberándolo antes de retornar ante cualquier respuesta `4xx`/`5xx`). Parsea el multipart en streaming desde `request.stream()` en memoria acotada usando `python_multipart.multipart.MultipartParser` (`python-multipart>=0.0.9`, ya presente en `backend/requirements.txt`; sin `list[UploadFile]`/`SpooledTemporaryFile` en disco): campos `segments`, `segments_meta` (JSON validado con `SegmentMeta`: `seq`, `duration_ms`, `paused_before_ms`), `paciente_id`, `consulta_id`. Valida: `segments` no vacío (`422`), pertenencia relacional `(paciente_id, consulta_id)` y ownership (`403 Forbidden`), consulta no bloqueada definitivamente (`estado_legal == "AMENDED"` o `estado_legal == "SIGNED"` con `grace_until` ausente o `now >= grace_until` → `409 Conflict`), MIME normalizado (`content_type.split(";")[0].strip().lower()` en `audio/webm | audio/mp4 | audio/ogg`) y *magic bytes* (`\x1a\x45\xdf\xa3` WebM, `ftyp` en offset 4 MP4, `OggS` Ogg → `415`), tamaño binario total `<= 12 MB` (`413`). Usa `client.set(..., nx=True, ex=7200)` directo sobre `get_geclisa_redis_client()` en `ambient_voice:session:{session_id}` para idempotencia: si ya existe para el mismo `owner_physician_id` y su job previo está activo/completado, retorna el `job_id` existente; si está en `failed`/`cancelled`, reemplaza atómicamente la sesión con un nuevo `job_id` y `expires_at` para permitir el reintento; si pertenece a otro médico, `403`. Crea el job y devuelve `202 Accepted` con `VoiceJobAcceptedResponse`.
    2. `GET /api/clinical-ai/voice/jobs/{job_id}`: valida `resolve_authenticated_physician` (mismos `allowed_permissions`) y `owner_physician_id == current_physician.usuario_perfil_id` (`403 Forbidden`). Si `status` sigue en `queued`/`processing` y `now > expires_at`, transiciona **condicionalmente** el job a `failed` (reintentable, sin sobrescribir un `completed` reciente) antes de responder `VoiceJobResponse`.
    3. `DELETE /api/clinical-ai/voice/sessions/{session_id}`: valida `resolve_authenticated_physician` (mismos `allowed_permissions`) y `owner_physician_id == current_physician.usuario_perfil_id` (`403`). Escribe `status="cancelled"` en `ambient_voice:job:{job_id}` conservándolo como *tombstone* con TTL corto de gracia (`600 s`) para cancelación *cross-worker*, cancela la `asyncio.Task` local si reside en el mismo worker, elimina únicamente el puntero de sesión (`ambient_voice:session:{session_id}`) mediante `_redis_delete_keys()` (`geclisa_client.py`) y retorna `204 No Content` de forma idempotente si la sesión ya expiró o no existe.
*   **Lectura en memoria y control de concurrencia (acotando `/tmp` y OOM):** El parseo streaming con `MultipartParser` desde `request.stream()` evita volcado a disco (y como respaldo operativo, `/tmp` debe montarse en `tmpfs` si algún proxy/middleware intermedio usa archivos temporales). Un `asyncio.Semaphore(2)` por worker (`uvicorn --workers 2`), verificado con `if sem.locked(): return 429` antes de `await sem.acquire()` y liberado en el `finally` de la `asyncio.Task` (o antes de retornar en `4xx`/`5xx`), aplica *backpressure* fail-fast (`Retry-After: 10`) para acotar el riesgo de OOM (estimación preliminar: `~45–60 MB RAM` pico por job).
*   **Job Store obligatorio en Redis (multi-worker):** Obtiene `client = get_geclisa_redis_client()` de `backend/app/services/geclisa_client.py`: para el lock `SET NX` y el comportamiento fail-closed usa `client.set(..., nx=True, ex=7200)` directamente propagando excepciones de red/escritura hacia `503 Service Unavailable` (sin delegar en `_redis_set_json()`, que usa `setex` y silencia excepciones). TTL `7200 s`, *lease* `expires_at = created_at + 5 min`, solo estado y borrador de texto, nunca audio. Reutiliza el mismo helper de detección de producción (`APP_ENV`, `ENVIRONMENT`, `RAILWAY_ENVIRONMENT`) para el check *fail-closed* de Redis: el fallback en memoria solo se permite cuando no está en producción y `WEB_CONCURRENCY` (default `1` solo fuera de producción) es `1`; en cualquier otro caso, si `get_geclisa_redis_client()` retorna `None` o falla, el router responde `503 Service Unavailable` (y el cliente conserva el audio en IndexedDB para reintento).
*   **Prefetch paralelo acotado (`~25.000` caracteres con cuotas fijas):** El worker resuelve `ficha_id` desde `pacientes.geclisa_ficha_id` (si es nulo o no numérico, omite la llamada y continúa con `geclisa_context_available = False`), lee `historias_clinicas_oftalmo` + las últimas `8` filas de `consultas_oftalmo` (`ORDER BY fecha DESC, created_at DESC`), e invoca `geclisa_client.obtener_historia_clinica_resumen(int(ficha_id))` vía `asyncio.to_thread` (el `timeout=12` es interno a `_do_request` en `geclisa_client.py:1736`) verificando `res.get("encontrado") is True`; ante error o timeout continúa con `geclisa_context_available = False`. Cuotas de presupuesto: antecedentes quirúrgicos y diagnósticos estructurados (`~5.000` chars), evoluciones CRM recientes (`~10.000` chars) y resumen `Geclisa` (`~10.000` chars).
*   **Llamada única multimodal GA con audio *inline*:** Valida tamaño total serializado (Base64 + JSON + prompt) `< 19 MB` antes de invocar `GEMINI_VOICE_DRAFT_MODEL` vía `client.aio` con timeout explícito alineado al *lease* de `5 min` (cancelable sin bloquear hilos). Intercala metadatos de orden y pausas (`Segmento #i, duración, pausa previa`) entre cada `types.Part.from_bytes`. Usa `response_schema=AmbientVoiceDraftOutput` (solo los 4 campos del LLM), delimitadores explícitos anti-*prompt-injection*, marcadores de incertidumbre (`[VERIFICAR OJO]`, `[INAUDIBLE]`), glosario breve de siglas/fármacos y nombres únicos de `marca` / `familia_nombre` extraídos de `alcon_catalog_service`. Antes y después de la llamada a Gemini, verifica en Redis que `ambient_voice:job:{job_id}` exista y su estado siga siendo `"processing"` (evita resucitar un job cancelado *cross-worker* si el *tombstone* `"cancelled"` está activo); solo bajo esa condición escribe `"completed"`. Al finalizar, libera las referencias de bytes en memoria y ensambla `AmbientVoiceDraft` añadiendo los 4 metadatos del servidor.

### 4. Revisión Humana e Inyección en `ConsultaOftalmo`

*   El panel de revisión dentro de `TabEvolucion.tsx` muestra por separado:
    1. Borrador de evolución editable -> `observaciones_consulta` (resaltando visualmente menciones a `OD`/`OI`/`AO`, cifras clínicas y marcadores `[VERIFICAR OJO]`/`[INAUDIBLE]`).
    2. Diagnóstico presuntivo seleccionable -> `conducta.dx_presuntivo`.
    3. `differential_diagnoses` (lista informativa; el médico decide si copiar o seleccionar alguno).
    4. `detected_numeric_findings` (`AV`, `PIO`, `Rx`, `K`) como referencia de solo lectura con advertencia de verificación humana.
    5. Badges discretos de `geclisa_context_available` y `ephemeral_cleanup_confirmed`.
*   La aplicación ejecuta una prop asíncrona `onApplyVoiceDraft` definida en `ModalHistoriaClinica.tsx` (en lugar de `onUpdateConsultaActiva` *debounced*): envía `POST /api/oftalmo/{paciente_id}/consultas` en modo **agregar al final (append)** por defecto (o reemplazar con vista previa). Si recibe `409 Conflict` (`expected_updated_at`), recarga `GET /api/oftalmo/historia/{paciente_id}`, actualiza `updatedAtByIdRef`, concatena el borrador sobre la última `observaciones_consulta` sin pisar `AV`/`PIO` (o pide re-confirmación visual si el modo era *Reemplazar*). Si la consulta está bloqueada (`isBloqueadaDefinitiva` o `AMENDED`) o cambió `(paciente_id, consulta_id)`, el botón se deshabilita ofreciendo copiar al portapapeles.

## Alternatives Considered

### Alternative A: RAG vectorial con `EmbeddingGemma (440M)` sobre evoluciones de Geclisa

*   **Pros:** Permite búsqueda semántica sobre corpus grandes de guías clínicas o casos de múltiples pacientes.
*   **Cons:** Para el historial de un único paciente, añade infraestructura de embeddings/base vectorial, sincronización con `Geclisa` *on-premise*, mayor latencia y riesgo de omitir un antecedente quirúrgico relevante por *top-K*.
*   **Reason for Rejection:** Descartado porque el historial acotado de un paciente cabe directamente en el contexto de Gemini sin pérdida por recuperación vectorial.

### Alternative B: Enviar un audio único de 20–35 min en un solo `POST` síncrono

*   **Pros:** Orquestación más simple en un solo endpoint sin job store en Redis.
*   **Cons:** Los proxies HTTP (Railway/Vercel/Cloudflare) cortan requests síncronos a los 60–120 segundos.
*   **Reason for Rejection:** Descartado por riesgo de timeout HTTP en consultas largas.

### Alternative C: Reutilizar `transcribir_audio_con_gemini` de `backend/app/agent.py`

*   **Pros:** Evita crear un servicio nuevo en el backend.
*   **Cons:** Es síncrona y está acoplada al flujo de notas cortas de WhatsApp.
*   **Reason for Rejection:** Descartado para no acoplar ni degradar la mensajería de WhatsApp.

### Alternative D: Mantener el estado del grabador dentro de `ModalHistoriaClinica.tsx`

*   **Pros:** Evita montar un proveedor en `AppLayoutWrapper.tsx`.
*   **Cons:** `ModalHistoriaClinica.tsx` limpia su estado cuando `isOpen === false`.
*   **Reason for Rejection:** Descartado porque incumple el requisito de barra persistente al minimizar o cambiar de pestaña.

### Alternative E: Doble motor ASR (`gemini-transcribe-1` `v1beta` + `ffmpeg` en backend)

*   **Pros:** Acceso a `custom_vocabulary` nativo de hasta 1.000 términos y diarización dedicada para tramos `<= 15 min`.
*   **Cons:** Exige instalar `ffmpeg` en `Dockerfile` y `backend/Dockerfile`, segmentar en bloques de 12 min + 20 s de solapamiento, reconciliar hablantes entre segmentos y mantener un segundo pipeline multimodal de fallback en caso de indisponibilidad regional.
*   **Reason for Rejection:** Diferido a una Fase 2b; v1 valida primero con un único motor multimodal GA y segmentos autocontenidos en cliente.

## Non-Functional Requirements

*   **Performance, Timeout & Cost:** Tiempo típico objetivo de `20–60 s` por consulta; *timeout* duro del job de `5` minutos (distinto de la duración máxima de grabación de `60` minutos). Tokenización de audio de Gemini (`32 tokens/seg` = `1.920 tokens/min`): una consulta de `30 min` consume `~57.6k` tokens de audio (`~65k` totales con historial acotado a `~25.000` chars / `~7k–8k` tokens); una consulta de `60 min` consume `~115.2k` tokens de audio (`~123k` totales). Referencia orientativa preliminar de entrada por consulta de `30 min`: `~$0.02–$0.08 USD` con `gemini-2.5-flash` o `~$0.08–$0.25 USD` con `gemini-2.5-pro` (sujeto a tarifas vigentes de Vertex AI y verificación en piloto).
*   **Observability & SLOs:** Registrar métricas operativas (sin información de salud protegida `PHI`): duración de grabación, bytes enviados, conteo de segmentos, `model_used`, latencia de job, tasa de errores `429`/timeout y `geclisa_context_available`. SLOs objetivo para piloto: tasa de éxito de jobs `>= 95%`, tasa de purga confirmada en IndexedDB `100%`, `0` incidentes de cruce de paciente/consulta.
*   **Security, Privacy & Compliance:**
    *   Autorización mediante `resolve_authenticated_physician` con `allowed_permissions=[("historias_clinicas", "editar"), ("historias-clinicas", "editar"), ("prescripciones", "firmar_emitir")]` en los 3 endpoints; asignación/validación de `owner_physician_id = current_physician.usuario_perfil_id` (`403 Forbidden`).
    *   Guardrail *fail-closed* verificando `APP_ENV`, `ENVIRONMENT` y `RAILWAY_ENVIRONMENT`: si cualquiera vale `"prod"` o `"production"` (`lower() in {"prod", "production"}`) y `GOOGLE_GENAI_USE_VERTEXAI != "true"`, retorna `503 Service Unavailable`.
    *   Prerrequisito operativo de despliegue: antes de habilitar `CLINICAL_VOICE_AI_ENABLED=true` en producción con pacientes reales, el operador debe verificar la contratación y configuración de acuerdo de asociado comercial (`BAA`: *Business Associate Agreement*) y retención cero en el proyecto de Google Cloud (Ley 25.326 / Ley 26.529). En desarrollo se utilizan audios sintéticos.
    *   Prohibición de registrar transcripciones o borradores en logs.
    *   Redis almacena únicamente texto temporal (sin audio): protegido en tránsito mediante `TLS`, con retención limitada por `TTL` de `2 h` y cifrado en reposo gestionado por el servicio de Redis.
*   **Rollout & Rollback:** Aislamiento detrás de `CLINICAL_VOICE_AI_ENABLED` (backend, retorna `503` si `false`) y `NEXT_PUBLIC_CLINICAL_VOICE_AI_ENABLED` (frontend, oculta botón y barra si `!== 'true'`).

## Detailed Implementation Plan

### Target Files to Create/Modify

#### 1. `backend/app/schemas/ambient_voice.py` (Create)

*   **Type / Scope:** Pydantic Schemas
*   **Proposed Changes:** Definir:
    *   `SegmentMeta`: `{ seq: int, duration_ms: int, paused_before_ms: int }`.
    *   `VoiceJobStatus = Literal["queued", "processing", "completed", "failed", "cancelled"]`.
    *   `DetectedNumericFinding`: `{ label: str, value: str, eye: Literal["OD", "OI", "AO", "no_especificado"] }`.
    *   `AmbientVoiceDraftOutput` (esquema enviado a Gemini como `response_schema`): `{ draft_evolution: str, suggested_dx_presuntivo: str | None, differential_diagnoses: list[str], detected_numeric_findings: list[DetectedNumericFinding] }`.
    *   `AmbientVoiceDraft` (extiende `AmbientVoiceDraftOutput` con metadatos del backend): agrega `geclisa_context_available: bool`, `segments_count: int`, `model_used: str`, `ephemeral_cleanup_confirmed: bool`.
    *   `VoiceJobAcceptedResponse`: `{ job_id: str, session_id: str, status: VoiceJobStatus }`.
    *   `VoiceJobResponse`: `{ job_id: str, session_id: str, paciente_id: str, consulta_id: str, status: VoiceJobStatus, error: str | None, draft: AmbientVoiceDraft | None }`.
    *   `VoiceJobRecord` (modelo interno Redis): extiende `VoiceJobResponse` con `owner_physician_id: str` (`PhysicianContext.usuario_perfil_id`), `created_at: str` y `expires_at: str` (`+5 min` *lease*).
*   **Rationale:** Separar estrictamente el contrato generado por el LLM (`AmbientVoiceDraftOutput`) de los metadatos del servidor y estandarizar ownership anti-IDOR.

#### 2. `backend/app/services/ambient_voice_service.py` (Create)

*   **Type / Scope:** Python Async Service
*   **Proposed Changes:** Implementar el pipeline simplificado v1:
    *   Inicialización nativa de `google-genai` (`GEMINI_API_KEY` en dev / `GOOGLE_GENAI_USE_VERTEXAI=true` en prod) y helper `is_voice_guardrail_blocked()` evaluando `APP_ENV`, `ENVIRONMENT` y `RAILWAY_ENVIRONMENT`.
    *   Job Store en Redis obteniendo `client = get_geclisa_redis_client()` de `geclisa_client.py`: claves `ambient_voice:job:{job_id}` y `ambient_voice:session:{session_id}` (`{ job_id, owner_physician_id }`, lock idempotente directo vía `client.set(..., nx=True, ex=7200)` propagando errores hacia `503 Service Unavailable` en lugar de usar `_redis_set_json()`, que emplea `setex` y silencia excepciones; permite reemplazo atómico si el job previo está en `failed`/`cancelled`). Reutiliza el mismo helper de detección de producción (`APP_ENV`, `ENVIRONMENT`, `RAILWAY_ENVIRONMENT`) para el check *fail-closed*: fallback en memoria solo fuera de producción con `WEB_CONCURRENCY` en `1` (default local `1`); en cualquier otro caso, `503`.
    *   Control de concurrencia `asyncio.Semaphore(2)` por worker (`if sem.locked(): return 429` previo a `await sem.acquire()`, liberado en el `finally` de la `asyncio.Task` o antes de retornar ante `4xx`/`5xx`; backpressure `Retry-After: 10`) y registro cancelable de `asyncio.Task`. El worker solo escribe `completed` si `ambient_voice:job:{job_id}` existe y su estado actual es `"processing"` (respetando el *tombstone* `"cancelled"` de `600 s`).
    *   Prefetch en paralelo: resuelve `ficha_id` desde `pacientes.geclisa_ficha_id` (si es nulo o no numérico, omite la llamada con `geclisa_context_available = False`), lee `historias_clinicas_oftalmo` + últimas `8` filas de `consultas_oftalmo` (`ORDER BY fecha DESC, created_at DESC`) e invoca `geclisa_client.obtener_historia_clinica_resumen(int(ficha_id))` vía `asyncio.to_thread` (`timeout=12` interno en `_do_request`, `geclisa_client.py:1736`) verificando `res.get("encontrado") is True`, aplicando cuotas fijas hasta `~25.000` chars.
    *   Lectura de segmentos en memoria acotada desde `request.stream()` usando `python_multipart.multipart.MultipartParser` (`<= 12 MB` binarios, payload total serializado `< 19 MB`), intercalando `SegmentMeta` entre cada `types.Part.from_bytes`. Llamada asíncrona `client.aio` a `GEMINI_VOICE_DRAFT_MODEL` con `response_schema=AmbientVoiceDraftOutput`, delimitadores anti-*prompt-injection*, marcadores `[VERIFICAR OJO]`/`[INAUDIBLE]`, glosario breve y valores únicos de `marca`/`familia_nombre` de `alcon_catalog_service`. Timeout duro `5 min`; liberación de bytes en `finally` y cero PHI en logs.
*   **Rationale:** Evitar dependencias de `ffmpeg`/`v1beta`/Files API y acotar el riesgo de volcado a `/tmp` y OOM manteniendo compatibilidad con `uvicorn --workers 2`.

#### 3. `backend/app/routers/ambient_voice_router.py` (Create)

*   **Type / Scope:** FastAPI Router
*   **Proposed Changes:** Declarar `router = APIRouter(prefix="/api/clinical-ai/voice")`:
    *   `POST /api/clinical-ai/voice/sessions/{session_id}/process`: verifica `CLINICAL_VOICE_AI_ENABLED` (`503`), guardrail Vertex AI (`503`), Redis disponible en multi-worker/prod (`503`), `resolve_authenticated_physician(request, allowed_permissions=[("historias_clinicas", "editar"), ("historias-clinicas", "editar"), ("prescripciones", "firmar_emitir")])`, verifica `if sem.locked(): return 429` (`Retry-After: 10`) antes de `await sem.acquire()` (liberando en `finally` de la `asyncio.Task` o antes de retornar en `4xx`/`5xx`), parsea `request.stream()` en memoria con `MultipartParser`, guarda `owner_physician_id = current_physician.usuario_perfil_id`, valida `segments` no vacío (`422`), pertenencia relacional `(paciente_id, consulta_id)` (`403 Forbidden`), consulta no bloqueada definitivamente (`estado_legal == "AMENDED"` o `estado_legal == "SIGNED"` con `grace_until` ausente o `now >= grace_until` → `409 Conflict`), MIME normalizado + *magic bytes* (`\x1a\x45\xdf\xa3` WebM, `ftyp` en offset 4 MP4, `OggS` Ogg → `415`) y tamaño `<= 12 MB` (`413`). Garantiza idempotencia vía `SET NX` (reemplazable si previo es `failed`/`cancelled`) y retorna `202 Accepted` con `VoiceJobAcceptedResponse`.
    *   `GET /api/clinical-ai/voice/jobs/{job_id}`: misma autorización `allowed_permissions`, valida `owner_physician_id == current_physician.usuario_perfil_id` (`403`), resuelve `lease` expirado como `failed` y retorna `VoiceJobResponse`.
    *   `DELETE /api/clinical-ai/voice/sessions/{session_id}`: misma autorización `allowed_permissions`, valida ownership (`403`), escribe `status="cancelled"` en `ambient_voice:job:{job_id}` como *tombstone* (`TTL 600 s`), cancela `asyncio.Task` local si existe, elimina solo `ambient_voice:session:{session_id}` con `_redis_delete_keys()` y retorna `204 No Content` (idempotente).
*   **Rationale:** Proteger los 3 endpoints contra IDOR, colisiones multi-worker y cargas inválidas.

#### 4. `backend/app/main.py`, `backend/requirements.txt` y `.env.example` (Modify)

*   **Type / Scope:** Entrypoint, Dependencies & Env Config
*   **Proposed Changes:** Montar `app.include_router(ambient_voice_router)` en `main.py` dentro de `try/except`. Actualizar el mínimo de `google-genai` en `requirements.txt` de `>=0.1.0` a `>=1.46.0` (rango mínimo, no pin exacto). Documentar en `.env.example` (donde `APP_ENV=development` ya existe): `CLINICAL_VOICE_AI_ENABLED`, `NEXT_PUBLIC_CLINICAL_VOICE_AI_ENABLED`, `GEMINI_VOICE_DRAFT_MODEL=gemini-2.5-pro`, `GOOGLE_GENAI_USE_VERTEXAI`, `GOOGLE_CLOUD_PROJECT`, `GOOGLE_CLOUD_LOCATION`.
*   **Rationale:** Mantener configuración y dependencias reproducibles con aislamiento por feature flags.

#### 5. `frontend/src/lib/ambientVoiceDb.ts` y `frontend/src/types/ambientVoice.ts` (Create)

*   **Type / Scope:** IndexedDB Helper & TypeScript Types
*   **Proposed Changes:** Base IndexedDB `crm_ambient_voice_v1` (stores `segments` y `sessions`): persistencia local aislada por `physicianId` de segmentos autocontenidos (`durationMs`, `pausedBeforeMs`) y metadato del job activo (`{ sessionId, jobId, pacienteId, consultaId, physicianId, state, createdAt }`) con captura de `QuotaExceededError`, purga por `physicianId` en *logout*/cambio de usuario y TTL de `2 h`. Tipos alineados con `VoiceJobResponse` y `AmbientVoiceDraft`.
*   **Rationale:** Recuperar grabaciones o *polling* tras recargas sin exponer audio entre médicos en PCs compartidas.

#### 6. `frontend/src/context/AmbientVoiceContext.tsx`, `frontend/src/components/AmbientRecordingBar.tsx` (Create) y `frontend/src/context/AuthContext.tsx` (Modify)

*   **Type / Scope:** React Global Context, Persistent Bar & Logout Hook
*   **Proposed Changes:** `AmbientVoiceProvider` gestiona `MediaRecorder` por segmentos autocontenidos (Opus `24 kbps` / MP4 fallback, nuevo grabador en cada `Reanudar` o ~10 min, acumulador en vivo de bytes con alerta al `85%` y detención automática a `12 MB`), lock multi-pestaña (`navigator.locks` / `BroadcastChannel`), `Wake Lock API` con re-adquisición en `visibilitychange`, `beforeunload`, subida directa con **`apiFetch(..., { timeoutMs: 90000 })`** (no `getAuthHeaders()` crudo, para preservar el *boundary* de `FormData` y refresco de JWT), *polling* cada 3–5 s y purga en `status === "completed"` o cancelación. `AmbientRecordingBar` muestra **Nombre + DNI**, cronómetro, indicador pasivo permanente de micrófono activo, controles `Pausar`/`Reanudar`/`Finalizar`/`Cancelar` y clic para reabrir HCE vía `useGlobalHceModal()`. En `AuthContext.tsx`, invocar purga de IndexedDB en `SIGNED_OUT` / `signOut`.
*   **Rationale:** Soportar persistencia de grabación fuera de `ModalHistoriaClinica.tsx`, correcta serialización `multipart/form-data` y purga automática al cerrar sesión, completar el job o vencer el TTL local.

#### 7. `frontend/src/components/AppLayoutWrapper.tsx`, `frontend/src/components/ModalHistoriaClinica.tsx` y `frontend/src/components/historia-clinica/tabs/TabEvolucion.tsx` (Modify)

*   **Type / Scope:** Frontend Integration
*   **Proposed Changes:** Montar `AmbientVoiceProvider` y `AmbientRecordingBar` dentro de `AuthenticatedShell` en `AppLayoutWrapper.tsx` (junto a `GlobalHceModalProvider`, condicionado a `NEXT_PUBLIC_CLINICAL_VOICE_AI_ENABLED === 'true'`). En `ModalHistoriaClinica.tsx` / `TabEvolucion.tsx` (`FormConsulta.tsx` no requiere cambios directos: el panel vive en `TabEvolucion.tsx` y reutiliza el flujo de `observaciones_consulta` y `conducta?.dx_presuntivo`), habilitar botón de inicio solo si existe `consultaActiva.id` válida; agregar prop asíncrona `onApplyVoiceDraft` (implementada en `ModalHistoriaClinica.tsx` vía `POST /api/oftalmo/{paciente_id}/consultas` con recarga `GET /api/oftalmo/historia/{paciente_id}` y actualización de `updatedAtByIdRef` ante `409 Conflict`, concatenando en *append* sin pisar `AV`/`PIO` o pidiendo re-confirmación visual en modo *Reemplazar*). Renderizar `observaciones_consulta` (resaltando `OD`/`OI`/`AO`, cifras y `[VERIFICAR OJO]`/`[INAUDIBLE]`), `conducta.dx_presuntivo`, `differential_diagnoses`, `detected_numeric_findings` (solo lectura), badges `geclisa_context_available`/`ephemeral_cleanup_confirmed` y bloqueo por `isBloqueadaDefinitiva` o cambio de `(paciente_id, consulta_id)`.
*   **Rationale:** Integrar la revisión humana con manejo real de concurrencia optimista (`409`) dentro del árbol autenticado.

#### 8. `backend/tests/test_ambient_voice_service.py` y `backend/tests/test_ambient_voice_router.py` (Create)

*   **Type / Scope:** Unit & Integration Tests (`pytest`)
*   **Proposed Changes:** Cubrir con mocks de Gemini, Geclisa y Redis usando `PhysicianContext(usuario_perfil_id=..., prestador_id=...)`: validación `<= 12 MB` (`413`), `< 19 MB` serializado, `segments` vacío (`422`), MIME normalizado + magic bytes (`415`), `allowed_permissions`, IDOR (`403`) en los 3 endpoints, idempotencia `SET NX`, `lease` expirado -> `failed`, cancelación *cross-worker* vía marcador `cancelled`, Redis ausente en multi-worker (`503`), `geclisa_client` con `encontrado=False`, truncado por cuotas a `~25.000` chars, separación `AmbientVoiceDraftOutput` vs `AmbientVoiceDraft`, guardrail Vertex AI (`APP_ENV`/`ENVIRONMENT`/`RAILWAY_ENVIRONMENT`) y cero PHI en logs.
*   **Rationale:** Verificar seguridad, multi-worker y contratos antes del piloto en consultorio.

### Verification Plan

*   **Compilation / Build:** `npx tsc --noEmit` y `npm run build` en `frontend/`.
*   **Unit & Integration Tests:** `pytest backend/tests/test_ambient_voice_service.py backend/tests/test_ambient_voice_router.py`.
*   **End-to-End Pilot Validation:** Piloto exploratorio con `5–10` audios sintéticos/anonimizados (incluyendo una grabación `> 18 min` con pausa simulada y términos oftalmológicos locales) evaluando: (a) línea base cualitativa de acierto en fármacos/siglas y atribución de hablantes (si en revisión clínica `>= 2` consultas presentan inversión `OD`/`OI` o `> 15%` de los términos del glosario/LIOs pronunciados en cada audio resultan mal transcriptos, evaluar Fase 2b con `gemini-transcribe-1`), (b) **criterio binario:** `0` segmentos residuales en IndexedDB tras `completed`/cancelación/*logout*, (c) latencia post-finalización (**mediana y máximo**, objetivo mediana `<= 60 s` y máximo `<= 5 min`), y (d) consumo real de tokens por consulta.

--------------------------------------------------------------------------------

*Drafted with EGM*
