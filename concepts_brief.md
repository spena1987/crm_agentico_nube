# Módulo "Mis Pacientes" (Perfil Profesional Médico)

* **Author:** malko
* **Date:** 2026-12-15

## Overview

El módulo "Mis Pacientes" reemplaza `agenda-geclisa` y `RecepcionPacientesDia` únicamente para el perfil profesional médico dentro del CRM. Permite que cada médico se autentique con su propio usuario de Geclisa (vinculado a su `preId`), consulte sus turnos por fecha, filtre por ubicación/consultorio/servicio, ajuste su nivel de privacidad, ejecute transiciones de estado en Geclisa (en curso, atendido, no atendido, verificación de deuda) y abra la Historia Clínica local del CRM con resolución o creación automática del paciente en Supabase.

Los roles no médicos (recepción, coordinación, asesoría y quirófano) conservan `agenda-geclisa` y `RecepcionPacientesDia` sin cambios.

## Analysis

### Contradicciones Inventivas y Resolución

1. **Identidad personal en Geclisa vs. fricción en consultorio**:
   Cada acción de agenda y estado en Geclisa debe ejecutarse con el JWT del médico (`token_override` obligatorio en `GeclisaClient`, sin fallback al token de servicio técnico) para mantener auditoría real y preferencias por profesional. Pedir credenciales en cada pantalla rompería el flujo de atención. La resolución es unificar la sesión de "Mis Pacientes" con `GeclisaPhysicianSessionManager` y `ModalSesionGeclisa` (ya existentes para prescripciones electrónicas): el médico inicia sesión una vez al comenzar su jornada y reutiliza ese token en RAM tanto para su agenda como para firmar recetas en `ModalHistoriaClinica`.

2. **Agenda en vivo en Geclisa vs. Historia Clínica en Supabase**:
   La agenda, la privacidad y los estados de atención viven en Geclisa, mientras que la Historia Clínica oftalmológica (`oftalmo_*`) vive en Supabase. Abrir `ModalHistoriaClinica` pasando directamente `ficha_id` (bug actual en `agenda-geclisa/page.tsx`) falla porque `GET /api/oftalmo/historia/{pacienteId}` espera el UUID local de `pacientes`. Sincronizar toda la agenda de forma masiva crearía pacientes fantasma que no asistieron. La resolución es ejecutar una importación/vinculación **just-in-time** vía `POST /api/geclisa/pacientes/importar` (patrón ya usado en `historias-clinicas/page.tsx`) recién cuando el médico abre la Historia Clínica.

3. **Dependencia de `meId` en `validar-carga/{meId}` vs. turnos sin atención generada**:
   En `backend/swagger_geclisa.json`, `GET /api/Atenciones/validar-carga/{meId}` exige `meId` entero en el path, pero un turno listado por `turnos-por-dia` puede no tener `meId` hasta que sea recepcionado o pase a atención. Llamarlo con `0` o `null` fallará; omitirlo siempre podría saltarse bloqueos de negocio de Geclisa. La resolución propuesta es una compuerta condicional: ejecutar `validar-carga/{meId}` y `verificar-deuda-atencion/{meId}` solo cuando `meId > 0`, y usar `verificar-deuda-turno` cuando aún no existe `meId`, sujeto a verificación empírica del comportamiento real de Geclisa Web antes de implementar.

### Hallazgos de Arquitectura, Código y Riesgos Operativos

* **Diferencias de contrato en Centrovisión (`backend/swagger_geclisa.json`)**: A diferencia de los chunks capturados de `fertilidadmendoza.com.ar:98`, el Swagger de Centrovisión expone `paciente-en-curso/{preId}`, `marcar-paciente-en-curso` y `cerrar-paciente-en-curso/{preId}` (en lugar de `*-en-consultorio`) y no expone `/api/mis-pacientes/otras-atenciones-del-dia`. La vista del día debe apoyarse exclusivamente en `turnos-por-dia` + `paciente-en-curso/{preId}`.
* **Sesiones en RAM ante múltiples workers**: `GeclisaPhysicianSessionManager` guarda las sesiones en memoria del proceso Python (`self._sessions`). Si el backend en Railway corre con más de un worker o se reinicia, el médico perderá su sesión Geclisa de forma intermitente. Con un único worker funciona tal como está; con múltiples workers requerirá sticky sessions o un almacén efímero compartido cifrado con TTL.
* **Validación autoritativa de `preId` y perfil**: Todo médico debe tener `geclisa_pre_id` y `geclisa_username` configurados en `usuarios_perfil`. El backend debe tomar el `preId` desde el perfil autenticado o desde `/api/Usuarios/current`, nunca confiar en un `preId` arbitrario enviado por el cliente ni usar valores hardcodeados de respaldo.
* **Modularidad**: Las rutas nuevas deben vivir en un router FastAPI dedicado fuera de `backend/app/main.py`, con una dependencia compartida que traduzca `GeclisaUnauthorizedError` en un código explícito (`GECLISA_SESSION_REQUIRED` / `GECLISA_SESSION_EXPIRED`) y mutaciones con `allow_retry=False` para evitar duplicar cambios de estado en Geclisa. En frontend, se registra `mis-pacientes` en `modules.ts` y `LANDING_PAGE_OPTIONS` para asignarlo como pantalla inicial del rol médico.

### Trade-offs Secundarios y Resultado Final Ideal (IFR)

* **Caché corto de catálogos vs. grilla en vivo**: Catálogos por `preId` (`datos-iniciales`, `profesionales`, `servicios`, `consultorios`, `ubicaciones-por-profesional`) pueden cachearse brevemente por sesión para agilizar la navegación entre fechas, mientras `turnos-por-dia` y `paciente-en-curso/{preId}` se consultan siempre en vivo.
* **Resultado Final Ideal**: El médico entra al CRM en `/mis-pacientes`, autentica su sesión Geclisa una sola vez por jornada, gestiona sus turnos y estados del día sin salir del CRM y abre la Historia Clínica local en un clic con el paciente vinculado automáticamente, mientras recepción y administración continúan operando `agenda-geclisa` y `RecepcionPacientesDia` sin alteraciones.

## Goals vs. Non-Goals

* **In-Scope Goals:**
  * Autenticación individual del médico contra Geclisa reutilizando `GeclisaPhysicianSessionManager` y `ModalSesionGeclisa`.
  * Grilla por fecha (`turnos-por-dia`), filtros (`datos-iniciales`, `profesionales`, `servicios/{preId}`, `consultorios/{preId}`, `ubicaciones-por-profesional/{preId}`, `prestadores-cronogramas-vigentes`) y guardado de filtros (`config-turnos-patient-per-day-by-profesional`).
  * Control de nivel de privacidad (`niveles-privacidad`, `actualizar-nivel-privacidad`).
  * Acciones de estado en Geclisa: paciente en curso (`paciente-en-curso/{preId}`, `marcar-paciente-en-curso`, `cerrar-paciente-en-curso/{preId}`), marcar atendido / no atendido y verificación de deuda (`verificar-deuda-atencion/{meId}`, `verificar-deuda-turno`).
  * Apertura de `ModalHistoriaClinica` del CRM resolviendo o creando automáticamente el paciente local vía `POST /api/geclisa/pacientes/importar`.
  * Reemplazo de `agenda-geclisa` y `RecepcionPacientesDia` en navegación y landing page exclusivamente para el perfil médico.
* **Out-of-Scope Non-Goals:**
  * Videoconsulta (`verificar-configuracion-videoconsulta`, `configuracion-videoconsulta`, `enviar-email-videoconsulta`).
  * Validación de sobreturnos (`validar-entreturno`).
  * Integración de acciones propias del pipeline del CRM de `RecepcionPacientesDia` (pulseras, escáner QR, consentimientos pre-quirúrgicos).
  * Modificación o retiro de `agenda-geclisa` y `RecepcionPacientesDia` para recepción, coordinación u otros roles no médicos.

## Alternatives Weighed

* **Usar cuenta técnica compartida de Geclisa en el backend**: Descartado porque impide auditar cambios de estado bajo el médico real y pisa filtros guardados y niveles de privacidad entre profesionales.
* **Sincronizar toda la agenda diaria en Supabase al cargar el día**: Descartado porque genera registros de pacientes que no asisten y crea dos fuentes de verdad desincronizadas frente a Geclisa.
* **Pasar `ficha_id` directamente a `ModalHistoriaClinica` (patrón actual de `agenda-geclisa`)**: Descartado porque `ModalHistoriaClinica` consulta `GET /api/oftalmo/historia/{uuid}` con el UUID de `pacientes` en Supabase y falla con un ID numérico de Geclisa.

## Key Decisions & Staging for Next Steps

1. **Unificación de sesión**: Reutilizar `geclisa_physician_session_manager` y `ModalSesionGeclisa` como sesión única de jornada para "Mis Pacientes" y prescripciones.
2. **Contratos verificados contra Centrovisión**: Usar `*-en-curso` y no depender de `otras-atenciones-del-dia` (ausente en `backend/swagger_geclisa.json`).
3. **Resolución lazy de paciente**: Invocar `POST /api/geclisa/pacientes/importar` antes de abrir `ModalHistoriaClinica`.
4. **Pendiente antes de `/egm-draft` / implementación**:
   * Confirmar con traza real o chunk de Centrovisión qué devuelve `turnos-por-dia` cuando no hay `meId` y si `validar-carga/{meId}` aplica solo con `meId > 0` o si `marcar-paciente-en-curso` lo genera.
   * Verificar si el despliegue en Railway corre con 1 worker o múltiples workers para definir si `GeclisaPhysicianSessionManager` en RAM es suficiente.
   * Definir umbrales concretos de aceptación (ej. latencia máxima aceptable de carga y manejo de errores de Geclisa) para reemplazar el criterio subjetivo de "experiencia fluida".
