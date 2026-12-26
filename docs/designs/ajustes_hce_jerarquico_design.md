# Rediseño Jerárquico de Ajustes de Historia Clínica Oftalmológica (HCE)

* **Author:** malko
* **Status:** Approved
* **Date:** 2026-12-26

--------------------------------------------------------------------------------

## Overview

Este diseño especifica el rediseño de la pantalla de Ajustes de Historia Clínica Oftalmológica (`HceConfigSettingsCard.tsx`) y su integración con el formulario de evolución (`FormConsulta.tsx`), el selector `ComboBuscable.tsx` y el servicio backend (`HistoriaOftalmoService`).

La solución reemplaza la estructura actual de tres pestañas independientes (*Listas Desplegables*, *Cuadros por Motivo de Consulta* y *Estudios y Packs por Prestador*) por una navegación jerárquica de **5 niveles explícitos**:

1. **Reglas Globales y Plantilla Base** (*Orden Clínico Maestro* + *Cuadros Básicos* + ventana de edición 0–72 h).
2. **Motivos de Consulta por Categoría y Herencia** (herencia *Base → Categoría → Motivo* con *Orden Clínico Maestro* universal).
3. **16 Cuadros Clínicos Existentes + Cabecera del Paciente** con vista previa declarativa de solo lectura vinculada en vivo a sus catálogos editables.
4. **Cascada de Sugerencias Clínicas** (*Categoría de Motivo → Subclases de Diagnóstico → Subclases de Conducta*).
5. **Estudios y Packs por Prestador** (`HceEstudiosPacksAdminPanel`, restringido a `isAdmin`).

Con este rediseño, Ajustes gobierna qué cuadros clínicos se abren en una consulta nueva o borrador, en qué orden aparecen y qué opciones se sugieren primero. El código conserva únicamente fallbacks explícitos cuando falta configuración remota o para motivos legacy sin migrar, y preserva la inmutabilidad legal de las consultas firmadas (`SIGNED` / `AMENDED`).

## The Problem

La configuración actual presenta cinco limitaciones que impiden escalar a los nuevos catálogos entregados por el equipo médico (~90 motivos en 10 categorías, ~60 diagnósticos en 11 subclases, ~120 conductas en 16 subclases, alineación ocular y valores de asesoría):

1. **Lista plana `cuadros_default` por motivo:** cada motivo almacena su propia lista completa de cuadros. Replicar o ajustar un cuadro base a lo largo de ~90 motivos requiere edición manual uno por uno y produce desvíos entre motivos de una misma familia (ej. *Niños y estrabismo*).
2. **Reglas ocultas en `FormConsulta.tsx` que pisan a Ajustes:** el código frontend agrega `lentes_anteriores` y `examen_sensoriomotor` para una lista fija (`MOTIVOS_REFRACTIVOS_SENSORIOMOTOR`), fuerza siempre la aparición de `conducta`, detecta consultas postoperatorias buscando el substring `'postop'` en el texto del motivo y renderiza el selector de `catarata` desde la constante fija `CATARATA` ignorando `hceConfig.catarata`.
3. **Ausencia de vista previa y desconexión entre pestañas:** el administrador no puede ver qué campos tiene cada cuadro ni qué lista desplegable alimenta cada control. Además, los catálogos de antecedentes (`antOc`, `antGr`, `medic`) pertenecen a la cabecera del paciente y no a los 16 cuadros de evolución, por lo que quedarían aislados en una vista basada únicamente en cuadros.
4. **Falta de cascada clínica contextual:** `motivos`, `diagnosticos_presuntivos` y `conductas` operan como listas aisladas sin priorización contextual, lo que aumenta el tiempo de búsqueda cuando los catálogos crecen a decenas o cientos de opciones.
5. **Pérdida silenciosa de cambios sin guardar:** el botón actual *Guardar Cambios* persiste únicamente la pestaña o clave activa (`claveActiva` o `motivos`). Navegar a otra sección con ediciones locales sin guardar deja cambios huérfanos en memoria y un `409 Conflict` los sobrescribe al recargar.

## Goals

* Reemplazar la navegación de `HceConfigSettingsCard.tsx` por un shell delgado de 5 niveles jerárquicos que delega los Niveles 1–4 a subcomponentes en `frontend/src/components/settings/hce/`, con seguimiento de cambios pendientes (`dirtyKeys`), listener `beforeunload`, aviso al cambiar de nivel y recarga selectiva de la clave en conflicto ante HTTP `409`.
* Persistir las tres estructuras globales (`hce_cuadros_base`, `hce_motivo_categorias`, `hce_cascada_clinica`) en la tabla existente `hce_ajustes_globales` con bloqueo optimista (`expected_updated_at`), exponiéndolas junto con `edit_window_hours` en `GET /api/oftalmo/config` sin alterar el contrato de `hce_config_catalogos`.
* Implementar el módulo puro `hceResolver.ts` que resuelva la herencia `Base → Categoría → Motivo` aplicando siempre el *Orden Clínico Maestro*, una múltiples motivos sin duplicados y determine `esPostop` estructuralmente.
* Eliminar de `FormConsulta.tsx` las reglas fijas `MOTIVOS_REFRACTIVOS_SENSORIOMOTOR`, el forzado de `conducta` y los chequeos `includes('postop')` (L289, L959, L973), preservando el merge de `cuadrosConDatosNoVacios(consulta)` y conectando `hceConfig.catarata` a `cat_od`/`cat_oi`.
* Incorporar una vista previa declarativa de solo lectura (`CuadroPreviewCard.tsx`) guiada por `CUADRO_CATALOG_BINDINGS` para los 16 cuadros existentes y la cabecera de antecedentes (`antOc`, `antGr`, `medic`), resaltando los campos editables y diferenciándolos de los campos fijos en código.
* Extender `ComboBuscable.tsx` con `suggestedGroups?: string[]` para particionar la lista filtrada en `★ Sugeridos` y `Todas las opciones`, sin ocultar opciones ni duplicar claves.
* Ejecutar un seed idempotente y aditivo a partir del dataset versionado `backend/scripts/data_hce_catalogos_pdf.py`, manteniendo activos los ítems existentes en producción, deduplicando sobre ítems activos e inactivos por texto normalizado y materializando `cuadros_default` tanto en motivos legacy como en motivos nuevos para proteger el rollout y un eventual rollback.

## Non-Goals

* Construir los nuevos cuadros clínicos descritos en el PDF (*Estudios para cirugía refractiva*, *Estudios para FACO*, *Estudios glaucoma*, *Plan cirugía refractiva*, *Gonioscopía*, *Análisis refractivo*).
* Implementar restricciones de visibilidad o edición por rol ("solo socios") sobre motivos o cuadros.
* Permitir edición interactiva o creación de campos arbitrarios dentro de la vista previa (los campos internos de cada cuadro permanecen fijos en código).
* Implementar overrides de cascada por ítem individual (`overrides_motivo`, `overrides_dx`) en esta fase (ver `## Future Improvements`).
* Realizar cambios operativos dentro de `FormConsulta.tsx` fuera de la resolución de cuadros, el enlace de `catarata`, el `esPostop` estructural y la sección `★ Sugeridos` (quedan fuera: orden de Tab, validación de eje en rojo, cálculo automático de Queratometría, botón AO binocular en AV, multi-diagnóstico/multi-conducta con cambio de modelo de datos y separación OD/OI en asesoramiento).
* Modificar `TabPedidosEstudios.tsx` (firma, análisis de sangre, HD Analyzer, reglas Galeno/Poder Judicial), incorporar el botón *Análisis por IA* (ARGOS/ESCRS) o desarrollar visión simultánea en tiempo real desde otra computadora.

## Open Questions

* Ninguna bloqueante: las decisiones de arquitectura base fueron confirmadas en el RFC [ajustes_hce_jerarquico.md](./ajustes_hce_jerarquico.md) y los hallazgos de la revisión EGM (Stages 5–9) quedaron incorporados en este documento.

## Critical User Journeys (CUJs)

### CUJ 1: Edición de Plantilla Base y Orden Clínico Maestro (Nivel 1)

* **Given**: Un usuario con permiso `ajustes:editar_config_hce` (o `isAdmin`) abre Ajustes > Historia Clínica en Nivel 1 (*Reglas Globales y Plantilla Base*). Existen motivos en modo *Heredar*, *Extender* y *Personalizado*, y consultas previas en estado `SIGNED`.
* **When**: El usuario agrega o quita un cuadro opcional de *Cuadros Básicos*, cambia el orden de dos cuadros en el *Orden Clínico Maestro* y presiona *Guardar*.
* **Then**: El backend persiste `hce_cuadros_base` en `hce_ajustes_globales` validando `expected_updated_at` y la permutación de los 16 `CuadroKey` con `motivo_observaciones` en índice 0. Al crear una nueva consulta o cambiar motivos en un borrador, todos los motivos (incluidos los `custom`) se ordenan según el nuevo Orden Maestro; los motivos en *Heredar*/*Extender* adoptan la nueva base. Las consultas `SIGNED`/`AMENDED` permanecen intactas.

### CUJ 2: Herencia por Categoría y Motivo con Trazabilidad Visual (Nivel 2)

* **Given**: Un administrador abre Nivel 2 (*Motivos por Categoría y Herencia*) y selecciona la categoría *Niños y estrabismo*.
* **When**: Agrega `examen_sensoriomotor` y `arm_cicloplejia` a `cuadros_extra` de la categoría y luego selecciona un motivo puntual para ver su resultado efectivo o sobrescribirlo (modo *Extender* o *Personalizado*).
* **Then**: La interfaz muestra la tira de cuadros resultantes ordenados por el Orden Maestro con chips de origen (`Base`, `+Categoría`, `+Motivo`). Al guardar, los motivos de esa categoría que heredan adoptan automáticamente la extensión sin editarlos uno por uno.

### CUJ 3: Inspección con Vista Previa de Solo Lectura y Edición de Catálogos (Nivel 3)

* **Given**: Un administrador ingresa a Nivel 3 (*Cuadros Clínicos y Cabecera*) y selecciona *Biomicroscopía*, *Conducta*, o un cuadro sin listas editables (p. ej. *Queratometría*).
* **When**: Hace clic en un campo resaltado como configurable en la vista previa (ej. *Clasificación de catarata*) y agrega o reordena una opción en el panel derecho. Si intenta cambiar de nivel sin guardar o recibe HTTP `409 Conflict`, la interfaz interviene.
* **Then**: La vista previa actualiza en vivo las opciones mostradas en modo solo lectura (sin ejecutar fetches ni mutaciones). Los cuadros sin catálogos muestran un aviso indicando que sus campos son fijos en código. El bloque *Cabecera del Paciente* permite editar `antOc`, `antGr` y `medic`. Si hay cambios en `dirtyKeys`, la UI advierte antes de abandonar el nivel o cerrar la pestaña (`beforeunload`). Ante un `409`, se recarga únicamente la clave en conflicto y se preservan las demás ediciones pendientes en `dirtyKeys`.

### CUJ 4: Consulta Multi-Motivo y Cascada de Sugerencias en `FormConsulta.tsx` (Nivel 4)

* **Given**: Un médico abre una nueva consulta en `FormConsulta.tsx` con los catálogos sembrados y las reglas `motivo_a_dx` / `dx_a_conducta` configuradas en Nivel 4.
* **When**: Selecciona dos motivos de distintas categorías (ej. *Control de presión intraocular / glaucoma* y *Ojo seco / arenilla*), luego abre el desplegable de *Diagnóstico Presuntivo* y finalmente el de *Conducta Propuesta* (`plan_cx` / `plan_cx2`).
* **Then**: El formulario renderiza la unión sin duplicados de los cuadros resueltos por `resolveCuadrosForMotivos()`, ordenados según el *Orden Clínico Maestro*. Tanto Diagnóstico como Conducta muestran primero `★ Sugeridos` y debajo `Todas las opciones` (particionadas sin duplicados). Si el médico escribe un diagnóstico libre que no coincide con ningún ítem del catálogo, Conducta recurre a las sugerencias derivadas de los grupos sugeridos por el motivo o al listado estándar.

### CUJ 5: Frontera de Permisos en Estudios y Packs por Prestador (Nivel 5)

* **Given**: Un usuario no administrador con permiso `ajustes:editar_config_hce` y un usuario `isAdmin` acceden a Ajustes > Historia Clínica.
* **When**: Navegan hasta el Nivel 5 (*Estudios y Packs por Prestador*).
* **Then**: El usuario `isAdmin` visualiza y edita `HceEstudiosPacksAdminPanel` normalmente; el usuario no administrador ve Niveles 1–4 habilitados y Nivel 5 restringido con mensaje explícito de que requiere rol administrador, evitando llamadas que devuelvan HTTP `403`.

## Technical Plan (Architecture)

La arquitectura mantiene intacto el esquema de `hce_config_catalogos` para los ítems desplegables y reutiliza la tabla existente `hce_ajustes_globales` para las reglas estructurales (plantilla base, deltas por categoría y cascada clínica).

```text
+-------------------------------------------------------------------------+
|                           Supabase (PostgreSQL)                         |
|                                                                         |
|  hce_config_catalogos                   hce_ajustes_globales            |
|  (clave PK, items JSONB, updated_at)    (clave PK, valor JSONB,         |
|  - motivos (+ herencia opcional)         updated_at, updated_by)        |
|  - diagnosticos_presuntivos             - edit_window_hours             |
|  - conductas, antOc, antGr, medic       - hce_cuadros_base              |
|  - complic (complicaciones postop)      - hce_motivo_categorias         |
|  - explico (explicado al paciente)      - hce_cascada_clinica           |
|  - valores, cirugias, uso_lentes                                        |
|  - catarata, alineacion, estereopsis                                    |
+------------------------------------+------------------------------------+
                                     |
                                     v
+-------------------------------------------------------------------------+
|                         FastAPI Backend                                 |
|  GET /api/oftalmo/config            -> { catalogos, ajustes_hce,        |
|                                          ajustes_updated_at,            |
|                                          edit_window_hours }            |
|  PUT /api/oftalmo/config/{clave}    -> { clave, items, updated_at }     |
|  PUT /api/oftalmo/config/ajustes/{clave} -> { clave, valor, updated_at }|
|  PUT /api/oftalmo/config/edit-window     -> hours (0..72)               |
+------------------------------------+------------------------------------+
                                     |
                +--------------------+--------------------+
                |                                         |
                v                                         v
+-----------------------------------+   +---------------------------------+
|  Ajustes (HceConfigSettingsCard)  |   |  Consulta (FormConsulta.tsx)    |
|  Shell delgado + 5 niveles        |   |  - resolveCuadrosForMotivos()   |
|  - hce/Nivel1PlantillaBasePanel   |   |  - esPostop estructural         |
|  - hce/Nivel2MotivosHerenciaPanel |   |  - catarata desde hceConfig     |
|  - hce/Nivel3CuadrosPreviewPanel  |   |  - ComboBuscable con            |
|  - hce/Nivel4CascadaClinicaPanel  |   |    suggestedGroups              |
|  - HceEstudiosPacksAdminPanel     |   |  - SIGNED/AMENDED inmutables    |
+-----------------------------------+   +---------------------------------+
```

### Modelo de datos y persistencia (retrocompatible)

1. **`hce_config_catalogos` (sin cambios de DDL):**
   * `HceCatalogoItem` incorpora tres campos opcionales aplicables únicamente a `clave = 'motivos'`:
     * `herencia_modo?: 'inherit' | 'extend' | 'custom'`
     * `cuadros_extra?: CuadroKey[]`
     * `cuadros_excluir?: CuadroKey[]`
   * `cuadros_default?: CuadroKey[]` se conserva para el modo `custom`, para motivos legacy y como fallback durante rollout/rollback al frontend anterior.

2. **`hce_ajustes_globales` (tabla existente `clave TEXT PK, valor JSONB, updated_at, updated_by`):**
   * **`hce_cuadros_base`:**
     ```json
     {
       "orden_maestro": ["motivo_observaciones", "datos_cirugia_postop", "...14 keys restantes"],
       "cuadros_basicos": [
         "agudeza_visual", "refraccion", "arm_cicloplejia", "queratometria",
         "presion_intraocular", "biomicroscopia", "fondo_ojo", "conducta"
       ]
     }
     ```
     Invariante: `orden_maestro` es una permutación exacta de las 16 claves de `CUADRO_KEYS_VALIDOS` con `motivo_observaciones` fijo en índice 0. `motivo_observaciones` siempre se incluye al resolver y no se lista como opcional dentro de `cuadros_basicos`.
   * **`hce_motivo_categorias`:**
     Cada categoría es un delta sobre `cuadros_basicos` (sin enum `herencia_modo` ni `cuadros_custom`; arrays vacíos significan heredar la base):
     ```json
     {
       "categorias": {
         "Niños y estrabismo": {
           "cuadros_extra": ["examen_sensoriomotor", "arm_cicloplejia"],
           "cuadros_excluir": [],
           "es_postop": false
         }
       }
     }
     ```
   * **`hce_cascada_clinica`:**
     ```json
     {
       "motivo_a_dx": { "Glaucoma": ["Glaucoma"] },
       "dx_a_conducta": { "Glaucoma": ["Glaucoma e hipertensión ocular", "Seguimiento"] }
     }
     ```

### Contratos de API (Backend)

* **`GET /api/oftalmo/config`** (existente, extendido de forma retrocompatible):
  * Respuesta: `{ "catalogos": Record<clave, { items, updated_at }>, "ajustes_hce": { "hce_cuadros_base": ..., "hce_motivo_categorias": ..., "hce_cascada_clinica": ... }, "ajustes_updated_at": Record<HceAjusteClave, string | null>, "edit_window_hours": number }`.
  * Si alguna clave de `hce_ajustes_globales` no existe aún en base de datos, devuelve los valores por defecto equivalentes a `DEFAULT_HCE_AJUSTES_GLOBALES` con `ajustes_updated_at[clave] = null`.
  * Los consumidores que solo leen `data.catalogos` siguen funcionando sin modificaciones.
* **`PUT /api/oftalmo/config/ajustes/{clave}`** (nuevo; RBAC: `ajustes:editar_config_hce`):
  * Allowlist: `hce_cuadros_base`, `hce_motivo_categorias`, `hce_cascada_clinica`.
  * Request: `{ "valor": dict, "expected_updated_at": str | null }`.
  * Respuesta: `{ "clave": str, "valor": dict, "updated_at": str }`.
  * Bloqueo optimista: si la fila ya existe y `expected_updated_at` es `None` o no coincide con `updated_at` actual, lanza `ConflictError` (HTTP `409 Conflict`).
  * Validaciones estrictas por clave (`ValueError` → HTTP `400`):
    * `hce_cuadros_base`: `orden_maestro` debe ser una `list` con las 16 claves de `CUADRO_KEYS_VALIDOS` sin duplicados y `motivo_observaciones` en índice 0; `cuadros_basicos` debe ser una `list` de claves válidas sin duplicados (excluyendo `motivo_observaciones`).
    * `hce_motivo_categorias`: `valor["categorias"]` debe ser un `dict` cuyos valores tengan `cuadros_extra` y `cuadros_excluir` como `list` de `CUADRO_KEYS_VALIDOS`, sin `motivo_observaciones` en `cuadros_excluir`, y `es_postop` booleano. Si una clave aparece en ambos arrays, `cuadros_excluir` tiene precedencia.
    * `hce_cascada_clinica`: `motivo_a_dx` y `dx_a_conducta` deben ser `dict[str, list[str]]`.
* **`PUT /api/oftalmo/config/{clave}`** (existente, extendido; RBAC: `ajustes:editar_config_hce`):
  * Para `clave == "motivos"`, valida que `herencia_modo` (si está presente y no es `None`) pertenezca a `{"inherit", "extend", "custom"}`, y que `cuadros_extra` / `cuadros_excluir` (si no son `None`) sean `list` de `CUADRO_KEYS_VALIDOS` sin `motivo_observaciones` en `cuadros_excluir`.
* **`PUT /api/oftalmo/config/edit-window`** (existente, sin cambios de contrato):
  * Acepta `{ "hours": int }` en rango `0..72`. Su permiso actual permite `("ajustes", "editar")` o `("ajustes", "editar_config_hce")`; en Nivel 1 se documenta esta asimetría y la UI permite editar la ventana a cualquier usuario con `canEdit` (`isAdmin || can('ajustes', 'editar_config_hce')`).

### Motor puro de resolución (`frontend/src/components/historia-clinica/hceResolver.ts`)

* `normalizeLabel(text)`: quita tildes (NFD), colapsa espacios y pasa a minúsculas. Se reutiliza en todos los lookups de `grupo`/`label` y en `ComboBuscable.tsx` (reemplazando `deacc`).
* `resolveCuadrosForMotivo(motivoItem, ajustesHce) -> { cuadros, procedencia, esPostop }`:
  * **Legacy (`herencia_modo == null`)**: si tiene `cuadros_default` no vacío se evalúa como `custom`; si está vacío hereda de la categoría o base.
  * **Base + Categoría**: parte de `cuadros_basicos`, suma `cat.cuadros_extra` y quita `cat.cuadros_excluir` (precedencia de exclusión).
  * **Motivo `inherit`**: usa el resultado de Base + Categoría.
  * **Motivo `extend`**: parte de Base + Categoría, suma `motivoItem.cuadros_extra` y quita `motivoItem.cuadros_excluir` (precedencia de exclusión).
  * **Motivo `custom`**: usa `motivoItem.cuadros_default`.
  * En **todos** los modos, fuerza `motivo_observaciones` al índice 0 y ordena el resultado según `orden_maestro`.
* `resolveCuadrosForMotivos(motivoLabels, hceConfig, ajustesHce) -> { cuadros, esPostop }`:
  * Si `motivoLabels.length === 0`: retorna `{ cuadros: ['motivo_observaciones'], esPostop: false }`.
  * Si un motivo no existe en el catálogo (texto libre) o está inactivo, se ignora sin error (si ninguno coincide, retorna `{ cuadros: ['motivo_observaciones'], esPostop: false }`).
  * Para múltiples motivos: unión sin duplicados ordenada por `orden_maestro` con `motivo_observaciones` en índice 0.
  * `esPostop`: `true` si el conjunto resuelto incluye `datos_cirugia_postop`, si alguna categoría seleccionada tiene `es_postop: true`, o si algún motivo legacy (`herencia_modo == null`) contiene `'postop'` en su texto (sin importar si tiene `grupo`).
* `resolveSugerenciasDx(motivoLabels, hceConfig, ajustesHce) -> string[]`:
  * Devuelve los grupos únicos resultantes de `motivo_a_dx[normalizeLabel(motivo.grupo)]`.
* `resolveSugerenciasConducta(dxLabel, motivoLabels, hceConfig, ajustesHce) -> string[]`:
  * Busca coincidencia de `dxLabel` en `diagnosticos_presuntivos` usando `normalizeLabel()`. Si coincide, devuelve `dx_a_conducta[normalizeLabel(dx.grupo)]`.
  * Si `dxLabel` está vacío o es texto libre sin coincidencia, recurre a `dx_a_conducta` para los grupos devueltos por `resolveSugerenciasDx(motivoLabels, ...)` o devuelve `[]`.

### Tabla declarativa `CUADRO_CATALOG_BINDINGS`

Mapeo completo de los 16 `CuadroKey` existentes + `cabecera_paciente` (excluye `packs_estudios`, gestionado en Nivel 5):

| Clave | Nombre visible | Catálogos editables (`HceClaveCatalogo[]`) | Controles fijos en código |
|---|---|---|---|
| `cabecera_paciente` | Cabecera del Paciente (Antecedentes) | `antOc`, `antGr`, `medic` | Alergias, ocupación/hobbies, datos filiatorios |
| `motivo_observaciones` | Motivo de consulta y observaciones | `motivos` | Derivado por, observaciones de la consulta |
| `datos_cirugia_postop` | Datos de cirugía (Postop) | `cirugias` | Fecha, ojo, cirujano |
| `agudeza_visual` | Agudeza visual (Lejos y Cerca) | *(ninguno)* | Tablas AV lejos/cerca (`AgudezaVisualCard`) |
| `refraccion` | Refracción subjetiva | *(ninguno)* | Esfera, cilindro, eje, EE, adición |
| `lentes_anteriores` | Lentes anteriores | `uso_lentes` | Tipo de lente, valores OD/OI, estabilidad |
| `arm_cicloplejia` | ARM y cicloplejía | *(ninguno)* | Esfera, cilindro, eje sin/con cicloplejía |
| `queratometria` | Queratometría | *(ninguno)* | K1, K2, eje curvo, cilindro, eje plano |
| `presion_intraocular` | PIO y paquimetría | *(ninguno)* | PIO aire/aplanan., paquimetría, tratamiento |
| `superficie_ocular` | Superficie ocular | *(ninguno)* | BUT, tinción, meibomio, blefaritis, demodex |
| `biomicroscopia` | Biomicroscopía | `catarata` | Hallazgos OD/OI, dilatación |
| `fondo_ojo` | Fondo de ojo | *(ninguno)* | Hallazgos AO / OD / OI |
| `lentes_contacto` | Lentes de contacto | *(ninguno)* | Tipo, uso, tolerancia, descanso |
| `examen_sensoriomotor` | Alineación y sensoriomotor | `alineacion`, `estereopsis` | Ojo dominante, observaciones |
| `complicaciones_postop` | Complicaciones postoperatorias | `complic` | Detalle libre |
| `satisfaccion_postop` | Satisfacción y evolución (Postop) | *(ninguno)* | Satisfacción, síntomas, evolución, comentario |
| `conducta` | Conducta Médica y Quirúrgica | `diagnosticos_presuntivos`, `conductas`, `explico`, `valores` | `plan_cx`/`plan_cx2` (campos de conducta), modo AO/sep, próximo control, notas internas |

### Arquitectura Frontend

1. **`HceConfigSettingsCard.tsx` (shell delgado + `dirtyKeys` + `409` selectivo):**
   * Carga inicial mediante `GET /api/oftalmo/config` (catálogos, `ajustes_hce`, `ajustes_updated_at`, `edit_window_hours`).
   * `dirtyKeys` usa la unión `'edit_window' | HceClaveCatalogo | HceAjusteClave`, con indicador ámbar por sección y listener `beforeunload` cuando `dirtyKeys.size > 0`.
   * Guardado acotado por recurso/panel: cambiar de catálogo o categoría dentro del mismo nivel conserva ediciones locales sin interrumpir; cambiar de nivel con claves sucias muestra confirmación (*Guardar y cambiar*, *Descartar*, *Cancelar*).
   * Ante HTTP `409 Conflict` en una clave, vuelve a consultar `GET /api/oftalmo/config` y sobrescribe en estado **únicamente la clave en conflicto** (manteniendo intactas las demás `dirtyKeys`), aborta el cambio de nivel y muestra el aviso.
   * Elimina la etiqueta fija `(12)` y el bloque sin uso para `claveActiva === 'packs_estudios'`.
2. **Paneles por nivel (`frontend/src/components/settings/hce/`):**
   * `Nivel1PlantillaBasePanel.tsx`: ventana de edición (0–72 h), *Orden Clínico Maestro* (16 cuadros, `motivo_observaciones` fijo arriba) y toggles de *Cuadros Básicos*.
   * `Nivel2MotivosHerenciaPanel.tsx`: motivos agrupados por categoría, deltas de categoría (`cuadros_extra`, `cuadros_excluir`, `es_postop`), herencia por motivo (`inherit | extend | custom`) y chips de procedencia (`Base` / `+Categoría` / `+Motivo`).
   * `Nivel3CuadrosPreviewPanel.tsx`: sidebar dividido en *Cabecera del Paciente* y *16 Cuadros de Evolución*, vista dividida con `CuadroPreviewCard.tsx` (izquierda) y editor de catálogos vinculados (derecha).
   * `Nivel4CascadaClinicaPanel.tsx`: editor en dos pasos (`Categoría de Motivo → Subclases de Diagnóstico` y `Subclase de Diagnóstico → Subclases de Conducta`).
   * Nivel 5 reutiliza `HceEstudiosPacksAdminPanel.tsx`, restringido a `isAdmin`.
3. **`CuadroPreviewCard.tsx` (genérico, data-driven):**
   * Para `agudeza_visual`: reutiliza `AgudezaVisualCard` con `disabled` y `onChange={() => {}}`.
   * Para los otros 15 cuadros y `cabecera_paciente`: renderizador genérico guiado por `CUADRO_CATALOG_BINDINGS` que muestra la vista previa de opciones activas de cada catálogo vinculado (resaltado en teal, clic invoca `onSelectCatalog(clave)`) y una lista compacta de controles etiquetados `Fijo en código`.
4. **`ComboBuscable.tsx`:**
   * Acepta prop única opcional `suggestedGroups?: string[]`.
   * Reutiliza `normalizeLabel()` de `hceResolver.ts` (eliminando `deacc()`).
   * Cuando existen sugerencias coincidentes (tanto con input vacío como al filtrar por texto), particiona la lista filtrada en `[...sugeridos, ...resto]` sin duplicados ni claves React repetidas, renderizando primero `★ Sugeridos` y debajo `Todas las opciones` con navegación de teclado unificada.
5. **`FormConsulta.tsx`:**
   * Agrega `ajustesHce?: HceAjustesGlobales` a `FormConsultaProps` y destructuring.
   * `handleMotivosChange` delega en `resolveCuadrosForMotivos()`, preservando explícitamente `mergeCuadrosPreservingOrder(..., cuadrosConDatosNoVacios(consulta))` (L288) y el auto-fill de `datos_postop` desde `cirugiasCompletadas` (L295–309).
   * Elimina `MOTIVOS_REFRACTIVOS_SENSORIOMOTOR`, el forzado de `conducta` y los 3 chequeos `includes('postop')` (L289, L959, L973), reemplazándolos por `esPostop` estructural (`consulta.tipo === 'postop' || cuadrosVisibles.has('datos_cirugia_postop')`).
   * Conecta `cat_od` / `cat_oi` (L1755–1776) a `hceConfig?.catarata?.items` filtrando `activo !== false`, preservando el valor almacenado si no está en el catálogo activo (p. ej. `'Transparente'` del preset *Normal* en L663–664) y agregando `disabled={isReadOnly}`.
   * Pasa `suggestedGroups` a `ComboBuscable` en `dx_presuntivo` y en los **3** call sites de conducta (`plan_cx` en L2112 y L2129, y `plan_cx2` en L2144).

### Estrategia de Seed aditivo e idempotente

* Dataset versionado en `backend/scripts/data_hce_catalogos_pdf.py` (contiene las listas extraídas del PDF: ~90 `motivos` en 10 categorías, ~60 `diagnosticos_presuntivos` en 11 subclases, ~120 `conductas` en 16 subclases, `alineacion`, `valores`, deltas iniciales de `hce_motivo_categorias` y reglas base de `hce_cascada_clinica`).
* Script `backend/scripts/seed_hce_catalogos_pdf.py` (con `--dry-run` y resolución de `sys.path` para poder ejecutarse desde la raíz del repo o con `PYTHONPATH=backend`):
  1. Usa el cliente Python de Supabase (`select` previo + `insert` si la clave no existe) para inicializar `hce_cuadros_base`, `hce_motivo_categorias` y `hce_cascada_clinica` en `hce_ajustes_globales` sin sobrescribir configuraciones existentes.
  2. Deduplica por `label` normalizado contra **todos** los ítems existentes en `hce_config_catalogos` (activos e inactivos) para no resucitar ítems desactivados.
  3. Para motivos **legacy** existentes (`herencia_modo == null`): preserva `id`, `activo`, `orden`, `alerta`, completa `grupo` si estaba vacío, y **materializa** en `cuadros_default` los cuadros que hoy inyectaba `FormConsulta.tsx` (`conducta`, `lentes_anteriores`/`examen_sensoriomotor` para los ítems de `MOTIVOS_REFRACTIVOS_SENSORIOMOTOR`, y `datos_cirugia_postop` para ítems con `'postop'`).
  4. Para motivos **nuevos** del PDF: los agrega al final con ID determinístico libre de colisiones (`seed_<clave>_<slug>_<hash4>`), `activo: true`, su `grupo`, `herencia_modo: 'inherit'` y un `cuadros_default` fallback calculado (para rollout y rollback seguro al frontend anterior).

## Alternatives Considered

### Alternative A: Almacenar reglas globales de herencia y cascada dentro de `hce_config_catalogos`

* **Pros**: Utiliza una única tabla y un único endpoint `PUT /api/oftalmo/config/{clave}` sin incorporar claves en `hce_ajustes_globales`.
* **Cons**: `HistoriaOftalmoService.save_hce_config()` exige un array de objetos con `label` no vacío, valida contra `HCE_CONFIG_CLAVES` y aplica baja lógica (`activo: False`) a cualquier `id` ausente. Obligaría a relajar esas validaciones.
* **Reason for Rejection**: Incompatibilidad con las invariantes de validación y baja lógica de `hce_config_catalogos`. Reutilizar `hce_ajustes_globales` (ya existente en Supabase para `edit_window_hours`) mantiene la retrocompatibilidad.

### Alternative B: Refactorizar los 15 cuadros inline de `FormConsulta.tsx` para reutilizarlos como vista previa en Ajustes

* **Pros**: La vista previa en Nivel 3 compartiría exactamente el mismo JSX que el formulario real de consulta.
* **Cons**: 15 de los 16 cuadros están escritos inline dentro de `FormConsulta.tsx` (2.297 líneas), acoplados al estado de la consulta, a `consultaPrevia`/`cirugiasCompletadas` y a efectos secundarios de red (ej. `TabNotasInternas`).
* **Reason for Rejection**: Riesgo de regresión desproporcionado en el formulario principal. Un `CuadroPreviewCard` genérico y declarativo guiado por `CUADRO_CATALOG_BINDINGS` cubre la visualización sin acoplar efectos secundarios.

### Alternative C: Reemplazar o desactivar los ítems actuales de producción al cargar el catálogo del PDF

* **Pros**: Deja en pantalla únicamente los textos exactos del nuevo documento médico.
* **Cons**: Puede interrumpir el hábito de carga de los médicos que ya usan etiquetas vigentes o generar discrepancias con borradores abiertos.
* **Reason for Rejection**: Rechazada por el autor: se eligió carga aditiva manteniendo activos ambos conjuntos, deduplicando por texto normalizado (activos e inactivos) y completando `grupo` en ítems existentes.

### Alternative D: Configurar la cascada Motivo → Diagnóstico → Conducta ítem por ítem sin categorías

* **Pros**: Control granular directo entre cada motivo, diagnóstico y conducta individual.
* **Cons**: Exige mantener una matriz combinatoria (~90 × ~60 × ~120) inviable de administrar desde Ajustes y frágil ante cambios de `label`.
* **Reason for Rejection**: Rechazada por el autor: se adoptó configuración por categoría/subclase (`grupo`), difiriendo overrides puntuales por ítem (`item.id`) a `## Future Improvements`.

### Alternative E: Exponer los cuadros clínicos futuros del PDF marcados como "En desarrollo" en esta fase

* **Pros**: Anticipa visualmente en Ajustes la estructura de fases futuras.
* **Cons**: Genera entradas no operativas en Nivel 1 y Nivel 3 antes de que exista código en `FormConsulta.tsx`.
* **Reason for Rejection**: Rechazada por el autor: Nivel 1 y Nivel 3 mostrarán únicamente los 16 cuadros clínicos ya implementados.

## Non-Functional Requirements

* **Seguridad y RBAC:** Niveles 1–4 requieren `isAdmin || can('ajustes', 'editar_config_hce')` en UI y `require_any_module_permission([("ajustes", "editar_config_hce")])` en backend (con la asimetría documentada de `edit-window`, que también acepta `ajustes:editar`). Nivel 5 (`HceEstudiosPacksAdminPanel`) permanece restringido a `isAdmin`.
* **Inmutabilidad legal (Ley 26.529):** Los cambios en Ajustes aplican únicamente a consultas nuevas o en borrador (`DRAFT`) al seleccionar/cambiar motivos. Las consultas `SIGNED` y `AMENDED` continúan renderizando su snapshot inmutable (`consulta.cuadros_activos` y cuadros con datos) sin alterar su hash SHA-256.
* **Rendimiento y concurrencia:** La carga de Ajustes obtiene catálogos, `ajustes_hce`, `ajustes_updated_at` y `edit_window_hours` en una única llamada `GET /api/oftalmo/config`. Todas las escrituras aplican bloqueo optimista mediante `expected_updated_at` (`409 Conflict`).
* **Rollout y rollback:** Despliegue en 3 pasos ordenados: (1) ejecutar seed aditivo (con `cuadros_default` materializado en motivos legacy y nuevos), (2) desplegar backend (retrocompatible con frontend actual), (3) desplegar frontend. En caso de rollback de frontend, el cliente anterior lee `cuadros_default` intactos e ignora `hce_ajustes_globales`.

## Future Improvements

* **Overrides de cascada por ítem (keyed por `item.id`)**: Permitir excepciones puntuales `motivo_id → grupos dx` y `dx_id → grupos conducta` usando identificadores estables `item.id` (nunca `label` mutable).
* **Nuevos cuadros clínicos del PDF**: Incorporar *Estudios para cirugía refractiva*, *Estudios para FACO*, *Estudios glaucoma* (curva de agua, gonioscopía, FO papila), *Plan cirugía refractiva* (con nomograma Moria) y *Análisis refractivo*, registrándolos en `CUADRO_CATALOG_BINDINGS` y en el *Orden Clínico Maestro*.
* **Mejoras operativas en `FormConsulta.tsx` y `TabPedidosEstudios.tsx`**: Orden de Tab y validación de eje en rojo en refracción/lentes anteriores, cálculo automático de cilindro/eje plano en Queratometría, botón binocular `AO` en Agudeza Visual, multi-diagnóstico/multi-conducta con cambio de modelo de datos, separación `OD/OI` en asesoramiento, y ajustes de pedidos (firma, análisis de sangre, HD Analyzer, reglas Galeno/Poder Judicial).
* **Análisis por IA y colaboración en tiempo real**: Botón *Análisis por IA* (ARGOS/ESCRS) para motivos de muestra de estudios y visión simultánea de solo lectura desde otra computadora.

## Detailed Implementation Plan

### Target Files to Create/Modify

#### 1. `backend/app/services/historia_oftalmo_service.py` (Modify)

* **Type / Scope**: Servicio Python (Supabase / configuración HCE).
* **Proposed Changes**:
  * Definir `HCE_AJUSTES_GLOBALES_CLAVES = {"hce_cuadros_base", "hce_motivo_categorias", "hce_cascada_clinica"}` y sus valores por defecto.
  * Extender `get_hce_config()` para consultar también las 3 claves y `edit_window_hours` en `hce_ajustes_globales`, devolviendo `{ "catalogos", "ajustes_hce", "ajustes_updated_at": Record<clave, str | null>, "edit_window_hours" }`.
  * Agregar `save_hce_ajuste_global(clave, valor, expected_updated_at=None, user_id=None)` retornando `{ "clave", "valor", "updated_at" }`, con validaciones estrictas por clave (permutación 16 `CuadroKey` con `motivo_observaciones` en índice 0, exclusión prohibida de `motivo_observaciones`, `isinstance(..., list)` en listas) y bloqueo optimista incluyendo primera escritura (`expected_updated_at is None` y fila existente → `ConflictError`).
  * Extender `save_hce_config()` para validar `herencia_modo` (permitiendo `None` en legacy) y `isinstance(..., list)` en `cuadros_extra` / `cuadros_excluir` cuando `clave == "motivos"`.

#### 2. `backend/app/main.py` (Modify)

* **Type / Scope**: Endpoint FastAPI.
* **Proposed Changes**:
  * Agregar `PUT /api/oftalmo/config/ajustes/{clave}` protegido con `require_any_module_permission([("ajustes", "editar_config_hce")])`.
  * Aceptar `{ "valor": dict, "expected_updated_at": str | null }`, retornar `{ "clave", "valor", "updated_at" }`, traduciendo `ValueError` → HTTP `400` y `ConflictError` → HTTP `409`.

#### 3. `backend/scripts/data_hce_catalogos_pdf.py` (Create)

* **Type / Scope**: Módulo Python de datos estáticos versionados.
* **Proposed Changes**:
  * Contener los catálogos extraídos del PDF (~90 `motivos` en 10 categorías, ~60 `diagnosticos_presuntivos` en 11 subclases, ~120 `conductas` en 16 subclases, `alineacion`, `valores`), los deltas iniciales de `hce_motivo_categorias` (incluyendo *Niños y estrabismo*, *Cirugía* y *Controles postoperatorios* con `es_postop: true`) y las reglas iniciales de `hce_cascada_clinica`.

#### 4. `backend/scripts/seed_hce_catalogos_pdf.py` (Create)

* **Type / Scope**: Script Python aditivo e idempotente (con `--dry-run` y resolución `sys.path` para `backend/`).
* **Proposed Changes**:
  * Usar el cliente Python de Supabase (`select` + `insert` si falta) para inicializar `hce_cuadros_base`, `hce_motivo_categorias` y `hce_cascada_clinica`.
  * Exponer función pura `merge_catalogo_items(clave, existing_items, pdf_items, ...)` que deduplica por texto normalizado contra **todos** los ítems (activos e inactivos), usa IDs determinísticos sin colisiones (`seed_<clave>_<slug>_<hash4>`), materializa `cuadros_default` en motivos legacy (sumando `conducta`, `lentes_anteriores`/`examen_sensoriomotor` y `datos_cirugia_postop` cuando correspondía por reglas fijas) y puebla `cuadros_default` fallback en los motivos nuevos.

#### 5. `backend/tests/test_hce_config_jerarquico.py` (Create)

* **Type / Scope**: Tests unitarios (`pytest`, con `supabase` mockeado/monkeypatched).
* **Proposed Changes**:
  * Cubrir `get_hce_config()` con y sin filas en `hce_ajustes_globales`.
  * Cubrir `save_hce_ajuste_global()`: allowlist, permutación de 16 claves, `motivo_observaciones` en índice 0, prohibición en `cuadros_excluir`, rechazo de strings en lugar de `list`, primera escritura concurrente (`expected_updated_at=None` → `409`) y conflicto por timestamp.
  * Cubrir test negativo RBAC (`403` sin `ajustes:editar_config_hce`).
  * Cubrir `save_hce_config("motivos", ...)` y la idempotencia / materialización legacy de `merge_catalogo_items()`.

#### 6. `frontend/src/components/historia-clinica/types.ts` (Modify)

* **Type / Scope**: Tipos TypeScript compartidos.
* **Proposed Changes**:
  * Agregar `HceHerenciaModo = 'inherit' | 'extend' | 'custom'`, `HceAjusteClave = 'hce_cuadros_base' | 'hce_motivo_categorias' | 'hce_cascada_clinica'`.
  * Agregar campos opcionales `herencia_modo?: HceHerenciaModo`, `cuadros_extra?: CuadroKey[]` y `cuadros_excluir?: CuadroKey[]` a `HceCatalogoItem`.
  * Agregar interfaces `HceCuadrosBaseConfig`, `HceMotivoCategoriaDelta`, `HceMotivoCategoriasConfig`, `HceCascadaClinicaConfig`, `HceAjustesGlobales` y `HceAjustesUpdatedAtMap`.

#### 7. `frontend/src/components/historia-clinica/catalogos.ts` (Modify)

* **Type / Scope**: Constantes y registro declarativo de catálogos.
* **Proposed Changes**:
  * Agregar `DEFAULT_HCE_AJUSTES_GLOBALES` y el mapeo completo `CUADRO_CATALOG_BINDINGS` (16 `CuadroKey` + `cabecera_paciente`).
  * Marcar como deprecado / eliminar el uso de `MOTIVOS_REFRACTIVOS_SENSORIOMOTOR` una vez retirado de `FormConsulta.tsx`.

#### 8. `frontend/src/components/historia-clinica/hceResolver.ts` (Create)

* **Type / Scope**: Módulo TypeScript puro (sin dependencias de React ni red).
* **Proposed Changes**:
  * Implementar `normalizeLabel`, `resolveCuadrosForMotivo`, `resolveCuadrosForMotivos`, `resolveSugerenciasDx` y `resolveSugerenciasConducta` siguiendo las invariantes descritas en Technical Plan (`orden_maestro` universal, `motivo_observaciones` en índice 0, fallback `[]` → `{ cuadros: ['motivo_observaciones'], esPostop: false }`, y fallback `'postop'` para legacy sin `herencia_modo`).

#### 9. `frontend/src/components/settings/CuadroPreviewCard.tsx` (Create)

* **Type / Scope**: Componente React presentacional de solo lectura.
* **Proposed Changes**:
  * Reutilizar `AgudezaVisualCard` con `disabled` y `onChange={() => {}}` para `agudeza_visual`.
  * Renderizar de forma genérica (data-driven sobre `CUADRO_CATALOG_BINDINGS`) los otros 15 cuadros y `cabecera_paciente`, con campos editables en teal (`onSelectCatalog(clave)`) y controles fijos con badge `Fijo en código`.

#### 10. `frontend/src/components/settings/hce/Nivel1PlantillaBasePanel.tsx` (Create)

* **Type / Scope**: Subcomponente Nivel 1.
* **Proposed Changes**: Editor de ventana de edición (0–72 h), *Orden Clínico Maestro* (16 cuadros, `motivo_observaciones` fijo arriba) y toggles de *Cuadros Básicos*.

#### 11. `frontend/src/components/settings/hce/Nivel2MotivosHerenciaPanel.tsx` (Create)

* **Type / Scope**: Subcomponente Nivel 2.
* **Proposed Changes**: Lista agrupada por categoría, editor de deltas de categoría (`cuadros_extra`, `cuadros_excluir`, `es_postop`), selector de herencia por motivo (`inherit | extend | custom`) y tira visual de resultado efectivo con chips `Base` / `+Categoría` / `+Motivo`.

#### 12. `frontend/src/components/settings/hce/Nivel3CuadrosPreviewPanel.tsx` (Create)

* **Type / Scope**: Subcomponente Nivel 3.
* **Proposed Changes**: Sidebar dividido en *Cabecera del Paciente* (`antOc`, `antGr`, `medic`) y *16 Cuadros de Evolución*, vista dividida con `CuadroPreviewCard` y editor de ítems (`grupo`, `alerta`, `activo`, orden).

#### 13. `frontend/src/components/settings/hce/Nivel4CascadaClinicaPanel.tsx` (Create)

* **Type / Scope**: Subcomponente Nivel 4.
* **Proposed Changes**: Editor en dos pasos (`Categoría de Motivo → Subclases de Diagnóstico` y `Subclase de Diagnóstico → Subclases de Conducta`).

#### 14. `frontend/src/components/settings/HceConfigSettingsCard.tsx` (Modify)

* **Type / Scope**: Shell delgado de Ajustes de HCE.
* **Proposed Changes**:
  * Carga unificada desde `GET /api/oftalmo/config`, navegación de 5 niveles (Nivel 5 restringido a `isAdmin`), `dirtyKeys` (`'edit_window' | HceClaveCatalogo | HceAjusteClave`), listener `beforeunload`, confirmación al cambiar de nivel con cambios pendientes y manejo de HTTP `409` recargando solo la clave en conflicto.
  * Eliminar etiqueta `(12)` y código sin uso de `claveActiva === 'packs_estudios'`.

#### 15. `frontend/src/components/ModalHistoriaClinica.tsx` (Modify)

* **Type / Scope**: Contenedor principal de Historia Clínica.
* **Proposed Changes**: Guardar `ajustesHce` desde `GET /api/oftalmo/config` (fallback `DEFAULT_HCE_AJUSTES_GLOBALES`), reenviarlo a `TabEvolucion`, y usar `resolveCuadrosForMotivos()` en `handleNuevaConsulta`.

#### 16. `frontend/src/components/historia-clinica/tabs/TabEvolucion.tsx` (Modify)

* **Type / Scope**: Pestaña Evolución.
* **Proposed Changes**: Recibir y reenviar `ajustesHce?: HceAjustesGlobales` hacia `FormConsulta`.

#### 17. `frontend/src/components/historia-clinica/tabs/FormConsulta.tsx` (Modify)

* **Type / Scope**: Formulario de consulta oftalmológica.
* **Proposed Changes**:
  * Agregar `ajustesHce?: HceAjustesGlobales` a `FormConsultaProps` y destructuring.
  * Delegar `handleMotivosChange` en `resolveCuadrosForMotivos()`, preservando `mergeCuadrosPreservingOrder(..., cuadrosConDatosNoVacios(consulta))` (L288) y auto-fill `datos_postop` desde `cirugiasCompletadas` (L295–309).
  * Reemplazar `includes('postop')` en L289, L959 y L973 por `esPostop` estructural.
  * Conectar `cat_od`/`cat_oi` (L1755–1776) a `hceConfig?.catarata?.items` filtrando `activo !== false`, preservando `'Transparente'` (preset *Normal* L663–664) y agregando `disabled={isReadOnly}`.
  * Pasar `suggestedGroups` a `ComboBuscable` en `dx_presuntivo`, `plan_cx` (L2112 y L2129) y `plan_cx2` (L2144).

#### 18. `frontend/src/components/historia-clinica/ComboBuscable.tsx` (Modify)

* **Type / Scope**: Dropdown buscable reutilizable.
* **Proposed Changes**: Agregar `suggestedGroups?: string[]`, reutilizar `normalizeLabel()` de `hceResolver.ts` (eliminando `deacc()`) y particionar la lista filtrada en `★ Sugeridos` y `Todas las opciones` sin duplicados y con índice único de teclado.

### Verification Plan

* **Unit Tests (Backend)**:
  * `pytest backend/tests/test_hce_config_jerarquico.py backend/tests/test_hce_grace_and_geclisa.py backend/tests/test_flujos_clinicos_criticos.py -v`
* **Unit Tests (Frontend resolver)**:
  * Ejecutar pruebas unitarias de `hceResolver.ts` cubriendo herencia, orden universal, `[]`, motivos desconocidos/inactivos, fallback `'postop'` legacy y cascada con diagnóstico en texto libre.
* **Typecheck y Build (Frontend)**:
  * `npx tsc --noEmit` en `frontend/`
  * `npm run build` en `frontend/`
* **Seed Dry-Run e Idempotencia**:
  * `python backend/scripts/seed_hce_catalogos_pdf.py --dry-run`
  * Ejecutar dos veces en entorno de prueba/staging verificando cero duplicados, preservación de inactivos y materialización de `cuadros_default`.
* **Verificación Manual E2E (CUJ 1–5)**:
  * Nivel 1: modificar *Cuadros Básicos* y *Orden Clínico Maestro*; verificar propagación y preservación de `SIGNED`.
  * Nivel 2: configurar delta en *Niños y estrabismo* y validar chips `Base` / `+Categoría` / `+Motivo`.
  * Nivel 3: editar `catarata`, confirmar vista previa y `FormConsulta`, probar alerta `dirtyKeys`/`beforeunload` y conflicto `409` selectivo.
  * Nivel 4: elegir 2 motivos en `FormConsulta`, comprobar orden maestro y `★ Sugeridos` en Diagnóstico y Conducta (incluida degradación con diagnóstico libre).
  * Nivel 5: validar acceso `isAdmin` vs. usuario con solo `editar_config_hce`.

--------------------------------------------------------------------------------

*Drafted with EGM*
