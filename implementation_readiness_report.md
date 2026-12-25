# Implementation Readiness Report (Stage 9 — Re-Review)

* **Target:** `docs/designs/asistente_diagnostico_oftalmologico_ia.md` (`DetailedRange`: lines 127–196)
* **Reviewers:** `egm-implementation-readiness`, `egm-codebase-details`, `egm-style`
* **Verdict:** **No listo para implementación directa sin decisiones de diseño.**

---

## Blockers

1. **Esquemas Pydantic incompletos y tipos indefinidos (`egm-implementation-readiness`)**
   * Falta definición de `StudyRef` (`as_id`, `am_id`, `study_type`), tipos/estructuras de `failed_studies`, `differential_diagnoses`, `therapeutic_approaches`, `model_used`, `degraded_fallback` y campos de `EyeMetricItem`.
2. **Regla de validación post-extracción de lateralidad `OD`/`OI` sin especificar (`egm-implementation-readiness`).**
3. **Límite de `10` páginas/PDF sin librería definida (`pypdf`/`pymupdf`) en `requirements.txt` ni política de error HTTP (`egm-implementation-readiness`).**
4. **Allowlist sin PII de `HistoriaOftalmoService` indefinida (`egm-implementation-readiness`).**
5. **Control de acceso (`app/auth.py`: `resolve_authenticated_physician` vs `require_module_permission`) y validación IDOR sin especificar (`egm-implementation-readiness`, `egm-codebase-details`).**
6. **Integración UI incompleta en `TabEstudios.tsx`, `types.ts` y `ModalHistoriaClinica.tsx` (`egm-implementation-readiness`, `egm-codebase-details`):** `EstudioOftalmo` no tiene `as_id`/`am_id` (`TabGeclisaLegado.tsx` usa `GET /api/geclisa/pacientes/{paciente_id}/archivos` sin `am_id`), y `TabEstudios.tsx` no recibe `paciente` ni `onUpdateConsultaActiva`.

---

## Majors

7. **Convención de prefijo de routers en `main.py` vs `backend/app/routers/*.py` (`egm-codebase-details`):** Los routers declaran `APIRouter(prefix="/api/...")` internamente y `main.py` hace `app.include_router(router)` sin `prefix` (evitar doble prefijo).
8. **Inconsistencia de modelos fallback entre el servicio y `.env.example` (`egm-implementation-readiness`).**
9. **Comportamiento ante fallo total de Etapa 1 o doble timeout en Etapa 2 (`egm-implementation-readiness`).**
10. **Detalles de Redis, colisión de clave (`study_type`) y naturaleza síncrona de `geclisa_client` (`egm-implementation-readiness`).**
11. **Contratos de prompts/Structured Outputs en Etapa 2 y firma de `useClinicalAiAnalysis` + condiciones de *acknowledge* (`egm-implementation-readiness`).**

---

## Nits

12. Fijar versión mínima probada de `google-genai` (`>=1.46.0` verificada en venv), aclarar `asyncio.to_thread` explícito en `descargar_archivo_historia_clinica` y side-effects de `get_or_create_historia`, y calibrar condicionales de `Verification Plan` y terminología menor (`egm-codebase-details`, `egm-style`).
