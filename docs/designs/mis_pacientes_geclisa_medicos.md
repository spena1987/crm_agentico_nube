# Módulo "Mis Pacientes" (Perfil Profesional Médico)

*   **Author:** malko
*   **Status:** Proposed
*   **Date:** 2026-12-15

--------------------------------------------------------------------------------

## Overview

El módulo "Mis Pacientes" (`/mis-pacientes`) provee a los profesionales médicos una vista operativa diaria conectada a la API de Geclisa (Centrovisión) y vinculada directamente con la Historia Clínica del CRM (`ModalHistoriaClinica`). Reemplaza las vistas actuales de `agenda-geclisa` y `RecepcionPacientesDia` exclusivamente para el perfil médico, mientras que recepción, coordinación, asesoría y quirófano conservan sus vistas actuales sin modificaciones.

Cada médico inicia sesión con sus propias credenciales de Geclisa (reutilizando `GeclisaPhysicianSessionManager` y `ModalSesionGeclisa`), visualiza sus turnos por fecha con filtros persistentes y nivel de privacidad, ejecuta transiciones de estado en Geclisa (`en-curso`, `atendido`, `no-atendido`, verificación de deuda) y abre la Historia Clínica local del CRM con resolución o creación automática del paciente en Supabase.

### Glosario de Dominio

*   **Geclisa / Centrovisión**: Sistema externo de gestión clínica y turnos utilizado por la clínica (`backend/swagger_geclisa.json`).
*   **`preId` / `turnoId` / `fichaId` / `meId`**: Identificadores de Geclisa para el profesional (`preId`), el turno agendado (`turnoId`), la ficha del paciente (`fichaId`, mapeada a `pacientes.geclisa_ficha_id` en Supabase) y la atención médica generada al recepcionar o iniciar atención (`meId`).
*   **HCE / Historia Clínica**: Módulo clínico local en Supabase (`ModalHistoriaClinica`, consultado por UUID local de `pacientes`).
*   **`asesoramiento-recepcion`**: Código de módulo RBAC que aloja `RecepcionPacientesDia.tsx` (circuito físico de recepción/pre-quirófano).
*   **`niveles-privacidad` / `prestadores-cronogramas-vigentes`**: Catálogos de Geclisa para visibilidad de turnos del profesional y vigencia de agendas/horarios por prestador.
*   **`ocultarAtendidosNoRecep` / `soloSinDiagnostico`**: Filtros de `turnos-por-dia` para ocultar turnos ya atendidos/no recepcionados o mostrar solo atenciones pendientes de diagnóstico.
*   **`otras-atenciones-del-dia`**: Endpoint observado en otros tenants de Geclisa que no existe en Centrovisión (`backend/swagger_geclisa.json`).

## The Problem

Actualmente, el flujo del médico en el CRM presenta tres problemas concretos:

1. **Experiencia fragmentada entre módulos**: El profesional debe alternar entre `agenda-geclisa` (listado de turnos), `historias-clinicas` (buscador manual) y `ModalSesionGeclisa` (autenticación que solo aparece al intentar firmar prescripciones), sin una vista equivalente a "Mis Pacientes" de Geclisa Web.
2. **Falla al abrir Historia Clínica desde la agenda**: En `frontend/src/app/agenda-geclisa/page.tsx`, la acción de abrir expediente pasa `ficha_id` numérico de Geclisa directamente a `ModalHistoriaClinica`, pero `ModalHistoriaClinica` consulta `GET /api/oftalmo/historia/{pacienteId}` esperando el UUID local de la tabla `pacientes` en Supabase.
3. **Ausencia de identidad médica en acciones de consultorio**: La consulta de agenda actual no permite al médico operar los estados de consultorio de Geclisa (`marcar-paciente-en-curso`, `cerrar-paciente-en-curso`, `marcar-atendido`, `marcar-no-atendido`, nivel de privacidad ni guardado de filtros por prestador) bajo su propia sesión autenticada en Geclisa.

La solución propuesta unifica el aterrizaje del médico en `/mis-pacientes`, autentica su jornada una sola vez en `GeclisaPhysicianSessionManager` (compartida con prescripciones), consume exclusivamente los endpoints verificados de Centrovisión (`backend/swagger_geclisa.json`) y resuelve/importa el paciente en Supabase bajo demanda (`POST /api/geclisa/pacientes/importar`) antes de abrir `ModalHistoriaClinica`.

## Goals

*   **G1 — Reemplazo por rol sin impacto a recepción**: Asignar `/mis-pacientes` como módulo y pantalla de inicio (`landing_page`) para el rol médico, manteniendo `agenda-geclisa` y `RecepcionPacientesDia` intactos para recepción y otros roles.
*   **G2 — Sesión única de jornada en Geclisa**: Autenticar al médico una sola vez por jornada mediante `GeclisaPhysicianSessionManager` y `ModalSesionGeclisa`, usando su token personal (`token_override`) en todas las lecturas y mutaciones de "Mis Pacientes" y reutilizando esa misma sesión para prescripciones electrónicas.
*   **G3 — Paridad de operación ambulatoria verificada contra Centrovisión**: Soportar carga de catálogos por `preId`, guardado de preferencias de filtro, nivel de privacidad, grilla por fecha, estado en curso (`*-en-curso`), cierre de atención (`marcar-atendido`, `marcar-no-atendido`) y badge informativo de deuda.
*   **G4 — Apertura directa de Historia Clínica del CRM**: Resolver o crear el paciente local en Supabase vía `POST /api/geclisa/pacientes/importar` al abrir una fila, garantizando que `ModalHistoriaClinica` reciba siempre un UUID local válido sin sincronizaciones masivas previas.
*   **G5 — Tolerancia y trazabilidad ante errores externos**: Traducir `GeclisaUnauthorizedError` en un prompt de reautenticación sin pérdida de filtros/fecha seleccionados, y evitar reintentos automáticos (`allow_retry=False`) en mutaciones de estado.

## Non-Goals

*   **NG1 — Videoconsulta**: Quedan fuera `verificar-configuracion-videoconsulta`, `configuracion-videoconsulta` y `enviar-email-videoconsulta`.
*   **NG2 — Validación de sobreturnos**: Queda fuera `POST /api/mis-pacientes/validar-entreturno` y la creación de turnos/sobreturnos desde esta vista.
*   **NG3 — Pipeline físico de recepción**: No se integran pulseras térmicas, escáner QR, consentimientos ni salas de pre-quirófano de `RecepcionPacientesDia`.
*   **NG4 — Modificación de vistas para roles no médicos**: No se altera el flujo de secretaría, coordinación, asesoría ni quirófano.
*   **NG5 — Endpoint `otras-atenciones-del-dia`**: No se implementa porque no existe en `backend/swagger_geclisa.json` (Centrovisión).
*   **NG6 — Validación previa `GET /api/Atenciones/validar-carga/{meId}`**: Se difiere fuera de esta primera versión hasta verificar su comportamiento en Centrovisión cuando no existe `meId`.
*   **NG7 — Selector cruzado de otros prestadores**: El médico opera estrictamente sobre su propio `geclisa_pre_id`; no se expone cambio a agendas de otros profesionales desde `/mis-pacientes`.

## Open Questions

*   Ninguna pregunta abierta bloqueante para v1. Queda diferida para una fase posterior la evaluación de `GET /api/Atenciones/validar-carga/{meId}`.

## Critical User Journeys (CUJs)

### CUJ 1: Inicio de jornada y consulta de turnos del día

*   **Given**: El usuario con perfil médico tiene su registro en `prestadores` con `geclisa_pre_id` y `geclisa_username` configurados (vinculado por `usuario_perfil_id`) e inicia sesión en el CRM.
*   **When**: Aterriza en `/mis-pacientes` sin sesión activa en Geclisa, ingresa sus credenciales en `ModalSesionGeclisa` y selecciona una fecha o filtros (ubicación, consultorio, servicio, ocultar libres/atendidos). Si el perfil médico no tiene `prestadores.geclisa_pre_id` vinculado, la UI muestra una pantalla informativa de perfil pendiente de vinculación en lugar de fallar con 403/401.
*   **Then**: El backend valida su identidad contra `/api/Usuarios/current`, almacena su sesión efímera cifrada, carga los catálogos iniciales y muestra la grilla de `turnos-por-dia` junto con el banner de `paciente-en-curso/{preId}` si existe una atención abierta. Opcionalmente persiste sus preferencias de filtro mediante `config-turnos-patient-per-day-by-profesional`.

### CUJ 2: Atención en consultorio, verificación de deuda y transición de estado

*   **Given**: El médico está autenticado en `/mis-pacientes` y visualiza una fila de paciente en la grilla del día.
*   **When**: El médico marca al paciente como en curso (`marcar-paciente-en-curso`), consulta deuda (`verificar-deuda-turno` o `verificar-deuda-atencion/{meId}` según disponibilidad de `meId`) y al finalizar marca `marcar-atendido` o `marcar-no-atendido` (o cierra el estado en curso con `cerrar-paciente-en-curso/{preId}`). Si ya existe otro paciente en curso, la UI solicita confirmación para ejecutar `cerrar-paciente-en-curso/{preId}` antes de `marcar-paciente-en-curso`.
*   **Then**: Cada mutación se ejecuta con `token_override` del médico y `allow_retry=False` contra Geclisa; si hay deuda pendiente, la fila muestra únicamente un badge informativo sin bloquear la atención ni la Historia Clínica. Si el token expiró (HTTP 401), la UI conserva fecha, filtros y la acción pendiente en memoria para reintentar en un clic tras reautenticar en `ModalSesionGeclisa`.

### CUJ 3: Apertura de Historia Clínica del CRM desde una fila de turno

*   **Given**: El médico visualiza un turno con `fichaId` en `/mis-pacientes`.
*   **When**: Hace clic en la acción de abrir Historia Clínica sobre la fila.
*   **Then**: El frontend invoca `POST /api/geclisa/pacientes/importar` en el backend, que resuelve o crea el registro del paciente en Supabase (por `geclisa_ficha_id` o `dni`) de forma idempotente y devuelve el UUID local; con ese UUID se abre `ModalHistoriaClinica`, manteniendo disponible la sesión Geclisa ya iniciada para emitir prescripciones.

--------------------------------------------------------------------------------

## Technical Plan (Architecture)

La arquitectura separa la agenda en vivo y transiciones de estado (cuya fuente de verdad es Geclisa) del expediente clínico oftalmológico (cuya fuente de verdad es Supabase), conectándolos bajo demanda mediante la sesión individual del médico.

### 1. Identidad, Sesión Única y Seguridad de `preId`

*   **Sesión unificada compatible con múltiples workers**: Se reutiliza `GeclisaPhysicianSessionManager` (`geclisa_physician_session_manager` en `backend/app/services/geclisa_auth_service.py`) y `ModalSesionGeclisa` (`frontend/src/components/prescripciones/ModalSesionGeclisa.tsx`). Dado que Railway corre con múltiples workers, la sesión del médico (expiración por JWT, máximo 12 h de turno / 4 h de inactividad) se respalda con un almacén efímero cifrado compartido (Redis con TTL corto o cookie `HttpOnly`/`Secure` sellada con AES-GCM) sin persistir tokens en Supabase ni en `localStorage`.
*   **Dependencia FastAPI autoritativa en `backend/app/auth.py`**: Se parametriza `resolve_authenticated_physician(required_module, required_action)` en `backend/app/auth.py` (que consulta `prestadores.geclisa_pre_id` y `prestadores.geclisa_username` por `usuario_perfil_id` y valida permisos en `rol_permisos`) para soportar tanto `("prescripciones", "firmar_emitir")` como `("mis-pacientes", "ver")`. El `preId` siempre proviene de `prestadores.geclisa_pre_id`; cualquier `preId` distinto enviado por el cliente se rechaza con `403`, y nunca se hace fallback al token de servicio técnico (`self._obtener_token()`).
*   **Desacoplamiento de `ModalSesionGeclisa` y `apiFetch` ante HTTP 401**: Se desacoplan los endpoints de sesión Geclisa en `backend/app/routers/prescripciones.py` (o bajo un prefijo compartido) para aceptar permiso de `mis-pacientes` o `prescripciones`, generalizando el copy de `ModalSesionGeclisa.tsx` y sincronizando el `username` cuando `sesionEstado` carga de forma asíncrona. En `frontend/src/lib/api.ts` / `misPacientesApi.ts`, si una respuesta `401` incluye `detail.code` `GECLISA_SESSION_REQUIRED` o `GECLISA_SESSION_EXPIRED`, se omite el refresh automático de Supabase y el reintento de `apiFetch()` para abrir `ModalSesionGeclisa` conservando fecha, filtros y la acción pendiente.

### 2. Mapeo BFF (`mis_pacientes_router.py`) -> Upstream Geclisa (`GeclisaClient`)

Todos los endpoints BFF viven bajo `/api/mis-pacientes/*` y delegan en `GeclisaClient` con `token_override: str` obligatorio y `allow_retry=False` en mutaciones:

| Endpoint BFF (FastAPI) | Upstream Geclisa (Centrovisión) | Uso |
| :--- | :--- | :--- |
| `GET /api/mis-pacientes/datos-iniciales` | `GET /api/mis-pacientes/datos-iniciales` | Catálogo inicial y preferencias |
| `GET /api/mis-pacientes/catalogos` | `GET /api/mis-pacientes/{servicios\|consultorios\|ubicaciones-por-profesional}/{preId}`, `prestadores-cronogramas-vigentes`, `GET /api/taxonomy/niveles-privacidad` | Filtros por `preId` y privacidad |
| `GET /api/mis-pacientes/turnos` | `GET /api/mis-pacientes/turnos-por-dia` | Grilla por fecha y filtros (`ocultarTurnosLibres`, `ocultarAtendidosNoRecep`, `soloSinDiagnostico`) |
| `GET /api/mis-pacientes/en-curso` | `GET /api/mis-pacientes/paciente-en-curso/{preId}` | Paciente actualmente en consultorio |
| `POST /api/mis-pacientes/filtros` | `POST /api/Prestadores/config-turnos-patient-per-day-by-profesional` | Guardar preferencias del médico |
| `POST /api/mis-pacientes/privacidad` | `POST /api/mis-pacientes/actualizar-nivel-privacidad` | Actualizar nivel de privacidad |
| `POST /api/mis-pacientes/en-curso/marcar` | `POST /api/mis-pacientes/marcar-paciente-en-curso` | Iniciar atención en consultorio |
| `POST /api/mis-pacientes/en-curso/cerrar` | `POST /api/mis-pacientes/cerrar-paciente-en-curso/{preId}` | Cerrar atención en curso |
| `POST /api/mis-pacientes/atendido` | `POST /api/mis-pacientes/marcar-atendido` | Marcar turno atendido |
| `POST /api/mis-pacientes/no-atendido` | `POST /api/mis-pacientes/marcar-no-atendido` | Marcar turno no atendido |
| `POST /api/mis-pacientes/deuda` | `GET /api/mis-pacientes/verificar-deuda-atencion/{meId}` o `POST /api/mis-pacientes/verificar-deuda-turno` | Badge informativo de deuda (sin bloqueo) |

### 3. Matriz de Transiciones y Resolución Lazy de Paciente

*   **Transiciones de estado**: `pendiente` -> `en-curso` (`marcar-paciente-en-curso`); si ya existe otro paciente `en-curso` para ese `preId`, la UI pide confirmación y ejecuta `cerrar-paciente-en-curso/{preId}` antes de `marcar-paciente-en-curso`; desde `en-curso` o `pendiente` -> `atendido` (`marcar-atendido`) o `no-atendido` (`marcar-no-atendido`).
*   **Resolución lazy idempotente**: Al abrir Historia Clínica, `POST /api/geclisa/pacientes/importar` (patrón existente en `historias-clinicas/page.tsx`) busca o inserta/vincula de forma idempotente por `geclisa_ficha_id` o `dni` en `pacientes` (manejando pacientes sin DNI por `geclisa_ficha_id`) y devuelve el `paciente.id` (UUID) para abrir `ModalHistoriaClinica`.

### 4. Frontend y RBAC por Rol

*   Se registra el módulo `mis-pacientes` en `frontend/src/config/modules.ts` (`SYSTEM_MODULES` y `LANDING_PAGE_OPTIONS` con ruta `/mis-pacientes`).
*   Al rol médico se le asigna `/mis-pacientes` como `landing_page` en `roles`, permisos en `rol_permisos` para `mis-pacientes` (`ver`, `gestionar_estado`, `configurar_filtros`), y se le deshabilitan `/agenda-geclisa` y `asesoramiento-recepcion` (`RecepcionPacientesDia.tsx`), manteniendo ambas vistas activas para recepción y administración.
*   La página `frontend/src/app/mis-pacientes/page.tsx` se divide en componentes acotados: cabecera con selector de fecha, privacidad e indicador de sesión Geclisa; barra de filtros (sin selector de otros prestadores); banner de paciente en curso; y grilla de turnos con badge informativo de deuda, acciones de estado y apertura de `ModalHistoriaClinica`.

### Flujo de Datos

```mermaid
flowchart TD
    UI["/mis-pacientes (Frontend Next.js)"] -->|"1. Petición con sesión CRM"| BFF["mis_pacientes_router.py (FastAPI)"]
    BFF -->|"2. Valida prestadores.geclisa_pre_id y token"| Auth["GeclisaPhysicianSessionManager (Cifrado compartido)"]
    Auth -->|"Sin token / 401 sin retry Supabase"| ModalAuth["ModalSesionGeclisa (Reautenticar)"]
    BFF -->|"3. token_override obligatorio"| Client["GeclisaClient"]
    Client -->|"4. Agenda, *-en-curso, deuda (badge), privacidad"| Geclisa["API Geclisa Centrovisión"]
    UI -->|"5. Clic en Historia Clínica"| Import["POST /api/geclisa/pacientes/importar (Backend)"]
    Import -->|"6. Upsert idempotente por fichaId/DNI -> UUID"| Supa["Supabase (tabla pacientes)"]
    Supa -->|"7. UUID local válido"| HCE["ModalHistoriaClinica"]
```

--------------------------------------------------------------------------------

## Alternatives Considered

### Alternative A: Cuenta técnica compartida de Geclisa en el backend

*   **Pros**: Evita pedir credenciales de Geclisa al médico al iniciar la jornada y simplifica la gestión de sesiones en el servidor.
*   **Cons**: Todos los cambios de estado (`marcar-atendido`, `marcar-paciente-en-curso`), filtros guardados (`config-turnos-patient-per-day-by-profesional`) y niveles de privacidad (`actualizar-nivel-privacidad`) quedarían registrados bajo el usuario técnico único en Geclisa, pisando preferencias entre profesionales y rompiendo la auditoría médica.
*   **Reason for Rejection**: Rejected by author: cada profesional debe autenticarse con su propio usuario de Geclisa para preservar auditoría clínica, privacidad y configuración individual por `preId`.

### Alternative B: Sincronización masiva de toda la agenda diaria en Supabase

*   **Pros**: Permitiría consultar pacientes y turnos exclusivamente desde Postgres local sin depender de la latencia de Geclisa al abrir cada historia clínica.
*   **Cons**: Crea pacientes fantasma en Supabase para turnos cancelados o ausentes, duplica la fuente de verdad de agenda y exige conciliación continua ante reprogramaciones o cambios de estado hechos en Geclisa Web.
*   **Reason for Rejection**: Rejected by author: se adopta resolución lazy on-open vía `POST /api/geclisa/pacientes/importar` únicamente cuando el médico abre la Historia Clínica.

### Alternative C: Pasar `ficha_id` numérico directamente a `ModalHistoriaClinica`

*   **Pros**: Requiere cero llamadas previas al abrir el modal (patrón actual en `frontend/src/app/agenda-geclisa/page.tsx`).
*   **Cons**: `ModalHistoriaClinica` ejecuta `GET /api/oftalmo/historia/{pacienteId}` esperando el UUID de la tabla `pacientes` en Supabase; pasar un `ficha_id` numérico provoca fallos de consulta o historiales vacíos cuando el paciente aún no existe localmente.
*   **Reason for Rejection**: Rejected by author: se reemplaza por importación/vinculación previa obligatoria para garantizar siempre un UUID válido.

--------------------------------------------------------------------------------

## Non-Functional Requirements

*   **Security & Privacy**: Los tokens JWT de Geclisa de cada médico se respaldan en un almacén efímero cifrado compartido entre workers (Redis TTL corto o cookie `HttpOnly` AES-GCM), sin persistirse en Supabase, logs ni `localStorage`. El `preId` se resuelve desde `prestadores.geclisa_pre_id` por `usuario_perfil_id`, bloqueando consultas cruzadas a otros prestadores.
*   **Observability & Audit**: Cada mutación de estado y error externo en `mis_pacientes_router.py` registra un log estructurado con `usuario_perfil_id`, `preId`, `turnoId`/`meId`, acción, endpoint y `status_code` (excluyendo credenciales y JWTs).
*   **Performance & Latency**: `turnos-por-dia` y `paciente-en-curso/{preId}` se consultan siempre en vivo (objetivo p95 < 2000 ms sujeto a latencia de Centrovisión); los catálogos estáticos por `preId` (`servicios`, `consultorios`, `ubicaciones-por-profesional`, `niveles-privacidad`) pueden cachearse en memoria del frontend durante la sesión.
*   **Rollout & Rollback**: El despliegue se habilita asignando el módulo `mis-pacientes`, sus permisos en `rol_permisos` y su `landing_page` al rol médico. El rollback inmediato consiste en revertir `roles.landing_page` del rol médico a `/agenda-geclisa` y restaurar `rol_permisos` sin migraciones destructivas.

--------------------------------------------------------------------------------

## Detailed Implementation Plan

### Target Files to Create/Modify

#### 1. `backend/app/auth.py` (Modify)
*   **Type / Scope**: Python Auth & RBAC Dependency.
*   **Proposed Changes & Rationale**: Parametrizar `resolve_authenticated_physician(required_module, required_action)` para validar el permiso correspondiente en `rol_permisos` (soportando `("prescripciones", "firmar_emitir")` y `("mis-pacientes", "ver")`) y devolver `geclisa_pre_id` y `geclisa_username` desde `prestadores` (por `usuario_perfil_id`).

#### 2. `backend/app/services/geclisa_auth_service.py` (Modify)
*   **Type / Scope**: Python Session Manager.
*   **Proposed Changes & Rationale**: Respaldar `GeclisaPhysicianSessionManager` con almacén efímero cifrado compartido (Redis TTL corto o cookie `HttpOnly` AES-GCM) para soportar múltiples workers en Railway sin perder la sesión del médico.

#### 3. `backend/app/services/geclisa_client.py` (Modify)
*   **Type / Scope**: Python Service (Cliente HTTP Geclisa).
*   **Proposed Changes & Rationale**: Agregar métodos dedicados para "Mis Pacientes" (`get_mis_pacientes_datos_iniciales`, `get_mis_pacientes_servicios`, `get_mis_pacientes_consultorios`, `get_mis_pacientes_ubicaciones`, `get_prestadores_cronogramas_vigentes`, `get_niveles_privacidad`, `get_mis_pacientes_turnos_por_dia`, `get_paciente_en_curso`, `guardar_config_turnos_profesional`, `actualizar_nivel_privacidad`, `marcar_paciente_en_curso`, `cerrar_paciente_en_curso`, `marcar_atendido`, `marcar_no_atendido`, `verificar_deuda_atencion`, `verificar_deuda_turno`). Todos exigen `token_override: str` sin fallback al token técnico y usan `allow_retry=False` en mutaciones.

#### 4. `backend/app/routers/mis_pacientes_router.py` (Create)
*   **Type / Scope**: Python FastAPI Router (`/api/mis-pacientes`).
*   **Proposed Changes & Rationale**: Exponer los endpoints BFF listados en la tabla de Sección 2 con schemas Pydantic explícitos, protegidos por `require_module_permission("mis-pacientes", ...)` y la dependencia compartida de `auth.py`. Capturar `GeclisaUnauthorizedError` para invalidar la sesión y devolver HTTP `401` con `detail.code` (`GECLISA_SESSION_REQUIRED` / `GECLISA_SESSION_EXPIRED`), y registrar logs estructurados de auditoría (sin JWT).

#### 5. `backend/app/routers/prescripciones.py` (Modify)
*   **Type / Scope**: Python FastAPI Router (`/api/prescripciones`).
*   **Proposed Changes & Rationale**: Permitir que los endpoints de sesión Geclisa (`/api/prescripciones/sesion-geclisa/*`) acepten médicos con permiso `mis-pacientes:ver` además de `prescripciones:firmar_emitir`, compartiendo la sesión única de jornada.

#### 6. `backend/app/main.py` (Modify)
*   **Type / Scope**: Python FastAPI App Entrypoint.
*   **Proposed Changes & Rationale**: Importar y registrar `mis_pacientes_router` mediante `app.include_router(mis_pacientes_router)`.

#### 7. `backend/tests/test_mis_pacientes.py` (Create)
*   **Type / Scope**: Python Unit & Integration Tests (`pytest`).
*   **Proposed Changes & Rationale**: Cubrir con mocks: rechazo 401 (`GECLISA_SESSION_REQUIRED` / `GECLISA_SESSION_EXPIRED`), rechazo 403 por RBAC (`rol_permisos`), rechazo cuando falta `prestadores.geclisa_pre_id` o se intenta consultar otro `preId`, y mutaciones `*-en-curso`, `marcar-atendido` y `marcar-no-atendido` con `allow_retry=False` y `token_override` obligatorio.

#### 8. `frontend/src/config/modules.ts` (Modify)
*   **Type / Scope**: TypeScript RBAC Configuration.
*   **Proposed Changes & Rationale**: Registrar el módulo `mis-pacientes` en `SYSTEM_MODULES` (acciones `ver`, `gestionar_estado`, `configurar_filtros`) y agregar `{ route: '/mis-pacientes', label: 'Mis Pacientes (Médicos)', moduleCode: 'mis-pacientes' }` en `LANDING_PAGE_OPTIONS`.

#### 9. `frontend/src/components/Navigation.tsx` (Modify)
*   **Type / Scope**: React Navigation Component.
*   **Proposed Changes & Rationale**: Agregar `{ code: 'mis-pacientes', label: 'Mis Pacientes', href: '/mis-pacientes', icon: Stethoscope }` (de `lucide-react`) para roles con acceso al módulo.

#### 10. `frontend/src/lib/api.ts` & `frontend/src/lib/misPacientesApi.ts` (Modify / Create)
*   **Type / Scope**: TypeScript API Clients.
*   **Proposed Changes & Rationale**: En `api.ts`, omitir el refresh automático de Supabase y el reintento en `apiFetch()` cuando un `401` incluya `detail.code` `GECLISA_SESSION_REQUIRED` / `GECLISA_SESSION_EXPIRED`. En `misPacientesApi.ts`, encapsular las llamadas tipadas a `/api/mis-pacientes/*` y propagar el `401` de Geclisa para abrir `ModalSesionGeclisa` conservando estado y acción pendiente.

#### 11. `frontend/src/components/prescripciones/ModalSesionGeclisa.tsx` (Modify)
*   **Type / Scope**: React Modal Component.
*   **Proposed Changes & Rationale**: Generalizar el copy clínico (soportando `/mis-pacientes` además de Ley 27.553) y sincronizar el estado `username` cuando `sesionEstado` se cargue de forma asíncrona.

#### 12. `frontend/src/components/mis-pacientes/` (Create: `MisPacientesHeader.tsx`, `MisPacientesFiltros.tsx`, `PacienteEnCursoBanner.tsx`, `TurnoMedicoRow.tsx`)
*   **Type / Scope**: React UI Components.
*   **Proposed Changes & Rationale**: Cabecera con fecha, privacidad y estado de sesión; filtros por ubicación/consultorio/servicio/toggles y guardado; banner de paciente en curso; y fila de turno con badge informativo de deuda, acciones de estado y botón `Historia Clínica`.

#### 13. `frontend/src/app/mis-pacientes/page.tsx` (Create)
*   **Type / Scope**: Next.js App Router Page.
*   **Proposed Changes & Rationale**: Orquestar fecha, filtros, estado vacío si falta `prestadores.geclisa_pre_id`, sesión Geclisa (`ModalSesionGeclisa`) con reintento en un clic tras `401`, confirmación de cierre previo si hay otro paciente `en-curso`, y apertura de `ModalHistoriaClinica` previa llamada a `POST /api/geclisa/pacientes/importar`.

#### 14. `database/migrations/20261215_mis_pacientes_rbac.sql` (Create)
*   **Type / Scope**: SQL Migration (Supabase RBAC).
*   **Proposed Changes & Rationale**: Migración idempotente que inserta las filas en `rol_permisos` para `mis-pacientes` (`ver`, `gestionar_estado`, `configurar_filtros`), actualiza `roles.landing_page = '/mis-pacientes'` para el rol médico y deshabilita `agenda-geclisa` y `asesoramiento-recepcion` para ese rol sin afectar recepción ni administración.

### Verification Plan

*   **Compilation/Build**: Ejecutar `npm run build` en `frontend/`.
*   **Unit & Integration Tests**:
    *   Backend: `pytest backend/tests/test_mis_pacientes.py backend/tests/test_geclisa_agenda.py backend/tests/test_geclisa_hc_sync.py`.
    *   Frontend: tests unitarios para `misPacientesApi.ts` (no-retry en `401` Geclisa + preservación de filtros/acción) y flujo `importar` -> UUID en `ModalHistoriaClinica`.
*   **Static Analysis & Linting**: `npm run lint` en `frontend/` y `python -m py_compile backend/app/routers/mis_pacientes_router.py backend/app/services/geclisa_client.py backend/app/services/geclisa_auth_service.py backend/app/auth.py` en `backend/`.
*   **E2E/Integration (Manual en entorno conectado a Centrovisión)**:
    1. Validar con usuario médico real: login en CRM -> redirección a `/mis-pacientes` -> login en `ModalSesionGeclisa` -> carga de `turnos-por-dia` y `paciente-en-curso/{preId}`.
    2. Validar transiciones `marcar-paciente-en-curso`, `cerrar-paciente-en-curso/{preId}`, `marcar-atendido`, `marcar-no-atendido`, `actualizar-nivel-privacidad`, `config-turnos-patient-per-day-by-profesional` y badge informativo de deuda.
    3. Validar apertura de `ModalHistoriaClinica` sobre un paciente nuevo y uno existente, confirmando creación/vinculación de UUID y continuidad de sesión Geclisa para prescripciones.
    4. Validar con usuario de recepción/administración que `agenda-geclisa` y `RecepcionPacientesDia` permanecen intactos.

--------------------------------------------------------------------------------

*Drafted with EGM*