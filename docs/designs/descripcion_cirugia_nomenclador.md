# Descripciones Quirúrgicas Parametrizables en Protocolo Quirúrgico

*   **Author:** malko
*   **Status:** Approved
*   **Date:** 2026-12-13

## Overview

Este diseño incorpora un campo editable `descripcion_cirugia` en `turnos_quirofano`, separado de `observaciones_intraoperatorias`, para que la descripción estándar de la técnica quirúrgica se pre-cargue automáticamente al crear el turno a partir de plantillas configuradas una sola vez en `Ajustes -> Nomenclador` y se imprima diferenciada en el PDF del protocolo quirúrgico.

## The Problem

Actualmente, el circuito intraoperatorio depende de un único campo de texto (`observaciones_intraoperatorias`) tanto en la ficha del turno (`TabProgramacionLio.tsx`, `FichaTurnoModal.tsx`) como en el PDF emitido por `generar_pdf_parte_quirurgico` (`backend/app/services/pdf_service.py`). Como resultado:

1. **Carga manual repetitiva**: Los cirujanos deben redactar o pegar manualmente los pasos estándar de cada cirugía (por ejemplo, antisepsia, anestesia, incisión, facoemulsificación, cierre) que hoy mantienen fuera del sistema en planillas de Excel (`CATARATA_-_nuevo.xlsx`).
2. **Mezcla de técnica estándar y hallazgos**: Al existir un único campo, los pasos protocolares estándar quedan mezclados con las notas o complicaciones particulares del acto quirúrgico.
3. **Duplicación en nomencladores**: En el CRM coexisten múltiples nomencladores (`NOM_ARS` y `NOM_USD`), por lo que configurar un texto estándar práctica por práctica obligaría a duplicar la carga si no existe una biblioteca reutilizable asociada por código.

## Goals

*   Permitir administrar una biblioteca centralizada de descripciones quirúrgicas estándar en `Ajustes -> Nomenclador`, configurando cada texto una sola vez y vinculándolo a códigos de `nomenclador_practicas` con propagación incondicional entre `NOM_ARS` y `NOM_USD`.
*   Dejar precargadas mediante migración las **31 descripciones quirúrgicas** de la hoja oculta `Listas` del archivo `CATARATA_-_nuevo.xlsx`.
*   Pre-cargar automáticamente `descripcion_cirugia` al crear un turno de quirófano (alta manual o desde asesoramiento quirúrgico) sin modificar ni sobrescribir turnos históricos o ediciones previas del cirujano.
*   Separar visualmente en la UI (`TabProgramacionLio.tsx`, `ModalDetalleCirugiaEnVivo.tsx` y `FichaTurnoModal.tsx`) y en el PDF (`generar_pdf_parte_quirurgico`) la **Descripción de la Cirugía** (editable) de los **Hallazgos / Notas Intraoperatorias** (`observaciones_intraoperatorias`).
*   Ofrecer un botón manual **"Cargar plantilla"** en la ficha del turno para turnos creados antes de esta funcionalidad (con `descripcion_cirugia` vacía) o cuando se requiera restablecer el texto del nomenclador.

## Non-Goals

*   Modificar o automatizar otros campos del protocolo Excel (`CATARATA_-_nuevo.xlsx`), como ayudante, cardiólogo, tipo de anestesia, instrumentista u obra social.
*   Realizar backfill automático sobre `turnos_quirofano` ya existentes o cerrados (`estado = 'operado'`).
*   Sincronizar cambios futuros de una plantilla en Ajustes hacia turnos que ya fueron creados (cada turno conserva su snapshot editable).
*   Cambiar el flujo de carga de PDFs hacia Geclisa (sistema hospitalario externo; `subir_parte_quirurgico_turno_a_geclisa`), más allá de invalidar el caché del PDF cuando cambien campos clínicos.

## Critical User Journeys (CUJs)

### CUJ 1: Configuración única de plantilla y asociación a códigos del nomenclador

*   **Given**: El administrador ingresa a `Ajustes -> Nomenclador`, donde ya existen las 31 plantillas sembradas desde el Excel (por ejemplo, `CATARATA CON LIO PLEGABLE`).
*   **When**: Abre la pestaña **"Descripciones Quirúrgicas"**, revisa o edita el texto de una plantilla y selecciona uno o más códigos de práctica del nomenclador para asociarlos.
*   **Then**: El sistema guarda la plantilla una sola vez en `plantillas_descripcion_cirugia` y actualiza `descripcion_cirugia_plantilla_id` en todas las filas de `nomenclador_practicas` que compartan esos códigos (tanto en `NOM_ARS` como en `NOM_USD`), desvinculando los códigos desmarcados y reasignando los que pertenecían a otra plantilla.

### CUJ 2: Creación de turno con auto-completado y edición médica posterior

*   **Given**: Existe una práctica en `nomenclador_practicas` vinculada a la plantilla de `CATARATA CON LIO PLEGABLE`.
*   **When**: Se crea un nuevo turno de quirófano (manualmente desde `FichaTurnoModal` o al programar desde una asesoría quirúrgica) para esa práctica.
*   **Then**: `crear_turno_quirofano` copia el contenido de la plantilla en `turnos_quirofano.descripcion_cirugia`; el cirujano puede editar esa descripción en el turno, registrar aparte sus hallazgos en `observaciones_intraoperatorias` y guardar ambos campos sin afectar la plantilla maestra ni otros turnos.

### CUJ 3: Emisión e invalidación del Protocolo Quirúrgico en PDF

*   **Given**: Un turno tiene cargada su `descripcion_cirugia` (y opcionalmente `observaciones_intraoperatorias`).
*   **When**: Se edita alguno de los campos clínicos y luego se genera o previsualiza el Protocolo Quirúrgico en PDF (`generar_pdf_parte_quirurgico`), manualmente o al pasar a `operado`.
*   **Then**: La edición invalida `parte_quirurgico_pdf_url` para forzar la regeneración; el PDF muestra la **Descripción de la Cirugía** con saltos de línea respetados y caracteres XML escapados, separada de **Hallazgos / Notas Intraoperatorias**, y omite la fila de descripción estándar en turnos históricos donde `descripcion_cirugia` sea nula o vacía.

### CUJ 4: Carga manual de plantilla en turnos previos sin descripción

*   **Given**: Un turno existente (por ejemplo, previo a la migración) tiene `descripcion_cirugia` vacía.
*   **When**: El usuario abre la ficha del turno y presiona **"Cargar plantilla"**.
*   **Then**: El sistema consulta el nomenclador y completa `descripcion_cirugia` con la plantilla vigente sin modificar `observaciones_intraoperatorias`.

### CUJ 5: Restablecimiento con confirmación sobre texto existente

*   **Given**: Un turno ya tiene texto escrito en `descripcion_cirugia`.
*   **When**: El usuario presiona **"Cargar plantilla"** para restablecer el texto estándar.
*   **Then**: La interfaz solicita confirmación antes de reemplazar el texto actual; si confirma, sobrescribe únicamente el campo del formulario hasta que el usuario guarde.

### CUJ 6: Preservación al reprogramar un turno

*   **Given**: Un turno programado con ediciones médicas en `descripcion_cirugia` (o vaciado intencionalmente a `""`) es suspendido y reprogramado.
*   **When**: Se ejecuta la reprogramación (`suspender_o_reprogramar_turno_quirofano`).
*   **Then**: El nuevo turno conserva exactamente la `descripcion_cirugia` del turno suspendido sin re-inyectar la plantilla del nomenclador.

## Technical Plan (Architecture)

### 1. Flujo de Datos End-to-End

```text
[Ajustes -> Nomenclador: Pestaña "Descripciones Quirúrgicas"]
   │
   ├─► CRUD en `plantillas_descripcion_cirugia` (31 plantillas semilla del Excel)
   └─► Asociación por `codigo` ─► UPDATE `nomenclador_practicas.descripcion_cirugia_plantilla_id`
                                  (propagación incondicional a NOM_ARS y NOM_USD)
                                          │
                                          ▼
[Creación de Turno: FichaTurnoModal / Asesoría / Reprogramación]
   │
   └─► `crear_turno_quirofano(datos)` (backend/app/db.py)
         ├─ Si `descripcion_cirugia` viene en `datos` (incluso `""` en reprogramación): conservar
         └─ Si viene omitido o `None`: resolver por `practica_codigo` (fallback `practica_nombre`)
            └─► Snapshot en `turnos_quirofano.descripcion_cirugia`
                                          │
                                          ▼
[Edición Intraoperatoria & PDF]
   ├─ `TabProgramacionLio.tsx` / `FichaTurnoModal.tsx`:
   │     ├─ Campo editable: `Descripción de la Cirugía` (+ botón "Cargar plantilla")
   │     └─ Campo editable: `Hallazgos / Notas Intraoperatorias` (`observaciones_intraoperatorias`)
   ├─ Al guardar cambios clínicos ─► `parte_quirurgico_pdf_url = None` (invalida caché)
   └─ `generar_pdf_parte_quirurgico` (pdf_service.py):
         └─ Reutiliza `_escape_xml` + `<br/>` en campos de texto libre; omite fila si es NULL/vacía
```

### 2. Modelo de Datos y Migración SQL

Se crea la migración `supabase/migrations/20261213_descripcion_cirugia_plantillas.sql`:

1. **Nueva tabla `plantillas_descripcion_cirugia`**:
   * `id` (`uuid PRIMARY KEY DEFAULT gen_random_uuid()`)
   * `nombre` (`text NOT NULL UNIQUE`)
   * `contenido` (`text NOT NULL`)
   * `created_at`, `updated_at` (`timestamptz DEFAULT now()`)
   * **Semilla inicial**: `INSERT ... ON CONFLICT (nombre) DO NOTHING` con las **31 descripciones** extraídas de la hoja oculta `Listas` de `CATARATA_-_nuevo.xlsx` (adjunto de sesión en `.user_uploaded/media_1797152436941_a6100595.xlsx`).
2. **Vínculo en `nomenclador_practicas`**:
   * Columna `descripcion_cirugia_plantilla_id` (`uuid REFERENCES plantillas_descripcion_cirugia(id) ON DELETE SET NULL`).
   * La cardinalidad `N:1` replica el patrón de `preparacion_plantilla_id`, `consentimiento_plantilla_id` y `plantilla_indicacion_id` (`get_practica_resumen_operativo`), asegurando un vínculo único por práctica y eliminación física segura.
3. **Snapshot en `turnos_quirofano`**:
   * Columna `descripcion_cirugia` (`text`, nullable).

### 3. Capa Backend (`backend/app/db.py`, `backend/app/main.py`)

* **Gestión de plantillas y propagación incondicional por código**:
  * CRUD de biblioteca (`listar`, `guardar`/`actualizar`, `eliminar` físico) y `asociar_codigos_plantilla_descripcion_cirugia(plantilla_id, codigos)`.
  * La asociación por código hace full-sync: vincula todas las filas activas de `nomenclador_practicas` cuyo `codigo` normalizado (`strip().upper()`) esté en `codigos` (cubriendo `NOM_ARS` y `NOM_USD` en un solo paso, reasignando códigos que apuntaran a otra plantilla) y desvincula (`SET NULL`) códigos previamente asociados a `plantilla_id` que fueron desmarcados.
  * Al guardar una práctica desde el catálogo (`guardar_practica_crm_integral`), cualquier cambio en `descripcion_cirugia_plantilla_id` se propaga incondicionalmente a todas las filas con el mismo `codigo`, y toda práctica nueva auto-hereda `descripcion_cirugia_plantilla_id` si ya existe un hermano con el mismo `codigo`.
* **Resolución y snapshot en `crear_turno_quirofano`**:
  * Se registra `"descripcion_cirugia"` en `COLUMN_KEYS_TURNOS_QUIROFANO`.
  * En `crear_turno_quirofano`, luego de completar datos desde `asesorias_quirurgicas`:
    * Si `"descripcion_cirugia"` fue provisto explícitamente (incluso `""`, como ocurre en `suspender_o_reprogramar_turno_quirofano`), se conserva sin auto-completar.
    * Si `"descripcion_cirugia"` fue omitido o es `None`, se consulta `resolver_descripcion_cirugia_por_practica(practica_codigo, practica_nombre)`:
      1. Busca en `nomenclador_practicas` activas por `codigo` normalizado (`strip().upper()`) con `descripcion_cirugia_plantilla_id IS NOT NULL`.
      2. Si no hay código o no tiene plantilla asociada, realiza fallback en Python por coincidencia exacta de `nombre` normalizado (`strip().upper()` sin acentos) sobre las prácticas activas con plantilla asignada.
* **Protección en actualizaciones, caché PDF y contratos API**:
  * `sincronizar_turno_quirofano_desde_asesoria` nunca sobrescribe `descripcion_cirugia` en turnos ya existentes.
  * `actualizar_turno_quirofano` y `actualizar_notas_intraoperatorias_turno` invalidan `parte_quirurgico_pdf_url = None` cuando se modifican `descripcion_cirugia`, `observaciones_intraoperatorias` u `observaciones`.
  * `actualizar_notas_intraoperatorias_turno` acepta `observaciones_intraoperatorias` y `descripcion_cirugia` como opcionales (validando al menos uno en el body) y sincroniza hacia `asesorias_quirurgicas` **únicamente** `observaciones_intraoperatorias` (evitando errores de columna inexistente en `asesorias_quirurgicas`).
  * Endpoints REST nuevos:
    * `GET /api/nomenclador/plantillas-descripcion-cirugia` -> lista de plantillas con códigos asociados.
    * `POST /api/nomenclador/plantillas-descripcion-cirugia` -> crea plantilla `{ nombre, contenido }`.
    * `PUT /api/nomenclador/plantillas-descripcion-cirugia/{plantilla_id}` -> actualiza `{ nombre, contenido }`.
    * `DELETE /api/nomenclador/plantillas-descripcion-cirugia/{plantilla_id}` -> elimina físicamente.
    * `PUT /api/nomenclador/plantillas-descripcion-cirugia/{plantilla_id}/codigos` -> `{ codigos: string[] }`.
    * `GET /api/nomenclador/descripcion-cirugia/resolver` -> `{ encontrada: boolean, contenido: string | null, plantilla_nombre?: string | null }` (siempre `200`, sin `404` cuando no hay plantilla).
    * `PUT` / `PATCH /api/turnos-quirofano/{turno_id}/notas-intraoperatorias` -> `{ observaciones_intraoperatorias?: string, descripcion_cirugia?: string }`.

### 4. Generación de PDF (`backend/app/services/markdown_utils.py`, `backend/app/services/pdf_service.py`)

* En `markdown_utils.py`, extender `_escape_xml` (o agregar `formatear_texto_pdf`) para escapar XML (`&`, `<`, `>`) y convertir `\n` en `<br/>`.
* En `generar_pdf_parte_quirurgico`:
  * Aplicar escape seguro a `descripcion_cirugia`, `observaciones_intraoperatorias`, `obs_pre` (`observaciones`), `practica_nombre` y `lente_tipo`.
  * En la tabla `t_obs` de la sección **5. Descripción Quirúrgica y Observaciones**:
    1. `Observaciones Prequirúrgicas`.
    2. `Descripción de la Cirugía`, renderizada únicamente cuando `descripcion_cirugia` no esté vacía, dividiendo párrafos por `\n\n` en filas separadas de `t_obs` para evitar desbordes de celda (`LayoutError`) sin perder formato uniforme.
    3. `Hallazgos / Notas Intraoperatorias` (`observaciones_intraoperatorias`).

### 5. Interfaz Frontend (`frontend/src/components/...`)

* **`NomencladorSettingsCard.tsx`**:
  * Nueva 5ta pestaña principal **Descripciones Quirúrgicas** (`'descripciones'`): listado buscable, editor de nombre + textarea multi-línea, y panel de **Asociación de Códigos del Nomenclador** (agrupando códigos únicos entre `NOM_ARS` y `NOM_USD` e indicando si un código ya está vinculado a otra plantilla).
  * En el modal de edición de práctica, selector desplegable para `descripcion_cirugia_plantilla_id` con propagación automática por `codigo`, actualizando el tipo `CrmPracticaConfigurada`, inicialización de `formData` y payload de guardado integral.
* **`TabProgramacionLio.tsx` y `ModalDetalleCirugiaEnVivo.tsx`**:
  * `TabProgramacionLio.tsx` (solapa de programación de Lente Intraocular — LIO — y notas intraoperatorias) agrega **Descripción de la Cirugía** editable arriba de **Hallazgos / Notas Intraoperatorias**, con botón **"Cargar plantilla"** (pide confirmación si ya hay texto).
  * `ModalDetalleCirugiaEnVivo.tsx` actualiza el callback de guardado intraoperatorio para enviar ambos campos y sincronizar `descripcion_cirugia` en su estado local.
* **`FichaTurnoModal.tsx`**:
  * Mismo par de campos separados (`descripcion_cirugia` + **"Cargar plantilla"** y `observaciones_intraoperatorias`), enviando ambos en `POST` / `PUT /api/turnos-quirofano`.

## Alternatives Considered

### Alternative A: Biblioteca con FK `N:1` asignada únicamente desde el modal de cada práctica

* **Pros**: Sin controles de asignación masiva en la pestaña de plantillas.
* **Cons**: Las 31 plantillas sembradas desde Excel ingresan sin códigos asociados; vincularlas 1 a 1 entrando al modal de cada código genera alta fricción operativa.
* **Reason for Rejection**: Rejected by author: se requiere configurar la descripción una sola vez y asociarla ágilmente a los códigos del nomenclador.

### Alternative B: Tabla de plantillas + tabla intermedia `M:N` por string `practica_codigo`

* **Pros**: Permite mapear códigos antes de dar de alta la práctica en `nomenclador_practicas`.
* **Cons**: Rompe la arquitectura uniforme del nomenclador (`get_practica_resumen_operativo` usa FK en `nomenclador_practicas`) y pierde integridad referencial.
* **Reason for Rejection**: Rejected by author: fragmenta la resolución del nomenclador existente.

### Alternative C: Pre-cargar la descripción estándar dentro de `observaciones_intraoperatorias`

* **Pros**: Cero cambios de esquema en `turnos_quirofano`.
* **Cons**: Mezcla técnica estándar con hallazgos particulares del cirujano en el mismo bloque.
* **Reason for Rejection**: Rejected by author: se definió mantener dos campos separados y editables.

## Non-Functional Requirements

* **Compatibilidad hacia atrás**: Turnos previos (`descripcion_cirugia IS NULL`) no reciben backfill; el PDF omite la fila vacía.
* **Integridad XML en PDF**: Escape obligatorio de campos de texto libre reutilizando `_escape_xml` para evitar `SAXParseException`.
* **Consistencia de caché**: Invalidación automática de `parte_quirurgico_pdf_url` ante ediciones clínicas.

## Detailed Implementation Plan

### Target Files to Create/Modify

1. **`supabase/migrations/20261213_descripcion_cirugia_plantillas.sql` (Create)**: Crea `plantillas_descripcion_cirugia`, agrega `descripcion_cirugia_plantilla_id` en `nomenclador_practicas` y `descripcion_cirugia` en `turnos_quirofano`, y siembra las 31 plantillas de `Listas`.
2. **`backend/app/db.py` (Modify)**: Registra `descripcion_cirugia` en `COLUMN_KEYS_TURNOS_QUIROFANO`; implementa CRUD + full-sync por `codigo` (con propagación incondicional y auto-herencia al insertar prácticas); implementa `resolver_descripcion_cirugia_por_practica`; snapshot condicional en `crear_turno_quirofano` distinguiendo `None` vs `""`; copia `descripcion_cirugia` en `suspender_o_reprogramar_turno_quirofano`; protege `sincronizar_turno_quirofano_desde_asesoria`; extiende `actualizar_notas_intraoperatorias_turno` sin propagar `descripcion_cirugia` a `asesorias_quirurgicas`; invalida `parte_quirurgico_pdf_url` al editar campos clínicos.
3. **`backend/app/main.py` (Modify)**: Expone `GET`/`POST`/`PUT`/`DELETE` para `/api/nomenclador/plantillas-descripcion-cirugia`, `PUT .../codigos`, `GET /api/nomenclador/descripcion-cirugia/resolver` y extiende `ActualizarNotasIntraoperatoriasPayload` con ambos campos opcionales.
4. **`backend/app/services/markdown_utils.py` y `backend/app/services/pdf_service.py` (Modify)**: Extiende `_escape_xml` para saltos de línea, escapa campos clínicos en `generar_pdf_parte_quirurgico`, renderiza `Descripción de la Cirugía` por párrafos solo si no es vacía y renombra `Hallazgos / Notas Intraoperatorias`.
5. **`frontend/src/components/settings/NomencladorSettingsCard.tsx` (Modify)**: Agrega pestaña `'descripciones'` con CRUD y asociación multi-código + selector en modal de práctica y actualización de `CrmPracticaConfigurada` / payload integral.
6. **`frontend/src/components/quirofano/modal/TabProgramacionLio.tsx` (Modify)**: Agrega textarea `Descripción de la Cirugía`, botón **"Cargar plantilla"** con confirmación y renombra `Hallazgos / Notas Intraoperatorias`.
7. **`frontend/src/components/quirofano/ModalDetalleCirugiaEnVivo.tsx` (Modify)**: Inicializa, resuelve y sincroniza `descripcion_cirugia` junto con `observaciones_intraoperatorias` en el guardado intraoperatorio.
8. **`frontend/src/components/quirofano/FichaTurnoModal.tsx` (Modify)**: Agrega campos separados (`descripcion_cirugia` + **"Cargar plantilla"** y `observaciones_intraoperatorias`) en alta/edición de turno.
9. **`backend/tests/test_descripcion_cirugia.py` (Create)**: Tests unitarios con mocks de `app.db.supabase` (`FakeQuery` / `unittest.mock.patch`) y `tmp_path` para PDF cubriendo resolución por código y nombre, snapshot al crear, preservación al reprogramar, invalidación de caché PDF y escape XML.

### Verification Plan

* **Migración SQL**: Aplicar `supabase/migrations/20261213_descripcion_cirugia_plantillas.sql` en Supabase vía herramienta MCP `apply_migration` y verificar las 31 filas y nuevas columnas.
* **Backend Unit Tests**: Ejecutar `pytest backend/tests/test_descripcion_cirugia.py` con 0 fallos.
* **Frontend Build**: Ejecutar `npm run build` en `frontend/` sin errores de TypeScript o empaquetado.

*Drafted with EGM*
