# Asistente Diagnóstico Oftalmológico con IA para Historia Clínica

*   **Author:** malko
*   **Status:** Proposed
*   **Date:** 2026-12-18

--------------------------------------------------------------------------------

## Overview

Este diseño describe la incorporación de un asistente de inteligencia artificial dentro de la historia clínica electrónica (`HCE`) oftalmológica del CRM (sistema de gestión clínica y relación con pacientes) para asistir al profesional durante consultas presenciales de 15 minutos. El sistema permite seleccionar estudios diagnósticos emitidos como PDFs con imágenes rasterizadas (topografías corneales Oculus Pentacam, tomografías de coherencia óptica OCT y microscopías especulares) y analizarlos junto con los antecedentes clínicos del paciente.

En un presupuesto objetivo de hasta 20 segundos, el asistente devuelve las métricas extraídas separadas por ojo (`OD`: *Oculus Dexter* / ojo derecho, `OI`: *Oculus Sinister* / ojo izquierdo), diagnósticos diferenciales sugeridos, conductas terapéuticas propuestas y un borrador editable de evolución y conclusiones que el profesional revisa, ajusta y confirma antes de guardarlo en la ficha.

## The Problem

En la consulta oftalmológica actual, cada paciente llega con múltiples reportes diagnósticos en PDF generados por distintos equipos (Pentacam, OCT, microscopía especular) y almacenados en `geclisa` (sistema de gestión clínica *on-premise*). El cuello de botella es el tiempo cognitivo y operativo del médico: dentro de una ventana de 15 minutos, el profesional debe abrir cada PDF, localizar índices numéricos y mapas relevantes para ambos ojos, cruzar esos valores con antecedentes y cirugías previas, formular una impresión diagnóstica y redactar la evolución y conclusiones en la historia clínica.

Esta carga manual reduce el tiempo de atención directa al paciente, aumenta la fatiga de registro y expone a omisiones cuando se revisan varios estudios seguidos. Sin embargo, automatizar el diagnóstico de forma opaca o sin separación clara entre datos medidos e interpretación clínica introduce otro problema: errores de lectura en tablas rasterizadas (inversión entre ojo derecho e izquierdo o confusión de decimales) y sesgo de automatización si el médico valida un texto sin verificar los valores fuente.

## Goals

*   **Reducción del tiempo de consulta y carga administrativa:** Entregar hallazgos estructurados, diagnósticos diferenciales, conductas sugeridas y borrador de evolución dentro de un presupuesto objetivo `<= 20 segundos` por análisis (sujeto a validación empírica en el piloto).
*   **Trazabilidad y mitigación de errores de lateralidad (`OD`/`OI`):** Mostrar por separado los valores numéricos extraídos por ojo (`OD` y `OI`) respecto de las interpretaciones clínicas, indicando el estudio, la página de origen y la etiqueta literal detectada, y marcando explícitamente los campos no informados, ilegibles o con inconsistencia de lateralidad.
*   **Control humano obligatorio:** Presentar toda salida como borrador editable inyectado en el formulario de consulta que solo se persiste en la historia clínica tras la revisión y confirmación explícita del médico.
*   **Continuidad hacia producción regulada:** Permitir el modelado con AI Studio (restringido técnicamente a entornos no productivos con PDFs anonimizados o sintéticos) y dejar lista la conmutación nativa del SDK hacia Vertex AI como habilitador técnico para operar bajo políticas de retención cero y acuerdos BAA, una vez contratados y configurados en la cuenta de Google Cloud, omitiendo identificadores directos en los envíos al modelo.

## Non-Goals

*   **Diagnóstico autónomo o guardado automático:** El asistente no emite diagnósticos definitivos ni escribe en la historia clínica sin edición y confirmación manual del profesional.
*   **Procesamiento de DICOM volumétrico crudo o segmentación píxel a píxel:** No se procesarán archivos DICOM sin reporte emitido ni se entrenarán modelos propios de segmentación retiniana (como MedGemma o RetinAI) en esta fase.
*   **Certificación como dispositivo médico (SaMD):** La obtención de aprobaciones regulatorias formales (ANMAT en Argentina / FDA) queda fuera del alcance de esta etapa de modelado y prototipado.
*   **Streaming SSE, caché Redis y archivos `> 10 MB` en v1:** El streaming progresivo vía Server-Sent Events (SSE), el caché persistente en Redis y la subida de archivos pesados vía Files API se difieren de v1 para evitar gestión de buffering, invalidación prematura y retención temporal de archivos en servidores externos.

## Open Questions

*   **Question 1:** ¿Cuál es la resolución mínima y promedio (DPI) de los PDFs rasterizados actualmente almacenados en `geclisa` para Pentacam, OCT y microscopía especular, y qué porcentaje presenta orientación rotada o escaneo inclinado?
*   **Question 2:** ¿Qué campos adicionales estructurados de `HistoriaOftalmoService` (por ejemplo, motivo de consulta, agudeza visual, presión intraocular `PIO`) deberían sumarse en una iteración posterior a la *allowlist* mínima de v1?

## Critical User Journeys (CUJs)

### CUJ 1: Análisis asistido de estudios durante la consulta presencial

*   **Given**: El oftalmólogo tiene abierta la historia clínica de un paciente en consulta (duración estimada 15 min) y el paciente cuenta con uno o más estudios PDF cargados en `geclisa` (Pentacam, OCT y/o microscopía especular).
*   **When**: El médico selecciona los estudios a evaluar en la interfaz de historia clínica y dispara el análisis mientras continúa conversando con el paciente.
*   **Then**: El sistema devuelve las métricas extraídas separadas por `OD` y `OI` (con alertas de baja legibilidad si corresponde), los diagnósticos diferenciales y conductas sugeridas, y un borrador editable de evolución y conclusiones. El médico revisa, corrige según corresponda e incorpora el borrador a la consulta para guardarlo mediante el flujo habitual de la historia clínica.

### CUJ 2: Estudio unilateral o PDF de baja legibilidad

*   **Given**: El médico selecciona un PDF que contiene únicamente datos de un ojo (por ejemplo, solo `OD`) o una página escaneada con números borrosos.
*   **When**: El sistema ejecuta la extracción estructurada sobre el documento.
*   **Then**: El sistema marca explícitamente el ojo faltante como `no_informado` sin duplicar ni inventar valores, y señala los campos ilegibles o con inconsistencia de lateralidad para que el profesional los verifique y reconozca explícitamente antes de incorporar el borrador a la historia clínica.

## Technical Plan (Architecture)

### 1. Arquitectura Simplificada de 2 Etapas (`POST` JSON)

Para desacoplar la extracción estructurada de tablas del razonamiento clínico dentro del presupuesto objetivo `<= 20 s` sin introducir gestión de buffering en proxy ni estado intermedio en servidor, el procesamiento se implementa en `backend/app/services/clinical_ai_service.py` y se expone vía `backend/app/routers/clinical_ai_router.py` como `POST /api/clinical-ai/analyze` (`application/json`):

```mermaid
flowchart LR
    UI["Frontend (ModalHistoriaClinica / TabGeclisaLegado)"] -->|"POST /api/clinical-ai/analyze (JSON)"| Router["clinical_ai_router.py (Auth + IDOR + Guardrail PHI)"]
    Router -->|"En paralelo (timeout 3 s): descarga PDFs"| Geclisa["geclisa_client.descargar_archivo_historia_clinica (to_thread)"]
    Router -->|"En paralelo (timeout 3 s): contexto sin PII"| HCE["HistoriaOftalmoService.get_or_create_historia (to_thread)"]
    Geclisa -->|"Validación <= 10 MB y <= 10 págs (pypdf)"| S1["Etapa 1: GEMINI_EXTRACTION_MODEL (paralelo, timeout 7 s)"]
    S1 -->|"Métricas OD/OI + warnings + fallos"| S2["Etapa 2: GEMINI_REASONING_MODEL (timeout 6 s, fallback 3 s)"]
    HCE -->|"Allowlist sin PII"| S2
    S2 -->|"Respuesta JSON única"| UI
    UI -->|"Acknowledge si hay alertas + edición"| Save["HistoriaOftalmoService.save_consulta"]
```

*   **Autorización, validación IDOR y obtención paralela de insumos (`timeout 3 s`):**
    *   `resolve_authenticated_physician` (`backend/app/auth.py`) autoriza el rol médico/prestador activo.
    *   Antes de descargar cualquier archivo, el backend verifica que cada `as_id` solicitado exista en `geclisa_client.listar_archivos_historia_clinica(ficha_id)` (o en `estudios_oftalmo.geclisa_as_id`) para el `paciente_id` indicado; ante un desajuste devuelve `403 Forbidden`. (`as_id` es el identificador del archivo adjunto y `am_id` el índice de archivo múltiple en `geclisa`, con valor `1` por defecto).
    *   En paralelo, y bajo un *deadline* de `3 s`, se descargan los PDFs vía `asyncio.to_thread(geclisa_client.descargar_archivo_historia_clinica, as_id, am_id)` y se lee la historia clínica oftalmológica vía `asyncio.to_thread(HistoriaOftalmoService.get_or_create_historia, paciente_id)`. *(Nota: si el paciente aún no posee fila en `historias_clinicas_oftalmo`, `get_or_create_historia` la inicializa; si falla por timeout o error, se degrada el análisis con contexto vacío registrando un warning sin abortar).*
    *   **Allowlist estricta sin PII:** De `HistoriaOftalmoService` solo se envían a Etapa 2 los campos estructurados `edad`, `sexo`, `antecedentes_oculares`, `antecedentes_generales`, `medicacion_habitual`, `alergias` y `cirugias_previas`. Se excluye el texto libre de evoluciones previas (y `consulta_notes` se etiqueta como nota breve clínica ingresada por el médico).
*   **Etapa 1 — Extracción estructurada paralela por estudio (`timeout 7 s`):**
    *   Se ejecuta un llamado concurrente (`client.aio.models.generate_content` + `asyncio.gather(..., return_exceptions=True)` bajo `asyncio.Semaphore(4)` global) usando `GEMINI_EXTRACTION_MODEL` (ej. `gemini-3.5-flash` o model ID estable configurado).
    *   Parámetros fijos: `media_resolution="high"`, `temperature=0.0`, `response_mime_type="application/json"` y `response_schema=ExtractedStudyExtraction` (con lista dinámica de métricas por ojo `od` y `oi`: `{name, value, unit, page, raw_laterality_label_detected, legible, laterality_mismatch}` y `status: "ok" | "no_informado" | "ilegible"`). El presupuesto de *thinking* es configurable.
    *   **Regla determinista ante inconsistencia de lateralidad `OD`/`OI`:** Si `raw_laterality_label_detected` contradice la clave asignada (por ejemplo, `"OS"`/`"OI"`/`"Izquierdo"` dentro de `od`, o `"OD"`/`"RE"`/`"Derecho"` dentro de `oi`), el sistema **conserva el valor**, marca `legible=False` y `laterality_mismatch=True`, agrega una entrada en `legibility_warnings` e instruye a Etapa 2 a no basar conclusiones en esa métrica.
    *   **Fallo total en Etapa 1:** Si ningún estudio logra extraerse (`extracted_studies` vacío), se omite Etapa 2 y se devuelve `ClinicalAnalysisResponse` con `failed_studies` y `reasoning_error="Sin métricas extraídas para razonar"` (evitando alucinaciones sin evidencia).
*   **Etapa 2 — Razonamiento clínico en texto puro (`timeout 6 s`, fallback `3 s`):**
    *   Recibe únicamente los JSONs validados de Etapa 1 (más la lista de `failed_studies`) y la *allowlist* sin PII. **No se reenvían los bytes de los PDFs.**
    *   Usa `GEMINI_REASONING_MODEL` (ej. `gemini-2.5-pro`) con Structured Outputs (`response_schema=ClinicalSynthesisOutput`).
    *   Si excede `6 s`, conmuta a `GEMINI_EXTRACTION_MODEL` en texto puro (`timeout 3 s`) marcando `degraded_fallback=True`. Si ambos intentos fallan, devuelve los `extracted_studies` ya obtenidos junto con `reasoning_error` (preservando el trabajo de Etapa 1).

### 2. Configuración Nativa de Proveedor Gemini y Guardrail PHI

*   El servicio usa la configuración nativa del SDK `google-genai` mediante sus variables de entorno estándar (`GEMINI_API_KEY` en desarrollo/modelado; `GOOGLE_GENAI_USE_VERTEXAI=true`, `GOOGLE_CLOUD_PROJECT` y `GOOGLE_CLOUD_LOCATION` para Vertex AI), sin wrappers propios de inicialización.
*   La conmutación a Vertex AI es el habilitador técnico para operar bajo políticas de cero retención y acuerdos BAA **una vez contratados, configurados y verificados en la cuenta de Google Cloud** (requerido para Ley 25.326 —ley argentina de protección de datos personales— e HIPAA).
*   **Guardrail *fail-closed*:** Si `ENVIRONMENT == "production"` y `CLINICAL_AI_ENABLED=true`, pero `GOOGLE_GENAI_USE_VERTEXAI != "true"`, el router rechaza el servicio devolviendo `503 Service Unavailable` y registra un error de configuración al inicio. Durante el modelado con AI Studio solo se utilizan PDFs anonimizados o sintéticos.

### 3. Manejo de PDFs Rasterizados y Límites de Entrada

*   **Validación previa y códigos HTTP:** Todos los PDFs en v1 se envían *inline* con `types.Part.from_bytes(data=pdf_bytes, mime_type="application/pdf")`, aplicando límites estrictos: máximo `4` PDFs por análisis, `<= 10 MB` por PDF (manteniendo margen seguro bajo el límite REST de `20 MB` de Gemini tras codificación base64) y `<= 10` páginas por PDF verificadas con `pypdf.PdfReader`. Exceder el tamaño retorna `413 Payload Too Large`; exceder páginas o enviar un PDF corrupto retorna `422 Unprocessable Entity` (o registra el estudio en `failed_studies` si el lote contiene otros PDFs válidos).
*   **Manejo de `429 ResourceExhausted`:** Ante agotamiento de cuota en la API de Gemini sin presupuesto restante para fallback, el endpoint retorna HTTP `429` con cabecera `Retry-After`.
*   **Resolución objetivo:** El rango recomendado para lectura confiable de tablas es `150–300 DPI` (a confirmar en `Question 1`); PDFs con tipografía borrosa disparan `legibility_warnings`.

### 4. Separación en UI y Persistencia Controlada

*   El componente `ClinicalAiStudyAssistant.tsx` (`frontend/src/components/historia-clinica/`) se monta desde `ModalHistoriaClinica.tsx` / `TabGeclisaLegado.tsx`, donde ya se consume `GET /api/geclisa/pacientes/{paciente_id}/archivos` (enviando `am_id=1` por defecto mientras el endpoint no lo exponga).
*   Muestra dos paneles diferenciados: (1) **Datos extraídos verificables (`OD` / `OI`)** con referencia de página y advertencias de legibilidad/lateralidad, y (2) **Diagnósticos sugeridos, conductas y borrador editable**.
*   El botón **"Aplicar borrador a la consulta"** exige un *acknowledge* explícito si se cumple cualquiera de estas condiciones: `legibility_warnings.length > 0`, alguna métrica con `laterality_mismatch=true`, algún ojo con `status === "ilegible"`, `degraded_fallback=true`, `failed_studies.length > 0` o `Boolean(reasoning_error)`. Al aplicar, inyecta el texto editado mediante callback `onApplyDraftToConsulta` en el estado de `FormConsulta` / `TabEvolucion` para su guardado con `HistoriaOftalmoService.save_consulta` (`POST /api/oftalmo/consultas/{paciente_id}`).

## Alternatives Considered

### Alternative A: Llamada única (Single-pass) con Gemini Pro y *thinking* alto

*   **Pros**: Simplifica la orquestación al requerir un único llamado a la API con todos los PDFs y la historia clínica juntos, evitando definir esquemas intermedios de extracción.
*   **Cons**: Al procesar 2 o 3 PDFs densos en alta resolución (`media_resolution="high"`) con razonamiento alto en una sola pasada, la latencia estimada se ubica en ~18–35 segundos (con alto riesgo de superar los 20 s). Además, mezcla la lectura de tablas con la interpretación clínica, dificultando auditar qué número leyó el modelo antes de concluir.
*   **Reason for Rejection**: Rechazada por el autor: la latencia estimada supera con frecuencia el presupuesto de 20 segundos en consulta presencial y no permite separar la extracción verificable `OD`/`OI` del razonamiento clínico.

### Alternative B: Despliegue propio de MedGemma / MedSigLIP desde el inicio

*   **Pros**: Modelos entrenados específicamente en dominio médico con pesos abiertos, ejecutables en infraestructura propia (control total sobre residencia de datos sin depender de APIs externas).
*   **Cons**: MedGemma y MedSigLIP están orientados a imágenes clínicas crudas (retinografías, cortes B-scan individuales, DICOM) y no están optimizados sin ajuste adicional (*fine-tuning*) para leer reportes PDF multi-panel heterogéneos de Oculus Pentacam o microscopía especular impresa con tablas de métricas en español/inglés. Además, exige aprovisionar y mantener infraestructura GPU dedicada en etapa de modelado.
*   **Reason for Rejection**: Rechazada por el autor: el insumo actual son reportes PDF ya emitidos por equipos diagnósticos y no imágenes DICOM crudas; incorporar GPUs propias agrega complejidad operativa adicional frente a una API multimodal con salida estructurada.

### Alternative C: Razonamiento en Etapa 2 únicamente con Gemini Flash y *thinking* mínimo

*   **Pros**: Latencia muy baja y menor costo por consulta.
*   **Cons**: Menor capacidad de correlación clínica al cruzar hallazgos de múltiples estudios (`Pentacam` + `OCT` + `microscopía`) con antecedentes quirúrgicos complejos para sugerir diagnósticos diferenciales y conductas terapéuticas.
*   **Reason for Rejection**: Rechazada por el autor: se conserva únicamente como ruta de degradación (*fallback*) en texto puro (`3 s`) si `GEMINI_REASONING_MODEL` supera su *timeout* en Etapa 2, no como modelo principal de razonamiento.

## Non-Functional Requirements

*   **Performance & Latency:** Presupuesto global `<= 20 s` bajo `asyncio.timeout(19)` (sujeto a validación empírica en el piloto): Descarga + lectura HCE en paralelo (`<= 3 s`) -> Etapa 1 paralela (`<= 7 s`) -> Etapa 2 (`<= 6 s`) + fallback opcional (`<= 3 s`). Semáforo global `asyncio.Semaphore(4)` para acotar RAM y llamadas concurrentes.
*   **Security & Privacy:** Autorización vía `resolve_authenticated_physician` (`backend/app/auth.py`), validación IDOR contra `geclisa_client.listar_archivos_historia_clinica` (`403 Forbidden`), guardrail *fail-closed* si `ENVIRONMENT=="production"` sin `GOOGLE_GENAI_USE_VERTEXAI=true`, supresión de `input_value` en logs de errores Pydantic y prohibición de loguear payloads o respuestas clínicas (sabiendo que `PHIMaskingFilter` en `backend/app/main.py` solo enmascara teléfonos, tokens `Bearer` y query params sensibles).
*   **Rollout & Rollback:** Funcionalidad controlada por `CLINICAL_AI_ENABLED` en backend (`503 Service Unavailable` si `false`) y `NEXT_PUBLIC_CLINICAL_AI_ENABLED` en frontend (oculta el botón/panel cuando está deshabilitada).

## Detailed Implementation Plan

### Target Files to Create/Modify

#### 1. `backend/app/schemas/__init__.py` y `backend/app/schemas/clinical_ai.py` (Create)

*   **Type / Scope**: Pydantic Schemas (API & LLM Structured Output Contracts)
*   **Proposed Changes**: Crear el paquete `schemas` y definir los modelos exactos:
    *   `StudyType = Literal["pentacam", "oct", "specular_microscopy", "auto"]`.
    *   `StudyRef`: `{ as_id: int, am_id: int = 1, study_type: StudyType = "auto" }`.
    *   `EyeMetricItem`: `{ name: str, value: float | str, unit: str | None = None, page: int, raw_laterality_label_detected: str | None = None, legible: bool = True, laterality_mismatch: bool = False }`.
    *   `EyeFindings`: `{ status: Literal["ok", "no_informado", "ilegible"], metrics: list[EyeMetricItem] = [] }`.
    *   `ExtractedStudyResult`: `{ as_id: int, am_id: int, study_type: StudyType, od: EyeFindings, oi: EyeFindings, legibility_warnings: list[str] = [] }`.
    *   `FailedStudy`: `{ as_id: int, am_id: int, stage: Literal["download", "validation", "extraction"], reason: str }`.
    *   `DifferentialDiagnosis`: `{ diagnosis: str, confidence: Literal["baja", "media", "alta"], supporting_evidence: list[str] = [] }`.
    *   `TherapeuticApproach`: `{ action: str, rationale: str }`.
    *   `ClinicalSynthesisOutput`: `{ differential_diagnoses: list[DifferentialDiagnosis], therapeutic_approaches: list[TherapeuticApproach], draft_evolution: str, draft_conclusions: str }`.
    *   `ClinicalAnalysisRequest`: `{ paciente_id: str, studies: list[StudyRef], consulta_notes: str | None = None }`.
    *   `ClinicalAnalysisResponse`: `{ extracted_studies: list[ExtractedStudyResult], failed_studies: list[FailedStudy], differential_diagnoses: list[DifferentialDiagnosis], therapeutic_approaches: list[TherapeuticApproach], draft_evolution: str, draft_conclusions: str, model_used_extraction: str, model_used_reasoning: str, degraded_fallback: bool, reasoning_error: str | None = None }`.
*   **Rationale**: Garantizar contratos tipados completos entre Etapa 1, Etapa 2 y el frontend, forzando separación estructural entre `od` y `oi`.

#### 2. `backend/app/services/clinical_ai_service.py` (Create)

*   **Type / Scope**: Python Async Service
*   **Proposed Changes**: Implementar el pipeline asíncrono de 2 etapas:
    *   Inicialización estándar de `genai.Client()` usando variables nativas (`GEMINI_API_KEY` o `GOOGLE_GENAI_USE_VERTEXAI`).
    *   Validación *fail-closed* si `ENVIRONMENT == "production"` y `GOOGLE_GENAI_USE_VERTEXAI != "true"`.
    *   Descarga paralela de PDFs (`timeout 3 s`) vía `asyncio.to_thread(geclisa_client.descargar_archivo_historia_clinica, as_id, am_id)` en paralelo con `asyncio.to_thread(HistoriaOftalmoService.get_or_create_historia, paciente_id)` aplicando la *allowlist* sin PII (`edad`, `sexo`, `antecedentes_oculares`, `antecedentes_generales`, `medicacion_habitual`, `alergias`, `cirugias_previas`).
    *   Validación previa de cada PDF: tamaño `<= 10 MB` (`413`) y páginas `<= 10` con `pypdf.PdfReader` (`422`).
    *   `extract_study_metrics(study, pdf_bytes)`: invoca `client.aio.models.generate_content` con `GEMINI_EXTRACTION_MODEL`, `media_resolution="high"`, `temperature=0.0`, `response_schema=ExtractedStudyResult`, `types.Part.from_bytes` bajo `asyncio.Semaphore(4)`. Aplica regla determinista de `laterality_mismatch`.
    *   `analyze_studies(...)`: ejecuta Etapa 1 (`asyncio.gather(..., return_exceptions=True)`, `timeout 7 s`) y Etapa 2 (`response_schema=ClinicalSynthesisOutput`, `GEMINI_REASONING_MODEL`, `timeout 6 s`, fallback `GEMINI_EXTRACTION_MODEL` en texto puro `3 s`) bajo `asyncio.timeout(19)`. Maneja fallo total de Etapa 1, fallo total de Etapa 2 (respuesta parcial con `reasoning_error`) y `429 ResourceExhausted`. Nunca loguea payloads ni respuestas clínicas.
*   **Rationale**: Aislar la orquestación asíncrona fuera de `copilot_service.py` (síncrono) y `main.py`, reutilizando `HistoriaOftalmoService` y `geclisa_client`.

#### 3. `backend/app/routers/clinical_ai_router.py` (Create)

*   **Type / Scope**: FastAPI Router
*   **Proposed Changes**: Declarar `router = APIRouter(prefix="/api/clinical-ai")` y `@router.post("/analyze")`: verifica `CLINICAL_AI_ENABLED` (`503` si `false`) y guardrail Vertex AI en producción (`503`), autoriza rol médico con `resolve_authenticated_physician` (`backend/app/auth.py`), valida pertenencia de cada `as_id` al `paciente_id` vía `geclisa_client.listar_archivos_historia_clinica(ficha_id)` / `estudios_oftalmo.geclisa_as_id` (`403 Forbidden` en mismatch), suprime `input_value` en logs de `RequestValidationError`, invoca `clinical_ai_service.analyze_studies(...)` y retorna `ClinicalAnalysisResponse`.
*   **Rationale**: Respetar la convención de prefijos del repositorio (evitando doble prefijo) y reforzar control de acceso/IDOR antes de procesar PDFs.

#### 4. `backend/app/main.py` y `backend/requirements.txt` (Modify)

*   **Type / Scope**: FastAPI Entrypoint & Dependencies
*   **Proposed Changes**: En `main.py`, montar con `app.include_router(clinical_ai_router)` (sin parámetro `prefix`, siguiendo la convención de `mis_pacientes_router.py` y `prescripciones.py`). En `requirements.txt`, fijar `google-genai>=1.46.0` (versión verificada con `media_resolution` y `client.aio`) y confirmar `pypdf>=4.0.0`.
*   **Rationale**: Exponer el router de forma consistente y garantizar compatibilidad del SDK y lectura de páginas PDF.

#### 5. `.env.example` (Modify)

*   **Type / Scope**: Environment Configuration
*   **Proposed Changes**: Documentar `CLINICAL_AI_ENABLED`, `NEXT_PUBLIC_CLINICAL_AI_ENABLED`, `GEMINI_EXTRACTION_MODEL` (`gemini-3.5-flash`), `GEMINI_REASONING_MODEL` (`gemini-2.5-pro`) y las variables nativas opcionales de Vertex AI (`GOOGLE_GENAI_USE_VERTEXAI`, `GOOGLE_CLOUD_PROJECT`, `GOOGLE_CLOUD_LOCATION`).
*   **Rationale**: Permitir despliegue reproducible en Railway/local y conmutación nativa a Vertex AI sin cambios de código.

#### 6. `frontend/src/types/clinicalAi.ts` y `frontend/src/hooks/useClinicalAiAnalysis.ts` (Create)

*   **Type / Scope**: TypeScript Types & React Hook
*   **Proposed Changes**: Definir interfaces alineadas con `od` / `oi` y `ClinicalAnalysisResponse`. El hook `useClinicalAiAnalysis` consume `POST /api/clinical-ai/analyze` usando `getAuthHeaders()` + `AbortController` (para cancelación de solicitudes en curso) y retorna `{ status, data, error, analyze, cancel, reset }`.
*   **Rationale**: Tipar el contrato de respuesta y gestionar estados de carga, error, timeout y cancelación en el cliente.

#### 7. `frontend/src/components/historia-clinica/ClinicalAiStudyAssistant.tsx` (Create), `frontend/src/components/ModalHistoriaClinica.tsx` y `frontend/src/components/historia-clinica/tabs/TabGeclisaLegado.tsx` (Modify)

*   **Type / Scope**: React UI Components (Historia Clínica)
*   **Proposed Changes**: Montar `ClinicalAiStudyAssistant.tsx` (respetando `NEXT_PUBLIC_CLINICAL_AI_ENABLED`) desde `ModalHistoriaClinica.tsx` / `TabGeclisaLegado.tsx`, donde ya existe el listado `GET /api/geclisa/pacientes/{paciente_id}/archivos` (enviando `am_id=1` por defecto). Renderizar dos paneles diferenciados (`OD`/`OI` verificables vs. diagnósticos/borrador editable), exigir *acknowledge* explícito ante `legibility_warnings.length > 0 || laterality_mismatch || status === "ilegible" || degraded_fallback || failed_studies.length > 0 || Boolean(reasoning_error)`, e inyectar el texto editado mediante `onApplyDraftToConsulta` en `FormConsulta` / `TabEvolucion`.
*   **Rationale**: Integrar la herramienta en el flujo real de Historia Clínica sin alterar `EstudioOftalmo` en `types.ts`, mitigando sesgo de automatización y errores de lateralidad `OD`/`OI`.

#### 8. `backend/tests/test_clinical_ai_service.py` y `backend/tests/test_clinical_ai_router.py` (Create)

*   **Type / Scope**: Unit & Integration Tests (`pytest`)
*   **Proposed Changes**: Pruebas con Gemini/Geclisa mockeados cubriendo: extracción paralela y fallo parcial/total de Etapa 1, fallo total de Etapa 2 con respuesta parcial, estudios unilaterales (`no_informado`) y regla `laterality_mismatch`, límites `10 MB` (`413`) y `10` páginas (`422`), filtrado por *allowlist* sin PII sobre `HistoriaOftalmoService`, fallback por timeout, `429 Retry-After`, guardrail *fail-closed* Vertex AI en producción, autorización `resolve_authenticated_physician`/IDOR (`403`) y flag `CLINICAL_AI_ENABLED=false` (`503`).
*   **Rationale**: Validar contratos, seguridad y resiliencia tanto en servicio como en capa HTTP antes de pruebas con PDFs reales.

### Verification Plan

*   **Compilation / Build:** `npm run build` y `npx tsc --noEmit` en `frontend/` para verificar tipos TypeScript del hook y componentes.
*   **Unit & Integration Tests:** `pytest backend/tests/test_clinical_ai_service.py backend/tests/test_clinical_ai_router.py` cubriendo los casos de contrato `OD`/`OI`, límites `413`/`422`, IDOR `403`, guardrail Vertex AI y matriz de fallbacks.
*   **Static Analysis & Linting:** `npm run lint` en `frontend/`.
*   **Empirical Clinical Validation (Pre-Piloto):** Evaluar `10–15` PDFs reales anonimizados (Pentacam, OCT y microscopía especular) midiendo: (a) exactitud de extracción numérica y lateralidad `OD`/`OI`, (b) latencia P50 y P95 `<= 20 s`, (c) costo promedio de tokens por consulta, y (d) porcentaje de edición requerido por el oftalmólogo antes de confirmar.

--------------------------------------------------------------------------------

*Drafted with EGM*
