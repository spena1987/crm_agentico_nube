# Hidratación de `email` y Control RBAC (`pacientes:editar`) en Popup de Filiación de HCE

* **Author:** malko
* **Date:** 2026-12-26
* **Scope:** `frontend/src/components/historia-clinica/HeaderPacienteFijo.tsx`, `frontend/src/components/ModalHistoriaClinica.tsx`, `backend/app/main.py`, `backend/app/services/historia_oftalmo_service.py`, migración SQL de `rol_permisos`.

## Overview

El popup **Editar Datos Filiatorios y Cobertura** dentro de la Historia Clínica Electrónica (`HeaderPacienteFijo.tsx`) presenta dos brechas concretas:

1. **Pérdida silenciosa de `email` en hidratación y autosave:** El backend ya devuelve `pacientes.*` (incluyendo `email`), el input `EMAIL` ya existe en `HeaderPacienteFijo.tsx:369-377`, y `save_antecedentes` (`historia_oftalmo_service.py:493`) ya soporta actualizarlo. Sin embargo, `ModalHistoriaClinica.tsx:261-273` omite `email` al construir `PacienteData` (y `ModalHistoriaClinicaProps['paciente']` en `L86-102` tampoco lo tipa), por lo que siempre abre vacío.
2. **Ausencia de control RBAC en filiación de HCE:** Cualquier rol puede editar filiación y cobertura desde la UI y vía `PUT /api/oftalmo/{paciente_id}/antecedentes` (y su alias `/api/oftalmo/historia/{paciente_id}/antecedentes`), que no verifica usuario ni permisos. En paralelo, el permiso `pacientes:editar` ya existe en `frontend/src/config/modules.ts:157`, se gestiona en `Ajustes > Roles` y ya controla `/pacientes` (`pacientes/page.tsx:1183`).

La propuesta corrige la hidratación/persistencia de `email` y reutiliza `pacientes:editar` de punta a punta (BD + Backend + Frontend), convirtiendo el popup en **modo solo lectura copiable** para roles sin permiso sin afectar la edición de antecedentes clínicos (`historias_clinicas_oftalmo`).

## Analysis

### Hallazgos verificados en el código

* **Sin fallback destructivo en escritura:** `triggerAutoSave` (`ModalHistoriaClinica.tsx:354-448`) solo escribe contra `PUT /api/oftalmo/{paciente.id}/antecedentes`. El fallback directo a Supabase existe únicamente en lectura (`cargarHistoriaCompleta:220-258`), donde `select('*')` ya incluye `email`.
* **Tipo TypeScript faltante:** `ModalHistoriaClinicaProps['paciente']` (`ModalHistoriaClinica.tsx:86-102`) debe incluir `email?: string | null`.
* **Bug latente de `fecha_nacimiento: ""`:** `ModalHistoriaClinica.tsx:268` hidrata `fecha_nacimiento` como `""` cuando es nula. `save_antecedentes` (`historia_oftalmo_service.py:493-506`) envía todo campo no-`None` a `pacientes`, lo que en una columna `DATE` puede hacer fallar silenciosamente todo el `UPDATE` (incluido `email`). Normalizar `fecha_nacimiento == ""` a `None` elimina este riesgo.
* **Bypass por fallback al dict raíz en `save_antecedentes`:** `paciente_src = data.get("paciente") if isinstance(data.get("paciente"), dict) else data` (`L474`). En frontend, si `!canEditFiliacion`, deben omitirse **ambos** (spread raíz y clave `paciente`), agregando `canEditFiliacion` a las dependencias del `useCallback` de `triggerAutoSave`. En backend, el chequeo RBAC debe envolver todo `paciente_fields`.
* **Helper RBAC existente en backend:** `backend/app/auth.py:237` ya expone `verificar_permiso_usuario(user_payload, modulo_codigo, accion_codigo)` (fail-closed) y `AuthSecurityMiddleware` (`auth.py:672`) exige JWT en `/api/*`.

### Contradicciones inventivas e Ideal Final Result (IFR)

| Contradicción | Tensión técnica | Resolución propuesta |
| :--- | :--- | :--- |
| **Seguridad RBAC vs. autosave clínico sin fricción** | `PUT /antecedentes` mezcla antecedentes clínicos (`historias_clinicas_oftalmo`) y filiación (`pacientes`). Devolver `403` ante cualquier campo de paciente rompería el autoguardado clínico si un cliente viejo reenvía `paciente`. | Autorización separada por dominio: si `paciente_fields` no está vacío y falta `pacientes:editar`, descartar `paciente_fields`, registrar warning de auditoría, guardar `hc_update` normalmente y retornar `paciente_actualizado: False`. |
| **Bloqueo de edición vs. utilidad operativa** | Usar `disabled` en los inputs impide seleccionar y copiar `email`, `DNI`, `teléfono` o `nro_afiliado`. | Usar `readOnly` en `<input>` (mantiene selección/copiado) y `<select disabled>` o `<input readOnly>` para `Sexo`. |
| **RBAC en backend vs. latencia de autosave** | `triggerAutoSave` se dispara en cada cambio clínico; consultar `rol_permisos` en cada autosave agrega 2 queries a Supabase. | **Lazy RBAC:** llamar `verificar_permiso_usuario` únicamente cuando `paciente_fields` no está vacío. |

**Ideal Final Result (IFR):** Todo usuario con acceso a la HCE ve y copia la ficha filiatoria completa (incluido `email`) dentro del popup; los roles con `pacientes:editar` editan con guardado fiable; los roles sin permiso no envían cambios de `paciente` desde UI y el backend descarta cualquier intento fail-closed sin penalizar el guardado clínico.

## Goals vs. Non-Goals

* **In-Scope Goals:**
  * Hidratar y persistir `email` del paciente dentro del popup de filiación de `HeaderPacienteFijo` (no en el ribbon superior).
  * Reutilizar `pacientes:editar` (configurable en `Ajustes > Roles`).
  * Migración SQL idempotente: revocar `pacientes:editar` a `Médico Especialista` (`a0000000-0000-0000-0000-000000000002`) y habilitarlo para `Recepción / Administrativo` (`a0000000-0000-0000-0000-000000000003`) y `Administrador General` (`a0000000-0000-0000-0000-000000000001`).
  * Modo solo lectura copiable en `HeaderPacienteFijo` cuando `!canEditFiliacion` (botón `"Ver Filiación"` con ícono ojo, título `"Datos Filiatorios y Cobertura"`, nota informativa, botón `"Cerrar"`).
  * Guardas en `ModalHistoriaClinica.tsx` (`handleUpdatePaciente` y `triggerAutoSave`) + verificación fail-closed lazy en `PUT /api/oftalmo/{paciente_id}/antecedentes` y su alias `/historia/{paciente_id}/antecedentes`.
  * Normalizar `fecha_nacimiento == ""` a `None` en `save_antecedentes`.
* **Out-of-Scope Non-Goals:**
  * No modificar `ModalEditarPaciente.tsx` ni `/pacientes/page.tsx` (ya chequea `can('pacientes', 'editar')`).
  * No mostrar `email` en el ribbon superior de `HeaderPacienteFijo`.
  * No crear un permiso nuevo distinto de `pacientes:editar` ni separar `PUT /antecedentes` en dos endpoints.
  * No sincronizar cambios de filiación hacia Geclisa escritorio.

## Alternatives Weighed

* **Crear permiso nuevo `historias-clinicas:editar_filiacion`:** Descartada por el autor; aumenta toggles en `Ajustes > Roles` cuando `pacientes:editar` ya cubre el mismo dominio.
* **Usar `usePermissions()` dentro de `HeaderPacienteFijo`:** Descartada; calcular `canEditFiliacion` una sola vez en `ModalHistoriaClinica` y pasarlo como prop garantiza fuente única de verdad entre UI y guardas de autosave.
* **Devolver `403` a toda la request de `PUT /antecedentes` si falta permiso:** Descartada; puede romper el autosave clínico si convive un bundle cacheado durante un deploy.
* **Usar `disabled` en todos los inputs del modo solo lectura:** Descartada; bloquea selección y copiado de email/DNI/teléfono.

## Key Decisions & Staging for Next Steps

* **Efecto unificado en `/pacientes` (confirmado):** Al revocar `pacientes:editar` de `Médico Especialista`, tampoco podrá editar datos personales en `/pacientes` (`pacientes/page.tsx:1183`).
* **Normalización de `fecha_nacimiento: ""` → `None` (confirmado):** Evita fallos silenciosos al actualizar `email` y otros campos en la tabla `pacientes`.
* **Modo solo lectura copiable + Lazy RBAC (confirmado):** Inputs `readOnly` (copiables) en UI para usuarios sin `pacientes:editar` y chequeo `verificar_permiso_usuario` en backend únicamente cuando lleguen `paciente_fields`.
* **Próximos pasos:** Migración SQL idempotente (verificando convención `permitido = false` en `rol_permisos`), `main.py` + `historia_oftalmo_service.py`, `ModalHistoriaClinica.tsx` + `HeaderPacienteFijo.tsx`, tests unitarios y verificación de build/typecheck.
