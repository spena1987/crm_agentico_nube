# Consolidated EGM Review Report: Módulo "Mis Pacientes"

**Target:** `docs/designs/mis_pacientes_geclisa_medicos.md`  
**Stages Consolidated:** Stage 5 (`zoom_out_report.md`), Stage 6 (`comprehension_report.md`), Stage 7 (`critic_report.md`), Stage 8 (`intermediate_zoom_out_report.md`), Stage 9 (`implementation_readiness_report.md`)

---

## Executive Summary

La revisión multi-etapa detectó **4 bloqueantes reales** que impedirían implementar o desplegar el diseño de forma segura tal como está redactado:
1. El plan busca `geclisa_pre_id` en `usuarios_perfil`, cuando en el código real (`backend/app/auth.py`) vive en la tabla `prestadores` y `resolve_authenticated_physician()` exige `("prescripciones", "firmar_emitir")` (sin incluir `auth.py` en Target Files).
2. `Q1` (`validar-carga/{meId}` sin `meId`) sigue abierto pero ya está comprometido en el Plan de Implementación Detallado sin ruta BFF ni llamada en frontend definidas.
3. `Q2` (sesiones en RAM vs. múltiples workers o reinicios en Railway) deja expuesta la sesión única de jornada (`G2`).
4. `Q3` (deuda bloqueante vs. informativa) y la matriz de transiciones/conflictos (`en-curso` concurrente en `page.tsx`, recuperación tras `401` con `allow_retry=False`) no están cerrados en `CUJ 2`/`CUJ 3`.

Adicionalmente, Stage 9 detectó dos acoplamientos ocultos críticos en el código existente: `ModalSesionGeclisa` apunta a `/api/prescripciones/sesion-geclisa/*` (atado a `prescripciones:firmar_emitir`) y `apiFetch()` en `frontend/src/lib/api.ts` reintenta automáticamente todo HTTP `401`, lo que choca con `allow_retry=False` y los códigos `GECLISA_SESSION_REQUIRED`/`GECLISA_SESSION_EXPIRED`.

---

## Actionable Items by Priority

### 🔴 Blockers

1. **Corregir fuente de `geclisa_pre_id` (`prestadores` en lugar de `usuarios_perfil`) e incluir `backend/app/auth.py` en Target Files**
   * Refactorizar o parametrizar `resolve_authenticated_physician()` en `backend/app/auth.py` para aceptar `(modulo, accion)` (ej. `("mis-pacientes", "ver")`) en lugar de hardcodear `("prescripciones", "firmar_emitir")`, leyendo `geclisa_pre_id` y `geclisa_username` desde `prestadores`.
2. **Resolver `Q1` (`validar-carga/{meId}`) y alinear su contrato en BFF y frontend**
   * Verificar en Centrovisión si `turnos-por-dia` devuelve `meId <= 0` antes de recepción y si `validar-carga/{meId}` bloquea o advierte. Si se mantiene en alcance, definir su endpoint BFF en `mis_pacientes_router.py`, su llamada en `misPacientesApi.ts`/`page.tsx`, y el origen de `pedEstId`, `esCopia` y `origenAtencion`; si no, diferirlo explícitamente.
3. **Cerrar `Q2` sobre topología de sesión en Railway**
   * Definir explícitamente una invariante de despliegue de 1 worker (`WEB_CONCURRENCY=1` con trade-off de reinicio documentado) o respaldar `GeclisaPhysicianSessionManager` con un almacén efímero cifrado (Redis con TTL corto o cookie `HttpOnly` sellada con AES-GCM).
4. **Cerrar `Q3` (deuda) y definir matriz de transiciones, conflicto `en-curso` y recuperación tras `401`**
   * Fijar si la deuda pendiente es badge informativo o bloqueo duro, fijar umbral de latencia para `turnos-por-dia`, documentar en `CUJ 2` y `Technical Plan` qué ocurre al confirmar el cambio cuando ya existe otro paciente `en-curso` (`cerrar-paciente-en-curso/{preId}` -> `marcar-paciente-en-curso`), y definir el manejo en UI cuando una mutación falla por `401` con `allow_retry=False`.

---

### 🟡 Majors

5. **Desacoplar `ModalSesionGeclisa` de `prescripciones:firmar_emitir` (o documentar dependencia explícita)**
   * Ajustar `ModalSesionGeclisa.tsx` y/o los endpoints `/api/prescripciones/sesion-geclisa/*` (o exponerlos bajo un permiso compartido de médico en `auth.py`/`mis_pacientes_router.py`), corrigiendo el copy específico de `"Ley 27.553"` y la sincronización de `username` cuando `sesionEstado` carga de forma asíncrona.
6. **Evitar retry automático de `apiFetch()` en `401` de sesión Geclisa**
   * Documentar en `misPacientesApi.ts` (o modificar `frontend/src/lib/api.ts`) cómo omitir el refresh de Supabase y el reintento automático de `apiFetch()` cuando el backend devuelve `401` con `GECLISA_SESSION_REQUIRED` o `GECLISA_SESSION_EXPIRED`, especialmente en mutaciones `POST`.
7. **Resolver contradicción entre bloqueo estricto de `preId` y filtro `profesionales` / `prestador`**
   * Aclarar si `/mis-pacientes` es 1:1 con el `geclisa_pre_id` del médico (eliminando `profesionales`, `simpleporfiltro` y el filtro `prestador` de `MisPacientesFiltros.tsx`) o si existe lectura delegada multi-prestador separada de las mutaciones.
8. **Definir estado vacío/onboarding cuando falta `geclisa_pre_id` en el landing page médico**
   * Especificar en `CUJ 1` y `mis-pacientes/page.tsx` la pantalla informativa cuando un médico no tiene fila vinculada en `prestadores.geclisa_pre_id` (en lugar de atraparlo en un 403/401 al iniciar sesión).
9. **Separar rutas BFF (`/api/mis-pacientes/*`) de rutas upstream de Geclisa y documentar `importar` + Mermaid**
   * Listar en una tabla explícita qué ruta expone FastAPI (con schemas Pydantic de request/response) y qué ruta upstream llama `GeclisaClient`; actualizar el diagrama Mermaid para incluir `validar-carga/{meId}` y el paso por backend de `POST /api/geclisa/pacientes/importar`; documentar idempotencia/upsert (y casos sin DNI / drift demográfico) de `importar`.
10. **Especificar migración/RBAC en `rol_permisos` y `roles` + auditoría `G5` + plan de verificación completo**
    * Reemplazar la referencia genérica a `database/migrations/` por un archivo SQL concreto o checklist que cubra tanto `roles.landing_page` como `rol_permisos` (`mis-pacientes`: `ver`, `gestionar_estado`, `configurar_filtros`); definir campos de log/auditoría en backend (`G5`, sin JWT); agregar tests de RBAC 403, comando concreto de verificación Python y tests frontend para `401` e `importar`.

---

### 🟢 Nits

11. **Glosario breve y consistencia terminológica/estructural**: Definir `Geclisa`/`Centrovisión`, `meId` vs. `turnoId` vs. `fichaId`, `HCE`, `niveles-privacidad`, `prestadores-cronogramas-vigentes`, `ocultarAtendidosNoRecep`, `soloSinDiagnostico`, `otras-atenciones-del-dia` y mapear explícitamente `asesoramiento-recepcion` -> `RecepcionPacientesDia`.
12. **Limpieza de estilo y detalles en Target Files**: Unificar `### Data Flow` (línea 110), usar `/` inicial en todas las rutas, mover el inventario de endpoints de `G3` únicamente a Sección 2, precisar redacción en `CUJ 3`, indicar el ícono Lucide para `Navigation.tsx` y desglosar props de los 4 componentes de `frontend/src/components/mis-pacientes/`.

---

## Traceability Matrix

| Consolidated Item | Stage 5 (`zoom_out`) | Stage 6 (`comprehension`) | Stage 7 (`critic`) | Stage 8 (`inter_zoom`) | Stage 9 (`impl_readiness`) |
| :--- | :--- | :--- | :--- | :--- | :--- |
| 1. `prestadores.geclisa_pre_id` + `auth.py` | — | — | — | — | #1 (Blocker) |
| 2. `Q1` (`validar-carga/{meId}`) | #2 (Blocker) | #1 (Major) | #4 (Major) | #2 (Blocker) | #2 (Blocker) |
| 3. `Q2` (RAM vs. multi-worker) | #1 (Blocker) | — | #2 (Major) | #1 (Blocker) | — |
| 4. `Q3`, `en-curso` conflict & post-401 | #2, #6 (Blocker/Major) | #5 (Major) | #4, #6 (Major) | #2 (Blocker) | — |
| 5. `ModalSesionGeclisa` coupling | — | — | — | — | #3 (Major) |
| 6. `apiFetch` 401 auto-retry conflict | — | — | — | — | #4 (Major) |
| 7. `preId` isolation vs. `profesionales` | #3 (Major) | #2 (Major) | #3 (Major) | #3 (Major) | — |
| 8. Missing `geclisa_pre_id` fallback UX | #5 (Major) | — | #4 (Major) | #3 (Major) | — |
| 9. BFF vs. upstream + `importar` + Mermaid | #4 (Major) | — | #1, #6 (Major) | #4 (Major) | #5 (Major) |
| 10. `rol_permisos`, audit `G5`, verification | #6, #7 (Major/Nit) | — | #5 (Major) | #5 (Major) | #6, #7 (Major) |
| 11. Domain glossary & `RecepcionPacientesDia` | #7 (Nit) | #3, #4, #6–8 (Major/Nit) | #8 (Nit) | #5 (Major) | — |
| 12. Style, icons, component props | — | — | #7–11 (Nit) | #5 (Major) | #8, #9 (Nit) |
