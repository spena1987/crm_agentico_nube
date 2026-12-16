# Stage 7: Critic Report

**Target:** `docs/designs/mis_pacientes_geclisa_medicos.md` (`FeatureRange: 1..155`)  
**Reviewers:** `egm-design`, `egm-structural`, `egm-style`

---

## Severity Breakdown
* **Blocker:** 0
* **Major:** 6
* **Nit:** 5

---

## Prioritized Findings (Blockers -> Major -> Nits)

### 1. Ambigüedad entre rutas BFF de FastAPI y endpoints upstream de Geclisa + contrato faltante de `importar` - Severity: Major
* **Reviewer Lens:** `egm-design`, `egm-structural`
* **Affected Scope:** Lines 23, 83–98, 102, 113–122
* **Discrepancy Description:** La Sección 2 (`Capa Backend`) mezcla rutas de Geclisa Centrovisión (`/api/Prestadores/...`, `/api/Atenciones/validar-carga/{meId}`, `/api/taxonomy/niveles-privacidad`) con rutas bajo `/api/mis-pacientes/...` sin distinguir cuáles son endpoints nuevos del BFF en `mis_pacientes_router.py` y cuáles son rutas upstream consumidas por `GeclisaClient`. Además, `POST /api/geclisa/pacientes/importar` carece de contrato de request/response y manejo de errores.

### 2. Riesgo de pérdida de sesión en RAM ante múltiples workers en Railway (Q2 sin mitigación operativa) - Severity: Major
* **Reviewer Lens:** `egm-design`
* **Affected Scope:** Lines 28, 44, 75, 150
* **Discrepancy Description:** El Goal G2 promete una "sesión única de jornada", pero `GeclisaPhysicianSessionManager` guarda el JWT en RAM del proceso Python y Q2 deja abierto si producción corre con 1 o más workers.

### 3. Regla de autorización de `preId` vs. exposición de catálogo `profesionales` - Severity: Major
* **Reviewer Lens:** `egm-design`
* **Affected Scope:** Lines 76, 85–88, 150
* **Discrepancy Description:** Se afirma que `preId` se resuelve del perfil autenticado y se bloquean consultas cruzadas, pero se exponen `GET /api/mis-pacientes/profesionales` y `GET /api/prestadores/simpleporfiltro`.

### 4. Comportamiento indefinido de deuda pendiente, `validar-carga/{meId}` y conflictos de estado en CUJ 2 y CUJ 3 - Severity: Major
* **Reviewer Lens:** `egm-design`, `egm-structural`
* **Affected Scope:** Lines 43, 45, 58–59, 65, 98, 151
* **Discrepancy Description:** Q1 y Q3 dejan sin definir si deuda pendiente o `meId <= 0` bloquean o informan, CUJ 2 no cubre conflicto en `marcar-paciente-en-curso`, CUJ 1 no cubre error de credenciales o falta de `geclisa_pre_id`, y NFR Performance carece de umbrales numéricos.

### 5. Trazabilidad prometida en G5 sin respaldo en Technical Plan ni NFRs - Severity: Major
* **Reviewer Lens:** `egm-structural`
* **Affected Scope:** Lines 31, 73–108, 148–153
* **Discrepancy Description:** G5 promete "Tolerancia y trazabilidad ante errores externos", pero ni Technical Plan ni NFRs especifican qué eventos/campos se registran en auditoría/logs.

### 6. Diagrama de flujo incompleto y ausencia de matriz de transiciones de estado - Severity: Major
* **Reviewer Lens:** `egm-structural`
* **Affected Scope:** Lines 58, 94–98, 112–122
* **Discrepancy Description:** El diagrama Mermaid omite `validar-carga/{meId}` y no aclara el paso por backend de `/api/geclisa/pacientes/importar`; falta una matriz de transiciones válidas entre estados de turno.

### 7. Inconsistencia de idioma en subtítulo bajo sección en inglés - Severity: Nit
* **Reviewer Lens:** `egm-style`
* **Affected Scope:** Line 110 (`### Flujo de Datos` -> `### Data Flow`)

### 8. Terminología mixta para Historia Clínica y rutas sin barra inicial - Severity: Nit
* **Reviewer Lens:** `egm-style`
* **Affected Scope:** Lines 11, 19–20, 97, 102, 107

### 9. Agrupación desigual de rutas en Sección 2 - Severity: Nit
* **Reviewer Lens:** `egm-style`
* **Affected Scope:** Lines 86, 94–95

### 10. Goal G3 sobrecargado con inventario completo de endpoints - Severity: Nit
* **Reviewer Lens:** `egm-style`
* **Affected Scope:** Line 29

### 11. Redacción ambigua "frontend/backend" en CUJ 3 - Severity: Nit
* **Reviewer Lens:** `egm-style`
* **Affected Scope:** Line 65
