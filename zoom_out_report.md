# Stage 5: Initial Zoom Out Report

**Target:** `docs/designs/mis_pacientes_geclisa_medicos.md` (`Lines 1-213`)  
**Reviewers:** `egm-zoom-out`, `egm-inventive-catalyst`

---

## Prioritized Findings (Blockers -> Major -> Nits)

### 1. In-RAM Session Store vs. Multi-Worker / Restart Topology in Railway - Severity: Blocker
* **Reviewer Lens:** `egm-zoom-out`, `egm-inventive-catalyst`
* **Affected Scope:** `Lines 44, 75, 115, 150` (`Q2`, `Identidad, Sesión Única`, `NFR: Security & Privacy`)
* **Discrepancy Description:** `Q2` leaves unresolved whether production Railway runs 1 worker or multiple workers, while the Technical Plan and NFRs commit to storing Geclisa physician JWTs exclusively in process RAM (`GeclisaPhysicianSessionManager`). If Railway runs multiple workers, scales horizontally, or restarts mid-shift, authenticated doctors will hit intermittent or constant `401 GECLISA_SESSION_EXPIRED` errors and lose their active session.
* **Rationale & Recommendation:** Resolve `Q2` before implementation: either (a) explicitly enforce a single-worker invariant in deployment config (and document the trade-off on restarts), or (b) move session tokens to an ephemeral encrypted store (e.g., short-TTL Redis with encrypted payload or an `HttpOnly` AES-GCM sealed cookie) so stateless workers are supported without persisting tokens in Supabase or `localStorage`.

### 2. Unresolved Behavioral Contracts in `Q1` (`validar-carga/{meId}`) and `Q3` (Debt Blocking vs. Advisory) - Severity: Blocker
* **Reviewer Lens:** `egm-zoom-out`
* **Affected Scope:** `Lines 43, 45, 58, 65, 98, 166` (`Q1`, `Q3`, `CUJ 2`, `CUJ 3`, `Compuerta condicional`)
* **Discrepancy Description:** Two core clinical workflows depend on unresolved questions:
  1. `Q1`: The plan gates HCE opening on `GET /api/Atenciones/validar-carga/{meId}` when `meId > 0`, but has not verified whether `turnos-por-dia` returns `meId`, whether `marcar-paciente-en-curso` generates it, or what error/warning payload `validar-carga` returns when validation fails (hard block vs. warning).
  2. `Q3`: `verificar-deuda-turno` / `verificar-deuda-atencion/{meId}` is in CUJ 2, but whether pending debt is informational (badge) or a hard block on `marcar-paciente-en-curso` / HCE opening is left open, along with latency SLAs for `turnos-por-dia`.
* **Rationale & Recommendation:** Resolve `Q1` (via Centrovisión network trace/chunk inspection) and `Q3` (product decision with clinic stakeholders + latency budget) before coding `mis_pacientes_router.py` and `TurnoMedicoRow.tsx`.

### 3. Contradiction Between Strict `preId` Isolation and `profesionales` / `prestador` Filter Endpoints - Severity: Major
* **Reviewer Lens:** `egm-zoom-out`, `egm-inventive-catalyst`
* **Affected Scope:** `Lines 76, 85, 150, 162, 174, 190` (`Identidad`, `Capa Backend`, `NFR`, `MisPacientesFiltros.tsx`)
* **Discrepancy Description:** `Identidad` (line 76), `NFR` (line 150), and `test_mis_pacientes.py` (line 174) state that `preId` is strictly resolved from the authenticated physician's profile and cross-prestador queries are blocked. However, `Capa Backend` (line 85) exposes `GET /api/mis-pacientes/profesionales` and `GET /api/prestadores/simpleporfiltro`, and `MisPacientesFiltros.tsx` (line 190) includes a `prestador` filter.
* **Rationale & Recommendation:** Either remove `profesionales`/`simpleporfiltro` and the `prestador` filter from `/mis-pacientes` (if 1:1 locked), or explicitly model multi-`preId` / delegated read access separately from authenticated write mutations.

### 4. Missing Idempotency, Concurrency, and Data-Drift Handling for Lazy Patient Import - Severity: Major
* **Reviewer Lens:** `egm-zoom-out`
* **Affected Scope:** `Lines 23, 65, 102, 119-120, 138, 194` (`POST /api/geclisa/pacientes/importar`)
* **Discrepancy Description:** The lazy on-open import searches by `geclisa_ficha_id` or `dni` and creates a minimal row if missing. The design does not address: (a) race conditions if reception (`RecepcionPacientesDia`) and the doctor trigger `importar` concurrently for the same new patient (or double-click), (b) patients without a DNI or with shared/temporary DNIs, and (c) demographic drift if a patient's name, DNI, or coverage is updated in Geclisa after initial import.
* **Rationale & Recommendation:** Document the upsert/idempotency guarantee of `POST /api/geclisa/pacientes/importar` and whether existing rows are refreshed on import.

### 5. Missing Dead-End / Fallback UX When `geclisa_pre_id` Is Unconfigured on Medical Landing Page - Severity: Major
* **Reviewer Lens:** `egm-zoom-out`
* **Affected Scope:** `Lines 51, 107, 152, 174` (`CUJ 1`, `Frontend y RBAC`, `Rollout`, `test_mis_pacientes.py`)
* **Discrepancy Description:** `/mis-pacientes` becomes the medical role's `landing_page` (line 107), and `test_mis_pacientes.py` (line 174) tests rejecting requests when `geclisa_pre_id` is missing. However, the CUJs and UI plan do not define what the doctor sees on login if their `geclisa_pre_id` is null/unmapped.
* **Rationale & Recommendation:** Define a clear empty/onboarding state in `mis-pacientes/page.tsx` instructing the user/admin to link `geclisa_pre_id`, plus a pre-rollout DB check verifying all active medical profiles have `geclisa_pre_id` populated.

### 6. Unspecified Recovery & State-Machine Rules on 401 Expiry During Mutations and `en-curso` Transitions - Severity: Major
* **Reviewer Lens:** `egm-zoom-out`, `egm-inventive-catalyst`
* **Affected Scope:** `Lines 31, 58-59, 77, 186, 194` (`G5`, `CUJ 2`, `Propagación 401`, `misPacientesApi.ts`, `page.tsx`)
* **Discrepancy Description:** On `401` (`GECLISA_SESSION_EXPIRED`), the UI opens `ModalSesionGeclisa` preserving date and filters, and `allow_retry=False` prevents automatic retries. However, the design does not specify: (a) whether the failed mutation (`marcar-atendido`, etc.) is surfaced as failed/unapplied or queued for manual confirmation after re-auth, (b) the exact valid state transitions between `en-curso`, `atendido`, `no-atendido`, and `cerrar-paciente-en-curso`, and (c) audit logging in the CRM backend for clinical state mutations.
* **Rationale & Recommendation:** Add a concise state-transition table, clarify post-401 mutation feedback, and add structured backend audit logs (`usuario_perfil_id`, `preId`, `turnoId`/`meId`, action, status).

### 7. Module Naming Inconsistency (`RecepcionPacientesDia` vs. `asesoramiento-recepcion`) and Missing Frontend Automated Tests - Severity: Nit
* **Reviewer Lens:** `egm-zoom-out`
* **Affected Scope:** `Lines 11, 27, 38, 107, 202-209` (`Overview`, `G1`, `NG4`, `Frontend y RBAC`, `Verification Plan`)
* **Discrepancy Description:** Lines 11 and 27 say `/mis-pacientes` replaces `agenda-geclisa` and `RecepcionPacientesDia` for doctors, while line 107 hides `agenda-geclisa` and `asesoramiento-recepcion`, and NG4 (line 38) says `asesoría` is untouched. Also, the Verification Plan lacks automated frontend tests for the 401 re-auth state-preservation flow.
* **Rationale & Recommendation:** Clarify that `asesoramiento-recepcion` is the module code housing `RecepcionPacientesDia`, and add lightweight frontend tests for `misPacientesApi.ts` 401 handling.

---

## Inventive Contradictions & Trade-Offs (`egm-inventive-catalyst`)

1. **RAM-Only Token Security vs. Multi-Worker Availability (`Q2`)**: Ephemeral encrypted session token (`HttpOnly` AES-GCM sealed cookie or short-TTL encrypted Redis) decouples from single-worker RAM without persisting tokens in Supabase/`localStorage`.
2. **Strict `preId` Isolation vs. `profesionales` Filter Parity**: Either trim `profesionales`/`simpleporfiltro` and the `prestador` filter from the medical role, or split read vs. write authorization.
3. **Lazy On-Open Import vs. Sequential Latency on HCE Click**: Read-only batch lookup (`SELECT id, geclisa_ficha_id FROM pacientes WHERE geclisa_ficha_id IN (...)`) on `turnos-por-dia` load avoids import round-trips for returning patients while keeping zero phantom inserts.
4. **`allow_retry=False` Safety vs. 401 Mid-Action Friction**: Hold pending action in frontend memory on deterministic `401` for 1-click retry after `ModalSesionGeclisa` succeeds; refresh `turnos-por-dia` on ambiguous `5xx`/timeout.
