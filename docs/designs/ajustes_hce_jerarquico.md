# Rediseño Jerárquico de Ajustes de Historia Clínica Oftalmológica (HCE)

* **Author:** malko
* **Date:** 2026-12-26

## Overview

Hoy la configuración de Historia Clínica Oftalmológica en Ajustes (`HceConfigSettingsCard.tsx`) divide la pantalla en tres pestañas desconectadas (*Listas Desplegables*, *Cuadros por Motivo de Consulta* y *Estudios y Packs por Prestador*). Cada motivo guarda su propia lista plana de cuadros (`cuadros_default`), no existe una vista previa de qué campos tiene cada cuadro ni qué listas alimentan cada sección, y `FormConsulta.tsx` mantiene reglas ocultas en código (`MOTIVOS_REFRACTIVOS_SENSORIOMOTOR`, forzado de `conducta`, detección de postop por substring `'postop'` y catálogo `CATARATA` hardcodeado).

Con los nuevos catálogos entregados por el equipo médico (~90 motivos en 10 categorías, ~60 diagnósticos en 11 subclases, ~120 conductas en 15+ subclases, alineación ocular y valores de asesoría), el esquema plano actual se vuelve difícil de mantener y no permite ver cómo impacta cada ajuste en la consulta.

Esta iniciativa rediseña Ajustes de HCE en **5 niveles jerárquicos explícitos** donde Ajustes pasa a ser la única fuente de verdad para la visibilidad y orden de los 16 cuadros existentes, incorpora una vista previa visual de solo lectura por cuadro vinculada a sus catálogos, agrega herencia de cuadros (*Base → Categoría → Motivo*) y habilita una cascada de sugerencias clínicas (*Motivo → Diagnósticos sugeridos → Conductas sugeridas*).

## Analysis

### Objeciones principales y riesgos detectados en la revisión

1. **Incompatibilidad de esquema en `hce_config_catalogos`:** `HistoriaOftalmoService.save_hce_config()` exige una lista de ítems con `label` no vacío, valida contra una lista fija `HCE_CONFIG_CLAVES` y aplica baja lógica (`activo: False`) a cualquier `id` ausente. Guardar reglas globales (cuadros básicos, reglas por categoría, cascada clínica) en `hce_config_catalogos` rompería esas validaciones.
   - **Solución:** Reutilizar la tabla `hce_ajustes_globales` (`clave TEXT PK, valor JSONB, updated_at, updated_by`), que ya existe en Supabase para `edit_window_hours`, agregando optimistic locking (`expected_updated_at`). `hce_config_catalogos` permanece intacta y 100% retrocompatible.
2. **Riesgo de regresión al eliminar reglas fijas en `FormConsulta.tsx`:** Hoy `FormConsulta.tsx` agrega `lentes_anteriores` y `examen_sensoriomotor` para 7 motivos hardcodeados y fuerza `conducta` en todos los motivos. Si se borra ese código antes de sembrar las reglas equivalentes en base de datos, las consultas de refractiva, pediatría o estrabismo perderían cuadros.
   - **Solución:** Ejecutar la migración/seed aditivo antes o junto al cambio y hacer que el resolver trate ítems legacy sin `herencia_modo` como `custom` (respetando su `cuadros_default` existente, o heredando la base si estuviera vacío).
3. **Preview en vivo vs. acoplamiento de `FormConsulta.tsx`:** De los 16 cuadros clínicos, 15 están escritos inline dentro de `FormConsulta.tsx` (2.297 líneas) acoplados al estado de la consulta y a llamadas HTTP (ej. `TabNotasInternas`). Refactorizar los 15 bloques para importarlos en Ajustes pondría en riesgo el flujo clínico diario.
   - **Solución (Transformación IFR):** Construir un `CuadroPreviewCard` liviano y puramente presentacional guiado por un registro `CUADRO_CATALOG_BINDINGS`, que reutiliza `AgudezaVisualCard` en modo deshabilitado y muestra chips/desplegables de solo lectura alimentados en vivo por `configMap`. Los campos conectados a catálogos editables se resaltan (hacer clic enfoca ese catálogo a la derecha) y los campos fijos de código se muestran con una etiqueta `Fijo en código`.
4. **Orden ambiguo al extender cuadros o combinar múltiples motivos:** Si un motivo usa *Extender base + `datos_cirugia_postop`*, agregarlo al final colocaría los datos de cirugía después de Fondo de Ojo y Conducta. Lo mismo ocurre al seleccionar 2 o 3 motivos en una misma consulta.
   - **Solución (Transformación IFR):** Definir un **Orden Clínico Maestro** único de los 16 cuadros en Nivel 1. Tanto el modo *Heredar* como *Extender* y la unión multi-motivo ordenan los cuadros automáticamente según el Orden Maestro (solo el modo *Personalizado* permite un orden manual propio).
5. **Cuadros sin catálogos editables y catálogos de cabecera huérfanos:** Solo 7 de los 16 cuadros consumen catálogos de `hce_config_catalogos`; los otros 9 tienen controles fijos en código. Además, `antOc`, `antGr` y `medic` pertenecen a la cabecera del paciente y no a los 16 cuadros de evolución.
   - **Solución:** Dividir el menú lateral de Nivel 3 en dos grupos claros: *Cabecera del Paciente (Antecedentes)* (`antOc`, `antGr`, `medic`) y *16 Cuadros de Evolución*, indicando explícitamente cuando un cuadro no posee listas editables.
6. **Bug existente en `biomicroscopia` (`catarata`) y fragilidad en detección postop:**
   - `FormConsulta.tsx` usa la constante fija `CATARATA` ignorando `hceConfig.catarata`. Se corrige ese enlace puntual para que la vista previa y la edición de `catarata` en Nivel 3 reflejen el comportamiento real.
   - `FormConsulta.tsx` detecta consultas postop buscando `includes('postop')` en el texto del motivo. Se migra a detección estructural (si los cuadros resueltos incluyen `datos_cirugia_postop` o la categoría tiene `es_postop: true`), manteniendo el fallback por texto para motivos legacy.
7. **Pérdida silenciosa de ediciones entre niveles y frontera RBAC en Nivel 5:**
   - En la pantalla actual, "Guardar Cambios" guarda solo la pestaña activa; cambiar de nivel sin guardar deja ediciones huérfanas. Se agrega tracking de `dirtyKeys` con indicador visual y aviso/guardado controlado por nivel.
   - Nivel 5 (`HceEstudiosPacksAdminPanel`) requiere `isAdmin` estricto en backend, mientras Niveles 1–4 usan `isAdmin || can('ajustes', 'editar_config_hce')`. Se mantiene Nivel 5 visible/editable solo bajo `isAdmin`.

### Arquitectura jerárquica propuesta (5 niveles)

1. **Nivel 1 — Reglas Globales y Plantilla Base (`Cuadros Básicos`):**
   - Ventana de edición tras cierre de evolución (0–72 horas).
   - **Orden Clínico Maestro** de los 16 cuadros + selector de cuáles conforman los **Cuadros Básicos** (por defecto: AV, Refracción, ARM/cicloplejía, Queratometría, PIO y paquimetría, BMC, FO, Conducta).
2. **Nivel 2 — Motivos de Consulta (por Categoría) y Herencia de Cuadros:**
   - Vista agrupada por las 10 categorías del PDF.
   - Configuración de herencia en dos escalones (**Categoría** y **Motivo puntual**) con 3 modos:
     - *Heredar* (usa Cuadros Básicos o la regla de su categoría).
     - *Extender* (Base + cuadros extra / exclusiones opcionales, ordenados automáticamente por Orden Maestro).
     - *Personalizado* (lista explícita de cuadros con orden propio).
   - Tira visual siempre visible del **Resultado efectivo** con chips de procedencia (`Base`, `+Categoría`, `+Motivo`).
3. **Nivel 3 — Cuadros Clínicos (16 existentes) y Cabecera con Vista Previa:**
   - Lista lateral separada en *Cabecera del Paciente* (`antOc`, `antGr`, `medic`) y los *16 Cuadros de Consulta*.
   - Vista dividida: **Preview de solo lectura** a la izquierda (alimentado en vivo por `configMap`, resaltando campos editables vs. `Fijo en código`) y **Editor de catálogos vinculados** a la derecha (soporte de `grupo`/subclase, `alerta`, `activo` y orden).
4. **Nivel 4 — Cascada de Sugerencias Clínicas (`Motivo → Diagnósticos → Conductas`):**
   - Reglas configurables por categoría/subclase (`Categoría de Motivo → Subclases de Diagnóstico` y `Subclase de Diagnóstico → Subclases de Conducta`), con acordeón opcional para excepciones puntuales por ítem.
   - En `FormConsulta.tsx`, `ComboBuscable` muestra primero una sección `★ Sugeridos` seguida del catálogo completo (nunca oculta opciones). Si el diagnóstico es texto libre o está vacío, degrada limpiamente al listado estándar o sugerencias de la categoría del motivo.
5. **Nivel 5 — Estudios y Packs por Prestador:**
   - Integración de `HceEstudiosPacksAdminPanel` existente (restringido a `isAdmin`).

## Goals vs. Non-Goals

* **In-Scope Goals:**
  - Rediseñar `HceConfigSettingsCard.tsx` con navegación jerárquica de 5 niveles y tracking de cambios sin guardar (`dirtyKeys`).
  - Persistir `hce_cuadros_base`, `hce_motivo_categorias` y `hce_cascada_clinica` en `hce_ajustes_globales` con optimistic locking y exponerlos en `GET /api/oftalmo/config`.
  - Implementar la función pura compartida `resolveCuadrosForMotivos()` y reemplazar las reglas hardcodeadas en `FormConsulta.tsx` (`MOTIVOS_REFRACTIVOS_SENSORIOMOTOR`, `conducta` forzada, detección `includes('postop')`).
  - Conectar `hceConfig.catarata` al selector de catarata en `FormConsulta.tsx`.
  - Agregar vista previa de solo lectura para los 16 cuadros existentes y cabecera de antecedentes, vinculada a sus catálogos editables.
  - Agregar soporte de sección `★ Sugeridos` en `ComboBuscable.tsx` para Diagnóstico Presuntivo y Conducta Propuesta.
  - Seed idempotente y aditivo de los catálogos del PDF (motivos en 10 categorías, diagnósticos en 11 subclases, conductas en 15+ subclases, alineación ocular y valores de asesoría) manteniendo activos los ítems existentes en producción.
* **Out-of-Scope Non-Goals:**
  - Crear los nuevos cuadros clínicos del PDF (*Estudios cx refractiva*, *Estudios FACO*, *Estudios glaucoma*, *Plan cirugía refractiva*, *Gonioscopía*, *Análisis refractivo*).
  - Restricciones por rol ("solo socios") sobre motivos o cuadros.
  - Edición interactiva o creación de campos nuevos dentro de la vista previa (los campos internos de cada cuadro permanecen fijos en código).
  - Cambios operativos de `FormConsulta.tsx` (orden de Tab, validación de eje en rojo, cálculo automático de Queratometría, botón AO binocular en AV, multi-diagnóstico/multi-conducta si requiere cambio de modelo de datos, separar OD/OI en asesoramiento).
  - Cambios en `TabPedidosEstudios.tsx` (firma, análisis de sangre, HD Analyzer, reglas Galeno/Poder Judicial), botón *Análisis por IA* (ARGOS/ESCRS) y visión simultánea en tiempo real desde otra PC.

## Alternatives Weighed

* **Guardar las reglas de herencia y cascada dentro de `hce_config_catalogos`:** Rechazada porque `save_hce_config` valida estrictamente arrays de ítems con `label` y aplica baja lógica por `id`. Usar `hce_ajustes_globales` (ya existente) evita romper la API y mantiene la retrocompatibilidad.
* **Refactorizar los 15 cuadros inline de `FormConsulta.tsx` para reutilizarlos como vista previa en Ajustes:** Rechazada en esta fase por el alto riesgo de regresión sobre el formulario clínico principal y sus efectos secundarios (fetches de notas internas, estado de evolución previa). Un `CuadroPreviewCard` declarativo de solo lectura cumple el objetivo sin tocar el flujo clínico.
* **Reemplazar o desactivar automáticamente los ítems actuales de producción al importar el PDF:** Rechazada por el autor; se eligió carga aditiva manteniendo ambos activos y deduplicando por texto normalizado (sin tildes, minúsculas) para no interrumpir a los médicos habituados a etiquetas existentes.
* **Configurar sugerencias Motivo → Diagnóstico → Conducta ítem por ítem sin categorías:** Rechazada por el costo de mantenimiento (~90 × ~60 × ~120 combinaciones). Se optó por reglas a nivel de categoría/subclase (`grupo`) con excepciones opcionales por ítem.
* **Incluir los cuadros clínicos futuros marcados como "En desarrollo" desde ahora:** Rechazada por el autor; Nivel 3 y Nivel 1 mostrarán únicamente los 16 cuadros existentes, dejando el registro extensible para fases siguientes.

## Key Decisions & Staging for Next Steps

* **Única fuente de verdad:** Ajustes gobierna qué cuadros se abren y en qué orden; se eliminan `MOTIVOS_REFRACTIVOS_SENSORIOMOTOR` y el forzado de `conducta` en `FormConsulta.tsx`.
* **Inmutabilidad legal preservada:** Las consultas `SIGNED` / `AMENDED` siguen renderizando su snapshot inmutable (`consulta.cuadros_activos` + cuadros con datos) sin verse alteradas por cambios futuros en Ajustes.
* **Retrocompatibilidad de motivos legacy:** Cualquier motivo existente sin `herencia_modo` conserva su `cuadros_default` actual (`custom`) hasta que un administrador lo pase a *Heredar* o *Extender*.
* **Decisiones confirmadas por el autor para `/egm-draft`:**
  1. **Orden Clínico Maestro** en Nivel 1 confirmado: auto-ordena los modos *Heredar*, *Extender* y selección multi-motivo; el orden manual queda reservado únicamente para motivos *Personalizados*.
  2. **Preview declarativo de solo lectura** en Nivel 3 confirmado: usa `CuadroPreviewCard` alimentado en vivo por `configMap`, resaltando campos configurables vs. `Fijo en código`, sin refactorizar los 15 bloques inline de `FormConsulta.tsx`.
  3. **Carga aditiva sin duplicados** confirmada: el seed del PDF hace upsert por texto normalizado (sin tildes, minúsculas); si un ítem ya existe en producción, solo se le asigna su categoría (`grupo`) sin duplicarlo ni desactivarlo.
