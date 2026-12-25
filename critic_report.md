# Critic Review Report (Stage 7 — Re-Review)

* **Target:** `docs/designs/asistente_diagnostico_oftalmologico_ia.md` (`FeatureRange`: lines 1–126)
* **Reviewers:** `egm-design`, `egm-structural`, `egm-style`

---

## Blockers

1. **[Blocker] Riesgo de fuga de PHI/PII hacia AI Studio y logs sin controles técnicos forzados (`egm-design`)**
   * No existe guardrail en startup que bloquee `CLINICAL_AI_ENABLED=true` si `GOOGLE_GENAI_USE_VERTEXAI != true`; `consulta_notes` y `últimas evoluciones` son texto libre sin sanitización explícita; `PHIMaskingFilter` no enmascara DNI/nombres/texto clínico.
2. **[Blocker] Violación del presupuesto de latencia (`<= 20 s`) y dependencia imposible en paralelo (`egm-design`, `egm-structural`)**
   * L123 afirma `"8 s Etapa 1 en paralelo con descarga/contexto"`, lo cual es imposible respecto a la descarga (Etapa 1 depende de los bytes del PDF). Además, descarga (sin timeout) + `8 s` + `7 s` + `4 s` supera `20 s`.
3. **[Blocker] Límite de payload inline (`< 15 MB` × 4 PDFs) cerca/encima del límite REST de Gemini (20 MB post-base64) y riesgo de RAM (`egm-design`)**
   * `14.5 MB` en base64 crece a `~19.3 MB` (al borde de `20 MB`), y 4 × 15 MB = 60 MB por request sin semáforo de concurrencia.

---

## Majors

4. **[Major] Validación de lateralidad (`OD`/`OI`) sin acción definida ante discrepancia (`egm-design`).**
5. **[Major] Comportamiento indefinido cuando fallan todos los estudios en Etapa 1 y ante `429 ResourceExhausted` (`egm-design`).**
6. **[Major] Validación IDOR sin fuente de verdad y posible efecto secundario de escritura en `get_or_create_historia` (`egm-design`).**
7. **[Major] Inconsistencia en clave de caché Redis (`schema_version` en Mermaid vs `v1` fijo en texto) (`egm-design`).**
8. **[Major] Falta de trazabilidad/auditoría entre salida de IA y texto confirmado al eliminar `/confirm` (`egm-design`).**
9. **[Major] Calibración de estilo (`egm-style`):** `Question 1` mezcla `"mínima"` y `"promedio"`; `Goals`/§2 dan por sentado BAA/retención cero en Vertex AI; `últimas evoluciones` en *allowlist* sin PII requiere saneamiento.

---

## Nits

10. **[Nit]** Estimación de costos de tokens (hasta 40 páginas `high`), disponibilidad de `gemini-3.5-flash`, `legibility_warnings` en payload, vínculo `Question 2` vs *allowlist*, recorte determinista sin componente, y ajustes menores de redacción (`egm-design`, `egm-structural`, `egm-style`).
