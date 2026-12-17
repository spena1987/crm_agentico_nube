# Estabilización de Rendimiento en Producción e Integración Segura de Mis Pacientes + HCE

* **Author:** malko
* **Status:** Approved
* **Date:** 2026-12-16

--------------------------------------------------------------------------------

## Overview

Este documento especifica el diseño técnico en dos fases para estabilizar el rendimiento del CRM en producción (`main`) y habilitar de forma segura el módulo **Mis Pacientes + HCE** (Historia Clínica Electrónica, rama `feat/mis-pacientes-geclisa-medicos`) para hasta 30 usuarios concurrentes (20 médicos y 10 administrativos con pestañas abiertas en segundo plano).

La estrategia separa explícitamente la estabilización de `main` (Fase 1) de la integración de `Mis Pacientes` (Fase 2), exigiendo como invariante que **Pipeline Quirúrgico (Asesoramiento)**, **Chat de Asesoramiento** y **Pizarra Quirúrgica (Quirófano)** mantengan tiempos de carga `<= 3 s` (p95) y su tasa de error base sin timeouts de `15 s` al incorporar la carga de **Geclisa** (sistema externo de turnos e historia clínica) y **HCE**.

--------------------------------------------------------------------------------

## The Problem

En producción (`main`, commit `730f505`), **Pizarra Quirúrgica** y **Pipeline Quirúrgico** dejan de cargar por timeouts en el frontend (`15 s` en `apiFetch`, definido en `frontend/src/lib/api.ts`) cuando el backend de Railway alcanza picos de `25.17 s (p95)`, a pesar de que la CPU del servidor se mantiene en `2–5%` y la base de datos en Supabase no presenta bloqueos.

Las causas verificadas son:
1. **Un único worker Uvicorn (`--workers 1`) en `sfo` (US West) atendiendo peticiones síncronas (`def`) sobre un pool de 40 hilos de AnyIO**, contra Supabase en `ca-central-1` (~70–90 ms por viaje HTTP).
2. **Consultas secuenciales en cascada:** `GET /api/pipeline-quirurgico` ejecuta más de 10 HTTP GET secuenciales en lotes de 80 IDs contra `presupuestos` (`3.8–6.2 s` incluso sin saturación), y `POST /api/whatsapp/cloud/webhook` ejecuta ~12 llamadas secuenciales (`1.4–3.6 s` c/u).
3. **Tormenta de peticiones y `403` desde `Navigation.tsx`:** El sidebar abre suscripciones Realtime sin *debounce* sobre 5 tablas y dispara `/api/conversaciones/metricas` sin validar permisos (`~2,798` errores `403/hora` porque el backend ejecuta validaciones RBAC/sesión contra Supabase que consumen `0.65–2.25 s` de hilo cada una antes de rechazar).
4. **Riesgo amplificado en `feat/mis-pacientes-geclisa-medicos`:** `mis_pacientes_router.py` ejecuta llamadas síncronas a Geclisa con `ThreadPoolExecutor` anidados, sin `redis` instalado en `backend/requirements.txt`, y con cachés y *circuit breaker* locales por proceso. Con 20 médicos conectados y llamadas a Geclisa de hasta `11.7 s`, los hilos del pool de AnyIO se saturan generando colas, timeouts de `15 s` en `apiFetch` y errores `503` en el resto del CRM.

--------------------------------------------------------------------------------

## Goals

* **SLA de carga `<= 3 s`:** Garantizar tiempos de respuesta `<= 3 s` (p95) para **Pizarra Quirúrgica**, **Pipeline Quirúrgico**, **Mis Pacientes** y **HCE** bajo un escenario de 30 pestañas abiertas (20 médicos + 10 administrativos).
* **Invariante de aislamiento medible:** Registrar la línea base p50/p95 y tasa de error en `main` tras Fase 1 y verificar en Fase 2 que la latencia o fallos de Geclisa (cuyo límite de concurrencia es desconocido) no eleven el p95 de **Pipeline Quirúrgico**, **Chat de Asesoramiento** ni **Pizarra Quirúrgica** por encima de `3 s` ni provoquen timeouts de `15 s`.
* **Eliminación de `403` y tormentas en segundo plano:** Reducir a cero los `403` por llamadas sin permiso desde `Navigation.tsx` y respetar `document.hidden` + *debounce* en actualizaciones Realtime.
* **Estado compartido multi-worker:** Garantizar que sesiones de Geclisa, caché de turnos (`60 s`), catálogos (`300 s`) y *circuit breaker* funcionen de forma consistente entre múltiples workers Uvicorn mediante Redis compartido.
* **Despliegue ordenado por ramas:** Estabilizar y validar `main` en producción primero (Fase 1) antes de integrar `feat/mis-pacientes-geclisa-medicos` (Fase 2), preservando el aislamiento entre **WhatsApp Línea 1** (gestor comercial/quirúrgico) y **WhatsApp Línea 2** (envíos asistenciales desde HCE).

--------------------------------------------------------------------------------

## Non-Goals

* Reescribir toda la capa de acceso a Supabase de `supabase-py` síncrono a `asyncpg` puro ni migrar todo el backend a `async def` en esta iteración.
* Modificar la arquitectura externa de Geclisa o eliminar la sincronización de evoluciones/recetas/estudios con Geclisa.
* Alterar reglas funcionales de negocio de WhatsApp Línea 2 o de la ficha clínica oftalmológica ya validadas en `main`.

--------------------------------------------------------------------------------

## Critical User Journeys (CUJs)

### CUJ 1: Operación continua de Pipeline, Chat y Pizarra bajo carga médica

* **Given**: 20 médicos tienen `Mis Pacientes` / `HCE` abiertos en segundo plano o interactuando con Geclisa (incluso con Geclisa lento o caído), y 10 administrativos operan `Pipeline Quirúrgico`, `Chat de Asesoramiento` y `Pizarra Quirúrgica`.
* **When**: Un administrativo abre o refresca `/pipeline-quirurgico` o `/quirofano-en-vivo`, o llega una ráfaga de mensajes por `/api/whatsapp/cloud/webhook`.
* **Then**: Las pantallas cargan en `<= 3 s` sin abortos por timeout de `15 s`; los hilos de AnyIO destinados a Supabase no quedan bloqueados por llamadas salientes a Geclisa.

### CUJ 2: Consulta de agenda en Mis Pacientes con caché de 60 segundos

* **Given**: Un médico autenticado (`pre_id`, ID de prestador médico en Geclisa) con sesión activa en cualquier worker de Railway abre `/mis-pacientes`.
* **When**: Carga el listado del día o vuelve a la pestaña activa (`!document.hidden`) tras el intervalo de refresco.
* **Then**: Si existe caché válida en Redis para `(pre_id, fecha)` (`TTL 60 s`), la respuesta vuelve en `< 100 ms` aplicando los filtros de vista en memoria. Si ejecuta una acción (`en-curso/marcar`, `en-curso/cerrar`, `atendido`, `no-atendido`), la caché del prestador se invalida de inmediato. Si Geclisa satura el mamparo, la API falla rápido (`503`) para mostrar un aviso no bloqueante sin colgar el servidor.

### CUJ 3: Usuario sin permiso de Chat navegando por el CRM

* **Given**: Un médico o técnico sin permiso `chat` navega entre `Mis Pacientes`, `HCE` o `Pizarra Quirúrgica` mientras llegan mensajes de WhatsApp en Línea 1.
* **When**: `Navigation.tsx` termina de cargar permisos y procesa eventos Realtime o el intervalo de 45 s.
* **Then**: El frontend no invoca `/api/conversaciones/metricas` ni genera errores `403`, y respeta `document.hidden` + *debounce* para evitar ráfagas hacia el backend.

--------------------------------------------------------------------------------

## Technical Plan (Architecture)

La arquitectura divide la solución en dos fases desplegables de forma independiente para proteger la estabilidad de producción.

```text
Vercel (iad1) Next.js
  ├─ Navigation.tsx (permission-gated tras loading + debounce 1.5s + document.hidden)
  └─ Pipeline / Pizarra / Mis Pacientes / HCE (apiFetch 15s)
         │
         ▼ HTTPS
Railway (us-east) FastAPI — uvicorn --workers 2 (escalable a 4 tras medir RSS, Hobby 8 GB / 8 vCPU)
  ├── Flujos Core (Pipeline, Chat, Pizarra) ──► Supabase (ca-central-1)
  │     • Pipeline: vista/RPC SQL o paginación acotada (sin truncamiento 1000 filas)
  │     • Pizarra / Turnos: rango de fechas acotado + proyección mínima
  │     • Índices JSONB mensajes (wamid) + FKs
  │
  └── Flujos Geclisa (Mis Pacientes + HCE)
        ├──► Redis Compartido (Railway, timeouts 0.5s, pass-through en RedisError)
        │      • Sesiones Geclisa cifradas (GECLISA_SESSION_SECRET)
        │      • Caché simple /turnos (TTL 60s por pre_id + fecha)
        │      • Caché catálogos (TTL 300s) + stock + circuit breaker global
        └──► Mamparo Geclisa (Bulkhead) ──► Geclisa API
               • Semáforo no bloqueante (blocking=False, máx 3 slots / worker)
               • Timeouts estrictos en lecturas Mis Pacientes: connect=3s, read=7s, 0 reintentos
               • Falla rápida (503) si satura o abre circuito
```

### Fase 1: Estabilización de `main` (rama `perf/estabilizacion-main` → `main`)

1. **Corte de tormenta y `403`s en Frontend:** En `Navigation.tsx`, esperar a que `usePermissions()` finalice la carga de permisos antes de ejecutar métricas, filtrar cada llamada por permiso real (`chat`, `pipeline-quirurgico`, `optica-vortix`), agregar *debounce* de `1500 ms` y guarda `document.hidden` en las suscripciones Realtime.
2. **Eliminación de consultas secuenciales y truncamiento en Backend:** Reemplazar los bucles secuenciales de `presupuestos` en `get_pipeline_quirurgico` por una vista/función RPC SQL (o lectura paginada `.range(...)` acotada a `asesorias` activas) para evitar tanto los 10+ viajes HTTP como el tope de `1000` filas de PostgREST. Acotar rango de fechas por defecto en `/api/turnos-quirofano`.
3. **Índices en Supabase:** Crear índices de expresión sobre `wamid` (`WhatsApp Message ID`) y `whatsapp_message_id` en `mensajes`, indexar las 12 foreign keys faltantes detectadas por el asesor de rendimiento de Supabase (`get_advisors`), y eliminar el índice duplicado en `pedidos_estudios_oftalmo`.
4. **Infraestructura y dependencias:** Agregar `redis>=5.0.0` en `backend/requirements.txt` (opcional al arranque en Fase 1), auditar estado en memoria en flujos Core de `main`, iniciar con `uvicorn --workers 2` (~1.75 GB estimados dentro de 8 GB / 8 vCPU, escalable a 4 tras 24 h de monitoreo de RSS) y migrar Railway de `sfo` a `us-east` (colocado junto a Vercel `iad1` y cerca de Supabase `ca-central-1`, sin restricción de IP fija en Geclisa).

### Fase 2: Integración de `Mis Pacientes` + `HCE` (`feat/mis-pacientes-geclisa-medicos`)

1. **Sincronización de ramas:** Tras validar la Fase 1 y medir la línea base p50/p95 en `main`, mergear `main` dentro de `feat/mis-pacientes-geclisa-medicos`, preservando el aislamiento de WhatsApp Línea 2 y las optimizaciones de Fase 1.
2. **Estado compartido simple en Redis:** Migrar sesiones, cachés de catálogos/stock y el estado del *circuit breaker* desde memoria del proceso a Redis compartido (`socket_timeout=0.5 s`, política `volatile-lru` y degradación *pass-through* ante `RedisError`). Para `/api/mis-pacientes/turnos`, usar caché simple con `TTL 60 s` indexada por `(pre_id, fecha)` (agenda del día sin filtrar, aplicando filtros de vista en Python) e invalidación inmediata en escrituras.
3. **Mamparo no bloqueante (Bulkhead) para Geclisa:** Proteger las llamadas HTTP hoja hacia Geclisa con un semáforo no bloqueante (`acquire(blocking=False)`, máx `3` slots por worker = `6` globales con `--workers 2`), eliminando `ThreadPoolExecutor` anidados que puedan auto-agotarse. Aplicar timeouts `(connect=3.0 s, read=7.0 s)` y `0` reintentos tras timeout de lectura únicamente en lecturas de `mis-pacientes` (preservando timeouts largos de uploads de archivos y escrituras legales), respondiendo `503` inmediato cuando el mamparo esté lleno.

--------------------------------------------------------------------------------

## Alternatives Considered

### Alternative A: Aplicar únicamente los parches de `main` y mergear `Mis Pacientes` sin Redis ni mamparo

* **Pros**: Menor cantidad de archivos modificados en Fase 2; no requiere migrar cachés locales a Redis ni cambiar `ThreadPoolExecutor` en `mis_pacientes_router.py`.
* **Cons**: Deja al backend expuesto a fallos `401` intermitentes entre workers (porque `redis` no está en `requirements.txt`), multiplica las llamadas en frío a Geclisa y permite que 20 médicos saturen el pool de 40 hilos si Geclisa demora `11.7 s`, degradando Pipeline, Chat y Pizarra.
* **Reason for Rejection**: Rejected by author: no protege el invariante de aislamiento ni mantiene p95 `<= 3 s` en Pipeline, Chat y Pizarra bajo 20 médicos concurrentes.

### Alternative B: Aumentar únicamente el timeout de `apiFetch` en el frontend (de 15 s a 30–45 s)

* **Pros**: Cambio de 1 línea en `frontend/src/lib/api.ts`; reduce los abortos visibles cuando hay picos puntuales.
* **Cons**: Oculta el problema de fondo sin reducir la latencia real, incumple el SLA de carga `<= 3 s` y empeora la acumulación de peticiones colgadas en el servidor.
* **Reason for Rejection**: Rejected by author: incumple el criterio de éxito de `<= 3 s` y no resuelve la saturación del pool de hilos.

### Alternative C: Extraer un microservicio separado exclusivo para Geclisa / Mis Pacientes

* **Pros**: Aislamiento físico total a nivel de proceso/contenedor entre Geclisa y el resto del CRM.
* **Cons**: Duplica infraestructura en Railway, pipelines de despliegue, variables de entorno y latencia interna de red entre servicios, agregando complejidad operativa innecesaria para 30 usuarios concurrentes.
* **Reason for Rejection**: Rejected by author: la combinación de múltiples workers Uvicorn + Redis compartido + mamparo no bloqueante mitiga la saturación del pool dentro del presupuesto actual de 8 GB / 8 vCPU sin operar un segundo backend.

--------------------------------------------------------------------------------

## Non-Functional Requirements

* **Performance & Latency**: Cargas iniciales de Pizarra, Pipeline, Mis Pacientes y HCE `<= 3 s` (p95); respuestas cacheadas en Redis `< 100 ms`; timeout saliente en lecturas de `mis-pacientes` acotado a `connect=3.0 s, read=7.0 s` (`0` reintentos tras timeout de lectura); timeouts de Redis `0.5 s`.
* **Memory & Scaling**: Baseline actual de 1 worker ~881 MB RSS; iniciar Fase 1 con `--workers 2` (~1.75 GB estimados dentro de 8 GB / 8 vCPU Hobby), monitorear RSS y p50/p95 por 24 h antes de evaluar `--workers 3` o `--workers 4`. Acotar `httpx.Limits` por worker.
* **Security & Privacy**: Claves Redis de `/turnos` segmentadas por `pre_id` y `fecha` para impedir cruce de agendas entre profesionales; sesiones Geclisa cifradas con `GECLISA_SESSION_SECRET` (Fernet/AES-GCM).
* **Observability**: Registrar métricas estructuradas de latencia p95 por módulo, rechazos `503` del mamparo Geclisa y errores/hits de Redis; ejecutar prueba sintética de 30 pestañas con latencia simulada de Geclisa antes de liberar Fase 2.
* **Rollout & Rollback**: Fase 1 se despliega desde `perf/estabilizacion-main` → `main`; si se observa presión de RAM o anomalía en `us-east`, revertir `--workers` o región sin revertir migraciones de índices.

--------------------------------------------------------------------------------

## Detailed Implementation

### Fase 1: Estabilización de `main` (rama `perf/estabilizacion-main` → `main`)

1. **`frontend/src/components/Navigation.tsx`**
   - **Qué cambia y por qué:** Desestructurar `loading` (`permissionsLoading`) de `usePermissions()` y mover `fetchUnreadMetrics()`, el intervalo de `45 s` y la suscripción Realtime desde el `useEffect(..., [])` hacia un `useEffect` dependiente de `[user, permissionsLoading, isAdmin, canAccess]` (evitando el *closure* obsoleto donde `canAccess` siempre devuelve `false` al montar). Condicionar cada fetch dentro de `fetchUnreadMetrics()` a `canAccess('chat')`, `canAccess('pipeline-quirurgico')` y `canAccess('optica-vortix')` para eliminar los `~2,798` errores `403/hora` y su consumo de hilos en FastAPI. Agregar *debounce* de `1500 ms` y guarda `if (document.hidden) return` en los listeners Realtime de `mensajes`, `conversaciones`, `asesorias_quirurgicas` y `optica_conversaciones`, manteniendo `fetchClinicBranding()` solo en el montaje inicial.

2. **`backend/app/db.py` y `backend/app/main.py`**
   - **Qué cambia y por qué:** En `get_pipeline_quirurgico` (`backend/app/db.py`), reemplazar los bucles secuenciales en lotes de 80 IDs sobre `presupuestos` por una consulta paginada `.range(offset, offset + 999)` (`estado=eq.aprobado`, columnas `id, asesoria_id`), eliminando los 10+ viajes HTTP secuenciales sin sufrir el truncamiento silencioso a `1000` filas de PostgREST y sin requerir una migración adicional de vista/RPC SQL (aplicando también `.range()` en `asesorias_quirurgicas` y `turnos_quirofano`). En `get_turnos_quirofano` (`backend/app/db.py`) y `listar_turnos_quirofano` (`backend/app/main.py`), proyectar `_TURNOS_QUIROFANO_LIST_COLS`, `pacientes(_PACIENTES_RESUMEN_COLS)`, `quirofanos` y `asesorias_quirurgicas`, evitar llamar a `obtener_lios_comerciales()` cuando `necesita_lios` es `False`, y aplicar un rango por defecto (`fecha_desde = hoy - 7 días`, `fecha_hasta = hoy + 30 días`) si el cliente omite fechas.

3. **`supabase/migrations/20261219_perf_indexes_mensajes_y_fks.sql` (nuevo archivo)**
   - **Qué cambia y por qué:** Usar prefijo `20261219_` (posterior a `20261218_mensajes_linea_aislamiento.sql` de `main`) para:
     - Crear índices de expresión en `mensajes ((metadata_json->>'wamid'))` y `mensajes ((metadata_json->>'whatsapp_message_id'))` para acelerar webhooks de WhatsApp.
     - Crear índices sobre las 12 foreign keys sin índice reportadas por `get_advisors`: `consultas_oftalmo_enmiendas(profesional_user_id)`, `hce_estudios_pack_items(estudio_id)`, `hce_notas_internas(anula_nota_id)`, `prescripciones_electronicas(anulado_por_id)`, `prescripciones_electronicas(creado_por_id)`, `prescripciones_electronicas(firmado_por_medico_id)`, `prescripciones_electronicas(prestador_asignado_id)`, `prescripciones_electronicas(prestador_original_id)`, `prescripciones_electronicas(reasignado_por_id)`, `prescripciones_electronicas(reemplaza_a_id)`, `turnos_quirofano(indicaciones_postqx_prescripcion_id)` y `usuarios_perfil(medico_titular_id)`.
     - Eliminar el índice duplicado `DROP INDEX IF EXISTS idx_pedidos_estudios_lote;` conservando `idx_pedidos_estudios_oftalmo_lote_id`.

4. **`backend/requirements.txt`**
   - **Qué cambia y por qué:** Agregar `redis>=5.0.0` para habilitar el cliente Redis ya referenciado en el backend sin romper el arranque si `REDIS_URL` no está presente en Fase 1.

5. **`backend/Dockerfile` y configuración de Railway (operativo)**
   - **Qué cambia y por qué:** Auditar que no exista estado en memoria incompatible con múltiples workers en los flujos Core de `main` y actualizar `CMD` en `backend/Dockerfile` a `uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 2` (escalable a `4` tras 24 h de medición de RSS y p50/p95). En Railway, confirmar que `REDIS_URL` y `GECLISA_SESSION_SECRET` tengan valores no vacíos en producción y migrar el servicio de `sfo` a `us-east`.

6. **`backend/tests/test_pipeline_y_quirofano_perf.py` (nuevo archivo)**
   - **Qué cambia y por qué:** Pruebas unitarias que validen que `get_pipeline_quirurgico` resuelve presupuestos aprobados sin bucles en lotes de 80 y sin truncarse por encima de 1,000 filas, y que `get_turnos_quirofano` / `listar_turnos_quirofano` aplican rango por defecto y omiten `obtener_lios_comerciales()` cuando `lio_propuesto` ya está presente.

### Fase 2: Integración de `feat/mis-pacientes-geclisa-medicos` sobre `main` estabilizado

7. **Sincronización de ramas (`feat/mis-pacientes-geclisa-medicos`)**
   - **Qué cambia y por qué:** Mergear `main` estabilizado dentro de `feat/mis-pacientes-geclisa-medicos`, preservando explícitamente en `Navigation.tsx` (`filter: 'linea=eq.linea_1'`) y en `db.py` (parámetro `linea`) el aislamiento de WhatsApp Línea 2 (`supabase/migrations/20261218_mensajes_linea_aislamiento.sql` y `backend/tests/test_whatsapp_linea2_aislamiento.py`) junto con todas las optimizaciones de Fase 1.

8. **`backend/app/services/geclisa_client.py`**
   - **Qué cambia y por qué:** Centralizar un helper cliente Redis (`socket_connect_timeout=0.5`, `socket_timeout=0.5`, fallback *pass-through* ante `RedisError`) y migrar `_stock_lotes_cache`, `_pe_prestadores_cache`, `_pe_componentes_cache`, `_pe_plantillas_cache`, `_pe_duraciones_cache`, `_pe_frecuencias_cache` y `_circuit_open_until` hacia Redis compartido entre workers. Incorporar un semáforo no bloqueante (`_geclisa_bulkhead = threading.Semaphore(3)`, `acquire(blocking=False)`) envolviendo únicamente las llamadas HTTP hoja de `mis-pacientes` en `_do_request`, lanzando una excepción dedicada (`GeclisaBulkheadFull`) cuando se sature. Acotar timeouts `(connect=3.0, read=7.0)` y `max_attempts=1` (`0` reintentos tras timeout) exclusivamente a lecturas de `mis-pacientes` para no afectar `is_file_upload` (`timeout=(25, 90)`) ni escrituras legales (`timeout=40`).

9. **`backend/app/services/geclisa_auth_service.py`**
   - **Qué cambia y por qué:** Reutilizar el helper Redis compartido, registrar `logger.error` explícito si `REDIS_URL` falta cuando hay múltiples workers, alinear el TTL de sesión en Redis por debajo de la expiración en Geclisa usando `GECLISA_SESSION_SECRET`, y evictar automáticamente la sesión en Redis ante un `401`/`403` upstream de Geclisa.

10. **`backend/app/routers/mis_pacientes_router.py`**
    - **Qué cambia y por qué:** Eliminar los `ThreadPoolExecutor` anidados en `obtener_catalogos` y `obtener_turnos_por_dia` para que no compitan con ni auto-agoten los 3 slots por worker del mamparo. Implementar caché Redis simple (`TTL 60 s`) en `/api/mis-pacientes/turnos` con clave `mp:turnos:{pre_id}:{fecha}` (etiquetando cada turno agregado con `_serv_id` antes de cachear la agenda completa del día y aplicando los filtros `serv_id`, `cons_id`, `ubic_id`, `ocultar_turnos_libres`, `ocultar_atendidos_no_recep` en Python; saltear caché si `solo_sin_diagnostico=True` cuando el payload de Geclisa no incluya indicador diagnóstico) y `TTL 300 s` para `/api/mis-pacientes/catalogos`. En escrituras (`/api/mis-pacientes/en-curso/marcar`, `/en-curso/cerrar`, `/atendido`, `/no-atendido`), invalidar de inmediato con `DEL mp:turnos:{pre_id}:{fecha}` (o `SCAN` + `DEL` sobre `mp:turnos:{pre_id}:*` cuando el endpoint como `/en-curso/cerrar` no reciba `fecha`). Ante `GeclisaBulkheadFull` o *circuit breaker* abierto, responder HTTP `503` inmediato (sin esperar en cola), manteniendo el contrato JSON `List[Dict[str, Any]]` en respuestas `200`.

11. **`frontend/src/lib/misPacientesApi.ts` y `frontend/src/app/mis-pacientes/page.tsx`**
    - **Qué cambia y por qué:** En `misPacientesApi.ts`, propagar un error tipado ante HTTP `503` por saturación de Geclisa sin reintentar ciegamente. En `mis-pacientes/page.tsx`, agregar la guarda `if (document.hidden) return` al `setInterval` de refresco (`loadTurnos(true)`) y alinear su período a `60000 ms` (acorde al `TTL 60 s`), mostrando un banner amarillo no bloqueante cuando Geclisa responda `503`.

12. **`backend/tests/test_mis_pacientes.py`**
    - **Qué cambia y por qué:** Agregar casos para hit/miss de caché `TTL 60 s` en `GET /api/mis-pacientes/turnos`, filtrado en Python sobre la agenda cacheada, invalidación completa por `pre_id` en `/en-curso/cerrar` y `/atendido`, y respuesta `503` inmediata cuando `_geclisa_bulkhead.acquire(blocking=False)` devuelve `False`.
