# Línea Base y Diagnóstico de Rendimiento (`PERF_BASELINE.md`)

**Rama:** `perf/audit-31-mejoras`
**Fecha:** 2026-11-29
**Entorno medido:** Local (Windows, Next.js `14.2.35` production build `next build` + `next start -p 3000`, Lighthouse `13.6.0` móvil simulado).
**Nota sobre datos reales:** No existe instrumentación de Core Web Vitals de usuarios reales (`web-vitals` / Speed Insights / CrUX) ni OpenTelemetry en el repositorio; los datos de laboratorio corresponden a la ruta pública `/login` (las rutas internas requieren sesión activa en Supabase).

---

## 01 / Línea Base Medida

### A. Laboratorio (Lighthouse móvil en `/login`, `http://localhost:3000/login`)
| Métrica | Umbral guía (p75) | Valor medido (Lab) | Estado |
|---|---:|---:|---|
| Performance Score | ≥ 90 (meta interna) | **88 / 100** | Bajo meta |
| FCP | — | **1.7 s** | — |
| LCP | ≤ 2.5 s | **3.8 s** | **Fuera de umbral** |
| TBT (proxy INP lab) | — | **0 ms** | Bueno |
| CLS | ≤ 0.1 | **0.001** | Bueno |
| Speed Index | — | **1.7 s** | — |
| Unused JavaScript | Menor es mejor | **41 KiB** | Mejorable |

### B. Tamaño de Bundle JS (`next build`)
- **First Load JS compartido por todas las rutas:** `87.6 kB` (`chunks/2117` `31.9 kB`, `chunks/fd9d1056` `53.6 kB`, otros `2.1 kB`).
- **Middleware:** `26.8 kB`.
- **Rutas más pesadas (First Load JS):**
  - `/ajustes`: `133 kB` página / **`442 kB`** First Load JS
  - `/` (Dashboard): `142 kB` página / **`432 kB`** First Load JS
  - `/pacientes`: `60.5 kB` página / **`348 kB`** First Load JS
  - `/quirofano-en-vivo`: `48.8 kB` página / **`346 kB`** First Load JS
  - `/chat`: `34 kB` página / **`307 kB`** First Load JS
  - `/optica-vortix/chat`: `28.8 kB` página / **`295 kB`** First Load JS
  - `/pipeline-quirurgico`: `26.3 kB` página / **`235 kB`** First Load JS
  - `/historias-clinicas`: `6.57 kB` página / **`240 kB`** First Load JS
  - `/login`: `4.72 kB` página / **`165 kB`** First Load JS

---

## 02 / Auditoría de los 31 Puntos (6 Capas)

### Capa 01 — Frontend (10 puntos)
| # | Punto | Estado | Evidencia | Impacto | Esfuerzo | Riesgo |
|---:|---|---|---|---|---|---|
| 01 | Skeletons de carga | **Ya está** | `animate-pulse` usado en 101 lugares de `frontend/src` (CLS en `/login`: `0.001`). | — | — | — |
| 04 | Debounce en búsqueda | **Parcial** | Presente en `optica-vortix/chat/page.tsx:338` y `calculo-lio/page.tsx:414`; revisar otros buscadores sin debounce. | Medio | Bajo | Bajo |
| 11 | Dependencias sin usar | **Falta** | `depcheck` detecta `clsx` y `tailwind-merge` sin usar en `frontend/package.json`. | Bajo | Bajo | Bajo |
| 14 | Interfaz optimista | **Parcial** | Aplicable solo a acciones no críticas (p. ej. estados UI de chat/etiquetas); no en pagos/cirugías. | Bajo | Medio | Medio |
| 15 | Lazy loading de imágenes | **Falta** | 0 usos de `next/image`; 11 `<img>` nativos (warnings `@next/next/no-img-element` en `estudios-tecnicos`, `optica-vortix/campanas`, `consentimiento`, `PrestadoresSettingsCard`). | Medio | Bajo | Bajo |
| 21 | Scripts de terceros | **No aplica / Ya está** | 0 `<script>` ni `next/script` de analítica/chat externo en `frontend/src`. | — | — | — |
| 22 | JS dividido por página | **Falta** | 0 usos de `next/dynamic`; `recharts` se importa estáticamente en 3 tabs del dashboard y `jsPDF` en 2 modales (`/` `432 kB`, `/ajustes` `442 kB`). | **Alto** | **Bajo** | **Bajo** |
| 23 | Listas largas virtualizadas | **Falta** | 0 usos de `react-window` o `@tanstack/react-virtual` (relevante para `/chat`, `/pacientes`, `/logs`). | Medio | Medio | Bajo |
| 26 | Re-renders innecesarios | **Parcial** | `useMemo` (113) y `useCallback` (53) presentes, pero solo 1 `React.memo`; requiere Profiler en `/chat` y `/pacientes`. | Medio | Medio | Bajo |
| 29 | Fuentes propias y pocos grosores | **Falta** | `frontend/src/app/globals.css:1` importa Google Fonts externo (`@import url(...)`) bloqueando render en vez de `next/font/google` (explica parte del LCP `3.8 s`). | **Alto** | **Bajo** | **Bajo** |

### Capa 02 — Red (4 puntos)
| # | Punto | Estado | Evidencia | Impacto | Esfuerzo | Riesgo |
|---:|---|---|---|---|---|---|
| 02 | Imágenes WebP/AVIF + `sizes` | **Falta** | 11 `<img>` sin `next/image` (no optimiza formato ni tamaño responsive). | Medio | Bajo | Bajo |
| 06 | Estáticos desde CDN | **Parcial** | Si frontend está en Vercel ya tiene CDN; los `/static/*` servidos vía rewrite desde FastAPI/Railway (`next.config.js:25-28`) no pasan por CDN de Vercel. | Medio | Medio | Bajo |
| 09 | Compresión Brotli / Gzip | **Falta en Backend** | `backend/app/main.py` no configura `GZipMiddleware` para respuestas JSON grandes de API. | **Alto** | **Bajo** | **Bajo** |
| 27 | Caché navegador para estáticos | **Parcial** | Next.js hashea `/_next/static/*`; `StaticFiles` en FastAPI (`/static/*`) no define `Cache-Control: immutable` para assets fijos. | Bajo | Bajo | Bajo |

### Capa 03 — API (5 puntos)
| # | Punto | Estado | Evidencia | Impacto | Esfuerzo | Riesgo |
|---:|---|---|---|---|---|---|
| 03 | Sin llamadas duplicadas | **Falta** | No hay `TanStack Query` ni `SWR` en `frontend/package.json`; las vistas usan `fetch` + `useEffect` directo. | Medio | Medio | Medio |
| 05 | Paginación (`limit`/`cursor`) | **Falta en endpoints clave** | `get_conversaciones_api` (`main.py:1109`) y `listar_todos_presupuestos_api` (`main.py:5646`) sin `limit`/`offset`/`cursor`; `get_whatsapp_logs` (`main.py:919`) sí tiene `limit`. | **Alto** | **Medio** | **Bajo** |
| 12 | Timeout en APIs externas | **Ya está (revisar cobertura)** | 89 ocurrencias de `timeout=` / `AbortSignal` entre `frontend/src` y `backend/app`. | Bajo | Bajo | Bajo |
| 13 | Streaming respuestas IA | **Falta** | 9 llamadas `generate_content(...)` en `backend/app` (`agent.py`, `copilot_service.py`, `ocr_ticket_service.py`, `optica_vortix_service.py`); ninguna usa `generate_content_stream` (nota: en WhatsApp no aplica, en Copiloto web sí mejora UX). | Medio | Medio | Bajo |
| 16 | Peticiones en paralelo | **Ya está (parcial)** | `Promise.all` (26 usos en frontend) y `asyncio.gather` (3 usos en backend). | — | — | — |

### Capa 04 — Base de Datos (4 puntos)
| # | Punto | Estado | Evidencia | Impacto | Esfuerzo | Riesgo |
|---:|---|---|---|---|---|---|
| 08 | Consultas N+1 arregladas | **Falta** | Detectados 53 bucles `for` con llamadas `supabase.table(...)`/`.execute()` en `backend/app` (p. ej. `auth.py:335`, `db.py:1190`, `db.py:6684`, `db.py:6905`, `db.py:9650`). | **Alto** | **Medio** | **Medio** |
| 17 | Índices para consultas comunes | **Ya está (verificar con EXPLAIN)** | 129 `CREATE INDEX` definidos en `database/` y `supabase/`. Falta validar con `EXPLAIN ANALYZE` las consultas lentas reales. | Medio | Bajo | Bajo |
| 24 | Solo columnas necesarias | **Falta** | **160** llamadas `.select("*")` en `backend/app` (p. ej. `db.py:564`, `db.py:1103`, `agent.py:341`). | **Alto** | **Medio** | **Bajo** |
| 25 | Pool de conexiones | **No aplica / Ya está** | Backend persistente en Railway (`numReplicas: 1`), acceso principal vía cliente HTTP PostgREST de Supabase; `geclisa_client.py:59` configura `HTTPAdapter(pool_connections=50, pool_maxsize=50)`. | — | — | — |

### Capa 05 — Backend (5 puntos)
| # | Punto | Estado | Evidencia | Impacto | Esfuerzo | Riesgo |
|---:|---|---|---|---|---|---|
| 07 | Cola de trabajos tareas lentas | **Parcial** | `BackgroundTasks` usado 13 veces; falta verificar si generación de PDFs (`WeasyPrint`/`ReportLab`) u OCR bloquean requests > 1-2 s. | Medio | Medio | Medio |
| 10 | Caché (Redis/TTL) | **Falta en lecturas** | `redis.asyncio` existe solo para dedup de WhatsApp (`worker.py:42`) y no está en `requirements.txt`. Catálogos/roles/settings se leen repetidamente sin caché TTL. | Medio | Bajo | Bajo |
| 19 | Servidor y BD en misma región | **Por verificar** | Requiere comparar región del proyecto Supabase con Railway (`railway.json` no fija región). | Medio | Bajo | Bajo |
| 20 | Render en servidor (SSR/SSG) | **Falta** | `30 / 34` páginas tienen `'use client'` y `layout.tsx` envuelve toda la app en `AuthProvider` + `AppLayoutWrapper` (`'use client'`), penalizando FCP/LCP (`3.8 s` en `/login`). | **Alto** | **Alto** | **Medio** |
| 28 | Tráfico en varias instancias | **No aplica ahora** | `railway.json:8` tiene `numReplicas: 1`; no escalar sin cuello de botella de CPU/memoria medido. | — | — | — |

### Capa 06 — Medición (3 puntos)
| # | Punto | Estado | Evidencia | Impacto | Esfuerzo | Riesgo |
|---:|---|---|---|---|---|---|
| 18 | Trazas peticiones lentas | **Falta** | 0 usos de `opentelemetry` ni middleware de timing por tramos en `backend/app/main.py`. | **Alto** | **Bajo** | **Bajo** |
| 30 | Velocidad usuarios reales | **Falta** | 0 usos de `web-vitals` o `@vercel/speed-insights` para medir LCP/INP/CLS al p75. | Medio | Bajo | Bajo |
| 31 | Pruebas celular gama baja y 3G | **Parcial** | Ejecutado Lighthouse móvil en `/login` (`LCP 3.8 s`, `Score 88`). Falta medir rutas autenticadas (`/chat`, `/pacientes`, `/pipeline-quirurgico`) con sesión de pruebas. | Medio | Bajo | Bajo |

---

## 03 / Resultados Antes y Después (Quick Wins Implementados)

| # | Mejora / Commit | Métrica afectada | Antes | Después | Delta |
|---:|---|---|---|---|---|
| 29 | `49c61c5` — `next/font/google` (`Plus_Jakarta_Sans` + `Outfit`) | FCP / LCP (`/login` Lighthouse móvil) | FCP `1.7 s` · LCP `3.8 s` | FCP **`1.1 s`** · LCP **`2.9 s`** | **-0.6 s FCP (-35%) / -0.9 s LCP (-24%)** *(expuso un CLS preexistente de `0.3` en `div.absolute` de `/login` que antes quedaba oculto por el CSS bloqueante)* |
| 22 | `14771c6` — `next/dynamic` en `TabResumenEjecutivo`, `TabProductividadUsuarios`, `TabRendimientoModulos`, `ReportePdfExportModal`, `AlconCatalogModal`, `ModalEscanearCamara` | First Load JS (`next build`) | `/` `432 kB` · `/ajustes` `442 kB` · `/quirofano-en-vivo` `346 kB` · `/asesoramiento-recepcion` `270 kB` | `/` **`170 kB`** · `/ajustes` **`298 kB`** · `/quirofano-en-vivo` **`300 kB`** · `/asesoramiento-recepcion` **`223 kB`** | **`-262 kB` (-60.6%)** en `/` · **`-144 kB` (-32.6%)** en `/ajustes` · **`-46 kB`** en quirófano · **`-47 kB`** en asesoramiento |
| 09 | `2383e48` — `GZipMiddleware(minimum_size=1000)` en FastAPI | Compresión HTTP backend | Sin compresión en FastAPI | Gzip activo para respuestas `>= 1 KB` | Verificado con `py_compile`; pendiente medir ratio en runtime con `uvicorn` completo |
| 18 | `6588e60` — `perf_timing_middleware` en FastAPI | Visibilidad de latencia | Sin trazas ni tiempos por endpoint | Header `X-Response-Time-Ms` + log `[PERF_SLOW]` si `>= 500 ms` | Verificado con `py_compile` |
| — | `6fc1234` — Eliminar spinner bloqueante de sesión en `/login` | Performance Score & CLS (`/login` Lighthouse móvil) | Score `80` · CLS `0.3` *(tras #29)* | Score **`95`** · CLS **`0`** (`FCP 1.1 s`, `LCP 2.9 s`, `TBT 0 ms`) | **+15 pts vs #29 (+7 pts vs baseline `88`) · CLS `0`** |
| 05 | `91f85bc` — Paginación `limit`/`offset` en `/api/conversaciones` y `/api/presupuestos` + filtro `.in_("paciente_id", ...)` en `patient_conversations` | Filas por consulta en listados | Sin límite (tabla completa) | Acotado por defecto a `100` (máx `500`) | Verificado con `py_compile` |
| 24 | `7ee847d` — Columnas explícitas en historial de `agent.py` | Payload consulta `mensajes` IA | `SELECT *` (todas las columnas) | `emisor, contenido, metadata_json, created_at` | Verificado con `py_compile` |
| 08 | `91fb149` — Eliminar loop N+1 en verificación RBAC (`auth.py`) | Consultas a `rol_permisos` por request | Hasta `N` queries secuenciales | **1 sola query** con `.in_()` | Verificado con `py_compile` |
| 11 | `7cd5c83` — Eliminar `clsx` y `tailwind-merge` sin uso | `frontend/package.json` | 2 dependencias sin uso | Eliminadas (`npm uninstall`) |
| 15 / 02 | `3d464b2` — `fetchPriority="high"` + `width/height` en logos LCP de consentimiento; `loading="lazy"` + `decoding="async"` en listas de campañas y firmas | Imágenes `<img>` | Sin prioridad LCP ni `loading="lazy"` | Logos LCP priorizados; listas bajo pliegue lazy |
| 30 | `WebVitalsReporter` (`next/web-vitals`) | Medición real LCP/INP/CLS | Sin instrumentación RUM | Alertas en consola al superar umbral + `window.__CRM_WEB_VITALS__` |
