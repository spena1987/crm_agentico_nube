# Fix definitivo de layout, scroll interno y colapso del Sidebar

* **Author:** malko
* **Date:** 2026-12-27

## Overview

El sidebar de escritorio en [Navigation.tsx](file:///d:/Github/crm_agentico_nube/frontend/src/components/Navigation.tsx) falla en tres puntos estructurales verificados en el código:

1. **Desborde vertical y recorte del footer:** El `<aside>` (`Navigation.tsx:722`) usa `h-[100dvh] sticky top-0` dentro de un contenedor flex `flex-1 min-h-0 overflow-hidden` ([AppLayoutWrapper.tsx](file:///d:/Github/crm_agentico_nube/frontend/src/components/AppLayoutWrapper.tsx#L66)) que ya descontó `GlobalTopBar` (`h-12`, 48px) y, si hay alerta activa, `UrgentSurgeryGlobalBanner` (~44–48px). El sidebar mide entre 48px y ~96px más que el espacio disponible y su footer (usuario, cambio de clave, ayuda, logout) queda recortado por el padre.
2. **Ausencia de scroll independiente en `<nav>`:** `sidebarContent` (`Navigation.tsx:419-676`) usa `flex flex-col justify-between` con un wrapper interno `<div className="flex flex-col">` sin `flex-1 min-h-0 overflow-hidden`. Como los tres submenús (`quirofanoMenuOpen`, `asesoriaMenuOpen`, `opticaMenuOpen`) inicializan en `true` (`Navigation.tsx:125-127`), la lista supera el alto útil en laptops de 768px y empuja el footer fuera de la pantalla sin permitir scrollear.
3. **Desplazamiento horizontal al colapsar/expandir:** `<aside>` anima en flujo con `transition-all duration-200` entre `w-16` (64px) y `w-56 xl:w-60` (224–240px). Como `<main>` es `flex-1 min-w-0` y el Dashboard (`/`, `page.tsx:293`) usa `w-full max-w-7xl mx-auto p-4 sm:p-6 md:p-8`, en pantallas de 1280–1536px el ancho de `<main>` cruza el umbral de `max-w-7xl` frame a frame durante 200ms, generando reflow horizontal visible y recálculo continuo de gráficos y tablas.

## Analysis

### 1. Contradicción principal: `overflow-y-auto` en `<nav>` vs. tooltips `absolute left-full`

* **Hallazgo (`Navigation.tsx:603-613`):** Los tooltips en modo colapsado son `<span className="absolute left-full ml-3 ... opacity-0 group-hover:opacity-100 z-50 whitespace-nowrap">` dentro de cada `<Link>` en `<nav>`.
* **Causa CSS:** Declarar `overflow-y: auto` en `<nav>` fuerza que `overflow-x` compute a `auto` o `hidden`, nunca `visible`.
* **Riesgo:** Si solo se agrega `flex-1 min-h-0 overflow-y-auto overflow-x-hidden` a `<nav>`, todos los tooltips colapsados dejan de verse porque quedan recortados dentro de los 64px de ancho.
* **Resolución:**
  * **Opción completa:** Extraer el tooltip fuera de `<nav>` como un nodo `position: fixed` posicionado con `getBoundingClientRect()` en `onMouseEnter`/`onFocus` y ocultado en `onMouseLeave`/`onScroll`. Evita clipping y conserva badges numéricos.
  * **Opción mínima:** Usar únicamente el atributo nativo `title` (ya presente en `Navigation.tsx:565`) y eliminar el `<span>` absoluto.

### 2. Contradicción secundaria: `.panel-scroll` y centrado en `w-16`

* **Hallazgo ([globals.css](file:///d:/Github/crm_agentico_nube/frontend/src/app/globals.css#L59-L63)):** `.panel-scroll` declara `scrollbar-gutter: stable`.
* **Edge case:** En un sidebar colapsado de `64px` (`w-16`), `scrollbar-gutter: stable` reserva permanentemente `6px` (`::-webkit-scrollbar` en `globals.css:85-88`) aunque no haya scroll. Los íconos centrados quedan corridos 3px a la izquierda.
* **Mitigación:** No reusar `.panel-scroll` en `<nav>`. Usar `overflow-y-auto overflow-x-hidden` con scrollbar fino sin `scrollbar-gutter: stable`.

### 3. Submenús colapsados por defecto y patrón acordeón

* **Estado actual (`Navigation.tsx:125-127`):** Tres `useState(true)` independientes que abren 11 sub-ítems desde el primer render.
* **Cambio propuesto:** Unificar en `openGroup: string | null` (acordeón: máximo un grupo abierto a la vez).
  * Estado inicial derivado de `pathname` mediante `getActiveGroupForPath(pathname)`.
  * `useEffect([pathname])` para abrir el grupo correspondiente al navegar a una sub-ruta, permitiendo que el usuario cierre manualmente el grupo activo sin que se reabra en el siguiente render.
  * Derivar `isGroupActive` dinámicamente de `item.subItems` en lugar de los `if` fijos de `Navigation.tsx:457-472`.
  * Agregar `aria-expanded={isMenuOpen}` al botón de cada grupo.
* **Edge case en modo colapsado:** Hoy los ítems con `subItems` se renderizan como un `<Link>` simple hacia `item.href` sin acceso directo a sus sub-rutas mientras la barra está colapsada.

### 4. Hallazgos colaterales verificados en código

* `UrgentSurgeryGlobalBanner.tsx:96` no tiene `shrink-0` en su contenedor raíz; en viewports bajos Flexbox puede comprimir el banner verticalmente.
* En modo colapsado (`Navigation.tsx:565, 579-586`), se muestra el punto pulsante para `chat` y `asesoria`, pero falta el indicador para `unreadOpticaCount` (y tampoco figura en `title`).
* `isCollapsed` inicializa en `false` y lee `localStorage` recién en `useEffect` (`Navigation.tsx:266-272`), generando un salto inicial si el usuario tenía la barra colapsada o en pantallas `<1280px`.
* El drawer móvil (`Navigation.tsx:705`) reutiliza `sidebarContent`, así que hereda automáticamente el header/footer fijos y el scroll interno en `<nav>`. El botón `X` en `absolute top-3 right-3` carece de `z-10`.

## Goals vs. Non-Goals

* **In-Scope Goals:**
  * `<aside>` ocupa exactamente `h-full` del contenedor inferior a `UrgentSurgeryGlobalBanner` + `GlobalTopBar`, sin recorte del footer en cualquier viewport (720px, 768px, 1080p).
  * Cabecera del logo y footer de usuario siempre fijos (`shrink-0`); únicamente `<nav>` hace scroll (`flex-1 min-h-0 overflow-y-auto overflow-x-hidden`).
  * Los tres submenús arrancan colapsados salvo el grupo de la ruta activa, en modo acordeón.
  * Los tooltips del modo colapsado no quedan recortados por el overflow de `<nav>`.
  * Eliminar el reflow/desplazamiento horizontal perceptible en `/` al alternar el colapso de la barra lateral.
  * Agregar `shrink-0` a `UrgentSurgeryGlobalBanner` y badge de Óptica en modo colapsado.
* **Out-of-Scope Non-Goals:**
  * Rediseñar estética, colores o jerarquía de ítems del menú.
  * Agregar popovers flotantes con sub-rutas al hacer hover en modo colapsado (posible iteración futura).
  * Refactorizar permisos, suscripciones Realtime o el modal de contraseña dentro de `Navigation.tsx`.
  * Eliminar el flash SSR/CSR de `localStorage` para `isCollapsed` en este cambio.

## Alternatives Weighed

| Alternativa | Descripción | Shifting en `/` | Pros | Contras / Riesgo |
| :--- | :--- | :--- | :--- | :--- |
| **A. Rail fijo `w-16` + overlay en desktop** | `<aside>` en flujo mide siempre `w-16`. Al expandir, se despliega un panel overlay `w-56 xl:w-60` con sombra por encima de `<main>`. | **Cero.** `<main>` nunca cambia de ancho. | Elimina el desplazamiento horizontal de raíz en todas las vistas y gráficos. | El panel expandido tapa 160–176px del borde izquierdo de `<main>`; no convive lado a lado sin cubrir contenido. |
| **B. In-flow sin animación (`snap`)** | Mantener `<aside>` en flujo flex (`w-16` ↔ `w-56 xl:w-60`) quitando `transition-all duration-200`. | **1 salto único** (elimina el jank de 200ms y recálculos continuos de gráficos). | Cambio de 1 línea. El sidebar abierto nunca tapa tablas ni gráficos. | No elimina el desplazamiento horizontal de `<main>`, solo lo hace instantáneo. |
| **C. In-flow con `transition-[width]` + `contain: layout`** | Acotar transición a `width` y aislar `<main>` con `contain: layout`. | **No lo resuelve.** | Reduce marginalmente trabajo de layout externo. | `<main>` sigue cambiando de ancho frame a frame y `max-w-7xl mx-auto` sigue moviéndose. Descartada como solución principal. |
| **D. Híbrida (Rail + Overlay + Pin opcional)** | Rail `w-16` con overlay por defecto y botón "fijar" para pasar a in-flow instantáneo en monitores anchos. | **Cero** en uso normal; 1 salto solo al fijar/desfijar. | Combina A y B. | Mayor complejidad de estado y UX; excede el alcance de un fix puntual. |

## Key Decisions & Staging for Next Steps

1. **Decisión pendiente de producto (malko):** Elegir entre **Alternativa A** (rail `w-16` fijo + expansión overlay, cero shift pero tapa borde izquierdo) vs. **Alternativa B** (in-flow instantáneo sin `transition-all`, no tapa contenido pero produce un único salto de ancho).
2. **Decisión sobre tooltips colapsados:** Elegir entre tooltip `position: fixed` calculado con `getBoundingClientRect()` (mantiene diseño actual y badges sin recorte) vs. `title` nativo del navegador (mínimo código).
3. **Cambios independientes listos para implementar:**
   * `UrgentSurgeryGlobalBanner.tsx:96`: agregar `shrink-0`.
   * `Navigation.tsx:722`: cambiar `<aside>` de `h-[100dvh] sticky top-0` a `h-full`.
   * `Navigation.tsx:419-676`: `sidebarContent` con `h-full flex flex-col min-h-0 overflow-hidden select-none`; quitar wrapper intermedio `<div className="flex flex-col">`; cabecera `shrink-0`, `<nav>` `flex-1 min-h-0 overflow-y-auto overflow-x-hidden` (sin `scrollbar-gutter: stable`), footer `shrink-0`.
   * `Navigation.tsx:125-127, 457-480`: unificar los 3 `useState(true)` en `openGroup: string | null` inicializado según `pathname`, con `useEffect([pathname])`, detección dinámica desde `subItems` y `aria-expanded`.
   * `Navigation.tsx:565, 579-586`: sumar badge e indicador en `title` para `unreadOpticaCount` en modo colapsado.
   * `Navigation.tsx:705`: agregar `z-10` al botón `X` del drawer móvil.
4. **Plan de verificación:** Probar en `1366x768`, `1280x720`, `1440x900`, `1920x1080` y `<1024px`, con y sin `UrgentSurgeryGlobalBanner`, comprobando footer siempre visible, scroll solo en `<nav>`, un único submenú abierto a la vez, tooltips visibles al scrollear colapsado y comportamiento de `/` al alternar colapso.
