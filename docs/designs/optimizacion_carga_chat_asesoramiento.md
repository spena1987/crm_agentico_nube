# Optimización de Carga y Experiencia del Chat de Asesoramiento (`/chat`)

*   **Author:** spena1987
*   **Status:** Proposed
*   **Date:** 2026-12-10

--------------------------------------------------------------------------------

## Overview

Este documento define el diseño para reducir la demora de carga del módulo de Chat WhatsApp (`/chat`) en el CRM de Centrovisión, manteniendo la entrega en tiempo real de mensajes entrantes y asignaciones de casos entre asesoras. El alcance combina persistencia perezosa del estado del chat en el cliente entre navegaciones internas, paginación y proyección de consultas hacia Supabase, y sincronización incremental ante reconexiones o hibernación de pestañas.

## The Problem

Hoy las asesoras experimentan una espera de aproximadamente 7 segundos al abrir `/chat` por primera vez y cada vez que regresan al chat luego de consultar otros módulos del CRM (por ejemplo, Pacientes o Pipeline Quirúrgico) dentro de la misma pestaña del navegador. Esa demora impacta directamente en el tiempo de respuesta hacia el paciente.

El análisis del código actual muestra cuatro causas principales:

1.  **Pérdida de estado al navegar entre rutas:** `ChatInbox` se monta como página hija de `AppLayoutWrapper`. Al navegar a otro módulo del CRM, Next.js desmonta el componente y descarta las conversaciones cargadas, la caché en memoria de mensajes y el hilo seleccionado, forzando una recarga completa al volver.
2.  **Carga inicial sobredimensionada y duplicada:** al montar, `ChatInbox` dispara la carga de conversaciones dos veces (antes y después de resolver `currentUserId`) y solicita hasta 1.000 conversaciones activas, 100 cerradas y métricas globales en llamadas `no-store`.
3.  **Historial completo y polling redundante:** al abrir una conversación, se descargan todos sus mensajes históricos sin límite de ventana, y un temporizador cada 15 segundos vuelve a consultar el historial completo a pesar de existir una suscripción Realtime.
4.  **Consultas secuenciales en backend:** `obtener_conversaciones` realiza múltiples consultas secuenciales a Supabase (`conversaciones` con `pacientes(*)`, `usuarios_perfil` y lotes de `patient_conversations`, tabla que almacena la ventana de 24h de Meta por paciente). Redis en Railway (`worker.py`) hoy se utiliza únicamente para deduplicar webhooks entrantes (`EventDeduplicator`).

### Glosario Breve del Dominio

*   **`geclisa_ficha_id` / `nro_hc`:** identificadores del paciente y su historia clínica en el sistema hospitalario Geclisa.
*   **`patient_conversations`:** tabla que registra el estado de la ventana oficial de 24 horas de Meta WhatsApp por paciente; se consulta en lotes por `paciente_id`.
*   **Ficha 360° / Ficha rápida:** panel lateral de resumen clínico del paciente dentro del chat (`ChatPatientSidebar`).
*   **Óptica Vortix:** módulo comercial separado del chat quirúrgico principal.

## Goals

*   **Reingreso inmediato en la misma pestaña:** reducir el tiempo percibido al volver a `/chat` desde otro módulo del CRM a menos de 150 ms, conservando la conversación seleccionada, filtros, scroll y borradores escritos.
*   **Carga inicial en frío rápida:** reducir la carga inicial de `/chat` desde ~7 segundos a menos de 1.5 segundos, cargando las primeras 100 conversaciones activas y las últimas 20 cerradas.
*   **Tiempo real sin degradación:** garantizar que los mensajes nuevos de pacientes y los cambios de asignación (`tomar`, `derivar`, `finalizar`) se reflejen en menos de 1 segundo sin depender de TTLs de caché con datos desactualizados.
*   **Acceso completo bajo demanda:** permitir cargar mensajes anteriores al subir en un hilo (paginación desde los últimos 50), paginar activas adicionales si superan 100, y buscar conversaciones cerradas antiguas en el servidor.

## Non-Goals

*   Reemplazar Supabase Realtime por un servidor WebSocket propio en Railway.
*   Agregar una capa Redis cache-aside sobre `/api/conversaciones`, `/metricas` u `/operadores-activos` en esta entrega (se mantiene Redis en `worker.py` para deduplicación de webhooks; ver *Future Improvements* para criterios de activación si hiciera falta).
*   Migrar mensajes históricos fuera de Supabase o alterar el esquema de mensajería de Meta Cloud API.
*   Rediseñar la interfaz visual de la Ficha 360° o modificar en esta etapa el chat separado de Óptica Vortix.

## Open Questions

*   Ninguna abierta en este diseño: el límite inicial de cerradas queda fijado en `20`, el de activas en `100` con paginación incremental, y Redis cache-aside queda diferido fuera de esta entrega.

## Critical User Journeys (CUJs)

### CUJ 1: Navegar entre módulos del CRM y volver al Chat en la misma pestaña

*   **Given**: La asesora abrió `/chat` al menos una vez en su sesión, tiene filtros aplicados, una conversación seleccionada y un borrador escrito sin enviar, y navega a `/pacientes` o `/pipeline-quirurgico`.
*   **When**: La asesora regresa a `/chat` en la misma pestaña del navegador, mientras llegaron mensajes nuevos u otra asesora tomó un caso.
*   **Then**: El chat se muestra en menos de 150 ms con el último estado actualizado por la suscripción Realtime continua, preservando su filtro, posición y borrador sin mostrar pantallas de carga bloqueantes.

### CUJ 2: Carga inicial en frío y lectura de conversaciones extensas

*   **Given**: La asesora inicia sesión y abre `/chat` por primera vez en el día.
*   **When**: Se carga la bandeja y selecciona un paciente con cientos de mensajes históricos.
*   **Then**: La bandeja muestra las primeras 100 conversaciones activas y las últimas 20 cerradas en menos de 1.5 segundos, y el hilo seleccionado abre inmediatamente los últimos 50 mensajes con opción de cargar mensajes anteriores al hacer scroll hacia arriba.

### CUJ 3: Búsqueda de una conversación cerrada antigua

*   **Given**: La bandeja inicial solo cargó las últimas 20 conversaciones cerradas.
*   **When**: La asesora busca por nombre, DNI o teléfono a un paciente cuya conversación se cerró hace semanas.
*   **Then**: El buscador consulta al servidor (`?q=`) tras 300 ms de debounce y muestra la coincidencia sin haber descargado las ~900+ conversaciones cerradas al inicio ni alterar la bandeja activa en memoria.

### CUJ 4: Asignación concurrente entre dos asesoras

*   **Given**: Dos asesoras mantienen abierta la bandeja de `/chat` (o una de ellas está trabajando en otro módulo tras haber abierto `/chat`).
*   **When**: La Asesora A ejecuta `tomar`, `derivar` o `finalizar` sobre una conversación sin asignar.
*   **Then**: La Asesora B ve reflejado el cambio de asignación o estado en menos de 1 segundo vía Realtime y se actualizan los contadores locales de su bandeja sin recargar la página.

--------------------------------------------------------------------------------

## Technical Plan (Architecture)

La arquitectura se organiza en dos capas coordinadas (cliente persistente con activación perezosa + backend paginado y paralelizado) para eliminar los ~7 segundos de espera sin comprometer la consistencia en tiempo real:

### 1. Persistencia Perezosa y Realtime en el Shell Autenticado (`AppLayoutWrapper` + `ChatInboxContext`)

*   **Activación perezosa (Lazy Bootstrap):** `ChatInboxProvider` se monta dentro de `AppLayoutWrapper.tsx` solo cuando existe sesión autenticada válida, pero inicia en estado inactivo (sin peticiones HTTP ni WebSockets abiertos para usuarios que solo visitan `/pacientes` o `/pipeline-quirurgico`). Recién la primera vez que el usuario ingresa a `/chat` en la sesión se ejecutan el bootstrap único y la suscripción Realtime, manteniéndose vivos al navegar hacia otros módulos y volver.
*   **Qué vive en el Provider:**
    *   Lista de conversaciones (`conversaciones`), lista de operadores (`operadores`) y métricas (`metricasGlobales`, actualizadas inicialmente desde el servidor y ajustadas localmente ante eventos Realtime de asignación/lectura, más refresco en sincronización incremental).
    *   Caché LRU de mensajes por conversación (`messagesCache`), acotada a un máximo de 20 conversaciones abiertas y hasta 200 mensajes retenidos por hilo.
    *   Estado de UI de trabajo: `selectedConvId`, pestaña activa, filtros, `draftsByConv` (borradores por `conversacion_id`) y un estado separado `searchResults` para búsquedas server-side (`?q=`) sin contaminar `conversaciones`.
    *   Canal único `chat-inbox-realtime` de Supabase Realtime escuchando `INSERT`/`UPDATE` sobre `conversaciones` y `mensajes`.
*   **Seguridad RLS, JWT y ciclo de vida de sesión:**
    *   `chat-inbox-realtime` opera con el cliente Supabase autenticado del navegador (sujeto a las políticas RLS vigentes de Postgres para operadores del CRM).
    *   Se suscribe a `supabase.auth.onAuthStateChange`: ante `TOKEN_REFRESHED` actualiza el token de Realtime (`supabase.realtime.setAuth(session.access_token)`); ante `SIGNED_OUT`, cambio de `user.id` o logout en otra pestaña ejecuta `supabase.removeChannel(channel)` y limpia de inmediato toda la memoria del contexto.
*   **Sincronización incremental resiliente (`since` + `visibilitychange`):**
    *   Se monitorea el estado del canal Realtime (`SUBSCRIBED` vs `CHANNEL_ERROR`/`TIMED_OUT`). Mientras está `SUBSCRIBED`, se desactiva el polling fijo de 15 segundos de historial completo.
    *   Se dispara sincronización incremental (`GET /api/conversaciones?since=<lastSyncAt>`) en dos casos: (a) cuando Realtime reconecta tras error, o (b) al evento `visibilitychange` (`document.visibilityState === 'visible'`) siempre que hayan transcurrido más de 15 segundos desde el último evento Realtime o sync (cubriendo pestañas hibernadas por el navegador).
    *   **Reglas de fusión y deduplicación:** al fusionar eventos Realtime o resultados de `since`, se deduplica por `id` y `whatsapp_message_id` (reemplazando mensajes optimistas `temp_*`), se preserva `unread_count = 0` para `selectedConvId`, y si una conversación presente en `messagesCache` avanzó su `ultimo_mensaje_at` respecto al último mensaje cacheado en ese hilo, se marca el hilo como desactualizado para recargar su cola (`limit=50`) al abrirlo.

### 2. Optimización de Consultas, Paginación y Búsqueda Server-Side (`db.py` + `main.py` + `ChatInbox.tsx`)

*   **Eliminación de doble carga inicial:** Unificar el arranque en `ChatInboxContext` para que el bootstrap inicial no se dispare dos veces al resolverse `currentUserId`.
*   **Carga inicial acotada en activas y cerradas:**
    *   Activas: `incluir_archivadas=false&limit=100&offset=0`, con carga incremental ("Cargar más activas") si existen más de 100 conversaciones abiertas.
    *   Cerradas: `solo_archivadas=true&limit=20&offset=0` (bajando de `100` a `20`), manteniendo `cargarMasArchivadas` para paginación manual.
*   **Búsqueda server-side (`GET /api/conversaciones?q=...`):**
    *   Cuando la asesora escribe en el buscador dentro de cerradas (mínimo 2 caracteres, debounce 300 ms), se consulta siempre al servidor (`?q=<termino>&solo_archivadas=true&limit=30`), sin condicionarlo a "cero coincidencias locales" para no ocultar pacientes históricos con nombres frecuentes.
    *   En `obtener_conversaciones`, cuando `q` está presente, primero se consultan hasta 50 `paciente_id` coincidentes en `pacientes` (`nombre`, `dni`, `telefono` con `ilike`) y luego se filtran las `conversaciones` con `.in_("paciente_id", ids)`.
*   **Paginación de mensajes ("Tail-First" con cursor compuesto):**
    *   `GET /api/conversaciones/{conversacion_id}/mensajes` acepta `limit` (por defecto `50`), `before` (`created_at` ISO-8601 UTC), `before_id` (`uuid` de desempate) y `paginated: bool = False`.
    *   Cuando `paginated=true`, retorna `{"items": [...], "has_more": bool, "next_cursor": {"created_at": str, "id": str} | null}`. Cuando `paginated=false`, mantiene `List[Dict]` para compatibilidad con consumidores existentes.
    *   En `obtener_mensajes_conversacion`, la consulta ordena en `DESC` por `(created_at, id)`, solicita `limit + 1` filas para calcular `has_more` con exactitud, recorta a `limit` e invierte en Python a orden cronológico ascendente (`ASC`). El cursor compuesto `(before, before_id)` evita omisiones o duplicados ante mensajes con igual `created_at`.
*   **Paralelización y proyección en `obtener_conversaciones` (`backend/app/db.py`):**
    *   Reemplazar `pacientes(*)` por proyección explícita que preserve los campos usados en tarjeta, filtro y vista rápida existente (`id, nombre, telefono, telefono_fijo, dni, nro_hc, geclisa_ficha_id, obra_social, plan_cobertura, etapa_clinica`), sin modificar la UI de la Ficha 360°.
    *   En endpoints síncronos (`def`) de FastAPI, ejecutar en paralelo con `ThreadPoolExecutor(max_workers=2)` las consultas independientes de enriquecimiento (`usuarios_perfil` y lotes de `patient_conversations`) en lugar de secuencialmente.

### Diagrama de Flujo de Datos

```text
+------------------------------------------------------------------------+
| Browser (Next.js AppLayoutWrapper - Sesion Autenticada)                |
|                                                                        |
|  +------------------------------------------------------------------+  |
|  | ChatInboxProvider (Lazy al entrar a /chat; persiste entre rutas) |  |
|  | - conversaciones[], operadores, metricasGlobales, searchResults  |  |
|  | - messagesCache (LRU 20 hilos, max 200 msgs/hilo), draftsByConv  |  |
|  | - Canal Supabase Realtime (RLS + JWT refresh + removeChannel)    |  |
|  +------+------------------------------------+----------------------+  |
|         | Navega a /chat (<150ms)            | HTTP Paginado / ?q= / ?since=
|         v                                    v                         |
|  [ChatInbox UI]                      [FastAPI Backend Railway]         |
+---------+------------------------------------+-------------------------+
          | WebSocket Realtime                 | Queries proyectadas
          | (< 1s mensajes y asignaciones)     | y ThreadPoolExecutor
          v                                    v
+------------------------------------------------------------------------+
| Supabase (Postgres + PostgREST + Realtime + Auth RLS)                  |
| - conversaciones / mensajes / pacientes / usuarios_perfil / patient_c. |
+------------------------------------------------------------------------+
```

--------------------------------------------------------------------------------

## Alternatives Considered

### Alternative A: Cachear toda la bandeja y métricas en Redis con TTL sin cambiar el montaje del frontend

*   **Pros**: Cambios acotados únicamente al backend en Railway; reduce consultas directas repetidas a Supabase cuando el caché está caliente.
*   **Cons**: Cada vez que la asesora navega a otro módulo del CRM y vuelve a `/chat`, `ChatInbox.tsx` igual se desmonta, pierde el estado local y vuelve a disparar las llamadas HTTP y el re-render completo de la UI. Además, introducir caché Redis sobre listas o contadores altamente mutables agrega complejidad de invalidación y riesgo de desincronización frente al tiempo real `< 1s`.
*   **Reason for Rejection**: Rejected by author: no elimina el costo de desmontaje/recarga en la misma pestaña, compromete el requisito de mensajes nuevos y asignaciones en tiempo real, y no es necesario una vez que `ChatInboxContext` retiene el estado en sesión.

### Alternative B: Mantener el polling fijo cada 15 segundos de todo el historial de mensajes

*   **Pros**: Funciona como respaldo simple ante caídas silenciosas de WebSockets sin lógica de monitoreo de estado del canal Realtime.
*   **Cons**: Multiplica la carga de lectura sobre Railway y Supabase descargando historiales completos repetidamente cuando Supabase Realtime ya entregó los eventos, penalizando la latencia general en horas pico.
*   **Reason for Rejection**: Rejected by author: reemplazado por monitoreo del estado de Supabase Realtime (`SUBSCRIBED` vs. error) más sincronización incremental (`?since=`) ante reconexión o regreso de foco tras > 15s de inactividad.

### Alternative C: Cargar siempre 1.000 conversaciones activas y 100 cerradas en el arranque inicial

*   **Pros**: Permite filtrar y buscar cualquier conversación reciente en memoria del navegador sin llamadas adicionales al backend.
*   **Cons**: Aumenta el tamaño del payload JSON, el tiempo de serialización en `obtener_conversaciones` y la cantidad de lotes secuenciales sobre `patient_conversations`, contribuyendo directamente a la demora inicial de ~7 segundos.
*   **Reason for Rejection**: Rejected by author: las asesoras solo necesitan hasta 100 activas (con carga adicional bajo demanda) y las últimas 20 cerradas al abrir el chat, resolviendo búsquedas históricas mediante búsqueda server-side (`?q=`).

--------------------------------------------------------------------------------

## Non-Functional Requirements

*   **Performance & Latency**: Reingreso a `/chat` dentro de la misma pestaña `< 150 ms`; carga inicial en frío `< 1.5 s`; eventos Realtime de mensajes y asignaciones visibles en `< 1 s`.
*   **Security & Privacy**: `ChatInboxProvider` solo se inicializa con sesión autenticada, respeta RLS vía JWT actualizado en Realtime, ejecuta `removeChannel` y limpia toda la memoria (conversaciones, mensajes, borradores) de inmediato ante `SIGNED_OUT` o cambio de `user.id`.
*   **Rollout & Rollback**: El endpoint `GET /api/conversaciones/{id}/mensajes` conserva el formato `List[Dict]` cuando `paginated=false`, permitiendo desplegar backend y frontend sin ventana de incompatibilidad.

--------------------------------------------------------------------------------

### Future Improvements

*   **RPC SQL consolidada en Postgres:** Si tras proyectar columnas y paralelizar con `ThreadPoolExecutor` la consulta `obtener_conversaciones` supera ~500 ms bajo carga, consolidar `conversaciones + pacientes + usuarios_perfil + patient_conversations` en una función RPC única en Supabase para eliminar los round-trips restantes.
*   **Redis cache-aside selectivo:** Si tras desplegar estas optimizaciones `/api/conversaciones/operadores-activos` o `/api/conversaciones/metricas` superan ~100 ms p95, evaluar caché en Redis con clientes separados síncrono (`redis.Redis`) / asíncrono (`redis.asyncio`), timeouts de 50–100 ms, `scan_iter` (nunca `KEYS`), clave por `usuario_id` e invalidación en todas las mutaciones de estado/lectura/envío.

--------------------------------------------------------------------------------

## Detailed Implementation Plan

### Target Files to Create/Modify

#### 1. `backend/app/db.py` (Modify)

*   **Type / Scope**: Python Data Access Layer (síncrono)
*   **Proposed Changes**:
    *   En `obtener_conversaciones`: reemplazar `pacientes(*)` por proyección explícita (`id, nombre, telefono, telefono_fijo, dni, nro_hc, geclisa_ficha_id, obra_social, plan_cobertura, etapa_clinica`), agregar parámetros opcionales `q: Optional[str] = None` (resolviendo primero `paciente_id`s coincidentes en `pacientes` con `limit=50`) y `since: Optional[str] = None` (filtrando `updated_at > since`), y paralelizar con `ThreadPoolExecutor(max_workers=2)` las consultas de `usuarios_perfil` y lotes de `patient_conversations`.
    *   En `obtener_mensajes_conversacion`: agregar `limit: Optional[int] = None`, `before: Optional[str] = None`, `before_id: Optional[str] = None` y `paginated: bool = False`. Cuando `paginated=True` (o `limit` presente), consultar en orden `DESC` por `(created_at, id)` pidiendo `limit + 1` filas para calcular `has_more`, invertir en memoria a orden `ASC` y devolver `{"items": [...], "has_more": bool, "next_cursor": {"created_at": str, "id": str} | None}`.

#### 2. `backend/app/main.py` (Modify)

*   **Type / Scope**: FastAPI Endpoints (síncronos `def`)
*   **Proposed Changes**:
    *   `GET /api/conversaciones`: aceptar `q: Optional[str] = None` y `since: Optional[str] = None` y reenviarlos a `obtener_conversaciones`.
    *   `GET /api/conversaciones/{conversacion_id}/mensajes`: aceptar `limit: int = 50`, `before: Optional[str] = None`, `before_id: Optional[str] = None` y `paginated: bool = False`.

#### 3. `backend/tests/test_conversaciones_paginacion.py` (Create)

*   **Type / Scope**: Unit Tests (`pytest`)
*   **Proposed Changes**: Validar paginación "Tail-First" en `obtener_mensajes_conversacion` (`DESC` con `limit + 1` invertido a `ASC`, `has_more`, cursor compuesto `(before, before_id)` ante timestamps idénticos y compatibilidad `paginated=False`), filtrado `q` sobre `pacientes` y filtro incremental `since` en `obtener_conversaciones`.

#### 4. `frontend/src/context/ChatInboxContext.tsx` (Create)

*   **Type / Scope**: React Context Provider + Realtime Store
*   **Proposed Changes**:
    *   Exportar `ChatInboxProvider` y `useChatInbox()` con estado (`conversaciones`, `metricasGlobales`, `operadores`, `selectedConvId`, `activeTab`, `searchResults`, `draftsByConv`, `messagesCache` LRU máx. 20 hilos / 200 msgs por hilo, `hasMoreActivas`, `hasMoreArchivadas`, `realtimeStatus`) y acciones (`ensureInitialized`, `syncIncremental`, `loadOlderMessages`, `setDraft`, `clearSearch`).
    *   Activación perezosa: `ensureInitialized()` dispara bootstrap único + suscripción `chat-inbox-realtime` al entrar por primera vez a `/chat`.
    *   Manejar `onAuthStateChange` (`TOKEN_REFRESHED` actualiza token Realtime; `SIGNED_OUT` o cambio de `user.id` ejecuta `removeChannel` y resetea estado), `visibilitychange` (> 15s desde último evento/sync o canal caído) y reglas de deduplicación (`id` / `whatsapp_message_id` / reemplazo de `temp_*`, preservación de `unread_count = 0` en `selectedConvId` y marcado de hilos stale en `messagesCache`).

#### 5. `frontend/src/components/AppLayoutWrapper.tsx` (Modify)

*   **Type / Scope**: Next.js Authenticated Layout Shell
*   **Proposed Changes**: Envolver `{children}` con `<ChatInboxProvider>` cuando el usuario esté autenticado para que el estado del inbox y el canal Realtime sobrevivan al navegar entre `/chat` y los demás módulos del CRM.

#### 6. `frontend/src/components/ChatInbox.tsx` (Modify)

*   **Type / Scope**: React Inbox UI Component
*   **Proposed Changes**:
    *   Consumir estado, acciones, borradores y caché de mensajes desde `useChatInbox()` invocando `ensureInitialized()` al montar `/chat`.
    *   Eliminar el doble disparo inicial de `fetchConversaciones` entre los efectos de montaje y `currentUserId`.
    *   Fijar `limit=100` inicial para activas (con carga adicional bajo demanda) y reducir `archivedLimitRef` inicial de `100` a `20`.
    *   Disparar búsqueda server-side (`?q=`) con debounce de 300 ms siempre que se busque en cerradas (sin restringir a cero coincidencias locales), mostrando `searchResults` en estado separado.
    *   Consumir `paginated=true&limit=50` en mensajes, integrar carga hacia arriba con cursor `(before, before_id)` y eliminar el polling fijo de 15s cuando Realtime esté `SUBSCRIBED`.

### Verification Plan

*   **Compilation & Type Check**:
    *   Backend: `python -m py_compile backend/app/db.py backend/app/main.py backend/tests/test_conversaciones_paginacion.py`
    *   Frontend: `cd frontend; npx tsc --noEmit; npm run build` (en PowerShell / shell equivalente)
*   **Unit Tests**: `python -m pytest backend/tests/test_conversaciones_paginacion.py backend/tests/test_whatsapp_cloud.py -v`
*   **E2E / Integration Checks (Navegador / DevTools)**:
    *   Carga en frío de `/chat` `< 1.5 s` (activas `<= 100`, cerradas `<= 20`, mensajes `<= 50`).
    *   Reingreso desde `/pacientes` a `/chat` `< 150 ms` preservando filtro, scroll y borrador.
    *   Recepción de mensaje entrante y cambio de asignación (`tomar`/`derivar`) vía Realtime `< 1 s`.
    *   Recuperación tras simular hibernación/pérdida de foco (`visibilitychange` > 15s) y limpieza completa de canal/memoria al ejecutar logout (`SIGNED_OUT`).

--------------------------------------------------------------------------------

*Drafted with EGM*
