# Intermediate Zoom Out Report (Stage 8 — Re-Review)

* **Target:** `docs/designs/asistente_diagnostico_oftalmologico_ia.md` (full file, lines 1–196)
* **Context Reviewed:** `zoom_out_report.md`, `comprehension_report.md`, `critic_report.md`
* **Reviewer:** `egm-zoom-out`

---

## Evaluación general tras eliminar SSE y `/confirm`

La eliminación de SSE y `/confirm` simplificó sustancialmente la arquitectura, pero persisten optimizaciones prematuras (caché Redis en v1, matriz de 4 modelos/fallbacks antes del piloto), contradicciones en el presupuesto de latencia (`<= 20 s`) y vacíos en límites de payload, IDOR y control de PHI hacia AI Studio.

---

## Hallazgos

### Blockers
1. **Incoherencia estructural en presupuesto de latencia (`<= 20 s`) y paralelismo imposible (`NFR` L123 vs L63–83):** Etapa 1 depende de descargar los bytes de `geclisa`; `8 + 7 + 4 = 19 s` deja `1 s` para descarga (sin timeout) y `get_or_create_historia`.

### Majors
1. **Optimización prematura: Caché Redis en v1** (diferir hasta medir tasa real de re-consulta en el piloto).
2. **Sobreingeniería en matriz de 4 modelos/fallbacks** antes de la validación empírica con 10–15 PDFs (`GEMINI_EXTRACTION_FALLBACK_MODEL` sin uso definido).
3. **Incoherencia entre límites (`< 15 MB` × 4 PDFs, `10` páginas `high`) y límites de Gemini/RAM** (`~19.3 MB` post-base64 cerca del límite REST `20 MB`, 60 MB RAM sin semáforo).
4. **Control incompleto de PHI/PII hacia AI Studio:** Falta guardrail *fail-closed* si `GOOGLE_GENAI_USE_VERTEXAI != true` y componente para `"recorte determinista del encabezado"`.
5. **Mecanismo IDOR no especificado y efecto secundario de escritura en `get_or_create_historia`.**

### Nits
1. Detalles prematuros repetidos (`asyncio.to_thread`) frente a tipos faltantes (`StudyRef`).
2. Desacople entre `CLINICAL_AI_ENABLED` (`503`) y visibilidad en UI.
3. Trazabilidad mínima opcional en `save_consulta` tras eliminar `/confirm`.
