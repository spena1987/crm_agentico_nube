# Rediseño HCE Oftalmológica (Observaciones de Uso Real — Fase 1 y Fase 2)

*   **Author:** malko
*   **Status:** Proposed
*   **Date:** 2026-12-13

--------------------------------------------------------------------------------

## Overview

Este documento define el diseño técnico en dos fases para incorporar las observaciones de uso real sobre la Historia Clínica Oftalmológica (HCE):
- **Fase 1 (Evolución Clínica, Ventana Editable y Geclisa):** ventana configurable de edición post-cierre (24 hs por defecto), cierre e inyección unificados en Geclisa, corrección de escritura libre en BMC y Fondo de Ojo, rediseño de Agudeza Visual, simplificación del encabezado y antecedentes, reordenamiento de Refracción/ARM/Cicloplejia/Lentes Anteriores, Notas Internas embebidas en Conducta e inyección abreviada en Geclisa.
- **Fase 2 (Resumen Clínico, Impresión A5 y Pestañas Superiores):** vista consolidada *Resumen HC* en *Ver en el tiempo*, previsualización editable de impresión en A5 horizontal, previsualización inline de Estudios, mejoras en Recetas de Anteojos e Indicaciones por médico, y pedidos individuales de estudios con los 8 packs quirúrgicos.

## Glosario Rápido

*   **Geclisa:** Sistema externo de gestión clínica y facturación donde se inyecta texto libre de evolución médica (`hcId` es el identificador de evolución devuelto por Geclisa; `geclisa_pre_id` y `geclisa_me_id` son los identificadores del prestador/médico en Geclisa).
*   **Abreviaturas clínicas:** `AV` (Agudeza Visual), `SC` (Sin Corrección), `CC` (Con Corrección), `CSC` / `AVCSC` (Con Su Corrección), `Estenop.` (Agujero Estenopeico), `NM` (No Mejora), `CD` (Cuenta Dedos), `MM` (Movimiento de Manos), `PL c/p` / `PL s/p` (Percepción Luminosa con/sin proyección), `NPL` (No Percibe Luz), `EE` (Esférico Equivalente), `ARM` (Autorrefractometría), `K` (Queratometría), `PIO` (Presión Intraocular), `BMC` (Biomicroscopía), `FO` (Fondo de Ojo), `OD`/`OI`/`AO` (Ojo Derecho / Ojo Izquierdo / Ambos Ojos), `CVC` (Campo Visual Computarizado), `OCT` (Tomografía de Coherencia Óptica), `ICL` (Lente Fáquico Intraocular), `DR` (Desprendimiento de Retina).
*   **Adendas foliadas:** Registros anexos inmutables (Art. 15, Ley 26.529 de Derechos del Paciente) para corregir o ampliar una evolución clínica luego de vencido su plazo de edición.

## The Problem

1. **Bloqueo rígido inmediato tras firmar:** hoy la evolución firmada queda bloqueada al instante en base de datos y frontend, impidiendo que el médico complete o corrija datos durante la misma jornada (por ejemplo, tras resultados de estudios o dilatación). Además, el botón de firma e inyección en Geclisa aparecen separados y confunden el flujo.
2. **Fallas operativas en carga e integración:**
   *   **BMC y Fondo de Ojo en modo `AO`:** al escribir texto libre, dos actualizaciones sincrónicas consecutivas sobrescriben el campo y pierden lo tipeado.
   *   **Prestador `S/D` en Geclisa:** la sincronización lee IDs del payload JWT en lugar de consultar el perfil del profesional en base de datos.
   *   **Carga rápida y popovers:** el menú de *Agregar cuadro clínico* no se cierra al hacer clic fuera, y la carga de Agudeza Visual exige tipeo manual sin lista desplegable ni modificadores (`±`, `amb`, `dif`).
3. **Distribución y densidad en pantalla HD (`1366×768`):** el encabezado fijo repite el sexo, muestra teléfono e incluye alergias siempre desplegadas; `Evaluado por` exige carga manual; *Notas Internas* queda oculto en una pestaña separada; y *Control de rutina* no incluye por defecto ARM (sin ciclo), Queratometrías, Diagnóstico y Conducta.
4. **Impresión y pestañas superiores incompletas para la operatoria diaria:** falta una vista consolidada de toda la historia clínica, la impresión actual usa A4 vertical con bloque legal SHA-256 no editable, y los pedidos de estudios en pantalla envían un paquete único en lugar de generar pedidos individuales con los 8 packs quirúrgicos y la importación automática de refracción manifiesta para CVC en glaucoma.

## Goals

*   **Fase 1 — Ventana de edición configurable y cierre unificado:** configurar en `/ajustes` la ventana de gracia (24 hs por defecto, acotada entre `0` y `72` horas) durante la cual una consulta cerrada sigue siendo editable y re-sincronizable mediante **Actualizar evolución e inyección en Geclisa**, manteniendo auditoría de cambios y bloqueo definitivo al vencer el plazo.
*   **Fase 1 — Corrección de escritura e inyección Geclisa:** corregir el bug de escritura libre en BMC/FO (`AO`) mediante actualizaciones funcionales atómicas, resolver el prestador real desde el perfil de usuario (con soporte `Colaborador (Titular)`), omitir `EE` y encabezados redundantes en Geclisa y usar abreviaturas clínicas estándar (`AV, SC, CC, CSC, OD, OI, AO, BMC, PIO, FO`).
*   **Fase 1 — Ergonomía de Evolución y Agudeza Visual:** implementar Agudeza Visual con desplegable navegable por teclado (`ArrowUp`/`ArrowDown`/`Enter`), `NM`, modificador `±` (`-2, -1, sin, +1, +2`) + marca naranja `amb`/`dif` por ojo, Cerca en `AO` con botón `separar OD / OI`; simplificar encabezado fijo/consulta; embeber *Notas Internas* a la derecha de *Conducta* (eliminando la pestaña superior redundante); y ajustar el layout de Refracción, Lentes Anteriores (`antigüedad`), ARM | Cicloplejia (con `Tab` secuencial) y Sensoriomotor.
*   **Fase 2 — Resumen clínico e Impresión editable A5 horizontal:** agregar vista *Resumen de Historia Clínica* y renombrar *Conductas* → *Diagnóstico y conducta* en *Ver en el tiempo*; ofrecer impresión editable en pantalla en hoja A5 horizontal (3 modos: Resumen HC, Última consulta, Resumen para autorizar OCT) con logo Centrovisión y sin pie legal SHA-256.
*   **Fase 2 — Pestañas superiores y Packs de Cirugías:** agregar previsualización inline y alta colapsada bajo `+` en *Estudios*; mejorar *Recetas de Anteojos* (copiar receta anterior, columnas comparativas, diagnóstico automático, A5 horizontal + `medir centros`); personalizar plantillas de *Indicaciones* por médico con importación desde evolución; y generar 1 pedido individual por cada estudio en *Pedidos de Estudios*, incorporando los 8 packs quirúrgicos (7 fijos + `Estrabismo` editable desde `/ajustes`, con CVC auto-completado en Glaucoma) y catálogos editables para Alineación y Estereopsis.

## Non-Goals

*   **Lista de pacientes en espera de un diagnóstico:** postergada explícitamente para una etapa posterior.
*   **Edición persistente desde la vista previa de impresión:** los ajustes de texto antes de imprimir son efímeros en pantalla y no modifican los registros clínicos guardados ni su firma SHA-256.
*   **Eliminación de trazabilidad legal:** la ventana de 24 hs no elimina la auditoría ni las adendas; transcurrido el plazo configurado, la consulta queda inmutable y solo admite adendas foliadas.

## Open Questions

*   Confirmar en `/ajustes` los ítems iniciales deseados para `Alineación`, `Estereopsis` y el pack `Estrabismo` (pueden iniciar vacíos `[]` o con un set base editable sin despliegue de código).

## Critical User Journeys (CUJs)

### CUJ 1: Evolución de Control de Rutina, Cierre y Edición dentro de 24 hs (Fase 1)

*   **Given**: Un médico logueado en el sistema (asociado o colaborador) abre la HCE de un paciente y presiona `+ Nueva Evolución` seleccionando `Control de rutina`.
*   **When**: Carga Agudeza Visual desde el desplegable con teclado (`±` y `amb`/`dif` si aplica), completa Refracción Subjetiva, ARM (sin ciclo), Queratometrías, BMC/FO en texto libre, Diagnóstico, Conducta (*Asesoramiento quirúrgico*) y Notas Internas al costado, y presiona `Firmar, Cerrar e Inyectar en Geclisa`. Dos horas más tarde, reabre la consulta y presiona `Actualizar evolución e inyección en Geclisa`.
*   **Then**: La consulta se cierra con `grace_until = signed_at + 24h`, inyecta en Geclisa con el prestador real (`Colaborador (Titular)` si aplica) y texto abreviado sin `EE` ni cabecera redundante; durante esas 24 hs permite editar y re-inyectar dejando log en auditoría y recalculando `signature_sha256`; pasadas las 24 hs queda bloqueada en BD y UI, admitiendo solo adendas.

### CUJ 2: Evaluación Quirúrgica Refractiva / Catarata y Pedidos por Pack (Fases 1 y 2)

*   **Given**: El médico selecciona un motivo quirúrgico o sensoriomotor (`Quiere liberarse de los lentes`, `Quiere operarse de cataratas`, `Control de queratocono`, `Quiere operarse de queratocono`, `Control pediátrico`, `Desviación ocular / estrabismo`, `Segunda opinión`, o `Control de glaucoma`).
*   **When**: Revisa `Lentes Anteriores` debajo de Refracción Subjetiva (con `Traer refracción previa` y `antigüedad`), tabula primero todo `ARM` y luego `Cicloplejia`, registra `Alineación y Sensoriomotor` con desplegables y observaciones, y pasa a `Pedidos de Estudios` eligiendo el pack correspondiente (ej. `Catarata` o `Glaucoma`).
*   **Then**: Cada estudio del pack se guarda e imprime como un pedido individual con diagnóstico y encabezado Centrovisión; en el pack `Glaucoma`, el pedido de CVC importa automáticamente la última refracción manifiesta del paciente junto con su fecha.

### CUJ 3: Resumen Clínico e Impresión Editable A5 Horizontal (Fase 2)

*   **Given**: El médico necesita entregar una autorización de OCT o un resumen de historia clínica al paciente.
*   **When**: Consulta el resumen completo en *Ver en el tiempo* o abre *Imprimir* → elige `Resumen para autorizar OCT` (o `Última consulta` / `Resumen de historia clínica`), ajusta el texto o las secciones en la vista previa editable y manda a imprimir.
*   **Then**: Se imprime en hoja A5 horizontal con logo Centrovisión, datos filiatorios requeridos y sin pie legal SHA-256, sin alterar lo guardado en la base de datos.

--------------------------------------------------------------------------------

## Technical Plan (Architecture)

### 1. Modelo de Datos, Ventana de Gracia (24 hs) y Contrato Geclisa (Fase 1)

1. **Ventana configurable `edit_window_hours` y sello `grace_until`:**
   *   La duración de la ventana editable (`edit_window_hours`, entero entre `0` y `72`, default `24`) se persiste como configuración global escalar separada de las listas de catálogos, editable únicamente por administradores en `/ajustes`.
   *   Al cerrar/firmar una consulta, el backend fija `estado_legal = 'SIGNED'`, `signed_at = now()` y `grace_until = signed_at + edit_window_hours` (`0` horas deja `grace_until = signed_at`, bloqueando inmediatamente).
   *   **Protección en base de datos:** el trigger de inmutabilidad permite `UPDATE` de campos clínicos únicamente cuando la consulta está en `DRAFT` o cuando está en `SIGNED` y `now() < grace_until`. Durante `UPDATE` en gracia, el trigger exige invariancia (`IS NOT DISTINCT FROM`) sobre `paciente_id`, `historia_id`, `signed_at`, `grace_until`, `profesional_user_id` y `estado_legal`, permitiendo actualizar únicamente campos clínicos y `signature_sha256` / `signature_version`. Bloquea siempre `DELETE` sobre `SIGNED`/`AMENDED`.
   *   **Excepción para reintentos de Geclisa:** las columnas de estado de sincronización externa (`geclisa_hc_id`, `geclisa_sync_status`, `sincronizado_geclisa_at`) quedan exentas del bloqueo del trigger post-gracia para que `Reintentar Geclisa` pueda completar la inyección aun después de las 24 hs sin relajar la inmutabilidad clínica.
   *   **Autorización, concurrencia y vencimiento en edición:** solo el autor de la consulta o su médico titular asignado (o un administrador) puede editar dentro de `grace_until`. Las escrituras validan concurrencia optimista (`expected_updated_at`) y registran `UPDATE_GRACE` con diff antes/después en auditoría, recalculando `signature_sha256` con `signature_version = 2` (que incluye `av.*.amb/dif`, `lentes_anteriores.antiguedad` y `examen_sensoriomotor.observaciones`, manteniendo compatibilidad de lectura con `signature_version = 1`). Si `grace_until` expira mientras el médico edita en pantalla, la UI conserva el borrador local y ofrece guardarlo como adenda.
   *   La regla de "1 único borrador abierto por paciente" filtra exclusivamente `estado_legal = 'DRAFT'`, para que una evolución cerrada dentro de su ventana de gracia no bloquee nuevas consultas posteriores.

2. **Desacoplamiento firma local vs. Geclisa y atribución `Colaborador (Titular)`:**
   *   El cierre local en PostgreSQL se confirma primero; luego se invoca la sincronización con Geclisa enviando el `hcId` existente cuando corresponda actualizar una evolución ya inyectada, o creando una nueva si `hcId` es nulo. Si Geclisa falla o el paciente no tiene ficha, la evolución permanece `SIGNED` localmente y muestra el botón `Firmada · Reintentar Geclisa`.
   *   En perfiles de usuario se agrega la relación `medico_titular_id` (referencia al usuario titular). Cuando un colaborador con titular asignado evoluciona, el nombre mostrado se formatea como `NombreColaborador (NombreTitular)`. La sincronización con Geclisa resuelve `geclisa_pre_id` y `geclisa_me_id` desde el perfil del profesional actuante (con fallback al titular vinculado si el colaborador no tiene IDs propios; si ninguno posee IDs, registra estado de error en Geclisa sin impedir el cierre local).

```mermaid
flowchart LR
    A["DRAFT (editable)"] -->|"Firmar, Cerrar e Inyectar en Geclisa"| B["SIGNED + grace_until = signed_at + 24h"]
    B -->|"Sync Geclisa OK (insert/update hcId)"| C["Geclisa sincronizado (hcId)"]
    B -->|"Geclisa falla / sin ficha"| D["SIGNED local + Reintentar Geclisa (permitido post-24h)"]
    B -->|"now() < grace_until: Actualizar evolución e inyección"| E["Re-guarda + diff auditoría + SHA-256 v2 + actualiza hcId"]
    B -->|"now() >= grace_until"| F["Inmutable definitivo (solo Adendas)"]
```

### 2. Ergonomía de Evolución, Agudeza Visual y Notas Internas (Fase 1)

1. **Estado atómico en actualización de campos:** refactorizar la actualización de objetos anidados para usar actualizaciones funcionales de estado, resolviendo la pérdida de caracteres en modo `AO` (BMC, Fondo de Ojo y Cerca).
2. **Encabezado fijo y consulta:**
   *   Encabezado del paciente: mantener Nombre, Edad, Sexo (sin duplicado), Nro HC, Obra Social, Plan y Nro Afiliado; quitar teléfono y habilitar Email en Editar Filiación.
   *   Barra fija de antecedentes: Oculares, Generales, Gotas/Medicación y `Ocupación` (persistida a nivel paciente/historia); colapsar `Alergias` detrás de un botón `+ Agregar alergia` cuando no haya alergias cargadas.
   *   Evolución: eliminar `Evaluado por` manual; eliminar `Derivado por` y `Ocupación` del bloque Postop; quitar la palabra "dictado" y ejemplo del placeholder en Carga Rápida; dejar solo `"Observaciones"` en su título; cerrar el selector de cuadros clínicos al hacer clic fuera.
3. **Agudeza Visual (`Lejos` y `Cerca`):**
   *   Casilleros de `Lejos` (`AVSC`, `AVCC`, `Estenop.`, `AVCSC`) como combobox desplegable navegable por teclado (`ArrowUp`/`ArrowDown`/`Enter`) preservando valores previos/personalizados, tooltip con nombre completo y `NM` en las columnas con corrección/estenopeico; sin chips rápidos.
   *   Botón `±` fuera del flujo `Tab` a la derecha de cada celda de `Lejos` con menú `-2, -1, sin, +1, +2` y toggles por ojo `Ambliopía`/`Difícil` (`amb`/`dif` debajo de `OD`/`OI`).
   *   `Cerca`: fila `AO` por defecto (auto-expandida a `OD`/`OI` si difieren al cargar) con botón `separar OD / OI` y columnas `SC`, `CC lejos`, `CC cerca` (sin `1.0`).
4. **Refracción, ARM | Cicloplejia, Lentes Anteriores, Conducta + Notas Internas:**
   *   Limpiar `Refracción Subjetiva` (quitar botón copiar `OD -> OI`, badge `EE se calcula solo` y botón de receta).
   *   *Control de rutina* precarga por defecto `agudeza_visual`, `refraccion`, `arm_cicloplejia` (sin ciclo), `queratometria`, `presion_intraocular`, `biomicroscopia`, `fondo_ojo` y `conducta`. Nuevos diagnósticos: `Examen oftalmológico normal`, `Diabetes sin retinopatía diabética`.
   *   *Conducta* se abre siempre en toda consulta, renombra `"Asesoramiento quirúrgico"` y embebe **Notas Internas** (flujo append-only independiente del estado `DRAFT`/`SIGNED` de la consulta, excluido explícitamente de Geclisa y de toda impresión), eliminando la pestaña superior redundante `Notas Internas`.
   *   Para motivos refractivos, queratocono, estrabismo/pediátrico y segunda opinión: `Lentes Anteriores` debajo de Refracción con `Traer refracción previa` y campo `antigüedad` (leyendo `estabilidad_refractiva` como fallback en registros históricos); `ARM` y `Cicloplejia` a la derecha de Refracción en dos mini-tablas lado a lado (tabulación secuencial); `Alineación y Sensoriomotor` abierto automáticamente con desplegables editables desde `/ajustes` y campo `Observaciones`.
5. **Formato de texto en Geclisa:** iniciar en `Motivo:`, omitir cabecera, fecha, profesional, datos filiatorios, `EE` y secciones clínicas vacías no tocadas, usando abreviaturas estándar (`AV, SC, CC, CSC, OD, OI, AO, BMC, PIO, FO`).

### 3. Ver en el Tiempo, Impresión A5 Horizontal y Pestañas Superiores (Fase 2)

1. **Ver en el Tiempo:** renombrar `Conductas` → `Diagnóstico y conducta` y sumar la vista **Resumen HC** con todas las consultas del paciente.
2. **Impresión Editable A5 Horizontal:**
   *   Tres modos: `Resumen de historia clínica`, `Última consulta` y `Resumen para autorizar OCT` (con motivo, AV sc/cc AO con fallback a OD/OI, PIO aire con fallback a aplanación, FO y texto editable `"Solicito OCT para descartar glaucoma/maculopatía/evaluar cirugía refractiva"`).
   *   Previsualización efímera en pantalla (`Restablecer` incluido): texto plano editable para `Última consulta` y `Autorización OCT`, y toggles de secciones + tarjetas cronológicas con salto de página limpio para `Resumen HC` en hoja A5 horizontal (logo Centrovisión, datos filiatorios esenciales, sin pie SHA-256 y con aviso compacto de resumen informativo).
3. **Pestañas Superiores y Packs de Estudios:**
   *   **Estudios:** listado cronológico con fecha a la izquierda y previsualización inline a la derecha; formulario de carga colapsado bajo `+`; campos `tipo` y `notas` unificados y alineados en una fila.
   *   **Recetas de Anteojos:** botón `Copiar valores de receta anterior`; columnas fijas comparables (`Esf / Cil / Eje`); diagnóstico automático según graduación (`esf < 0` Miopía, `esf > 0` Hipermetropía, `|cil| >= 0.25` Astigmatismo, `add > 0` Presbicia); impresión A5 horizontal con logo Centrovisión y texto `"medir centros"`.
   *   **Indicaciones:** plantillas personalizadas por médico logueado + botón `Traer indicaciones de la evolución`.
   *   **Pedidos de Estudios:** reutilizar el almacenamiento por lotes existente (`1` fila por estudio compartiendo `lote_id`) e imprimir 1 hoja por estudio con diagnóstico y encabezado Centrovisión. Soportar los **8 packs quirúrgicos** (`Catarata`, `Facorrefractiva`, `Refractiva láser`, `Queratocono`, `ICL`, `DR`, `Glaucoma` — importando en CVC la última refracción manifiesta subjetiva con fecha y edición manual — y `Estrabismo` editable desde `/ajustes`).

--------------------------------------------------------------------------------

## Non-Functional Requirements

*   **Seguridad e Integridad Legal:** Toda edición dentro de `grace_until` queda auditada en `hce_audit_logs` con usuario, timestamp y diff previo/nuevo, recalculando `signature_sha256`. Vencido `grace_until`, el trigger PostgreSQL bloquea toda mutación clínica.
*   **Retrocompatibilidad:** Consultas históricas sin `grace_until` con `estado_legal = 'SIGNED'` permanecen inmutables (solo admiten adendas). Las lecturas deben mantener compatibilidad con `estabilidad_refractiva` y con `signature_version = 1`.
*   **Observabilidad y Rollout:** Registrar eventos de auditoría/error ante fallos de Geclisa y rechazos del trigger. Desplegar Fase 1 (migración SQL → backend → frontend) y validar en producción antes de desplegar Fase 2.

--------------------------------------------------------------------------------

## Alternatives Considered

### Alternative A: Control de ventana editable de 24 hs solo en frontend o mediante consulta cruzada dentro del trigger SQL

*   **Pros**: Evita agregar la columna `grace_until` en `consultas_oftalmo` y permite cambiar retroactivamente la ventana de consultas ya cerradas.
*   **Cons**: Validar solo en frontend no protege la integridad en base de datos; consultar tablas JSONB desde el trigger penaliza cada escritura.
*   **Reason for Rejection**: Rejected by author: almacenar `grace_until` determinístico al cerrar garantiza la inmutabilidad post-plazo directamente en PostgreSQL con auditoría en `hce_audit_logs`.

### Alternative B: Mantener ARM y Cicloplejia en una sola tabla HTML usando `tabIndex` manuales

*   **Pros**: Menor cambio estructural en el marcado JSX.
*   **Cons**: Obliga a calcular `tabIndex` dinámicos por celda, rompiendo el flujo de teclado del formulario.
*   **Reason for Rejection**: Rejected by author: dividir en dos mini-tablas lado a lado (`ARM` | divisor | `Cicloplejia`) da separación visual y orden natural de `Tab` en el DOM.

### Alternative C: Modificar los datos clínicos guardados en la consulta desde la vista previa de impresión

*   **Pros**: No requiere estado efímero en el modal de impresión.
*   **Cons**: Altera registros clínicos cerrados y su hash `SHA-256` por ajustes cosméticos de impresión.
*   **Reason for Rejection**: Rejected by author: la edición previa a imprimir debe ser un buffer efímero en pantalla con botón `Restablecer`.

### Alternative D: Usar un único registro en `pedidos_estudios_oftalmo` y dividirlo solo al imprimir

*   **Pros**: Menos filas por envío cuando se solicita un pack.
*   **Cons**: Impide reimprimir o anular un estudio individual, cuando el servicio backend (`save_pedidos_estudios`) ya soporta múltiples filas agrupadas por `lote_id`.
*   **Reason for Rejection**: Rejected by author: aprovechar el esquema existente de `1` fila por estudio con `lote_id` compartido habilita impresión y gestión individual.

--------------------------------------------------------------------------------

## Detailed Implementation Plan

### Target Files — Fase 1 (Evolución, AV, Ventana 24 hs, Geclisa)

#### 1. `supabase/migrations/20261213_hce_fase1_ventana_gracia_y_perfil.sql` (Create — Fase 1)
*   **Type / Scope**: PostgreSQL Migration (Supabase)
*   **Proposed Changes**:
    *   Agregar `grace_until TIMESTAMPTZ NULL` en `public.consultas_oftalmo` e índice parcial sobre `(paciente_id)` `WHERE estado_legal = 'DRAFT'`.
    *   Agregar `medico_titular_id UUID NULL REFERENCES public.usuarios_perfil(id) ON DELETE SET NULL` en `public.usuarios_perfil`.
    *   Agregar `ocupacion TEXT NOT NULL DEFAULT ''` en `public.historias_clinicas_oftalmo` para persistir la ocupación en la barra fija de antecedentes.
    *   Crear tabla `public.hce_ajustes_globales (clave TEXT PRIMARY KEY, valor JSONB NOT NULL, updated_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_by UUID NULL)` con RLS habilitado (`SELECT` para `authenticated`, `ALL` para `service_role`) e insertar `('edit_window_hours', '{"hours": 24}'::jsonb)` con `ON CONFLICT (clave) DO NOTHING`.
    *   Actualizar `public.fn_proteger_consulta_firmada()`:
        *   Permitir `UPDATE` de campos clínicos y `signature_sha256`/`signature_version` si `OLD.estado_legal = 'DRAFT'` o si `OLD.estado_legal = 'SIGNED' AND OLD.grace_until IS NOT NULL AND now() < OLD.grace_until`.
        *   Exigir `IS NOT DISTINCT FROM` sobre `paciente_id`, `historia_id`, `signed_at`, `grace_until`, `profesional_user_id` y `estado_legal` (salvo transición `SIGNED -> AMENDED`) durante ediciones en gracia.
        *   Permitir siempre actualización de columnas de sincronización Geclisa (`geclisa_hc_id`, `geclisa_sync_status`, `sincronizado_geclisa_at`) incluso vencido `grace_until`.
        *   Bloquear siempre `DELETE` sobre `SIGNED`/`AMENDED`.
    *   Insertar/actualizar en `public.hce_config_catalogos` usando merge idempotente (`ON CONFLICT (clave) DO UPDATE` sin eliminar personalizaciones): agregar `Examen oftalmológico normal` y `Diabetes sin retinopatía diabética` en `diagnosticos_presuntivos`; agregar `arm_cicloplejia`, `queratometria` y `conducta` a `cuadros_default` de `Control de rutina`; y crear claves abiertas `alineacion` y `estereopsis` (con `items: []` iniciales si no existen).

#### 2. `backend/app/services/historia_oftalmo_service.py` (Modify — Fase 1)
*   **Type / Scope**: Python FastAPI Service
*   **Proposed Changes**:
    *   **Ventana de gracia y firma (`sign_consulta`, `save_consulta`, `verify_consulta_signature`):**
        *   Leer `edit_window_hours` desde `hce_ajustes_globales` (default `24`, validado `0..72`). En `sign_consulta()`, persistir `grace_until = signed_at + timedelta(hours=edit_window_hours)` manteniendo `signature_version = 2`.
        *   En `save_consulta(paciente_id, consulta_data, user_payload=None, ip_address=None, user_agent=None)`: si `estado_legal == 'SIGNED'` y `now() < grace_until`, exigir `user_payload` (retornar HTTP `401` si es `None`), validar autorización (`user_id` igual a `profesional_user_id`, titular vinculado por `medico_titular_id`, o rol con permiso `ajustes:editar` / administrador resuelto vía `roles`/`permisos`) y `expected_updated_at`, guardar campos clínicos, recalcular `signature_sha256` (v2) y registrar `accion = 'UPDATE_GRACE'` en `hce_audit_logs` con `usuario_id`, `ip_address`, `user_agent` y diff previo/nuevo.
        *   En `save_consulta()`, filtrar el bloqueo de "1 borrador" estrictamente por `estado_legal = 'DRAFT'`.
    *   **Antecedentes (`save_antecedentes`):** incluir `'ocupacion'` en `hc_keys` para persistirlo en `historias_clinicas_oftalmo`.
    *   **Atribución y Geclisa (`sincronizar_con_geclisa`, `sign_consulta`, `formatear_evolucion_texto_geclisa`):**
        *   Pasar `usuario_actual=user_payload` al invocar `sincronizar_con_geclisa()` desde `sign_consulta()`, y leer `sync_result.get("geclisa_hc_id")` (en lugar de `"hc_id"`).
        *   En `sincronizar_con_geclisa()`, consultar `usuarios_perfil` (`id, nombre_completo, geclisa_pre_id, geclisa_matricula, medico_titular_id`) por `user_id` o `profesional_user_id` para resolver `geclisa_pre_id` (con fallback al `geclisa_pre_id` del `medico_titular_id` vinculado; mantener lectura opcional de `me_id` solo si viene en el dict `usuario_actual`). Si `medico_titular_id` está asignado, formatear `profesional_nombre` como `NombreColaborador (NombreTitular)`.
        *   En `formatear_evolucion_texto_geclisa()`, iniciar en `Motivo:`, omitir cabecera, fecha, profesional, datos del paciente, `(EE: ...)`, secciones vacías no cargadas y Notas Internas, usando `AV, SC, CC, CSC, OD, OI, AO, BMC, PIO, FO`.
    *   **Catálogos abiertos:** ampliar `HCE_CONFIG_CLAVES` con `'alineacion'` y `'estereopsis'`, y agregar métodos `get_edit_window_hours()` / `set_edit_window_hours(hours, user_id)` sobre `hce_ajustes_globales`.

#### 3. `backend/app/main.py` (Modify — Fase 1)
*   **Type / Scope**: FastAPI Endpoints
*   **Proposed Changes**:
    *   En `POST /api/oftalmo/{paciente_id}/consultas` y `POST /api/oftalmo/consultas/{paciente_id}` (`save_consulta_oftalmo_endpoint`), inyectar `request: Request` y `current_user = Depends(get_optional_user)`, y pasar `user_payload=current_user`, `ip_address`, `user_agent` a `HistoriaOftalmoService.save_consulta()`.
    *   En `POST /api/oftalmo/consultas/{consulta_id}/firmar` (`firmar_consulta_oftalmo_endpoint`), retornar payload unificado `{ success, consulta, grace_until, geclisa_sincronizado, geclisa_hc_id, geclisa_error }` manteniendo la firma local si Geclisa falla.
    *   En `POST /api/oftalmo/consultas/{consulta_id}/sincronizar-geclisa` (`sincronizar_consulta_geclisa_endpoint`), inyectar `current_user = Depends(get_optional_user)` y pasarlo como `usuario_actual` a `sincronizar_con_geclisa()`.
    *   Registrar `GET /api/oftalmo/config/edit-window` y `PUT /api/oftalmo/config/edit-window` **antes** de `@app.put("/api/oftalmo/config/{clave}")` (para evitar que `{clave}` intercepte `"edit-window"`), usando payload/respuesta `{"hours": int}` (`0..72`), con `Depends(require_any_module_permission([("ajustes", "editar")]))` en el `PUT`.

#### 4. `frontend/src/app/api/admin/users/route.ts` y `frontend/src/app/api/admin/users/[id]/route.ts` (Modify — Fase 1)
*   **Type / Scope**: Next.js API Route Handlers
*   **Proposed Changes**:
    *   Incluir lectura y escritura de `medico_titular_id` en `usuarios_perfil` al listar, crear y editar usuarios médicos.

#### 5. `frontend/src/components/historia-clinica/types.ts` y `catalogos.ts` (Modify — Fase 1)
*   **Type / Scope**: TypeScript Types & Constants
*   **Proposed Changes**:
    *   En `types.ts`: agregar `grace_until?: string | null` en `ConsultaOftalmo`, `ocupacion?: string` en `HistoriaClinicaOftalmo`, `amb?: boolean` / `dif?: boolean` por ojo y `cerca_modo?: 'ao' | 'od_oi'` en `agudeza_visual`, `antiguedad?: string` en `lentes_anteriores`, `observaciones?: string` en `examen_sensoriomotor`, y ampliar `HceClaveCatalogo` con `'alineacion' | 'estereopsis'`.
    *   En `catalogos.ts`: actualizar `AV_LEJOS` (con `CD 1 m`, `CD 50 cm`, `MM`, `PL c/p`, `PL s/p`, `NPL`, `NM` y descripciones para tooltip), actualizar `AV_CERCA` (sin `1.0`), agregar `AV_MODIFICADORES` (`-2, -1, sin, +1, +2`), agregar `Examen oftalmológico normal` y `Diabetes sin retinopatía diabética` en `DX_COMUNES`, y sumar `arm_cicloplejia`, `queratometria`, `conducta` a `DEFAULT_CUADROS_GENERAL`.

#### 6. `frontend/src/components/historia-clinica/HeaderPacienteFijo.tsx` (Modify — Fase 1)
*   **Type / Scope**: React UI Component
*   **Proposed Changes**:
    *   Eliminar el campo duplicado de sexo y el número de teléfono del encabezado fijo.
    *   En el modal `modalEditarFiliacion` (ubicado dentro de `HeaderPacienteFijo.tsx`), renderizar el campo editable `Email` (ya soportado por `PacienteData` y `save_antecedentes`).
    *   En la barra fija de antecedentes, agregar `Ocupación` junto a Oculares, Generales y Gotas/Medicación, y reemplazar el input fijo de `Alergias` por un botón `+ Agregar alergia` que despliega el input solo al activarse o cuando ya hay alergias cargadas.

#### 7. `frontend/src/components/historia-clinica/tabs/AgudezaVisualCard.tsx` y `FormConsulta.tsx` (Create/Modify — Fase 1)
*   **Type / Scope**: React UI Components
*   **Proposed Changes**:
    *   Crear `AgudezaVisualCard.tsx`: etiquetas `"Lejos"` y `"Cerca"`; combobox desplegable navegable por teclado (`ArrowUp`/`ArrowDown`/`Enter`) con tooltip al hover y preservación de valores legados/modificados; `NM` en `AVCC`, `Estenop.` y `AVCSC`; sin chips rápidos; botón `±` (`tabIndex={-1}`, estilo ghost hasta hover) a la derecha de cada celda de `Lejos` con menú `-2, -1, sin, +1, +2` y toggles por ojo `Ambliopía`/`Difícil` (`amb`/`dif` naranja debajo de `OD`/`OI`); sección `Cerca` con `AO` por defecto (auto-separada a `OD`/`OI` si `od !== oi`) + botón `separar OD / OI` y columnas `SC`, `CC lejos`, `CC cerca`.
    *   En `FormConsulta.tsx`:
        *   Refactorizar `updateNested` y `updateEyeNested` (junto con la firma de `onChange` desde `ModalHistoriaClinica.tsx`) a actualización funcional atómica (`prev => ...`), corrigiendo la escritura libre en `BMC` y `Fondo de Ojo` en modo `AO`.
        *   Quitar `Evaluado por`; quitar `Derivado por` y `Ocupación` del bloque Postop; quitar la palabra "dictado" y el ejemplo en Carga Rápida; dejar solo `"Observaciones"` arriba del cuadro de observaciones.
        *   Cerrar el popover `Agregar cuadro clínico` al hacer clic fuera; limpiar `Refracción Subjetiva` (quitar `Copiar OD -> OI`, `EE se calcula solo` y el botón de receta).
        *   En `Conducta`: mantener el bloque siempre abierto, renombrar `"Para Asesoramiento Comercial Pasar Valores De"` → `"Para Asesoramiento Quirúrgico Pasar Valores De"`, y renderizar `Notas Internas` embebido en la columna derecha.
        *   Ubicar `Lentes Anteriores` debajo de Refracción con `Traer refracción previa` y campo `antigüedad` (con fallback visual a `estabilidad_refractiva` en consultas históricas); ubicar `ARM` y `Cicloplejia` a la derecha de Refracción en dos mini-tablas lado a lado (`ARM` | divisor | `Cicloplejia`).
        *   Auto-abrir `Alineación y Sensoriomotor` en los motivos `Quiere liberarse de los lentes`, `Quiere operarse de cataratas`, `Control de queratocono`, `Quiere operarse de queratocono`, `Control pediátrico`, `Desviación ocular / estrabismo` y `Segunda opinión`, con desplegables configurables (`alineacion`, `estereopsis`) y campo `Observaciones`.

#### 8. `frontend/src/components/ModalHistoriaClinica.tsx` y `frontend/src/components/historia-clinica/tabs/TabEvolucion.tsx` (Modify — Fase 1)
*   **Type / Scope**: React UI Orchestration
*   **Proposed Changes**:
    *   Habilitar edición en `FormConsulta` cuando `estado_legal === 'DRAFT'` o `estado_legal === 'SIGNED' && grace_until && new Date() < new Date(grace_until)`.
    *   Unificar el botón principal de cierre/firma (`Firmar, Cerrar e Inyectar en Geclisa`) y mostrar **`Actualizar evolución e inyección en Geclisa`** durante la ventana de gracia, o **`Firmada · Reintentar Geclisa`** si la sincronización falló. Manejar expiración de `grace_until` en medio de una edición preservando cambios y ofreciendo guardar como Adenda.
    *   Remover la pestaña superior redundante `Notas Internas` de `ModalHistoriaClinica.tsx` (manteniendo acceso único embebido en `Conducta`).

#### 9. `frontend/src/components/settings/HceConfigSettingsCard.tsx` y `frontend/src/app/ajustes/usuarios/page.tsx` (Modify — Fase 1)
*   **Type / Scope**: React Settings UI
*   **Proposed Changes**:
    *   En `HceConfigSettingsCard.tsx`: agregar control numérico (`0..72` horas, default `24`) conectado a `/api/oftalmo/config/edit-window`, y agregar sub-pestañas para los catálogos `Alineación` y `Estereopsis`.
    *   En `ajustes/usuarios/page.tsx`: agregar selector de `Médico Titular / Supervisor` (`medico_titular_id`) en la edición de usuarios colaboradores.

---

### Target Files — Fase 2 (Resumen HC, Impresión A5, Pestañas y Packs de Cirugías)

#### 10. `supabase/migrations/20261214_hce_fase2_plantillas_y_packs.sql` (Create — Fase 2)
*   **Type / Scope**: PostgreSQL Migration (Supabase)
*   **Proposed Changes**:
    *   Agregar `usuario_id UUID NULL REFERENCES public.usuarios_perfil(id) ON DELETE SET NULL` en `public.plantillas_indicaciones_crm` para soportar plantillas personalizadas por médico.
    *   Agregar clave `'packs_estudios'` en `public.hce_config_catalogos` para editar el pack `Estrabismo` (guardando `dx` y `ordenes: string[]` en `metadata` dentro de cada ítem de `items`).

#### 11. `backend/app/services/historia_oftalmo_service.py` y `backend/app/main.py` (Modify — Fase 2)
*   **Type / Scope**: Python FastAPI Service & Endpoints
*   **Proposed Changes**:
    *   En `add_estudio()` (`historia_oftalmo_service.py:804-807`), aceptar `tipo`/`tipo_estudio` y `notas`/`informe`, normalizándolos hacia las columnas canónicas `tipo` y `notas` de la tabla de estudios.
    *   En `plantillas_indicaciones_crm` endpoints (`main.py:4286-4375`, incluyendo el reenvío desde `update_plantilla_indicacion_crm_api`), inyectar `current_user = Depends(get_optional_user)`: filtrar lectura por `usuario_id = user_id OR usuario_id IS NULL`, asignar `usuario_id = user_id` al crear plantillas personales, y restringir edición/borrado de plantillas globales (`usuario_id IS NULL`) únicamente a administradores (médicos editan/borran solo sus propias plantillas).
    *   Ampliar `HCE_CONFIG_CLAVES` con `'packs_estudios'` permitiendo ítems con `metadata` (`dx` y `ordenes: string[]`).

#### 12. `frontend/src/components/historia-clinica/tabs/TabEvolucion.tsx` y `TablaEvolucionClinica.tsx` (Modify — Fase 2)
*   **Type / Scope**: React Clinical History Table
*   **Proposed Changes**:
    *   Renombrar `Conductas` → `Diagnóstico y conducta` y agregar botón/modo `'resumen'` (**Resumen HC**) mostrando todas las consultas del paciente (`AV, BMC, Rx, ARM, K, PIO, FO, Obs, Dx, Conducta`), omitiendo secciones vacías de `Control de rutina`.

#### 13. `frontend/src/components/historia-clinica/print/ModalImpresionEditable.tsx` y `PrintTemplates.tsx` (Create/Modify — Fase 2)
*   **Type / Scope**: React Print Preview & Print CSS Templates
*   **Proposed Changes**:
    *   Crear `ModalImpresionEditable.tsx`: texto plano editable en pantalla (con botón `Restablecer`) para `Última consulta` y `Resumen para autorizar OCT` (con motivo, AV sc/cc AO con fallback a OD/OI, PIO aire con fallback a aplanación, FO y texto literal por defecto editable `"Solicito OCT para descartar glaucoma/maculopatía/evaluar cirugía refractiva"`), y toggles de sección para `Resumen HC`.
    *   Actualizar `PrintTemplates.tsx`: configurar `@page { size: A5 landscape; }`, encabezado con logo Centrovisión y datos filiatorios (Nombre, DNI, Historia Clínica, Obra Social, Plan, Nro Afiliado y Fecha), quitando subtítulo de especialidades, teléfono, fecha de nacimiento, `Ficha de control postoperatorio`, `Profesional actuante` y pie SHA-256 (agregando pie compacto `"Resumen informativo — no reemplaza copia certificada de HCE"`). Renderizar `Resumen HC` como tarjetas cronológicas `break-inside: avoid`. Agregar texto `"medir centros"` y diagnóstico automático en impresión de receta de anteojos.

#### 14. `frontend/src/components/ModalHistoriaClinica.tsx`, `frontend/src/components/historia-clinica/tabs/TabEstudios.tsx`, `TabRecetasAnteojos.tsx`, `TabIndicaciones.tsx`, `TabPedidosEstudios.tsx`, `frontend/src/components/prescripciones/CompositorIndicacionCertificado.tsx` y `catalogos.ts` (Modify — Fase 2)
*   **Type / Scope**: React Top-Tab Components & Parent Wiring
*   **Proposed Changes**:
    *   `ModalHistoriaClinica.tsx`: pasar `consultas`, `hceConfig` y `onAddPedidos` (aceptando arreglo de pedidos) a `TabPedidosEstudios.tsx`, y pasar la `consulta` activa a `TabIndicaciones.tsx`.
    *   `TabEstudios.tsx`: lista cronológica con fecha a la izquierda y previsualización inline a la derecha; formulario de alta colapsado bajo el botón `+ Nuevo Estudio`; campos `tipo` y `notas` en una fila de 2 columnas.
    *   `TabRecetasAnteojos.tsx`: botón `Copiar valores de receta anterior`; historial en columnas fijas (`Esf / Cil / Eje`); función pura `calcDiagnosticoReceta(od, oi)` (`esf < 0` Miopía, `esf > 0` Hipermetropía, `|cil| >= 0.25` Astigmatismo, `add > 0` Presbicia).
    *   `TabIndicaciones.tsx` y `frontend/src/components/prescripciones/CompositorIndicacionCertificado.tsx`: filtrar/guardar plantillas por médico logueado + botón `Traer indicaciones de la evolución`.
    *   `catalogos.ts` + `TabPedidosEstudios.tsx`: extender `PRESETS` hasta completar los **8 packs quirúrgicos** (`Catarata`: 5 estudios, `Facorrefractiva`: 5, `Refractiva láser`: 3, `Queratocono`: 4, `ICL`: 5, `DR`: 3 [Optomap, OCT, Biometría/LIO], `Glaucoma`: 4 [CVC con última Rx manifiesta de `Refracción Subjetiva` + fecha y override manual, OCT, Paquimetría ultrasónica, Retinografía color de nervio óptico], y `Estrabismo`: `Estudio sensoriomotor` configurable en `/ajustes`). Enviar arreglo individual a `save_pedidos_estudios()` (`pedidos_estudios_oftalmo` con `lote_id` compartido) e imprimir 1 hoja por estudio con diagnóstico y logo Centrovisión.

#### 15. `frontend/src/components/settings/HceConfigSettingsCard.tsx` (Modify — Fase 2)
*   **Type / Scope**: React Settings UI
*   **Proposed Changes**:
    *   Agregar sección para editar el pack `Estrabismo` (y los ítems de `packs_estudios`).

### Verification Plan

*   **Compilation/Build**: `npx tsc --noEmit` y `npm run build` en `frontend/`; `python -m py_compile backend/app/services/historia_oftalmo_service.py backend/app/main.py` en `backend/`.
*   **Automated Unit / Integration Tests**:
    *   `pytest` en `backend/tests/test_hce_grace_and_geclisa.py`: validar `grace_until` en `sign_consulta()` / `save_consulta()` (dentro y fuera de plazo), `UPDATE_GRACE` diff en `hce_audit_logs`, `signature_version = 2`, resolución de `geclisa_pre_id` desde `usuarios_perfil` y formato de `formatear_evolucion_texto_geclisa()` sin cabecera ni `EE`.
    *   Verificación Node (`node --experimental-strip-types --test` o script TypeScript) sobre `calcDiagnosticoReceta()` y actualización funcional `AO`, además de `npx tsc --noEmit` y `npm run build`.
    *   Verificación SQL en entorno de prueba (dentro de transacción con `ROLLBACK`) de `fn_proteger_consulta_firmada()`: permite `UPDATE` clínico dentro de `grace_until`, rechaza `UPDATE` de `grace_until`, permite actualización de columnas Geclisa post-24h y rechaza `DELETE` sobre `SIGNED`.
*   **Manual E2E Verification (Browser)**:
    *   **Fase 1:** Escritura libre en BMC/FO (`AO`), Agudeza Visual con teclado + `±` + `amb`/`dif` + `Cerca AO`, `Tab` en `ARM | Cicloplejia`, cierre + inyección Geclisa, edición dentro de 24 hs con `Actualizar evolución e inyección en Geclisa`.
    *   **Fase 2:** *Resumen HC*, previsualización editable A5 horizontal en los 3 modos, preview de *Estudios*, Dx automático en *Recetas*, traer indicaciones, y generación individual de pedidos con los 8 packs (CVC con Rx manifiesta en Glaucoma).

--------------------------------------------------------------------------------

*Drafted with EGM*
