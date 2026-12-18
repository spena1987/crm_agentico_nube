# Módulo "Mis Pacientes" (Perfil Profesional Médico)

*   **Author:** malko
*   **Status:** Draft
*   **Date:** 2026-12-15

--------------------------------------------------------------------------------

## Overview

El módulo "Mis Pacientes" (`/mis-pacientes`) provee a los profesionales médicos una vista operativa diaria conectada a la API de Geclisa (Centrovisión) y vinculada directamente con la Historia Clínica del CRM (`ModalHistoriaClinica`). Reemplaza las vistas actuales de `agenda-geclisa` y `RecepcionPacientesDia` exclusivamente para el perfil médico, mientras que recepción, coordinación, asesoría y quirófano conservan sus vistas actuales sin modificaciones.

Cada médico inicia sesión con sus propias credenciales de Geclisa (reutilizando `GeclisaPhysicianSessionManager` y `ModalSesionGeclisa`), visualiza sus turnos por fecha con filtros persistentes y nivel de privacidad, ejecuta transiciones de estado en Geclisa (`en-curso`, `atendido`, `no-atendido`, verificación de deuda) y abre la Historia Clínica local del CRM con resolución o creación automática del paciente en Supabase.

## The Problem

Actualmente, el flujo del médico en el CRM presenta tres problemas concretos:

1. **Experiencia fragmentada entre módulos**: El profesional debe alternar entre `agenda-geclisa` (listado de turnos), `historias-clinicas` (buscador manual) y `ModalSesionGeclisa` (autenticación que solo aparece al intentar firmar prescripciones), sin una vista equivalente a "Mis Pacientes" de Geclisa Web.
2. **Falla al abrir Historia Clínica desde la agenda**: En `frontend/src/app/agenda-geclisa/page.tsx`, la acción de abrir expediente pasa `ficha_id` numérico de Geclisa directamente a `ModalHistoriaClinica`, pero `ModalHistoriaClinica` consulta `GET /api/oftalmo/historia/{pacienteId}` esperando el UUID local de la tabla `pacientes` en Supabase.
3. **Ausencia de identidad médica en acciones de consultorio**: La consulta de agenda actual no permite al médico operar los estados de consultorio de Geclisa (`marcar-paciente-en-curso`, `cerrar-paciente-en-curso`, `marcar-atendido`, `marcar-no-atendido`, nivel de privacidad ni guardado de filtros por prestador) bajo su propia sesión autenticada en Geclisa.

La solución propuesta unifica el aterrizaje del médico en `/mis-pacientes`, autentica su jornada una sola vez en `GeclisaPhysicianSessionManager` (compartida con prescripciones), consume exclusivamente los endpoints verificados de Centrovisión (`backend/swagger_geclisa.json`) y resuelve/importa el paciente en Supabase bajo demanda (`POST /api/geclisa/pacientes/importar`) antes de abrir `ModalHistoriaClinica`.

## Goals

*   **G1 — Reemplazo por rol sin impacto a recepción**: Asignar `/mis-pacientes` como módulo y pantalla de inicio (`landing_page`) para el rol médico, manteniendo `agenda-geclisa` y `RecepcionPacientesDia` intactos para recepción y otros roles.
*   **G2 — Sesión única de jornada en Geclisa**: Autenticar al médico una sola vez por jornada mediante `GeclisaPhysicianSessionManager` y `ModalSesionGeclisa`, usando su token personal (`token_override`) en todas las lecturas y mutaciones de "Mis Pacientes" y reutilizando esa misma sesión para prescripciones electrónicas.
*   **G3 — Paridad de operación ambulatoria verificada contra Centrovisión**: Soportar carga de catálogos y filtros (`datos-iniciales`, `profesionales`, `servicios/{preId}`, `consultorios/{preId}`, `ubicaciones-por-profesional/{preId}`, `prestadores-cronogramas-vigentes`), guardado de preferencias (`config-turnos-patient-per-day-by-profesional`), nivel de privacidad (`niveles-privacidad`, `actualizar-nivel-privacidad`), grilla por fecha (`turnos-por-dia`), estado en curso (`paciente-en-curso/{preId}`, `marcar-paciente-en-curso`, `cerrar-paciente-en-curso/{preId}`), cierre de atención (`marcar-atendido`, `marcar-no-atendido`) y control de deuda (`verificar-deuda-atencion/{meId}`, `verificar-deuda-turno`).
*   **G4 — Apertura directa de Historia Clínica del CRM**: Resolver o crear el paciente local en Supabase vía `POST /api/geclisa/pacientes/importar` al abrir una fila, garantizando que `ModalHistoriaClinica` reciba siempre un UUID local válido sin sincronizaciones masivas previas.
*   **G5 — Tolerancia y trazabilidad ante errores externos**: Traducir `GeclisaUnauthorizedError` en un prompt de reautenticación sin pérdida de filtros/fecha seleccionados, y evitar reintentos automáticos (`allow_retry=False`) en mutaciones de estado.

## Non-Goals

*   **NG1 — Videoconsulta**: Quedan fuera `verificar-configuracion-videoconsulta`, `configuracion-videoconsulta` y `enviar-email-videoconsulta`.
*   **NG2 — Validación de sobreturnos**: Queda fuera `POST /api/mis-pacientes/validar-entreturno` y la creación de turnos/sobreturnos desde esta vista.
*   **NG3 — Pipeline físico de recepción**: No se integran pulseras térmicas, escáner QR, consentimientos ni salas de pre-quirófano de `RecepcionPacientesDia`.
*   **NG4 — Modificación de vistas para roles no médicos**: No se altera el flujo de secretaría, coordinación, asesoría ni quirófano.
*   **NG5 — Endpoint `otras-atenciones-del-dia`**: No se implementa porque no existe en `backend/swagger_geclisa.json` (Centrovisión).

## Open Questions

*   **Q1 — Comportamiento de `GET /api/Atenciones/validar-carga/{meId}` sin `meId` generado**: En `backend/swagger_geclisa.json`, `meId` es obligatorio en path. Falta verificar mediante traza de red o chunk de Centrovisión si `turnos-por-dia` devuelve `meId` nulo/0 antes de recepcionar, si `marcar-paciente-en-curso` lo genera, y si `validar-carga/{meId}` debe omitirse cuando `meId <= 0`.
*   **Q2 — Concurrencia de workers en Railway**: `GeclisaPhysicianSessionManager` almacena sesiones en RAM del proceso Python. Falta confirmar si el despliegue productivo corre con 1 worker o múltiples workers (lo que requeriría sticky sessions o almacén compartido efímero cifrado).
*   **Q3 — Criterios numéricos de latencia y disponibilidad**: Definir el umbral de tiempo de respuesta aceptable para `turnos-por-dia` y el comportamiento esperado si la verificación de deuda devuelve saldo pendiente (informativo vs. bloqueo duro).

## Critical User Journeys (CUJs)

### CUJ 1: Inicio de jornada y consulta de turnos del día

*   **Given**: El usuario con perfil médico tiene `geclisa_pre_id` y `geclisa_username` configurados en `usuarios_perfil` e inicia sesión en el CRM.
*   **When**: Aterriza en `/mis-pacientes` sin sesión activa en `GeclisaPhysicianSessionManager`, ingresa sus credenciales de Geclisa en `ModalSesionGeclisa` y selecciona una fecha o filtros (ubicación, consultorio, servicio, ocultar libres/atendidos).
*   **Then**: El backend valida su identidad contra `/api/Usuarios/current`, almacena su JWT en RAM, carga los catálogos iniciales y muestra la grilla de `turnos-por-dia` junto con el banner de `paciente-en-curso/{preId}` si existe una atención abierta. Opcionalmente persiste sus preferencias de filtro mediante `config-turnos-patient-per-day-by-profesional`.

### CUJ 2: Atención en consultorio, verificación de deuda y transición de estado

*   **Given**: El médico está autenticado en `/mis-pacientes` y visualiza una fila de paciente en la grilla del día.
*   **When**: El médico marca al paciente como en curso (`marcar-paciente-en-curso`), consulta/valida deuda (`verificar-deuda-turno` o `verificar-deuda-atencion/{meId}` según disponibilidad de `meId`) y al finalizar marca `marcar-atendido` o `marcar-no-atendido` (o cierra el estado en curso con `cerrar-paciente-en-curso/{preId}`).
*   **Then**: Cada mutación se ejecuta con `token_override` del médico y `allow_retry=False` contra Geclisa, el estado de la fila y el banner de paciente en curso se actualizan en pantalla, y si el token expiró (HTTP 401), la UI solicita reautenticación preservando la fecha y filtros activos.

### CUJ 3: Apertura de Historia Clínica del CRM desde una fila de turno

*   **Given**: El médico visualiza un turno con `fichaId` (y opcionalmente `meId`) en `/mis-pacientes`.
*   **When**: Hace clic en la acción de abrir Historia Clínica sobre la fila.
*   **Then**: Si existe `meId > 0`, se ejecuta la validación previa (`validar-carga/{meId}` según resolución de Q1); luego el frontend/backend resuelve o crea el registro del paciente en Supabase mediante `POST /api/geclisa/pacientes/importar` y abre `ModalHistoriaClinica` con el UUID local del paciente, manteniendo disponible la sesión Geclisa ya iniciada para emitir prescripciones.

--------------------------------------------------------------------------------

## Technical Plan (Architecture)

La arquitectura separa la agenda en vivo y transiciones de estado (cuya fuente de verdad es Geclisa) del expediente clínico oftalmológico (cuya fuente de verdad es Supabase), conectándolos bajo demanda mediante la sesión individual del médico.

### 1. Identidad, Sesión Única y Seguridad de `preId`

*   **Sesión unificada en RAM**: Se reutiliza `GeclisaPhysicianSessionManager` (`geclisa_physician_session_manager` en `backend/app/services/geclisa_auth_service.py`) y `ModalSesionGeclisa` (`frontend/src/components/prescripciones/ModalSesionGeclisa.tsx`). El médico autentica sus credenciales de Geclisa una sola vez por jornada (expiración por JWT, máximo 12 h de turno / 4 h de inactividad) y ese token habilita tanto `/mis-pacientes` como la firma de recetas en `ModalHistoriaClinica`.
*   **Dependencia FastAPI autoritativa**: En el nuevo router `backend/app/routers/mis_pacientes_router.py`, una dependencia común resuelve el `usuario_perfil_id` autenticado en el CRM, lee `geclisa_pre_id` del perfil (o del mapeo validado contra `/api/Usuarios/current`) y extrae el token activo con `get_active_token()`. Nunca se confía en un `preId` arbitrario enviado por el cliente sin pertenencia validada, ni se hace fallback al token de servicio técnico (`self._obtener_token()`).
*   **Propagación de expiración (HTTP 401)**: Si `GeclisaClient` recibe 401 de Geclisa (`GeclisaUnauthorizedError`), la dependencia invalida la sesión en RAM y responde HTTP 401 con código estructurado (`GECLISA_SESSION_REQUIRED` o `GECLISA_SESSION_EXPIRED`) para que el frontend abra `ModalSesionGeclisa` conservando la fecha y filtros en pantalla.

### 2. Capa Backend (`mis_pacientes_router.py` + `GeclisaClient`)

Todos los métodos nuevos en `backend/app/services/geclisa_client.py` reciben `token_override: str` obligatorio y usan `allow_retry=False` en mutaciones:

*   **Lectura y catálogos**:
    *   `GET /api/mis-pacientes/datos-iniciales`
    *   `GET /api/mis-pacientes/profesionales` y `GET /api/prestadores/simpleporfiltro`
    *   `GET /api/mis-pacientes/servicios/{preId}`, `consultorios/{preId}`, `ubicaciones-por-profesional/{preId}`, `prestadores-cronogramas-vigentes`
    *   `GET /api/taxonomy/niveles-privacidad`
    *   `GET /api/mis-pacientes/turnos-por-dia` (parámetros: `preId`, `servId`, `consId`, `ubicId`, `fecha`, `ocultarTurnosLibres`, `ocultarAtendidosNoRecep`, `soloSinDiagnostico`)
    *   `GET /api/mis-pacientes/paciente-en-curso/{preId}`
    *   `GET /api/mis-pacientes/verificar-deuda-atencion/{meId}`
*   **Mutaciones y validaciones**:
    *   `POST /api/Prestadores/config-turnos-patient-per-day-by-profesional` (guardar filtros)
    *   `POST /api/mis-pacientes/actualizar-nivel-privacidad`
    *   `POST /api/mis-pacientes/marcar-paciente-en-curso` y `POST /api/mis-pacientes/cerrar-paciente-en-curso/{preId}`
    *   `POST /api/mis-pacientes/marcar-atendido` y `POST /api/mis-pacientes/marcar-no-atendido`
    *   `POST /api/mis-pacientes/verificar-deuda-turno`
*   **Compuerta condicional de apertura HCE**:
    *   Si el turno posee `meId > 0`, el endpoint BFF ejecuta `GET /api/Atenciones/validar-carga/{meId}` (con `turnoId`, `esCopia`, `pedEstId`, `origenAtencion`) antes de habilitar la apertura. Si no existe `meId`, omite `validar-carga/{meId}` (sujeto a verificación final de Q1).

### 3. Resolución Lazy de Paciente y Apertura de Historia Clínica

Para eliminar el bug actual de `agenda-geclisa` (que pasa `ficha_id` numérico en lugar del UUID de Supabase), la acción "Abrir Historia Clínica" ejecuta primero `POST /api/geclisa/pacientes/importar` (patrón existente en `historias-clinicas/page.tsx`), que busca por `geclisa_ficha_id` o `dni` en `pacientes` o crea el registro mínimo si no existe, devolviendo el `paciente.id` (UUID). Con ese UUID se abre `ModalHistoriaClinica`.

### 4. Frontend y RBAC por Rol

*   Se registra el módulo `mis-pacientes` en `frontend/src/config/modules.ts` (`SYSTEM_MODULES` y `LANDING_PAGE_OPTIONS` con ruta `/mis-pacientes`).
*   Al rol médico se le asigna `/mis-pacientes` como `landing_page` y se le ocultan `agenda-geclisa` y `asesoramiento-recepcion` en su matriz de permisos, manteniendo ambas vistas activas para recepción y administración.
*   La página `frontend/src/app/mis-pacientes/page.tsx` se divide en componentes acotados: cabecera con selector de fecha, privacidad e indicador de sesión Geclisa; barra de filtros; banner de paciente en curso; y grilla de turnos con acciones de estado, deuda y apertura de `ModalHistoriaClinica`.

### Flujo de Datos

```mermaid
flowchart TD
    UI["/mis-pacientes (Frontend Next.js)"] -->|"1. Petición con sesión CRM"| BFF["mis_pacientes_router.py (FastAPI)"]
    BFF -->|"2. Valida preId y token"| Auth["GeclisaPhysicianSessionManager (RAM)"]
    Auth -->|"Sin token / 401"| ModalAuth["ModalSesionGeclisa (Reautenticar)"]
    BFF -->|"3. token_override obligatorio"| Client["GeclisaClient"]
    Client -->|"4. Agenda, *-en-curso, deuda, privacidad"| Geclisa["API Geclisa Centrovisión"]
    UI -->|"5. Clic en Historia Clínica"| Import["POST /api/geclisa/pacientes/importar"]
    Import -->|"6. Busca/crea por fichaId o DNI -> UUID"| Supa["Supabase (tabla pacientes)"]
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

*   **Security & Privacy**: Los tokens JWT de Geclisa de cada médico se mantienen únicamente en memoria (`GeclisaPhysicianSessionManager`), sin persistirse en Supabase, logs ni `localStorage`. El `preId` se resuelve del perfil autenticado (`usuarios_perfil.geclisa_pre_id`), bloqueando consultas cruzadas a otros prestadores.
*   **Performance & Latency**: `turnos-por-dia` y `paciente-en-curso/{preId}` se consultan siempre en vivo; los catálogos estáticos por `preId` (`servicios`, `consultorios`, `ubicaciones-por-profesional`, `niveles-privacidad`) pueden cachearse en memoria del frontend durante la sesión para acelerar cambios de fecha.
*   **Rollout & Rollback**: El despliegue se habilita asignando el módulo `mis-pacientes` y su `landing_page` al rol médico en la matriz de permisos (`modules.ts` / Supabase `roles`). El rollback inmediato consiste en revertir el `landing_page` del rol médico a `/agenda-geclisa` sin migraciones destructivas de base de datos.

--------------------------------------------------------------------------------

## Detailed Implementation Plan

### Target Files to Create/Modify

#### 1. `backend/app/services/geclisa_client.py` (Modify)
*   **Type / Scope**: Python Service (Cliente HTTP Geclisa).
*   **Proposed Changes & Rationale**: Agregar métodos dedicados para el módulo "Mis Pacientes" (`get_mis_pacientes_datos_iniciales`, `get_mis_pacientes_profesionales`, `get_mis_pacientes_servicios`, `get_mis_pacientes_consultorios`, `get_mis_pacientes_ubicaciones`, `get_prestadores_cronogramas_vigentes`, `get_niveles_privacidad`, `get_mis_pacientes_turnos_por_dia`, `get_paciente_en_curso`, `guardar_config_turnos_profesional`, `actualizar_nivel_privacidad`, `marcar_paciente_en_curso`, `cerrar_paciente_en_curso`, `marcar_atendido`, `marcar_no_atendido`, `verificar_deuda_atencion`, `verificar_deuda_turno`, `validar_carga_atencion`). Todos deben exigir `token_override: str` sin fallback al token técnico y usar `allow_retry=False` en mutaciones para evitar transiciones duplicadas en Geclisa.

#### 2. `backend/app/routers/mis_pacientes_router.py` (Create)
*   **Type / Scope**: Python FastAPI Router (`/api/mis-pacientes`).
*   **Proposed Changes & Rationale**: Exponer los endpoints BFF consumidos por el frontend del médico, protegidos con `require_module_permission("mis-pacientes", "ver")` (y permisos de acción para mutaciones). Centralizar una dependencia que resuelva el `usuario_perfil_id` autenticado, valide `geclisa_pre_id` desde el perfil, obtenga el token activo en `geclisa_physician_session_manager` y capture `GeclisaUnauthorizedError` para invalidar la sesión en RAM y devolver HTTP `401` con `detail.code` (`GECLISA_SESSION_REQUIRED` / `GECLISA_SESSION_EXPIRED`). Incluir la compuerta condicional que ejecuta `validar-carga/{meId}` únicamente cuando `meId > 0`.

#### 3. `backend/app/main.py` (Modify)
*   **Type / Scope**: Python FastAPI App Entrypoint.
*   **Proposed Changes & Rationale**: Importar y registrar `mis_pacientes_router` mediante `app.include_router(mis_pacientes_router)` para exponer las rutas sin inflar `main.py` con lógica de negocio.

#### 4. `backend/tests/test_mis_pacientes.py` (Create)
*   **Type / Scope**: Python Unit & Integration Tests (`pytest`).
*   **Proposed Changes & Rationale**: Cubrir con mocks de `GeclisaClient` y `geclisa_physician_session_manager`: rechazo sin sesión Geclisa (401 `GECLISA_SESSION_REQUIRED`), invalidación y respuesta `GECLISA_SESSION_EXPIRED` ante 401 de Geclisa, rechazo cuando falta `geclisa_pre_id` o se intenta consultar otro `preId`, mutaciones `*-en-curso` y `marcar-atendido`/`marcar-no-atendido` con `allow_retry=False` y `token_override` obligatorio, y compuerta condicional de `validar-carga/{meId}` con y sin `meId`.

#### 5. `frontend/src/config/modules.ts` (Modify)
*   **Type / Scope**: TypeScript RBAC Configuration.
*   **Proposed Changes & Rationale**: Registrar el módulo `mis-pacientes` en `SYSTEM_MODULES` (acciones `ver`, `gestionar_estado`, `configurar_filtros`) y agregar `{ route: '/mis-pacientes', label: 'Mis Pacientes (Médicos)', moduleCode: 'mis-pacientes' }` en `LANDING_PAGE_OPTIONS` para que los administradores puedan asignarlo como pantalla inicial del rol médico sin afectar recepción.

#### 6. `frontend/src/components/Navigation.tsx` (Modify)
*   **Type / Scope**: React Navigation Component.
*   **Proposed Changes & Rationale**: Agregar el ítem de navegación `{ code: 'mis-pacientes', label: 'Mis Pacientes', href: '/mis-pacientes', ... }` para que aparezca en el menú lateral únicamente para roles con acceso al módulo.

#### 7. `frontend/src/lib/misPacientesApi.ts` (Create)
*   **Type / Scope**: TypeScript API Client.
*   **Proposed Changes & Rationale**: Encapsular las llamadas tipadas hacia `/api/mis-pacientes/*` (catálogos, turnos por día, paciente en curso, privacidad, guardar filtros, acciones de estado y deuda), normalizando la detección de HTTP 401 con código `GECLISA_SESSION_REQUIRED` / `GECLISA_SESSION_EXPIRED` para disparar `ModalSesionGeclisa` sin perder estado local.

#### 8. `frontend/src/components/mis-pacientes/` (Create: `MisPacientesHeader.tsx`, `MisPacientesFiltros.tsx`, `PacienteEnCursoBanner.tsx`, `TurnoMedicoRow.tsx`)
*   **Type / Scope**: React UI Components.
*   **Proposed Changes & Rationale**: Separar la vista en componentes pequeños y enfocados: barra superior con selector de fecha (`Hoy`, `<`, `>`, datepicker), nivel de privacidad e indicador de sesión Geclisa; barra de filtros (prestador/ubicación/consultorio/servicio/toggles y botón guardar filtros); banner destacado cuando `paciente-en-curso/{preId}` devuelve una atención activa; y fila de turno con badges de deuda, acciones `En curso` / `Atendido` / `No atendido` y botón `Historia Clínica`.

#### 9. `frontend/src/app/mis-pacientes/page.tsx` (Create)
*   **Type / Scope**: Next.js App Router Page.
*   **Proposed Changes & Rationale**: Orquestar el estado de fecha, filtros, sesión Geclisa (reutilizando `ModalSesionGeclisa`), carga de turnos, confirmación preventiva si ya existe otro paciente en curso, y apertura de `ModalHistoriaClinica` ejecutando previamente `POST /api/geclisa/pacientes/importar` para resolver/crear el UUID local del paciente en Supabase.

#### 10. `database/migrations/` (Modify / Verify)
*   **Type / Scope**: Documentación / Configuración de roles (Supabase).
*   **Proposed Changes & Rationale**: No requiere nuevas tablas en Supabase. Únicamente actualizar o documentar la asignación de permisos del rol médico en `roles` (`mis-pacientes` habilitado, `landing_page = '/mis-pacientes'`, y `agenda-geclisa` / `asesoramiento-recepcion` deshabilitados para el rol médico; sin cambios para recepción y administración).

### Verification Plan

*   **Compilation/Build**: Ejecutar `npm run build` en `frontend/` para verificar tipado TypeScript y compilación de Next.js sin errores en `/mis-pacientes` ni en `Navigation.tsx` / `modules.ts`.
*   **Unit Tests**: Ejecutar `pytest backend/tests/test_mis_pacientes.py` y la suite existente de Geclisa (`pytest backend/tests/test_geclisa_agenda.py backend/tests/test_geclisa_hc_sync.py`) para validar contratos, manejo de 401 y no regresión.
*   **Static Analysis & Linting**: Ejecutar el linter configurado en `frontend/` (`npm run lint`) y verificar imports/formato en los archivos Python nuevos.
*   **E2E/Integration (Manual en entorno conectado a Centrovisión)**:
    1. Validar con usuario médico real: login en CRM -> redirección a `/mis-pacientes` -> login en `ModalSesionGeclisa` -> carga de `turnos-por-dia` y `paciente-en-curso/{preId}`.
    2. Validar transiciones `marcar-paciente-en-curso`, `cerrar-paciente-en-curso/{preId}`, `marcar-atendido`, `marcar-no-atendido`, `actualizar-nivel-privacidad` y `config-turnos-patient-per-day-by-profesional`.
    3. Validar apertura de `ModalHistoriaClinica` sobre un paciente nuevo (no existente aún en Supabase) y sobre uno ya existente, confirmando creación/vinculación de UUID y disponibilidad de la misma sesión Geclisa para prescripciones.
    4. Validar con usuario de recepción/administración que `agenda-geclisa` y `RecepcionPacientesDia` permanecen intactos.

--------------------------------------------------------------------------------

*Drafted with EGM*
