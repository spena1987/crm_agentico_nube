# Goldfish Annotated Review Report (Re-Review Pass 2)

**Status:** resolved
**Target:** `docs/designs/asistente_diagnostico_oftalmologico_ia.md` (`full file`, lines 1–196)

## Prioritized Findings & AI Suggestions

### [Issue 1 (B1)] [`egm-design` / `egm-structural` / `egm-zoom-out` / `egm-comprehension`] - Severity: Blocker
*   **Affected Scope:** [L60-L83](docs/designs/asistente_diagnostico_oftalmologico_ia.md#L60-L83) (`Technical Plan §1`) & [L123](docs/designs/asistente_diagnostico_oftalmologico_ia.md#L123) (`Non-Functional Requirements`)
*   **Discrepancy Description:** `NFR` afirma `"8 s Etapa 1 en paralelo con descarga/contexto"`, lo cual es imposible respecto a la descarga de PDFs desde `geclisa` (Etapa 1 necesita los bytes). Además, `8 s + 7 s + 4 s = 19 s` solo en Gemini deja `1 s` para descarga (sin timeout) y lectura HCE.
*   **Rationale:** El presupuesto `<= 20 s` no es realizable en peor caso sin acotar I/O y corregir la dependencia secuencial.
*   ***AI Suggestion:*** PROPOSE FIX
*   ***Justification:*** Aritmética de latencia verificada.
*   ***Proposed Edit:***
    *   Location: `Technical Plan §1`, `Non-Functional Requirements` y `Detailed Implementation Plan > Ítem 2`
    *   Change: Explicitar que la **descarga de PDFs (`timeout 3 s`) + lectura HCE** ocurren en paralelo *antes* de Etapa 1; ajustar Etapa 1 a `7 s`, Etapa 2 a `6 s` y fallback a `3 s` (`3 + 7 + 6 + 3 = 19 s <= 20 s`) bajo `asyncio.timeout(19)`.

### [Issue 2 (B2)] [`egm-design` / `egm-inventive-catalyst` / `egm-implementation-readiness` / `egm-style`] - Severity: Blocker
*   **Affected Scope:** [L26](docs/designs/asistente_diagnostico_oftalmologico_ia.md#L26), [L74](docs/designs/asistente_diagnostico_oftalmologico_ia.md#L74), [L93](docs/designs/asistente_diagnostico_oftalmologico_ia.md#L93), [L146](docs/designs/asistente_diagnostico_oftalmologico_ia.md#L146) (Guardrails PHI/AI Studio y *allowlist*)
*   **Discrepancy Description:** Falta bloqueo técnico *fail-closed* si `GOOGLE_GENAI_USE_VERTEXAI != true` en producción; `"recorte determinista previo del encabezado"` no tiene componente; y no se enumera la *allowlist* exacta sin PII (ni cómo se trata el texto libre de `últimas evoluciones` y `consulta_notes`).
*   **Rationale:** Una regla meramente procedimental no impide fugas de PHI en AI Studio si se configura mal el entorno.
*   ***AI Suggestion:*** PROPOSE FIX
*   ***Justification:*** Defensa en profundidad en startup y contrato explícito de datos enviados al LLM.
*   ***Proposed Edit:***
    *   Location: `Goals`, `Technical Plan §1 y §3`, `NFR` y `Detailed Implementation Plan`
    *   Change: Añadir guardrail *fail-closed* (`ENVIRONMENT == "production"` + `CLINICAL_AI_ENABLED=true` sin `GOOGLE_GENAI_USE_VERTEXAI=true` -> rechaza ejecución con `503`); eliminar el recorte determinista de v1 (operar solo con PDFs sintéticos/anonimizados en modelado); listar la *allowlist* exacta (`edad`, `sexo`, `antecedentes_oculares`, `antecedentes_generales`, `medicacion_habitual`, `alergias`, `cirugias_previas`, excluyendo texto libre sin sanear de `últimas evoluciones`); y suprimir `input_value` en logs de errores Pydantic.

### [Issue 3 (B3)] [`egm-design` / `egm-comprehension` / `egm-implementation-readiness`] - Severity: Blocker
*   **Affected Scope:** [L92](docs/designs/asistente_diagnostico_oftalmologico_ia.md#L92), [L146](docs/designs/asistente_diagnostico_oftalmologico_ia.md#L146), [L160](docs/designs/asistente_diagnostico_oftalmologico_ia.md#L160) (Payload inline, RAM y conteo de páginas)
*   **Discrepancy Description:** PDFs de `< 15 MB` crecen a `~19.3 MB` en base64 (borde del límite REST de `20 MB` de Gemini) y `4 × 15 MB = 60 MB` en RAM sin semáforo de concurrencia. No se especifica librería de conteo de páginas (`pypdf`) ni código HTTP de rechazo.
*   **Rationale:** Riesgo de fallo 4xx en Gemini y picos de memoria OOM en Railway.
*   ***AI Suggestion:*** PROPOSE FIX
*   ***Justification:*** Límites conservadores con margen real y librería ya disponible (`pypdf>=4.0.0`).
*   ***Proposed Edit:***
    *   Location: `Technical Plan §3` y `Detailed Implementation Plan > Ítems 2 y 4`
    *   Change: Bajar límite inline a `<= 10 MB` por PDF; añadir `asyncio.Semaphore(4)` global para concurrencia; especificar `pypdf.PdfReader` para validar `<= 10` páginas; y definir códigos HTTP (`413 Payload Too Large` por tamaño, `422 Unprocessable Entity` por exceso de páginas o PDF corrupto).

### [Issue 4 (B4)] [`egm-implementation-readiness` / `egm-codebase-details` / `egm-comprehension` / `egm-design`] - Severity: Blocker
*   **Affected Scope:** [L131-L139](docs/designs/asistente_diagnostico_oftalmologico_ia.md#L131-L139), [L147](docs/designs/asistente_diagnostico_oftalmologico_ia.md#L147), [L154](docs/designs/asistente_diagnostico_oftalmologico_ia.md#L154), [L175-L179](docs/designs/asistente_diagnostico_oftalmologico_ia.md#L175-L179) (Contratos Pydantic, lateralidad, Auth/IDOR e integración UI)
*   **Discrepancy Description:** Faltan `StudyRef`, tipos de `EyeMetricItem`/`failed_studies`/`differential_diagnoses`/`therapeutic_approaches`/`model_used`; regla concreta ante discrepancia `OD`/`OI`; dependencia exacta de `app/auth.py` y fuente IDOR (`403`/`404`); y desajuste en frontend porque `EstudioOftalmo` no declara `as_id`/`am_id` (`TabGeclisaLegado.tsx` consume `GET /api/geclisa/pacientes/{paciente_id}/archivos` sin `am_id`) y `TabEstudios.tsx` no recibe `paciente` ni `onUpdateConsultaActiva`.
*   **Rationale:** Sin estos contratos, el implementador debe tomar decisiones de arquitectura y seguridad por su cuenta.
*   ***AI Suggestion:*** PROPOSE FIX
*   ***Justification:*** Verificado contra `types.ts`, `TabGeclisaLegado.tsx`, `app/auth.py` y `geclisa_client.py`.
*   ***Proposed Edit:***
    *   Location: `Technical Plan §1 y §4` y `Detailed Implementation Plan > Ítems 1, 2, 3 y 7`
    *   Change: Especificar todos los modelos Pydantic (`StudyRef`, `EyeMetricItem`, `FailedStudy`, `DifferentialDiagnosis`, `TherapeuticApproach`, `ClinicalAnalysisResponse`); definir política ante mismatch `OD`/`OI` (`legible=False`, `laterality_mismatch=True`, warning bloqueante en UI y exclusión de razonamiento confiable en Etapa 2); fijar `resolve_authenticated_physician` de `app/auth.py` + verificación IDOR contra `geclisa_client.listar_archivos_historia_clinica(ficha_id)` (`403 Forbidden`); y montar `ClinicalAiStudyAssistant.tsx` en `ModalHistoriaClinica.tsx` / `TabGeclisaLegado.tsx` (consumiendo `/api/geclisa/pacientes/{paciente_id}/archivos` con `am_id=1` por defecto y callback `onApplyDraftToConsulta`).

### [Issue 5 (M1)] [`egm-zoom-out` / `egm-implementation-readiness` / `egm-design`] - Severity: Major
*   **Affected Scope:** [L65](docs/designs/asistente_diagnostico_oftalmologico_ia.md#L65), [L76-L82](docs/designs/asistente_diagnostico_oftalmologico_ia.md#L76-L82), [L147](docs/designs/asistente_diagnostico_oftalmologico_ia.md#L147), [L166](docs/designs/asistente_diagnostico_oftalmologico_ia.md#L166) (Redis en v1 y matriz de fallbacks)
*   **Discrepancy Description:** Caché en Redis en v1 agrega complejidad de invalidación y versionado antes de demostrar re-análisis frecuentes en el piloto. Además, `GEMINI_EXTRACTION_FALLBACK_MODEL` aparece en `.env.example` sin uso definido y existen 4 rutas de modelos.
*   **Rationale:** Simplificar v1 reduce superficie de fallos e inconsistencias entre doc y `.env.example`.
*   ***AI Suggestion:*** PROPOSE FIX
*   ***Justification:*** Alineado con Stage 5 y Stage 8 Zoom Out.
*   ***Proposed Edit:***
    *   Location: `Technical Plan §1`, Mermaid, `Detailed Implementation Plan > Ítems 2 y 5`
    *   Change: Diferir caché Redis a una iteración posterior tras medir el piloto (manteniendo únicamente `GEMINI_EXTRACTION_MODEL` y `GEMINI_REASONING_MODEL`, con Etapa 2 fallback reutilizando `GEMINI_EXTRACTION_MODEL` en texto puro).

### [Issue 6 (M2)] [`egm-design` / `egm-implementation-readiness` / `egm-comprehension`] - Severity: Major
*   **Affected Scope:** [L76-L83](docs/designs/asistente_diagnostico_oftalmologico_ia.md#L76-L83), [L123](docs/designs/asistente_diagnostico_oftalmologico_ia.md#L123), [L148](docs/designs/asistente_diagnostico_oftalmologico_ia.md#L148) (Fallo total de Etapa 1/2, `429` y Structured Outputs en Etapa 2)
*   **Discrepancy Description:** No se define qué pasa si fallan todos los estudios en Etapa 1, si Etapa 2 agota primario + fallback, ni cómo se responde ante `429 ResourceExhausted` o si Etapa 2 usa `response_schema`.
*   **Rationale:** Evita alucinaciones sin datos objetivos y comportamientos HTTP ambiguos.
*   ***AI Suggestion:*** PROPOSE FIX
*   ***Justification:*** Completa la matriz de resiliencia de ambas etapas.
*   ***Proposed Edit:***
    *   Location: `Technical Plan §1` y `Detailed Implementation Plan > Ítem 2`
    *   Change: Si `extracted_studies` está vacío, omitir Etapa 2 y devolver `ClinicalAnalysisResponse` con `failed_studies` y `reasoning_error`; si Etapa 2 falla en ambos intentos, devolver los `extracted_studies` con `reasoning_error` (preservando el trabajo de Etapa 1); ante `429`, responder HTTP `429` con cabecera `Retry-After`; usar `response_schema=ClinicalSynthesisOutput` en Etapa 2.

### [Issue 7 (M3)] [`egm-codebase-details` / `egm-implementation-readiness`] - Severity: Major
*   **Affected Scope:** [L154](docs/designs/asistente_diagnostico_oftalmologico_ia.md#L154), [L160](docs/designs/asistente_diagnostico_oftalmologico_ia.md#L160), [L172](docs/designs/asistente_diagnostico_oftalmologico_ia.md#L172), [L178](docs/designs/asistente_diagnostico_oftalmologico_ia.md#L178) (Prefijo de router, hook React y condiciones de *acknowledge*)
*   **Discrepancy Description:** `main.py` monta los routers con `app.include_router(router)` sin `prefix` (el prefijo vive en `APIRouter(prefix="/api/...")`); faltan la firma de retorno de `useClinicalAiAnalysis` y las condiciones exactas de *acknowledge*.
*   **Rationale:** Evita doble prefijo de ruta (`/api/clinical-ai/api/clinical-ai/analyze`) y ambigüedad en frontend.
*   ***AI Suggestion:*** PROPOSE FIX
*   ***Justification:*** Verificado en `main.py`, `mis_pacientes_router.py` y `prescripciones.py`.
*   ***Proposed Edit:***
    *   Location: `Detailed Implementation Plan > Ítems 3, 4, 6 y 7`
    *   Change: Declarar `APIRouter(prefix="/api/clinical-ai")` en `clinical_ai_router.py` con `@router.post("/analyze")` y montar con `app.include_router(clinical_ai_router)` en `main.py`; definir retorno de `useClinicalAiAnalysis` (`{ status, data, error, analyze, cancel, reset }`); y listar condiciones exactas de *acknowledge* (`legibility_warnings.length > 0 || laterality_mismatch || status === "ilegible" || degraded_fallback || failed_studies.length > 0 || Boolean(reasoning_error)`).

### [Issue 8 (N1 & N2)] [`egm-style` / `egm-comprehension` / `egm-codebase-details`] - Severity: Nit
*   **Affected Scope:** [L11-L38](docs/designs/asistente_diagnostico_oftalmologico_ia.md#L11-L38), [L88](docs/designs/asistente_diagnostico_oftalmologico_ia.md#L88), [L107-L119](docs/designs/asistente_diagnostico_oftalmologico_ia.md#L107-L119), [L160](docs/designs/asistente_diagnostico_oftalmologico_ia.md#L160), [L190-L192](docs/designs/asistente_diagnostico_oftalmologico_ia.md#L190-L192)
*   **Discrepancy Description:** Corregir `"resolución mínima (DPI) promedio"`, calibrar redacción BAA/Vertex AI, expandir acrónimos (`HCE`, `CRM`, `Ley 25.326`, `as_id`/`am_id`), fijar `google-genai>=1.46.0` (verificada en venv), aclarar `asyncio.to_thread` en `descargar_archivo_historia_clinica` y side-effects de `get_or_create_historia`, controlar visibilidad en UI con `NEXT_PUBLIC_CLINICAL_AI_ENABLED` y limpiar condicionales de `Verification Plan`.
*   **Rationale:** Pulido final de precisión, estilo y alineación con el repositorio.
*   ***AI Suggestion:*** PROPOSE FIX
*   ***Justification:*** Cambios puntuales de bajo costo que cierran todos los nits abiertos.
*   ***Proposed Edit:***
    *   Location: Secciones correspondientes a lo largo del documento
    *   Change: Aplicar todas las precisiones textuales y `google-genai>=1.46.0`.
