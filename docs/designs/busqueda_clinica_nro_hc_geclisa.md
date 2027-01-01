# Búsqueda Clínica Unificada por N° HC, DNI y Apellido en `/historias-clinicas`

* **Author:** malko
* **Date:** 2026-12-26

## Overview

Reemplazar el criterio de búsqueda por `geclisa_ficha_id` (`Ficha #`) en `/historias-clinicas` y en `GET /api/pacientes/buscar-clinico` para operar únicamente con los tres identificadores que se usan en consultorio: **N° de Historia Clínica (`nro_hc`, coincidencia exacta y parcial)**, **DNI** y **Apellido/Nombre**.

Al confirmar con **Enter** o el botón **Buscar** (sin autocomplete por tecla), el backend consultará **siempre y en paralelo** a Supabase (CRM) y a Geclisa en vivo, fusionará y deduplicará los resultados con un tope acotado (20 tarjetas), y mostrará únicamente `HC #...` en toda la UI de `/historias-clinicas` (manteniendo `geclisa_ficha_id` solo como clave técnica interna). Para evitar llamadas N+1 contra Geclisa, los resultados solo-Geclisa no consultarán cobertura (`obra_social`/`plan_cobertura`) en el listado; el enriquecimiento se ejecutará recién al hacer clic en **"Importar y Abrir Historia Clínica"**.

## Analysis

### Hallazgos críticos en el código actual

1. **Fallback legacy destructivo en frontend (`frontend/src/app/historias-clinicas/page.tsx`, L294-409):** El `return` temprano solo ocurre si `dataClinico.resultados.length > 0`. Cuando `/api/pacientes/buscar-clinico` devuelve HTTP 200 con `[]`, el frontend ejecuta igualmente el fallback legacy: vuelve a consultar Supabase por `geclisa_ficha_id`/`telefono` y dispara `/api/geclisa/pacientes/buscar-por-dni` y `/api/geclisa/pacientes/buscar-por-ficha`. Esto duplica carga ante cada búsqueda vacía y reintroduce `ficha_id` por la puerta trasera.
2. **Brecha en el enriquecimiento diferido (`backend/app/main.py` L3255-3274 y `backend/app/db.py` L237-308):** `POST /api/geclisa/pacientes/importar` guarda directamente el `payload` recibido sin llamar a `geclisa_client.obtener_ficha_completa(ficha_id)`. Si se omite el enriquecimiento en la búsqueda, los pacientes importados quedarán en Supabase con `obra_social`, `plan_cobertura`, `nro_afiliado` y `direccion` vacíos (y el fallback directo a Supabase en `handleImportarAndOpen` haría lo mismo).
3. **Etiqueta engañosa de cobertura en tarjetas solo-Geclisa (`page.tsx` L753-759):** Hoy la tarjeta renderiza `{paciente.obra_social || 'Particular / Sin Cobertura'}`. Si un resultado solo-Geclisa llega con `obra_social: null` por carga diferida, la UI informará erróneamente *"Particular / Sin Cobertura"*.
4. **Sobrecarga en Supabase y ejecución secuencial (`backend/app/main.py` L3608-3770):** `buscar_paciente_clinico` ejecuta hasta 6 consultas secuenciales con `select("*")` (sin consultar nunca `nro_hc`) y es síncrono, sin paralelizar CRM con Geclisa. Además, `ilike("nombre", "%GONZALEZ JUAN%")` falla cuando el nombre está guardado con coma (`"GONZALEZ, JUAN"`).
5. **Contaminación del circuit breaker global (`backend/app/services/geclisa_client.py` L28-31, L195-290):** `_do_request` abre el circuit breaker global (`circuit_scope="default"`) por 15 s ante `ReadTimeout` o error de red. Un timeout en una búsqueda interactiva bloquearía operaciones clínicas críticas (HCE, prescripciones, agenda) en todo el sistema. Hoy `buscar_paciente_clinico` tampoco usa `use_bulkhead=True`.

### Contradicciones inventivas y trade-offs

| Contradicción | Tensión técnica | Resolución propuesta |
| :--- | :--- | :--- |
| **Velocidad vs. Payload acotado vs. Precisión en HC corta** | `POST /api/Ficha/ficha-por-paciente` responde en 130–175 ms en casos acotados pero **no pagina** (`GONZALEZ` devuelve 3.991 filas en 937 ms; prefijos de 1–2 dígitos pueden saturar memoria/red). `GET /api/Pacientes/Patient?searchString=...&PageIndex=1&PageSize=15` es **paginado y seguro**, pero tarda 470–1.310 ms y busca por subcadena (una HC corta exacta como `4212` puede quedar fuera de página 1). | Usar `GET /api/Pacientes/Patient` paginado (`PageSize=15`) como motor base seguro, y **solo para consultas numéricas** lanzar en paralelo (o condicional si el exacto no vino en página 1) `GET /api/Pacientes?nroHc={val}&PageIndex=1&PageSize=5` (~50 ms) para garantizar el match exacto de `nro_hc`. Prohibir `POST /api/Ficha/ficha-por-paciente` para búsquedas abiertas. |
| **Consultar Geclisa siempre vs. Proteger mamparo (3 slots) y circuit breaker** | Consultar Geclisa en cada búsqueda eleva el riesgo de saturar el mamparo de 3 slots o abrir el circuit breaker global. | Aislar la búsqueda con `circuit_scope="patient_search"`, `use_bulkhead=True`, `max_attempts=1`, timeout acotado (4–5 s), caché de corto TTL (30–60 s) por término normalizado y **degradación elegante**: si Geclisa falla o satura, devolver HTTP 200 con resultados del CRM + `geclisa_status: "degraded"` y aviso en UI. |
| **Cero N+1 en listado vs. Datos completos al abrir HC** | Omitir cobertura en el listado ahorra hasta 30 llamadas HTTP por búsqueda, pero dejaría incompleta la ficha importada. | **Enriquecimiento Just-In-Time (JIT) al importar:** mostrar *"Cobertura disponible al importar"* en tarjetas solo-Geclisa y hacer que `POST /api/geclisa/pacientes/importar` llame una sola vez a `obtener_ficha_completa(ficha_id)` cuando falte cobertura. |

### Ideal Final Result (IFR)

El médico ingresa un `nro_hc` (incluso de 2–4 dígitos), un DNI o un apellido y presiona Enter. En menos de 1 segundo, una sola llamada al backend ejecuta Supabase (1 query optimizada con proyección de columnas e índice en `nro_hc`) y Geclisa (1–2 queries paginadas con caché y circuit breaker aislado) en paralelo, devuelve un listado fusionado y deduplicado (tope 20) priorizando coincidencias exactas de `HC #`, sin mostrar `Ficha #`, indicando si hay más resultados en Geclisa, y enriqueciendo la cobertura únicamente al importar el paciente.

## Goals vs. Non-Goals

* **In-Scope Goals:**
  * Eliminar `geclisa_ficha_id` como criterio de búsqueda y como etiqueta visible en `/historias-clinicas` (tarjetas de resultados, recientes, header, placeholder, empty state).
  * Habilitar búsqueda exacta y parcial por `nro_hc` (incluyendo HCs cortas `<= 4` dígitos), DNI y Apellido/Nombre en Supabase y Geclisa en vivo en cada búsqueda explícita.
  * Consolidar las consultas de Supabase con proyección explícita de columnas e índice en `pacientes(nro_hc text_pattern_ops)` + soporte multi-token en `nombre`.
  * Agregar métodos paginados en `geclisa_client.py` con `circuit_scope="patient_search"`, `use_bulkhead=True`, `max_attempts=1`, timeout acotado y caché de corto TTL.
  * Extraer la orquestación de búsqueda clínica a `backend/app/services/busqueda_clinica_service.py`.
  * Eliminar el fallback legacy client-side de búsqueda en `page.tsx`, agregar `AbortController` y mostrar estado honesto de cobertura en tarjetas solo-Geclisa.
  * Agregar enriquecimiento JIT en `POST /api/geclisa/pacientes/importar` para cargar obra social y plan al importar.
* **Out-of-Scope Non-Goals:**
  * No modificar Óptica Vortix, ChatInbox, Quirófano, Presupuestos ni otros modales de búsqueda fuera de `/historias-clinicas`.
  * No eliminar ni alterar los endpoints `/api/geclisa/pacientes/buscar-por-ficha` ni `/api/geclisa/pacientes/buscar-por-dni`.
  * No implementar autocomplete mientras el usuario escribe (`onChange`).
  * No construir un espejo/sincronizador masivo del padrón completo de Geclisa en Supabase.

## Alternatives Weighed

* **`GET /api/Pacientes/nrohc/{nroHc}` y `GET /api/Pacientes/fullname`:** Descartadas tras prueba en vivo; ambos endpoints devuelven HTTP 500 (`The method or operation is not implemented`) en Geclisa. `GET /api/Pacientes?apellido=...` devuelve HTTP 400.
* **`POST /api/Ficha/ficha-por-paciente` como motor principal de parciales y apellidos:** Descartada por ausencia de paginación. Para `apellido="GONZALEZ"` devolvió 3.991 filas en 937 ms en una sola respuesta; prefijos cortos representan un riesgo directo de saturación de memoria y timeouts.
* **Solo `GET /api/Pacientes/Patient` paginado sin consulta exacta de `nroHc`:** Descartada como opción única porque busca por subcadena y puede desplazar una HC corta exacta (ej. `4212`) fuera de la página 1.
* **Estrategia híbrida paginada (Elegida):** `GET /api/Pacientes/Patient` (`PageSize=15`) para búsqueda general/parcial/apellido + `GET /api/Pacientes?nroHc={val}&PageIndex=1&PageSize=5` (~50 ms) para garantizar coincidencia exacta en consultas numéricas, con caché TTL corto y `circuit_scope="patient_search"`.

## Key Decisions & Staging for Next Steps

* **Reglas de entrada (confirmadas):** Exigir **más de 3 caracteres (`>= 4`)** para búsquedas parciales y por apellido/nombre (evita consultas ruidosas y protege el mamparo de Geclisa). Para consultas numéricas de 1 a 3 dígitos, solo se habilita coincidencia exacta de `nro_hc` (`GET /api/Pacientes?nroHc=...` + match exacto en CRM).
* **Enriquecimiento JIT al importar (confirmado):** No consultar obra social/plan en el listado de búsqueda. Las tarjetas solo-Geclisa muestran `"Cobertura disponible al importar"`, y `POST /api/geclisa/pacientes/importar` ejecuta `obtener_ficha_completa(ficha_id)` una sola vez al importar cuando falte cobertura.
* **Deduplicación y orden:** Deduplicar por `geclisa_ficha_id` → `dni` normalizado → `nro_hc` normalizado (priorizando el registro CRM). Ordenar por: (1) match exacto `nro_hc`, (2) match exacto `dni`, (3) prefijo `nro_hc`, (4) CRM, (5) Geclisa. Tope de 20 resultados con metadatos `total_geclisa` y `hay_mas_geclisa`.
* **Contrato de degradación (confirmado):** Aislar la búsqueda en `circuit_scope="patient_search"` con `use_bulkhead=True`, `max_attempts=1` y timeout de 4–5 s. Si Geclisa falla o satura, devolver HTTP 200 con resultados del CRM + `geclisa_status` (`ok | degraded | timeout | bulkhead_full | circuit_open`) y `geclisa_warning` para mostrar un aviso discreto en UI.
* **Validación empírica pendiente antes de implementar (`/egm-draft`):** Probar `GET /api/Pacientes/Patient?searchString=GONZALEZ JUAN` (con espacio) y verificar los índices existentes en la tabla `pacientes` de Supabase.
