# Encuestas Quirúrgicas Automatizadas (D+1 Quirófano y D+30 Resultados)

*   **Author:** malko
*   **Status:** Proposed
*   **Date:** 2026-11-28

--------------------------------------------------------------------------------

## Overview

Ampliación del módulo de encuestas de satisfacción vía WhatsApp Cloud (**Línea 2**, número de estudios oftalmológicos) + SurveyMonkey para incorporar dos flujos quirúrgicos alimentados exclusivamente desde `public.turnos_quirofano` (`estado = 'operado'`), manteniendo el servicio `CIRUGIA (125)` del sistema externo **Geclisa** permanentemente excluido:

1.  **Encuesta D+1 Quirófano:** evalúa la atención recibida durante la jornada quirúrgica (recepción, equipo, instalaciones), con tolerancia de recuperación hasta **D+3** para turnos cerrados con demora o cirugías de sábado procesadas el lunes. Reutiliza la plantilla genérica aprobada `encuesta_satisfaccion_consulta_v1` y su propia URL de SurveyMonkey.
2.  **Encuesta D+30 Resultados Quirúrgicos:** evalúa resultados visuales y evolución postoperatoria a los **30 días** de la última cirugía operada dentro de un mismo expediente quirúrgico (`asesoria_id`). Utiliza su propia URL de SurveyMonkey y una nueva plantilla Meta `UTILITY` personalizada con `nombre_pila`, `practica`, `cirujano` y `fecha_cirugia`.

Ambos flujos comparten el control dinámico de cupo móvil de 24 horas en Línea 2 (protegiendo el colchón `reserva_diaria_estudios` de `estudios_oftalmo` dentro de `max_envios_dia`), la pausa automática por `quality_rating` o anomalías de frecuencia (`131049`, tope de Meta por usuario), el registro de bajas unificado (`encuestas_opt_out`) y el puente público sin PII (`/e/[token]`).

## The Problem

La tabla `encuestas_mapeo_geclisa` y el recolector actual extraen turnos únicamente desde la agenda de Geclisa. En cirugía, Geclisa no refleja qué pacientes ingresaron efectivamente a quirófano y completaron la intervención, ni vincula cirugías bilaterales escalonadas bajo un mismo expediente quirúrgico (`asesoria_id`), ni permite distinguir prácticas mayores (facoemulsificación, refractiva, vitrectomía) de procedimientos repetitivos (inyecciones intravítreas) o casos con complicaciones clínicas.

Adicionalmente:

1.  **Incompatibilidad de tipos:** `encuestas_envios_turnos.turno_id` es `BIGINT` y `servicio_id` es `INTEGER NOT NULL`, mientras que `public.turnos_quirofano.id` es `UUID` y no posee `servicio_id` entero de Geclisa.
2.  **Semántica de fecha de envío vs fecha clínica:** hoy `encuestas_envios` usa `UNIQUE (fecha_atencion, telefono_e164)` asumiendo envíos D+1, pero al coexistir D+1 (`hoy - 1..3`) y D+30 (`hoy - 30..45`), `fecha_atencion` ya no coincide con el día de despacho.
3.  **Contradicción temporal de plantilla:** la plantilla actual dice *"Gracias por haberte atendido ayer en nuestra clínica"*, lo que impide usarla para una encuesta a 30 días o mezclar ambos mensajes en una sola burbuja el mismo día.
4.  **Bilateralidad escalonada:** cuando un paciente se opera ambos ojos en fechas distintas bajo el mismo expediente, disparar la encuesta de resultados a los 30 días del primer ojo mientras el segundo está recién operado o pendiente genera preguntas desfasadas o duplicadas.

## Goals

*   Extraer los dos flujos quirúrgicos exclusivamente desde `public.turnos_quirofano` (`estado = 'operado'`), bloqueando permanentemente `CIRUGIA (125)` en `encuestas_mapeo_geclisa`.
*   Enviar la encuesta **D+1 Quirófano** con ventana de recuperación **D+1 a D+3** para absorber retrasos de cierre y fines de semana, usando la plantilla genérica actual y la URL específica de D+1 Quirófano.
*   Enviar la encuesta **D+30 Resultados Quirúrgicos** a los 30 días de la última cirugía operada del expediente (`asesoria_id`), con ventana de rescate hasta D+45 si un segundo ojo programado se cancela (y hasta D+48 si fue diferida por colisión con D+1).
*   Permitir configurar de forma independiente los toggles **D+1** y **D+30** de manera unificada por `codigo` de práctica en los Nomencladores de Ajustes del CRM, más un tilde manual de exclusión puntual por turno en quirófano.
*   Utilizar una nueva plantilla Meta `UTILITY` para D+30 con las variables sanitizadas `nombre_pila`, `practica`, `cirujano` y `fecha_cirugia` (`DD/MM/YYYY`), manteniendo apellido y DNI fuera del mensaje de WhatsApp.
*   Desacoplar `fecha_envio_programada` (`hoy`) de `fecha_atencion` para garantizar máximo 1 mensaje por día y teléfono, difiriendo la encuesta D+30 a `D+31` cuando coincida con un envío D+1.
*   Aplicar el `opt-out` unificado (`encuestas_opt_out`) para suprimir también futuras encuestas D+30.

## Non-Goals

*   Ingestar respuestas clínicas o puntajes desde SurveyMonkey hacia la Historia Clínica Electrónica (**HCE**) del CRM.
*   Habilitar una tercera línea de WhatsApp Cloud (ambos flujos operan sobre Línea 2 con su reserva diaria de `estudios_oftalmo`).
*   Enviar encuestas sobre turnos en estado `programado`, `en_espera` o `cancelado`.
*   Modificar los contratos existentes de Geclisa para Consultas, Estudios y Asesoramiento.

## Open Questions

*   **Question 1**: Copy definitivo aprobado por Meta para `encuesta_resultados_cirugia_30d_v1` en categoría `UTILITY` (sujeto a revisión de Meta al momento de crear la plantilla).

## Critical User Journeys (CUJs)

### CUJ 1: Cirugía bilateral en una misma jornada (D+1 Quirófano)

*   **Given**: Un paciente es operado de ambos ojos en una única fila de `turnos_quirofano` (`ojo = 'AO'`, `estado = 'operado'`, práctica con D+1 habilitado en Nomencladores, sin exclusión manual ni opt-out).
*   **When**: El cron diario corre entre `D+1` y `D+3` dentro de la ventana horaria ART (Argentina Time, UTC-3: 10:30–20:00).
*   **Then**: El sistema genera 1 envío con la plantilla genérica hacia la URL de SurveyMonkey D+1 Quirófano, inyectando `turno_id` (con el UUID `turno_quirofano_id`), `cirujano`, `practica`, `ojo`, `quirofano`, `fecha_cirugia` y `sede`, y registra `(turno_quirofano_id, 'quirofano_d1')` para no repetirlo en días siguientes de la ventana D+1..D+3.

### CUJ 2: Cirugía bilateral escalonada en días distintos (D+30 Resultados)

*   **Given**: Un paciente tiene dos turnos bajo el mismo `asesoria_id`: Ojo 1 operado el día 1 y Ojo 2 programado/operado el día 14 (práctica con D+30 habilitado, sin exclusión manual).
*   **When**: Se cumplen 30 días desde el Ojo 1 (mientras el Ojo 2 está `programado` o ya fue `operado` el día 14).
*   **Then**: El sistema omite disparar D+30 sobre el Ojo 1 y espera a que se cumplan 30 días desde el Ojo 2 (`MAX(fecha_cirugia)` del `asesoria_id`), enviando la plantilla Meta D+30 con `nombre_pila`, `practica`, `cirujano` y `fecha_cirugia` hacia la URL de SurveyMonkey D+30 Resultados.

### CUJ 3A: Exclusión clínica manual u opt-out sobre D+30

*   **Given**: Un paciente cumple 30 días desde su cirugía, pero tiene marcado `excluir_encuesta = true` en `turnos_quirofano` o su teléfono figura en `encuestas_opt_out`.
*   **When**: El recolector D+30 evalúa los candidatos del día.
*   **Then**: El turno se excluye de forma definitiva y no se genera ningún envío.

### CUJ 3B: Coincidencia en el mismo día de D+30 con D+1

*   **Given**: Un paciente cumple 30 días desde su cirugía hoy, pero en la misma jornada (`fecha_envio_programada = hoy`) ya tiene generado o pendiente un envío D+1 (consulta/estudio de Geclisa o cirugía D+1).
*   **When**: El recolector D+30 evalúa los candidatos después de consolidar `Cola D+1`.
*   **Then**: La encuesta D+30 se difiere automáticamente a `D+31` (dentro de la ventana `D+30..D+48`), garantizando 1 solo WhatsApp hoy; si el paciente solicita baja (`opt-out`) en el mensaje de hoy, mañana tampoco recibirá la encuesta D+30.

## Technical Plan (Architecture)

### 1. Arquitectura de Flujo y Recolectores Desacoplados

El scheduler `cron_encuestas_satisfaccion` (lunes a sábado, 10:30–20:00 ART) ejecuta en orden estricto primero la recolección/consolidación de **D+1** (Geclisa y Quirófano D+1) y luego **Quirófano D+30** para evitar carreras de lectura en el diferimiento:

```text
  [1. Geclisa D+1]        [2. turnos_quirofano D+1..D+3]    [3. turnos_quirofano D+30..D+45/48]
  (Consultas, Estudios,   (estado='operado', sin exclusión,  (MAX(fecha_cirugia) por asesoria_id,
   Asesoramiento;          practica en codigo_config.d1)      sin turno futuro en mismo expediente,
   125 CIRUGIA bloqueado)                                     practica en codigo_config.d30)
         |                              |                                   |
         +--------------+---------------+                                   |
                        v                                                   v
       Cola D+1 (tipo_plantilla='generica')                Cola D+30 (tipo_plantilla='quirofano_d30')
                        |                                                   |
                        +---> ¿Mismo telefono_e164 en hoy? --- SI ---------> Diferir a D+31 (hasta D+48)
                                              |
                                              NO
                                              v
                        [encuestas_envios (UNIQUE fecha_envio_programada, tel)]
                                              |
                                              v
                  [Fase 2: WhatsApp Línea 2 (prioridad D+1 sobre D+30, cupo 24h, quality_rating)]
                       |-- tipo='generica'      -> encuesta_satisfaccion_consulta_v1 (0 vars body)
                       |-- tipo='quirofano_d30' -> encuesta_resultados_cirugia_30d_v1 (4 vars body)
                                              |
                                              v
                             [/e/[token] -> SurveyMonkey por flujo/unidad]
```

### 2. Evolución del Modelo de Datos (Supabase PostgreSQL)

1.  **`public.turnos_quirofano` (exclusión clínica puntual):**
    *   Agregar columnas `excluir_encuesta BOOLEAN NOT NULL DEFAULT false` y `excluir_encuesta_motivo TEXT NULL`.
2.  **`public.encuestas_practicas_codigo_config` (nueva tabla maestra mínima por código):**
    *   `practica_codigo TEXT PRIMARY KEY`, `habilitar_d1 BOOLEAN NOT NULL DEFAULT false`, `habilitar_d30 BOOLEAN NOT NULL DEFAULT false`, `updated_at TIMESTAMPTZ NOT NULL DEFAULT now()`.
    *   Se vincula por `practica_codigo = nomenclador_practicas.codigo` sin duplicar nombres de práctica (los textos legibles se resuelven desde `nomenclador_practicas` / `turnos_quirofano`).
3.  **`public.encuestas_lotes_diarios` (exclusivo de Geclisa D+1):**
    *   Se mantiene sin cambios exclusivos para el lote diario de Geclisa (`adquirir_lote_encuestas_diario`), evitando bloqueos de lote que impidan recuperar cierres vespertinos en las ventanas deslizantes de quirófano.
    *   La idempotencia de ambos flujos quirúrgicos descansa en consultas `NOT EXISTS` contra los índices únicos parciales de `encuestas_envios_turnos`.
4.  **`public.encuestas_envios` (desacople de fecha de despacho y plantilla dinámica):**
    *   Agregar `fecha_envio_programada DATE NOT NULL DEFAULT CURRENT_DATE`, `tipo_plantilla TEXT NOT NULL DEFAULT 'generica'` (`'generica' | 'quirofano_d30'`) y `template_params JSONB NULL` (`["Nombre", "Practica", "Cirujano", "DD/MM/YYYY"]`).
    *   Migrar la restricción única de `UNIQUE (fecha_atencion, telefono_e164)` a **`UNIQUE (fecha_envio_programada, telefono_e164)`**, preservando `fecha_atencion` como fecha clínica de referencia.
5.  **`public.encuestas_envios_turnos` (soporte híbrido `BIGINT` Geclisa + `UUID` Quirófano):**
    *   Agregar `origen TEXT NOT NULL DEFAULT 'geclisa'` (`'geclisa' | 'quirofano'`), `flujo_tipo TEXT NOT NULL DEFAULT 'post_atencion'` (`'post_atencion' | 'quirofano_d1' | 'quirofano_d30'`), `turno_quirofano_id UUID NULL REFERENCES public.turnos_quirofano(id)`, `metadata_quirurgica JSONB NULL` (`ojo`, `quirofano`, `practica_codigo`, `asesoria_id`, `fecha_cirugia`).
    *   Cambiar `turno_id` a `BIGINT NULL` y **`servicio_id` a `INTEGER NULL`** (usando `ALTER TABLE ... ALTER COLUMN servicio_id DROP NOT NULL`).
    *   Eliminar las restricciones `UNIQUE` legadas mediante `ALTER TABLE ... DROP CONSTRAINT IF EXISTS encuestas_envios_turnos_turno_id_key`, añadir `CHECK ((origen = 'geclisa' AND turno_id IS NOT NULL AND turno_quirofano_id IS NULL) OR (origen = 'quirofano' AND turno_quirofano_id IS NOT NULL AND turno_id IS NULL))` y crear:
        *   Índice único parcial `UNIQUE (turno_id) WHERE turno_id IS NOT NULL`.
        *   Índice único parcial `UNIQUE (turno_quirofano_id, flujo_tipo) WHERE turno_quirofano_id IS NOT NULL`.
        *   Índice parcial `(metadata_quirurgica->>'asesoria_id') WHERE flujo_tipo = 'quirofano_d30'` para verificar rápidamente expedientes ya encuestados.
6.  **RPCs actualizadas:**
    *   `crear_envio_encuesta_con_turnos` recibe `p_fecha_envio_programada`, `p_tipo_plantilla`, `p_template_params` y guarda `servicio_id` nullable (`NULLIF(..., '')::INTEGER`), `turno_quirofano_id`, `flujo_tipo` y `metadata_quirurgica`. Si ya existe un envío en `(p_fecha_envio_programada, p_telefono_e164)` con distinto `tipo_plantilla`, rechaza fusionar (`RAISE EXCEPTION` o retorno `NULL`) para no mezclar turnos `quirofano_d30` en envíos `generica`.
    *   `registrar_clic_encuesta_turno(p_token TEXT, p_item_id BIGINT DEFAULT NULL, p_turno_id BIGINT DEFAULT NULL)` opera por `encuestas_envios_turnos.id` (`p_item_id`), manteniendo fallback temporal por `p_turno_id` durante el rollout.

### 3. Reglas de Negocio Quirúrgicas y Resolución de Expedientes

*   **Bloqueo permanente de Geclisa `CIRUGIA (125)`:** `generar_lote_encuestas_para_fecha` omite siempre `servicio_id == 125` en el recolector de Geclisa.
*   **Resolución de teléfono, sede y práctica en `turnos_quirofano`:**
    *   Teléfono: consulta `public.pacientes` (`nombre`, `telefono`, `telefono_fijo`) por `paciente_id` y aplica en Python `normalizar_telefono_argentina_movil(raw_phone=pac.get("telefono_fijo") or pac.get("telefono"), celular_preferido=pac.get("telefono"))`.
    *   Sede / Quirófano: consulta `public.quirofanos` (`nombre`) por `quirofano_id`, usando `quirofanos.nombre` como valor de `quirofano` y `sede` por compatibilidad con el esquema de parámetros de SurveyMonkey.
    *   Práctica: coincidencia por `practica_codigo` contra `encuestas_practicas_codigo_config`. Turnos con `practica_codigo IS NULL` o código no habilitado para el flujo correspondiente se omiten (`fail-closed`).
*   **Ventana D+1 Quirófano (`D+1` a `D+3`) y colisiones dentro de `Cola D+1`:**
    *   Consulta turnos con `estado = 'operado'`, `excluir_encuesta = false`, `fecha_cirugia BETWEEN hoy - 3 AND hoy - 1`, que no tengan `(turno_quirofano_id, 'quirofano_d1')` en `encuestas_envios_turnos`.
    *   Si un mismo teléfono tiene el mismo día turnos válidos de Geclisa D+1 y Quirófano D+1 (o más de una cirugía D+1), todos se agrupan en el mismo envío `tipo_plantilla = 'generica'` para `fecha_envio_programada = hoy`, y `/e/[token]` resuelve por cada tarjeta la URL de SurveyMonkey correspondiente a su `flujo_tipo` / `unidad_negocio`.
*   **Ventana D+30 Resultados Quirúrgicos (`D+30` a `D+45`, extensión `D+48` por diferimiento):**
    *   Consulta turnos `operado` con `fecha_cirugia BETWEEN hoy - 48 AND hoy - 30` y `excluir_encuesta = false`:
        1.  **Si `asesoria_id IS NOT NULL`:** verifica que el turno sea el último `operado` del expediente (`fecha_cirugia = MAX(fecha_cirugia)` entre operados del mismo `asesoria_id`), que no exista otro turno en ese expediente con `estado IN ('programado', 'en_espera')` y `fecha_cirugia >= hoy`, y que no exista ya un envío `quirofano_d30` previo para ese `asesoria_id`.
        2.  **Si `asesoria_id IS NULL` (carga manual):** evalúa elegibilidad individualmente por `turno_quirofano_id` (sin agrupar expediente), verificando que no exista envío `(turno_quirofano_id, 'quirofano_d30')`.
        3.  **Ventana efectiva:** los días `D+31..D+45` actúan como rescate ante cancelaciones tardías de un segundo ojo; el tramo `D+46..D+48` aplica únicamente si el turno aún no fue enviado por haber sido diferido en días previos por colisión con `Cola D+1`.
        4.  **Opt-out y diferimiento:** verifica `encuestas_opt_out`; si el teléfono ya posee un envío en `encuestas_envios` con `fecha_envio_programada = hoy`, difiere el candidato para la siguiente corrida diaria. Si un mismo teléfono tuviera dos `asesoria_id` elegibles a D+30 el mismo día, se agrupan en un único envío `quirofano_d30` (usando los datos del más reciente en las variables del mensaje y listando ambas tarjetas en `/e/[token]`).

### 4. Plantilla Meta D+30, Cuota Línea 2, Puente `/e/[token]` y SurveyMonkey

*   **Nueva plantilla Meta (`UTILITY`, `es_AR`) `encuesta_resultados_cirugia_30d_v1` (provisional hasta aprobación de Meta):**
    *   **Cuerpo (4 variables):** *"Hola {{1}}. A 30 días de tu {{2}} realizada por {{3}} el {{4}}, nos gustaría conocer cómo te sentís con los resultados de tu cirugía."*
        *   `{{1}}`: primer nombre (`nombre_pila` extraído de `pacientes.nombre`, fallback `"paciente"`).
        *   `{{2}}`: `practica_nombre` legible sanitizado (normalizado de mayúsculas a formato oración/título, sin saltos de línea ni espacios múltiples para evitar error `132018`, truncado en límite de palabra a máximo 60 caracteres).
        *   `{{3}}`: `cirujano_nombre` (sanitizado).
        *   `{{4}}`: `fecha_cirugia` en formato `DD/MM/YYYY`.
    *   **Botón 0 (`URL`):** `<FRONTEND_URL>/e/{{1}}` (*Responder encuesta*, donde `{{1}}` del botón URL corresponde al `token` del envío, independiente del `{{1}}` del `BODY`).
    *   **Botón 1 (`QUICK_REPLY`):** `No recibir encuestas` (payload `encuesta_opt_out`).
    *   **Contingencia Meta:** si Meta reclasifica la plantilla a `MARKETING`, el envío sigue funcionando monitoreando la tasa de rechazos `131049` y `quality_rating` (pausa automática si supera el umbral configurado), sin bloquear Línea 2.
*   **Prioridad de cuota en Línea 2 (Fase 2):** `claim_encuestas_envios_pendientes` ordena por `(CASE WHEN tipo_plantilla = 'generica' THEN 0 ELSE 1 END), fecha_envio_programada ASC, created_at ASC` para priorizar envíos D+1 (ventana corta) frente a D+30 (ventana amplia) cuando se acerque `max_envios_dia`.
*   **Configuración y SurveyMonkey:** `encuestas_config` incorpora `surveymonkey_url_quirofano_d1`, `surveymonkey_url_quirofano_d30`, `template_name_quirofano_d30` y `template_language_quirofano_d30`, y depreca/migra `surveymonkey_url_cirugias` (migrando su valor a `surveymonkey_url_quirofano_d1` si estuviera poblado y eliminando el campo legado). `build_surveymonkey_url` toma `turno_id = turno.get("turno_id") or turno.get("turno_quirofano_id")` e inyecta en flujos quirúrgicos `turno_id`, `cirujano`, `practica`, `ojo`, `quirofano`, `fecha_cirugia` y `sede`.

## Alternatives Considered

### Alternative A: Mantener `CIRUGIA (125)` desde la agenda de Geclisa
*   **Pros**: No requiere modificar `encuestas_envios_turnos` ni consultar `public.turnos_quirofano`.
*   **Cons**: Geclisa no registra qué cirugías fueron efectivamente operadas en quirófano, no vincula expedientes quirúrgicos (`asesoria_id`) para controlar bilateralidad escalonada ni permite exclusiones clínicas desde la ficha quirúrgica.
*   **Reason for Rejection**: Rejected by author: `public.turnos_quirofano` es la única fuente de verdad de las cirugías realmente ingresadas y operadas.

### Alternative B: Enviar 2 WhatsApps en el mismo día o crear una 3ra plantilla mixta cuando coinciden D+1 y D+30
*   **Pros**: Permite despachar inmediatamente la encuesta D+30 aunque el paciente haya tenido una consulta el día anterior.
*   **Cons**: Enviar dos mensajes el mismo día aumenta la fatiga y los reclamos/bloqueos en Meta (`131049`), y crear una tercera plantilla neutra añade mantenimiento y riesgo de reclasificación a `MARKETING`.
*   **Reason for Rejection**: Rejected by author: diferir la encuesta D+30 a `D+31` mantiene la regla estricta de máximo 1 WhatsApp diario por paciente usando `UNIQUE (fecha_envio_programada, telefono_e164)`.

### Alternative C: Guardar los toggles D+1 y D+30 por fila de `nomenclador_practicas` en lugar de tabla maestra por `codigo`
*   **Pros**: No requiere crear `public.encuestas_practicas_codigo_config`.
*   **Cons**: Un mismo código de práctica (ej. `34031`) se repite en múltiples nomencladores de obras sociales; configurarlo por fila obliga al operador a repetir el cambio decenas de veces y genera desincronizaciones.
*   **Reason for Rejection**: Rejected by author: la configuración unificada por código de práctica garantiza consistencia entre todas las obras sociales.

### Alternative D: Reutilizar la columna `turno_id` como `TEXT` para guardar indistintamente `BIGINT` de Geclisa y `UUID` de Quirófano
*   **Pros**: Evita agregar la columna `turno_quirofano_id UUID`.
*   **Cons**: Pierde la integridad referencial (`FOREIGN KEY`) con `public.turnos_quirofano(id)`, rompe índices y contratos existentes de Geclisa y mezcla dos espacios de identificadores en una misma columna.
*   **Reason for Rejection**: Se optó por columnas tipadas separadas (`turno_id BIGINT NULL` y `turno_quirofano_id UUID NULL REFERENCES turnos_quirofano(id)`) con restricción `CHECK` e índices únicos parciales.

### Alternative E: Usar una única URL de SurveyMonkey (`surveymonkey_url_cirugias`) para D+1 y D+30
*   **Pros**: Menos campos de configuración en `/encuestas`.
*   **Cons**: D+1 evalúa atención en quirófano y D+30 evalúa resultados quirúrgicos con cuestionarios y variables distintas.
*   **Reason for Rejection**: Se separan `surveymonkey_url_quirofano_d1` y `surveymonkey_url_quirofano_d30` para mantener encuestas e indicadores independientes, retirando el campo legado `surveymonkey_url_cirugias`.

--------------------------------------------------------------------------------

## Non-Functional Requirements

*   **Seguridad y Privacidad (Ley 25.326):** La plantilla Meta D+30 expone únicamente `nombre_pila`, práctica, cirujano y fecha (sin apellido, DNI ni teléfono); la mitigación de casos sensibles recae en la omisión de identificadores completos y en el tilde clínico `excluir_encuesta`. El puente `/e/[token]` mantiene las cabeceras `X-Robots-Tag: noindex, nofollow`, `Referrer-Policy: no-referrer` y `Cache-Control: no-store, private`. Todas las tablas nuevas habilitan RLS restringido a `service_role`.
*   **Idempotencia y Tolerancia a Fallos:** Los índices únicos parciales `(turno_quirofano_id, flujo_tipo)` en BD y la verificación lógica por `asesoria_id` en aplicación aseguran que re-ejecutar el cron sobre las ventanas `D+1..D+3` y `D+30..D+45/48` nunca duplique envíos.
*   **Cuota y Salud de Línea 2:** Ambos flujos respetan el cálculo dinámico de cupo de 24 horas (`estudios_oftalmo` + `reserva_diaria_estudios` + `max_envios_dia`), priorizan D+1 sobre D+30 ante saturación y mantienen la pausa automática ante `quality_rating` `YELLOW`/`RED` o anomalía `131049`.

--------------------------------------------------------------------------------

## Detailed Implementation Plan

### Target Files to Create/Modify

#### 1. `supabase/migrations/20261129_encuestas_quirofano_d1_d30.sql` (Create)
*   **Type / Scope**: Migración SQL PostgreSQL / Supabase (evolución de esquema, tabla maestra de prácticas y RPCs atómicas).
*   **Proposed Changes**:
    1.  Agregar columnas `excluir_encuesta BOOLEAN NOT NULL DEFAULT false` y `excluir_encuesta_motivo TEXT NULL` a `public.turnos_quirofano`.
    2.  Crear tabla minimalista `public.encuestas_practicas_codigo_config` (`practica_codigo TEXT PRIMARY KEY`, `habilitar_d1 BOOLEAN NOT NULL DEFAULT false`, `habilitar_d30 BOOLEAN NOT NULL DEFAULT false`, `updated_at TIMESTAMPTZ NOT NULL DEFAULT now()`) con RLS restringido a `service_role`.
    3.  Mantener `public.encuestas_lotes_diarios` sin cambios (exclusiva para Geclisa D+1).
    4.  En `public.encuestas_envios`: agregar `fecha_envio_programada DATE NOT NULL DEFAULT CURRENT_DATE`, `tipo_plantilla TEXT NOT NULL DEFAULT 'generica'` (`CHECK (tipo_plantilla IN ('generica', 'quirofano_d30'))`) y `template_params JSONB NULL`; hacer `ALTER TABLE public.encuestas_envios DROP CONSTRAINT IF EXISTS uq_encuestas_envios_fecha_tel` y crear `CONSTRAINT uq_encuestas_envios_fecha_envio_tel UNIQUE (fecha_envio_programada, telefono_e164)`.
    5.  En `public.encuestas_envios_turnos`: agregar `origen TEXT NOT NULL DEFAULT 'geclisa'`, `flujo_tipo TEXT NOT NULL DEFAULT 'post_atencion'`, `turno_quirofano_id UUID NULL REFERENCES public.turnos_quirofano(id)`, `metadata_quirurgica JSONB NULL`; ejecutar `ALTER TABLE public.encuestas_envios_turnos ALTER COLUMN turno_id DROP NOT NULL, ALTER COLUMN servicio_id DROP NOT NULL`; ejecutar `ALTER TABLE public.encuestas_envios_turnos DROP CONSTRAINT IF EXISTS encuestas_envios_turnos_turno_id_key`; añadir `CHECK` excluyente entre `turno_id` y `turno_quirofano_id` según `origen`; crear índices únicos parciales sobre `(turno_id) WHERE turno_id IS NOT NULL` y `(turno_quirofano_id, flujo_tipo) WHERE turno_quirofano_id IS NOT NULL`, más índice parcial sobre `(metadata_quirurgica->>'asesoria_id') WHERE flujo_tipo = 'quirofano_d30'`.
    6.  Actualizar `public.configuracion_sistema` (`clave = 'encuestas_config'`): migrar `surveymonkey_url_cirugias` a `surveymonkey_url_quirofano_d1` si existiera valor no vacío, eliminar `surveymonkey_url_cirugias`, y agregar `surveymonkey_url_quirofano_d1`, `surveymonkey_url_quirofano_d30`, `template_name_quirofano_d30: "encuesta_resultados_cirugia_30d_v1"`, `template_language_quirofano_d30: "es_AR"`.
    7.  Actualizar las RPCs (con `SECURITY DEFINER` y permisos exclusivos a `service_role`):
        *   `crear_envio_encuesta_con_turnos(p_token, p_fecha_atencion, p_telefono_e164, p_expires_at, p_turnos, p_fecha_envio_programada, p_tipo_plantilla, p_template_params)` usando `NULLIF(v_item->>'servicio_id', '')::INTEGER` y evitando mezclar distinto `tipo_plantilla` en una misma fila.
        *   `claim_encuestas_envios_pendientes(p_limit)` priorizando `tipo_plantilla = 'generica'` antes que `'quirofano_d30'`.
        *   `registrar_clic_encuesta_turno(p_token TEXT, p_item_id BIGINT DEFAULT NULL, p_turno_id BIGINT DEFAULT NULL)` operando por `id` (`p_item_id`) con fallback temporal por `p_turno_id`.

#### 2. `backend/app/services/encuestas_satisfaccion_service.py` (Modify)
*   **Type / Scope**: Servicio FastAPI de dominio, cron y endpoints públicos/administrativos.
*   **Proposed Changes**:
    1.  Extender `DEFAULT_ENCUESTAS_CONFIG` y `EncuestasConfigPayload` con `surveymonkey_url_quirofano_d1`, `surveymonkey_url_quirofano_d30`, `template_name_quirofano_d30` y `template_language_quirofano_d30` (validando `http://`/`https://`), retirando `surveymonkey_url_cirugias`.
    2.  Bloquear explícitamente `servicio_id == 125` (`CIRUGIA`) dentro de `generar_lote_encuestas_para_fecha` (flujo Geclisa).
    3.  Implementar en Fase 1 (primero `Cola D+1`, luego `Cola D+30`) los recolectores sobre `public.turnos_quirofano` (`estado = 'operado'`, `excluir_encuesta = false`, consulta a `pacientes(nombre, telefono, telefono_fijo)` normalizada en Python con `normalizar_telefono_argentina_movil` y a `quirofanos(nombre)`):
        *   `recolectar_quirofano_d1(fecha_ref, dry_run)`: ventana `D+1..D+3`, filtrado por `encuestas_practicas_codigo_config.habilitar_d1`, `NOT EXISTS` sobre `(turno_quirofano_id, 'quirofano_d1')` y exclusión de `encuestas_opt_out`; agrupa por `(fecha_envio_programada = hoy, telefono_e164)` junto con Geclisa D+1.
        *   `recolectar_quirofano_d30(fecha_ref, dry_run)`: ventana `D+30..D+45` (extendida a `D+48` si hubo diferimiento previo), filtrado por `habilitar_d30`, resolución de `MAX(fecha_cirugia)` por `asesoria_id` sin futuros `programado`/`en_espera` (o por `turno_quirofano_id` si `asesoria_id IS NULL`), exclusión de `encuestas_opt_out`, y diferimiento automático a `D+31` si el teléfono ya existe en `encuestas_envios` con `fecha_envio_programada = hoy`.
        *   Agregar campo `alcance: Literal["todos", "geclisa", "quirofano_d1", "quirofano_d30"] = "todos"` en `EjecutarLotePayload` para simular o ejecutar por flujo.
    4.  Actualizar `despachar_cola_encuestas()` para seleccionar `cfg["template_name_quirofano_d30"]`, `cfg["template_language_quirofano_d30"]` y construir `components` sanitizados de 4 variables en `BODY` (`nombre_pila`, `practica` en formato oración/título truncada por palabra <= 60 chars sin saltos de línea, `cirujano`, `fecha_cirugia` `DD/MM/YYYY`) cuando `tipo_plantilla == 'quirofano_d30'`.
    5.  Actualizar `obtener_encuesta_publica` (`build_surveymonkey_url` con `turno_id = turno.get("turno_id") or turno.get("turno_quirofano_id")` y parámetros quirúrgicos) y `registrar_clic_encuesta_publica` (`ClickTurnoPayload` aceptando `item_id: Optional[int]` y `turno_id: Optional[int]` temporal).
    6.  Agregar endpoints administrativos:
        *   `GET /api/encuestas/practicas-codigo` (RBAC: `ajustes:ver` o `encuestas:ver`, retorna `{items: Record<codigo, {habilitar_d1, habilitar_d30}>}`) y `PUT /api/encuestas/practicas-codigo` (RBAC: `ajustes:editar` o `encuestas:editar`, payload `{practica_codigo, habilitar_d1, habilitar_d30}`).
        *   `POST /api/encuestas/quirofano/{turno_id}/exclusion` (RBAC: `programacion-quirurgica:editar` o `encuestas:editar`, payload `{excluir_encuesta: bool, motivo?: str}`).
        *   `POST /api/encuestas/plantilla-d30/crear` (RBAC: `encuestas:editar`, con `sample_values` y `variable_mappings` explícitos para Meta) y exponer `template_status_d30` dentro de `GET /api/encuestas/config`.

#### 3. `frontend/src/components/settings/NomencladorSettingsCard.tsx` y subcomponente dedicado (Modify / Create)
*   **Type / Scope**: Componente React de Ajustes -> Nomencladores.
*   **Proposed Changes**:
    1.  Extraer un subcomponente liviano (ej. `EncuestaPracticaToggles.tsx`) para no sobrecargar `NomencladorSettingsCard.tsx`.
    2.  Consumir `GET /api/encuestas/practicas-codigo` y mostrar dos toggles por código de práctica (`Encuesta D+1` y `Encuesta D+30`), persistiendo en `PUT /api/encuestas/practicas-codigo` de forma unificada para todas las filas con el mismo `codigo`.

#### 4. `frontend/src/components/quirofano/FichaTurnoModal.tsx` y subcomponente dedicado (Modify / Create)
*   **Type / Scope**: Componente React de ficha del turno quirúrgico.
*   **Proposed Changes**:
    1.  Extraer un subcomponente liviano (ej. `ExclusionEncuestaToggle.tsx`) dentro de la ficha quirúrgica, habilitado según permisos `programacion-quirurgica:editar` o `encuestas:editar`.
    2.  Permitir marcar/desmarcar `excluir_encuesta` con campo breve opcional `excluir_encuesta_motivo`, persistido vía `POST /api/encuestas/quirofano/{turno_id}/exclusion`.

#### 5. `frontend/src/app/encuestas/page.tsx` (Modify)
*   **Type / Scope**: Panel administrativo `/encuestas`.
*   **Proposed Changes**:
    1.  En pestaña **Configuración**: reemplazar `URL SurveyMonkey — Cirugías` por `URL SurveyMonkey — Quirófano D+1`, `URL SurveyMonkey — Quirófano D+30`, `Plantilla Meta D+30` y mostrar `template_status_d30` con el botón **Crear plantilla D+30 en Meta**.
    2.  En pestaña **Mapeos Geclisa**: mostrar `CIRUGIA (125)` bloqueado permanentemente con nota indicando que las cirugías se gestionan desde Quirófano + Nomencladores.
    3.  En pestaña **Envíos y Bajas**: agregar selector `alcance` (`todos`, `geclisa`, `quirofano_d1`, `quirofano_d30`) para `Simular dry_run` y mostrar columna `Flujo` y `Fecha envío`.

#### 6. `frontend/src/app/e/[token]/EncuestaPuenteClient.tsx` (Modify)
*   **Type / Scope**: Puente público móvil `/e/[token]`.
*   **Proposed Changes**:
    1.  Usar `item_id` (`encuestas_envios_turnos.id`) como `key`, matching de `ya_abierto` y payload `{item_id}` en `POST /api/encuestas-publico/{token}/click`.
    2.  Mostrar etiqueta visual diferenciada según `flujo_tipo` (*Atención en Quirófano* vs *Evolución post-cirugía 30 días*) y `ojo` traducido a texto natural cuando esté presente.

#### 7. `backend/tests/test_encuestas_satisfaccion.py` (Modify)
*   **Type / Scope**: Suite de pruebas unitarias e integración con `FakeSupabase`.
*   **Proposed Changes**:
    1.  Actualizar `test_endpoints_publicos_y_rbac` reemplazando `surveymonkey_url_cirugias` por `surveymonkey_url_quirofano_d1` / `surveymonkey_url_quirofano_d30` y validando `item_id` + compatibilidad temporal de `turno_id` en `/click`.
    2.  Probar bloqueo permanente de `CIRUGIA (125)` en Geclisa, `recolectar_quirofano_d1` (`D+1..D+3`), `recolectar_quirofano_d30` (bilateralidad por `asesoria_id`, `asesoria_id IS NULL`, rescate `D+45`/`D+48`, exclusión manual `excluir_encuesta`, filtro por `practica_codigo`, `opt-out` heredado, y diferimiento a `D+31` por `fecha_envio_programada`), RBAC dual, y construcción sanitizada de la plantilla Meta de 4 variables.

### Verification Plan

*   **Unit Tests**: `cd backend && python -m pytest tests/test_encuestas_satisfaccion.py tests/test_estudios_config.py tests/test_api_security.py -v` (100% de los casos nuevos y existentes en verde).
*   **Static Analysis & Linting**: `cd frontend && npm run lint` (0 errores).
*   **Compilation/Build**: `cd frontend && npm run build` (compilación de `/encuestas`, `/e/[token]`, `/ajustes` y módulos de quirófano sin errores).
*   **Database & Integration Verification**: Aplicar la migración SQL en Supabase y validar en `dry_run` sobre turnos reales de `public.turnos_quirofano` los conteos de D+1 y D+30 antes de aprobar/activar las plantillas en producción.

--------------------------------------------------------------------------------

*Drafted with EGM*
