# Optimización de Tamaño y Funcionamiento de Ocupación / Hobbies en `HeaderPacienteFijo`

*   **Author:** malko
*   **Status:** Proposed
*   **Date:** 2026-12-26

--------------------------------------------------------------------------------

## Overview

Este diseño optimiza el campo de texto libre **Ocupación / Hobbies** (`historia.ocupacion`) en la barra superior fija de la Historia Clínica Oftalmológica (`frontend/src/components/historia-clinica/HeaderPacienteFijo.tsx`) para que los médicos puedan leer hasta **200 caracteres completos de un vistazo en reposo**, sin clics ni hovers.

Los tres bloques vecinos (`Antec. Oculares`, `Antec. Generales`, `Medicación`) pasan de ancho rígido (`flex-1 min-w-[190-200px]`) a tamaño compacto dirigido por contenido cuando están vacíos o livianos, cediendo espacio horizontal hacia la izquierda a `Ocupación / Hobbies`. El campo de `Ocupación` reemplaza su `<input type="text">` fijo por un `<textarea>` auto-expansible basado en **CSS Grid Mirror** que responde de forma nativa a cambios de texto, carga asíncrona y cambios de ancho de los vecinos, bajando a una segunda fila a ancho completo cuando los antecedentes están cargados.

## The Problem

En el consultorio oftalmológico, la ocupación y los hobbies del paciente (horas de pantalla, conducción nocturna, lectura, deportes) condicionan la prescripción y la conducta clínica. Hoy el componente presenta tres limitaciones concretas en `HeaderPacienteFijo.tsx` (líneas 148–245):

1. **Ancho rígido insuficiente:** `Ocupación` está encerrado en `w-40 xl:w-44 flex-shrink-0` (160–176 px totales; ~110 px útiles tras el prefijo `Ocup.:`) y usa un `<input type="text">` de una sola línea. Cualquier descripción de más de ~18 caracteres queda recortada e ilegible sin hacer clic y scrollear horizontalmente.
2. **Desperdicio de espacio en bloques vacíos:** `Antec. Oculares`, `Antec. Generales` y `Medicación` usan `flex-1 min-w-[190-200px]` incluso cuando no tienen ningún tag cargado, ocupando toda la barra mientras `Ocupación` queda comprimido en el extremo derecho.
3. **Riesgo de altura excesiva y desalineación en pantallas clínicas:** `HeaderPacienteFijo` es fijo (`flex-shrink-0`) arriba de la consulta y usa `items-center` + `xl:flex-nowrap`. Forzar una sola fila cuando todos los bloques tienen tags comprimiría un `<textarea>` de 200 caracteres en 5–6 líneas, robando casi el 25% de la altura útil en pantallas de `1366×768` y desalineando las etiquetas verticales.

## Goals

*   Permitir leer de un vistazo y en reposo (sin clic ni hover) hasta **200 caracteres** de texto libre en `historia.ocupacion`.
*   Compactar los bloques vacíos o livianos de `Antec. Oculares`, `Antec. Generales` y `Medicación` para ceder espacio horizontal hacia la izquierda a `Ocupación / Hobbies`.
*   Auto-expandir verticalmente `Ocupación` de forma nativa (sin `ResizeObserver` ni medición manual de `scrollHeight`) ante edición, carga asíncrona de paciente y cambios de ancho de los bloques vecinos.
*   Permitir que `Ocupación` baje limpiamente a una segunda fila a ancho completo (`flex-wrap` con `min-w-[240px]`) cuando los bloques de antecedentes estén muy cargados, logrando menor altura total que una columna angosta de 5–6 líneas.
*   Alinear la barra y el prefijo `Ocup.:` con la primera línea (`items-start`), bloquear saltos de línea vacíos (`Enter` → `blur` y normalización de `\r?\n` a espacio al pegar), mostrar contador discreto (`N/200`) solo al enfocar cerca del límite (≥150 chars) y aplicar `max-h` de seguridad con scroll interno solo para textos legacy >200 caracteres.
*   Mantener compatibilidad total con otros usos de `TagSelectorPopover` fuera de `HeaderPacienteFijo` y evitar clipping del popover `w-[330px]` de `Medicación` en `1280px`.

## Non-Goals

*   No convertir `historia.ocupacion` a etiquetas/catálogo; se mantiene como texto libre puro.
*   No modificar base de datos, migraciones SQL ni endpoints backend (`historia.ocupacion` ya existe como `string`).
*   No rediseñar el control de `Alergias`.
*   No alterar el layout por defecto de `TagSelectorPopover` en otras secciones de la HCE (`FormConsulta`, `ModalHistoriaClinica`, etc.).

## Open Questions

*   Ninguna pregunta abierta. Todas las decisiones de layout (wrap limpio en 2da fila, techo vertical + bloqueo de `Enter`, CSS Grid Mirror y protección de popover) fueron confirmadas por el autor durante el brainstorm.

## Critical User Journeys (CUJs)

### CUJ 1: Paciente sin antecedentes cargados y con ocupación/hobbies extensos (hasta 200 caracteres)

*   **Given**: Un médico abre la historia clínica de un paciente en `1280×720` o `1440×900` sin tags en `Antec. Oculares`, `Antec. Generales` ni `Medicación`.
*   **When**: Escribe o visualiza una descripción de hasta 200 caracteres en `Ocup.:` (ej. *"Arquitecto, usa computadora 10 hs diarias, maneja de noche en ruta y juega tenis dos veces por semana"*).
*   **Then**: Los 3 bloques de antecedentes se mantienen compactos sin partir su placeholder, `Ocupación` se extiende hacia la izquierda absorbiendo todo el espacio libre en 1 fila (envolviendo en 1–2 líneas según el ancho), y el texto completo se lee en reposo sin clics ni scroll.

### CUJ 2: Paciente complejo con múltiples antecedentes y ocupación extensa

*   **Given**: El paciente tiene `Alergias` activa y múltiples tags en `Antec. Oculares`, `Antec. Generales` y `Medicación`, además de un texto de hasta 200 caracteres en `Ocup.:`.
*   **When**: Se renderiza `HeaderPacienteFijo` en `1280×720` o el médico agrega tags nuevos a los antecedentes.
*   **Then**: Al quedar menos de `240px` disponibles en la primera fila, `Ocupación` pasa limpiamente a una segunda fila a ancho completo (1–2 líneas), recalculando su altura automáticamente por CSS Grid Mirror sin recortar texto, y todos los labels quedan alineados a la primera línea (`items-start`).

### CUJ 3: Edición controlada, tecla `Enter` y texto legacy >200 caracteres

*   **Given**: El médico edita el campo `Ocup.:` o abre una ficha existente con texto legacy mayor a 200 caracteres.
*   **When**: Presiona `Enter` para confirmar, pega texto con saltos de línea, o supera los 150 caracteres al escribir.
*   **Then**: Presionar `Enter` quita el foco (`blur`) sin insertar líneas vacías; los saltos de línea pegados se normalizan a espacios; al superar 150 caracteres con foco aparece el contador `N/200` (tope `maxLength={200}`); si un texto legacy excede la altura máxima de seguridad (`max-h`), habilita scroll vertical interno sin inflar el header fijo.

## Technical Plan (Architecture)

### 1. Flujo y geometría del layout

```text
Escenario A: Antecedentes vacíos o livianos (1 sola fila, 1280px+)
┌───────────────┬──────────────────┬──────────────────┬──────────────────┬───────────────────────────────────────┐
│ + Ag. alergia │ + antec. ocul... │ + antec. gral... │ + gotas / med... │ Ocup.: texto completo hasta 200 chars │
│ (shrink-0)    │ (flex-initial)   │ (flex-initial)   │ (flex-initial)   │ (flex-1 min-w-[240px], Grid Mirror)   │
└───────────────┴──────────────────┴──────────────────┴──────────────────┴───────────────────────────────────────┘

Escenario B: Antecedentes muy cargados (< 240px libres en fila 1)
┌───────────────┬────────────────────────────┬────────────────────────────┬────────────────────────────┐
│ + Ag. alergia │ [tag1][tag2][tag3][tag4]+  │ [tag1][tag2][tag3]+        │ [tag1][tag2][tag3][tag4]+  │
│ (shrink-0)    │ (max-w-[300px], wrap int.) │ (max-w-[260px], wrap int.) │ (max-w-[280px], right)     │
└───────────────┴────────────────────────────┴────────────────────────────┴────────────────────────────┘
┌──────────────────────────────────────────────────────────────────────────────────────────────────────┐
│ Ocup.: texto completo de hasta 200 caracteres legible en 1–2 líneas (ancho completo)                 │
└──────────────────────────────────────────────────────────────────────────────────────────────────────┘
```

### 2. Componentes y cambios de arquitectura

1. **Contenedor de la barra en `HeaderPacienteFijo.tsx`:**
   - Cambia `flex items-center gap-2 flex-wrap xl:flex-nowrap` por `flex items-start gap-2 flex-wrap`.
   - `items-start` asegura que cuando `Ocupación` o un bloque de tags crezca a 2+ líneas, todos los botones y etiquetas queden alineados arriba (primera línea).
   - Los wrappers de `Antec. Oculares`, `Antec. Generales` y `Medicación` reemplazan `flex-1 min-w-[190-200px]` por `flex-initial max-w-[300px]` (o `max-w-[280px]`). Cuando están vacíos ocupan solo el ancho de su placeholder; cuando tienen múltiples tags envuelven internamente sin devorar toda la fila.

2. **Campo `Ocupación / Hobbies` con patrón CSS Grid Mirror (`HeaderPacienteFijo.tsx`):**
   - Wrapper exterior: `flex-1 min-w-[240px] flex items-start gap-1.5 px-2 py-1 rounded border border-[#dde6ec] focus-within:border-[#0e7c86] bg-white`.
   - Label `Ocup.:`: `text-[9px] uppercase font-extrabold text-[#728a99] flex-shrink-0 pt-[3px]` (alineado ópticamente con la primera línea del texto).
   - Contenedor espejo: `<div className="relative flex-1 min-w-0 grid">`:
     - **Elemento espejo invisible** (`aria-hidden="true"`): `<div className="col-start-1 row-start-1 whitespace-pre-wrap break-words text-xs font-semibold leading-[1.35] max-h-[68px] overflow-hidden invisible pointer-events-none">{(historia.ocupacion || '') + '\u200b'}</div>` (el carácter de ancho cero `\u200b` garantiza que incluso vacío o con espacio final conserve la altura de línea).
     - **`<textarea>` real**: `rows={1}`, `maxLength={200}`, `className="col-start-1 row-start-1 w-full bg-transparent outline-none resize-none text-xs font-semibold text-[#16323f] leading-[1.35] max-h-[68px] overflow-y-auto"`, con los mismos estilos de fuente, interlineado y padding que el espejo.
   - **Control de entrada:**
     - `onKeyDown`: si `e.key === 'Enter'`, llama `e.preventDefault()` y `e.currentTarget.blur()`.
     - `onChange`: normaliza saltos de línea pegados (`e.target.value.replace(/\r?\n+/g, ' ')`) antes de llamar a `onUpdateHistoria({ ocupacion })` (truncando a 200 chars solo en texto nuevo; no trunca destructivamente si el usuario abre un registro legacy >200 chars sin editar).
   - **Contador discreto:** estado local `ocupacionEnfocada` (`onFocus`/`onBlur`). Muestra `<span className="text-[9px] font-mono text-[#728a99] flex-shrink-0 pt-[3px]">{len}/200</span>` únicamente cuando `ocupacionEnfocada && len >= 150`.

3. **Props opt-in mínimas en `TagSelectorPopover.tsx` (compatibilidad 100%):**
   - `compact?: boolean` (default `false`): cuando es `true`, cambia el contenedor raíz de `w-full` a `w-auto max-w-full` y agrega `whitespace-nowrap` al placeholder vacío para evitar que `"+ antec. oculares..."` se parta en 2 líneas.
   - `popoverAlign?: 'left' | 'right'` (default `'left'`): cuando es `'right'`, posiciona el popover `w-[330px]` con `right: 0` en lugar de `left: 0`. En `HeaderPacienteFijo.tsx` se pasa `popoverAlign="right"` a `Medicación` para evitar clipping contra el borde derecho de `1280px`.
   - Ningún otro llamador de `TagSelectorPopover` requiere cambios.

## Alternatives Considered

### Alternative A: Mantener `xl:flex-nowrap` + `<textarea>` con `ResizeObserver`

*   **Pros**: `Ocupación` siempre permanece a la derecha en viewports `>= 1280px`.
*   **Cons**: Cuando los 3 bloques de antecedentes tienen tags + `Alergias` activa, `Ocupación` se comprime a ~280–320 px y 200 caracteres se estiran a 5–6 líneas (~90 px), aumentando la altura total del header fijo; además requiere `useLayoutEffect` + `ResizeObserver` y limpieza de `height: auto`.
*   **Reason for Rejection**: Rejected by author: se priorizó permitir wrap limpio a 2da fila a ancho completo (menor altura total) y CSS Grid Mirror sin JS de medición.

### Alternative B: `field-sizing: content` en CSS puro

*   **Pros**: Implementación mínima en CSS para auto-ajuste de `<textarea>`.
*   **Cons**: Soporte incompleto fuera de Chromium/Edge (riesgo de recorte en Firefox y Safari).
*   **Reason for Rejection**: Descartada como solución única por compatibilidad inconsistente entre navegadores.

### Alternative C: Mantener `<input type="text">` de 1 línea con tooltip/popover al hover

*   **Pros**: Mantiene siempre la altura mínima de 1 fila en el header fijo.
*   **Cons**: Obliga a hacer hover o clic para leer la ocupación/hobbies del paciente.
*   **Reason for Rejection**: Rejected by author: incumple el requisito de leer el texto completo de un vistazo en reposo.

### Alternative D: Convertir `ocupacion` en selector de etiquetas (`TagSelectorPopover`)

*   **Pros**: Uniformidad visual con `Antec. Oculares`, `Antec. Generales` y `Medicación`.
*   **Cons**: Requiere catálogo/migración y restringe la flexibilidad clínica para describir ocupaciones y hobbies concretos.
*   **Reason for Rejection**: Rejected by author: `ocupacion` debe seguir siendo texto libre puro.

--------------------------------------------------------------------------------

## Non-Functional Requirements

*   **Performance & Rendering:** Cero `ResizeObserver`, cero mediciones `scrollHeight` por JS y cero re-renders adicionales ante resize de ventana o cambio de tags vecinos (el navegador resuelve la altura en el mismo ciclo de layout vía CSS Grid).
*   **Compatibility:** Funciona de forma consistente en Chromium, Firefox y Safari (CSS Grid estándar sin depender de `field-sizing: content`).
*   **Data Safety:** No altera la persistencia en backend ni trunca automáticamente registros legacy con más de 200 caracteres al abrir una historia clínica (solo limita nueva entrada con `maxLength={200}` y contiene el alto con `max-h-[68px]` + `overflow-y-auto`).
*   **Rollout & Rollback:** Cambio estrictamente frontend en 2 componentes; rollback inmediato revirtiendo el commit.

--------------------------------------------------------------------------------

## Detailed Implementation Plan

### Target Files to Create/Modify

#### 1. `frontend/src/components/historia-clinica/TagSelectorPopover.tsx` (Modify)

*   **Type / Scope**: React Client Component (props opt-in).
*   **Proposed Changes**:
    *   Agregar dos props opcionales a `TagSelectorPopoverProps`:
        *   `compact?: boolean` (default `false`): cuando es `true`, cambia el wrapper raíz de `relative w-full` a `relative w-auto max-w-full` y agrega `whitespace-nowrap` al `<span>` del placeholder vacío.
        *   `popoverAlign?: 'left' | 'right'` (default `'left'`): cuando es `'right'`, posiciona el popover `w-[330px]` con `{ top: '100%', right: 0 }` en lugar de `{ top: '100%', left: 0 }`.
*   **Rationale**: Permite compactar los 3 selectores de antecedentes en `HeaderPacienteFijo` y evitar clipping del popover de `Medicación` en `1280px` sin modificar ningún otro llamador en la HCE.

#### 2. `frontend/src/components/historia-clinica/HeaderPacienteFijo.tsx` (Modify)

*   **Type / Scope**: React Client Component (barra superior fija de Historia Clínica).
*   **Proposed Changes**:
    *   Agregar estado local `const [ocupacionEnfocada, setOcupacionEnfocada] = useState(false)`.
    *   Cambiar el contenedor de la fila de antecedentes (`L150`) de `flex items-center gap-2 flex-wrap xl:flex-nowrap` a `flex items-start gap-2 flex-wrap`.
    *   En los 3 bloques de antecedentes:
        *   `Antec. Oculares`: wrapper `flex-initial max-w-[300px]` y prop `compact` en `TagSelectorPopover`.
        *   `Antec. Generales`: wrapper `flex-initial max-w-[260px]` y prop `compact` en `TagSelectorPopover`.
        *   `Medicación`: wrapper `flex-initial max-w-[280px]` y props `compact popoverAlign="right"` en `TagSelectorPopover`.
    *   Reemplazar el bloque de `Ocupación` (`L230–243`) por:
        *   Wrapper exterior `flex-1 min-w-[240px] flex items-start gap-1.5 px-2 py-1 rounded border border-[#dde6ec] focus-within:border-[#0e7c86] bg-white transition-colors`.
        *   Label `Ocup.:` con `pt-[3px]` alineado a la primera línea.
        *   Contenedor `grid flex-1 min-w-0` con:
            *   `div` espejo invisible (`aria-hidden="true"`, `col-start-1 row-start-1`, `whitespace-pre-wrap break-words`, `text-xs font-semibold leading-[1.35]`, `max-h-[68px] overflow-hidden invisible pointer-events-none`) renderizando `(historia.ocupacion || '') + '\u200b'`.
            *   `<textarea>` (`rows={1}`, `maxLength={200}`, `col-start-1 row-start-1`, `w-full bg-transparent outline-none resize-none`, `text-xs font-semibold text-[#16323f] leading-[1.35]`, `max-h-[68px] overflow-y-auto`, mismo `placeholder="ocupación / hobbies..."`).
        *   `onKeyDown`: ante `e.key === 'Enter'`, `e.preventDefault()` y `e.currentTarget.blur()`.
        *   `onChange`: normaliza `\r?\n+` a espacio antes de invocar `onUpdateHistoria({ ocupacion })`.
        *   `onFocus` / `onBlur`: actualiza `ocupacionEnfocada`.
        *   Contador discreto `{len}/200` visible solo si `ocupacionEnfocada && len >= 150`.
*   **Rationale**: Cumple todos los objetivos de lectura en reposo, expansión hacia la izquierda, wrap limpio en 2da fila y contención vertical sin JS de medición ni cambios en backend/DB.

### Verification Plan

*   **Typecheck:** `Push-Location frontend; npx tsc --noEmit; Pop-Location`
*   **Build:** `Push-Location frontend; npm run build; Pop-Location`
*   **Validación visual manual (1280×720 y 1440×900):**
    *   Escenario 1: 3 bloques vacíos + `Ocupación` vacía (1 fila, placeholders sin partirse).
    *   Escenario 2: 3 bloques vacíos + `Ocupación` de 200 caracteres (1 fila o 2 líneas compactas, texto completo legible sin clic ni scroll).
    *   Escenario 3: 3 bloques con 1–2 tags + `Ocupación` media (verificar alineación superior `items-start` y contador solo con foco ≥150 chars).
    *   Escenario 4: `Alergias` activa + 3 bloques con 5+ tags + `Ocupación` de 200 caracteres (`Ocupación` baja a 2da fila a ancho completo; popover de `Medicación` alineado a la derecha sin clipping).
    *   Escenario 5: texto legacy >200 caracteres (verificar `max-h-[68px]` + scroll vertical interno sin truncar al abrir) y tecla `Enter` (quita foco sin insertar salto de línea).

--------------------------------------------------------------------------------

*Drafted with EGM*
