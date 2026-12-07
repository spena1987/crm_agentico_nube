# Rediseño de Historia Clínica Oftalmológica y Configuración Clínica en Ajustes

* **Author:** malko
* **Status:** Proposed
* **Date:** 2026-12-07

--------------------------------------------------------------------------------

## Overview

Este documento especifica el rediseño operativo de `/historias-clinicas` y la incorporación de un módulo de configuración clínica global en `/ajustes`. El objetivo es unificar los controles de captura rápida (carga rápida por texto libre, dictado por voz con resumen IA, combos buscables, conmutador `AO / OD-OI` y tablas clínicas compactas) sobre la arquitectura productiva actual del CRM, manteniendo los contratos de props y flujos existentes de receta electrónica de medicamentos, indicación médica electrónica, firma digital SHA-256 con enmiendas, lectura OCR de ticket de autorrefractómetro y sincronización con Geclisa (sistema externo de gestión e historia clínica de escritorio).

### Glosario de Términos y Siglas

* **HCE:** Historia Clínica Electrónica.
* **AO / OD / OI:** Ambos Ojos / Ojo Derecho / Ojo Izquierdo.
* **AV / Rx / ARM / K / PIO / BMC / FO / Dx:** Agudeza Visual / Refracción / Autorrefractómetro / Queratometría / Presión Intraocular / Biomicroscopía / Fondo de Ojo / Diagnóstico.
* **Catálogos (`antOc`, `antGr`, `medic`, `complic`, `explico`, `valores`):** Antecedentes oculares, antecedentes generales, medicación habitual, complicaciones postoperatorias, ítems explicados al paciente durante la consulta y valores a pasar a asesoramiento quirúrgico.
* **Maqueta HTML:** Prototipo HTML de referencia provisto por el autor con el parser determinístico `qeParse`, combos `data-combo` y tablas clínicas compactas.

## The Problem

La implementación actual de `/historias-clinicas` presenta tres fricciones concretas en el uso diario en consultorio:

1. **Formulario rígido y sobrecargado:** `TabEvolucion.tsx` ofrece únicamente dos plantillas fijas (`Consulta` y `Postop`). `FormConsulta.tsx` concentra todos los bloques oftalmológicos en una sola vista extensa, sin adaptarse al motivo de consulta ni permitir que la clínica configure qué cuadros o listas desplegables necesita cada práctica.
2. **Duplicación y mezcla de notas en el encabezado y evolución:** `HeaderPacienteFijo.tsx` incluye el bloque desplegable `Obs. Fijas` (`Observaciones Clínicas Permanentes`) que duplica información ya disponible en `Ficha Geclisa` (`TabGeclisaLegado.tsx`). Por otro lado, `consultas_oftalmo.notas_internas` vive como campo plano dentro de cada consulta clínica en lugar de tener un registro cronológico independiente separado del documento clínico firmado.
3. **Captura lenta en consulta:** Los `<select>` nativos largos y la carga campo por campo ralentizan la atención frente al flujo de captura rápida mediante combos buscables, texto libre y dictado por voz con resumen asistido por IA.

## Goals

* **G1 — Encabezado sin campos duplicados:** Eliminar `Observaciones Clínicas Permanentes` (`Obs. Fijas`) de `HeaderPacienteFijo.tsx` y dejar de precargar evoluciones de Geclisa en ese campo al crear historias nuevas.
* **G2 — Bitácora cronológica de Notas Internas:** Trasladar las notas internas a una nueva solapa independiente *append-only* a nivel paciente, ordenada cronológicamente registro por registro con autor y fecha/hora, excluida de toda impresión y de la exportación/sincronización con Geclisa.
* **G3 — Evolución dinámica unificada por motivo de consulta:** Unificar `FormConsulta` y `FormPostop` en un único motor de evolución dinámico. Permitir selección múltiple de motivos de consulta calculando automáticamente la unión de sus cuadros predeterminados, más un selector para agregar cuadros adicionales en la misma visita.
* **G4 — Configuración clínica global en `/ajustes`:** Permitir a la clínica administrar de forma centralizada las 12 listas desplegables definidas en el modelo de datos y la matriz de cuadros visibles por cada motivo de consulta.
* **G5 — Inmutabilidad de consultas previas:** Asegurar que cualquier cambio posterior en `/ajustes` (ocultar cuadros, desactivar ítems de listas o editar etiquetas) nunca altere ni oculte datos en consultas previas guardadas o firmadas (`SIGNED` / `AMENDED`).
* **G6 — Controles de captura rápida y voz:** Integrar carga rápida por texto libre (`qeParse`), dictado por voz con resumen asistido por IA (solo en borradores `DRAFT`), combos buscables y conmutador `AO / OD-OI` en los cuadros aplicables.
* **G7 — Continuidad de integraciones activas:** Conservar los contratos de props y flujos existentes de emisión y envío de recetas electrónicas de medicamentos (`TabRecetasMedicamentos`), indicaciones médicas electrónicas (`TabIndicaciones`), firma digital con enmiendas, OCR de ticket (`ModalTicketOCR`), WhatsApp y sincronización con Geclisa.

## Non-Goals

* **NG1 — Conexión de red directa con autorrefractómetros:** La bandeja ARM de red queda explícitamente fuera de alcance (se mantiene la lectura de ticket vía `ModalTicketOCR`).
* **NG2 — Configuración por profesional:** Las listas desplegables y reglas de cuadros por motivo son globales para toda la clínica, no personalizadas por médico.
* **NG3 — Edición o borrado de notas internas:** Una vez registrado un apunte en la solapa de Notas Internas, no puede editarse ni eliminarse desde la UI ni desde la API (solo se admite registrar una nota de anulación *append-only* ante error operativo).
* **NG4 — Rediseño de la vista longitudinal (`TablaEvolucionClinica.tsx`):** Se mantienen los accesos existentes en `TabEvolucion.tsx` hacia `TablaEvolucionClinica.tsx` sin modificar su estructura visual.

## Open Questions

*Ninguna pregunta abierta pendiente.*

## Critical User Journeys (CUJs)

### CUJ 1: Atención diaria con evolución dinámica, múltiples motivos y carga rápida
* **Given:** Un paciente abierto en `/historias-clinicas` con una consulta nueva en estado `DRAFT`.
* **When:** El médico selecciona uno o más motivos de consulta (ej. *Control de glaucoma* + *Evaluación prequirúrgica* o *Control postoperatorio*), o dicta/escribe en Carga Rápida (revisando y confirmando en modal cuando proviene de resumen IA), y opcionalmente suma un cuadro extra con `+ Agregar cuadro clínico`.
* **Then:** Se despliega la unión de los cuadros configurados para los motivos elegidos (más los cuadros donde Carga Rápida detectó valores), los valores se almacenan como texto por valor (no por referencia de ID) en la consulta y el médico puede emitir receta electrónica de medicamentos, indicación médica electrónica, firmar la consulta y sincronizar con Geclisa.

### CUJ 2: Configuración global en `/ajustes` sin afectar historial
* **Given:** Un usuario con permisos de configuración clínica ingresa a `/ajustes` -> Historia Clínica.
* **When:** Desactiva un ítem de diagnóstico, agrega un motivo nuevo y modifica los cuadros predeterminados de un motivo existente.
* **Then:** Las nuevas consultas reflejan los cambios al crearse, mientras que todas las consultas previas guardadas o firmadas conservan sus cuadros y textos registrados al guardar o firmar.

### CUJ 3: Registro de Notas Internas cronológicas
* **Given:** Un paciente abierto en `/historias-clinicas`.
* **When:** Un profesional abre la solapa `Notas Internas`, escribe una nota operativa de seguimiento y la guarda (o registra una nota de anulación sobre un apunte erróneo).
* **Then:** La nota se inserta al historial cronológico con fecha/hora y nombre del profesional obtenido del JWT en modo *append-only*, no aparece en `PrintTemplates` ni en Geclisa, y convive en solo lectura con notas heredadas de consultas anteriores si existieran.

--------------------------------------------------------------------------------

## Technical Plan (Architecture)

### 1. Arquitectura General y Flujo de Datos

```mermaid
flowchart LR
  A["/ajustes (Config HCE Global)"] -->|"GET/PUT (ver_config_hce / editar_config_hce)"| B[("Supabase: hce_config_catalogos")]
  B -->|"Catálogos activos y matriz motivo a cuadros"| C["ModalHistoriaClinica / FormConsulta"]
  C -->|"POST/PATCH DRAFT (expected_updated_at)"| D[("Supabase: consultas_oftalmo")]
  C -->|"Voz / Texto libre"| E["quickEntryParser.ts + POST /api/oftalmo/dictado-resumir"]
  E -->|"Merge no destructivo en modal"| C
  C -->|"Aloja solapa Notas Internas"| F["TabNotasInternas"]
  F -->|"GET/POST append-only"| G[("Supabase: hce_notas_internas")]
  D -->|"Lectura legacy: true"| F
  D -->|"Firma SHA-256 v2 + Sync"| H["Geclisa / PrintTemplates"]
```

### 2. Modelo de Datos y Persistencia (Supabase)

1. **Configuración Global (`hce_config_catalogos`):**
   * Tabla única por catálogo (`id uuid PK`, `clave text unique not null`, `items jsonb not null default '[]'`, `updated_at timestamptz not null default now()`, `updated_by uuid`).
   * Lista cerrada de 12 claves: `motivos`, `diagnosticos_presuntivos`, `conductas`, `antOc`, `antGr`, `medic`, `complic`, `explico`, `valores`, `cirugias`, `uso_lentes`, `catarata`.
   * Cada ítem posee `{ id: string, label: string, grupo?: string, alerta?: boolean, activo: boolean, orden: number }` y, en `motivos`, `cuadros_default: CuadroKey[]`.
   * **Semilla inicial:** La migración SQL define explícitamente los datos semilla (partiendo de `frontend/src/components/historia-clinica/catalogos.ts` para las listas existentes y agregando explícitamente el catálogo inicial de `diagnosticos_presuntivos`, los motivos generales/pediátricos/prequirúrgicos/postoperatorios y su matriz inicial `cuadros_default`).
   * **Concurrencia y RLS:** `PUT /api/oftalmo/config/{clave}` exige `expected_updated_at` en el body y devuelve `409 Conflict` si cambió desde la lectura. El backend impide el borrado físico de ítems existentes marcándolos `activo: false` si se omiten. Políticas RLS: `SELECT` para usuarios autenticados; `INSERT`/`UPDATE` restringido a servicio/rol con permiso `editar_config_hce`.

2. **Evolución Unificada, Inmutabilidad y Geclisa (`consultas_oftalmo`):**
   * Nuevas columnas opcionales: `motivos_consulta jsonb`, `cuadros_activos jsonb`, `signature_version integer not null default 1`.
   * **Catálogo cerrado de 16 `CuadroKey` y campos asociados (`CUADROS_CLINICOS_META`):**
     * `motivo_observaciones`: `motivo_consulta`, `motivos_consulta`, `derivado_por`, `ocupacion`, `observaciones_consulta` (siempre visible en cabecera de consulta, no ocultable en `/ajustes`).
     * `datos_cirugia_postop`: `datos_postop.fecha_cx`, `datos_postop.dias_postop`, `datos_postop.cx_realizada`, `datos_postop.ojo`, `datos_postop.cirujano`.
     * `complicaciones_postop`: `datos_postop.complicaciones`, `datos_postop.complic_detalle`.
     * `satisfaccion_postop`: `datos_postop.satisfaccion`, `datos_postop.sintomas`, `datos_postop.evolucion`, `datos_postop.comentario_paciente`.
     * `agudeza_visual`: `agudeza_visual` (con conmutador `AO / OD-OI` en visión cercana).
     * `refraccion`: `refraccion`, `estabilidad_refractiva`.
     * `lentes_anteriores`: `lentes_anteriores`.
     * `arm_cicloplejia`: `arm_cicloplejia`.
     * `queratometria`: `queratometria`.
     * `presion_intraocular`: `presion_intraocular` (incluye paquimetría `paq_aire`).
     * `lentes_contacto`: `lentes_contacto`.
     * `examen_sensoriomotor`: `examen_sensoriomotor`.
     * `superficie_ocular`: `superficie_ocular` (con conmutador `AO / OD-OI`).
     * `biomicroscopia`: `biomicroscopia` (con conmutador `AO / OD-OI`).
     * `fondo_ojo`: `fondo_ojo` (con conmutador `AO / OD-OI`).
     * `conducta`: `conducta` (`dx_presuntivo`, `plan_cx`, `plan_cx2`, `plan_ojo`, `explico`, `valores_pasar`, con conmutador `AO / OD-OI`), `indicaciones_texto`, `proximo_control`.
   * **Regla de renderizado inmutable:**
     * En `SIGNED` / `AMENDED` (o consultas previas sin `cuadros_activos`), la UI ignora la matriz vigente de `/ajustes` y renderiza `(cuadros_activos || []) ∪ cuadrosConDatosNoVacios(consulta)`.
     * En `DRAFT`, al cambiar `motivos_consulta`, calcula la unión de `cuadros_default` de los motivos elegidos + cuadros agregados manualmente (que persisten en `cuadros_activos` aunque estén vacíos hasta que el usuario los quite) + cuadros con datos no vacíos.
     * `save_consulta` recibe `expected_updated_at` para evitar sobrescrituras silenciosas entre técnico y médico (`409 Conflict`).
   * **Firma SHA-256 (`sign_consulta`) y Trigger Postgres:**
     * `sign_consulta` incorpora `signature_version: 2` para nuevas firmas, incluyendo en `canonical_record` los campos previos más `motivos_consulta`, `cuadros_activos`, `datos_postop`, `queratometria`, `superficie_ocular`, `lentes_anteriores`, `arm_cicloplejia`, `lentes_contacto`, `examen_sensoriomotor` y `observaciones_consulta`. Las firmas previas mantienen verificación `v1`.
     * Se agrega un trigger `BEFORE UPDATE` en Postgres sobre `consultas_oftalmo` que rechaza modificaciones sobre columnas clínicas cuando `OLD.estado_legal IN ('SIGNED', 'AMENDED')` (permitiendo únicamente actualización de `geclisa_*` y transición `SIGNED -> AMENDED`).
   * **Compatibilidad con Geclisa e Impresión:**
     * `formatear_evolucion_texto_geclisa` y `PrintTemplates.tsx` emiten el bloque `[CONTROL POSQUIRÚRGICO]` siempre que `datos_postop` tenga valores no vacíos o `datos_cirugia_postop` esté en `cuadros_activos`, sin depender exclusivamente de `tipo == "postop"`.
     * Se elimina `FormPostop.tsx` y se unifica todo en `FormConsulta.tsx`. El botón `+ Postop` en `TabEvolucion.tsx` crea un borrador con `tipo: 'postop'` y el motivo `"Control postoperatorio"` preseleccionado para mantener compatibilidad visual en la barra lateral.

3. **Bitácora *Append-Only* de Notas Internas (`hce_notas_internas`):**
   * Tabla: `id uuid PK`, `paciente_id uuid FK references pacientes(id) on delete cascade`, `consulta_id uuid nullable`, `profesional_user_id uuid nullable`, `profesional_nombre text not null`, `texto text not null`, `anula_nota_id uuid nullable references hce_notas_internas(id)`, `created_at timestamptz not null default now()`.
   * Índice: `(paciente_id, created_at DESC)`. Políticas RLS: solo `SELECT` e `INSERT` (sin `UPDATE` ni `DELETE`).
   * **Autoría y lectura:** `POST /api/oftalmo/pacientes/{paciente_id}/notas-internas` deriva `profesional_user_id` y `profesional_nombre` exclusivamente del JWT autenticado. `GET` devuelve notas paginadas (`limit`, `offset`) combinando `hce_notas_internas` con notas `legacy: true` de `consultas_oftalmo.notas_internas` ordenadas por `COALESCE(consulta.created_at, consulta.fecha::timestamptz)` con `id` sintético `legacy_<consulta_id>` y autor fallback `consulta.profesional_nombre || 'Registro histórico'`.
   * **Cierre del campo viejo:** Se retira el campo `notas_internas` de la UI de `FormConsulta.tsx` / `FormPostop.tsx` y `save_consulta` deja de escribir `notas_internas` en consultas nuevas. `formatear_evolucion_texto_geclisa` y `PrintTemplates.tsx` excluyen explícitamente `hce_notas_internas` y `notas_internas`.

### 3. Limpieza de Encabezado (`HeaderPacienteFijo.tsx` y Backend)

* Se elimina el botón `Obs. Fijas` y el `<textarea>` de `observaciones_permanentes` en `HeaderPacienteFijo.tsx`.
* En `historia_oftalmo_service.py` (`get_or_create_historia`), se elimina la precarga de evoluciones de Geclisa en `initial_hc["observaciones_permanentes"]`.
* En `ModalHistoriaClinica.tsx` (estado inicial y `upsert` fallback) y `save_antecedentes` (`hc_keys`), se deja de leer/escribir `observaciones_permanentes` en la UI activa manteniendo la columna en DB por compatibilidad.

### 4. Combos Buscables, Conmutador `AO / OD-OI`, Carga Rápida y Dictado IA

* **Combos buscables vs `TagSelectorPopover`:** Se conserva `TagSelectorPopover.tsx` para selección múltiple (antecedentes, medicación, complicaciones, `explico`, `valores`, `motivos_consulta`) y se crea `ComboBuscable.tsx` para selección simple sobre listas extensas (`diagnosticos_presuntivos`, `conductas`, `cirugias`, `uso_lentes`, `catarata`, AV). Ambos leen de `hce_config_catalogos` (con fallback a `catalogos.ts`) y preservan renderizado de valores literales guardados aunque su ítem pase a `activo: false`. Se mantiene `extra_catalogos` del paciente como extensión local de solo lectura/compatibilidad para tags históricos.
* **Conmutador `AO / OD-OI`:** Se estandariza en los cuadros `agudeza_visual` (cerca), `superficie_ocular`, `biomicroscopia`, `fondo_ojo` y `conducta` (`modo_plan`), replicando valores de `od` en `oi` cuando está en modo `ao`.
* **Carga rápida y Dictado IA (única fuente de mapeo):**
  * `quickEntryParser.ts` portado de la maqueta HTML es el único responsable de mapear texto a `Partial<ConsultaOftalmo>` y devolver `CuadroKey[]` afectados.
  * El dictado por voz usa Web Speech API (`es-AR`) en `DRAFT` (mostrando aviso y manteniendo texto manual + `qeParse` si el navegador no la soporta).
  * `POST /api/oftalmo/dictado-resumir` (autenticado, límite 8000 caracteres, timeout 15s, *rate limit* por usuario) reutiliza el cliente `google.genai` (`GEMINI_API_KEY`) de `backend/app/services/copilot_service.py` con advertencia/exclusión de PHI en el prompt y devuelve `{ resumen: string, carga_rapida_texto: string }` en sintaxis canónica de `qeParse`. Si la IA falla o `client` es `None`, el frontend degrada ejecutando `quickEntryParser.ts` directo sobre la transcripción.
  * Un modal de confirmación aplica **merge no destructivo** por defecto (autocompleta campos vacíos y marca conflictos con campos ya escritos para decisión del médico).

### 5. Módulo Global en `/ajustes`

* Nueva solapa `config_hce` en `frontend/src/app/ajustes/page.tsx` dentro de `Gestión Médica & Quirúrgica`, protegida en `TAB_PERMISSION_MAP` por `ver_config_hce` y edición controlada por `editar_config_hce` (ambos dados de alta en `frontend/src/config/modules.ts` y migración de permisos).
* Sub-vistas en `HceConfigSettingsCard.tsx`: (1) editor de las 12 listas desplegables (alta, edición de etiqueta, baja lógica `activo`, orden, alerta clínica, grupo) y (2) editor de `cuadros_default` por cada motivo activo.

### 6. Continuidad de Integraciones Activas

* `frontend/src/components/ModalHistoriaClinica.tsx` agrega la solapa `notas_internas` y mantiene sin cambios los contratos de props hacia `TabRecetasMedicamentos.tsx` (`CompositorRecetaElectronica`), `TabIndicaciones.tsx` (`CompositorIndicacionCertificado`), `ModalSesionGeclisa`, `ModalTicketOCR` (que al aplicar datos de ARM/K/PIO/Paq activa automáticamente los `CuadroKey` correspondientes) y `frontend/src/components/historia-clinica/print/PrintTemplates.tsx`.

--------------------------------------------------------------------------------

## Alternatives Considered

### Alternativa A: Mantener 4 plantillas estáticas (`general`, `pediatrico`, `consulta`, `postop`) como en la maqueta HTML
* **Pros:** Implementación más simple en frontend sin necesidad de un motor de visibilidad dinámica ni tabla de configuración por motivo.
* **Cons:** No permite que la clínica configure desde `/ajustes` qué cuadros aparecen según el motivo de consulta ni combinar bloques cuando un paciente consulta por más de un motivo en la misma visita.
* **Reason for Rejection:** Rejected by author: el flujo diario requiere que el contenido de la evolución sea configurable por motivo de consulta desde `/ajustes` y soporte múltiples motivos en una misma atención.

### Alternativa B: Guardar solo IDs referenciales de listas desplegables y aplicar siempre la configuración vigente de `/ajustes`
* **Pros:** Evita duplicar etiquetas de texto en `consultas_oftalmo` y simplifica el renombrado masivo de catálogos.
* **Cons:** Si en `/ajustes` se oculta un cuadro o se modifica/desactiva un ítem de lista, las consultas históricas o firmadas (`SIGNED`/`AMENDED`) cambiarían su contenido visual o perderían bloques respecto a lo que el médico firmó originalmente.
* **Reason for Rejection:** Rejected by author: las consultas previas guardadas o firmadas deben permanecer inmutables y mostrar los cuadros y valores registrados al guardar o firmar.

### Alternativa C: Mantener las notas internas dentro de cada consulta como tarjeta amarilla
* **Pros:** No requiere crear una nueva tabla ni una nueva solapa en `ModalHistoriaClinica.tsx`.
* **Cons:** Mezcla apuntes operativos del equipo con el registro clínico por fecha de consulta, dificulta la lectura cronológica longitudinal de seguimiento interno y obliga a mantener un texto único editable en lugar de un historial registro por registro.
* **Reason for Rejection:** Rejected by author: se requiere una solapa independiente donde las notas internas se registren cronológicamente una por una en modo *append-only*.

### Alternativa D: Ejecutar el resumen IA del dictado desde el navegador con API key en `localStorage`
* **Pros:** Evita crear un endpoint nuevo en el backend.
* **Cons:** Expone credenciales de API en el navegador de cada consultorio, dificulta la rotación/control de costos y no aprovecha la configuración centralizada del servidor.
* **Reason for Rejection:** Rejected by author: el resumen IA debe ejecutarse mediante un endpoint del backend utilizando la configuración centralizada del CRM.

--------------------------------------------------------------------------------

## Non-Functional Requirements

* **Seguridad y Privacidad:** El resumen IA del dictado se procesa exclusivamente en backend con límite de entrada (8000 caracteres), *rate limit* y sin almacenar claves en cliente. Las notas internas se excluyen de impresión y Geclisa para excluir anotaciones operativas del documento clínico legal (Ley 26.529).
* **Integridad Médico-Legal:** Las consultas `SIGNED` y `AMENDED` conservan sin cambios su `signature_sha256` almacenado y están protegidas contra alteración de bloques clínicos mediante trigger en Postgres.
* **Latencia y Resiliencia:** `GET /api/oftalmo/config` se carga una sola vez al abrir `/historias-clinicas` con fallback a `catalogos.ts`. `POST /api/oftalmo/dictado-resumir` tiene timeout de 15s y degradación automática a `quickEntryParser.ts` local si falla el proveedor IA.
* **Auditoría y Rollout:** Los cambios en `hce_config_catalogos` registran `updated_at` y `updated_by`. Registros previos en `consultas_oftalmo` sin `cuadros_activos` siguen mostrando todos sus bloques con datos, y sus `notas_internas` previas permanecen visibles como `legacy: true`.

--------------------------------------------------------------------------------

## Detailed Implementation Plan

### Target Files to Create/Modify

#### 1. `supabase/migrations/20261207_hce_config_notas_internas_y_evolucion_dinamica.sql` (Create)
* **Type / Scope**: SQL Migration (Supabase / PostgreSQL)
* **Proposed Changes**:
  * Crear tabla `hce_config_catalogos` (`id uuid PK`, `clave text unique`, `items jsonb not null default '[]'`, `updated_at timestamptz default now()`, `updated_by uuid`) con RLS (`SELECT` autenticado; escritura restringida a servicio/admin).
  * Insertar datos semilla idempotentes (`ON CONFLICT (clave) DO NOTHING`) para las 12 claves (`motivos`, `diagnosticos_presuntivos`, `conductas`, `antOc`, `antGr`, `medic`, `complic`, `explico`, `valores`, `cirugias`, `uso_lentes`, `catarata`), definiendo explícitamente `diagnosticos_presuntivos`, los motivos generales/pediátricos/prequirúrgicos/postoperatorios y sus `cuadros_default`.
  * Crear tabla *append-only* `hce_notas_internas` (`id uuid PK`, `paciente_id uuid FK on delete cascade`, `consulta_id uuid nullable`, `profesional_user_id uuid nullable`, `profesional_nombre text not null`, `texto text not null`, `anula_nota_id uuid nullable FK`, `created_at timestamptz default now()`), índice `(paciente_id, created_at DESC)` y RLS solo `SELECT` e `INSERT`.
  * Agregar a `consultas_oftalmo`: `motivos_consulta jsonb`, `cuadros_activos jsonb`, `signature_version integer not null default 1`.
  * Crear trigger `BEFORE UPDATE` en `consultas_oftalmo` que bloquee cambios cuando `OLD.estado_legal IN ('SIGNED', 'AMENDED')`, permitiendo únicamente actualizar `geclisa_sincronizado_en`, `geclisa_as_id`, `geclisa_hc_id`, `geclisa_sync_status`, `sincronizado_geclisa_at`, `updated_at` y la transición `SIGNED -> AMENDED` (bloqueando `motivo_consulta`, `motivos_consulta`, `cuadros_activos`, `agudeza_visual`, `refraccion`, `lentes_anteriores`, `estabilidad_refractiva`, `arm_cicloplejia`, `queratometria`, `presion_intraocular`, `lentes_contacto`, `examen_sensoriomotor`, `superficie_ocular`, `biomicroscopia`, `fondo_ojo`, `conducta`, `datos_postop`, `indicaciones_texto`, `proximo_control`, `observaciones_consulta`, `signature_sha256`, `signature_version`).
  * Los permisos `ver_config_hce` y `editar_config_hce` residen únicamente en `frontend/src/config/modules.ts` (no se insertan filas en tablas SQL); incluir bloque de rollback comentado (`DROP TRIGGER`, `DROP TABLE`, `ALTER TABLE DROP COLUMN IF EXISTS`).

#### 2. `backend/app/services/historia_oftalmo_service.py` (Modify)
* **Type / Scope**: Python Backend Service
* **Proposed Changes**:
  * En `get_or_create_historia`: eliminar la precarga de evoluciones de Geclisa en `initial_hc["observaciones_permanentes"]`. En `save_antecedentes`, dejar de exponer escritura activa sobre `observaciones_permanentes`.
  * En `save_consulta`: aceptar `motivos_consulta`, `cuadros_activos` y `expected_updated_at` (devolver conflicto `409` si `updated_at` cambió en `DRAFT`); sincronizar `motivo_consulta = ", ".join(motivos_consulta)` cuando exista; dejar de aceptar/sobrescribir `notas_internas` en borradores nuevos.
  * En `sign_consulta`: implementar `signature_version = 2` incluyendo en `canonical_record` los campos previos más `motivos_consulta`, `cuadros_activos`, `datos_postop`, `queratometria`, `superficie_ocular`, `lentes_anteriores`, `arm_cicloplejia`, `lentes_contacto`, `examen_sensoriomotor` y `observaciones_consulta`; agregar helper `verify_consulta_signature(consulta)` que valide `v1` o `v2` según `signature_version`.
  * En `formatear_evolucion_texto_geclisa`: emitir `[CONTROL POSQUIRÚRGICO]` siempre que `datos_postop` tenga datos no vacíos o `"datos_cirugia_postop"` esté en `cuadros_activos` (además de `tipo == "postop"`), y verificar exclusión de `hce_notas_internas` / `notas_internas`.
  * Agregar `get_hce_config()` y `save_hce_config(clave, items, expected_updated_at, user_id)` validando `clave` en la lista cerrada, `CuadroKey` válidos, concurrencia optimista (`409`) y preservación automática (`activo: false`) de ítems omitidos.
  * Agregar `get_notas_internas(paciente_id, limit=50, offset=0)` (combina `hce_notas_internas` con `consultas_oftalmo.notas_internas` marcadas `legacy: true`, ordenadas por `COALESCE(created_at, fecha::timestamptz)`) y `add_nota_interna(paciente_id, texto, user_payload, consulta_id=None, anula_nota_id=None)` derivando autoría del JWT.
  * Agregar `resumir_dictado_ia(texto_transcripcion)` reutilizando el cliente `google.genai` (`GEMINI_API_KEY` y `CANDIDATE_MODELS`) de `backend/app/services/copilot_service.py` con timeout de 15s (ejecutado en threadpool si el SDK es síncrono) y retorno de `dict` Python `{ "resumen": str, "carga_rapida_texto": str }` validado desde la respuesta JSON del modelo.

#### 3. `backend/app/main.py` (Modify)
* **Type / Scope**: FastAPI Routes
* **Proposed Changes**:
  * Exponer endpoints bajo el prefijo existente `/api/oftalmo/` **antes** de la ruta comodín `@app.get("/api/oftalmo/{paciente_id}")` (línea 11016):
    * `GET /api/oftalmo/config` (`Depends(get_current_user)`) -> `{ catalogos: Record<clave, { items, updated_at }> }`.
    * `PUT /api/oftalmo/config/{clave}` (`Depends(require_any_module_permission([("ajustes", "editar_config_hce")]))`) con body `{ items, expected_updated_at }` -> `200`, `400` (clave/`CuadroKey` inválido), `403`, `409` (conflicto de versión).
    * Actualizar `save_consulta_oftalmo_endpoint` para capturar conflicto de `expected_updated_at` (`ConflictError`) y responder `HTTP 409`.
    * `GET /api/oftalmo/pacientes/{paciente_id}/notas-internas?limit=50&offset=0` y `POST /api/oftalmo/pacientes/{paciente_id}/notas-internas` (`Depends(get_current_user)`, body `{ texto, consulta_id?, anula_nota_id? }`, `400` si texto vacío; sin `PUT`/`PATCH`/`DELETE`).
    * `POST /api/oftalmo/dictado-resumir` (`Depends(require_any_module_permission([("historias_clinicas", "editar"), ("historias_clinicas", "crear")]))`, límite 8000 chars, límite en memoria por usuario de 10 req/min devolviendo `429`) -> `{ resumen, carga_rapida_texto }` o `504` en timeout.

#### 4. `frontend/src/config/modules.ts` (Modify)
* **Type / Scope**: RBAC Module Definitions
* **Proposed Changes**:
  * Agregar `{ code: 'ver_config_hce', ... }` y `{ code: 'editar_config_hce', ... }` dentro de `actions` del módulo `ajustes`.

#### 5. `frontend/src/components/historia-clinica/types.ts` y `catalogos.ts` (Modify)
* **Type / Scope**: TypeScript Types & Fallback Catalogs
* **Proposed Changes**:
  * Definir `CuadroKey` (unión literal de las 16 claves), `HceCatalogoItem`, `HceConfigMap`, `HceClaveCatalogo` y `NotaInternaHce` (incluyendo `legacy?: boolean`, `anula_nota_id?: string | null`).
  * Extender `ConsultaOftalmo` con `motivos_consulta?: string[]`, `cuadros_activos?: CuadroKey[]`, `signature_version?: number`, `updated_at?: string`.
  * Mantener `catalogos.ts` como fallback y exportar `CUADROS_CLINICOS_META` con el mapeo exacto de campos por `CuadroKey` para calcular `cuadrosConDatosNoVacios`.

#### 6. `frontend/src/components/historia-clinica/HeaderPacienteFijo.tsx` (Modify)
* **Type / Scope**: React Component
* **Proposed Changes**:
  * Eliminar el estado `expandirObservaciones`, el botón `Obs. Fijas` y el `<textarea>` de `observaciones_permanentes`. Conservar filiación, cobertura, alergias, antecedentes oculares, antecedentes generales y medicación habitual conectados a `hce_config_catalogos`.

#### 7. `frontend/src/components/historia-clinica/ComboBuscable.tsx`, `TagSelectorPopover.tsx` y `quickEntryParser.ts` (Create & Modify)
* **Type / Scope**: React UI Helpers & Deterministic Parser
* **Proposed Changes**:
  * `ComboBuscable.tsx` (Create): selector de opción única con campo de búsqueda insensible a tildes y orden de palabras basado en el componente `data-combo` de la maqueta HTML; preserva valores guardados aunque tengan `activo: false`.
  * `TagSelectorPopover.tsx` (Modify): aceptar ítems desde `hce_config_catalogos` (con fallback a `CAT`), filtrar solo `activo !== false` en el menú y preservar tags ya seleccionados aunque estén desactivados.
  * `quickEntryParser.ts` (Create): portar `qeParse` a TypeScript tipado devolviendo `{ patch: Partial<ConsultaOftalmo>, cuadrosActivados: CuadroKey[], chips: QeChip[], warnings: string[] }`.

#### 8. `frontend/src/components/historia-clinica/tabs/FormConsulta.tsx`, `TabEvolucion.tsx`, `FormPostop.tsx` y `print/PrintTemplates.tsx` (Modify & Delete)
* **Type / Scope**: Clinical Evolution UI & Print Templates
* **Proposed Changes**:
  * Eliminar `frontend/src/components/historia-clinica/tabs/FormPostop.tsx` integrando `datos_cirugia_postop`, `complicaciones_postop` y `satisfaccion_postop` en `FormConsulta.tsx` y retirando el campo existente de `notas_internas`.
  * En `TabEvolucion.tsx`: mantener botón `+ Consulta` y `+ Postop` (este último crea consulta con `tipo: 'postop'` y motivo `"Control postoperatorio"` preseleccionado), y conservar los accesos existentes a `TablaEvolucionClinica.tsx`.
  * En `FormConsulta.tsx`: agregar selector múltiple de `motivos_consulta`, botón `+ Agregar cuadro clínico`, barra de Carga Rápida + Dictado por voz (con fallback manual si falta Web Speech API o falla IA, y modal de merge no destructivo a nivel de campo hoja `od`/`oi`) solo en `DRAFT`, y regla de inmutabilidad en `SIGNED`/`AMENDED`.
  * En `PrintTemplates.tsx`: emitir datos postoperatorios cuando `datos_postop` tenga datos no vacíos o `"datos_cirugia_postop"` esté en `cuadros_activos`, además de `tipo === 'postop'`.

#### 9. `frontend/src/components/historia-clinica/tabs/TabNotasInternas.tsx` y `frontend/src/components/ModalHistoriaClinica.tsx` (Create & Modify)
* **Type / Scope**: Clinical History Modal & Internal Notes Tab
* **Proposed Changes**:
  * Crear `TabNotasInternas.tsx`: bitácora cronológica *append-only* con paginación, soporte de nota de anulación (`anula_nota_id`, deshabilitada para notas `legacy: true`) y visualización solo lectura de notas `legacy: true`, con banner de exclusión de impresión/Geclisa.
  * En `frontend/src/components/ModalHistoriaClinica.tsx`: agregar la solapa `notas_internas`, cargar `GET /api/oftalmo/config`, retirar lectura/escritura activa de `observaciones_permanentes`, y conservar los contratos de `TabRecetasMedicamentos.tsx` (`CompositorRecetaElectronica`), `TabIndicaciones.tsx` (`CompositorIndicacionCertificado`) y `ModalSesionGeclisa`.
  * En `frontend/src/components/historia-clinica/ocr/ModalTicketOCR.tsx` (Modify): al importar datos de ARM/K/PIO/Paq, activar automáticamente los `CuadroKey` correspondientes en `cuadros_activos`.

#### 10. `frontend/src/components/settings/HceConfigSettingsCard.tsx` y `frontend/src/app/ajustes/page.tsx` (Create & Modify)
* **Type / Scope**: Global Clinic Settings Module
* **Proposed Changes**:
  * Crear `HceConfigSettingsCard.tsx`: editor de las 12 listas desplegables y matriz de `cuadros_default` por motivo activo, manejando `409 Conflict` con recarga de estado y respetando permiso `editar_config_hce`.
  * Agregar `config_hce` al tipo unión `TabType`, al arreglo `tabCategories` (en `Gestión Médica & Quirúrgica`) y a `TAB_PERMISSION_MAP` (`ver_config_hce`) en `frontend/src/app/ajustes/page.tsx`.

#### 11. `frontend/package.json` (Modify), `backend/tests/test_flujos_clinicos_criticos.py` (Modify), `backend/tests/test_geclisa_hc_sync.py` (Modify) y `frontend/src/components/historia-clinica/__tests__/quickEntryParser.test.ts` (Create)
* **Type / Scope**: Test Runner Configuration & Automated Backend/Frontend Tests
* **Proposed Changes**:
  * En `frontend/package.json`: agregar `vitest` en `devDependencies` y el script `"test": "vitest run"`.
  * Backend (`pytest`): pruebas positivas y negativas para (a) historia nueva sin precarga de `observaciones_permanentes`, (b) *append-only* `hce_notas_internas`, autoría JWT, anulación y exclusión en Geclisa, (c) `signature_version` `v1` vs `v2`, (d) `formatear_evolucion_texto_geclisa` con `datos_postop` bajo consulta unificada, (e) `PUT /api/oftalmo/config/{clave}` con `403`, `409` y baja lógica sin borrado físico, y (f) mock de `google.genai` en `resumir_dictado_ia` (incluyendo timeout `504` y `429`).
  * Frontend (`vitest`): unit tests para `quickEntryParser.ts` (AV, Rx, K, PIO, Paq, BMC, FO, Dx) y cálculo de visibilidad inmutable `(cuadros_activos || []) ∪ cuadrosConDatosNoVacios`.

### Verification Plan

* **Compilation / Build**: Ejecutar `npm run build` y `npx tsc --noEmit` en `frontend/` con `exit code 0`.
* **Unit & Integration Tests**:
  * Backend: `pytest backend/tests/test_flujos_clinicos_criticos.py backend/tests/test_geclisa_hc_sync.py backend/tests/test_hce_comunicacion_asistencial.py` con `exit code 0` (0 fallos).
  * Frontend: `npm test -- src/components/historia-clinica/__tests__/quickEntryParser.test.ts` en `frontend/` con `exit code 0`.
* **Static Analysis & Linting**: Ejecutar `npm run lint` en `frontend/` con `exit code 0`.
* **E2E / Manual Functional Verification**:
  1. En `/ajustes` -> Historia Clínica: desactivar un diagnóstico y crear un motivo nuevo con subconjunto de cuadros; confirmar `HTTP 200` y persistencia tras recargar.
  2. En `/historias-clinicas`: verificar ausencia de `Obs. Fijas` en `HeaderPacienteFijo`, abrir una consulta `SIGNED` histórica y confirmar que conserva sus cuadros, valores y `signature_sha256` sin alteración.
  3. En consulta `DRAFT`: seleccionar 2 motivos simultáneos verificando la unión de cuadros; agregar un cuadro extra; ingresar `"od 20/20 sc pio 14/15 dx: ojo seco"` en Carga Rápida confirmando activación y llenado de `agudeza_visual`, `presion_intraocular` y `conducta`; ejecutar dictado IA sobre un campo ya completo comprobando que el merge no destructivo conserva el valor previo salvo confirmación explícita.
  4. En solapa `Notas Internas`: crear una nota, recargar verificando autor JWT y timestamp, y confirmar su ausencia en `PrintTemplates` y en el texto generado para Geclisa.
  5. Emitir una **Receta electrónica de medicamentos** (`TabRecetasMedicamentos`) y una **Indicación médica electrónica** (`TabIndicaciones`), firmar la consulta (`estado_legal === 'SIGNED'`, `signature_version === 2`) y sincronizar con Geclisa verificando `HTTP 200` y `geclisa_hc_id` asignado.

--------------------------------------------------------------------------------

*Drafted with EGM*
