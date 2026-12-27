# Fix definitivo de layout, scroll interno y colapso del Sidebar

*   **Author:** malko
*   **Status:** Draft
*   **Date:** 2026-12-27

--------------------------------------------------------------------------------

## Overview

Este documento define el diseño técnico para corregir los defectos de layout vertical, scroll y colapso en la barra lateral de navegación (`Navigation.tsx`) y su integración con el shell autenticado (`AppLayoutWrapper.tsx`, `UrgentSurgeryGlobalBanner.tsx`, `globals.css`).

La solución fija la altura de la barra lateral al espacio real disponible debajo de las barras superiores, aísla el scroll únicamente en `<nav>` para mantener visibles en todo momento la cabecera y los datos del usuario, unifica los submenús en un acordeón colapsado por defecto salvo la ruta activa, adopta un rail fijo de `64px` (`w-16`) con expansión superpuesta en escritorio para eliminar cualquier desplazamiento horizontal del contenido principal, y extrae los tooltips colapsados a un nodo `position: fixed` para evitar recortes por `overflow`.

## The Problem

En el estado actual de producción existen tres fallos estructurales verificados en código:

1.  **Recorte vertical del footer de usuario:** En [AppLayoutWrapper.tsx](file:///d:/Github/crm_agentico_nube/frontend/src/components/AppLayoutWrapper.tsx#L49-L73), `<Navigation />` y `<main>` comparten un contenedor `flex-1 min-h-0 overflow-hidden` ubicado debajo de `UrgentSurgeryGlobalBanner` y `GlobalTopBar` (`h-12`, 48px). Sin embargo, el `<aside>` de escritorio en [Navigation.tsx](file:///d:/Github/crm_agentico_nube/frontend/src/components/Navigation.tsx#L722) declara `h-[100dvh] sticky top-0`. Esto fuerza a la barra lateral a medir entre 48px y ~96px más que su contenedor padre, recortando el bloque inferior donde figuran el usuario, cambio de contraseña, acceso a ayuda y cierre de sesión.
2.  **Crecimiento descontrolado sin scroll interno:** Dentro de `sidebarContent`, ni el contenedor superior ni `<nav>` definen `flex-1 min-h-0 overflow-y-auto`. Además, los tres grupos desplegables (`quirofanoMenuOpen`, `asesoriaMenuOpen`, `opticaMenuOpen`) inicializan en `true`, renderizando 11 sub-ítems desde el primer montaje. En pantallas de altura media o baja (ej. laptops `1366x768` o `1280x720`), el listado empuja el footer fuera del área visible sin posibilidad de desplazarse.
3.  **Desplazamiento horizontal en `/` al alternar colapso:** El `<aside>` alterna su ancho en flujo entre `w-16` (64px) y `w-56 xl:w-60` (224–240px) con `transition-all duration-200`. Al compartir fila flex con `<main>` (`flex-1 min-w-0`), cada toggle redimensiona `<main>` frame a frame y provoca reflow visible en los gráficos y tarjetas del Dashboard principal (`max-w-7xl mx-auto` en pantallas de 1280–1536px).

Adicionalmente, el contenedor raíz de `UrgentSurgeryGlobalBanner.tsx` carece de `shrink-0`, el contador de mensajes sin leer de Óptica Vortix no aparece cuando la barra está colapsada, y el botón `X` del drawer móvil carece de `z-10`.

## Goals

*   La barra lateral de escritorio ocupa exactamente `h-full` del contenedor inferior a `UrgentSurgeryGlobalBanner` y `GlobalTopBar`, sin recorte inferior en viewports de `1280x720`, `1366x768`, `1440x900` y `1920x1080` (con y sin banner de urgencias visible).
*   La cabecera del logo y el footer de usuario permanecen siempre fijos y clickeables (`shrink-0`); únicamente `<nav>` desplaza verticalmente (`flex-1 min-h-0 overflow-y-auto overflow-x-hidden`).
*   Los tres submenús (`Asesoramiento`, `Quirófano`, `Óptica Vortix`) inician colapsados salvo el grupo que coincide con la ruta actual, operando en modo acordeón (máximo un grupo expandido a la vez).
*   Alternar el colapso/expansión de la barra lateral en escritorio produce **cero** desplazamiento horizontal y **cero** recálculo de ancho en `<main>` y en los gráficos de `/` (rail fijo `w-16` en flujo + panel overlay `w-56 xl:w-60` al expandir).
*   Los tooltips del modo colapsado siguen visibles con estilo y badges numéricos, posicionados con `position: fixed` mediante `getBoundingClientRect()` para no quedar recortados por `overflow-y: auto` en `<nav>`.
*   `UrgentSurgeryGlobalBanner` mantiene su altura sin compresión (`shrink-0`), el modo colapsado muestra el indicador de `unreadOpticaCount`, y el botón de cierre del drawer móvil queda por encima del contenido (`z-10`).

## Non-Goals

*   Rediseñar paleta visual, tipografía o jerarquía de rutas del CRM.
*   Agregar popovers flotantes con sub-rutas al pasar el mouse sobre íconos de grupos cuando la barra está colapsada (queda documentado como mejora futura).
*   Refactorizar permisos (`usePermissions`), suscripciones Realtime de no leídos o el modal de cambio de contraseña dentro de `Navigation.tsx`.
*   Resolver el flash inicial SSR/CSR por lectura de `localStorage` en `isCollapsed` dentro de este cambio.

## Open Questions

*   *(Sin preguntas abiertas críticas.)* El cierre del panel overlay en escritorio se diseña con botón de colapso (`ChevronLeft`), tecla `Escape`, clic fuera del panel (en el área de `<main>`) y al navegar a un enlace interno.

## Technical Plan (Architecture)

### 1. Jerarquía vertical del shell (sin recorte inferior)

El shell autenticado ya reserva la altura exacta del viewport en `AppLayoutWrapper.tsx` (`h-[100dvh] flex flex-col overflow-hidden`). El defecto ocurría porque `UrgentSurgeryGlobalBanner` no tenía `shrink-0` y el `<aside>` de escritorio ignoraba el alto de su fila flex al declarar `h-[100dvh]`.

```text
+-------------------------------------------------------------------+
| AppLayoutWrapper: div.flex.flex-col.h-[100dvh].overflow-hidden    |
|  +-------------------------------------------------------------+  |
|  | UrgentSurgeryGlobalBanner (shrink-0)                        |  |
|  +-------------------------------------------------------------+  |
|  | GlobalTopBar (h-12 shrink-0)                                |  |
|  +-------------------------------------------------------------+  |
|  | Row: div.flex.flex-1.min-h-0.min-w-0.overflow-hidden        |  |
|  |  +--------+----------------------------------------------+  |  |
|  |  | <aside>| <main className="flex-1 min-w-0 min-h-0      |  |  |
|  |  | w-16   |                  h-full panel-scroll">       |  |  |
|  |  | h-full |                                              |  |  |
|  |  |shrink-0|   (Ancho inmóvil: nunca cambia al expandir   |  |  |
|  |  |relative|    ni colapsar la barra lateral)             |  |  |
|  |  |  +----------------------+                             |  |  |
|  |  |  | Overlay (!isCollapsed|                             |  |  |
|  |  |  | absolute inset-y-0   |                             |  |  |
|  |  |  | left-0 w-56 xl:w-60  |                             |  |  |
|  |  |  | z-40 shadow-2xl      |                             |  |  |
|  |  |  +----------------------+                             |  |  |
|  |  +--------+----------------------------------------------+  |  |
|  +-------------------------------------------------------------+  |
+-------------------------------------------------------------------+
```

Con `absolute inset-y-0 left-0` dentro del `<aside className="hidden lg:block relative w-16 h-full shrink-0 z-30">`:

*   El panel expandido hereda automáticamente la altura exacta disponible debajo de `UrgentSurgeryGlobalBanner` y `GlobalTopBar`, sin cálculos JS de `top` ni `calc(100dvh - 48px)`.
*   `<main>` conserva su ancho computado intacto en todo momento (`0px` de desplazamiento horizontal y cero re-render de gráficos/tablas en `/`).
*   El panel expandido incorpora `border-r border-[var(--border)] bg-[var(--card)] shadow-2xl` para diferenciarse visualmente del contenido superpuesto.
*   El z-index del overlay (`z-40`) queda por debajo de modales globales (`z-50`) y por encima de los controles internos de `<main>`.

### 2. Estructura interna fija/scrolleable (`sidebarContent`)

Tanto el panel de escritorio (colapsado y expandido) como el drawer móvil reutilizan el mismo árbol flex:

```text
sidebarContent: div.h-full.flex.flex-col.min-h-0.overflow-hidden.select-none
  ├── Header (logo + botón expandir/colapsar): shrink-0
  ├── <nav>: flex-1 min-h-0 overflow-y-auto overflow-x-hidden nav-scroll
  └── Footer (avatar, nombre, rol, clave, ayuda, logout): shrink-0
```

*   Se elimina el wrapper intermedio `<div className="flex flex-col">` que agrupaba cabecera y `<nav>`.
*   Se agrega una clase utilitaria `.nav-scroll` en `globals.css` con scrollbar fino (`4px`–`6px`) y **sin** `scrollbar-gutter: stable`. De ese modo los íconos centrados en el rail de `64px` no se corren hacia la izquierda cuando no hay desborde.
*   El botón de cierre (`X`) del drawer móvil recibe `z-10` para quedar siempre sobre la cabecera del logo.

### 3. Submenús en modo acordeón

Los tres estados booleanos independientes (`quirofanoMenuOpen`, `asesoriaMenuOpen`, `opticaMenuOpen`, todos inicializados en `true`) se reemplazan por un único estado:

*   `openGroup: string | null`, cuyo valor inicial se calcula con la función pura `getActiveGroupForPath(pathname)` (retorna el `code` del grupo si `pathname` coincide con alguno de sus `subItems`, o `null` en caso contrario).
*   Un `useEffect([pathname])` sincroniza `openGroup` al cambiar de ruta para desplegar automáticamente el grupo correspondiente a la nueva vista. El usuario puede cerrar manualmente el grupo activo (`prev === item.code ? null : item.code`) sin que un re-render lo reabra.
*   `isGroupActive` se deriva dinámicamente evaluando `item.subItems.some(...)` en lugar de los `if` fijos por código.
*   El botón de cada grupo incorpora `aria-expanded={isMenuOpen}`.

### 4. Tooltips `position: fixed` en modo colapsado

Como `<nav>` tendrá `overflow-y-auto overflow-x-hidden`, los actuales `<span className="absolute left-full ml-3">` quedarían recortados horizontalmente.

Para resolverlo sin renunciar a los badges numéricos ni al estilo visual oscuro:

*   Se mantiene un único estado `collapsedTooltip: { label: string; badge?: number; badgeTone?: 'emerald' | 'purple'; top: number; left: number } | null` en `Navigation`.
*   Cada `<Link>` en modo colapsado dispara `showCollapsedTooltip(e.currentTarget, ...)` en `onMouseEnter` y `onFocus` usando `getBoundingClientRect()` (`top = rect.top + rect.height / 2`, `left = rect.right + 12`).
*   Se limpia en `onMouseLeave`, `onBlur`, en el evento `onScroll` de `<nav>`, y siempre que `isCollapsed` pase a `false`.
*   El nodo flotante se renderiza fuera de `<aside>` (a nivel raíz de `<Navigation />`) con `fixed z-[60] pointer-events-none -translate-y-1/2`, por lo que ningún `overflow` del rail o de `<nav>` puede recortarlo.
*   En modo colapsado también se agrega el punto pulsante y conteo en tooltip/`title` para `unreadOpticaCount` (que hoy faltaba).

### 5. Gestión del ciclo de vida del overlay en escritorio

*   El estado `isCollapsed` conserva la persistencia en `localStorage` (`crm_sidebar_collapsed`) y el comportamiento por defecto en desktop (`true` en modo rail para no tapar contenido al cargar, o según preferencia guardada).
*   En modo overlay (`!isCollapsed` en `>=1024px`):
    *   Se registra un listener de tecla `Escape` que colapsa el panel.
    *   Un clic fuera del `<aside>` (en un backdrop transparente `lg:block fixed inset-0 z-20` o listener `mousedown`) colapsa el panel.
    *   Hacer clic en un `<Link>` de navegación dentro del overlay colapsa el panel para dejar visible el contenido de la ruta destino.

## Critical User Journeys (CUJs)

### CUJ 1: Usuario en laptop `1366x768` o `1280x720` con o sin banner de urgencias

*   **Given:** Un usuario autenticado abre el Dashboard (`/`) con `GlobalTopBar` visible (y opcionalmente `UrgentSurgeryGlobalBanner` activo).
*   **When:** La página termina de renderizar y el usuario expande el grupo más largo (`Óptica Vortix`, 6 sub-ítems).
*   **Then:** La cabecera del logo y el footer con los datos del usuario, cambio de contraseña, ayuda y cierre de sesión permanecen completamente visibles y clickeables. Solo el área `<nav>` muestra barra de desplazamiento vertical.

### CUJ 2: Alternar expansión/colapso en la página principal (`/`)

*   **Given:** El usuario se encuentra en `/` en un monitor de escritorio (`>=1024px`) con el rail de `64px` (`w-16`).
*   **When:** Hace clic en el botón para expandir la barra lateral y luego en colapsarla.
*   **Then:** El ancho, posición y gráficos de `<main>` permanecen completamente inmóviles (`0px` de desplazamiento horizontal). El panel expandido (`w-56 xl:w-60`) se superpone con sombra al borde izquierdo de `<main>` sin provocar reflow.

### CUJ 3: Hover sobre íconos en modo colapsado con scroll activo

*   **Given:** La barra lateral está colapsada (`w-16`) en una pantalla baja donde `<nav>` tiene scroll vertical activo.
*   **When:** El usuario desplaza `<nav>` hacia abajo y pasa el cursor sobre `Chats / WhatsApp` u `Óptica Vortix`.
*   **Then:** El tooltip oscuro con el nombre del módulo y su contador de no leídos aparece alineado a la derecha del ícono, completamente visible por fuera del borde del rail y sin recortarse por el scroll.

### CUJ 4: Navegación entre grupos de submenús (acordeón)

*   **Given:** El usuario está en `/` (ningún grupo expandido inicialmente).
*   **When:** Navega a `/optica-vortix/chat` o abre manualmente `Quirófano` y luego `Asesoramiento`.
*   **Then:** Al navegar a `/optica-vortix/chat`, únicamente `Óptica Vortix` queda expandido. Al abrir `Asesoramiento`, `Quirófano` se colapsa automáticamente. El usuario puede cerrar manualmente el grupo activo sin que se reabra en el siguiente render.

## Alternatives Considered

### Alternative B: Sidebar en flujo sin animación (`snap`)

*   **Mechanism:** Mantener `<aside>` en el flujo flex (`w-16` ↔ `w-56 xl:w-60`), eliminando únicamente `transition-all duration-200` para cambiar de ancho en un solo frame.
*   **Pros:** Cambio mínimo en CSS. Cuando el menú está expandido, no se superpone ni cubre el borde izquierdo de tablas o gráficos en `<main>`.
*   **Cons:** Aunque elimina el arrastre de 200ms y los múltiples recálculos de gráficos durante la transición, `<main>` sigue saltando horizontalmente y recalculando su ancho en cada toggle.
*   **Reason for Rejection:** Rejected by author: se priorizó eliminar por completo el desplazamiento horizontal en `/` (Alternativa A: rail fijo `w-16` + panel overlay).

### Alternative C: Sidebar en flujo con `transition-[width]` y `contain: layout`

*   **Mechanism:** Acotar la transición CSS únicamente a la propiedad `width` y aislar `<main>` con `contain: layout`.
*   **Pros:** Reduce marginalmente la propagación de layout hacia nodos externos.
*   **Cons:** No resuelve el defecto raíz; el ancho computado de `<main>` continúa cambiando frame a frame y el contenedor centrado `max-w-7xl mx-auto` del Dashboard sigue desplazándose durante 200ms.
*   **Reason for Rejection:** Rejected by author: no elimina el desplazamiento visual ni el reflow en `/`.

### Alternative D: Híbrida (Rail + Overlay + botón Pin para fijar en flujo)

*   **Mechanism:** Rail fijo `w-16` con expansión en overlay por defecto y un control adicional de "fijar" que pasa el sidebar a flujo flex en monitores anchos (`>=1536px`).
*   **Pros:** Permite cero shift en uso normal y convivencia lado a lado cuando el usuario la fija explícitamente.
*   **Cons:** Introduce un tercer estado de layout (`collapsed`, `overlay`, `pinned`), mayor lógica de persistencia en `localStorage` y más complejidad en el manejo de eventos y foco.
*   **Reason for Rejection:** Rejected by author: excede el alcance de un fix puntual de layout.

### Alternative E: Reemplazar tooltips flotantes por atributo nativo `title`

*   **Mechanism:** Eliminar los `<span className="absolute left-full ml-3">` y depender únicamente del atributo HTML `title` en cada `<Link>` colapsado.
*   **Pros:** Cero código de posicionamiento en JavaScript y cero riesgo de clipping por `overflow-y: auto`.
*   **Cons:** Retardo fijo del navegador al aparecer, apariencia variable según el sistema operativo y pérdida de los badges numéricos visuales dentro del tooltip.
*   **Reason for Rejection:** Rejected by author: se eligió mantener tooltip personalizado mediante `position: fixed` y `getBoundingClientRect()` para conservar estilo e indicadores numéricos sin clipping.

--------------------------------------------------------------------------------

## Non-Functional Requirements

*   **Accesibilidad y teclado:** Cada botón de grupo expone `aria-expanded={isMenuOpen}`. Los enlaces colapsados activan el tooltip tanto en `mouseenter` como en `focus`. La tecla `Escape` cierra el panel overlay en escritorio.
*   **Rendimiento:** Al no alterar el ancho de `<main>` en escritorio, alternar el panel lateral evita recalcular layout de gráficos (Recharts) y tablas pesadas en `/`. El listener de `Escape` y `mousedown` solo se registra cuando el overlay está abierto.
*   **Compatibilidad / Rollback:** Sin cambios en APIs de backend ni esquemas de base de datos. Revertir el commit restaura el comportamiento anterior sin migraciones.

--------------------------------------------------------------------------------

### Future Improvements

*   **Popover de sub-rutas en modo colapsado:** Mostrar un menú flotante con las sub-rutas (`Agenda & Slots`, `Pizarra en Vivo`, `Cálculo de LIO`, etc.) al hacer hover o clic sobre un grupo mientras la barra está en rail `w-16`.
*   **Mitigación del flash SSR/CSR de `isCollapsed`:** Evitar el salto inicial cuando `localStorage` contiene un estado distinto al valor inicial antes de la hidratación.

--------------------------------------------------------------------------------

## Detailed Implementation Plan

### Target Files to Modify

#### 1. [UrgentSurgeryGlobalBanner.tsx](file:///d:/Github/crm_agentico_nube/frontend/src/components/notifications/UrgentSurgeryGlobalBanner.tsx) (Modify)

*   **Type / Scope:** React Client Component (Banner superior global).
*   **Proposed Changes:**
    *   Agregar `shrink-0` al contenedor raíz del banner para impedir que Flexbox lo comprima verticalmente en viewports de poca altura (`<=768px`), garantizando que la altura disponible para la fila inferior (`Navigation` + `main`) se calcule de forma exacta.

#### 2. [globals.css](file:///d:/Github/crm_agentico_nube/frontend/src/app/globals.css) (Modify)

*   **Type / Scope:** Estilos globales Tailwind/CSS.
*   **Proposed Changes:**
    *   Agregar la clase utilitaria `.nav-scroll` (`overflow-y: auto; overflow-x: hidden;` con scrollbar fino opcional de `4px`–`6px`) **sin** `scrollbar-gutter: stable`. Esto evita que el rail colapsado (`w-16`) reserve `6px` permanentes y descentre los íconos cuando no hay scroll activo.
    *   Mantener `.panel-scroll` sin cambios para `<main>` y otros paneles.

#### 3. [Navigation.tsx](file:///d:/Github/crm_agentico_nube/frontend/src/components/Navigation.tsx) (Modify)

*   **Type / Scope:** React Client Component (Sidebar desktop colapsable con overlay, drawer móvil, acordeón y tooltips).
*   **Proposed Changes:**
    1.  **Contenedor `<aside>` de escritorio (`Alternativa A: rail fijo + overlay`):**
        *   Reemplazar `h-[100dvh] sticky top-0` y el ancho dinámico en flujo (`w-16` ↔ `w-56 xl:w-60`) por un contenedor reservado fijo en flujo: `<aside ref={asideRef} className="hidden lg:block relative w-16 h-full shrink-0 z-30">`.
        *   Dentro del `<aside>`, renderizar el panel real con `sidebarContent`:
            *   Cuando `isCollapsed === true`: `h-full w-16 bg-[var(--card)] border-r border-[var(--border)]`.
            *   Cuando `isCollapsed === false`: `absolute inset-y-0 left-0 w-56 xl:w-60 z-40 bg-[var(--card)] border-r border-[var(--border)] shadow-2xl` (hereda el alto exacto de la fila inferior a las barras superiores).
        *   Renderizar un backdrop transparente de cierre (`hidden lg:block fixed inset-0 z-20`) cuando `!isCollapsed` o escuchar `mousedown` fuera de `asideRef` y tecla `Escape` para colapsar el panel.
        *   Al hacer clic en cualquier `<Link>` de navegación en escritorio estando el overlay abierto, colapsar el panel (`setIsCollapsed(true)` si se desea vista despejada al navegar) y persistir o no según comportamiento esperado. Nota de contrato: usar un único helper `closeOverlays()` que cierre `mobileOpen`, `collapsedTooltip` y (en desktop overlay) el panel expandido.
    2.  **Estructura interna fija/scrolleable (`sidebarContent`):**
        *   Raíz de `sidebarContent`: `h-full flex flex-col min-h-0 overflow-hidden select-none`.
        *   Eliminar el wrapper intermedio `<div className="flex flex-col">` que agrupaba cabecera y `<nav>`.
        *   Cabecera del logo: agregar `shrink-0`.
        *   `<nav>`: reemplazar `p-3 flex flex-col gap-1 mt-2` por `flex-1 min-h-0 overflow-y-auto overflow-x-hidden nav-scroll p-3 flex flex-col gap-1` y conectar `onScroll={() => setCollapsedTooltip(null)}`.
        *   Footer de usuario: agregar `shrink-0`.
        *   Botón de cierre (`X`) del drawer móvil: agregar `z-10` al contenedor `absolute top-3 right-3`.
    3.  **Acordeón de submenús:**
        *   Reemplazar los tres estados `quirofanoMenuOpen`, `asesoriaMenuOpen` y `opticaMenuOpen` (inicializados en `true`) por un único estado `openGroup: string | null`.
        *   Agregar helper puro `getActiveGroupForPath(currentPath: string | null): string | null` que recorre `allNavItems` con `subItems` y devuelve el `code` del primer grupo cuya sub-ruta coincida (`pathname === sub.href || pathname.startsWith(sub.href + '/')`), o `null`.
        *   Inicializar `openGroup` con `() => getActiveGroupForPath(pathname)`.
        *   Agregar `useEffect(() => { setOpenGroup(getActiveGroupForPath(pathname)) }, [pathname])` para abrir solo el grupo activo al cambiar de ruta sin reabrirlo si el usuario lo colapsa manualmente.
        *   Derivar `isGroupActive` dinámicamente de `item.subItems.some(...)` eliminando los `if` hardcodeados por código (`isQuirofano`, `isAsesoria`, `isOptica` para matching de ruta).
        *   Al hacer clic en el botón del grupo: `setOpenGroup((prev) => (prev === item.code ? null : item.code))`.
        *   Agregar `aria-expanded={isMenuOpen}` al botón del grupo.
    4.  **Tooltips `position: fixed` en modo colapsado:**
        *   Eliminar el `<span className="absolute left-full ml-3 ...">` dentro de cada `<Link>`.
        *   Definir estado `collapsedTooltip: { label: string; badge?: number; badgeTone?: 'emerald' | 'purple'; top: number; left: number } | null`.
        *   Helper `showCollapsedTooltip(el: HTMLElement, item: TooltipPayload)` que lee `el.getBoundingClientRect()` y calcula `top = rect.top + rect.height / 2` y `left = rect.right + 12`.
        *   En cada `<Link>` colapsado: `onMouseEnter`, `onFocus` llaman a `showCollapsedTooltip`; `onMouseLeave`, `onBlur` limpian `collapsedTooltip`.
        *   Limpiar `collapsedTooltip` también cuando `isCollapsed` cambie a `false`.
        *   Renderizar el nodo del tooltip fuera de `<aside>` (a nivel raíz del fragmento de `Navigation`) con `fixed z-[60] pointer-events-none -translate-y-1/2`, usando el mismo estilo oscuro actual (`bg-slate-900 text-white text-xs font-medium rounded-md shadow-lg whitespace-nowrap flex items-center gap-1.5`).
    5.  **Indicador de Óptica Vortix en modo colapsado:**
        *   Agregar `isOptica && unreadOpticaCount > 0` al punto pulsante en el ícono colapsado (junto a `chat` y `asesoria`), al `title` del `<Link>` y al payload de `badge`/`badgeTone` del tooltip `fixed`.

#### 4. [AppLayoutWrapper.tsx](file:///d:/Github/crm_agentico_nube/frontend/src/components/AppLayoutWrapper.tsx) (No structural change / Verify only)

*   **Type / Scope:** Shell autenticado.
*   **Proposed Changes:**
    *   Ningún cambio estructural requerido: la fila interior (`flex flex-1 w-full max-w-full overflow-hidden min-w-0 min-h-0`) y el shell raíz (`h-[100dvh] flex flex-col overflow-hidden`) ya imponen correctamente el límite de altura y ancho una vez corregidos `Navigation.tsx` y `UrgentSurgeryGlobalBanner.tsx`.

### Verification Plan

*   **Compilation / Build & Static Check:**
    *   Ejecutar `npm run build` en `frontend/` para confirmar cero errores de TypeScript/Next.js y linting.
*   **Manual / Browser Verification Matrix:**
    1.  **Viewports:** Probar en `1280x720`, `1366x768`, `1440x900`, `1920x1080` y móvil `<1024px`.
    2.  **Banner activo e inactivo:** Verificar que con `UrgentSurgeryGlobalBanner` visible y oculto, el footer de usuario (avatar, nombre, cambio de clave, ayuda, cerrar sesión) siempre es visible y clickeable.
    3.  **Scroll independiente:** Expandir `Óptica Vortix` (grupo más largo) en `1280x720` y confirmar que solo `<nav>` desplaza verticalmente mientras cabecera y footer permanecen fijos.
    4.  **Rail fijo + overlay en `/`:** Alternar colapsar/expandir en el Dashboard y confirmar `0px` de desplazamiento horizontal en `<main>` y ausencia de redimensionamiento en los gráficos. Confirmar cierre con botón `ChevronLeft`, tecla `Escape`, clic fuera y navegación a un enlace.
    5.  **Tooltips `fixed` con scroll:** En modo colapsado con scroll activo en `<nav>`, hacer scroll y pasar el mouse/foco sobre `Chats / WhatsApp`, `Asesoramiento` y `Óptica Vortix`. Confirmar que el tooltip aparece completo fuera del rail con su contador y desaparece al hacer scroll.
    6.  **Acordeón:** Confirmar que en `/` todos los grupos inician colapsados; al navegar a `/optica-vortix/chat` solo `Óptica Vortix` se abre; al abrir `Quirófano`, `Óptica Vortix` se cierra; al cerrar manualmente el grupo activo, no se reabre solo.
    7.  **Drawer móvil (`<1024px`):** Confirmar header/footer fijos, scroll interno en `<nav>` y botón `X` visible y clickeable (`z-10`).

--------------------------------------------------------------------------------

*Drafted with EGM*
