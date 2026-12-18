# Goldfish Annotated Review Report

**Status:** resolved  
**Target:** `docs/designs/mis_pacientes_geclisa_medicos.md` (`full file: 1..213`)

## Prioritized Findings & AI Suggestions

### 1. Incorrect source table for `geclisa_pre_id` (`usuarios_perfil` vs. `prestadores`) and missing `auth.py` refactor [`egm-codebase-details`, `egm-implementation-readiness`] - Severity: Blocker
*   **Affected Scope:** [Lines 150-174](docs/designs/mis_pacientes_geclisa_medicos.md#L150-L174) (`Non-Functional Requirements`, `Detailed Implementation Plan`)
*   **Discrepancy Description:** The plan states that `mis_pacientes_router.py` resolves `geclisa_pre_id` from `usuarios_perfil.geclisa_pre_id`. In `backend/app/auth.py` (lines 428–475), `usuarios_perfil` does not store `geclisa_pre_id`; it lives in `prestadores` (linked by `usuario_perfil_id`) and is resolved by `resolve_authenticated_physician()`, which hardcodes `("prescripciones", "firmar_emitir")`. `backend/app/auth.py` is omitted from Target Files.
*   **Rationale:** Querying `usuarios_perfil.geclisa_pre_id` fails against the Supabase schema, and reusing `resolve_authenticated_physician()` as-is returns HTTP 403 for doctors without `prescripciones:firmar_emitir`.
*   ***AI Suggestion:*** PROPOSE FIX
*   ***Justification:*** Verified directly in `backend/app/auth.py` lines 428–475. Adding `backend/app/auth.py` to Target Files and updating table references to `prestadores.geclisa_pre_id` resolves the blocker.
*   ***Proposed Edit:***
    *   Location: Lines 51, 150, 166, 174 and new Target File entry in `Detailed Implementation Plan`
    *   Change: Replace `usuarios_perfil.geclisa_pre_id` with `prestadores.geclisa_pre_id` (linked by `usuario_perfil_id`) and add `backend/app/auth.py (Modify)` to extract/parameterize `resolve_authenticated_physician(required_module, required_action)`.

### 2. Unresolved `Q1` (`validar-carga/{meId}`) baked into Detailed Implementation Plan [`egm-zoom-out`, `egm-implementation-readiness`] - Severity: Blocker
*   **Affected Scope:** [Lines 43, 65, 98, 162-174](docs/designs/mis_pacientes_geclisa_medicos.md#L43-L174) (`Open Questions`, `CUJ 3`, `Technical Plan`, `Detailed Implementation Plan`)
*   **Discrepancy Description:** Targets #1, #2, and #4 commit to implementing and testing `validar-carga/{meId}` while `Q1` leaves unverified whether `turnos-por-dia` returns `meId <= 0` before reception, whether `marcar-paciente-en-curso` generates it, and whether `validar-carga` blocks or warns. No BFF route or frontend call site is defined for it.
*   **Rationale:** Implementing conditional clinical gates without knowing the upstream Centrovisión contract risks blocking doctors from opening patient records.
*   ***AI Suggestion:*** ESCALATE
*   ***Justification:*** Confirming the real payload of `turnos-por-dia` / `validar-carga/{meId}` in Centrovisión (or deciding to defer `validar-carga/{meId}` behind a follow-up) requires external trace/stakeholder input outside the repo.
*   ***Proposed Edit:***
    *   Location: `Open Questions` Q1, `Technical Plan` line 98, `Detailed Implementation Plan`
    *   Change: Either defer `validar-carga/{meId}` out of v1 or provide the Centrovisión payload behavior and exact BFF route.

### 3. In-RAM session store (`Q2`) vs. multi-worker / restart topology in Railway [`egm-zoom-out`, `egm-design`] - Severity: Blocker
*   **Affected Scope:** [Lines 28, 44, 75, 115, 150, 166, 206](docs/designs/mis_pacientes_geclisa_medicos.md#L28-L206) (`Goals`, `Open Questions`, `Technical Plan`, `NFRs`)
*   **Discrepancy Description:** `Q2` leaves unresolved whether production Railway runs 1 worker or multiple workers while committing to `GeclisaPhysicianSessionManager` in Python process RAM.
*   **Rationale:** Multi-worker routing or container restarts mid-shift will intermittently break both `/mis-pacientes` and prescription signing with `401 GECLISA_SESSION_EXPIRED`.
*   ***AI Suggestion:*** ESCALATE
*   ***Justification:*** Production Railway worker count (`WEB_CONCURRENCY`) and choice between single-worker invariant vs. ephemeral encrypted Redis/cookie store is an infrastructure/ops decision outside the codebase.
*   ***Proposed Edit:***
    *   Location: `Open Questions` Q2 & `Non-Functional Requirements`
    *   Change: Record the chosen deployment invariant (`WEB_CONCURRENCY=1` vs. shared ephemeral encrypted store).

### 4. Unresolved `Q3` (debt blocking), `en-curso` conflict handling, and post-401 mutation recovery [`egm-zoom-out`, `egm-comprehension`, `egm-design`] - Severity: Blocker
*   **Affected Scope:** [Lines 31, 45, 58-59, 81, 94-98, 151, 186, 194](docs/designs/mis_pacientes_geclisa_medicos.md#L31-L194) (`Q3`, `CUJ 2`, `Technical Plan`, `page.tsx`)
*   **Discrepancy Description:** `Q3` leaves open whether pending debt is informational or blocking and omits latency thresholds; `page.tsx` (line 194) adds preventive confirmation for concurrent `en-curso` without specifying auto-close vs. abort in `CUJ 2`; and post-`401` behavior with `allow_retry=False` is unspecified.
*   **Rationale:** Doctors need deterministic behavior on debt alerts, concurrent `en-curso` switching, and `401` mid-mutation.
*   ***AI Suggestion:*** ESCALATE
*   ***Justification:*** Whether pending debt blocks consultation/HCE or only displays a badge is a clinic product rule that cannot be inferred from the codebase.
*   ***Proposed Edit:***
    *   Location: `Open Questions` Q3, `CUJ 2`, `Technical Plan`, `NFRs`
    *   Change: Specify debt policy (badge vs. block), latency SLO, `en-curso` conflict auto-close flow, and post-`401` 1-click retry prompt.

### 5. Hidden coupling of `ModalSesionGeclisa` to `/api/prescripciones/sesion-geclisa/*` and `prescripciones:firmar_emitir` [`egm-codebase-details`, `egm-implementation-readiness`] - Severity: Major
*   **Affected Scope:** [Lines 186, 194](docs/designs/mis_pacientes_geclisa_medicos.md#L186-L194) (`Detailed Implementation Plan` Targets #7, #9)
*   **Discrepancy Description:** `ModalSesionGeclisa.tsx` calls `prescripcionesApi.loginSesionGeclisa()` / `logoutSesionGeclisa()` (`/api/prescripciones/sesion-geclisa/*`), which require `prescripciones:firmar_emitir`, display `"Ley 27.553"` copy, and do not sync `username` if `sesionEstado` loads asynchronously.
*   **Rationale:** Reusing `ModalSesionGeclisa` as-is will fail with 403 for doctors without `prescripciones:firmar_emitir` and show prescription-only copy on `/mis-pacientes`.
*   ***AI Suggestion:*** PROPOSE FIX
*   ***Justification:*** Add `ModalSesionGeclisa.tsx` and `backend/app/routers/prescripciones.py` (or a shared `/api/geclisa/sesion` dependency) to Target Files so session login/status/logout are decoupled from `prescripciones:firmar_emitir` and support generic clinical copy.
*   ***Proposed Edit:***
    *   Location: `Detailed Implementation Plan`
    *   Change: Add `frontend/src/components/prescripciones/ModalSesionGeclisa.tsx (Modify)` and `backend/app/routers/prescripciones.py (Modify)` (or shared `/api/geclisa/sesion` routes) to Target Files.

### 6. `apiFetch()` automatically retries HTTP 401 responses, conflicting with `allow_retry=False` [`egm-codebase-details`] - Severity: Major
*   **Affected Scope:** [Line 186](docs/designs/mis_pacientes_geclisa_medicos.md#L186) (`Detailed Implementation Plan` Target #7)
*   **Discrepancy Description:** `frontend/src/lib/api.ts` intercepts every HTTP 401 in `apiFetch()`, refreshes the Supabase session, and retries the request once—even for `POST` mutations—before `misPacientesApi.ts` can inspect `detail.code` (`GECLISA_SESSION_REQUIRED` / `GECLISA_SESSION_EXPIRED`).
*   **Rationale:** Automatic retry on `POST` violates `allow_retry=False` and triggers unnecessary Supabase token refreshes on Geclisa 401s.
*   ***AI Suggestion:*** PROPOSE FIX
*   ***Justification:*** `misPacientesApi.ts` must either bypass `apiFetch` 401 auto-retry or pass an option to `frontend/src/lib/api.ts` to skip Supabase refresh/retry when `detail.code` is a Geclisa session error.
*   ***Proposed Edit:***
    *   Location: `Detailed Implementation Plan` Target #7 (and add `frontend/src/lib/api.ts` if modified)
    *   Change: Specify bypassing `apiFetch()` 401 auto-retry for `/api/mis-pacientes/*` when `detail.code` starts with `GECLISA_SESSION_`.

### 7. Contradiction between strict `preId` isolation and `profesionales` / `prestador` filter [`egm-zoom-out`, `egm-comprehension`, `egm-design`] - Severity: Major
*   **Affected Scope:** [Lines 29, 76, 85, 150, 162, 174, 190](docs/designs/mis_pacientes_geclisa_medicos.md#L29-L190) (`Goals`, `Technical Plan`, `NFRs`, `Detailed Implementation Plan`)
*   **Discrepancy Description:** `Identidad` and `NFRs` lock queries to the authenticated physician's `geclisa_pre_id` and block cross-provider queries, while `G3`, `Capa Backend`, and `MisPacientesFiltros.tsx` expose `profesionales`, `simpleporfiltro`, and a `prestador` filter.
*   **Rationale:** Exposing a `prestador` selector when the backend rejects any other `preId` creates dead UI or 403 errors.
*   ***AI Suggestion:*** PROPOSE FIX
*   ***Justification:*** Remove `profesionales`, `simpleporfiltro`, and the `prestador` filter from `/mis-pacientes` for the locked 1:1 medical profile so UI, BFF, and security invariants match.
*   ***Proposed Edit:***
    *   Location: Lines 29, 85, 162, 190
    *   Change: Remove `profesionales`, `simpleporfiltro`, and the `prestador` filter from `/mis-pacientes`, keeping only `servicios/{preId}`, `consultorios/{preId}`, `ubicaciones-por-profesional/{preId}`, and `prestadores-cronogramas-vigentes`.

### 8. Missing fallback UX when `prestadores.geclisa_pre_id` is unconfigured on medical landing page [`egm-zoom-out`, `egm-design`] - Severity: Major
*   **Affected Scope:** [Lines 51, 107, 152, 174](docs/designs/mis_pacientes_geclisa_medicos.md#L51-L174) (`CUJ 1`, `Frontend y RBAC`, `Rollout`, `test_mis_pacientes.py`)
*   **Discrepancy Description:** `/mis-pacientes` becomes the medical role's `landing_page`, but there is no defined UI state if a doctor logs in without a linked `prestadores.geclisa_pre_id`.
*   **Rationale:** A missing `geclisa_pre_id` would trap the doctor on a broken 403/401 screen immediately after login.
*   ***AI Suggestion:*** PROPOSE FIX
*   ***Justification:*** Define an explicit empty/onboarding state in `CUJ 1` and `mis-pacientes/page.tsx` instructing the user/admin to link `geclisa_pre_id` in `prestadores`.
*   ***Proposed Edit:***
    *   Location: `CUJ 1` and Target #9 (`frontend/src/app/mis-pacientes/page.tsx`)
    *   Change: Add handling for unlinked `prestadores` / `geclisa_pre_id` showing a clear onboarding message instead of a generic error.

### 9. BFF vs. upstream route ambiguity, missing `importar` idempotency/contract, and incomplete Mermaid [`egm-design`, `egm-structural`, `egm-implementation-readiness`] - Severity: Major
*   **Affected Scope:** [Lines 23, 83-98, 102, 112-122, 162, 166, 186, 194](docs/designs/mis_pacientes_geclisa_medicos.md#L23-L194) (`Technical Plan`, `Detailed Implementation Plan`)
*   **Discrepancy Description:** Section 2 mixes BFF `/api/mis-pacientes/*` paths with upstream Geclisa paths without Pydantic request/response schemas; `POST /api/geclisa/pacientes/importar` lacks contract, concurrency/upsert idempotency, and missing-DNI handling; and Mermaid omits `validar-carga/{meId}` and the backend boundary.
*   **Rationale:** Implementers need unambiguous BFF routes, schemas, and safe concurrent patient import behavior.
*   ***AI Suggestion:*** PROPOSE FIX
*   ***Justification:*** Standardize all BFF routes under `/api/mis-pacientes/*` mapped cleanly to upstream `GeclisaClient` calls, document `importar` idempotency/payload, and update the Mermaid diagram.
*   ***Proposed Edit:***
    *   Location: `Technical Plan` Sections 2–3, `Flujo de Datos`, and Targets #2, #7
    *   Change: Add a BFF-to-Geclisa mapping table with request/response shapes, document `importar` idempotency (`geclisa_ficha_id` / `dni`), and update Mermaid.

### 10. Underspecified `rol_permisos` migration, unbacked `G5` audit logging, and missing RBAC/frontend tests [`egm-structural`, `egm-implementation-readiness`, `egm-codebase-details`] - Severity: Major
*   **Affected Scope:** [Lines 31, 150, 166, 196-209](docs/designs/mis_pacientes_geclisa_medicos.md#L31-L209) (`Goals`, `NFRs`, `Target #10`, `Verification Plan`)
*   **Discrepancy Description:** Target #10 names a directory (`database/migrations/`) instead of a concrete SQL file/checklist and omits `rol_permisos` rows (`ver`, `gestionar_estado`, `configurar_filtros`); `G5` promises traceability without defining backend audit log fields; and `Verification Plan` lacks RBAC 403 tests, concrete Python check command, and frontend `401`/import tests.
*   **Rationale:** Without `rol_permisos` rows, `require_module_permission("mis-pacientes", "ver")` returns 403 for all non-admin doctors.
*   ***AI Suggestion:*** PROPOSE FIX
*   ***Justification:*** Verified `rol_permisos` requirement in `backend/app/auth.py` lines 450–459.
*   ***Proposed Edit:***
    *   Location: `NFRs`, Target #4, Target #10, `Verification Plan`
    *   Change: Add structured audit logging fields (no JWT), specify `rol_permisos` + `roles.landing_page` SQL/checklist, add RBAC 403 tests, `python -m py_compile` check, and frontend `misPacientesApi.ts` 401 tests.

### 11. Domain glossary and `RecepcionPacientesDia` -> `asesoramiento-recepcion` mapping [`egm-comprehension`, `egm-zoom-out`] - Severity: Nit
*   **Affected Scope:** [Lines 11, 27, 29, 38-39, 43, 86-88, 97, 107, 198](docs/designs/mis_pacientes_geclisa_medicos.md#L11-L198)
*   **Discrepancy Description:** Terms like `Geclisa`/`Centrovisión`, `meId` vs. `turnoId` vs. `fichaId`, `HCE`, `niveles-privacidad`, `prestadores-cronogramas-vigentes`, `ocultarAtendidosNoRecep`, `soloSinDiagnostico`, `otras-atenciones-del-dia`, and the link between `RecepcionPacientesDia` and module code `asesoramiento-recepcion` are left implicit.
*   **Rationale:** A brief glossary makes the design self-contained for any engineer or reviewer.
*   ***AI Suggestion:*** PROPOSE FIX
*   ***Justification:*** Worth adding a concise 6–8 bullet domain glossary and clarifying `asesoramiento-recepcion` (`RecepcionPacientesDia.tsx`).
*   ***Proposed Edit:***
    *   Location: `Overview` (or dedicated `Domain Glossary` subsection) and `RBAC` lines 107, 198
    *   Change: Add brief definitions and state `asesoramiento-recepcion` (`RecepcionPacientesDia.tsx`).

### 12. Minor style, heading language, Lucide icon, and component props formatting [`egm-style`, `egm-codebase-details`] - Severity: Nit
*   **Affected Scope:** [Lines 29, 65, 86, 94-95, 110, 182, 188-190](docs/designs/mis_pacientes_geclisa_medicos.md#L29-L190)
*   **Discrepancy Description:** `### Flujo de Datos` mixes Spanish under English headings; `G3` lists 16 endpoint names; Target #6 uses `...` instead of a Lucide icon; Target #8 groups 4 components under one heading.
*   **Rationale:** Minor cosmetic/formatting nits.
*   ***AI Suggestion:*** DECLINE
*   ***Justification:*** Cosmetic formatting nits that do not block comprehension or implementation; can be cleaned up opportunistically if other edits touch those lines.
*   ***Proposed Edit:***
    *   Location: N/A (Declined)
    *   Change: None required.
