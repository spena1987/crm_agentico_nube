# Flujo Unificado de Lente Intraocular (LIO) Quirúrgico

*   **Author:** malko
*   **Status:** Revised (post-EGM Review)
*   **Date:** 2026-12-27

--------------------------------------------------------------------------------

## Overview

Este documento define el diseño técnico para unificar el ciclo de vida del lente intraocular (LIO) entre las pantallas del CRM quirúrgico: Asesoramiento / Expediente quirúrgico, la bandeja de Pendientes Administrativos y Firmas, la Mesa de Cálculo de LIO, la Historia Clínica (pestaña Quirófano), los dos modales de quirófano (`Programar Cirugía en Quirófano` y `Quirófano en Vivo`) y el Protocolo Quirúrgico en PDF.

Toda cirugía confirmada que requiera LIO aparece en una nueva pestaña **`Cálculo de LIO`** dentro de la bandeja de Pendientes (tratando casos bilaterales `AO` como dos ítems independientes `OD` y `OI` sobre los nodos `_lio_calculo_od` / `_lio_calculo_oi` ya existentes en el repositorio), enlaza con exactitud al turno/asesoría y ojo en la Mesa de Cálculo, expone el cálculo sellado y cualquier modificación de quirófano en la Historia Clínica y en el PDF del protocolo, normaliza el formato de dioptrías con signo `+` inicial, y permite al personal de quirófano editar los seis parámetros ópticos en ambos modales sin sobrescribir el cálculo original del médico.

## The Problem

Hoy el envío desde el expediente quirúrgico hacia la Mesa de Cálculo funciona y el turno se refleja en la Historia Clínica, pero persisten seis brechas concretas:

1. **Confirmación en Asesoramiento invisible en `Pendientes`:** cuando un paciente confirma una cirugía con LIO desde Asesoramiento, el cirujano no recibe el ítem en `BandejaPendientesMedicosDrawer.tsx`, que hoy solo expone `Pedidos` y `Firmas Electrónicas`.
2. **Navegación sin contexto de turno ni ojo:** los enlaces desde `TabQuirofanoHCE.tsx` y ambos modales de quirófano hacia `/calculo-lio` omiten `turno_id`, `asesoria_id` y `ojo`. Además, `calculo-lio/page.tsx` restaura filtros desde `localStorage` antes de resolver la URL, lo que puede ocultar el caso enlazado o seleccionar otro paciente/ojo. Si falta el DNI, `TabQuirofanoHCE.tsx` no renderiza el enlace.
3. **Ausencia de datos de LIO en Historia Clínica:** `TabQuirofanoHCE.tsx` no recibe ni muestra el cálculo sellado del LIO ni `override_quirofano` en turnos asignados ni en asesorías confirmadas sin turno.
4. **Error de dioptría con signo `+` inicial:** valores almacenados como `"+20.00"` se renderizan como `++20.00 D` en `FichaTurnoModal.tsx` y en `CasoFormularioActivo.tsx`, y dejan vacío el `<input type="number">` porque HTML5 descarta cadenas con `+` inicial. Además, `TabProgramacionLio.tsx` compara `lente_dioptria` con `===` y parsea sin sanitizar comas decimales al resolver SKU.
5. **Edición bloqueada e incompleta en Quirófano y PDF:**
   * `TabProgramacionLio.tsx` oculta la grilla manual de los 6 parámetros ópticos (`lente_tipo`, `lente_dioptria`, `es_torico`, `lente_torico_valor`, `lente_torico_eje`, `lente_incision_grados`) cuando existen planes biométricos del cirujano, y no muestra `override_quirofano` ni captura `motivo_override`.
   * `_procesar_lio_desde_quirofano` (`backend/app/db.py`) y `FichaTurnoModal.tsx` solo detectan cambios en `lente_tipo`, `lente_dioptria` y `es_torico`, omitiendo `lente_torico_valor`, `lente_torico_eje` y `lente_incision_grados`.
   * `generar_pdf_parte_quirurgico` (`backend/app/services/pdf_service.py`) no imprime `override_quirofano` ni `lente_incision_grados`.
6. **Correcciones puntuales en `calculo-lio/page.tsx`:** `handleToggleReservaStock` actualiza ítems por `turno_id` sin validar `ojo` (afectando ambos ojos en casos `AO`), y `handleReabrirCalculo` registra `cirujano_nombre` en lugar del usuario autenticado (`currentUserName`).

## Goals

*   **Fuente única de verdad en Pendientes:** agregar una tercera pestaña `Cálculo de LIO` en `BandejaPendientesMedicosDrawer.tsx` respaldada por una proyección en vivo de solo lectura sobre los casos/turnos confirmados elegibles para LIO (sin tabla espejo), reflejando cancelaciones, reprogramaciones, cambios de ojo y reasignaciones de cirujano en la siguiente lectura.
*   **Visibilidad controlada y contador personal:** mostrar la pestaña `Cálculo de LIO` con acceso a los casos propios del cirujano y vista global restringida según permiso de backend. Sumar `lio_pendientes` al badge global `total_badge` **únicamente** para los casos asignados al cirujano autenticado (un caso `AO` sin sellar aporta `2`).
*   **Bilateralidad independiente sobre el modelo existente (`_lio_calculo_od` / `_lio_calculo_oi`):** expandir toda cirugía `AO` en dos ítems independientes (`OD` y `OI`) sin duplicados entre asesoría y turno. Ante un cambio `OD` ↔ `OI` sobre un ojo sellado, archivar el nodo previo en auditoría y abrir el nuevo ojo sin calcular (nunca copiar potencia biométrica entre ojos).
*   **Enlaces exactos sin colisión de filtros:** enlazar desde `Pendientes`, `TabQuirofanoHCE.tsx` (turnos y asesorías sin turno), `FichaTurnoModal.tsx` y `TabProgramacionLio.tsx` hacia `/calculo-lio` con `busqueda`, `turno_id`, `asesoria_id` y `ojo`, evitando que filtros guardados en `localStorage` oculten el destino o abran un paciente distinto si el ID ya no está disponible.
*   **Coexistencia completa de `override_quirofano`:** permitir editar los 6 parámetros ópticos (`lente_tipo`, `lente_dioptria`, `es_torico`, `lente_torico_valor`, `lente_torico_eje`, `lente_incision_grados`) en `FichaTurnoModal.tsx` y en `ModalDetalleCirugiaEnVivo.tsx` / `TabProgramacionLio.tsx`, preservando en el backend el cálculo original del médico (`calculo_medico_original`) y exponiendo ambos valores en Historia Clínica (`TabQuirofanoHCE.tsx`) y en el Protocolo Quirúrgico PDF (`pdf_service.py`).
*   **Normalización de dioptrías:** corregir `++20.00 D`, el `<input type="number">` vacío, la comparación del plan seleccionado y la sanitización en `resolverSku` usando utilidades compartidas (`frontend/src/lib/lioUtils.ts`).

## Non-Goals

*   Crear una tabla espejo `pendientes_lio` o insertar filas sintéticas en `pedidos_medicos`.
*   Migrar o reemplazar el almacenamiento JSONB por ojo (`_lio_calculo_od` / `_lio_calculo_oi`) por una nueva tabla 1:N.
*   Replicar las acciones administrativas de `pedidos_medicos` (`Observar`, `Devolución`, notificaciones WhatsApp) para ítems de `Cálculo de LIO`.
*   Copiar automáticamente el cálculo biométrico sellado de un ojo al ojo contralateral ante un cambio de ojo.
*   Agregar un runner de pruebas frontend (Jest/Vitest) en este alcance (`frontend/package.json` hoy no tiene uno configurado).
*   Corregir llamadas `fetch` preexistentes sin encabezados de autenticación en `TabProgramacionLio.tsx` (se deja registrado como deuda técnica separada).
*   Refactorizar secciones no vinculadas al flujo de LIO en `FichaTurnoModal.tsx` o `calculo-lio/page.tsx`.

## Open Questions

*   **Índices de consulta en Supabase para `/resumen`:** validar en la base de datos productiva si `asesorias_quirurgicas` y `turnos_quirofano` tienen índices parciales sobre estados activos no terminales (`estado`, `lleva_lente`). Si faltan, agregar una migración aditiva de índice antes del rollout para acotar latencia del polling.

## Critical User Journeys (CUJs)

### CUJ 1: Confirmación desde Asesoramiento y acceso desde Pendientes

*   **Given**: Un paciente con una cirugía elegible para LIO confirmada desde Asesoramiento (`estado = confirmado`, requiere LIO, cirujano asignado `Dr. X` con `prestador_id` / `geclisa_pre_id` vinculado).
*   **When**: El `Dr. X` abre la bandeja de `Pendientes`, selecciona la pestaña `Cálculo de LIO` y hace clic en el ítem del paciente.
*   **Then**: El badge superior incluye el caso para `Dr. X`. El clic abre `/calculo-lio` con el paciente, turno/asesoría y ojo exactos seleccionados, omitiendo temporalmente filtros previos de `localStorage`.

### CUJ 2: Cirugía bilateral (`AO`) y sellado independiente

*   **Given**: Una asesoría o turno bilateral (`ojo = AO`) confirmado que requiere LIO.
*   **When**: El médico sella `_lio_calculo_od` y aún no calcula `_lio_calculo_oi`.
*   **Then**: `OD` desaparece de la lista de pendientes y se muestra como `Sellado` en `TabQuirofanoHCE.tsx`, mientras `OI` permanece pendiente en `Cálculo de LIO` (aportando `1` al `total_badge` del cirujano) con su propio enlace.

### CUJ 3: Edición no destructiva en Quirófano (ambos modales y PDF)

*   **Given**: Un turno con cálculo biométrico sellado por el cirujano (`Clareon PanOptix`, `+20.00 D`).
*   **When**: El personal de quirófano abre `Programar Cirugía en Quirófano` (`FichaTurnoModal.tsx`) o `Quirófano en Vivo` (`ModalDetalleCirugiaEnVivo.tsx` / `TabProgramacionLio.tsx`) y modifica cualquiera de los 6 parámetros ópticos (`lente_tipo`, `lente_dioptria`, `es_torico`, `lente_torico_valor`, `lente_torico_eje`, `lente_incision_grados`).
*   **Then**: El input numérico muestra inicialmente `20.00` (nunca vacío ni `++20.00 D`). El modal detecta la diferencia, permite ingresar `motivo_override` y guarda vía `PUT /api/turnos-quirofano/{id}`. El backend preserva intacto `override_quirofano.calculo_medico_original` (write-once), registra `lente_aplicado_quirofano` con usuario/timestamp/motivo, y ambos modales, `TabQuirofanoHCE.tsx` y `generar_pdf_parte_quirurgico` distinguen el cálculo original del lente aplicado.

### CUJ 4: Reasignación, cancelación o cambio de ojo

*   **Given**: Una cirugía confirmada con pendiente o cálculo sellado de LIO.
*   **When**: Desde Asesoramiento (`PUT /api/asesorias-quirurgicas/{id}`) o Quirófano (`PUT /api/turnos-quirofano/{id}`) se cancela la cirugía, se cambia el cirujano asignado o se modifica `ojo` (`OD` → `OI`).
*   **Then**: En la siguiente lectura, la cancelación retira el pendiente; el cambio de cirujano traslada el pendiente y su contador al nuevo cirujano; y el cambio `OD` → `OI` archiva `_lio_calculo_od` en el historial de auditoría y abre `OI` como pendiente sin calcular.

--------------------------------------------------------------------------------

## Technical Plan (Architecture)

### 1. Arquitectura y fuente única de verdad

No se crea una tabla espejo `pendientes_lio` ni filas sintéticas en `pedidos_medicos`. El diseño reutiliza los nodos JSONB por ojo ya existentes en el repositorio (`_lio_calculo_od` y `_lio_calculo_oi`, gestionados en `backend/app/db.py`) y aplica el patrón de lectura en vivo de `firmas_pendientes` (`backend/app/services/pendientes_medicos_service.py`).

```mermaid
flowchart LR
    A["Asesoramiento<br/>(asesorias_quirurgicas)<br/>_lio_calculo_od / _oi"] -->|"estado confirmado + requiere LIO"| P["Helper compartido en backend/app/db.py<br/>(elegibilidad + división AO + deduplicación)"]
    T["Quirófano<br/>(turnos_quirofano)<br/>_lio_calculo_od / _oi"] -->|"estado activo + requiere LIO"| P
    P -->|"conteo filtrado por cirujano + caché TTL"| R["GET /api/pendientes-medicos/resumen<br/>(polling 22-28 s)"]
    P -->|"listado paginado bajo demanda"| L["GET /api/pendientes-medicos/lio"]
    P -->|"enriquecimiento por paciente"| H["GET /api/oftalmo/pacientes/{id}/quirofano"]
    R --> B["Badge + Bandeja Pendientes<br/>(pestaña: Cálculo de LIO)"]
    L --> B
    B -->|"buildCalculoLioUrl"| C["Mesa de Cálculo de LIO<br/>(/calculo-lio)"]
    H --> HC["Historia Clínica<br/>(TabQuirofanoHCE)"]
    HC -->|"buildCalculoLioUrl"| C
    C -->|"sellar cálculo por ojo"| T
    C -->|"sellar cálculo por ojo"| A
    T --> M1["FichaTurnoModal<br/>(Programar Cirugía)"]
    T --> M2["ModalDetalleCirugiaEnVivo<br/>+ TabProgramacionLio"]
    M1 -->|"PUT /api/turnos-quirofano/{id}"| T
    M2 -->|"PUT /api/turnos-quirofano/{id}"| T
    T --> PDF["pdf_service.py<br/>(Protocolo Quirúrgico PDF)"]
```

### 2. Persistencia real por ojo (`AO`), elegibilidad y deduplicación

En `backend/app/db.py` (líneas ~9590–9665), cada registro quirúrgico (`asesorias_quirurgicas` y `turnos_quirofano`) ya mantiene nodos separados por ojo: `_lio_calculo_od` y `_lio_calculo_oi`, cada uno con estructura:

*   `lio_calculado: boolean`
*   `lio_calculado_at: string | null`
*   `lio_calculado_por: string | null`
*   `origen_calculo: 'medico' | 'quirofano' | null`
*   `opciones: OpcionLio[]` (planes biométricos cargados)
*   `lio_propuesto_ref` y `discrepancia_comercial_clinica`
*   `override_quirofano`: `{ activo, calculo_medico_original, lente_aplicado_quirofano, modificado_por, modificado_at, motivo }`
*   `historial_overrides: OverrideLogEntry[]`

Se extrae un helper único en `backend/app/db.py` (reutilizado por `/api/calculo-lio/pacientes`, `pendientes_medicos_service.py` y `GET /api/oftalmo/pacientes/{id}/quirofano`) con estas reglas exactas:

1.  **Predicado de elegibilidad LIO:** un registro es elegible cuando su `estado` es activo/confirmado (excluyendo `cancelado`, `suspendido`, `operado`, `realizado`, `completado`, `rechazado`) **y** requiere lente intraocular según `_caso_requiere_lente` (`lleva_lente = true` o práctica/nomenclador elegible para LIO).
2.  **Estados por ojo (usados en `TabQuirofanoHCE.tsx` y `Pendientes`):**
    *   `Sellado`: `nodo.lio_calculado === true`.
    *   `Borrador`: `nodo.lio_calculado !== true` y `len(nodo.opciones || []) > 0`.
    *   `Pendiente`: `nodo.lio_calculado !== true` y sin opciones cargadas (solo `Pendiente` y `Borrador` cuentan en `lio_pendientes`).
3.  **División bilateral (`AO`) y clave de deduplicación:**
    *   Todo registro con `ojo = 'AO'` se expande en dos ítems independientes (`OD` y `OI`), leyendo `_lio_calculo_od` y `_lio_calculo_oi` respectivamente.
    *   Clave de deduplicación: `("asesoria", asesoria_id, ojo)` cuando `asesoria_id` no es nulo (priorizando el `turno_quirofano` sobre la `asesoria` sin turno), o `("turno", turno_id, ojo)` cuando `asesoria_id IS NULL`.
    *   Un caso `AO` con ambos ojos sin sellar aporta `2` a `lio_pendientes` / `total_badge`.
4.  **Archivo ante cambio de ojo (`OD` ↔ `OI`):**
    *   Ejecutado en `actualizar_asesoria_quirurgica` y `actualizar_turno_quirofano` (`backend/app/db.py`).
    *   `OD` → `AO`: conserva `_lio_calculo_od` sellado y `OI` queda pendiente sin calcular.
    *   `OD` → `OI` (o `OI` → `OD`): si el ojo previo tenía `lio_calculado = true`, su nodo completo se anexa al arreglo `historial_cambios_ojo` (junto con `ojo_anterior`, `ojo_nuevo`, `archivado_at` y `archivado_por`), se limpia el nodo activo del ojo anterior y el nuevo ojo arranca vacío (`lio_calculado = false`). Nunca se copia la potencia biométrica entre ojos.
    *   `AO` → `OD` (o `OI`): el ojo removido deja de proyectarse como pendiente y conserva su nodo archivado en `historial_cambios_ojo` si estaba sellado.

### 3. Contrato de API, Polling y control de Disk IO en Supabase

`usePendientesResumen.ts` consulta `/api/pendientes-medicos/resumen` cada 22–28 segundos por pestaña visible. Para mantener acotada la carga en Supabase:

*   **`GET /api/pendientes-medicos/resumen`** (extendido, reutiliza `_perm_ver_o_firmas`):
    *   **Atajo para no-cirujanos:** si el actor no tiene `actor.prestador_id` ni `actor.geclisa_pre_id`, **no** ejecuta ninguna consulta sobre `asesorias_quirurgicas` ni `turnos_quirofano` y devuelve `lio_pendientes = 0` directamente.
    *   **Consulta acotada para cirujanos:** selecciona solo las columnas necesarias para elegibilidad, identidad y nodos por ojo (`id`, `asesoria_id`, `ojo`, `estado`, `lleva_lente`, `practica_nombre`, `cirujano_id`, `medico_cirujano_id`, `cirujano_nombre`, `checklist_prequirurgico` o metadata LIO mínima) filtrando en SQL por estados activos no terminales. No lee `pacientes` completo.
    *   **Caché en memoria con TTL corto (15 s por `prestador_id`)** invalidada explícitamente tras sellar/reabrir LIO, crear/actualizar/cancelar turno y confirmar/actualizar/cancelar asesoría.
    *   **Degradación aislada:** el cálculo de `lio_pendientes` se envuelve en `try/except` con log `warning` (fallback a `0`) para que un error en tablas quirúrgicas no interrumpa `pendientes_medicos` ni `firmas_pendientes`.
    *   Respuesta extendida con `lio_pendientes: number` (sumado al `total_badge`). Se omiten `puede_ver_lio` y `lio_pendientes_todos` del resumen (YAGNI: la pestaña es accesible según el permiso de la bandeja).
*   **`GET /api/pendientes-medicos/lio`** (nuevo endpoint paginado bajo demanda, solo se llama al abrir la pestaña `Cálculo de LIO`):
    *   Dependencia FastAPI: `_perm_ver_o_firmas`.
    *   Parámetros: `vista` (`mis_pendientes` | `todos`), `paciente_q`, `limit` (default `50`), `offset` (default `0`).
    *   **Autorización de `vista=todos`:** permitido si el actor posee `pendientes-medicos:ver_todos`, rol `admin`/`superadmin` o permiso explícito del módulo quirúrgico/`calculo-lio`. En caso contrario, el backend fuerza `vista='mis_pendientes'` (o responde `403` si el usuario no tiene `prestador_id`).
    *   Respuesta: `{ items: PendienteLioItem[], total: number }`.
    *   Cada `PendienteLioItem` contiene: `id_compuesto` (`"{origen}:{id}:{ojo}"`), `paciente_id`, `paciente_nombre`, `paciente_dni`, `asesoria_id`, `turno_id`, `ojo` (`'OD' | 'OI'`), `origen` (`'turno' | 'asesoria_sin_turno'`), `estado_lio` (`'pendiente' | 'borrador'`), `practica_nombre`, `cirujano_nombre`, `cirujano_id`, `fecha_cirugia`, `lente_comercial_propuesto` (resuelto por `_construir_lio_propuesto_desde_asesoria`).

### 4. Identidad de cirujano (`auth.user` ↔ `prestador` ↔ `cirujano`)

`backend/app/auth.py` resuelve `MisPacientesActorContext` con `prestador_id` (UUID) y `geclisa_pre_id` (entero). El matching de `mis_pendientes` sigue esta precedencia:

1.  **ID determinístico:** si el registro tiene `cirujano_id` o `medico_cirujano_id` no nulo, se compara contra `actor.geclisa_pre_id` (entero) o `actor.prestador_id` (UUID). Si no coincide, el registro se **excluye** (no cae al fallback textual).
2.  **Fallback transicional por nombre (solo si el ID es nulo y `actor.prestador_id` existe):** se compara `cirujano_nombre` normalizado contra `prestadores.nombre_apellido` de la fila activa del actor (nunca contra `usuarios_perfil.nombre_completo` ni `email`), tolerando acentos, prefijos `"dr."`/`"dra."` y ambos órdenes (`"Apellido, Nombre"` y `"Nombre Apellido"`). Cada uso del fallback emite un log `info` para identificar registros legados sin `cirujano_id`.
3.  **Sin coincidencia:** se excluye de `mis_pendientes` y no suma a `total_badge`.

### 5. Contrato de enlaces profundos y resolución de `localStorage`

Se crea `frontend/src/lib/lioUtils.ts` con `buildCalculoLioUrl({ busqueda, turno_id, asesoria_id, ojo })`:

*   Siempre genera URL si existe `turno_id` o `asesoria_id`, aunque falte `dni`. Si `busqueda` está vacío, se omite del query string.
*   En `calculo-lio/page.tsx`:
    1.  Al montar se leen `busqueda`, `turno_id`, `asesoria_id` y `ojo` en `pendingDeepLinkRef`.
    2.  Si existe cualquier identificador (`turno_id`, `asesoria_id` u `ojo`), se fijan temporalmente `cirujanoSeleccionado = 'todos'` y `estadoFiltro = 'todos'` **sin** sobrescribir `localStorage`.
    3.  Precedencia de coincidencia determinística sobre la lista cargada:
        *   `(turno_id, ojo)` exacto
        *   `(asesoria_id, ojo)` exacto
        *   `turno_id` o `asesoria_id` exacto
        *   Si el enlace trajo `turno_id`/`asesoria_id` y **no** hubo coincidencia, **no** se hace fallback silencioso a otro paciente por `busqueda`; se muestra un aviso explícito indicando que el caso no está disponible (cancelado, operado o fuera de filtro).
        *   Solo cuando el enlace trae únicamente `busqueda`, se selecciona el primer resultado ordenado por fecha quirúrgica descendente y `id_compuesto`.
    4.  `window.history.replaceState` limpia **únicamente** los parámetros `busqueda`, `turno_id`, `asesoria_id` y `ojo` recién después de resolver la selección inicial.

### 6. Normalización numérica de dioptrías (`lioUtils.ts`)

*   `normalizeDioptriaInput(value)`: acepta `string | number | null | undefined`; para valores vacíos/`null`/`undefined`/`NaN` devuelve `""`. Limpia espacios, `"D"`/`"d"` final, convierte coma decimal (`","` → `"."`) y quita `"+"` inicial (`"+20.00 D"` → `"20.00"`, `"-2,5"` → `"-2.5"`).
*   `formatDioptriaDisplay(value)`: devuelve `""` si está vacío/inválido; en caso contrario formatea con 2 decimales y un único `"+"` para positivos (`20` → `"+20.00 D"`, `-2.5` → `"-2.50 D"`, `0` → `"0.00 D"`).
*   `dioptriasEqual(a, b)`: normaliza ambos valores y compara numéricamente (devuelve `true` si ambos están vacíos o son iguales).
*   Consumidores obligatorios: `CasoFormularioActivo.tsx` (banner sellado), `FichaTurnoModal.tsx` (inicialización, `aplicarCasoConfirmado`, `<input type="number">`, banner verde y encabezado), `TabProgramacionLio.tsx` (`<input type="number">`, comparación de plan seleccionado y `resolverSku` en línea ~101) y `TabQuirofanoHCE.tsx`.

### 7. Edición no destructiva, `override_quirofano`, Historia Clínica y Protocolo PDF

*   **Los 6 campos ópticos canónicos (nombres reales de esquema):** `lente_tipo`, `lente_dioptria`, `es_torico`, `lente_torico_valor`, `lente_torico_eje`, `lente_incision_grados`.
*   **Resolver único en backend (`backend/app/db.py`):** agregar `resolve_effective_lio(nodo_lio)` que retorna `{ effective_lens, original_medical_plan, is_overridden, audit }`, consumido por `GET /api/oftalmo/pacientes/{id}/quirofano`, `GET /api/turnos-quirofano/{id}` y `generar_pdf_parte_quirurgico`.
*   **Persistencia autoritativa en servidor (`_procesar_lio_desde_quirofano` en `backend/app/db.py`):**
    *   Tanto `FichaTurnoModal.tsx` como `ModalDetalleCirugiaEnVivo.tsx` (modal padre de `TabProgramacionLio.tsx`) guardan vía `PUT /api/turnos-quirofano/{id}`.
    *   Ampliar la comparación de Escenario B para detectar cambios en los 6 campos ópticos (incluyendo `lente_torico_valor`, `lente_torico_eje` y `lente_incision_grados`, y usando comparación numérica para `lente_dioptria`).
    *   `calculo_medico_original` es **write-once** en servidor mientras `lio_calculado = true` (se toma del plan médico original guardado, nunca del snapshot del cliente).
    *   Ante una segunda edición de quirófano, se actualiza `lente_aplicado_quirofano` y se anexa la entrada previa a `historial_overrides`.
    *   Si quirófano revierte los 6 campos para coincidir nuevamente con `calculo_medico_original`, `override_quirofano.activo` pasa a `false` preservando `historial_overrides`.
    *   Control de concurrencia optimista: si el payload incluye `expected_updated_at` y no coincide con `turnos_quirofano.updated_at`, responder `409 Conflict` para evitar pisar silenciosamente cambios hechos desde el otro modal.
*   **Historia Clínica (`frontend/src/components/historia-clinica/tabs/TabQuirofanoHCE.tsx` y `frontend/src/components/historia-clinica/types.ts`):**
    *   Enriquecer `GET /api/oftalmo/pacientes/{id}/quirofano` con los 6 campos ópticos efectivos (`lente_tipo`, `lente_dioptria`, `es_torico`, `lente_torico_valor`, `lente_torico_eje`, `lente_incision_grados`), `lio_calculado`, `estado_lio`, `lio_target_refractivo`, `lio_formula`, `lio_calculado_por`, `lio_calculado_at`, `lio_stock_reservado` y `override_quirofano` tanto en `turnos` como en `asesorias_sin_turno`.
    *   Si `override_quirofano.activo` es verdadero, mostrar ambos bloques etiquetados: **`Cálculo original del médico (preservado)`** y **`Modificado en quirófano`** (usuario, fecha y motivo).
    *   Renderizar botón `Cálculo de LIO` con `buildCalculoLioUrl` en cada turno y en cada `asesoria_sin_turno` (incluso sin `dni`).
*   **Protocolo Quirúrgico PDF (`backend/app/services/pdf_service.py`):**
    *   Actualizar `generar_pdf_parte_quirurgico` para consumir `resolve_effective_lio`, imprimir `lente_incision_grados` cuando exista, mostrar el lente efectivamente implantado junto a `lente_lote`, `lente_serie` y `lente_vencimiento`, y agregar una fila aclaratoria cuando `is_overridden = true` indicando el **`Cálculo original del médico`**, usuario y motivo de la modificación.

### 8. Correcciones puntuales en `frontend/src/app/calculo-lio/page.tsx`

*   `handleToggleReservaStock`: actualizar solo la fila coincidente por `(p.turno_id === activo.turno_id && p.ojo === activo.ojo)`.
*   `handleReabrirCalculo`: enviar `currentUserName` (proveniente de `useAuth()` en la misma página) como usuario de auditoría en lugar de `cirujano_nombre`.

--------------------------------------------------------------------------------

## Alternatives Considered

### Alternative A: Tabla espejo `pendientes_lio` o filas sintéticas en `pedidos_medicos`

*   **Pros**: Reutiliza directamente la interfaz, contadores y auditoría de `pedidos_medicos`.
*   **Cons**: Duplica el estado quirúrgico entre dos fuentes de verdad y exige escrituras coordinadas en cada mutación de asesorías, turnos, división bilateral `AO`, cambio de ojo y cambio de cirujano.
*   **Reason for Rejection**: Rejected by author: mayor riesgo de pendientes fantasma frente a la proyección en vivo ya usada por `firmas_pendientes`.

### Alternative B: Triggers SQL en Postgres manteniendo `pendientes_lio`

*   **Pros**: Evita omitir mutaciones desde la capa Python.
*   **Cons**: Duplica la lógica de elegibilidad (`_caso_requiere_lente`) y división bilateral en PL/pgSQL, dificultando pruebas y mantenimiento.
*   **Reason for Rejection**: Rejected by author: duplica reglas de negocio entre SQL y Python.

### Alternative C: Nueva tabla 1:N para cálculos por ojo (`AO`)

*   **Pros**: Normalización relacional pura para búsquedas e índices directos por ojo.
*   **Cons**: Requiere migración destructiva/backfill y refactor masivo de los lectores de `_lio_calculo_od` / `_lio_calculo_oi` existentes en `backend/app/db.py`.
*   **Reason for Rejection**: Rejected by author: los nodos `_lio_calculo_od` y `_lio_calculo_oi` ya resuelven la independencia por ojo en el repositorio sin requerir migración de datos.

### Alternative D: Copiar el cálculo biométrico sellado al ojo contralateral ante cambio `OD` → `OI`

*   **Pros**: Evita recargar datos si el cambio fue un error de tipeo.
*   **Cons**: Riesgo clínico grave de implantar una potencia calculada para el ojo equivocado.
*   **Reason for Rejection**: Rejected by author: archivar siempre el cálculo anterior y abrir el nuevo ojo sin calcular.

--------------------------------------------------------------------------------

## Non-Functional Requirements

*   **Seguridad clínica e integridad:** preservación write-once en backend de `override_quirofano.calculo_medico_original`, control optimista (`expected_updated_at` → `409 Conflict`) entre ambos modales, y auditoría de reapertura con `currentUserName`.
*   **Privacidad (PHI / mínimo privilegio):** `GET /api/pendientes-medicos/lio?vista=todos` valida autorización en backend (`ver_todos` / `admin` / módulo quirúrgico); usuarios sin permiso solo ven sus propios casos.
*   **Rendimiento y consulta en Supabase:** el polling de `usePendientesResumen.ts` cada 22–28 s **no** consulta tablas quirúrgicas para no-cirujanos, usa caché TTL de 15 s por `prestador_id` invalidada en mutaciones relevantes, y aísla fallos de LIO sin afectar `pedidos_medicos` ni `firmas_pendientes`.
*   **Compatibilidad:** sin migración destructiva de datos (posible índice parcial aditivo sujeto a la Open Question). `lioUtils.ts` tolera registros históricos con o sin `"+"`, coma decimal o sufijo `"D"`.

--------------------------------------------------------------------------------

## Detailed Implementation Plan

### Target Files to Create/Modify

#### 1. `frontend/src/lib/lioUtils.ts` (Create)

*   **Type / Scope**: Utilidad TypeScript compartida (frontend).
*   **Proposed Changes**: Implementar `normalizeDioptriaInput`, `formatDioptriaDisplay`, `dioptriasEqual` y `buildCalculoLioUrl` con manejo de `null`/`undefined`/`""`, coma decimal, signo `+` inicial, sufijo `D` y omisión de `busqueda` cuando esté vacío.

#### 2. `frontend/src/components/asesoria/CasoFormularioActivo.tsx` (Modify)

*   **Type / Scope**: Componente React (Asesoramiento / Expediente quirúrgico).
*   **Proposed Changes**: Aplicar `formatDioptriaDisplay` en el banner de cálculo biométrico sellado y `normalizeDioptriaInput` en cualquier input numérico de dioptría. Disparar `refreshResumen()` tras confirmar/cancelar/actualizar una cirugía si el hook está disponible en contexto.

#### 3. `frontend/src/components/quirofano/FichaTurnoModal.tsx` (Modify)

*   **Type / Scope**: Componente React (`Programar Cirugía en Quirófano`).
*   **Proposed Changes**:
    *   Normalizar `lente_dioptria` con `normalizeDioptriaInput` al inicializar, en `aplicarCasoConfirmado` y en `<input type="number">`; usar `formatDioptriaDisplay` en el banner y encabezado.
    *   Ampliar `seModificoRespectoAMedico` a los 6 campos reales (`lente_tipo`, `lente_dioptria` con `dioptriasEqual`, `es_torico`, `lente_torico_valor`, `lente_torico_eje`, `lente_incision_grados`).
    *   Enviar `expected_updated_at` y `motivo_override` en `PUT /api/turnos-quirofano/{id}`, manejando `409 Conflict` con aviso de recarga.
    *   Reemplazar el enlace fijo `/calculo-lio` por `buildCalculoLioUrl`.

#### 4. `frontend/src/components/quirofano/modal/TabProgramacionLio.tsx` y `frontend/src/components/quirofano/ModalDetalleCirugiaEnVivo.tsx` (Modify)

*   **Type / Scope**: Formulario hijo (`TabProgramacionLio.tsx`) y modal padre (`ModalDetalleCirugiaEnVivo.tsx`) de `Quirófano en Vivo`.
*   **Proposed Changes**:
    *   En `TabProgramacionLio.tsx`: quitar el condicional `{!tieneOpciones && (...)}` para mantener editable la grilla de 6 campos junto a las tarjetas de preselección; usar `normalizeDioptriaInput` (incluyendo `resolverSku`), `formatDioptriaDisplay` y `dioptriasEqual`; recibir `motivoOverrideQx` y `setMotivoOverrideQx` por props; mostrar el banner de coexistencia `override_quirofano` con los 6 campos; reemplazar los tres enlaces fijos `/calculo-lio` por `buildCalculoLioUrl`.
    *   En `ModalDetalleCirugiaEnVivo.tsx`: mantener el estado `motivoOverrideQx`, enviar `lente_incision_grados`, `motivo_override` y `expected_updated_at` en el submit `PUT /api/turnos-quirofano/{id}`, y manejar `409 Conflict`.

#### 5. `backend/app/db.py` (Modify)

*   **Type / Scope**: Capa de datos y helpers de dominio LIO en Python.
*   **Proposed Changes**:
    *   Extraer helper compartido `listar_items_lio_por_ojo(...)` reutilizando `_caso_requiere_lente`, `_construir_lio_propuesto_desde_asesoria`, división bilateral `AO` sobre `_lio_calculo_od` / `_lio_calculo_oi` y deduplicación por `("asesoria", asesoria_id, ojo)` / `("turno", turno_id, ojo)`.
    *   Agregar `resolve_effective_lio(nodo_lio)` como único resolver de `{ effective_lens, original_medical_plan, is_overridden, audit }`.
    *   Extender `_procesar_lio_desde_quirofano` para detectar cambios en los 6 campos (`lente_tipo`, `lente_dioptria` numérico, `es_torico`, `lente_torico_valor`, `lente_torico_eje`, `lente_incision_grados`), preservar `calculo_medico_original` write-once, registrar `historial_overrides` y desactivar `override_quirofano.activo` al revertir a los valores originales.
    *   En `actualizar_asesoria_quirurgica` y `actualizar_turno_quirofano`: archivar el nodo sellado en `historial_cambios_ojo` ante un cambio `OD` ↔ `OI` (o al quitar un ojo de `AO`), y validar `expected_updated_at` devolviendo conflicto si está desactualizado.
    *   Agregar invalidación de la caché TTL de `lio_pendientes` al mutar LIO, turnos o asesorías.

#### 6. `backend/app/services/pdf_service.py` (Modify)

*   **Type / Scope**: Generador de PDF (`generar_pdf_parte_quirurgico`).
*   **Proposed Changes**: Consumir `resolve_effective_lio` para imprimir `lente_incision_grados` junto al lente implantado y sus datos físicos (`lente_lote`, `lente_serie`, `lente_vencimiento`). Cuando `is_overridden = true`, agregar una fila aclaratoria con `Cálculo original del médico (preservado)`, `modificado_por`, fecha y `motivo`.

#### 7. `backend/app/services/pendientes_medicos_service.py` y `backend/app/routers/pendientes_medicos_router.py` (Modify)

*   **Type / Scope**: Servicio y router FastAPI de Pendientes Médicos.
*   **Proposed Changes**:
    *   Implementar matching de cirujano (ID determinístico `cirujano_id`/`medico_cirujano_id` vs `geclisa_pre_id`/`prestador_id`, y fallback transicional por `prestadores.nombre_apellido` solo si el ID es nulo y `actor.prestador_id` existe, manejando `"Apellido, Nombre"` y `"Nombre Apellido"`).
    *   Extender `obtener_resumen_pendientes` con atajo para no-cirujanos (`lio_pendientes = 0` sin consultar tablas quirúrgicas), caché TTL de 15 s por `prestador_id` y `try/except` aislado; sumar `lio_pendientes` al `total_badge`.
    *   Agregar `listar_pendientes_lio` y `GET /api/pendientes-medicos/lio` (dependencia `_perm_ver_o_firmas`, control de `vista=todos` en backend, respuesta `{ items, total }`).

#### 8. `backend/app/main.py` (Modify)

*   **Type / Scope**: Endpoints FastAPI de `calculo-lio`, `oftalmo/.../quirofano` y `turnos-quirofano`.
*   **Proposed Changes**:
    *   Reutilizar `listar_items_lio_por_ojo` en `GET /api/calculo-lio/pacientes`.
    *   Enriquecer `GET /api/oftalmo/pacientes/{paciente_id}/quirofano` usando `resolve_effective_lio` para exponer los 6 campos ópticos, `lio_calculado`, `estado_lio`, `lio_target_refractivo`, `lio_formula`, `lio_calculado_por`, `lio_calculado_at`, `lio_stock_reservado` y `override_quirofano` tanto en `turnos` como en `asesorias_sin_turno`.
    *   Propagar `409 Conflict` cuando `actualizar_turno_quirofano` detecte `expected_updated_at` obsoleto.

#### 9. `frontend/src/lib/pendientesMedicosApi.ts` y `frontend/src/hooks/usePendientesResumen.ts` (Modify)

*   **Type / Scope**: Cliente API TypeScript y hook de polling.
*   **Proposed Changes**: Agregar `lio_pendientes` a `ResumenPendientes`, definir `PendienteLioItem` y `pendientesMedicosApi.listarPendientesLio(params)`. Mantener polling cada 22–28 s.

#### 10. `frontend/src/components/pendientes/BandejaPendientesMedicosDrawer.tsx` (Modify)

*   **Type / Scope**: Drawer de Pendientes Administrativos y Firmas.
*   **Proposed Changes**: Extender `initialTab` a `'pedidos' | 'firmas' | 'lio'` (incluyendo el manejo explícito de `initialTab === 'lio'` en el `useEffect` de apertura), agregar la pestaña **`Cálculo de LIO`** con selector `Mis Pendientes` / `Todos` (cuando backend lo habilita), buscador y paginación. Navegar cada ítem usando `buildCalculoLioUrl`.

#### 11. `frontend/src/app/calculo-lio/page.tsx` (Modify)

*   **Type / Scope**: Página Next.js (`Mesa de Cálculo de LIO`).
*   **Proposed Changes**:
    *   Leer `busqueda`, `turno_id`, `asesoria_id` y `ojo` en `pendingDeepLinkRef`; omitir filtros de `localStorage` temporalmente si hay IDs de enlace sin sobrescribir preferencias guardadas.
    *   Aplicar orden de coincidencia determinístico y mostrar aviso explícito (sin fallback a otro paciente) si un `turno_id`/`asesoria_id` enlazado no está presente.
    *   Limpiar con `replaceState` solo los query params de enlace después de resolver la selección.
    *   Corregir `handleToggleReservaStock` para validar `(p.turno_id === activo.turno_id && p.ojo === activo.ojo)`.
    *   Corregir `handleReabrirCalculo` para enviar `currentUserName` como usuario de auditoría.
    *   Invocar `refreshResumen()` tras sellar/reabrir un cálculo.

#### 12. `frontend/src/components/historia-clinica/types.ts` y `frontend/src/components/historia-clinica/tabs/TabQuirofanoHCE.tsx` (Modify)

*   **Type / Scope**: Tipos TypeScript y vista Historia Clínica (pestaña Quirófano).
*   **Proposed Changes**:
    *   Ampliar `TurnoQuirofanoHce` y `AsesoriaQuirofanoHce` con los 6 campos ópticos (`lente_tipo`, `lente_dioptria`, `es_torico`, `lente_torico_valor`, `lente_torico_eje`, `lente_incision_grados`), metadatos de sellado y `override_quirofano`.
    *   Mostrar estado (`Sellado`, `Borrador`, `Pendiente`), potencia con `formatDioptriaDisplay`, bloque de coexistencia (`Cálculo original del médico (preservado)` y `Modificado en quirófano`) cuando `override_quirofano.activo` sea verdadero, y enlaces con `buildCalculoLioUrl` en turnos y en `asesorias_sin_turno`.

#### 13. Pruebas backend (Modify)

*   **Type / Scope**: `backend/tests/test_pendientes_medicos_service.py`, `backend/tests/test_pendientes_medicos_router.py`, `backend/tests/test_hce_quirofano_tab.py`, `backend/tests/test_flujo_lio_unificado.py`, `backend/tests/test_planilla_quirofano_pdf.py` (o test de `pdf_service.py`).
*   **Proposed Changes**:
    *   Actualizar `test_obtener_resumen_hibrido` si corresponde al nuevo campo `lio_pendientes`.
    *   Probar: atajo para no-cirujanos en `/resumen`, conteo `AO` (+2 / +1 al sellar `OD`), deduplicación con `asesoria_id IS NULL`, autorización `vista=todos`, fallback de nombre solo con `prestador_id`, archivo en `historial_cambios_ojo` ante `OD` → `OI`, detección de override en los 6 campos ópticos (incluyendo `lente_incision_grados`), reversión a valor original, `409 Conflict` por `expected_updated_at`, enriquecimiento de `TabQuirofanoHCE` y renderizado de `override_quirofano` en `generar_pdf_parte_quirurgico`.

### Verification Plan

*   **Backend Tests:** `pytest backend/tests/test_pendientes_medicos_service.py backend/tests/test_pendientes_medicos_router.py backend/tests/test_hce_quirofano_tab.py backend/tests/test_flujo_lio_unificado.py`
*   **Frontend Typecheck & Build:** `cd frontend; npx tsc --noEmit; npm run build`
*   **E2E manual:**
    1. Confirmar cirugía `AO` desde Asesoramiento y verificar 2 ítems (`OD` y `OI`) en `Pendientes` → `Cálculo de LIO` y `+2` en `total_badge` solo para el cirujano asignado.
    2. Abrir `OD` con filtros distintos guardados en `localStorage`; comprobar selección exacta y que `localStorage` no se modifique.
    3. Sellar `OD`; verificar que `OD` pase a `Sellado` en `TabQuirofanoHCE.tsx`, `OI` siga pendiente y el badge baje en `1` inmediatamente.
    4. Abrir `FichaTurnoModal.tsx` y `ModalDetalleCirugiaEnVivo.tsx` / `TabProgramacionLio.tsx`; comprobar input `20.00` (no vacío, sin `++20.00 D`); editar `lente_dioptria`, `lente_torico_eje` y `lente_incision_grados` con motivo y guardar.
    5. Verificar coexistencia de `Cálculo original del médico (preservado)` y `Modificado en quirófano` en ambos modales, `TabQuirofanoHCE.tsx` y en el PDF de `generar_pdf_parte_quirurgico`.
    6. Cancelar, cambiar cirujano y cambiar `OD` → `OI`; verificar reasignación automática y archivo en `historial_cambios_ojo` sin copiar potencia entre ojos.

--------------------------------------------------------------------------------

*Drafted with EGM*
