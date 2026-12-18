# Stage 9: Implementation Readiness Report

**Target:** `docs/designs/mis_pacientes_geclisa_medicos.md` (`DetailedRange: 156..213`)  
**Reviewers:** `egm-implementation-readiness`, `egm-codebase-details`, `egm-style`

---

### Summary Counts
* **Blocker:** 2
* **Major:** 5
* **Nit:** 2

---

### Prioritized Findings (Blockers -> Major -> Nits)

#### Blocker

1. **Incorrect source table for `geclisa_pre_id` (`usuarios_perfil` vs. `prestadores`) and missing `auth.py` refactor**
   * **Reviewer Lenses:** `egm-codebase-details`, `egm-implementation-readiness`
   * **Affected Scope:** Lines 166, 174 (also referenced at line 150)
   * **Discrepancy Description:** In `backend/app/auth.py` (lines 428–501), `usuarios_perfil` only stores `id, nombre_completo, email, activo, rol_id`; `geclisa_pre_id` and `geclisa_username` live in the `prestadores` table (linked by `usuario_perfil_id`) and are resolved by `resolve_authenticated_physician()`, which currently hardcodes `("prescripciones", "firmar_emitir")`. `backend/app/auth.py` is missing from Target Files.

2. **Unresolved Open Question (Q1) baked into the Detailed Implementation Plan as an unverified gate**
   * **Reviewer Lenses:** `egm-implementation-readiness`
   * **Affected Scope:** Lines 162, 166, 174 (referencing Q1 at line 43 and line 98)
   * **Discrepancy Description:** Targets #1, #2, and #4 commit to implementing and testing `validar-carga/{meId}` while Q1 remains unresolved, and no BFF route or frontend call site for `validar-carga` is specified in Targets #2, #7, or #9.

#### Major

3. **Hidden coupling of `ModalSesionGeclisa` to `/api/prescripciones/sesion-geclisa/*` and `prescripciones:firmar_emitir`**
   * **Reviewer Lenses:** `egm-codebase-details`, `egm-implementation-readiness`
   * **Affected Scope:** Lines 186, 194
   * **Discrepancy Description:** `ModalSesionGeclisa.tsx` calls `prescripcionesApi.loginSesionGeclisa()` / `logoutSesionGeclisa()` (`/api/prescripciones/sesion-geclisa/*` in `backend/app/routers/prescripciones.py`), which require `prescripciones:firmar_emitir` and hardcode prescription-specific copy (`"Ley 27.553"`).

4. **`apiFetch` automatically retries HTTP 401 responses, conflicting with `allow_retry=False` and Geclisa 401 handling**
   * **Reviewer Lenses:** `egm-codebase-details`
   * **Affected Scope:** Line 186 (`frontend/src/lib/misPacientesApi.ts`)
   * **Discrepancy Description:** `frontend/src/lib/api.ts` (lines 171–181) intercepts every HTTP 401 in `apiFetch()`, refreshes Supabase session, and retries the request once—even for `POST` mutations—before `misPacientesApi.ts` can inspect `detail.code` (`GECLISA_SESSION_REQUIRED` / `GECLISA_SESSION_EXPIRED`).

5. **Inconsistent BFF route prefixes and missing request/response schemas**
   * **Reviewer Lenses:** `egm-implementation-readiness`, `egm-style`
   * **Affected Scope:** Lines 162, 166, 186 (compared to lines 84–98)
   * **Discrepancy Description:** Targets #2 and #7 place BFF routes under `/api/mis-pacientes/*` while lines 85–98 list mixed prefixes without Pydantic request/response schemas.

6. **Underspecified database/RBAC target (`database/migrations/` and `rol_permisos`)**
   * **Reviewer Lenses:** `egm-implementation-readiness`, `egm-codebase-details`
   * **Affected Scope:** Lines 196–198
   * **Discrepancy Description:** Target #10 names a directory instead of a SQL file/runbook and references `roles` without `rol_permisos` (`rol_id`, `modulo_codigo`, `accion`, `permitido`), which `require_module_permission("mis-pacientes", "ver")` checks.

7. **Verification Plan lacks concrete Python lint command, RBAC tests, and automated import/modal integration checks**
   * **Reviewer Lenses:** `egm-implementation-readiness`
   * **Affected Scope:** Lines 200–209

#### Nit

8. **Directory-level entries and missing component/icon details in Targets #6 and #8** (`Navigation.tsx` Lucide icon and individual props for `components/mis-pacientes/*`)
9. **Indecisive phrasing in Target #10 ("actualizar o documentar")**
