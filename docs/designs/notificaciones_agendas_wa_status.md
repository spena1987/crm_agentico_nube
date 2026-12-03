# Seguimiento de Estados WhatsApp y Reenvío en Notificación de Agendas a Prestadores

*   **Author:** malko
*   **Status:** Approved
*   **Date:** 2026-12-01

--------------------------------------------------------------------------------

## Overview

Este documento especifica el seguimiento de entrega y lectura de WhatsApp (`sent`, `delivered`, `read`, `failed`) para las notificaciones de agendas quirúrgicas enviadas a médicos prestadores (`backend/app/db.py`, `backend/app/services/whatsapp_cloud/worker.py`, `backend/app/services/notificacion_prestadores_service.py`, `backend/app/routers/notificaciones_prestadores_router.py` y `frontend/src/components/quirofano/ModalEnvioAgendasPrestadores.tsx`). El objetivo es evitar puntos ciegos cuando un envío falla de forma asíncrona en Meta, mostrar el estado real de WhatsApp por cada médico dentro del popup, permitir el reenvío automático de fallidos y habilitar el reenvío individual por prestador.

## The Problem

En el flujo actual, un médico puede no recibir su agenda quirúrgica por WhatsApp sin que el personal de quirófano tenga visibilidad en el sistema:

1. **Webhooks desconectados de `notificaciones_prestadores_logs`**: `NotificacionPrestadoresService.despachar_agendas_fecha` guarda `meta_wamid` y `"estado": "ENVIADO"` al momento en que Meta acepta la solicitud en cola, pero `handle_status_update()` (`worker.py`) únicamente actualiza `whatsapp_messages` y `public.mensajes`, ignorando `notificaciones_prestadores_logs`.
2. **Falsos positivos ante fallos asíncronos de Meta**: Si Meta rechaza posteriormente la entrega (webhook `failed` por número sin WhatsApp, error `131026`/`131047`, etc.), `notificaciones_prestadores_logs` permanece en `"ENVIADO"` y `verificar_envio_previo_prestador()` bloquea reintentos automáticos salvo que se fuerce manualmente.
3. **Borrado destructivo de historial y desfase `fecha_corte` vs `fecha_cirugia`**: `registrar_log_notificacion_prestador()` (`db.py`) ejecuta `DELETE + INSERT` por `(fecha_cirugia, fecha_corte, prestador_id)`, destruyendo trazabilidad ante reintentos; además, `verificar_envio_previo_prestador()` filtra por `fecha_corte = hoy`, omitiendo envíos realizados en días previos (ej. cron del viernes para cirugías del martes).
4. **Popup limitado al diagnóstico pre-vuelo**: `ModalEnvioAgendasPrestadores.tsx` solo muestra `"✓ Listo"` (teléfono cargado), sin reflejar si el mensaje fue enviado, entregado, leído o falló, ni refrescar automáticamente tras despachar en segundo plano, ni ofrecer reenvío individual.

## Goals

*   **Trazabilidad completa de estados WhatsApp**: Agregar `wa_status`, timestamps (`wa_sent_at`, `wa_delivered_at`, `wa_read_at`, `wa_failed_at`) y detalle de error (`wa_error_code`, `wa_error_message`) en `notificaciones_prestadores_logs` con índice único parcial en `meta_wamid`.
*   **Sincronización monotónica desde webhooks de Meta**: Actualizar `handle_status_update()` (`worker.py`) para sincronizar `sent < delivered < read` sin retrocesos por webhooks fuera de orden y sin sobrescribir `failed` (`ERROR_META`) con un `sent` tardío.
*   **Logs append-only y consulta por `fecha_cirugia`**: Eliminar el `DELETE` destructivo en `registrar_log_notificacion_prestador()` y evaluar el último log por `(fecha_cirugia, prestador_id / prestador_nombre)` tanto en `destinatarios-status` como en `verificar_envio_previo_prestador()`.
*   **Reenvío automático de fallidos y reenvío individual**: Permitir que cualquier intento en estado `ERROR_META` / `wa_status == 'failed'` vuelva a enviarse automáticamente en el despacho general sin requerir `forzar_reenvio`, y agregar reenvío individual por médico desde el popup.
*   **Visibilidad y polling silencioso en el modal**: Mostrar badges de estado WhatsApp por médico en `ModalEnvioAgendasPrestadores.tsx` (separados del diagnóstico de contacto) y refrescar silenciosamente cada `4–5s` (acotado a `90s` y detenido al llegar a estado terminal).

## Non-Goals

*   Descarga individual de PDF por médico o canales alternativos (email/SMS) desde el popup cuando falla WhatsApp.
*   Modificaciones en el módulo de Óptica Vortix o encuestas de satisfacción.
*   Migración de datos históricos previos de `notificaciones_prestadores_logs` que no recibieron actualización de webhook.

## Critical User Journeys (CUJs)

### CUJ 1: Seguimiento en vivo de envío, entrega, lectura y fallo en el popup

*   **Given**: El operador abre `ModalEnvioAgendasPrestadores.tsx` para una `fecha_cirugia` con 8 médicos listos y pulsa `"Enviar Agendas"`.
*   **When**: El backend despacha los mensajes (`202 Accepted`) y Meta envía webhooks `sent`, `delivered`, `read` para 7 médicos y `failed` (código `131026`) para 1 médico.
*   **Then**: El popup realiza `silentRefresh` sin parpadear la lista, actualiza los 7 médicos a `Enviado ✓` → `Entregado ✓✓` → `Leído ✓✓ azul` (con hora), marca al médico fallido como `Fallido ⚠` mostrando el detalle del error de Meta, y detiene el polling automáticamente cuando todos alcanzan estado terminal.

### CUJ 2: Reenvío automático de fallidos y reenvío individual por médico

*   **Given**: Para `fecha_cirugia = 2026-12-01`, 7 médicos tienen `estado = 'ENVIADO'` (`wa_status = 'delivered'` o `'read'` desde un corte anterior) y 1 médico tiene `estado = 'ERROR_META'` (`wa_status = 'failed'`).
*   **When**: El operador corrige el teléfono del médico fallido y pulsa `"Enviar Agendas"` (sin marcar `"Forzar reenvío"`), o pulsa el botón de reenvío individual en la fila de ese médico.
*   **Then**: El sistema omite a los 7 médicos ya notificados exitosamente, reenvía únicamente al médico fallido (o al médico seleccionado en el reenvío individual) y registra un nuevo intento append-only en `notificaciones_prestadores_logs`.

## Technical Plan (Architecture)

```text
1. Despacho (Cron / Modal Masivo / Reenvío Individual)
   ModalEnvioAgendasPrestadores.tsx
     ├── POST /api/turnos-quirofano/notificaciones-prestadores/despachar
     │     { fecha_cirugia, forzar_reenvio, asincrono, prestador_key? }
     ▼
   NotificacionPrestadoresService.despachar_agendas_fecha()
     ├── verificar_envio_previo_prestador(fecha_cirugia, prestador_id, prestador_nombre)
     │     └── Omite solo si último log tiene estado == 'ENVIADO' AND wa_status != 'failed'
     ├── wa_client.send_template(...)  [try / finally: await wa_client.close()]
     └── registrar_log_notificacion_prestador() [INSERT append-only, sin DELETE]
           └── estado='ENVIADO', wa_status='sent', meta_wamid=...

2. Webhooks de Meta (sent / delivered / read / failed)
   Meta Cloud API ──► worker.py: handle_status_update(status_dict, phone_number_id)
     ├── Allowlist fail-closed: if not clean_phone_id or clean_phone_id not in allowlist: return
     └── actualizar_estado_wa_log_prestador(meta_wamid, status_name, dt_event, err_code, err_msg)
           ├── Monotónico en SQL/RPC o DB: sent(1) < delivered(2) < read(3)
           ├── Nunca sobreescribe estado='ERROR_META' / wa_status='failed' con sent tardío
           └── Si status == 'failed': wa_status='failed', estado='ERROR_META', wa_failed_at, error

3. Consulta y Refresco en Popup
   ModalEnvioAgendasPrestadores.tsx
     ├── GET /api/turnos-quirofano/notificaciones-prestadores/destinatarios-status?fecha=YYYY-MM-DD
     │     └── Join en memoria con último log por (fecha_cirugia, prestador_id / prestador_nombre)
     └── silentRefresh cada 5s tras despachar (máx 90s, pausado si document.hidden,
         detenido cuando todos los enviados alcanzan delivered/read/failed)
```

### 1. Migración de Base de Datos (`supabase/migrations/`)

Agregar sobre `public.notificaciones_prestadores_logs`:
*   `wa_status TEXT` (`'sent' | 'delivered' | 'read' | 'failed'`, nullable para logs previos).
*   `wa_sent_at TIMESTAMPTZ`, `wa_delivered_at TIMESTAMPTZ`, `wa_read_at TIMESTAMPTZ`, `wa_failed_at TIMESTAMPTZ`.
*   `wa_error_code TEXT`, `wa_error_message TEXT`.
*   `plantilla_usada TEXT`.
*   Índice único parcial `CREATE UNIQUE INDEX IF NOT EXISTS idx_notif_prest_logs_wamid ON public.notificaciones_prestadores_logs (meta_wamid) WHERE meta_wamid IS NOT NULL;`.
*   Índice compuesto `CREATE INDEX IF NOT EXISTS idx_notif_prest_logs_fecha_created ON public.notificaciones_prestadores_logs (fecha_cirugia, created_at DESC);`.
*   Función RPC `actualizar_wa_status_notificacion_prestador(p_wamid TEXT, p_status TEXT, p_event_at TIMESTAMPTZ, p_error_code TEXT, p_error_message TEXT)` para garantizar atomicidad y progresión monotónica (`sent < delivered < read`) sin carreras TOCTOU ni regresiones por webhooks fuera de orden, manteniendo el registro independiente de cada timestamp (`wa_sent_at`, `wa_delivered_at`, `wa_read_at`) y marcando `estado = 'ERROR_META'` cuando `p_status = 'failed'`.

### 2. Capa de Datos (`backend/app/db.py`)

*   **`registrar_log_notificacion_prestador(datos)`**: Eliminar el `.delete()` previo para convertir la tabla en historial append-only de intentos.
*   **`obtener_ultimos_logs_por_fecha_cirugia(fecha_cirugia)`**: Consultar todos los logs de esa `fecha_cirugia` ordenados por `created_at DESC` y devolver un mapa indexado por `prestador_id` (y fallback normalizado por `prestador_nombre` cuando `prestador_id` sea nulo) conservando únicamente el intento más reciente de cada prestador.
*   **`verificar_envio_previo_prestador(fecha_cirugia, prestador_id, prestador_nombre)`**: Evaluar contra el último log de `fecha_cirugia` (sin filtrar por `fecha_corte == hoy`). Retorna `True` únicamente si `estado == "ENVIADO"` y `wa_status != "failed"`.
*   **`actualizar_estado_wa_log_prestador(...)`**: Invocar la RPC monotónica por `meta_wamid` (con fallback seguro en Python si la RPC no estuviera disponible en entornos sin migrar, reintentando 1 vez tras `150ms` si el `wamid` aún está terminando de insertarse).

### 3. Worker de Webhooks (`backend/app/services/whatsapp_cloud/worker.py`)

*   Corregir el allowlist de `handle_status_update()` a fail-closed (`if not clean_phone_id or clean_phone_id not in allowlist: return`).
*   Después de actualizar `whatsapp_messages` y `public.mensajes`, llamar a `actualizar_estado_wa_log_prestador(...)` pasando `wamid`, `status_name`, `dt_event`, `error_code` y `error_message`.

### 4. Servicio y Router (`notificacion_prestadores_service.py` y `notificaciones_prestadores_router.py`)

*   **`obtener_destinatarios_status(fecha_cirugia)`**: Cruzar los destinatarios con `obtener_ultimos_logs_por_fecha_cirugia(fecha_cirugia)` para adjuntar en cada ítem:
    *   `envio_estado`: `'SIN_ENVIAR' | 'ENVIADO' | 'ERROR_META'`
    *   `wa_status`: `'sent' | 'delivered' | 'read' | 'failed' | null`
    *   `wa_sent_at`, `wa_delivered_at`, `wa_read_at`, `wa_failed_at`
    *   `wa_error_code`, `wa_error_message`
    *   `ultimo_envio_at`, `meta_wamid`
    *   Además incluir contadores agregados (`entregados`, `leidos`, `fallidos`, `pendientes_entrega`) en la respuesta.
*   **`despachar_agendas_fecha(..., prestador_keys: Optional[List[str]] = None)`**:
    *   Si `prestador_keys` está presente, filtrar `agrupados` a las claves indicadas y forzar envío únicamente para esos prestadores (permitiendo reenvío individual incluso si el envío anterior estuvo en `ENVIADO`).
    *   En despacho general (`prestador_keys` nulo), usar el nuevo `verificar_envio_previo_prestador()` basado en `fecha_cirugia`, de modo que los fallidos (`ERROR_META` / `failed`) se reintenten automáticamente sin `forzar_reenvio`.
    *   Cerrar `await wa_client.close()` en bloque `finally`.
*   **`DespachoManualRequest` (`notificaciones_prestadores_router.py`)**: Agregar `prestador_keys: Optional[List[str]] = None`.

### 5. Frontend (`ModalEnvioAgendasPrestadores.tsx`)

*   Separar visualmente el **diagnóstico de contacto** (`Listo` / `Sin teléfono` / `No asociado`) del **estado de entrega WhatsApp** mediante badges dedicados:
    *   `Sin enviar` (gris)
    *   `Enviado ✓` (`sent`, slate/sky)
    *   `Entregado ✓✓` (`delivered`, emerald)
    *   `Leído ✓✓` (`read`, azul/cyan destacado)
    *   `Fallido ⚠` (`failed` o `ERROR_META`, rojo, mostrando `wa_error_message` / `error_detalle` debajo del médico)
*   Agregar botón de **reenvío individual** (`Reenviar` / `Reintentar`) en cada médico con teléfono válido (`LISTO_PARA_ENVIO`), mostrando spinner por fila mientras se despacha.
*   Separar `cargando` (solo carga inicial o clic manual en `"Actualizar Diagnóstico"`) de `silentRefresh` para evitar parpadeo de la lista; activar `silentRefresh` cada `5s` tras un despacho (máximo `90s`, pausado cuando `document.hidden` es true, y detenido automáticamente si no quedan filas en estado intermedio `sent`).

## Alternatives Considered

### Alternative A: Consultar `whatsapp_messages` por JOIN en lugar de guardar `wa_status` en `notificaciones_prestadores_logs`

*   **Pros**: Evita duplicar el estado de transporte fuera de `whatsapp_messages`.
*   **Cons**: `NotificacionPrestadoresService` envía mediante `wa_client.send_template()` sin insertar filas en `whatsapp_messages`; además, mantener un join entre módulos acopla la auditoría de agendas a la retención de mensajes de chat.
*   **Reason for Rejection**: Rechazado; almacenar `wa_status` y los timestamps directamente en `notificaciones_prestadores_logs` permite resolver el último estado y los reintentos en una única consulta indexada por `fecha_cirugia`.

### Alternative B: Suscripción Supabase Realtime en frontend o polling continuo sin límite

*   **Pros**: Actualización push instantánea sin polling (Realtime) o implementación trivial sin control de TTL (polling fijo).
*   **Cons**: Realtime requiere habilitar publicación y políticas RLS adicionales sobre `notificaciones_prestadores_logs` con riesgo de eventos perdidos en reconexiones; un polling continuo con `cargando = true` provoca parpadeo visual y carga innecesaria sobre Supabase.
*   **Reason for Rejection**: Rechazado; `silentRefresh` cada `5s` acotado a `90s` y detenido al alcanzar estados terminales equilibra simplicidad, bajo costo de consultas y respuesta inmediata tras despachar.

--------------------------------------------------------------------------------

## Non-Functional Requirements

*   **Atomicidad e idempotencia ante webhooks concurrentes**: La actualización por `meta_wamid` mediante RPC SQL garantiza que webhooks fuera de orden (`read` antes que `delivered`, `sent` tardío después de `failed`) no provoquen regresiones de estado.
*   **Seguridad Fail-Closed**: `handle_status_update()` descarta eventos si `phone_number_id` está vacío o fuera de la allowlist `{line1_id, est_id}`.
*   **Presupuesto de consultas en modal**: `obtener_ultimos_logs_por_fecha_cirugia()` ejecuta 1 sola consulta batch por refresh (sin N+1 por médico), y el `silentRefresh` se pausa en pestañas ocultas y expira a los `90s`.

--------------------------------------------------------------------------------

## Detailed Implementation Plan

### Target Files to Create/Modify

#### 1. `supabase/migrations/20261201_notificaciones_prestadores_wa_status.sql` (Create)

*   **Type / Scope**: Supabase PostgreSQL Migration + RPC
*   **Proposed Changes**:
    *   `ALTER TABLE public.notificaciones_prestadores_logs ADD COLUMN IF NOT EXISTS` para `wa_status TEXT`, `wa_sent_at TIMESTAMPTZ`, `wa_delivered_at TIMESTAMPTZ`, `wa_read_at TIMESTAMPTZ`, `wa_failed_at TIMESTAMPTZ`, `wa_error_code TEXT`, `wa_error_message TEXT`, `plantilla_usada TEXT`.
    *   Crear índice único parcial `idx_notif_prest_logs_wamid` sobre `(meta_wamid) WHERE meta_wamid IS NOT NULL` e índice `idx_notif_prest_logs_fecha_created` sobre `(fecha_cirugia, created_at DESC)`.
    *   Crear función RPC `public.actualizar_wa_status_notificacion_prestador(p_wamid TEXT, p_status TEXT, p_event_at TIMESTAMPTZ, p_error_code TEXT, p_error_message TEXT) RETURNS BOOLEAN` con `SECURITY DEFINER` que actualice por `meta_wamid` aplicando rango monotónico (`sent=1, delivered=2, read=3`), actualizando timestamps individuales de forma independiente sin retroceder `wa_status` y sin sobrescribir `failed`/`ERROR_META` con `sent`/`delivered`/`read`; cuando `p_status = 'failed'`, fija `wa_status = 'failed'`, `estado = 'ERROR_META'`, `wa_failed_at = COALESCE(wa_failed_at, p_event_at)`, `wa_error_code`, `wa_error_message` y `error_detalle`.

#### 2. `backend/app/db.py` (Modify)

*   **Type / Scope**: Database Helpers (`notificaciones_prestadores_logs`)
*   **Proposed Changes**:
    *   En `registrar_log_notificacion_prestador(datos)`: eliminar el bloque `.delete()` para preservar historial append-only de intentos.
    *   Agregar `obtener_ultimos_logs_por_fecha_cirugia(fecha_cirugia: str) -> Dict[str, Dict[str, Any]]`: consultar logs de `fecha_cirugia` ordenados por `created_at DESC` y mapear la entrada más reciente por `prestador_id` (y por clave normalizada de `prestador_nombre` como respaldo).
    *   Actualizar `verificar_envio_previo_prestador(fecha_cirugia: str, fecha_corte: str, prestador_id: Optional[str], prestador_nombre: Optional[str] = None) -> bool`: consultar el último intento de `fecha_cirugia` (ignorando `fecha_corte`) y retornar `True` únicamente si `estado == "ENVIADO"` y `wa_status != "failed"`.
    *   Agregar `async def actualizar_estado_wa_log_prestador(wamid: str, status_name: str, dt_event: Optional[str] = None, error_code: Optional[str] = None, error_message: Optional[str] = None) -> bool`: invocar la RPC `actualizar_wa_status_notificacion_prestador` (con 1 reintento tras `150ms` si aún no existe el `meta_wamid` por carrera de inserción, y fallback Python monotónico si la RPC no existe).

#### 3. `backend/app/services/whatsapp_cloud/worker.py` (Modify)

*   **Type / Scope**: Meta Webhook Status Handler (`handle_status_update`)
*   **Proposed Changes**:
    *   Cambiar la guarda `if clean_phone_id and clean_phone_id not in allowlist:` a fail-closed `if not clean_phone_id or clean_phone_id not in allowlist:`.
    *   Después de sincronizar `whatsapp_messages` y `public.mensajes`, extraer `error_code` y `error_message` (cuando `status_name == "failed"`) e invocar `await actualizar_estado_wa_log_prestador(wamid, status_name, dt_event, error_code, error_message)`.

#### 4. `backend/app/services/notificacion_prestadores_service.py` (Modify)

*   **Type / Scope**: Business Service (`obtener_destinatarios_status` & `despachar_agendas_fecha`)
*   **Proposed Changes**:
    *   En `obtener_destinatarios_status(fecha_cirugia)`: cruzar cada destinatario con `obtener_ultimos_logs_por_fecha_cirugia(fecha_cirugia)` para incluir `envio_estado`, `wa_status`, `wa_sent_at`, `wa_delivered_at`, `wa_read_at`, `wa_failed_at`, `wa_error_code`, `wa_error_message`, `ultimo_envio_at` y `meta_wamid`, más resumen numérico (`entregados`, `leidos`, `fallidos`, `pendientes_entrega`).
    *   En `despachar_agendas_fecha(fecha_cirugia, forzar_reenvio=False, prestador_keys=None)`:
        *   Si `prestador_keys` está definido, filtrar `agrupados` a esas claves y forzar envío para los médicos seleccionados.
        *   Si `prestador_keys` es `None`, pasar `p_id` y `p_nom` a `verificar_envio_previo_prestador()` para omitir solo los ya enviados sin fallo.
        *   Guardar `wa_status: "sent"`, `wa_sent_at` inicial y `plantilla_usada` en `registrar_log_notificacion_prestador()`.
        *   Envolver el uso de `wa_client` en `try ... finally: await wa_client.close()`.

#### 5. `backend/app/routers/notificaciones_prestadores_router.py` (Modify)

*   **Type / Scope**: FastAPI Endpoint (`DespachoManualRequest` & `/despachar`)
*   **Proposed Changes**:
    *   Agregar `prestador_keys: Optional[List[str]] = Field(None, description="Lista opcional de claves de prestadores para reenvío individual")` en `DespachoManualRequest` y reenviarla a `NotificacionPrestadoresService.despachar_agendas_fecha`.

#### 6. `frontend/src/components/quirofano/ModalEnvioAgendasPrestadores.tsx` (Modify)

*   **Type / Scope**: React Modal UI + `silentRefresh` + Individual Resend
*   **Proposed Changes**:
    *   Extender `DestinatarioItem` y `StatusData` con los nuevos campos de estado WhatsApp y contadores agregados.
    *   Separar `cargando` (carga inicial / botón `"Actualizar Diagnóstico"`) de `cargarStatus({ silent: true })`.
    *   Activar intervalo de `silentRefresh` cada `5000ms` después de despachar (máximo `90000ms`, pausado cuando `document.hidden` es true, detenido cuando no hay ítems en `wa_status === 'sent'` o al cerrar/cambiar fecha).
    *   Renderizar badge de estado WhatsApp por fila (`Sin enviar`, `Enviado ✓`, `Entregado ✓✓`, `Leído ✓✓`, `Fallido ⚠` + detalle `wa_error_message`) separado del badge de diagnóstico de contacto.
    *   Agregar botón de reenvío individual (`Reenviar` / `Reintentar`) en filas con `estado === 'LISTO_PARA_ENVIO'`, con estado de carga por fila (`reenviandoKey`), enviando `prestador_keys: [item.key]` y activando `silentRefresh`.

#### 7. `backend/tests/test_notificaciones_prestadores_wa_status.py` (Create)

*   **Type / Scope**: Python Unit Tests (`unittest`)
*   **Proposed Changes**:
    *   Probar: `handle_status_update()` fail-closed con `phone_number_id` vacío o desconocido, propagación hacia `actualizar_estado_wa_log_prestador`, progresión monotónica (incluyendo `sent` tardío después de `delivered` o `failed`), `verificar_envio_previo_prestador()` con `ERROR_META` / `failed` reintentable vs `delivered` omitido independientemente de `fecha_corte`, y `despachar_agendas_fecha(prestador_keys=[...])` para reenvío individual + cierre de `wa_client.close()`.

### Verification Plan

*   **Unit Tests (Backend)**: `cd backend && python tests/test_notificaciones_prestadores_wa_status.py -v` (100% pass).
*   **Type Checking & Build (Frontend)**: `cd frontend && npx tsc --noEmit && npm run build` (exit code 0).
*   **Migration Check**: Verificar sintaxis SQL válida y aplicar migración en Supabase antes de desplegar backend.

--------------------------------------------------------------------------------

*Drafted with EGM*
