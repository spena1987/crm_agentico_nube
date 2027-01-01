# Flujo Unificado de Lente Intraocular (LIO) Quirúrgico

* **Author:** malko
* **Date:** 2026-12-27

## Overview

Hoy el estado del lente intraocular (LIO) está fragmentado en 5 pantallas sin contrato de consulta común, identidad unificada por ojo, normalización numérica de dioptría ni edición no destructiva en ambos modales de quirófano:

1. **Asesoramiento / Expediente quirúrgico** (`frontend/src/components/asesoria/CasoFormularioActivo.tsx`): captura confirmación, ojo (`OD`/`OI`/`AO`), cirujano y selección comercial (`_lio_seleccion`).
2. **Pendientes Administrativos y Firmas** (`frontend/src/components/pendientes/BandejaPendientesMedicosDrawer.tsx`, `frontend/src/hooks/usePendientesResumen.ts`, `frontend/src/lib/pendientesMedicosApi.ts`, `backend/app/routers/pendientes_medicos_router.py`, `backend/app/services/pendientes_medicos_service.py`): hoy solo expone `Pedidos` (`pedidos_medicos`) y `Firmas Electrónicas` (consulta en vivo sobre `prescripciones_electronicas`).
3. **Mesa de Cálculo de LIO** (`frontend/src/app/calculo-lio/page.tsx`): ya trabaja a nivel ojo (`id_compuesto`, `turno_id`, `asesoria_id`, `ojo`) vía `/api/calculo-lio/pacientes`, pero solo lee `?busqueda=` al montar, limpia la URL de inmediato (`replaceState`) y colisiona con los filtros guardados en `localStorage`.
4. **Historia Clínica — Pestaña Quirófano** (`frontend/src/components/historia-clinica/tabs/TabQuirofanoHCE.tsx`, `frontend/src/components/historia-clinica/types.ts`): no incluye campos de LIO ni en los tipos TypeScript ni en la interfaz, no muestra LIO ni enlace en `asesorias_sin_turno`, y arma `/calculo-lio?busqueda=${dni}` (desaparece si falta el DNI).
5. **Modales de Quirófano** (`frontend/src/components/quirofano/FichaTurnoModal.tsx` y `frontend/src/components/quirofano/modal/TabProgramacionLio.tsx`): `FichaTurnoModal.tsx` muestra `++20.00 D` y deja vacío el `<input type="number">` cuando la dioptría tiene `+` inicial; `TabProgramacionLio.tsx` oculta la grilla manual editable cuando `tieneOpciones` es verdadero y no tiene la interfaz ni el motivo de `override_quirofano`.

Objetivo: unificar el flujo extremo a extremo para que toda cirugía confirmada que requiera LIO aparezca automáticamente en una tercera pestaña **`Cálculo de LIO`** dentro de `Pendientes` asignada al cirujano, soporte bilateralidad (`AO` → dos ítems separados `OD`/`OI`), enlace profundo exacto desde Pendientes / HCE / Modales hacia `calculo-lio`, visualización del cálculo sellado (y eventual override de quirófano) en HCE, normalización del signo `+` en dioptrías, y edición no destructiva en ambos modales de quirófano donde coexistan el cálculo del médico y la modificación auditada de quirófano.

---

## Analysis

### 1. Fuente única de verdad vs. tabla duplicada de pendientes

* **Precedente existente en el repo:** En `backend/app/services/pendientes_medicos_service.py` (líneas 256–266), `firmas_pendientes` **no** se duplica dentro de `pedidos_medicos`; se calcula con un `COUNT(*)` indexado directo (`count="exact"`, `head=True`) sobre `prescripciones_electronicas` (`prestador_asignado_id`, `estado = 'borrador_pendiente'`).
* **Contradicción de crear una tabla espejo:** Mantener una tabla `pendientes_lio` sincronizada (o insertar filas sintéticas en `pedidos_medicos`) introduce riesgo de desincronización en cada mutación del ciclo de vida: confirmación, creación de turno, cancelación, reprogramación, cambio de ojo (`OD`/`OI`/`AO`), cambio de cirujano y sellado/reapertura de LIO.
* **Resolución propuesta:** Reutilizar el patrón de `prescripciones_electronicas`: exponer una **proyección en vivo de solo lectura** sobre los registros canónicos de `asesorias_quirurgicas` / `turnos_quirofano` elegibles para LIO, extrayendo la regla de elegibilidad en un único helper compartido con `/api/calculo-lio/pacientes`.
  * Al cancelar, reprogramar, cambiar ojo o reasignar cirujano, la pestaña `Cálculo de LIO` y el contador reflejan el cambio **en la siguiente lectura**, sin jobs de sincronización ni filas huérfanas.
* **Trade-off aceptado:** Estos ítems no heredan acciones administrativas de `pedidos_medicos` (`Observar`, `Devolución`, notificaciones WhatsApp). La reasignación de cirujano ocurre directamente sobre la asesoría o turno quirúrgico.

### 2. Reglas de bilateralidad (`AO`) y cambios de ojo

* **Asesoría `AO` sin turno:** Genera 2 pendientes independientes: `(asesoria_id, 'OD')` y `(asesoria_id, 'OI')`. Sellar `OD` deja `OI` pendiente en `Pendientes` y en HCE.
* **Asesoría `AO` parcialmente programada:** Si se creó un turno para `OD` pero `OI` sigue sin turno, la proyección debe **deduplicar por `(asesoria_id, ojo)`** para que `OD` aparezca una sola vez (ligado al `turno_id` y heredando el cirujano del turno si se reasignó) y `OI` aparezca una sola vez (ligado a `asesoria_id`).
* **Turno único con `ojo = 'AO'`:** Tanto `Pendientes` como `/calculo-lio` deben seguir dividiéndolo en `(turno_id, 'OD')` y `(turno_id, 'OI')`.
  * Bug latente detectado en `calculo-lio/page.tsx` (línea ~714): `handleToggleReservaStock` compara `p.turno_id === pacienteActivo.turno_id` sin validar `ojo`, actualizando ambos ojos a la vez en estado cliente cuando comparten `turno_id`.
* **Cambio de ojo después del sellado:**
  * `OD` → `AO`: `OD` permanece sellado; `OI` aparece como nuevo pendiente.
  * `OD` → `OI`: **Nunca** copiar en silencio un cálculo biométrico de `OD` a `OI` (riesgo clínico de implante en ojo equivocado). Archivar el cálculo de `OD` en auditoría y abrir `OI` como pendiente sin calcular.
  * `AO` → `OD`: Ocultar/cerrar el pendiente de `OI` preservando el historial si ya estaba sellado.

### 3. Coexistencia de `override_quirofano` y edición en ambos modales

* **Brecha actual:**
  * `FichaTurnoModal.tsx` (líneas 1974–2135) ya tiene el banner de coexistencia (`override_quirofano.calculo_medico_original` vs. `override_quirofano.lente_aplicado_quirofano`), detección en vivo (`seModificoRespectoAMedico`) e input `motivoOverrideQx`.
  * `TabProgramacionLio.tsx` (línea 668) oculta toda la grilla óptica manual dentro de `{!tieneOpciones && ( ... )}` y no tiene banner ni motivo de override.
* **Falla en detección de cambios:** `FichaTurnoModal.tsx` (líneas 1986–1989) solo compara `modelo`, `dioptria` y `es_torico`, **omitiendo `torico_valor`, `torico_eje` e `incision`**. Los 6 campos ópticos deben incluirse en la detección de override en ambos modales.
* **Alcance aguas abajo (fuera de los modales):**
  * **Historia Clínica (`TabQuirofanoHCE.tsx`):** debe mostrar tanto el cálculo original sellado por el médico como el override auditado de quirófano (con usuario, fecha y motivo).
  * **Protocolo Quirúrgico PDF / Parte Quirúrgico:** debe distinguir explícitamente el **lente implantado/aplicado** (con lote/serie/vencimiento) del **cálculo original planificado**.
  * **Re-sellado en `calculo-lio/page.tsx`:** `limpiarOverrideQuirofano` (línea 152) ya existe; conviene advertir explícitamente al cirujano antes de limpiar un override activo de quirófano.

### 4. Bugs concretos de código detectados

1. **Renderizado `++20.00 D`:** `FichaTurnoModal.tsx` (línea ~2053) interpola `+{formData.lente_dioptria} D`; cuando el valor guardado es `"+20.00"` imprime `++20.00 D` (mismo patrón en `CasoFormularioActivo.tsx`).
2. **Input `<input type="number">` vacío:** `FichaTurnoModal.tsx` (línea ~2178) y `TabProgramacionLio.tsx` (línea ~726) pasan `formData.lente_dioptria` crudo al input numérico. HTML5 descarta silenciosamente cualquier cadena con `+` inicial.
3. **Comparación estricta de strings en `TabProgramacionLio.tsx` (línea 500):** `formData.lente_dioptria === op.dioptria` se rompe al normalizar `"+20.00"` a `"20.00"` o al escribir `"20"`. Comparar numéricamente.
4. **Enlaces `/calculo-lio` sin parámetros:** `TabProgramacionLio.tsx` (líneas 325, 421, 450) y `FichaTurnoModal.tsx` (línea 2069) enlazan a `/calculo-lio` sin query params.
5. **Usuario de auditoría erróneo en `calculo-lio/page.tsx`:** `handleReabrirCalculo` (línea ~679) envía `usuario: pacienteActivo.cirujano_nombre || 'Cirujano'` en lugar de `currentUserName`.

### 5. Deep-linking y colisión con filtros en `localStorage`

* `calculo-lio/page.tsx` (líneas 116–126) restaura `calculo_lio_cirujano_filtro` y `calculo_lio_estado_filtro` de `localStorage` al montar y solo lee `?busqueda=`, limpiando la URL enseguida.
* **Modo de falla:** si el cirujano tiene guardado otro cirujano o `estadoFiltro = 'calculados'` en `localStorage`, el paciente/ojo recibido por deep-link se filtra antes de seleccionarse y la pantalla autoselecciona el primer ítem visible (paciente u ojo incorrecto).
* **Contrato propuesto:**
  * Leer `busqueda`, `turno_id`, `asesoria_id` y `ojo` al montar en `pendingDeepLinkRef`.
  * Si hay cualquier identificador de deep-link, forzar temporalmente `cirujanoSeleccionado = 'todos'` y `estadoFiltro = 'todos'` para esa navegación.
  * Orden de coincidencia: (1) `(turno_id, ojo)`, (2) `(asesoria_id, ojo)`, (3) `turno_id` o `asesoria_id`, (4) primer match por `busqueda`.
  * Construir siempre la URL en `TabQuirofanoHCE.tsx` incluso cuando falte `dni` (fallback de `busqueda` a nombre o selección directa por IDs).

### 6. RBAC e identidad (`auth.user` ↔ `prestador_id` ↔ `cirujano_nombre`)

* `backend/app/auth.py` (líneas 480–500) resuelve `actor.prestador_id` vía `prestadores.usuario_perfil_id`.
* Las tablas quirúrgicas almacenan `cirujano_nombre` (texto libre) y en ocasiones `cirujano_id` / `medico_cirujano_id` (entero `geclisa_pre_id` en `CasoFormularioActivo.tsx` línea 150, distinto del UUID `prestadores.id`).
* **Precedencia de matching (fail-closed para no-admin):**
  1. Determinístico: `cirujano_id` / `medico_cirujano_id == actor.geclisa_pre_id` (o `prestador_id` si es UUID).
  2. Fallback (solo si el ID es nulo): comparación normalizada sin acentos ni prefijos (`"Dr."`) contra `prestadores.nombre_apellido`.
  3. Admin / `ver_todos`: toggle entre "Mis Pendientes" y "Todos los Cirujanos".

### 7. Polling y Disk IO en Supabase

* `usePendientesResumen.ts` consulta `/api/pendientes-medicos/resumen` cada **22–28 segundos** por pestaña visible.
* **Riesgo:** reutilizar el loader pesado `/api/calculo-lio/pacientes` dentro de `/resumen` dispararía joins y payloads JSONB innecesarios en cada poll por cada médico conectado.
* **Mitigación:**
  * `/resumen` debe ejecutar una consulta angosta e indexada (solo columnas `id`, `asesoria_id`, `ojo`, `estado`, `lleva_lente`, `lio_calculado`, `cirujano_id`, `cirujano_nombre`), sin `select('*')` ni `lio_calculo_opciones`.
  * El listado completo (`GET /api/pendientes-medicos/lio`) solo se ejecuta cuando el usuario abre el drawer y entra a la pestaña `Cálculo de LIO`.

---

## Goals vs. Non-Goals

* **In-Scope Goals:**
  * Proyección en vivo como fuente única de verdad para pendientes de LIO (sin tabla espejo).
  * Seguimiento, sellado, deep-linking y visualización por ojo (`OD`/`OI`), dividiendo casos `AO` sin duplicados.
  * Tercera pestaña `Cálculo de LIO` en `BandejaPendientesMedicosDrawer.tsx` con contador `lio_pendientes` en `usePendientesResumen.ts`.
  * Edición no destructiva de los 6 campos ópticos (`modelo`, `dioptria`, `es_torico`, `torico_valor`, `torico_eje`, `incision`) en **ambos** modales (`FichaTurnoModal.tsx` y `TabProgramacionLio.tsx`) preservando siempre el cálculo original del médico.
  * Corrección completa del bug de `+` inicial en dioptrías (`++20.00 D` y `<input type="number">` vacío) mediante utilidades compartidas.
  * Visualización del LIO sellado y de cualquier `override_quirofano` activo en `TabQuirofanoHCE.tsx` (en turnos y en `asesorias_sin_turno`).
* **Out-of-Scope Non-Goals:**
  * Crear una tabla `pendientes_lio` o insertar filas sintéticas en `pedidos_medicos`.
  * Replicar el flujo de `Observar`, `Devolución` o WhatsApp de `pedidos_medicos` para ítems de LIO.
  * Refactorizar secciones no relacionadas con LIO dentro de `FichaTurnoModal.tsx` (2.886 líneas) o `calculo-lio/page.tsx` (1.937 líneas).
  * Copiar automáticamente un cálculo biométrico sellado de un ojo al ojo contralateral al cambiar `ojo`.

---

## Alternatives Weighed

* **Opción A — Proyección en vivo sobre `asesorias_quirurgicas` / `turnos_quirofano` (elegida):** mismo patrón que `firmas_pendientes` (`prescripciones_electronicas`). Cero riesgo de desincronización, reasignación automática en cada lectura y menor cambio estructural. Requiere consulta angosta para `/resumen` para cuidar Disk IO.
* **Opción B — Tabla espejo / filas en `pedidos_medicos` (descartada):** duplica estado entre tablas; alto riesgo de pendientes fantasma al cancelar, cambiar ojo (`AO`), crear turno o reasignar cirujano.
* **Opción C — Triggers SQL en Postgres manteniendo `pendientes_lio` (descartada):** oculta lógica de negocio (elegibilidad de LIO y split bilateral `AO`) en PL/pgSQL duplicando las reglas de Python y dificultando pruebas/mantenimiento.

---

## Key Decisions & Staging for Next Steps

### Decisiones confirmadas por el usuario

1. **Cambio de ojo después del sellado (`OD` → `OI`):** Confirmado. Se archiva el cálculo sellado de `OD` en auditoría y se abre `OI` como pendiente sin calcular (nunca se copia la potencia biométrica entre ojos).
2. **Visibilidad de la pestaña `Cálculo de LIO`:** Confirmado. La pestaña puede ser vista por todos los usuarios con acceso a la bandeja de Pendientes (el cirujano ve sus casos asignados y quienes tengan vista global/admin pueden ver todos los cirujanos para seguimiento).
3. **Inclusión en el contador global `total_badge`:** Confirmado. `lio_pendientes` suma al `total_badge` superior **únicamente** para los casos asignados al cirujano autenticado (evita saturar con alertas clínicas a recepción/coordinación).

### Orden recomendado por fases

1. **Fase 1 — Utilidades compartidas y bugs inmediatos:** crear `frontend/src/lib/lioUtils.ts` (`normalizeDioptriaInput`, `formatDioptriaDisplay`, `dioptriasEqual`, `buildCalculoLioUrl`); corregir `++20.00 D` y `<input type="number">` vacío en `FichaTurnoModal.tsx`, `TabProgramacionLio.tsx` y `CasoFormularioActivo.tsx`; corregir comparación estricta en `TabProgramacionLio.tsx` (línea 500) y validación de `ojo` en `handleToggleReservaStock` (`calculo-lio/page.tsx`).
2. **Fase 2 — Edición no destructiva en ambos modales:** eliminar el guard `{!tieneOpciones && ...}` en `TabProgramacionLio.tsx` (línea 668); ampliar detección `seModificoRespectoAMedico` a los 6 campos ópticos; unificar banner de `override_quirofano` y `motivoOverrideQx` entre `FichaTurnoModal.tsx` y `TabProgramacionLio.tsx`.
3. **Fase 3 — Backend de pendientes LIO en vivo y enriquecimiento HCE:** extraer helper único de elegibilidad + split bilateral `AO` + deduplicación `(asesoria_id, ojo)` + matching `geclisa_pre_id`→nombre normalizado; agregar `lio_pendientes` y `puede_ver_lio` (consulta angosta) a `GET /api/pendientes-medicos/resumen` y crear `GET /api/pendientes-medicos/lio`; enriquecer `GET /api/oftalmo/pacientes/{id}/quirofano` y `types.ts` con datos de LIO sellado y `override_quirofano`.
4. **Fase 4 — Pestaña `Cálculo de LIO`, deep-linking y HCE:** agregar la pestaña `Cálculo de LIO` en `BandejaPendientesMedicosDrawer.tsx`; soportar `?busqueda=&turno_id=&asesoria_id=&ojo=` en `calculo-lio/page.tsx` evitando colisión con `localStorage`; usar `buildCalculoLioUrl` en Pendientes, `TabQuirofanoHCE.tsx`, `FichaTurnoModal.tsx` y `TabProgramacionLio.tsx`; mostrar LIO sellado y override en `TabQuirofanoHCE.tsx` (turnos y `asesorias_sin_turno`).
5. **Fase 5 — Verificación aguas abajo:** comprobar coexistencia de `override_quirofano` en Protocolo Quirúrgico PDF / parte quirúrgico; corregir usuario de auditoría en `handleReabrirCalculo` (`calculo-lio/page.tsx`); probar matriz completa de ciclo de vida (confirmar → pendiente → split `AO` → sellar `OD` → cancelar/reprogramar/cambio de ojo/cambio de cirujano → override en ambos modales → HCE y PDF).
