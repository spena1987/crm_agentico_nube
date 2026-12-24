# Flujo de Dilatación y Acceso Multi-Médico de Secretarias en Mis Pacientes

*   **Author:** malko
*   **Status:** Ready for Review
*   **Date:** 2026-12-24

--------------------------------------------------------------------------------

## Overview

Esta mejora incorpora en `/mis-pacientes` un flujo de coordinación de dilatación pupilar entre consultorios médicos y el personal de atención al paciente (secretarias), eliminando las llamadas telefónicas para avisar gotas o mediciones listas. Los estados de dilatación (`DILATANDO`, `DILATAR_CON_CICLO`, `DILATADO` y limpieza del estado) viven únicamente en Supabase (`public.turnos_dilatacion`) con actualización en vivo mediante Supabase Realtime y un cronómetro que corre desde la primera gota y registra además el tiempo transcurrido hasta `DILATADO`.

En la fila del turno (`TurnoMedicoRow.tsx`), se consolida un único botón **Estado / Dilatación** (con `En curso [Geclisa]`, `DILATANDO`, `DILATAR_CON_CICLO`, `DILATADO` y `Quitar estado`) y se traslada **No atendido** (revertir `Atendido` → `En espera` en Geclisa) dentro de `ModalDetalleTurno.tsx`. Para las secretarias, se agregan dos permisos RBAC que habilitan una bandeja compartida **"En dilatación"** (autosuficiente desde Supabase, sin requerir `geclisa_pre_id` ni sesión individual de Geclisa) y un selector de prestador multi-médico en modo solo lectura.

## The Problem

1. **Dependencia del teléfono entre consultorio y sala de espera**: Hoy no existe señal visual compartida en el CRM para avisar que el médico colocó la primera gota (`DILATANDO` o `DILATAR_CON_CICLO`) ni para avisar al médico que el paciente ya está dilatado/medido (`DILATADO`), generando interrupciones y tiempos muertos.
2. **Botones poco útiles y saturación horizontal en `TurnoMedicoRow.tsx`**: La fila fija de `lg:h-[68px]` actualmente ocupa espacio con **No atendido** (acción correctiva poco frecuente que en Geclisa revierte `Atendido` → `En espera`) y no ofrece estado de dilatación.
3. **Bloqueo de acceso para secretarias en `/mis-pacientes`**: `mis_pacientes_router.py` exige un registro activo en `prestadores` con `geclisa_pre_id` y sesión JWT individual de Geclisa, bloqueando con `403` cualquier `pre_id` ajeno. Darles `mis-pacientes:ver` hoy las deja atrapadas en la pantalla de perfil pendiente de vinculación.

## Goals

*   **G1 — Coordinación visual en vivo sin llamadas**: Permitir cambiar libremente entre `DILATANDO`, `DILATAR_CON_CICLO`, `DILATADO` y `Quitar estado`, propagando cada cambio en tiempo real vía Supabase Realtime filtrado por fecha.
*   **G2 — Cronómetro dual de dilatación**: Al pasar a `DILATANDO` o `DILATAR_CON_CICLO` fijar `iniciado_at`; al pasar a `DILATADO` fijar `dilatado_at`, mantener el cronómetro corriendo desde `iniciado_at` y mostrar también cuánto tardó hasta `DILATADO` (`dilatado_at - iniciado_at`).
*   **G3 — Fila limpia sin romper `lg:h-[68px]`**: Dejar en `TurnoMedicoRow.tsx` 4 botones (`Detalle`, `Estado`, `Atendido`, `Historia Clínica`), mostrar un badge compacto de dilatación con tooltip detallado, y mover **No atendido** dentro de `ModalDetalleTurno.tsx`.
*   **G4 — Acceso de secretarias sin fricción ni riesgo de escritura cruzada**: Habilitar la bandeja **"En dilatación"** (pestaña inicial para secretarias, 100% Supabase) y un selector de prestador multi-médico solo lectura (`mis-pacientes:ver_agenda_otros`), manteniendo las mutaciones clínicas en Geclisa estrictamente bajo sesión médica individual y `pre_id` propio.
*   **G5 — Cero impacto negativo en Supabase Disk IO**: No usar `REPLICA IDENTITY FULL`, no re-fetchar Geclisa ante eventos Realtime, y ejecutar el cronómetro 100% en el cliente.

## Non-Goals

*   **NG1 — Escribir estados de dilatación en Geclisa**: Geclisa no tiene estos estados; viven exclusivamente en Supabase.
*   **NG2 — Mutaciones clínicas de Geclisa por secretarias**: Secretarias sin sesión médica propia no pueden ejecutar `Atendido`, `En curso`, `No atendido`, `filtros`, `privacidad` ni abrir `Historia Clínica` en agendas ajenas.
*   **NG3 — Alertas sonoras o notificaciones push/WhatsApp**: El alcance es actualización visual en vivo en pantalla.
*   **NG4 — Modificar el flujo existente de `Agenda Geclisa` o `RecepcionPacientesDia`**.

## Open Questions

*   **Q1 — Permiso del token técnico en Geclisa para leer agendas de otros `preId`**: Confirmar en Centrovisión si el token técnico de `geclisa_client` puede leer `GET /api/mis-pacientes/turnos-por-dia` y `servicios/{preId}` para cualquier médico (o si debe usarse `obtener_agenda_prestador` como fallback read-only para secretarias).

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
*   **Then**: El backend consulta la agenda en modo solo lectura con el token técnico de Geclisa (respetando caché Redis L2 y mamparo), oculta los botones de mutación clínica de Geclisa (`En curso`, `Atendido`, `Historia Clínica`) y mantiene habilitado el control de dilatación.

### CUJ 4: Médico marca `Atendido` o revierte `Atendido` desde `Detalle`

*   **Given**: El paciente fue atendido en consultorio.
*   **When**: El médico marca **Atendido** (o doble clic para abrir HC), o abre **Detalle** y pulsa **No atendido (Revertir a En espera)**.
*   **Then**: Al marcar `Atendido` desde el CRM, el backend limpia automáticamente el estado activo en `public.turnos_dilatacion` (`estado = NULL, cleared_at = now()`), retirando al paciente de la bandeja de secretarias en vivo. Si el médico necesita deshacerlo, lo ejecuta desde `ModalDetalleTurno.tsx`.


## Technical Plan (Architecture)

### 1. Flujo de datos y componentes

```mermaid
flowchart LR
  subgraph UI["Frontend (/mis-pacientes)"]
    Doc["Vista Médico\n(Mi agenda)"]
    Sec["Vista Secretaria\n(En dilatación / Agenda por médico)"]
    Pop["Popover/Modal\nEstado / Dilatación"]
    Det["ModalDetalleTurno\n(+ No atendido)"]
    Timer["Clock compartido\n(nowMs en cliente)"]
  end

  subgraph API["Backend FastAPI (mis_pacientes_router.py)"]
    D_Phy["_require_physician_geclisa_session\n(JWT Geclisa individual + pre_id propio)"]
    D_Read["_require_agenda_reader_context\n(ver_agenda_otros + token técnico)"]
    D_Dil["_require_dilatacion_actor\n(gestionar_dilatacion / ver)"]
    EP_Dil["GET / POST /api/mis-pacientes/dilatacion"]
    EP_Ate["POST /api/mis-pacientes/atendido\n(+ auto-clear dilatación)"]
    EP_Pre["GET /api/mis-pacientes/prestadores"]
  end

  subgraph Data["Persistencia y Externa"]
    SB[("Supabase Postgres\npublic.turnos_dilatacion")]
    RT(("Supabase Realtime\npostgres_changes\nfecha=eq.YYYY-MM-DD"))
    RD[("Redis L2\nmp:turnos:{pre_id}:*")]
    GC["Geclisa API"]
  end

  Doc --> Pop
  Sec --> Pop
  Pop --> EP_Dil
  Doc --> EP_Ate
  Det --> D_Phy
  Doc --> D_Phy
  Sec --> D_Read
  Sec --> D_Dil
  EP_Dil --> D_Dil --> SB
  EP_Ate --> D_Phy --> GC
  EP_Ate --> SB
  D_Read --> EP_Pre
  D_Read --> RD --> GC
  SB --> RT
  RT --> Doc
  RT --> Sec
  Timer --> Doc
  Timer --> Sec
```

### 2. Modelo de datos en Supabase (`public.turnos_dilatacion`)

Los estados de dilatación viven exclusivamente en Supabase. Como existen turnos sin `turnoId` (por ejemplo, `sinturno_enespera` que solo posee `meId`), la identidad del registro usa una clave determinística `slot_key`:

- Si existe `turnoId > 0`: `slot_key = "turno:{turnoId}"`.
- Si no existe `turnoId` y existe `meId > 0`: `slot_key = "me:{meId}"`.

| Columna | Tipo | Restricción / Descripción |
|---|---|---|
| `id` | `uuid` | PK, `gen_random_uuid()` |
| `fecha` | `date` | `NOT NULL` (día de la agenda, `YYYY-MM-DD`) |
| `slot_key` | `text` | `NOT NULL` (`turno:{id}` o `me:{id}`) |
| `turno_id` | `bigint` | Nullable |
| `me_id` | `bigint` | Nullable |
| `ficha_id` | `bigint` | Nullable |
| `geclisa_pre_id` | `integer` | `NOT NULL` |
| `estado` | `text` | Nullable; `CHECK (estado IS NULL OR estado IN ('DILATANDO', 'DILATAR_CON_CICLO', 'DILATADO'))` |
| `iniciado_at` | `timestamptz` | Nullable; se fija al entrar a `DILATANDO` o `DILATAR_CON_CICLO` si estaba vacío |
| `dilatado_at` | `timestamptz` | Nullable; se fija al pasar a `DILATADO` |
| `cleared_at` | `timestamptz` | Nullable; se fija al quitar estado o marcar `Atendido` |
| `cleared_reason` | `text` | Nullable (`'manual'`, `'atendido'`) |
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

**Seguridad (RLS) y publicación Realtime**:
- RLS habilitada en `public.turnos_dilatacion`.
- Política de `SELECT` para usuarios autenticados que posean acceso al módulo (`mis-pacientes:ver` o `mis-pacientes:gestionar_dilatacion`) o vía `service_role`.
- **Sin políticas de `INSERT`/`UPDATE`/`DELETE` directas desde el cliente**: toda mutación pasa por FastAPI (`service_role`), garantizando validación de RBAC, reglas del cronómetro dual y consistencia del `cleared_at`.
- Se agrega la tabla a la publicación `supabase_realtime` usando el `REPLICA IDENTITY DEFAULT` (no se activa `REPLICA IDENTITY FULL` para proteger Disk IO en Supabase). Como el `UNIQUE (fecha, slot_key)` y la clave `id` ya forman parte del payload de `UPDATE`, cada cliente reemplaza o elimina la entrada en su `Map` local usando `payload.new`.

### 3. Reglas de transición y cronómetro dual

Las transiciones son libres entre estados y se resuelven íntegramente en el backend usando `now = datetime.now(timezone.utc)`:

- **`DILATANDO` o `DILATAR_CON_CICLO`**:
  - Si no hay `iniciado_at` activo (o estaba limpio con `estado IS NULL`), fija `iniciado_at = now`.
  - Si ya tenía `iniciado_at` (por ejemplo, pasa de `DILATANDO` a `DILATAR_CON_CICLO` o regresa desde `DILATADO`), **preserva `iniciado_at`**.
  - Al salir de `DILATADO` hacia `DILATANDO` / `DILATAR_CON_CICLO`, limpia `dilatado_at = NULL`.
  - Limpia `cleared_at = NULL`, `cleared_reason = NULL`.
- **`DILATADO`**:
  - Conserva `iniciado_at` (si por transición directa no existía, fija `iniciado_at = now`).
  - Fija `dilatado_at = now` (si ya estaba en `DILATADO`, no lo pisa para evitar saltos por doble clic).
  - Limpia `cleared_at = NULL`, `cleared_reason = NULL`.
- **`QUITAR` (`estado = null`) o auto-clear por `Atendido`**:
  - Deja `estado = NULL`, `cleared_at = now`, `cleared_reason = 'manual' | 'atendido'`.
  - Conserva `iniciado_at` y `dilatado_at` en la fila para trazabilidad del día (el índice parcial `WHERE estado IS NOT NULL` la retira de la bandeja activa).

**Visualización del tiempo (100% cliente)**:
- Un único `setInterval` compartido a nivel de página actualiza `nowMs` cada 30 segundos (evita N timers por fila).
- En `DILATANDO` / `DILATAR_CON_CICLO`: muestra `total = nowMs - iniciado_at` (ej. `14 min`).
- En `DILATADO`: mantiene corriendo el total desde `iniciado_at` y muestra el corte hasta dilatación (`dilatado_at - iniciado_at`), por ejemplo `Dilatado 18m • Total 24m` en la bandeja o en el tooltip de la fila compacta.

### 4. Permisos RBAC y separación de dependencias en FastAPI

Se agregan dos permisos en el esquema `modulos` / `permisos` / `rol_permisos` existente (sin bypass de admin):

- `mis-pacientes:ver` (existente): acceso a la ruta `/mis-pacientes`.
- `mis-pacientes:gestionar_estado` (existente): mutaciones clínicas en Geclisa (`En curso`, `Atendido`, `No atendido`, apertura HC).
- `mis-pacientes:configurar_filtros` (existente): guardar filtros y nivel de privacidad en Geclisa.
- `mis-pacientes:gestionar_dilatacion` (**nuevo**): leer bandeja **"En dilatación"** y cambiar estados en `public.turnos_dilatacion` sin requerir `geclisa_pre_id` ni sesión Geclisa.
- `mis-pacientes:ver_agenda_otros` (**nuevo**): listar prestadores y consultar agenda de cualquier `pre_id` en modo solo lectura con el token técnico de Geclisa.

En `backend/app/routers/mis_pacientes_router.py`:
- **`_require_physician_geclisa_session`** (sin cambios): exige `resolve_authenticated_physician(...)` + token JWT individual de Geclisa y `_assert_same_pre_id`. Sigue protegiendo todas las mutaciones clínicas (`en-curso`, `atendido`, `no-atendido`, `guardar-filtros`, `privacidad`, `validar-apertura-hc`).
- **`_require_dilatacion_actor`** (**nueva**): valida JWT de Supabase y exige al menos `mis-pacientes:gestionar_dilatacion` o `mis-pacientes:ver`. Devuelve `usuario_perfil_id` y si tiene `geclisa_pre_id` opcional.
- **`_require_agenda_reader_context`** (**nueva**): si el usuario tiene `mis-pacientes:ver_agenda_otros` y pide un `pre_id` distinto al propio (o no tiene sesión Geclisa propia), resuelve la lectura usando `geclisa_client` con token técnico (reutilizando caché Redis L2 `mp:turnos:{pre_id}:*` y mamparo), marcando `readOnly: true` en la respuesta. Si tiene sesión médica propia y pide su `pre_id`, mantiene el flujo actual.

### 5. Contratos de endpoints nuevos y modificados

| Endpoint | Dependencia | Comportamiento |
|---|---|---|
| `GET /api/mis-pacientes/dilatacion?fecha=YYYY-MM-DD` | `_require_dilatacion_actor` | Devuelve las filas activas (`estado IS NOT NULL`) de esa fecha desde Supabase en una sola consulta indexada. No llama a Geclisa. |
| `POST /api/mis-pacientes/dilatacion` | `_require_dilatacion_actor` | Valida transición, calcula `slot_key` y timestamps en UTC, hace `UPSERT` por `(fecha, slot_key)` con snapshot mínimo del turno y devuelve la fila actualizada. |
| `GET /api/mis-pacientes/prestadores` | `mis-pacientes:ver_agenda_otros` | Devuelve la lista de prestadores activos con `geclisa_pre_id` desde `public.prestadores` (cacheada en RAM/Redis) para el selector multi-médico. |
| `GET /api/mis-pacientes/turnos-por-dia` | `_require_agenda_reader_context` | Si se consulta como lector multi-médico (`readOnly`), omite acciones clínicas y usa token técnico (sujeto a validación de **Q1**; fallback: `obtener_agenda_prestador`). |
| `POST /api/mis-pacientes/atendido` | `_require_physician_geclisa_session` | Tras confirmar éxito en Geclisa, ejecuta un `UPDATE` best-effort en `public.turnos_dilatacion` (`estado = NULL, cleared_at = now(), cleared_reason = 'atendido'`). Si falla la limpieza en Supabase, registra warning en log y no revierte el éxito de Geclisa. |

### 6. Suscripción Supabase Realtime en frontend

- Un único canal por pestaña activa de `/mis-pacientes`: `supabase.channel("dilatacion:{fecha}")`.
- Suscripción a `postgres_changes` con `event: '*'`, `schema: 'public'`, `table: 'turnos_dilatacion'`, `filter: 'fecha=eq.{fecha}'`.
- Al cambiar de fecha, se desuscribe del canal anterior y se carga el snapshot inicial con `GET /api/mis-pacientes/dilatacion?fecha=...`.
- Ante cada evento Realtime:
  - Si `payload.new.estado` es no nulo, se actualiza la clave `slot_key` en el `Map<string, TurnoDilatacion>` en memoria.
  - Si `payload.new.estado` es `null` (o `DELETE`), se elimina la clave del `Map` en memoria.
  - **No se ejecuta re-fetch a Geclisa ni a `GET /api/mis-pacientes/dilatacion`**.

### 7. Arquitectura de UI (`/mis-pacientes`)

- **Pestañas según permisos**:
  - Si el usuario tiene `mis-pacientes:gestionar_dilatacion` y **no** tiene `geclisa_pre_id` (secretaria): aterriza en **En dilatación**.
  - Si el usuario tiene `geclisa_pre_id` (médico): aterriza en **Mi agenda** (y puede ver la pestaña **En dilatación** si también posee el permiso).
  - Si el usuario tiene `mis-pacientes:ver_agenda_otros`: se habilita la pestaña **Agenda por médico** con selector de prestador en modo solo lectura (oculta `Atendido`, `En curso`, `No atendido`, `Historia Clínica`, `filtros` y `privacidad`, manteniendo `Detalle` y el control de dilatación).
- **Consolidación de `TurnoMedicoRow.tsx` (altura fija `lg:h-[68px]`)**:
  - Quedan **4 botones**: **Detalle**, **Estado** (abre popover/modal), **Atendido**, **Historia Clínica**.
  - El botón **Estado** refleja el estado activo (dilatación o `En curso [Geclisa]`) con color distintivo y abre un popover/modal con: `En curso [Geclisa]` (solo con sesión médica y `meId`), `DILATANDO`, `DILATAR_CON_CICLO`, `DILATADO` y `Quitar estado`.
  - Junto al nombre o estado se muestra un badge compacto de dilatación (ej. `Dilatando · 12m`, `Ciclo · 8m`, `Dilatado · 18m/24m`) con `title` tooltip completo.
- **Reubicación de `No atendido` en `ModalDetalleTurno.tsx`**:
  - El botón **No atendido (Revertir a En espera)** aparece en el footer del modal solo cuando el usuario tiene sesión médica propia y el turno tiene `meId` (`isAtendido` o estado `Atendido` en Geclisa).
- **Bandeja compartida `BandejaDilatacion.tsx`**:
  - Consume únicamente el `Map` alimentado por `GET /api/mis-pacientes/dilatacion` + Realtime.
  - Filtros en cliente: búsqueda por paciente, sede (`ubic_id`), médico (`geclisa_pre_id`) y estado (`Todos`, `DILATANDO`, `DILATAR_CON_CICLO`, `DILATADO`).
  - Orden sugerido: `DILATADO` primero (para llamada inmediata), luego `DILATAR_CON_CICLO` y `DILATANDO` ordenados por `iniciado_at` ascendente (más tiempo esperando primero).


## Alternatives Considered

### A1. Guardar los estados de dilatación en Geclisa (por ejemplo, en observaciones o campo libre)
- **Por qué se descartó**: Geclisa no modela estos estados de forma nativa, sus DTOs rechazan propiedades adicionales (`additionalProperties: false`) y escribir en observaciones del turno contaminaría datos clínicos/administrativos, además de impedir el flujo independiente de secretarias sin sesión médica individual.

### A2. Usar `REPLICA IDENTITY FULL` o polling periódico a Geclisa para la bandeja de secretarias
- **Por qué se descartó**: El proyecto ya mitigó presión de Disk IO en Supabase evitando patrones costosos de replicación. Con `REPLICA IDENTITY DEFAULT` y `UNIQUE (fecha, slot_key)` el payload `UPDATE` trae los campos necesarios para actualizar el `Map` en memoria. Hacer polling a Geclisa desde múltiples secretarias saturaría el mamparo (`GeclisaBulkheadFull`).

### A3. Permitir escritura directa desde el frontend a `public.turnos_dilatacion` vía Supabase JS
- **Por qué se descartó**: Duplicaría la lógica del cronómetro dual (`iniciado_at` / `dilatado_at`) y el control de RBAC entre cliente y servidor. Centralizar las mutaciones en FastAPI (`service_role`) garantiza una única fuente de verdad, trazabilidad de `updated_by` y limpieza automática desde `POST /api/mis-pacientes/atendido`.

### A4. Mantener 5 o 6 botones visibles en `TurnoMedicoRow.tsx`
- **Por qué se descartó**: Rompe la altura fija `lg:h-[68px]` y genera saltos de línea en pantallas estándar. Consolidar **En curso** y las opciones de dilatación en un único botón **Estado** y mover **No atendido** dentro de `ModalDetalleTurno.tsx` mantiene 4 botones uniformes.

### A5. Dar a las secretarias acceso de escritura en `/mis-pacientes` usando el token técnico de Geclisa
- **Por qué se descartó**: Viola el principio de identidad individual de Geclisa (no quedaría trazabilidad por médico en la auditoría de turnos/atenciones) y amplía innecesariamente el riesgo operativo. La lectura multi-médico con token técnico queda estrictamente en modo `readOnly: true`.

### A6. Reiniciar el cronómetro al pasar a `DILATADO`
- **Por qué se descartó**: Ocultaría el tiempo total real que lleva esperando el paciente desde la primera gota. Preservar `iniciado_at` y guardar `dilatado_at` permite medir ambos valores: tiempo hasta dilatar y espera total acumulada.

## Non-Functional Requirements

### Seguridad y Control de Acceso
- Toda mutación en `public.turnos_dilatacion` pasa por FastAPI autenticando el JWT de Supabase y validando el permiso explícito (`mis-pacientes:gestionar_dilatacion` o `mis-pacientes:ver`), sin bypass de administrador.
- Ningún usuario sin sesión médica individual en Geclisa y `geclisa_pre_id` propio puede ejecutar `en-curso`, `atendido`, `no-atendido`, `guardar-filtros`, `privacidad` ni abrir `Historia Clínica`.
- La tabla `public.turnos_dilatacion` mantiene RLS habilitada con `SELECT` acotado y sin políticas de escritura para clientes `anon` o `authenticated`.
- Los datos de snapshot en `public.turnos_dilatacion` se limitan a lo mínimo necesario para operar la bandeja (nombre, hora, prestador, sede, consultorio); no se duplican teléfonos, correos, diagnósticos ni obra social completa.

### Rendimiento y Uso de Recursos
- **Supabase Disk IO**: `REPLICA IDENTITY DEFAULT` en `public.turnos_dilatacion`, índice parcial `WHERE estado IS NOT NULL`, filtro `fecha=eq.YYYY-MM-DD` en Realtime y cero re-fetches a Geclisa ante eventos Realtime.
- **Carga inicial de bandeja**: Una sola consulta indexada por `fecha` (`< 100 ms` esperados para un día operativo típico).
- **Tráfico Geclisa**: La pestaña **En dilatación** no realiza llamadas a Geclisa. La pestaña **Agenda por médico** reutiliza el caché Redis L2 (`mp:turnos:{pre_id}:*`) y el mamparo existente de `geclisa_client`.
- **Renderizado en cliente**: Un único `setInterval` compartido de 30 segundos por vista actualiza `nowMs` para todas las filas visibles.

### Confiabilidad y Degradación Graciosa
- **Auto-clear best-effort en `Atendido`**: Si Geclisa confirma `Atendido` pero falla el `UPDATE` en `public.turnos_dilatacion`, se registra un `warning` en el log y se devuelve éxito al médico (no se bloquea el flujo clínico por una falla secundaria de la bandeja).
- **Idempotencia en `DILATADO`**: Reenviar `DILATADO` sobre un turno ya dilatado no sobrescribe `dilatado_at` ni `iniciado_at`.
- **Fallback ante desconexión Realtime**: El botón **Actualizar** de `/mis-pacientes` y el evento `visibilitychange` (al volver foco a la pestaña) recargan `GET /api/mis-pacientes/dilatacion?fecha=...` para resincronizar el `Map` local.
- **Tolerancia a **Q1****: Si el token técnico de Geclisa no tiene permiso en Centrovisión para `GET /api/mis-pacientes/turnos-por-dia` de terceros, la vista **Agenda por médico** degrada usando `obtener_agenda_prestador` en modo solo lectura sin afectar la bandeja **En dilatación**.

### Observabilidad
- Logs estructurados en FastAPI para cada transición de dilatación (`mis_pacientes_dilatacion action=... usuario_perfil_id=... pre_id=... slot_key=... estado=...`), manteniendo el formato actual de `mis_pacientes_audit`.
- Registro de fallos de auto-clear (`dilatacion_autoclear_failed`) con `turno_id`, `me_id` y `fecha` para diagnóstico.

### Compatibilidad y Rollout
- Migración SQL aditiva (no modifica ni elimina columnas existentes en Supabase).
- Los nuevos permisos RBAC (`mis-pacientes:gestionar_dilatacion`, `mis-pacientes:ver_agenda_otros`) se asignan explícitamente por rol/usuario, sin alterar el comportamiento actual de `Agenda Geclisa` ni `RecepcionPacientesDia`.
- Un médico que ya usa `/mis-pacientes` sigue aterrizando en **Mi agenda** al desplegar la mejora.


## Detailed Implementation Plan

### Fase 1: Base de datos y permisos RBAC (Supabase)
1. **Nueva migración `database/migrations/20261225_turnos_dilatacion_y_rbac.sql`**:
   - Crear tabla `public.turnos_dilatacion` con `UNIQUE (fecha, slot_key)`, `CHECK` de estados (`DILATANDO`, `DILATAR_CON_CICLO`, `DILATADO`), campos del cronómetro dual (`iniciado_at`, `dilatado_at`, `cleared_at`, `cleared_reason`), snapshot mínimo del turno (`paciente_nombre`, `hora_turno`, `prestador_nombre`, `ubic_id`, `ubicacion_nombre`, `cons_id`, `consultorio_nombre`), `updated_by` y `updated_at`.
   - Crear índice parcial `idx_turnos_dilatacion_activos` sobre `(fecha, geclisa_pre_id) WHERE estado IS NOT NULL`.
   - Habilitar RLS con política de `SELECT` para usuarios autenticados con acceso al módulo; sin políticas de escritura directa desde cliente (mutaciones vía FastAPI `service_role`).
   - Agregar `public.turnos_dilatacion` a la publicación `supabase_realtime` manteniendo `REPLICA IDENTITY DEFAULT`.
   - Registrar los permisos RBAC `mis-pacientes:gestionar_dilatacion` y `mis-pacientes:ver_agenda_otros` siguiendo el patrón de `database/migrations/20261215_mis_pacientes_rbac.sql`.
2. **Aplicación en Supabase**:
   - Ejecutar la migración en el proyecto `ppbgmkxxpeuiutvuynaw` antes de probar la integración en el entorno de pruebas.

### Fase 2: Backend FastAPI (RBAC, dilatación, auto-clear y lectura multi-médico)
3. **`backend/app/auth.py`**:
   - Reutilizar `resolve_authenticated_physician` sin modificar su regla de ausencia de bypass para admin.
   - Incorporar (o exponer desde un helper local reutilizable) la resolución de usuario autenticado con permisos RBAC (`usuario_perfil_id`, permisos efectivos y `geclisa_pre_id` opcional) para no exigir fila en `prestadores` a secretarias.
4. **`backend/app/routers/mis_pacientes_router.py`**:
   - Mantener intacta `_require_physician_geclisa_session` para todas las mutaciones clínicas en Geclisa (`en-curso`, `atendido`, `no-atendido`, `guardar-filtros`, `privacidad`, `validar-apertura-hc`).
   - Agregar dependencias `_require_dilatacion_actor` (para `GET/POST /api/mis-pacientes/dilatacion`) y `_require_agenda_reader_context` (para `GET /api/mis-pacientes/turnos-por-dia` en modo `readOnly: true` cuando el usuario tiene `mis-pacientes:ver_agenda_otros` y consulta un `pre_id` ajeno o sin sesión Geclisa propia).
   - Agregar `GET /api/mis-pacientes/dilatacion?fecha=YYYY-MM-DD` (lectura indexada en Supabase, sin llamadas a Geclisa).
   - Agregar `POST /api/mis-pacientes/dilatacion` con cálculo determinístico de `slot_key` (`turno:{turnoId}` o `me:{meId}`), lógica del cronómetro dual (preservar `iniciado_at` entre estados, fijar `dilatado_at` de forma idempotente al pasar a `DILATADO`, limpiar `estado` al quitar), `UPSERT` por `(fecha, slot_key)` y log estructurado `mis_pacientes_dilatacion`.
   - Agregar `GET /api/mis-pacientes/prestadores` (protegido por `mis-pacientes:ver_agenda_otros`), devolviendo prestadores activos con `geclisa_pre_id` desde `public.prestadores` con caché en RAM/Redis.
   - Actualizar `POST /api/mis-pacientes/atendido` para ejecutar un `UPDATE` best-effort en `public.turnos_dilatacion` (`estado = NULL`, `cleared_at = now()`, `cleared_reason = 'atendido'`) luego de que Geclisa confirme éxito.
   - Respetar el resultado de **Q1** en `GET /api/mis-pacientes/turnos-por-dia`: si el token técnico no tiene permiso para el endpoint de `mis-pacientes`, degradar al uso de `obtener_agenda_prestador` en modo solo lectura.
5. **`backend/tests/test_mis_pacientes.py`**:
   - Agregar pruebas unitarias para:
     - Transiciones libres y preservación de `iniciado_at` / idempotencia de `dilatado_at`.
     - Cálculo de `slot_key` para turnos con `turnoId` y turnos sin `turnoId` (solo `meId`).
     - Secretaria con `gestionar_dilatacion` sin `geclisa_pre_id` puede leer/escribir dilatación, pero recibe `403`/`401` al intentar mutaciones clínicas en Geclisa.
     - Secretaria con `ver_agenda_otros` puede listar prestadores y consultar agenda ajena en modo `readOnly`.
     - Auto-clear best-effort en `POST /api/mis-pacientes/atendido` (tanto caso exitoso como fallo silencioso de Supabase que no revierte el `200` de Geclisa).

### Fase 3: Cliente API, Realtime y utilidades de UI
6. **`frontend/src/lib/misPacientesApi.ts`**:
   - Agregar tipos (`EstadoDilatacion`, `TurnoDilatacionRecord`, `PrestadorSelectorItem`) y métodos (`getDilataciones(fecha)`, `setDilatacion(payload)`, `getPrestadores()`).
   - Extender la respuesta de agenda con bandera opcional `readOnly?: boolean`.
7. **`frontend/src/components/mis-pacientes/turnoVisualState.ts` y `mis-pacientes.css`**:
   - Incorporar helpers puros para:
     - Construir `slot_key` en cliente idéntico al backend (`turno:{id}` o `me:{id}`).
     - Formatear el cronómetro dual desde `nowMs` (`Dilatando · Xm`, `Ciclo · Xm`, `Dilatado · Xm / Ym`).
     - Estilos de badge y botón **Estado / Dilatación** (colores diferenciados para `DILATANDO`, `DILATAR_CON_CICLO`, `DILATADO` y `En curso`).

### Fase 4: Componentes visuales de `/mis-pacientes`
8. **`frontend/src/components/mis-pacientes/EstadoDilatacionPopover.tsx` (nuevo)**:
   - Popover/modal liviano disparado por el botón **Estado** en cada fila o en la bandeja de secretarias.
   - Opciones: `En curso [Geclisa]` (solo visible/habilitada con sesión médica propia y `meId`), `DILATANDO`, `DILATAR_CON_CICLO`, `DILATADO` y `Quitar estado`.
9. **`frontend/src/components/mis-pacientes/TurnoMedicoRow.tsx`**:
   - Mantener altura fija `lg:h-[68px]` y dejar exactamente **4 botones** en modo médico: **Detalle**, **Estado** (con `EstadoDilatacionPopover`), **Atendido**, **Historia Clínica**.
   - Remover el botón **No atendido** de la fila.
   - Mostrar badge compacto de dilatación con `title` tooltip completo cuando exista entrada activa en el `Map`.
   - En modo `readOnly` (secretaria mirando **Agenda por médico**), ocultar `Atendido` e `Historia Clínica`, manteniendo `Detalle` y el control de dilatación.
10. **`frontend/src/components/mis-pacientes/ModalDetalleTurno.tsx`**:
    - Agregar en el footer el botón **No atendido (Revertir a En espera)** visible únicamente cuando el usuario tenga sesión médica propia y el turno cuente con `meId` (estado `Atendido`).
11. **`frontend/src/components/mis-pacientes/BandejaDilatacion.tsx` (nuevo)**:
    - Bandeja compartida 100% alimentada por Supabase (`GET /api/mis-pacientes/dilatacion` + Realtime).
    - Filtros en cliente: búsqueda por paciente, sede (`ubic_id`), médico (`geclisa_pre_id`) y estado.
    - Orden: `DILATADO` primero, luego `DILATAR_CON_CICLO` y `DILATANDO` por `iniciado_at` ascendente.
    - Acciones directas por fila para cambiar estado vía `EstadoDilatacionPopover` sin llamar a Geclisa.
12. **`frontend/src/app/mis-pacientes/page.tsx` y `MisPacientesHeader.tsx`**:
    - Incorporar pestañas según permisos: **Mi agenda** (default para médicos con `geclisa_pre_id`), **En dilatación** (default para secretarias con `gestionar_dilatacion` sin `geclisa_pre_id`), y **Agenda por médico** (habilitada si posee `ver_agenda_otros`, con selector de prestador y ocultamiento de filtros/privacidad de escritura).
    - Suscribir un único canal Supabase Realtime `dilatacion:{fecha}` filtrado por `fecha=eq.{fecha}`, manteniendo un `Map<string, TurnoDilatacionRecord>` en estado React sin re-fetchar Geclisa.
    - Resincronizar `GET /api/mis-pacientes/dilatacion?fecha=...` al presionar **Actualizar** y en el evento `visibilitychange`.
    - Mantener un único `setInterval` compartido de 30 segundos que actualice `nowMs` y lo pase a `TurnoMedicoRow` y `BandejaDilatacion`.

## Verification Plan

### Verificación automatizada
- Ejecutar `pytest backend/tests/test_mis_pacientes.py -v` validando los nuevos casos de dilatación, RBAC, `slot_key`, lectura multi-médico y auto-clear best-effort.
- Ejecutar verificación de tipos / build del frontend (`npm run build` o `npx tsc --noEmit` en `frontend/`).
- Confirmar en Supabase (vía MCP o SQL) la existencia de `public.turnos_dilatacion`, el índice parcial `idx_turnos_dilatacion_activos`, RLS activa sin políticas de escritura pública y `REPLICA IDENTITY DEFAULT` (`relreplident = 'd'`).

### Verificación manual E2E (2 pestañas / 2 perfiles)
1. **Validar Q1 en Centrovisión**: verificar si el token técnico de Geclisa responde `200` en `turnos-por-dia` y `servicios/{preId}` para un `pre_id` ajeno, o activar el fallback `obtener_agenda_prestador`.
2. **Médico → Secretaria (en vivo)**: desde el perfil médico, abrir **Estado** y marcar `DILATAR_CON_CICLO` (y un segundo turno `DILATANDO`). Confirmar que aparecen al instante en la pestaña **En dilatación** de la secretaria con cronómetro corriendo y que la fila del médico conserva `lg:h-[68px]`.
3. **Secretaria → Médico (`DILATADO` + cronómetro dual)**: desde la bandeja de secretaria, cambiar a `DILATADO`. Verificar que en la fila del médico cambia de color en vivo, conserva `iniciado_at` (total sigue corriendo) y muestra el tiempo que tardó hasta dilatar (`dilatado_at - iniciado_at`).
4. **Turno sin `turnoId`**: probar sobre un turno tipo `sinturno_enespera` (solo `meId`) y confirmar que se persiste con `slot_key = "me:{meId}"` sin colisionar.
5. **Auto-clear al marcar `Atendido`**: el médico marca **Atendido** (o abre HC con doble clic) y la fila desaparece automáticamente de la bandeja de secretarias.
6. **Reversión desde `ModalDetalleTurno.tsx`**: abrir **Detalle** de un turno atendido y ejecutar **No atendido**; confirmar que vuelve a `En espera` en Geclisa.
7. **Aislamiento de permisos**: verificar que la secretaria en **Agenda por médico** no ve ni puede ejecutar `En curso`, `Atendido`, `No atendido`, `Historia Clínica`, `filtros` ni `privacidad` (y que el backend rechaza cualquier intento directo con `401`/`403`).
8. **Fallback de reconexión**: simular pérdida de conexión o volver foco a la pestaña y validar que **Actualizar** / `visibilitychange` resincroniza el estado sin errores.
