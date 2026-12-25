# Asistente Diagnóstico Oftalmológico con IA para Historia Clínica

*   **Author:** malko
*   **Status:** Draft
*   **Date:** 2026-12-18

--------------------------------------------------------------------------------

## Overview

Este diseño describe la incorporación de un asistente de inteligencia artificial dentro de la historia clínica oftalmológica del CRM para asistir al profesional durante consultas presenciales de 15 minutos. El sistema permite seleccionar estudios diagnósticos emitidos como PDFs con imágenes rasterizadas (topografías corneales Oculus Pentacam, tomografías de coherencia óptica OCT y microscopías especulares) y analizarlos junto con los antecedentes y la historia clínica del paciente.

En un presupuesto máximo de 20 segundos, mientras el médico conversa con el paciente, el asistente devuelve las métricas extraídas separadas por ojo (OD/OS), diagnósticos diferenciales sugeridos, conductas terapéuticas propuestas y un borrador editable de evolución y conclusiones que el profesional revisa, ajusta y confirma antes de guardarlo en la ficha.

## The Problem

En la consulta oftalmológica actual, cada paciente llega con múltiples reportes diagnósticos en PDF generados por distintos equipos (Pentacam, OCT, microscopía especular). El cuello de botella es el tiempo cognitivo y operativo del médico: dentro de una ventana de 15 minutos, el profesional debe abrir cada PDF, localizar índices numéricos y mapas relevantes para ambos ojos, cruzar esos valores con antecedentes y cirugías previas, formular una impresión diagnóstica y redactar la evolución y conclusiones en la historia clínica.

Esta carga manual reduce el tiempo de atención directa al paciente, aumenta la fatiga de registro y expone a omisiones cuando se revisan varios estudios seguidos. Sin embargo, automatizar el diagnóstico de forma opaca o sin separación clara entre datos medidos e interpretación clínica introduce otro problema: errores de lectura en tablas rasterizadas (inversión entre ojo derecho e izquierdo o confusión de decimales) y sesgo de automatización si el médico valida un texto sin verificar los valores fuente.

## Goals

*   **Reducción del tiempo de consulta y carga administrativa:** Entregar hallazgos estructurados, diagnósticos diferenciales, conductas sugeridas y borrador de evolución en un presupuesto total `<= 20 segundos` por análisis.
*   **Trazabilidad y prevención de errores de lateralidad (OD/OS):** Mostrar por separado los valores numéricos extraídos por ojo (OD y OS) respecto de las interpretaciones clínicas, indicando el estudio y página de origen y marcando explícitamente los campos no informados o ilegibles.
*   **Control humano obligatorio:** Presentar toda salida como borrador editable que solo se persiste en la historia clínica tras la revisión y confirmación explícita del médico.
*   **Continuidad hacia producción regulada:** Mantener la capacidad de operar en etapa de modelado con AI Studio mientras se abstrae el proveedor para conmutar a Vertex AI (cero retención de datos) y se omiten identificadores directos (nombre, DNI) en los envíos al modelo desde el inicio.

## Non-Goals

*   **Diagnóstico autónomo o guardado automático:** El asistente no emite diagnósticos definitivos ni escribe en la historia clínica sin edición y confirmación manual del profesional.
*   **Procesamiento de DICOM volumétrico crudo o segmentación píxel a píxel:** No se procesarán archivos DICOM sin reporte emitido ni se entrenarán modelos propios de segmentación retiniana (MedGemma / RetinAI) en esta fase.
*   **Certificación como dispositivo médico (SaMD):** La obtención de aprobaciones regulatorias formales (ANMAT / FDA) queda fuera del alcance de esta etapa de modelado y prototipado.

## Open Questions

*   **Question 1:** ¿Cuál es la resolución mínima (DPI) promedio de los PDFs rasterizados actualmente almacenados en el CRM para Pentacam, OCT y microscopía especular, y qué porcentaje presenta orientación rotada o escaneo inclinado?
*   **Question 2:** ¿Qué campos exactos de la ficha del paciente en `geclisa` / historia clínica local deben incluirse en el contexto clínico (edad, motivo de consulta, agudeza visual, PIO, cirugías previas, estudios anteriores) para acotar las conductas terapéuticas sin exceder el presupuesto de tokens ni enviar PII directa?

## Critical User Journeys (CUJs)

### CUJ 1: Análisis asistido de estudios durante la consulta presencial

*   **Given**: El oftalmólogo tiene abierta la historia clínica de un paciente en consulta (duración estimada 15 min) y el paciente cuenta con uno o más estudios PDF cargados (Pentacam, OCT y/o microscopía especular).
*   **When**: El médico selecciona los estudios a evaluar y dispara el análisis mientras continúa conversando con el paciente.
*   **Then**: En `<= 20 segundos`, la interfaz muestra las métricas extraídas separadas por OD y OS (con alertas de baja legibilidad si corresponde), los diagnósticos diferenciales y conductas sugeridas, y un borrador editable de evolución y conclusiones. El médico revisa, corrige si hace falta y confirma para guardar la nota en la historia clínica.

### CUJ 2: Estudio unilateral o PDF de baja legibilidad

*   **Given**: El médico selecciona un PDF que contiene únicamente datos de un ojo (por ejemplo, solo OD) o una página escaneada con números borrosos.
*   **When**: El sistema ejecuta la extracción estructurada sobre el documento.
*   **Then**: El sistema marca explícitamente el ojo faltante como `no_informado` sin duplicar ni inventar valores, y señala los campos ilegibles para que el profesional los verifique directamente en el PDF original antes de confirmar la evolución.

## Technical Plan (Architecture)

### 1. Arquitectura de 2 Etapas Paralelas con Streaming

Para cumplir con el presupuesto de latencia `<= 20 s` sin sacrificar precisión en tablas densas ni razonamiento clínico, el procesamiento se desacopla en dos etapas ejecutadas de forma asíncrona desde un módulo dedicado (`backend/app/services/clinical_ai_service.py`) y expuesto vía `backend/app/routers/clinical_ai_router.py`:

```mermaid
flowchart LR
    UI["Frontend (Historia Clínica)"] -->|"POST /api/clinical-ai/analyze (SSE)"| Router["clinical_ai_router.py"]
    Router -->|"Contexto sin PII (edad, sexo, antecedentes)"| Ctx["get_paciente_contexto_360"]
    Router -->|"PDFs seleccionados"| Cache{"Redis / Cache SHA-256"}
    Cache -->|"Cache Miss (paralelo)"| S1["Etapa 1: Flash (media_resolution=high, temp=0.0, JSON Schema)"]
    Cache -->|"Cache Hit"| S2
    S1 -->|"JSON OD/OS + legibilidad (~3-6 s)"| UI
    S1 -->|"JSONs validados"| S2["Etapa 2: Pro / Thinking (solo texto, streaming ~4-8 s)"]
    Ctx --> S2
    S2 -->|"Diagnósticos, conductas y borrador"| UI
    UI -->|"Edición y confirmación explícita"| Save["Persistencia en Historia Clínica"]
```

*   **Etapa 1 — Extracción estructurada paralela por estudio (`~3–6 s`):**
    *   Se ejecuta un llamado concurrente (`client.aio.models.generate_content` + `asyncio.gather`) por cada PDF seleccionado usando un modelo Flash (`GEMINI_EXTRACTION_MODEL`, por defecto `gemini-3.5-flash` con fallback a `gemini-2.5-flash`).
    *   Configuración fija: `media_resolution="high"`, `temperature=0.0`, presupuesto de *thinking* mínimo/bajo, `response_mime_type="application/json"` y `response_schema` Pydantic estricto.
    *   Cada estudio devuelve métricas separadas por `od` y `os` (campos opcionales con valor explícito `no_informado` cuando el estudio es unilateral o ilegible) más `legibility_warnings` y referencia de página.
    *   El resultado JSON se cachea por hash SHA-256 del archivo en Redis para que reabrir la consulta o sumar un nuevo estudio no reprocese PDFs ya extraídos.
*   **Etapa 2 — Razonamiento clínico en texto puro con *streaming* (`~4–8 s`):**
    *   Recibe únicamente los JSONs validados de Etapa 1 junto con el resumen clínico sanitizado (obtenido de `get_paciente_contexto_360`, excluyendo nombre, DNI y teléfono). **No se reenvían los bytes de los PDFs** en esta etapa.
    *   Usa un modelo de mayor razonamiento (`GEMINI_REASONING_MODEL`, ej. `gemini-2.5-pro` o equivalente Pro con *thinking* medio/alto; si supera el *timeout* parcial, degrada automáticamente a Flash).
    *   Transmite por Server-Sent Events (SSE) los diagnósticos diferenciales, conductas terapéuticas sugeridas y el borrador de evolución y conclusiones.

### 2. Abstracción de Proveedor Gemini (AI Studio -> Vertex AI)

*   A diferencia de `backend/app/services/copilot_service.py` (que instancia `genai.Client(api_key=...)` directamente de forma síncrona), `clinical_ai_service.py` encapsulará una fábrica `get_genai_client()` controlada por `GEMINI_PROVIDER` (`ai_studio` por defecto en modelado; `vertex_ai` en piloto/producción usando `vertexai=True`, `project` y `location`).
*   Esto permite usar `GEMINI_API_KEY` hoy sin cambios en la lógica de extracción ni en los esquemas, y habilitar retención cero de datos (Ley 25.326 / HIPAA) en producción mediante variables de entorno.

### 3. Manejo de PDFs Rasterizados y Límites de Entrada

*   **Envío al modelo:** Para PDFs `< 15 MB` se envían *inline* mediante `types.Part.from_bytes(data=pdf_bytes, mime_type="application/pdf")`, evitando la latencia de red adicional de `client.files.upload()`. Para PDFs `>= 15 MB` se utiliza la Files API de Gemini.
*   **Resolución:** Los reportes rasterizados deben mantenerse entre `150` y `300 DPI`. Si Etapa 1 detecta tipografía ilegible o páginas rotadas, devuelve una advertencia visible junto a la métrica para que el médico contraste el PDF original.

### 4. Separación en UI y Persistencia Controlada

*   El frontend renderiza en dos paneles diferenciados: (1) **Datos extraídos verificables (OD / OS)** recibidos al finalizar Etapa 1, y (2) **Diagnósticos sugeridos, conductas y borrador editable** recibidos por *streaming* en Etapa 2.
*   La persistencia en la historia clínica ocurre únicamente cuando el médico presiona la acción explícita de confirmación sobre el texto editado, reutilizando el flujo de guardado de evolución en `mis_pacientes_router.py`.

## Alternatives Considered

### Alternative A: Llamada única (Single-pass) con Gemini Pro y *thinking* alto

*   **Pros**: Simplifica la orquestación al requerir un único llamado a la API con todos los PDFs y la historia clínica juntos, evitando definir esquemas intermedios de extracción por tipo de estudio.
*   **Cons**: Al procesar 2 o 3 PDFs densos en alta resolución (`media_resolution="high"`) con razonamiento alto en una sola pasada, la latencia habitual asciende a 18–35+ segundos (superando el presupuesto de 20 s). Además, mezcla la lectura de tablas con la interpretación clínica, dificultando auditar qué número leyó el modelo antes de concluir y obligando a reenviar todos los PDFs si se agrega un estudio.
*   **Reason for Rejection**: Rejected by author: supera con frecuencia el límite de 20 segundos en consulta presencial y no permite separar ni cachear la extracción verificable OD/OS respecto del razonamiento clínico.

### Alternative B: Despliegue propio de MedGemma / MedSigLIP desde el inicio

*   **Pros**: Modelos entrenados específicamente en dominio médico con pesos abiertos, ejecutables en infraestructura propia (control total sobre residencia de datos sin depender de APIs externas).
*   **Cons**: MedGemma y MedSigLIP están orientados a imágenes clínicas crudas (retinografías, cortes B-scan individuales, DICOM) y no están optimizados sin ajuste adicional (*fine-tuning*) para leer reportes PDF multi-panel heterogéneos de Oculus Pentacam o microscopía especular impresa con tablas de métricas en español/inglés. Además, exige aprovisionar y mantener infraestructura GPU dedicada en etapa de modelado.
*   **Reason for Rejection**: Rejected by author: el insumo actual son reportes PDF ya emitidos por equipos diagnósticos y no imágenes DICOM crudas; incorporar GPUs propias agrega complejidad operativa innecesaria frente a una API multimodal con salida estructurada.

### Alternative C: Llamada única (Single-pass) con Gemini Flash y *thinking* mínimo

*   **Pros**: Latencia muy baja (`~5–10 s`) y menor costo por consulta, reutilizable casi sin cambios sobre el patrón actual de `copilot_service.py`.
*   **Cons**: Reduce la capacidad de correlación clínica compleja cuando hay que cruzar múltiples estudios (por ejemplo, Pentacam + microscopía especular + antecedentes quirúrgicos) para sugerir diagnósticos diferenciales y conductas terapéuticas.
*   **Reason for Rejection**: Rejected by author: se conserva únicamente como ruta de degradación (*fallback*) automática si la Etapa 2 excede su *timeout*, no como flujo principal de razonamiento clínico.

## Non-Functional Requirements

*   **Performance & Latency:** Presupuesto total `<= 20 s` (objetivo `8–14 s` percibidos gracias a la entrega temprana de Etapa 1 y *streaming* de Etapa 2). *Timeouts* explícitos por etapa (`10 s` Etapa 1, `10 s` Etapa 2) con degradación controlada.
*   **Security & Privacy:** Omisión de nombre, DNI y teléfono en los *prompts* desde la etapa de modelado; registro de logs filtrado por `PHIMaskingFilter` en `backend/app/main.py` sin volcar payloads clínicos ni respuestas crudas del modelo.
*   **Rollout & Rollback:** Funcionalidad expuesta detrás de un router aislado (`clinical_ai_router.py`) y bandera de entorno `CLINICAL_AI_ENABLED`, permitiendo desactivar el asistente sin afectar la carga normal de la historia clínica.

## Detailed Implementation Plan

### Target Files to Create/Modify

#### 1. `backend/app/schemas/clinical_ai.py` (Create)

*   **Type / Scope**: Pydantic Schemas (API & LLM Structured Output Contracts)
*   **Proposed Changes**: Definir los modelos Pydantic tipados para entrada y salida:
    *   `StudyType` (`"pentacam" | "oct" | "specular_microscopy"`).
    *   `EyeMetricsBase` y esquemas específicos por estudio (`PentacamEyeMetrics`, `OCTEyeMetrics`, `SpecularEyeMetrics`) con campos opcionales que admitan `"no_informado"` explícito para evitar invención de datos en estudios unilaterales.
    *   `ExtractedStudyResult` (`study_id`, `study_type`, `source_filename`, `od`, `os`, `legibility_warnings`, `page_references`).
    *   `ClinicalAnalysisRequest` (`paciente_id`, `study_ids` o archivos, `consulta_notes`) y `ClinicalSynthesisResult` (`differential_diagnoses`, `therapeutic_approaches`, `draft_evolution`, `draft_conclusions`, `model_used`, `degraded_fallback`).
*   **Rationale**: Garantizar contratos estrictos entre Etapa 1 (JSON Schema de Gemini), Etapa 2 (razonamiento) y el frontend, evitando errores de lateralidad OD/OS y ambigüedad de tipos.

#### 2. `backend/app/services/clinical_ai_service.py` (Create)

*   **Type / Scope**: Python Async Service
*   **Proposed Changes**: Implementar la lógica del pipeline de 2 etapas:
    *   Fábrica `get_genai_client()` con conmutación por `GEMINI_PROVIDER` (`ai_studio` vs `vertex_ai`).
    *   `extract_study_metrics(study, pdf_bytes)`: verifica caché Redis por SHA-256; si no existe, invoca `client.aio.models.generate_content` con `GEMINI_EXTRACTION_MODEL`, `media_resolution="high"`, `temperature=0.0`, `thinking` mínimo y `response_schema`. Usa `types.Part.from_bytes` para `< 15 MB` y `client.files.upload` para `>= 15 MB`.
    *   `analyze_studies_stream(paciente_id, studies, consulta_notes)`: ejecuta `asyncio.gather` sobre las extracciones (con *timeout* de `10 s`), obtiene y sanitiza el contexto clínico vía `get_paciente_contexto_360` (removiendo nombre, DNI y teléfono), emite el evento SSE de `extracted_studies` y luego ejecuta Etapa 2 en *streaming* con `GEMINI_REASONING_MODEL` (y *fallback* automático a Flash ante *timeout*), asegurando que los logs pasen por `PHIMaskingFilter`.
*   **Rationale**: Aislar la orquestación asíncrona de Gemini fuera de `copilot_service.py` (síncrono) y `main.py`.

#### 3. `backend/app/routers/clinical_ai_router.py` (Create)

*   **Type / Scope**: FastAPI Router
*   **Proposed Changes**: Exponer:
    *   `POST /api/clinical-ai/analyze`: valida `CLINICAL_AI_ENABLED`, autentica al profesional, recibe selección de estudios/PDFs y devuelve `StreamingResponse` (`text/event-stream`) con eventos `extracted_studies`, `synthesis_chunk`, `synthesis_complete` y `error`.
    *   `POST /api/clinical-ai/confirm`: recibe el borrador editado y confirmado por el médico junto con el `analysis_id` para registrar la evolución en la historia clínica (delegando al flujo existente de persistencia clínica) y registrar métricas de latencia/tasa de edición sin almacenar PII en logs.
*   **Rationale**: Separar la superficie HTTP de IA clínica del monolito `main.py` y mantener control humano obligatorio antes de persistir.

#### 4. `backend/app/main.py` (Modify)

*   **Type / Scope**: FastAPI Application Entrypoint
*   **Proposed Changes**: Importar y montar `clinical_ai_router` condicionalmente o con prefijo `/api/clinical-ai` respetando los middlewares de autenticación y `PHIMaskingFilter` existentes.
*   **Rationale**: Hacer accesible el nuevo router dentro de la aplicación FastAPI sin agregar lógica de negocio al archivo principal.

#### 5. `.env.example` (Modify)

*   **Type / Scope**: Environment Configuration
*   **Proposed Changes**: Documentar las nuevas variables: `CLINICAL_AI_ENABLED`, `GEMINI_PROVIDER` (`ai_studio` | `vertex_ai`), `GEMINI_EXTRACTION_MODEL` (`gemini-3.5-flash`), `GEMINI_REASONING_MODEL` (`gemini-2.5-pro`), `VERTEX_PROJECT_ID`, `VERTEX_LOCATION`.
*   **Rationale**: Permitir despliegue reproducible en Railway/local y conmutación de proveedor sin cambios de código.

#### 6. `frontend/src/types/clinicalAi.ts` y `frontend/src/hooks/useClinicalAiAnalysis.ts` (Create)

*   **Type / Scope**: TypeScript Types & React SSE Hook
*   **Proposed Changes**: Definir interfaces equivalentes a `ExtractedStudyResult` y `ClinicalSynthesisResult`, y crear un hook que consuma el stream SSE de `/api/clinical-ai/analyze` actualizando progresivamente el estado (`extracting` -> `extracted` -> `streaming_synthesis` -> `ready` | `error`).
*   **Rationale**: Permitir que el médico siga conversando mientras llegan primero los valores OD/OS y luego el borrador en *streaming*.

#### 7. `frontend/src/components/ClinicalAiStudyAssistant.tsx` (Create)

*   **Type / Scope**: React UI Component (Historia Clínica)
*   **Proposed Changes**: Interfaz embebida en la ficha del paciente con: (1) selector de PDFs del paciente (Pentacam, OCT, microscopía especular), (2) panel de "Datos extraídos verificables (OD / OS)" con badges de legibilidad y referencia de página, (3) panel de diagnósticos diferenciales y conductas sugeridas, y (4) editor de texto para evolución y conclusiones con botón explícito de confirmación para guardar en la historia clínica.
*   **Rationale**: Garantizar separación visual entre datos medidos e interpretación clínica, previniendo sesgo de automatización y errores de lateralidad.

#### 8. `backend/tests/test_clinical_ai_service.py` (Create)

*   **Type / Scope**: Unit & Integration Tests (`pytest`)
*   **Proposed Changes**: Pruebas con cliente Gemini mockeado cubriendo: extracción paralela de múltiples PDFs, manejo de estudios unilaterales (`no_informado` sin alucinar el otro ojo), caché SHA-256 en Redis, sanitización de PII antes de Etapa 2, conmutación `ai_studio` vs `vertex_ai`, y *fallback* por *timeout* manteniendo latencia dentro de presupuesto.
*   **Rationale**: Validar contratos, manejo de errores y garantías de privacidad antes de pruebas con PDFs reales.

### Verification Plan

*   **Compilation / Build:** `npm run build` y `npx tsc --noEmit` en `frontend/` para verificar tipos TypeScript del hook y componente.
*   **Unit Tests:** `pytest backend/tests/test_clinical_ai_service.py` verificando 100% de los casos de contrato OD/OS, sanitización PII, caché y *fallback*.
*   **Static Analysis & Linting:** `npm run lint` en `frontend/` y linter Python (`ruff` / `flake8` si está configurado) en los archivos nuevos del backend.
*   **Empirical Clinical Validation (Pre-Piloto):** Evaluar `10–15` PDFs reales anonimizados (Pentacam, OCT y microscopía especular) midiendo: (a) exactitud de extracción numérica y lateralidad `OD/OS`, (b) latencia P50 y P95 `<= 20 s`, y (c) porcentaje de edición requerido por el oftalmólogo antes de confirmar.

--------------------------------------------------------------------------------

*Drafted with EGM*
