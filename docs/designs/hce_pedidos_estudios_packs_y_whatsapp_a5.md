# Diseño: Catálogo Maestro de Estudios, Packs por Prestador y Envío A5 por WhatsApp

* **Author:** malko
* **Date:** 2026-12-13
* **Status:** Ready for Implementation

---

## Overview

Este documento define el diseño técnico para reemplazar las listas fijas de estudios y packs en la pestaña **Pedidos Estudios** de la Historia Clínica Oftalmológica (HCE) por un catálogo maestro editable y paquetes configurables por prestador médico desde **Ajustes > Historia Clínica Oftalmológica** (exclusivo para administradores `admin` / `superadmin`). Además, incorpora etiquetas completas de lateralidad (`Ambos ojos`, `Ojo derecho`, `Ojo izquierdo`) y un flujo de emisión con envío por WhatsApp de un único PDF multipágina en formato A5 apaisada, reutilizando el motor ReportLab existente con un diseño compacto para la clínica **Centrovisión**.

---

## The Problem

1. **Listas rígidas e inconsistentes:** El catálogo de estudios individuales (`ESTUDIOS`) y los packs quirúrgicos (`PRESETS`) están definidos en código (`catalogos.ts`) con nombres desalineados entre sí (por ejemplo, `Campo visual computarizado` vs `CVC (campo visual computarizado)`). Los administradores no pueden crear, editar ni eliminar estudios individuales con texto precargable, ni gestionar paquetes propios por médico.
2. **Falta de personalización por prestador médico:** Distintos oftalmólogos solicitan estudios y textos diferentes para un mismo diagnóstico o cirugía. Hoy todos los médicos ven la misma lista de packs en `Pedidos Estudios`, sin soporte para asignación por profesional ni herencia desde un médico titular (`medico_titular_id`).
3. **Abreviaturas y ausencia de envío digital en Pedidos Estudios:** El selector de ojo muestra `AO / OD / OI` en lugar de `Ambos ojos / Ojo derecho / Ojo izquierdo`. Al emitir órdenes (1 por estudio con `lote_id`), no existe envío automático por WhatsApp como en Indicaciones y Recetas, y la impresión actual depende del navegador sin generar un PDF multipágina compacto en A5 apaisada. Además, los catálogos previos guardados en un único JSON de `hce_config_catalogos` pueden generar conflictos de concurrencia (`409`) entre administradores cuando se editan en paralelo.

---

## Goals

* **Administración exclusiva (Admin-Only estricto: rol `admin` / `superadmin`) en `Ajustes > Historia Clínica Oftalmológica`:**
  * CRUD completo del catálogo maestro de estudios (`nombre`, `activo`, `orden`, `texto_default`).
  * CRUD completo de packs de estudios (`nombre`, `activo`, estudios asociados por ID referencial, `diagnostico_default`, `observaciones_default`).
  * Asignación y personalización de packs por prestador médico (`usuarios_perfil`), con switch explícito `hereda_packs_titular` y fallback controlado a los packs generales de la clínica.
* **Experiencia clínica en `TabPedidosEstudios.tsx`:**
  * Selector de lateralidad con etiquetas completas (`Ambos ojos`, `Ojo derecho`, `Ojo izquierdo`).
  * Visibilidad exclusiva de los packs efectivos asignados al prestador logueado (o heredados / generales según la matriz de resolución).
  * Combinación clara entre el texto propio de cada estudio seleccionado (`texto_estudio`) y las observaciones agregadas por el médico (`observaciones`), guardando snapshot inmutable al emitir.
  * Patrón WhatsApp al emitir: checkbox `"Enviar por WhatsApp al emitir"` (activado por defecto) + teléfono editable (inicializado desde `paciente.telefono` sin sobrescribir el perfil del paciente) + historial agrupado por `lote_id` con descarga de PDF multipágina y reenvío por WhatsApp.
* **PDF Multipágina A5 Apaisada (Única Fuente de Verdad):**
  * Generación en backend mediante ReportLab (`595.28 x 420.94 pt`, 1 orden/estudio por página cuando el contenido entra en A5, con encabezado y pie fijados por `onPage`) optimizando márgenes y tarjeta filiatoria para eliminar espacios vacíos excesivos, reutilizable tanto para WhatsApp como para impresión/descarga.

---

## Non-Goals

* No integrar pedidos de estudios con firma electrónica **REFEPS** (Registro Federal de Profesionales de la Salud) ni con el sistema externo **Geclisa** (no hay emisión ni anulación REFEPS/Geclisa para órdenes internas de estudios).
* No modificar el diseñador visual de `IndicacionesTemplateDesignerCard` ni otros catálogos no relacionados de HCE (motivos, antecedentes, medicación).
* No permitir que médicos no-administradores editen packs o estudios maestros desde la historia clínica ni desde Ajustes.
* No crear ni aprobar plantillas dentro de Meta Business Manager desde el CRM (se utiliza ventana 24h abierta o la plantilla configurada en Meta para la línea `estudios`).

---

## Technical Plan

### 1. Modelo de Datos y Matriz de Herencia por Prestador

Se separan los datos en tablas normalizadas con llaves foráneas reales (evitando `409` entre configuraciones de distintos prestadores y manteniendo integridad referencial al editar estudios):

1. **Catálogo Maestro de Estudios (`hce_estudios_maestro`):**
   * `id` (`UUID PK`), `nombre` (`TEXT NOT NULL`), `texto_default` (`TEXT NOT NULL DEFAULT ''`), `orden` (`INT`), `activo` (`BOOLEAN DEFAULT true`), `updated_at`, `updated_by`.
   * Baja únicamente lógica (`activo = false`). Al resolver un pack, los estudios con `activo = false` se filtran automáticamente de los ítems activos del pack.

2. **Packs de Estudios (`hce_estudios_packs`) y Tabla Puente (`hce_estudios_pack_items`):**
   * `hce_estudios_packs`: `id` (`UUID PK`), `prestador_usuario_id` (`UUID NULL REFERENCES usuarios_perfil(id) ON DELETE CASCADE` — `NULL` representa los **packs generales de la clínica**), `nombre` (`TEXT NOT NULL`), `diagnostico_default` (`TEXT NOT NULL DEFAULT ''`), `observaciones_default` (`TEXT NOT NULL DEFAULT ''`), `orden` (`INT`), `activo` (`BOOLEAN DEFAULT true`), `updated_at`, `updated_by`.
   * `hce_estudios_pack_items`: `(pack_id UUID REFERENCES hce_estudios_packs(id) ON DELETE CASCADE, estudio_id UUID REFERENCES hce_estudios_maestro(id) ON DELETE RESTRICT, orden INT NOT NULL DEFAULT 0, PRIMARY KEY (pack_id, estudio_id))`.

3. **Switch Explícito de Herencia en `usuarios_perfil` y Matriz de Resolución (`resolve_effective_packs(user_id)`):**
   * Columna `hereda_packs_titular BOOLEAN NOT NULL DEFAULT true` en `public.usuarios_perfil`.
   * La herencia es estrictamente de **1 salto (`1-hop`)** sobre `medico_titular_id` (no recursiva) y distingue **"tiene >= 1 fila configurada en `hce_estudios_packs` (activa o inactiva)"** vs **"tiene 0 filas"**:
     * **Caso A (`hereda_packs_titular = false`):**
       * Si el usuario tiene `>= 1` fila propia: devolver únicamente sus filas con `activo = true` (si todas están inactivas, devuelve `[]`).
       * Si el usuario tiene `0` filas propias y `medico_titular_id IS NOT NULL`: devolver `[]` (desactivó herencia explícitamente sin definir packs propios).
       * Si el usuario tiene `0` filas propias y `medico_titular_id IS NULL`: fallback a packs generales (`prestador_usuario_id IS NULL AND activo = true`).
     * **Caso B (`hereda_packs_titular = true` y `medico_titular_id IS NOT NULL`):**
       * Se evalúa el titular (1-hop) ignorando filas propias del colaborador: si el titular tiene `>= 1` fila (activa o inactiva), devolver las filas `activo = true` del titular; si el titular tiene `0` filas, fallback a packs generales (`prestador_usuario_id IS NULL AND activo = true`).
     * **Caso C (`hereda_packs_titular = true` y `medico_titular_id IS NULL`, o sin `usuarios_perfil`):**
       * Si el usuario tiene `>= 1` fila propia, devolver sus `activo = true`; si tiene `0` filas, fallback a packs generales (`prestador_usuario_id IS NULL AND activo = true`).

### 2. Snapshot Histórico, Flujo de Emisión y Despacho WhatsApp

```mermaid
flowchart LR
    A["TabPedidosEstudios<br/>(Ambos ojos / Ojo derecho / Ojo izquierdo)"] --> B["POST /api/oftalmo/{paciente_id}/pedidos-estudios<br/>({ pedidos, enviar_whatsapp, telefono_confirmado })"]
    B --> C["Persistir lote en pedidos_estudios_oftalmo<br/>(snapshot estudio, texto_estudio, observaciones, profesional)"]
    C --> D["Retornar { success, lote_id, pedidos }"]
    C --> E{"¿enviar_whatsapp?"}
    E -- "Sí (no bloqueante)" --> F["Generar PDF multipágina A5 (ReportLab)<br/>WhatsAppCloudClient(line='estudios')"]
    F --> G{"¿Ventana 24h abierta?"}
    G -- "Sí" --> H["send_document_by_id directo"]
    G -- "No / #131047" --> I["Plantilla Meta HEADER:DOCUMENT<br/>(o registrar whatsapp_error no fatal)"]
```

* **Desacoplamiento transaccional:** El guardado del lote en `pedidos_estudios_oftalmo` se confirma primero en PostgreSQL con su `lote_id` y snapshot del médico emisor (`profesional_user_id`, `profesional_nombre`, `profesional_matricula`, `estudio_nombre`, `texto_estudio`). Si falla WhatsApp (credenciales faltantes en `get_whatsapp_estudios_credentials()`, teléfono inválido tras `normalize_phone_number`/`normalize_to_meta_e164`, o falta de plantilla aprobada en Meta), la orden **no** se revierte: se registra `whatsapp_status = 'error'` + `whatsapp_error` y el usuario puede reintentar desde el historial.
* **Contrato WhatsApp (`line="estudios"`):** Se verifica `check_patient_24h_window(telefono_e164)`. Si está abierta, se envía el PDF multipágina directamente con `upload_media_bytes` + `send_document_by_id` (cerrando el cliente en `finally: await client.close()`). Si la ventana de 24h está cerrada (o Meta devuelve `#131047`), se utiliza la plantilla Meta con `HEADER: DOCUMENT` configurada para la línea `estudios` (`WHATSAPP_ESTUDIOS_TEMPLATE_NAME`, por defecto `estudios_medicos_entrega_v1` con parámetros `[paciente_nombre, resumen_estudios, fecha]`; si no está configurada/aprobada en Meta, registra error claro sin reenviar textos de recetas).

### 3. Optimización del PDF A5 Apaisada (595.28 × 420.94 pt)

El generador reutiliza `indicaciones_pdf_service.py` (`media_a4_horizontal`, `obtener_o_cachear_logo_local`, `obtener_o_cachear_firma_local`, `formatear_dni`), evitando un generador duplicado:
* **Encabezado y pie fijos mediante `onPage`:** Encabezado en una sola banda (logo Centrovisión a la izquierda + Fecha e Historia Clínica `nro_hc` a la derecha) y pie compacto en la banda inferior (nota `"Resumen informativo — no reemplaza copia certificada de HCE"` a la izquierda + firma y matrícula del snapshot del profesional a la derecha), evitando firmas huérfanas en hojas en blanco si un texto largo desborda.
* **Tarjeta filiatoria compacta en 2 filas:** `Paciente | DNI | Historia Clínica` y `Obra Social | Plan | Nro Afiliado` (consultando `pacientes` con fallback seguro si `nro_afiliado` no existe).
* **Cuerpo de cada orden (1 página por estudio del lote):** Título del estudio (`estudio_nombre`), lateralidad legible (`Ambos ojos` / `Ojo derecho` / `Ojo izquierdo`), Diagnóstico, bloque `texto_estudio` (si existe) y bloque `Observaciones` del médico.

### 4. Endpoints Backend y Autorización (RBAC)

* `GET /api/oftalmo/estudios-config/efectivos` *(usuario autenticado `Depends(get_current_user)`)*: retorna `{ estudios_maestro, packs_efectivos, origen_packs }`.
* `GET /api/oftalmo/estudios-config/admin`, `PUT /api/oftalmo/estudios-config/maestro`, `PUT /api/oftalmo/estudios-config/packs` *(Admin-Only estricto: rol `admin` o `superadmin` alineado con `usePermissions().isAdmin`, rechazando con `403` a no-administradores; `PUT` con `expected_updated_at` para control optimista `409`)*.
* `POST /api/oftalmo/{paciente_id}/pedidos-estudios` *(requiere `Depends(get_current_user)` y permiso clínico)*: acepta `{ pedidos, enviar_whatsapp, telefono_confirmado }` (retrocompatible con lista directa), persiste snapshot + `profesional_user_id` y ejecuta despacho WhatsApp opcional.
* `GET /api/oftalmo/pedidos-estudios/lote/{lote_id}/pdf` y `POST /api/oftalmo/pedidos-estudios/lote/{lote_id}/reenviar-whatsapp` *(requieren `Depends(get_current_user)` y validan pertenencia del `lote_id` al paciente/clínica autorizada para evitar IDOR)*.

---

## Alternatives Considered

### Alternative A: Mantener catálogo maestro y packs por prestador dentro del JSON `packs_estudios` en `hce_config_catalogos`
* **Pros:** No requiere nuevas tablas ni endpoints dedicados; reutiliza `GET/PUT /api/oftalmo/config/{clave}`.
* **Cons:** Un único JSON crece linealmente por cantidad de médicos, provoca conflictos `409` cuando dos administradores editan distintos prestadores en paralelo y rompe las referencias cuando se renombra o desactiva un estudio maestro porque los packs guardan strings sueltos en lugar de IDs.
* **Reason for Rejection:** Rejected by author: separar `hce_estudios_maestro`, `hce_estudios_packs` y `hce_estudios_pack_items` evita colisiones entre médicos y mantiene integridad referencial.

### Alternative B: Generar el PDF en el navegador (`PrintTemplates.tsx` / `jspdf`) y subirlo al backend para WhatsApp
* **Pros:** Reutiliza el HTML actual de `PrintTemplates.tsx`.
* **Cons:** Mantiene dos plantillas divergentes (CSS del navegador vs servidor), produce archivos más pesados y obliga a subir blobs desde el cliente antes de despachar por WhatsApp.
* **Reason for Rejection:** Rejected by author: generar el PDF multipágina A5 apaisada en ReportLab en el backend unifica la impresión y el envío por WhatsApp en una sola fuente de verdad.

### Alternative C: Enviar 1 mensaje de WhatsApp con 1 PDF por cada estudio solicitado
* **Pros:** El paciente recibe cada orden ya separada en un archivo individual.
* **Cons:** Al pedir un pack de 5 estudios envía 5 mensajes seguidos al paciente, aumenta la latencia y consume 5 veces más llamadas a la API de Meta.
* **Reason for Rejection:** Rejected by author: el paciente debe recibir un único PDF multipágina A5 apaisada (1 estudio por página) por lote emitido.

### Alternative D: Deducir herencia del titular simplemente cuando `packs.length === 0`
* **Pros:** Evita agregar una columna booleana en `usuarios_perfil`.
* **Cons:** Si un administrador desactiva o quita todos los packs de un colaborador para que no vea ninguno, el sistema interpretaría `0 packs` como "sin configuración" y volvería a mostrarle los del titular.
* **Reason for Rejection:** Rejected by author: se requiere un switch explícito (`hereda_packs_titular`) en `usuarios_perfil`.

---

## Detailed Implementation

### 1. `supabase/migrations/20261215_hce_estudios_maestro_packs_y_whatsapp.sql` (Create)
* **Type / Scope:** PostgreSQL Migration (Supabase)
* **Proposed Changes:**
  * Crear `public.hce_estudios_maestro`, `public.hce_estudios_packs` (con `updated_at`, `updated_by`) y `public.hce_estudios_pack_items` (`ON DELETE RESTRICT` hacia `hce_estudios_maestro`) con RLS (`SELECT` autenticado, `ALL` service_role).
  * Agregar `hereda_packs_titular BOOLEAN NOT NULL DEFAULT true` en `public.usuarios_perfil`.
  * Agregar en `public.pedidos_estudios_oftalmo`: `profesional_user_id UUID NULL`, `profesional_nombre TEXT NULL`, `profesional_matricula TEXT NULL`, `estudio_nombre TEXT NULL`, `texto_estudio TEXT NULL`, `whatsapp_status TEXT NULL`, `whatsapp_enviado_en TIMESTAMPTZ NULL`, `whatsapp_telefono TEXT NULL`, `whatsapp_error TEXT NULL`.
  * Sembrar idempotentemente los estudios maestros iniciales (unificando variantes duplicadas) y los 8 packs generales iniciales (`prestador_usuario_id IS NULL`).

### 2. `backend/app/services/historia_oftalmo_service.py` (Modify)
* **Type / Scope:** Python FastAPI Service
* **Proposed Changes:**
  * Agregar `_is_strict_admin(user_id)` verificando rol `admin`/`superadmin`.
  * Implementar `get_estudios_config_efectivos(user_id)` siguiendo la matriz de herencia 1-hop (distinguiendo filas existentes vs 0 filas).
  * Implementar `get_estudios_config_admin()`, `save_estudios_maestro(items, expected_updated_at, user_id)` y `save_estudios_packs(prestador_usuario_id, packs, hereda_packs_titular, expected_updated_at, user_id)` con control optimista `409`.
  * Actualizar `save_pedidos_estudios(...)` para aceptar `{ pedidos, enviar_whatsapp, telefono_confirmado }` o `List`, guardar snapshot del estudio y del médico emisor (`profesional_user_id`, `profesional_nombre`, `profesional_matricula`), y ejecutar el despacho WhatsApp no bloqueante.
  * Implementar `generar_pdf_lote_estudios(lote_id, caller_user)` (con validación de acceso y lectura segura de `pacientes` sin fallar si falta `nro_afiliado`) y `enviar_lote_estudios_whatsapp(lote_id, telefono, caller_user)` usando `WhatsAppCloudClient(line="estudios")` (`check_patient_24h_window` + `send_document_by_id` o plantilla Meta configurada + `await client.close()` en `finally`).

### 3. `backend/app/services/indicaciones_pdf_service.py` (Modify)
* **Type / Scope:** Python ReportLab PDF Generator
* **Proposed Changes:**
  * Agregar `generar_pdf_pedidos_estudios_a5(paciente, pedidos, profesional)` sobre `media_a4_horizontal` (`595.28 x 420.94 pt`) usando callbacks `onPage` para encabezado/pie fijos, tarjeta filiatoria compacta de 2 filas, lateralidad en texto completo (`Ambos ojos` / `Ojo derecho` / `Ojo izquierdo`), `texto_estudio` + `observaciones` y salto de página por cada orden del lote.

### 4. `backend/app/main.py` (Modify)
* **Type / Scope:** FastAPI Endpoints
* **Proposed Changes:**
  * Exponer `GET /api/oftalmo/estudios-config/efectivos` (`Depends(get_current_user)`).
  * Exponer `GET /api/oftalmo/estudios-config/admin`, `PUT /api/oftalmo/estudios-config/maestro` y `PUT /api/oftalmo/estudios-config/packs` con verificación estricta Admin-Only (`403` si no es admin/superadmin, `409` en conflicto optimista).
  * Actualizar `POST /api/oftalmo/{paciente_id}/pedidos-estudios` con `Depends(get_current_user)` y exponer `GET /api/oftalmo/pedidos-estudios/lote/{lote_id}/pdf` y `POST /api/oftalmo/pedidos-estudios/lote/{lote_id}/reenviar-whatsapp` validando acceso al paciente del lote.

### 5. `frontend/src/components/historia-clinica/types.ts` y `catalogos.ts` (Modify)
* **Type / Scope:** TypeScript Types & Constants
* **Proposed Changes:**
  * Definir `EstudioMaestroItem`, `EstudioPackItem`, `EstudiosConfigEfectiva` y campos `whatsapp_status`, `whatsapp_enviado_en`, `whatsapp_telefono`, `whatsapp_error` en `PedidoEstudio`.
  * Agregar `formatOjoLabel('AO' | 'OD' | 'OI')` -> `'Ambos ojos' | 'Ojo derecho' | 'Ojo izquierdo'` y mantener `ESTUDIOS`/`PRESETS` solo como fallback inicial.

### 6. `frontend/src/components/settings/HceConfigSettingsCard.tsx` (Modify)
* **Type / Scope:** React Settings UI (Admin-Only)
* **Proposed Changes:**
  * Retirar la entrada legada `{ clave: 'packs_estudios' }` de `CATALOGOS_LABELS` para evitar doble editor.
  * Renderizar la nueva pestaña/sección **Estudios y Packs por Prestador** únicamente cuando `isAdmin` es `true`.
  * Incluir sub-sección **Catálogo Maestro de Estudios** (CRUD + `texto_default` + orden + baja lógica) y sub-sección **Packs por Prestador** (selector `Packs Generales de Clínica` o médico, switch explícito `Heredar packs del titular` si posee `medico_titular_id`, y CRUD completo de packs con multi-selección desde el catálogo maestro).

### 7. `frontend/src/components/historia-clinica/tabs/TabPedidosEstudios.tsx` y `frontend/src/components/ModalHistoriaClinica.tsx` (Modify)
* **Type / Scope:** React Clinical UI & Parent Wiring
* **Proposed Changes:**
  * En `frontend/src/components/ModalHistoriaClinica.tsx`: cargar `/api/oftalmo/estudios-config/efectivos`, pasarlo a `TabPedidosEstudios`, enviar `{ pedidos, enviar_whatsapp, telefono_confirmado }` en `handleAddPedidosEstudios` (eliminando el fallback silencioso sin `lote_id` ante errores), y abrir `/api/oftalmo/pedidos-estudios/lote/{lote_id}/pdf` al imprimir.
  * En `frontend/src/components/historia-clinica/tabs/TabPedidosEstudios.tsx`:
    * Desestructurar `paciente` para inicializar el teléfono WhatsApp; usar etiquetas `Ambos ojos` (`AO`), `Ojo derecho` (`OD`), `Ojo izquierdo` (`OI`).
    * Renderizar packs efectivos del prestador logueado y estudios activos del catálogo maestro; mantener match flexible de CVC (`campo visual` / `\bcvc\b`) para `Rx manifiesta`.
    * Mostrar el `texto_default` de cada estudio seleccionado combinado con las `observaciones` del médico.
    * Replicar el bloque WhatsApp de `frontend/src/components/prescripciones/CompositorIndicacionCertificado.tsx` (checkbox `Enviar por WhatsApp al emitir` + teléfono editable) y agrupar el historial por `lote_id` con acciones `PDF Multipágina (A5)` y `Reenviar WhatsApp` + estado `whatsapp_status`.

### Verification Plan
* **Backend:** `python -m py_compile` + tests `pytest` validando: matriz completa de `resolve_effective_packs` (herencia 1-hop, opt-out con 0 filas, packs inactivos, fallback a generales), bloqueo `403` para no-admins y usuarios no autorizados en rutas de lote, generación PDF ReportLab A5 apaisada (`595.28 x 420.94 pt`) con `onPage`, y flujo mockeado de WhatsApp (24h abierta + plantilla `#131047` fallback + error no fatal).
* **Frontend:** `npx tsc --noEmit` y `npm run build` sin errores.
* **E2E Manual:** configurar packs distintos para 2 médicos en Ajustes, validar herencia en colaborador, emitir pack con ojo `Ambos ojos` y verificar recepción del PDF A5 multipágina en WhatsApp e impresión compacta.
