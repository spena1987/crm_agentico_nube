# Emisión Delegada de Recetas e Indicaciones Electrónicas (Híbrido C + B)

*   **Author:** malko
*   **Status:** Approved
*   **Date:** 2026-12-30

--------------------------------------------------------------------------------

## Overview

Este diseño habilita a los **4 coordinadores** de la clínica para emitir y anular **recetas electrónicas de drogas (vía QBI2)** e **indicaciones médicas, certificados, recetas de anteojos y pedidos de estudios con firma electrónica** a nombre de cualquier prestador habilitado del staff, tanto en **cirugías** como en **consultorio general/ambulatorio**.

La solución adopta el **camino híbrido C + B**, respaldado por las pruebas empíricas de la **Fase 0** contra la API de Geclisa (`http://apigeclisa.centrovision.com.ar:88`):

*   **Camino C (Recetas electrónicas de drogas):** emisión directa delegada sin login del médico usando la sesión propia de Geclisa del coordinador (o la cuenta configurada `spena` cuando corresponda) y enviando el `preId` del prestador seleccionado.
*   **Camino B (Indicaciones médicas, certificados, recetas de anteojos y pedidos de estudios electrónicos):** pool efímero de tokens JWT cifrados en Redis indexados por `prestador_id` (sin persistir contraseñas en texto plano ni cifrado reversible), porque Geclisa exige el JWT del médico para el Paso 2 electrónico y la eliminación (`DELETE`).

En ambos caminos, el CRM registra por separado **quién operó realmente** (`emitido_por_usuario_id`, `anulado_por_usuario_id`) y **en nombre de qué médico se emitió** (`firmado_por_medico_id` / `prestador_id`).

### Glosario mínimo

*   **Geclisa:** sistema de gestión clínica e historia clínica electrónica externo cuya API (`v3.25`) almacena recetas, indicaciones y prestadores.
*   **QBI2 / APIRecipe:** validador externo invocado por Geclisa en el Paso 2 para firmar y generar el PDF/link legal de una receta o indicación electrónica.
*   **REFEPS (`id_refeps`):** Registro Federal de Establecimientos y Profesionales de la Salud; identificador requerido por QBI2 junto con el `sexo` del prestador.
*   **Ley 27.553:** normativa argentina de receta electrónica que exige trazabilidad e identificación inequívoca del profesional prescriptor.
*   **`borradores` / `bandeja-firma`:** flujo existente del CRM donde un operador carga un documento en estado `borrador_pendiente` para que el médico lo firme con su propia sesión.
*   **`ficha` (`geclisa_ficha_id`):** identificador de la historia clínica/paciente en Geclisa.
*   **`usuAlta` (`usu_alta`):** campo de texto informativo de autor de alta en `SaveIndicacionMedicaDTO` de Geclisa (en Fase 0 se comprobó que Geclisa lo ignora para autorizar Paso 2 y `DELETE`).

## The Problem

Hoy los coordinadores emiten prescripciones para cirugía y ambulatorio iniciando sesión manualmente en Geclisa con el usuario y la contraseña personal de cada médico.

El CRM actual impide delegar este flujo por tres razones:

1.  **Sesión 1:1 estricta:** [geclisa_auth_service.py](file:///d:/Github/crm_agentico_nube/backend/app/services/geclisa_auth_service.py) almacena un único JWT por `usuario_perfil_id`, exige que `/api/Usuarios/current` coincida con `prestadores.geclisa_username`, inicializa Redis una sola vez al importar el módulo y hace fallback silencioso a RAM local y a `SUPABASE_JWT_SECRET` / `WEBHOOK_SECRET`.
2.  **Autorización rígida:** `resolve_authenticated_physician()` en [auth.py](file:///d:/Github/crm_agentico_nube/backend/app/auth.py) exige vínculo 1:1 en `prestadores` con `prescripciones:firmar_emitir`.
3.  **Auditoría mezclada:** `prescripciones_electronicas` guarda `prestador_id` en `anulado_por_id` y carece de `emitido_por_usuario_id`, impidiendo saber qué usuario del CRM emitió o anuló.

En la **Fase 0** (usuario Geclisa `spena`, prestador `MAURO, SUSANA` `preId=928`, paciente DNI `33516799`, `fichaId=242646`):

*   **Recetas (`POST /api/Recetas` → `crear-receta-recipe` → `links` → `reporte-pdf` → `DELETE`):** todas respondieron **HTTP 200** con el JWT de `spena` y `preId=928`.
*   **Indicaciones (`POST /api/IndicacionesMedicas` → Paso 2 electrónico → `DELETE`):** Paso 1 respondió HTTP 200 (`imId=616264`, `imId=616265`), pero tanto el Paso 2 electrónico como `DELETE` devolvieron **HTTP 400** (`"No tiene permisos..."`), incluso enviando `usuAlta="smauro"`.
*   La clínica no puede vincular los prestadores al usuario `spena` en Geclisa.

## Goals

*   Permitir a los 4 coordinadores con permiso RBAC explícito (`prescripciones:emitir_delegado`, `prescripciones:anular_delegado`) emitir y anular **recetas electrónicas de drogas** mediante emisión directa delegada sin login del médico (**Camino C**).
*   Permitir a los mismos coordinadores emitir y anular **indicaciones médicas, certificados, recetas de anteojos y pedidos de estudios electrónicos** usando un pool efímero de JWTs cifrados en Redis indexados por `prestador_id`, sin almacenar contraseñas (**Camino B**).
*   Separar en forma inmutable `creado_por_id`, `emitido_por_usuario_id` y `anulado_por_usuario_id` (UUIDs de `usuarios_perfil`) de `firmado_por_medico_id` (`prestador_id`).
*   Exigir opt-in explícito por médico (`prestadores.permite_emision_delegada BOOLEAN NOT NULL DEFAULT false`) y borrado proactivo en Redis al desactivarlo.
*   Mostrar estado *pre-flight* por prestador antes de emitir (`listo_receta_c`, `listo_indicacion_b`, `sesion_medica_vencida`, `falta_firma`, `falta_refeps`, `delegacion_deshabilitada`).
*   No alterar el contrato ni el comportamiento del flujo directo 1:1, verificado mediante la suite de regresión (`test_prescripciones_electronicas.py` y `test_prescripciones_receta_anteojos.py`).

## Non-Goals

*   Persistir contraseñas personales de médicos en **texto plano o cifrado reversible** en base de datos, variables de entorno o logs.
*   Modificar o forzar vínculos 1:1 en `prestadores` de Supabase (p. ej., pisar `smauro` con `spena`).
*   Emitir de forma delegada medicamentos regulados especiales (**psicotrópicos, estupefacientes o receta archivada**) sin intervención directa del médico.
*   Permitir que un coordinador ejecute `POST /{id}/forzar-fallback` (queda restringido al médico titular).
*   Reemplazar el flujo de `borradores` + `bandeja-firma`.

## Open Questions (Defaults Adoptados para Fase 1)

*   **Q1 — TTL de sesiones:** adoptado como configuración por variables de entorno con defaults estrictos para Camino B: `GECLISA_DELEGATED_IDLE_SECONDS=7200` (2 h) y `GECLISA_DELEGATED_MAX_SHIFT_SECONDS=28800` (8 h). Camino C mantiene los límites actuales del manager (`4 h` idle / `12 h` turno).
*   **Q2 — Alcance de revocación por médico:** Fase 1 usa `rol_permisos` (`prescripciones:emitir_delegado`, `prescripciones:anular_delegado`) + `prestadores.permite_emision_delegada BOOLEAN NOT NULL DEFAULT false` (opt-in explícito). Una tabla N:M `delegaciones_prescripcion (coordinador_id, prestador_id)` queda diferida para Fase 2 si la clínica requiere restringir coordinadores por subconjunto de médicos.
*   **Q3 — Criterio de exclusión de fármacos (fail-closed):** mientras el vademécum de Geclisa no devuelva un indicador verificado de receta archivada/psicotrópico, la validación en `_validar_exclusion_delegada()` opera en modo **fail-closed**: solo se permiten recetas delegadas cuyas monodrogas coincidan con una *allowlist* oftálmica configurable (`app_settings.json` / variable de config curada por Dirección Médica); cualquier droga fuera de lista devuelve HTTP 422 y deriva a firma directa del médico.

## Critical User Journeys (CUJs)

### CUJ 1: Coordinador emite receta electrónica de drogas (Camino C)

*   **Given**: El coordinador tiene `prescripciones:emitir_delegado`, sesión Geclisa propia activa en Redis, y selecciona paciente + prestador con `permite_emision_delegada = true`, `geclisa_pre_id`, `id_refeps`, `sexo` y `firma_url`.
*   **When**: Carga medicamentos incluidos en la *allowlist* oftálmica, revisa la confirmación inline (paciente + médico responsable + flujo `Cirugía`/`Ambulatorio` + `Camino C`) y confirma **Emitir receta**.
*   **Then**: El backend usa el JWT de Camino C y `preId` del médico contra `POST /api/Recetas` y `POST /api/ObrasSociales/crear-receta-recipe`; guarda `emitido_por_usuario_id` (coordinador), `firmado_por_medico_id` (médico), `es_delegada=true`, `modo_emision='delegada_nativa'`; devuelve el PDF combinado y el link QBI2.

### CUJ 2: Coordinador emite indicación, certificado, receta de anteojos o pedido de estudios (Camino B)

*   **Given**: El coordinador tiene `prescripciones:emitir_delegado`, el prestador tiene `permite_emision_delegada = true` y existe un JWT efímero vigente en Redis bajo `geclisa:delegated_physician:{prestador_id}`.
*   **When**: Selecciona el tipo de documento y confirma **Emitir**.
*   **Then**: El backend usa el JWT efímero del médico (Camino B) para ejecutar Paso 1 (persistiendo inmediatamente `geclisa_im_id` como checkpoint reanudable) y Paso 2 electrónico; registra `emitido_por_usuario_id` (coordinador), `firmado_por_medico_id` (médico), `es_delegada=true`, `modo_emision='delegada_sesion_redis'`.

### CUJ 3: Sesión médica vencida, cambio de clave o fallo parcial Paso 1 → Paso 2

*   **Given**: El coordinador selecciona un prestador cuya sesión en Redis expiró o fue invalidada por cambio de contraseña en Geclisa.
*   **When**: Consulta el selector *pre-flight* o intenta emitir/reanudar una indicación.
*   **Then**: El estado muestra `Sesión médica vencida` (sin afectar a otros prestadores). El coordinador puede cargar la sesión del médico en `ModalSesionGeclisa` (sin guardar la contraseña) o guardar el documento en `borrador_pendiente` (`bandeja-firma`). Si el fallo (401/504) ocurrió **después** de Paso 1, el `geclisa_im_id` ya quedó persistido para reanudar solo desde Paso 2 sin crear huérfanos en Geclisa.

### CUJ 4: Anulación delegada con trazabilidad

*   **Given**: Existe una receta (Camino C) o indicación/certificado/estudio (Camino B) emitida, y el coordinador tiene `prescripciones:anular_delegado` con motivo de al menos 3 caracteres.
*   **When**: Solicita la anulación.
*   **Then**: Para recetas, el backend ejecuta `validar_permiso_receta` + `DELETE /api/Recetas/{id}` + `anular_receta_recipe` con el JWT de Camino C; para indicaciones, adquiere `locked_at`, usa el JWT de Camino B y ejecuta `DELETE /api/IndicacionesMedicas/{id}`. Si el JWT de Camino B está vencido, responde HTTP 401 accionable y marca `estado_anulacion_externa='pendiente'` (bloqueando reenvíos por WhatsApp hasta completar el `DELETE`). Si Geclisa borra la receta pero `anular_receta_recipe` falla, persiste `estado='anulada'`, `anulado_por_usuario_id` (coordinador), `anulado_por_id=NULL`, `estado_anulacion_externa='fallida'` y `anulacion_externa_error`. Solo cuando ambos pasos responden OK marca `estado_anulacion_externa='confirmada'`.

## Technical Plan (Architecture)

La arquitectura reutiliza el módulo de prescripciones existente (`prescripciones_service.py`, `prescripciones.py`, `geclisa_auth_service.py` y `resolve_authenticated_rbac_actor()` de `auth.py`).

### Flujo de arquitectura (Híbrido C + B)

```mermaid
flowchart TD
    UI["Frontend: Compositor / ModalSesionGeclisa / Ajustes"] --> Pre["GET /api/prescripciones/delegacion/estado-prestadores"]
    UI --> SLogin["POST /api/prescripciones/sesion-geclisa/login (Camino C)"]
    UI --> DLogin["POST /api/prescripciones/sesion-geclisa-delegada/login (Camino B)"]
    UI --> Emit["POST /api/prescripciones/emitir | /{id}/firmar | /{id}/anular"]

    Pre --> API["FastAPI Router: /api/prescripciones"]
    SLogin --> API
    DLogin --> API
    Emit --> API

    API --> RBAC{"resolve_authenticated_rbac_actor"}
    RBAC -- "prescripciones:firmar_emitir" --> Direct["Flujo directo (médico 1:1)"]
    RBAC -- "prescripciones:emitir_delegado | anular_delegado" --> Deleg{"Tipo de documento"}

    Deleg -- "receta (drogas QBI2)" --> PathC["Camino C: JWT en geclisa:physician_session:{usuario_perfil_id} + preId"]
    Deleg -- "indicacion | certificado | receta_anteojos | pedido_estudios" --> PathB["Camino B: JWT en geclisa:delegated_physician:{prestador_id}"]

    PathC --> GeclisaRec["Geclisa: POST /api/Recetas + crear-receta-recipe + DELETE"]
    PathB --> Redis["Redis cifrado (Fernet + GECLISA_SESSION_SECRET dedicada)"]
    Redis -- "token vigente" --> GeclisaInd["Geclisa: POST /api/IndicacionesMedicas + Paso 2 + DELETE"]
    Redis -- "token ausente/vencido" --> Draft["Degradación: borrador_pendiente / estado_anulacion_externa=pendiente"]

    GeclisaRec --> Audit["Supabase: prescripciones_electronicas + prescripciones_auditoria_delegada"]
    GeclisaInd --> Audit
```

### Componentes y decisiones técnicas

1.  **Gestión de sesiones en [geclisa_auth_service.py](file:///d:/Github/crm_agentico_nube/backend/app/services/geclisa_auth_service.py)**
    *   **Camino C:** reutiliza el espacio existente `geclisa:physician_session:{usuario_perfil_id}` (un `usuario_perfil_id` tiene una única cuenta Geclisa; evita split-brain si un usuario tiene ambos permisos).
        *   Para coordinadores sin fila en `prestadores`, la validación de identidad `/api/Usuarios/current` acepta un `expected_geclisa_username` guardado en `usuarios_perfil.geclisa_username` (o exige que el username ingresado coincida con el que devuelve `/api/Usuarios/current`).
        *   Si los 4 coordinadores operan con una cuenta compartida (`spena`), cada uno inicia sesión en su propia clave `usuario_perfil_id` con el mismo usuario Geclisa; si luego se desea compartir un único token de servicio, se habilitará en configuración explícita.
    *   **Camino B:** nuevo espacio `geclisa:delegated_physician:{prestador_id}` con `loaded_by_usuario_id` dentro del payload cifrado.
        *   Si un médico ya inició sesión directa (y tiene `permite_emision_delegada = true`), `get_delegated_physician_token()` puede resolver primero la clave delegada y luego la clave directa del `usuario_perfil_id` vinculado al prestador para evitar pedirle la clave dos veces.
        *   `list_delegated_statuses(prestador_ids)` usa `MGET`/pipeline directo sobre `geclisa:delegated_physician:{prestador_id}` (sin índice auxiliar redundante).
        *   **Rate-limit en login delegado:** máximo 3 intentos fallidos en 5 min por `prestador_id` (clave `geclisa:login_fail:{prestador_id}`, HTTP 429) para evitar bloquear la cuenta del médico en Geclisa.
    *   **Hardening obligatorio:**
        *   `GECLISA_SESSION_SECRET` dedicada (mín. 32 caracteres); sin fallback a `SUPABASE_JWT_SECRET` ni `WEBHOOK_SECRET` (que tiene default hardcodeado en `auth.py`). Validar **fail-fast** al iniciar si `REDIS_URL` está configurada para delegación sin secreto propio.
        *   **Reconexión lazy de Redis:** eliminar el congelamiento permanente de `self._redis_client = None` en `__init__`. Reintentar conexión con backoff acotado ante fallos transitorios; si Redis sigue inaccesible en operaciones delegadas, fallar cerrado con **HTTP 503** (nunca fallback a RAM local).
        *   **Concurrencia:** actualizar `last_used_at` en Redis con throttle (solo si pasaron >60 s desde el último guardado) y validar existencia previa de la clave para no resucitar una sesión recién invalidada por `logout` o HTTP 401.
        *   Ante `InvalidToken` (p. ej. rotación de clave), borrar la clave corrupta y devolver HTTP 401.
        *   Documentar que `logout` elimina la clave de Redis pero **no** revoca el JWT en Geclisa (por eso el TTL estricto de 2 h idle / 8 h turno en Camino B).

2.  **Autorización RBAC reutilizando [auth.py](file:///d:/Github/crm_agentico_nube/backend/app/auth.py)**
    *   Reutilizar `resolve_authenticated_rbac_actor(request, allowed_permissions, allow_admin_bypass=False)` ya existente en `auth.py` (consulta `usuarios_perfil.activo` en DB en cada request, por lo que no se agrega `invalidate_user_token_cache()` en RAM local multi-worker).
    *   Agregar dataclass `PrescriptionActorContext` (`operador_usuario_id`, `operador_nombre`, `es_delegada`, `modo_emision`, `physician: PhysicianContext`) resuelto en `prescripciones_service.py` validando en tiempo real:
        *   `prestadores.activo == true` y `prestadores.permite_emision_delegada == true` en cada emisión/anulación/login/logout delegado.
        *   Si un usuario *sin* `prescripciones:emitir_delegado` envía un `prestador_id` distinto al propio en `POST /emitir`, devolver **HTTP 403** (nunca ignorar el parámetro en silencio).
        *   Alinear `POST /{id}/enviar-whatsapp` para no permitir bypass silencioso de `admin` sobre bloqueos de fallback delegado.

3.  **Esquema de base de datos (Supabase / PostgreSQL)**
    *   En `public.prescripciones_electronicas` (conservando `creado_por_id` y `firmado_por_medico_id` ya existentes):
        *   `emitido_por_usuario_id UUID NULL REFERENCES public.usuarios_perfil(id)`
        *   `anulado_por_usuario_id UUID NULL REFERENCES public.usuarios_perfil(id)` (`anulado_por_id` queda congelado como campo legacy y se escribe `NULL` en nuevas anulaciones delegadas)
        *   `es_delegada BOOLEAN NOT NULL DEFAULT false`
        *   `modo_emision TEXT NOT NULL DEFAULT 'directa_medico' CHECK (modo_emision IN ('directa_medico', 'delegada_nativa', 'delegada_sesion_redis'))`
        *   `estado_emision_externa TEXT NOT NULL DEFAULT 'confirmada' CHECK (estado_emision_externa IN ('pendiente', 'confirmada', 'fallida', 'requiere_revision'))`
        *   `estado_anulacion_externa TEXT NOT NULL DEFAULT 'no_aplica' CHECK (estado_anulacion_externa IN ('no_aplica', 'pendiente', 'confirmada', 'fallida'))`
        *   `anulacion_externa_error TEXT NULL`
    *   En `public.prestadores`:
        *   `permite_emision_delegada BOOLEAN NOT NULL DEFAULT false` (opt-in explícito)
        *   `delegacion_habilitada_por UUID NULL REFERENCES public.usuarios_perfil(id)`
        *   `delegacion_habilitada_at TIMESTAMPTZ NULL`
    *   En `public.usuarios_perfil`:
        *   `geclisa_username TEXT NULL` (opcional, para validar `/api/Usuarios/current` de coordinadores en Camino C).
    *   En `public.rol_permisos`:
        *   Sembrar filas (con `permitido = false` por defecto, `ON CONFLICT DO NOTHING`) para `(modulo_codigo='prescripciones', accion='emitir_delegado')` y `(modulo_codigo='prescripciones', accion='anular_delegado')`.
    *   Tabla **append-only** `public.prescripciones_auditoria_delegada`:
        *   `id UUID PRIMARY KEY DEFAULT gen_random_uuid()`
        *   `prescripcion_id UUID NULL REFERENCES public.prescripciones_electronicas(id)` (permite `NULL` para `login`/`logout` de sesión y `cambio_flag_delegacion`)
        *   `accion TEXT NOT NULL CHECK (accion IN ('emision', 'anulacion', 'login_sesion_delegada', 'logout_sesion_delegada', 'cambio_flag_delegacion', 'forzar_whatsapp'))`
        *   `operador_usuario_id UUID NOT NULL REFERENCES public.usuarios_perfil(id)`
        *   `prestador_id UUID NULL REFERENCES public.prestadores(id)`
        *   `modo_emision TEXT NULL`
        *   `resultado TEXT NOT NULL CHECK (resultado IN ('ok', 'error', 'timeout'))`
        *   `http_status INTEGER NULL`
        *   `detalle_error TEXT NULL`
        *   `ip_origen TEXT NULL` (extraída de `request.headers.get("x-forwarded-for")` primer salto o `request.client.host`)
        *   `created_at TIMESTAMPTZ NOT NULL DEFAULT now()`
        *   Inmutabilidad enforced en Postgres: `REVOKE UPDATE, DELETE ON public.prescripciones_auditoria_delegada FROM anon, authenticated;` + trigger `BEFORE UPDATE OR DELETE` que lanza excepción.

4.  **Helper centralizado de token y actualización de todos los consumidores en [prescripciones_service.py](file:///d:/Github/crm_agentico_nube/backend/app/services/prescripciones_service.py)**
    *   `get_token_for_prescription(modo_emision, operador_usuario_id, prestador_id)`: único punto de resolución de JWT usado por:
        1.  `emitir_directo()`
        2.  `firmar_borrador()`
        3.  `anular_prescripcion()` (ahora adquiere `locked_at` antes de ejecutar los pasos externos)
        4.  `_iniciar_reconciliacion_qbi2_background()`
        5.  `_intentar_reconciliar_timeout()`
        6.  `forzar_fallback_local()` (solo flujo directo del médico)
        7.  `obtener_pdf_bytes()`
    *   **Checkpoint Paso 1 → Paso 2:** persistir `geclisa_im_id` / `geclisa_receta_id` apenas responde Paso 1 con `estado_emision_externa='pendiente'`; en reintento, reanudar desde Paso 2 sin duplicar el alta en Geclisa.
    *   **Exclusión normativa (fail-closed):** `_validar_exclusion_delegada(detalle_medicamentos)` valida contra la *allowlist* oftálmica; si una droga no está listada, responde **HTTP 422**.
    *   **Duplicados por hash de contenido (2 min):** calcular hash canonicalizado `(paciente_id, prestador_id, tipo, items/texto)`; si existe uno activo en 2 min y `confirmar_duplicado != true`, devolver **HTTP 409** con `code: "DUPLICADO_RECIENTE"`. En replay por `idempotency_key`, validar coincidencia de `paciente_id`, `prestador_id` y `tipo`.
    *   **Fallback local seguro:** en emisiones delegadas con `estado == 'emitida_fallback_local'`, omitir el envío automático de WhatsApp, fijar `estado_emision_externa='requiere_revision'`, y bloquear `despachar_prescripcion_whatsapp()` para toda emisión delegada en ese estado salvo confirmación explícita auditada (`accion='forzar_whatsapp'`).
    *   **`pedidos_estudios_oftalmo`:** propagar `emitido_por_usuario_id` en la metadata/auditoría cuando el origen sea un pedido de estudios delegado.
    *   **`usuAlta` en indicaciones:** enviar `geclisa_username` del usuario autenticado de la sesión activa (médico en Camino B) y registrar siempre `emitido_por_usuario_id` en el CRM.

5.  **Contratos REST unificados en [prescripciones.py](file:///d:/Github/crm_agentico_nube/backend/app/routers/prescripciones.py) y [main.py](file:///d:/Github/crm_agentico_nube/backend/app/main.py)**
    *   `GET /api/prescripciones/delegacion/estado-prestadores` (`emitir_delegado` o `anular_delegado`):

| Clave de estado API (`estado_receta_c` / `estado_indicacion_b`) | Etiqueta UI | Precedencia |
| :--- | :--- | :--- |
| `delegacion_deshabilitada` | `Delegación deshabilitada` | 1 (`permite_emision_delegada == false`) |
| `falta_firma` | `Falta firma` | 2 (`firma_url` vacía) |
| `falta_refeps` | `REFEPS incompleto` | 3 (`id_refeps` o `sexo` vacíos) |
| `sesion_medica_vencida` | `Sesión médica vencida` | 4 (solo Camino B sin JWT en Redis) |
| `listo_receta_c` | `Listo (Receta - Camino C)` | 5 (cumple 1–3 y coordinador tiene sesión C) |
| `listo_indicacion_b` | `Listo (Indicación - Camino B)` | 5 (cumple 1–3 y médico tiene JWT B en Redis) |

    *   `POST /api/prescripciones/sesion-geclisa-delegada/login` (`emitir_delegado` o `anular_delegado`): body `{ prestador_id, username, password }`. Respuestas: `200` estado sin token; `400` faltan campos; `401` credenciales Geclisa inválidas; `403` `permite_emision_delegada=false` o `/api/Usuarios/current != geclisa_username`; `429` cooldown por intentos fallidos; `502` error/timeout Geclisa; `503` Redis o `GECLISA_SESSION_SECRET` no disponibles.
    *   `POST /api/prescripciones/sesion-geclisa-delegada/logout` (`emitir_delegado` o `anular_delegado`): body `{ prestador_id }` (simétrico con `login`). Idempotente (`200 {"activa": false}` incluso si la clave no existía).
    *   `POST /api/prescripciones/sesion-geclisa/login`: admite usuarios con `prescripciones:emitir_delegado` sin exigir fila en `prestadores` (Camino C).
    *   `PUT /api/prestadores/{prestador_id}` en [main.py](file:///d:/Github/crm_agentico_nube/backend/app/main.py): acepta `permite_emision_delegada`; al pasar de `true` a `false` (o `activo=false`), borra inmediatamente `geclisa:delegated_physician:{prestador_id}` en Redis y registra `cambio_flag_delegacion` en `prescripciones_auditoria_delegada`.

### Observabilidad y alertas operativas

*   **Logs estructurados** (sin contraseñas, JWTs ni datos clínicos sensibles): `request_id`, `prescripcion_id`, `idempotency_key`, `operador_usuario_id`, `prestador_id`, `es_delegada`, `modo_emision`, `proveedor` (`geclisa | qbi2`), `http_status`, `latencia_ms`, `resultado`.
*   **Umbrales de alerta (canal: log nivel `ERROR` / monitoreo Railway):**
    1.  **Rotación de clave:** `>= 3` respuestas `401/403` para un mismo `prestador_id` en 10 minutos.
    2.  **Documentos estancados:** `> 0` filas en `estado_emision_externa='pendiente'` o `estado_anulacion_externa='pendiente'` por más de 15 minutos.
    3.  **Volumen anómalo:** `> 30` emisiones o `> 10` anulaciones delegadas por un mismo `operador_usuario_id` en 1 hora.

## Non-Functional Requirements

*   **Security & Privacy:** cero contraseñas médicas en texto plano o cifrado reversible. `GECLISA_SESSION_SECRET` obligatoria y dedicada. Redis obligatorio en multi-worker para Camino B/C delegado. Opt-in explícito (`permite_emision_delegada DEFAULT false`) y borrado proactivo de Redis al revocar.
*   **Performance & Latency:** meta de diseño de respuesta rápida en `estado-prestadores` mediante `MGET`/pipeline en Redis sin invocar a Geclisa por render (a medir en el piloto).
*   **Rollout & Rollback:** despliegue progresivo activando `prescripciones:emitir_delegado` primero en un solo coordinador y `permite_emision_delegada = true` en un único médico piloto (`preId=928`). Rollback inmediato desactivando permisos o el flag del prestador (borrando automáticamente su clave en Redis).

## Alternatives Considered

### Alternative A: Bóveda de contraseñas cifradas en base de datos

*   **Pros**: Emisión síncrona sin volver a cargar JWTs tras su vencimiento.
*   **Cons**: Punto único de compromiso para las cuentas completas de todo el staff en Geclisa, riesgo de bloqueo por rotación de clave y pérdida de trazabilidad legal bajo Ley 27.553.
*   **Reason for Rejection**: Rechazada por el autor y las revisiones Goldfish: viola la política de cero persistencia de contraseñas de `geclisa_auth_service.py`.

### Alternative B: Camino C exclusivo (usuario `spena` / coordinador para todo)

*   **Pros**: Un único modelo de sesión por coordinador sin pool médico en Redis.
*   **Cons**: Descartado empíricamente en Fase 0 para indicaciones médicas (HTTP 400 en Paso 2 y `DELETE`, aun enviando `usuAlta="smauro"`).
*   **Reason for Rejection**: Técnicamente inviable para indicaciones médicas electrónicas sin vinculación usuario↔prestador en Geclisa.

### Alternative C: Camino híbrido C + D (borrador + firma en lote del médico para indicaciones)

*   **Pros**: Cumplimiento estricto de Ley 27.553 sin compartir credenciales ni mantener sesiones médicas en Redis.
*   **Cons**: Latencia operativa entre la carga del coordinador y la firma del médico.
*   **Reason for Rejection**: Rechazada por el autor: la clínica priorizó disponibilidad inmediata mediante sesiones efímeras en Redis (Camino B). `bandeja-firma` se conserva como degradación cuando la sesión médica esté vencida o el fármaco esté excluido.

### Alternative D: Checkbox global único en Ajustes ("puede emitir por todos")

*   **Pros**: Cambio mínimo de UI.
*   **Cons**: Sin separación entre emisión y anulación, sin revocación por médico ni integración con `rol_permisos`.
*   **Reason for Rejection**: Rechazada en revisión Goldfish; reemplazada por RBAC explícito + `permite_emision_delegada DEFAULT false` + auditoría append-only.

### Alternative E: Forzar vínculo 1:1 en `prestadores` del CRM (`usuario_perfil_id = spena`)

*   **Pros**: No requiere cambios en `resolve_authenticated_physician()`.
*   **Cons**: Destruye el vínculo real (`smauro`) y no resuelve el HTTP 400 de Geclisa en indicaciones.
*   **Reason for Rejection**: Técnicamente ineficaz y destructiva para el catálogo de prestadores.

## Detailed Implementation Plan

### Target Files to Create/Modify

#### 1. `supabase/migrations/20261230_prescripciones_delegacion_hibrida.sql` (Create)

*   **Type / Scope**: Migración SQL (Supabase / PostgreSQL).
*   **Proposed Changes**:
    *   Agregar en `public.prescripciones_electronicas`: `emitido_por_usuario_id`, `anulado_por_usuario_id`, `es_delegada`, `modo_emision` (`CHECK` de 3 valores), `estado_emision_externa`, `estado_anulacion_externa` y `anulacion_externa_error` según el esquema exacto del Technical Plan §3.
    *   Agregar en `public.prestadores`: `permite_emision_delegada BOOLEAN NOT NULL DEFAULT false`, `delegacion_habilitada_por UUID NULL`, `delegacion_habilitada_at TIMESTAMPTZ NULL`.
    *   Agregar en `public.usuarios_perfil`: `geclisa_username TEXT NULL`.
    *   Crear `public.prescripciones_auditoria_delegada` append-only (`REVOKE UPDATE, DELETE` + trigger bloqueante) con índices por `(prescripcion_id, created_at)` y `(operador_usuario_id, created_at)`.
    *   Insertar permisos (`permitido = false`) en `public.rol_permisos` para `prescripciones:emitir_delegado` y `prescripciones:anular_delegado` con `ON CONFLICT DO NOTHING`.

#### 2. `backend/app/services/geclisa_auth_service.py` (Modify)

*   **Type / Scope**: Servicio Python de sesiones efímeras Geclisa.
*   **Proposed Changes**:
    *   Exigir `GECLISA_SESSION_SECRET` dedicada (mín. 32 chars) y reconexión lazy a Redis (sin congelar `self._redis_client = None` ni fallback a RAM para operaciones delegadas; devolver `GeclisaAuthError(..., status_code=503)` — la clase ya acepta `status_code`).
    *   Implementar manejo de `InvalidToken` (eliminar clave corrupta + HTTP 401), throttle de `last_used_at` (>60 s) sin resucitar claves borradas, y rate-limit de login delegado (3 fallos / 5 min por `prestador_id`, HTTP 429).
    *   Agregar métodos para Camino B (`login_delegated_physician`, `get_delegated_physician_token` con fallback a sesión directa si `permite_emision_delegada=true`, `get_delegated_physician_status`, `invalidate_delegated_physician`, `list_delegated_statuses` con `MGET`).
    *   Permitir login en Camino C (`geclisa:physician_session:{usuario_perfil_id}`) validando `usuarios_perfil.geclisa_username` cuando exista.

#### 3. `backend/app/auth.py` (Modify)

*   **Type / Scope**: Helpers de autorización RBAC.
*   **Proposed Changes**:
    *   Agregar dataclass `PrescriptionActorContext` (`operador_usuario_id`, `operador_nombre`, `es_delegada`, `modo_emision`, `physician: PhysicianContext`).
    *   Mantener `resolve_authenticated_physician()` intacto para flujo 1:1 y reutilizar `resolve_authenticated_rbac_actor(..., allow_admin_bypass=False)` en el router de prescripciones para operaciones delegadas.

#### 4. `backend/app/services/prescripciones_service.py` (Modify)

*   **Type / Scope**: Servicio de dominio de prescripciones electrónicas.
*   **Proposed Changes**:
    *   Implementar `get_token_for_prescription(modo_emision, operador_usuario_id, prestador_id)` y conectarlo en `emitir_directo`, `firmar_borrador`, `anular_prescripcion`, `_iniciar_reconciliacion_qbi2_background`, `_intentar_reconciliar_timeout`, `forzar_fallback_local` (solo médico titular) y `obtener_pdf_bytes`.
    *   Implementar `_validar_exclusion_delegada()` (fail-closed por *allowlist* oftálmica, HTTP 422), duplicados por hash de contenido (2 min, HTTP 409 `DUPLICADO_RECIENTE` salvo `confirmar_duplicado=true`) y validación de payload en replay de `idempotency_key`.
    *   Persistir checkpoint `geclisa_im_id` / `geclisa_receta_id` tras Paso 1 para reanudar desde Paso 2.
    *   En `anular_prescripcion`: adquirir `locked_at`, escribir `anulado_por_usuario_id` (`anulado_por_id = NULL` en delegadas), manejar `estado_anulacion_externa` (`pendiente | confirmada | fallida`) y `anulacion_externa_error`.
    *   Extender bloqueo de WhatsApp en `despachar_prescripcion_whatsapp()` a toda emisión delegada en `requiere_revision` / `emitida_fallback_local` salvo confirmación auditada.
    *   Propagar `emitido_por_usuario_id` en `pedidos_estudios_oftalmo`, implementar `registrar_auditoria_delegada()` (con `ip_origen` de proxy/socket) y `obtener_estado_preflight_delegado()`.

#### 5. `backend/app/routers/prescripciones.py` (Modify)

*   **Type / Scope**: Router FastAPI REST.
*   **Proposed Changes**:
    *   Agregar `GET /api/prescripciones/delegacion/estado-prestadores`, `POST /api/prescripciones/sesion-geclisa-delegada/login` y `POST /api/prescripciones/sesion-geclisa-delegada/logout` (simétrico, idempotente), protegidos por `resolve_authenticated_rbac_actor([("prescripciones","emitir_delegado"), ("prescripciones","anular_delegado")], allow_admin_bypass=False)`.
    *   Extender `POST /api/prescripciones/sesion-geclisa/login` para permitir login de Camino C sin fila en `prestadores` cuando el usuario tenga `prescripciones:emitir_delegado`.
    *   Agregar `prestador_id` y `confirmar_duplicado` opcionales a `EmitirDirectoRequest` (devolver HTTP 403 si un usuario sin permiso delegado envía un `prestador_id` ajeno).
    *   Alinear `POST /{id}/enviar-whatsapp` y mantener `POST /{id}/forzar-fallback` restringido al médico titular.

#### 6. `backend/app/main.py` (Modify)

*   **Type / Scope**: Endpoint de actualización de prestadores (`PUT /api/prestadores/{prestador_id}`, línea 7670).
*   **Proposed Changes**:
    *   Aceptar `permite_emision_delegada` en el payload; al cambiarlo, registrar `delegacion_habilitada_por` / `delegacion_habilitada_at` y evento `cambio_flag_delegacion` en `prescripciones_auditoria_delegada`.
    *   Si `permite_emision_delegada` pasa a `false` o `activo` pasa a `false`, invocar `geclisa_physician_session_manager.invalidate_delegated_physician(prestador_id)` de inmediato.

#### 7. `frontend/src/lib/prescripcionesApi.ts` (Modify)

*   **Type / Scope**: Cliente TypeScript de API.
*   **Proposed Changes**:
    *   Agregar `getEstadoPrestadoresDelegacion()`, `loginSesionDelegada(prestadorId, username, password)` y `logoutSesionDelegada(prestadorId)`.
    *   Extender `EmitirDirectoPayload` con `prestador_id?: string` y `confirmar_duplicado?: boolean`, y el tipo `Prescripcion` con los nuevos campos de auditoría y estados externos.

#### 8. `frontend/src/components/prescripciones/ModalSesionGeclisa.tsx` (Modify)

*   **Type / Scope**: Componente React.
*   **Proposed Changes**:
    *   Soportar modo opcional `delegado` (`prestadorId`, `prestadorNombre`, `geclisaUsername`) para cargar/cerrar la sesión efímera de Camino B en Redis, aclarando que la contraseña no se almacena ni el `logout` revoca el JWT en Geclisa.

#### 9. `frontend/src/components/prescripciones/CompositorRecetaElectronica.tsx` (Modify)

*   **Type / Scope**: Componente React principal de emisión.
*   **Proposed Changes**:
    *   Para usuarios con `prescripciones:emitir_delegado`, mostrar selector de prestador con badges según la tabla de precedencia del Technical Plan §5 (mostrando explícitamente estado independiente para recetas Camino C vs. indicaciones/certificados/anteojos/estudios Camino B).
    *   Permitir abrir `ModalSesionGeclisa` (modo delegado) si falta sesión de Camino B, mostrar confirmación inline (**Paciente + Médico responsable + Flujo + Camino C/B**), manejar `DUPLICADO_RECIENTE` (409) con confirmación explícita y alertar cuando el documento quede en `requiere_revision`.

#### 10. `frontend/src/components/prescripciones/HistorialPrescripcionesPaciente.tsx` (Modify)

*   **Type / Scope**: Componente React de historial.
*   **Proposed Changes**:
    *   Cuando `es_delegada === true`, mostrar *"Emitida por [operador] en nombre de [médico]"*, *"Anulada por [operador]"* y badges de `estado_emision_externa` / `estado_anulacion_externa`.

#### 11. `frontend/src/components/settings/PrestadoresSettingsCard.tsx` (Modify)

*   **Type / Scope**: Componente React de Ajustes de Prestadores.
*   **Proposed Changes**:
    *   Agregar toggle `Permite emisión delegada` (opt-in, default `false`) enviado a `PUT /api/prestadores/{prestador_id}`.

#### 12. `backend/tests/test_prescripciones_delegacion_hibrida.py` (Create)

*   **Type / Scope**: Suite de pruebas unitarias e integración con mocks.
*   **Proposed Changes**:
    *   Camino C (`receta`) usando `geclisa:physician_session:{usuario_perfil_id}` + `preId`, con `emitido_por_usuario_id != firmado_por_medico_id`.
    *   Camino B (`indicacion`, `certificado`, `receta_anteojos`, `pedido_estudios`) con `geclisa:delegated_physician:{prestador_id}`, fail-closed HTTP 503 sin Redis/secreto, reconexión lazy de Redis, rate-limit HTTP 429 en login, e invalidación selectiva ante HTTP 401.
    *   Checkpoint Paso 1 → Paso 2 reanudable, `anular_prescripcion` en 2 pasos no atómico (fallo parcial QBI2), `logout` idempotente, borrado proactivo de Redis al pasar `permite_emision_delegada=false`, rechazo HTTP 403 sin bypass de `admin`, bloqueo HTTP 422 de fármacos fuera de *allowlist*, duplicado por hash (HTTP 409) y supresión de WhatsApp en `requiere_revision`.

### Verification Plan

*   **Unit & Regression Tests**:
    `backend/venv/Scripts/pytest backend/tests/test_prescripciones_delegacion_hibrida.py backend/tests/test_prescripciones_electronicas.py backend/tests/test_prescripciones_receta_anteojos.py`
*   **Frontend Build & Typecheck**:
    `npm run build` en `frontend/`.
*   **E2E Piloto Controlado (1 coordinador + `preId=928` Susana Mauro)**:
    *   Activar `permite_emision_delegada = true` únicamente para `preId=928` y confirmar limpieza manual de las indicaciones de prueba `imId=616264` y `imId=616265` (ficha `242646`, desde la sesión de `smauro`).
    *   Validar Camino C (receta QBI2 + `DELETE`) verificando `emitido_por_usuario_id` y `anulado_por_usuario_id` en DB.
    *   Validar Camino B (login efímero de `smauro` → indicación electrónica → `DELETE` → logout) y verificar borrado inmediato en Redis y registro en `prescripciones_auditoria_delegada`.

--------------------------------------------------------------------------------

*Drafted and reviewed with EGM*
