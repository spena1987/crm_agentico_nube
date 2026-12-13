# Diseño: Emisión Electrónica (QBI2 / Geclisa), PDF A5 Centrovisión y WhatsApp para Recetas de Anteojos

* **Author:** malko
* **Date:** 2026-12-13
* **Status:** Ready for Implementation

---

## Overview

Este documento define el diseño técnico para integrar las **Recetas de Anteojos** (`TabRecetasAnteojos.tsx`) con **Geclisa** (sistema de historia clínica y gestión médica de la clínica, vía `IndicacionesMedicas`) y **QBI2** (plataforma de firma electrónica médica bajo la **Ley 27.553** de receta electrónica en Argentina). Al emitir una receta, el backend genera un **PDF A5 apaisada de Centrovisión** con el código QR y link de verificación QBI2 embebidos, y lo envía al paciente por WhatsApp reutilizando las plantillas Meta existentes (`prescripcion_electronica_entrega_v1` / `prescripcion_fallback_local_v1`).

---

## The Problem

1. **Aislamiento de Geclisa y QBI2:** Actualmente `TabRecetasAnteojos.tsx` guarda las recetas únicamente en la tabla local `recetas_anteojos_oftalmo`, sin inyectarlas en `IndicacionesMedicas` de Geclisa ni firmarlas electrónicamente vía QBI2, dejando incompleta la historia clínica en Geclisa.
2. **Ausencia de envío digital con link electrónico:** No existe envío por WhatsApp desde `TabRecetasAnteojos.tsx` siguiendo el circuito de Indicaciones/Fármacos, ni entrega del PDF A5 con el diseño óptico de Centrovisión acompañado del `link_electronico` firmado.
3. **Borrado físico sin trazabilidad legal:** El historial actual permite eliminar físicamente recetas emitidas en lugar de utilizar la anulación trazable en Geclisa (`anular_prescripcion`) requerida por normativa médico-legal (Ley 26.529 / Ley 27.553).

---

## Goals

* **Emisión en Geclisa + Firma Electrónica QBI2:**
  * Requerir sesión personal activa del médico en Geclisa (`ModalSesionGeclisa`) al emitir una receta de anteojos.
  * Formatear en backend el texto estructurado de la receta (Lejos y Cerca para Ojo Derecho `OD` / Ojo Izquierdo `OI`, Distancia Nasopupilar `DNP`, Tipo de cristales, Diagnóstico, `"Medir centros"`, Indicaciones ópticas), inyectarlo en `IndicacionesMedicas` y firmarlo vía QBI2 reutilizando un `pimId` (identificador de plantilla/tipo de indicación en Geclisa) habilitado para emisión electrónica (`55` por defecto, configurable por variable de entorno).
  * Aplicar persistencia previa idempotente, contingencia local (`emitida_fallback_local`), reconciliación de timeouts y anulación en Geclisa (`anular_prescripcion`) al igual que Indicaciones y Fármacos.
* **PDF A5 Apaisada Diseño Centrovisión + Verificación QBI2:**
  * Generar siempre el PDF A5 apaisada de Centrovisión en ReportLab (`595.28 x 420.94 pt`) reutilizando el shell A5 existente, con tablas ópticas Lejos/Cerca, diagnóstico, `"Medir centros"`, indicaciones ópticas, firma/matrícula del médico y el **QR + link de verificación electrónica QBI2** embebidos (o banner de contingencia local si QBI2 falló).
* **Envío por WhatsApp:**
  * Checkbox `"Enviar por WhatsApp al emitir"` + teléfono editable (normalizado E.164) y reenvío desde el historial, reutilizando `prescripcion_electronica_entrega_v1` o `prescripcion_fallback_local_v1`, sin bloquear la emisión clínica si el despacho WhatsApp falla.

---

## Non-Goals

* No utilizar el endpoint `/api/Recetas` (vademécum farmacológico) de Geclisa para anteojos.
* No sustituir el diseño A5 de Centrovisión por el PDF plano remoto de QBI2.
* No crear nuevas plantillas Meta en WhatsApp.
* No implementar borradores delegados por secretaría (`crear_borrador` público para `receta_anteojos`) ni migrar recetas históricas de `recetas_anteojos_oftalmo` hacia Geclisa.

---

## Technical Plan

### 1. Reutilización del Motor `prescripciones_electronicas` (`tipo = 'receta_anteojos'`)

En lugar de duplicar la lógica de idempotencia, bloqueo optimista, reconciliación de timeouts, Storage y despacho WhatsApp en `historia_oftalmo_service.py`, las recetas ópticas emitidas desde `TabRecetasAnteojos` se canalizan exclusivamente a través de `prescripciones_service.py` agregando soporte para `tipo = 'receta_anteojos'`:

* **Fuente única de verdad y lectura unificada:**
  * `public.prescripciones_electronicas` es el **único destino de escritura** para recetas emitidas formalmente (`CHECK` ampliado para `'receta_anteojos'` + columna `datos_opticos_json JSONB NULL`). No se realiza escritura espejo en `recetas_anteojos_oftalmo`.
  * En `recetas_anteojos_oftalmo` se agrega `prescripcion_id UUID NULL` únicamente para vincular de forma atómica borradores rápidos creados desde `FormConsulta` al momento de emitirlos formalmente (`UPDATE ... WHERE id = :origen_id AND prescripcion_id IS NULL`), evitando doble emisión. Las filas con `prescripcion_id IS NOT NULL` no pueden borrarse físicamente.
  * `TabRecetasAnteojos`, `TabEvolucion` y `Resumen HC` leen de forma unificada las filas de `prescripciones_electronicas` (`tipo = 'receta_anteojos'`) junto con las recetas legadas de `recetas_anteojos_oftalmo` (`WHERE prescripcion_id IS NULL`, solo lectura/impresión legada).

* **Esquema canónico `datos_opticos` y normalización compartida:**
  * Contrato tipado (`DatosOpticosInput` / `DatosOpticos`):
    `{ fecha, lejos: { od: OjoOptico, oi: OjoOptico }, cerca?: { od: OjoOptico, oi: OjoOptico } | null, tipo_cristal, diagnostico?: string | null, diagnostico_auto?: string | null, observaciones?: string | null }`, donde `OjoOptico = { esf?: string, cil?: string, eje?: string, dnp?: string }`.
  * Un único helper (`_normalizar_datos_opticos`) normaliza valores (`Neutro`, `0.00`, prescripciones monoculares, ausencia de `DNP` o `Cerca`) y resuelve el diagnóstico efectivo (`diagnostico` manual si existe; caso contrario `diagnostico_auto`). Este mismo modelo alimenta tanto al texto enviado a Geclisa/QBI2 como a las tablas del PDF A5, acotando la longitud máxima aceptada por Geclisa `IndicacionesMedicas`.

* **Circuito Geclisa + QBI2 y orden transaccional:**
  * `geclisa_pim_id_anteojos` en `config_service.py` (constante por defecto `55`, con override seguro `int(...)` vía variable de entorno `GECLISA_PIM_ID_ANTEOJOS`).
  * **Persistencia previa:** `emitir_directo` persiste primero la fila en `prescripciones_electronicas` (`estado = 'borrador_pendiente'`, con `idempotency_key` y bloqueo optimista) **antes** de invocar APIs externas.
  * **Paso 1 (`IndicacionesMedicas`):** `geclisa_client.emitir_indicacion_medica_geclisa(...)` usando el token personal del médico en Geclisa -> guarda inmediatamente `geclisa_im_id`. Si Paso 1 falla (ej. token expirado o error de Geclisa antes de obtener `geclisa_im_id`), la fila permanece en `borrador_pendiente` o registra el error sin crear huérfanos en Geclisa.
  * **Paso 2 (QBI2):** `geclisa_client.emitir_prescripcion_electronica_indicacion(dto_p2, token=token)` con `pimId = geclisa_pim_id_anteojos` + `obtener_link_prescripcion_indicacion(im_id)` -> guarda `link_electronico` y `estado = 'emitida_electronica'`.
  * **Contingencia y expiración de token:** Si Paso 2 falla, falta `id_refeps` (registro federal del profesional en REFEPS) o `sexo`, o expira el token personal de Geclisa entre pasos / durante reconciliación de timeouts, la fila queda en `emitida_fallback_local` con `fallback_motivo` clasificado (error de configuración `pimId` / datos faltantes vs. timeout transitorio QBI2 / sesión expirada) para permitir reautenticación en `ModalSesionGeclisa` y reintento posterior.
  * **Funciones alcanzadas en `prescripciones_service.py`:** Se extrae la constante compartida `TIPOS_INDICACION_MEDICA = ("indicacion", "certificado", "receta_anteojos")` para `obtener_pdf_bytes`, `anular_prescripcion`, `despachar_prescripcion_whatsapp`, `_despachar_aviso_anulacion_whatsapp` y `_default_titulo`.

```mermaid
flowchart LR
    A["TabRecetasAnteojos<br/>(Sesión Geclisa + DatosOpticos)"] --> B["POST /api/prescripciones/emitir-directo<br/>Persiste borrador_pendiente (idempotency_key)"]
    B --> C["Geclisa Paso 1: IndicacionesMedicas<br/>(guarda geclisa_im_id)"]
    C --> D{"Geclisa Paso 2: QBI2<br/>(pimId=55)"}
    D -- "OK" --> E["emitida_electronica<br/>(link_electronico)"]
    D -- "Error / Timeout / Token" --> F["emitida_fallback_local<br/>(fallback_motivo)"]
    E --> G["PDF A5 Centrovisión (ReportLab)<br/>QR + Link QBI2"]
    F --> H["PDF A5 Centrovisión (ReportLab)<br/>Banner Contingencia Local"]
    G --> I{"¿enviar_whatsapp?"}
    H --> I
    I -- "Sí (electronica)" --> J["Meta: prescripcion_electronica_entrega_v1<br/>(PDF + link_electronico)"]
    I -- "Sí (fallback)" --> K["Meta: prescripcion_fallback_local_v1<br/>(PDF + 3 params)"]
    I -- "No / Error no bloqueante" --> L["Retorna prescripción + estado WA"]
```

### 2. PDF A5 Apaisada Diseño Centrovisión + QR/Link QBI2

* **Reutilización del shell A5:** `generar_pdf_receta_anteojos_a5(paciente, datos_opticos, profesional, link_electronico=None, es_fallback_local=False, fallback_motivo=None) -> bytes` en `indicaciones_pdf_service.py` reutiliza el shell A5 apaisada (`595.28 x 420.94 pt`), `onPage` (logo Centrovisión, Fecha, Historia Clínica `HC` / `nro_hc`, pie con firma/matrícula del médico) y tarjeta filiatoria de 2 filas de `generar_pdf_pedidos_estudios_a5`, mostrando `"—"` cuando `obra_social`, `plan` o `nro_afiliado` sean nulos o vacíos.
* **Disposición óptica determinística y ajuste a 1 página:**
  * Si hay datos de `Cerca`, las tablas `Visión de Lejos` y `Visión de Cerca` (columnas `Ojo | Esfera | Cilindro | Eje | DNP`) se renderizan **lado a lado**; si `Cerca` está vacío, se renderiza únicamente `Visión de Lejos` a ancho completo.
  * Bloque inferior: `Diagnóstico`, `Tipo de cristales`, `"Nota óptica: Medir centros"` e `Indicaciones ópticas`, con márgenes de cuadro (`topMargin`/`bottomMargin`) reservados para `onPage` y truncamiento/ajuste de fuente controlado para garantizar una sola página A5 sin desbordes.
* **Sello electrónico único e invalidación de caché:**
  * Cuando `link_electronico` existe, se dibuja en el pie izquierdo un código QR (`qrcode`) junto al texto `"Prescripción Electrónica Verificable"` y el `link_electronico` con anotación clicable en el PDF (truncado visualmente si excede el ancho).
  * Cuando `es_fallback_local` es verdadero, `generar_pdf_receta_anteojos_a5` renderiza un único banner compacto de contingencia local sin validez electrónica Ley 27.553 (incluyendo detalle resumido de `fallback_motivo`). En `prescripciones_service.py`, se omite `estampar_banner_fallback_pdf` para `tipo == 'receta_anteojos'` para evitar doble estampado.
  * En `_resolver_pdf_indicacion`: para `'receta_anteojos'` **siempre** se genera este PDF de Centrovisión. El objeto en Supabase Storage (`prescripciones-pdfs`) se versiona por estado (`recetas-anteojos/{prescripcion_id}_{estado}.pdf`), garantizando que una transición (`emitida_fallback_local` → `emitida_electronica` o `*` → `anulada`) nunca sirva un PDF previo; además se bloquean descarga normal y reenvío WhatsApp si `estado == 'anulada'`.

### 3. Envío por WhatsApp (`despachar_prescripcion_whatsapp`)

* Mapear `'receta_anteojos'` -> `tipo_label = "Receta de Anteojos"`.
* **Aislamiento de fallas:** Tanto el upload a Storage como el despacho por Meta Cloud API se ejecutan como efectos secundarios post-commit con timeout HTTP acotado; un fallo en WhatsApp registra el error/estado (`whatsapp_error`) pero **no revierte ni falla** la respuesta de emisión clínica, permitiendo reintento desde el historial.
* Normalizar el teléfono editable a formato E.164 antes de enviar y registrar destinatario + `wamid` en el log de despacho.
* Plantillas utilizadas:
  * `estado == 'emitida_electronica'`: `prescripcion_electronica_entrega_v1` (`HEADER: DOCUMENT` PDF A5 + `{{1}} paciente`, `{{2}} "Receta de Anteojos"`, `{{3}} medico`, `{{4}} link_electronico`).
  * `estado == 'emitida_fallback_local'`: `prescripcion_fallback_local_v1` (`HEADER: DOCUMENT` PDF A5 + `{{1}} paciente`, `{{2}} "Receta de Anteojos"`, `{{3}} medico`).

### 4. Interfaz Clínica y Anulación en Geclisa (Frontend)

* `TabRecetasAnteojos.tsx` integra indicador/botón de sesión Geclisa (`ModalSesionGeclisa`), checkbox `"Enviar por WhatsApp al emitir"` con teléfono editable y envío vía `prescripcionesApi.emitirDirecto`.
* El historial del tab renderiza `<HistorialPrescripcionesPaciente soloTipos={['receta_anteojos']} ... />` con acciones de descarga PDF A5, copia/apertura de `link_electronico`, reenvío WhatsApp, reintento QBI2 (si quedó en contingencia) y **Anular en Geclisa** (`anular_prescripcion`), manteniendo las recetas legadas sin `prescripcion_id` en sección/modo solo lectura.

---

## Alternatives Considered

### Alternative A: Construir un segundo motor Geclisa/QBI2/WhatsApp separado dentro de `historia_oftalmo_service.py` sobre `recetas_anteojos_oftalmo`
* **Pros:** Mantiene separadas las tablas `recetas_anteojos_oftalmo` y `prescripciones_electronicas`.
* **Cons:** Duplica idempotencia (`idempotency_key`), bloqueo optimista, reconciliación de timeouts QBI2, almacenamiento en Storage, anulación en Geclisa y despacho WhatsApp.
* **Reason for Rejection:** Reutilizar `prescripciones_electronicas` con `tipo = 'receta_anteojos'` aprovecha el circuito existente de Indicaciones y Fármacos y mantiene una única fuente de verdad.

### Alternative B: Devolver el PDF plano generado por QBI2 al emitir electrónicamente
* **Pros:** No requiere construir tablas ópticas en ReportLab.
* **Cons:** Pierde el diseño visual propio de Centrovisión, las tablas estructuradas de Lejos/Cerca, el formato A5 apaisada y la nota `"Medir centros"`.
* **Reason for Rejection:** El paciente debe recibir el PDF con el diseño de Centrovisión junto con el link/QR de la prescripción firmada electrónicamente.

### Alternative C: Usar un `pimId` nuevo específico sin validar si existe en Geclisa
* **Pros:** Permite separar el tipo de plantilla en Geclisa si se crea una nueva.
* **Cons:** Bloquearía la firma electrónica en QBI2 (`emitida_fallback_local`) hasta que alguien configure una nueva plantilla en Geclisa.
* **Reason for Rejection:** Utilizar por defecto un `pimId` ya habilitado para emisión electrónica (`55`), manteniendo override por variable de entorno.

---

## Detailed Implementation

### 1. `supabase/migrations/20261217_prescripciones_receta_anteojos_qbi2.sql` (Create)
* **Type / Scope:** PostgreSQL Migration (Supabase)
* **Proposed Changes:**
  * Eliminar de forma segura el `CHECK` inline existente sobre `tipo` en `public.prescripciones_electronicas` (`DROP CONSTRAINT IF EXISTS prescripciones_electronicas_tipo_check` / lookup en `pg_constraint`) y crear el nuevo `CHECK (tipo IN ('receta', 'indicacion', 'certificado', 'receta_anteojos'))`.
  * Agregar `datos_opticos_json JSONB NULL` en `public.prescripciones_electronicas`.
  * Agregar `prescripcion_id UUID NULL REFERENCES public.prescripciones_electronicas(id) ON DELETE SET NULL` en `public.recetas_anteojos_oftalmo` para vincular borradores previos de `FormConsulta` al emitirse formalmente.

### 2. `backend/app/services/config_service.py` (Modify)
* **Type / Scope:** Configuration Service
* **Proposed Changes:**
  * Definir `geclisa_pim_id_anteojos = 55` en `get_prescripciones_config()` con parseo seguro `int(...)` de la variable de entorno `GECLISA_PIM_ID_ANTEOJOS` (fallback a `55` si está vacía o no es numérica).

### 3. `backend/app/services/indicaciones_pdf_service.py` (Modify)
* **Type / Scope:** Python ReportLab PDF Generator
* **Proposed Changes:**
  * Extraer/reutilizar el shell A5 apaisada (`onPage` Centrovisión, tarjeta filiatoria con `"—"` para campos nulos/vacíos, cache de logo/firma) de `generar_pdf_pedidos_estudios_a5`.
  * Implementar `generar_pdf_receta_anteojos_a5(paciente, datos_opticos, profesional, link_electronico=None, es_fallback_local=False, fallback_motivo=None) -> bytes` consumiendo el normalizador óptico compartido, con tablas Lejos/Cerca lado a lado (o solo Lejos a ancho completo), bloque inferior acotado a 1 página, QR (`qrcode[pil]`, ya presente en `backend/requirements.txt`) + `link_electronico` clicable, o banner único de contingencia local.

### 4. `backend/app/routers/prescripciones.py` y `backend/app/services/prescripciones_service.py` (Modify)
* **Type / Scope:** FastAPI Router & Prescriptions Domain Service
* **Proposed Changes:**
  * En `prescripciones.py`: definir el modelo Pydantic `DatosOpticosInput` y agregar `datos_opticos: Optional[DatosOpticosInput] = None` y `origen_receta_oftalmo_id: Optional[str] = None` en `EmitirDirectoRequest` (sin abrir `BorradorCreateRequest` público para `receta_anteojos`).
  * En `prescripciones_service.py`:
    * Definir `TIPOS_INDICACION_MEDICA = ("indicacion", "certificado", "receta_anteojos")` y actualizar `obtener_pdf_bytes`, `anular_prescripcion`, `despachar_prescripcion_whatsapp`, `_despachar_aviso_anulacion_whatsapp` y `_default_titulo` (y permitir `'receta_anteojos'` en creación interna desde `emitir_directo`).
    * Implementar `_normalizar_datos_opticos` y `_formatear_texto_receta_anteojos(datos_opticos)` truncando observaciones si el texto completo supera los `1800` caracteres (margen seguro para `IndicacionesMedicas` en Geclisa).
    * En `emitir_directo` para `tipo == 'receta_anteojos'`: persistir `borrador_pendiente` antes de Geclisa Paso 1, asignar `geclisa_pim_id` (`cfg["geclisa_pim_id_anteojos"]`) y `titulo_documento = "PRESCRIPCIÓN ÓPTICA DE ANTEOJOS"`, ejecutar `_emitir_indicacion_o_certificado_geclisa`, vincular `origen_receta_oftalmo_id` si se proveyó, y aislar errores de Storage/WhatsApp como advertencia no fatal.
    * En `_resolver_pdf_indicacion`: hidratar `paciente` (incluyendo `nro_hc`) y `profesional` (incluyendo `firma_url`) cuando `physician`/`pac_ctx` sean `None`, invocar `generar_pdf_receta_anteojos_a5` pasando `datos_opticos=row.get("datos_opticos_json") or {}` y `fallback_motivo=row.get("fallback_motivo")`, y guardar el PDF versionado por estado en Storage (`recetas-anteojos/{prescripcion_id}_{estado}.pdf`). Además, omitir `estampar_banner_fallback_pdf` para `'receta_anteojos'` en `_emitir_indicacion_o_certificado_geclisa` y `obtener_pdf_bytes`.
    * En `despachar_prescripcion_whatsapp`: mapear `'receta_anteojos'` -> `"Receta de Anteojos"`, normalizar teléfono E.164 y bloquear envíos cuando `estado == 'anulada'`.

### 5. `frontend/src/lib/prescripcionesApi.ts` (Modify)
* **Type / Scope:** Frontend API Client
* **Proposed Changes:**
  * Ampliar `TipoPrescripcion` con `'receta_anteojos'`, definir la interfaz `DatosOpticos`, agregar `datos_opticos_json?: DatosOpticos` en `PrescripcionElectronica` y `datos_opticos?: DatosOpticos` + `origen_receta_oftalmo_id?: string` en el payload de `emitirDirecto`.

### 6. `frontend/src/components/historia-clinica/tabs/TabRecetasAnteojos.tsx`, `frontend/src/components/prescripciones/HistorialPrescripcionesPaciente.tsx` y `frontend/src/components/ModalHistoriaClinica.tsx` (Modify)
* **Type / Scope:** React Clinical UI & Parent Wiring
* **Proposed Changes:**
  * En `HistorialPrescripcionesPaciente.tsx`: tipar `soloTipos?: TipoPrescripcion[]` y agregar el mapa `TIPO_LABEL: Record<TipoPrescripcion, string>` con `'receta_anteojos': 'Anteojos'`.
  * En `ModalHistoriaClinica.tsx`: pasar contexto de consulta, prescripciones, sesión Geclisa y callbacks de refresh/login a `<TabRecetasAnteojos>`.
  * En `TabRecetasAnteojos.tsx`: integrar estado/login Geclisa, envío por `prescripcionesApi.emitirDirecto` con WhatsApp opcional (mostrando advertencia no fatal si falla solo el WhatsApp o banner si quedó en `emitida_fallback_local`), e historial unificado vía `<HistorialPrescripcionesPaciente soloTipos={['receta_anteojos']} />` más lectura legada de `recetas_anteojos_oftalmo` filtradas por `!r.prescripcion_id`.

### Verification Plan
* **Backend:**
  * `python -m py_compile backend/app/services/config_service.py backend/app/services/indicaciones_pdf_service.py backend/app/services/prescripciones_service.py backend/app/routers/prescripciones.py`
  * `pytest backend/tests/test_prescripciones_receta_anteojos.py` cubriendo: `_normalizar_datos_opticos` y `_formatear_texto_receta_anteojos`, generación de PDF A5 `generar_pdf_receta_anteojos_a5` (1 página, QR con link y banner único sin doble estampado), invalidación/versionado de caché Storage en `emitida_fallback_local` → `emitida_electronica` y `anular_prescripcion`, aislamiento no bloqueante ante falla de WhatsApp, y `despachar_prescripcion_whatsapp` con `link_electronico`.
* **Frontend:**
  * `npx tsc --noEmit` y `npm run build` desde `frontend/`.
