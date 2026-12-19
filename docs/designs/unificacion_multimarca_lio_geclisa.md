# Unificación multimarca del módulo de Lentes Intraoculares (LIO) y sincronización por categorías con Geclisa

* **Author:** malko
* **Status:** Revised (post EGM review)
* **Date:** 2026-12-19

--------------------------------------------------------------------------------

## Overview

Este documento define el diseño técnico para unificar `public.catalogo_maestro_gtin` como única fuente de verdad de códigos GTIN/SKU para todas las marcas de lentes intraoculares (Alcon, Rayner/RayOne, Hanita, Start y futuras), reemplazar el barrido fijo de palabras clave contra Geclisa por importación filtrada por categoría (`teId`), incorporar una cola de revisión manual para códigos inválidos y soportar la lectura de cajas con doble código de barras lineal GS1-128 separado.

El hotfix urgente del error PostgreSQL `42703` (`ref_fabricante` → `internacional` en 4 líneas de backend) se ejecuta como **PR independiente previo** para restaurar la sincronización sin esperar esta migración estructural. El resto se implementa por etapas (*expand-and-contract*) para mantener operativos Cálculo de LIO, Asesoramiento y Quirófano en Vivo.

### Glosario mínimo

* **Geclisa:** sistema ERP/HIS externo de la clínica que administra elementos, stock, lotes y categorías (`teId`), donde cada elemento tiene `eleId` (ID interno), `eleCod` (código/GTIN) y `eleNombre` (descripción).
* **ANMAT / PM:** organismo regulatorio argentino de productos médicos y número de registro sanitario por familia (no por dioptría).
* **OMS (pausa quirúrgica):** verificación de seguridad previa al implante en `ModalPausaQuirurgicaOms.tsx`.
* **FNC1 (`\x1d`):** separador ASCII 29 usado en GS1-128 / DataMatrix tras campos de longitud variable como `(21)` (número de serie).
* **`normalizar_distorsion_teclado_escaner()`:** función existente (`backend/app/db.py:13886`) que corrige caracteres alterados por lectores USB HID configurados con mapa de teclado US sobre SO en español (`)01=`, `)17=`, `)10=`, `)21=`).
* **`system_logs` / `log_event`:** tabla y helper existentes de auditoría cuyo campo `modulo` tiene un `CHECK` cerrado: `('IA_GEMINI', 'GECLISA', 'WHATSAPP', 'PRESUPUESTOS', 'PACIENTES', 'SISTEMA', 'FRONTEND', 'DATABASE')`.

## The Problem

Hoy el módulo de LIOs presenta cinco fallos operativos y estructurales:

1. **Sincronización caída por error de esquema (`42703`, PR hotfix previo):** `backend/app/db.py:12016, 12037` y `backend/app/main.py:9265, 9300` consultan la columna inexistente `ref_fabricante` sobre `public.catalogo_maestro_gtin` (la columna real en `database/schema.sql:827` es `internacional`). Como `/api/catalogo-maestro/sincronizar-geclisa` ejecuta `normalizar_familias_modelos_lio()`, toda sincronización falla antes de cruzar datos. Además, `normalizar_familias_modelos_lio()` lee `catalogo_maestro_gtin` sin paginación (tope por defecto de 1.000 filas en PostgREST).
2. **Acoplamiento exclusivo a Alcon:** la búsqueda contra Geclisa usa una lista fija de 38 palabras clave (`backend/app/main.py:9222-9227`), `AlconCatalogService` solo indexa `alcon_gtin_catalog.json` (3.895 SKUs), `_ALIAS_CANONICOS_LIO` solo reconoce códigos de modelo Alcon, `backend/app/db.py:13759` y `backend/app/services/gs1_lio_validator.py:243, 289` aplican `or "Alcon"` por defecto, y `gs1_lio_validator.py:342, 374` mantiene textos y listas hardcodeadas de Alcon.
3. **Tres fuentes de verdad, defaults clínicos peligrosos y validación GTIN incompleta:** conviven `alcon_gtin_catalog.json`, `catalogo_maestro_gtin` y `modelos_lio_items`. `database/schema.sql:835-836` y `backend/app/db.py:13769-13770` fijan `constante_a = 118.9` y `acd_estimado = 5.0` por defecto (contaminando lentes de otras marcas sin constante A confirmada). `database/schema.sql:846` declara un índice **no único** sobre `gtin_14` aunque `db.py:13798` usa `upsert(..., on_conflict="gtin_14")`. Mientras `db.py:13752-13754` sí rechaza longitudes distintas de 14 (pero no valida `isdigit()` ni Mod-10), `gs1_lio_validator.py:199`, `main.py:9255` y `frontend/src/lib/gs1Parser.ts:65-70` aplican relleno a 14 sin rechazar códigos de 15 dígitos (como el tipeo `050298670006203` frente al GTIN-14 real `05029867006203` de RayOne EMV `RAO200E`).
4. **Fallo de seguridad clínica con doble código GS1-128:** las cajas de Rayner RayOne EMV traen dos barras GS1-128 separadas: `(01) 05029867006203` y `(21) 05630085661 (17) 310524`. Hoy `gs1_lio_validator.py` exige `(01)` presente, ignora la pareja `serie + vencimiento` sin `lote`, y si el lector USB HID omite `\x1d` puede absorber AI `17` dentro de `serie`. Además, `validar_lente_blister_contra_turno()` (`gs1_lio_validator.py:386-402`) asume `esta_vencido = False` cuando falta `(17)`.
5. **Resiliencia y observabilidad insuficientes:** el tráfico masivo de sincronización comparte el circuit breaker global de Geclisa (`geclisa:circuit_open_until`), los errores de sincronización se silencian con `except Exception: pass` (`main.py:9394-9402`) y `logger.debug` (`db.py:13818, 13858`), y los endpoints `/api/catalogo-maestro/*` carecen de permisos RBAC granulares.

## Goals

* **G1 — Fuente única de verdad multimarca:** consolidar `public.catalogo_maestro_gtin` como la fuente primaria de lectura y escritura para SKUs/GTINs de Alcon, Rayner/RayOne, Hanita, Start y futuras marcas, manteniendo `modelos_lio` solo para parámetros clínicos de familia (marca, modelo, tipo de óptica, constante A, flag `activo`).
* **G2 — Importación por categoría real de Geclisa con control del usuario:** consultar las categorías de Geclisa, listar elementos de la categoría elegida mediante un circuit breaker aislado del tráfico clínico y mostrar un diff previo con selección manual antes de importar.
* **G3 — Revisión manual y bloqueo clínico seguro:** usar `estado_validacion` en `catalogo_maestro_gtin` (`VALIDO | PENDIENTE_REVISION | PENDIENTE_DATOS_CLINICOS | DESCARTADO`), deduplicado por `geclisa_ele_id`, eliminar los defaults `118.9`/`5.0` de `constante_a`/`acd_estimado`, e impedir seleccionar en quirófano LIOs sin `modelo_lio_id`, `dioptria` y `constante_a` confirmados.
* **G4 — Escaneo tolerante al orden con validación Mod-10 y detección de vencimiento faltante:** parsear fragmentos independientes `(01)`, `(21)+(17)` y `(10)+(17)` con validación estricta de longitud y Mod-10, exigir confirmación manual server-side ante `VENCIMIENTO_NO_LEIDO` o `INFERIDO_SIN_FNC1`, y acumular ambas barras en cualquier orden en el frontend (`SCAN_BUFFER_TIMEOUT_MS = 25000`).
* **G5 — Seguridad y auditoría:** proteger `/api/catalogo-maestro/*` con RBAC granular, eliminar `except Exception: pass` en la sincronización y registrar cada corrida y resolución manual en `system_logs` con `modulo = 'GECLISA'` o `'DATABASE'`.

## Non-Goals

* **NG1 — Hotfix `42703` en este mismo PR:** la corrección de 4 líneas (`ref_fabricante` → `internacional` en `db.py` y `main.py`, más paginación en `normalizar_familias_modelos_lio()`) se ejecuta como PR independiente inmediato antes de iniciar la Fase 1.
* **NG2 — Movimientos libres de stock en Geclisa:** quedan fuera de alcance ingresos, egresos, ajustes o transferencias libres entre depósitos. La API de Geclisa no expone esos endpoints (solo `POST/PUT /api/Elementos/tmp` vinculado a atención, `POST /api/Dispensers/solicitar-elementos-dispensador` y `PUT /api/Internado/consumos/agregar`).
* **NG3 — Integración activa con ANMAT:** diferida a una fase posterior. En esta etapa solo se persisten los campos `(01)`, `(10)`, `(17)`, `(21)` y la lectura cruda sin validación externa contra ANMAT.
* **NG4 — Eliminación inmediata de `modelos_lio_items`:** no se ejecutará `DROP TABLE` hasta registrar 30 días consecutivos con cero lecturas en el fallback.
* **NG5 — Motor extensible de plugins por fabricante:** no se justifica para 4 marcas activas que comparten el mismo esquema canónico y parser GS1.

## Open Questions

* **OQ1 `[Bloquea Fase 3]`:** confirmar en vivo contra Geclisa qué endpoint de categorías usar (`GET /api/Taxonomy/tipos-elementos` vs. `GET /api/Elementos/tipos`), si `GET /api/Elementos/autocomplete-por-tipo` acepta `search=""` y cuál es su tope máximo de filas devueltas. *(Responsable: ingeniería backend antes de iniciar Fase 3).*
* **OQ2 `[Bloquea Migración Fase 1]`:** ejecutar auditoría SQL en Supabase sobre `public.catalogo_maestro_gtin` para detectar constraints `UNIQUE` preexistentes de nombre desconocido, filas duplicadas en `gtin_14`/`geclisa_ele_id`, códigos que no cumplan Mod-10 y LIOs con `constante_a` sospechosa (`118.9` por default). *(Responsable: DBA/backend antes de correr la migración).*

## Critical User Journeys (CUJs)

### CUJ 1: Importación por categoría de lentes no-Alcon desde Geclisa

* **Given:** el usuario con permiso de escritura en catálogo abre Ajustes y existen lentes Rayner, Hanita o Start cargados bajo un `teId` en Geclisa.
* **When:** selecciona la categoría, ejecuta la vista previa (`geclisa-preview`), revisa el diff (`NUEVO_VALIDO`, `NUEVO_PENDIENTE_DATOS`, `NUEVO_CODIGO_INVALIDO`, `EXISTE_SIN_CAMBIOS`, `CAMBIO_EN_GECLISA`, `DESCARTADO_IGNORADO`) y tilda los ítems a importar.
* **Then:** los ítems con GTIN-14 válido y datos clínicos completos se guardan como `VALIDO` (`origen = 'GECLISA'`); los que no tengan `modelo_lio_id`, `dioptria` o `constante_a` quedan como `PENDIENTE_DATOS_CLINICOS` (bloqueados en quirófano); los de código inválido quedan en `PENDIENTE_REVISION` deduplicados por `geclisa_ele_id`; y la corrida se audita en `system_logs` sin afectar el circuit breaker clínico.

### CUJ 2: Resolución de código inválido en la cola de revisión manual

* **Given:** Geclisa devolvió un elemento con código de 15 dígitos (ej. `050298670006203`) o un código sin dígito verificador Mod-10 válido.
* **When:** el responsable con permiso de resolución clínica filtra `catalogo_maestro_gtin` por `estado_validacion = 'PENDIENTE_REVISION'`, revisa la sugerencia visual (`05029867006203` obtenida probando quitar un `0` redundante en cualquier posición si el resultado cumple Mod-10), corrige el GTIN-14 (`CORREGIR_GTIN`) o descarta el ítem (`DESCARTAR`).
* **Then:** el registro pasa a `PENDIENTE_DATOS_CLINICOS` (o `VALIDO` si ya tiene datos clínicos completos) o a `DESCARTADO`, registrando usuario, timestamp, valor anterior y valor final vía `log_event`. Una re-sincronización posterior **no** reabre un ítem `DESCARTADO` salvo que cambie su `codigo_raw` en Geclisa.

### CUJ 3: Escaneo de doble código de barras GS1-128 en quirófano (RayOne EMV)

* **Given:** en quirófano, el operador tiene una caja RayOne EMV `RAO200E` con barra 1 `(01) 05029867006203` y barra 2 `(21) 05630085661 (17) 310524`.
* **When:** escanea ambas barras en cualquier orden dentro de `25 s` (`SCAN_BUFFER_TIMEOUT_MS = 25000`).
* **Then:** tras la primera barra, la UI muestra `1/2 leído` indicando qué falta (GTIN o tracking). Al completar `2/2`, la UI muestra ambas lecturas crudas lado a lado y delega la validación autoritativa al backend (Mod-10, `estado_validacion = 'VALIDO'`, fecha de vencimiento, serie no duplicada). Si falta `(17)` o el vencimiento se infirió sin FNC1 (`INFERIDO_SIN_FNC1`), el backend exige confirmación manual explícita antes de registrar el implante. Un cambio de paciente/ojo o un `(01)` distinto reinicia el buffer limpiamente.

## Technical Plan (Architecture)

### 1. Arquitectura general y flujo de datos

```mermaid
flowchart LR
    G["API Geclisa<br/>/Elementos/tipos (o Taxonomy)<br/>/Elementos/autocomplete-por-tipo"] --> GC["GeclisaClient<br/>(circuit_scope='catalog_sync',<br/>max 3 workers + caché Redis)"]
    GC --> PREV["Preview / Diff<br/>NUEVO_VALIDO | NUEVO_PENDIENTE_DATOS |<br/>NUEVO_CODIGO_INVALIDO | EXISTE_SIN_CAMBIOS |<br/>CAMBIO_EN_GECLISA | DESCARTADO_IGNORADO<br/>(+ flag resultado_posiblemente_truncado)"]
    PREV -->|"usuario tilda ítems"| CM[("public.catalogo_maestro_gtin<br/>(Fuente única de verdad)")]
    AL["alcon_gtin_catalog.json<br/>(Enriquecedor opcional Alcon)"] -.->|"match GTIN"| PREV
    FAM[("public.modelos_lio<br/>(Familias clínicas)")] --- CM
    CM -->|"lectura primaria"| RES["gs1_lio_validator.py /<br/>resolver_sku_lio()"]
    LEGACY[("modelos_lio_items<br/>(Solo lectura, fallback flag)")] -.->|"hit = warning"| RES
    SCAN["Escáner USB HID<br/>(1 DataMatrix o 2x GS1-128)"] --> BUF["Acumulador en memoria UI<br/>(timeout 25 s, agnóstico al orden)"]
    BUF -->|"validación autoritativa"| RES
    RES --> TQ[("turnos_quirofano<br/>(trazabilidad implante)")]
    CM --> LOG[("system_logs<br/>modulo='GECLISA'|'DATABASE'")]
    PREV --> LOG
```

### 2. Esquema y modelo de datos (`public.catalogo_maestro_gtin` y `turnos_quirofano`)

#### 2.1. Columnas mínimas agregadas a `public.catalogo_maestro_gtin`

Se evita crear una tabla separada para la cola de revisión manual y se descartan columnas redundantes (`raw_hash` y `geclisa_te_nombre`):

* `estado_validacion varchar not null default 'VALIDO'` con check: `'VALIDO' | 'PENDIENTE_REVISION' | 'PENDIENTE_DATOS_CLINICOS' | 'DESCARTADO'`.
* `codigo_raw text`: código exacto recibido desde Geclisa antes de cualquier normalización (sirve también para decidir si un `DESCARTADO` debe reabrirse).
* `motivo_rechazo varchar`: `'LONGITUD_INVALIDA' | 'CHECK_DIGIT_INVALIDO' | 'NO_NUMERICO' | 'VACIO' | 'DUPLICADO_GTIN' | NULL`.
* `geclisa_te_id integer`: identificador de categoría/tipo (`teId`) en Geclisa. El nombre de la categoría se resuelve desde la caché Redis de tipos de Geclisa.
* `gtin_14`: pasa a **nullable** para filas en `PENDIENTE_REVISION` o `DESCARTADO` sin GTIN-14 válido.
* **`constante_a` y `acd_estimado`:** eliminar `DEFAULT 118.9` y `DEFAULT 5.0` en `public.catalogo_maestro_gtin` y en `backend/app/db.py:13769-13770` (ambas columnas aceptan `NULL`).

La auditoría de quién y cuándo resolvió cada revisión o completó datos clínicos se registra en `system_logs` vía `log_event` (evitando duplicar `validado_por` / `validado_at` en el catálogo).

#### 2.2. Regla de unicidad compatible con PostgreSQL / PostgREST (resolución B1)

En PostgreSQL, `upsert(..., on_conflict="gtin_14")` **no** puede inferir índices únicos parciales. Para evitar errores `42P10`:

* **`uq_catalogo_gtin_14` (constraint `UNIQUE` estándar, NO parcial)** sobre `gtin_14`. En PostgreSQL, múltiples filas con `gtin_14 IS NULL` no colisionan entre sí, por lo que `PENDIENTE_REVISION` y `DESCARTADO` sin GTIN válido conviven sin conflicto.
* **`uq_catalogo_geclisa_ele_id` (constraint `UNIQUE` estándar, NO parcial)** sobre `geclisa_ele_id`. Múltiples filas manuales sin `geclisa_ele_id` (`NULL`) no colisionan.
* **`uq_catalogo_lio_dioptria_torico` (índice único parcial)** sobre `(modelo_lio_id, dioptria, COALESCE(torico_valor, ''))` donde `categoria = 'LIO' AND dioptria IS NOT NULL AND activo = true AND estado_validacion = 'VALIDO'` (nunca se usa como target de `on_conflict` en PostgREST; se valida con `SELECT` previo y captura de `23505`).
* **Índice de consulta:** `(estado_validacion, categoria, activo)`.
* **Función SQL `IMMUTABLE` `fn_es_gtin14_mod10_valido(text)`:** verifica `^[0-9]{14}$` y dígito verificador Mod-10 GS1. Se usa en un `CHECK` sobre `gtin_14 IS NULL OR fn_es_gtin14_mod10_valido(gtin_14)`.
* **CHECK clínico:** `categoria <> 'LIO' OR estado_validacion <> 'VALIDO' OR (modelo_lio_id IS NOT NULL AND dioptria IS NOT NULL AND constante_a IS NOT NULL)`.

#### 2.3. Secuencia segura de migración (resolución B3)

1. Ejecutar consulta de auditoría previa (OQ2): duplicados en `gtin_14`/`geclisa_ele_id`, formatos no numéricos, Mod-10 inválidos, LIOs sin `modelo_lio_id`/`dioptria`/`constante_a`, y posibles constraints `UNIQUE` preexistentes de nombre desconocido.
2. Crear `fn_es_gtin14_mod10_valido(text)` (`IMMUTABLE`).
3. Agregar columnas nuevas (nullable o con default transitorio), quitar `DEFAULT 118.9`/`5.0` de `constante_a`/`acd_estimado`, y **reclasificar** las filas heredadas inválidas o incompletas a `PENDIENTE_REVISION` o `PENDIENTE_DATOS_CLINICOS` antes de validar restricciones.
4. Agregar constraints con `ADD CONSTRAINT ... NOT VALID`, limpiar residuos si aparecen y ejecutar `VALIDATE CONSTRAINT`.
5. Crear índices únicos usando `CREATE UNIQUE INDEX CONCURRENTLY` (fuera de bloque `BEGIN/COMMIT`).
6. Revisar RLS de `catalogo_maestro_gtin` (`database/schema.sql:872`): restringir lectura pública `select using (true)` a `estado_validacion = 'VALIDO'` (o exigir `auth.role() = 'authenticated'`), confirmando que el backend opera con `SUPABASE_SERVICE_ROLE_KEY`.

#### 2.4. Persistencia de trazabilidad GS1 en `turnos_quirofano` (sin ANMAT activo)

Para no perder evidencia histórica del escaneo en quirófano ni la confirmación manual de vencimiento, se añaden columnas aditivas nullable en `public.turnos_quirofano`:

* `lio_scan_payload_raw text`: concatenación cruda de las lecturas escaneadas (`barra1 || '\n' || barra2`).
* `lio_scan_vencimiento_origen varchar`: `'GS1_DIRECTO' | 'INFERIDO_SIN_FNC1' | 'CONFIRMADO_MANUAL' | NULL`.
* `lio_scan_confirmado_por uuid` / `lio_scan_confirmado_at timestamptz`: auditoría cuando el operador confirma manualmente un `VENCIMIENTO_NO_LEIDO` o `INFERIDO_SIN_FNC1`.

La detección de **serie duplicada** consulta `turnos_quirofano` filtrando el mismo `gtin_14` (o `lente_tipo`) y `nro_serie` registrado en un turno distinto con estado activo/operado.

#### 2.5. Precedencia de campos (Geclisa vs. CRM)

| Grupo de campos | Dueño / Precedencia | Regla en re-sincronización |
| :--- | :--- | :--- |
| `geclisa_ele_id`, `codigo_raw`, `geclisa_te_id` | **Geclisa** | Se actualizan siempre. Si `codigo_raw` cambia en un ítem `DESCARTADO`, vuelve a `PENDIENTE_REVISION`. Cambios solo de `eleNombre` o `geclisa_te_id` **no** reabren `DESCARTADO` (solo se reportan como informativos en preview). |
| `marca`, `familia_nombre`, `modelo_lio_id`, `tipo_optica`, `dioptria`, `es_torico`, `torico_valor`, `constante_a`, `acd_estimado`, `gtin_14` (una vez validado), `internacional`, `origen`, `activo` | **CRM** | Nunca se sobrescriben ni se borran por una re-sincronización desde Geclisa. |
| `estado_validacion`, `motivo_rechazo` | **CRM** | Solo pasan a `PENDIENTE_REVISION` si cambia `codigo_raw` hacia un valor inválido. |

* **Nota sobre desaparición en Geclisa:** si un ítem deja de aparecer en Geclisa, **no** se borra ni desactiva en el CRM; se informa en el resumen de la corrida.

### 3. Estrategia de unificación (*Expand-and-Contract* sobre `modelos_lio_items`)

1. **Backfill idempotente:** copiar filas de `modelos_lio_items` ausentes en `catalogo_maestro_gtin`. Si un ítem coincide en `alcon_gtin_catalog.json` pero su familia no existe aún en `modelos_lio`, se deja `modelo_lio_id = NULL` y `estado_validacion = 'PENDIENTE_DATOS_CLINICOS'` (no se crean familias silenciosamente).
2. **Congelamiento de escrituras en `modelos_lio_items`:** a partir del corte de Fase 2, los endpoints de importación y edición escriben únicamente en `catalogo_maestro_gtin` (evitando divergencia por doble escritura). Si un rollback temporal requiere volver atrás, el backfill inverso queda documentado.
3. **Prioridad de lectura invertida y barrera de convergencia:** `resolver_sku_lio()`, `validar_gtin_unico()`, `get_modelos_lio()` y `buscar_info_lio_por_gtin()` leen primero `catalogo_maestro_gtin` **sin caer al fallback** si la fila existe en estado `DESCARTADO`, `PENDIENTE_REVISION` o `PENDIENTE_DATOS_CLINICOS` (en ese caso devuelven el bloqueo explícito). Solo se cae al fallback `modelos_lio_items` si no existe fila en `catalogo_maestro_gtin` y `ALLOW_LEGACY_LIO_ITEMS_FALLBACK=true`. Cada hit al fallback registra un `log_event` de nivel `warning`.
4. **Criterio de retiro de `modelos_lio_items`:** 30 días consecutivos con cero hits registrados en el fallback antes de ejecutar `DROP TABLE` en una fase posterior.
5. **Limpieza de acoplamiento Alcon:** `AlconCatalogService` queda solo como enriquecedor opcional por coincidencia exacta de GTIN-14. Se eliminan `or "Alcon"` en `db.py:13759` y `gs1_lio_validator.py:243, 289`, el mensaje `"en la base Alcon"` (`gs1_lio_validator.py:342`) y la lista fija `["clareon", "panoptix", "vivity", "sn60wf"]` (`gs1_lio_validator.py:374`).

### 4. Integración con Geclisa y aislamiento del circuit breaker

#### 4.1. Refactorización de `circuit_scope` en `GeclisaClient`

`_do_request()` y `_obtener_token()` en `backend/app/services/geclisa_client.py` hoy usan `_CIRCUIT_REDIS_KEY = "geclisa:circuit_open_until"` hardcodeado. Se agrega un parámetro opcional `circuit_scope: str = "default"` a `_is_circuit_open`, `_set_circuit_open`, `_reset_circuit` y `_do_request`:

* `circuit_scope = "default"` → `geclisa:circuit_open_until` (tráfico clínico existente).
* `circuit_scope = "catalog_sync"` → `geclisa:catalog_sync_circuit_open_until` (con atributo de estado en memoria separado cuando `REDIS_URL` no está configurado).

#### 4.2. Métodos HTTP de catálogo en `GeclisaClient`

* `listar_tipos_elementos(solo_vigentes: bool = True)` → consume el endpoint único que resulte elegido tras OQ1 (`GET /api/Elementos/tipos` o `GET /api/Taxonomy/tipos-elementos`), con caché Redis `TTL = 600 s`.
* `buscar_elementos_por_tipo(te_id: int, search: str = "")` → `GET /api/Elementos/autocomplete-por-tipo` con `circuit_scope = "catalog_sync"` y concurrencia máxima de `3` workers.
* No se agrega `obtener_elemento_por_codigo_tipo` hasta que exista un caso de uso concreto que lo consuma.
* El diseño del barrido adaptativo por prefijos queda condicionado al resultado de **OQ1**: si `search=""` devuelve el universo completo de la categoría, no se construye barrido por prefijos.

#### 4.3. Persistencia de categorías `te_id` habilitadas en CRM

Se guarda la lista de `te_id` habilitados en `public.configuracion_quirofano` (columna JSONB o array de enteros existente de configuración global del módulo, o clave simple `geclisa_te_ids_habilitados`), evitando una tabla nueva de mapeo de categorías.

### 5. Contratos de API y autorización (RBAC)

Todos los endpoints validan JWT vía `AuthSecurityMiddleware` y aplican `Depends(require_any_module_permission(...))`:

| Endpoint | Permiso requerido | Request / Response resumido | Códigos de error |
| :--- | :--- | :--- | :--- |
| `GET /api/geclisa/elementos/tipos` | `ajustes:read` | Devuelve `[{ te_id, nombre, habilitado_en_crm }]` desde caché Redis (`TTL = 600 s`). | `503` si circuit breaker de catálogo abierto. |
| `POST /api/catalogo-maestro/geclisa-preview` | `ajustes:read` | Request: `{ te_id, search?, page=1, page_size=50 }`. No escribe en BD. Response: `{ items, total, page, page_size, resultado_posiblemente_truncado }`. Cada item incluye `clasificacion` (`NUEVO_VALIDO \| NUEVO_PENDIENTE_DATOS \| NUEVO_CODIGO_INVALIDO \| EXISTE_SIN_CAMBIOS \| CAMBIO_EN_GECLISA \| DESCARTADO_IGNORADO`) y `sugerencia_gtin` (algoritmo: probar quitar un `0` redundante en **cualquier posición** de un código de 15 dígitos; devolver solo si hay **exactamente una** coincidencia de 14 dígitos con Mod-10 válido). | `400` si `te_id` inválido; `503` si Geclisa no disponible. |
| `POST /api/catalogo-maestro/geclisa-importar` | `ajustes:write` | Request: `{ te_id, items: [{ ele_id, ele_cod, ele_nombre, modelo_lio_id?, dioptria?, es_torico?, torico_valor?, constante_a? }] }`. Response por ítem: `{ importados, actualizados, en_revision, pendiente_datos, errores: [{ ele_id, codigo, mensaje }] }`. | `403` sin permiso; `409` ante conflicto `gtin_14` o `geclisa_ele_id`. |
| `POST /api/catalogo-maestro/{item_id}/resolver-revision` | `ajustes:write` | Request: `{ accion: 'CORREGIR_GTIN' \| 'DESCARTAR' \| 'REABRIR', gtin_14?, nota? }`. `CORREGIR_GTIN` exige GTIN-14 Mod-10 válido; `REABRIR` exige `estado_validacion = 'DESCARTADO'` y devuelve a `PENDIENTE_REVISION`. (No se incluye `VINCULAR_EXISTENTE` hasta definir un CUJ de fusión transaccional). | `404` item inexistente; `409` GTIN duplicado; `422` Mod-10 inválido o transición ilegal. |
| `PUT /api/catalogo-maestro/{item_id}` *(existente)* | `ajustes:write` | Se reutiliza `actualizar_item_catalogo_maestro()` para completar datos clínicos. Promueve automáticamente `PENDIENTE_DATOS_CLINICOS → VALIDO` cuando `modelo_lio_id`, `dioptria` y `constante_a` quedan no nulos y `gtin_14` es válido. | `409` duplicado; `422` datos clínicos incompletos si intenta forzar `VALIDO`. |
| Registro de implante en quirófano *(existente)* | `quirofano:write` | Agrega validación server-side obligatoria: rechaza con `422` si `estado_validacion != 'VALIDO'`, lente vencido, serie duplicada, o `estado_vencimiento IN ('VENCIMIENTO_NO_LEIDO', 'INFERIDO_SIN_FNC1')` sin `confirmacion_manual_vencimiento: true` + `fecha_vencimiento_confirmada`. | `409` serie duplicada; `422` vencimiento/estado inválido. |

### 6. Validación GS1 y escaneo dual en quirófano

#### 6.1. Fuente única de validación en backend (`backend/app/services/gs1_lio_validator.py`)

* Regla única de longitud GTIN: se aceptan únicamente **14 dígitos numéricos (`isdigit()`) con Mod-10 GS1 válido**. Si llega un código de 12 o 13 dígitos desde un código de barra común 1D, se evalúa el zero-padding izquierdo a 14 únicamente si el Mod-10 resultante es válido (y se muestra como sugerencia en revisión manual, nunca silencioso en quirófano). Cualquier longitud `>= 15` (ej. `050298670006203`) se rechaza con `motivo_rechazo = 'LONGITUD_INVALIDA'`.
* `validar_gtin_14_mod10()` vive como helper puro en `gs1_lio_validator.py` (sin imports circulares con `db.py`) y es reutilizado por `db.py` y `main.py`.
* `parse_gs1_string()` reutiliza `normalizar_distorsion_teclado_escaner()` y acepta fragmentos independientes: solo `(01)`, `(21)+(17)`, `(10)+(17)` o DataMatrix completo.
* Si AI `21` no tiene `\x1d` y los últimos 8 caracteres coinciden con `17\d{6}` formando una fecha `YYMMDD` válida, se extrae `vencimiento` con `vencimiento_origen = 'INFERIDO_SIN_FNC1'` (exige confirmación visual/manual en UI y backend para no truncar un `serie` real silenciosamente).
* Si un implante termina sin fecha `(17)`, `validar_lente_blister_contra_turno()` retorna `estado_vencimiento = 'VENCIMIENTO_NO_LEIDO'` (bloqueante hasta confirmación manual).

#### 6.2. Acumulador temporal en memoria (`frontend/src/lib/gs1Parser.ts`)

`frontend/src/lib/gs1Parser.ts` **ya existe (575 líneas)** y provee `normalizarDistorsionTecladoEscaner` y `parseGs1Code`. Se extiende con un acumulador en memoria sin tabla de sesiones (`SCAN_BUFFER_TIMEOUT_MS = 25000`). La validación autoritativa de Mod-10, serie duplicada y estado de catálogo la ejecuta el backend:

```text
IDLE
  ├─ escanea (01)                   ──► HAS_GTIN      ["1/2 leído — falta serie/lote y vencimiento"]
  ├─ escanea (21)+(17) o (10)+(17)  ──► HAS_TRACKING  ["1/2 leído — falta código GTIN"]
  └─ escanea DataMatrix completo    ──► COMPLETE      [validar en backend]

HAS_GTIN
  ├─ escanea mismo (01)             ──► HAS_GTIN      [aviso neutro: "GTIN ya capturado"]
  ├─ escanea otro (01)              ──► HAS_GTIN      [reiniciar buffer con nuevo GTIN]
  └─ escanea (21)+(17) o (10)+(17)  ──► COMPLETE      [validar en backend]

HAS_TRACKING
  ├─ escanea (01)                   ──► COMPLETE      [validar en backend]
  └─ escanea otro (21/10/17)        ──► HAS_TRACKING  [reemplazar tracking + aviso]

COMPLETE
  ├─ confirmar implante OK          ──► IDLE
  └─ error bloqueante / reiniciar   ──► IDLE          [mostrar motivo o pedir confirmación manual]

Cualquier estado parcial:
  ├─ cambio de paciente/ojo         ──► IDLE
  ├─ timeout 25 s                   ──► IDLE          [aviso: "Lectura parcial expirada"]
  └─ botón "Reiniciar"              ──► IDLE
```

* En `COMPLETE`, la UI muestra ambas cadenas crudas lado a lado para que el operador verifique visualmente que pertenecen a la misma caja antes de confirmar.
* Carga manual auditable ante barra dañada: exige `gtin_14` (o selección de LIO `VALIDO`), `lote` o `serie`, `fecha_vencimiento` y `motivo`, registrando evento en `system_logs`.

### 7. Observabilidad y auditoría

* Se eliminan los `except Exception: pass` (`backend/app/main.py:9394-9402`) y `logger.debug` silenciosos (`backend/app/db.py:13818, 13858`).
* Todos los eventos usan valores permitidos por el `CHECK` de `public.system_logs.modulo`: `'GECLISA'` (corridas de preview/importación y circuit breaker de catálogo), `'DATABASE'` (hits al fallback `modelos_lio_items`, resoluciones de revisión y promociones clínicas) y `'SISTEMA'` (escaneos GS1 fallidos o expirados en quirófano).

## Alternatives Considered

### Alternative A: Eliminación inmediata (`DROP TABLE`) de `modelos_lio_items`

* **Pros:** elimina en un solo paso la tabla redundante.
* **Cons:** afecta 8+ puntos activos en `db.py`, `main.py` y `gs1_lio_validator.py`, con riesgo de regresión en quirófano y cálculo de LIO.
* **Reason for Rejection:** Rejected by author: se adopta *expand-and-contract* congelando escrituras en `modelos_lio_items` y retirándola tras 30 días consecutivos con cero lecturas en el fallback.

### Alternative B: Tabla separada para la cola de revisión manual

* **Pros:** aísla físicamente los ítems inválidos del catálogo maestro.
* **Cons:** añade complejidad de mantenimiento, sincronización de estados y riesgo de divergencia para un volumen de cientos a pocos miles de SKUs.
* **Reason for Rejection:** Rejected by author: agregar `estado_validacion`, `codigo_raw`, `motivo_rechazo` y `geclisa_te_id` en `catalogo_maestro_gtin` resuelve la cola como un filtro directo.

### Alternative C: Índice único parcial sobre `gtin_14` manteniendo `upsert(..., on_conflict="gtin_14")`

* **Pros:** restringe unicidad solo a estados activos.
* **Cons:** incompatible con PostgREST/Supabase (`ON CONFLICT (gtin_14)` sin predicado `WHERE` falla con `42P10`).
* **Reason for Rejection:** Rejected by author: se usa `UNIQUE` estándar no parcial sobre `gtin_14` y `geclisa_ele_id` (en PostgreSQL los `NULL` no colisionan entre sí).

### Alternative D: Mantener el barrido hardcodeado de 38 palabras clave

* **Pros:** no requiere métodos nuevos en `GeclisaClient`.
* **Cons:** omite sistemáticamente marcas fuera de Alcon (Rayner, Hanita, Start) y no aprovecha las categorías reales de Geclisa.
* **Reason for Rejection:** Rejected by author: no escala a operación multimarca.

### Alternative E: Auto-corregir códigos de 15 dígitos o inferir dioptrías desde texto libre

* **Pros:** reduce ítems en revisión manual.
* **Cons:** puede asociar una dioptría o SKU incorrecto a un dispositivo implantable.
* **Reason for Rejection:** Rejected by author: solo se muestra sugerencia visual cuando quitar un `0` redundante produce una única coincidencia Mod-10 válida, y se bloquea en `PENDIENTE_DATOS_CLINICOS` cualquier LIO sin datos confirmados.

### Alternative F: Integrar validación automática con ANMAT en esta fase

* **Pros:** podría complementar la consulta de registros sanitarios.
* **Cons:** ANMAT opera a nivel de registro sanitario (PM) y no expone API estable por dioptría ni constante A.
* **Reason for Rejection:** Rejected by author: diferida a una fase posterior.

## Non-Functional Requirements

* **Seguridad clínica:** ningún LIO con `estado_validacion != 'VALIDO'`, vencido, con serie duplicada o con `VENCIMIENTO_NO_LEIDO` / `INFERIDO_SIN_FNC1` sin confirmar puede registrarse como implante (validado en backend, no solo UI).
* **Disponibilidad clínica:** `circuit_scope = "catalog_sync"` con máximo `3` workers protege `geclisa:circuit_open_until` para no interrumpir pacientes, turnos ni recetas.
* **Compatibilidad y rollback:** migraciones solo aditivas (sin `DROP TABLE` ni `DROP COLUMN`), flag `ALLOW_LEGACY_LIO_ITEMS_FALLBACK` reversible y lectura de `catalogo_maestro_gtin` compatible con `SUPABASE_SERVICE_ROLE_KEY`.
* **Auditoría:** cada corrida de importación, resolución manual y hit al fallback se registra en `system_logs` con un valor válido de `modulo`.

--------------------------------------------------------------------------------

## Detailed Implementation Plan

Ejecución ordenada en 4 fases (el hotfix `42703` + paginación de `normalizar_familias_modelos_lio()` se entrega en un **PR previo independiente**).

### Target Files to Create/Modify

#### 1. `supabase/migrations/20261219_unificacion_catalogo_maestro_multimarca.sql` (Create — Fase 1)

* **Type / Scope:** migración SQL aditiva e idempotente (PostgreSQL / Supabase).
* **Proposed Changes:**
  * Ejecutar primero consulta de auditoría documentada para OQ2 (duplicados, Mod-10 inválidos, LIOs con `constante_a = 118.9` o nulos, y `UNIQUE` preexistentes).
  * Crear función SQL `IMMUTABLE` `fn_es_gtin14_mod10_valido(text)`.
  * Agregar columnas: `estado_validacion`, `codigo_raw`, `motivo_rechazo`, `geclisa_te_id` en `public.catalogo_maestro_gtin`. Permitir `gtin_14 NULL` y eliminar `DEFAULT 118.9` / `5.0` en `constante_a` / `acd_estimado`.
  * Reclasificar filas heredadas inválidas/incompletas antes de activar constraints (`ADD CONSTRAINT ... NOT VALID` → `VALIDATE CONSTRAINT`).
  * Crear constraints `UNIQUE` no parciales `uq_catalogo_gtin_14` y `uq_catalogo_geclisa_ele_id`, índice único parcial `uq_catalogo_lio_dioptria_torico`, e índice `(estado_validacion, categoria, activo)` con `CONCURRENTLY`.
  * Ajustar política RLS de `catalogo_maestro_gtin` para no exponer `PENDIENTE_REVISION`/`DESCARTADO` públicamente.
  * Agregar columnas aditivas de trazabilidad en `public.turnos_quirofano`: `lio_scan_payload_raw`, `lio_scan_vencimiento_origen`, `lio_scan_confirmado_por`, `lio_scan_confirmado_at`.
  * Incluir backfill idempotente desde `modelos_lio_items` hacia `catalogo_maestro_gtin` (sin borrar filas de `modelos_lio_items`).

#### 2. `database/schema.sql` (Modify — Fase 1)

* **Type / Scope:** esquema de referencia canónico.
* **Proposed Changes:** reflejar las nuevas columnas, `fn_es_gtin14_mod10_valido`, eliminación de `DEFAULT 118.9`/`5.0`, constraints `UNIQUE`, política RLS de `catalogo_maestro_gtin` y columnas de escaneo en `turnos_quirofano`.

#### 3. `backend/app/services/gs1_lio_validator.py` (Modify — Fases 2 y 4)

* **Type / Scope:** fuente única de validación GS1 y Mod-10 en backend.
* **Proposed Changes:**
  * Agregar helper puro `validar_gtin_14_mod10(codigo_raw)` y generador `sugerir_gtin_14_por_cero_redundante(codigo_raw)` (prueba quitar un `0` en cualquier posición y sugiere solo si hay una única coincidencia Mod-10 válida).
  * Reescribir `parse_gs1_string()` para aceptar fragmentos `(01)`, `(21)+(17)`, `(10)+(17)` y DataMatrix completo reutilizando `normalizar_distorsion_teclado_escaner()`. Marcar `vencimiento_origen = 'INFERIDO_SIN_FNC1'` si se extrae AI `17` sin `\x1d`.
  * En `buscar_info_lio_por_gtin()`: consultar primero `catalogo_maestro_gtin` y **no caer al fallback** si la fila existe en estado distinto de `VALIDO`. Usar `modelos_lio_items` solo si `ALLOW_LEGACY_LIO_ITEMS_FALLBACK=true` (logueando `warning` en `system_logs` con `modulo='DATABASE'`).
  * En `validar_lente_blister_contra_turno()`: retornar `VENCIMIENTO_NO_LEIDO` si falta `(17)` y verificar serie duplicada contra `turnos_quirofano`.
  * Eliminar `or "Alcon"` (líneas 243 y 289), `"en la base Alcon"` (línea 342) y la lista fija de modelos Alcon (línea 374).

#### 4. `backend/app/db.py` (Modify — Fases 2 y 3)

* **Type / Scope:** capa de acceso a datos Python / Supabase.
* **Proposed Changes:**
  * Reutilizar `validar_gtin_14_mod10()` desde `gs1_lio_validator.py` (sin duplicar lógica) y eliminar los defaults `"Alcon"`, `118.9` y `5.0` en `crear_item_catalogo_maestro()`.
  * Invertir prioridad de lectura en `resolver_sku_lio()`, `validar_gtin_unico()` y `get_modelos_lio()`, y congelar escrituras hacia `modelos_lio_items`.
  * Extender `get_catalogo_maestro()` para filtrar por `estado_validacion`, `geclisa_te_id` y `marca`.
  * Extender `actualizar_item_catalogo_maestro()` para promover automáticamente `PENDIENTE_DATOS_CLINICOS → VALIDO` al completar `modelo_lio_id`, `dioptria` y `constante_a`.
  * Agregar `resolver_revision_catalogo_maestro()` (`CORREGIR_GTIN | DESCARTAR | REABRIR`) e `importar_items_geclisa_catalogo_maestro()`, ambas con auditoría vía `log_event` (`modulo='DATABASE'` / `'GECLISA'`).
  * Eliminar los `logger.debug` silenciosos (líneas 13818 y 13858).

#### 5. `backend/app/services/geclisa_client.py` (Modify — Fase 3)

* **Type / Scope:** cliente HTTP / Redis hacia Geclisa API.
* **Proposed Changes:**
  * Parametrizar `circuit_scope: str = "default"` en `_is_circuit_open`, `_set_circuit_open`, `_reset_circuit` y `_do_request` (con clave Redis `geclisa:catalog_sync_circuit_open_until` y estado en memoria separado para `catalog_sync`).
  * Agregar `listar_tipos_elementos(solo_vigentes=True)` (`TTL = 600 s`) y `buscar_elementos_por_tipo(te_id, search="")` con `circuit_scope="catalog_sync"` y máximo `3` workers.

#### 6. `backend/app/main.py` (Modify — Fases 3 y 4)

* **Type / Scope:** endpoints FastAPI y autorización RBAC.
* **Proposed Changes:**
  * Agregar `Depends(require_any_module_permission(...))` en todos los endpoints de `/api/catalogo-maestro/*` y `/api/geclisa/elementos/tipos`.
  * Agregar `GET /api/geclisa/elementos/tipos`, `POST /api/catalogo-maestro/geclisa-preview` (paginado), `POST /api/catalogo-maestro/geclisa-importar` y `POST /api/catalogo-maestro/{item_id}/resolver-revision`.
  * En el endpoint de registro de implante en quirófano, imponer bloqueo server-side para `estado_validacion != 'VALIDO'`, serie duplicada, vencido y `VENCIMIENTO_NO_LEIDO` / `INFERIDO_SIN_FNC1` sin confirmación manual explícita; persistir `lio_scan_payload_raw`, `lio_scan_vencimiento_origen`, `lio_scan_confirmado_por` y `lio_scan_confirmado_at`.
  * Eliminar los `except Exception: pass` (líneas 9394–9402) y registrar resultados con `log_event` (`modulo='GECLISA'`).

#### 7. `frontend/src/components/settings/AlconCatalogModal.tsx` (Modify — Fase 3)

* **Type / Scope:** UI Next.js / React — Administración de Catálogo Maestro.
* **Proposed Changes:**
  * Incorporar selector de categorías de Geclisa, botón de vista previa paginada con checkboxes y badges usando los enums canónicos de §5 (`NUEVO_VALIDO`, `NUEVO_PENDIENTE_DATOS`, `NUEVO_CODIGO_INVALIDO`, `EXISTE_SIN_CAMBIOS`, `CAMBIO_EN_GECLISA`, `DESCARTADO_IGNORADO` y flag `resultado_posiblemente_truncado`).
  * Agregar pestaña/filtro de **Cola de Revisión Manual** (`PENDIENTE_REVISION`) con sugerencia visual y acciones (`Corregir GTIN`, `Descartar`, `Reabrir`), y filtro de **Pendientes de datos clínicos** (`PENDIENTE_DATOS_CLINICOS`) usando el `PUT /api/catalogo-maestro/{item_id}` existente.
  * Actualizar textos que mencionen exclusivamente "Alcon" para reflejar el soporte multimarca.

#### 8. `frontend/src/lib/gs1Parser.ts` (Modify — Fase 4)

* **Type / Scope:** utilidad TypeScript existente (575 líneas).
* **Proposed Changes:**
  * Endurecer `normalizarGtin14` (líneas 65–70) para no rellenar ciegamente códigos `>= 15` dígitos ni ocultar fallos de longitud.
  * Agregar acumulador en memoria (`IDLE -> HAS_GTIN | HAS_TRACKING -> COMPLETE`) con `SCAN_BUFFER_TIMEOUT_MS = 25000`, tolerante al orden, ignorando re-escaneo idéntico y reiniciando ante cambio de paciente/ojo o nuevo `(01)`. Reutilizar `normalizarDistorsionTecladoEscaner` existente.

#### 9. `frontend/src/components/quirofano/modal/ModalPausaQuirurgicaOms.tsx` (Modify — Fase 4)

* **Type / Scope:** componente Next.js / React — Verificación OMS en quirófano.
* **Proposed Changes:**
  * Integrar el acumulador de `gs1Parser.ts` enviando la lectura al backend para validación autoritativa.
  * Mostrar `1/2 leído`, `2/2 completo` con ambas barras crudas lado a lado, alerta bloqueante ante vencido / serie duplicada / `VENCIMIENTO_NO_LEIDO` / `INFERIDO_SIN_FNC1`, y formulario de carga manual auditable (campos obligatorios: `gtin_14`/LIO válido, `lote` o `serie`, `fecha_vencimiento`, `motivo`).

#### 10. `backend/tests/test_lio_multimarca_geclisa_gs1.py` (Create — Fases 1–4)

* **Type / Scope:** suite `pytest`.
* **Proposed Changes:**
  * Tests de `validar_gtin_14_mod10()` y `sugerir_gtin_14_por_cero_redundante()`: `05029867006203` válido (Mod-10 = `3`), `050298670006203` rechazado (`LONGITUD_INVALIDA`, sugerencia `05029867006203`).
  * Tests de `parse_gs1_string()`: barra 1 `(01)05029867006203`, barra 2 `(21)05630085661(17)310524`, barra 2 sin `\x1d` (`INFERIDO_SIN_FNC1`), `(10)+(17)` y `VENCIMIENTO_NO_LEIDO`.
  * Tests de `buscar_info_lio_por_gtin()` (no cae al fallback si el GTIN existe como `DESCARTADO`), RBAC en `/api/catalogo-maestro/*`, precedencia Geclisa vs. CRM (cambio solo de `eleNombre` no reabre `DESCARTADO`), promoción automática `PENDIENTE_DATOS_CLINICOS → VALIDO`, y bloqueo server-side de serie duplicada / `VENCIMIENTO_NO_LEIDO`.
  * Test de aislamiento de `circuit_scope="catalog_sync"` (timeout de catálogo no abre `geclisa:circuit_open_until`).

#### 11. `backend/tests/test_categorias_nomenclador_geclisa_lio.py` (Modify — Fase 2)

* **Type / Scope:** suite `pytest` existente.
* **Proposed Changes:** ajustar mocks a la prioridad de lectura `catalogo_maestro_gtin` primero y `modelos_lio_items` como fallback logueado controlado por `ALLOW_LEGACY_LIO_ITEMS_FALLBACK`.

### Verification Plan

* **Precondiciones bloqueantes:** cerrar **OQ2** (auditoría SQL en Supabase) antes de Fase 1 y **OQ1** (prueba contractual en vivo de `autocomplete-por-tipo` y endpoints de tipos) antes de Fase 3.
* **Unit Tests (Backend):** `pytest backend/tests/test_lio_multimarca_geclisa_gs1.py backend/tests/test_categorias_nomenclador_geclisa_lio.py`.
* **Compilation/Build (Frontend):** `npm run build` dentro de `frontend/` sin errores TypeScript ni de bundle.
* **Verificación manual en clínica:**
  1. Preview por categoría en Geclisa mostrando Rayner/Hanita/Start sin abrir el circuit breaker clínico.
  2. Importar lote mixto (válido, sin `constante_a`, código 15 dígitos `050298670006203`) y comprobar los estados `VALIDO`, `PENDIENTE_DATOS_CLINICOS` (bloqueado en quirófano) y `PENDIENTE_REVISION`.
  3. Corregir `050298670006203` → `05029867006203` y confirmar auditoría en `system_logs` (`modulo = 'DATABASE'`).
  4. Escanear caja real RayOne EMV (`RAO200E`) en ambos órdenes (1→2 y 2→1), probar timeout de 25 s, cambio de paciente a mitad de lectura y verificación server-side de `VENCIMIENTO_NO_LEIDO` y serie duplicada.

--------------------------------------------------------------------------------

<!-- Provenance: Revised after EGM Goldfish Review. -->

*Drafted & revised with EGM*
