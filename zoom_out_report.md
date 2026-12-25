# Initial Zoom Out Review Report (Stage 5 — Re-Review)

* **Target:** `docs/designs/asistente_diagnostico_oftalmologico_ia.md` (full file, lines 1–196)
* **Reviewers:** `egm-zoom-out`, `egm-inventive-catalyst`

---

## Part 1: Zoom Out (`egm-zoom-out`)

**Blockers:** Ninguno.

### Major
1. **Optimización prematura: Caché en Redis en v1:** En consultas de 15 minutos cada estudio se analiza una vez; omitir Redis en v1 reduce superficie de fallos e invalidación (y la clave propuesta omite versión de prompt/esquema).
2. **Sobreingeniería en orquestación de 2 etapas y múltiples fallbacks antes de validación empírica:** Se definen 4 variables/rutas de modelos (`GEMINI_EXTRACTION_MODEL`, `GEMINI_EXTRACTION_FALLBACK_MODEL`, `GEMINI_REASONING_MODEL` y fallback a Flash en 4 s) antes de medir el piloto de 10–15 PDFs.
3. **Costo de latencia y mecanismo no especificado para validación IDOR contra `geclisa`:** Falta aclarar qué dato ya disponible o llamada a `geclisa` verifica `(as_id, am_id)` sin impactar el mamparo de concurrencia (`3` llamadas en `geclisa_client.py`).

### Nit
1. Desacople entre `CLINICAL_AI_ENABLED` (`503`) y la visibilidad del botón/panel en UI.
2. Detalle de implementación prematuro en nombres de campos y threading en `Detailed Implementation Plan`.

---

## Part 2: Inventive Catalyst (`egm-inventive-catalyst`)

1. **[Blocker] Exposición de PHI en PDFs rasterizados frente a prototipado en AI Studio:** No existe un guardrail técnico (*fail-closed*) que bloquee llamadas con `geclisa` real si `GOOGLE_GENAI_USE_VERTEXAI != true` ni está especificado el recorte de encabezado.
2. **[Major] Presupuesto de latencia (`<= 20 s`) frente a suma secuencial de timeouts:** Descarga de hasta 4 PDFs + `8 s` (Etapa 1) + `7 s` (Etapa 2) + `4 s` (fallback) supera `20 s` (`19 s` solo en Gemini); falta degradación parcial en `ClinicalAnalysisResponse` si Etapa 2 falla tras haber extraído Etapa 1.
3. **[Major] Límite de `10` páginas por PDF en `media_resolution="high"` frente a `8 s` de timeout en Etapa 1.**
4. **[Nit] Fan-out paralelo (`4` PDFs + fallbacks) sin semáforo de concurrencia global ante `429 ResourceExhausted`.**
