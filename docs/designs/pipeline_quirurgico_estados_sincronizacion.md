# Rediseño de la Máquina de Estados del Pipeline Quirúrgico y Sincronización Integral

*   **Author:** malko
*   **Status:** Proposed (Reviewed & Resolved)
*   **Date:** 2026-12-01

--------------------------------------------------------------------------------

## Overview

Este documento especifica el rediseño de las transiciones de estado y la sincronización entre **Expediente Quirúrgico**, **Pipeline Quirúrgico**, **Agenda & Slots (Quirófano)**, **Recepción del Día** y **Presupuestos**.

El cambio central establece que la etapa **`5. Programados Qx`** representa exclusivamente casos con **al menos un turno real activo en quirófano** (fecha, sala y horario asignados en `turnos_quirofano`), mientras que **`4. Confirmados`** agrupa los casos listos para programar (con o sin fecha definitiva acordada, incluyendo pacientes de Obra Social sin presupuesto).

## The Problem

Hoy el CRM confunde una fecha administrativa cargada en el Expediente (`fecha_definitiva_cirugia`) con una reserva física de quirófano (`turnos_quirofano`). Eso genera cuatro problemas operativos:

1. **Falsos programados (~254 casos):** al fijar una fecha definitiva sin sala ni horario, el caso salta automáticamente de `Confirmados` a `Programados Qx`, inflando la etapa 5 y dejando casi vacía la etapa 4.
2. **Retrocesos erráticos:** cuando Quirófano libera o cancela un turno, algunos flujos dejan el caso en `programado` (por ejemplo, en bilaterales) o lo devuelven a `en_analisis` / `en_asesoramiento` en lugar de `confirmado`.
3. **Visibilidad incompleta en bilaterales escalonados:** en cirugías de ambos ojos en días distintos (como *VILLEGAS, RITA ADRIANA*), el Pipeline solo muestra la fecha del primer turno en lugar de listar ambos turnos reales, y tampoco distingue cuándo solo 1 de los 2 ojos tiene sala y horario.
4. **Aprobación de presupuesto sin aviso accionable:** cuando un presupuesto pasa a `aprobado` pero falta definir LIO comercial (Gate G3) o fecha quirúrgica, la asesora no recibe una señal destacada en el Pipeline para retomar el caso.

## Goals

*   Garantizar que `5. Programados Qx` contenga únicamente casos con turno real activo en `turnos_quirofano` (fecha + sala + horario).
*   Promover automáticamente a `4. Confirmados` al fijar `fecha_definitiva_cirugia` sin sala ni horario (cubriendo pacientes de Obra Social sin presupuesto), respetando Gate G3 cuando la práctica requiera LIO.
*   Retroceder automáticamente de `5. Programados Qx` a `4. Confirmados` cuando se cancelen o liberen todos los turnos activos (incluyendo casos bilaterales donde el 1.º ojo ya fue `operado` y el 2.º ojo aún no tiene turno).
*   Mostrar en las tarjetas del Pipeline (Kanban y Vista Vertical) todos los turnos activos del caso (1.º y 2.º ojo con fecha, horario y sala) y un badge distintivo **`Parcialmente Programado (1/2 ojos)`** cuando falte agendar el 2.º ojo.
*   Destacar en el Pipeline un chip **`Presupuesto Aprobado`** en etapas previas (`en_analisis` y `confirmado`) con acción inmediata (`proxima_accion_fecha = hoy`) hasta que se asigne turno en quirófano.
*   Reconciliar de forma segura e idempotente (`dry_run` + ejecución) los casos históricos inconsistentes en etapas de quirófano sin turno real hacia el estado calculado por la máquina de estados.

## Non-Goals

*   Modificar el origen de datos de **Recepción del Día** (ya consulta turnos reales en `turnos_quirofano`).
*   Crear una nueva columna Kanban en el Pipeline para casos parcialmente programados (se resuelve con un badge dentro de `5. Programados Qx`).
*   Desactivar o flexibilizar **Gate G3** (exigencia de definir LIO comercial en prácticas que lo requieren).

## Critical User Journeys (CUJs)

### CUJ 1: Paciente de Obra Social con Fecha Acordada (sin sala/hora aún) y Gate G3

*   **Given**: Un caso quirúrgico en `2. En Asesoramiento` o `3. En Análisis` (Obra Social sin presupuesto).
*   **When**: La asesora carga `fecha_definitiva_cirugia` en el Expediente sin seleccionar sala ni horario y guarda.
*   **Then**:
    *   Si la práctica requiere LIO y está en `A Definir` (falla Gate G3), el guardado se bloquea con error HTTP 400 pidiendo seleccionar LIO comercial.
    *   Si cumple Gate G3 (o no requiere LIO), el caso pasa automáticamente a `4. Confirmados`, no crea turnos en `turnos_quirofano` y aparece en la bandeja de pendientes de `Agenda & Slots` con `fecha_sugerida_pendiente`.

### CUJ 2: Asignación y Cancelación de Turno en Quirófano

*   **Given**: Un caso en `4. Confirmados`.
*   **When**: Quirófano (en `Agenda & Slots`) o Asesoramiento (en el Expediente) asigna fecha + sala + hora de inicio; luego, en otro momento, Quirófano cancela ese único turno.
*   **Then**: Al asignar el turno completo, el caso pasa a `5. Programados Qx`, limpia cualquier `proxima_accion` generada automáticamente por aprobación de presupuesto y aparece en `Recepción del Día` en su fecha; al cancelar el único turno activo, el caso retrocede automáticamente a `4. Confirmados`.

### CUJ 3: Cirugía Bilateral Escalonada (Ambos Ojos en Días Distintos)

*   **Given**: Un caso `AO` con modalidad escalonada en `4. Confirmados`.
*   **When**: Se agenda solo el 1.º ojo (fecha + sala + hora).
*   **Then**: El caso avanza a `5. Programados Qx` con el badge clicable `Parcialmente Programado (1/2 ojos)` hacia `Agenda & Slots`, donde el 2.º ojo sigue pendiente con `ojo_pendiente` y `fecha_sugerida_pendiente`. Al agendar el 2.º ojo, la tarjeta del Pipeline muestra ambos turnos (1.º y 2.º ojo). Si el 1.º ojo pasa a `operado` y el 2.º ojo ya tiene turno activo, permanece en `5. Programados Qx` sin badge parcial (`completo`); si el 1.º ojo pasa a `operado` y el 2.º ojo aún no tiene turno, vuelve a `4. Confirmados` con badge `1/2 ojos operado — falta 2.º ojo`.

### CUJ 4: Presupuesto Aprobado con LIO o Fecha Pendiente

*   **Given**: Un caso en `3. En Análisis` con presupuesto enviado.
*   **When**: El presupuesto se marca como `aprobado`.
*   **Then**: Si falta definir el LIO comercial, el caso permanece en `3. En Análisis` (Gate G3) con chip destacado `Presupuesto Aprobado` y `proxima_accion_fecha = hoy` (hora local Argentina); si el LIO ya está definido, pasa a `4. Confirmados` conservando el chip destacado para que la asesora coordine fecha/sala. Si el presupuesto aprobado luego se revierte/rechaza sin `fecha_definitiva_cirugia` ni turno, el caso vuelve a `3. En Análisis`.

### CUJ 5: Reconciliación Histórica de Casos Inconsistentes

*   **Given**: Casos históricos en `asesorias_quirurgicas` con estado `programado` (o `en_espera`/`pre_quirofano`/`en_operacion`) pero sin turnos reales en `turnos_quirofano`.
*   **When**: Un administrador ejecuta `POST /api/admin/reconciliar-pipeline-programados` en `dry_run=true` y luego `dry_run=false`.
*   **Then**: Cada caso se reevalúa con `resolver_estado_caso_quirurgico` pasando a `confirmado` (u `operado` si corresponde), preservando su `fecha_definitiva_cirugia`, sin disparar WhatsApp ni modificar `presupuestos`, y dejando auditoría en `system_logs`.

## Technical Plan (Architecture)

### 1. Diccionario de Estados y Campos de Datos

| Entidad / Campo | Valores / Tipo | Significado Operativo |
| --- | --- | --- |
| `asesorias_quirurgicas.estado` | `derivado`, `en_asesoramiento`, `en_analisis`, `confirmado`, `programado`, `operado`, `cancelado`, `perdido`, `descartado` | Etapa macro del caso quirúrgico en el Pipeline. Estados terminales (`cancelado`, `perdido`, `descartado`) son inmutables ante recálculos automáticos. |
| `turnos_quirofano.estado` | `programado`, `en_espera`, `pre_quirofano`, `en_operacion`, `operado`, `cancelado` | Estado de ejecución en sala física. Los primeros 4 cuentan como **turnos activos en quirófano**; `operado` cuenta como **ojo ejecutado**. |
| `checklist_prequirurgico._progreso_bilateral` | JSONB `{es_bilateral, od_operado, oi_operado}` en `asesorias_quirurgicas` | Registro clínico de avance por ojo cuando uno o ambos ojos ya fueron operados. |
| `checklist_prequirurgico._meta_bilateral` | JSONB `{modalidad, orden, fecha_probable_2do_ojo, fecha_definitiva_2do_ojo}` | Metadatos de cirugía bilateral escalonada en el Expediente, incluyendo la fecha definitiva del 2.º ojo. |
| `presupuestos.estado` | `borrador`, `enviado`, `aprobado`, `rechazado`, `vencido` | Fuente única de verdad para `presupuesto_aprobado` (`estado == 'aprobado'`). |

### 2. Motor Determinista de Estados en Backend (`backend/app/db.py`)

Se unifica la derivación de etapa en una función pura **`resolver_estado_caso_quirurgico(asesoria, turnos_no_cancelados)`** y un **único wrapper de persistencia `evaluar_y_sincronizar_estado_caso_quirurgico(asesoria_id)`** (eliminando el fallback peligroso por `paciente_id` para consultar `turnos_quirofano` estrictamente por `asesoria_id`):

1. **Estados terminales (`cancelado`, `perdido`, `descartado`)**: cortocircuito inmediato; no se alteran automáticamente.
2. **`operado`**:
   - Unilateral / Bilateral simultáneo (`AO` mismo día): existe turno `operado` y 0 turnos activos pendientes.
   - Bilateral escalonado (`AO` en 2 días): ambos ojos (`OD` y `OI`) tienen turno `operado` o ambos figuran operados en `_progreso_bilateral`.
3. **`programado`**: si existe al menos 1 turno activo en `turnos_quirofano` con `estado IN ('programado', 'en_espera', 'pre_quirofano', 'en_operacion')` y slot completo (`fecha_cirugia`, `quirofano_id`, `hora_inicio`).
4. **`confirmado`**: cuando no cumple (1), (2) ni (3), y cumple alguna de estas condiciones:
   - Tiene `fecha_definitiva_cirugia` válida (y pasa Gate G3 si requiere LIO).
   - Retrocedió desde `programado` al cancelarse/liberarse los turnos activos (incluyendo bilateral escalonado con 1.º ojo `operado` y 2.º ojo sin turno), salvo retroceso explícito del usuario en el stepper hacia `en_analisis`/`en_asesoramiento`.
   - Su presupuesto está `aprobado` y supera Gate G3.
5. **`en_analisis` / etapa previa**: si no cumple las anteriores (por ejemplo, presupuesto `aprobado` con LIO pendiente por Gate G3, presupuesto revertido sin fecha definitiva, o se limpió `fecha_definitiva_cirugia` sin haber estado confirmado previamente).

```mermaid
flowchart LR
    A["2. En Asesoramiento / 3. En Análisis"] -->|"Fecha Definitiva sin sala/hora (G3 OK)"| B["4. Confirmados"]
    A -->|"Fecha Definitiva (G3 NOT OK)"| A_ERR["Error 400: Definir LIO comercial"]
    A -->|"Presupuesto Aprobado (sin LIO)"| A1["3. En Análisis + Chip Presupuesto Aprobado"]
    A1 -->|"Define LIO (G3 OK)"| B
    B -->|"Turno completo en turnos_quirofano (1+ ojo)"| C["5. Programados Qx (1/2 ojos -> Badge Parcial)"]
    C -->|"Cancela/libera todos los turnos activos"| B
    C -->|"1.º ojo operado, 2.º ojo sin turno"| B
    C -->|"Todos los ojos operados"| D["6. Operado"]
```

### 3. Contratos de API, Helper Bilateral y Proyecciones

*   **Helper compartido `_resolver_contexto_bilateral(asesoria, turnos_no_cancelados)` (`backend/app/db.py`)**:
    *   Centraliza modalidad (`escalonada` | `simultanea` | `unilateral`), orden (`OD_primero` | `OI_primero`), `turnos_activos` (solo `programado`, `en_espera`, `pre_quirofano`, `en_operacion`), `turnos_operados`, `ojos_pendientes` y `programacion_bilateral_estado`:
        *   Unilateral / `AO` simultáneo: `'completo'` si tiene >=1 turno activo u operado; `'sin_turnos'` si 0.
        *   Bilateral escalonado: `'completo'` si `OD` y `OI` están cubiertos (`ojos_operados | ojos_con_turno_activo`); `'parcial'` si exactamente 1 ojo tiene turno activo y el otro está pendiente; `'sin_turnos'` si 0 turnos activos.
*   **`get_pipeline_quirurgico` (`backend/app/db.py`)**:
    *   Batch-fetch de `turnos_quirofano` (ordenados `fecha_cirugia ASC, hora_inicio ASC`) y `presupuestos` en lotes de 80 (sin consultas N+1).
    *   Incluye `pre_quirofano` en el mapeo hacia `programado`.
    *   Expone por caso: `turnos_activos: list` (manteniendo `turno_quirofano_info = turnos_activos[0]` por compatibilidad), `turnos_operados: list`, `programacion_bilateral_estado`, `ojos_operados: list`, y `presupuesto_aprobado: bool` (fuente única: `presupuestos.estado == 'aprobado'`).
*   **`get_asesorias_confirmadas_pendientes` (`backend/app/db.py`)**:
    *   Devuelve casos en `confirmado` y bilaterales escalonados en `programado` con `programacion_bilateral_estado == 'parcial'`, exponiendo los campos normalizados `ojo_pendiente` (`'OD' | 'OI' | 'AO' | None`) y `fecha_sugerida_pendiente` (`YYYY-MM-DD | None` resuelta desde `fecha_definitiva_cirugia` o `_meta_bilateral.fecha_definitiva_2do_ojo`).
*   **`cambiar_estado_presupuesto` (`backend/app/db.py`)**:
    *   Al aprobar un presupuesto, si queda en `en_analisis` (falta LIO) o pasa a `confirmado` sin turno real, asigna `proxima_accion_fecha = hoy` (zona `America/Argentina/Buenos_Aires`) y `proxima_accion_texto = "Presupuesto aprobado: definir LIO / coordinar turno Qx"`. Al crearse un turno en `turnos_quirofano`, si `proxima_accion_texto` corresponde a ese aviso automático, se limpia automáticamente para no contaminar las métricas de Recontactos.
*   **`POST /api/admin/reconciliar-pipeline-programados` (`backend/app/main.py`)**:
    *   Protegido con `Depends(require_any_module_permission([]))` (`app.auth`).
    *   Parámetro `dry_run: bool = True`. Evalúa con `resolver_estado_caso_quirurgico` por fila; en `dry_run=false` ejecuta actualización atómica optimista (`WHERE estado IN (...)`) sin disparar WhatsApp ni `sincronizar_presupuesto_desde_caso_quirurgico`, registrando auditoría con `log_event(...)` (`app.services.logger_service`).

### 4. Sincronización en Frontend

*   **Expediente (`CasoFormularioActivo.tsx`)**: envía los campos de dominio (`fecha_definitiva_cirugia`, `quirofano_id`, `hora_inicio`, `_lio_seleccion`) y deja que el backend derive la etapa autoritativa salvo retroceso manual explícito en el stepper.
*   **Componente Compartido (`PipelineTurnosYBadges.tsx`)**: define la interfaz estricta `TurnoActivo` y renderiza de forma unificada en Kanban (`pipeline-quirurgico/page.tsx`) y `VistaVerticalPipeline.tsx`:
    *   Lista de todos los `turnos_activos` (ojo, fecha, horario y quirófano).
    *   Badge clicable **`Parcialmente Programado (1/2 ojos)`** (en `5. Programados Qx`) y **`1/2 ojos operado — falta 2.º ojo`** (en `4. Confirmados`) con enlace directo a `/programacion-quirurgica?asesoria_id=...&paciente_id=...`.
    *   Chip destacado **`Presupuesto Aprobado`** visible únicamente en etapas pre-programadas (`en_analisis` y `confirmado`).
*   **Agenda & Slots (`programacion-quirurgica/page.tsx`)**: al seleccionar un caso pendiente con `fecha_sugerida_pendiente`, actualiza `fechaSeleccionada` para alinear tanto la grilla como `FichaTurnoModal`.

## Non-Functional Requirements

*   **Seguridad e Idempotencia de Migración**: La reconciliación histórica se ejecuta primero en `dry_run=true` y no dispara envíos de WhatsApp, cambios en `presupuestos` ni cancelaciones en cascada; utiliza actualización optimista para evitar sobrescribir reservas concurrentes.
*   **Rendimiento y Cero N+1**: `get_pipeline_quirurgico` resuelve `turnos_quirofano` y `presupuestos` en lotes de 80 IDs.

## Alternatives Considered

### Alternative A: Mantener bilaterales escalonados con 1/2 ojos agendados en `4. Confirmados`

*   **Pros**: Garantiza que `5. Programados Qx` solo contenga casos con el 100 % de sus ojos agendados.
*   **Cons**: Deja en `Confirmados` a pacientes que ya tienen un turno real reservado en `turnos_quirofano` para su 1.º ojo, mezclándolos con pacientes sin ningún turno asignado.
*   **Reason for Rejection**: `Rejected by author: al agendar el 1.º ojo el caso ya tiene reserva real en quirófano y debe avanzar a Programados Qx con un badge distintivo (Parcialmente Programado 1/2 ojos), manteniendo el 2.º ojo pendiente en Agenda & Slots.`

### Alternative B: Auto-confirmar o asignar un LIO por defecto al aprobar un presupuesto sin LIO definido

*   **Pros**: Permite que todo presupuesto aprobado salte inmediatamente a `4. Confirmados`.
*   **Cons**: Viola Gate G3 y puede seleccionar un lente equivocado cuando el presupuesto contiene múltiples opciones comerciales para comparación del paciente.
*   **Reason for Rejection**: `Rejected by author: se mantiene Gate G3; si falta definir LIO el caso permanece en En Análisis con chip destacado Presupuesto Aprobado y Próxima Acción automática para la asesora.`

### Alternative C: Crear una nueva columna Kanban dedicada a `Parcialmente Programados`

*   **Pros**: Separa visualmente en columna aparte los casos bilaterales de 1/2 ojos.
*   **Cons**: Aumenta el ancho del tablero Kanban e implica modificar todas las métricas de embudo y filtros de etapas en Pipeline y Dashboard.
*   **Reason for Rejection**: `Rejected by author: se resuelve dentro de Programados Qx mediante metadata y badge visual sin alterar la estructura de etapas.`

## Detailed Implementation Plan

### Target Files to Create/Modify

#### 1. `backend/app/db.py` (Modify)

*   **Type / Scope**: Python Data & State Machine Layer.
*   **Proposed Changes**:
    *   Crear `_resolver_contexto_bilateral(asesoria, turnos_no_cancelados)` y `resolver_estado_caso_quirurgico(asesoria, turnos_no_cancelados)` como únicas fuentes puras de lógica bilateral y derivación de estado (incluyendo estados terminales y validación Gate G3).
    *   Actualizar `evaluar_y_sincronizar_estado_caso_quirurgico` para que sea el único wrapper de persistencia sobre `resolver_estado_caso_quirurgico` y **eliminar el fallback por `paciente_id`** (consultar estrictamente por `asesoria_id`).
    *   Invocar `evaluar_y_sincronizar_estado_caso_quirurgico` desde `crear_asesoria_quirurgica`, `actualizar_asesoria_quirurgica` (respetando `retrocedio_desde_programado`), `eliminar_turno_quirofano`, `suspender_o_reprogramar_turno_quirofano` (`reprogramar_sin_fecha` -> `'confirmado'`) y `sincronizar_asesoria_desde_quirofano`.
    *   En `cambiar_estado_presupuesto`: usar `ZoneInfo("America/Argentina/Buenos_Aires")` para `hoy`, setear `proxima_accion_fecha` / `proxima_accion_texto` al aprobar si falta LIO o turno, y limpiar esa `proxima_accion` en `crear_turno_quirofano` / `sincronizar_turno_quirofano_desde_asesoria`.
    *   En `get_pipeline_quirurgico`: batch-fetch de `turnos_quirofano` (`fecha_cirugia ASC, hora_inicio ASC`) y `presupuestos` en lotes de 80; mapear `pre_quirofano` a `programado`; exponer `turnos_activos`, `turnos_operados`, `programacion_bilateral_estado`, `ojos_operados` y `presupuesto_aprobado`.
    *   En `get_asesorias_confirmadas_pendientes`: incluir bilaterales en `programado` con `programacion_bilateral_estado == 'parcial'` y exponer `ojo_pendiente` y `fecha_sugerida_pendiente`.
    *   Agregar `reconciliar_pipeline_programados(dry_run: bool = True)` reutilizando `resolver_estado_caso_quirurgico` con actualización optimista y `log_event(...)`.

#### 2. `backend/app/main.py` (Modify)

*   **Type / Scope**: FastAPI Endpoint Layer.
*   **Proposed Changes**:
    *   Exponer `POST /api/admin/reconciliar-pipeline-programados` protegido con `Depends(require_any_module_permission([]))` y query param `dry_run: bool = True`.

#### 3. `frontend/src/components/asesoria/CasoFormularioActivo.tsx` (Modify)

*   **Type / Scope**: React Client Component (Expediente Quirúrgico).
*   **Proposed Changes**:
    *   En `handleGuardarCambios`: enviar los campos de dominio sin forzar `estadoEfectivo = 'confirmado'` ni `'programado'` de forma independiente al backend cuando el caso ya tiene turno o no cumple Gate G3; conservar únicamente la pre-validación UX de Gate G3 cuando corresponda.

#### 4. `frontend/src/components/pipeline/PipelineTurnosYBadges.tsx` (Create)

*   **Type / Scope**: React Shared UI Component & TypeScript Contract.
*   **Proposed Changes**:
    *   Definir la interfaz `TurnoActivo` y exportar el componente compartido que renderiza la lista de `turnos_activos` (ojo, fecha, hora y sala), el badge clicable **`Parcialmente Programado (1/2 ojos)`**, el badge **`1/2 ojos operado — falta 2.º ojo`** en `confirmado`, y el chip **`Presupuesto Aprobado`** en etapas `en_analisis`/`confirmado`.

#### 5. `frontend/src/app/pipeline-quirurgico/page.tsx` (Modify)

*   **Type / Scope**: Next.js Page (Kanban y Encabezados del Pipeline).
*   **Proposed Changes**:
    *   Actualizar `AsesoriaCasoPipeline` con `turnos_activos?: TurnoActivo[]`, `programacion_bilateral_estado`, `ojos_operados` y `presupuesto_aprobado`.
    *   Actualizar subtítulos de `4. Confirmados` y `5. Programados Qx` e integrar `<PipelineTurnosYBadges />` en las tarjetas Kanban.

#### 6. `frontend/src/components/pipeline/VistaVerticalPipeline.tsx` (Modify)

*   **Type / Scope**: React Client Component (Vista Vertical del Pipeline).
*   **Proposed Changes**:
    *   Integrar `<PipelineTurnosYBadges />` en las filas de la Vista Vertical para mantener paridad visual y de enlaces con el Kanban.

#### 7. `frontend/src/app/programacion-quirurgica/page.tsx` (Modify)

*   **Type / Scope**: Next.js Page (`Agenda & Slots` de Quirófano).
*   **Proposed Changes**:
    *   En `cargarCasosConfirmados` (cuando llega `paramAsesoriaId`) y en `handleAgendarCasoConfirmado`, leer `caso.fecha_sugerida_pendiente` y actualizar `setFechaSeleccionada(fSug.slice(0, 10))`.

#### 8. `backend/tests/test_actualizar_asesoria_quirurgica.py` (Modify)

*   **Type / Scope**: Pytest Suite.
*   **Proposed Changes**:
    *   Actualizar `test_auto_transicion_a_programado_al_fijar_fecha_definitiva` para validar que `fecha_definitiva_cirugia` sin sala/hora transiciona a `'confirmado'`, manteniendo intacto `test_get_asesorias_confirmadas_pendientes_incluye_programados_sin_turno`.

#### 9. `backend/tests/test_pipeline_estados_turnos.py` (Create)

*   **Type / Scope**: Pytest Suite (Unit, State Machine & Projection Tests).
*   **Proposed Changes**:
    *   Cubrir: (a) estados terminales inmutables y Gate G3 al fijar `fecha_definitiva_cirugia`; (b) retroceso `programado` -> `confirmado` al cancelar/eliminar único turno; (c) bilateral escalonado 1/2 ojos -> `programado` (`'parcial'`), 1.º operado + 2.º programado -> `programado` (`'completo'`), 1.º operado + 2.º sin turno -> `confirmado`; (d) `get_pipeline_quirurgico` y `get_asesorias_confirmadas_pendientes` (`turnos_activos` ordenados, `presupuesto_aprobado`, `fecha_sugerida_pendiente`, `ojo_pendiente`); (e) `cambiar_estado_presupuesto` y limpieza al agendar; (f) `reconciliar_pipeline_programados(dry_run=True/False)`.

### Verification Plan

*   **Compilation/Build**: `cd frontend; npm run build` (0 errores TypeScript/Next.js).
*   **Unit & Projection Tests**: `python -m pytest backend/tests/test_actualizar_asesoria_quirurgica.py backend/tests/test_pipeline_estados_turnos.py backend/tests/test_creacion_caso_sin_turno_automatico.py -v` (100 % passing).
*   **Reconciliation Dry-Run**: Ejecutar `POST /api/admin/reconciliar-pipeline-programados?dry_run=true` y auditar el listado antes de ejecutar `dry_run=false`.

--------------------------------------------------------------------------------

*Drafted with EGM*
