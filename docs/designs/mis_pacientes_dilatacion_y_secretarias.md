# Flujo de Dilatación y Acceso Multi-Médico de Secretarias en Mis Pacientes

*   **Author:** malko
*   **Status:** Ready for Implementation (Resolved)
*   **Date:** 2026-12-25

--------------------------------------------------------------------------------

## Overview

Esta mejora incorpora en `/mis-pacientes` un flujo de coordinación de dilatación pupilar entre consultorios médicos y el personal de atención al paciente (secretarias), eliminando las llamadas telefónicas para avisar gotas o mediciones listas. Los estados de dilatación (`DILATANDO`, `DILATAR_CON_CICLO`, `DILATADO` y limpieza del estado) viven únicamente en Supabase (`public.turnos_dilatacion`) con actualización en vivo mediante Supabase Realtime y un cronómetro que corre desde la primera gota y registra además el tiempo transcurrido hasta `DILATADO`.

En la fila del turno (`TurnoMedicoRow.tsx`), se consolida un único botón **Estado** (popover/modal con `En curso [Geclisa]`, `DILATANDO`, `DILATAR_CON_CICLO`, `DILATADO` y `Quitar estado`) y se traslada **No atendido** (revertir `Atendido` → `En espera` en Geclisa) dentro de `ModalDetalleTurno.tsx`. Para las secretarias, se agregan dos permisos RBAC que habilitan una bandeja compartida **"En dilatación"** (autosuficiente desde Supabase, sin requerir `geclisa_pre_id` ni sesión individual de Geclisa) y un selector de prestador (`geclisa_pre_id`) multi-médico en modo solo lectura.

## The Problem

1. **Dependencia del teléfono entre consultorio y sala de espera**: Hoy no existe señal visual compartida en el CRM para avisar que el médico colocó la primera gota (`DILATANDO` o `DILATAR_CON_CICLO`) ni para avisar al médico que el paciente ya está dilatado/medido (`DILATADO`), generando interrupciones y tiempos muertos.
2. **Acciones de baja frecuencia y saturación horizontal en `TurnoMedicoRow.tsx`**: La fila fija de `lg:h-[68px]` actualmente ocupa espacio con **No atendido** (acción correctiva poco frecuente que en Geclisa revierte `Atendido` → `En espera`) y no ofrece estado de dilatación.
3. **Bloqueo de acceso para secretarias en `/mis-pacientes`**: `mis_pacientes_router.py` exige un registro activo en `prestadores` con `geclisa_pre_id` y sesión JWT individual de Geclisa, bloqueando con `403` cualquier `pre_id` ajeno. Darles `mis-pacientes:ver` hoy las deja atrapadas en la pantalla de perfil pendiente de vinculación.

## Goals

*   **G1 — Coordinación visual en vivo sin llamadas**: Permitir cambiar libremente entre `DILATANDO`, `DILATAR_CON_CICLO`, `DILATADO` y `Quitar estado`, propagando cada cambio en tiempo real vía Supabase Realtime filtrado por fecha.
*   **G2 — Cronómetro dual de dilatación**: Al pasar a `DILATANDO` o `DILATAR_CON_CICLO` fijar `iniciado_at`; al pasar a `DILATADO` fijar `dilatado_at`, mantener el cronómetro corriendo desde `iniciado_at` y mostrar también cuánto tardó hasta `DILATADO` (`dilatado_at - iniciado_at`).
*   **G3 — Fila limpia sin romper `lg:h-[68px]`**: Dejar en `TurnoMedicoRow.tsx` 4 botones (`Detalle`, `Estado`, `Atendido`, `Historia Clínica`), mostrar un badge compacto de dilatación con tooltip detallado, y mover **No atendido** dentro de `ModalDetalleTurno.tsx`.
*   **G4 — Acceso de secretarias sin fricción ni riesgo de escritura cruzada**: Habilitar la bandeja **"En dilatación"** (pestaña inicial para secretarias, 100% Supabase) y un selector de prestador multi-médico solo lectura (`mis-pacientes:ver_agenda_otros`), manteniendo las mutaciones clínicas en Geclisa estrictamente bajo sesión médica individual y `pre_id` propio.
*   **G5 — Bajo impacto en Supabase Disk IO**: Usar `REPLICA IDENTITY DEFAULT` (sin `REPLICA IDENTITY FULL`), índice parcial `WHERE estado IS NOT NULL`, cero polling ni re-fetch a Geclisa ante eventos Realtime, y cronómetro 100% en cliente.

## Non-Goals

*   **NG1 — Escribir estados de dilatación en Geclisa**: Geclisa no tiene estos estados; viven exclusivamente en Supabase.
*   **NG2 — Mutaciones clínicas de Geclisa por secretarias**: Secretarias sin sesión médica propia no pueden ejecutar `Atendido`, `En curso`, `No atendido`, `filtros`, `privacidad` ni abrir `Historia Clínica` en agendas ajenas.
*   **NG3 — Alertas sonoras o notificaciones push/WhatsApp**: El alcance es actualización visual en vivo en pantalla.
*   **NG4 — Modificar el flujo existente de `Agenda Geclisa` o `RecepcionPacientesDia`**.

## Open Questions

*   **Q1 (Prerequisito Fase 0) — Permiso del token técnico en Geclisa para leer agendas de otros `preId`**: Antes de codificar `_require_agenda_reader_context`, ejecutar una única prueba HTTP con el token técnico de `geclisa_client` contra el endpoint de turnos y `servicios/{preId}` de un `pre_id` ajeno en Centrovisión. Si responde `200`, implementar únicamente esa ruta; solo si responde `403` diseñar un fallback read-only alternativo.

## Critical User Journeys (CUJs)

### CUJ 1: Médico inicia dilatación o ciclo desde consultorio

*   **Given**: El médico está autenticado en `/mis-pacientes` (pestaña **Mi agenda**) viendo sus turnos del día.
*   **When**: Hace clic en el botón **Estado** de una fila y elige `DILATANDO` o `DILATAR_CON_CICLO`.
*   **Then**: El backend guarda el estado y un snapshot mínimo del turno (`paciente_nombre`, `hora_turno`, `prestador_nombre`, `ubic_id`, `ubicacion_nombre`, `cons_id`, `consultorio_nombre`) en `public.turnos_dilatacion` fijando `iniciado_at = now()`, la fila muestra el badge compacto con minutos corriendo y el cambio aparece en vivo en la bandeja de las secretarias.

### CUJ 2: Secretaria marca `DILATADO` desde la bandeja compartida

*   **Given**: La secretaria tiene `mis-pacientes:ver` y `mis-pacientes:gestionar_dilatacion` (sin `geclisa_pre_id` ni sesión Geclisa) y abre `/mis-pacientes`, aterrizando en la pestaña **En dilatación**.
*   **When**: Filtra por sede o médico, ve el paciente en `DILATAR_CON_CICLO` o `DILATANDO`, y lo cambia a `DILATADO`.
*   **Then**: Se fija `dilatado_at = now()` conservando `iniciado_at`. El cronómetro sigue contando desde la primera gota y además muestra cuánto tardó en dilatar (`dilatado_at - iniciado_at`). El médico ve el cambio en vivo en su fila en otro color y lo llama a consultorio.

### CUJ 3: Secretaria consulta la agenda de un médico con selector de prestador

*   **Given**: La secretaria tiene además `mis-pacientes:ver_agenda_otros`.
*   **When**: Cambia a la pestaña **Agenda por médico** y selecciona un prestador en el selector.
*   **Then**: El backend consulta la agenda en modo solo lectura (`readOnly: true`) con el token técnico de Geclisa (reutilizando caché Redis L2 y el mamparo de concurrencia `GeclisaBulkheadFull`), oculta los botones de mutación clínica de Geclisa (`En curso`, `Atendido`, `Historia Clínica`), deshabilita el doble clic de fila y mantiene habilitado **Detalle** y el botón **Estado** (solo dilatación).

### CUJ 4: Médico marca `Atendido` o revierte `Atendido` desde `Detalle`

*   **Given**: El paciente fue atendido en consultorio.
*   **When**: El médico marca **Atendido** (o hace doble clic en la fila para abrir Historia Clínica, lo cual invoca implícitamente `POST /api/mis-pacientes/atendido`), o abre **Detalle** y pulsa **No atendido (Revertir a En espera)**.
*   **Then**: Al marcar `Atendido` desde el CRM, el backend limpia automáticamente el estado activo en `public.turnos_dilatacion` (`estado = NULL, cleared_at = now(), cleared_reason = 'atendido'`), retirando al paciente de la bandeja de secretarias en vivo. Si el médico ejecuta **No atendido**, revierte `Atendido` → `En espera` en Geclisa y **no** resucita una fila de dilatación previamente limpiada.

## Technical Plan (Architecture)

### 1. Flujo de datos y componentes

```mermaid
flowchart LR
  subgraph UI["Frontend (/mis-pacientes)"]
    Doc["Vista Médico\n(Mi agenda)"]
    Sec["Vista Secretaria\n(En dilatación / Agenda por médico)"]
    Pop["Popover/Modal\nEstado"]
    Det["ModalDetalleTurno\n(+ No atendido)"]
    Timer["Clock compartido\n(nowMs 30s)"]
  end

  subgraph API["Backend FastAPI (mis_pacientes_router.py)"]
    D_Phy["_require_physician_geclisa_session\n(JWT Geclisa individual + pre_id propio)"]
    D_Read["_require_agenda_reader_context\n(ver_agenda_otros + token técnico)"]
    D_Dil_R["_require_dilatacion_reader\n(ver / gestionar_dilatacion / médico)"]
    D_Dil_W["_require_dilatacion_writer\n(gestionar_dilatacion / médico propio)"]
    EP_Dil_G["GET /api/mis-pacientes/dilatacion"]
    EP_Dil_P["POST /api/mis-pacientes/dilatacion"]
    EP_Ate["POST /api/mis-pacientes/atendido\n(+ auto-clear dilatación)"]
    EP_Pre["GET /api/mis-pacientes/prestadores"]
    EP_Tur["GET /api/mis-pacientes/turnos"]
  end

  subgraph Data["Persistencia y Externa"]
    SB[("Supabase Postgres\npublic.turnos_dilatacion\n+ public.prestadores\n+ RPC set_turno_dilatacion")]
    RT(("Supabase Realtime\npostgres_changes\nfecha=eq.YYYY-MM-DD"))
    RD[("Redis L2\nmp:turnos:{pre_id}:*")]
    GC["Geclisa API"]
  end

  Doc --> Pop
  Sec --> Pop
  Pop -->|"DILATANDO / DILATAR_CON_CICLO\nDILATADO / Quitar"| EP_Dil_P
  Pop -->|"En curso [Geclisa]"| D_Phy
  Doc --> EP_Ate
  Det --> D_Phy
  Doc --> EP_Tur
  Sec --> EP_Tur
  Sec --> EP_Pre
  Sec --> EP_Dil_G
  EP_Dil_G --> D_Dil_R --> SB
  EP_Dil_P --> D_Dil_W --> SB
  EP_Ate --> D_Phy --> GC
  EP_Ate --> SB
  EP_Pre --> D_Read
  EP_Pre --> SB
  EP_Tur --> D_Read --> RD --> GC
  SB --> RT
  RT --> Doc
  RT --> Sec
  Timer --> Doc
  Timer --> Sec
```

### 2. Modelo de datos en Supabase (`public.turnos_dilatacion`)

Los estados de dilatación viven exclusivamente en Supabase. La columna `fecha` (`date`, `YYYY-MM-DD`) corresponde siempre a la fecha operativa en zona horaria local de la clínica (`America/Argentina/Buenos_Aires`), nunca a `date.today()` en UTC. Como existen turnos sin `turnoId` (por ejemplo, `sinturno_enespera` que solo posee `meId`), la identidad del registro usa una clave determinística `slot_key`:

- Si existe `turnoId > 0`: `slot_key = "turno:{turnoId}"`.
- Si no existe `turnoId` y existe `meId > 0`: `slot_key = "me:{meId}"`.

| Columna | Tipo | Restricción / Descripción |
|---|---|---|
| `id` | `uuid` | PK, `gen_random_uuid()` |
| `fecha` | `date` | `NOT NULL` (día de la agenda en `America/Argentina/Buenos_Aires`) |
| `slot_key` | `text` | `NOT NULL` (`turno:{id}` o `me:{id}`) |
| `turno_id` | `bigint` | Nullable |
| `me_id` | `bigint` | Nullable |
| `ficha_id` | `bigint` | Nullable (trazabilidad operativa) |
| `geclisa_pre_id` | `integer` | `NOT NULL` |
| `estado` | `text` | Nullable; `CHECK (estado IS NULL OR estado IN ('DILATANDO', 'DILATAR_CON_CICLO', 'DILATADO'))` |
| `iniciado_at` | `timestamptz` | Nullable; se fija al entrar a `DILATANDO` o `DILATAR_CON_CICLO` si estaba vacío |
| `dilatado_at` | `timestamptz` | Nullable; se fija al pasar a `DILATADO` |
| `cleared_at` | `timestamptz` | Nullable; se fija al quitar estado o marcar `Atendido` |
| `cleared_reason` | `text` | Nullable (`'manual'`, `'atendido'`) — trazabilidad operativa |
| `paciente_nombre` | `text` | `NOT NULL` (snapshot para bandeja de secretarias sin consultar Geclisa) |
| `hora_turno` | `text` | Nullable |
| `prestador_nombre` | `text` | Nullable |
| `ubic_id` | `integer` | Nullable |
| `ubicacion_nombre` | `text` | Nullable |
| `cons_id` | `integer` | Nullable |
| `consultorio_nombre` | `text` | Nullable |
| `updated_by` | `uuid` | Nullable (`usuarios_perfil.id`) |
| `updated_at` | `timestamptz` | `NOT NULL DEFAULT now()` |

**Índices y restricciones**:
- `UNIQUE (fecha, slot_key)` para permitir `UPSERT` idempotente desde cualquier médico o secretaria.
- Índice parcial para la bandeja activa: `CREATE INDEX idx_turnos_dilatacion_activos ON public.turnos_dilatacion (fecha, geclisa_pre_id) WHERE estado IS NOT NULL;`.

**Seguridad (RLS), soft-clear y publicación Realtime**:
- RLS habilitada en `public.turnos_dilatacion`.
- Política de `SELECT` para usuarios `authenticated` usando un predicado SQL `STABLE` sobre `auth.uid()` alineado al esquema existente (`usuarios_perfil` + `rol_permisos` para `mis-pacientes:ver` o `mis-pacientes:gestionar_dilatacion`), sin introducir JWT claims custom. `anon` no tiene acceso.
- **Sin políticas de `INSERT`/`UPDATE`/`DELETE` directas desde el cliente**: toda mutación pasa por FastAPI (`service_role`).
- **Solo soft-clear (`estado = NULL`)**: los `DELETE` duros están prohibidos sobre `public.turnos_dilatacion`, garantizando que con `REPLICA IDENTITY DEFAULT` (sin `REPLICA IDENTITY FULL` para proteger Disk IO en Supabase) cada `UPDATE` incluya `slot_key` en `payload.new`.
- Se agrega la tabla a la publicación `supabase_realtime`.

### 3. Reglas de transición atómicas (RPC SQL) y cronómetro dual

Las transiciones son libres entre estados y se ejecutan de forma **atómica en Postgres** mediante la función `public.set_turno_dilatacion(...)` (invocada vía `supabase.rpc(...)` por FastAPI `service_role`), evitando carreras entre médico y secretaria o sobrescritura del snapshot con valores nulos/parciales:

- **Merge del snapshot**: en `ON CONFLICT (fecha, slot_key) DO UPDATE`, cada columna del snapshot usa `COALESCE(EXCLUDED.col, turnos_dilatacion.col)`. Al insertar una fila nueva, `paciente_nombre` no vacío y `geclisa_pre_id` son obligatorios.
- **`DILATANDO` o `DILATAR_CON_CICLO`**:
  - Si `turnos_dilatacion.estado IS NULL` o `turnos_dilatacion.iniciado_at IS NULL`, fija `iniciado_at = now()`.
  - Si ya estaba en estado activo con `iniciado_at`, **preserva `iniciado_at`**.
  - Limpia `dilatado_at = NULL`, `cleared_at = NULL`, `cleared_reason = NULL`.
- **`DILATADO`**:
  - Conserva `iniciado_at` (o `now()` si no existía).
  - Fija `dilatado_at = COALESCE(turnos_dilatacion.dilatado_at, now())` cuando ya estaba en `DILATADO` (idempotente ante doble clic); si entra desde otro estado, fija `dilatado_at = now()`.
  - Limpia `cleared_at = NULL`, `cleared_reason = NULL`.
- **`QUITAR` (`estado = null`)**:
  - Deja `estado = NULL`, `cleared_at = now()`, `cleared_reason = 'manual'`.
  - Conserva `iniciado_at` y `dilatado_at` para trazabilidad del día (el índice parcial `WHERE estado IS NOT NULL` la retira de la bandeja activa).
- **Ortogonalidad con Geclisa**: `En curso [Geclisa]` y los estados de dilatación son ortogonales. `Quitar estado` limpia **solo** Supabase; no revierte `En curso` en Geclisa. `No atendido` (`Atendido` → `En espera`) **no** resucita una fila previamente limpiada.

**Visualización del tiempo (100% cliente)**:
- Un único `setInterval` compartido a nivel de página actualiza `nowMs` cada 30 segundos (evita N timers por fila).
- Toda diferencia de tiempo se acota con `Math.max(0, nowMs - startMs)` para evitar valores negativos ante desvío de reloj local.
- En `DILATANDO` / `DILATAR_CON_CICLO`: muestra `total = nowMs - iniciado_at` (ej. `14 min`).
- En `DILATADO`: mantiene corriendo el total desde `iniciado_at` y muestra el corte hasta dilatación (`dilatado_at - iniciado_at`), por ejemplo `Dilatado 18m • Total 24m` en la bandeja o en el tooltip de la fila compacta.

### 4. Permisos RBAC y separación de dependencias en FastAPI

Se agregan dos permisos en el esquema `modulos` / `permisos` / `rol_permisos` existente (sin bypass de admin):

- `mis-pacientes:ver` (existente): acceso de lectura a `/mis-pacientes`.
- `mis-pacientes:gestionar_estado` (existente): mutaciones clínicas en Geclisa (`en-curso/marcar`, `en-curso/cerrar`, `atendido`, `no-atendido`, apertura HC).
- `mis-pacientes:configurar_filtros` (existente): guardar filtros y nivel de privacidad en Geclisa (`POST /api/mis-pacientes/filtros`, privacidad).
- `mis-pacientes:gestionar_dilatacion` (**nuevo**): mutar estados en `public.turnos_dilatacion` (y acceso a la bandeja **"En dilatación"** sin requerir `geclisa_pre_id` ni sesión Geclisa).
- `mis-pacientes:ver_agenda_otros` (**nuevo**): listar prestadores y consultar agenda de cualquier `pre_id` en modo solo lectura con el token técnico de Geclisa.

En `backend/app/auth.py` se agrega un helper reutilizable (alineado a `PhysicianContext` / `resolve_authenticated_physician`) que resuelve el usuario autenticado con `usuario_perfil_id`, permisos efectivos y `geclisa_pre_id` opcional sin exigir fila en `prestadores`.

En `backend/app/routers/mis_pacientes_router.py`:
- **`_require_physician_geclisa_session`** (sin cambios): exige `resolve_authenticated_physician(...)` + token JWT individual de Geclisa y `_assert_same_pre_id`. Protege todas las mutaciones clínicas (`POST /en-curso/marcar`, `POST /en-curso/cerrar`, `POST /atendido`, `POST /no-atendido`, `POST /filtros`, privacidad y validación HC).
- **`_require_dilatacion_reader`** (**nueva**): para `GET /api/mis-pacientes/dilatacion`; exige `mis-pacientes:ver`, `mis-pacientes:gestionar_dilatacion` o médico con `geclisa_pre_id`.
- **`_require_dilatacion_writer`** (**nueva**): para `POST /api/mis-pacientes/dilatacion`; exige `mis-pacientes:gestionar_dilatacion` **o** médico con `geclisa_pre_id` mutando únicamente su propio `geclisa_pre_id`.
- **`_require_agenda_reader_context`** (**nueva**): para `GET /api/mis-pacientes/turnos` y `GET /api/mis-pacientes/prestadores`; si el usuario tiene `mis-pacientes:ver_agenda_otros` y pide un `pre_id` distinto al propio (o no tiene sesión Geclisa propia), rechaza `pre_id` faltante/inválido con `400`/`422`, consulta vía `geclisa_client` con token técnico (reutilizando caché Redis L2 `mp:turnos:{pre_id}:*` y mamparo `GeclisaBulkheadFull`) y devuelve `readOnly: true`.

### 5. Contratos de endpoints nuevos y modificados

| Endpoint | Dependencia | Contrato / Comportamiento |
|---|---|---|
| `GET /api/mis-pacientes/dilatacion?fecha=YYYY-MM-DD` | `_require_dilatacion_reader` | Devuelve `{ items: TurnoDilatacionRecord[] }` con filas activas (`estado IS NOT NULL`) de esa fecha desde Supabase en una consulta indexada. No llama a Geclisa. |
| `POST /api/mis-pacientes/dilatacion` | `_require_dilatacion_writer` | Request Pydantic: `fecha` (`YYYY-MM-DD`), `geclisa_pre_id` (`int > 0`), `turno_id` (`Optional[int]`), `me_id` (`Optional[int]`), `ficha_id` (`Optional[int]`), `estado` (`'DILATANDO' \| 'DILATAR_CON_CICLO' \| 'DILATADO' \| null`), y snapshot opcional (`paciente_nombre`, `hora_turno`, `prestador_nombre`, `ubic_id`, `ubicacion_nombre`, `cons_id`, `consultorio_nombre`, con longitudes acotadas). Valida `turno_id > 0` o `me_id > 0` (si ambos faltan o son `<= 0` → `422`), exige `paciente_nombre` no vacío al insertar, calcula `slot_key`, invoca RPC `public.set_turno_dilatacion(...)` y devuelve la fila actualizada (`TurnoDilatacionRecord`). |
| `GET /api/mis-pacientes/prestadores` | `mis-pacientes:ver_agenda_otros` | Devuelve `{ items: PrestadorSelectorItem[] }` (`geclisa_pre_id`, `nombre`) de `public.prestadores` activos, con caché Redis/RAM clave `mp:prestadores_activos` (TTL `300s`, igual a `_CATALOG_CACHE_TTL`). |
| `GET /api/mis-pacientes/turnos` | `_require_agenda_reader_context` | Ruta real existente (`turnos-por-dia` solo es etiqueta de log). Acepta `pre_id` opcional para lectores con `ver_agenda_otros` (si no tienen `geclisa_pre_id` y lo omiten → `400`/`422`) y retorna bandera `readOnly: true` en modo lectura multi-médico. Sujeto a validación previa de **Q1** en Fase 0. |
| `POST /api/mis-pacientes/atendido` | `_require_physician_geclisa_session` | Se agrega `fecha: Optional[str]` a `TurnoEstadoActionRequest` (default: hoy en `America/Argentina/Buenos_Aires`), normalizando `0 -> None` para `turno_id`/`me_id`. Tras éxito en Geclisa, ejecuta un `UPDATE` best-effort: `WHERE fecha = :fecha AND estado IS NOT NULL AND (slot_key = :turno_key OR (:me_id IS NOT NULL AND me_id = :me_id))` seteando `estado = NULL, cleared_at = now(), cleared_reason = 'atendido'`. Si falla Supabase, registra warning (`dilatacion_autoclear_failed`) y no revierte el `200` de Geclisa. |

### 6. Suscripción Supabase Realtime en frontend

- Un único canal por pestaña activa de `/mis-pacientes`: `supabase.channel("dilatacion:{fecha}")`.
- Suscripción a `postgres_changes` con `event: '*'`, `schema: 'public'`, `table: 'turnos_dilatacion'`, `filter: 'fecha=eq.{fecha}'` (solo `INSERT`/`UPDATE`, ya que `DELETE` duros están prohibidos).
- Al cambiar de fecha, se desuscribe del canal anterior y se carga el snapshot inicial con `GET /api/mis-pacientes/dilatacion?fecha=...`.
- Un único `Map<string, TurnoDilatacionRecord>` indexado por `slot_key`, con **guard monotónico** para toda escritura (`GET`, `POST` o Realtime): solo aplica el registro entrante si `!existing || incoming.updated_at >= existing.updated_at`.
- Si `payload.new.estado` es no nulo, actualiza la clave `slot_key`; si `payload.new.estado` es `null`, la elimina del `Map`.
- **Resync al reconectar**: dentro del callback `SUBSCRIBED` tras una desconexión (`CHANNEL_ERROR`/`TIMED_OUT`), en el botón **Actualizar** y en `visibilitychange`, ejecuta `GET /api/mis-pacientes/dilatacion?fecha=...`.
- **No se ejecuta re-fetch a Geclisa**.

### 7. Arquitectura de UI (`/mis-pacientes`)

- **Orden de pestaña inicial según permisos**:
  1. Médico con `geclisa_pre_id` → **Mi agenda** (muestra **En dilatación** si también tiene `gestionar_dilatacion`).
  2. Usuario con `mis-pacientes:gestionar_dilatacion` (sin `geclisa_pre_id`) → **En dilatación**.
  3. Usuario con solo `mis-pacientes:ver_agenda_otros` → **Agenda por médico**.
  4. Usuario con solo `mis-pacientes:ver` → **En dilatación** (solo lectura).
- **Consolidación de `TurnoMedicoRow.tsx` (altura fija `lg:h-[68px]`)**:
  - Quedan **4 botones**: **Detalle**, **Estado** (abre `EstadoDilatacionPopover`), **Atendido**, **Historia Clínica**.
  - El botón **Estado** refleja el estado activo (dilatación o `En curso [Geclisa]`) con color distintivo y abre el popover/modal con: `En curso [Geclisa]` (solo con sesión médica y `meId`), `DILATANDO`, `DILATAR_CON_CICLO`, `DILATADO` y `Quitar estado`.
  - Actualización **confirmada por servidor** (spinner breve deshabilitando el popover y toast de error si falla, sin rollback optimista).
  - En modo `readOnly` (**Agenda por médico**), oculta `Atendido` e `Historia Clínica`, deshabilita `onDoubleClickAbrir` y ajusta el `title` de la fila; mantiene **Detalle** y **Estado** (solo dilatación si posee `gestionar_dilatacion`).
  - Badge compacto de dilatación con `title` tooltip completo cuando exista entrada activa en el `Map`.
- **Reubicación de `No atendido` en `ModalDetalleTurno.tsx`**:
  - El botón **No atendido (Revertir a En espera)** aparece en el footer del modal solo cuando el usuario tiene sesión médica propia y el turno cuenta con `meId` (estado `Atendido`).
- **Bandeja compartida `BandejaDilatacion.tsx`**:
  - Consume únicamente el `Map` alimentado por `GET /api/mis-pacientes/dilatacion` + Realtime.
  - Filtros en cliente: búsqueda por paciente, sede (`ubic_id`), médico (`geclisa_pre_id`) y estado (`Todos`, `DILATANDO`, `DILATAR_CON_CICLO`, `DILATADO`).
  - Orden determinístico: tupla `(prioridad_estado, iniciado_at ASC)` con `DILATADO = 0`, `DILATAR_CON_CICLO = 1`, `DILATANDO = 2`.

## Alternatives Considered

### A1. Guardar los estados de dilatación en Geclisa (por ejemplo, en observaciones o campo libre)
- **Por qué se descartó**: Geclisa no modela estos estados de forma nativa, sus DTOs rechazan propiedades adicionales (`additionalProperties: false`) y escribir en observaciones del turno contaminaría datos clínicos/administrativos, además de impedir el flujo independiente de secretarias sin sesión médica individual.

### A2. Usar `REPLICA IDENTITY FULL` o polling periódico a Geclisa para la bandeja de secretarias
- **Por qué se descartó**: El proyecto ya mitigó presión de Disk IO en Supabase evitando patrones costosos de replicación. Con `REPLICA IDENTITY DEFAULT` y soft-clear (`estado = NULL`) el payload `UPDATE` trae los campos necesarios para actualizar el `Map` en memoria. Hacer polling a Geclisa desde múltiples secretarias saturaría el mamparo (`GeclisaBulkheadFull`).

### A3. Permitir escritura directa desde el frontend a `public.turnos_dilatacion` vía Supabase JS
- **Por qué se descartó**: Duplicaría la lógica del cronómetro dual (`iniciado_at` / `dilatado_at`) y el control de RBAC entre cliente y servidor. Centralizar las mutaciones en FastAPI (`service_role`) + RPC `set_turno_dilatacion` garantiza una única fuente de verdad, trazabilidad de `updated_by` y limpieza automática desde `POST /api/mis-pacientes/atendido`.

### A4. Mantener 5 o 6 botones visibles en `TurnoMedicoRow.tsx`
- **Por qué se descartó**: Rompe la altura fija `lg:h-[68px]` y genera saltos de línea en pantallas estándar. Consolidar **En curso** y las opciones de dilatación en un único botón **Estado** y mover **No atendido** dentro de `ModalDetalleTurno.tsx` mantiene 4 botones uniformes.

### A5. Dar a las secretarias acceso de escritura en `/mis-pacientes` usando el token técnico de Geclisa
- **Por qué se descartó**: Viola el principio de identidad individual de Geclisa (no quedaría trazabilidad por médico en la auditoría de turnos/atenciones) y amplía innecesariamente el riesgo operativo. La lectura multi-médico con token técnico queda estrictamente en modo `readOnly: true`.

### A6. Reiniciar el cronómetro al pasar a `DILATADO`
- **Por qué se descartó**: Ocultaría el tiempo total real que lleva esperando el paciente desde la primera gota. Preservar `iniciado_at` y guardar `dilatado_at` permite medir ambos valores: tiempo hasta dilatar y espera total acumulada.

## Non-Functional Requirements

### Seguridad y Control de Acceso
- `GET /api/mis-pacientes/dilatacion` requiere `mis-pacientes:ver`, `mis-pacientes:gestionar_dilatacion` o médico con `geclisa_pre_id`. `POST /api/mis-pacientes/dilatacion` requiere `mis-pacientes:gestionar_dilatacion` o médico operando su propio `geclisa_pre_id`. Sin bypass de administrador.
- Ningún usuario sin sesión médica individual en Geclisa y `geclisa_pre_id` propio puede ejecutar `en-curso/marcar`, `en-curso/cerrar`, `atendido`, `no-atendido`, `filtros`, `privacidad` ni abrir `Historia Clínica`.
- La tabla `public.turnos_dilatacion` mantiene RLS habilitada con `SELECT` acotado (predicado SQL `STABLE` sin JWT claims custom) y sin políticas de escritura ni `DELETE` duros para clientes `anon` o `authenticated`.
- Los datos de snapshot en `public.turnos_dilatacion` se limitan a lo mínimo necesario para operar la bandeja (nombre, hora, prestador, sede, consultorio); no se duplican teléfonos, correos, diagnósticos ni obra social completa.

### Rendimiento y Uso de Recursos
- **Supabase Disk IO**: `REPLICA IDENTITY DEFAULT` en `public.turnos_dilatacion`, índice parcial `WHERE estado IS NOT NULL`, filtro `fecha=eq.YYYY-MM-DD` en Realtime y cero re-fetches a Geclisa ante eventos Realtime.
- **Carga inicial de bandeja**: Una sola consulta indexada por `fecha` (`< 100 ms` esperados para ~100–500 filas del día).
- **Tráfico Geclisa**: La pestaña **En dilatación** no realiza llamadas a Geclisa. La pestaña **Agenda por médico** reutiliza el caché Redis L2 (`mp:turnos:{pre_id}:*`) y el mamparo `GeclisaBulkheadFull`.
- **Renderizado en cliente**: Un único `setInterval` compartido de 30 segundos por vista actualiza `nowMs` para todas las filas visibles.

### Confiabilidad y Degradación Graciosa
- **Atomicidad de transiciones**: La RPC `public.set_turno_dilatacion` evita carreras de concurrencia sobre `iniciado_at`, `dilatado_at` y snapshot.
- **Auto-clear best-effort en `Atendido`**: Si Geclisa confirma `Atendido` pero falla el `UPDATE` en `public.turnos_dilatacion`, se registra un `warning` (`dilatacion_autoclear_failed`) y se devuelve `200` al médico.
- **Idempotencia en `DILATADO`**: Reenviar `DILATADO` sobre un turno ya dilatado no sobrescribe `dilatado_at` ni `iniciado_at`.
- **Resync ante desconexión Realtime**: Se recarga `GET /api/mis-pacientes/dilatacion?fecha=...` al reconectar (`SUBSCRIBED`), al volver foco (`visibilitychange`) y al pulsar **Actualizar**.
- **Tolerancia a Q1:** Se valida en Fase 0 antes de implementar `_require_agenda_reader_context`; la bandeja **En dilatación** no depende de `Q1`.

### Observabilidad
- Logs estructurados en FastAPI para cada transición de dilatación (`mis_pacientes_dilatacion action=... usuario_perfil_id=... pre_id=... slot_key=... estado=...`), manteniendo el formato actual de `mis_pacientes_audit`.
- Registro de fallos de auto-clear (`dilatacion_autoclear_failed`) con `turno_id`, `me_id` y `fecha` para diagnóstico.

### Compatibilidad y Rollout
- Migración SQL aditiva (no modifica ni elimina columnas existentes en Supabase).
- Los nuevos permisos RBAC (`mis-pacientes:gestionar_dilatacion`, `mis-pacientes:ver_agenda_otros`) se asignan explícitamente por rol/usuario, sin alterar el comportamiento actual de `Agenda Geclisa` ni `RecepcionPacientesDia`.
- Un médico que ya usa `/mis-pacientes` sigue aterrizando en **Mi agenda** al desplegar la mejora.

## Detailed Implementation Plan

### Fase 0: Prerequisito (`Q1`)
1. **Validación HTTP en Centrovisión**:
   - Probar con el token técnico de `geclisa_client` la lectura del endpoint de turnos y `servicios/{preId}` para un `pre_id` distinto.
   - Si responde `200`, continuar con Fase 1–4 usando ese único flujo. Si responde `403`, definir fallback read-only antes de iniciar Fase 2.

### Fase 1: Base de datos, RPC atómica y permisos RBAC (Supabase)
2. **Nueva migración `database/migrations/20261225_turnos_dilatacion_y_rbac.sql`**:
   - Crear tabla `public.turnos_dilatacion` con `UNIQUE (fecha, slot_key)`, `CHECK` de estados (`DILATANDO`, `DILATAR_CON_CICLO`, `DILATADO`), campos del cronómetro dual (`iniciado_at`, `dilatado_at`, `cleared_at`, `cleared_reason`), snapshot mínimo, `ficha_id`, `updated_by` y `updated_at`.
   - Crear índice parcial `idx_turnos_dilatacion_activos` sobre `(fecha, geclisa_pre_id) WHERE estado IS NOT NULL`.
   - Crear función SQL RPC `public.set_turno_dilatacion(...)` encapsulando `INSERT ... ON CONFLICT (fecha, slot_key) DO UPDATE` con `COALESCE` en snapshot y `CASE` atómico en `iniciado_at` / `dilatado_at` / `cleared_at` / `cleared_reason`.
   - Habilitar RLS con política `SELECT` usando predicado SQL `STABLE` sobre `auth.uid()` alineado a `usuarios_perfil` + `rol_permisos` (sin JWT claims custom), sin políticas de escritura directa ni `DELETE` duros.
   - Agregar `public.turnos_dilatacion` a la publicación `supabase_realtime` manteniendo `REPLICA IDENTITY DEFAULT`.
   - Registrar los permisos RBAC `mis-pacientes:gestionar_dilatacion` y `mis-pacientes:ver_agenda_otros`, asignando `mis-pacientes:gestionar_dilatacion` al rol `medico` y dejando explícita la asignación por rol/usuario para secretarias según el catálogo de `public.roles` (a diferencia de `20261215_mis_pacientes_rbac.sql`, que solo inserta para `'medico'`).
3. **Aplicación en Supabase**:
   - Ejecutar la migración en el proyecto `ppbgmkxxpeuiutvuynaw` antes de probar la integración.

### Fase 2: Backend FastAPI (RBAC, dilatación, auto-clear y lectura multi-médico)
4. **`backend/app/auth.py`**:
   - Reutilizar `resolve_authenticated_physician` sin modificar su regla de ausencia de bypass para admin.
   - Incorporar el helper de resolución de actor RBAC (usuario autenticado, permisos efectivos y `geclisa_pre_id` opcional sin exigir fila en `prestadores`).
5. **`backend/app/routers/mis_pacientes_router.py`**:
   - Mantener intacta `_require_physician_geclisa_session` para las mutaciones clínicas reales: `POST /api/mis-pacientes/en-curso/marcar`, `POST /api/mis-pacientes/en-curso/cerrar`, `POST /api/mis-pacientes/atendido`, `POST /api/mis-pacientes/no-atendido`, `POST /api/mis-pacientes/filtros`, privacidad y validación HC.
   - Agregar `_require_dilatacion_reader` (`GET /api/mis-pacientes/dilatacion`), `_require_dilatacion_writer` (`POST /api/mis-pacientes/dilatacion`) y `_require_agenda_reader_context` (`GET /api/mis-pacientes/turnos`, `GET /api/mis-pacientes/prestadores`).
   - Implementar `GET /api/mis-pacientes/dilatacion?fecha=YYYY-MM-DD` (retorna `{ items: [...] }`, sin llamadas a Geclisa).
   - Implementar `POST /api/mis-pacientes/dilatacion` con validación Pydantic (`turno_id > 0` o `me_id > 0`, `paciente_nombre` obligatorio al insertar, longitudes acotadas), cálculo de `slot_key`, llamada a `rpc('set_turno_dilatacion', ...)` y log `mis_pacientes_dilatacion`.
   - Implementar `GET /api/mis-pacientes/prestadores` (protegido por `mis-pacientes:ver_agenda_otros`, caché `mp:prestadores_activos` TTL `300s`, reutilizando helper existente de `public.prestadores` si aplica).
   - Actualizar `GET /api/mis-pacientes/turnos` para aceptar `pre_id` opcional en modo lector multi-médico (`400`/`422` si un lector sin `geclisa_pre_id` lo omite) y retornar `readOnly: true`.
   - Actualizar `TurnoEstadoActionRequest` con `fecha: Optional[str]` (default: hoy en `America/Argentina/Buenos_Aires`), normalizar `0 -> None` para `turno_id`/`me_id`, y ejecutar en `POST /api/mis-pacientes/atendido` el `UPDATE` best-effort `WHERE fecha = :fecha AND estado IS NOT NULL AND (slot_key = :turno_key OR (:me_id IS NOT NULL AND me_id = :me_id))`.
6. **`backend/tests/test_mis_pacientes.py`**:
   - Agregar pruebas unitarias para:
     - Transiciones libres, preservación de `iniciado_at` e idempotencia de `dilatado_at` vía RPC.
     - Validación Pydantic (`turno_id`/`me_id` faltantes → `422`) y cálculo de `slot_key` (`turno:{id}` vs `me:{id}`).
     - Frontera RBAC: usuario solo `ver` puede hacer `GET` pero recibe `403` en `POST`; secretaria con `gestionar_dilatacion` sin `geclisa_pre_id` muta dilatación pero recibe `401`/`403` en mutaciones clínicas de Geclisa.
     - Secretaria con `ver_agenda_otros` lista prestadores, recibe `400`/`422` si omite `pre_id` y consulta agenda ajena en modo `readOnly: true`.
     - Auto-clear best-effort en `POST /api/mis-pacientes/atendido` (incluyendo match por `me_id` para walk-in y fallo de Supabase que no revierte el `200` de Geclisa).

### Fase 3: Cliente API, Realtime y utilidades de UI
7. **`frontend/src/lib/misPacientesApi.ts`**:
   - Agregar tipos (`EstadoDilatacion`, `TurnoDilatacionRecord`, `PrestadorSelectorItem`) y métodos (`getDilataciones(fecha)`, `setDilatacion(payload)`, `getPrestadores()`).
   - Agregar `pre_id?: number` en `TurnosQueryParams` y retornar `{ items: TurnoMisPacientes[]; readOnly?: boolean }` en `getTurnosPorDia` (o método dedicado).
   - Enviar `fecha` en el payload de `atendido`.
8. **`frontend/src/components/mis-pacientes/turnoVisualState.ts` y `mis-pacientes.css`**:
   - Incorporar `buildDilatacionSlotKey` (sin modificar el `slotKey` existente usado para `appointment-libre`).
   - Helper puro para formatear cronómetro dual con `Math.max(0, nowMs - startMs)` (`Dilatando · Xm`, `Ciclo · Xm`, `Dilatado · Xm / Ym`).
   - Estilos de badge y botón **Estado** (colores diferenciados para `DILATANDO`, `DILATAR_CON_CICLO`, `DILATADO` y `En curso`).

### Fase 4: Componentes visuales de `/mis-pacientes`
9. **`frontend/src/components/mis-pacientes/EstadoDilatacionPopover.tsx` (nuevo)**:
   - Popover/modal liviano disparado por el botón **Estado**.
   - Opciones: `En curso [Geclisa]` (solo visible/habilitada con sesión médica propia y `meId`), `DILATANDO`, `DILATAR_CON_CICLO`, `DILATADO` y `Quitar estado`.
   - Actualización confirmada por servidor (spinner deshabilitando botones durante `POST` y toast en error).
10. **`frontend/src/components/mis-pacientes/TurnoMedicoRow.tsx`**:
    - Mantener altura fija `lg:h-[68px]` y dejar **4 botones** en modo médico: **Detalle**, **Estado**, **Atendido**, **Historia Clínica**.
    - Remover el botón **No atendido** de la fila.
    - Mostrar badge compacto de dilatación con `title` tooltip completo usando `buildDilatacionSlotKey`.
    - En modo `readOnly`: ocultar `Atendido` e `Historia Clínica`, bloquear `onDoubleClickAbrir` (`if (readOnly) return`) y ajustar `title`.
11. **`frontend/src/components/mis-pacientes/ModalDetalleTurno.tsx`**:
    - Extender `ModalDetalleTurnoProps` con `onMarcarNoAtendido?`, `canRevertNoAtendido?` y `busy?`.
    - Renderizar **No atendido (Revertir a En espera)** en el footer únicamente cuando `canRevertNoAtendido` sea verdadero (sesión médica propia + `meId` + estado `Atendido`).
12. **`frontend/src/components/mis-pacientes/BandejaDilatacion.tsx` (nuevo)**:
    - Bandeja compartida 100% alimentada por Supabase (`GET /api/mis-pacientes/dilatacion` + Realtime).
    - Filtros en cliente: búsqueda por paciente, sede (`ubic_id`), médico (`geclisa_pre_id`) y estado.
    - Orden: `(prioridad_estado, iniciado_at ASC)` con `DILATADO = 0`, `DILATAR_CON_CICLO = 1`, `DILATANDO = 2`.
    - Acciones directas por fila vía `EstadoDilatacionPopover` sin llamar a Geclisa.
13. **`frontend/src/app/mis-pacientes/page.tsx` y `MisPacientesHeader.tsx`**:
    - Pestañas y orden de aterrizaje según la matriz de §7.
    - Canal único Supabase Realtime `dilatacion:{fecha}` filtrado por `fecha=eq.{fecha}`, con guard monotónico `updated_at` en el `Map` y resync en `SUBSCRIBED`, **Actualizar** y `visibilitychange`.
    - Un único `setInterval` compartido de 30 segundos actualizando `nowMs`.

## Verification Plan

### Verificación automatizada
- Desde `backend/`: ejecutar `pytest tests/test_mis_pacientes.py -v` validando dilatación, RPC/payloads, RBAC `GET` vs `POST`, `slot_key`, lectura multi-médico y auto-clear best-effort.
- Desde `frontend/`: ejecutar `npx tsc --noEmit` (y `npm run build` antes de mergear).
- Confirmar en Supabase (`ppbgmkxxpeuiutvuynaw`): existencia de `public.turnos_dilatacion`, `public.set_turno_dilatacion`, índice parcial `idx_turnos_dilatacion_activos`, RLS activa sin políticas de escritura/`DELETE` y `relreplident = 'd'`.

### Verificación manual E2E (2 pestañas / 2 perfiles)
1. **Médico → Secretaria (en vivo)**: desde el perfil médico, abrir **Estado** y marcar `DILATAR_CON_CICLO` (y un segundo turno `DILATANDO`). Confirmar que aparecen al instante en la pestaña **En dilatación** de la secretaria con cronómetro corriendo y que la fila del médico conserva `lg:h-[68px]`.
2. **Secretaria → Médico (`DILATADO` + cronómetro dual)**: desde la bandeja de secretaria, cambiar a `DILATADO`. Verificar que en la fila del médico cambia de color en vivo, conserva `iniciado_at` (total sigue corriendo) y muestra el tiempo hasta dilatar (`dilatado_at - iniciado_at`).
3. **Turno sin `turnoId`**: probar sobre un turno `sinturno_enespera` (solo `meId`) y confirmar persistencia bajo `slot_key = "me:{meId}"` sin colisión.
4. **Auto-clear al marcar `Atendido`**: el médico marca **Atendido** (o doble clic para abrir HC, que invoca `POST /api/mis-pacientes/atendido`) y la fila desaparece automáticamente de la bandeja de secretarias.
5. **Reversión desde `ModalDetalleTurno.tsx`**: abrir **Detalle** de un turno atendido y ejecutar **No atendido**; confirmar que vuelve a `En espera` en Geclisa sin resucitar el estado de dilatación limpiado.
6. **Aislamiento de permisos**: verificar que la secretaria en **Agenda por médico** no ve ni puede ejecutar `En curso`, `Atendido`, `No atendido`, `Historia Clínica`, `filtros`, `privacidad` ni doble clic de fila (y que el backend rechaza cualquier intento directo con `401`/`403`).
7. **Fallback de reconexión**: simular desconexión/reconexión o volver foco a la pestaña y validar que `SUBSCRIBED`, **Actualizar** y `visibilitychange` resincronizan el `Map` sin regresiones ni llamadas a Geclisa.
