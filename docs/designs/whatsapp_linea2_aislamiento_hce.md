# Diseño: Aislamiento de WhatsApp Línea 2 (HCE / Estudios) respecto al Gestor Línea 1 (`/chat`)

* **Author:** malko
* **Date:** 2026-12-16
* **Status:** Ready for Implementation

---

## Overview

Este documento especifica la separación entre los envíos clínicos salientes de **WhatsApp Línea 2** (`estudios` / Historia Clínica Electrónica: fármacos, indicaciones médicas, certificados, recetas de anteojos, pedidos y resultados de estudios) y el gestor conversacional **Línea 1 (`/chat`)** destinado exclusivamente a asesoramiento quirúrgico. Los envíos de Línea 2 deben seguir registrándose para su consulta en la pestaña **Conversación** dentro de la Historia Clínica (`TabConversacionHCE`), sin mutar la bandeja de Línea 1 ni aparecer en sus hilos.

---

## The Problem

1. **Contaminación de hilos en `/chat` (Línea 1):** Los emisores de Línea 2 (`prescripciones_service.py` y `historia_oftalmo_service.py`) invocan `get_or_create_conversacion` y `guardar_mensaje` sobre las tablas compartidas `conversaciones` y `mensajes`. Como `obtener_mensajes_conversacion`, los fallbacks de `ChatInbox.tsx`, el contexto del bot en `agent.py` y las suscripciones Realtime (`ChatInboxContext.tsx`, `Navigation.tsx`) no filtran por línea, los documentos médicos aparecen en el chat de asesoramiento quirúrgico y en el historial del agente IA.
2. **Alteración de la bandeja y pérdida de no leídos en Línea 1:** `guardar_mensaje` actualiza `conversaciones.ultimo_mensaje`, `ultimo_mensaje_at` y resetea `unread_count = 0` cuando `emisor == "operador"`. Esto sube al paciente al tope de `/chat` en Línea 1 y puede borrar alertas de mensajes no leídos de consultas quirúrgicas.
3. **Fallback silencioso a Línea 1 y brecha de lectura en HCE:** `despachar_comunicacion_hce` cae silenciosamente a `WhatsAppCloudClient(line="quirurgico")` si falta el `phone_number_id` de Línea 2, mientras que `get_mensajes_hce` y el fallback de `TabConversacionHCE.tsx` no capturan de forma uniforme los registros de prescripciones/estudios etiquetados con `metadata_json.line = "estudios"`.

---

## Goals

* **Aislamiento de envíos nuevos de Línea 2 en `/chat` (Línea 1):**
  * Ningún envío nuevo de Línea 2 (`prescripciones_service.py`, `enviar_lote_estudios_whatsapp`, `despachar_comunicacion_hce`) debe actualizar `conversaciones.ultimo_mensaje`, `ultimo_mensaje_at` ni `unread_count`.
  * Ningún mensaje nuevo de Línea 2 debe aparecer en `GET /api/conversaciones/{id}/mensajes`, en los fallbacks directos de `ChatInbox.tsx`, en `agent.py` ni en las suscripciones Supabase Realtime de `ChatInboxContext.tsx` y `Navigation.tsx`.
  * Los mensajes entrantes en Línea 2 (`worker.py`) permanecen aislados de `/chat` (ignorando además tipos no conversacionales como `reaction` para evitar auto-respuestas).
* **Continuidad en Historia Clínica (`TabConversacionHCE`):**
  * Todos los envíos salientes de Línea 2 (incluyendo prescripciones electrónicas, recetas de anteojos y pedidos de estudios) continúan registrándose con su estado de entrega (`delivery_status` vía `wamid`) y se visualizan en `TabConversacionHCE`.
* **Sin mutación retroactiva:**
  * Los mensajes almacenados en `public.mensajes` antes del despliegue permanecen intactos en `'linea_1'` sin backfill ni ocultamiento retroactivo.
* **Fail-Closed en Línea 2:**
  * Eliminar el fallback silencioso a `line="quirurgico"` en `despachar_comunicacion_hce` y validar `phone_number_id` de Línea 2 antes de persistir mensajes en los tres emisores.

---

## Non-Goals

* No ocultar ni migrar retroactivamente mensajes históricos de `public.mensajes` anteriores al despliegue.
* No migrar el servicio legado `indicaciones_service.py` a Línea 2.
* No construir una segunda bandeja de chat bidireccional para Línea 2.
* No modificar `Óptica Vortix` (ya aislado en `optica_conversaciones` / `optica_mensajes`).

---

## Technical Plan

### 1. Segmentación aditiva en `public.mensajes` (`linea`)

* En `public.mensajes` se agrega la columna `linea TEXT NOT NULL DEFAULT 'linea_1'` con `SET lock_timeout = '5s'`, se añade el constraint `CHECK (linea IN ('linea_1', 'linea_2')) NOT VALID` seguido de `VALIDATE CONSTRAINT` (evitando bloqueos largos en la tabla), y se crea el índice compuesto `idx_mensajes_conv_linea_created_at (conversacion_id, linea, created_at, id)` alineado al cursor de paginación.
* Por el valor por defecto `'linea_1'`, todos los mensajes históricos previos al despliegue permanecen sin mutación retroactiva y visibles en `/chat`.

### 2. Escritura y lectura aislada en `backend/app/db.py` y `backend/app/agent.py`

* **`guardar_mensaje(..., linea: str = "linea_1")`:** valida `linea in ("linea_1", "linea_2")` (lanzando `ValueError` si es inválido), persiste `"linea": linea` en `public.mensajes` y ejecuta el `UPDATE public.conversaciones` (`ultimo_mensaje`, `ultimo_mensaje_at`, `unread_count`) **únicamente cuando `linea == "linea_1"`**.
  * Si un paciente no tenía conversación previa en Línea 1, `get_or_create_conversacion` crea la fila base con `ultimo_mensaje = NULL`, la cual `es_conversacion_activa()` (`db.py`, filtro de filas con `ultimo_mensaje IS NOT NULL`) excluye de `/chat`.
* **`obtener_mensajes_conversacion(...)`:** agrega `.eq("linea", "linea_1")` directamente en la consulta SQL (tanto en lectura completa como en paginación Tail-First mediante cursor compuesto `(created_at, id)`) para excluir mensajes de Línea 2 sin alterar el tamaño de página.
* **`backend/app/agent.py`:** agrega `.eq("linea", "linea_1")` al consultar el historial reciente de `mensajes` para el agente IA de Línea 1.

### 3. Aislamiento en Frontend (`/chat` y navegación) y Orden de Despliegue

* **`ChatInboxContext.tsx` y `Navigation.tsx`:** filtran las suscripciones `postgres_changes` sobre `public.mensajes` con `filter: 'linea=eq.linea_1'` e incluyen una guarda en el callback (`linea === 'linea_2'`) para descartar eventos de Línea 2; además, las suscripciones sobre `public.conversaciones` ignoran eventos cuando `ultimo_mensaje === null` para evitar conversaciones sin mensajes en `/chat`.
* **`ChatInbox.tsx`:** agrega `.eq('linea', 'linea_1')` en ambas consultas fallback directas a `supabase.from('mensajes')`.
* **Orden obligatorio de despliegue:** (1) Migración SQL de columna `linea` e índice -> (2) Despliegue frontend con filtros Realtime y guarda `ultimo_mensaje !== null` -> (3) Despliegue backend escribiendo `linea = 'linea_2'`.

### 4. Emisores de Línea 2, Fail-Closed y Visibilidad en `TabConversacionHCE`

* **Validación Fail-Closed previa a `guardar_mensaje`:** los tres emisores de Línea 2 (`prescripciones_service.py`, `enviar_lote_estudios_whatsapp` y `despachar_comunicacion_hce`) verifican `phone_number_id` de Línea 2 antes de enviar y antes de persistir en `mensajes`. En `despachar_comunicacion_hce`, si falta `wa_client.phone_number_id`, se elimina el fallback a `quirurgico` y se lanza `ValueError(...)` (mapeado a HTTP `400` en `main.py`).
* **Persistencia unificada de Línea 2:** `despachar_prescripcion_whatsapp`, `enviar_lote_estudios_whatsapp` y `despachar_comunicacion_hce` invocan `guardar_mensaje(..., linea="linea_2")` (conservando `"line": "estudios"` en `metadata_json`).
* **Lectura HCE con operador lógico `OR` (`get_mensajes_hce` y `TabConversacionHCE.tsx`):** el criterio `es_hce` evalúa `linea = 'linea_2' OR metadata_json->>'line' = 'estudios' OR metadata_json->>'origen' = 'hce' OR metadata_json->>'modulo' = 'historia_oftalmo' OR metadata_json->>'linea_emision' IN ('estudios_informativa','estudios') OR metadata_json->>'tipo_comunicacion' IS NOT NULL`. Tanto `get_mensajes_hce` como el fallback de `TabConversacionHCE.tsx` aplican este filtro `.or_(...)` a nivel PostgREST antes de paginar/limitar para evitar truncamiento por el límite de 1.000 filas en pacientes con hilos largos de Línea 1.
* **`worker.py` (`handle_estudios_line_inbound_message`):** los mensajes entrantes en Línea 2 ya realizan 0 escrituras en `conversaciones` y `mensajes`; se agrega un retorno temprano antes de `mark_as_read` para ignorar tipos no accionables (`reaction`, `unsupported`, `system`, `sticker`). `handle_status_update` continúa sincronizando `delivery_status` por `wamid` en `public.mensajes`.

### 5. Flujo de Aislamiento entre Líneas

```mermaid
flowchart LR
    subgraph L1["Línea 1 (Asesoramiento Quirúrgico)"]
        A1["Inbound / Outbound Línea 1"] --> B1["guardar_mensaje(linea='linea_1')"]
        B1 --> C1["public.mensajes (linea='linea_1') + UPDATE conversaciones"]
        C1 --> D1["/chat + agent.py (SQL linea='linea_1' + Realtime filter)"]
    end

    subgraph L2["Línea 2 (HCE / Estudios)"]
        A2["Prescripciones / Estudios / HCE (line='estudios')"] --> B2["guardar_mensaje(linea='linea_2')"]
        B2 --> C2["public.mensajes (linea='linea_2') — NO toca conversaciones"]
        C2 --> D2["TabConversacionHCE (mensajes-hce OR)"]
        W2["Webhook Inbound Línea 2"] --> I2["handle_estudios_line_inbound_message (0 escrituras en chat)"]
    end
```

---

## Alternatives Considered

### Alternative A: Crear una tabla separada `hce_mensajes` (y/o `hce_conversaciones`)

* **Pros:** Separación física respecto a `public.mensajes` y `public.conversaciones`.
* **Cons:** Obliga a duplicar la sincronización de `delivery_status` por `wamid` en `worker.py` (`handle_status_update`), unir dos tablas en `get_mensajes_hce` y reescribir el fallback de `TabConversacionHCE.tsx` sin necesidad de un ciclo de vida conversacional distinto (Línea 2 no tiene bandeja bidireccional).
* **Reason for Rejection:** Duplica infraestructura de sincronización de estados de entrega ya operativa en `public.mensajes`.

### Alternative B: Filtrar únicamente en Python por `metadata_json->>'line'` sin columna `linea`

* **Pros:** No requiere migración de esquema.
* **Cons:** Supabase Realtime `postgres_changes` no soporta filtros sobre columnas `JSONB`, y filtrar en Python después de `.limit()` rompe la paginación Tail-First de `obtener_mensajes_conversacion`.
* **Reason for Rejection:** No resuelve el aislamiento en Realtime ni preserva la paginación SQL.

---

## Detailed Implementation

### 1. `supabase/migrations/20261218_mensajes_linea_aislamiento.sql` (Create)
* **Type / Scope:** PostgreSQL Migration (Supabase)
* **Proposed Changes:**
  * Con `SET lock_timeout = '5s'`, agregar `linea TEXT NOT NULL DEFAULT 'linea_1'`, añadir `CHECK (linea IN ('linea_1', 'linea_2')) NOT VALID` y ejecutar `VALIDATE CONSTRAINT`.
  * Crear el índice `idx_mensajes_conv_linea_created_at` sobre `public.mensajes (conversacion_id, linea, created_at, id)`.

### 2. `backend/app/db.py` y `backend/app/agent.py` (Modify)
* **Type / Scope:** Database Helper Layer & AI Agent Context
* **Proposed Changes:**
  * En `db.py` (`guardar_mensaje`): agregar `linea: str = "linea_1"`, lanzar `ValueError` si `linea not in ("linea_1", "linea_2")`, persistir `"linea": linea` en `public.mensajes` y ejecutar `UPDATE public.conversaciones` solo cuando `linea == "linea_1"`.
  * En `db.py` (`obtener_mensajes_conversacion`): agregar `.eq("linea", "linea_1")` en ambas ramas (lectura completa y paginación Tail-First).
  * En `agent.py`: agregar `.eq("linea", "linea_1")` al consultar `mensajes` para el contexto del bot.

### 3. `backend/app/services/prescripciones_service.py` (Modify)
* **Type / Scope:** Prescriptions Domain Service
* **Proposed Changes:**
  * En `despachar_prescripcion_whatsapp(...)`: pasar `linea="linea_2"` a `guardar_mensaje(...)` manteniendo `"line": "estudios"` en `metadata_json`.

### 4. `backend/app/services/historia_oftalmo_service.py` (Modify)
* **Type / Scope:** Ophthalmology HCE Domain Service
* **Proposed Changes:**
  * En `enviar_lote_estudios_whatsapp(...)`: pasar `linea="linea_2"` a `guardar_mensaje(...)` manteniendo `"line": "estudios"` en `metadata_json`.
  * En `despachar_comunicacion_hce(...)`: eliminar el fallback a `WhatsAppCloudClient(line="quirurgico")`, lanzar `ValueError("Línea 2 de WhatsApp (Estudios) no configurada.")` antes de `guardar_mensaje` cuando falta `wa_client.phone_number_id`, y pasar `linea="linea_2"` a `guardar_mensaje(...)`.
  * En `get_mensajes_hce(...)`: aplicar el filtro PostgREST `.or_("linea.eq.linea_2,metadata_json->>line.eq.estudios,metadata_json->>origen.eq.hce,metadata_json->>modulo.eq.historia_oftalmo,metadata_json->>linea_emision.in.(estudios_informativa,estudios),metadata_json->>tipo_comunicacion.not.is.null")` y mantener el criterio Python `es_hce` incluyendo `msg.get("linea") == "linea_2" or meta.get("line") == "estudios"`.

### 5. `backend/app/services/whatsapp_cloud/worker.py` (Modify)
* **Type / Scope:** Meta Cloud API Inbound Worker
* **Proposed Changes:**
  * En `handle_estudios_line_inbound_message(...)`: retornar sin acciones antes de `mark_as_read` cuando `msg_type in ("reaction", "unsupported", "system", "sticker")`.

### 6. `frontend/src/components/chat/chatTypes.ts` (Modify)
* **Type / Scope:** TypeScript Chat Types
* **Proposed Changes:**
  * Agregar `linea?: 'linea_1' | 'linea_2'` en la interfaz `Mensaje`.

### 7. `frontend/src/context/ChatInboxContext.tsx`, `frontend/src/components/ChatInbox.tsx` y `frontend/src/components/Navigation.tsx` (Modify)
* **Type / Scope:** Line 1 Chat Inbox & Unread Metrics
* **Proposed Changes:**
  * En `ChatInboxContext.tsx` y `Navigation.tsx`: suscripciones `postgres_changes` sobre `public.mensajes` con `filter: 'linea=eq.linea_1'`, guarda temprana `linea === 'linea_2'` en callbacks e ignorar eventos de `conversaciones` cuando `ultimo_mensaje === null`.
  * En `ChatInbox.tsx`: agregar `.eq('linea', 'linea_1')` en las dos consultas fallback directas a `mensajes`.

### 8. `frontend/src/components/historia-clinica/tabs/TabConversacionHCE.tsx` (Modify)
* **Type / Scope:** HCE Conversation Tab Fallback
* **Proposed Changes:**
  * Aplicar el mismo filtro PostgREST `.or_(...)` que `get_mensajes_hce` e incluir `m.linea === 'linea_2' || meta.line === 'estudios'` en el filtro del fallback directo a Supabase.

### 9. `backend/tests/test_whatsapp_linea2_aislamiento.py` (Create)
* **Type / Scope:** Backend Unit Tests (`pytest`)
* **Proposed Changes:**
  * Cubrir `guardar_mensaje(linea="linea_2")` (no actualiza `conversaciones`), `obtener_mensajes_conversacion` (filtra `linea="linea_1"`), `despachar_comunicacion_hce` (lanza `ValueError` si falta Línea 2), `get_mensajes_hce` (operador `OR` con `linea="linea_2"` y `line="estudios"`) e ignore temprano de `reaction` en `worker.py`.

### Verification Plan
* **Backend:**
  * `python -m py_compile backend/app/db.py backend/app/agent.py backend/app/services/prescripciones_service.py backend/app/services/historia_oftalmo_service.py backend/app/services/whatsapp_cloud/worker.py`
  * `pytest backend/tests/test_whatsapp_linea2_aislamiento.py -v`
* **Frontend:**
  * `npx tsc --noEmit` y `npm run build` desde `frontend/`.
