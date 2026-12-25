# Asistente Diagnóstico Oftalmológico con IA para Historia Clínica

* **Author:** malko
* **Date:** 2026-12-18

## Overview

Este concepto incorpora un asistente de inteligencia artificial dentro de la historia clínica oftalmológica del CRM para analizar estudios diagnósticos seleccionados por el médico (topografías corneales en Oculus Pentacam, tomografías de coherencia óptica OCT y microscopías especulares, todos emitidos como imágenes rasterizadas en PDF) junto con los antecedentes y la historia clínica del paciente.

El sistema opera dentro de un presupuesto de latencia de hasta 20 segundos mientras el profesional conversa en una consulta de 15 minutos. Entrega hallazgos estructurados por ojo (OD/OS), diagnósticos diferenciales sugeridos, conductas terapéuticas propuestas y un borrador editable de evolución y conclusiones que el médico revisa, corrige y confirma en la ficha clínica.

## Analysis

### 1. Cómo lo resuelven otros CRM médicos en oftalmología

En la industria existen dos patrones según el tipo de archivo de entrada:

* **Imagen clínica cruda (DICOM sin reporte, retinografías crudas, B-scans volumétricos):** Sistemas como RetinAI o modelos médicos de pesos abiertos como MedSigLIP y MedGemma (Google) se usan para segmentar capas retinianas o cuantificar biomarcadores píxel a píxel integrados vía DICOMweb y FHIR. No están optimizados sin entrenamiento adicional para leer reportes PDF multi-panel heterogéneos de Pentacam o microscopía especular impresa, y requieren GPU o hosting propio.
* **Reportes PDF emitidos por equipos diagnósticos + Orquestación clínica (caso actual):** Cuando el equipo ya emitió el PDF con métricas calculadas (Kmax, paquimetría, RNFL, conteo endotelial) y mapas de color, los CRM modernos usan modelos multimodales generales con salida estructurada (JSON Schema) para extraer las tablas y mapas, cruzarlos con la historia clínica del paciente y redactar el borrador de evolución. Para esta etapa del CRM, este segundo patrón resuelve el problema sin montar infraestructura GPU propia.

### 2. Selección de modelo Gemini y configuración de API

* **Plataforma (AI Studio hoy vs. Vertex AI en producción):** En etapa de modelado/prototipado, la API de Google AI Studio (`GEMINI_API_KEY`, ya usada en `backend/app/services/copilot_service.py` con el SDK `google-genai`) permite iterar rápido. Sin embargo, para piloto clínico real o producción es necesario conmutar a **Vertex AI** (`vertexai=True`), porque ofrece acuerdos de cero retención de datos y no entrenamiento requeridos por la Ley 25.326 (Argentina) y estándares HIPAA. Desde el día 1 conviene omitir nombre y DNI del paciente en el prompt (enviar solo edad, sexo, antecedentes y los PDFs).
* **Arquitectura recomendada (2 etapas paralelas vs. 1 sola pasada):**
  * Enviar 2–4 PDFs densos en alta resolución a un modelo Pro con razonamiento alto en una sola llamada suele tardar entre 18 y 35+ segundos, superando el límite de 20 segundos.
  * **Pipeline en 2 etapas con streaming (8–14 s estimados):**
    1. **Etapa 1 — Extracción paralela por estudio (`~3–6 s`):** Llamadas concurrentes (`client.aio` + `asyncio.gather`) usando un modelo **Flash** (`gemini-3.5-flash` o `gemini-2.5-flash`) con `media_resolution="high"`, `temperature=0.0`, `thinking` mínimo/bajo y `response_schema` estricto en Pydantic. Extrae métricas separadas por `OD` y `OS` (con campos opcionales/`no_informado` para evitar que invente datos en estudios unilaterales) y alertas de baja legibilidad.
    2. **Etapa 2 — Razonamiento clínico en texto puro con streaming (`~4–8 s`):** Un modelo de razonamiento (**Pro** o **Flash** con `thinking` medio/alto) recibe únicamente el JSON validado + el resumen de historia clínica (sin reenviar los PDFs) y transmite en streaming los diagnósticos diferenciales, conductas terapéuticas y borrador de evolución.
* **Manejo de PDFs rasterizados:**
  * Garantizar rasterización entre **150 y 300 DPI**; por debajo de ~100 DPI se confunden decimales, signos negativos y ejes en tablas de Pentacam/OCT.
  * Usar `types.Part.from_bytes(..., mime_type="application/pdf")` para PDFs menores a 15 MB (evita un roundtrip extra de red) y `client.files.upload()` para archivos mayores.
  * Cachear el JSON extraído de Etapa 1 en Redis/Supabase por hash SHA-256 del PDF para evitar reprocesar el mismo estudio.

### 3. Síntesis de riesgos y contradicciones (revisión multi-lente)

* **Riesgo de lateralidad (OD/OS) y lectura de decimales:** En reportes multi-panel rasterizados, los modelos de visión pueden invertir ojo derecho (OD) e izquierdo (OS) o confundir un dígito (`-1.75` vs `1.75`, `48.2` vs `43.2`). La interfaz debe separar explícitamente "Datos extraídos verificables (OD/OS)" de "Sugerencias clínicas" e indicar el documento/página de origen.
* **Sesgo de automatización en consultas de 15 minutos:** Si el borrador aparece como un bloque continuo de texto fluido con diagnóstico y tratamiento, bajo presión de tiempo el médico tiende a confirmar sin contrastar cada número contra el PDF. Se requiere confirmación explícita del profesional y nunca autoguardado automático.
* **Acoplamiento con el código actual:** `backend/app/main.py` supera las 11.500 líneas y `copilot_service.py` usa llamadas síncronas sin `media_resolution` ni `response_schema`. El asistente debe implementarse en un módulo y router dedicados (`clinical_ai_service.py` + `clinical_ai.py`) usando llamadas asíncronas (`client.aio`) y aprovechando `get_paciente_contexto_360` y `PHIMaskingFilter` ya existentes.

## Goals vs. Non-Goals

* **In-Scope Goals:**
  * Seleccionar uno o más PDFs (Pentacam, OCT, microscopía especular) desde la ficha del paciente y enviarlos junto con antecedentes/historia clínica.
  * Extraer métricas OD/OS estructuradas en JSON y generar diagnósticos diferenciales, conductas terapéuticas sugeridas y borrador editable de evolución y conclusiones en `<= 20 s`.
  * Permitir al médico editar y confirmar explícitamente el texto antes de persistirlo en la historia clínica.
  * Abstraer el cliente `google-genai` para conmutar entre AI Studio (prototipo) y Vertex AI (producción).
* **Out-of-Scope Non-Goals:**
  * Diagnóstico autónomo sin validación médica o autoguardado en historia clínica sin confirmación humana.
  * Procesamiento de archivos DICOM volumétricos crudos o segmentación píxel a píxel de B-scans sin reporte emitido (requeriría MedGemma/RetinAI en una fase posterior).
  * Certificación regulatoria como dispositivo médico (SaMD) durante esta etapa de modelado.

## Alternatives Weighed

* **Single-pass con Gemini Pro (`thinking` alto) enviando todos los PDFs juntos:** Descartado como flujo principal porque con 2–3 PDFs en alta resolución supera con frecuencia el presupuesto de 20 segundos y dificulta auditar qué dato salió de qué estudio.
* **Desplegar MedGemma / MedSigLIP propio desde el inicio:** Descartado para esta fase porque las entradas son PDFs con reportes impresos (tablas y mapas multi-panel de Pentacam/OCT/microscopía) y no imágenes DICOM crudas; sumar GPU propia agrega complejidad operativa innecesaria en etapa de modelado.
* **Single-pass con Gemini Flash y `thinking` mínimo:** Mantenido únicamente como fallback de emergencia si la Etapa 2 excede timeout, no como camino principal para sugerir conductas terapéuticas.

## Key Decisions & Staging for Next Steps

1. **Arquitectura de 2 etapas paralelas + streaming:** Etapa 1 con Flash (`media_resolution="high"`, `temperature=0.0`, `response_schema` Pydantic) en paralelo por PDF; Etapa 2 con razonamiento en texto puro + streaming hacia el frontend.
2. **Privacidad por diseño desde el prototipo:** No enviar nombre ni DNI del paciente al LLM aunque se use AI Studio en modelado, y dejar preparado el adaptador hacia Vertex AI.
3. **Validación empírica previa al diseño detallado (`/egm-draft`):** Probar el pipeline de 2 etapas con 10–15 PDFs reales anonimizados de Pentacam, OCT y microscopía especular midiendo exactitud numérica OD/OS, latencia P50/P95 (`<= 20 s`) y tasa de edición médica.
