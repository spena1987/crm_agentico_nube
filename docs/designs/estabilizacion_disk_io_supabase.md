# Estabilización de Disk IO Budget en Supabase (CRM Agéntico Nube)

* **Author:** malko
* **Status:** Proposed
* **Date:** 2026-12-18

--------------------------------------------------------------------------------

## Overview

Este diseño define los cambios operativos, de base de datos y de aplicación necesarios para detener el agotamiento del *Disk IO Budget* en el proyecto Supabase `ppbgmkxxpeuiutvuynaw` de `crm_agentico_nube`. El objetivo es sostener la operación clínica y comercial del CRM dentro del plan y cómputo actuales de Supabase, manteniendo las métricas de respuesta actuales para médicos, asesores y pacientes.

## The Problem

Supabase alertó el agotamiento del presupuesto de *Disk IO*, lo que en el cómputo actual provoca aumento de latencia por espera de IO, suba de CPU y riesgo de que la instancia quede sin responder.

Las estadísticas internas de PostgreSQL (`pg_stat_statements`, `pg_stat_user_tables`, `pg_statio_user_tables`, acumuladas desde el último reinicio de estadísticas en el proyecto) confirman que las lecturas activas entran en memoria (`heap_blks_read = 0` en las tablas principales). El consumo de disco proviene de cuatro fuentes de escritura, replicación WAL y volcados temporales:

1. **Escrituras físicas de un servicio heredado:** `whatsapp_sessions` concentra `8.122 shared_blks_written` (el máximo de toda la base) y `43.040 shared_blks_dirtied` por sincronizaciones periódicas desde el servicio Node/Baileys (`backend/whatsapp_service/server.js`), a pesar de que el sistema ya migró 100% a Meta Cloud API.
2. **Tormenta de logs `INFO` + Realtime:** `public.system_logs` ocupa `41 MB` (`104.298` filas, `94.997 INSERT`s) y al menos el 57% corresponde a eventos `INFO` de `WEBHOOK_META_RECIBIDO`. Cada inserción actualiza índices y dispara decodificación lógica en el WAL porque `system_logs` sigue publicada en `supabase_realtime`, aunque el equipo técnico consulta los logs en Railway y la vista `/logs` del CRM no se usa en operación diaria.
3. **Amplificación de escrituras en la cola de webhooks:** `whatsapp_webhook_inbox` (`18 MB`) ejecuta 1 `INSERT` y 2 `UPDATE`s por cada evento entrante (`31.986 UPDATE`s acumulados) y mantiene `4.767` registros históricos de más de 7 días sin purga automática.
4. **Volcados a disco temporal (*temp spills*) e índices sin uso:** Dos consultas `SELECT *` con `row_to_json` sobre `asesorias_quirurgicas` generaron `63.746 temp_blks_written` (~500 MB de IO temporal en disco). En paralelo, existen `54` índices reportados con `idx_scan = 0` que amplifican cada escritura.

La solución propuesta corta las escrituras innecesarias desde el origen, elimina los volcados temporales proyectando columnas explícitas y ejecuta la limpieza histórica e higiene de índices en fases separadas, reservando el mantenimiento no transaccional para ventanas de mantenimiento.

## Goals

* **Eliminar alertas de Disk IO:** Operar al menos **7 días continuos** sin alertas de *Disk IO Budget* en Supabase (`ppbgmkxxpeuiutvuynaw`).
* **Mantener costos de infraestructura:** Sostener la operación dentro del plan/cómputo actual de Supabase sin escalar de tier.
* **Preservar métricas de respuesta:** Mantener `temp_blks_written = 0` en el Pipeline Quirúrgico, cero timeouts HTTP `5xx`/`499` en webhooks de Meta y tiempos de respuesta estables frente al estado previo al agotamiento de IO.
* **Conservar trazabilidad mínima requerida:** Mantener al menos 3 días de retención de eventos `WARNING`/`ERROR`/`CRITICAL` en `system_logs`, conservando todos los eventos `INFO` en `stdout`/Railway (verificando retención mínima de 3 días en el plan activo de Railway) y la idempotencia de webhooks durante 7 días en `whatsapp_webhook_inbox`.

## Non-Goals

* **Upgrade de cómputo en Supabase:** No se contempla contratar un compute add-on superior como parte de este plan (solo se reevaluará si el tráfico orgánico supera el tier actual luego de aplicar estas correcciones).
* **Cambios de flujo clínico o UI operativa:** No se modifican reglas médicas, flujos de asesoría quirúrgica, mensajería ni funciones usadas por operadores.
* **Bloqueos exclusivos prolongados en producción:** No se ejecutará `VACUUM FULL` ni reconstrucciones bloqueantes de índices en producción en ninguna fase; la limpieza física y mantenimiento de índices se realiza con operaciones no bloqueantes o en ventana de mantenimiento (viernes desde las 16:00 o fines de semana).
* **Creación especulativa de índices en tablas de alta escritura:** No se crearán índices nuevos sobre `conversaciones` ni `mensajes` en esta etapa porque `heap_blks_read = 0` y agregarían amplificación de escritura en cada mensaje nuevo.

## Open Questions

* **Servicio Baileys en producción (no bloqueante para cambios de código, bloqueante para apagar escrituras):** Confirmar por el responsable de infraestructura el nombre exacto del servicio/contenedor en Railway donde corre `backend/whatsapp_service/server.js` para detenerlo en la Fase 1.
* **Retención efectiva de logs en Railway (no bloqueante, verificar antes de Fase 1):** Confirmar que el plan actual de Railway conserva al menos 3 días de logs `stdout` para respaldar el Goal de trazabilidad.

## Critical User Journeys (CUJs)

### CUJ 1: Recepción y procesamiento de mensajes de WhatsApp (Meta Cloud API)

* **Given:** El servicio Baileys está apagado y `SYSTEM_LOGS_DB_MIN_LEVEL` está configurado en `WARNING`.
* **When:** Meta envía un webhook entrante (mensaje de paciente o actualización de estado).
* **Then:** El backend registra el evento `INFO` en `stdout` (visible en Railway, filtrado por `PHIRedactingFilter`), persiste el evento en `whatsapp_webhook_inbox` con `next_retry_at` diferido sin escribir en `system_logs` salvo `WARNING+`, responde `200 OK` y no dispara eventos Realtime de `system_logs`.

### CUJ 2: Consulta del Pipeline Quirúrgico y mensajería en horario pico

* **Given:** Las consultas de `asesorias_quirurgicas` proyectan únicamente las columnas necesarias del tablero (conservando `checklist_prequirurgico` y excluyendo blobs innecesarios como `lio_calculo_opciones`).
* **When:** Asesores y operadores cargan el tablero quirúrgico y responden conversaciones simultáneamente.
* **Then:** Las consultas se resuelven en memoria sin generar volcados temporales (`temp_blks_written = 0`) ni timeouts de guardado.

### CUJ 3: Depuración técnica de incidentes por el equipo de soporte

* **Given:** `system_logs` conserva únicamente eventos `WARNING`/`ERROR`/`CRITICAL` de los últimos 3 días y `/logs` funciona sin Realtime.
* **When:** Ocurre un incidente operativo o un error de integración.
* **Then:** El equipo técnico consulta la traza completa `INFO` en Railway y, si requiere revisar errores recientes dentro del CRM, recarga `/logs` bajo demanda o eleva temporalmente `SYSTEM_LOGS_DB_MIN_LEVEL=INFO` (solo de forma acotada fuera de picos de tráfico).

--------------------------------------------------------------------------------

## Technical Plan (Architecture)

La ejecución se divide en **tres fases ordenadas** de menor a mayor impacto operativo, midiendo el efecto de los recortes de escritura antes de intervenir índices:

* **Fase 1 (Despliegue inmediato, sin ventana):** Apagar servicio Baileys, activar `SYSTEM_LOGS_DB_MIN_LEVEL=WARNING`, retirar tablas sin consumidores activos de `supabase_realtime` (incluida `system_logs`), ajustar `/logs` en frontend y optimizar `whatsapp_webhook_inbox` (`next_retry_at` diferido en el `INSERT`).
* **Fase 2 (Despliegue normal tras validar Fase 1):** Proyectar columnas explícitas en `asesorias_quirurgicas` (backend + fallback frontend) y activar la rutina diaria de purga en `cron_limpieza_diaria_media()`.
* **Fase 3 (Ventana de mantenimiento viernes >= 16:00 o fin de semana, ejecutada fuera de `supabase/migrations/` vía `psql` en autocommit):** Purga histórica inicial en lotes con pausas, auditoría y `DROP INDEX CONCURRENTLY` sobre índices sin uso confirmados, índice parcial selectivo en `optica_envios_programados` si aplica y `VACUUM (ANALYZE)`.

```text
[Meta Cloud API]
      │ POST webhook
      ▼
[FastAPI router.py] ──► log_event(INFO) ──► stdout (Railway logs, PHIRedactingFilter)
      │                                 └─► (omitido para DB si nivel < SYSTEM_LOGS_DB_MIN_LEVEL)
      ▼
[whatsapp_webhook_inbox]
  1. INSERT status='pending', next_retry_at = now + LEASE_SECONDS (event_hash SHA-256)
  2. BackgroundTasks: process_meta_webhook_payload()
  3. UPDATE directo a status='processed' | 'failed' (sin UPDATE intermedio a 'processing')
      │
      ▼
[Cron diario main.py (con pg_try_advisory_lock)]
  ├─► DELETE acotado: system_logs (> 3 días)
  └─► DELETE acotado: whatsapp_webhook_inbox (processed > 7 días; failed/dead_letter > 30 días)

[Servicio Baileys (server.js)] ──X (Apagado en Railway -> 0 escrituras en whatsapp_sessions)

[Pipeline Quirúrgico (db.py + pipeline-quirurgico/page.tsx)]
  └─► Proyección explícita (conserva checklist_prequirurgico; excluye lio_calculo_opciones y blobs)
```

### 1. Baja del servicio heredado de Baileys (`whatsapp_sessions`)

* **Problema:** [server.js](file:///d:/Github/crm_agentico_nube/backend/whatsapp_service/server.js) sincroniza archivos de sesión hacia `public.whatsapp_sessions` mediante `POST /rest/v1/whatsapp_sessions` con `resolution=merge-duplicates`, generando `8.122 shared_blks_written`. Como el `Dockerfile` principal solo ejecuta `uvicorn app.main:app`, Baileys corre como un servicio independiente.
* **Diseño (Fase 1 → limpieza posterior):**
  1. Apagar el servicio Node/Baileys en Railway y verificar que ningún endpoint de FastAPI ni componente del frontend dependa de `WHATSAPP_SERVICE_PORT` (`3001`), manteniendo únicamente las entradas CORS inofensivas en `main.py` si no estorban o limpiándolas luego.
  2. Monitorear `whatsapp_sessions` durante 24 horas para confirmar 0 escrituras nuevas antes de archivar o eliminar `backend/whatsapp_service/`.

### 2. Separación de trazas en `system_logs` y retiro de `supabase_realtime`

* **Problema:** `log_event()` en [logger_service.py](file:///d:/Github/crm_agentico_nube/backend/app/services/logger_service.py) escribe a `logging` (`stdout`) y lanza un hilo por cada evento hacia `public.system_logs`. Además, de las 16 tablas publicadas en `supabase_realtime`, la auditoría estática en `frontend/src/` confirma que no existen suscriptores `postgres_changes` activos para `system_logs` (al retirar `/logs`), `configuracion_quirofano`, `configuracion_quirurgica`, `items_presupuesto`, `optica_campanas`, `optica_oportunidades_geclisa`, `quirofano_bloqueos` ni `quirofanos`.
* **Diseño (Fase 1):**
  1. Introducir `SYSTEM_LOGS_DB_MIN_LEVEL` (default `"WARNING"`, normalizado con `.strip().upper()` y fallback a `"WARNING"` ante valores inválidos). `log_event()` sigue emitiendo todos los niveles a `stdout` (Railway), pero solo crea el hilo de inserción en `public.system_logs` cuando el nivel es `>= SYSTEM_LOGS_DB_MIN_LEVEL`.
  2. Retirar `public.system_logs` y las tablas administrativas sin suscriptores activos (`configuracion_quirofano`, `configuracion_quirurgica`, `items_presupuesto`, `optica_campanas`, `optica_oportunidades_geclisa`, `quirofano_bloqueos`, `quirofanos` y `whatsapp_sessions` si estuviera) de `supabase_realtime` mediante un bloque `DO $$` sobre `pg_publication_tables`.
  3. Actualizar [logs/page.tsx](file:///d:/Github/crm_agentico_nube/frontend/src/app/logs/page.tsx) eliminando la suscripción `supabase.channel('system-logs-realtime')` y el estado `realtimeConnected`, dejando recarga manual y aclarando en la interfaz que tanto el listado como las métricas de `get_logs_stats()` (`total_24h`, `por_modulo`) reflejan únicamente eventos `>= WARNING` de los últimos 3 días.

### 3. Optimización de `whatsapp_webhook_inbox` y rutina diaria de purga

* **Problema:** [inbox.py](file:///d:/Github/crm_agentico_nube/backend/app/services/whatsapp_cloud/inbox.py) ejecuta 1 `INSERT` (`pending`, `next_retry_at = now_iso`) + 2 `UPDATE`s (`processing` con lease de 300s y `processed`). El cron de recuperación (`cron_recuperacion_webhooks_whatsapp` cada 60s) consulta `status IN ('pending', 'failed', 'processing') AND next_retry_at <= now()`.
* **Diseño (Fase 1 y Fase 2):**
  1. **Sin flag ni race condition (Fase 1):** En `enqueue_webhook_event()`, inicializar `next_retry_at = now + LEASE_SECONDS` directamente en el `INSERT` inicial (`status='pending'`), y en `process_inbox_event()` omitir el `SELECT` + `UPDATE` intermedio a `status='processing'` cuando se ejecuta inmediatamente tras la inserción (solo usar `atomic claim` / `processing` cuando el worker `reprocess_pending_webhook_events()` toma huérfanos cuyo `next_retry_at <= now()`). Esto ahorra 1 `UPDATE` y 1 `SELECT` por cada webhook inmediato sin bifurcaciones de firma ni riesgo de doble procesamiento paralelo.
  2. **Purga diaria en estado estable (Fase 2):** En `cron_limpieza_diaria_media()` ([main.py](file:///d:/Github/crm_agentico_nube/backend/app/main.py)), protegido con `pg_try_advisory_lock` para evitar ejecuciones simultáneas entre workers, ejecutar diariamente una limpieza acotada por fecha (en estado estable serán cientos de filas/día; usando RPC SQL o `SELECT id LIMIT 1000` + `DELETE ... IN` si el volumen supera un lote):
     * `system_logs`: `created_at < now() - interval '3 days'`.
     * `whatsapp_webhook_inbox`: `status = 'processed'` con `received_at < now() - interval '7 days'` (preserva idempotencia por `event_hash`), y `status IN ('failed', 'dead_letter')` con `received_at < now() - interval '30 days'` para evitar crecimiento indefinido.

### 4. Proyección explícita en `asesorias_quirurgicas` (Eliminación de *temp spills*)

* **Problema:** `get_pipeline_quirurgico()` en [db.py](file:///d:/Github/crm_agentico_nube/backend/app/db.py#L8436-L8440) y el fallback en [pipeline-quirurgico/page.tsx](file:///d:/Github/crm_agentico_nube/frontend/src/app/pipeline-quirurgico/page.tsx#L350-L353) ejecutan `.select("*, pacientes(...)")` con `ORDER BY created_at DESC`, trayendo blobs como `lio_calculo_opciones` (el catálogo de opciones de cálculo LIO) y generando `63.746 temp_blks_written`. Sin embargo, **`checklist_prequirurgico` NO puede excluirse** porque `get_pipeline_quirurgico()`, `_resolver_contexto_bilateral()`, `asegurar_codigo_caso()` (que reescribe `checklist_prequirurgico` si falta `codigo_caso`) y las tarjetas Kanban del frontend leen `_recordatorio_qx`, `_consentimiento_qx`, `_progreso_bilateral` y `consentimiento_firmado` desde ese campo.
* **Diseño (Fase 2):**
  1. Definir la constante compartida de columnas requeridas (`id, codigo_caso, ojo, paciente_id, presupuesto_id, practica_codigo, practica_nombre, medico_cirujano_nombre, medico_derivador_nombre, cobertura_obra_social, monto_extra, moneda_extra, fecha_probable_cirugia, fecha_definitiva_cirugia, estado, situacion_paciente, motivo_cancelacion, proxima_accion_fecha, proxima_accion_texto, ultimo_contacto_at, snooze_hasta, es_critico, checklist_prequirurgico, created_at, updated_at`) más `pacientes(id, nombre, dni, telefono, obra_social, email, nro_afiliado, direccion)` tanto en `get_pipeline_quirurgico()` como en `pipeline-quirurgico/page.tsx`, excluyendo `lio_calculo_opciones` y columnas pesadas no usadas en el tablero.
  2. Agregar un índice de soporte sobre `asesorias_quirurgicas(created_at DESC)` en Fase 3 si tras el despliegue persiste ordenamiento costoso en memoria/disco.

### 5. Higiene de índices y limpieza histórica (Ventana de mantenimiento — Fase 3)

* **Problema:** Tras activar Fase 1 y Fase 2, `system_logs` y `whatsapp_webhook_inbox` aún conservarán decenas de miles de filas históricas acumuladas y `54` índices reportados con `idx_scan = 0`.
* **Diseño (Fase 3 — viernes >= 16:00 o fin de semana, script fuera de `supabase/migrations/`):**
  1. **Purga histórica inicial por lotes:** Ejecutar fuera de transacción única (bloques acotados de 1.000 filas con pausa de `250 ms` entre lotes) para vaciar `system_logs` (> 3 días) y `whatsapp_webhook_inbox` (`processed` > 7 días, `failed`/`dead_letter` > 30 días) sin provocar un pico de WAL.
  2. **Auditoría y limpieza de índices:** Exportar `pg_get_indexdef()` de los 54 índices con `idx_scan = 0`, excluir `PRIMARY KEY`, `UNIQUE`, FKs e índices de reportes mensuales, y ejecutar `DROP INDEX CONCURRENTLY` solo sobre los redundantes confirmados, conservando su DDL original comentado para rollback.
  3. **Índices de soporte verificados:** Crear con `CREATE INDEX CONCURRENTLY IF NOT EXISTS` únicamente:
     * Índice parcial en `optica_envios_programados(estado, programado_para) WHERE estado IN ('pendiente', 'programado')` (si los filtros activos lo justifican).
     * Índices de soporte para purga (`system_logs(created_at)` y `whatsapp_webhook_inbox(status, received_at)`) si no existen.
     * No crear índices nuevos sobre `conversaciones` ni `mensajes` (diferido; verificar antes [20261218_mensajes_linea_aislamiento.sql](file:///d:/Github/crm_agentico_nube/supabase/migrations/20261218_mensajes_linea_aislamiento.sql) y [20261219_perf_indexes_mensajes_y_fks.sql](file:///d:/Github/crm_agentico_nube/supabase/migrations/20261219_perf_indexes_mensajes_y_fks.sql)).
  4. **Actualización de estadísticas:** Ejecutar `VACUUM (ANALYZE) public.system_logs;` y `VACUUM (ANALYZE) public.whatsapp_webhook_inbox;` en autocommit.

--------------------------------------------------------------------------------

## Alternatives Considered

### Alternative A: Escalar el Compute Add-on de Supabase a Small/Medium como primera medida

* **Pros:** Aumenta inmediatamente el presupuesto diario de *Disk IO*, la RAM disponible (`shared_buffers`) y `work_mem`, reduciendo la probabilidad de alertas sin tocar código.
* **Cons:** Incrementa el costo mensual fijo de infraestructura de forma permanente y no corrige las causas raíz (escrituras de Baileys sin uso, ruido `INFO` en `system_logs` replicado por Realtime, ni los *temp spills* de `SELECT *`).
* **Reason for Rejection:** Rejected by author: se prioriza mantener el costo actual de Supabase resolviendo las escrituras y consultas ineficientes primero; solo se evaluará un upgrade si el tráfico orgánico supera el cómputo actual tras aplicar estas correcciones.

### Alternative B: Purgar `whatsapp_webhook_inbox` con retención de 3 días igual que `system_logs`

* **Pros:** Reduce levemente la cantidad de filas retenidas en `whatsapp_webhook_inbox` (~18 MB totales actualmente).
* **Cons:** `whatsapp_webhook_inbox` usa `event_hash` (SHA-256) para garantizar idempotencia ante reintentos de Meta. Purgar a 3 días aumenta el riesgo de reprocesar un webhook reintentado tardíamente.
* **Reason for Rejection:** Rejected by author: mantener 7 días en `whatsapp_webhook_inbox` preserva la ventana de deduplicación con impacto marginal en disco.

### Alternative C: Eliminar automáticamente los 54 índices reportados como `unused_index`

* **Pros:** Simplifica la limpieza de índices con un único script automatizado.
* **Cons:** `idx_scan = 0` solo indica falta de uso desde el último reinicio de estadísticas en PostgreSQL. Borrar sin inspeccionar `pg_get_indexdef()` puede eliminar restricciones `UNIQUE`, claves primarias o índices usados en reportes mensuales poco frecuentes.
* **Reason for Rejection:** Rejected by author: se exige auditoría previa de definiciones y exclusión explícita de `PRIMARY KEY`/`UNIQUE` antes de ejecutar `DROP INDEX CONCURRENTLY`.

### Alternative D: Eliminar por completo `system_logs` o mantenerla en `supabase_realtime` para errores

* **Pros:** Eliminarla por completo daría 0 IO; mantenerla en Realtime actualizaría `/logs` en vivo.
* **Cons:** El usuario requiere retención mínima de 3 días en BD para `WARNING+` dentro del CRM; mantenerla en Realtime acopla la tabla al WAL sin uso operativo diario.
* **Reason for Rejection:** Rejected by author: conservar `WARNING+` por 3 días fuera de `supabase_realtime` cumple el requisito mínimo sin ruido WAL.

--------------------------------------------------------------------------------

## Non-Functional Requirements

* **Security & Privacy:** Los logs `INFO` enviados únicamente a `stdout`/Railway siguen pasando por el filtro de Información de Salud Protegida (`PHI` — `PHIRedactingFilter` en [main.py](file:///d:/Github/crm_agentico_nube/backend/app/main.py)) antes de salir a consola, y también antes de persistir `WARNING+` en `system_logs`.
* **Performance & Latency:** Inicializar `next_retry_at = now + LEASE_SECONDS` en el `INSERT` de `whatsapp_webhook_inbox` ahorra 1 `SELECT` y 1 `UPDATE` por cada webhook inmediato sin race conditions; la proyección explícita en `asesorias_quirurgicas` elimina `temp_blks_written` conservando `checklist_prequirurgico`.
* **Observability & Monitoring:** Monitoreo diario durante 7 días tras el despliegue sobre alertas de *Disk IO Budget* en Supabase, `pg_stat_statements` (`temp_blks_written`, `shared_blks_written`), `pg_stat_user_tables` (`whatsapp_sessions`, `system_logs`, `whatsapp_webhook_inbox`) y logs HTTP `5xx`/`499` en Railway.
* **Rollout & Rollback:**
  * Despliegue escalonado en Fase 1 → Fase 2 → Fase 3 (ventana viernes >= 16:00 o fin de semana).
  * `SYSTEM_LOGS_DB_MIN_LEVEL` permite revertir el nivel de log en segundos (evitando dejarlo en `INFO` durante picos sostenidos por la creación de hilos en `logger_service.py`).
  * `system_logs` puede reincorporarse a `supabase_realtime` con `ALTER PUBLICATION supabase_realtime ADD TABLE public.system_logs;`.
  * Todo `DROP INDEX CONCURRENTLY` respalda previamente su `pg_get_indexdef()` comentado en el script de Fase 3.

--------------------------------------------------------------------------------

## Detailed Implementation Plan

### Target Files to Create/Modify

#### 1. [logger_service.py](file:///d:/Github/crm_agentico_nube/backend/app/services/logger_service.py) (Modify — Fase 1)

* **Type / Scope:** Backend Python Service (`log_event`).
* **Proposed Changes:** Leer `SYSTEM_LOGS_DB_MIN_LEVEL` desde entorno, normalizar con `.strip().upper()` y usar `"WARNING"` como valor por defecto y fallback ante valores inválidos (jerarquía interna: `INFO=10, WARNING=20, ERROR=30, CRITICAL=40`). Mantener la salida a `logging` (`stdout` para Railway) para todos los niveles, pero ejecutar `_write_to_supabase_async(log_entry)` (tanto en `sync=False` como `sync=True`) solo cuando el nivel alcance el umbral configurado.
* **Rationale:** Corta al menos el 57% de los `INSERT`s en `system_logs` (`WEBHOOK_META_RECIBIDO`) desde el origen manteniendo trazabilidad completa en Railway.

#### 2. [inbox.py](file:///d:/Github/crm_agentico_nube/backend/app/services/whatsapp_cloud/inbox.py) (Modify — Fase 1)

* **Type / Scope:** Backend Python Service (`enqueue_webhook_event`, `process_inbox_event`, `reprocess_pending_webhook_events`).
* **Proposed Changes:**
  * En `enqueue_webhook_event()`, fijar `next_retry_at = (now_dt + timedelta(seconds=LEASE_SECONDS)).isoformat()` al insertar la fila (`status='pending'`).
  * En `process_inbox_event()`, recibir `claim_processing: bool = False` (False por defecto para el camino inmediato tras `enqueue_webhook_event()`, True solo cuando lo invoca `reprocess_pending_webhook_events()`). Cuando `claim_processing=False`, omitir el `SELECT` y `UPDATE` a `status='processing'` y pasar directo a `processed` o `failed`/`dead_letter`. Cuando `claim_processing=True`, realizar un *atomic claim* (`UPDATE ... WHERE id = ... AND status IN ('pending', 'failed', 'processing') AND next_retry_at <= now()`).
* **Rationale:** Elimina 1 `SELECT` y 1 `UPDATE` por cada webhook inmediato sin crear race conditions con el cron de recuperación de 60s.

#### 3. [router.py](file:///d:/Github/crm_agentico_nube/backend/app/services/whatsapp_cloud/router.py) (Modify — Fase 1)

* **Type / Scope:** Backend FastAPI Router.
* **Proposed Changes:** Invocar `process_inbox_event(event_id, payload)` con el comportamiento por defecto (`claim_processing=False`) en `BackgroundTasks` y conservar `WEBHOOK_META_RECIBIDO` en nivel `INFO` (redirigido a `stdout`).
* **Rationale:** Conecta el camino rápido del webhook entrante con la inserción con lease inicial en `whatsapp_webhook_inbox`.

#### 4. [logs/page.tsx](file:///d:/Github/crm_agentico_nube/frontend/src/app/logs/page.tsx) (Modify — Fase 1)

* **Type / Scope:** Frontend Next.js Page (`/logs`).
* **Proposed Changes:** Eliminar el `useEffect` que suscribe `supabase.channel('system-logs-realtime')`, eliminar el estado `realtimeConnected` y su indicador visual JSX para mantener limpio TypeScript/ESLint, conservar carga inicial y refresco manual, y actualizar el subtítulo/etiquetas de tarjetas (`total_24h`, `por_modulo`) para indicar que reflejan eventos `WARNING`/`ERROR`/`CRITICAL` de los últimos 3 días (trazas `INFO` disponibles en Railway).
* **Rationale:** Evita errores de canal desconectado al retirar `system_logs` de `supabase_realtime` y alinea la semántica de métricas de `get_logs_stats()`.

#### 5. [20261220_disk_io_realtime.sql](file:///d:/Github/crm_agentico_nube/supabase/migrations/20261220_disk_io_realtime.sql) (Create — Fase 1)

* **Type / Scope:** Transactional SQL Migration (`supabase/migrations/`).
* **Proposed Changes:** Bloque `DO $$` que consulta `pg_publication_tables` para `pubname = 'supabase_realtime'` y ejecuta `ALTER PUBLICATION supabase_realtime DROP TABLE ...` únicamente si la tabla sigue publicada, retirando: `system_logs`, `whatsapp_sessions`, `configuracion_quirofano`, `configuracion_quirurgica`, `items_presupuesto`, `optica_campanas`, `optica_oportunidades_geclisa`, `quirofano_bloqueos` y `quirofanos`.
* **Rationale:** Corta la decodificación lógica en WAL para tablas sin consumidores activos en `frontend/src/` usando sintaxis válida en PostgreSQL.

#### 6. [db.py](file:///d:/Github/crm_agentico_nube/backend/app/db.py) (Modify — Fase 2)

* **Type / Scope:** Backend Data Access Layer (`get_pipeline_quirurgico` y rutina de purga).
* **Proposed Changes:**
  * Definir `_PIPELINE_ASESORIAS_COLS` con la lista explícita de columnas (`id, codigo_caso, ojo, paciente_id, presupuesto_id, practica_codigo, practica_nombre, medico_cirujano_nombre, medico_derivador_nombre, cobertura_obra_social, monto_extra, moneda_extra, fecha_probable_cirugia, fecha_definitiva_cirugia, estado, situacion_paciente, motivo_cancelacion, proxima_accion_fecha, proxima_accion_texto, ultimo_contacto_at, snooze_hasta, es_critico, checklist_prequirurgico, created_at, updated_at`) y reemplazar `.select("*, pacientes(...)")` en `get_pipeline_quirurgico()` por `.select(f"{_PIPELINE_ASESORIAS_COLS}, pacientes(id, nombre, dni, telefono, obra_social, email, nro_afiliado, direccion)")`, excluyendo `lio_calculo_opciones` y blobs no utilizados en el tablero.
  * Agregar la función síncrona `purgar_logs_y_inbox_antiguos(dias_logs: int = 3, dias_inbox: int = 7, dias_inbox_fallidos: int = 30, batch_size: int = 1000, max_batches: int = 20)` implementada con `SELECT id ... LIMIT batch_size` + `DELETE ... IN (ids)` (compatible con PostgREST `supabase-py`) sobre `system_logs(created_at)` y `whatsapp_webhook_inbox(status, received_at)`, con pausa de `0.2s` entre lotes solo cuando hay más de un lote.
* **Rationale:** Elimina `temp_blks_written` en el Pipeline Quirúrgico sin romper `_recordatorio_qx`, `_progreso_bilateral` ni `asegurar_codigo_caso()`, y provee retención diaria acotada compatible con `supabase-py`.

#### 7. [pipeline-quirurgico/page.tsx](file:///d:/Github/crm_agentico_nube/frontend/src/app/pipeline-quirurgico/page.tsx) (Modify — Fase 2)

* **Type / Scope:** Frontend Next.js Page (Fallback Supabase de Pipeline Quirúrgico).
* **Proposed Changes:** Definir `PIPELINE_ASESORIAS_COLS` con exactamente las mismas columnas que `_PIPELINE_ASESORIAS_COLS` en `db.py` (incluyendo `checklist_prequirurgico` y excluyendo `lio_calculo_opciones`) y aplicarlo en el fallback directo de `asesorias_quirurgicas`.
* **Rationale:** Mantiene paridad funcional con `get_pipeline_quirurgico()` y elimina la segunda consulta `SELECT *` generadora de *temp spills*.

#### 8. [main.py](file:///d:/Github/crm_agentico_nube/backend/app/main.py) (Modify — Fase 2)

* **Type / Scope:** Backend Scheduler / Cron (`cron_limpieza_diaria_media`).
* **Proposed Changes:** Dentro del ciclo de 24h de `cron_limpieza_diaria_media()`, adquirir un advisory lock (o guarda de concurrencia) e invocar `await asyncio.to_thread(purgar_logs_y_inbox_antiguos)` con manejo de excepciones aislado.
* **Rationale:** Reutiliza el cron diario existente de forma segura aunque existan múltiples workers.

#### 9. `backend/whatsapp_service/` (Decommission — Fase 1 apagado → Fase 2+ retiro)

* **Type / Scope:** Servicio Node/Baileys heredado (`server.js`).
* **Proposed Changes:** Apagar el servicio desplegado en Railway en Fase 1 y verificar 24h con `0` escrituras en `whatsapp_sessions`. Luego retirar/archivar `backend/whatsapp_service/` del repositorio tras confirmar ausencia de dependencias activas sobre `WHATSAPP_SERVICE_PORT` (`3001`).
* **Rationale:** Detiene los `8.122 shared_blks_written` en `whatsapp_sessions`.

#### 10. `supabase/scripts/20261221_disk_io_indexes_concurrencia.sql` (Create — Fase 3, fuera de `supabase/migrations/`)

* **Type / Scope:** Script SQL manual en autocommit (`psql`, ventana viernes >= 16:00 o fin de semana).
* **Proposed Changes:**
  1. Purga histórica inicial en bloques acotados (comandos `DELETE` por lotes en autocommit o script iterativo) para `system_logs` (> 3 días) y `whatsapp_webhook_inbox` (`processed` > 7 días, `failed`/`dead_letter` > 30 días).
  2. Lista auditada y explícita de `DROP INDEX CONCURRENTLY` para índices sin uso confirmados (`idx_scan = 0`, excluyendo `PRIMARY KEY`, `UNIQUE`, FKs e índices de cierre mensual), con sus DDL `pg_get_indexdef()` comentados para rollback.
  3. `CREATE INDEX CONCURRENTLY IF NOT EXISTS` únicamente para soporte de purga (`system_logs(created_at)`, `whatsapp_webhook_inbox(status, received_at)`), ordenamiento del tablero (`asesorias_quirurgicas(created_at DESC)`) si persiste costo de sort, e índice parcial `optica_envios_programados(estado, programado_para) WHERE estado IN ('pendiente', 'programado')` (sin tocar `conversaciones` ni `mensajes`, ya cubiertos por [20261218_mensajes_linea_aislamiento.sql](file:///d:/Github/crm_agentico_nube/supabase/migrations/20261218_mensajes_linea_aislamiento.sql) y [20261219_perf_indexes_mensajes_y_fks.sql](file:///d:/Github/crm_agentico_nube/supabase/migrations/20261219_perf_indexes_mensajes_y_fks.sql)).
  4. `VACUUM (ANALYZE) public.system_logs;` y `VACUUM (ANALYZE) public.whatsapp_webhook_inbox;` sin bloqueos exclusivos prolongados.
* **Rationale:** Evita fallos transaccionales en `supabase/migrations/` y reduce trabajo de índices y espacio muerto de forma segura.

#### 11. [test_whatsapp_cloud.py](file:///d:/Github/crm_agentico_nube/backend/tests/test_whatsapp_cloud.py) y [test_estabilidad_guardado.py](file:///d:/Github/crm_agentico_nube/backend/tests/test_estabilidad_guardado.py) (Modify — Fase 1 y Fase 2)

* **Type / Scope:** Backend Unit Tests (`pytest`).
* **Proposed Changes:**
  * En `test_whatsapp_cloud.py`: (a) probar `enqueue_webhook_event()` verificando `next_retry_at > received_at` (+`LEASE_SECONDS`); (b) probar `process_inbox_event(claim_processing=False)` verificando que no emite `UPDATE` a `processing` y pasa directo a `processed`; (c) probar `log_event()` con `SYSTEM_LOGS_DB_MIN_LEVEL=WARNING` (mockeando `threading.Thread` / `_write_to_supabase_async` para evitar carreras en `pytest`), confirmando que `INFO` solo va a `logging` y `WARNING`/`ERROR` sí escriben en mock Supabase.
  * En `test_estabilidad_guardado.py`: (d) probar `purgar_logs_y_inbox_antiguos()` con respuestas mockeadas multi-lote (`Select` + `Delete IN`) respetando retención 3/7/30 días; (e) probar `get_pipeline_quirurgico()` verificando que proyecta `_PIPELINE_ASESORIAS_COLS` (incluyendo `checklist_prequirurgico` y excluyendo `lio_calculo_opciones`) y conserva `_recordatorio_qx`.
* **Rationale:** Verifica que las optimizaciones preserven los contratos de API esperados y reduce el riesgo de regresiones.

### Verification Plan

* **Backend Unit Tests:** Ejecutar `python -m pytest` en `backend/` con 100% de pruebas aprobadas en `tests/test_whatsapp_cloud.py`, `tests/test_estabilidad_guardado.py` y el resto de la suite.
* **Frontend Typecheck & Lint:** Ejecutar `npm run lint` y `npx tsc --noEmit` en `frontend/` tras actualizar `logs/page.tsx` y `pipeline-quirurgico/page.tsx`.
* **SQL & Telemetry Verification (Días 1 a 7 post-despliegue):**
  * Confirmar `0` escrituras nuevas en `whatsapp_sessions` (`pg_stat_user_tables`) tras apagar Baileys.
  * Confirmar `temp_blks_written = 0` en las consultas de `asesorias_quirurgicas` (`pg_stat_statements`).
  * Confirmar estabilización de `system_logs` (< 1.000 filas vivas `WARNING+` en 3 días) y `whatsapp_webhook_inbox` tras las purgas diarias.
  * Confirmar **7 días consecutivos sin alertas de *Disk IO Budget*** en Supabase, sin timeouts HTTP `5xx`/`499` en Railway.

--------------------------------------------------------------------------------

*Drafted with EGM*
