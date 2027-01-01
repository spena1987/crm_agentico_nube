# Búsqueda Clínica Unificada por N° HC, DNI y Apellido en `/historias-clinicas`

*   **Author:** malko
*   **Status:** Proposed
*   **Date:** 2026-12-26

--------------------------------------------------------------------------------

## Overview

Este diseño redefine el buscador del módulo `/historias-clinicas` (`frontend/src/app/historias-clinicas/page.tsx`) y su endpoint unificado `GET /api/pacientes/buscar-clinico` para que los médicos localicen pacientes usando los identificadores reales del consultorio: **N° de Historia Clínica (`nro_hc`, búsqueda exacta y parcial)**, **DNI** y **Apellido/Nombre**.

El buscador elimina `geclisa_ficha_id` (`Ficha #`) como criterio de búsqueda y como dato visible en pantalla (conservándolo únicamente como clave técnica interna), consulta siempre tanto Supabase (CRM) como Geclisa en vivo al presionar **Enter** o el botón **Buscar**, y evita sobrecarga mediante consultas paginadas/acotadas, caché de corto plazo, aislamiento de circuit breaker y carga diferida de obra social recién al importar al paciente.

## The Problem

En el consultorio oftalmológico los profesionales trabajan con el **Número de Historia Clínica (`nro_hc` / `ficHistoriac` en Geclisa)**, el **DNI** o el **Apellido**, no con el ID interno de ficha (`geclisa_ficha_id`). Sin embargo, el buscador actual de `/historias-clinicas` presenta cuatro fallas operativas concretas:

1. **Busca por `geclisa_ficha_id` e ignora `nro_hc`:** Aunque 1.481 de 1.597 pacientes en Supabase ya tienen `nro_hc` cargado, ni `buscar_paciente_clinico` ni el fallback del frontend consultan esa columna. Al ingresar un número de HC, el sistema intenta buscarlo como DNI o como `fichaId` en Geclisa. Como `fichaId` (ej. `242646`, `392351`) y `nro_hc` (ej. `421256`, `551244`) comparten el mismo rango numérico de 6 dígitos, esto devuelve pacientes equivocados o cero resultados.
2. **Bloquea búsquedas parciales y consultas en vivo cuando hay matches locales:** Hoy el backend solo consulta Geclisa si Supabase devuelve `0` resultados y si el término tiene al menos `5` dígitos. Esto impide encontrar pacientes solo-Geclisa por apellido (si ya existe otro paciente con el mismo apellido en CRM) y bloquea historias clínicas de 1 a 4 dígitos.
3. **Genera carga innecesaria y riesgo de caída transversal:** El backend ejecuta hasta 6 consultas secuenciales con `select("*")` en Supabase, el frontend dispara un fallback legacy completo (Supabase + `buscar-por-ficha`) cada vez que el backend responde `[]`, y las consultas a Geclisa comparten el circuit breaker global (`default`), por lo que un timeout de búsqueda puede bloquear operaciones críticas como evoluciones HCE o prescripciones.
4. **Expone identificadores internos en la UI:** Tanto las tarjetas de resultados como "Pacientes Recientes" muestran `Ficha #...` en lugar de `HC #...`, generando confusión en consultorio.

## Goals

*   Permitir buscar pacientes en `/historias-clinicas` exclusivamente por **`nro_hc` (exacto y parcial)**, **DNI** y **Apellido/Nombre**, eliminando `geclisa_ficha_id` como criterio de búsqueda y como etiqueta visible.
*   Consultar **siempre** tanto Supabase (CRM) como Geclisa en vivo al confirmar búsqueda con **Enter** o botón **Buscar**, devolviendo un listado fusionado, deduplicado y acotado a un máximo de 20 resultados.
*   Aplicar regla de entrada de **más de 3 caracteres (`>= 4`)** para búsquedas parciales y por apellido/nombre, permitiendo 1 a 3 dígitos únicamente para coincidencia exacta de `nro_hc`.
*   Proteger la infraestructura (backend, Supabase y Geclisa) eliminando llamadas N+1 de cobertura en el listado, consolidando consultas en Supabase con índice en `nro_hc`, usando caché TTL corto y aislando fallos de Geclisa en un `circuit_scope` dedicado con degradación elegante.
*   Garantizar que al importar un paciente solo-Geclisa desde `/historias-clinicas`, se enriquezca su obra social, plan y datos completos justo antes de guardarlo y abrir su historia clínica.
*   Mostrar únicamente `HC #...` en placeholders, tarjetas de resultados y pacientes recientes dentro de `/historias-clinicas`.

## Non-Goals

*   No modificar buscadores ni modales de otros módulos (Óptica Vortix, ChatInbox, Quirófano, Presupuestos, Mis Pacientes).
*   No eliminar ni cambiar el contrato de los endpoints existentes `/api/geclisa/pacientes/buscar-por-ficha` ni `/api/geclisa/pacientes/buscar-por-dni`.
*   No implementar búsqueda automática por cada tecla (`onChange` / autocomplete).
*   No construir un sincronizador masivo ni espejo completo del padrón de pacientes de Geclisa en Supabase.
*   No modificar la lógica interna de `ModalHistoriaClinica` más allá de recibir el paciente ya importado y enriquecido.

## Open Questions

*   Ninguna pregunta abierta bloqueante. La estrategia de endpoint en Geclisa quedó resuelta por el autor en **Technical Plan** (Opción 1: `GET /api/Pacientes/Patient` paginado + `GET /api/Pacientes?nroHc=` exacto).

## Critical User Journeys (CUJs)

### CUJ 1: Búsqueda parcial o exacta por N° de Historia Clínica (`nro_hc`)

*   **Given**: Un médico está en `/historias-clinicas` y el paciente Peña (`nro_hc = "421256"`, `geclisa_ficha_id = 242646`) existe en CRM o solo en Geclisa.
*   **When**: El médico escribe `4212` (parcial `>= 4` dígitos) o `421256` (exacto) y presiona Enter.
*   **Then**: El sistema consulta CRM y Geclisa en paralelo sin buscar por `geclisa_ficha_id`, muestra la tarjeta del paciente con la etiqueta `HC #421256` (sin mostrar `Ficha #242646`), y prioriza coincidencias exactas de `nro_hc` al inicio del listado.

### CUJ 2: Búsqueda por Apellido/Nombre en vivo (CRM + Geclisa)

*   **Given**: Un médico está en `/historias-clinicas` y busca un apellido común (ej. `GONZALEZ` o `PEÑA JUAN`) donde algunos pacientes ya están en CRM y otros existen únicamente en Geclisa.
*   **When**: El médico escribe al menos 4 caracteres y presiona Enter.
*   **Then**: El sistema normaliza el término (sin comas), consulta CRM y Geclisa en paralelo con paginación acotada, fusiona y deduplica resultados (priorizando CRM cuando el paciente existe en ambos), limita el listado a 20 tarjetas e indica si existen más coincidencias en Geclisa.

### CUJ 3: Importación y enriquecimiento diferido de un paciente solo-Geclisa

*   **Given**: Un resultado proviene únicamente de Geclisa (`origen = "geclisa"`) y en la tarjeta de búsqueda muestra `"Cobertura disponible al importar"` en lugar de `"Particular / Sin Cobertura"`.
*   **When**: El médico hace clic en **"Importar y Abrir Historia Clínica"**.
*   **Then**: El backend consulta una sola vez `obtener_ficha_completa(ficha_id)` en Geclisa para obtener obra social, plan, afiliado y domicilio, guarda/actualiza el paciente en Supabase, actualiza la tarjeta a estado CRM y abre `ModalHistoriaClinica` con los datos completos.

### CUJ 4: Degradación elegante ante lentitud o caída de Geclisa

*   **Given**: Geclisa tarda más de 4–5 segundos, rechaza por mamparo lleno o tiene su circuit breaker de búsqueda (`patient_search`) abierto.
*   **When**: El médico ejecuta una búsqueda en `/historias-clinicas`.
*   **Then**: El endpoint responde HTTP 200 con los resultados encontrados en Supabase (CRM) y un indicador `geclisa_status` degradado; la UI muestra los resultados del CRM junto a un aviso discreto de que Geclisa no respondió, sin afectar el circuit breaker global de HCE ni prescripciones.

### CUJ 5: Validación de longitud mínima y HC corta exacta

*   **Given**: El médico escribe un término corto en el buscador.
*   **When**: Ingresa menos de 4 caracteres alfabéticos (ej. `PE` o `GON`) y presiona Enter, o ingresa 1 a 3 dígitos (ej. `421`).
*   **Then**: Para texto alfabético `< 4` caracteres, la UI solicita ingresar al menos 4 caracteres sin golpear Geclisa ni Supabase. Para 1 a 3 dígitos, el sistema ejecuta únicamente búsqueda exacta de `nro_hc` (sin parcial) para cubrir historias clínicas históricas cortas sin sobrecargar la búsqueda.

## Technical Plan (Architecture)

### 1. Flujo de datos

```text
[/historias-clinicas (page.tsx)]
  Enter / botón Buscar (sin typeahead, AbortController ante nueva búsqueda)
       │
       ▼
  GET /api/pacientes/buscar-clinico?q={termino}
       │
       ▼
  [busqueda_clinica_service.py]
    1. Normaliza q (trim, elimina comas en consultas de texto, extrae dígitos)
    2. Valida longitud:
       - Texto con < 4 chars -> HTTP 200 vacío con mensaje de validación
       - Numérico 1..3 dígitos -> modo "hc_exacta"
       - >= 4 chars -> modo "completo"
    3. Consulta en paralelo (ThreadPoolExecutor(max_workers=2)):
       ├── Supabase (CRM): 1 consulta consolidada con proyección explícita
       │     (nro_hc exacto/prefijo, dni exacto/variantes, nombre multi-token)
       └── Geclisa (con caché TTL 45 s en Redis/memoria, circuit_scope="patient_search",
                    use_bulkhead=True, max_attempts=1, timeout=4.5 s):
             • Si numérico (1..3 o >= 4): GET /api/Pacientes?nroHc={q}&PageIndex=1&PageSize=5 (~50 ms)
             • Si >= 4 chars (texto o numérico): GET /api/Pacientes/Patient?searchString={q_norm}&PageIndex=1&PageSize=15
    4. Deduplica (geclisa_ficha_id -> dni normalizado -> nro_hc normalizado; prioriza CRM)
    5. Ordena: exacto nro_hc -> exacto dni -> prefijo nro_hc -> CRM -> Geclisa
    6. Recorta a tope de 20 resultados y adjunta geclisa_status / total_geclisa / hay_mas_geclisa
       │
       ▼
  (Solo al hacer clic en "Importar y Abrir Historia Clínica")
  POST /api/geclisa/pacientes/importar
    -> Si falta obra_social y viene ficha_id: llama 1 vez a obtener_ficha_completa(ficha_id)
    -> Persiste en Supabase y devuelve paciente completo para abrir ModalHistoriaClinica
```

### 2. Arquitectura por componente

1. **Nuevo servicio `backend/app/services/busqueda_clinica_service.py`:**
   - Extrae la lógica de orquestación fuera del monolito `backend/app/main.py` (11.742 líneas).
   - Implementa normalización (`normalizar_termino_busqueda`: `trim`, quitar comas para evitar el bug empírico de `PEÑA, JUAN` en Geclisa, colapsar espacios múltiples), clasificación de modo (`hc_exacta`, `completo`, `muy_corto`), ejecución paralela CRM + Geclisa, caché de corto TTL (45 s) por clave normalizada en Redis (con fallback a diccionario TTL en memoria si Redis no está disponible), deduplicación en cascada y ranking determinístico.
   - Usa proyección explícita de columnas en Supabase: `id, nombre, dni, telefono, telefono_fijo, email, obra_social, plan_cobertura, nro_afiliado, nro_hc, geclisa_ficha_id, fecha_nacimiento, sexo, direccion, medico_cabecera, medico_cabecera_nombre, created_at` (reemplaza `select("*")`).
   - En consultas de nombre con múltiples palabras (ej. `PEÑA JUAN`), aplica un filtro `.ilike("nombre", "%token%")` por cada token (en lugar de buscar la cadena literal `"%PEÑA JUAN%"`, que falla con `"PEÑA, JUAN"`).

2. **Extensiones en `backend/app/services/geclisa_client.py`:**
   - Agrega `buscar_paciente_por_nro_hc_exacto(nro_hc: str) -> dict` usando `GET /api/Pacientes?nroHc={val}&PageIndex=1&PageSize=5`.
   - Agrega `buscar_pacientes_paginado(query: str, page_size: int = 15) -> dict` usando `GET /api/Pacientes/Patient?searchString={q_sin_comas}&PageIndex=1&PageSize={page_size}`.
   - Ambos métodos invocan `_do_request` con:
     - `circuit_scope="patient_search"` (aislado del circuit breaker `default` que protege HCE, prescripciones y agenda).
     - `use_bulkhead=True` (respeta el mamparo de 3 slots por worker).
     - `max_attempts=1` y `timeout=4.5` (sin reintentos que multipliquen carga en búsquedas interactivas).
   - No se modifica ni elimina ningún método existente (`buscar_paciente_por_dni`, `buscar_paciente_por_ficha`, `obtener_ficha_completa`).
   - **No** se utiliza `POST /api/Ficha/ficha-por-paciente` en el buscador para evitar respuestas sin paginar.
   - *Trade-off aceptado por el autor (Opción 1):* En prefijos numéricos de 4 dígitos donde muchos DNIs contienen esa subcadena (ej. `5512` devolviendo 499 items en `Patient`), una HC que comience con `5512` podría no entrar en la página 1 si no coincide exactamente. Para mitigar esto, el frontend muestra `hay_mas_geclisa` con la indicación de agregar un dígito más o buscar por apellido.

3. **Contrato de respuesta `GET /api/pacientes/buscar-clinico`:**
   - `query`: string recibido.
   - `modo`: `"hc_exacta" | "completo" | "muy_corto"`.
   - `total`: cantidad de elementos retornados (máx. 20).
   - `total_geclisa`: valor `totalItems` reportado por `GET /api/Pacientes/Patient` (o `null` si degradado/no ejecutado).
   - `hay_mas_geclisa`: booleano (`total_geclisa > len(items_geclisa_recibidos)`).
   - `geclisa_status`: `"ok" | "degraded" | "timeout" | "bulkhead_full" | "circuit_open" | "skipped"`.
   - `geclisa_warning`: string opcional para el banner discreto en UI.
   - `from_cache`: booleano.
   - `resultados`: lista de hasta 20 pacientes normalizados; los items `origen: "geclisa"` incluyen `obra_social: null`, `requiere_enriquecimiento: true` y su `geclisa_ficha_id` interno para importación.

4. **Enriquecimiento JIT en `POST /api/geclisa/pacientes/importar` (`backend/app/main.py`):**
   - Si el payload incluye `ficha_id`/`geclisa_ficha_id` válido (`es_ficha_geclisa_valida`) y **falta cobertura** (`not payload.get("obra_social")`) o viene `enriquecer_desde_geclisa: true`, el endpoint llama una única vez a `geclisa_client.obtener_ficha_completa(int(ficha_id))` y fusiona sus campos (sin pisar campos ya presentes si el cliente envió datos más nuevos).
   - Si `obtener_ficha_completa` falla (timeout/red), el endpoint registra warning y persiste igualmente los datos recibidos del listado para no bloquear la apertura de la historia clínica.

5. **Índice en Supabase (`supabase/migrations/`):**
   - Nueva migración idempotente creando `CREATE INDEX IF NOT EXISTS idx_pacientes_nro_hc_pattern ON public.pacientes (nro_hc text_pattern_ops);` y, dado que `pg_trgm` ya está habilitado en `20261211_pacientes_trgm_search.sql`, evaluar/sumar `idx_pacientes_nro_hc_trgm` si se soporta búsqueda por subcadena sobre `nro_hc`. Con `text_pattern_ops` quedan cubiertos match exacto y prefijo `nro_hc%`.

6. **Frontend `/historias-clinicas` (`frontend/src/app/historias-clinicas/page.tsx`):**
   - Elimina el fallback legacy que volvía a consultar Supabase por `geclisa_ficha_id`/`telefono` y llamaba a `/api/geclisa/pacientes/buscar-por-ficha` cuando `/api/pacientes/buscar-clinico` devolvía `[]`.
   - Elimina el fallback directo a Supabase en `handleImportarAndOpen` para pacientes solo-Geclisa (la importación siempre pasa por `POST /api/geclisa/pacientes/importar` para garantizar enriquecimiento JIT).
   - Agrega `AbortController` y contador de secuencia para descartar respuestas fuera de orden.
   - Valida en cliente que términos alfabéticos `< 4` caracteres muestren aviso inline sin disparar request HTTP.
   - Reemplaza toda etiqueta `Ficha #...` por `HC #...` (header, placeholder, empty state, tarjetas de resultados y pacientes recientes; si un paciente no tiene `nro_hc`, muestra `Sin HC`).
   - En tarjetas `origen === 'geclisa'` sin `obra_social`, renderiza `"Cobertura disponible al importar"` en lugar de `"Particular / Sin Cobertura"`.
   - Muestra banner discreto cuando `geclisa_status` no sea `"ok"` ni `"skipped"`, y nota `"Mostrando primeros resultados de Geclisa (N totales); agregue más dígitos o apellido para acotar"` cuando `hay_mas_geclisa === true`.

## Alternatives Considered

### Alternative A: `GET /api/Pacientes/nrohc/{nroHc}`, `GET /api/Pacientes/fullname` y `GET /api/Pacientes?apellido=...`

*   **Pros**: Endpoints nominalmente específicos en la especificación Swagger de Geclisa.
*   **Cons**: No funcionan en el servidor real de Geclisa.
*   **Reason for Rejection**: Descartada por evidencia empírica: `GET /api/Pacientes/nrohc/{nroHc}` y `GET /api/Pacientes/fullname` devuelven **HTTP 500** (`The method or operation is not implemented`), y `GET /api/Pacientes?apellido=...` devuelve **HTTP 400**.

### Alternative B: `POST /api/Ficha/ficha-por-paciente` para búsquedas parciales de `nro_hc` (`>= 4` dígitos) y/o apellidos

*   **Pros**: Responde en ~130–175 ms en casos acotados y filtra por prefijo exacto de `nroHc` sin mezclar DNIs (resuelve `5512` → `551244`).
*   **Cons**: **No está paginado en Geclisa.** Para `apellido="GONZALEZ"` devolvió **3.991 filas en 937 ms** en una única respuesta JSON; un prefijo denso o inesperado puede disparar payloads masivos, consumo de memoria y timeouts en backend y Geclisa.
*   **Reason for Rejection**: Rejected by author: se priorizó paginación estricta del lado de Geclisa (`GET /api/Pacientes/Patient` con `PageSize=15` + `GET /api/Pacientes?nroHc=` exacto) para acotar payload y proteger la estabilidad del backend y de Geclisa.

### Alternative C: `POST /api/Ficha/ficha-por-paciente` recién desde `>= 5` dígitos + `Patient` para 4 dígitos

*   **Pros**: Acota el tamaño de respuesta de `ficha-por-paciente` a típicamente `<= 10` filas cuando el prefijo tiene 5 o más dígitos.
*   **Cons**: Suma una tercera rama de lógica en backend y mantiene el mismo comportamiento de `Patient` para 4 dígitos.
*   **Reason for Rejection**: Rejected by author: se prefirió la simplicidad y el contrato paginado uniforme de la Opción 1.

### Alternative D: Solo `GET /api/Pacientes/Patient` sin consulta paralela exacta de `nroHc`

*   **Pros**: Una única llamada HTTP a Geclisa por búsqueda en todos los casos.
*   **Cons**: `Patient?searchString` busca por subcadena transversal en `nroHc`, `nroDoc` y `apellido`. Una historia clínica corta exacta (ej. `4212`) puede quedar desplazada fuera de la página 1 por decenas de registros que contienen esa subcadena.
*   **Reason for Rejection**: Descartada porque el costo de `GET /api/Pacientes?nroHc={val}&PageIndex=1&PageSize=5` es ~50 ms y garantiza recall de 100% en coincidencia exacta de `nro_hc`.

### Alternative E: Enriquecer obra social/plan de todos los resultados de Geclisa durante la búsqueda

*   **Pros**: La tarjeta de búsqueda mostraría obra social y plan desde el primer momento.
*   **Cons**: Requiere 1–2 llamadas HTTP adicionales por cada paciente (`obtener_cobertura_paciente`), es decir hasta 15–30 requests extra a Geclisa por búsqueda, saturando el mamparo de 3 slots y elevando la latencia a varios segundos.
*   **Reason for Rejection**: Rejected by author: se eligió carga diferida (enriquecimiento JIT al hacer clic en "Importar y Abrir Historia Clínica").

### Alternative F: Mantener `geclisa_ficha_id` como criterio secundario en el buscador

*   **Pros**: Compatibilidad con usuarios internos que conozcan el ID de ficha.
*   **Cons**: `geclisa_ficha_id` y `nro_hc` comparten el mismo rango numérico de 4–6 dígitos, generando colisiones y abriendo historias clínicas de pacientes distintos al ingresado.
*   **Reason for Rejection**: Rejected by author: en el consultorio solo se trabaja con `nro_hc`, DNI y Apellido.

--------------------------------------------------------------------------------

## Non-Functional Requirements

*   **Performance & Latency:**
    *   Supabase: 1 consulta consolidada con proyección explícita de columnas e índice `idx_pacientes_nro_hc_pattern` (`text_pattern_ops`).
    *   Geclisa: consultas paginadas acotadas (`PageSize=15` para `Patient`, `PageSize=5` para `nroHc` exacto), timeout `4.5 s`, `max_attempts=1`, `use_bulkhead=True`, caché TTL `45 s` (Redis con fallback en memoria).
    *   Objetivo de latencia percibida: `< 1.5 s` en búsquedas en frío (apellido/texto) y `< 150 ms` en cache hit o `hc_exacta`.
*   **Fault Isolation & Availability:**
    *   `circuit_scope="patient_search"` dedicado en `GeclisaClient` para que un timeout o error en búsqueda de pacientes nunca abra el circuit breaker `default` de HCE, agenda o prescripciones.
    *   Degradación elegante: si Geclisa falla, el endpoint responde HTTP 200 con los resultados del CRM y `geclisa_status` descriptivo.
*   **Security & Privacy:**
    *   Se mantiene la autenticación/autorización actual de `GET /api/pacientes/buscar-clinico` y `POST /api/geclisa/pacientes/importar`.
    *   En caché Redis/memoria solo se almacenan respuestas por término normalizado durante 45 s; no se registran listas completas de pacientes en logs de texto plano.
*   **Rollout & Rollback:**
    *   Migración SQL idempotente (`CREATE INDEX IF NOT EXISTS`).
    *   Los endpoints legacy `/api/geclisa/pacientes/buscar-por-ficha` y `/api/geclisa/pacientes/buscar-por-dni` permanecen intactos para otros módulos; rollback se logra revirtiendo el despliegue de `busqueda_clinica_service.py` / `page.tsx`.

--------------------------------------------------------------------------------

## Detailed Implementation Plan

### Target Files to Create/Modify

#### 1. `supabase/migrations/20261226_pacientes_nro_hc_index.sql` (Create)

*   **Type / Scope**: SQL Migration (idempotente).
*   **Proposed Changes**:
    *   Crear índice B-tree con `text_pattern_ops` sobre `public.pacientes (nro_hc)` (`idx_pacientes_nro_hc_pattern`) para acelerar coincidencias exactas y de prefijo (`nro_hc%`).
    *   Crear índice GIN trigram sobre `public.pacientes (nro_hc gin_trgm_ops)` (`idx_pacientes_nro_hc_trgm`) reutilizando `pg_trgm` ya habilitado en `supabase/migrations/20261211_pacientes_trgm_search.sql`, cubriendo coincidencias por subcadena en el CRM.
*   **Rationale**: Hoy no existe ningún índice sobre `nro_hc`; sin él, cada búsqueda parcial por HC haría un scan secuencial sobre `pacientes`.

#### 2. `backend/app/services/geclisa_client.py` (Modify)

*   **Type / Scope**: Python Service (cliente HTTP de Geclisa).
*   **Proposed Changes**:
    *   Agregar constante de clave Redis `_PATIENT_SEARCH_CIRCUIT_REDIS_KEY = "geclisa:patient_search_circuit_open_until"` y atributo `self._patient_search_circuit_open_until = 0.0` en `GeclisaClient.__init__`.
    *   Extender `GeclisaClient._circuit_keys(circuit_scope)` para soportar `"patient_search"` aislado de `"default"` y `"catalog_sync"`.
    *   Agregar `buscar_paciente_por_nro_hc_exacto(self, nro_hc: str) -> dict`:
        *   Consulta `GET /api/Pacientes` con `params={"nroHc": nro_hc_limpio, "PageIndex": 1, "PageSize": 5}`, `circuit_scope="patient_search"`, `use_bulkhead=True`, `max_attempts=1`, `timeout=4.5`.
        *   Retorna estructura normalizada: `{status, items, total_items, error}` donde cada item incluye `geclisa_ficha_id`, `dni`, `nro_hc`, `nombre`, `sexo`, `fecha_nacimiento`, `telefono=None`, `email=None`, `obra_social=None`, `requiere_enriquecimiento=True`.
    *   Agregar `buscar_pacientes_paginado(self, query: str, page_size: int = 15) -> dict`:
        *   Sanitiza `query` (elimina comas, colapsa espacios).
        *   Consulta `GET /api/Pacientes/Patient` con `params={"searchString": query_sanitizada, "PageIndex": 1, "PageSize": page_size}`, `circuit_scope="patient_search"`, `use_bulkhead=True`, `max_attempts=1`, `timeout=4.5`.
        *   Retorna `{status, items, total_items, has_more, error}` mapeando `data` y `totalItems` sin llamar a `obtener_ficha_completa` ni `obtener_cobertura_paciente`.
        *   Mapea excepciones a `status`: `GeclisaBulkheadFull` → `"bulkhead_full"`, `ReadTimeout`/`Timeout` → `"timeout"`, mensaje de circuit breaker abierto → `"circuit_open"`, otros errores → `"degraded"`.
*   **Rationale**: Aísla fallos de búsqueda interactiva del resto de los módulos clínicos, garantiza paginación estricta y evita llamadas N+1.

#### 3. `backend/app/services/busqueda_clinica_service.py` (Create)

*   **Type / Scope**: Python Service (orquestación de búsqueda unificada).
*   **Proposed Changes**:
    *   Definir constantes: `MIN_PARTIAL_CHARS = 4`, `MAX_RESULTS = 20`, `GECLISA_PAGE_SIZE = 15`, `CACHE_TTL_SECONDS = 45`, y proyección explícita `CRM_PATIENT_COLUMNS`.
    *   `normalizar_termino(q: str) -> dict`: retorna `{raw, normalized_text, digits, is_digits_only, tokens, modo}` donde `modo` es `"muy_corto"`, `"hc_exacta"` (1–3 dígitos) o `"completo"` (`>= 4` chars).
    *   `_buscar_en_crm(supabase_client, term_info) -> list[dict]`:
        *   En `"hc_exacta"`: `.eq("nro_hc", digits)`.
        *   En `"completo"` numérico: `.or_(f"nro_hc.eq.{digits},nro_hc.ilike.{digits}%,dni.eq.{digits},dni.eq.{sin_ceros},dni.ilike.{digits}%")` en una sola consulta con proyección explícita y `.limit(25)`.
        *   En `"completo"` texto/mixto: encadena `.ilike("nombre", f"%{token}%")` por cada token (máx. 4 tokens) con proyección explícita y `.limit(25)`.
        *   **Nunca** filtra por `geclisa_ficha_id`.
    *   `_buscar_en_geclisa_con_cache(geclisa_client, term_info) -> dict`:
        *   Verifica caché TTL `45 s` en Redis (`get_geclisa_redis_client()`, clave `busqueda_clinica:v1:{modo}:{clave_norm}`) con fallback a diccionario thread-safe en memoria.
        *   En `"hc_exacta"`: ejecuta solo `buscar_paciente_por_nro_hc_exacto`.
        *   En `"completo"` numérico: ejecuta en paralelo `buscar_paciente_por_nro_hc_exacto` y `buscar_pacientes_paginado`.
        *   En `"completo"` texto: ejecuta solo `buscar_pacientes_paginado`.
        *   Solo cachea respuestas con `geclisa_status == "ok"` (no cachea errores/timeouts).
    *   `_deduplicar_y_rankear(crm_items, geclisa_items, term_info) -> list[dict]`:
        *   Clave de deduplicación en cascada: `geclisa_ficha_id` → `dni` normalizado (sin ceros a la izquierda) → `nro_hc` normalizado (sin ceros a la izquierda). Si hay colisión, conserva el registro CRM (y rellena `nro_hc` en memoria si al registro CRM le faltaba).
        *   Prioridad de ordenamiento: `(0)` match exacto `nro_hc`, `(1)` match exacto `dni`, `(2)` prefijo `nro_hc`, `(3)` origen CRM, `(4)` origen Geclisa; desempate por `nombre` ascendente.
        *   Recorta a `MAX_RESULTS` (20).
    *   `buscar_pacientes_clinico(q: str, supabase_client, geclisa_client) -> dict`:
        *   Orquesta CRM y Geclisa en paralelo con `ThreadPoolExecutor(max_workers=2)`.
        *   Retorna el contrato completo: `{query, modo, total, total_geclisa, hay_mas_geclisa, geclisa_status, geclisa_warning, from_cache, resultados}`.
*   **Rationale**: Desacopla la lógica del monolito `main.py`, habilita pruebas unitarias puras sin HTTP real y garantiza paralelismo CRM + Geclisa.

#### 4. `backend/app/main.py` (Modify)

*   **Type / Scope**: FastAPI Route Handlers.
*   **Proposed Changes**:
    *   En `GET /api/pacientes/buscar-clinico`: delegar completamente a `busqueda_clinica_service.buscar_pacientes_clinico(q, supabase, geclisa_client)`. Mantener la dependencia actual de autenticación (`get_optional_user`).
    *   En `POST /api/geclisa/pacientes/importar`: antes de llamar a `crear_o_actualizar_paciente_geclisa(payload)`, detectar si viene `ficha_id`/`geclisa_ficha_id` válido (`es_ficha_geclisa_valida`) **y** (`payload.get("enriquecer_desde_geclisa")` o `not payload.get("obra_social")`). En ese caso, invocar una sola vez `geclisa_client.obtener_ficha_completa(int(ficha_id))` y fusionar los campos faltantes (sin pisar campos explícitos no vacíos del payload). Si la llamada falla, loguear warning y continuar con el payload original para no bloquear la apertura de la HC.
*   **Rationale**: Conecta el nuevo servicio de búsqueda y resuelve la brecha de enriquecimiento diferido al importar desde `/historias-clinicas`.

#### 5. `frontend/src/app/historias-clinicas/page.tsx` (Modify)

*   **Type / Scope**: Next.js Client Component (módulo `/historias-clinicas`).
*   **Proposed Changes**:
    *   Extender estado de búsqueda con `geclisaStatus`, `geclisaWarning`, `hayMasGeclisa`, `totalGeclisa`, y `AbortController` + ref de secuencia (`searchSeqRef`) para cancelar requests anteriores si el médico ejecuta una nueva búsqueda.
    *   En `ejecutarBusqueda`:
        *   Validar en cliente que consultas alfabéticas/mixtas con `< 4` caracteres muestren mensaje inline (`"Ingrese al menos 4 caracteres para buscar por apellido, nombre o HC parcial."`) sin disparar requests.
        *   Consumir únicamente `GET /api/pacientes/buscar-clinico?q=...` y **eliminar** el bloque fallback legacy que consultaba Supabase directo por `geclisa_ficha_id`/`telefono` y llamaba a `/api/geclisa/pacientes/buscar-por-ficha` o `/buscar-por-dni`.
    *   En `handleImportarAndOpen`:
        *   Enviar `enriquecer_desde_geclisa: true` en el body de `POST /api/geclisa/pacientes/importar`.
        *   **Eliminar** el fallback directo a Supabase para importaciones de Geclisa (si el backend falla, mostrar error claro y botón de reintento, evitando guardar fichas vacías sin obra social).
    *   UI y textos:
        *   Reemplazar toda referencia visible a `Ficha Geclisa` / `Ficha #...` en header, placeholder, empty state, tarjetas de resultados y pacientes recientes por `N° de Historia Clínica` / `HC #...` (o `Sin HC` si `nro_hc` está vacío).
        *   Sanear `localStorage` (`hce_recent_patients`) de forma defensiva para seguir abriendo pacientes recientes aunque les falte `nro_hc`.
        *   En tarjetas `origen === 'geclisa'` sin `obra_social`, mostrar `"Cobertura disponible al importar"` en lugar de `"Particular / Sin Cobertura"`.
        *   Agregar banner discreto cuando `geclisaStatus` esté en `["degraded", "timeout", "bulkhead_full", "circuit_open"]`.
        *   Mostrar nota informativa cuando `hayMasGeclisa === true` indicando el total reportado por Geclisa y sugiriendo agregar más dígitos o apellido.
    *   En el auto-flujo `?dni=...`: conservar la búsqueda y auto-importación enriquecida al coincidir exactamente por DNI.
*   **Rationale**: Garantiza una sola ruta limpia al backend, elimina el identificador interno `Ficha #` de toda la vista y comunica honestamente el estado de cobertura y de Geclisa.

#### 6. `backend/tests/test_busqueda_clinica_service.py` (Create)

*   **Type / Scope**: Pytest Unit Test Suite.
*   **Proposed Changes**:
    *   Cubrir: normalización de comas (`"PEÑA, JUAN"` → `"PEÑA JUAN"`), modo `"muy_corto"` (`"PE"`, `"GON"`), modo `"hc_exacta"` (1–3 dígitos sin llamar a `Patient`), modo `"completo"` numérico (`4212` llamando a ambos en paralelo), deduplicación por `geclisa_ficha_id`/`dni`/`nro_hc` priorizando CRM, ranking exacto antes que parcial y CRM antes que Geclisa, tope de 20 resultados, caché hit TTL 45 s (y no-cacheo de errores), degradación ante `GeclisaBulkheadFull` / `timeout` / `circuit_open`, aislamiento del circuit breaker `"patient_search"` respecto a `"default"`, y enriquecimiento JIT en `POST /api/geclisa/pacientes/importar` (tanto éxito como fallo tolerante).
*   **Rationale**: Asegura cobertura sobre todas las reglas de negocio y caminos de degradación sin depender de la red en CI.

### Verification Plan

*   **Unit Tests (Backend):** `backend/venv/Scripts/pytest backend/tests/test_busqueda_clinica_service.py -v` (y correr los tests existentes de Geclisa que no requieran red: `test_geclisa_agenda.py`, `test_hce_grace_and_geclisa.py` si son offline).
*   **Build / Typecheck (Frontend):** `cd frontend && npm run build` (o `npx tsc --noEmit` si se valida rápido antes del build).
*   **Verificación manual / smoke test en vivo:**
    *   Buscar `"4212"` y `"421256"` en `/historias-clinicas` y confirmar que aparece `HC #421256` (Peña) primero, sin ninguna etiqueta `Ficha #`.
    *   Buscar `"PEÑA, JUAN"` y `"GONZALEZ"` y confirmar que combina CRM + Geclisa deduplicados con tope de 20 y aviso `hay_mas_geclisa` en `GONZALEZ`.
    *   Buscar un término de 2–3 letras (`"GON"`) y confirmar bloqueo inline sin llamadas HTTP.
    *   Importar un paciente solo-Geclisa y confirmar que la tarjeta muestra `"Cobertura disponible al importar"` antes del clic y que tras importar guarda `obra_social` y `plan_cobertura` en Supabase.

--------------------------------------------------------------------------------

*Drafted with EGM*
