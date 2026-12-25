# Consolidated Review Report (Re-Review) — Asistente Diagnóstico Oftalmológico con IA

* **Target:** `docs/designs/asistente_diagnostico_oftalmologico_ia.md`
* **Flow:** Uninterrupted Full Flow (Stages 5, 6, 7, 8, 9)
* **Date:** 2026-12-19
* **Overall Verdict:** **NO LISTO PARA IMPLEMENTAR (Blocked)** — Se resolvieron los bloqueantes mayores de la primera pasada (integración real con `HistoriaOftalmoService` y `geclisa_client`, eliminación de SSE/`/confirm` y estandarización `OD`/`OI`), pero persisten 4 bloqueantes de contratos, límites de memoria/latencia, seguridad PHI e integración UI en `TabEstudios.tsx` / `TabGeclisaLegado.tsx`.

---

## 🔴 Blockers (Acción obligatoria antes de implementar)

### B1. Presupuesto de latencia (`<= 20 s`) y paralelismo imposible en Etapa 1
* **Problema:** `NFR` (L123) afirma `"8 s Etapa 1 en paralelo con descarga/contexto"`, pero Etapa 1 requiere los bytes descargados desde `geclisa` (solo puede paralelizarse con la lectura de historia clínica). Además, `8 s` (Etapa 1) + `7 s` (Etapa 2) + `4 s` (fallback) = `19 s` solo en Gemini, dejando `1 s` para descarga de hasta 4 PDFs (sin timeout definido) y lectura de HCE.
* **Acción requerida:** Corregir el texto de paralelismo (descarga + contexto en paralelo, luego Etapa 1), fijar timeout explícito para descarga `geclisa` (ej. `3 s`) y ajustar presupuesto/deadline global (o validar primero latencia real en el piloto de 10–15 PDFs).

### B2. Guardrail técnico de PHI/PII hacia AI Studio y saneamiento de texto libre
* **Problema:** Se confía la protección en AI Studio a una regla operativa ("usar solo PDFs anonimizados") sin bloqueo *fail-closed* si `GOOGLE_GENAI_USE_VERTEXAI != true` en producción. Se menciona `"recorte determinista previo del encabezado"` (L93) sin ningún componente asignado. Además, `consulta_notes` y `últimas evoluciones` (texto libre) no tienen saneamiento ni *allowlist* de campos exactos definida en `HistoriaOftalmoService`.
* **Acción requerida:** Añadir guardrail *fail-closed* en startup/router para entornos productivos, decidir si el recorte de encabezado se descarta en v1 en favor de datos sintéticos, y enumerar explícitamente la *allowlist* sin PII (excluyendo o saneando texto libre).

### B3. Límites de payload inline (`< 15 MB`), conteo de páginas y riesgo de memoria
* **Problema:** Enviar PDFs de hasta `14.5 MB` *inline* crece ~33% en base64 (`~19.3 MB`), al borde del límite REST de `20 MB` de Gemini; 4 PDFs × 15 MB = 60 MB en RAM por request sin semáforo de concurrencia. Además, para validar `10` páginas/PDF falta especificar la librería en `backend/requirements.txt` (p. ej. `pypdf`, ya presente en el entorno, o `pymupdf`) y el código HTTP de rechazo (`413`/`422`).
* **Acción requerida:** Bajar el límite inline por PDF (p. ej. `<= 10 MB`), añadir semáforo de concurrencia, especificar `pypdf` para conteo de páginas y definir código HTTP ante exceso.

### B4. Contratos Pydantic, Auth/IDOR, regla `OD`/`OI` e integración UI incompletos
* **Problema:**
  1. Faltan definiciones de `StudyRef`, `failed_studies`, `differential_diagnoses`, `therapeutic_approaches`, `model_used` y tipos exactos de `EyeMetricItem`.
  2. Falta la regla concreta ante discrepancia de lateralidad post-extracción (`raw_laterality_label_detected` vs `od`/`oi`).
  3. Falta elegir la dependencia exacta de `app/auth.py` (`resolve_authenticated_physician` vs `require_module_permission`), la fuente de verdad para validar IDOR `(as_id, am_id)` contra `paciente_id` y su código HTTP (`403`/`404`).
  4. En frontend, `EstudioOftalmo` (`historia-clinica/types.ts`) no tiene `as_id`/`am_id` (hoy `TabGeclisaLegado.tsx` usa `GET /api/geclisa/pacientes/{paciente_id}/archivos` sin `am_id`, usando `am_id=1` por defecto) y `TabEstudios.tsx` no recibe `paciente` ni `onUpdateConsultaActiva`.
* **Acción requerida:** Completar los esquemas Pydantic, definir la política ante mismatch `OD`/`OI`, especificar auth + fuente IDOR, y precisar los cambios en `ModalHistoriaClinica.tsx`, `TabEstudios.tsx` / `TabGeclisaLegado.tsx` y `types.ts`.

---

## 🟡 Majors (Simplificación, resiliencia y consistencia)

### M1. Simplificar v1: diferir caché Redis y unificar matriz de modelos/fallbacks
* **Hallazgo:** En consultas de 15 minutos cada estudio se analiza una vez; Redis en v1 (con wrappers síncronos, clave inconsistente `v1` vs `schema_version` y sin `study_type`) es optimización prematura. Además, `GEMINI_EXTRACTION_FALLBACK_MODEL` aparece en `.env.example` sin uso definido en el flujo, y se definen 4 rutas de modelos antes de medir el piloto.
* **Acción requerida:** Omitir Redis en v1 (o unificar clave completa si se mantiene) y definir una política única y clara de modelos/fallback para Etapa 1 y Etapa 2.

### M2. Manejo de fallo total en Etapa 1, doble timeout en Etapa 2 y `429 ResourceExhausted`
* **Hallazgo:** Si todos los estudios fallan en Etapa 1, no debe ejecutarse Etapa 2 sin métricas objetivas. Si Etapa 2 agota primario y fallback, debe definirse si devuelve `ClinicalAnalysisResponse` parcial (solo `extracted_studies`) o error HTTP `504`/`502`. Falta estrategia concreta ante `429` y uso de `Structured Outputs` en Etapa 2.
* **Acción requerida:** Documentar la matriz de fallos totales/parciales y la respuesta HTTP ante `429`.

### M3. Convención de prefijo de routers en `main.py` y firma del hook React + *acknowledge*
* **Hallazgo:** En el repo, los routers declaran `APIRouter(prefix="/api/...")` dentro del módulo y `main.py` hace `app.include_router(router)` sin `prefix` (evitar doble prefijo). En frontend, faltan los estados/métodos exactos de `useClinicalAiAnalysis` y las condiciones exactas que disparan el *acknowledge* obligatorio.
* **Acción requerida:** Alinear montaje del router con la convención del repo y especificar la interfaz de `useClinicalAiAnalysis`.

---

## 🟢 Nits (Estilo, glosario y detalles menores)

* **N1. Calibración de estilo y terminología:** Corregir `"resolución mínima (DPI) promedio"` en `Question 1`; calibrar redacción de Vertex AI/BAA (habilitador técnico sujeto a configuración en GCP); definir `geclisa`, `HCE`, `CRM`, `Ley 25.326`, `as_id`/`am_id`; reemplazar expresiones coloquiales/subjetivas (`"si hace falta"`, `"si falta"`, `"complejidad innecesaria"`, `"Rejected by author:"` en documento en español).
* **N2. Ajustes menores de código y verificación:** Fijar `google-genai>=1.46.0` (verificada en `backend/venv`); usar `@router.post("/analyze")`; usar método de solo lectura (`get_historia_if_exists`) o contemplar side-effects de `get_or_create_historia`; definir si `CLINICAL_AI_ENABLED=false` oculta el panel en UI; eliminar condicionales en `Verification Plan` y añadir estimación de costo de tokens.

---

## Traceability Matrix

| Consolidated ID | Priority | Source Reports & Findings |
| :--- | :--- | :--- |
| **B1** (Latencia `<= 20 s` y paralelismo imposible) | 🔴 Blocker | Stage 6 (#6), Stage 7 (`design` #2; `structural` #1), Stage 5 (`inventive` #2), Stage 8 (#1) |
| **B2** (Guardrail PHI/AI Studio, recorte y texto libre) | 🔴 Blocker | Stage 5 (`inventive` #1), Stage 7 (`design` #1; `style` F-M3), Stage 8 (M4), Stage 9 (`readiness` #4) |
| **B3** (Payload `< 15 MB` vs 20 MB REST, RAM, `pypdf`) | 🔴 Blocker | Stage 6 (#3), Stage 7 (`design` #3), Stage 8 (M3), Stage 9 (`readiness` #3) |
| **B4** (Esquemas, Auth/IDOR, mismatch `OD`/`OI`, UI Geclisa) | 🔴 Blocker | Stage 5 (`zoom_out` #3), Stage 6 (#1, #2, #4), Stage 7 (`design` #4, #6), Stage 8 (M5), Stage 9 (`readiness` #1, #2, #5, #6; `codebase` #1, #2) |
| **M1** (Redis en v1 y matriz de fallbacks/modelos) | 🟡 Major | Stage 5 (`zoom_out` #1, #2), Stage 6 (#5), Stage 7 (`design` #7), Stage 8 (M1, M2), Stage 9 (`readiness` #1, #3) |
| **M2** (Fallo total Etapa 1/2, `429`, Etapa 2 schema) | 🟡 Major | Stage 6 (#5), Stage 7 (`design` #5), Stage 9 (`readiness` #2, #4) |
| **M3** (Prefijo router `main.py`, hook UI, *acknowledge*) | 🟡 Major | Stage 9 (`readiness` #5; `codebase` #3) |
| **N1–N2** (Glosario, estilo, `google-genai>=1.46.0`, Nits) | 🟢 Nit | Stage 5 (`zoom_out` Nits; `inventive` #4), Stage 6 (#7, #8), Stage 7 (`structural` Nits; `style` Nits; `design` #9, #10), Stage 8 (Nits), Stage 9 (`readiness` Nits; `codebase` Nits) |
