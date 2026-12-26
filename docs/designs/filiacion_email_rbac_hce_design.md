# Hidratación de `email` y Control RBAC (`pacientes:editar`) en Popup de Filiación de HCE

*   **Author:** malko
*   **Status:** Proposed
*   **Date:** 2026-12-26

--------------------------------------------------------------------------------

## Overview

Este diseño corrige dos brechas en el popup de **Datos Filiatorios y Cobertura** dentro de la Historia Clínica Electrónica (`HeaderPacienteFijo.tsx` y `ModalHistoriaClinica.tsx`):

1. **Hidratación y guardado confiable del `email` del paciente:** Incorpora `email` al mapeo de `PacienteData` en `ModalHistoriaClinica.tsx` (y normaliza `fecha_nacimiento: ""` → `None` en el backend) para que el correo guardado en `pacientes` se visualice y persista correctamente dentro del popup.
2. **Control RBAC de punta a punta con `pacientes:editar`:** Reutiliza el permiso existente `pacientes:editar` (configurable desde `Ajustes > Roles`, ya activo para `Administrador General` y `Recepción / Administrativo` y ausente para `Médico Especialista` en producción). Los roles sin permiso ven el botón `"Ver Filiación"` y el popup en **modo solo lectura copiable**, mientras el backend protege la tabla `pacientes` de forma fail-closed dentro de `PUT /api/oftalmo/{paciente_id}/antecedentes` sin bloquear ni ralentizar el guardado clínico de antecedentes.

## The Problem

1. **El campo `EMAIL` siempre abre vacío en el popup de HCE:** Aunque 1.458 de 1.597 pacientes en Supabase (corte 2026-12-26) ya tienen `email`, el input `EMAIL` existe en `HeaderPacienteFijo.tsx` (líneas 369–377) y `save_antecedentes` ya soporta actualizarlo, `ModalHistoriaClinica.tsx` (líneas 86–102 y 261–273) omitió tipar e hidratar `email` al armar `PacienteData`. Además, `ModalHistoriaClinica.tsx` envía `fecha_nacimiento: ""` cuando es nula, lo que puede provocar fallo silencioso del `UPDATE` en PostgreSQL sobre la columna `DATE` y perder el guardado de `email`.
2. **Falta de control RBAC en filiación administrativa desde HCE:** El botón `"Editar Filiación"` en `HeaderPacienteFijo.tsx` no verifica permisos, por lo que perfiles médicos pueden modificar datos filiatorios y de cobertura con impacto administrativo. A nivel de API, `PUT /api/oftalmo/{paciente_id}/antecedentes` (y su alias `/api/oftalmo/historia/{paciente_id}/antecedentes`) en `backend/app/main.py` tampoco recibe `current_user` ni verifica permisos antes de actualizar `public.pacientes`.

## Goals

*   Mostrar y permitir editar el `email` real del paciente dentro del popup de Filiación y Cobertura (sin mostrarlo en el ribbon superior).
*   Normalizar `fecha_nacimiento: ""` → `None` en `HistoriaOftalmoService.save_antecedentes` para evitar fallos silenciosos del `UPDATE` en `public.pacientes`.
*   Controlar la edición de datos filiatorios y cobertura en el popup de HCE usando el permiso existente `pacientes:editar` (gestionable desde `Ajustes > Roles`), sin crear permisos nuevos ni sobrescribir la configuración actual de roles en Supabase.
*   Permitir que usuarios sin `pacientes:editar` (ej. `Médico Especialista`) abran el popup en **modo solo lectura copiable** (`Ver Filiación`, inputs `readOnly` que permiten seleccionar y copiar datos, título `"Datos Filiatorios y Cobertura"`, nota informativa y botón `"Cerrar"`).
*   Aplicar defensa en profundidad: evitar envío de campos de `paciente` desde `ModalHistoriaClinica.tsx` cuando `!canEditFiliacion`, y verificar `verificar_permiso_usuario(user_payload, "pacientes", "editar")` en el backend de forma lazy (solo cuando lleguen campos de `paciente`), descartando cambios administrativos sin permiso sin interrumpir el guardado de antecedentes clínicos.

## Non-Goals

*   No modificar `ModalEditarPaciente.tsx` ni `/pacientes/page.tsx` (esta vista ya valida `can('pacientes', 'editar')`).
*   No mostrar `email` en el ribbon superior fijo de `HeaderPacienteFijo`.
*   No crear una migración SQL que modifique `rol_permisos` (en producción Supabase ya tiene `Administrador General = true`, `Recepción / Administrativo = true` y `Médico Especialista = sin permiso`).
*   No dividir `PUT /api/oftalmo/{paciente_id}/antecedentes` en dos endpoints ni sincronizar ediciones hacia Geclisa escritorio.

## Open Questions

*   Ninguna.

## Critical User Journeys (CUJs)

### CUJ 1: Médico Especialista consulta filiación y edita antecedentes clínicos

*   **Given**: Un usuario con rol `Médico Especialista` (sin `pacientes:editar`) abre la Historia Clínica de un paciente que tiene `email` cargado (ej. `malko87@hotmail.com.ar`).
*   **When**: Hace clic en `"Ver Filiación"` en el header superior y luego modifica antecedentes oculares u ocupación en la barra clínica.
*   **Then**: El popup muestra todos los datos incluyendo `email` en modo solo lectura (`readOnly`, seleccionable y copiable, sin permitir edición); al guardar antecedentes u ocupación, `ModalHistoriaClinica` envía únicamente `historia` (sin `paciente`) y el autoguardado clínico se completa sin errores ni queries RBAC adicionales.

### CUJ 2: Recepción / Administrador edita email y cobertura desde el popup

*   **Given**: Un usuario con `pacientes:editar` (`Recepción / Administrativo` o `Administrador General`) abre la Historia Clínica de un paciente (incluso si `fecha_nacimiento` está vacía).
*   **When**: Hace clic en `"Editar Filiación"`, modifica el `email` o la obra social y cierra el popup.
*   **Then**: El frontend envía la actualización al backend, el backend valida `pacientes:editar` (`True`), normaliza `fecha_nacimiento: ""` a `None`, persiste el cambio en `public.pacientes` y al reabrir la historia clínica el nuevo `email` aparece hidratado.

### CUJ 3: Intento directo al endpoint sin permiso `pacientes:editar`

*   **Given**: Un cliente desactualizado o petición manual con JWT de un usuario sin `pacientes:editar` envía un `PUT /api/oftalmo/{paciente_id}/antecedentes` incluyendo `alergias` y `email`/`obra_social`.
*   **When**: El backend procesa `save_antecedentes`.
*   **Then**: `verificar_permiso_usuario` retorna `False`, el backend descarta `paciente_fields`, registra una advertencia de auditoría, guarda normalmente `alergias` en `historias_clinicas_oftalmo` y devuelve HTTP 200 con `paciente_actualizado: False`.

## Technical Plan (Architecture)

### 1. Flujo de datos y autorización por dominio

```text
[ModalHistoriaClinica.tsx]
  usePermissions() -> canEditFiliacion = can('pacientes', 'editar')
  Hidratación: incluye email = data.paciente?.email || paciente?.email || ''
       │
       ├──> [HeaderPacienteFijo.tsx] (prop canEditFiliacion: boolean)
       │      • true  -> botón "Editar Filiación" (Edit3) + título "Editar Datos Filiatorios y Cobertura" + inputs editables + "Listo / Cerrar"
       │      • false -> botón "Ver Filiación" (Eye) + título "Datos Filiatorios y Cobertura" + inputs readOnly copiables (Sexo disabled) + aviso + "Cerrar"
       │
       └──> triggerAutoSave (PUT /api/oftalmo/{paciente_id}/antecedentes)
              • canEditFiliacion === true  -> envía { ...newHistoria, ...camposPaciente, paciente: newPaciente, historia: newHistoria }
              • canEditFiliacion === false -> envía { ...newHistoria, historia: newHistoria } (omite paciente raíz y clave paciente)
                      │
                      ▼
       [backend/app/main.py: save_antecedentes_oftalmo_endpoint]
         current_user = Depends(get_optional_user)
                      │
                      ▼
       [HistoriaOftalmoService.save_antecedentes(..., user_payload=current_user)]
         1. Actualiza historias_clinicas_oftalmo (antecedentes, alergias, ocupación)
         2. Construye paciente_fields (normalizando fecha_nacimiento == "" -> None)
         3. Si paciente_fields no está vacío (Lazy RBAC):
              • verificar_permiso_usuario(user_payload, "pacientes", "editar")
              • Si False -> descarta paciente_fields, registra warning de auditoría, paciente_actualizado = False
              • Si True  -> actualiza public.pacientes, paciente_actualizado = True
```

### 2. Componentes modificados

1. **`frontend/src/components/ModalHistoriaClinica.tsx`:**
   - Agrega `email?: string | null` a `ModalHistoriaClinicaProps['paciente']`.
   - Hidrata `email: data.paciente?.email || paciente?.email || ''` al construir `PacienteData`.
   - Obtiene `const { can } = usePermissions()` y `const canEditFiliacion = can('pacientes', 'editar')`.
   - Pasa `canEditFiliacion` como prop a `HeaderPacienteFijo`.
   - En `handleUpdatePaciente`: retorna temprano si `!canEditFiliacion`.
   - En `triggerAutoSave`: solo incluye los campos de `paciente` (tanto en el spread raíz como en la clave `paciente`) cuando `canEditFiliacion` es `true`, e incluye `canEditFiliacion` en las dependencias del `useCallback`.

2. **`frontend/src/components/historia-clinica/HeaderPacienteFijo.tsx`:**
   - Recibe prop opcional `canEditFiliacion?: boolean` (default `false` para ser fail-closed por defecto).
   - Si `canEditFiliacion` es `true`: mantiene botón `"Editar Filiación"` (`Edit3`), título `"Editar Datos Filiatorios y Cobertura"`, inputs editables y botón `"Listo / Cerrar"`.
   - Si `canEditFiliacion` es `false`: renderiza botón `"Ver Filiación"` (`Eye`), título `"Datos Filiatorios y Cobertura"`, badge/nota informativa (*"Solo lectura — requiere permiso de edición de pacientes (Ajustes > Roles)"*), inputs `<input readOnly>` (manteniendo selección y copiado de email/DNI/teléfono/credencial con estilos neutros `bg-[#f8fafc] text-[#526b7a]`), `Sexo` como `<select disabled>`, y botón `"Cerrar"`.

3. **`backend/app/main.py`:**
   - En `save_antecedentes_oftalmo_endpoint` (`PUT /api/oftalmo/historia/{paciente_id}/antecedentes` y `PUT /api/oftalmo/{paciente_id}/antecedentes`): agrega `current_user: Optional[Dict[str, Any]] = Depends(get_optional_user)` y lo pasa como `user_payload=current_user` a `HistoriaOftalmoService.save_antecedentes`.

4. **`backend/app/services/historia_oftalmo_service.py`:**
   - Actualiza firma `save_antecedentes(paciente_id: str, data: Dict[str, Any], user_payload: Optional[Dict[str, Any]] = None) -> Dict[str, Any]`.
   - Normaliza `fecha_nacimiento`: si es `""` (o whitespace), se convierte a `None` antes de armar `paciente_fields` (evita error SQL en columna `DATE` y fallo silencioso al guardar `email`).
   - **Lazy RBAC fail-closed:** solo si `paciente_fields` no está vacío, evalúa `verificar_permiso_usuario(user_payload, "pacientes", "editar")`.
     - Si `False`: no ejecuta `UPDATE` en `pacientes`, registra `logger.warning` con `paciente_id` y `user_id`/`email`, y retorna `"paciente_actualizado": False`.
     - Si `True`: ejecuta el `UPDATE` existente y retorna `"paciente_actualizado": True`.
   - Si `hc_update` tiene solo `updated_at` (ningún campo clínico enviado) **y** el usuario no tiene permiso para editar `pacientes`, devuelve `HTTP 403` desde el endpoint (vía `PermissionError` o flag). En cambio, cuando sí hay campos clínicos (ej. `alergias`, `antecedentes_oculares`, `ocupacion`), guarda la parte clínica y devuelve `HTTP 200` con `"paciente_actualizado": False`.

## Alternatives Considered

### Alternative A: Crear un permiso nuevo `historias-clinicas:editar_filiacion`

*   **Pros**: Permite permitir editar filiación en HCE independientemente de `/pacientes`.
*   **Cons**: Duplica toggles en `Ajustes > Roles` para el mismo dominio administrativo y requiere migración SQL innecesaria.
*   **Reason for Rejection**: Descartada por el autor: `pacientes:editar` ya existe y en producción está habilitado para `Administrador General` y `Recepción / Administrativo` y ausente en `Médico Especialista`.

### Alternative B: Ocultar completamente el botón de Filiación a roles sin permiso

*   **Pros**: UI más simple (no requiere estado solo lectura).
*   **Cons**: Impide que los médicos consulten teléfono, domicilio, obra social o email del paciente durante la consulta.
*   **Reason for Rejection**: Descartada por el autor: el popup debe abrirse en modo solo lectura (`Ver Filiación`).

### Alternative C: Usar `disabled` en todos los inputs en modo solo lectura

*   **Pros**: Comportamiento nativo uniforme en `<input>` y `<select>`.
*   **Cons**: En varios navegadores impide seleccionar y copiar texto (`email`, `DNI`, `teléfono`, `nro_afiliado`).
*   **Reason for Rejection**: Descartada: `readOnly` en `<input>` mantiene la selección/copiado manteniendo bloqueada la edición (y `<select disabled>` se aplica solo a `Sexo`).

### Alternative D: Devolver siempre `403` en `PUT /antecedentes` si llega algún campo de `paciente` sin permiso

*   **Pros**: Rechazo estricto en una sola regla.
*   **Cons**: Si un cliente con bundle en caché durante un deploy envía `historia` + `paciente`, perdería el autoguardado de antecedentes clínicos.
*   **Reason for Rejection**: Descartada en favor de autorización separada por dominio (`HTTP 200` + `paciente_actualizado: False` cuando hay campos clínicos; `HTTP 403` si solo intentó mutar `pacientes`).

### Alternative E: Llamar `usePermissions()` directamente en `HeaderPacienteFijo`

*   **Pros**: Menos props entre `ModalHistoriaClinica` y `HeaderPacienteFijo`.
*   **Cons**: Duplica el chequeo y podría desincronizar la UI del popup respecto de las guardas de `handleUpdatePaciente` y `triggerAutoSave`.
*   **Reason for Rejection**: Descartada: calcular `canEditFiliacion` una sola vez en `ModalHistoriaClinica` mantiene una fuente única de verdad.

--------------------------------------------------------------------------------

## Non-Functional Requirements

*   **Security:** Defensa en profundidad fail-closed (UI en solo lectura por defecto + guardas en autosave + `verificar_permiso_usuario` en backend).
*   **Performance:** Lazy RBAC evita 2 consultas extra a Supabase en cada autosave clínico de médicos sin permiso.
*   **Data Integrity:** Normalizar `fecha_nacimiento: ""` → `None` evita errores SQL en columna `DATE` que antes podían abortar la actualización de `email`.
*   **Rollout & Rollback:** Sin migración de base de datos; rollback directo revirtiendo el commit.

--------------------------------------------------------------------------------

## Detailed Implementation Plan

### Target Files to Create/Modify

#### 1. `backend/app/services/historia_oftalmo_service.py` (Modify)

*   **Type / Scope**: Python Service (`HistoriaOftalmoService.save_antecedentes`).
*   **Proposed Changes**:
    *   Agregar parámetro opcional `user_payload: Optional[Dict[str, Any]] = None` a `save_antecedentes`.
    *   Al construir `paciente_fields`, si `k == "fecha_nacimiento"` y el valor es string vacío tras `strip()`, asignar `None` (no incluirlo en `paciente_fields`).
    *   Detectar `tiene_campos_hc = len(hc_update) > 1` (al menos un campo además de `updated_at`).
    *   Si `paciente_fields` no está vacío (Lazy RBAC):
        *   Llamar `verificar_permiso_usuario(user_payload, "pacientes", "editar")` desde `app.auth`.
        *   Si retorna `False`:
            *   Registrar `logger.warning(...)` indicando intento bloqueado de editar `pacientes` (`paciente_id`, `sub`/`email`).
            *   Si `not tiene_campos_hc`: lanzar `PermissionError("No posee permiso 'pacientes:editar' para modificar datos filiatorios o cobertura.")`.
            *   Si `tiene_campos_hc`: vaciar `paciente_fields` y marcar `paciente_actualizado = False` (continuando con el guardado clínico).
        *   Si retorna `True`: ejecutar el `UPDATE` en `public.pacientes` y marcar `paciente_actualizado = True`.
    *   Incluir `"paciente_actualizado": paciente_actualizado` en el dict retornado (cuando `paciente_fields` vino vacío, `paciente_actualizado = False`).
*   **Rationale**: Corrige el fallo silencioso de `fecha_nacimiento: ""` y protege `public.pacientes` de forma fail-closed sin penalizar el autosave clínico.

#### 2. `backend/app/main.py` (Modify)

*   **Type / Scope**: FastAPI Route Handler (`save_antecedentes_oftalmo_endpoint`).
*   **Proposed Changes**:
    *   Inyectar `current_user: Optional[Dict[str, Any]] = Depends(get_optional_user)` en el endpoint (`PUT /api/oftalmo/historia/{paciente_id}/antecedentes` y alias `PUT /api/oftalmo/{paciente_id}/antecedentes`).
    *   Pasar `user_payload=current_user` a `HistoriaOftalmoService.save_antecedentes`.
    *   Capturar `PermissionError` y responder `HTTPException(status_code=403, detail=str(pe))`.
*   **Rationale**: Entrega la identidad autenticada al servicio y traduce intentos exclusivos sin permiso a HTTP 403.

#### 3. `frontend/src/components/ModalHistoriaClinica.tsx` (Modify)

*   **Type / Scope**: React Client Component.
*   **Proposed Changes**:
    *   Importar `usePermissions` desde `@/context/PermissionsContext` y calcular `const canEditFiliacion = can('pacientes', 'editar')`.
    *   Agregar `email?: string | null` a `ModalHistoriaClinicaProps['paciente']`.
    *   Al hidratar `PacienteData` (`L261–273`), agregar `email: data.paciente?.email || paciente?.email || ''`.
    *   En `handleUpdatePaciente`: retornar temprano si `!canEditFiliacion`.
    *   En `triggerAutoSave`: incluir el spread de campos de `paciente` y la clave `paciente: newPaciente` **únicamente** si `canEditFiliacion === true`; agregar `canEditFiliacion` al array de dependencias del `useCallback`.
    *   Pasar `canEditFiliacion={canEditFiliacion}` a `<HeaderPacienteFijo />`.
*   **Rationale**: Restaura la visibilidad/persistencia de `email` y establece una única fuente de verdad RBAC para UI y autosave.

#### 4. `frontend/src/components/historia-clinica/HeaderPacienteFijo.tsx` (Modify)

*   **Type / Scope**: React Client Component.
*   **Proposed Changes**:
    *   Agregar prop opcional `canEditFiliacion?: boolean` (default `false`, fail-closed) a `HeaderPacienteFijoProps`.
    *   Botón en el ribbon superior: si `canEditFiliacion`, `"Editar Filiación"` con ícono `Edit3`; si no, `"Ver Filiación"` con ícono `Eye`.
    *   Dentro del modal:
        *   Título: `"Editar Datos Filiatorios y Cobertura"` vs. `"Datos Filiatorios y Cobertura"`.
        *   Banner/nota informativa cuando `!canEditFiliacion`: *"Modo solo lectura — requiere permiso 'Editar Datos Personales' (Ajustes > Roles)."*
        *   Todos los `<input>` (nombre, DNI, fecha nacimiento, teléfono, obra social, plan, n° afiliado, domicilio, email) reciben `readOnly={!canEditFiliacion}` y estilos neutros no-editables (`bg-[#f8fafc] text-[#526b7a] cursor-default`) cuando `!canEditFiliacion`, preservando selección y copiado.
        *   `<select>` de `Sexo` recibe `disabled={!canEditFiliacion}`.
        *   Botón del pie: `"Listo / Cerrar"` vs. `"Cerrar"`.
*   **Rationale**: Cumple la política de solo lectura copiable sin perder acceso visual a `email`, teléfono, DNI o credencial.

#### 5. `backend/tests/test_filiacion_email_rbac.py` (Create)

*   **Type / Scope**: Pytest Unit Test Suite.
*   **Proposed Changes**:
    *   Test: usuario **sin** `pacientes:editar` enviando solo campos de `paciente` (`email`/`obra_social`) → lanza `PermissionError` y no ejecuta `UPDATE` en `pacientes`.
    *   Test: usuario **sin** `pacientes:editar` enviando `alergias` + `email` → guarda `alergias` en `historias_clinicas_oftalmo`, descarta `paciente_fields`, no llama a `pacientes.update` y retorna `paciente_actualizado: False`.
    *   Test: usuario **con** `pacientes:editar` enviando `email` + `fecha_nacimiento: ""` → normaliza `fecha_nacimiento` (lo omite del `UPDATE`), actualiza `email` en `pacientes` y retorna `paciente_actualizado: True`.
    *   Test: request solo con campos clínicos (`alergias`/`ocupacion`) → **no** invoca `verificar_permiso_usuario` (Lazy RBAC).
*   **Rationale**: Cubre las reglas de seguridad, integridad de fecha y Lazy RBAC sin depender de Supabase en CI.

### Verification Plan

*   **Unit Tests (Backend):** `pytest backend/tests/test_filiacion_email_rbac.py backend/tests/test_hce_grace_and_geclisa.py -v`
*   **Typecheck & Build (Frontend):** `Push-Location frontend; npx tsc --noEmit; npm run build; Pop-Location`
*   **Verificación manual:**
    *   Con `Médico Especialista`: ver `"Ver Filiación"`, confirmar que `email` se muestra completo, se puede seleccionar/copiar pero no editar, y que modificar `ocupacion`/antecedentes guarda normalmente.
    *   Con `Recepción / Administrativo` o `Administrador General`: ver `"Editar Filiación"`, editar `email` en un paciente con `fecha_nacimiento` vacía, reabrir y confirmar que persistió.

--------------------------------------------------------------------------------

*Drafted with EGM*
