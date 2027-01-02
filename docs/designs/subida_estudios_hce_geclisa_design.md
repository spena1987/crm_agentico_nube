# Subida de Estudios desde HCE ("+ Nuevo Estudio") con Sincronización Directa a Geclisa

*   **Author:** malko
*   **Status:** Approved
*   **Date:** 2027-01-02

--------------------------------------------------------------------------------

## Overview

Hoy los profesionales que trabajan dentro de la Historia Clínica Electrónica (`TabEstudios.tsx`) pueden ver los estudios sincronizados desde Geclisa (el sistema de gestión médica On-Premise de la clínica) y analizarlos con IA, pero el botón **+ Nuevo Estudio** solo guarda metadatos de texto en Supabase sin permitir adjuntar archivos ni replicarlos en Geclisa. Este diseño reemplaza ese formulario por una carga directa de archivos (PDF, JPG o PNG, incluidos lotes mixtos) que se unifican en memoria RAM en un único PDF sin carátula de entrega, se adjuntan en Geclisa On-Premise bajo el `PreId` del usuario autenticado, no disparan mensajes por WhatsApp y mantienen `0 bytes` en Supabase Storage.

### Glosario rápido

*   **`geclisa_ficha_id`:** identificador numérico de la historia clínica/paciente en Geclisa (requerido por la API de archivos de Geclisa). Se vincula desde el buscador/filiación de Geclisa en la ficha del paciente.
*   **`geclisa_pre_id` (`PreId`):** identificador del prestador/profesional en Geclisa. Se vincula en **Ajustes > Usuarios** (`public.usuarios_perfil.geclisa_pre_id`).
*   **`geclisa_as_id` (`asId`):** identificador único del archivo adjunto devuelto por Geclisa.
*   **`no_verificado` / `verificado`:** estados del análisis IA persistido en `public.clinical_study_analyses`. `no_verificado` indica extracción pendiente de revisión médica (alerta ámbar); `verificado` indica métricas validadas clínicamente por un profesional (alerta roja).
*   **`AO` / `OD` / `OI`:** Ambos Ojos / Ojo Derecho / Ojo Izquierdo.
*   **`clase_id = 1` / `AmId = 1`:** parámetros fijos de Geclisa para documentos clínicos adjuntos en HCE; los estudios `origen = 'hce'` reutilizan estos mismos valores que Estudios Técnicos.

## The Problem

1. **Estudios cargados desde la HCE no llegan a Geclisa:** el formulario actual de `+ Nuevo Estudio` solo llama a `onAddEstudio` (metadatos en texto). Los profesionales deben salir de la HCE hacia el módulo de Estudios Técnicos (pensado para técnicos y envío por WhatsApp) o cargar el archivo manualmente en Geclisa.
2. **El módulo de Estudios Técnicos tiene acoplamientos incompatibles con la consulta médica:** exige `telefono` aunque `enviar_whatsapp=false`, antepone una carátula institucional de entrega al paciente (`aplicar_caratula=true`), ignora la fecha real de realización del estudio (siempre envía *hoy*) y mezcla todos los registros en sus métricas e historial operativo.
3. **Riesgos en borrado, RBAC e integridad:** `anular_estudio_oftalmologico` y `editar_estudio_oftalmologico` confían en `is_admin` y `usuario_id` del body del cliente, comparan contra una columna inexistente (`usuario_id` en lugar de `tecnico_usuario_id`) y dejan registros huérfanos en Geclisa o en `clinical_study_analyses` ante fallos parciales. Además, `TabEstudios.tsx` muestra un `confirm()` que afirma que *"no se borra en Geclisa"* y no filtra filas con `estado = 'anulado'`.

## Goals

*   Permitir al profesional subir desde **+ Nuevo Estudio** en `TabEstudios.tsx` uno o más archivos obligatorios (PDF, JPG o PNG, hasta `19,0 MiB` finales), unificando múltiples imágenes y lotes mixtos (PDF + JPG/PNG) en un único PDF en RAM sin carátula institucional.
*   Sincronizar la subida en Geclisa On-Premise (`POST /api/Archivo/adjuntar-archivo-historia-clinica`) bajo el `geclisa_pre_id` del usuario autenticado, respetando la `Fecha realización` ingresada (`YYYY-MM-DD`, no futura en UTC-3) y manteniendo `0 bytes` en Supabase Storage.
*   Bloquear la subida antes de seleccionar archivos (y validar en backend) si el paciente no tiene `geclisa_ficha_id` o el usuario autenticado no tiene `geclisa_pre_id`.
*   Aislar los registros cargados desde HCE mediante `origen = 'hce'` (`origen TEXT NOT NULL DEFAULT 'estudios_tecnicos'`) y excluirlos por lista blanca (`origen = 'estudios_tecnicos'`) del historial, KPIs diarios y métricas de WhatsApp de Estudios Técnicos.
*   Mostrar el estudio recién subido de forma inmediata en `TabEstudios.tsx` con sus botones **Ver**, **Analizar IA** (ejecución manual) y **Eliminar** (solo autor), sin disparar análisis automático ni WhatsApp.
*   Sincronizar el borrado con Geclisa (`DELETE /api/Archivo?asId=...`) restringido estrictamente al autor autenticado (`request.state.user`), fallando cerrado si Geclisa devuelve error duro, con doble confirmación en UI si existe análisis IA asociado y desactivación auditada (`is_current = false`) en `clinical_study_analyses`.
*   Preservar visibilidad de registros históricos legados (`geclisa_as_id IS NULL`) con etiqueta `CRM` y borrado solo local.

## Non-Goals

*   Almacenar archivos binarios en Supabase Storage para pacientes sin `geclisa_ficha_id`.
*   Usar un `PreId` genérico o de respaldo cuando el usuario no tiene prestador Geclisa vinculado.
*   Enviar notificaciones de WhatsApp o agregar carátula institucional de entrega desde la HCE.
*   Disparar el análisis IA automáticamente al finalizar la carga.
*   Editar metadatos de estudios ya subidos desde la HCE en esta etapa (`PATCH /api/estudios-tecnicos/{id}/editar` permanece fuera de alcance y su fix de RBAC para técnicos se abordará en un cambio independiente; si recibe `origen = 'hce'`, debe rechazar con HTTP `403`).

## Critical User Journeys (CUJs)

### CUJ 1: Subida de estudio PDF o lote mixto (PDF + imágenes) desde HCE

*   **Given**: Paciente con `geclisa_ficha_id` y profesional autenticado con `geclisa_pre_id` en `usuarios_perfil`.
*   **When**: Abre `Estudios -> + Nuevo Estudio`, elige tipo de estudio, ojo (`AO`/`OD`/`OI`), fecha de realización (hoy o pasada en UTC-3), notas opcionales, adjunta 1 PDF o múltiples imágenes / lote mixto PDF + JPG/PNG (≤ `19,0 MiB` estimados) y confirma.
*   **Then**: El sistema unifica los adjuntos en un único PDF sin carátula en RAM (en `asyncio.to_thread`), lo sube a Geclisa con `Fecha` y `PreId` del usuario autenticado (sin WhatsApp), inserta en `estudios_oftalmo` con `origen = 'hce'`, y lo muestra inmediatamente en la lista con badge `HCE · Geclisa`, `Ver`, `Analizar IA` y `Eliminar`.

### CUJ 2: Bloqueo previo por falta de `geclisa_ficha_id` o `geclisa_pre_id`

*   **Given**: Paciente sin `geclisa_ficha_id` o usuario sin `geclisa_pre_id`.
*   **When**: El profesional abre `+ Nuevo Estudio`.
*   **Then**: Se muestra un banner bloqueante indicando qué vínculo falta y dónde resolverlo (vincular ficha en la filiación/buscador de Geclisa del paciente, o asignar prestador en **Ajustes > Usuarios**); el dropzone y el botón de guardar quedan deshabilitados (y el backend mantiene validación HTTP `400`).

### CUJ 3: Borrado sincronizado por el autor (con y sin análisis IA)

*   **Given**: Un estudio con `origen = 'hce'` subido por el usuario autenticado.
*   **When**: El autor presiona `Eliminar`.
*   **Then**:
    *   Si no tiene análisis IA: modal inline de confirmación única advirtiendo que se eliminará de HCE y Geclisa.
    *   Si tiene análisis IA (`no_verificado` o `verificado`): modal inline de doble confirmación diferenciando visualmente el estado (ámbar vs. rojo) y solicitando motivo obligatorio (mín. 3 caracteres).
    *   Al confirmar, se verifica autoría por `request.state.user`, se fuerza `eliminar_de_geclisa = True` y `notificar_whatsapp = False`, se elimina en Geclisa (`DELETE /api/Archivo?asId=...`), y mediante una RPC transaccional en PostgreSQL se marca `estado = 'anulado'` en `estudios_oftalmo` y se desactivan (`is_current = false`) las filas asociadas en `clinical_study_analyses` guardando `archived_reason`, `archived_by` y `archived_at`. Si Geclisa falla con error duro, no se anula en DB.
    *   Otros usuarios (no autores) no ven el botón habilitado (deshabilitado con tooltip `"Solo el profesional que cargó este estudio puede eliminarlo"`) y reciben HTTP `403` si llaman al endpoint.

### CUJ 4: Aislamiento de Estudios Técnicos

*   **Given**: Un estudio recién subido desde HCE (`origen = 'hce'`, `whatsapp_status = 'skipped'`).
*   **When**: Un técnico o gerente consulta `/estudios-tecnicos` o los reportes de `analytics_service.py`.
*   **Then**: El estudio no aparece en el historial operativo ni afecta los totales diarios, tasas de lectura de WhatsApp o productividad de técnicos.

## Technical Plan (Architecture)

### 1. Flujo de Datos (Alta y Baja)

```mermaid
flowchart LR
    subgraph UI["ModalHistoriaClinica.tsx -> TabEstudios.tsx"]
        F["Form + Nuevo Estudio\n(dropzone ordenable, máx 19.0 MiB)"]
        M["Modal Inline Borrado\n(1 paso / 2 pasos con IA)"]
    end

    subgraph API["FastAPI (estudios_tecnicos_service.py)"]
        E["POST /api/estudios-tecnicos/enviar\norigen='hce', enviar_whatsapp=false,\naplicar_caratula=false, fecha_iso, client_request_id"]
        A["POST /api/estudios-tecnicos/{id}/anular\nRBAC desde request.state.user"]
        TH["asyncio.Semaphore(2) +\nasyncio.to_thread(consolidate_in_ram)"]
    end

    subgraph EXT["Geclisa On-Premise"]
        UP["POST /api/Archivo/\nadjuntar-archivo-historia-clinica"]
        DEL["DELETE /api/Archivo?asId={id}"]
    end

    subgraph DB["Supabase (0 bytes Storage)"]
        EO["estudios_oftalmo\norigen, client_request_id, content_hash, estado"]
        RPC["RPC anular_estudio_hce_y_archivar_ia"]
        CSA["clinical_study_analyses\nis_current=false, archived_*"]
    end

    F -->|"multipart/form-data + JWT"| E
    E --> TH
    TH --> UP
    UP -->|"as_id"| EO
    M -->|"motivo + JWT"| A
    A --> DEL
    DEL -->|"200 / 404"| RPC
    RPC --> EO
    RPC --> CSA
```

### 2. Backend: Reutilización de `POST /api/estudios-tecnicos/enviar`

Se extiende `enviar_y_archivar_estudio_oftalmologico` en `backend/app/services/estudios_tecnicos_service.py` (líneas 1327–1790):

*   **Parámetros:**
    *   `telefono: Optional[str] = Form("")` (opcional cuando `enviar_whatsapp=false`).
    *   `fecha_iso: Optional[str] = Form(None)`: validada con formato estricto `YYYY-MM-DD` y `<= hoy` (UTC-3 vía `get_argentina_now()`). Se pasa a `geclisa_client.adjuntar_archivo_historia_clinica(..., fecha_iso=fecha_iso)` y se persiste en `estudios_oftalmo.fecha`.
    *   `origen: str = Form("estudios_tecnicos")`: allow-list `{"estudios_tecnicos", "hce"}`. Si llega `enviar_whatsapp=false` con `origen="estudios_tecnicos"`, se registra un warning de anomalía en `log_event`.
    *   `client_request_id: Optional[str] = Form(None)` (ya presente en el contrato; ahora enviado explícitamente por `TabEstudios.tsx` con `crypto.randomUUID()`).
*   **Reglas estrictas cuando `origen == "hce"`:**
    *   Si `request.state.user` no tiene `sub`/`id`, responder HTTP `401` (fail-closed).
    *   Forzar `enviar_whatsapp = False` y `aplicar_caratula = False` server-side.
    *   Resolver `usuario_id` y `tecnico_pre_id` exclusivamente desde `request.state.user` y `public.usuarios_perfil` (ignorando overrides del `Form`).
    *   Si falta `geclisa_ficha_id` (`<= 0` o nulo) o falta `geclisa_pre_id`, devolver HTTP `400` con mensaje accionable.
*   **Unificación en RAM (múltiples imágenes y lotes mixtos PDF + JPG/PNG):**
    *   Extender `_consolidate_or_optimize_files_in_ram` (función síncrona, líneas 166–214) para soportar lotes mixtos preservando el orden recibido: PDFs con `pypdf.PdfWriter` y JPG/PNG optimizados con Pillow (`Image.MAX_IMAGE_PIXELS` acotado, `thumbnail` a `max_dim=2400`, `jpeg_quality=84`).
    *   Invocarla siempre vía `asyncio.to_thread(...)` dentro de `asyncio.Semaphore(2)` para no bloquear el event loop y acotar el pico de RAM por worker (~60–100 MiB por lote).
    *   **Límite unificado:** `19,0 MiB` (`19 * 1024 * 1024`) tanto en validación de tamaño final en backend como en el presupuesto mostrado en frontend (con mensaje inline si el PDF resultante tras la unión supera `19,0 MiB`).
*   **Resolución segura de `geclisa_as_id` (`geclisa_client.py` + `estudios_tecnicos_service.py`):**
    *   Eliminar el fallback ciego `archivos[0]` en `estudios_tecnicos_service.py` (línea 1647).
    *   En `geclisa_client.adjuntar_archivo_historia_clinica` (líneas 2299–2314), acotar el fallback por coincidencia de `titulo` **y** `fecha` **y** `preId` (o token corto de correlación en `observaciones`); si hay ambigüedad (0 o >1 matches), devolver `as_id = None` con warning en vez de adivinar el `asId` más reciente.
*   **Idempotencia y deduplicación corregidas:**
    *   `study_lock` es un `asyncio.Lock` en memoria (por worker); la consulta en DB actúa como respaldo multi-worker.
    *   Mover la consulta `dup_q` **dentro** de `study_lock`, filtrando `origen`, `estado != 'anulado'` y comparando `client_request_id` o `content_hash` (SHA-256 del lote en RAM, persistido en `estudios_oftalmo.content_hash`).
*   **Atomicidad compensatoria en alta HCE:**
    *   Si el `insert` en `estudios_oftalmo` falla tras una subida exitosa a Geclisa, ejecutar `DELETE` compensatorio (`eliminar_archivo_historia_clinica`) y devolver HTTP `500` con `geclisa_as_id` y el resultado de la reversión.

### 3. Backend: Borrado Sincronizado, RBAC y `clinical_study_analyses`

En `POST /api/estudios-tecnicos/{estudio_id}/anular` (`anular_estudio_oftalmologico`, líneas 2126–2237):

*   **RBAC real basado en sesión (`request.state.user`):**
    *   Inyectar `request: Request`; si falta `auth_user_id` en `request.state.user`, responder HTTP `401`.
    *   Ignorar `payload.is_admin` y `payload.usuario_id` del body JSON.
    *   Reemplazar `row.get("usuario_id")` por `row.get("tecnico_usuario_id")`.
    *   Para `row["origen"] == "hce"`:
        *   Forzar `eliminar_de_geclisa = True` y `notificar_whatsapp = False` server-side.
        *   Exigir `bool(row.get("tecnico_usuario_id"))` y `str(row["tecnico_usuario_id"]) == str(auth_user_id)` (sin fail-open ni bypass desde cliente).
    *   Para `row["origen"] == "estudios_tecnicos"`: validar `is_admin` server-side reutilizando la consulta a `usuarios_perfil` + `roles` de `_verify_can_edit_estudios_config` (o coincidencia con `tecnico_usuario_id`).
    *   Para registros legados sin `geclisa_as_id`: omitir llamada a Geclisa y permitir borrado solo local según la misma regla de autor/admin.
*   **Consistencia fail-closed con Geclisa (`geclisa_client.py`):**
    *   En `geclisa_client.eliminar_archivo_historia_clinica` (líneas 2376–2398), devolver también `status_code` y `not_found: bool`, tratando un HTTP `404` vacío o `"no existe"`/`"no encontrado"` como `not_found = True` (`success = True`).
    *   Si Geclisa devuelve un error distinto de `not_found`, **no** anular en Supabase y responder HTTP `502`.
    *   Si Geclisa confirma la baja (`200` o `not_found`), invocar la RPC transaccional `anular_estudio_hce_y_archivar_ia`. Si la RPC falla, registrar `CRITICAL` en `log_event` con `(estudio_id, geclisa_as_id)` y responder HTTP `500`.
*   **Desactivación atómica en `clinical_study_analyses`:**
    *   La RPC actualiza en una sola transacción:
        1. `estudios_oftalmo.estado = 'anulado'` (más `motivo_anulacion`, `anulado_por`, `anulado_at`).
        2. Todas las filas de `clinical_study_analyses` con `(paciente_id, geclisa_as_id)` y `is_current = true`: setea **`is_current = false`**, `archived_reason = motivo`, `archived_by = auth_user_id` (`uuid`), `archived_at = now()`.
    *   Al reutilizar `is_current = false`, **no** se requiere modificar `uq_csa_current_draft`, `uq_csa_current_verified`, `v_verified_clinical_metrics` ni `list_patient_analyses()` (`clinical_study_persistence.py:193–209`), porque todos ya filtran por `is_current = true`.

### 4. Base de Datos y Aislamiento de Métricas (Lista Blanca)

*   **Migración `supabase/migrations/20270103_estudios_hce_origen_y_archivado_ia.sql`:**
    *   En `public.estudios_oftalmo`:
        *   `origen TEXT NOT NULL DEFAULT 'estudios_tecnicos' CHECK (origen IN ('estudios_tecnicos', 'hce'))`
        *   `client_request_id TEXT NULL`
        *   `content_hash TEXT NULL`
        *   Índice `(origen, created_at DESC)` e índice parcial para idempotencia `(geclisa_ficha_id, origen, client_request_id) WHERE client_request_id IS NOT NULL AND estado <> 'anulado'`.
    *   En `public.clinical_study_analyses`:
        *   `archived_reason TEXT NULL`
        *   `archived_by UUID NULL REFERENCES public.usuarios_perfil(id) ON DELETE SET NULL`
        *   `archived_at TIMESTAMPTZ NULL`
    *   RPC `public.anular_estudio_hce_y_archivar_ia(p_estudio_id uuid, p_motivo text, p_user_id uuid, ...)` ejecutada con `service_role`.
*   **Filtros allow-list (`origen = 'estudios_tecnicos'`):**
    *   `backend/app/services/estudios_tecnicos_service.py`: `listar_historial_estudios_enviados` (listado línea 2258 y `hoy_q` línea 2278). Además cambiar `date.today().isoformat()` por `get_argentina_now().date().isoformat()`.
    *   `backend/app/services/analytics_service.py`: `obtener_resumen_gerencial` (L234), `obtener_productividad_usuarios` (L599, `extra_eq={"origen": "estudios_tecnicos"}`) y `obtener_metricas_modulo("estudios")` (L883).
    *   `backend/app/services/encuestas_satisfaccion_service.py`: agregar filtro opcional `origen = 'estudios_tecnicos'` en `_contar_envios_24h` (invocado en L1130 y L1632) como defensa en profundidad.

### 5. Frontend (`ModalHistoriaClinica.tsx`, `TabEstudios.tsx`, `types.ts`)

*   **Props desde `ModalHistoriaClinica.tsx` (padre real de `TabEstudios.tsx`, import L28, JSX L1864–1890):**
    *   Resolver y pasar `geclisaFichaId`, `currentUserId` y `currentUserPreId` (desde la sesión/perfil autenticado), más callbacks `onEstudioUploaded(estudio)` y `onEstudioAnulado(estudioId, geclisaAsId)`.
*   **Pre-chequeo visible antes de subir:**
    *   Al abrir `+ Nuevo Estudio`, verificar `geclisaFichaId` y `currentUserPreId`. Si falta alguno, mostrar banner bloqueante inline (con la ruta exacta de resolución) y deshabilitar dropzone y botón de guardar.
*   **Formulario y dropzone en `TabEstudios.tsx`:**
    *   Campos: Tipo de estudio, Ojo (`AO`/`OD`/`OI`), Fecha realización (`<input type="date" max={hoyLocalArt} />`, valor inicial en hora local ART y no UTC), Notas / Informe (`<textarea>` compacto), y dropzone obligatorio para PDF/JPG/PNG.
    *   Presupuesto en vivo (`X.X / 19.0 MiB`), vista previa ordenable (subir/bajar/quitar), aviso *"se unirán en un único PDF sin carátula ni WhatsApp"*, `client_request_id` (`crypto.randomUUID()`), validaciones inline (sin `alert()`) y estado por etapas durante la carga.
*   **Actualización inmediata y filtrado de anulados:**
    *   Inyectar el registro `estudio` devuelto (con `geclisa_as_id`, `formato: 'pdf'`, `origen: 'hce'`) en el estado local para habilitar `Ver` y `Analizar IA` al instante.
    *   Filtrar `estado !== 'anulado'` **antes** de llamar a `getUniqueGeclisaFiles` en `studyMergeUtils.ts` / `TabEstudios.tsx` (y en `historia_oftalmo_service.py` L457–463 o en el padre), evitando filas zombi o enmascaramiento de archivos de Geclisa.
    *   Decidir consistencia visual: la lista inline de solo lectura en `DrawerAccionesRapidas.tsx` (L367–420) también filtra `estado !== 'anulado'`.
*   **Badges y modal inline de borrado (sin archivo separado):**
    *   Badges: `HCE · Geclisa` (sincronizado, borrable por autor), `Geclisa` (externo solo lectura) y `CRM` legado (sin `geclisa_as_id`, borrado solo local).
    *   Para `origen = 'hce'`, el botón `Eliminar` se muestra **deshabilitado con tooltip** `"Solo el profesional que cargó este estudio puede eliminarlo"` para no autores.
    *   Modal inline reemplazando `confirm()` nativo:
        *   Legado `CRM` sin archivo: confirmación simple de borrado solo local.
        *   `HCE · Geclisa` sin análisis IA: confirmación única avisando borrado en HCE y Geclisa.
        *   `HCE · Geclisa` con análisis IA (`analysesByAsId[asId]`): doble confirmación diferenciando `no_verificado` (ámbar) vs. `verificado` (rojo), con campo `motivo` obligatorio (mín. 3 chars) y aviso de desactivación del análisis.

## Alternatives Considered

### Alternative A: Crear un endpoint nuevo exclusivo para HCE (`/api/hce/estudios/upload`)

*   **Pros**: Aislamiento total de contrato respecto al formulario de Estudios Técnicos.
*   **Cons**: Duplica validación MIME, límite de tamaño, consolidación PDF en RAM, llamada a Geclisa, idempotencia y persistencia en `estudios_oftalmo`.
*   **Reason for Rejection**: Rejected by author (following `egm-zoom-out` review): extender `POST /api/estudios-tecnicos/enviar` con `telefono` opcional, `fecha_iso` y `origen` evita duplicar lógica de producción.

### Alternative B: Permitir subir estudios sin `geclisa_ficha_id` usando Supabase Storage

*   **Pros**: Permite cargar cuando el paciente aún no tiene ficha vinculada en Geclisa.
*   **Cons**: Rompe el invariante de `0 bytes` en Supabase Storage y obliga a mantener un bucket privado y sincronización diferida.
*   **Reason for Rejection**: Rejected by author: bloquear la subida hasta vincular el paciente en Geclisa.

### Alternative C: Usar un `PreId` institucional genérico si falta `geclisa_pre_id`

*   **Pros**: Evita bloquear la carga de usuarios nuevos sin mapeo.
*   **Cons**: Pierde atribución médico-legal en Geclisa y oculta errores de configuración.
*   **Reason for Rejection**: Rejected by author: debe fallar pidiendo vincular un prestador en Ajustes > Usuarios.

### Alternative D: Usar `origen != 'hce'` o una columna paralela `is_archived`

*   **Pros**: Evita revisar algunas consultas existentes.
*   **Cons**: `origen != 'hce'` falla abierto ante nulos o consultas futuras; `is_archived` duplica `is_current` en `clinical_study_analyses` y rompe los índices únicos parciales y `list_patient_analyses()`.
*   **Reason for Rejection**: Rejected by author (following Goldfish review): usar `origen TEXT NOT NULL DEFAULT 'estudios_tecnicos'` con allow-list y reutilizar `is_current = false` en `clinical_study_analyses`.

### Alternative E: Bloquear lotes mixtos (PDF + imágenes) o conservar análisis IA huérfanos

*   **Pros**: Menor lógica de merge en RAM y cero cambios sobre `clinical_study_analyses`.
*   **Cons**: Obliga a convertir fotos fuera del CRM y deja conclusiones clínicas sin archivo de respaldo.
*   **Reason for Rejection**: Rejected by author: soportar lotes mixtos unificados en un único PDF y desactivar el análisis IA con motivo al borrar el estudio.

### Alternative F: Incluir refactor de `PATCH .../editar` en este PR

*   **Pros**: Arregla de una vez el bug `row.get("usuario_id")` / `payload.is_admin` en `editar`.
*   **Cons**: Contradice el Non-Goal de no editar estudios HCE y amplía el riesgo del PR.
*   **Reason for Rejection**: Rejected by author (following `egm-zoom-out` review): en esta etapa `editar` rechaza `origen = 'hce'` con HTTP `403` y el refactor general de `editar` queda para un fix independiente.

--------------------------------------------------------------------------------

## Non-Functional Requirements

*   **Security & Privacy:** Identidad (`auth_user_id`), `geclisa_pre_id` y permisos derivados exclusivamente de `request.state.user` y `public.usuarios_perfil` (`401` si falta sesión, `403` si no es autor en HCE). Binarios solo en RAM (`0 bytes` en Storage / disco / `IndexedDB`).
*   **Performance & Memory:** Límite unificado de `19,0 MiB` (cliente y servidor). Consolidación ejecutada en `asyncio.to_thread` bajo `asyncio.Semaphore(2)` con `Image.MAX_IMAGE_PIXELS` acotado y `thumbnail(max_dim=2400)`.
*   **Reliability & Rollback:** Compensación `DELETE` en Geclisa + HTTP `500` si falla el `insert` en DB durante el alta; baja fail-closed (`502`) si Geclisa devuelve error duro distinto de `404`/`not_found`; RPC transaccional en PostgreSQL para anular estudio y desactivar análisis IA en un solo commit. Migración compatible hacia atrás vía `DEFAULT 'estudios_tecnicos' NOT NULL`.

--------------------------------------------------------------------------------

## Detailed Implementation Plan

### Target Files to Create/Modify

#### 1. `supabase/migrations/20270103_estudios_hce_origen_y_archivado_ia.sql` (Create)

*   **Type / Scope**: SQL Migration (PostgreSQL / Supabase)
*   **Proposed Changes**:
    *   En `public.estudios_oftalmo`: agregar `origen TEXT NOT NULL DEFAULT 'estudios_tecnicos' CHECK (origen IN ('estudios_tecnicos', 'hce'))`, `client_request_id TEXT NULL`, `content_hash TEXT NULL`, índice `(origen, created_at DESC)` e índice parcial `(geclisa_ficha_id, origen, client_request_id) WHERE client_request_id IS NOT NULL AND estado <> 'anulado'`.
    *   En `public.clinical_study_analyses`: agregar `archived_reason TEXT NULL`, `archived_by UUID NULL REFERENCES public.usuarios_perfil(id) ON DELETE SET NULL`, `archived_at TIMESTAMPTZ NULL`. No crear `is_archived` (se reutiliza `is_current = false`).
    *   Crear RPC `public.anular_estudio_hce_y_archivar_ia(...)` que en una transacción marca `estudios_oftalmo.estado = 'anulado'` y desactiva (`is_current = false`) las filas activas de `clinical_study_analyses` por `(paciente_id, geclisa_as_id)` guardando `archived_reason`, `archived_by`, `archived_at`.

#### 2. `backend/app/services/geclisa_client.py` (Modify)

*   **Type / Scope**: Python HTTP Client
*   **Proposed Changes**:
    *   En `adjuntar_archivo_historia_clinica` (L2299–2314): acotar el fallback de resolución de `as_id` por `titulo` + `fecha` + `preId`; si hay 0 o >1 coincidencias ambiguas, devolver `as_id = None` con warning en log.
    *   En `eliminar_archivo_historia_clinica` (L2376–2398): incluir `status_code` y `not_found: bool` en la respuesta; tratar un HTTP `404` vacío como `not_found = True` (`success = True`).

#### 3. `backend/app/services/estudios_tecnicos_service.py` (Modify)

*   **Type / Scope**: Python FastAPI Router & Service
*   **Proposed Changes**:
    *   `enviar_y_archivar_estudio_oftalmologico` (L1327–1790): `telefono` opcional, `fecha_iso` validada (`YYYY-MM-DD`, `<= hoy UTC-3`) enviada a Geclisa y persistida en `fecha`, `origen` allow-list (`{"estudios_tecnicos", "hce"}`), bloqueo HTTP `401` sin sesión / `400` sin `geclisa_ficha_id` o `geclisa_pre_id` en HCE, forzar `enviar_whatsapp=False` y `aplicar_caratula=False`, resolver usuario/`PreId` solo desde `request.state.user`, envolver `_consolidate_or_optimize_files_in_ram` en `asyncio.to_thread` bajo `asyncio.Semaphore(2)`, eliminar fallback ciego `archivos[0]` (L1647), dedup con `origen`, `estado != 'anulado'`, `client_request_id` y `content_hash` (SHA-256) dentro de `study_lock`, y `DELETE` compensatorio + HTTP `500` si falla el `insert` tras subir a Geclisa.
    *   `_consolidate_or_optimize_files_in_ram` (L166–214): soportar lotes mixtos PDF + JPG/PNG en orden usando `pypdf` + Pillow (`Image.MAX_IMAGE_PIXELS`, `max_dim=2400`, `jpeg_quality=84`), tope final `19,0 MiB`.
    *   `anular_estudio_oftalmologico` (L2126–2237): inyectar `request: Request`, `401` sin `request.state.user`, ignorar `payload.is_admin`/`payload.usuario_id`, usar `tecnico_usuario_id`, forzar `eliminar_de_geclisa=True` y `notificar_whatsapp=False` en HCE, exigir autoría exacta en HCE (admin server-side en `estudios_tecnicos`), fail-closed HTTP `502` si Geclisa falla (no `not_found`), y ejecutar RPC `anular_estudio_hce_y_archivar_ia`.
    *   `editar_estudio_oftalmologico` (L1998–2123): rechazar `origen == "hce"` con HTTP `403` (el fix general de RBAC de `editar` queda para un PR independiente).
    *   `listar_historial_estudios_enviados` (L2240–2299): agregar `.eq("origen", "estudios_tecnicos")` en `query` (L2258) y `hoy_q` (L2278), y usar `get_argentina_now().date().isoformat()` en lugar de `date.today().isoformat()`.

#### 4. `backend/app/services/analytics_service.py` (Modify)

*   **Type / Scope**: Python Analytics Service
*   **Proposed Changes**:
    *   Agregar allow-list `origen = 'estudios_tecnicos'` en `obtener_resumen_gerencial` (L234), `obtener_productividad_usuarios` (L599, `extra_eq={"origen": "estudios_tecnicos"}`) y `obtener_metricas_modulo("estudios")` (L883).

#### 5. `backend/app/services/encuestas_satisfaccion_service.py` (Modify)

*   **Type / Scope**: Python Service
*   **Proposed Changes**:
    *   Agregar filtro opcional `origen = 'estudios_tecnicos'` en `_contar_envios_24h` (invocado en L1130 y L1632) como defensa en profundidad.

#### 6. `frontend/src/components/historia-clinica/types.ts` (Modify)

*   **Type / Scope**: TypeScript Types
*   **Proposed Changes**:
    *   Agregar campos opcionales `origen?: 'estudios_tecnicos' | 'hce'`, `estado?: string`, `tecnico_usuario_id?: string | null` a `EstudioOftalmo`.

#### 7. `frontend/src/components/ModalHistoriaClinica.tsx` (Modify)

*   **Type / Scope**: React / TypeScript Parent Component (renderiza `<TabEstudios />` en L1864–1890)
*   **Proposed Changes**:
    *   Resolver y pasar `geclisaFichaId`, `currentUserId`, `currentUserPreId`, `onEstudioUploaded` y `onEstudioAnulado` a `TabEstudios`.
    *   Filtrar `estado !== 'anulado'` antes de pasar `estudios` a `TabEstudios` / `DrawerAccionesRapidas`.

#### 8. `frontend/src/components/historia-clinica/DrawerAccionesRapidas.tsx` (Modify)

*   **Type / Scope**: React / TypeScript Component
*   **Proposed Changes**:
    *   Filtrar `estado !== 'anulado'` en su lista inline de estudios (L367–420) para no mostrar registros anulados.

#### 9. `frontend/src/components/historia-clinica/tabs/TabEstudios.tsx` (Modify)

*   **Type / Scope**: React / TypeScript Component
*   **Proposed Changes**:
    *   Reemplazar carga solo texto por `FormData` contra `POST /api/estudios-tecnicos/enviar` (`origen='hce'`, `enviar_whatsapp='false'`, `aplicar_caratula='false'`, `fecha_iso`, `client_request_id`, `files[]`).
    *   Pre-chequeo bloqueante antes de subir si falta `geclisaFichaId` o `currentUserPreId` (con texto indicando dónde resolverlo).
    *   Dropzone ordenable PDF/JPG/PNG con presupuesto `X.X / 19.0 MiB`, fecha inicial/máxima en hora local ART (no UTC), `<textarea>` para notas, validaciones inline y feedback por etapas.
    *   Inyección inmediata del estudio devuelto en estado local; filtrar `estado !== 'anulado'` antes de `getUniqueGeclisaFiles`.
    *   Badges `HCE · Geclisa`, `Geclisa`, `CRM`; botón `Eliminar` deshabilitado con tooltip para no autores en `origen = 'hce'`.
    *   Modal inline de confirmación (sin archivo separado): 1 paso para legado `CRM` o `HCE · Geclisa` sin IA; doble confirmación (ámbar `no_verificado` / rojo `verificado`) con `motivo` obligatorio si existe análisis IA.

#### 10. `backend/tests/test_estudios_hce_upload.py` (Create)

*   **Type / Scope**: Python Pytest Suite
*   **Proposed Changes**:
    *   Cubrir: `401` sin sesión, `400` sin `geclisa_ficha_id`/`geclisa_pre_id`, ignorar overrides del `Form` en HCE, `fecha_iso` pasada y rechazo de fecha futura/malformada, merge mixto PDF + JPG/PNG en `asyncio.to_thread`, tope final `19,0 MiB`, fallback estricto de `as_id` ante colisión de títulos, compensación `DELETE` ante fallo de DB, `anular` forzando `eliminar_de_geclisa=True`/`notificar_whatsapp=False`, fail-closed `502` ante error 5xx de Geclisa vs `404` vacío, RBAC con `tecnico_usuario_id`, RPC de archivado (`is_current = false`), `editar` rechazando `origen='hce'` con `403`, dedup SHA-256/`client_request_id` ignorando anulados, y allow-list `origen = 'estudios_tecnicos'` en `listar_historial_estudios_enviados`.

### Verification Plan

*   **Unit / Integration Tests**:
    *   `pytest backend/tests/test_estudios_hce_upload.py backend/tests/test_clinical_ai_service.py backend/tests/test_clinical_ai_router.py backend/tests/test_clinical_study_persistence.py`
*   **Frontend Typecheck & Build**:
    *   `cd frontend; npx tsc --noEmit`
    *   `cd frontend; npm run build`
*   **Manual / Live Browser Verification**:
    *   Subir desde `Estudios -> + Nuevo Estudio` un PDF simple y un lote mixto (PDF + JPG) con fecha pasada y verificar que aparece al instante con `HCE · Geclisa`, `Ver` y `Analizar IA`, sin carátula ni WhatsApp.
    *   Verificar bloqueo inline cuando falta `geclisa_ficha_id` o `geclisa_pre_id`.
    *   Confirmar que el estudio **no** aparece en `/estudios-tecnicos` ni altera KPIs diarios.
    *   Probar borrado por el autor (sin IA y con análisis IA en doble confirmación) y confirmar que desaparece de la lista y de Geclisa (y que el análisis IA queda con `is_current = false`).

--------------------------------------------------------------------------------

*Drafted with EGM*
