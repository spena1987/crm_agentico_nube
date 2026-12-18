# Stage 8: Intermediate Zoom Out Review Report

**Target:** `docs/designs/mis_pacientes_geclisa_medicos.md` (`Lines 1-213`)  
**Reviewer:** `egm-zoom-out` (synthesized across Stage 5 `zoom_out_report.md`, Stage 6 `comprehension_report.md`, and Stage 7 `critic_report.md`)

---

## Executive Synthesis: Cross-Stage Additions & Systemic Risks

1. **In-RAM Session Topology vs. Multi-Worker / Restart Production Reality (`Blocker`)** — `G2` (`Line 28`) couples `/mis-pacientes` and prescription signing to `GeclisaPhysicianSessionManager` in Python process RAM, while `Q2` (`Line 44`) leaves Railway's worker count unresolved.
2. **Unresolved Clinical Gates (`Q1`, `Q3`) & Incomplete State-Machine / Conflict Handling (`Blocker`)** — `Detailed Implementation Plan` (`Line 194`) introduces `"confirmación preventiva si ya existe otro paciente en curso"` absent from `CUJ 2`, `Technical Plan`, and `test_mis_pacientes.py` (`Line 174`), compounding `Q1`, `Q3`, and post-`401` (`allow_retry=False`) recovery gaps.
3. **Authorization Boundary Contradiction (`preId` Isolation vs. `profesionales` / `prestador` Filter) & Missing `geclisa_pre_id` Fallback (`Major`)** — `Identidad` (`Line 76`) and `NFR` (`Line 150`) lock `preId` to the authenticated physician's profile while exposing `profesionales`, `simpleporfiltro`, and a `prestador` filter; missing `geclisa_pre_id` creates a landing-page dead-end.
4. **BFF vs. Upstream Route Ambiguity & Unspecified `importar` Contract / Idempotency (`Major`)** — `Capa Backend` (`Lines 83-98`) mixes BFF `/api/mis-pacientes/*` paths with upstream Centrovisión paths, Mermaid omits `validar-carga/{meId}`, and `POST /api/geclisa/pacientes/importar` lacks schemas, idempotency, and demographic-drift rules.
5. **Auditability (`G5`), RBAC Module Naming (`RecepcionPacientesDia` vs. `asesoramiento-recepcion`), & Frontend Test Gaps (`Major`)** — `G5` lacks structured audit logging, `asesoramiento-recepcion` is not explicitly mapped to `RecepcionPacientesDia`, and `Verification Plan` lacks automated frontend tests for `401` state preservation.

---

## Prioritized Findings (Blockers -> Major -> Nits)

### 1. In-RAM Session Store vs. Multi-Worker / Restart Topology in Railway - Severity: Blocker
* **Affected Scope:** `Lines 28, 44, 75, 115, 150, 166, 206`
* **Recommendation:** Enforce `WEB_CONCURRENCY=1` with documented restart trade-off, or back `GeclisaPhysicianSessionManager` with an ephemeral encrypted store (short-TTL Redis or `HttpOnly` AES-GCM sealed cookie).

### 2. Unresolved Clinical Gates (`Q1`, `Q3`) & Unspecified `en-curso` Conflict / Post-401 Recovery - Severity: Blocker
* **Affected Scope:** `Lines 31, 43, 45, 58-59, 65, 81, 94-98, 151, 162, 166, 174, 190, 194`
* **Recommendation:** Resolve `Q1` and `Q3` before coding, add a state-transition & conflict matrix, and specify deterministic post-`401` UX.

### 3. Contradiction Between Strict `preId` Isolation and `profesionales` / `prestador` Filter Endpoints + Missing `geclisa_pre_id` Fallback - Severity: Major
* **Affected Scope:** `Lines 29, 51, 76, 85, 107, 150, 152, 162, 174, 190, 198`
* **Recommendation:** Remove `profesionales`/`simpleporfiltro` and `prestador` filter if 1:1 locked, or split read vs. write authorization; add an unmapped-profile onboarding state in `page.tsx`.

### 4. BFF vs. Upstream Route Ambiguity & Missing Contract/Idempotency for `POST /api/geclisa/pacientes/importar` - Severity: Major
* **Affected Scope:** `Lines 23, 65, 83-98, 102, 112-122, 138, 162, 166, 194, 208`
* **Recommendation:** Separate BFF routes from upstream `GeclisaClient` paths, update Mermaid, document `importar` schemas/idempotency, and consider batch lookup on `turnos-por-dia` load.

### 5. Unbacked Traceability Promise (`G5`), RBAC Module Naming Drift (`RecepcionPacientesDia` vs. `asesoramiento-recepcion`), & Missing Frontend Automated Tests - Severity: Major
* **Affected Scope:** `Lines 11, 27, 31, 38, 107, 150, 166, 198, 202-209`
* **Recommendation:** Define structured backend audit logs, clarify `asesoramiento-recepcion` -> `RecepcionPacientesDia`, add `misPacientesApi.ts` `401` tests, and add a brief domain glossary.
