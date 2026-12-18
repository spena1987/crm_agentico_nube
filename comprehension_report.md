# Stage 6: Comprehension Report

**Target:** `docs/designs/mis_pacientes_geclisa_medicos.md` (`FeatureRange: 1..155`, `DetailedRange: 156..213`)  
**Reviewer:** `egm-comprehension`

---

**What this proposes**
This document proposes adding a new `/mis-pacientes` ("Mis Pacientes") module and landing page exclusively for users with the medical professional role, replacing their current use of `agenda-geclisa` and `RecepcionPacientesDia` without altering views for reception or other roles. Doctors authenticate once per shift with their personal Geclisa credentials via `ModalSesionGeclisa` and `GeclisaPhysicianSessionManager`, which stores their JWT in backend RAM and reuses it across both `/mis-pacientes` and electronic prescriptions. Through a new FastAPI BFF router (`mis_pacientes_router.py`) and dedicated methods in `GeclisaClient`, doctors can view daily appointments, manage filters and privacy levels, check debt, and execute patient consultation state transitions (`en-curso`, `atendido`, `no-atendido`). When opening a clinical record, the system resolves or creates the patient in Supabase via `POST /api/geclisa/pacientes/importar` to obtain a local UUID before launching `ModalHistoriaClinica`.

**How the existing system works, per this document**
Currently, doctors in the CRM must switch between three separate places: `agenda-geclisa` (appointment list), `historias-clinicas` (manual patient search), and `ModalSesionGeclisa` (which only prompts for authentication when signing prescriptions). When opening a clinical record from `frontend/src/app/agenda-geclisa/page.tsx`, the UI passes a numeric `ficha_id` from Geclisa directly to `ModalHistoriaClinica`, which fails or returns empty records because `ModalHistoriaClinica` queries `GET /api/oftalmo/historia/{pacienteId}` expecting a local Supabase UUID from the `pacientes` table. Meanwhile, `historias-clinicas/page.tsx` already uses `POST /api/geclisa/pacientes/importar` to resolve or create patients in Supabase by `geclisa_ficha_id` or `dni`. Additionally, the current agenda view does not let doctors perform Geclisa consultation-room state transitions, privacy updates, or per-provider filter persistence under their own authenticated Geclisa session.

---

### Findings

1. **Severity**: Major  
   **Affected Scope**: `meId` and `validar-carga/{meId}` gate (`Open Questions` Q1 line 43, `CUJ 3` line 65, `Technical Plan` lines 97–98, `Detailed Implementation Plan` lines 166, 174)  
   **Discrepancy Description & Rationale**: The document never defines what `meId` represents in the domain or how it differs from `turnoId` and `fichaId`. Furthermore, the "Compuerta condicional de apertura HCE" (lines 97–98) does not explain what `GET /api/Atenciones/validar-carga/{meId}` actually validates, what happens if it fails when `meId > 0` (hard block vs. warning), or where its required parameters (`pedEstId`, `esCopia`, `origenAtencion`) come from.

2. **Severity**: Major  
   **Affected Scope**: `prestador` / `profesionales` filtering vs. `preId` locking (`Goals` G3 line 29, `Technical Plan` lines 76, 85, 150, `Detailed Implementation Plan` lines 162, 190)  
   **Discrepancy Description & Rationale**: Lines 76 and 150 state that `preId` is strictly resolved from the authenticated user's profile and that cross-provider queries are blocked. However, lines 29 and 85 introduce `GET /api/mis-pacientes/profesionales` and `GET /api/prestadores/simpleporfiltro`, and line 190 includes a `prestador` filter in `MisPacientesFiltros.tsx`.

3. **Severity**: Major  
   **Affected Scope**: `RecepcionPacientesDia` vs. `asesoramiento-recepcion` (`Overview` line 11, `Goals` G1 line 27, `Non-Goals` NG3 line 37, `Technical Plan` line 107, `Detailed Implementation Plan` line 198, `Verification Plan` line 209)  
   **Discrepancy Description & Rationale**: Overview and Goals state `/mis-pacientes` replaces `agenda-geclisa` and `RecepcionPacientesDia` for doctors, while RBAC sections (lines 107, 198) disable `agenda-geclisa` and `asesoramiento-recepcion` without defining `asesoramiento-recepcion` or clarifying whether it is the module code for `RecepcionPacientesDia`.

4. **Severity**: Major  
   **Affected Scope**: Undefined external systems and domain concepts: `Geclisa` / `Centrovisión` and `niveles-privacidad` (`Overview` lines 11–13, `Goals` G3 line 29, `Technical Plan` lines 87, 93, `Detailed Implementation Plan` line 190)  
   **Discrepancy Description & Rationale**: The document assumes the reader already knows what "Geclisa" and "Centrovisión" are and how they relate, and does not explain what clinic behavior "nivel de privacidad" (`niveles-privacidad`, `actualizar-nivel-privacidad`) controls.

5. **Severity**: Major  
   **Affected Scope**: Concurrent `en-curso` confirmation (`CUJ 2` lines 55–59 vs. `Detailed Implementation Plan` item 9, line 194)  
   **Discrepancy Description & Rationale**: Line 194 introduces "confirmación preventiva si ya existe otro paciente en curso" in `frontend/src/app/mis-pacientes/page.tsx`, which is not described in CUJ 2 or the Technical Plan, leaving unclear what happens after confirmation.

6. **Severity**: Nit  
   **Affected Scope**: Undefined acronym `HCE` (`Technical Plan` line 97)  
   **Discrepancy Description & Rationale**: Line 97 uses `HCE` without defining it anywhere in the document.

7. **Severity**: Nit  
   **Affected Scope**: Unexplained endpoint and query flags (`Goals` G3 line 29, `Technical Plan` lines 86, 88, `Detailed Implementation Plan` line 162)  
   **Discrepancy Description & Rationale**: `prestadores-cronogramas-vigentes` and `turnos-por-dia` flags `ocultarAtendidosNoRecep` and `soloSinDiagnostico` are listed without brief definitions.

8. **Severity**: Nit  
   **Affected Scope**: `Non-Goals` NG5 (`otras-atenciones-del-dia`, line 39)  
   **Discrepancy Description & Rationale**: NG5 excludes `otras-atenciones-del-dia` without explaining what it is or why it was expected.
