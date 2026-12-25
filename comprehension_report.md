# Comprehension Test Report (Stage 6 — Re-Review)

* **Target:** `docs/designs/asistente_diagnostico_oftalmologico_ia.md`
* **FeatureRange:** lines 1–126 | **DetailedRange:** lines 127–196
* **Reviewer:** `egm-comprehension`

---

## FeatureRange paraphrase

**Lo que propone:**
El documento propone incorporar un asistente de IA en la historia clínica oftalmológica del CRM para analizar estudios diagnósticos en PDF rasterizados (Pentacam, OCT y microscopía especular) junto con los antecedentes clínicos del paciente dentro de un presupuesto objetivo de `<= 20 segundos`. La arquitectura utiliza un endpoint `POST /api/clinical-ai/analyze` con un pipeline paralelo en dos etapas: la Etapa 1 extrae métricas estructuradas por ojo (`OD` y `OI`) mediante Gemini Flash (con caché en Redis por `sha256` del PDF) y la Etapa 2 ejecuta razonamiento clínico en texto puro con Gemini Pro (con *fallback* a Flash) para generar diagnósticos diferenciales, conductas terapéuticas y un borrador editable de evolución y conclusiones. El profesional debe revisar, reconocer advertencias de legibilidad/lateralidad y confirmar manualmente el borrador antes de persistirlo en la historia clínica, manteniendo además la capacidad de conmutar nativamente el SDK `google-genai` entre AI Studio (etapa de modelado con PDFs anonimizados) y Vertex AI (producción regulada).

**Cómo funciona el sistema existente según este documento:**
Actualmente, los reportes PDF de los equipos diagnósticos se almacenan en el sistema clínico externo `geclisa` y el backend los descarga mediante `geclisa_client`, mientras que la historia clínica oftalmológica se gestiona en `HistoriaOftalmoService` y se visualiza en el frontend (`ModalHistoriaClinica.tsx`, `TabEstudios.tsx`, `FormConsulta` y `TabEvolucion`). Durante consultas presenciales de 15 minutos, el oftalmólogo debe abrir manualmente cada PDF, ubicar los valores por ojo, cruzarlos con antecedentes y cirugías previas, y redactar la evolución y conclusiones sin asistencia automatizada.

## DetailedRange paraphrase

**Lo que propone:**
La sección detalla la creación y modificación de archivos específicos en backend y frontend: esquemas Pydantic en `backend/app/schemas/clinical_ai.py`, el servicio asíncrono de dos etapas en `backend/app/services/clinical_ai_service.py`, el router FastAPI `backend/app/routers/clinical_ai_router.py` montado en `backend/app/main.py`, dependencias en `backend/requirements.txt`, variables de entorno en `.env.example`, tipos y hook React (`clinicalAi.ts` y `useClinicalAiAnalysis.ts`), el componente `ClinicalAiStudyAssistant.tsx` integrado en `ModalHistoriaClinica.tsx` y `TabEstudios.tsx`, y pruebas con `pytest` usando mocks. Además, define un plan de verificación con compilación/tipado (`npm run build`, `npx tsc --noEmit`), pruebas unitarias/integración, linting y una validación clínica empírica pre-piloto con 10–15 PDFs anonimizados.

**Cómo funciona el sistema existente según este documento:**
Según esta sección, el backend existente cuenta con `backend/app/main.py`, autenticación/autorización en `app/auth.py`, un servicio síncrono previo llamado `copilot_service.py`, el servicio `HistoriaOftalmoService` (con el endpoint `POST /api/oftalmo/consultas/{paciente_id}`) y `geclisa_client.py` (que provee descarga de archivos y helpers de Redis). En el frontend, existe una aplicación React/TypeScript que utiliza un cliente API con `getAuthHeaders()` y un modal de historia clínica con pestañas (`TabEstudios.tsx`, `TabEvolucion`, `FormConsulta`).

---

## Hallazgos

1. **Major** — `geclisa`, `as_id`, `am_id` sin explicar qué representan ni cómo los obtiene el frontend.
2. **Major** — Validación IDOR de pertenencia estudio–paciente sin fuente ni código HTTP (`403` vs `404`).
3. **Major** — Rechazo de PDFs por tamaño/páginas sin código HTTP (`400`/`413`/`422`) ni librería de conteo de páginas.
4. **Major** — Validación post-extracción de lateralidad `OD`/`OI` sin acción definida ante inconsistencia.
5. **Major** — Activación del fallback de Etapa 1 (`GEMINI_EXTRACTION_FALLBACK_MODEL`) y manejo de `429 ResourceExhausted` sin especificar.
6. **Major** — Presupuesto de latencia `<= 20 s` vs. timeouts internos (`19 s` en Gemini sin timeout de descarga).
7. **Nit** — Acrónimos/referencias sin expandir inline (`HCE`, `CRM`, `Ley 25.326`, `PHIMaskingFilter`, `copilot_service.py`, `getAuthHeaders()`, `Railway`).
8. **Nit** — `StudyRef` no definido, `model_used` omitido en prosa, y "recorte determinista de encabezados" sin componente que lo implemente.
