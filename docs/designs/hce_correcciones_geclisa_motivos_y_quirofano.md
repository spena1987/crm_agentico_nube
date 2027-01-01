# Correcciones de Historia Clínica Electrónica (HCE): Re-inyección en Geclisa, Motivos Múltiples y Quirófano

* **Author:** malko
* **Status:** Approved
* **Date:** 2026-12-23
* **Branch:** `crm_agentico_nube-fork-20261222-1439-3ef99151` (aislada de `main`)

--------------------------------------------------------------------------------

## Overview

Este documento especifica el diseño técnico en **dos etapas independientes** para corregir fallas operativas y completar flujos de consulta en la Historia Clínica Electrónica (**HCE**):

* **Etapa A — Evolución y sincronización con Geclisa (sistema externo de turnos e historia clínica):**
  1. Re-inyección segura de evoluciones en Geclisa dentro de la ventana editable (`consultas_oftalmo.estado_legal == 'SIGNED'` y `now() <= consultas_oftalmo.grace_until`), resolviendo el error `HTTP 400: "No dispone de permisos para realizar la acción solicitada"` y garantizando que nunca se borre la evolución previa antes de confirmar y persistir un nuevo ID distinto.
  2. Corrección del guardado confiable de múltiples `motivos_consulta` (`jsonb`, verificado en Supabase) en una misma evolución.
* **Etapa B — Pestaña `Quirófano` en HCE y precarga de Control Postoperatorio:**
  1. Nuevo apartado `Quirófano` dentro de `ModalHistoriaClinica.tsx` con los turnos y asesorías quirúrgicas del paciente, estado, consentimiento informado, protocolo/parte quirúrgico y enlace a **Cálculo de LIO** (lente intraocular) mediante `/calculo-lio?busqueda=<dni>`.
  2. Precarga automática atómica de datos quirúrgicos completados (`fecha_cx`, `ojo`, `cx_realizada`) en `datos_postop` (bloque visual `datos_cirugia_postop`), con selector rápido para cambiar entre ojos (**OD**: ojo derecho, **OI**: ojo izquierdo, **AO**: ambos ojos) cuando existan múltiples cirugías.

--------------------------------------------------------------------------------

## The Problem

1. **Error de permisos al re-inyectar en Geclisa:** En `backend/app/services/geclisa_client.py`, `grabar_texto_libre_hc`, `eliminar_hc` y `validar_editar_eliminar_hc` usan exclusivamente el token técnico (`self._obtener_token()`) y no aceptan `token_override`. Al intentar actualizar una evolución ya inyectada (`hc_id > 0`), Geclisa devuelve `HTTP 400: {"error":["No dispone de permisos para realizar la acción solicitada"]}`.
2. **Riesgos en reemplazo de evoluciones:**
   - Borrar antes de insertar arriesga perder la evolución clínica ante un fallo de red o timeout.
   - Si Geclisa responde HTTP 200 sin `hcId` (clave JSON de Geclisa), el rescate actual (`evoluciones_recientes[0]["hc_id"]`) puede devolver el ID **viejo** o un registro no relacionado, provocando el borrado equivocado.
   - Sin actualización condicional en Supabase (`WHERE id = :id AND geclisa_hc_id = :existing_hc_id`), un doble clic puede crear evoluciones huérfanas sin aviso.
3. **Falla silenciosa al guardar múltiples `motivos_consulta`:** El esquema en Supabase ya es válido (`consultas_oftalmo.motivos_consulta` es `jsonb`, `motivo_consulta` es `text`). Sin embargo:
   - `triggerAutoSave` en `ModalHistoriaClinica.tsx` cae a upserts silenciosos en `consultas_oftalmo` y `historias_clinicas_oftalmo` sin comprobar `{ error }`, actualizando `ultimoGuardado` igual.
   - `save_consulta` (`historia_oftalmo_service.py:678-681`) solo recalcula `motivo_consulta` desde `motivos_consulta` cuando `motivo_consulta` está vacío, dejando textos obsoletos.
   - `triggerAutoSave` no envía `expected_updated_at` ni sincroniza `saved.updated_at` en estado/ref, y autosaves solapados pueden chocar con el bloqueo optimista.
4. **Falta de contexto quirúrgico dentro de la HCE:** Los médicos no tienen una pestaña dentro de la HCE para ver el estado de turnos quirúrgicos, consentimiento informado, parte quirúrgico ni acceder al **Cálculo de LIO** preseleccionando al paciente (`/calculo-lio` hoy lee filtros solo desde `localStorage`). Además, `Control postoperatorio` usa valores placeholder fijos al crear `tipo === 'postop'` (`fecha_cx: hoy`, `ojo: 'OD'`, `cx_realizada: 'Facoemulsificacion + LIO'`).

--------------------------------------------------------------------------------

## Goals

* **Invariante de reemplazo seguro en Geclisa (Etapa A):** Nunca invocar `eliminar_hc(existing_hc_id)` antes de obtener un `new_hc_id` verificado (`int(new_hc_id) != int(existing_hc_id)`), validar `now() <= grace_until` en el servidor (HTTP `409` si venció), actualizar condicionalmente `consultas_oftalmo.geclisa_hc_id` en Supabase y auditar `{old_hc_id, new_hc_id, delete_status, delete_error, insert_used_physician_token, delete_used_physician_token, prev_text_sha256}` mediante `HistoriaOftalmoService.registrar_audit_log(...)`.
* **Respetar enmiendas (`AMENDED`, Etapa A):** Dejar intacto el comportamiento actual de `sincronizar_con_geclisa` en estado `AMENDED` (no aplicar *insertar nueva + borrar vieja* a enmiendas, preservando trazabilidad de Ley 26.529 Art. 15 sobre integridad e inalterabilidad de historia clínica).
* **Guardado confiable de múltiples `motivos_consulta` (Etapa A):** Eliminar ambos fallbacks silenciosos de `triggerAutoSave`, serializar autosaves (single-flight), recalcular siempre `motivo_consulta` cuando `motivos_consulta` sea una lista no vacía y mostrar errores reales en UI sin actualizar `ultimoGuardado`.
* **Visibilidad quirúrgica y precarga postoperatoria atómica (Etapa B):** Agregar la pestaña `Quirófano` en `ModalHistoriaClinica.tsx` con etiquetas compactas (sin barras de scroll horizontales forzadas), habilitar `/calculo-lio?busqueda=<dni>` (con `history.replaceState` para no dejar el DNI en la URL), y precargar la tupla atómica `(fecha_cx, ojo, cx_realizada)` solo desde cirugías completadas (`estado === 'operado'` o `parte_quirurgico_pdf_url` presente) con selector rápido entre ojos.

--------------------------------------------------------------------------------

## Non-Goals

* Modificar reglas de combinación o cuadros por defecto de motivos básicos vs. especiales (se gestionan en `/ajustes`).
* Implementar el cuadro clínico *Estudios para cirugía refractiva* (`Pentacam`, `Topolyzer`, `Mapa epitelial`, `OCT papila y mácula`).
* Embeber un modal completo de Cálculo de LIO dentro de la HCE.
* Desplegar cambios a `main` o producción durante este ciclo.

--------------------------------------------------------------------------------

## Critical User Journeys (CUJs)

### CUJ 1: Re-inyección de una evolución `SIGNED` dentro de `grace_until` (Etapa A)

* **Given**: Una evolución tiene `estado_legal = 'SIGNED'`, `now() <= grace_until` y `geclisa_hc_id = 100`.
* **When**: El médico presiona **Actualizar evolución e inyección en Geclisa**.
* **Then**: El servidor valida `grace_until`, inserta la nueva evolución (`hc_id=None`) con `token_override` del médico (si está activa), verifica `new_hc_id != 100` (descartando rescates ambiguos), ejecuta actualización condicional en Supabase (`WHERE id = :id AND geclisa_hc_id = 100`), registra auditoría con `registrar_audit_log(...)` (incluyendo SHA-256 del texto previo) y **recién entonces** valida con `validar_editar_eliminar_hc(100, token_override=...)` y llama a `eliminar_hc(100, token_override=...)` (sin fallback silencioso al token técnico si el médico tenía sesión activa). Si falla el borrado, retorna `duplicado_en_geclisa: true`, `old_geclisa_hc_id: 100` y `warning`, y la UI muestra una alerta ámbar hasta que el usuario la cierre o se reconcilie desde `hce_audit_logs`.

### CUJ 2: Guardado y recarga de múltiples `motivos_consulta` (Etapa A)

* **Given**: El médico abre un borrador nuevo o editable y selecciona 2 o más motivos en `TagSelectorPopover`.
* **When**: Se dispara el autosave serializado o presiona guardar/firmar, y luego recarga la evolución.
* **Then**: `motivos_consulta` (`jsonb`) y `motivo_consulta` (`text`) se persisten y restauran correctamente como chips individuales. Si el backend devuelve error o `409 Conflict`, la UI muestra el detalle retornado por el backend y no actualiza `ultimoGuardado`.

### CUJ 3: Consulta de turnos quirúrgicos y enlace a Cálculo de LIO desde HCE (Etapa B)

* **Given**: Un paciente tiene turnos en `turnos_quirofano` o casos en `asesorias_quirurgicas`.
* **When**: El médico abre la pestaña `Quirófano` dentro de `ModalHistoriaClinica.tsx`.
* **Then**: Ve las tarjetas deduplicadas (turnos vinculados + asesorías sin turno), con fecha, ojo, práctica, cirujano, estado, consentimiento informado (estado + link PDF), parte quirúrgico PDF y botón **Cálculo de LIO** (habilitado cuando el paciente tiene `dni`), que abre `/calculo-lio?busqueda=<dni>` y limpia la URL tras aplicar el filtro.

### CUJ 4: Precarga automática atómica en Control Postoperatorio (Etapa B)

* **Given**: Un paciente tiene cirugías completadas (`estado === 'operado'` o `parte_quirurgico_pdf_url` presente) en `turnos_quirofano` (por ejemplo, OD el 10/12 y OI el 17/12), excluyendo turnos cancelados, reprogramados o ausentes.
* **When**: El médico inicia una consulta `postop` o selecciona `"Control postoperatorio"` en `motivos_consulta`.
* **Then**: Si los campos de `datos_postop` están vacíos o en valores placeholder (`fecha_cx: hoy`, `ojo: 'OD'`, `cx_realizada: 'Facoemulsificacion + LIO'`), se precarga la tupla atómica `(fecha_cx, ojo, cx_realizada)` de la cirugía completada más reciente (zona horaria `America/Argentina/Buenos_Aires`), sin mezclar campos de distintos ojos. Si existen varias cirugías completadas, se muestran chips para cambiar entre ellas.

--------------------------------------------------------------------------------

## Technical Plan (Architecture)

```text
Etapa A — Re-inyección Geclisa (solo SIGNED dentro de grace_until) + Motivos múltiples

  ModalHistoriaClinica.tsx
    ├─ triggerAutoSave (cola single-flight, sin fallback silencioso, sync updated_at en state+ref)
    ├─ FormConsulta.tsx (motivos_consulta jsonb como fuente única; split solo en legacy)
    └─ handleSincronizarGeclisa / handleActualizarGracia (alerta ámbar con ambos IDs si duplicado)
           │
           ▼
  POST /api/oftalmo/consultas/{id}/sincronizar-geclisa
    └─ HistoriaOftalmoService.sincronizar_con_geclisa
         1. Si estado == SIGNED y existing_hc_id > 0:
              a. Verificar now() <= grace_until (sino HTTP 409)
              b. Resolver token_override desde geclisa_physician_session_manager (sub -> id)
              c. Insertar nueva: grabar_texto_libre_hc(..., hc_id=None, exclude_hc_id=existing_hc_id)
              d. Verificar new_hc_id válido y != existing_hc_id (sin rescate ambiguo)
              e. Update condicional Supabase: WHERE id=:id AND geclisa_hc_id=:existing_hc_id
              f. registrar_audit_log(entidad='CONSULTA', accion='REINYECTAR_GECLISA', prev_text_sha256...)
              g. validar_editar_eliminar_hc(existing_hc_id, token_override=...) -> solo gobierna delete
              h. eliminar_hc(existing_hc_id, token_override=...) [sin fallback técnico si había sesión médica]
              i. Si falla delete → success=True, duplicado_en_geclisa=True, old_geclisa_hc_id, warning
         2. Si estado == AMENDED → mantener flujo actual (no borrar evolución previa)

Etapa B — Pestaña Quirófano en HCE + Precarga Control Postoperatorio

  ModalHistoriaClinica.tsx (etiquetas compactas en barra de 9 pestañas)
    ├─ Nueva pestaña: TabQuirofanoHCE.tsx
    │    └─ GET /api/oftalmo/pacientes/{paciente_id}/quirofano (turnos_quirofano + asesorias deduplicadas)
    │         ├─ Links: Consentimiento PDF, Parte Quirúrgico PDF
    │         └─ Link: /calculo-lio?busqueda=<dni> (history.replaceState tras leer)
    └─ Precarga postop atómica (handleNuevaConsulta('postop') + handleMotivosChange)
         └─ Solo estado=='operado' o parte_quirurgico_pdf_url presente (no fecha <= sin estado)
```

### Precondiciones verificadas en Supabase
* `consultas_oftalmo.motivos_consulta` es **`jsonb`** (admite listas JSON directamente; no requiere migración SQL).
* `consultas_oftalmo.motivo_consulta` es **`text`**, `estado_legal` es **`varchar`**, `grace_until` es **`timestamptz`**, `geclisa_hc_id` es **`int4`**, `updated_at` es **`timestamptz`**.
* `hce_audit_logs` existe con columnas `(id, entidad, entidad_id, paciente_id, usuario_id, usuario_nombre, accion, ip_address, user_agent, detalles jsonb, created_at)` y helper `HistoriaOftalmoService.registrar_audit_log(...)`.

### Decisiones clave de arquitectura
* **Reemplazo en Geclisa:** `validar_editar_eliminar_hc` deja de bloquear la inserción nueva en `SIGNED` y se mueve inmediatamente antes de `eliminar_hc`. En `eliminar_hc` no se hace fallback silencioso al token técnico cuando el médico tenía sesión activa, evitando atribución errónea o duplicados fabricados.
* **Rescate seguro de `new_hc_id`:** Si Geclisa devuelve HTTP 200 sin `hcId`, solo se acepta el rescate de `evoluciones_recientes` si coincide por autor/fecha y fingerprint del contenido (y `!= exclude_hc_id`); en caso contrario se detiene sin borrar `existing_hc_id` y se registra en `hce_audit_logs`.
* **Deduplicación en Etapa B:** Los `turnos_quirofano` con `asesoria_id` prevalecen sobre su asesoría padre; las `asesorias_quirurgicas` solo se muestran como tarjeta separada cuando no tienen ningún turno asociado.
* **Deep-link `/calculo-lio` en Next.js 14:** Leer `new URLSearchParams(window.location.search).get('busqueda')` dentro de `useEffect` (evitando `useSearchParams()` sin `<Suspense>` que rompe `next build` en `next@^14.1.4`) y limpiar el parámetro de la URL con `window.history.replaceState` para no persistir el DNI en el historial.

--------------------------------------------------------------------------------

## Alternatives Considered

### Alternative A: Borrar primero en Geclisa (`eliminar_hc`) y luego insertar la nueva evolución

* **Pros**: Evita dejar dos evoluciones duplicadas si falla la inserción.
* **Cons**: Si la inserción falla por timeout o caída de Geclisa después del borrado, la evolución clínica se pierde en Geclisa.
* **Reason for Rejection**: Se prioriza preservar la información clínica frente a un duplicado temporal reportado con alerta ámbar y auditado en `hce_audit_logs`.

### Alternative B: Mantener actualización in-place con `hc_id=existing_hc_id` y solo token técnico

* **Pros**: Menor cantidad de cambios en `geclisa_client.py` e `historia_oftalmo_service.py`.
* **Cons**: Geclisa rechaza la edición con `HTTP 400` de permisos, impidiendo sincronizar cambios del día.
* **Reason for Rejection**: No resuelve el error observado en producción.

### Alternative C: Embeber el módulo completo de Cálculo de LIO en un modal dentro de la HCE

* **Pros**: El médico no cambia de ruta.
* **Cons**: Duplica estado complejo y aumenta el acoplamiento de `ModalHistoriaClinica.tsx`.
* **Reason for Rejection**: El enlace directo `/calculo-lio?busqueda=<dni>` resuelve el caso con menor complejidad.

### Alternative D: Aplicar *insertar nueva + borrar vieja* también sobre enmiendas (`AMENDED`)

* **Pros**: Unifica el camino de ejecución en `sincronizar_con_geclisa`.
* **Cons**: Borrar una evolución previamente firmada y enmendada debilita la trazabilidad documental exigida por la Ley 26.529 Art. 15.
* **Reason for Rejection**: El reemplazo en Geclisa se restringe a `SIGNED` dentro de `grace_until`.

--------------------------------------------------------------------------------

## Non-Functional Requirements

* **Data Integrity & Auditability**: Nunca ejecutar `eliminar_hc` antes de verificar `new_hc_id != existing_hc_id` y persistir la actualización condicional en Supabase. Registrar `{old_hc_id, new_hc_id, delete_status, delete_error, insert_used_physician_token, delete_used_physician_token, prev_text_sha256}` vía `registrar_audit_log`.
* **Security & Privacy**: Usar `token_override` del médico logueado sin exponer tokens en logs ni respuestas; limpiar `?busqueda=<dni>` de la URL tras leerlo en `/calculo-lio`; exigir autenticación de lectura HCE en `GET /api/oftalmo/pacientes/{paciente_id}/quirofano`.
* **UI Resilience**: Serializar autosaves en `triggerAutoSave`, mostrar errores reales sin actualizar `ultimoGuardado` y compactar etiquetas de la barra de pestañas en `ModalHistoriaClinica.tsx` para respetar la regla de pantalla sin barras de scroll en 1280–1366 px.
* **Isolation**: Todos los cambios se desarrollan en `crm_agentico_nube-fork-20261222-1439-3ef99151` sin tocar `main` ni los archivos locales de `clinical_ai_*`.

--------------------------------------------------------------------------------

## Detailed Implementation

### Etapa A: Re-inyección segura en Geclisa (`SIGNED`) y guardado de múltiples `motivos_consulta`

1. **`backend/app/services/geclisa_client.py`**
   - **Qué cambia y por qué:** Agregar `token_override: Optional[str] = None` (opcional con fallback a `self._obtener_token()`, distinto de `crear_receta`/`anular_receta` donde `token: str` es obligatorio) a `grabar_texto_libre_hc`, `eliminar_hc` y `validar_editar_eliminar_hc`. Agregar `exclude_hc_id: Optional[int] = None` y validación de coincidencia (autor/fecha/contenido) al rescate sobre `evoluciones_recientes` en `grabar_texto_libre_hc`; si no hay coincidencia inequívoca, retornar `hc_id=None` sin adivinar.

2. **`backend/app/services/historia_oftalmo_service.py`**
   - **Qué cambia y por qué:**
     - En `sincronizar_con_geclisa`: resolver `physician_token` desde `geclisa_physician_session_manager.get_active_token(uid)` usando precedencia `usuario_actual.get("sub") or usuario_actual.get("id")`. Si `estado_legal == 'SIGNED'` y `existing_hc_id > 0`:
       1. Validar `now() <= grace_until` en el servidor (retornar error HTTP `409` si venció).
       2. Calcular `prev_text_sha256` del texto anterior.
       3. Llamar a `grabar_texto_libre_hc(..., hc_id=None, exclude_hc_id=existing_hc_id, token_override=physician_token)`.
       4. Exigir `new_hc_id` válido y `int(new_hc_id) != int(existing_hc_id)`.
       5. Ejecutar actualización condicional en Supabase (`WHERE id = :id AND geclisa_hc_id = :existing_hc_id`); si falla la escritura en DB, retornar `duplicado_en_geclisa: True` sin borrar `existing_hc_id`.
       6. Invocar `validar_editar_eliminar_hc(existing_hc_id, token_override=physician_token)` solo como compuerta de `eliminar_hc` (nunca antes de insertar).
       7. Llamar a `eliminar_hc(existing_hc_id, token_override=physician_token)` (sin fallback silencioso al token técnico cuando `physician_token` estuvo presente).
       8. Registrar vía `HistoriaOftalmoService.registrar_audit_log(entidad="CONSULTA", entidad_id=consulta_id, accion="REINYECTAR_GECLISA", detalles={...})` con `old_hc_id`, `new_hc_id`, `delete_status`, `delete_error`, `insert_used_physician_token`, `delete_used_physician_token` y `prev_text_sha256`.
       9. Si falla el borrado, retornar `success=True`, `duplicado_en_geclisa=True`, `old_geclisa_hc_id` y `warning` con ambos IDs.
     - En `AMENDED`: mantener sin cambios el comportamiento actual (no ejecutar `eliminar_hc`).
     - En `save_consulta`: recortar espacios y filtrar vacíos en `motivos_consulta`, recalcular **siempre** `motivo_consulta = ", ".join(motivos_consulta)` cuando `motivos_consulta` sea una lista no vacía (incluso si `motivo_consulta` ya tenía texto previo), y retornar `updated_at`.

3. **`frontend/src/components/ModalHistoriaClinica.tsx`**
   - **Qué cambia y por qué:**
     - En `triggerAutoSave`: eliminar ambos fallbacks silenciosos (`consultas_oftalmo` y `historias_clinicas_oftalmo` en `!guardadoBackend`), serializar autosaves (single-flight queue) haciendo flush antes de firmar o cerrar, enviar `expected_updated_at`, sincronizar `saved.updated_at` en estado **y** ref, y mostrar el detalle de error retornado por el backend (incluyendo `409 Conflict`) sin actualizar `ultimoGuardado`.
     - En `handleSincronizarGeclisa` y `handleActualizarGracia`: detectar `data.duplicado_en_geclisa` / `data.warning` y mostrar una alerta ámbar visible (con ambos IDs y botón para descartar tras limpiar manualmente en Geclisa).

4. **`frontend/src/components/historia-clinica/tabs/FormConsulta.tsx`**
   - **Qué cambia y por qué:** En `motivosSeleccionados`, mantener `motivos_consulta` (`jsonb`) como fuente principal; solo dentro del fallback legacy (`isReadOnly || conDatos.length > 1 || (consulta.cuadros_activos?.length ?? 0) > 1`) cuando `motivos_consulta` venga vacío y exista `motivo_consulta`, separar por coma (`.split(',').map(s => s.trim()).filter(Boolean)`).

5. **`backend/tests/test_hce_geclisa_reinyectar_y_motivos.py` (nuevo archivo)**
   - **Qué cambia y por qué:** Tests unitarios cubriendo: (a) `SIGNED` dentro de `grace_until` con *insertar primero → update condicional → `validar_editar_eliminar_hc` → `eliminar_hc`*; (b) rechazo `409` si `grace_until` venció; (c) no borrar `existing_hc_id` si `new_hc_id` falta o coincide; (d) `duplicado_en_geclisa=True` con `warning` y auditoría si falla `eliminar_hc`; (e) no borrar en `AMENDED`; (f) `save_consulta` recalculando `motivo_consulta` desde `motivos_consulta` con 2+ ítems.

### Etapa B: Pestaña `Quirófano` en HCE y precarga automática en Control Postoperatorio

6. **`backend/app/db.py`**
   - **Qué cambia y por qué:** Agregar el parámetro opcional `paciente_id: Optional[str] = None` a `get_turnos_quirofano` (líneas 9067–9074) aplicando `.eq("paciente_id", paciente_id)` cuando se especifique, reutilizando `_TURNOS_QUIROFANO_LIST_COLS` (que ya incluye `consentimiento_*`, `parte_quirurgico_pdf_url` y `lio_calculado`).

7. **`backend/app/main.py`**
   - **Qué cambia y por qué:** Agregar una ruta `GET /api/oftalmo/pacientes/{paciente_id}/quirofano` (sin modificar `clinical_ai_router`) con autenticación y permiso de lectura de HCE. Combinar `get_turnos_quirofano(paciente_id=paciente_id)` y `get_asesorias_by_paciente(paciente_id)` deduplicando las asesorías que ya tienen un turno vinculado, ordenando de más reciente a más antiguo.

8. **`frontend/src/components/historia-clinica/tabs/TabQuirofanoHCE.tsx` (nuevo archivo)**
   - **Qué cambia y por qué:** Renderizar tarjetas de turnos quirúrgicos y asesorías sin turno con fecha, hora, ojo, práctica, cirujano, estado, consentimiento informado (badge + link PDF), parte quirúrgico PDF y botón **Cálculo de LIO** (habilitado cuando el paciente tiene `dni`, apuntando a `/calculo-lio?busqueda=<dni>`).

9. **`frontend/src/components/ModalHistoriaClinica.tsx`**
   - **Qué cambia y por qué:** Registrar la pestaña `quirofano` (`Quirófano`) renderizando `TabQuirofanoHCE`; compactar etiquetas de las 9 pestañas para mantener la barra visible sin scroll en 1280–1366 px; pasar cirugías completadas (`estado === 'operado'` o `parte_quirurgico_pdf_url` presente) a `FormConsulta` y usar la tupla atómica más reciente en `handleNuevaConsulta('postop')` en lugar de los placeholders fijos (`fecha_cx: hoy`, `ojo: 'OD'`, `cx_realizada: 'Facoemulsificacion + LIO'`).

10. **`frontend/src/components/historia-clinica/tabs/FormConsulta.tsx`**
    - **Qué cambia y por qué:** En `handleMotivosChange`, al incluir `"Control postoperatorio"`, si los campos de `datos_postop` están vacíos o coinciden con los placeholders por defecto, precargar la tupla atómica `(fecha_cx, ojo, cx_realizada)` de la cirugía completada más reciente (sin mezclar campos de distintos ojos, comparando fechas en zona horaria `America/Argentina/Buenos_Aires`). Dentro del bloque UI `datos_cirugia_postop`, renderizar chips para alternar entre ojos/cirugías cuando exista más de una.

11. **`frontend/src/app/calculo-lio/page.tsx`**
    - **Qué cambia y por qué:** Dentro de `useEffect` al montar (evitando `useSearchParams()` sin `<Suspense>` en Next.js 14), leer `new URLSearchParams(window.location.search).get('busqueda')`, aplicarlo como filtro inicial y limpiar la URL con `window.history.replaceState`.

12. **`backend/tests/test_hce_quirofano_tab.py` (nuevo archivo)**
    - **Qué cambia y por qué:** Tests unitarios de `GET /api/oftalmo/pacientes/{paciente_id}/quirofano` verificando deduplicación entre turnos y asesorías, orden cronológico, inclusión de consentimiento/parte/`lio_calculado` y filtro por `paciente_id`.
