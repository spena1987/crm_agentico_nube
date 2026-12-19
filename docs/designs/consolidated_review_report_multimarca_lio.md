# Informe Consolidado de Revisión EGM — Unificación Multimarca LIO y Geclisa

* **Documento auditado:** [unificacion_multimarca_lio_geclisa.md](file:///d:/Github/crm_agentico_nube/docs/designs/unificacion_multimarca_lio_geclisa.md) (líneas 1–343)
* **Fecha:** 2026-12-19
* **Modo:** Uninterrupted Full Flow (`Stage 5 → 9`)
* **Revisores ejecutados (contexto limpio):** `egm-zoom-out`, `egm-inventive-catalyst`, `egm-comprehension`, `egm-design`, `egm-structural`, `egm-style`
* **Veredicto general:** **No aprobar sin resolver los 6 Blockers.** El diseño tiene buena dirección de producto (fuente única, aislamiento de Geclisa, sin tabla extra para la cola), pero contiene incompatibilidades reales con PostgreSQL/PostgREST, riesgos de contaminación clínica (`DEFAULT 118.9` en `constante_a`), omisiones de seguridad (`RBAC`, `VENCIMIENTO_NO_LEIDO` server-side) y referencias imprecisas al código actual (`gs1Parser.ts` ya existe).

---

## 🔴 Blockers (deben resolverse antes de implementar)

### B1. Índice único parcial sobre `gtin_14` rompe `upsert(..., on_conflict="gtin_14")` (`42P10`)
* **Fuentes:** `egm-design` (#1), `egm-zoom-out` (#1), `egm-inventive-catalyst` (#1), `egm-comprehension` (#1).
* **Problema:** En PostgreSQL/PostgREST, `INSERT ... ON CONFLICT ("gtin_14") DO UPDATE` no puede inferir un índice único parcial (`WHERE gtin_14 IS NOT NULL AND estado_validacion IN (...)`). La migración propuesta en §2.3 (L104, L253) romperá `backend/app/db.py:13798` con error `42P10`.
* **Acción requerida:** Elegir una sola estrategia explícita:
  1. **Opción A (más simple):** usar un `UNIQUE` estándar **no parcial** sobre `gtin_14` (en PostgreSQL los `NULL` no colisionan entre sí, así que `PENDIENTE_REVISION`/`DESCARTADO` con `gtin_14 IS NULL` conviven sin problema).
  2. **Opción B (RPC atómica):** abandonar `upsert(..., on_conflict="gtin_14")` y encapsular las escrituras en una función SQL RPC que use `ON CONFLICT (...) WHERE <predicado>` y resuelva explícitamente la prioridad `geclisa_ele_id` vs. `gtin_14`.

### B2. `constante_a DEFAULT 118.9` (y `acd_estimado DEFAULT 5.0`) anulan el bloqueo `PENDIENTE_DATOS_CLINICOS`
* **Fuentes:** `egm-design` (#2).
* **Problema:** `database/schema.sql:835-836` y `backend/app/db.py:13769-13770` asignan `118.9` y `5.0` por defecto. Al importar lentes de Rayner, Hanita o Start sin constante A informada, el sistema grabará `118.9` como un dato clínico aparentemente válido y no activará `PENDIENTE_DATOS_CLINICOS`.
* **Acción requerida:** Quitar los `DEFAULT` de `constante_a` y `acd_estimado` en la migración (permitir `NULL`), eliminar el fallback hardcodeado `118.9`/`5.0` en `db.py:13769-13770` y agregar `CHECK` / validación que impida `estado_validacion = 'VALIDO'` en `categoria = 'LIO'` sin `modelo_lio_id`, `dioptria` y `constante_a` confirmados.

### B3. Migración insegura frente a datos heredados y ausencia de función SQL `IMMUTABLE` para Mod-10
* **Fuentes:** `egm-design` (#3), `egm-comprehension` (#16).
* **Problema:** El plan añade `estado_validacion DEFAULT 'VALIDO'`, un `CHECK` Mod-10 (no expresable en PostgreSQL sin una función `IMMUTABLE`) e índices únicos sobre filas existentes sin contemplar duplicados previos, Mod-10 inválidos, LIOs sin `constante_a`, ni un posible constraint `UNIQUE` preexistente de nombre desconocido (OQ2).
* **Acción requerida:** Definir orden seguro de migración: (1) auditoría SQL previa de duplicados/nulos/Mod-10; (2) crear función SQL `IMMUTABLE` para Mod-10; (3) agregar columnas, reclasificar filas incompletas/inválidas antes de activar restricciones; (4) `ADD CONSTRAINT ... NOT VALID` + limpieza + `VALIDATE CONSTRAINT`; (5) `CREATE UNIQUE INDEX CONCURRENTLY`.

### B4. Falta de autorización granular (RBAC) en endpoints críticos de catálogo y resolución clínica
* **Fuentes:** `egm-design` (#4), `egm-comprehension` (#4), `egm-structural` (#5).
* **Problema:** Los endpoints actuales `/api/catalogo-maestro/*` solo pasan por `AuthSecurityMiddleware` (cualquier JWT autenticado). Los nuevos endpoints (`geclisa-preview`, `geclisa-importar`, `resolver-revision`, `completar-datos-clinicos`) no declaran qué rol/permiso RBAC los autoriza.
* **Acción requerida:** Especificar el permiso RBAC (`require_any_module_permission(...)`) para cada endpoint, separando lectura/preview de escritura y resolución clínica.

### B5. Regla contradictoria para reabrir ítems `DESCARTADO` (`codigo_raw` vs. `raw_hash`)
* **Fuentes:** `egm-style` (#1), `egm-inventive-catalyst` (#5), `egm-comprehension` (#2), `egm-structural` (#2), `egm-design` (#12).
* **Problema:** CUJ 2 (L57) y §2.4 (L112) dicen que `DESCARTADO` solo se reabre si cambia `codigo_raw`, pero §2.2 (L99) y Tests (L320) lo atan a `raw_hash` (que incluye `eleNombre` y `teId`). Un cambio cosmético de descripción en Geclisa reabriría ítems descartados manualmente.
* **Acción requerida:** Comparar `codigo_raw` directamente para decidir reapertura de `DESCARTADO`. Si se desea detectar cambios descriptivos en preview, usar un campo informativo separado (o eliminar `raw_hash`, ver M8).

### B6. Contratos incompletos para `VINCULAR_EXISTENTE`, `REABRIR` y respuestas/errores de API
* **Fuentes:** `egm-comprehension` (#3, #4), `egm-zoom-out` (#6).
* **Problema:** `VINCULAR_EXISTENTE` no define cómo evita colisión con `uq_catalogo_geclisa_ele_id` (¿borra, fusiona o limpia `geclisa_ele_id` en la fila pendiente?). Tampoco se especifican payloads de paginación ni códigos HTTP de error (`409` duplicado, `422` Mod-10 inválido, `503` circuit breaker abierto).
* **Acción requerida:** Quitar `VINCULAR_EXISTENTE` hasta que tenga un CUJ explícito (o especificar fusión transaccional exacta), y documentar request/response/status codes de los endpoints en §5.

---

## 🟡 Majors (riesgo técnico, clínico o de mantenimiento)

| ID | Hallazgo | Fuentes | Acción requerida |
| :--- | :--- | :--- | :--- |
| **M1** | `_do_request()` y `_obtener_token()` en `geclisa_client.py` hardcodean `_CIRCUIT_REDIS_KEY`; reutilizar `_do_request` sin refactorizar **seguirá abriendo el breaker clínico**. | `egm-design` (#5), `egm-zoom-out` (#8) | Parametrizar `circuit_key` / `circuit_scope` en `_is_circuit_open`, `_set_circuit_open`, `_reset_circuit` y `_do_request` (incluyendo fallback en memoria si no hay Redis). |
| **M2** | **`frontend/src/lib/gs1Parser.ts` ya existe (575 líneas)** y su `normalizarGtin14` hace `.padStart(14, '0')` sin validar longitud ni Mod-10. | `egm-zoom-out` (#4), `egm-comprehension` (#15), `egm-style` (#7) | Marcarlo como **Modify** y detallar qué funciones existentes se extienden/deprecan. |
| **M3** | **Error factual en `sugerencia_gtin`:** el `0` sobrante de `050298670006203` → `05029867006203` está en el **medio**, no al inicio. | `egm-comprehension` (#5) | Especificar el algoritmo real (probar remover un `0` redundante en cualquier posición si el resultado tiene 14 dígitos y Mod-10 válido; no sugerir si hay ambigüedad). |
| **M4** | Heurística sin FNC1 (`\x1d`) para AI `21` + `17` puede truncar el `serie` real e inventar un vencimiento falso. | `egm-design` (#6) | Marcar `vencimiento_origen = 'INFERIDO_SIN_FNC1'` y exigir confirmación manual del operador, conservando `payload_raw`. |
| **M5** | **Riesgos en escaneo dual y bloqueo server-side:** mezcla accidental de 2 cajas; `validar_lente_blister_contra_turno()` asume no vencido si falta `(17)`; falta destino DB para `payload_raw` y confirmación manual de `VENCIMIENTO_NO_LEIDO`; falta diseño backend para alerta de "serie duplicada". | `egm-design` (#7), `egm-comprehension` (#7, #8), `egm-zoom-out` (#9), `egm-structural` (#5) | Imponer bloqueo server-side al registrar implante si `VENCIMIENTO_NO_LEIDO` o `estado_validacion != 'VALIDO'`, definir columnas/tabla destino para `payload_raw` + confirmación manual, mostrar ambas barras crudas lado a lado y especificar la consulta de serie duplicada. |
| **M6** | **`buscar_info_lio_por_gtin()`** puede caer al fallback (`alcon_catalog_service`/`modelos_lio_items`) para ítems `DESCARTADO`/`PENDIENTE_REVISION`, y **`normalizar_familias_modelos_lio()`** lee `catalogo_maestro_gtin` **sin paginación** (tope PostgREST 1.000 filas). | `egm-design` (#8) | Distinguir "no existe" vs. "existe no válido" (no caer al fallback si existe). Agregar paginación en lotes de 1.000 filas a `normalizar_familias_modelos_lio()`. |
| **M7** | **`public.system_logs.modulo` tiene un `CHECK` cerrado** (`IA_GEMINI`, `GECLISA`, `WHATSAPP`, `PRESUPUESTOS`, `PACIENTES`, `SISTEMA`, `FRONTEND`, `DATABASE`). Un módulo nuevo `'LIO'` fallará. | `egm-design` (#10) | Usar un valor existente (`'GECLISA'` / `'DATABASE'` / `'SISTEMA'`) o alterar explícitamente el `CHECK` en la migración. |
| **M8** | **Over-bundling y YAGNI:** separar hotfix `42703` (4 líneas) de la migración; eliminar columnas redundantes (`raw_hash`, `geclisa_te_nombre`, y evaluar `validado_por/at`); no diseñar barrido por prefijos antes de probar OQ1; quitar `obtener_elemento_por_codigo_tipo` sin consumidor y reusar `actualizar_item_catalogo_maestro()` en lugar de duplicar `completar-datos-clinicos`. | `egm-zoom-out` (#2, #3, #5, #6), `egm-style` (#11), `egm-inventive-catalyst` (#2) | Ejecutar Fase 0 como PR independiente; validar OQ1 antes de fijar barrido adaptativo; recortar columnas/endpoints redundantes. |
| **M9** | **Política de doble escritura a `modelos_lio_items` indefinida** y sin barrera de convergencia para retirar el fallback. | `egm-design` (#9), `egm-inventive-catalyst` (#4), `egm-style` (#8) | Congelar escrituras en `modelos_lio_items` (o replicar solo `VALIDO` + `dioptria IS NOT NULL`), loguear cada hit al fallback como `warning`, agregar flag `ALLOW_LEGACY_LIO_ITEMS_FALLBACK` y fijar ventana de 30 días sin lecturas antes del `DROP TABLE`. |
| **M10** | **Duplicación de validación GTIN** (Python `db.py` + `gs1_lio_validator.py` + TS `gs1Parser.ts`) y defaults `"Alcon"` aún vivos en `gs1_lio_validator.py:243, 289`. | `egm-zoom-out` (#7), `egm-inventive-catalyst` (#3) | Centralizar la validación autoritativa en `gs1_lio_validator.py` (o módulo puro compartido en backend), compartir vectores de prueba JSON si el frontend parsea local, y eliminar `or "Alcon"` en líneas 243 y 289. |
| **M11** | **Contradicciones de parámetros:** GTIN 8/12/13 vs. rechazo `!= 14`; timeout `20–30 s` vs. `25 s`; falta fijar entero de workers, TTL de caché Redis, tope de truncamiento, prefijos exactos, y almacenamiento de categorías `te_id` habilitadas. | `egm-style` (#2, #3, #4, #5, #6), `egm-comprehension` (#6, #9, #10), `egm-structural` (#7) | Unificar `SCAN_BUFFER_TIMEOUT_MS = 25000`, definir una sola regla de longitud GTIN, fijar workers/TTL/paginación y dónde se persiste la habilitación de `te_id`. |
| **M12** | **Desalineación estructural y de CUJs:** CUJ 1 / Mermaid / §5 nombran distinto los estados de preview; máquina de estados §6.2 omite `(10)+(17)` y salida de `COMPLETE`; tabla §2.4 mezcla `Desaparición en Geclisa` y omite columnas; `The Problem` no menciona fallos silenciosos (`G6`). | `egm-structural` (#1, #3, #4, #5), `egm-comprehension` (#11) | Usar los enums canónicos de §5 en diagrama y CUJ 1; completar diagrama §6.2; separar nota de desaparición y agregar campos faltantes en §2.4; agregar línea sobre `except: pass` en `The Problem`. |

---

## 🟢 Nits (mejoras menores y precisión)

* **N1 (Precisión técnica en `The Problem #3`):** `db.py:13752-13754` sí lanza `ValueError` si `len(gtin_14) != 14` (le falta `isdigit()` y Mod-10); quienes aceptan 15 dígitos sin error son `gs1_lio_validator.py:199` y `main.py:9255`. (`egm-design` #11)
* **N2 (RLS en `catalogo_maestro_gtin`):** `for select using (true)` en `schema.sql:872` expondrá públicamente la cola interna `PENDIENTE_REVISION`/`DESCARTADO` si no se restringe a `estado_validacion = 'VALIDO'` o `auth.role() = 'authenticated'`. (`egm-design` #13)
* **N3 (Solapamiento Fase 0/2 en `validar_gtin_14_mod10()`):** no activar rechazo estricto de `.zfill(14)` antes de que exista la columna `estado_validacion` y la UI de cola. (`egm-comprehension` #14)
* **N4 (Enriquecimiento Alcon sin familia en `modelos_lio`):** definir si crea la familia automáticamente o deja el ítem en `PENDIENTE_DATOS_CLINICOS`. (`egm-comprehension` #12)
* **N5 (Glosario y tests faltantes):** aclarar brevemente `Geclisa`, `ANMAT`, `PM`, `OMS`, `filtrar_libro` y `normalizar_distorsion_teclado_escaner()`; agregar test explícito para barrido por prefijos y para `autocomplete-por-tipo` devolviendo 400. (`egm-comprehension` #13, #17)
* **N6 (Formato y estilo):** líneas en blanco tras encabezados `###`/`####` (MD022), estandarizar `**Label:**`, alinear flechas ASCII en §6.2, especificar campos mínimos de carga manual en quirófano, y reemplazar términos imprecisos (`"confiable"`, `"sobre-ingeniería"`, `"métodos delgados"`). (`egm-structural` #6, #8, #9, #10; `egm-style` #9, #10, #12)

---

## Matriz de trazabilidad

| Tema consolidado | `zoom-out` | `inventive-catalyst` | `comprehension` | `design` | `structural` | `style` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| B1: `ON CONFLICT` vs índice parcial | #1 | #1 | #1 | #1 | — | — |
| B2: `DEFAULT 118.9` en `constante_a` | — | — | — | #2 | — | — |
| B3: Migración segura + Mod-10 `IMMUTABLE` | — | — | #16 | #3 | — | — |
| B4: RBAC en `/api/catalogo-maestro/*` | — | — | #4 | #4 | #5 | — |
| B5: `codigo_raw` vs `raw_hash` | #5 | #5 | #2 | #12 | #2 | #1 |
| B6: `VINCULAR_EXISTENTE` / contratos API | #6 | — | #3, #4 | — | — | — |
| M1: Refactor `_do_request` circuit breaker | #8 | — | — | #5 | — | — |
| M2: `gs1Parser.ts` ya existe | #4 | — | #15 | — | — | #7 |
| M3: `0` extra en el medio (`sugerencia_gtin`) | — | — | #5 | — | — | — |
| M4: Heurística AI `21`+`17` sin FNC1 | — | — | — | #6 | — | — |
| M5: Bloqueo server-side + `payload_raw` + serie dup | #9 | — | #7, #8 | #7 | #5 | — |
| M6: Fallback en `DESCARTADO` + paginación | — | — | — | #8 | — | — |
| M7: `system_logs.modulo` CHECK cerrado | — | — | — | #10 | — | — |
| M8: Over-bundling + YAGNI columnas/endpoints | #2, #3, #5, #6 | #2 | — | — | — | #11 |
| M9: Doble escritura + convergencia `modelos_lio_items` | — | #4 | — | #9 | — | #8 |
| M10: Validación GTIN duplicada + `"Alcon"` | #7 | #3 | — | — | — | — |
| M11: GTIN 8/12/13, timeout 25s, params operativos | #3 | #2 | #6, #9, #10 | — | #7 | #2–#6 |
| M12: Desalineación CUJ / Mermaid / §5 / §6.2 | — | — | #11 | — | #1, #3, #4, #5 | — |
