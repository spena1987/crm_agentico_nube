# Persistencia, Verificación Médica y Catálogo Canónico de Estudios Oftalmológicos Analizados por IA

* **Author:** malko
* **Date:** 2027-01-02

## Overview

Hoy el pipeline de IA clínica (`POST /api/clinical-ai/jobs` y `/analyze`) es efímero: los resultados viven en Redis/memoria por un tiempo limitado (`CLINICAL_AI_JOB_TTL_SECONDS`) y se pierden al cerrar la sesión o expirar el TTL. Además, la Etapa 2 genera una única síntesis combinada (`draft_evolution` / `draft_conclusions`), no existe un flujo de verificación médica (`no_verificado` → `verificado`), y `StudyType` no incluye `biometry` (entre otros tipos), lo que provocó el caso real `#193170` (una biometría óptica con `AL 27.27 mm`, `CCT 504 um`, `AD`, `ACD`, `LT`, `PS`, `CD`, `K1/K2`, `R1/R2`, `KAV`, `RAV`, `+AST` clasificada como `oct`).

Esta propuesta persiste en Supabase cada análisis por estudio para ambos orígenes (`geclisa` por `as_id` y `crm` por `estudio_oftalmo_id`), en estado inicial `no_verificado`, con indicadores normalizados (`metric_code`, ojo `OD`/`OI`, valor numérico + crudo, unidad, fecha real del estudio, página/etiqueta de lateralidad) y una conclusión individual por estudio generada en la misma llamada de Etapa 2. En la UI, una tarjeta junto a cada estudio en `TabGeclisaLegado` (Archivos Geclisa) y `TabEstudios` abre un pop-up donde el médico puede inspeccionar, corregir valores o `study_type`, y aprobar a `verificado`. Los módulos consumidores (como Cálculo LIO y comparación histórica) leen únicamente registros `verificado` y vigentes.

## Analysis

### Contradicciones e Ideas de Diseño (Inventive Catalyst)

* **Re-análisis ágil vs. preservación clínica:** El estado `no_verificado` es mutable y reemplazable al re-analizar (sin acumular basura). El estado `verificado` es inmutable (`append-only`): re-analizar un estudio ya verificado crea una nueva propuesta `no_verificado` en paralelo sin alterar la versión aprobada que consumen otros módulos; recién al aprobar la nueva versión la anterior pasa a `is_current = false`.
* **Flexibilidad de extracción vs. rigidez canónica para Cálculo LIO:** Gemini entrega `raw_name` junto con `metric_code` sugerido (pudiendo usar `unmapped` u `other` en lugar de forzar `oct`). Una capa pura en Python (`clinical_metric_catalog.py`) mapea alias a códigos canónicos, normaliza unidades (`um` → `µm`, `deg` → `°`) y parsea `value_numeric`, reteniendo siempre `raw_name` y `value_text`.
* **Conclusión individual por estudio vs. latencia/costo de Etapa 2:** En lugar de lanzar una llamada LLM por estudio, se mantiene la única llamada de Etapa 2 y se amplía `ClinicalSynthesisOutput` con `per_study_conclusions: List[StudyConclusionItem]`, generando la conclusión individual por estudio en el mismo roundtrip.
* **Resultado Final Ideal (IFR):** Cada estudio del paciente —de Geclisa o del CRM— conserva sus indicadores estructurados y su resumen; el médico solo interviene en alertas o para aprobar con un clic, y ningún módulo consumidor lee un dato sin verificar ni un tipo de estudio equivocado.

### Hallazgos Técnicos Clave del Código Actual

* **Causa raíz de `#193170`:** `StudyType` en `backend/app/schemas/clinical_ai.py:6` y `frontend/src/types/clinicalAi.ts:1` solo admite `pentacam | oct | specular_microscopy | auto`, y `_build_extraction_prompt()` (`backend/app/services/clinical_ai_service.py:262`) obliga al modelo a elegir entre esos tres. Falta `biometry` (y `other`).
* **Unificación de origen y seguridad:** `StudyRef` solo contempla `as_id`/`am_id` de Geclisa. Para estudios del CRM (`estudios_oftalmo`), el backend debe validar `estudios_oftalmo.paciente_id == paciente_id` y descargar solo desde el bucket autorizado de Supabase Storage (sin aceptar URLs arbitrarias del cliente para evitar SSRF).
* **Guardrail existente:** `apply_laterality_consistency_check()` (`services/clinical_ai_service.py:229`) ya detecta inversión OD/OI y marca `laterality_mismatch=True`. Debe bloquear la aprobación a `verificado` salvo corrección o confirmación explícita del médico.
* **Arquitectura de datos (2 tablas + catálogo en Python):**
  1. `clinical_study_analyses`: cabecera por estudio (`paciente_id`, `source_type` `'geclisa' | 'crm'`, `geclisa_as_id`, `geclisa_am_id`, `estudio_oftalmo_id`, `study_type`, `study_date`, `study_date_source`, `status` `'no_verificado' | 'verificado'`, `is_current`, `conclusion_individual`, `legibility_warnings`, `verified_by`, `verified_at`, `job_id`, etc.) con `CHECK` constraint excluyente para el origen.
  2. `clinical_study_metrics`: filas normalizadas (`analysis_id`, `eye`, `metric_code`, `raw_name`, `value_numeric`, `value_text`, `unit`, `page`, `raw_laterality_label_detected`, `legible`, `laterality_mismatch`, `source_origin` `'ai' | 'human_corrected'`, `original_ai_value_text`, `corrected_by`, `corrected_at`).
  3. Vista `v_verified_clinical_metrics` filtrando `status = 'verificado' AND is_current = true` para consumidores.
* **Modularidad backend y frontend:**
  * Backend: no seguir agrandando `clinical_ai_service.py` (1203 líneas). Extraer `clinical_metric_catalog.py` y `clinical_study_persistence.py`.
  * Frontend: crear `StudyAnalysisStatusCard.tsx` (badge/tarjeta junto a cada estudio) y `StudyAnalysisVerificationModal.tsx` (pop-up único reutilizable para `TabGeclisaLegado` y `TabEstudios`).
* **Contratos REST previstos:**
  * `POST /api/clinical-ai/jobs` y `/analyze`: soportan `source_type` (`geclisa` | `crm`), persisten en `no_verificado` y devuelven `analysis_id`.
  * `GET /api/clinical-ai/patients/{paciente_id}/analyses`: lista resumida para pintar todas las tarjetas en una sola request.
  * `GET /api/clinical-ai/analyses/{analysis_id}`: detalle completo para el pop-up.
  * `PATCH /api/clinical-ai/analyses/{analysis_id}`: editar `study_type`, `study_date`, `conclusion_individual` y métricas individuales guardando `original_ai_value_text`.
  * `POST /api/clinical-ai/analyses/{analysis_id}/verify`: aprueba a `verificado` (bloqueado si quedan `laterality_mismatch` sin resolver) y archiva la versión `verificado` previa (`is_current = false`) si existía.
  * `GET /api/clinical-ai/patients/{paciente_id}/verified-metrics`: endpoint canónico para Cálculo LIO y comparación histórica.

### Ergonomía Clínica (UX)

* Tres estados visibles junto a cada estudio: sin analizar, `IA · Sin verificar` (ámbar) y `Verificado` (verde; o `Verificado · Nuevo borrador` si existe un re-análisis pendiente).
* En el pop-up: selector de `study_type` editable arriba, `study_date` real editable, conclusión individual editable, tabla comparativa **OD | OI** alineada por `metric_code`, resaltando solo excepciones (`legible=false`, `laterality_mismatch`, `unmapped`, fuera de rango plausible).
* Permitir guardar correcciones sin obligar a aprobar en el mismo clic (`Guardar cambios` vs. `Aprobar y verificar`).
* Botón `Ver PDF` accesible desde el pop-up para contrastar contra `p.{page}` antes de aprobar.

## Goals vs. Non-Goals

* **In-Scope Goals:**
  * Persistir análisis IA por estudio en Supabase para origen unificado (`geclisa` y `crm`).
  * Ciclo `no_verificado` → `verificado` con preservación inmutable de versiones verificadas y reemplazo solo de borradores `no_verificado`.
  * Catálogo canónico inicial de `metric_code` (`biometry`, `pentacam`, `oct`, `specular_microscopy`, `other`, fallback `unmapped`).
  * Corregir `#193170` agregando `biometry` y `other` a `StudyType` en backend, prompt y frontend.
  * Conclusión individual por estudio emitida en la misma llamada de Etapa 2.
  * Tarjeta de estado + pop-up editable reutilizable en `TabGeclisaLegado` (Archivos Geclisa) y `TabEstudios`.
  * Endpoint/vista de consumo exclusivo de datos `verificado` y vigentes.
  * Persistir `study_date` real (con `study_date_source`) y trazabilidad de correcciones humanas.
* **Out-of-Scope Non-Goals:**
  * Integrar automáticamente las métricas verificadas dentro del formulario/algoritmo de Cálculo LIO (solo se expone el contrato `verified-metrics`).
  * Gráficos de evolución histórica longitudinal en la UI.
  * Re-ejecución masiva en batch de estudios históricos de Geclisa.
  * Edición colaborativa multi-médico en tiempo real.
  * Procesamiento de imágenes puras (JPG/PNG) fuera del pipeline PDF actual.

## Alternatives Weighed

* **Guardar JSON crudo en una columna `jsonb` de `estudios_oftalmo`:** descartado porque no cubre archivos Geclisa sin registro CRM, dificulta filtrar por `metric_code` y `status = 'verificado'`, y complica la preservación inmutable de registros aprobados.
* **Múltiples llamadas Etapa 2 (una por estudio + una global):** descartado porque incrementa latencia, costo y riesgo de timeout; ampliar el schema JSON de la llamada única Etapa 2 cubre las conclusiones individuales con impacto marginal.
* **Persistir solo en el endpoint síncrono `/analyze`:** descartado porque la UI principal (`useClinicalAiAnalysis`) opera sobre jobs asíncronos (`/jobs`); la persistencia debe ejecutarse en ambos flujos mediante un helper compartido.

## Key Decisions & Staging for Next Steps

* **Decisiones clave:**
  1. Ampliar `StudyType` a `auto | biometry | pentacam | oct | specular_microscopy | other`.
  2. Regla estricta de inmutabilidad: `no_verificado` se reemplaza al re-analizar; `verificado` nunca se sobrescribe y solo se archiva (`is_current = false`) cuando el médico aprueba una versión nueva.
  3. Catálogo canónico en `clinical_metric_catalog.py` (con fallback `unmapped` que preserva `raw_name`).
  4. Origen unificado mediante `source_type` (`geclisa` | `crm`) con constraint SQL excluyente.
  5. Guardrail: no aprobar a `verificado` mientras existan `laterality_mismatch` sin resolver o confirmar.
* **Staging propuesto:**
  1. **Etapa 1:** Fix `biometry`/`other` + `clinical_metric_catalog.py` + migración SQL (`clinical_study_analyses`, `clinical_study_metrics`, `v_verified_clinical_metrics`).
  2. **Etapa 2:** `clinical_study_persistence.py` + `StudyRef` CRM + `per_study_conclusions` + endpoints REST (`analyses`, `PATCH`, `verify`, `verified-metrics`) con tests de IDOR e inmutabilidad.
  3. **Etapa 3:** `StudyAnalysisStatusCard.tsx` + `StudyAnalysisVerificationModal.tsx` integrados en `TabGeclisaLegado` y `TabEstudios`.
  4. **Etapa 4:** Validación end-to-end con `#193170` (`biometry`, edición, persistencia tras recarga, aprobación a `verificado`, re-análisis sin pérdida del aprobado y consulta en `/verified-metrics`).
