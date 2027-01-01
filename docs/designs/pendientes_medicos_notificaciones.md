# Sistema Unificado de Pendientes Administrativos Médicos y Notificaciones

*   **Author:** malko
*   **Status:** Proposed (Reviewed & Remediated)
*   **Date:** 2026-12-25

--------------------------------------------------------------------------------

## Overview

Este diseño define un sistema global de **Pendientes Administrativos Médicos** y notificaciones en barra superior dentro de `crm_agentico_nube`, que reemplaza los pedidos en papel entregados en mano entre recepción/administración y médicos. El sistema unifica el acceso a los nuevos pedidos operativos (historia clínica, receta de lentes, receta de medicación, cambio de pedido de estudio, ticket de refracción, cálculo de lente intraocular [LIO], cálculo de anillos, y revisión de estudios con llamado posterior) junto con las firmas electrónicas pendientes existentes (`BandejaFirmaMedicaDrawer`), manteniendo intacta la tabla legal `prescripciones_electronicas` (Ley 27.553 de Recetas Electrónicas).

El catálogo de tipos de pedido y su configuración de envío opcional por WhatsApp se administran desde **Ajustes**. El botón global de creación rápida (vinculado siempre a un `paciente_id`, sin exigir turno asociado) y la reasignación entre médicos se controlan por permisos de rol en **Ajustes > Roles**. El desarrollo y las pruebas se ejecutan en Railway `rama_pruebas` y Vercel Preview sobre la base Supabase de producción, con una guardia *fail-closed* `WHATSAPP_TEST_ALLOWLIST` en backend para evitar envíos reales fuera de producción.

## The Problem

Hoy, cuando un paciente solicita una gestión administrativa o clínica fuera de la consulta en curso (pedido de historia clínica, receta de lentes, receta de medicación, corrección de orden de estudio, ticket de refracción, cálculo de LIO o anillos, revisión de estudios con llamado posterior), las recepcionistas escriben el pedido en papel, caminan hasta el consultorio del médico y le explican la tarea verbalmente. Este circuito genera cuatro problemas operativos:

1. **Pérdida de tiempo operativo:** Recepción interrumpe su trabajo y el del médico para trasladar pedidos físicos y luego volver a imprimir o enviar resultados.
2. **Sin visibilidad ante reclamos:** Cuando un paciente reclama un pedido horas o días después, recepción no tiene forma confiable de saber si el médico ya lo resolvió, si lo devolvió por falta de datos o si quedó pendiente.
3. **Fragmentación de bandejas:** El médico ya revisa turnos en `Mis Pacientes`, borradores por firmar en `BandejaFirmaMedicaDrawer` (integrado con Geclisa, el sistema externo de historia clínica/turnos de la clínica) y alertas en `UrgentSurgeryGlobalBanner`. Agregar un listado aislado aumentaría la fricción.
4. **Falta de trazabilidad:** No existe registro cronológico de quién creó un pedido, a quién se asignó, si se reasignó, si fue observado o cuándo se marcó como resuelto.

La solución introduce una cola de tareas con ciclo de vida trazado (cambios de estado, actor y fecha), accesible desde una barra superior global condicionada a permisos, con un drawer de dos pestañas (`Pedidos` | `Firmas`), apertura directa de `ModalHistoriaClinica` y despacho opcional por WhatsApp en segundo plano.

## Goals

*   Eliminar los pedidos en papel mediante la tabla `pedidos_medicos` con 4 estados estrictos (`pendiente`, `observado`, `hecho`, `cancelado`) y auditoría atómica de transiciones (estado anterior, estado nuevo, usuario y timestamp).
*   Unificar el punto de acceso global en una barra superior (`GlobalTopBar`, renderizada solo para usuarios con permisos) y un drawer de 2 pestañas (`Pedidos` | `Firmas`), reutilizando `BandejaFirmaMedicaDrawer` sin romper el acceso actual de los médicos a sus firmas electrónicas.
*   Permitir a los roles autorizados crear pedidos desde cualquier pantalla mediante un botón rápido global, vinculados a un `paciente_id` real sin requerir turno asociado.
*   Administrar el catálogo de tipos de pedido desde **Ajustes** (alta, edición, orden, baja lógica `activo = false` y toggle de WhatsApp opcional por tipo).
*   Controlar por permiso de rol en **Ajustes > Roles** la visualización, creación, resolución, reasignación, seguimiento global y administración del catálogo.
*   Abrir `ModalHistoriaClinica` directamente desde cualquier pedido sin abandonar la pantalla actual.
*   Dar visibilidad a recepción sobre el estado de cada pedido al consultar la bandeja, y mostrar un contador en barra superior para pedidos en estado `observado` (devueltos por el médico con motivo obligatorio para corrección y reenvío), actualizado en cada ciclo de polling (cada 25s con jitter 22–28s cuando la pestaña está visible) o al instante tras mutaciones locales.
*   Arrastrar pedidos no resueltos al día siguiente calendario con indicador de demora visible.
*   Habilitar envío opcional por WhatsApp al marcar `hecho` mediante `FastAPI BackgroundTasks` y la plantilla Utility aprobada existente (`comunicacion_asistencial_paciente_v1`, Línea 2), desacoplado del estado `hecho` y protegido por guardia *fail-closed* `WHATSAPP_TEST_ALLOWLIST` fuera de producción.
*   Actualizar el contador global sin agregar suscripciones a `supabase_realtime`, mediante consultas `COUNT(*)` indexadas en Postgres.

## Non-Goals

*   Chat interno o hilos de conversación libres dentro de los pedidos (solo motivo breve obligatorio de 3–280 caracteres en `observado`/`cancelado` y nota breve opcional al reenviar).
*   Migrar, fusionar o leer polimórficamente `prescripciones_electronicas` dentro de `pedidos_medicos` (la pestaña `Firmas` embebe `BandejaFirmaMedicaDrawer` con su endpoint actual).
*   Estado intermedio `en_proceso`, campo `prioridad`, caché Redis con hooks cruzados en `prescripciones_service.py` o columna `version`/`expected_version` en V1 (validación atómica de estado actual dentro de la RPC SQL).
*   Gestor de archivos adjuntos nuevo dentro del pedido (estudios y PDFs permanecen en HC y Storage existente).
*   Motor de SLAs diferenciados por obra social, escalamiento automático, push móvil/SO o correo electrónico.
*   Aislamiento lógico por columna (`es_entorno_prueba`) en Postgres: las pruebas se acotan al paciente de prueba y usuarios de prueba, limpiando los registros antes del merge a `main`.
*   Migraciones destructivas sobre tablas existentes o nuevas suscripciones a `supabase_realtime`.

## Open Questions

*   Sin preguntas abiertas bloqueantes. Plantilla Utility verificada en `backend/app/services/prescripciones_service.py`: `comunicacion_asistencial_paciente_v1` (`es_AR`, Línea Estudios 2 vía `WhatsAppCloudClient(line="estudios")`).

## Critical User Journeys (CUJs)

### CUJ 1: Recepción crea un pedido rápido desde cualquier pantalla (sin turno asociado)

*   **Given**: Un usuario tiene el permiso `pendientes-medicos:crear`, está navegando en cualquier módulo (ej. `/chat` o `/agenda-geclisa`) y un paciente solicita una receta de lentes por teléfono o mostrador.
*   **When**: Hace clic en `+ Nuevo pedido` en `GlobalTopBar`, busca y selecciona al paciente (por nombre o DNI, obteniendo un `paciente_id` real), elige un tipo activo del catálogo, selecciona el médico destinatario, carga un detalle y guarda.
*   **Then**: El pedido se crea en estado `pendiente` junto con su evento `creado` en `pedidos_medicos_auditoria` dentro de la misma transacción. Un doble clic dentro de 30s es deduplicado. El contador del médico destinatario refleja el nuevo pendiente en el siguiente ciclo de polling (22–28s con pestaña visible) o al recuperar foco.

### CUJ 2: Médico resuelve un pedido (abriendo HC) o firma una receta electrónica desde el drawer unificado

*   **Given**: Un médico tiene pedidos en estado `pendiente` y/o borradores pendientes de firma en `prescripciones_electronicas`, y está trabajando en `/mis-pacientes` o `/programacion-quirurgica`.
*   **When**: Abre `BandejaPendientesMedicosDrawer` desde `GlobalTopBar`:
    *   En la pestaña `Pedidos`, hace clic en un pedido para abrir `ModalHistoriaClinica` sobre la pantalla actual, realiza la gestión y marca `hecho` (activando opcionalmente WhatsApp si `permite_whatsapp = true` y el paciente tiene teléfono válido).
    *   En la pestaña `Firmas`, firma individualmente o en lote utilizando `BandejaFirmaMedicaDrawer` embebido (iniciando sesión en `ModalSesionGeclisa` si su sesión Geclisa expiró).
*   **Then**: El pedido queda en `hecho` con auditoría atómica y desaparece de sus pendientes; si activó WhatsApp, el envío se despacha en segundo plano (`BackgroundTasks`) sin bloquear la respuesta ni revertir `hecho` si Meta falla. Al cerrar `ModalHistoriaClinica`, el contador se refresca.

### CUJ 3: Médico devuelve un pedido incompleto (`observado`) y recepción lo corrige

*   **Given**: Un pedido asignado a un médico tiene datos faltantes.
*   **When**: El médico marca `observado` ingresando un motivo obligatorio (3–280 caracteres). Recepción ve el contador de `observado` en `GlobalTopBar`, abre la pestaña de observados, corrige el `detalle` (opcionalmente con una nota breve) y reenvía a `pendiente`.
*   **Then**: Ambas transiciones (`pendiente -> observado` y `observado -> pendiente` con evento `reenviado`) quedan registradas atómicamente en `pedidos_medicos_auditoria`, `motivo_observacion` se limpia al reenviar y el pedido vuelve a la cola del médico.

### CUJ 4: Coordinación o recepción reasigna un pedido por ausencia del médico

*   **Given**: Un médico está ausente y tiene pedidos en estado `pendiente` u `observado` (incluyendo pedidos arrastrados del día anterior calendario con indicador de demora).
*   **When**: Un usuario con el permiso `pendientes-medicos:reasignar` abre el pedido y selecciona otro médico destinatario.
*   **Then**: La RPC actualiza `medico_asignado_id` e inserta el evento `reasignado` (`medico_anterior_id -> medico_nuevo_id`, actor y fecha) en `pedidos_medicos_auditoria`.

### CUJ 5: Recepción consulta estado y reintenta WhatsApp ante reclamo del paciente

*   **Given**: Un paciente reclama un pedido realizado hoy o en días anteriores.
*   **When**: Recepción (con permiso `pendientes-medicos:ver_todos`) abre la vista `Seguimiento`, busca por paciente o filtra por médico/estado.
*   **Then**: Consulta el estado actual (`pendiente` con días calendario de demora, `observado`, `hecho` con su `wa_estado`, o `cancelado`), su historial de auditoría y, si `wa_estado` quedó en `fallido` (o en `pendiente` hace más de 2 minutos), puede disparar `Reintentar WhatsApp`.

### CUJ 6: Recepción o médico cancela un pedido con motivo obligatorio

*   **Given**: Un pedido en estado `pendiente` u `observado` deja de ser necesario (ej. paciente desistió o pedido cargado por error).
*   **When**: Un usuario autorizado (con `crear` o `resolver` según ownership) ejecuta `Cancelar` ingresando un motivo obligatorio (3–280 caracteres).
*   **Then**: El pedido pasa al estado terminal `cancelado` con `motivo_cancelacion` y evento `cambio_estado` en `pedidos_medicos_auditoria`.

### CUJ 7: Administrador gestiona el catálogo de tipos de pedido en Ajustes

*   **Given**: Un usuario con permiso de configuración entra a `/ajustes` y selecciona la pestaña de Tipos de Pedido Médico.
*   **When**: Crea un nuevo tipo, edita su orden o mensaje WhatsApp por defecto, o desactiva un tipo existente (`activo = false`).
*   **Then**: Los tipos activos actualizados aparecen en el selector de `ModalCrearPedidoMedico`; un tipo desactivado deja de ofrecerse para pedidos nuevos pero mantiene intacta la referencia de los pedidos históricos y abiertos.

## Technical Plan (Architecture)

### 1. Visión general y flujo de datos

```text
+-----------------------------------------------------------------------------+
| Next.js AppLayoutWrapper (solo si tiene permisos pedidos o prescripciones)  |
|  - GlobalTopBar: [+ Nuevo pedido]  [Badge Pedidos / Firmas / Observados]    |
|  - BandejaPendientesMedicosDrawer:                                          |
|      * Pestaña "Pedidos" -> /api/pendientes-medicos/pedidos (paginado)      |
|      * Pestaña "Firmas"  -> BandejaFirmaMedicaDrawer embebido (existente)   |
|  - GlobalHceModalProvider (lazy ModalHistoriaClinica por paciente_id)       |
+-------------------------------+---------------------------------------------+
                                | HTTPS + Bearer JWT (polling 25s±3s visible)
                                v
+-----------------------------------------------------------------------------+
| FastAPI Backend (Railway) — /api/pendientes-medicos                         |
|  - RBAC: require_module_permission / require_any_module_permission          |
|  - Transacciones atómicas vía RPC SQL (estado + auditoría en 1 transacción) |
|  - BackgroundTasks -> WhatsAppCloudClient(line="estudios")                  |
|  - Guardia fail-closed: APP_ENV != "production" => WHATSAPP_TEST_ALLOWLIST  |
+---------------------+-------------------------------+-----------------------+
                      |                               |
                      v                               v
+-------------------------------------+  +------------------------------------+
| Supabase Postgres (RLS activado)    |  | Meta WhatsApp Cloud API (Línea 2)  |
| - public.modulos (seed previo FK)   |  | comunicacion_asistencial_paciente_v1|
| - tipos_pedido_medico               |  | (es_AR: [paciente_nombre, aviso])  |
| - pedidos_medicos                   |  | + guardar_mensaje(...,             |
| - pedidos_medicos_auditoria         |  |   linea="linea_2") en `mensajes`   |
| - prescripciones_electronicas (RO)  |  +------------------------------------+
| (0 tablas en supabase_realtime)     |
+-------------------------------------+
```

### 2. Modelo de datos aditivo y seguridad RLS (Supabase Postgres)

Todas las tablas son nuevas (`CREATE TABLE IF NOT EXISTS`), **no** se agregan a `supabase_realtime`, y habilitan `ALTER TABLE ... ENABLE ROW LEVEL SECURITY` con política deny-all para `anon, authenticated` (acceso exclusivo vía `service_role` desde FastAPI, igual que `prescripciones_electronicas`):

*   **Seed previo en `public.modulos`:** `INSERT INTO public.modulos (codigo, nombre, descripcion) VALUES ('pendientes-medicos', 'Pendientes Médicos', ...) ON CONFLICT (codigo) DO UPDATE ...` ejecutado antes de insertar permisos en `rol_permisos` (evita error de FK `rol_permisos.modulo_codigo -> public.modulos(codigo)`).
*   **`tipos_pedido_medico`** (catálogo administrable desde Ajustes):
    *   `id` (UUID PK), `codigo` (TEXT UNIQUE NOT NULL), `nombre` (TEXT NOT NULL), `permite_whatsapp` (BOOLEAN NOT NULL DEFAULT TRUE), `whatsapp_mensaje_default` (TEXT NULL), `orden` (INT NOT NULL DEFAULT 100), `activo` (BOOLEAN NOT NULL DEFAULT TRUE), `created_at`, `updated_at`.
    *   Seed idempotente (`ON CONFLICT (codigo) DO NOTHING`) con los 8 tipos base (`historia_clinica`, `receta_lentes`, `receta_medicacion`, `cambio_pedido_estudio`, `ticket_refraccion`, `calculo_lio`, `calculo_anillos`, `ver_estudios_llamar`), con `nombre`, `orden`, `permite_whatsapp` (false para `calculo_lio`, `calculo_anillos`, `ver_estudios_llamar`) y `whatsapp_mensaje_default` predefinido.
*   **`pedidos_medicos`**:
    *   `id` (UUID PK), `paciente_id` (UUID NOT NULL REFERENCES `pacientes(id)`), `turno_id` (TEXT NULL, reservado para ID de turno externo Geclisa en iteraciones futuras), `tipo_pedido_id` (UUID NOT NULL REFERENCES `tipos_pedido_medico(id)`), `medico_asignado_id` (UUID NOT NULL REFERENCES `prestadores(id)`), `creado_por_usuario_id` (UUID NOT NULL REFERENCES `usuarios_perfil(id)`), `detalle` (TEXT NOT NULL CHECK `char_length(trim(detalle)) BETWEEN 1 AND 1000`), `estado` (TEXT NOT NULL CHECK IN `('pendiente','observado','hecho','cancelado')`), `motivo_observacion` (TEXT NULL CHECK `motivo_observacion IS NULL OR char_length(trim(motivo_observacion)) BETWEEN 3 AND 280`), `motivo_cancelacion` (TEXT NULL CHECK `motivo_cancelacion IS NULL OR char_length(trim(motivo_cancelacion)) BETWEEN 3 AND 280`), `wa_estado` (TEXT NOT NULL DEFAULT `'no_aplica'` CHECK IN `('no_aplica','pendiente','enviado','fallido','simulado_test')`), `wa_telefono_destino` (TEXT NULL), `wa_aviso_texto` (TEXT NULL), `wa_intento_at` (TIMESTAMPTZ NULL), `wa_mensaje_id` (TEXT NULL), `wa_error` (TEXT NULL), `wa_enviado_at` (TIMESTAMPTZ NULL), `resuelto_por_usuario_id` (UUID NULL REFERENCES `usuarios_perfil(id)` ON DELETE SET NULL), `resuelto_at` (TIMESTAMPTZ NULL), `created_at` (TIMESTAMPTZ NOT NULL DEFAULT NOW()), `updated_at` (TIMESTAMPTZ NOT NULL DEFAULT NOW()).
    *   Índices compuestos: `(medico_asignado_id, estado, created_at DESC)`, `(paciente_id, created_at DESC)`, `(estado, created_at DESC)`.
    *   Índice parcial de soporte para `/resumen`: `CREATE INDEX IF NOT EXISTS idx_prescripciones_borrador_prestador ON prescripciones_electronicas (prestador_asignado_id) WHERE estado = 'borrador_pendiente';`.
*   **`pedidos_medicos_auditoria`** (append-only, `ON DELETE RESTRICT`):
    *   `id` (UUID PK), `pedido_id` (UUID NOT NULL REFERENCES `pedidos_medicos(id)` ON DELETE RESTRICT), `evento` (TEXT NOT NULL CHECK IN `('creado','cambio_estado','reasignado','reenviado','whatsapp_enviado','whatsapp_fallido','whatsapp_simulado')`), `estado_anterior` (TEXT NULL), `estado_nuevo` (TEXT NULL), `medico_anterior_id` (UUID NULL REFERENCES `prestadores(id)` ON DELETE SET NULL), `medico_nuevo_id` (UUID NULL REFERENCES `prestadores(id)` ON DELETE SET NULL), `actor_usuario_id` (UUID NOT NULL REFERENCES `usuarios_perfil(id)`), `motivo` (TEXT NULL), `created_at` (TIMESTAMPTZ NOT NULL DEFAULT NOW()).
    *   Índice: `(pedido_id, created_at DESC)`.

### 3. Máquina de estados atómica, auditoría y aging

*   **Transiciones atómicas (RPC SQL con `SELECT ... FOR UPDATE`):** Toda creación, transición de estado y reasignación ejecuta en una única transacción Postgres (RPC `transicionar_pedido_medico` y `reasignar_pedido_medico`) que valida el estado actual, actualiza `pedidos_medicos` e inserta el registro en `pedidos_medicos_auditoria`. Si el estado actual ya cambió por otra operación concurrente, la RPC retorna error de transición inválida (`409 Conflict`).
*   **Reglas de transición:**
    *   `pendiente` -> `hecho` (completa `resuelto_por_usuario_id` y `resuelto_at`), `observado` (`motivo` obligatorio 3–280 chars), `cancelado` (`motivo` obligatorio 3–280 chars).
    *   `observado` -> `pendiente` (evento `reenviado`, `detalle_corregido` opcional actualiza `detalle`, limpia `motivo_observacion`, `motivo` opcional), `cancelado` (`motivo` obligatorio 3–280 chars).
    *   `hecho` / `cancelado`: terminales (`resuelto_at` solo se completa en `hecho`).
*   **Reasignación:** Válida en `pendiente` y `observado`. Actualiza `medico_asignado_id` y registra evento `reasignado` con `medico_anterior_id` y `medico_nuevo_id`.
*   **Aging por día calendario:** Calculado en zona horaria clínica (`America/Argentina/Buenos_Aires`, UTC-3) como diferencia de fecha calendario entre hoy y `created_at` para pedidos en `pendiente` u `observado`. Si `dias_demora >= 1`, `es_demorado = true`.

### 4. API REST, Matriz RBAC y Ownership

Nuevo router `backend/app/routers/pendientes_medicos_router.py` bajo `/api/pendientes-medicos`:

| Endpoint | Permiso requerido | Regla de ownership / alcance |
| --- | --- | --- |
| `GET /resumen` | `pendientes-medicos:ver` OR `prescripciones:ver` | Compone contadores según permisos del actor: suma `pendientes_medicos` (si tiene `prestador_id` y `pendientes-medicos:ver`), `firmas_pendientes` (si tiene `prestador_id` y `prescripciones:ver`) y `observados_recepcion` (total global de `observado` si tiene `crear` o `ver_todos`). Ejecuta `COUNT(*)` indexado directo en Postgres. |
| `GET /pedidos` | `pendientes-medicos:ver` | Paginado (`limit` default 50 / max 100, `offset`, orden `created_at DESC`). `vista=mis_pendientes` filtra por `actor.prestador_id`; `vista=observados` exige `crear` o `ver_todos`; `vista=seguimiento_todos` o `medico_id != actor.prestador_id` exige `ver_todos` (si no, `403`). Ventana por defecto de 30 días en `seguimiento_todos` (`fecha_desde`/`fecha_hasta`). `paciente_q` pre-resuelve IDs usando los índices existentes de `pacientes` (`dni` / `pg_trgm`). |
| `POST /pedidos` | `pendientes-medicos:crear` | Valida `paciente_id`, `tipo_pedido_id` activo y `medico_asignado_id`. Deduplicación de 30s por `(paciente_id, tipo_pedido_id, medico_asignado_id, detalle)` (o `Idempotency-Key` opcional). |
| `PATCH /pedidos/{id}/estado` | `require_any_module_permission([("pendientes-medicos","resolver"),("pendientes-medicos","crear")])` | Para `hecho`/`observado`: exige `resolver` y `medico_asignado_id == actor.prestador_id` (salvo `ver_todos`). Para `observado -> pendiente`: exige `crear` o `ver_todos`. Para `cancelado`: exige `crear` (si es creador o tiene `ver_todos`) o `resolver` (si es médico asignado). |
| `PATCH /pedidos/{id}/reasignar` | `pendientes-medicos:reasignar` | Permite cambiar `medico_asignado_id` en `pendiente` u `observado`. |
| `POST /pedidos/{id}/reintentar-whatsapp` | `require_any_module_permission([("pendientes-medicos","crear"),("pendientes-medicos","resolver"),("pendientes-medicos","ver_todos")])` | Si no tiene `crear`/`ver_todos`, exige `medico_asignado_id == actor.prestador_id`. Ejecuta lock SQL atómico condicional (`409` si ya está enviándose o enviado). |
| `GET /pedidos/{id}/auditoria` | `pendientes-medicos:ver` | Exige `ver_todos`, o ser `medico_asignado_id`, o ser `creado_por_usuario_id` (`403` en caso contrario). |
| `GET /tipos` | `pendientes-medicos:ver` OR `pendientes-medicos:crear` OR `pendientes-medicos:configurar_catalogo` | Lista tipos activos (o todos con `incluir_inactivos=true` si tiene `configurar_catalogo`). |
| `POST /tipos`, `PATCH /tipos/{id}` | `pendientes-medicos:configurar_catalogo` | Alta, edición (`codigo` inmutable), orden y baja lógica (`activo = false`). |

### 5. Despacho WhatsApp en `BackgroundTasks` y guardia *fail-closed*

*   **Cliente y plantilla reales:** Reutiliza `WhatsAppCloudClient(phone_number_id=..., access_token=..., line="estudios")` con credenciales de `get_whatsapp_estudios_credentials()` (`app.services.whatsapp_cloud.client`), normalización `normalize_to_meta_e164` (`app.services.whatsapp_cloud.normalizer`) y plantilla Utility `comunicacion_asistencial_paciente_v1` (`es_AR`, parámetros `[paciente_nombre[:60], wa_aviso_texto[:400]]`). Usa `whatsapp_manager._safe_run_async(...)` solo si se invoca desde código síncrono.
*   **Origen de teléfono y aviso:** Al marcar `hecho` con `enviar_whatsapp = true` (habilitado solo si `tipo.permite_whatsapp = true`), se resuelve el teléfono (`telefono_confirmado` si se envió, si no `pacientes.telefono`; no modifica `pacientes.telefono`). Si no hay teléfono válido, responde `422` antes de marcar `hecho` con WhatsApp. El texto `wa_aviso_texto` proviene de `tipos_pedido_medico.whatsapp_mensaje_default` (o fallback genérico `"Tu solicitud de <nombre_tipo> ya fue completada por el equipo médico."`) sin contenido diagnóstico sensible (Ley 25.326). Ambos se persisten en `pedidos_medicos` junto con `wa_estado = 'pendiente'` y `wa_intento_at = NOW()`.
*   **Despacho y recuperación de huérfanos:** El envío corre en `FastAPI BackgroundTasks`. Al tener éxito, actualiza `wa_estado = 'enviado'`, `wa_mensaje_id`, `wa_enviado_at`, registra evento `whatsapp_enviado` en auditoría y guarda el mensaje en la tabla **`mensajes`** vía `guardar_mensaje(conversacion_id=get_or_create_conversacion(paciente_id), linea="linea_2", ...)`. Si falla, registra `wa_estado = 'fallido'` y `wa_error` sin revertir `estado = 'hecho'`.
*   **Lock atómico en `POST /pedidos/{id}/reintentar-whatsapp`:** Ejecuta `UPDATE pedidos_medicos SET wa_estado = 'pendiente', wa_intento_at = NOW(), wa_error = NULL WHERE id = $1 AND estado = 'hecho' AND (wa_estado = 'fallido' OR (wa_estado = 'pendiente' AND wa_intento_at < NOW() - INTERVAL '2 minutes'))`. Si afecta 0 filas devuelve `409 Conflict` (evita doble envío concurrente y permite recuperar estados `pendiente` huérfanos >2 min).
*   **Guardia *fail-closed* `WHATSAPP_TEST_ALLOWLIST`:** Cuando `APP_ENV != "production"`, todo teléfono destino (normalizado con `normalize_to_meta_e164`) que no figure en `WHATSAPP_TEST_ALLOWLIST` (también normalizada) **no** llama a Meta Graph API — incluso si `WHATSAPP_TEST_ALLOWLIST` está vacía o sin definir — y persiste `wa_estado = 'simulado_test'` + evento `whatsapp_simulado`. Cuando `APP_ENV == "production"`, la allowlist se ignora.

### 6. RBAC y Frontend Global

*   **RBAC Backend (`backend/app/auth.py`):** Generalizar `resolve_authenticated_rbac_actor` agregando parámetro `modulo_codigo: str = "mis-pacientes"` y bypass explícito para `admin`/`superadmin` (poblando todas las acciones del módulo), evitando duplicar helpers.
*   **RBAC Frontend (`frontend/src/config/modules.ts` y `/ajustes`):** Agregar módulo `pendientes-medicos` con acciones `ver`, `crear`, `resolver`, `reasignar`, `ver_todos`, `configurar_catalogo` (verificando que el icono exista en `ICON_MAP` de `frontend/src/app/ajustes/roles/page.tsx`). Para `/ajustes`, registrar la pestaña en `TAB_PERMISSION_MAP` bajo el módulo `ajustes` (`ver_tipos_pedido_medico`) y habilitarla también si tiene `pendientes-medicos:configurar_catalogo` (documentando la dependencia con `ajustes:ver` en `ModuleRouteGuard.tsx`).
*   **Shell Global (`AppLayoutWrapper.tsx`):**
    *   `GlobalTopBar` se renderiza únicamente si el usuario tiene permisos en `pendientes-medicos` o `prescripciones:ver` (caso contrario retorna `null`), con padding izquierdo responsivo (`pl-14 lg:pl-4`) para no solaparse con el botón hamburguesa móvil de `Navigation.tsx`.
    *   `usePendientesResumen()` hace polling a `GET /api/pendientes-medicos/resumen` cada 25s con jitter aleatorio (22–28s) solo cuando `document.visibilityState === 'visible'`, refresca en `visibilitychange` y tras cada mutación local o cierre de HC.
    *   `BandejaPendientesMedicosDrawer` ofrece 2 pestañas independientes: `Pedidos` (si tiene `pendientes-medicos:ver`, con sub-vistas `Mis Pendientes`, `Observados`, `Seguimiento`) y `Firmas` (si tiene `prescripciones:ver`, embebiendo el contenido de `BandejaFirmaMedicaDrawer` sin duplicar su lógica de firma en lote ni `ModalSesionGeclisa`).
    *   `GlobalHceModalProvider` monta `ModalHistoriaClinica` con `next/dynamic(..., { ssr: false })`, hidrata `pacientes` por `paciente_id` con los campos exactos de `ModalHistoriaClinicaProps['paciente']` (`id`, `nombre`, `dni`, `geclisa_ficha_id`, `nro_hc`, `telefono`, `fecha_nacimiento`, `sexo`, `obra_social`, `plan_cobertura`, `nro_afiliado`, `direccion`), bloquea apertura duplicada si ya está abierto y llama a `refreshResumen()` al cerrar.

## Alternatives Considered

### Alternativa A: Supabase Realtime (`postgres_changes`) para el contador global

*   **Pros:** Reutiliza el cliente Supabase ya presente en el frontend sin crear un endpoint de resumen.
*   **Cons:** Reintroduce carga WAL y Disk I/O en Postgres (regresión directa de `supabase/migrations/20261220_disk_io_realtime.sql`) y obliga a replicar filtrado por médico/rol en el cliente.
*   **Motivo de rechazo:** Descartada por el autor: no se agregan tablas a `supabase_realtime`; se adopta polling cada 25s (con jitter 22–28s) solo con pestaña visible sobre `COUNT(*)` indexado.

### Alternativa B: Redis Pub/Sub + SSE o caché Redis con invalidación cruzada en V1

*   **Pros:** Latencia sub-segundo (SSE) o menor lectura en Postgres (caché Redis).
*   **Cons:** SSE mantiene sockets HTTP abiertos permanentes en Railway/Vercel; el caché Redis con hooks de invalidación en `prescripciones_service.py` acopla dos dominios sin evidencia de cuello de botella para dos `COUNT(*)` indexados.
*   **Motivo de rechazo:** Descartada tras revisión Zoom Out y aprobación del autor: `COUNT(*)` indexado directo en Postgres elimina acoplamiento y complejidad en V1, dejando caché/SSE como optimización futura si las métricas lo justifican.

### Alternativa C: BFF polimórfico (`GET /bandeja` / `BandejaItemUnificado`) o vista `UNION ALL` con `prescripciones_electronicas`

*   **Pros:** Mezcla pedidos y firmas en una misma lista cronológica.
*   **Cons:** Rompe paginación simple, obliga a duplicar 626 líneas de `BandejaFirmaMedicaDrawer` (selección en lote, `ModalSesionGeclisa`, confirmación de reasignación) y arriesga regresiones de permisos.
*   **Motivo de rechazo:** Descartada tras revisión Zoom Out: se adopta un Drawer global con 2 pestañas (`Pedidos` | `Firmas`) que embebe `BandejaFirmaMedicaDrawer` y mantiene `GET /api/pendientes-medicos/pedidos` simple y paginado.

### Alternativa D: Transactional Outbox + worker/cron reconciliador para WhatsApp

*   **Pros:** Garantía formal de entrega con reintentos automáticos en segundo plano.
*   **Cons:** Introduce nueva tabla de cola y worker/cron innecesario para el volumen administrativo diario de una clínica.
*   **Motivo de rechazo:** Descartada tras revisión Zoom Out: `FastAPI BackgroundTasks` + `wa_intento_at` + `UPDATE` atómico condicional en `reintentar-whatsapp` (con ventana de 2 min para huérfanos) cubre concurrencia y recuperación sin infraestructura adicional.

### Alternativa E: Navegar por URL a `/historias-clinicas?paciente=...` al abrir un pedido

*   **Pros:** Evita montar `ModalHistoriaClinica` globalmente.
*   **Cons:** Desmonta la pantalla actual del médico (Agenda, Mis Pacientes, Quirófano, Chat).
*   **Motivo de rechazo:** Descartada por el autor: se monta `GlobalHceModalProvider` lazy en `AppLayoutWrapper.tsx`.

### Alternativa F: Aislamiento lógico por columna (`es_entorno_prueba`) en la base de datos

*   **Pros:** Oculta filas de prueba a nivel de query si producción ya mostrara la UI.
*   **Cons:** Agrega filtrado en todas las queries mientras `main` todavía no expone esta UI.
*   **Motivo de rechazo:** Descartada por el autor: pruebas acotadas a paciente/usuarios de prueba con limpieza SQL previa al merge y guardia *fail-closed* `WHATSAPP_TEST_ALLOWLIST` en backend.

--------------------------------------------------------------------------------

## Non-Functional Requirements

*   **Seguridad y Privacidad (Ley 25.326 / Ley 27.553):** RLS habilitado (deny-all para `anon`/`authenticated`) en las 3 tablas nuevas; acceso exclusivo vía FastAPI con Bearer JWT y matriz RBAC + ownership estricta. WhatsApp usa plantilla Utility aprobada con nombre del paciente y aviso administrativo genérico sin diagnósticos.
*   **Rendimiento y Disk I/O:** Cero tablas agregadas a `supabase_realtime`. `GET /resumen` ejecuta `COUNT(*)` sobre índices compuestos y parciales en Postgres; el polling cliente (25s con jitter 22–28s) se pausa cuando la pestaña no está visible.
*   **Despliegue seguro y Rollback:** Migración SQL aditiva (`CREATE TABLE IF NOT EXISTS`, `ON CONFLICT DO NOTHING`). Los médicos con `prescripciones:ver` conservan acceso inmediato a la pestaña `Firmas` aunque aún no tengan `pendientes-medicos:ver`. Rollback sin cambios destructivos deshabilitando permisos o revirtiendo la rama. En entornos no productivos, la guardia *fail-closed* `WHATSAPP_TEST_ALLOWLIST` bloquea envíos a pacientes reales.

## Future Improvements

*   **Caché Redis o SSE sobre Redis Pub/Sub:** Si métricas de producción muestran presión de lectura en `GET /resumen`, agregar caché Redis o SSE sin cambiar el contrato HTTP.
*   **Notificación proactiva de demoras:** Resumen matutino a coordinación/médicos cuando existan pedidos con `dias_demora >= 2`.
*   **Creación contextual con `turno_id`:** Accesos pre-cargados con `paciente_id` y `turno_id` desde filas de `Agenda Geclisa`, `Mis Pacientes` y `ChatInbox`.

--------------------------------------------------------------------------------

## Detailed Implementation Plan

### Target Files to Create/Modify

#### 1. `supabase/migrations/20261225_pendientes_medicos_y_auditoria.sql` (Create)

*   **Type / Scope**: Migración SQL aditiva (Supabase Postgres).
*   **Proposed Changes**:
    *   Insertar módulo `'pendientes-medicos'` en `public.modulos` (`ON CONFLICT (codigo) DO UPDATE`) antes de sembrar `rol_permisos` para `admin` (`ON CONFLICT DO NOTHING`).
    *   Crear `tipos_pedido_medico`, `pedidos_medicos` (con FKs en `paciente_id`, `tipo_pedido_id`, `medico_asignado_id`, `creado_por_usuario_id`, `resuelto_por_usuario_id`, campos `wa_telefono_destino`, `wa_aviso_texto`, `wa_intento_at`, y constraints `CHECK`) y `pedidos_medicos_auditoria` (`ON DELETE RESTRICT`, FKs en `medico_anterior_id`, `medico_nuevo_id`, `actor_usuario_id`).
    *   Habilitar `ENABLE ROW LEVEL SECURITY` en las 3 tablas con política deny-all para `anon, authenticated`.
    *   Crear índices compuestos, índice parcial en `prescripciones_electronicas(prestador_asignado_id) WHERE estado = 'borrador_pendiente'`, trigger `updated_at`, funciones RPC SQL atómicas (`transicionar_pedido_medico`, `reasignar_pedido_medico`) y seed idempotente de los 8 tipos base. No agrega ninguna tabla a `supabase_realtime`.

#### 2. `.env.example` (Modify)

*   **Type / Scope**: Configuración de entorno.
*   **Proposed Changes**: Documentar `APP_ENV` (`production` vs `staging`/`development`) y `WHATSAPP_TEST_ALLOWLIST` (lista separada por comas de teléfonos habilitados en entornos no productivos; *fail-closed* si `APP_ENV != "production"`).

#### 3. `backend/app/auth.py` (Modify)

*   **Type / Scope**: Autenticación y RBAC (FastAPI).
*   **Proposed Changes**: Generalizar `resolve_authenticated_rbac_actor` con parámetro `modulo_codigo: str = "mis-pacientes"` y bypass explícito para `admin`/`superadmin` (rellenando todos los permisos del módulo), preservando compatibilidad con `mis_pacientes_router.py`.

#### 4. `backend/app/schemas/pendientes_medicos.py` (Create)

*   **Type / Scope**: Contratos Pydantic v2.
*   **Proposed Changes**: Definir `TipoPedidoCreate`, `TipoPedidoUpdate`, `PedidoMedicoCreate` (`paciente_id`, `tipo_pedido_id`, `medico_asignado_id`, `detalle`, `turno_id?`), `PedidoEstadoUpdate` (`estado`, `motivo?`, `detalle_corregido?`, `enviar_whatsapp?`, `telefono_confirmado?`), `PedidoReasignarRequest` (`medico_asignado_id`, `motivo?`), `ResumenPendientesResponse`, `PedidoListadoItem` (con `dias_demora`, `es_demorado`, metadatos de paciente y `wa_estado`), `PedidosPaginadosResponse` (`items`, `total`, `limit`, `offset`) y `AuditoriaEventoResponse`.

#### 5. `backend/app/services/pendientes_medicos_service.py` (Create)

*   **Type / Scope**: Servicio de dominio, transacciones RPC y despacho WhatsApp.
*   **Proposed Changes**:
    *   CRUD de `tipos_pedido_medico` (`codigo` inmutable, baja lógica `activo = false`).
    *   `obtener_resumen_pendientes(actor)` ejecutando `COUNT(*)` indexado directo en Postgres según permisos reales del actor (médico, recepción o híbrido/admin).
    *   `listar_pedidos(actor, filtros, limit, offset)` con paginación SQL, ventana default 30 días en `seguimiento_todos`, pre-resolución de `paciente_q` en `pacientes` y cálculo de `dias_demora` en `America/Argentina/Buenos_Aires`.
    *   Creación con deduplicación corta (30s) + RPC atómica para transiciones (`pendiente`, `observado`, `hecho`, `cancelado`) y reasignación.
    *   Despacho WhatsApp en `BackgroundTasks` vía `WhatsAppCloudClient(line="estudios")` + `get_whatsapp_estudios_credentials()` + `normalize_to_meta_e164` + plantilla `comunicacion_asistencial_paciente_v1` (`es_AR`), guardia *fail-closed* `WHATSAPP_TEST_ALLOWLIST`, registro en tabla `mensajes` vía `guardar_mensaje(conversacion_id=get_or_create_conversacion(paciente_id), linea="linea_2", ...)`, y lock SQL atómico con ventana de 2 minutos en `reintentar_whatsapp`.

#### 6. `backend/app/routers/pendientes_medicos_router.py` (Create)

*   **Type / Scope**: Router FastAPI (`/api/pendientes-medicos`).
*   **Proposed Changes**: Exponer `GET /resumen`, `GET /pedidos`, `POST /pedidos`, `PATCH /pedidos/{id}/estado`, `PATCH /pedidos/{id}/reasignar`, `POST /pedidos/{id}/reintentar-whatsapp`, `GET /pedidos/{id}/auditoria`, `GET /tipos`, `POST /tipos`, `PATCH /tipos/{id}` aplicando exactamente la matriz RBAC + ownership de la sección 4 (usando `require_module_permission` y `require_any_module_permission`), inyectando `BackgroundTasks` en `PATCH /estado` y `POST /reintentar-whatsapp`, y mapeando `403`, `404`, `409` y `422`.

#### 7. `backend/app/main.py` (Modify)

*   **Type / Scope**: Registro de router FastAPI.
*   **Proposed Changes**: Importar y registrar `pendientes_medicos_router` en `app.include_router(...)`.

#### 8. `frontend/src/config/modules.ts` y `frontend/src/app/ajustes/roles/page.tsx` (Modify)

*   **Type / Scope**: Catálogo RBAC para Ajustes > Roles.
*   **Proposed Changes**: Agregar módulo `pendientes-medicos` (`ver`, `crear`, `resolver`, `reasignar`, `ver_todos`, `configurar_catalogo`) y acción `ver_tipos_pedido_medico` en `ajustes` dentro de `modules.ts`; asegurar que el icono declarado exista en `ICON_MAP` de `roles/page.tsx`.

#### 9. `frontend/src/lib/pendientesMedicosApi.ts` (Create)

*   **Type / Scope**: Cliente HTTP tipado (TypeScript).
*   **Proposed Changes**: Envolver los endpoints de `/api/pendientes-medicos` con `apiFetch` / `getAuthHeaders` y tipos espejo de los esquemas Pydantic.

#### 10. `frontend/src/context/GlobalHceModalContext.tsx` (Create)

*   **Type / Scope**: Contexto React + host global lazy de Historia Clínica.
*   **Proposed Changes**: Exponer `openPatientHce(pacienteId, onAfterClose?)`, hidratar desde Supabase (`pacientes`) los campos exactos requeridos por `ModalHistoriaClinicaProps['paciente']` con estado de carga/error, evitar apertura simultánea duplicada y montar `ModalHistoriaClinica` con `next/dynamic(..., { ssr: false })`.

#### 11. `frontend/src/hooks/usePendientesResumen.ts` (Create)

*   **Type / Scope**: Hook React de polling condicionado a visibilidad.
*   **Proposed Changes**: Consultar `GET /api/pendientes-medicos/resumen` solo si el usuario tiene permisos en `pendientes-medicos` o `prescripciones:ver`, cada 25s con jitter (22–28s) mientras `document.visibilityState === 'visible'`, refrescando en `visibilitychange` y exponiendo `refreshResumen()`.

#### 12. `frontend/src/components/pendientes/GlobalTopBar.tsx` (Create)

*   **Type / Scope**: Barra superior global condicional.
*   **Proposed Changes**: Retornar `null` si el usuario no tiene permisos en `pendientes-medicos` ni `prescripciones:ver`. Reservar `pl-14 lg:pl-4` en móvil por el menú fijo de `Navigation.tsx`. Mostrar `+ Nuevo pedido` (si tiene `crear`) y el badge unificado (con desglose de pendientes, firmas, observados y demorados).

#### 13. `frontend/src/components/pendientes/ModalCrearPedidoMedico.tsx` (Create)

*   **Type / Scope**: Modal global de creación rápida.
*   **Proposed Changes**: Buscador de pacientes con debounce contra `pacientes` (nombre/DNI, límite 15), selector de tipos activos (`GET /api/pendientes-medicos/tipos`), selector de médicos activos (`prestadores` con `activo = true`) y campo `detalle`. Dispara `refreshResumen()` al guardar.

#### 14. `frontend/src/components/prescripciones/BandejaFirmaMedicaDrawer.tsx` (Modify) y `frontend/src/components/pendientes/BandejaPendientesMedicosDrawer.tsx` (Create)

*   **Type / Scope**: Drawer global de 2 pestañas (`Pedidos` | `Firmas`).
*   **Proposed Changes**: Extraer el contenido interno de `BandejaFirmaMedicaDrawer` (manteniendo intacta su lógica de firma individual/en lote, confirmación de reasignación y `ModalSesionGeclisa`) para embeberlo en la pestaña `Firmas` de `BandejaPendientesMedicosDrawer`. En la pestaña `Pedidos`, renderizar las vistas `Mis Pendientes`, `Observados` y `Seguimiento` (paginada) con acciones `Abrir HC`, `Hecho` (con toggle WhatsApp deshabilitado si no hay teléfono), `Observar`, `Reenviar`, `Reasignar`, `Cancelar`, `Reintentar WhatsApp` y línea temporal de auditoría.

#### 15. `frontend/src/components/AppLayoutWrapper.tsx` y `frontend/src/components/Navigation.tsx` (Modify)

*   **Type / Scope**: Shell autenticado y navegación lateral.
*   **Proposed Changes**: En `AppLayoutWrapper.tsx`, montar `GlobalHceModalProvider`, `GlobalTopBar` (debajo de `UrgentSurgeryGlobalBanner`), `BandejaPendientesMedicosDrawer` y `ModalCrearPedidoMedico`. En `Navigation.tsx`, retirar el botón/drawer duplicado de `BandejaFirmaMedicaDrawer` (los médicos conservan acceso inmediato vía `GlobalTopBar` con `prescripciones:ver`).

#### 16. `frontend/src/components/settings/TiposPedidoMedicoSettingsCard.tsx` (Create) y `frontend/src/app/ajustes/page.tsx` (Modify)

*   **Type / Scope**: Administración de catálogo en Ajustes.
*   **Proposed Changes**: Tarjeta CRUD para listar, crear, editar, ordenar, activar/desactivar tipos y configurar `permite_whatsapp` + `whatsapp_mensaje_default`. Registrar la pestaña `tipos_pedido_medico` en `TAB_PERMISSION_MAP` (`ajustes:ver_tipos_pedido_medico`) y en `isTabAllowed` aceptando también `pendientes-medicos:configurar_catalogo`.

#### 17. `backend/tests/test_pendientes_medicos_service.py`, `backend/tests/test_pendientes_medicos_router.py` y `frontend/src/hooks/__tests__/usePendientesResumen.test.ts` (Create)

*   **Type / Scope**: Tests unitarios y de integración.
*   **Proposed Changes**: Cubrir transiciones válidas/inválidas (`409`), motivo obligatorio 3–280 chars (`422`), `404` por IDs inexistentes o tipo inactivo, deduplicación en `POST /pedidos`, cálculo de `dias_demora` en timezone AR, matriz RBAC y ownership (`403`), `/resumen` para médico/recepción/híbrido/admin, `BackgroundTasks` WhatsApp desacoplado, lock atómico de reintento (`409` en concurrencia y recuperación >2 min), bloqueo *fail-closed* de `WHATSAPP_TEST_ALLOWLIST`, y pausa/reanudación por `visibilitychange` en `usePendientesResumen`.

### Verification Plan

*   **Backend Unit & Router Tests:** `pytest backend/tests/test_pendientes_medicos_service.py backend/tests/test_pendientes_medicos_router.py -v`.
*   **Python Syntax Check:** `python -m py_compile backend/app/auth.py backend/app/schemas/pendientes_medicos.py backend/app/services/pendientes_medicos_service.py backend/app/routers/pendientes_medicos_router.py backend/app/main.py`.
*   **Frontend Typecheck, Lint & Build:** `cd frontend; npm run lint; npm run build`.
*   **Verificación E2E en Railway `rama_pruebas` + Vercel Preview:**
    1. Verificar en Railway `rama_pruebas`: `APP_ENV=staging` y `WHATSAPP_TEST_ALLOWLIST=<telefono_paciente_prueba_33516799>`.
    2. Aplicar migración SQL aditiva en Supabase y confirmar RLS activo en las 3 tablas y 0 tablas nuevas en `supabase_realtime`.
    3. Validar que un médico con `prescripciones:ver` (sin `pendientes-medicos:ver`) sigue viendo y usando la pestaña `Firmas` sin regresión.
    4. Habilitar permisos `pendientes-medicos:*` para los roles de prueba y ejecutar los 7 CUJs completos con el paciente de prueba DNI `33516799`, más 1 caso de bloqueo `simulado_test` con un teléfono fuera de allowlist.
    5. Limpiar datos de prueba antes de abrir PR a `main`:
       ```sql
       DELETE FROM pedidos_medicos_auditoria WHERE pedido_id IN (
         SELECT p.id FROM pedidos_medicos p JOIN pacientes pac ON pac.id = p.paciente_id WHERE pac.dni = '33516799'
       );
       DELETE FROM pedidos_medicos WHERE paciente_id IN (SELECT id FROM pacientes WHERE dni = '33516799');
       ```

--------------------------------------------------------------------------------

*Drafted & Remediated with EGM*
