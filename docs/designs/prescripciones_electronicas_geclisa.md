# Emisión Electrónica de Recetas, Indicaciones Médicas y Certificados (Geclisa API v3.25 — Ley 27.553)

* **Author:** malko
* **Status:** Proposed
* **Date:** 2026-12-06

---

## Overview

Esta especificación incorpora en el CRM de Centrovisión la emisión, consulta, anulación y entrega por WhatsApp de los tres documentos clínicos alcanzados por la normativa argentina de prescripción electrónica (Ley 27.553, bajo regulación del Ministerio de Salud de la Nación — `MSAL` — y la Red Federal de Registros de Profesionales de la Salud — `REFEPS`) mediante la API de Geclisa `v3.25`:

1. **Recetas electrónicas de medicamentos** (vía `POST /api/Recetas` y buscador de vademécum `GET /api/Medicamentos/Buscar`, cumpliendo denominación genérica según Ley 25.649).
2. **Indicaciones médicas electrónicas** (guardado en Geclisa vía `POST /api/IndicacionesMedicas` y emisión electrónica vía `POST /api/IndicacionesMedicas/emitir-prescripcion-electronica-indicacion`).
3. **Certificados médicos**, modelados como indicaciones médicas con plantilla habilitada para emisión electrónica (`pimId` 54 `CERTIFICADO POST QUIRÚRGICO` y `pimId` 55 `CERTIFICADO DE ASISTENCIA`, según configuración verificada en Geclisa).

La solución unifica toda nueva escritura en la tabla `prescripciones_electronicas` (dejando `emisiones_indicaciones_geclisa` y `recetas_farmacos_oftalmo` en solo lectura histórica) con dos flujos de origen: emisión directa del médico autenticado desde Historia Clínica y borradores pendientes creados desde Asesoramiento y Quirófano para su aprobación en la Bandeja de Firma Médica. En emisiones válidas, el paciente recibe por WhatsApp el link electrónico de Geclisa y el PDF oficial subido directamente a Meta Cloud API. Cuando el prestador o la obra social no están habilitados para prescripción electrónica y Geclisa conserva el registro local sin validez electrónica, el documento se marca como `emitida_fallback_local`, se estampa un banner visible sobre el PDF y se envía con advertencia explícita al operador y al paciente; ante fallos de red o rechazo sin guardado local (`error_emision`), no se envía ningún documento simulado.

### Verificación Empírica Inicial en Geclisa `v3.25` (Sonda de Solo Lectura)

Antes de cerrar el diseño, se verificó en vivo contra `http://apigeclisa.centrovision.com.ar:88` (el día 2026-12-06) lo siguiente:

* **Duración de sesión (`/connect/token`):** Retorna `expires_in: 2592000` (30 días) y `refresh_token: true`, lo que confirma la viabilidad de autenticación una vez por jornada laboral.
* **Componente activo de receta electrónica:** `GET /api/ObrasSociales/componentes-recetas-electronicas-status` reporta `QBI2` activo (`status: true`, `statusApiRecetas: true`, `prescribeEstudios: true`, `prescribeEstudiosIndicacionesMedicas: true`, `marcaSugeridaVisible: true`).
* **Plantillas configuradas (`GET /api/IndicacionesMedicas/plantillas-prescripcion-indicacion-config`):** 107 plantillas registradas; 2 con `pimForzarPrescripcionElectronica: true`: `pimId=54` (`CERTIFICADO POST QUIRÚRGICO`) y `pimId=55` (`CERTIFICADO DE ASISTENCIA`).
* **Estado de prestadores (`GET /api/Prestadores/prescripcion-electronica`):** **0 de 167** prestadores tienen cargados `refeps` y `sexo` en Geclisa actualmente; su carga previa es prerrequisito bloqueante de la Fase 0.
* **Validación de identidad del usuario (`/api/Usuarios/current`):** Devuelve `{"usuarioId", "usuarioNom", ...}`, permitiendo validar que la cuenta Geclisa autenticada coincida con el médico vinculado en el CRM.
* **Paciente de prueba DNI `33516799`:** `fichaId=242646`, `ficTipodoc="D.N.I."`, `sexo="M"`, `osId=8093` (`MEDICUS`), con dos planes registrados (`planId=39` `VOLUNTARIO` afiliado `1`; `planId=186` `MS1 Obligatorio` afiliado `12`).
* **Transporte:** `http://apigeclisa.centrovision.com.ar:88` opera sobre HTTP plano sin TLS (el puerto `443` devuelve `404`), lo que exige mitigación de canal antes de habilitar login médico en producción.

## The Problem

Hoy el CRM presenta cuatro limitaciones operativas y normativas:

1. **Fragmentación fuera del CRM:** Para emitir recetas electrónicas, indicaciones electrónicas o certificados válidos bajo Ley 27.553, los médicos deben salir del CRM y cargarlos manualmente en Geclisa Web, desconectando la prescripción de la evolución clínica y quirúrgica.
2. **Autenticación compartida y flujos paralelos:** `geclisa_client.py` autentica todas las llamadas con una única cuenta de servicio (`GECLISA_USERNAME` / `GECLISA_PASSWORD`) y solo ejecuta `POST /api/IndicacionesMedicas` (registro local) sin invocar emisión electrónica ni `POST /api/Recetas`. Además, las recetas locales de Historia Clínica viven en `recetas_farmacos_oftalmo` sin conexión con Geclisa y las indicaciones quirúrgicas viven en `emisiones_indicaciones_geclisa`.
3. **Edición local sin consistencia en Geclisa:** El CRM permite reeditar indicaciones emitidas actualizando solo registros locales sin anular ni reemitir en Geclisa, generando riesgo de divergencia entre la prescripción vigente y el documento entregado al paciente.
4. **Entrega documental frágil e imprecisa en modo fallback:** Meta Cloud API exige adjuntos accesibles sin cabecera `Authorization: Bearer` (Geclisa sirve PDFs sobre HTTP autenticado con JWT), los PDFs locales generados por `indicaciones_pdf_service.py` viven en el sistema de archivos efímero `backend/app/static/` y declaran validez electrónica incondicionalmente en su pie de página, y la plantilla actual de WhatsApp fuera de ventana de 24 h (`entrega_indicaciones_postquirurgicas_pdf`) no admite link electrónico ni advertencia explícita de falta de validez.

## Goals

1. Emitir desde el CRM recetas electrónicas de medicamentos, indicaciones médicas electrónicas y certificados (`pimId` 54/55 y plantillas habilitadas) en Geclisa `v3.25` bajo la identidad autenticada del médico prescriptor (una vez por jornada, sin persistir contraseñas).
2. Centralizar toda nueva prescripción, indicación o certificado en la tabla `prescripciones_electronicas`, soportando emisión directa desde Historia Clínica y borradores pendientes desde Asesoramiento y Quirófano aprobables desde la Bandeja de Firma Médica (1 a 1, secuencial por selección desde UI y con reasignación de médico).
3. Soportar consulta de historial unificado (incluyendo lectura histórica de registros previos) y anulación consistente en Geclisa (`DELETE`) reflejada en Supabase, con notificación de anulación al paciente cuando ya haya recibido el documento.
4. Entregar al paciente por WhatsApp el link electrónico de Geclisa y el PDF descargado desde Geclisa mediante subida directa a Meta Cloud API (`upload_media_bytes`) y archivo privado en Supabase Storage (`prescripciones-pdfs`), usando plantillas Meta dedicadas fuera de la ventana de 24 horas.
5. Garantizar degradación controlada cuando Geclisa conserve registro local sin validez electrónica (`emitida_fallback_local`): estampar banner visible en el PDF y advertir explícitamente al operador y al paciente; y ante fallo sin registro local (`error_emision`), bloquear cualquier envío simulado.
6. Validar el circuito completo con el paciente de prueba DNI `33516799` (emisión de receta electrónica verificada en Geclisa, envío exitoso por WhatsApp a teléfono controlado y posterior anulación de limpieza).

## Non-Goals

* Reemplazar el motor de validación normativa de Geclisa / `MSAL` / `REFEPS` / `QBI2` ni integrarse directamente con farmacias o validadores de obras sociales por fuera de Geclisa.
* Persistir contraseñas de médicos en base de datos o emitir prescripciones electrónicas usando la cuenta de servicio compartida del CRM.
* Implementar firma digital con token criptográfico propio (AFIP/ONTI) por fuera de lo que Geclisa `v3.25` gestiona con `QBI2`/`REFEPS`.
* Permitir edición silenciosa de documentos ya emitidos en Geclisa sin anulación previa (`DELETE`).
* Migrar retroactivamente filas históricas de `emisiones_indicaciones_geclisa` o `recetas_farmacos_oftalmo` hacia la nueva tabla (se muestran en modo solo lectura histórica).

## Open Questions (Prerrequisitos de Fase 0)

* **Pregunta 1 (Comportamiento de escritura y permiso en Geclisa `v3.25` con DNI `33516799`):** Confirmar mediante la sonda controlada de Fase 0: (a) qué código HTTP y payload devuelve `POST /api/Recetas` cuando el prestador o la obra social no están habilitados (si guarda cabecera local con `recEncaId` sin link electrónico o rechaza con `4xx`/`5xx` sin persistir); (b) qué identificador exacto espera `GET /api/IndicacionesMedicas/puede-editar-eliminar-indicacion-medica/{id}` (`imId` vs. `preId`); y (c) los valores exactos aceptados para `tdId` y `espId`.
* **Pregunta 2 (Aprobación de plantillas en Meta Business Manager):** Confirmar el alta y estado `APPROVED` en Meta para las tres plantillas breves de texto fijo (`prescripcion_electronica_entrega_v1`, `prescripcion_fallback_local_v1`, `prescripcion_anulacion_aviso_v1`, idioma `es_AR`) y definir el canal operativo de transición mientras estén en revisión.

*(Nota sobre consolidación multi-módulo quirúrgica: queda cerrada en diseño — los bloques clínicos de un mismo acto quirúrgico se consolidan en un único `imId` concatenando `cuerpo_indicaciones`, `cuidados_generales` y `pautas_alarma` separados por `\n\n`, mientras que los certificados (`pimId` 54/55) se emiten como documentos independientes agrupados opcionalmente por `grupo_lote_id`).*

## Critical User Journeys (CUJs)

### CUJ 1: Emisión directa de receta electrónica desde Historia Clínica

* **Given:** Un médico vinculado en `prestadores` inicia sesión Geclisa en el CRM durante su jornada, tiene abierta la historia clínica de un paciente con `fichaId` y cobertura resuelta desde Geclisa (por ejemplo, DNI `33516799`, `fichaId=242646`, `planId=39`).
* **When:** El médico busca medicamentos en `GET /api/Medicamentos/Buscar`, verifica la denominación genérica (Ley 25.649), ingresa dosis, frecuencia, cantidad y diagnóstico en texto libre, y confirma la emisión.
* **Then:** El CRM bloquea el documento contra doble envío, registra la receta en Geclisa bajo el token del médico, descarga el link electrónico y el PDF de Geclisa, archiva el PDF en el bucket privado `prescripciones-pdfs`, sube los bytes a Meta Media API y despacha al paciente por WhatsApp el PDF junto con el link electrónico.

### CUJ 2: Emisión de indicación médica electrónica o certificado con plantilla desde Historia Clínica

* **Given:** Un médico con sesión Geclisa vigente necesita emitir una indicación médica electrónica o un certificado médico para un paciente desde Historia Clínica.
* **When:** El médico selecciona la plantilla (`pimId` 54/55 para certificados o plantilla clínica para indicaciones), revisa el texto consolidado y confirma la emisión.
* **Then:** El CRM ejecuta el guardado en Geclisa (`POST /api/IndicacionesMedicas` -> `imId`), ejecuta el paso de emisión electrónica (`emitir-prescripcion-electronica-indicacion`), archiva el PDF de Geclisa en `prescripciones-pdfs` y lo envía por WhatsApp con su link electrónico. Si el Paso 1 crea `imId` pero el Paso 2 falla por error recuperable, el CRM conserva el `imId` para reintentar solo el Paso 2 sin duplicar el registro local.

### CUJ 3: Flujo delegado desde Asesoramiento o Quirófano con Bandeja de Firma Médica

* **Given:** Personal operativo de Asesoramiento o Quirófano crea borradores de medicación, indicaciones postoperatorias consolidadas o certificados para un paciente con `fichaId` en Geclisa y asigna al médico prescriptor.
* **When:** El operador guarda el registro en estado `borrador_pendiente`; luego, el médico asignado (u otro médico del equipo tras reasignarlo mediante edición del borrador) abre la Bandeja de Firma Médica, autentica su sesión Geclisa si no está activa, revisa un documento o selecciona varios del día (confirmando explícitamente si hay ítems reasignados) y ejecuta la firma.
* **Then:** El frontend procesa secuencialmente cada ítem seleccionado llamando a `POST /api/prescripciones/{id}/firmar`, actualiza la interfaz tras cada respuesta HTTP mostrando el resultado individual (emitida electrónica, fallback local o error) y despacha los documentos válidos por WhatsApp.

### CUJ 4: Degradación controlada (Fallback local sin validez electrónica vs. Error de emisión)

* **Given:** Un médico intenta emitir una indicación, certificado o receta para un prestador u obra social sin habilitación electrónica en Geclisa/`QBI2`, o ocurre un rechazo/timeout en la API externa.
* **When:**
  * *Caso A (Guardado local en Geclisa sin validez electrónica):* Geclisa persiste el registro local (`imId` o `recEncaId`) pero rechaza la emisión electrónica externa.
  * *Caso B (Fallo de red, `ReadTimeout` o rechazo sin guardado local en `POST /api/Recetas`):* No existe confirmación de registro en Geclisa.
* **Then:**
  * En el *Caso A*, el CRM marca el registro como `emitida_fallback_local`, estampa el banner `"SIN VALIDEZ ELECTRÓNICA — LEY 27.553"` sobre el PDF (y en `indicaciones_pdf_service.py` si aplica), advierte al operador en pantalla y envía por WhatsApp incluyendo advertencia explícita al paciente de que el documento carece de validez como receta electrónica.
  * En el *Caso B*, el registro queda en `error_emision`, **no** se genera ni se envía ningún PDF simulado por WhatsApp, y cualquier reintento posterior ejecuta primero reconciliación automática contra Geclisa (`filtrar` / `ficha` / `prescripcion-electronica-link`) antes de intentar un nuevo alta.

### CUJ 5: Anulación, rechazo de anulación y corrección

* **Given:** Un documento (`emitida_electronica` o `emitida_fallback_local`) requiere modificación de fármaco, dosis o texto tras su emisión.
* **When:** El médico solicita anular el documento desde el historial y confirma si desea generar un reemplazo.
* **Then:** El CRM valida el permiso en Geclisa (`validar-permiso` / permiso de eliminación):
  * Si Geclisa autoriza y `DELETE` responde exitoso, el registro pasa a `anulada` (registrando `anulado_por_id`, `motivo_anulacion`, `anulado_at`); si `whatsapp_status = 'enviado'`, el sistema envía notificación de anulación al paciente por WhatsApp (usando mensaje directo dentro de 24 h o la plantilla `prescripcion_anulacion_aviso_v1` fuera de 24 h, alertando al operador para contacto telefónico si Meta rechaza el envío) antes de habilitar la emisión de un reemplazo vinculado por `reemplaza_a_id`.
  * Si Geclisa rechaza el borrado (por ejemplo, receta ya dispensada en farmacia), el documento permanece vigente en Supabase y el CRM informa el motivo del rechazo al médico.

### CUJ 6: Consulta de historial unificado y reintento de artefactos/entrega

* **Given:** Una prescripción ya quedó emitida legalmente en Geclisa (`geclisa_receta_id` o `geclisa_im_id` registrado), pero falló la descarga del PDF, la subida a Storage o el envío por WhatsApp, o un usuario consulta el historial clínico del paciente.
* **When:** El usuario abre la pestaña de historial o ejecuta descargar PDF / reenviar WhatsApp.
* **Then:** El CRM muestra en una vista unificada tanto las filas de `prescripciones_electronicas` (con badges para los 5 estados del ciclo de vida) como el histórico previo en solo lectura de `emisiones_indicaciones_geclisa` y `recetas_farmacos_oftalmo`; si falta `pdf_storage_path` o `link_electronico` en un registro ya emitido en Geclisa, el backend los hidrata bajo demanda desde Geclisa antes de abrir el PDF o reintentar el envío por WhatsApp sin volver a emitir en Geclisa.

## Technical Plan (Architecture)

### 1. Arquitectura General y Flujo de Datos

Las lecturas generales continúan usando la cuenta de servicio en `geclisa_client.py`, mientras que las operaciones de emisión y anulación exigen la sesión autenticada del médico prescriptor en Geclisa. Todos los envíos de documentos por WhatsApp reutilizan `WhatsAppCloudClient.upload_media_bytes` y `check_patient_24h_window` sin exponer URLs firmadas hacia el exterior.

```mermaid
flowchart TD
    UI_HC["Historia Clínica: TabRecetas / TabIndicaciones / DrawerAccionesRapidas"] --> API["FastAPI Router: /api/prescripciones"]
    UI_AQ["Asesoramiento y Quirófano en Vivo (Borradores)"] --> API
    UI_BF["Bandeja de Firma Médica (Firma secuencial 1 a 1)"] --> API

    API --> AUTH["Sesión Médica RAM (GeclisaPhysicianSessionManager)"]
    API --> SVC["Servicio de Dominio (prescripciones_service.py)"]

    SVC --> DB[("Supabase Postgres: prescripciones_electronicas")]
    SVC -.->|Lecturas de catálogo/ficha| GC_READ["GeclisaClient (Cuenta de servicio)"]
    SVC -->|POST / DELETE + lecturas del doc| GC_WRITE["GeclisaClient (Token del médico, sin retry en POST/DELETE)"]

    GC_READ --> GECLISA["Geclisa API v3.25 + QBI2 / REFEPS"]
    GC_WRITE --> GECLISA

    GECLISA -->|Bytes PDF + link| SVC
    SVC -->|Fallback local: estampa banner sin validez| PDF_STAMP["Estampado PDF (pypdf/reportlab)"]
    SVC -->|Archivo privado 10 años| STO[("Supabase Storage: prescripciones-pdfs")]
    SVC -->|Sube bytes PDF -> media_id| WA["WhatsAppCloudClient -> Meta Cloud API"]
```

### 2. Autenticación por Médico una vez por Jornada (`geclisa_auth_service.py`)

* **Fuente única en memoria RAM:** Dado que el backend ejecuta un único proceso Uvicorn (`railway.json` con `numReplicas: 1`), `GeclisaPhysicianSessionManager` mantiene las sesiones médicas exclusivamente en memoria indexadas por `usuario_perfil_id`, sin almacenar contraseñas y sin duplicar estado en tablas opcionales ni dependencias criptográficas sobre `SUPABASE_JWT_SECRET`. Si el contenedor se reinicia por un despliegue, el médico ingresa su clave nuevamente en el modal *Just-In-Time* al firmar.
* **Validación cruzada de identidad:** Al autenticar contra `POST /connect/token` (`grant_type=password`, `client_id=geclisaWeb`), el servicio consulta inmediatamente `GET /api/Usuarios/current` con el JWT obtenido y verifica que `usuarioNom` coincida exactamente (case-insensitive) con `prestadores.geclisa_username` del médico autenticado en Supabase; si no coincide, descarta el token y responde HTTP `403`.
* **Política de expiración uniforme:** La sesión caduca según `min(jwt_exp, inicio + 12 h, ultima_actividad + 4 h)`, por cierre manual desde el CRM o de forma inmediata si Geclisa devuelve HTTP `401`. Nunca aplica un corte fijo a medianoche para no interrumpir guardias nocturnas.

### 3. Seguridad HTTP, Concurrencia e Idempotencia (`geclisa_client.py` y `prescripciones_service.py`)

* **Protección de escrituras HTTP:** Toda escritura (`POST /api/Recetas`, `POST /api/IndicacionesMedicas`, `POST /api/IndicacionesMedicas/emitir-prescripcion-electronica-indicacion`, `DELETE /api/Recetas/{recetaId}`, `DELETE /api/IndicacionesMedicas/{imId}`) se ejecuta con `allow_retry=False` y timeout explícito de `15` s. Ante `ReadTimeout`, se relanza el error de inmediato sin ejecutar reintento ni fallback por IP directa (el fallback por IP queda restringido estrictamente a fallos de resolución DNS previos a la conexión) y sin abrir el circuit breaker global.
* **Bloqueo concurrente y `TOCTOU`:** `prescripciones_electronicas` incluye `version INT NOT NULL DEFAULT 1` y `locked_at TIMESTAMPTZ`. Toda edición (`PUT`), firma (`POST /{id}/firmar`) y anulación (`POST /{id}/anular`) exige coincidencia de `version` (retornando HTTP `409 Conflict` si un operador editó el borrador segundos antes) y adquiere `locked_at` atómicamente en Postgres antes de llamar a Geclisa.
* **Reconciliación ante `ReadTimeout`:** No se expone un estado `verificacion_pendiente` en la UI. Si una emisión falla por timeout, la fila queda en `error_emision` conservando el `watermark_ultimo_id` consultado antes del `POST` y la huella normalizada del contenido (`fecha`, `fichaId`, `preId`, fármacos/texto). Al reintentar la firma/emisión, el servicio consulta primero `POST /api/Recetas/filtrar`, `POST /api/IndicacionesMedicas/ficha` o `GET /api/IndicacionesMedicas/prescripcion-electronica-link/{imId}` usando el token del médico para detectar si el alta previa impactó antes de enviar un nuevo `POST`.
* **Desacoplamiento de artefactos post-emisión:** Apenas Geclisa confirma `geclisa_receta_id` o `geclisa_im_id`, se persiste de inmediato el estado legal (`emitida_electronica` o `emitida_fallback_local`). Si luego falla la obtención del link, la descarga de `reporte-pdf` o la subida a `prescripciones-pdfs`, la descarga desde `/api/prescripciones/{id}/pdf` o el reenvío de WhatsApp hidratan los artefactos faltantes bajo demanda desde Geclisa sin re-emitir la prescripción.

### 4. Flujos por Tipo de Documento e Hidratación de Cobertura

* **Pre-chequeo informativo (caché 10 min):** El backend consulta `GET /api/Prestadores/prescripcion-electronica` y `GET /api/ObrasSociales/componentes-recetas-electronicas-status` / `componentes-recetas-electronicas` con caché en memoria TTL de `600` s (y parámetro `force_refresh`). El resultado alerta al médico en el compositor si faltan datos `REFEPS` o habilitación de obra social, sin impedir la ejecución real contra Geclisa.
* **Hidratación de paciente y cobertura:** Como `public.pacientes` en Supabase solo guarda texto en `obra_social`/`plan_cobertura` y no tiene `tdId` ni `planId`, al abrir el compositor el backend resuelve `fichaId`, `tdId`, `nroDoc`, `sexo` y `planes` vía `GeclisaClient.buscar_candidatos_por_dni` + `obtener_cobertura_paciente(fichaId)`. Si el paciente tiene múltiples fichas o planes, el compositor exige selección explícita; si atiende como particular sin obra social, permite enviar sin `planId`/`nroAfil` según contrato de Geclisa.
* **Recetas de medicamentos (`tipo = 'receta'`):** Búsqueda de vademécum en `GET /api/Medicamentos/Buscar`, validación obligatoria de denominación genérica (`generico`, Ley 25.649) y selección explícita de `espId` cuando el médico tenga más de una especialidad. Alta vía `POST /api/Recetas` (`RecetaDTO`) con el token del médico; las lecturas vinculadas (`GET /api/Recetas/links/{recetaId}`, `GET /api/Recetas/reporte-pdf/{recetaId}`, `POST /api/Recetas/filtrar`, `GET /api/Recetas/validar-permiso/{recetaId}`) reciben `token_override` opcional usando el token médico activo (o cuenta de servicio si Geclisa lo autoriza en re-descargas posteriores).
* **Indicaciones médicas y certificados (`tipo = 'indicacion' | 'certificado'`):**
  * **Paso 1:** `POST /api/IndicacionesMedicas` (`SaveIndicacionMedicaDTO` con `usuAlta` igual a `prestadores.geclisa_username`) retorna `imId`.
  * **Paso 2:** `POST /api/IndicacionesMedicas/emitir-prescripcion-electronica-indicacion` (`EmitirPrescripcionIndicacionRequestDTO`) usando `pimId` de plantilla clínica o `54`/`55` para certificados, `sexoPaciente`, `sexoPrestador` e `idRefepsPrestador`. Si Paso 1 tiene éxito y Paso 2 falla, `geclisa_im_id` queda persistido para reintentar Paso 2 o pasar a `emitida_fallback_local`. Para recuperar PDFs, se parametriza `token_override` en el método ya existente `obtener_pdf_indicacion_geclisa`.

### 5. Degradación Controlada (Fallback sin Validez Electrónica)

* **Diferenciación estricta:** Solo pasa a `emitida_fallback_local` cuando Geclisa confirma un registro local guardado (`geclisa_im_id` o `geclisa_receta_id` según validación de Fase 0) sin emisión electrónica válida (`QBI2`/REFEPS). Si `POST /api/Recetas` rechaza sin crear registro local o hay falla de red, queda en `error_emision` y no se genera PDF simulado.
* **Marca visual obligatoria en el archivo:** Sobre cualquier PDF devuelto por Geclisa en `emitida_fallback_local`, el backend estampa un banner superior/marca de agua `"SIN VALIDEZ ELECTRÓNICA — LEY 27.553"` usando `pypdf` y `reportlab` antes de subirlo a `prescripciones-pdfs` y Meta. Si en flujos de transición interviene `indicaciones_pdf_service.py`, recibe `es_fallback_local=True` forzando esa misma leyenda sobre cualquier `config_diseno.pie_pagina` personalizado y sustituyendo el texto `"Validado clínicamente"`.

### 6. Unificación de Escritura, RBAC y Bandeja de Firma Médica

* **Escritura única en `prescripciones_electronicas`:** Se congelan `emisiones_indicaciones_geclisa` y `recetas_farmacos_oftalmo` como fuentes históricas de solo lectura. Tanto Historia Clínica (`TabRecetasMedicamentos.tsx`, `TabIndicaciones.tsx`, `DrawerAccionesRapidas.tsx`) como Asesoramiento (`SeccionIndicacionesExpediente.tsx`) y Quirófano en Vivo (`ModalEnviarIndicacionesQuirofano.tsx`, `ModalIndicacionesMedicasCaso.tsx`) pasan a consumir `/api/prescripciones`. Los endpoints previos `/api/expediente-quirurgico/{asesoria_id}/emitir-indicaciones`, `/api/turnos-quirofano/{turno_id}/enviar-indicaciones-postqx` y `/api/indicaciones/emisiones/{emision_id}/reeditar` se actualizan para bloquear reedición cuando exista vínculo electrónico (`emision_legacy_id`) y proyectar estado hacia `turnos_quirofano` / `asesorias_quirurgicas`.
* **RBAC realista y corrección de `auth.py`:** Se registra el módulo `prescripciones` con **3 acciones** (`ver`, `crear_borrador`, `firmar_emitir`) asignadas a roles reales de `public.roles` (`admin`: `ver`; `medico`: `ver`, `crear_borrador`, `firmar_emitir`; `recepcion`, `jefe_asesoramiento`, `monitor_quirofano`: `ver`, `crear_borrador`; `auditor`: `ver`). Se corrige `verificar_permiso_usuario` en `auth.py` reemplazando el bug `.eq("auth_user_id", ...)` por `.eq("id", str(uid))` (la tabla `usuarios_perfil` no tiene `auth_user_id`) y agregando `.eq("permitido", True)` en `rol_permisos`. Un nuevo helper `resolve_authenticated_physician(request)` exige permiso `prescripciones:firmar_emitir` **y** vínculo activo en `prestadores` (`usuario_perfil_id`), rechazando con `403` incluso a usuarios `admin` sin matrícula/prestador vinculado.
* **Bandeja de Firma Médica simple y sin timeouts:** Reasignar un borrador se resuelve editando `prestador_asignado_id` vía `PUT /api/prescripciones/borradores/{id}` (registrando `prestador_original_id`, `reasignado_por_id` y `reasignado_at`). La firma múltiple la orquesta `BandejaFirmaMedicaDrawer.tsx` llamando secuencialmente 1 a 1 a `POST /api/prescripciones/{id}/firmar` (previa confirmación explícita cuando haya borradores reasignados de otro médico), evitando timeouts HTTP de lote en backend.

### 7. Anulación Consistente

* Para anular un documento (`emitida_electronica` o `emitida_fallback_local`): el médico presiona **Anular** -> `resolve_authenticated_physician` + sesión Geclisa vigente -> consulta de permiso en Geclisa (`validar-permiso/{recetaId}?esEliminar=true` o endpoint equivalente validado en Fase 0 para indicaciones) -> si Geclisa autoriza, ejecuta `DELETE` con `allow_retry=False` -> actualiza `estado = 'anulada'`, `anulado_at`, `anulado_por_id`, `motivo_anulacion`.
* Si `whatsapp_status = 'enviado'`, se envía aviso de anulación al paciente por WhatsApp (mensaje directo dentro de 24 h o plantilla `prescripcion_anulacion_aviso_v1` fuera de 24 h; si Meta falla, se alerta al operador para aviso telefónico manual). Si el médico genera una nueva prescripción corregida desde una anulada, se vincula mediante `reemplaza_a_id`.

### 8. Almacenamiento Privado (`prescripciones-pdfs`) y Despacho WhatsApp (`WhatsAppCloudClient`)

* **Archivo privado y vista previa CRM:** Los bytes del PDF se guardan en el bucket privado `prescripciones-pdfs` (aislado de `backend/app/services/media_cleaner.py`, que limpia `whatsapp-media`), con retención mínima de 10 años según Ley 26.529. El CRM descarga o previsualiza el PDF exclusivamente mediante `GET /api/prescripciones/{id}/pdf` (protegido por JWT + `prescripciones:ver`), que retorna el stream binario `application/pdf` directamente desde backend.
* **Envío vía `WhatsAppCloudClient`:** El servicio de prescripciones reutiliza un helper documental compartido sobre `WhatsAppCloudClient.upload_media_bytes`, `send_document_by_id`, `send_template` (`backend/app/services/whatsapp_cloud/client.py`) y `app.db.check_patient_24h_window` (`backend/app/db.py:7350`) —registrando auditoría en `mensajes` y `whatsapp_messages`, sin pasar Signed URLs a Meta y mostrando el teléfono destino antes de enviar—:
  * **Dentro de ventana de 24 h:** Sube el PDF a Meta `/media` obteniendo `media_id` y envía documento + caption con el link electrónico (o la advertencia explícita en fallback) en una sola operación atómica.
  * **Fuera de ventana de 24 h:** Usa **tres plantillas breves con texto fijo aprobadas en Meta (`es_AR`)**:
    * `prescripcion_electronica_entrega_v1`: `header` `document` (`media_id`, `filename`), `body` `{{1}}=nombre_paciente`, `{{2}}=tipo_documento`, `{{3}}=medico_nombre`, `{{4}}=link_electronico`.
    * `prescripcion_fallback_local_v1`: `header` `document` (`media_id`, `filename`), `body` `{{1}}=nombre_paciente`, `{{2}}=tipo_documento`, `{{3}}=medico_nombre` (con texto legal fijo aprobado en el cuerpo: *"Documento emitido como registro interno sin validez de receta electrónica — Ley 27.553"*).
    * `prescripcion_anulacion_aviso_v1`: sin header, `body` `{{1}}=nombre_paciente`, `{{2}}=tipo_documento`, `{{3}}=fecha_emision`, `{{4}}=motivo_anulacion`.
    * Mientras alguna plantilla esté pendiente de aprobación, las indicaciones clínicas no-receta pueden usar `comunicacion_asistencial_paciente_v1` avisando al operador, y si no existe plantilla habilitada para el caso, el sistema alerta al operador tras guardar el documento.

### 9. Esquema de Datos (`public.prescripciones_electronicas`)

| Columna | Tipo SQL / Restricción | Propósito |
| --- | --- | --- |
| `id` | `UUID PRIMARY KEY DEFAULT gen_random_uuid()` | Identificador único del documento |
| `tipo` | `TEXT NOT NULL CHECK (tipo IN ('receta','indicacion','certificado'))` | Tipo de prescripción |
| `origen` | `TEXT NOT NULL CHECK (origen IN ('historia_clinica','asesoramiento','quirofano'))` | Flujo de origen |
| `estado` | `TEXT NOT NULL CHECK (estado IN ('borrador_pendiente','emitida_electronica','emitida_fallback_local','error_emision','anulada'))` | Estado del ciclo de vida |
| `idempotency_key` | `TEXT NOT NULL UNIQUE` | Clave de idempotencia por intención de emisión |
| `version` | `INTEGER NOT NULL DEFAULT 1` | Bloqueo optimista anti-`TOCTOU` |
| `locked_at` | `TIMESTAMPTZ` | Bloqueo transaccional corto durante `POST`/`DELETE` (expira a los `60` s: `locked_at IS NULL OR locked_at < now() - interval '60 seconds'`) |
| `watermark_ultimo_id` | `INTEGER` | Último `recetaId`/`imId` del paciente en Geclisa previo al `POST` para conciliar `ReadTimeout` |
| `paciente_id` | `UUID NOT NULL REFERENCES public.pacientes(id) ON DELETE RESTRICT` | Paciente en CRM |
| `consulta_id` | `UUID REFERENCES public.consultas_oftalmo(id) ON DELETE SET NULL` | Vínculo a consulta HCE |
| `asesoria_id` | `UUID REFERENCES public.asesorias_quirurgicas(id) ON DELETE SET NULL` | Vínculo a expediente quirúrgico |
| `turno_quirofano_id` | `UUID REFERENCES public.turnos_quirofano(id) ON DELETE SET NULL` | Vínculo a turno quirúrgico |
| `emision_legacy_id` | `UUID REFERENCES public.emisiones_indicaciones_geclisa(id) ON DELETE SET NULL` | Enlace hacia historial legado |
| `reemplaza_a_id` | `UUID REFERENCES public.prescripciones_electronicas(id) ON DELETE SET NULL` | Trazabilidad tras anulación y reemplazo |
| `grupo_lote_id` | `UUID` | Agrupador opcional de indicación + certificado de un mismo acto |
| `prestador_asignado_id` | `UUID NOT NULL REFERENCES public.prestadores(id) ON DELETE RESTRICT` | Médico asignado para firmar |
| `prestador_original_id` | `UUID REFERENCES public.prestadores(id) ON DELETE SET NULL` | Médico previo en reasignaciones |
| `reasignado_por_id` | `UUID REFERENCES public.usuarios_perfil(id) ON DELETE SET NULL` | Operador/médico que reasignó |
| `reasignado_at` | `TIMESTAMPTZ` | Fecha/hora de reasignación |
| `creado_por_id` | `UUID NOT NULL REFERENCES public.usuarios_perfil(id) ON DELETE RESTRICT` | Usuario creador (médico u operador) |
| `firmado_por_medico_id` | `UUID REFERENCES public.prestadores(id) ON DELETE RESTRICT` | Médico que ejecutó la firma en Geclisa |
| `anulado_por_id` | `UUID REFERENCES public.prestadores(id) ON DELETE RESTRICT` | Médico que ejecutó la anulación |
| `geclisa_ficha_id` | `INTEGER` | `fichaId` usado en Geclisa |
| `geclisa_receta_id` | `INTEGER` | `recEncaId` retornado por Geclisa |
| `geclisa_im_id` | `INTEGER` | `imId` retornado por Geclisa |
| `geclisa_pim_id` | `INTEGER` | Plantilla `pimId` en Geclisa (ej. 54 o 55) |
| `titulo_documento` | `TEXT` | Título visible del documento |
| `diagnostico` | `TEXT` | Diagnóstico en texto libre |
| `plan_id` / `os_plan` / `nro_afiliado` | `INTEGER` / `TEXT` / `TEXT` | Cobertura seleccionada en emisión |
| `esp_id` | `INTEGER` | Especialidad Geclisa usada |
| `detalle_medicamentos_json` | `JSONB NOT NULL DEFAULT '[]'::jsonb` | Ítems de receta (`nroreg`, `generico`, dosis, etc.) |
| `texto_indicacion` | `TEXT` | Cuerpo consolidado de indicación/certificado |
| `link_electronico` | `TEXT` | URL principal de prescripción electrónica |
| `links_electronicos_json` | `JSONB NOT NULL DEFAULT '[]'::jsonb` | Links por ítem cuando aplica |
| `pdf_storage_path` | `TEXT` | Ruta en bucket privado `prescripciones-pdfs` |
| `fallback_motivo` / `ultimo_error` | `TEXT` / `TEXT` | Motivo de fallback o último error de red/validación |
| `whatsapp_status` | `TEXT NOT NULL DEFAULT 'pendiente' CHECK (whatsapp_status IN ('pendiente','enviado','fallido','no_requerido'))` | Estado de entrega al paciente |
| `whatsapp_mensaje_id` / `whatsapp_error` | `TEXT` / `TEXT` | Auditoría Meta Cloud API |
| `anulado_at` / `motivo_anulacion` | `TIMESTAMPTZ` / `TEXT` | Auditoría de anulación |
| `created_at` / `updated_at` | `TIMESTAMPTZ NOT NULL DEFAULT now()` | Timestamps de auditoría |

## Alternatives Considered

### Alternativa A: Solicitar usuario y contraseña de Geclisa en cada emisión individual

* **Pros:** Garantiza reconfirmación de credenciales en cada acto médico y evita mantener sesiones en memoria del servidor.
* **Cons:** Interrumpe el flujo de consulta y firma múltiple en quirófano, incentivando que los médicos compartan claves con personal administrativo.
* **Reason for Rejection:** Se eligió autenticación única por jornada (con expiración por turno/inactividad y validación de `usuarioNom`) porque la fricción por firma compromete la seguridad operativa de la consulta médica.

### Alternativa B: Persistir contraseñas de médicos o emitir con la cuenta de servicio compartida

* **Pros:** Permitiría que Asesoramiento y Quirófano emitan documentos de forma automática sin intervención médica.
* **Cons:** Incumple la autoría personal exigida por la Ley 27.553 y el requisito de Geclisa de autenticar al prescriptor real, además de exponer credenciales en base de datos.
* **Reason for Rejection:** El cumplimiento legal y la seguridad de credenciales impiden almacenar contraseñas o emitir bajo una cuenta genérica sin autorización activa del médico.

### Alternativa C: Persistencia dual de sesiones JWT en memoria y tabla `geclisa_sesiones_medicos`

* **Pros:** Sobreviviría a reinicios del contenedor en Railway durante la jornada sin pedir reingreso de clave.
* **Cons:** Introduce cifrado simétrico sobre variables inexistentes hoy en el entorno (`JWT_SECRET`/`FERNET`), añade una tabla más y riesgo de estado partido cuando el servidor corre en un único proceso Uvicorn (`numReplicas: 1`).
* **Reason for Rejection:** La complejidad criptográfica y de sincronización no se justifica frente a un proceso único con modal *Just-In-Time* ante reinicios eventuales.

### Alternativa D: Reutilizar `emisiones_indicaciones_geclisa` / `recetas_farmacos_oftalmo` o dividir en dos tablas nuevas

* **Pros:** Evitaría una tabla unificada nueva o mantendría esquemas separados para fármacos e indicaciones.
* **Cons:** `emisiones_indicaciones_geclisa` tiene `asesoria_id NOT NULL` acoplado a triggers y RPCs de versionado (`035`), `recetas_farmacos_oftalmo` no modela flujos electrónicos ni borradores, y dividir en dos tablas duplica consultas en la Bandeja de Firma.
* **Reason for Rejection:** Una tabla única `prescripciones_electronicas` simplifica la Bandeja de Firma, el historial y la anulación mientras congela las dos tablas heredadas en solo lectura.

### Alternativa E: Enviar Signed URLs de Supabase Storage a Meta Cloud API o almacenar PDFs en `whatsapp-media` / disco local

* **Pros:** Evita usar el endpoint `/media` de Meta o reutiliza almacenamiento existente.
* **Cons:** El disco de Railway es efímero, `media_cleaner.py` depura periódicamente `whatsapp-media`, y las Signed URLs obligan a elegir entre expiración temprana antes de descarga asíncrona de Meta o exposición de PHI sin autenticación en una URL portadora.
* **Reason for Rejection:** Subir los bytes directamente a Meta vía `WhatsAppCloudClient.upload_media_bytes` y archivar en el bucket privado `prescripciones-pdfs` elimina la exposición de URLs portadoras y asegura retención de 10 años.

### Alternativa F: Usar una única plantilla Meta híbrida (link oficial y fallback por variable) o reutilizar la plantilla actual

* **Pros:** Reduce la cantidad de plantillas a aprobar en Meta.
* **Cons:** La plantilla actual (`entrega_indicaciones_postquirurgicas_pdf`) carece de campo para link o advertencia, y una plantilla única con textos legales largos por variable aumenta el riesgo de rechazo de Meta y errores de formato.
* **Reason for Rejection:** Plantillas breves con texto legal fijo (`prescripcion_electronica_entrega_v1`, `prescripcion_fallback_local_v1`, `prescripcion_anulacion_aviso_v1`) evitan el rechazo de revisión de Meta y garantizan claridad normativa.

### Alternativa G: Firma en lote síncrona en backend (`POST /firmar-lote`) y edición silenciosa post-emisión

* **Pros:** Centralizaría el bucle en un endpoint único y permitiría editar textos en CRM sin anular en Geclisa.
* **Cons:** Encadenar 10–20 emisiones con llamadas externas en un solo HTTP request supera el timeout de proxy/navegador (30–60 s), y editar localmente sin `DELETE` en Geclisa deja vigente una receta distinta en farmacia.
* **Reason for Rejection:** La iteración 1 a 1 desde frontend sobre `POST /{id}/firmar` elimina timeouts HTTP, y toda corrección post-emisión exige `DELETE` en Geclisa + nueva emisión vinculada por `reemplaza_a_id`.

---

## Risks & Mitigations

| Riesgo | Impacto | Mitigación |
| --- | --- | --- |
| **Transporte HTTP plano hacia Geclisa (`:88`)** | Exposición en tránsito de contraseñas médicas en `/connect/token` y PHI | Exigir acceso por VPN/túnel cifrado o endpoint HTTPS de Geclisa antes de habilitar login médico en producción; mantener `verify` configurable en producción. |
| **0/167 prestadores con `refeps`/`sexo` en Geclisa** | Fallo de todas las indicaciones/certificados electrónicos en Paso 2 | Carga previa obligatoria en Fase 0 para los médicos piloto y verificación mediante pre-chequeo antes de habilitar Fase 1. |
| **Límites de tasa y latencia en `QBI2`/Geclisa y Meta Cloud API** | Timeouts en picos de consultorio o rechazo de lote | Procesamiento 1 a 1 desde frontend con `timeout=15s`, `allow_retry=False` en escrituras, caché TTL de `600s` en pre-chequeo y reconciliación determinista ante `ReadTimeout`. |
| **Demora o rechazo de plantillas Meta** | Imposibilidad de notificar fuera de ventana de 24 h | Alta temprana de las 3 plantillas breves en Fase 0; uso de `comunicacion_asistencial_paciente_v1` en indicaciones compatibles mientras estén en revisión y alerta explícita al operador si no hay plantilla disponible. |
| **Retención legal y tamaño del bucket `prescripciones-pdfs`** | Incumplimiento de Ley 26.529 (10 años) o abuso de espacio | Políticas RLS `deny-all` para clientes directos (acceso exclusivo vía service role en FastAPI), `file_size_limit = 10 MB`, `allowed_mime_types = ['application/pdf']`, exclusión total de `media_cleaner.py`. |
| **Desincronización tras reinicio del contenedor** | Pérdida de sesiones Geclisa en RAM durante despliegue | Despliegues fuera de horario de atención y modal *Just-In-Time* al detectar HTTP `401` o sesión ausente sin bloquear borradores pendientes. |

## Non-Functional Requirements

* **Security & Privacy:**
  * Las contraseñas médicas jamás se registran en logs, respuestas HTTP ni base de datos; el acceso directo de clientes a `prescripciones_electronicas` y al bucket `prescripciones-pdfs` queda bloqueado mediante `RLS deny-all`, canalizando toda lectura/escritura vía FastAPI con RBAC.
  * El envío por WhatsApp muestra explícitamente el número destino en la confirmación cuando la acción es manual y utiliza `media_id` de Meta Cloud API sin exponer Signed URLs externas (la descarga/vista previa en CRM se sirve como stream binario autenticado vía `GET /api/prescripciones/{id}/pdf`).
  * `resolve_authenticated_physician` rechaza con HTTP `403` a cualquier usuario (incluido `admin`) sin registro activo en `prestadores` y valida `usuarioNom == geclisa_username` contra Geclisa al iniciar sesión.
* **Reliability, Integrity & Latency:**
  * Todas las escrituras en Geclisa aplican `timeout=15` s, `allow_retry=False` (suprimiendo también fallback por IP tras `ReadTimeout`) y bloqueo optimista/transaccional (`version` + `locked_at`).
  * El caché de pre-chequeo de prestadores/componentes de obras sociales tiene TTL exacto de `600` s con parámetro `force_refresh=true`.
* **Rollout & Rollback:**
  * Despliegue por fases (Fase 0 -> Fase 1 Historia Clínica -> Fase 2 Asesoramiento/Quirófano/Bandeja) controlado mediante variable `PRESCRIPCIONES_ELECTRONICAS_ENABLED` en `config_service.py` / `.env`.
  * Umbral de rollback: si se supera un `30%` de fallos externos consecutivos en ventana de `15` min o falla general de `QBI2`, apagar el flag desactiva nuevas emisiones electrónicas (indicaciones/certificados operan en registro local Geclisa `emitida_fallback_local` con banner y recetas quedan en alerta manual de contingencia en papel/Geclisa Web) sin afectar la lectura histórica ni anular documentos ya emitidos.

--------------------------------------------------------------------------------

## Detailed Implementation Plan

### Fase 0: Prerrequisitos, Sonda de Contrato y Plantillas Meta (Sin cambios de esquema ni UI)

1. **`scripts/verify_geclisa_prescripcion_e2e.py` (Create):**
   * Script manual con `GECLISA_API_BASE_URL` forzado/verificado a `http://apigeclisa.centrovision.com.ar:88` (advirtiendo si difiere del default `creogeclisa`) y flag explícito `--execute-write` (solo lectura por defecto).
   * En modo `--execute-write` sobre DNI `33516799` (`fichaId=242646`), usando credenciales de médico piloto y teléfono de prueba controlado (`--test-phone`): confirma respuesta de `POST /api/Recetas` en obra social habilitada vs. no habilitada, confirma parámetro `{imId}` vs. `{preId}` de `puede-editar-eliminar-indicacion-medica`, prueba `pimId=54/55`, descarga PDF + link, ejecuta envío WhatsApp de verificación y **ejecuta obligatoriamente `DELETE` de limpieza** verificando que desaparezca como vigente.
2. **Carga de datos REFEPS en Geclisa y alta Meta:** Poblar `refeps` y `sexo` en Geclisa para médicos piloto (actualmente `0/167`), validar canal seguro (HTTPS/VPN) para `/connect/token` y enviar a aprobación en Meta Business Manager las tres plantillas (`prescripcion_electronica_entrega_v1`, `prescripcion_fallback_local_v1`, `prescripcion_anulacion_aviso_v1`, idioma `es_AR`).
   * **Checkpoint Fase 0:** Sonda ejecutada con salida código `0` documentando códigos de respuesta reales de `POST /api/Recetas` y `puede-editar-eliminar-indicacion-medica`.

---

### Fase 1: Base de Datos, Backend Core, Historia Clínica y WhatsApp

#### 1. `database/migrations/036_prescripciones_electronicas.sql` (Create)

* **Type / Scope:** Migración SQL Postgres, RBAC y Storage (siguiendo numeración `036` sobre `database/migrations/`).
* **Proposed Changes:**
  * Crear tabla `public.prescripciones_electronicas` con el DDL exacto de la Sección 9 + índices en `(estado, prestador_asignado_id, created_at)`, `(paciente_id, created_at DESC)`, `(consulta_id)`, `(asesoria_id)` y `(turno_quirofano_id)`.
  * Alterar `public.prestadores` agregando `usuario_perfil_id UUID UNIQUE REFERENCES public.usuarios_perfil(id) ON DELETE SET NULL`, `geclisa_username TEXT`, `id_refeps TEXT`, `sexo TEXT CHECK (sexo IN ('M','F'))`, `esp_id_default INTEGER DEFAULT 37`.
  * Alterar `public.plantillas_indicaciones_crm` agregando `tipo_prescripcion TEXT NOT NULL DEFAULT 'indicacion' CHECK (tipo_prescripcion IN ('indicacion','certificado'))` y `soporta_prescripcion_electronica BOOLEAN NOT NULL DEFAULT false`.
  * Alterar `public.turnos_quirofano` agregando `indicaciones_postqx_prescripcion_id UUID REFERENCES public.prescripciones_electronicas(id) ON DELETE SET NULL`.
  * Insertar en `public.modulos` (`codigo='prescripciones'`, `nombre='Prescripciones Electrónicas'`, `orden=17`, `activo=true`, `icono='FileSignature'`) e insertar permisos en `public.rol_permisos` (`ver`, `crear_borrador`, `firmar_emitir`) resolviendo los roles mediante `SELECT id FROM public.roles WHERE codigo IN (...)` para los roles existentes (`admin`: `ver`; `medico`: `ver`, `crear_borrador`, `firmar_emitir`; `recepcion`, `monitor_quirofano`, y `jefe_asesoramiento` si existe en el entorno: `ver`, `crear_borrador`; `auditor`: `ver`), evitando fallos por FK si algún rol opcional no está poblado.
  * Habilitar RLS `deny-all` para acceso cliente en `prescripciones_electronicas` (operación backend vía `service_role`) y crear bucket privado `prescripciones-pdfs` en `storage.buckets` (`public=false`, `file_size_limit=10485760`, `allowed_mime_types=['application/pdf']`) con políticas `storage.objects` restringidas.

#### 2. `backend/app/auth.py` (Modify)

* **Type / Scope:** Corrección de esquema RBAC y resolución médica.
* **Proposed Changes:**
  * Corregir `verificar_permiso_usuario` reemplazando `.eq("auth_user_id", auth_user_id)` por `.eq("id", str(uid))` (columna real de `usuarios_perfil`) y agregando `.eq("permitido", True)` sobre `rol_permisos(modulo_codigo, accion, permitido)` sin alterar el comportamiento existente de `require_any_module_permission`.
  * Agregar `resolve_authenticated_physician(request) -> PhysicianContext` que valida `prescripciones:firmar_emitir`, consulta `prestadores` por `usuario_perfil_id = uid` y rechaza con HTTP `403` si no existe prestador activo vinculado o si `geclisa_pre_id` es nulo (sin bypass para `admin`).

#### 3. `backend/app/services/geclisa_auth_service.py` y `backend/app/services/config_service.py` (Create / Modify)

* **Type / Scope:** Sesión JWT médica en RAM y feature flag.
* **Proposed Changes:**
  * En `config_service.py`: exponer flag `PRESCRIPCIONES_ELECTRONICAS_ENABLED` (default `True` tras Fase 0) y configuración de nombres de plantillas Meta (`WA_TEMPLATE_PRESCRIPCION_VALIDA`, `WA_TEMPLATE_PRESCRIPCION_FALLBACK`, `WA_TEMPLATE_PRESCRIPCION_ANULACION`).
  * En `geclisa_auth_service.py`: implementar `GeclisaPhysicianSessionManager` en memoria RAM por `usuario_perfil_id`, validando identidad vía `GET /api/Usuarios/current` (`usuarioNom == prestadores.geclisa_username`), expiración `min(jwt_exp, inicio + 12h, ultima_actividad + 4h)` e invalidación en `logout` o HTTP `401`.

#### 4. `backend/app/services/geclisa_client.py` (Modify)

* **Type / Scope:** Cliente HTTP Geclisa `v3.25`.
* **Proposed Changes:**
  * Extender `_do_request(..., allow_retry: bool = True)`: cuando `allow_retry=False`, suprimir reintentos, suprimir fallback por IP tras `ReadTimeout` (fallback IP solo por error DNS previo a conexión) y no abrir `_circuit_open_until`. Propagar excepción específica `GeclisaUnauthorizedError` ante HTTP `401` cuando se use `token_override`.
  * Parametrizar `token_override: Optional[str] = None` en `_get_headers`, `obtener_usuario_actual(token_override=None)` (ya existente en `geclisa_client.py:240`), `obtener_pdf_indicacion_geclisa(im_id, token_override=None)` y `emitir_indicacion_medica_geclisa(..., token_override=None, allow_retry=False)`.
  * Agregar métodos: `buscar_medicamentos(...)` (`GET /api/Medicamentos/Buscar`), `listar_prestadores_prescripcion_electronica(...)`, `obtener_componentes_receta_os()` (combinando `-status` y `/componentes-recetas-electronicas` con caché TTL `600s`), `obtener_config_plantillas_prescripcion()`, `crear_receta(payload, token)`, `filtrar_recetas(params, token_override=None)`, `obtener_links_receta(receta_id, token_override=None)`, `obtener_pdf_receta(receta_id, token_override=None)`, `validar_permiso_receta(receta_id, es_eliminar=True, token_override=None)`, `anular_receta(receta_id, token)`, `emitir_prescripcion_electronica_indicacion(payload, token)`, `obtener_link_prescripcion_indicacion(im_id, token_override=None)`, `validar_permiso_indicacion(doc_or_pre_id, token_override=None)` y `anular_indicacion(im_id, token)`.
  * **Contratos JSON exactos Geclisa `v3.25` (según Swagger `docs/geclisa_swagger.json`):**
    * `POST /api/Recetas` (`RecetaDTO`): `{ fichaId: int, preId: int, tdId: int, nroDoc: string, planId: int|null, osPlan: string, nroAfil: string, diagnostico: string, espId: int, observaciones: string, detalle: [{ nroreg: number, generico: string, presentacion: string, cant: int, sugerencia: string, frecuencia: string, dosis: string, observaciones: string }] }` -> devuelve `recEncaId` / objeto receta.
    * `POST /api/IndicacionesMedicas` (`SaveIndicacionMedicaDTO`): `{ imId: null, preId: int, fichaId: int, meId: int|null, osPlan: string, planId: int|null, espId: int, nroAfiliado: string, imTexto: string, usuAlta: string, esInternado: false, fecha: "YYYY-MM-DDT00:00:00", hora: int }` -> devuelve `imId`.
    * `POST /api/IndicacionesMedicas/emitir-prescripcion-electronica-indicacion` (`EmitirPrescripcionIndicacionRequestDTO`): `{ imId: int, pimId: int, sexoPaciente: string, sexoPrestador: string, idRefepsPrestador: string }`.
    * `POST /api/Recetas/filtrar` (`RecetasParamsDTO`): `{ fechaInicio: string, fechaFin: string, fichaId: int, preId: int, hcProbIds: int[] }` -> lista de recetas con `recEncaId`.
    * `GET /api/Medicamentos/Buscar`: query params `Descripcion` (o `NroReg`), `PorDroga`, `OsId`, `PageNumber`, `PageSize` -> `{ items: [{ nroreg, generico, presentacion, sugerencia, tipoCoincidencia }], totalCount, hasNextPage }`.

#### 5. `backend/app/services/prescripciones_service.py` y `backend/app/services/indicaciones_pdf_service.py` (Create / Modify)

* **Type / Scope:** Servicio de dominio, estampado PDF fallback y envío WhatsApp (reutiliza `WhatsAppCloudClient` de `backend/app/services/whatsapp_cloud/client.py` sin modificarlo, y `app.db.check_patient_24h_window` de `backend/app/db.py:7350`; `pypdf>=4.0.0` y `reportlab==4.1.0` ya están declarados en `backend/requirements.txt`).
* **Proposed Changes:**
  * Crear `backend/app/services/prescripciones_service.py`: validación de cobertura (`buscar_candidatos_por_dni` + `obtener_cobertura_paciente`), verificación de `idempotency_key` UUID v4 enviado por el frontend por intención (y rotación explícita desde UI/servicio al reintentar tras `error_emision`), bloqueo `locked_at` (TTL `60` s) + `version`, reconciliación automática ante `ReadTimeout` (`watermark_ultimo_id` + `filtrar` / `ficha` / `prescripcion-electronica-link`), aislamiento Paso 1 vs Paso 2 en indicaciones/certificados, estampado de banner `"SIN VALIDEZ ELECTRÓNICA — LEY 27.553"` sobre PDFs fallback con `pypdf`/`reportlab`, almacenamiento en `prescripciones-pdfs`, hidratación bajo demanda si falta PDF/link, anulación con `DELETE` + `reemplaza_a_id`, y despacho WhatsApp reutilizando un helper compartido sobre `WhatsAppCloudClient.upload_media_bytes`, `send_document_by_id`, `send_template` y `app.db.check_patient_24h_window`.
  * En `backend/app/services/indicaciones_pdf_service.py`: agregar parámetro `es_fallback_local: bool = False` que ignore `cfg.get("pie_pagina")` y reemplace la leyenda de validación clínica por `"Registro interno sin validación electrónica (Ley 27.553)"`.

#### 6. `backend/app/routers/prescripciones.py`, `backend/app/main.py` y `backend/app/services/historia_oftalmo_service.py` (Create / Modify)

* **Type / Scope:** API REST con contratos Pydantic explícitos e integración HCE.
* **Proposed Changes:**
  * Crear `backend/app/routers/prescripciones.py` (`401` sesión Geclisa vencida, `403` permiso RBAC o sin vínculo en `prestadores`, `409` conflicto de `version`/`locked_at`, `422` validación DTO, `502`/`504` falla externa):

| Método y Ruta | Permiso RBAC | Request (Pydantic / Query) | Response Principal |
| --- | --- | --- | --- |
| `POST /sesion-geclisa/login` | `prescripciones:firmar_emitir` (+ médico vinculado) | `{ username, password }` | `{ activa, geclisa_username, expires_at }` |
| `GET /sesion-geclisa/estado` | `prescripciones:firmar_emitir` | — | `{ activa, geclisa_username, expires_at }` |
| `POST /sesion-geclisa/logout` | `prescripciones:firmar_emitir` | — | `{ activa: false }` |
| `GET /medicamentos/buscar` | `prescripciones:ver` | `?q=&por_droga=&os_id=&page=` | `{ items, totalCount, hasNextPage }` |
| `GET /habilitacion` | `prescripciones:ver` | `?paciente_dni=&os_id=&force_refresh=` | `{ prestador_habilitado, os_habilitada, ficha, planes }` |
| `GET /plantillas` | `prescripciones:ver` | `?tipo=` | `{ plantillas }` |
| `GET /` | `prescripciones:ver` | `?paciente_id=&consulta_id=&asesoria_id=&estado=` | `{ prescripciones, legacy_indicaciones, legacy_recetas }` |
| `GET /bandeja-firma` | `prescripciones:ver` | `?prestador_id=&solo_mias=` | `{ items, total }` |
| `POST /borradores` | `prescripciones:crear_borrador` | `{ tipo, origen, paciente_id, prestador_asignado_id, payload..., idempotency_key }` | `{ prescripcion }` (`201`) |
| `PUT /borradores/{id}` | `prescripciones:crear_borrador` | `{ expected_version, prestador_asignado_id?, payload... }` | `{ prescripcion }` (`409` si cambia `version`) |
| `POST /emitir` | `prescripciones:firmar_emitir` (+ sesión Geclisa) | `{ tipo, origen, paciente_id, payload..., idempotency_key, enviar_whatsapp }` | `{ prescripcion, whatsapp }` |
| `POST /{id}/firmar` | `prescripciones:firmar_emitir` (+ sesión Geclisa) | `{ expected_version, enviar_whatsapp }` | `{ prescripcion, whatsapp }` |
| `POST /{id}/anular` | `prescripciones:firmar_emitir` (+ sesión Geclisa) | `{ expected_version, motivo, notificar_whatsapp }` | `{ prescripcion, whatsapp_anulacion }` |
| `POST /{id}/enviar-whatsapp` | `prescripciones:crear_borrador` o `firmar_emitir` | `{ telefono_confirmado? }` | `{ whatsapp_status, mensaje_id }` |
| `GET /{id}/pdf` | `prescripciones:ver` | — | Stream binario `application/pdf` |

  * Registrar router en `backend/app/main.py` y exponer prescripciones vinculadas en `historia_oftalmo_service.py` (`get_or_create_historia`).

#### 7. Frontend Historia Clínica y Componentes Compartidos (Create / Modify)

* **Create:**
  * `frontend/src/lib/prescripcionesApi.ts` (cliente tipado e interfaces TypeScript)
  * `frontend/src/components/prescripciones/ModalSesionGeclisa.tsx`
  * `frontend/src/components/prescripciones/CompositorRecetaElectronica.tsx`
  * `frontend/src/components/prescripciones/CompositorIndicacionCertificado.tsx`
  * `frontend/src/components/prescripciones/HistorialPrescripcionesPaciente.tsx` (badges explícitos para los 5 estados + acciones de PDF, link, reenvío WhatsApp, reintentar Paso 2 y Anular)
* **Modify:**
  * `frontend/src/components/historia-clinica/tabs/TabRecetasMedicamentos.tsx` (reemplazar carga en `recetas_farmacos_oftalmo` por emisión electrónica + vista solo lectura histórica)
  * `frontend/src/components/historia-clinica/tabs/TabIndicaciones.tsx` (reemplazar guías estáticas por `CompositorIndicacionCertificado` con soporte de certificados `pimId` 54/55)
  * `frontend/src/components/historia-clinica/DrawerAccionesRapidas.tsx` (unificar pestaña `Fármacos` hacia `/api/prescripciones`)
  * `frontend/src/components/ModalHistoriaClinica.tsx` (pasar contexto de consulta, `paciente_id`, `ModalSesionGeclisa` y refresco de historial unificado)
  * `frontend/src/config/modules.ts` (registrar `prescripciones` con `order: 17` y permisos `ver`, `crear_borrador`, `firmar_emitir`)
* **Tests iniciales de Fase 1 (`Create / Modify`):**
  * `backend/tests/test_prescripciones_electronicas.py` (Create — pruebas base de sesión médica, `allow_retry=False`, reconciliación de `ReadTimeout`, aislamiento Paso 1/2, estampado fallback, anulación e `idempotency_key`).
  * `backend/tests/test_api_security.py` (Modify — validar protección RBAC/JWT en `/api/prescripciones/*`, incluido `GET /api/prescripciones/{id}/pdf`).
* **Checkpoint Fase 1:**
  * `cd backend && pytest tests/test_prescripciones_electronicas.py tests/test_api_security.py` con exit code `0`.
  * `cd frontend && npx tsc --noEmit && npm run lint -- --max-warnings=0 && npm run build` con exit code `0`.

---

### Fase 2: Asesoramiento, Quirófano en Vivo, Bandeja de Firma Médica y Ajustes Admin

#### 8. `backend/app/services/indicaciones_service.py` y `backend/app/main.py` (Modify)

* **Type / Scope:** Bloqueo de reedición silenciosa y migración de rutas quirúrgicas.
* **Proposed Changes:**
  * En `indicaciones_service.py`: bloquear `_append_version_emision` cuando exista una fila asociada en `prescripciones_electronicas` (`emision_legacy_id`) en estado distinto de `borrador_pendiente`; extraer helper compartido de despacho WhatsApp sobre `WhatsAppCloudClient` evitando duplicación.
  * En `main.py`: actualizar `POST /api/expediente-quirurgico/{asesoria_id}/emitir-indicaciones`, `GET /api/turnos-quirofano/{turno_id}/preparar-indicaciones-postqx` (`main.py:8170`), `POST /api/turnos-quirofano/{turno_id}/enviar-indicaciones-postqx` (`main.py:8188`) y `PUT /api/indicaciones/emisiones/{emision_id}/reeditar` para proteger emisiones electrónicas y proyectar estado hacia `turnos_quirofano` / `asesorias_quirurgicas` (corrigiendo también la consulta inexistente a tabla `usuarios` en `_resolver_operador_autenticado` hacia `usuarios_perfil`).

#### 9. Frontend Quirófano, Asesoramiento, Bandeja de Firma y Ajustes (Create / Modify)

* **Create:**
  * `frontend/src/components/prescripciones/BandejaFirmaMedicaDrawer.tsx` (filtros, confirmación de reasignados y bucle secuencial 1 a 1 sobre `POST /{id}/firmar` con progreso por ítem; sin endpoint `/firmar-lote`).
* **Modify:**
  * `frontend/src/components/quirofano/SeccionIndicacionesExpediente.tsx` (crear borradores consolidados + certificado en `/api/prescripciones/borradores` y mostrar estado de firma/fallback).
  * `frontend/src/components/quirofano/ModalEnviarIndicacionesQuirofano.tsx` y `frontend/src/components/quirofano/ModalIndicacionesMedicasCaso.tsx` (crear borradores pendientes desde Quirófano en Vivo y bloquear edición post-emisión).
  * `frontend/src/components/Navigation.tsx` (botón de acceso a `BandejaFirmaMedicaDrawer` para médicos sin polling global adicional en esta fase).
  * `frontend/src/components/settings/PrestadoresSettingsCard.tsx` y `frontend/src/components/settings/IndicacionesTemplateDesignerCard.tsx` (permitir vincular `usuario_perfil_id`, `geclisa_username`, `id_refeps`, `sexo`, `esp_id_default`, `tipo_prescripcion` y `soporta_prescripcion_electronica`, actualizando sus endpoints en `backend/app/main.py`: `POST /api/prestadores`, `PUT /api/prestadores/{id}`, `POST /api/indicaciones/plantillas` y `PUT /api/indicaciones/plantillas/{plantilla_id}`).

#### 10. Ampliación de Pruebas Quirúrgicas y Bandeja (Modify)

* **Modify:**
  * `backend/tests/test_prescripciones_electronicas.py` (Modify): agregar casos de flujo delegado (borradores de Asesoramiento/Quirófano, reasignación `PUT /borradores/{id}`, conflicto `409` por `TOCTOU` y proyección de estado a `turnos_quirofano`).
  * `backend/tests/test_indicaciones_service.py` (Modify): verificar bloqueo de `_append_version_emision` ante vínculo electrónico, parámetro `es_fallback_local=True` anulando pie personalizado y compatibilidad de firma con tests previos.
* **Checkpoint Fase 2:**
  * `cd backend && pytest tests/test_prescripciones_electronicas.py tests/test_indicaciones_service.py tests/test_api_security.py` con exit code `0`.
  * `cd frontend && npx tsc --noEmit && npm run lint -- --max-warnings=0 && npm run build` con exit code `0`.

### Verification Plan

* **Compilation & Static Checks:**
  * `cd backend && .\venv\Scripts\python.exe -c "from app.main import app; assert app is not None"` -> exit code `0`.
  * `cd frontend && npx tsc --noEmit && npm run lint -- --max-warnings=0 && npm run build` -> exit code `0`.
* **Unit & Integration Tests (Backend):**
  * `cd backend && pytest tests/test_prescripciones_electronicas.py tests/test_indicaciones_service.py tests/test_api_security.py` -> exit code `0`, todas las aserciones aprobadas.
* **E2E / Acceptance Verification (Geclisa `v3.25` + DNI `33516799`):**
  * Con `GECLISA_API_BASE_URL=http://apigeclisa.centrovision.com.ar:88` y credenciales de un médico piloto con `refeps`/`sexo` cargados:
    1. Emitir desde Historia Clínica una receta electrónica para DNI `33516799` (`fichaId=242646`), confirmar `recEncaId` en `POST /api/Recetas/filtrar`, archivo en bucket `prescripciones-pdfs` y entrega exitosa por WhatsApp (PDF + link electrónico) a teléfono controlado.
    2. Crear borrador desde Asesoramiento/Quirófano, aprobarlo desde `BandejaFirmaMedicaDrawer` (incluyendo prueba de indicación/certificado) y validar envío WhatsApp.
    3. Anular (`DELETE` HTTP `200`/`204`) los documentos de prueba generados en Geclisa, verificando que `POST /{id}/anular` marque `estado = 'anulada'` en Supabase **conservando** el PDF en `prescripciones-pdfs` por retención legal (Ley 26.529), y ejecutando la limpieza del artefacto de prueba exclusivamente desde `scripts/verify_geclisa_prescripcion_e2e.py`.

--------------------------------------------------------------------------------

*Drafted with EGM*
