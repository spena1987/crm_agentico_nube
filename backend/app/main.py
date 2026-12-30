import os
import re
import time
from datetime import datetime, timezone
import asyncio
import logging
from concurrent.futures import ThreadPoolExecutor
from typing import List, Dict, Any, Optional, Union, Tuple
from fastapi import FastAPI, HTTPException, Body, UploadFile, File, Form, BackgroundTasks, Query, Request, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from contextlib import asynccontextmanager

from fastapi.responses import Response, StreamingResponse, FileResponse, RedirectResponse, HTMLResponse
import io
import csv
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side

from app.db import (
    is_valid_uuid,
    es_borrador_o_nulo,
    supabase, 
    actualizar_bot_disabled,
    archivar_conversacion,
    obtener_metricas_conversaciones,
    obtener_conversaciones,
    tomar_conversacion,
    derivar_conversacion,
    finalizar_conversacion,
    obtener_operadores_activos,
    obtener_mensajes_conversacion,
    marcar_mensajes_conversacion_leidos,
    is_lid_number,
    get_paciente_by_lid,
    get_paciente_by_nombre_aproximado,
    get_ultimo_paciente_activo,
    get_paciente_by_telefono,
    crear_paciente,
    get_or_create_conversacion,
    guardar_mensaje,
    get_paciente_by_dni, 
    get_paciente_by_geclisa_id, 
    crear_o_actualizar_paciente_geclisa,
    vincular_o_fusionar_paciente_con_geclisa,
    registrar_dni_paciente_nuevo_crm,
    asignar_medico_paciente,
    list_nomencladores,
    get_nomenclador_by_id,
    create_nomenclador,
    update_nomenclador,
    delete_nomenclador,
    list_practicas_con_arancel,
    create_or_update_practica,
    delete_practica,
    upsert_arancel_practica,
    buscar_practicas_presupuesto,
    bulk_import_practicas_aranceles,
    guardar_transcripcion_mensaje,
    get_asesorias_by_paciente,
    get_asesorias_confirmadas_pendientes,
    get_datos_recordatorio_quirurgico,
    registrar_envio_recordatorio_quirurgico,
    crear_asesoria_quirurgica,
    actualizar_asesoria_quirurgica,
    eliminar_asesoria_quirurgica,
    asegurar_codigo_caso,
    get_presupuestos_by_paciente,
    cambiar_estado_presupuesto,
    vincular_presupuesto_a_asesoria,
    sincronizar_presupuesto_desde_caso_quirurgico,
    conciliar_estados_presupuestos_historicos,
    eliminar_presupuesto,
    crear_presupuesto_rapido,
    actualizar_presupuesto_rapido,
    get_evoluciones_by_asesoria,
    crear_evolucion_asesoria,
    eliminar_evolucion_asesoria,
    get_paciente_contexto_360,
    get_configuracion_quirurgica,
    actualizar_configuracion_quirurgica,
    get_pipeline_quirurgico,
    enriquecer_practicas_geclisa_con_crm,
    guardar_practica_crm_con_arancel,
    guardar_practica_crm_integral,
    listar_catalogo_completo_crm,
    buscar_practicas_presupuesto,
    obtener_lios_comerciales,
    actualizar_arancel_lio_rapido,
    crear_lio_comercial_rapido,
    guardar_lios_habilitados_practica,
    eliminar_practica_crm,
    CrmConflictError,
    listar_categorias_nomenclador,
    crear_categoria_nomenclador,
    actualizar_categoria_nomenclador,
    cambiar_estado_categoria_nomenclador,
    get_elementos_geclisa_modelo,
    upsert_elemento_geclisa_modelo,
    eliminar_elemento_geclisa_modelo,
    get_practicas_relacionadas,
    guardar_practicas_relacionadas,
    eliminar_relacion_practica,
    get_plantillas_preparaciones,
    get_plantilla_preparacion_by_id,
    create_plantilla_preparacion,
    update_plantilla_preparacion,
    delete_plantilla_preparacion,
    get_plantillas_consentimientos,
    get_plantilla_consentimiento_by_id,
    create_plantilla_consentimiento,
    update_plantilla_consentimiento,
    delete_plantilla_consentimiento,
    listar_plantillas_descripcion_cirugia,
    guardar_plantilla_descripcion_cirugia,
    eliminar_plantilla_descripcion_cirugia,
    asociar_codigos_plantilla_descripcion_cirugia,
    resolver_descripcion_cirugia_por_practica,
    get_aranceles_por_practica,
    crear_arancel_practica,
    actualizar_arancel,
    eliminar_arancel,
    get_practica_resumen_operativo,
    render_consent_template,
    generar_mensaje_ameno_presupuesto,
    check_patient_24h_window,
    enviar_presupuesto_por_whatsapp,
    get_configuracion_quirofano,
    actualizar_configuracion_quirofano,
    get_quirofanos,
    crear_quirofano,
    actualizar_quirofano,
    eliminar_quirofano,
    get_quirofano_bloques,
    crear_quirofano_bloque,
    eliminar_quirofano_bloque,
    get_quirofano_bloqueos,
    crear_quirofano_bloqueo,
    eliminar_quirofano_bloqueo,
    get_turnos_quirofano,
    get_turno_quirofano_by_id,
    crear_turno_quirofano,
    actualizar_turno_quirofano,
    actualizar_notas_intraoperatorias_turno,
    eliminar_turno_quirofano,
    verificar_solapamiento_turno_quirofano,
    get_consentimiento_by_token,
    registrar_firma_consentimiento,
    get_prestadores,
    crear_prestador,
    actualizar_prestador,
    eliminar_prestador,
    get_modelos_lio,
    get_modelo_lio_por_id,
    crear_modelo_lio,
    actualizar_modelo_lio,
    eliminar_modelo_lio,
    get_modelos_lio_items,
    get_all_modelos_lio_items,
    validar_gtin_unico,
    sincronizar_lentes_masivos,
    normalizar_familias_modelos_lio,
    _extraer_codigo_canonico_lio,
    _construir_lio_propuesto_desde_asesoria,
    _evaluar_discrepancia_comercial_clinica,
    _caso_requiere_lente,
    _hidratar_lio_metadata_turno,
    resolve_effective_lio,
    crear_modelo_lio_item,
    eliminar_modelo_lio_item,
    resolver_sku_lio,
    get_catalogo_maestro,
    crear_item_catalogo_maestro,
    actualizar_item_catalogo_maestro,
    eliminar_item_catalogo_maestro,
    previsualizar_importacion_geclisa_catalogo_maestro,
    importar_items_geclisa_catalogo_maestro,
    resolver_revision_catalogo_maestro,
    cambiar_estado_turno_quirofano,
    revertir_turno_operado,
    suspender_o_reprogramar_turno_quirofano,
    subir_consentimiento_turno_a_geclisa,
    subir_parte_quirurgico_turno_a_geclisa,
    desvincular_documento_geclisa_turno,
    obtener_datos_pulsera_turno,
    marcar_pulsera_impresa,
    obtener_lote_pulseras_fecha,
    marcar_pulseras_impresas_lote,
    procesar_escaneo_qr_turno,
    get_turnos_dia_ejecucion
)
from app.agent import procesar_mensaje_agente, transcribir_audio_con_gemini
from app.services.copilot_service import (
    sugerir_respuesta_copilot,
    mejorar_redaccion_copilot,
    resumir_conversacion_copilot
)
from app.services.phone_normalizer import normalize_phone_number
from app.whatsapp import (
    iniciar_daemon_whatsapp, 
    whatsapp_manager,
    get_active_jid_for_paciente_o_conversacion
)
from app.services.pdf_service import PDF_DIR
from app.services.media_service import media_service, STATIC_MEDIA_DIR
from app.services.media_cleaner import purgar_archivos_antiguos, obtener_estadisticas_storage
from app.services.tools import crear_borrador_presupuesto
from app.services.config_service import load_settings, save_settings
from app.services.agent_orchestrator import orchestrator, AVAILABLE_TOOLS_MAP
from app.services.alcon_catalog_service import alcon_catalog_service
from app.services.geclisa_client import GeclisaClient, es_ficha_geclisa_valida
from app.services.logger_service import log_event, get_logs, get_logs_stats

geclisa_client = GeclisaClient()

# Configurar logging con sanitización global de datos médicos sensibles (PHI/PII - Ley 25.326 y HIPAA)
from app.services.whatsapp_cloud.security import PHIMaskingFilter

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
)
root_logger = logging.getLogger()
phi_filter = PHIMaskingFilter()
root_logger.addFilter(phi_filter)
for handler in root_logger.handlers:
    handler.addFilter(phi_filter)

logger = logging.getLogger(__name__)

async def cron_limpieza_diaria_media():
    """
    Tarea en segundo plano que ejecuta la purga de archivos multimedia > 30 días,
    PDFs temporales generados > 24 h (regenerables on-demand) y recolección de memoria cada 24 horas.
    """
    import gc
    while True:
        try:
            await asyncio.sleep(60) # Esperar 1 minuto tras arranque del backend
            from app.db import get_configuracion_automatismos
            cfg = await asyncio.to_thread(get_configuracion_automatismos)
            if cfg.get("purga_multimedia_activa", True):
                dias = int(cfg.get("dias_retencion_multimedia", 30))
                logger.info(f"Ejecutando rutina periódica de retención y limpieza de multimedia (> {dias} días)...")
                await asyncio.to_thread(purgar_archivos_antiguos, dias_retencion=dias, dry_run=False)
            else:
                logger.info("⏸️ [Purga Auto] Purga de multimedia pausada desde el Centro de Automatismos.")

            # Limpiar PDFs efímeros en PDF_DIR con antigüedad > 24h (excluir subcarpetas como branding)
            def _purgar_pdfs_temporales() -> int:
                cutoff = time.time() - 86400
                eliminados = 0
                if PDF_DIR and os.path.isdir(PDF_DIR):
                    for fn in os.listdir(PDF_DIR):
                        fpath = os.path.join(PDF_DIR, fn)
                        if os.path.isfile(fpath) and (fn.lower().endswith(".pdf") or fn.startswith("temp_")):
                            try:
                                if os.path.getmtime(fpath) < cutoff:
                                    os.remove(fpath)
                                    eliminados += 1
                            except Exception:
                                pass
                return eliminados

            pdfs_purgados = await asyncio.to_thread(_purgar_pdfs_temporales)
            if pdfs_purgados > 0:
                logger.info(f"🧹 [Purga Auto] Eliminados {pdfs_purgados} archivos temporales/PDF (>24h) de PDF_DIR.")

            try:
                from app.db import purgar_logs_y_inbox_antiguos
                purga_res = await asyncio.to_thread(purgar_logs_y_inbox_antiguos)
                if any(purga_res.values()):
                    logger.info(f"🧹 [Purga Auto] Retención logs/inbox ejecutada: {purga_res}")
            except Exception as e_purga:
                logger.warning(f"Aviso en purga diaria logs/inbox: {e_purga}")

            gc.collect()
        except Exception as e:
            logger.error(f"Error en rutina periódica de limpieza de multimedia: {e}")
        
        # Esperar 24 horas para la siguiente ejecución
        await asyncio.sleep(24 * 3600)

async def cron_envio_automatico_consentimientos_anticipados():
    """
    Tarea periódica (cada 6 horas): Revisa cirugías programadas a 2 o 3 días vista y envía
    automáticamente el consentimiento informado por WhatsApp a los pacientes que aún no lo recibieron.
    """
    while True:
        try:
            await asyncio.sleep(120) # 2 minutos tras arranque
            logger.info("Verificando envíos anticipados automáticos de Consentimiento Informado (D-3 a D-2)...")
            await ejecutar_envio_automatico_consentimientos_anticipados()
        except Exception as e:
            logger.error(f"Error en cron de consentimiento anticipado: {e}")
            
        await asyncio.sleep(6 * 3600)

async def ejecutar_envio_automatico_consentimientos_anticipados() -> int:
    """
    Ejecuta el escaneo y envío automático anticipado para cirugías en los próximos 1 a 3 días.
    Respeta el switch maestro en el Centro de Automatismos y la protección de ventana de Meta de 24h.
    """
    if not supabase:
        return 0
    try:
        from app.db import get_configuracion_automatismos
        auto_cfg = get_configuracion_automatismos()
        if not auto_cfg.get("consentimiento_anticipado_activo", False):
            logger.info("⏸️ [Consentimiento Auto] Envíos automáticos de consentimiento pausados desde el Centro de Automatismos.")
            return 0

        from datetime import date, timedelta
        hoy = date.today()
        dias_objetivo = [(hoy + timedelta(days=i)).isoformat() for i in range(1, 4)]
        
        resp = supabase.table("turnos_quirofano") \
            .select("id, asesoria_id, paciente_id, fecha_cirugia, consentimiento_estado, pacientes(id, nombre, telefono)") \
            .in_("fecha_cirugia", dias_objetivo) \
            .neq("estado", "cancelado") \
            .execute()
            
        turnos = resp.data or []
        enviados = 0
        for t in turnos:
            c_est = t.get("consentimiento_estado")
            if c_est in ["enviado_whatsapp", "firmado_digital", "firmado_papel"]:
                continue
                
            pac = t.get("pacientes") or {}
            tel = pac.get("telefono")
            if not tel:
                continue

            as_id = t.get("asesoria_id")
            try:
                from app.services.seguimiento_quirurgico_service import despachar_consentimiento_informado_inteligente
                res_auto = await despachar_consentimiento_informado_inteligente(
                    turno_id=t["id"],
                    asesoria_id=as_id,
                    operador_nombre="Automatismo CRM (D-2 a D-3)"
                )
                if res_auto.get("success"):
                    enviados += 1
            except Exception as e_env:
                logger.warning(f"Aviso en cron automático enviando consentimiento a turno {t['id']}: {e_env}")
                    
        return enviados
    except Exception as e:
        logger.error(f"Error en ejecutar_envio_automatico_consentimientos_anticipados: {e}")
        return 0


# Modelos de validación Pydantic
class SimuladorMensaje(BaseModel):
    telefono: str
    mensaje: str

class ToggleBotRequest(BaseModel):
    bot_disabled: bool
    modo_atencion: Optional[str] = None

class ItemPresupuestoInput(BaseModel):
    codigo_servicio: str
    nombre_prestacion: Optional[str] = None
    cantidad: int = 1
    precio_unitario: Optional[float] = None
    moneda: Optional[str] = "ARS"

class PresupuestoInput(BaseModel):
    paciente_id: str
    items: List[ItemPresupuestoInput]

class SendMessageRequest(BaseModel):
    telefono: Optional[str] = None
    mensaje: Optional[str] = None
    phone: Optional[str] = None
    message: Optional[str] = None
    paciente_id: Optional[str] = None
    conversacion_id: Optional[str] = None
    is_internal_note: Optional[bool] = False
    quoted_message_id: Optional[str] = None
    quoted_message_data: Optional[Dict[str, Any]] = None
    usuario_id: Optional[str] = None
    usuario_nombre: Optional[str] = None

class ForwardMessageRequest(BaseModel):
    mensaje_id: str
    conversaciones_destino_ids: List[str]
    como_nota_interna_si_cerrada: Optional[bool] = True
    usuario_id: Optional[str] = None
    usuario_nombre: Optional[str] = None

class ReactMessageRequest(BaseModel):
    emoji: str

class CopilotSugerirRequest(BaseModel):
    conversacion_id: Optional[str] = None
    paciente_id: Optional[str] = None
    historial: Optional[List[Dict[str, Any]]] = None
    contexto_paciente: Optional[Dict[str, Any]] = None

class CopilotMejorarRequest(BaseModel):
    texto: str

class CopilotResumirRequest(BaseModel):
    conversacion_id: Optional[str] = None
    historial: Optional[List[Dict[str, Any]]] = None

class TestMessageRequest(BaseModel):
    telefono: str
    mensaje: Optional[str] = "¡Hola desde MedCRM! Prueba de vinculación exitosa. 🩺"

from app.services.seguimiento_quirurgico_service import (
    evaluar_y_ejecutar_seguimiento_automatizado,
    actualizar_control_seguimiento,
    obtener_analitica_causas_pareto
)

async def cron_seguimiento_automatico_quirurgico():
    """
    Cron periódico (cada 2 horas en horario de atención): Revisa casos quirúrgicos
    en asesoramiento o análisis y envía toques según la cadencia aprobada.
    """
    while True:
        try:
            await asyncio.sleep(180) # 3 minutos tras inicio
            logger.info("Verificando cadencias de seguimiento automatizado quirúrgico...")
            # Ejecutar en threadpool para no bloquear el bucle de eventos
            res = await asyncio.to_thread(evaluar_y_ejecutar_seguimiento_automatizado)
            logger.info(f"Resultado escaneo seguimiento quirúrgico: {res}")
        except Exception as e:
            logger.error(f"Error en cron de seguimiento automatizado quirúrgico: {e}")

        await asyncio.sleep(2 * 3600) # Cada 2 horas

# Ciclo de vida de la aplicación FastAPI

async def cron_notificaciones_agendas_prestadores():
    """
    Tarea en segundo plano que comprueba periódicamente (cada 45 segundos)
    la hora local en Buenos Aires (America/Argentina/Buenos_Aires).
    Cuando coincide con la hora_corte configurada (predeterminado 19:00 hs),
    ejecuta el corte diario de agendas quirúrgicas a prestadores de forma idempotente.
    """
    from zoneinfo import ZoneInfo
    tz_ba = ZoneInfo("America/Argentina/Buenos_Aires")
    ultimo_disparo_fecha = None

    while True:
        try:
            from app.db import get_configuracion_notificaciones_prestadores
            from app.services.notificacion_prestadores_service import NotificacionPrestadoresService

            cfg = await asyncio.to_thread(get_configuracion_notificaciones_prestadores)
            if cfg.get("enabled", True):
                ahora_ba = datetime.now(tz_ba)
                hora_corte = str(cfg.get("hora_corte", "19:00")).strip()
                hoy_str = ahora_ba.strftime("%Y-%m-%d")
                hora_actual_str = ahora_ba.strftime("%H:%M")

                if hora_actual_str == hora_corte and ultimo_disparo_fecha != hoy_str:
                    logger.info(f"[CronAgendasPrestadores] Disparando corte automático a las {hora_actual_str} ({hoy_str}).")
                    ultimo_disparo_fecha = hoy_str
                    await NotificacionPrestadoresService.ejecutar_corte_automatico()
        except Exception as e:
            logger.error(f"[CronAgendasPrestadores] Error en ciclo de evaluación: {e}")

        await asyncio.sleep(45)

@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Iniciando aplicación CRM Médico + WhatsApp Baileys Gateway...")
    iniciar_daemon_whatsapp()
    asyncio.create_task(cron_limpieza_diaria_media())
    asyncio.create_task(cron_envio_automatico_consentimientos_anticipados())
    asyncio.create_task(cron_seguimiento_automatico_quirurgico())
    asyncio.create_task(cron_notificaciones_agendas_prestadores())
    try:
        from app.services.optica_vortix_service import cron_automatismos_optica_vortix
        asyncio.create_task(cron_automatismos_optica_vortix())
    except Exception as e:
        logger.warning(f"Aviso al iniciar cron de óptica: {e}")
    try:
        from app.services.encuestas_satisfaccion_service import cron_encuestas_satisfaccion
        asyncio.create_task(cron_encuestas_satisfaccion())
    except Exception as e:
        logger.warning(f"Aviso al iniciar cron de encuestas de satisfacción: {e}")
    try:
        from app.services.whatsapp_cloud.inbox import cron_recuperacion_webhooks_whatsapp
        asyncio.create_task(cron_recuperacion_webhooks_whatsapp())
    except Exception as e:
        logger.warning(f"Aviso al iniciar cron de recuperación de webhooks WhatsApp: {e}")
    yield
    logger.info("Deteniendo aplicación CRM Médico...")

app = FastAPI(
    title="CRM Médico API + Gestor de WhatsApp Baileys",
    description="Backend en FastAPI para gestión clínica médica, sincronización WhatsApp Baileys y agente Gemini.",
    version="3.0.0",
    lifespan=lifespan
)

from app.auth import AuthSecurityMiddleware, verify_webhook_secret, get_optional_user, get_current_user, verificar_permiso_usuario, require_any_module_permission, get_authenticated_user_id

# Configuración de CORS estricta y compatible con credenciales W3C (evita el error 'Failed to fetch')
default_origins = [
    "https://crm-agentico-nube-tn4d.vercel.app",
    "https://crm-agentico-nube.vercel.app",
    "http://localhost:3000",
    "http://localhost:3001",
    "http://127.0.0.1:3000",
    "http://127.0.0.1:3001",
]
allowed_origins_env = os.getenv("ALLOWED_ORIGINS", "")
if allowed_origins_env and allowed_origins_env != "*":
    env_origins = [o.strip() for o in allowed_origins_env.split(",") if o.strip()]
    allowed_origins = list(dict.fromkeys(default_origins + env_origins))
else:
    allowed_origins = default_origins

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_origin_regex=r"^https://([a-zA-Z0-9_-]+\.)?vercel\.app$",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Response-Time-Ms"],
)

# Middleware de Seguridad: Exige Bearer Token Supabase en todas las rutas /api/*
app.add_middleware(AuthSecurityMiddleware)

# Compresión Gzip para respuestas >= 1 KB (reduce payload JSON en listados)
app.add_middleware(GZipMiddleware, minimum_size=1000)

_PERF_SLOW_REQUEST_MS = float(os.getenv("PERF_SLOW_REQUEST_MS", "500"))
_perf_logger = logging.getLogger("perf_tracer")


@app.middleware("http")
async def perf_timing_middleware(request: Request, call_next):
    """Mide latencia por petición, expone X-Response-Time-Ms y alerta sobre peticiones lentas."""
    start = time.perf_counter()
    response = await call_next(request)
    elapsed_ms = (time.perf_counter() - start) * 1000.0
    response.headers["X-Response-Time-Ms"] = f"{elapsed_ms:.1f}"
    if elapsed_ms >= _PERF_SLOW_REQUEST_MS:
        _perf_logger.warning(
            "[PERF_SLOW] %s %s status=%d duration_ms=%.1f",
            request.method,
            request.url.path,
            response.status_code,
            elapsed_ms,
        )
    return response

# Integración Nativa Meta WhatsApp Cloud API (Graph API v21+)
from app.services.whatsapp_cloud import whatsapp_cloud_router
app.include_router(whatsapp_cloud_router)

# Módulo de Estudios Oftalmológicos (Técnicos) y Gestión Multi-Línea de WhatsApp
from app.services.estudios_tecnicos_service import estudios_router
app.include_router(estudios_router)

# Módulo de Notificaciones Automatizadas de Agendas Quirúrgicas a Prestadores
try:
    from app.routers.notificaciones_prestadores_router import router as notificaciones_prestadores_router
    app.include_router(notificaciones_prestadores_router)
except Exception as e:
    logger.warning(f"Aviso al cargar router de notificaciones prestadores: {e}")

# Módulo Independiente Óptica Vortix (Línea 3 de WhatsApp Cloud API)
try:
    from app.routers.optica_vortix_router import optica_vortix_router
    app.include_router(optica_vortix_router)
except Exception as e:
    logger.warning(f"Aviso al cargar router de óptica: {e}")

# Módulo de Encuestas de Satisfacción Automatizadas (WhatsApp Línea 2 + SurveyMonkey)
try:
    from app.services.encuestas_satisfaccion_service import encuestas_satisfaccion_router
    app.include_router(encuestas_satisfaccion_router)
except Exception as e:
    logger.warning(f"Aviso al cargar router de encuestas de satisfacción: {e}")

# Módulo de Prescripciones Electrónicas (Geclisa v3.25 — Ley 27.553)
try:
    from app.routers.prescripciones import router as prescripciones_router
    app.include_router(prescripciones_router)
except Exception as e:
    logger.warning(f"Aviso al cargar router de prescripciones electrónicas: {e}")

# Módulo Mis Pacientes (Perfil Profesional Médico)
try:
    from app.routers.mis_pacientes_router import router as mis_pacientes_router
    app.include_router(mis_pacientes_router)
except Exception as e:
    logger.warning(f"Aviso al cargar router de Mis Pacientes: {e}")

# Módulo Asistente Diagnóstico Oftalmológico con IA (Feature-flagged via CLINICAL_AI_ENABLED)
try:
    from app.routers.clinical_ai_router import router as clinical_ai_router
    app.include_router(clinical_ai_router)
except Exception as e:
    logger.warning(f"Aviso al cargar router de Clinical AI: {e}")

# Módulo de Pendientes Administrativos Médicos y Notificaciones
try:
    from app.routers.pendientes_medicos_router import router as pendientes_medicos_router
    app.include_router(pendientes_medicos_router)
except Exception as e:
    logger.warning(f"Aviso al cargar router de Pendientes Médicos: {e}")

# ====================================================================
# SERVIDOR INTELIGENTE DE ESTÁTICOS Y PDFs ON-DEMAND (CON AUTO-REGENERACIÓN)
# ====================================================================

@app.get("/static/{filename}")
def servir_archivo_estatico(filename: str, regenerar: Optional[bool] = False):
    """
    Sirve archivos estáticos y PDFs de presupuestos.
    Si el archivo no existe en el disco local (ej: reinicio o nuevo despliegue de contenedor en Railway),
    lo reconstruye y regenera dinámicamente desde la base de datos de Supabase on-the-fly.
    """
    # 1. Protección contra Path Traversal
    safe_filename = os.path.basename(filename)
    if ".." in filename or "/" in filename or "\\" in filename or safe_filename != filename:
        raise HTTPException(status_code=400, detail="Nombre de archivo no válido.")
        
    file_path = os.path.join(PDF_DIR, safe_filename)
    
    # 2. Si no existe en disco (o si se fuerza regeneración), regenerar on-demand
    necesita_regenerar = not os.path.exists(file_path) or bool(regenerar)
    if not necesita_regenerar and safe_filename.startswith("consentimiento_") and safe_filename.endswith(".pdf"):
        try:
            if os.path.getsize(file_path) < 15000:
                logger.info(f"PDF de consentimiento en disco ({safe_filename}) tiene tamaño menor a 15KB ({os.path.getsize(file_path)} bytes), forzando regeneración.")
                necesita_regenerar = True
        except Exception:
            pass

    if necesita_regenerar:
        if safe_filename.startswith("presupuesto_") and safe_filename.endswith(".pdf"):
            presupuesto_id = safe_filename.replace("presupuesto_", "").replace(".pdf", "")
            try:
                from app.services.pdf_service import asegurar_pdf_presupuesto_canonica
                asegurar_pdf_presupuesto_canonica(presupuesto_id, forzar_regeneracion=False)
            except Exception as e:
                logger.error(f"Error regenerando PDF de presupuesto canónico on-demand ({safe_filename}): {e}")
        elif safe_filename.startswith("consentimiento_") and safe_filename.endswith(".pdf"):
            turno_id = safe_filename.replace("consentimiento_", "").replace(".pdf", "")
            try:
                if supabase:
                    t_resp = supabase.table("turnos_quirofano").select("*, pacientes(*), quirofanos(nombre, codigo)").eq("id", turno_id).limit(1).execute()
                    if t_resp.data:
                        t_data = t_resp.data[0]
                        pac = t_data.get("pacientes") or {}
                        # Resolver texto desde el Nomenclador
                        practica_cod = t_data.get("practica_codigo") or ""
                        practica_id = t_data.get("practica_id") or ""
                        practica_nombre = t_data.get("practica_nombre") or ""
                        
                        cuerpo_template = None
                        resumen_practica = get_practica_resumen_operativo(practica_id or practica_cod or practica_nombre)
                        if resumen_practica and resumen_practica.get("habilitar_consentimiento") and resumen_practica.get("texto_consentimiento"):
                            cuerpo_template = resumen_practica["texto_consentimiento"]
                            
                        if not cuerpo_template:
                            config = get_configuracion_quirofano()
                            plantillas = config.get("plantillas_consentimiento") or []
                            cuerpo_template = plantillas[0]["cuerpo"] if plantillas else "Consentimiento informado para procedimiento quirúrgico."
                            
                        from app.db import resolver_descripcion_ojo_clinico
                        ojo_desc = resolver_descripcion_ojo_clinico(t_data)
                        t_data["ojo_desc"] = ojo_desc
                        
                        cuerpo_final = render_consent_template(
                            cuerpo_template,
                            {
                                "paciente": pac.get("nombre") or "Paciente",
                                "dni": pac.get("dni") or "-",
                                "cirujano": t_data.get("cirujano_nombre") or "Médico Cirujano",
                                "medico": t_data.get("cirujano_nombre") or "Médico Cirujano",
                                "practica": t_data.get("practica_nombre") or "Cirugía Oftalmológica",
                                "cirugia": t_data.get("practica_nombre") or "Cirugía Oftalmológica",
                                "ojo_intervenido": ojo_desc,
                                "ojo": ojo_desc,
                                "quirofano": (t_data.get("quirofanos") or {}).get("nombre") or "Quirófano Central",
                                "fecha": str(t_data.get("fecha_cirugia") or ""),
                                "fecha_cirugia": str(t_data.get("fecha_cirugia") or ""),
                                "hora_cirugia": str(t_data.get("hora_inicio") or "")[:5],
                                "hora_inicio": str(t_data.get("hora_inicio") or "")[:5]
                            }
                        )
                        
                        firmado_at_raw = t_data.get("consentimiento_firmado_at")
                        ip_registrada = t_data.get("consentimiento_firma_ip") or "Web-Client"
                        firma_img = t_data.get("consentimiento_firma_img")
                        token_val = t_data.get("consentimiento_token") or turno_id
                        
                        import hashlib
                        from datetime import datetime, timezone, timedelta
                        
                        if firmado_at_raw:
                            try:
                                dt_str = str(firmado_at_raw).replace("Z", "+00:00")
                                dt_utc = datetime.fromisoformat(dt_str)
                                ts_utc_str = dt_utc.strftime("%Y-%m-%d %H:%M:%S")
                                dt_art = dt_utc.astimezone(timezone(timedelta(hours=-3)))
                                ts_art_str = dt_art.strftime("%d/%m/%Y %H:%M:%S")
                            except Exception:
                                ts_utc_str = str(firmado_at_raw)[:19]
                                ts_art_str = str(firmado_at_raw)[:19]
                        else:
                            ts_utc_str = "N/A"
                            ts_art_str = "N/A"
                            
                        sig_hash = hashlib.sha256((firma_img or "").encode("utf-8")).hexdigest()
                        hash_payload = f"{turno_id}:{pac.get('dni')}:{ts_utc_str}:{ip_registrada}:{sig_hash}"
                        doc_hash = hashlib.sha256(hash_payload.encode()).hexdigest()
                        
                        from app.services.pdf_service import generar_pdf_consentimiento_informado
                        generar_pdf_consentimiento_informado(
                            turno=t_data,
                            paciente=pac,
                            texto_consentimiento=cuerpo_final,
                            firma_img_base64=firma_img,
                            firma_metadata={
                                "timestamp": ts_utc_str,
                                "timestamp_utc": ts_utc_str,
                                "timestamp_art": ts_art_str,
                                "fecha_hora": ts_art_str,
                                "ip": ip_registrada,
                                "ip_origen": ip_registrada,
                                "hash": doc_hash,
                                "token": token_val
                            }
                        )
            except Exception as e:
                logger.error(f"Error regenerando PDF de consentimiento on-demand ({safe_filename}): {e}")
        elif safe_filename.startswith("parte_quirurgico_") and safe_filename.endswith(".pdf"):
            turno_id = safe_filename.replace("parte_quirurgico_", "").replace(".pdf", "")
            try:
                if supabase:
                    t_resp = supabase.table("turnos_quirofano").select("*, pacientes(*), quirofanos(nombre, codigo)").eq("id", turno_id).limit(1).execute()
                    if t_resp.data:
                        turno_item = t_resp.data[0]
                        paciente_data = turno_item.get("pacientes") or {}
                        from app.services.pdf_service import generar_pdf_parte_quirurgico
                        generar_pdf_parte_quirurgico(turno_item, paciente_data)
            except Exception as e:
                logger.error(f"Error regenerando PDF de parte quirurgico on-demand ({safe_filename}): {e}")
        elif safe_filename.startswith("indicacion_") and safe_filename.endswith(".pdf"):
            import re as _re_ind
            m_ind = _re_ind.match(r"^indicacion_([0-9a-fA-F-]+?)(?:_v(\d+))?\.pdf$", safe_filename)
            emision_id = m_ind.group(1) if m_ind else safe_filename.replace("indicacion_", "").replace(".pdf", "")
            version_solicitada = int(m_ind.group(2)) if (m_ind and m_ind.group(2)) else None
            try:
                if supabase and is_valid_uuid(emision_id):
                    e_resp = (
                        supabase.table("emisiones_indicaciones_geclisa")
                        .select("*, pacientes(*), asesorias_quirurgicas(*, pacientes(*))")
                        .eq("id", emision_id)
                        .limit(1)
                        .execute()
                    )
                    if e_resp.data:
                        emision_item = e_resp.data[0]
                        asesoria_item = emision_item.get("asesorias_quirurgicas") or {}
                        paciente_item = asesoria_item.get("pacientes") or emision_item.get("pacientes") or {}

                        version_item = None
                        if version_solicitada is not None:
                            v_resp = (
                                supabase.table("emisiones_indicaciones_versiones")
                                .select("*")
                                .eq("emision_id", emision_id)
                                .eq("version_numero", version_solicitada)
                                .limit(1)
                                .execute()
                            )
                            if v_resp.data:
                                version_item = v_resp.data[0]

                        fuente = version_item or emision_item
                        
                        # Resolver cirujano
                        med_id = emision_item.get("geclisa_pre_id") or asesoria_item.get("medico_cirujano_id")
                        med_nom = emision_item.get("medico_nombre") or asesoria_item.get("medico_cirujano_nombre")
                        med_mat = emision_item.get("medico_matricula") or asesoria_item.get("medico_cirujano_matricula")

                        if not med_nom or med_nom in ("Médico Cirujano", "A designar"):
                            if asesoria_item.get("medico_cirujano_nombre"):
                                med_nom = asesoria_item.get("medico_cirujano_nombre")
                                med_id = asesoria_item.get("medico_cirujano_id") or med_id
                                med_mat = asesoria_item.get("medico_cirujano_matricula") or med_mat

                        from app.services.indicaciones_pdf_service import generar_pdf_indicacion_medica
                        from app.db import obtener_prestador_por_cirujano
                        prest_info = obtener_prestador_por_cirujano(med_id, med_nom)
                        if prest_info:
                            if not med_mat:
                                med_mat = prest_info.get("matricula") or ""
                            if not med_nom or med_nom in ("Médico Cirujano", "A designar"):
                                med_nom = prest_info.get("nombre_apellido") or med_nom

                        # Si no existe en disco o si era genérico sin firma, forzar regeneración con firma
                        debe_regenerar_indicacion = necesita_regenerar
                        if not debe_regenerar_indicacion and prest_info and prest_info.get("firma_url"):
                            if emision_item.get("medico_nombre") in (None, "Médico Cirujano", "A designar"):
                                debe_regenerar_indicacion = True

                        if debe_regenerar_indicacion and (version_solicitada is None or version_item is not None):
                            fecha_db_raw = emision_item.get("fecha_emision")
                            fecha_pdf_fmt = None
                            if fecha_db_raw and "-" in str(fecha_db_raw):
                                pts = str(fecha_db_raw).split("T")[0].split("-")
                                if len(pts) == 3:
                                    fecha_pdf_fmt = f"{pts[2]}/{pts[1]}/{pts[0]}"

                            datos_rec = {
                                "id": emision_id,
                                "paciente_nombre": paciente_item.get("nombre") or emision_item.get("paciente_nombre") or "Paciente",
                                "paciente_dni": paciente_item.get("dni") or "",
                                "paciente_obra_social": asesoria_item.get("cobertura_obra_social") or paciente_item.get("obra_social") or "-",
                                "paciente_plan": paciente_item.get("plan_cobertura") or asesoria_item.get("plan_cobertura") or "",
                                "paciente_afiliado": paciente_item.get("nro_afiliado") or "-",
                                "paciente_domicilio": paciente_item.get("direccion") or "-",
                                "practica_nombre": emision_item.get("practica_nombre") or asesoria_item.get("practica_nombre") or "Práctica Oftalmológica",
                                "ojo": asesoria_item.get("ojo") or "OD",
                                "medico_nombre": med_nom or "Médico Cirujano",
                                "medico_id": med_id,
                                "medico_matricula": med_mat or "",
                                "medico_especialidad": prest_info.get("especialidad") if prest_info else "Especialista en Oftalmología",
                                "firma_url": prest_info.get("firma_url") if prest_info else None,
                                "tipo_documento": emision_item.get("tipo_documento"),
                                "titulo_documento": emision_item.get("titulo_documento"),
                                "cuerpo_indicaciones": fuente.get("texto_indicaciones") or "",
                                "medicamentos": fuente.get("medicamentos") or [],
                                "cuidados_generales": fuente.get("cuidados_generales") or "",
                                "pautas_alarma": fuente.get("pautas_alarma") or "",
                                "modulos": fuente.get("modulos_emitidos_json") or [],
                                "geclisa_im_id": fuente.get("geclisa_im_id") or emision_item.get("geclisa_im_id"),
                                "geclisa_im_ids": fuente.get("geclisa_im_ids") or [
                                    m.get("geclisa_im_id")
                                    for m in (fuente.get("modulos_emitidos_json") or [])
                                    if isinstance(m, dict) and m.get("geclisa_im_id")
                                ],
                                "fecha": fecha_pdf_fmt
                            }
                            generar_pdf_indicacion_medica(datos_rec, guardar_en_disco=True, filename_override=safe_filename)
            except Exception as e:
                logger.error(f"Error regenerando PDF de indicación on-demand ({safe_filename}): {e}")

    # 3. Si aún no existe, devolver 404
    if not os.path.exists(file_path):
        raise HTTPException(status_code=404, detail="El archivo solicitado no fue encontrado en el servidor.")
        
    media_type = "application/pdf" if safe_filename.endswith(".pdf") else "application/octet-stream"
    return FileResponse(
        path=file_path,
        media_type=media_type,
        filename=safe_filename,
        headers={
            "Content-Disposition": f"inline; filename={safe_filename}",
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-cache, no-store, must-revalidate"
        }
    )

@app.get("/static/media/{subfolder}/{filename}")
def servir_archivo_media(subfolder: str, filename: str):
    """
    Sirve archivos multimedia recibidos por WhatsApp (audios, imágenes, stickers, documentos, videos).
    """
    safe_subfolder = os.path.basename(subfolder)
    safe_filename = os.path.basename(filename)
    if ".." in subfolder or ".." in filename or "/" in filename or "\\" in filename:
        raise HTTPException(status_code=400, detail="Ruta de archivo no válida.")
        
    file_path = os.path.join(STATIC_MEDIA_DIR, safe_subfolder, safe_filename)
    if not os.path.exists(file_path):
        # Si el archivo no está en el disco local efímero (ej. despliegue en Railway),
        # redirigir transparentemente al almacenamiento persistente en Supabase Storage
        supabase_storage_url = f"https://ppbgmkxxpeuiutvuynaw.supabase.co/storage/v1/object/public/whatsapp-media/{safe_subfolder}/{safe_filename}"
        return RedirectResponse(url=supabase_storage_url, status_code=307)
        
    import mimetypes
    guessed_mime, _ = mimetypes.guess_type(file_path)
    if safe_filename.endswith(".ogg"):
        guessed_mime = "audio/ogg"
    elif safe_filename.endswith(".webp"):
        guessed_mime = "image/webp"
    elif safe_filename.endswith(".mp3"):
        guessed_mime = "audio/mpeg"
        
    return FileResponse(
        path=file_path,
        media_type=guessed_mime or "application/octet-stream",
        filename=safe_filename,
        headers={
            "Content-Disposition": f"inline; filename={safe_filename}",
            "Cache-Control": "public, max-age=86400"
        }
    )

@app.get("/static/{subfolder}/{filename}")
def servir_archivo_estatico_subcarpeta(subfolder: str, filename: str):
    """
    Sirve archivos estáticos ubicados en subcarpetas de static (firmas, branding, etc.).
    """
    safe_subfolder = os.path.basename(subfolder)
    safe_filename = os.path.basename(filename)
    if ".." in subfolder or ".." in filename or "/" in filename or "\\" in filename:
        raise HTTPException(status_code=400, detail="Ruta de archivo no válida.")
        
    file_path = os.path.join(PDF_DIR, safe_subfolder, safe_filename)
    if not os.path.exists(file_path):
        # Fallback a Supabase Storage bucket 'branding'
        supabase_url = f"https://ppbgmkxxpeuiutvuynaw.supabase.co/storage/v1/object/public/branding/{safe_subfolder}/{safe_filename}"
        return RedirectResponse(url=supabase_url, status_code=307)
        
    import mimetypes
    guessed_mime, _ = mimetypes.guess_type(file_path)
    return FileResponse(
        path=file_path,
        media_type=guessed_mime or "application/octet-stream",
        filename=safe_filename,
        headers={
            "Content-Disposition": f"inline; filename={safe_filename}",
            "Cache-Control": "public, max-age=86400"
        }
    )

# ====================================================================
# ENDPOINTS GENERALES Y HEALTH
# ====================================================================

@app.get("/")
def read_root():
    st = whatsapp_manager.get_status()
    return {
        "status": "online",
        "servicio": "MedCRM - Gestor de Mensajería & Clínica",
        "whatsapp_engine": "Meta WhatsApp Cloud API (Graph API v21+)",
        "whatsapp_status": st.get("status", "UNKNOWN"),
        "pdf_storage_dir": PDF_DIR
    }

@app.get("/api/health")
def health_check():
    supabase_ok = False
    if supabase:
        try:
            supabase.table("servicios_precios").select("id").limit(1).execute()
            supabase_ok = True
        except Exception:
            pass
            
    st = whatsapp_manager.get_status()
    return {
        "api": "ok",
        "supabase": "conectado" if supabase_ok else "desconectado",
        "whatsapp_engine": "Meta WhatsApp Cloud API (Graph API v21+)",
        "whatsapp_status": st.get("status", "UNKNOWN")
    }

@app.get("/api/version")
def version_check():
    st = whatsapp_manager.get_status()
    return {
        "version": "3.0.0",
        "engine": "Meta WhatsApp Cloud API (Graph API v21+)",
        "status": st.get("status", "UNKNOWN"),
        "is_logged_in": st.get("is_logged_in", False)
    }

# ====================================================================
# ENDPOINTS DE GESTIÓN DE WHATSAPP CLOUD API
# ====================================================================

@app.get("/api/whatsapp/status")
def get_whatsapp_status():
    """
    Retorna el estado de la conexión con Meta WhatsApp Cloud API.
    """
    return whatsapp_manager.get_status()

@app.get("/api/whatsapp/qr")
def get_whatsapp_qr():
    """
    Retorna información de estado QR (No requerido en Meta Cloud API).
    """
    return whatsapp_manager.get_qr_data()

@app.get("/api/whatsapp/logs")
def get_whatsapp_logs(limit: int = 40):
    """
    Retorna los logs recientes del gestor de WhatsApp para el visor de auditoría.
    """
    return {"logs": whatsapp_manager.get_logs(limit=limit)}

_CHAT_READ_PERMS = [("chat", "ver"), ("historias-clinicas", "ver"), ("pacientes", "ver"), ("pipeline-quirurgico", "ver")]
_CHAT_WRITE_PERMS = [("chat", "crear"), ("chat", "intervenir_bot"), ("historias-clinicas", "ver"), ("pacientes", "editar"), ("pipeline-quirurgico", "editar")]
_CHAT_DELETE_PERMS = [("chat", "eliminar")]
_WA_ADMIN_PERMS = [("ajustes", "ver_whatsapp"), ("ajustes", "editar")]

_dep_chat_read = require_any_module_permission(_CHAT_READ_PERMS)
_dep_chat_write = require_any_module_permission(_CHAT_WRITE_PERMS)
_dep_chat_delete = require_any_module_permission(_CHAT_DELETE_PERMS)
_dep_wa_admin = require_any_module_permission(_WA_ADMIN_PERMS)

@app.post("/api/whatsapp/connect")
def connect_whatsapp(force: bool = False, _actor: str = Depends(_dep_wa_admin)):
    """
    Verifica y sincroniza la conexión con Meta WhatsApp Cloud API.
    """
    logger.info(f"Verificación de Meta WhatsApp Cloud API (force={force})")
    return {"success": True, "message": "Meta WhatsApp Cloud API operativa.", "status": whatsapp_manager.get_status()}

@app.post("/api/whatsapp/logout")
def logout_whatsapp(_actor: str = Depends(_dep_wa_admin)):
    """
    Cierra la sesión local de WhatsApp Cloud API.
    """
    logger.info("Petición de reinicio de sesión de WhatsApp recibida")
    ok = whatsapp_manager.desconectar_y_logout()
    return {"success": True, "message": "Sesión restablecida correctamente."}

@app.get("/api/whatsapp/cloud/webhook-inbox/stats")
def get_whatsapp_webhook_inbox_stats(_actor: str = Depends(_dep_wa_admin)):
    """
    Retorna estadísticas operativas de la cola persistente de webhooks de Meta.
    """
    from app.services.whatsapp_cloud.inbox import get_webhook_inbox_stats
    return {"success": True, "stats": get_webhook_inbox_stats()}

class IncomingWebhookMessage(BaseModel):
    message_id: Optional[str] = None
    from_me: bool = False
    phone: str
    jid: Optional[str] = None
    remote_jid_alt: Optional[str] = None
    addressing_mode: Optional[str] = None
    name: Optional[str] = "Paciente"
    text: str = ""
    message_type: str = "text"
    media: Optional[Dict[str, Any]] = None
    timestamp: Optional[int] = None
    raw_message: Optional[Dict[str, Any]] = None

def procesar_agente_ia_background(conversacion_id: str, clean_phone: str, texto: str, remote_jid: Optional[str] = None):
    """
    Ejecuta el Agente IA de Gemini en segundo plano con comprobación de período de gracia (15m),
    emisión de presencia ('Escribiendo...'), filtro rápido de escalamiento y auto-lectura al responder.
    """
    try:
        # 0. Kill-Switch Global
        from app.db import es_bot_activo_globalmente
        if not es_bot_activo_globalmente():
            logger.info(f"[Kill-Switch Central] Bot IA Gemini pausado centralmente en Ajustes. Omitiendo respuesta para conv {conversacion_id}.")
            return

        # 1. Comprobar bloqueo y período de gracia (15 minutos desde el último mensaje de operador humano)
        if conversacion_id and supabase:
            try:
                c_res = supabase.table("conversaciones").select("metadata_json, bot_disabled, updated_at").eq("id", conversacion_id).execute()
                if c_res.data:
                    c_row = c_res.data[0]
                    c_meta = c_row.get("metadata_json") or {}
                    last_human = c_meta.get("ultimo_mensaje_humano_at")
                    bloqueo_manual = bool(c_meta.get("bloqueo_humano_manual", False))

                    # Verificación de Auto-Reactivación por Inactividad
                    from app.services.config_service import load_settings
                    settings = load_settings()
                    handover_cfg = settings.get("bot", {}).get("handover", {})
                    auto_reactivar = handover_cfg.get("auto_reactivacion_inactividad", True)
                    horas_limite = float(handover_cfg.get("tiempo_inactividad_horas", 24))
                    segundos_limite = max(horas_limite * 3600.0, 60.0)

                    tiempo_ref = float(last_human or 0)
                    if not bloqueo_manual and tiempo_ref == 0 and c_row.get("updated_at"):
                        try:
                            dt_upd = datetime.fromisoformat(str(c_row["updated_at"]).replace("Z", "+00:00"))
                            tiempo_ref = dt_upd.timestamp()
                        except Exception:
                            tiempo_ref = 0

                    if c_row.get("bot_disabled"):
                        if not bloqueo_manual and auto_reactivar and tiempo_ref > 0 and (time.time() - tiempo_ref >= segundos_limite):
                            logger.info(f"Auto-reactivando bot por inactividad para conversación {conversacion_id} tras {(time.time() - tiempo_ref)/3600:.1f}h.")
                            c_meta["ultimo_mensaje_humano_at"] = 0
                            c_meta["fallback_strikes"] = 0
                            c_meta["auto_reactivado_at"] = datetime.now(timezone.utc).isoformat()
                            supabase.table("conversaciones").update({
                                "bot_disabled": False,
                                "metadata_json": c_meta
                            }).eq("id", conversacion_id).execute()
                        else:
                            logger.info(f"Bot IA desactivado para conversación {conversacion_id} (manual={bloqueo_manual}). Omitiendo respuesta.")
                            return

                    if last_human and (time.time() - float(last_human) < 900):
                        logger.info(f"Conversación {conversacion_id} en período de gracia de operador humano ({int(time.time() - float(last_human))}s < 900s). Omitiendo respuesta de IA.")
                        return
            except Exception as grace_err:
                logger.warning(f"Error comprobando período de gracia en bot: {grace_err}")

        texto_lower = texto.lower()
        # Filtro rápido de palabras clave para derivación inmediata a operador humano (0ms latencia)
        patron_humano = r'\b(humano|persona|secretaria|operador|asesor|asesora|hablar con alguien|atencion humana|atención personalizada)\b'
        if re.search(patron_humano, texto_lower):
            logger.info(f"Petición explícita de atención humana detectada en '{texto[:40]}'. Escalando...")
            from app.services.tools import escalar_a_operador_humano
            escalar_a_operador_humano(conversacion_id=conversacion_id, motivo="Solicitud expresa del paciente por mensaje", nivel_urgencia="alta")
            whatsapp_manager.enviar_mensaje(
                clean_phone,
                "Te comunico de inmediato con nuestro equipo de atención humana. Un asesor se contactará a la brevedad.",
                conversacion_id=conversacion_id,
                emisor="bot",
                remote_jid=remote_jid
            )
            return

        # Enviar presencia 'composing' (Escribiendo...) hacia WhatsApp mientras Gemini formula la respuesta médica
        target_jid = remote_jid or clean_phone
        whatsapp_manager.enviar_presencia(remote_jid=target_jid, presence="composing")
        try:
            respuesta_agente = procesar_mensaje_agente(conversacion_id=conversacion_id, mensaje_texto_o_paciente_id=texto)
        finally:
            whatsapp_manager.enviar_presencia(remote_jid=target_jid, presence="paused")

        if respuesta_agente:
            whatsapp_manager.enviar_mensaje(clean_phone, respuesta_agente, conversacion_id=conversacion_id, emisor="bot", remote_jid=remote_jid)
            # Auto-lectura de la consulta gestionada 100% por IA (no generar badges falsos a operadores humanos)
            try:
                marcar_mensajes_conversacion_leidos(conversacion_id)
            except Exception as read_err:
                logger.warning(f"Error en auto-lectura por IA para {conversacion_id}: {read_err}")
    except Exception as agent_err:
        logger.error(f"Error procesando respuesta de agente IA en background: {agent_err}")

def unwrap_whatsapp_message(msg_dict: Any) -> Dict[str, Any]:
    """
    Desempaqueta recursivamente mensajes encapsulados de WhatsApp emitidos por dispositivos iOS (iPhone)
    o configuraciones de privacidad (Mensajes Efímeros / Ephemeral, ViewOnce, Documentos con Caption, etc.).
    """
    if not isinstance(msg_dict, dict):
        return {}
    
    current = msg_dict
    for _ in range(10):  # Limitar profundidad para evitar recursión infinita
        if not isinstance(current, dict):
            break
        if "ephemeralMessage" in current and isinstance(current["ephemeralMessage"], dict):
            current = current["ephemeralMessage"].get("message", {})
        elif "viewOnceMessage" in current and isinstance(current["viewOnceMessage"], dict):
            current = current["viewOnceMessage"].get("message", {})
        elif "viewOnceMessageV2" in current and isinstance(current["viewOnceMessageV2"], dict):
            current = current["viewOnceMessageV2"].get("message", {})
        elif "viewOnceMessageV2Extension" in current and isinstance(current["viewOnceMessageV2Extension"], dict):
            current = current["viewOnceMessageV2Extension"].get("message", {})
        elif "documentWithCaptionMessage" in current and isinstance(current["documentWithCaptionMessage"], dict):
            current = current["documentWithCaptionMessage"].get("message", {})
        elif "botInvokeMessage" in current and isinstance(current["botInvokeMessage"], dict):
            current = current["botInvokeMessage"].get("message", {})
        elif "templateMessage" in current and isinstance(current["templateMessage"], dict):
            hydrated = current["templateMessage"].get("hydratedTemplate", {})
            current = hydrated or current["templateMessage"]
        elif "interactiveMessage" in current and isinstance(current["interactiveMessage"], dict):
            body = current["interactiveMessage"].get("body", {})
            if isinstance(body, dict) and "text" in body:
                return {"conversation": body["text"]}
            break
        else:
            break

    return current if isinstance(current, dict) else {}

@app.post("/api/whatsapp/webhook/incoming")
async def receive_incoming_whatsapp_message(
    request: Request, 
    background_tasks: BackgroundTasks,
    _auth: bool = Depends(verify_webhook_secret)
):
    """
    [DEPRECADO] Endpoint residual de Evolution API.
    La plataforma opera oficialmente a través de Meta WhatsApp Cloud API en /api/whatsapp/cloud/webhook.
    Retorna 200 OK inmediatamente sin procesar eventos obsoletos de pasarelas no oficiales.
    """
    try:
        body = await request.json()
    except Exception:
        body = {}

    return {
        "status": "deprecated",
        "provider": "meta_cloud_api_active",
        "message": "Evolution API webhook is deprecated. Events are processed via /api/whatsapp/cloud/webhook"
    }


@app.get("/api/conversaciones")
def get_conversaciones_api(
    incluir_archivadas: bool = True,
    solo_archivadas: Optional[bool] = Query(None),
    limit: int = Query(100, ge=1, le=2000),
    offset: int = Query(0, ge=0),
    q: Optional[str] = Query(None),
    since: Optional[str] = Query(None),
    _actor: str = Depends(_dep_chat_read),
):
    """
    Retorna la lista de conversaciones activas o cerradas/archivadas paginadas,
    con soporte de búsqueda server-side (`q`) y sincronización incremental (`since`).
    """
    return obtener_conversaciones(
        incluir_archivadas=incluir_archivadas,
        solo_archivadas=solo_archivadas,
        limit=limit,
        offset=offset,
        q=q,
        since=since,
    )

@app.get("/api/conversaciones/metricas")
def get_conversaciones_metricas_api(
    usuario_id: Optional[str] = Query(None),
    _actor: str = Depends(_dep_chat_read),
):
    """
    Retorna los contadores en tiempo real para las pestañas de la bandeja de entrada:
    - Mis Chats y Mis No Leídos (si se proporciona usuario_id)
    - Sin Asignar (pacientes en espera de atención humana)
    - Derivados a Humano
    - En Gestión por IA (Bot Activo)
    - Total Activos
    - Resueltos / Archivados
    """
    return obtener_metricas_conversaciones(usuario_id=usuario_id)

@app.get("/api/conversaciones/operadores-activos")
def get_operadores_activos_api(_actor: str = Depends(_dep_chat_read)):
    """
    Retorna la nómina de operadores activos del CRM para poblar el modal de derivación.
    """
    return obtener_operadores_activos()


@app.post("/api/conversaciones/iniciar-rapido")
def iniciar_conversacion_rapida_api(
    request: Request,
    payload: Dict[str, Any] = Body(...),
    actor_name: str = Depends(_dep_chat_write),
):
    """
    Inicia o recupera una conversación de WhatsApp directamente desde el inbox.
    Soporta dos modalidades:
    1. "geclisa_dni": Busca al paciente en Geclisa por DNI (o recibe datos_geclisa previamente consultados),
       lo importa/asegura en Supabase con su Ficha ID y datos clínicos, asegura su número de WhatsApp
       y crea o recupera la conversación.
    2. "telefono_directo": Permite iniciar conversación rápida inmediata con solo el número de celular
       y una referencia/nombre opcional, creando un registro de Lead / Contacto Rápido provisional en Supabase
       sin exigir ficha médica ni DNI de antemano.
    Si se provee 'operador_id', autoasigna la conversación al operador autenticado y desactiva el bot.
    """
    if not supabase:
        raise HTTPException(status_code=500, detail="Base de datos Supabase no conectada.")

    auth_uid = get_authenticated_user_id(request)
    modalidad = payload.get("modalidad", "telefono_directo")
    operador_id = auth_uid if payload.get("operador_id") else None
    operador_nombre = (actor_name or "").strip() or payload.get("operador_nombre")
    primer_mensaje = payload.get("primer_mensaje")

    paciente = None
    ya_existia = False

    if modalidad == "geclisa_dni":
        dni = str(payload.get("dni") or "").strip()
        datos_geclisa = payload.get("datos_geclisa")
        tel_override = payload.get("telefono")

        if not dni and not datos_geclisa:
            raise HTTPException(status_code=400, detail="Debe proporcionar el número de DNI o datos de Geclisa.")

        if not datos_geclisa:
            dni_limpio = "".join(filter(str.isdigit, dni))
            if not dni_limpio:
                raise HTTPException(status_code=400, detail="El DNI proporcionado no es válido.")
            res_dni = geclisa_client.buscar_paciente_por_dni(dni_limpio)
            if not res_dni.get("encontrado"):
                raise HTTPException(status_code=404, detail=res_dni.get("mensaje") or f"No se encontró paciente con DNI {dni_limpio} en Geclisa.")
            datos_geclisa = res_dni

        # Si el usuario suministró un teléfono explícito de WhatsApp, aplicarlo
        if tel_override:
            tel_norm = normalize_phone_number(str(tel_override).strip())
            datos_geclisa["telefono"] = tel_norm
            datos_geclisa["celular"] = tel_norm

        try:
            paciente = crear_o_actualizar_paciente_geclisa(datos_geclisa)
        except Exception as e:
            logger.error(f"Error importando paciente Geclisa en inicio rápido: {e}")
            raise HTTPException(status_code=500, detail=f"Error al registrar paciente de Geclisa: {str(e)}")

    elif modalidad == "telefono_directo":
        raw_tel = payload.get("telefono")
        if not raw_tel:
            raise HTTPException(status_code=400, detail="Debe ingresar un número de teléfono celular.")
        
        tel_norm = normalize_phone_number(str(raw_tel).strip())
        # Validación mínima de longitud (al menos 8 dígitos numéricos)
        digitos = "".join(filter(str.isdigit, tel_norm))
        if len(digitos) < 8:
            raise HTTPException(status_code=400, detail="El número de teléfono ingresado es demasiado corto o inválido.")

        # Verificar si ya existe en CRM
        paciente_existente = get_paciente_by_telefono(tel_norm)
        if paciente_existente:
            paciente = paciente_existente
            ya_existia = True
        else:
            nombre_ref = (payload.get("nombre_referencia") or payload.get("nombre") or "").strip()
            final_nombre = nombre_ref if nombre_ref else f"Contacto {tel_norm[-4:] if len(tel_norm) >= 4 else tel_norm}"
            
            nuevo_pac_data = {
                "telefono": tel_norm,
                "nombre": final_nombre,
                "etapa_clinica": "CONTACTO_RAPIDO",
                "geclisa_ficha_id": None,
                "dni": None
            }
            res_insert = supabase.table("pacientes").insert(nuevo_pac_data).execute()
            if not res_insert.data:
                raise HTTPException(status_code=500, detail="No se pudo crear el contacto rápido en la base de datos.")
            paciente = res_insert.data[0]
            ya_existia = False
    elif modalidad == "paciente_id":
        p_id = str(payload.get("paciente_id") or "").strip()
        if not p_id:
            raise HTTPException(status_code=400, detail="Debe proporcionar el ID del paciente.")
        p_res = supabase.table("pacientes").select("*").eq("id", p_id).execute()
        if not p_res.data:
            raise HTTPException(status_code=404, detail=f"No se encontró paciente con ID {p_id}.")
        paciente = p_res.data[0]
        ya_existia = True

        # Si se envió un teléfono de actualización
        tel_override = payload.get("telefono")
        if tel_override and (not paciente.get("telefono") or str(paciente.get("telefono")).startswith("temp_")):
            tel_norm = normalize_phone_number(str(tel_override).strip())
            supabase.table("pacientes").update({"telefono": tel_norm}).eq("id", p_id).execute()
            paciente["telefono"] = tel_norm
    else:
        raise HTTPException(status_code=400, detail=f"Modalidad desconocida: '{modalidad}'. Use 'geclisa_dni', 'telefono_directo' o 'paciente_id'.")

    if not paciente or not paciente.get("id"):
        raise HTTPException(status_code=500, detail="Error interno al resolver el paciente.")

    # Asegurar o recuperar la conversación
    conv = get_or_create_conversacion(paciente["id"])
    if not conv:
        raise HTTPException(status_code=500, detail="No se pudo obtener o crear la conversación.")

    conv_id = conv["id"]

    # Marcar metadata como iniciada manualmente por operador para que aparezca en el listado de chats
    try:
        c_meta = dict(conv.get("metadata_json") or {})
        c_meta["iniciada_manualmente"] = True
        if operador_id:
            c_meta["iniciada_por_operador_id"] = operador_id
        if operador_nombre:
            c_meta["iniciada_por_operador_nombre"] = operador_nombre
        supabase.table("conversaciones").update({
            "metadata_json": c_meta,
            "updated_at": datetime.now(timezone.utc).isoformat()
        }).eq("id", conv_id).execute()
    except Exception as meta_err:
        logger.warning(f"Error actualizando metadata_json en inicio rápido: {meta_err}")

    # Si estaba archivada, desarchivarla inmediatamente
    if conv.get("archivada"):
        try:
            supabase.table("conversaciones").update({
                "archivada": False,
                "updated_at": datetime.now(timezone.utc).isoformat()
            }).eq("id", conv_id).execute()
        except Exception as unarch_err:
            logger.warning(f"Error desarchivando conversación {conv_id}: {unarch_err}")

    # Si se especificó operador, tomar la conversación
    if operador_id:
        try:
            tomar_conversacion(conv_id, operador_id, operador_nombre)
        except Exception as top_err:
            logger.warning(f"No se pudo autoasignar conversación {conv_id} a {operador_id}: {top_err}")

    # Si viene primer mensaje
    if primer_mensaje and str(primer_mensaje).strip():
        try:
            guardar_mensaje(
                conversacion_id=conv_id,
                emisor="operador",
                contenido=str(primer_mensaje).strip()
            )
        except Exception as msg_err:
            logger.warning(f"No se pudo guardar el primer mensaje en {conv_id}: {msg_err}")

    # Retornar la conversación enriquecida
    try:
        conv_enriquecida = supabase.table("conversaciones").select(
            "id, paciente_id, bot_disabled, archivada, agente_asignado_codigo, asignado_a_usuario_id, estado_gestion, ultimo_mensaje, ultimo_mensaje_at, updated_at, unread_count, metadata_json, pacientes(*)"
        ).eq("id", conv_id).single().execute()
        conv_data = conv_enriquecida.data or conv
    except Exception:
        conv_data = conv
        conv_data["pacientes"] = paciente

    if isinstance(conv_data, dict) and conv_data.get("asignado_a_usuario_id") and not conv_data.get("asignado_a"):
        try:
            op_res = supabase.table("usuarios_perfil").select(
                "id, nombre_completo, email, avatar_url, rol_id"
            ).eq("id", conv_data["asignado_a_usuario_id"]).limit(1).execute()
            if op_res.data:
                conv_data["asignado_a"] = op_res.data[0]
        except Exception as op_err:
            logger.warning(f"No se pudo hidratar asignado_a en iniciar-rapido para {conv_id}: {op_err}")

    return {
        "success": True,
        "ya_existia": ya_existia,
        "mensaje": "Conversación iniciada correctamente." if not ya_existia else "Conversación existente recuperada.",
        "conversacion": conv_data,
        "paciente": paciente
    }


@app.post("/api/conversaciones/{conversacion_id}/tomar")
def tomar_conversacion_api(
    conversacion_id: str,
    request: Request,
    payload: Dict[str, Any] = Body(default={}),
    actor_name: str = Depends(_dep_chat_write),
):
    """
    Autoasigna la conversación al operador logueado (identidad verificada desde JWT) y desactiva el bot.
    """
    usuario_id = get_authenticated_user_id(request)
    usuario_nombre = (actor_name or "").strip() or payload.get("usuario_nombre") or payload.get("nombre_operador")
    res = tomar_conversacion(conversacion_id, usuario_id, usuario_nombre)
    if not res:
        raise HTTPException(status_code=404, detail="No se pudo autoasignar la conversación.")
    return {"success": True, "conversacion": res}

@app.post("/api/conversaciones/{conversacion_id}/derivar")
def derivar_conversacion_api(
    conversacion_id: str,
    payload: Dict[str, Any] = Body(...),
    actor_name: str = Depends(_dep_chat_write),
):
    """
    Reasigna la conversación a otro operador con nota interna de traspaso.
    """
    nuevo_usuario_id = payload.get("nuevo_usuario_id")
    if not nuevo_usuario_id:
        raise HTTPException(status_code=400, detail="nuevo_usuario_id es requerido para derivar.")
    nota_traspaso = payload.get("nota_traspaso")
    origen_nombre = (actor_name or "").strip() or payload.get("origen_nombre")
    destino_nombre = payload.get("destino_nombre")
    res = derivar_conversacion(
        conversacion_id=conversacion_id,
        nuevo_usuario_id=nuevo_usuario_id,
        nota_traspaso=nota_traspaso,
        origen_nombre=origen_nombre,
        destino_nombre=destino_nombre
    )
    if not res:
        raise HTTPException(status_code=404, detail="No se pudo derivar la conversación.")
    return {"success": True, "conversacion": res}

@app.post("/api/conversaciones/{conversacion_id}/finalizar")
def finalizar_conversacion_api(
    conversacion_id: str,
    payload: Dict[str, Any] = Body(default={}),
    actor_name: str = Depends(_dep_chat_write),
):
    """
    Marca la conversación como resuelta, archiva el hilo y reactiva inmediatamente el Bot IA.
    """
    usuario_nombre = (actor_name or "").strip() or payload.get("usuario_nombre")
    res = finalizar_conversacion(conversacion_id, usuario_nombre)
    if not res:
        raise HTTPException(status_code=404, detail="No se pudo finalizar la conversación.")
    return {"success": True, "conversacion": res}

@app.post("/api/conversaciones/{conversacion_id}/resolver-urgencia")
def resolver_urgencia_postquirurgica_api(
    conversacion_id: str,
    payload: Dict[str, Any] = Body(default={}),
    actor_name: str = Depends(_dep_chat_write),
):
    """
    Marca la alerta de urgencia postquirúrgica como atendida por el médico/operador,
    limpia el estado de alta prioridad y registra la auditoría clínica en los mensajes.
    """
    try:
        usuario_nombre = (actor_name or "").strip() or payload.get("usuario_nombre") or "Médico Cirujano"
        ahora_iso = datetime.now(timezone.utc).isoformat()
        
        # Leer metadata actual
        c_res = supabase.table("conversaciones").select("metadata_json").eq("id", conversacion_id).single().execute()
        meta = (c_res.data.get("metadata_json") or {}) if c_res.data else {}
        meta["urgencia_resuelta"] = True
        meta["urgencia_resuelta_at"] = ahora_iso
        meta["urgencia_resuelta_por"] = usuario_nombre
        meta["urgencia_postquirurgica"] = False
        
        # Actualizar estado_gestion a EN_GESTION
        up_res = supabase.table("conversaciones").update({
            "estado_gestion": "EN_GESTION",
            "metadata_json": meta,
            "updated_at": ahora_iso
        }).eq("id", conversacion_id).execute()
        
        # Registrar nota interna
        supabase.table("mensajes").insert({
            "conversacion_id": conversacion_id,
            "emisor": "sistema",
            "contenido": f"✅ [URGENCIA POSTQUIRÚRGICA ATENDIDA / RESUELTA]\nEl caso fue evaluado y atendido por {usuario_nombre}. La alerta prioritaria ha sido desactivada.",
            "metadata_json": {
                "tipo": "resolucion_urgencia_postquirurgica",
                "resuelta_por": usuario_nombre,
                "resuelta_at": ahora_iso
            }
        }).execute()
        
        return {"success": True, "conversacion": up_res.data[0] if up_res.data else {}}
    except Exception as e:
        logger.error(f"Error resolviendo urgencia {conversacion_id}: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/conversaciones/{conversacion_id}/archivar")
def archivar_conversacion_api(
    conversacion_id: str,
    payload: Dict[str, Any] = Body(...),
    _actor: str = Depends(_dep_chat_write),
):
    """
    Marca una conversación como archivada / resuelta o la restaura a activa.
    """
    archivada = payload.get("archivada", True)
    logger.info(f"Cambiando estado archivada en conversación {conversacion_id} a {archivada}")
    res = archivar_conversacion(conversacion_id, archivada)
    if not res:
        raise HTTPException(status_code=404, detail="No se pudo actualizar el estado de la conversación.")
    return {"success": True, "conversacion": res}

@app.get("/api/conversaciones/{conversacion_id}/mensajes")
def get_mensajes_conversacion_api(
    conversacion_id: str,
    limit: Optional[int] = Query(None, ge=1, le=200),
    before: Optional[str] = Query(None),
    before_id: Optional[str] = Query(None),
    paginated: bool = Query(False),
    _actor: str = Depends(_dep_chat_read),
):
    """
    Retorna mensajes de una conversación (completo por compatibilidad o paginado Tail-First con `paginated=true`).
    """
    return obtener_mensajes_conversacion(
        conversacion_id,
        limit=limit,
        before=before,
        before_id=before_id,
        paginated=paginated,
    )

@app.post("/api/conversaciones/{conversacion_id}/leer")
def marcar_conversacion_leida_api(
    conversacion_id: str,
    _actor: str = Depends(_dep_chat_write),
):
    """
    Marca los mensajes entrantes del paciente como leídos por el operador
    y emite el recibo de lectura (doble tilde azul) a WhatsApp.
    """
    try:
        res = marcar_mensajes_conversacion_leidos(conversacion_id)
        w_ids = res.get("whatsapp_message_ids", [])
        telefono = res.get("telefono")

        if w_ids:
            whatsapp_manager.marcar_como_leido(
                telefono_o_jid=telefono or "",
                message_ids=w_ids,
                conversacion_id=conversacion_id
            )

        return {"success": True, "mensajes_marcados": len(w_ids)}
    except Exception as e:
        logger.error(f"Error marcando conversación {conversacion_id} como leída: {e}")
        return {"success": False, "error": str(e)}

class PresenceRequest(BaseModel):
    presence: str = "composing"  # "composing" o "paused"

@app.post("/api/conversaciones/{conversacion_id}/presencia")
def enviar_presencia_conversacion_api(
    conversacion_id: str,
    payload: PresenceRequest,
    _actor: str = Depends(_dep_chat_write),
):
    """
    Emite el estado 'Escribiendo...' ('composing') o 'En pausa' ('paused') hacia WhatsApp
    mientras el operador redacta en la interfaz web del CRM.
    """
    try:
        active_lid = get_active_jid_for_paciente_o_conversacion(conversacion_id=conversacion_id)
        if active_lid:
            ok = whatsapp_manager.enviar_presencia(remote_jid=active_lid, presence=payload.presence)
            return {"success": ok}
        return {"success": False, "reason": "no_active_jid"}
    except Exception as e:
        return {"success": False, "error": str(e)}

@app.post("/api/conversaciones/{conversacion_id}/marcar-no-leido")
def marcar_conversacion_no_leida_api(
    conversacion_id: str,
    _actor: str = Depends(_dep_chat_write),
):
    """
    Marca una conversación como no leída por el operador para dejarla pendiente de atención.
    """
    if not supabase:
        raise HTTPException(status_code=500, detail="Base de datos no disponible")
    try:
        res = supabase.table("conversaciones").select("id, metadata_json").eq("id", conversacion_id).execute()
        if not res.data:
            raise HTTPException(status_code=404, detail="Conversación no encontrada")
        
        meta = res.data[0].get("metadata_json") or {}
        meta["manual_unread"] = True
        
        supabase.table("conversaciones").update({
            "unread_count": 1,
            "metadata_json": meta
        }).eq("id", conversacion_id).execute()

        return {"success": True, "unread_count": 1}
    except Exception as e:
        logger.error(f"Error marcando conversación {conversacion_id} como no leída: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/conversaciones/{conversacion_id}/fijar")
def fijar_conversacion_api(
    conversacion_id: str,
    payload: Dict[str, Any] = Body(...),
    _actor: str = Depends(_dep_chat_write),
):
    """
    Fija o desfija una conversación para que aparezca prioritariamente al tope de la lista.
    """
    if not supabase:
        raise HTTPException(status_code=500, detail="Base de datos no disponible")
    try:
        fijada = payload.get("fijada", True)
        res = supabase.table("conversaciones").select("id, metadata_json").eq("id", conversacion_id).execute()
        if not res.data:
            raise HTTPException(status_code=404, detail="Conversación no encontrada")
        
        meta = res.data[0].get("metadata_json") or {}
        meta["is_pinned"] = fijada

        supabase.table("conversaciones").update({
            "metadata_json": meta
        }).eq("id", conversacion_id).execute()

        return {"success": True, "is_pinned": fijada}
    except Exception as e:
        logger.error(f"Error fijando conversación {conversacion_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.delete("/api/conversaciones/{conversacion_id}")
def eliminar_conversacion_api(
    conversacion_id: str,
    _actor: str = Depends(_dep_chat_delete),
):
    """
    Elimina una conversación y sus mensajes asociados del CRM.
    """
    if not supabase:
        raise HTTPException(status_code=500, detail="Base de datos no disponible")
    try:
        supabase.table("mensajes").delete().eq("conversacion_id", conversacion_id).execute()
        supabase.table("conversaciones").delete().eq("id", conversacion_id).execute()
        return {"success": True, "conversacion_id": conversacion_id}
    except Exception as e:
        logger.error(f"Error eliminando conversación {conversacion_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/mensajes/{mensaje_id}/transcribir")
def transcribir_mensaje_api(
    mensaje_id: str,
    _actor: str = Depends(_dep_chat_write),
):
    """
    Transcribe un mensaje de audio bajo demanda utilizando Google Gemini Multimodal.
    Retorna el texto transcripto y lo almacena en metadata_json.transcripcion del mensaje.
    """
    if not supabase:
        raise HTTPException(status_code=500, detail="Base de datos Supabase no configurada.")
    
    try:
        res = supabase.table("mensajes").select("*").eq("id", mensaje_id).execute()
        if not res.data:
            raise HTTPException(status_code=404, detail="Mensaje no encontrado.")
        
        msg = res.data[0]
        meta = msg.get("metadata_json") or {}
        if isinstance(meta, str):
            import json
            meta = json.loads(meta)

        # Si ya está transcripto, retornar directamente
        if meta.get("transcripcion") and str(meta.get("transcripcion")).strip():
            return {
                "success": True,
                "transcripcion": meta.get("transcripcion"),
                "mensaje_id": mensaje_id,
                "cached": True
            }

        audio_url = meta.get("media_url") or meta.get("relative_url")
        if not audio_url:
            raise HTTPException(status_code=400, detail="El mensaje no contiene una URL de audio válida.")

        # Si la URL es relativa y apunta a static
        if not audio_url.startswith("http"):
            audio_url = f"http://localhost:8000/{audio_url.lstrip('/')}"

        logger.info(f"Iniciando transcripción de audio para mensaje {mensaje_id}...")
        texto_transcrito = transcribir_audio_con_gemini(audio_url)
        
        # Persistir en la base de datos
        guardar_transcripcion_mensaje(mensaje_id, texto_transcrito)

        return {
            "success": True,
            "transcripcion": texto_transcrito,
            "mensaje_id": mensaje_id,
            "cached": False
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error procesando transcripción de audio: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Error al transcribir el audio con Gemini: {str(e)}")

@app.post("/api/mantenimiento/purgar-media")
def purgar_media_api(dias: int = 30, dry_run: bool = False):
    """
    Ejecuta la purga de archivos multimedia antiguos (> 30 días) en Supabase Storage
    auto-transcribiendo los audios previos con Gemini para preservar su contenido textual.
    """
    logger.info(f"Endpoint de mantenimiento invocado: purga con retención de {dias} días (dry_run={dry_run})")
    return purgar_archivos_antiguos(dias_retencion=dias, dry_run=dry_run)

@app.get("/api/mantenimiento/estadisticas-storage")
def estadisticas_storage_api():
    """
    Retorna métricas de archivos almacenados, espacio utilizado y conteo de audios transcriptos.
    """
    return obtener_estadisticas_storage()

@app.post("/api/whatsapp/send-message")
def send_message_api(
    request: Request,
    payload: SendMessageRequest,
    actor_name: str = Depends(_dep_chat_write),
):
    """
    Envía un mensaje de texto directamente al WhatsApp real del paciente o lo guarda como NOTA INTERNA privada del equipo.
    """
    auth_uid = get_authenticated_user_id(request)
    effective_user_id = auth_uid
    effective_user_name = (actor_name or "").strip() or payload.usuario_nombre
    texto_final = (payload.mensaje or payload.message or "").strip()
    if not texto_final:
        raise HTTPException(status_code=400, detail="El contenido del mensaje no puede estar vacío.")

    # 1. NOTA INTERNA (Solo visible en el CRM, NUNCA se envía al paciente por WhatsApp)
    if payload.is_internal_note:
        logger.info(f"Registrando nota interna en conversación {payload.conversacion_id}")
        autor_nombre = effective_user_name or "Operador Humano"
        meta = {
            "is_internal_note": True,
            "tipo": "nota_interna",
            "autor": autor_nombre,
            "operador_id": effective_user_id
        }
        msg = guardar_mensaje(
            conversacion_id=payload.conversacion_id,
            emisor="operador",
            contenido=texto_final,
            metadata_json=meta
        )

        caso_autoasignado = False
        if payload.conversacion_id and effective_user_id and supabase:
            try:
                c_check = supabase.table("conversaciones").select("asignado_a_usuario_id, estado_gestion").eq("id", payload.conversacion_id).execute()
                if c_check.data:
                    c_row = c_check.data[0]
                    if not c_row.get("asignado_a_usuario_id") or c_row.get("estado_gestion") == "SIN_ASIGNAR":
                        tomar_conversacion(payload.conversacion_id, effective_user_id, autor_nombre)
                        caso_autoasignado = True
            except Exception as e_tomar:
                logger.warning(f"Error al autoasignar conversación en nota interna: {e_tomar}")

        return {
            "success": True,
            "is_internal_note": True,
            "guardado_db": True,
            "mensaje": msg,
            "caso_autoasignado": caso_autoasignado
        }

    # 2. MENSAJE SALIENTE A WHATSAPP
    telefono_raw = (payload.telefono or payload.phone or "").strip()
    telefono_final = normalize_phone_number(telefono_raw) if telefono_raw else ""
    conversacion_id = payload.conversacion_id
    paciente_id = payload.paciente_id

    # A. Resolver conversacion_id si se pasó paciente_id
    if not conversacion_id and paciente_id:
        try:
            conv = get_or_create_conversacion(paciente_id)
            if conv:
                conversacion_id = conv.get("id")
        except Exception as e:
            logger.warning(f"No se pudo obtener/crear conversación para paciente {paciente_id}: {e}")

    # B. Resolver conversacion_id si se pasó teléfono
    if not conversacion_id and telefono_final:
        try:
            pac = get_paciente_by_telefono(telefono_final)
            if not pac and paciente_id and supabase:
                p_resp = supabase.table("pacientes").select("*").eq("id", paciente_id).execute()
                if p_resp.data:
                    pac = p_resp.data[0]
            if pac:
                conv = get_or_create_conversacion(pac["id"])
                if conv:
                    conversacion_id = conv.get("id")
                    if not paciente_id:
                        paciente_id = pac["id"]
        except Exception as e:
            logger.warning(f"No se pudo resolver conversación por teléfono {telefono_final}: {e}")

    # C. Recuperar y normalizar teléfono si faltaba
    if not telefono_final and conversacion_id:
        try:
            if supabase:
                conv_data = supabase.table("conversaciones").select("paciente_id, pacientes(telefono)").eq("id", conversacion_id).execute()
                if conv_data.data and len(conv_data.data) > 0:
                    p_data = conv_data.data[0].get("pacientes")
                    raw_tel = None
                    if isinstance(p_data, list) and len(p_data) > 0:
                        raw_tel = p_data[0].get("telefono")
                    elif isinstance(p_data, dict):
                        raw_tel = p_data.get("telefono")
                    if raw_tel:
                        telefono_final = normalize_phone_number(raw_tel)
        except Exception as e:
            logger.warning(f"No se pudo recuperar teléfono por conversación {conversacion_id}: {e}")

    if not telefono_final and paciente_id:
        try:
            if supabase:
                pac_res = supabase.table("pacientes").select("telefono").eq("id", paciente_id).execute()
                if pac_res.data and len(pac_res.data) > 0:
                    raw_tel = pac_res.data[0].get("telefono")
                    if raw_tel:
                        telefono_final = normalize_phone_number(raw_tel)
        except Exception as e:
            logger.warning(f"No se pudo recuperar teléfono por paciente_id {payload.paciente_id}: {e}")

    if not telefono_final:
        raise HTTPException(status_code=400, detail="Debe especificar un número de teléfono de destino válido.")

    logger.info(f"Enviando mensaje saliente a {telefono_final} [operador] (conversacion_id: {conversacion_id})")
    result = whatsapp_manager.enviar_mensaje(
        telefono_o_jid=telefono_final,
        texto=texto_final,
        conversacion_id=conversacion_id,
        emisor="operador",
        quoted_message_id=payload.quoted_message_id,
        quoted_message_data=payload.quoted_message_data,
        usuario_id=effective_user_id,
        usuario_nombre=effective_user_name
    )
    if "error" in result:
        raise HTTPException(status_code=400, detail=result["error"])

    # Registrar marca de tiempo del operador para activar el período de gracia de 15 minutos en el Bot IA,
    # auto-asignar la conversación si estaba sin asignar,
    # y asegurar que la conversación se desarchive automáticamente si el operador responde en un chat cerrado
    caso_autoasignado = False
    if conversacion_id and supabase:
        try:
            c_res = supabase.table("conversaciones").select("metadata_json, archivada, estado_gestion, asignado_a_usuario_id").eq("id", conversacion_id).execute()
            if c_res.data:
                conv_row = c_res.data[0]
                c_meta = conv_row.get("metadata_json") or {}
                c_meta["ultimo_mensaje_humano_at"] = time.time()
                c_meta["bloqueo_humano_manual"] = True
                c_meta["modo_atencion"] = "humano"
                upd_conv: Dict[str, Any] = {
                    "metadata_json": c_meta,
                    "bot_disabled": True
                }

                # Auto-asignación inteligente: Si no tiene operador asignado o está SIN_ASIGNAR, auto-asignar a quien respondió
                if effective_user_id and (not conv_row.get("asignado_a_usuario_id") or conv_row.get("estado_gestion") == "SIN_ASIGNAR"):
                    tomar_conversacion(conversacion_id, effective_user_id, effective_user_name)
                    caso_autoasignado = True
                else:
                    if conv_row.get("archivada") or conv_row.get("estado_gestion") == "RESUELTO":
                        upd_conv["archivada"] = False
                        upd_conv["estado_gestion"] = "EN_GESTION" if conv_row.get("asignado_a_usuario_id") else "SIN_ASIGNAR"
                    supabase.table("conversaciones").update(upd_conv).eq("id", conversacion_id).execute()
        except Exception as grace_upd_err:
            logger.warning(f"Error actualizando estado de conversación tras mensaje de operador: {grace_upd_err}")

    if isinstance(result, dict):
        result["caso_autoasignado"] = caso_autoasignado
    return result

@app.post("/api/whatsapp/forward-message")
def forward_message_api(
    payload: ForwardMessageRequest,
    _actor: str = Depends(_dep_chat_write),
):
    """
    Reenvía un mensaje existente hacia una o varias conversaciones destino.
    Soporta texto libre y archivos multimedia (imágenes, documentos, audios).
    Si la ventana de 24h está abierta en la conversación destino, envía el mensaje por WhatsApp.
    Si está cerrada, lo asienta como Nota Interna privada (si como_nota_interna_si_cerrada=True).
    """
    if not supabase:
        raise HTTPException(status_code=500, detail="Base de datos Supabase no conectada.")

    if not payload.mensaje_id:
        raise HTTPException(status_code=400, detail="Debe especificar el ID del mensaje a reenviar.")

    if not payload.conversaciones_destino_ids:
        raise HTTPException(status_code=400, detail="Debe seleccionar al menos una conversación destino.")

    # 1. Recuperar mensaje original
    m_res = supabase.table("mensajes").select("*").eq("id", payload.mensaje_id).execute()
    if not m_res.data or len(m_res.data) == 0:
        raise HTTPException(status_code=404, detail="Mensaje original no encontrado en la base de datos.")

    msg_orig = m_res.data[0]
    contenido_orig = (msg_orig.get("contenido") or "").strip()
    meta_orig = msg_orig.get("metadata_json") or {}

    media_url = meta_orig.get("media_url")
    media_tipo = meta_orig.get("tipo") or "document"
    file_name = meta_orig.get("file_name") or ""
    caption = meta_orig.get("caption") or contenido_orig or ""

    destinos_resultados = []

    for dest_conv_id in payload.conversaciones_destino_ids:
        try:
            # Obtener conversación destino y paciente
            c_res = supabase.table("conversaciones").select("id, paciente_id, metadata_json, pacientes(id, nombre, telefono)").eq("id", dest_conv_id).execute()
            if not c_res.data or len(c_res.data) == 0:
                destinos_resultados.append({
                    "conversacion_id": dest_conv_id,
                    "success": False,
                    "error": "Conversación destino no encontrada"
                })
                continue

            c_row = c_res.data[0]
            p_data = c_row.get("pacientes") or {}
            if isinstance(p_data, list) and len(p_data) > 0:
                p_data = p_data[0]
            elif not isinstance(p_data, dict):
                p_data = {}

            paciente_id = c_row.get("paciente_id")
            paciente_nombre = p_data.get("nombre") or "Paciente"

            # Resolver teléfono destino (priorizar wa_chat_id de patient_conversations)
            tel_dest = None
            try:
                pc_res = supabase.table("patient_conversations").select("wa_chat_id").eq("paciente_id", paciente_id).execute()
                if pc_res.data and len(pc_res.data) > 0 and pc_res.data[0].get("wa_chat_id"):
                    tel_dest = pc_res.data[0].get("wa_chat_id")
            except Exception:
                pass

            if not tel_dest:
                tel_dest = p_data.get("telefono")

            clean_tel_dest = normalize_phone_number(tel_dest) if tel_dest else ""

            # Verificar ventana de 24 horas
            win_info = check_patient_24h_window(paciente_id, clean_tel_dest) if clean_tel_dest else {"is_open": False}
            ventana_abierta = win_info.get("is_open", False)

            if ventana_abierta and clean_tel_dest:
                # Caso A: Ventana de 24h abierta -> Enviar a WhatsApp real
                if media_url:
                    disp_res = whatsapp_manager.enviar_multimedia(
                        telefono=clean_tel_dest,
                        media_url=media_url,
                        media_type=media_tipo,
                        caption=caption,
                        filename=file_name,
                        conversacion_id=dest_conv_id
                    )

                    if "error" in disp_res and not disp_res.get("enviado_real", False) and not disp_res.get("success", False):
                        destinos_resultados.append({
                            "conversacion_id": dest_conv_id,
                            "paciente_nombre": paciente_nombre,
                            "telefono": clean_tel_dest,
                            "success": False,
                            "error": disp_res.get("error", "Error enviando multimedia a WhatsApp"),
                            "ventana_24h": "ABIERTA"
                        })
                        continue

                    wamid = disp_res.get("wamid") or disp_res.get("message_id")
                    meta_fwd = {
                        **meta_orig,
                        "tipo": media_tipo,
                        "media_url": media_url,
                        "file_name": file_name,
                        "caption": caption or "",
                        "wamid": wamid,
                        "whatsapp_message_id": wamid,
                        "es_reenviado": True,
                        "reenviado_desde_mensaje_id": payload.mensaje_id,
                        "operador_nombre": payload.usuario_nombre,
                        "operador_id": payload.usuario_id,
                        "delivery_status": "enviado",
                        "provider": disp_res.get("provider", "meta_cloud_api")
                    }
                    msg_guardado = guardar_mensaje(
                        conversacion_id=dest_conv_id,
                        emisor="operador",
                        contenido=caption or contenido_orig or (f"[{file_name}]" if file_name else f"[{media_tipo.upper()}]"),
                        whatsapp_message_id=wamid,
                        metadata_json=meta_fwd
                    )

                    destinos_resultados.append({
                        "conversacion_id": dest_conv_id,
                        "paciente_nombre": paciente_nombre,
                        "telefono": clean_tel_dest,
                        "success": True,
                        "tipo_envio": "WHATSAPP_REAL",
                        "ventana_24h": "ABIERTA",
                        "mensaje_id": msg_guardado.get("id") if msg_guardado else None
                    })
                else:
                    disp_res = whatsapp_manager.enviar_mensaje(
                        telefono_o_jid=clean_tel_dest,
                        texto=contenido_orig,
                        conversacion_id=dest_conv_id,
                        emisor="operador",
                        usuario_id=payload.usuario_id,
                        usuario_nombre=payload.usuario_nombre
                    )

                    # Marcar metadata_json con es_reenviado
                    msg_creado = disp_res.get("mensaje") or {}
                    if msg_creado and msg_creado.get("id"):
                        m_id_new = msg_creado.get("id")
                        meta_new = msg_creado.get("metadata_json") or {}
                        meta_new["es_reenviado"] = True
                        meta_new["reenviado_desde_mensaje_id"] = payload.mensaje_id
                        meta_new["operador_nombre"] = payload.usuario_nombre
                        meta_new["operador_id"] = payload.usuario_id
                        supabase.table("mensajes").update({"metadata_json": meta_new}).eq("id", m_id_new).execute()

                    destinos_resultados.append({
                        "conversacion_id": dest_conv_id,
                        "paciente_nombre": paciente_nombre,
                        "telefono": clean_tel_dest,
                        "success": True,
                        "tipo_envio": "WHATSAPP_REAL",
                        "ventana_24h": "ABIERTA",
                        "mensaje_id": msg_creado.get("id") if msg_creado else None
                    })
            else:
                # Caso B: Ventana de 24h cerrada o sin teléfono
                if payload.como_nota_interna_si_cerrada:
                    # Guardar como Nota Interna privada
                    meta_nota = {
                        **meta_orig,
                        "is_internal_note": True,
                        "tipo": "nota_interna",
                        "es_reenviado": True,
                        "reenviado_desde_mensaje_id": payload.mensaje_id,
                        "operador_nombre": payload.usuario_nombre,
                        "operador_id": payload.usuario_id,
                        "motivo_nota": "Mensaje reenviado registrado como nota interna por ventana 24h vencida"
                    }
                    nota_guardada = guardar_mensaje(
                        conversacion_id=dest_conv_id,
                        emisor="operador",
                        contenido=f"↗️ [Reenviado]\n{contenido_orig}" if contenido_orig else "↗️ [Archivo Reenviado]",
                        metadata_json=meta_nota
                    )
                    destinos_resultados.append({
                        "conversacion_id": dest_conv_id,
                        "paciente_nombre": paciente_nombre,
                        "telefono": clean_tel_dest,
                        "success": True,
                        "tipo_envio": "NOTA_INTERNA",
                        "ventana_24h": "CERRADA",
                        "mensaje_id": nota_guardada.get("id") if nota_guardada else None
                    })
                else:
                    destinos_resultados.append({
                        "conversacion_id": dest_conv_id,
                        "paciente_nombre": paciente_nombre,
                        "telefono": clean_tel_dest,
                        "success": False,
                        "error": "Ventana de 24 horas cerrada y no se configuró envío como nota interna",
                        "ventana_24h": "CERRADA"
                    })

            # Actualizar último mensaje de la conversación destino únicamente si el reenvío fue exitoso
            if destinos_resultados and destinos_resultados[-1].get("success"):
                preview_txt = (contenido_orig[:40] + "...") if len(contenido_orig) > 40 else contenido_orig
                if not preview_txt and media_url:
                    preview_txt = f"[{file_name or media_tipo}]"
                now_iso = datetime.now(timezone.utc).isoformat()
                supabase.table("conversaciones").update({
                    "ultimo_mensaje": f"↗️ Reenviado: {preview_txt}",
                    "ultimo_mensaje_at": now_iso,
                    "updated_at": now_iso
                }).eq("id", dest_conv_id).execute()

        except Exception as dest_err:
            logger.error(f"Error reenviando mensaje a conversación {dest_conv_id}: {dest_err}")
            destinos_resultados.append({
                "conversacion_id": dest_conv_id,
                "success": False,
                "error": str(dest_err)
            })

    return {
        "success": True,
        "total_destinos": len(payload.conversaciones_destino_ids),
        "enviados": sum(1 for d in destinos_resultados if d.get("success")),
        "resultados": destinos_resultados
    }

@app.post("/api/mensajes/{mensaje_id}/reaccionar")
def reaccionar_mensaje_api(
    mensaje_id: str,
    payload: ReactMessageRequest,
    _actor: str = Depends(_dep_chat_write),
):
    """
    Envía una reacción de emoji a un mensaje por WhatsApp y actualiza Supabase.
    """
    if not supabase:
        raise HTTPException(status_code=500, detail="Base de datos no disponible")

    res = supabase.table("mensajes").select("id, emisor, whatsapp_message_id, conversacion_id, metadata_json").eq("id", mensaje_id).execute()
    if not res.data or len(res.data) == 0:
        raise HTTPException(status_code=404, detail="Mensaje no encontrado")

    msg = res.data[0]
    wa_msg_id = msg.get("whatsapp_message_id")
    conv_id = msg.get("conversacion_id")
    meta = msg.get("metadata_json") or {}
    
    if wa_msg_id and not meta.get("is_internal_note"):
        active_jid = meta.get("dispatched_jid")
        if not active_jid:
            active_jid = get_active_jid_for_paciente_o_conversacion(conversacion_id=conv_id)
        
        if active_jid:
            whatsapp_manager.enviar_reaccion(
                message_id=wa_msg_id,
                remote_jid=str(active_jid),
                emoji=payload.emoji,
                from_me=(msg.get("emisor") == "operador")
            )

    reactions = meta.get("reactions") or []
    reactions = [r for r in reactions if r.get("emisor") != "operador"]
    if payload.emoji:
        reactions.append({
            "emisor": "operador",
            "emoji": payload.emoji,
            "created_at": datetime.now().isoformat()
        })
    meta["reactions"] = reactions

    supabase.table("mensajes").update({"metadata_json": meta}).eq("id", mensaje_id).execute()
    return {"success": True, "reactions": reactions, "mensaje_id": mensaje_id}

@app.delete("/api/mensajes/{mensaje_id}")
def eliminar_mensaje_api(
    mensaje_id: str,
    _actor: str = Depends(_dep_chat_delete),
):
    """
    Elimina un mensaje del chat en el CRM.
    Ignora IDs temporales optimistas (ej. temp_...) que aún no existen en Postgres.
    """
    if not supabase:
        raise HTTPException(status_code=500, detail="Base de datos no disponible")

    if not is_valid_uuid(mensaje_id):
        return {"success": True, "mensaje_id": mensaje_id, "skipped": True}

    supabase.table("mensajes").delete().eq("id", mensaje_id).execute()
    return {"success": True, "mensaje_id": mensaje_id}

@app.get("/api/whatsapp/chequeo-canal")
def chequeo_canal_whatsapp_api(telefono: str):
    """
    Inspecciona en tiempo real el canal activo, el paciente, la conversación y el estado onWhatsApp para un número telefónico.
    """
    clean_tel = normalize_phone_number(telefono) if telefono else ""
    if not clean_tel:
        raise HTTPException(status_code=400, detail="Debe especificar un número de teléfono.")

    paciente = get_paciente_by_telefono(clean_tel)
    conversacion = None
    active_remote_jid = None
    if paciente and supabase:
        try:
            c_resp = supabase.table("conversaciones").select("*").eq("paciente_id", paciente["id"]).execute()
            if c_resp.data and len(c_resp.data) > 0:
                conversacion = c_resp.data[0]
                active_remote_jid = (conversacion.get("metadata_json") or {}).get("active_remote_jid")
        except Exception:
            pass

    # Consultar estado en pasarela Node.js
    node_status = {}
    try:
        r = httpx.get(f"{whatsapp_manager.service_url}/channel-check?phone={clean_tel}", timeout=4.0)
        if r.status_code == 200:
            node_status = r.json()
    except Exception as err:
        node_status = {"error": str(err)}

    return {
        "telefono_solicitado": telefono,
        "telefono_normalizado": clean_tel,
        "paciente": paciente,
        "conversacion_id": conversacion.get("id") if conversacion else None,
        "active_remote_jid_en_db": active_remote_jid,
        "gateway_node": node_status
    }

# ====================================================================
# ENDPOINTS COPILOTO DE IA (GEMINI)
# ====================================================================

@app.post("/api/chat/copilot/sugerir")
def copilot_sugerir_api(payload: CopilotSugerirRequest):
    """
    Genera una sugerencia de respuesta redactada con Gemini basada en el historial del chat y la ficha clínica.
    """
    msgs = payload.historial or []
    contexto = payload.contexto_paciente or {}
    
    if payload.conversacion_id and (not msgs or not contexto):
        try:
            if not msgs:
                msgs = obtener_mensajes_conversacion(payload.conversacion_id)
            if payload.paciente_id and not contexto:
                contexto = get_paciente_contexto_360(payload.paciente_id)
        except Exception as err:
            logger.warning(f"Error cargando contexto para copilot sugerir: {err}")

    sugerencia = sugerir_respuesta_copilot(msgs, contexto)
    return {"success": True, "sugerencia": sugerencia}

@app.post("/api/chat/copilot/mejorar")
def copilot_mejorar_api(payload: CopilotMejorarRequest):
    """
    Mejora la redacción, tono, calidez y ortografía de un borrador de mensaje.
    """
    mejorado = mejorar_redaccion_copilot(payload.texto)
    return {"success": True, "texto_mejorado": mejorado}

@app.post("/api/chat/copilot/resumir")
def copilot_resumir_api(payload: CopilotResumirRequest):
    """
    Genera un resumen ejecutivo en 3 puntos clave de la conversación médica/administrativa.
    """
    msgs = payload.historial or []
    if payload.conversacion_id and not msgs:
        try:
            msgs = obtener_mensajes_conversacion(payload.conversacion_id)
        except Exception as err:
            logger.warning(f"Error cargando mensajes para copilot resumir: {err}")

    resumen = resumir_conversacion_copilot(msgs)
    return {"success": True, "resumen": resumen}

@app.post("/api/whatsapp/send-test")
def send_test_message(
    payload: TestMessageRequest,
    _actor: str = Depends(_dep_wa_admin),
):
    """
    Envía un mensaje de prueba al teléfono indicado para verificar la conexión activa.
    """
    logger.info(f"Enviando mensaje de prueba a {payload.telefono}")
    result = whatsapp_manager.enviar_mensaje(
        telefono_o_jid=payload.telefono,
        texto=payload.mensaje or "Mensaje de prueba desde MedCRM"
    )
    if "error" in result and not result.get("guardado_db"):
        raise HTTPException(status_code=400, detail=result["error"])
    return result

@app.post("/api/whatsapp/send-media")
async def send_media_api(
    file: UploadFile = File(...),
    telefono: str = Form(...),
    conversacion_id: Optional[str] = Form(None),
    caption: Optional[str] = Form(""),
    usuario_id: Optional[str] = Form(None),
    usuario_nombre: Optional[str] = Form(None),
    _actor: str = Depends(_dep_chat_write),
):
    """
    Envía un archivo multimedia (imagen, PDF, estudio médico) al WhatsApp del paciente
    y lo almacena con metadatos estructurados en Supabase.
    """
    logger.info(f"API: Enviando archivo {file.filename} a {telefono} (conversacion_id: {conversacion_id})")
    try:
        content = await file.read()
        mime_type = file.content_type or "application/octet-stream"
        raw_original_name = file.filename or "archivo"
        # Sanitizar nombre para almacenamiento y URLs seguras sin espacios ni caracteres conflictivos
        clean_ext = os.path.splitext(raw_original_name)[1]
        clean_base = re.sub(r'[^a-zA-Z0-9_-]+', '_', os.path.splitext(raw_original_name)[0]).strip('_') or "adjunto"
        original_name = f"{clean_base}{clean_ext}"
        
        subfolder = "images" if "image" in mime_type else "documents"
        tipo = "imagen" if "image" in mime_type else "audio" if "audio" in mime_type else "documento"
        media_type_baileys = "image" if "image" in mime_type else "audio" if "audio" in mime_type else "document"

        # Guardar en almacenamiento estático y Supabase Storage canónico
        saved = media_service.save_media_bytes(
            data=content,
            subfolder=subfolder,
            mime_type=mime_type,
            original_filename=original_name,
            prefix="crm_out"
        )
        
        media_url_final = (saved.get("storage_url") or saved.get("media_url") or "").rstrip("?")

        # Si aún no tiene URL de Supabase Storage, intentar subir como respaldo con nombre saneado
        if supabase and ("supabase.co" not in media_url_final):
            try:
                storage_path = f"{subfolder}/{int(time.time())}_{original_name}"
                supabase.storage.from_("whatsapp-media").upload(
                    file=content,
                    path=storage_path,
                    file_options={"content-type": mime_type, "upsert": "true"}
                )
                public_res = supabase.storage.from_("whatsapp-media").get_public_url(storage_path)
                if public_res:
                    media_url_final = public_res.rstrip("?")
            except Exception as sup_err:
                logger.warning(f"No se pudo subir a Supabase Storage, usando URL local: {sup_err}")

        # Enviar vía WhatsApp Meta Cloud API (Graph API v21+)
        result = await whatsapp_manager.enviar_multimedia_async(
            telefono=telefono,
            media_url=media_url_final,
            media_type=media_type_baileys,
            caption=caption or "",
            filename=original_name,
            conversacion_id=conversacion_id
        )
        if "error" in result and not result.get("enviado_real", False):
            raise HTTPException(status_code=400, detail=result["error"])

        wamid = result.get("wamid") or result.get("message_id")

        # Guardar mensaje saliente del operador en Supabase
        caso_autoasignado = False
        if conversacion_id:
            try:
                guardar_mensaje(
                    conversacion_id=conversacion_id,
                    emisor="operador",
                    contenido=caption or raw_original_name,
                    whatsapp_message_id=wamid,
                    metadata_json={
                        "wamid": wamid,
                        "tipo": tipo,
                        "media_url": media_url_final,
                        "relative_url": saved.get("relative_url"),
                        "file_name": raw_original_name,
                        "safe_file_name": original_name,
                        "mime_type": mime_type,
                        "file_size_bytes": len(content),
                        "caption": caption or "",
                        "delivery_status": "enviado",
                        "provider": result.get("provider", "meta_cloud_api"),
                        "operador_id": usuario_id,
                        "operador_nombre": usuario_nombre
                    }
                )

                # Auto-asignación inteligente si la conversación no tenía titular
                if usuario_id and supabase:
                    c_check = supabase.table("conversaciones").select("asignado_a_usuario_id, estado_gestion").eq("id", conversacion_id).execute()
                    if c_check.data:
                        c_row = c_check.data[0]
                        if not c_row.get("asignado_a_usuario_id") or c_row.get("estado_gestion") == "SIN_ASIGNAR":
                            tomar_conversacion(conversacion_id, usuario_id, usuario_nombre)
                            caso_autoasignado = True
            except Exception as db_save_err:
                logger.error(f"Error guardando mensaje multimedia o autoasignando en BD: {db_save_err}")

        return {
            "success": True,
            "caso_autoasignado": caso_autoasignado,
            "media": {
                **saved,
                "media_url": media_url_final,
                "tipo": tipo
            },
            "whatsapp_result": result
        }
    except Exception as e:
        logger.error(f"Error enviando archivo multimedia: {e}")
        raise HTTPException(status_code=500, detail=f"Error al procesar archivo: {str(e)}")

# ====================================================================
# ENDPOINTS DE CONFIGURACIÓN DEL SISTEMA Y BOT
# ====================================================================

@app.get("/api/settings")
def get_system_settings():
    """
    Obtiene la configuración actual del consultorio, bot de IA y reglas de escalamiento desde Supabase.
    """
    return load_settings(force_refresh=True)

@app.post("/api/settings")
def update_system_settings(payload: Dict[str, Any] = Body(...)):
    """
    Actualiza y persiste la configuración del consultorio y bot de IA.
    """
    try:
        updated = save_settings(payload)
        
        # Sincronizar automáticamente hacia agentes_directivas_globales y orquestador
        try:
            from app.services.agent_orchestrator import orchestrator
            orchestrator.invalidate_cache()
            
            clinica = payload.get("clinica")
            if isinstance(clinica, dict) and clinica.get("nombre"):
                nom = clinica["nombre"].strip()
                if nom and nom.lower() != "clínica médica nube":
                    from app.db import supabase
                    if supabase:
                        supabase.table("agentes_directivas_globales").update({
                            "nombre_clinica": nom
                        }).neq("id", "00000000-0000-0000-0000-000000000000").execute()
        except Exception as sync_err:
            logger.warning(f"Error sincronizando directivas agénticas desde /api/settings: {sync_err}")
            
        return {"success": True, "settings": updated}
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Error actualizando configuraciones: {str(e)}")

@app.post("/api/settings/upload-logo")
async def upload_branding_logo(file: UploadFile = File(...)):
    """
    Sube el logo institucional a Supabase Storage (bucket 'branding'),
    obtiene su URL pública y actualiza la configuración centralizada del CRM.
    """
    try:
        from app.db import supabase
        from app.services.config_service import save_settings, obtener_o_cachear_logo_local
        from app.services.pdf_service import PDF_DIR
        
        if not file.content_type or not file.content_type.startswith("image/"):
            raise HTTPException(status_code=400, detail="El archivo debe ser una imagen válida (PNG, JPG, WebP, SVG).")
            
        file_bytes = await file.read()
        if len(file_bytes) > 5 * 1024 * 1024:
            raise HTTPException(status_code=400, detail="El archivo excede el tamaño máximo permitido (5 MB).")
            
        ext = file.filename.split(".")[-1].lower() if file.filename and "." in file.filename else "png"
        
        # Normalizar automáticamente cualquier orientación EXIF que traiga la foto
        try:
            import io
            from PIL import Image, ImageOps
            with Image.open(io.BytesIO(file_bytes)) as pil_img:
                transposed = ImageOps.exif_transpose(pil_img)
                if transposed is not None:
                    out_buf = io.BytesIO()
                    save_fmt = "PNG" if ext == "png" else ("JPEG" if ext in ("jpg", "jpeg") else "PNG")
                    if save_fmt == "JPEG" and transposed.mode in ("RGBA", "P"):
                        transposed = transposed.convert("RGB")
                    transposed.save(out_buf, format=save_fmt, quality=95)
                    file_bytes = out_buf.getvalue()
        except Exception as e_exif:
            logger.warning(f"No se pudo procesar EXIF en upload_branding_logo: {e_exif}")

        storage_filename = f"logo_institucional.{ext}"
        
        logo_url = None
        
        # 1. Guardar siempre respaldo local en /static/branding/
        branding_dir = os.path.join(PDF_DIR, "branding")
        os.makedirs(branding_dir, exist_ok=True)
        local_path = os.path.join(branding_dir, f"logo_institucional.{ext}")
        with open(local_path, "wb") as f:
            f.write(file_bytes)
            
        # 2. Subir a Supabase Storage bucket 'branding'
        if supabase:
            try:
                # Upsert en bucket 'branding'
                supabase.storage.from_("branding").upload(
                    storage_filename,
                    file_bytes,
                    file_options={"content-type": file.content_type, "upsert": "true"}
                )
                pub_url = supabase.storage.from_("branding").get_public_url(storage_filename)
                import time
                logo_url = f"{pub_url.split('?')[0]}?t={int(time.time())}"
                logger.info(f"Logo institucional subido a Supabase Storage exitosamente: {logo_url}")
            except Exception as e_supa:
                logger.warning(f"No se pudo subir logo a Supabase Storage: {e_supa}")
                
        if not logo_url:
            import time
            logo_url = f"/static/branding/{storage_filename}?t={int(time.time())}"
            
        # 3. Guardar en base de datos configuracion_sistema
        updated = save_settings({
            "clinica": {"logo_url": logo_url},
            "plantilla_presupuesto": {"logo_url": logo_url, "mostrar_logo": True}
        })
        
        # 4. Asegurar caché
        obtener_o_cachear_logo_local(logo_url)
        
        return {
            "success": True,
            "mensaje": "Logo institucional cargado y propagado correctamente a todos los módulos.",
            "logo_url": logo_url,
            "settings": updated
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error subiendo logo institucional: {e}")
        raise HTTPException(status_code=500, detail=str(e))

class RotateLogoPayload(BaseModel):
    degrees: int = 90

@app.post("/api/settings/rotate-logo")
async def rotate_branding_logo(payload: RotateLogoPayload = RotateLogoPayload()):
    """
    Gira el logo institucional en múltiplos de 90° horario, guarda la nueva imagen
    en Supabase Storage y en caché local, y actualiza configuracion_sistema con
    un timestamp para invalidar caché en navegadores y reportes.
    """
    try:
        import io, time
        from PIL import Image
        from app.db import supabase
        from app.services.config_service import load_settings, save_settings, obtener_o_cachear_logo_local
        from app.services.pdf_service import PDF_DIR
        
        settings = load_settings(force_refresh=True)
        clinica = settings.get("clinica") or {}
        logo_url = clinica.get("logo_url") or (settings.get("plantilla_presupuesto") or {}).get("logo_url")
        
        if not logo_url:
            raise HTTPException(status_code=404, detail="No hay ningún logo institucional configurado para girar.")
            
        local_path = obtener_o_cachear_logo_local(logo_url)
        if not local_path or not os.path.exists(local_path):
            raise HTTPException(status_code=404, detail="No se encontró el archivo del logo para procesar la rotación.")
            
        with Image.open(local_path) as img:
            # Pillow rotate(): ángulos positivos van en sentido antihorario.
            # Para rotar HORARIO: rotate(-degrees, expand=True)
            deg = payload.degrees % 360
            rotated = img.rotate(-deg, expand=True)
            
            out_buf = io.BytesIO()
            if rotated.mode in ("RGBA", "LA", "P"):
                rotated.save(out_buf, format="PNG")
                content_type = "image/png"
                ext = "png"
            else:
                rotated.save(out_buf, format="PNG")
                content_type = "image/png"
                ext = "png"
                
            rotated_bytes = out_buf.getvalue()
            
        # 1. Guardar en disco local en /static/branding/
        branding_dir = os.path.join(PDF_DIR, "branding")
        os.makedirs(branding_dir, exist_ok=True)
        local_target = os.path.join(branding_dir, f"logo_institucional.{ext}")
        with open(local_target, "wb") as f:
            f.write(rotated_bytes)
            
        storage_filename = f"logo_institucional.{ext}"
        new_logo_url = None
        
        # 2. Subir a Supabase Storage con upsert
        if supabase:
            try:
                supabase.storage.from_("branding").upload(
                    storage_filename,
                    rotated_bytes,
                    file_options={"content-type": content_type, "upsert": "true"}
                )
                pub_url = supabase.storage.from_("branding").get_public_url(storage_filename)
                new_logo_url = f"{pub_url.split('?')[0]}?t={int(time.time())}"
                logger.info(f"Logo institucional girado {deg}° y subido a Supabase: {new_logo_url}")
            except Exception as e_supa:
                logger.warning(f"Error subiendo logo rotado a Supabase: {e_supa}")
                
        if not new_logo_url:
            new_logo_url = f"/static/branding/{storage_filename}?t={int(time.time())}"
            
        # 3. Guardar en configuracion_sistema
        updated = save_settings({
            "clinica": {"logo_url": new_logo_url},
            "plantilla_presupuesto": {"logo_url": new_logo_url, "mostrar_logo": True}
        })
        
        # 4. Asegurar caché
        obtener_o_cachear_logo_local(new_logo_url)
        
        return {
            "success": True,
            "mensaje": f"Logo girado {deg}° exitosamente.",
            "logo_url": new_logo_url,
            "degrees": deg,
            "settings": updated
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error al rotar logo: {e}")
        raise HTTPException(status_code=500, detail=str(e))

# ====================================================================
# ENDPOINTS DEL SISTEMA MULTI-AGENTE (PROMPT LAYERING & PERSONAS)
# ====================================================================

class GlobalDirectivesUpdate(BaseModel):
    nombre_clinica: Optional[str] = None
    tono_general: Optional[str] = None
    guardrails_medicos: Optional[str] = None
    politica_escalamiento: Optional[str] = None
    politica_turnos: Optional[str] = None
    politica_presupuestos: Optional[str] = None
    agente_defecto_codigo: Optional[str] = None

class SituationalAgentCreateUpdate(BaseModel):
    codigo: str
    nombre: str
    descripcion: Optional[str] = ""
    activo: Optional[bool] = True
    temperatura: Optional[float] = 0.2
    directiva_particular: str
    herramientas_habilitadas: Optional[List[str]] = ["solicitar_coordinacion_turno", "crear_borrador_presupuesto", "escalar_a_operador_humano"]
    criterios_activacion: Optional[Any] = []
    orden: Optional[int] = 0

class AgentSimulatorRequest(BaseModel):
    mensaje: str
    agente_codigo: Optional[str] = "AUTO"
    paciente_nombre: Optional[str] = None
    paciente_etapa: Optional[str] = "CONSULTA_GENERAL"
    medico_asignado: Optional[str] = None

class AssignAgentConversationRequest(BaseModel):
    agente_codigo: str

class ConocimientoFaqCreateUpdate(BaseModel):
    categoria: Optional[str] = "General"
    pregunta: str
    respuesta: str
    agente_aplicable: Optional[str] = "GLOBAL"
    activo: Optional[bool] = True
    orden: Optional[int] = 0

@app.get("/api/agentes/config")
def get_multiagent_config():
    """
    Retorna la configuración completa del sistema multi-agente:
    directivas globales de la clínica, lista de agentes situacionales, herramientas disponibles y base de conocimiento.
    """
    try:
        globales = orchestrator.get_global_directives()
        agentes = list(orchestrator.get_all_agents().values())
        tools_list = list(AVAILABLE_TOOLS_MAP.keys())
        faqs = orchestrator.get_knowledge_faqs()
        return {
            "success": True,
            "globales": globales,
            "agentes": agentes,
            "available_tools": tools_list,
            "faqs": faqs
        }
    except Exception as e:
        logger.error(f"Error obteniendo configuración multi-agente: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))

@app.put("/api/agentes/globales")
def update_global_directives(payload: GlobalDirectivesUpdate):
    """
    Actualiza las directivas globales y guardrails médicos de la clínica en Supabase.
    """
    if not supabase:
        raise HTTPException(status_code=503, detail="Supabase no configurado.")
    try:
        data_to_update = {k: v for k, v in payload.dict().items() if v is not None}
        data_to_update["updated_at"] = "now()"
        
        # Verificar si existe el registro singleton
        check = supabase.table("agentes_directivas_globales").select("id").limit(1).execute()
        if check.data and len(check.data) > 0:
            rec_id = check.data[0]["id"]
            resp = supabase.table("agentes_directivas_globales").update(data_to_update).eq("id", rec_id).execute()
        else:
            resp = supabase.table("agentes_directivas_globales").insert(data_to_update).execute()
        
        orchestrator.invalidate_cache()
        if payload.nombre_clinica and payload.nombre_clinica.strip():
            try:
                from app.services.config_service import save_settings
                save_settings({"clinica": {"nombre": payload.nombre_clinica.strip()}})
            except Exception as se:
                logger.warning(f"No se pudo sincronizar nombre_clinica en configuracion_sistema: {se}")

        log_event(
            nivel="INFO",
            modulo="SISTEMA",
            accion="CONFIGURACION_AGENTES",
            mensaje="Directivas globales de la clínica actualizadas.",
            detalles=data_to_update
        )
        return {"success": True, "globales": orchestrator.get_global_directives()}
    except Exception as e:
        logger.error(f"Error actualizando directivas globales: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/agentes/situacionales")
def create_situational_agent(payload: SituationalAgentCreateUpdate):
    """
    Crea un nuevo agente situacional en Supabase.
    """
    if not supabase:
        raise HTTPException(status_code=503, detail="Supabase no configurado.")
    try:
        clean_code = payload.codigo.strip().upper().replace(" ", "_")
        agent_data = payload.dict()
        agent_data["codigo"] = clean_code
        agent_data["updated_at"] = "now()"
        
        resp = supabase.table("agentes_situacionales").insert(agent_data).execute()
        orchestrator.invalidate_cache()
        
        log_event(
            nivel="INFO",
            modulo="SISTEMA",
            accion="CREAR_AGENTE_SITUACIONAL",
            mensaje=f"Agente situacional creado: {payload.nombre} ({clean_code})",
            detalles=agent_data
        )
        return {"success": True, "agente": resp.data[0] if resp.data else agent_data}
    except Exception as e:
        logger.error(f"Error creando agente situacional: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))

@app.put("/api/agentes/situacionales/{agente_id}")
def update_situational_agent(agente_id: str, payload: SituationalAgentCreateUpdate):
    """
    Actualiza las pautas, herramientas o estado de un agente situacional existente.
    """
    if not supabase:
        raise HTTPException(status_code=503, detail="Supabase no configurado.")
    try:
        agent_data = {k: v for k, v in payload.dict().items() if v is not None}
        if "codigo" in agent_data:
            agent_data["codigo"] = agent_data["codigo"].strip().upper().replace(" ", "_")
        agent_data["updated_at"] = "now()"

        resp = supabase.table("agentes_situacionales").update(agent_data).eq("id", agente_id).execute()
        orchestrator.invalidate_cache()
        
        log_event(
            nivel="INFO",
            modulo="SISTEMA",
            accion="ACTUALIZAR_AGENTE_SITUACIONAL",
            mensaje=f"Agente situacional actualizado: {payload.nombre}",
            detalles=agent_data
        )
        return {"success": True, "agente": resp.data[0] if resp.data else agent_data}
    except Exception as e:
        logger.error(f"Error actualizando agente situacional: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))

@app.delete("/api/agentes/situacionales/{agente_id}")
def delete_situational_agent(agente_id: str):
    """
    Elimina un agente situacional de Supabase.
    """
    if not supabase:
        raise HTTPException(status_code=503, detail="Supabase no configurado.")
    try:
        resp = supabase.table("agentes_situacionales").delete().eq("id", agente_id).execute()
        orchestrator.invalidate_cache()
        return {"success": True, "deleted_id": agente_id}
    except Exception as e:
        logger.error(f"Error eliminando agente situacional: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/agentes/conocimiento")
def get_conocimiento_faqs(agente_codigo: Optional[str] = None):
    """
    Retorna la lista de preguntas frecuentes y base de conocimiento institucional.
    """
    if not supabase:
        raise HTTPException(status_code=503, detail="Supabase no configurado.")
    try:
        query = supabase.table("agentes_conocimiento_faq").select("*")
        if agente_codigo and agente_codigo != "ALL":
            query = query.or_(f"agente_aplicable.eq.GLOBAL,agente_aplicable.eq.{agente_codigo}")
        resp = query.order("categoria").order("orden").execute()
        return {"success": True, "faqs": resp.data or []}
    except Exception as e:
        logger.error(f"Error obteniendo base de conocimiento FAQ: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/agentes/conocimiento")
def create_conocimiento_faq(payload: ConocimientoFaqCreateUpdate):
    """
    Crea una nueva pregunta frecuente o dato de conocimiento institucional en Supabase.
    """
    if not supabase:
        raise HTTPException(status_code=503, detail="Supabase no configurado.")
    try:
        data = payload.dict()
        data["updated_at"] = "now()"
        resp = supabase.table("agentes_conocimiento_faq").insert(data).execute()
        orchestrator.invalidate_cache()
        log_event(
            nivel="INFO",
            modulo="SISTEMA",
            accion="CREAR_CONOCIMIENTO_FAQ",
            mensaje=f"FAQ creada en categoría '{payload.categoria}': {payload.pregunta[:50]}",
            detalles=data
        )
        return {"success": True, "faq": resp.data[0] if resp.data else data}
    except Exception as e:
        logger.error(f"Error creando FAQ de conocimiento: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))

@app.put("/api/agentes/conocimiento/{faq_id}")
def update_conocimiento_faq(faq_id: str, payload: ConocimientoFaqCreateUpdate):
    """
    Actualiza una pregunta frecuente o dato de conocimiento existente.
    """
    if not supabase:
        raise HTTPException(status_code=503, detail="Supabase no configurado.")
    try:
        data = {k: v for k, v in payload.dict().items() if v is not None}
        data["updated_at"] = "now()"
        resp = supabase.table("agentes_conocimiento_faq").update(data).eq("id", faq_id).execute()
        orchestrator.invalidate_cache()
        log_event(
            nivel="INFO",
            modulo="SISTEMA",
            accion="ACTUALIZAR_CONOCIMIENTO_FAQ",
            mensaje=f"FAQ actualizada ({faq_id}): {payload.pregunta[:50]}",
            detalles=data
        )
        return {"success": True, "faq": resp.data[0] if resp.data else data}
    except Exception as e:
        logger.error(f"Error actualizando FAQ de conocimiento: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))

@app.delete("/api/agentes/conocimiento/{faq_id}")
def delete_conocimiento_faq(faq_id: str):
    """
    Elimina una pregunta frecuente de la base de conocimiento en Supabase.
    """
    if not supabase:
        raise HTTPException(status_code=503, detail="Supabase no configurado.")
    try:
        resp = supabase.table("agentes_conocimiento_faq").delete().eq("id", faq_id).execute()
        orchestrator.invalidate_cache()
        log_event(
            nivel="INFO",
            modulo="SISTEMA",
            accion="ELIMINAR_CONOCIMIENTO_FAQ",
            mensaje=f"FAQ eliminada ({faq_id})"
        )
        return {"success": True, "deleted_id": faq_id}
    except Exception as e:
        logger.error(f"Error eliminando FAQ de conocimiento: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/agentes/simulador")
def simulate_agent_prompt(payload: AgentSimulatorRequest):
    """
    Ejecuta una prueba en vivo con un perfil y mensaje dado sin persistir mensajes ni modificar WhatsApp.
    Permite verificar cómo responde cada agente situacional en tiempo real.
    """
    t_start = time.time()
    try:
        import uuid
        temp_conv_id = str(uuid.uuid4())
        override_code = None if payload.agente_codigo in ["AUTO", "", None] else payload.agente_codigo
        
        # Inyectar mock de paciente si fue provisto
        mock_paciente_id = None
        
        respuesta = procesar_mensaje_agente(
            conversacion_id=temp_conv_id,
            mensaje_texto_o_paciente_id=payload.mensaje,
            guardar_en_db=False,
            agente_override_codigo=override_code
        )
        
        duracion = int((time.time() - t_start) * 1000)
        
        # Determinar qué agente resolvió la consulta
        if override_code:
            ag_usado = orchestrator.get_agent_by_code(override_code)
        else:
            ag_usado = orchestrator.determine_active_agent(mensaje_texto=payload.mensaje)

        return {
            "success": True,
            "respuesta": respuesta,
            "agente_utilizado": {
                "codigo": ag_usado.get("codigo"),
                "nombre": ag_usado.get("nombre"),
                "temperatura": ag_usado.get("temperatura")
            },
            "duracion_ms": duracion
        }
    except Exception as e:
        logger.error(f"Error en simulador agéntico: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))

@app.patch("/api/conversaciones/{conversacion_id}/agente")
def assign_agent_to_conversation(
    conversacion_id: str,
    payload: AssignAgentConversationRequest,
    _actor: str = Depends(_dep_chat_write),
):
    """
    Asigna manualmente un agente situacional a una conversación específica (o 'AUTO' para enrutamiento inteligente).
    """
    if not supabase:
        raise HTTPException(status_code=503, detail="Supabase no configurado.")
    try:
        resp = supabase.table("conversaciones").update({"agente_asignado_codigo": payload.agente_codigo}).eq("id", conversacion_id).execute()
        return {"success": True, "agente_asignado_codigo": payload.agente_codigo}
    except Exception as e:
        logger.error(f"Error asignando agente a conversación {conversacion_id}: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))

# ====================================================================
# ENDPOINTS DE CONVERSACIONES, PRESUPUESTOS Y SIMULADOR
# ====================================================================

@app.post("/api/conversaciones/{conversacion_id}/toggle-bot")
def toggle_bot(
    conversacion_id: str,
    payload: ToggleBotRequest,
    _actor: str = Depends(_dep_chat_write),
):
    """
    Habilita o deshabilita la atención del bot automático en una conversación específica.
    """
    logger.info(f"Alternar bot en conversación {conversacion_id} a {payload.bot_disabled} (modo: {payload.modo_atencion})")
    res = actualizar_bot_disabled(conversacion_id, payload.bot_disabled, payload.modo_atencion)
    if not res:
        raise HTTPException(status_code=404, detail="Conversación no encontrada.")
    return {"success": True, "conversacion": res}

@app.post("/api/simulate-message")
def simulate_message(payload: SimuladorMensaje):
    """
    Simula un mensaje de WhatsApp entrante para desarrollo/pruebas.
    """
    logger.info(f"Simulando mensaje de {payload.telefono}: {payload.mensaje}")
    
    class MockSender:
        def __init__(self, sender):
            self.User = sender
            self.Sender = sender

    class MockInfo:
        def __init__(self, sender):
            self.Sender = sender
            self.PushName = f"Paciente Test ({sender[-4:]})"

    class MockConversationMessage:
        def __init__(self, text):
            self.conversation = text
            self.extendedTextMessage = None

    class MockEvent:
        def __init__(self, sender, text):
            self.Info = MockInfo(sender)
            self.Message = MockConversationMessage(text)

    class MockClient:
        def send_message(self, jid, text):
            logger.info(f"[WHATSAPP SIMULADO] ENVIANDO A {jid}: {text}")
            return {"status": "sent", "to": str(jid), "content": text}

    mock_client = MockClient()
    mock_event = MockEvent(payload.telefono, payload.mensaje)
    
    # Delegar al procesador de mensajes
    whatsapp_manager._handle_incoming_message(mock_client, mock_event)
    
    return {
        "success": True,
        "mensaje": f"Mensaje procesado en simulación para {payload.telefono}."
    }

@app.post("/api/presupuestos")
def create_presupuesto_api(payload: Dict[str, Any] = Body(...)):
    """
    Crea un presupuesto para un paciente y genera el PDF correspondiente con soporte multi-moneda centralizado.
    """
    logger.info(f"API: Crear presupuesto para paciente {payload.get('paciente_id')}")
    try:
        paciente_id = payload.get("paciente_id")
        if not paciente_id:
            raise HTTPException(status_code=400, detail="El ID del paciente es obligatorio.")
        
        items_raw = payload.get("items", [])
        if not items_raw:
            raise HTTPException(status_code=400, detail="Debe incluir al menos una prestación médica.")
            
        items_parsed = []
        for it in items_raw:
            items_parsed.append({
                "codigo": it.get("codigo") or it.get("codigo_servicio") or "PRACT",
                "nombre": it.get("nombre") or it.get("nombre_prestacion") or "Prestación Médica",
                "cantidad": int(it.get("cantidad", 1)),
                "precio_unitario": float(it.get("precio_unitario", 0.0)),
                "moneda": str(it.get("moneda", "ARS")).upper()
            })
            
        presupuesto = crear_presupuesto_rapido({
            "paciente_id": paciente_id,
            "asesoria_id": payload.get("asesoria_id"),
            "cobertura": payload.get("cobertura"),
            "estado": payload.get("estado", "enviado"),
            "items": items_parsed,
            "fecha_emision": payload.get("fecha_emision"),
            "validez_dias": payload.get("validez_dias")
        })
        
        return {
            "success": True,
            "mensaje": "Presupuesto médico y PDF generados correctamente.",
            "presupuesto": presupuesto
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error al crear presupuesto: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/presupuestos/plantilla-preview")
def preview_plantilla_presupuesto():
    """
    Genera un PDF de muestra al vuelo para previsualizar el diseño de la plantilla institucional.
    """
    try:
        from app.services.pdf_service import generar_pdf_presupuesto
        from datetime import date
        
        sample_presupuesto = {
            "id": "A1B2C3D4",
            "numero_presupuesto": 1,
            "created_at": date.today().isoformat(),
            "estado": "borrador",
            "total": 30500.00
        }
        sample_paciente = {
            "nombre": "GARCÍA, MARÍA JOSÉ",
            "telefono": "+54 9 11 4444-5555",
            "email": "maria.garcia@ejemplo.com",
            "dni": "35.890.123",
            "obra_social": "OSDE 310"
        }
        sample_items = [
            {
                "codigo": "420101",
                "nombre_prestacion": "Consulta Médica Especializada en Fertilidad",
                "cantidad": 1,
                "precio_unitario": 8500.00,
                "moneda": "ARS",
                "subtotal": 8500.00
            },
            {
                "codigo": "180104",
                "nombre_prestacion": "Ecografía Ginecológica Transvaginal de Alta Resolución",
                "cantidad": 1,
                "precio_unitario": 22000.00,
                "moneda": "ARS",
                "subtotal": 22000.00
            },
            {
                "codigo": "FIV-ICSI-01",
                "nombre_prestacion": "Tratamiento FIV + ICSI Completo con Criopreservación",
                "cantidad": 1,
                "precio_unitario": 1500.00,
                "moneda": "USD",
                "subtotal": 1500.00
            }
        ]
        
        filename = generar_pdf_presupuesto(sample_presupuesto, sample_paciente, sample_items)
        return {
            "success": True,
            "pdf_url": f"/static/{filename}"
        }
    except Exception as e:
        logger.error(f"Error al generar preview de plantilla: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/presupuestos/{presupuesto_id}/regenerar-pdf")
def regenerar_pdf_presupuesto_endpoint(presupuesto_id: str):
    """
    Fuerza la regeneración del PDF de un presupuesto existente utilizando la plantilla institucional vigente de Supabase y función canónica.
    """
    try:
        from app.db import supabase
        from app.services.pdf_service import asegurar_pdf_presupuesto_canonica
        
        filename = asegurar_pdf_presupuesto_canonica(presupuesto_id, forzar_regeneracion=True)
        pdf_rel_url = f"/static/{filename}"
        
        if supabase:
            supabase.table("presupuestos").update({"pdf_url": pdf_rel_url}).eq("id", presupuesto_id).execute()
            
        return {
            "success": True,
            "mensaje": "PDF regenerado exitosamente con el membrete institucional vigente.",
            "pdf_url": pdf_rel_url,
            "filename": filename
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error regenerando PDF para presupuesto {presupuesto_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

# ====================================================================
# ENDPOINTS DE INTEGRACIÓN CON GECLISA (HOSPITALARIO)
# ====================================================================

@app.get("/api/geclisa/pacientes/buscar-por-dni")
def buscar_geclisa_dni(dni: str):
    """
    Busca al paciente en Geclisa por número de DNI y verifica si ya está registrado en el CRM.
    """
    if not dni:
        raise HTTPException(status_code=400, detail="Debe ingresar un número de DNI.")
        
    resultado = geclisa_client.buscar_paciente_por_dni(dni)
    if not resultado.get("encontrado"):
        return resultado

    # Verificar si ya existe en Supabase
    ficha_id = resultado.get("ficha_id")
    dni_resultado = resultado.get("dni") or dni
    
    paciente_crm = None
    if ficha_id:
        paciente_crm = get_paciente_by_geclisa_id(ficha_id)
    if not paciente_crm and dni_resultado:
        paciente_crm = get_paciente_by_dni(dni_resultado)

    resultado["ya_en_crm"] = bool(paciente_crm)
    resultado["crm_paciente_id"] = paciente_crm.get("id") if paciente_crm else None
    return resultado

@app.get("/api/geclisa/pacientes/buscar-por-ficha")
def buscar_geclisa_ficha(ficha_id: int):
    """
    Busca la ficha en Geclisa directamente por fichaId y verifica si ya está registrada en el CRM.
    """
    if not ficha_id:
        raise HTTPException(status_code=400, detail="Debe ingresar un ID de ficha válido.")
        
    resultado = geclisa_client.buscar_paciente_por_ficha(ficha_id)
    if not resultado.get("encontrado"):
        return resultado

    # Verificar si ya existe en Supabase
    paciente_crm = get_paciente_by_geclisa_id(ficha_id)
    if not paciente_crm and resultado.get("dni"):
        paciente_crm = get_paciente_by_dni(resultado.get("dni"))

    resultado["ya_en_crm"] = bool(paciente_crm)
    resultado["crm_paciente_id"] = paciente_crm.get("id") if paciente_crm else None
    return resultado

@app.get("/api/geclisa/turnos/pendientes/{ficha_id}")
def obtener_turnos_pendientes_geclisa(ficha_id: int):
    """
    Consulta en tiempo real a Geclisa los turnos pendientes/agendados de una ficha de paciente (GET /api/Turnos/pendientes/{fichaId}).
    No almacena en la base de datos local.
    """
    if not es_ficha_geclisa_valida(ficha_id):
        return {"success": True, "turnos": [], "mensaje": "Ficha Geclisa fuera de rango válido."}
    try:
        resultado = geclisa_client.obtener_turnos_pendientes_ficha(ficha_id)
        return resultado
    except Exception as e:
        logger.error(f"Error al obtener turnos pendientes de Geclisa para ficha {ficha_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

def _es_valor_vacio_o_temporal(valor: Any, campo: str = "") -> bool:
    if valor is None:
        return True
    s = str(valor).strip()
    if not s:
        return True
    if campo == "telefono" and s.startswith("temp_"):
        return True
    return False


@app.post("/api/geclisa/pacientes/importar")
def importar_paciente_geclisa(payload: Dict[str, Any] = Body(...)):
    """
    Importa o actualiza un paciente desde Geclisa hacia la base de datos del CRM (Supabase).
    Si el cliente envía enriquecer_desde_geclisa=True (flujo /historias-clinicas), realiza
    una única consulta a obtener_ficha_completa(ficha_id) para completar cobertura y contacto.
    """
    if not payload:
        raise HTTPException(status_code=400, detail="El payload con los datos del paciente está vacío.")

    datos_importar = dict(payload)
    enriquecimiento_warning: Optional[str] = None

    ficha_id_raw = datos_importar.get("geclisa_ficha_id") or datos_importar.get("ficha_id")
    if datos_importar.get("enriquecer_desde_geclisa") is True and es_ficha_geclisa_valida(ficha_id_raw):
        try:
            ficha_completa = geclisa_client.obtener_ficha_completa(int(ficha_id_raw))
            if ficha_completa and ficha_completa.get("encontrado"):
                campos_merge = (
                    "obra_social",
                    "plan_cobertura",
                    "nro_afiliado",
                    "telefono",
                    "celular",
                    "telefono_fijo",
                    "email",
                    "direccion",
                    "fecha_nacimiento",
                    "sexo",
                    "nro_hc",
                    "dni",
                )
                for campo in campos_merge:
                    val_nuevo = ficha_completa.get(campo)
                    if not _es_valor_vacio_o_temporal(val_nuevo, campo) and _es_valor_vacio_o_temporal(datos_importar.get(campo), campo):
                        datos_importar[campo] = val_nuevo
                if ficha_completa.get("nombre_completo"):
                    datos_importar["nombre_completo"] = ficha_completa["nombre_completo"]
            else:
                enriquecimiento_warning = "Paciente importado sin cobertura porque Geclisa no devolvió la ficha completa."
        except Exception as enrich_err:
            logger.warning(f"No se pudo enriquecer ficha Geclisa #{ficha_id_raw} al importar: {enrich_err}")
            enriquecimiento_warning = "Paciente importado sin cobertura porque Geclisa no respondió."

    try:
        paciente = crear_o_actualizar_paciente_geclisa(datos_importar)
        if not paciente or not isinstance(paciente, dict):
            raise HTTPException(status_code=500, detail="No se pudo registrar el paciente en la base de datos Supabase.")

        nombre = paciente.get("nombre", "importado")
        return {
            "success": True,
            "mensaje": f"Paciente {nombre} importado correctamente.",
            "paciente": paciente,
            "enriquecimiento_warning": enriquecimiento_warning,
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error al importar paciente desde Geclisa: {e}")
        raise HTTPException(status_code=500, detail=f"Error al importar paciente: {str(e)}")

@app.post("/api/geclisa/pacientes/sincronizar/{paciente_id}")
def sincronizar_paciente_geclisa(paciente_id: str):
    """
    Consulta en vivo a Geclisa y actualiza los datos del paciente en Supabase.
    """
    if not supabase:
        raise HTTPException(status_code=500, detail="Base de datos Supabase no conectada.")
        
    try:
        # 1. Obtener paciente de Supabase
        res = supabase.table("pacientes").select("*").eq("id", paciente_id).execute()
        if not res.data or len(res.data) == 0:
            raise HTTPException(status_code=404, detail="Paciente no encontrado en el CRM.")
            
        paciente_actual = res.data[0]
        ficha_id = paciente_actual.get("geclisa_ficha_id")
        dni = paciente_actual.get("dni")
        
        datos_geclisa = None
        if ficha_id:
            logger.info(f"Sincronizando paciente {paciente_id} por fichaId {ficha_id}...")
            datos_geclisa = geclisa_client.buscar_paciente_por_ficha(int(ficha_id))
        elif dni:
            logger.info(f"Sincronizando paciente {paciente_id} por DNI {dni}...")
            datos_geclisa = geclisa_client.buscar_paciente_por_dni(str(dni))
            
        if not datos_geclisa or not datos_geclisa.get("encontrado"):
            msg = datos_geclisa.get("mensaje") if datos_geclisa else "El paciente no posee Ficha ID ni DNI para consultar en Geclisa."
            raise HTTPException(status_code=404, detail=msg or "No se encontraron datos en Geclisa para este paciente.")

        # 2. Mezclar datos preservando campos propios del CRM si no vienen de Geclisa
        # Protección de Canal WhatsApp: si el paciente ya tiene un teléfono válido en el CRM (no temp_),
        # NO sobreescribirlo con el teléfono de Geclisa, ya que podría ser una línea fija o administrativa.
        tel_crm_actual = (paciente_actual.get("telefono") or "").strip()
        tel_geclisa_raw = (datos_geclisa.get("telefono") or datos_geclisa.get("celular") or "").strip()
        es_tel_valido_crm = bool(tel_crm_actual and not tel_crm_actual.startswith("temp_"))

        telefono_final = tel_crm_actual if es_tel_valido_crm else (tel_geclisa_raw or tel_crm_actual)

        # Si el teléfono de Geclisa es diferente del teléfono de WhatsApp verificado, resguardarlo en telefono_fijo si está libre
        tel_fijo_actual = paciente_actual.get("telefono_fijo") or datos_geclisa.get("telefono_fijo")
        if es_tel_valido_crm and tel_geclisa_raw and tel_geclisa_raw != tel_crm_actual and not tel_fijo_actual:
            tel_fijo_actual = tel_geclisa_raw

        payload_actualizado = {
            "id": paciente_id,
            "geclisa_ficha_id": datos_geclisa.get("ficha_id") or ficha_id,
            "dni": datos_geclisa.get("dni") or dni,
            "nombre_completo": datos_geclisa.get("nombre_completo") or paciente_actual.get("nombre"),
            "nombre": datos_geclisa.get("nombre") or paciente_actual.get("nombre"),
            "telefono": telefono_final,
            "telefono_fijo": tel_fijo_actual,
            "email": datos_geclisa.get("email") or paciente_actual.get("email"),
            "nro_hc": datos_geclisa.get("nro_hc") or paciente_actual.get("nro_hc"),
            "obra_social": datos_geclisa.get("obra_social") or paciente_actual.get("obra_social"),
            "plan_cobertura": datos_geclisa.get("plan_cobertura") or paciente_actual.get("plan_cobertura"),
            "nro_afiliado": datos_geclisa.get("nro_afiliado") or paciente_actual.get("nro_afiliado"),
            "direccion": datos_geclisa.get("direccion") or paciente_actual.get("direccion"),
            "fecha_nacimiento": datos_geclisa.get("fecha_nacimiento") or paciente_actual.get("fecha_nacimiento"),
            "sexo": datos_geclisa.get("sexo") or paciente_actual.get("sexo"),
            "medico_cabecera": paciente_actual.get("medico_cabecera"),
            "medico_cabecera_id": paciente_actual.get("medico_cabecera_id"),
            "medico_cabecera_nombre": paciente_actual.get("medico_cabecera_nombre"),
            "medico_cabecera_matricula": paciente_actual.get("medico_cabecera_matricula"),
            "medico_cabecera_especialidad": paciente_actual.get("medico_cabecera_especialidad"),
        }

        paciente_actualizado = crear_o_actualizar_paciente_geclisa(payload_actualizado)
        return {
            "success": True,
            "mensaje": f"Expediente de {paciente_actualizado.get('nombre')} sincronizado con Geclisa.",
            "paciente": paciente_actualizado
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error al sincronizar paciente con Geclisa: {e}")
        raise HTTPException(status_code=500, detail=f"Error al sincronizar paciente: {str(e)}")

@app.get("/api/geclisa/pacientes/{paciente_id}/historia-clinica")
def obtener_historia_clinica_paciente(paciente_id: str):
    """
    Consulta en vivo las evoluciones de la historia clínica en Geclisa.
    Soporta paciente_id como UUID del CRM, DNI o Ficha ID directamente.
    Si el paciente no tiene 'geclisa_ficha_id' pero tiene 'dni', busca en Geclisa por DNI,
    asocia la ficha encontrada en Supabase y consulta la historia clínica.
    No persiste la historia clínica en Supabase (operación 100% de lectura on-demand).
    """
    try:
        ficha_id = None
        dni = None
        paciente_nombre = None
        paciente_crm_id = None

        # 1. Intentar buscar en Supabase (por UUID, DNI o ficha_id)
        if supabase:
            try:
                res_paciente = None
                # Búsqueda por UUID solo si tiene formato UUID
                if len(str(paciente_id)) == 36 and '-' in str(paciente_id):
                    res_paciente = supabase.table("pacientes").select("*").eq("id", paciente_id).execute()

                if not res_paciente or not res_paciente.data:
                    # Búsqueda por DNI
                    res_paciente = supabase.table("pacientes").select("*").ilike("dni", f"%{paciente_id}%").execute()

                if not res_paciente or not res_paciente.data:
                    # Búsqueda por geclisa_ficha_id si es numérico
                    if str(paciente_id).isdigit():
                        res_paciente = supabase.table("pacientes").select("*").eq("geclisa_ficha_id", int(paciente_id)).execute()

                if res_paciente and res_paciente.data and len(res_paciente.data) > 0:
                    paciente = res_paciente.data[0]
                    paciente_crm_id = paciente.get("id")
                    ficha_id = paciente.get("geclisa_ficha_id")
                    dni = paciente.get("dni")
                    paciente_nombre = paciente.get("nombre")
            except Exception as db_err:
                logger.warning(f"Aviso al consultar paciente en Supabase: {db_err}")

        # Si no se encontró en Supabase pero paciente_id parece ser un DNI o Ficha directa
        if not dni and not ficha_id:
            if str(paciente_id).isdigit():
                if len(str(paciente_id)) >= 7:
                    dni = str(paciente_id)
                else:
                    ficha_id = int(paciente_id)

        # 2. Si no tiene ficha_id pero tiene DNI, resolver por DNI contra Geclisa
        if not ficha_id and dni:
            dni_limpio = "".join(filter(str.isdigit, str(dni)))
            if dni_limpio:
                datos_dni = geclisa_client.buscar_paciente_por_dni(dni_limpio)
                if datos_dni.get("encontrado") and datos_dni.get("ficha_id"):
                    ficha_id = int(datos_dni["ficha_id"])
                    if not paciente_nombre:
                        paciente_nombre = datos_dni.get("nombre_completo")
                    # Guardar ficha_id en Supabase si tenemos el ID del paciente en CRM
                    if paciente_crm_id and supabase:
                        try:
                            supabase.table("pacientes").update({"geclisa_ficha_id": ficha_id}).eq("id", paciente_crm_id).execute()
                            logger.info(f"Ficha #{ficha_id} auto-vinculada por DNI para paciente {paciente_crm_id}")
                        except Exception as err_upd:
                            logger.warning(f"No se pudo auto-vincular ficha #{ficha_id} en Supabase: {err_upd}")

        # 3. Si aún no tenemos ficha_id, retornar aviso amigable (encontrado: False con HTTP 200)
        if not ficha_id:
            if not dni:
                return {
                    "encontrado": False,
                    "motivo": "sin_dni",
                    "mensaje": "El paciente no posee número de DNI ni Ficha Geclisa registrada en el CRM."
                }
            else:
                return {
                    "encontrado": False,
                    "motivo": "sin_ficha_geclisa",
                    "mensaje": f"No se encontró ninguna historia clínica ni ficha activa en Geclisa para el DNI {dni}."
                }

        # 4. Consultar Historia Clínica Resumen en Geclisa
        resultado_hc = geclisa_client.obtener_historia_clinica_resumen(int(ficha_id))
        if not resultado_hc.get("encontrado"):
            msg = resultado_hc.get("mensaje") or "No se encontraron evoluciones en Geclisa."
            return {
                "success": False,
                "encontrado": False,
                "motivo": "no_encontrado_geclisa",
                "ficha_id": ficha_id,
                "mensaje": msg,
                "detail": msg
            }

        evoluciones_lista = resultado_hc.get("evoluciones_recientes", [])
        return {
            "success": True,
            "encontrado": True,
            "paciente_id": paciente_crm_id or paciente_id,
            "ficha_id": ficha_id,
            "paciente_nombre": paciente_nombre,
            "paciente_dni": dni,
            "fecha_generacion": resultado_hc.get("fecha_generacion"),
            "evoluciones": evoluciones_lista,
            "evoluciones_recientes": evoluciones_lista,
            "total_evoluciones": len(evoluciones_lista),
            "data": {
                "evoluciones": evoluciones_lista,
                "evoluciones_recientes": evoluciones_lista,
                "total_evoluciones": len(evoluciones_lista),
                "paciente_nombre": paciente_nombre,
                "ficha_id": ficha_id
            }
        }

    except Exception as e:
        logger.error(f"Error al obtener historia clínica para paciente {paciente_id}: {e}")
        return {
            "success": False,
            "encontrado": False,
            "motivo": "error_servidor",
            "mensaje": f"Error al consultar historia clínica en Geclisa: {str(e)}",
            "detail": str(e)
        }

@app.get("/api/geclisa/pacientes/{paciente_id}/indicaciones")
def obtener_indicaciones_paciente(paciente_id: str):
    """
    Consulta en vivo las indicaciones médicas, protocolos de medicación y recetas
    en Geclisa para el paciente indicado. Operación 100% de lectura on-demand.
    """
    try:
        ficha_id = None
        dni = None
        paciente_nombre = None
        paciente_crm_id = None

        # 1. Intentar buscar en Supabase (por UUID, DNI o ficha_id)
        if supabase:
            try:
                res_paciente = None
                if len(str(paciente_id)) == 36 and '-' in str(paciente_id):
                    res_paciente = supabase.table("pacientes").select("*").eq("id", paciente_id).execute()

                if not res_paciente or not res_paciente.data:
                    res_paciente = supabase.table("pacientes").select("*").ilike("dni", f"%{paciente_id}%").execute()

                if not res_paciente or not res_paciente.data:
                    if str(paciente_id).isdigit():
                        res_paciente = supabase.table("pacientes").select("*").eq("geclisa_ficha_id", int(paciente_id)).execute()

                if res_paciente and res_paciente.data and len(res_paciente.data) > 0:
                    paciente = res_paciente.data[0]
                    paciente_crm_id = paciente.get("id")
                    ficha_id = paciente.get("geclisa_ficha_id")
                    dni = paciente.get("dni")
                    paciente_nombre = paciente.get("nombre")
            except Exception as db_err:
                logger.warning(f"Aviso al consultar paciente en Supabase: {db_err}")

        # Fallback si paciente_id es directamente DNI o Ficha
        if not dni and not ficha_id:
            if str(paciente_id).isdigit():
                if len(str(paciente_id)) >= 7:
                    dni = str(paciente_id)
                else:
                    ficha_id = int(paciente_id)

        # 2. Si no tiene ficha_id pero tiene DNI, resolver por DNI contra Geclisa
        if not ficha_id and dni:
            dni_limpio = "".join(filter(str.isdigit, str(dni)))
            if dni_limpio:
                datos_dni = geclisa_client.buscar_paciente_por_dni(dni_limpio)
                if datos_dni.get("encontrado") and datos_dni.get("ficha_id"):
                    ficha_id = int(datos_dni["ficha_id"])
                    if not paciente_nombre:
                        paciente_nombre = datos_dni.get("nombre_completo")
                    if paciente_crm_id and supabase:
                        try:
                            supabase.table("pacientes").update({"geclisa_ficha_id": ficha_id}).eq("id", paciente_crm_id).execute()
                        except Exception as err_upd:
                            logger.warning(f"No se pudo auto-vincular ficha #{ficha_id} en Supabase: {err_upd}")

        if not ficha_id:
            if not dni:
                msg = "El paciente no posee número de DNI ni Ficha Geclisa registrada en el CRM."
                return {
                    "success": False,
                    "encontrado": False,
                    "motivo": "sin_dni",
                    "mensaje": msg,
                    "detail": msg
                }
            else:
                msg = f"No se encontró ninguna ficha activa en Geclisa para el DNI {dni}."
                return {
                    "success": False,
                    "encontrado": False,
                    "motivo": "sin_ficha_geclisa",
                    "mensaje": msg,
                    "detail": msg
                }

        # 3. Consultar Indicaciones Médicas en Geclisa
        resultado_ind = geclisa_client.obtener_indicaciones_medicas(int(ficha_id))
        indicaciones_lista = resultado_ind.get("indicaciones", [])
        return {
            "success": True,
            "encontrado": True,
            "paciente_id": paciente_crm_id or paciente_id,
            "ficha_id": ficha_id,
            "paciente_nombre": paciente_nombre,
            "paciente_dni": dni,
            "indicaciones": indicaciones_lista,
            "recetas": indicaciones_lista,
            "total_indicaciones": len(indicaciones_lista),
            "data": {
                "indicaciones": indicaciones_lista,
                "recetas": indicaciones_lista,
                "total_indicaciones": len(indicaciones_lista),
                "paciente_nombre": paciente_nombre,
                "ficha_id": ficha_id
            }
        }

    except Exception as e:
        logger.error(f"Error al obtener indicaciones para paciente {paciente_id}: {e}")
        return {
            "success": False,
            "encontrado": False,
            "motivo": "error_servidor",
            "mensaje": f"Error al consultar indicaciones en Geclisa: {str(e)}",
            "detail": str(e)
        }

@app.get("/api/pacientes/buscar-clinico")
def buscar_paciente_clinico(
    q: str = Query(..., description="Término de búsqueda: N° de Historia Clínica (nro_hc), DNI o Apellido/Nombre"),
    current_user: Optional[Dict[str, Any]] = Depends(get_optional_user)
):
    """
    Búsqueda clínica unificada de pacientes para el módulo de Historias Clínicas.
    Delega a app.services.busqueda_clinica_service (CRM Supabase + Geclisa paginado en paralelo).
    """
    if not supabase:
        raise HTTPException(status_code=500, detail="Base de datos Supabase no conectada.")

    try:
        from app.services.busqueda_clinica_service import buscar_pacientes_clinico
        return buscar_pacientes_clinico(q, supabase, geclisa_client)
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error inesperado en búsqueda clínica de pacientes: {e}")
        raise HTTPException(status_code=500, detail=f"Error en búsqueda clínica: {str(e)}")

@app.put("/api/pacientes/{paciente_id}")
def actualizar_paciente_crm(paciente_id: str, payload: Dict[str, Any] = Body(...)):
    """
    Actualiza directamente los datos de un paciente en el CRM (Supabase).
    """
    if not supabase:
        raise HTTPException(status_code=500, detail="Base de datos Supabase no conectada.")
        
    try:
        from app.services.phone_normalizer import normalize_phone_number
        
        datos_actualizar = {}
        if "nombre" in payload and payload["nombre"]:
            datos_actualizar["nombre"] = str(payload["nombre"]).strip()
        if "dni" in payload:
            datos_actualizar["dni"] = str(payload["dni"]).strip() if payload["dni"] else None
        if "geclisa_ficha_id" in payload:
            raw_fid = payload["geclisa_ficha_id"]
            datos_actualizar["geclisa_ficha_id"] = int(raw_fid) if es_ficha_geclisa_valida(raw_fid) else None
        if "nro_hc" in payload:
            datos_actualizar["nro_hc"] = str(payload["nro_hc"]).strip() if payload["nro_hc"] else None
        if "telefono" in payload and payload["telefono"]:
            raw_tel = str(payload["telefono"]).strip()
            datos_actualizar["telefono"] = normalize_phone_number(raw_tel) if not raw_tel.startswith("temp_") else raw_tel
        if "telefono_fijo" in payload:
            datos_actualizar["telefono_fijo"] = str(payload["telefono_fijo"]).strip() if payload["telefono_fijo"] else None
        if "email" in payload:
            datos_actualizar["email"] = str(payload["email"]).strip() if payload["email"] else None
        if "obra_social" in payload:
            datos_actualizar["obra_social"] = str(payload["obra_social"]).strip() if payload["obra_social"] else None
        if "plan_cobertura" in payload:
            datos_actualizar["plan_cobertura"] = str(payload["plan_cobertura"]).strip() if payload["plan_cobertura"] else None
        if "medico_cabecera" in payload:
            datos_actualizar["medico_cabecera"] = str(payload["medico_cabecera"]).strip() if payload["medico_cabecera"] else None
        if "medico_cabecera_id" in payload:
            datos_actualizar["medico_cabecera_id"] = int(payload["medico_cabecera_id"]) if payload["medico_cabecera_id"] else None
        if "medico_cabecera_nombre" in payload:
            datos_actualizar["medico_cabecera_nombre"] = str(payload["medico_cabecera_nombre"]).strip() if payload["medico_cabecera_nombre"] else None
        if "medico_cabecera_matricula" in payload:
            datos_actualizar["medico_cabecera_matricula"] = str(payload["medico_cabecera_matricula"]).strip() if payload["medico_cabecera_matricula"] else None
        if "medico_cabecera_especialidad" in payload:
            datos_actualizar["medico_cabecera_especialidad"] = str(payload["medico_cabecera_especialidad"]).strip() if payload["medico_cabecera_especialidad"] else None
        if "direccion" in payload:
            datos_actualizar["direccion"] = str(payload["direccion"]).strip() if payload["direccion"] else None
        if "fecha_nacimiento" in payload:
            datos_actualizar["fecha_nacimiento"] = str(payload["fecha_nacimiento"]).strip() if payload["fecha_nacimiento"] else None
        if "sexo" in payload:
            datos_actualizar["sexo"] = str(payload["sexo"]).strip() if payload["sexo"] else None
        if "historial_notas" in payload:
            datos_actualizar["historial_notas"] = str(payload["historial_notas"]) if payload["historial_notas"] is not None else None

        res = supabase.table("pacientes").update(datos_actualizar).eq("id", paciente_id).execute()
        if not res.data or len(res.data) == 0:
            raise HTTPException(status_code=404, detail="Paciente no encontrado para actualizar.")

        paciente_actualizado = res.data[0]
        return {
            "success": True,
            "mensaje": f"Datos de {paciente_actualizado.get('nombre')} modificados correctamente.",
            "paciente": paciente_actualizado
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error al actualizar paciente {paciente_id}: {e}")
        raise HTTPException(status_code=500, detail=f"Error al actualizar paciente: {str(e)}")

@app.delete("/api/pacientes/{paciente_id}")
def eliminar_paciente_crm(paciente_id: str):
    """
    Elimina permanentemente a un paciente y todo su historial relacionado en cascada (conversaciones, mensajes, presupuestos).
    """
    if not supabase:
        raise HTTPException(status_code=500, detail="Base de datos Supabase no conectada.")
        
    try:
        # Verificar existencia
        check_p = supabase.table("pacientes").select("id, nombre").eq("id", paciente_id).execute()
        if not check_p.data or len(check_p.data) == 0:
            raise HTTPException(status_code=404, detail="Paciente no encontrado.")
            
        nombre_paciente = check_p.data[0].get("nombre", "Paciente")
        
        # Eliminar en Supabase (las claves foráneas en CASCADE borrarán conversaciones, mensajes y presupuestos)
        supabase.table("pacientes").delete().eq("id", paciente_id).execute()
        
        logger.info(f"Paciente {paciente_id} ({nombre_paciente}) eliminado con éxito en cascada.")
        return {
            "success": True,
            "mensaje": f"Expediente de {nombre_paciente} y todos sus registros asociados han sido eliminados correctamente."
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error al eliminar paciente {paciente_id}: {e}")
        raise HTTPException(status_code=500, detail=f"Error al eliminar paciente: {str(e)}")


@app.get("/api/geclisa/prestadores/buscar")
def buscar_geclisa_prestadores(query: Optional[str] = None, q: Optional[str] = None):
    """
    Busca prestadores médicos en Geclisa por nombre, apellido o número de matrícula.
    Operación a demanda activada exclusivamente por la búsqueda del usuario.
    Acepta tanto 'query' como 'q'.
    """
    termino = (query or q or "").strip()
    try:
        prestadores = geclisa_client.buscar_prestadores(termino)
        return {
            "success": True,
            "query": termino,
            "total": len(prestadores),
            "prestadores": prestadores
        }
    except Exception as e:
        logger.error(f"Error al consultar prestadores en Geclisa: {e}")
        raise HTTPException(status_code=500, detail=f"Error al consultar prestadores: {str(e)}")

@app.get("/api/geclisa/prestadores/{pre_id}")
def detalle_geclisa_prestador(pre_id: int):
    """
    Obtiene los datos detallados de un prestador específico por su preId de Geclisa.
    """
    try:
        prestador = geclisa_client.obtener_prestador_por_id(pre_id)
        return prestador
    except Exception as e:
        logger.error(f"Error al obtener detalle de prestador {pre_id}: {e}")
        raise HTTPException(status_code=500, detail=f"Error al consultar prestador: {str(e)}")

@app.patch("/api/pacientes/{paciente_id}/medico")
def asignar_medico_a_paciente(paciente_id: str, payload: Dict[str, Any] = Body(...)):
    """
    Asigna o actualiza el médico de cabecera en la ficha del paciente en el CRM (Supabase).
    Payload esperado: { "pre_id": int | null, "nombre": str | null, "matricula": str | null, "especialidad": str | null }
    """
    try:
        paciente_actualizado = asignar_medico_paciente(paciente_id, payload)
        if not paciente_actualizado:
            raise HTTPException(status_code=404, detail="Paciente no encontrado o no se pudo actualizar.")
        return {
            "success": True,
            "mensaje": "Médico de cabecera asignado correctamente.",
            "paciente": paciente_actualizado
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error al asignar médico a paciente {paciente_id}: {e}")
        raise HTTPException(status_code=500, detail=f"Error al asignar médico: {str(e)}")


# ====================================================================
# ENDPOINTS REST: NOMENCLADORES Y ARANCELES (GECLISA LIVE + CRM LOCAL)
# ====================================================================

@app.get("/api/geclisa/nomenclador/tipos")
def get_geclisa_nomenclador_tipos():
    """
    Obtiene los tipos de nomencladores configurados en Geclisa (GET /api/Nomenclador/tipos).
    """
    try:
        tipos = geclisa_client.obtener_tipos_nomenclador()
        return {"success": True, "tipos": tipos}
    except Exception as e:
        logger.error(f"Error al obtener tipos de nomenclador de Geclisa: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/geclisa/nomenclador/buscar")
def buscar_geclisa_nomenclador_practicas(nom_id: Optional[int] = None, q: Optional[str] = ""):
    """
    Busca prácticas en tiempo real en Geclisa por tipo de nomenclador y texto de búsqueda,
    cruzándolas con la base de datos del CRM para indicar si ya tienen arancel configurado.
    """
    try:
        raw_practicas = geclisa_client.buscar_practicas_nomenclador(nom_id=nom_id, search_string=q or "")
        enriquecidas = enriquecer_practicas_geclisa_con_crm(raw_practicas)
        return {
            "success": True,
            "total": len(enriquecidas),
            "practicas": enriquecidas
        }
    except Exception as e:
        logger.error(f"Error al buscar prácticas en Geclisa: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/nomenclador/categorias")
def listar_categorias_nomenclador_api(solo_activas: bool = False):
    try:
        cats = listar_categorias_nomenclador(solo_activas=solo_activas)
        return {"success": True, "categorias": cats, "total": len(cats)}
    except Exception as e:
        logger.error(f"Error listando categorías de nomenclador: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/nomenclador/categorias")
def crear_categoria_nomenclador_api(payload: Dict[str, Any] = Body(...)):
    try:
        cat = crear_categoria_nomenclador(payload)
        return {"success": True, "categoria": cat}
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except CrmConflictError as ce:
        raise HTTPException(status_code=409, detail=str(ce))
    except Exception as e:
        logger.error(f"Error creando categoría de nomenclador: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.put("/api/nomenclador/categorias/{cat_id}")
def actualizar_categoria_nomenclador_api(cat_id: str, payload: Dict[str, Any] = Body(...)):
    try:
        cat = actualizar_categoria_nomenclador(cat_id, payload)
        return {"success": True, "categoria": cat}
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except CrmConflictError as ce:
        raise HTTPException(status_code=409, detail=str(ce))
    except Exception as e:
        logger.error(f"Error actualizando categoría de nomenclador {cat_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.patch("/api/nomenclador/categorias/{cat_id}/estado")
def cambiar_estado_categoria_nomenclador_api(cat_id: str, payload: Dict[str, Any] = Body(...)):
    try:
        activo = bool(payload.get("activo", True))
        cat = cambiar_estado_categoria_nomenclador(cat_id, activo)
        return {"success": True, "categoria": cat}
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except CrmConflictError as ce:
        raise HTTPException(status_code=409, detail=str(ce))
    except Exception as e:
        logger.error(f"Error cambiando estado categoría {cat_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/nomenclador/guardar-practica-arancel")
def guardar_practica_arancel_api(payload: Dict[str, Any] = Body(...)):
    """
    Guarda o actualiza una práctica (desde Geclisa o Manual) y su arancel/vigencia en el CRM.
    """
    try:
        if not payload.get("codigo") or not payload.get("nombre"):
            raise HTTPException(status_code=400, detail="El código y nombre de la práctica son obligatorios.")
        res = guardar_practica_crm_con_arancel(payload)
        return {
            "success": True,
            "mensaje": f"Práctica {payload.get('codigo')} configurada correctamente en el CRM.",
            "resultado": res
        }
    except HTTPException:
        raise
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except CrmConflictError as ce:
        raise HTTPException(status_code=409, detail=str(ce))
    except Exception as e:
        logger.error(f"Error al guardar práctica y arancel: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/nomenclador/practicas-configuradas")
def get_practicas_configuradas_crm(
    moneda: Optional[str] = None,
    origen: Optional[str] = None,
    q: Optional[str] = None
):
    """
    Lista el catálogo consolidado de prácticas configuradas en el CRM (Geclisa y Manuales).
    """
    try:
        practicas = listar_catalogo_completo_crm(filtro_moneda=moneda, filtro_origen=origen, q=q)
        return {
            "success": True,
            "total": len(practicas),
            "practicas": practicas
        }
    except Exception as e:
        logger.error(f"Error al listar prácticas configuradas: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/nomenclador/buscar-presupuesto")
def buscar_presupuesto_api(
    q: Optional[str] = None,
    query: Optional[str] = None,
    fecha: Optional[str] = None,
    moneda: Optional[str] = None,
    limite: int = 50
):
    """
    Endpoint consumido por Presupuestos (BudgetGenerator, ModalCrearPresupuestoPaciente)
    y Asesoría Quirúrgica para autocompletar prácticas con arancel y moneda vigente resueltos.
    """
    try:
        search_term = q or query or ""
        resultados = buscar_practicas_presupuesto(
            query=search_term,
            fecha_consulta=fecha,
            filtro_moneda=moneda,
            limite=limite
        )
        return {
            "success": True,
            "query": search_term,
            "total": len(resultados),
            "resultados": resultados,
            "prestaciones": resultados
        }
    except Exception as e:
        logger.error(f"Error en buscar_presupuesto_api: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/nomenclador/lios-comerciales")
def get_lios_comerciales_api(fecha: Optional[str] = None, practica_id: Optional[str] = None, solo_habilitados: bool = False):
    """
    Retorna el catálogo de Lentes Intraoculares (LIO) comerciales/genéricos
    con sus precios y monedas resueltas desde el nomenclador para el creador de presupuestos,
    ajustes de nomenclador y para la tarjeta de lateralidad del expediente.
    """
    try:
        lios = obtener_lios_comerciales(fecha_consulta=fecha, practica_id=practica_id, solo_habilitados=solo_habilitados)
        return {
            "success": True,
            "total": len(lios),
            "lios": lios
        }
    except Exception as e:
        logger.error(f"Error en get_lios_comerciales_api: {e}")
        raise HTTPException(status_code=500, detail=str(e))

class ActualizarArancelLioRequest(BaseModel):
    codigo: str
    precio: float
    moneda: Optional[str] = "USD"

@app.post("/api/nomenclador/actualizar-arancel-lio")
def actualizar_arancel_lio_api(payload: ActualizarArancelLioRequest):
    """
    Actualiza el precio/arancel de un LIO puntual en tiempo real.
    """
    try:
        res = actualizar_arancel_lio_rapido(codigo=payload.codigo, precio=payload.precio, moneda=payload.moneda or "USD")
        if not res.get("success"):
            raise HTTPException(status_code=400, detail=res.get("error", "Error actualizando arancel del LIO"))
        return res
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error en actualizar_arancel_lio_api: {e}")
        raise HTTPException(status_code=500, detail=str(e))

class CrearLioRapidoRequest(BaseModel):
    codigo: str
    nombre: str
    precio: float
    moneda: Optional[str] = "USD"
    familias_lio_ids: Optional[List[str]] = None
    condicion_toricidad: Optional[str] = None
    categoria_id: Optional[str] = None

@app.post("/api/nomenclador/crear-lio-rapido")
def crear_lio_rapido_api(payload: CrearLioRapidoRequest):
    """
    Da de alta un nuevo modelo de LIO comercial en el nomenclador con su arancel inicial.
    """
    try:
        res = crear_lio_comercial_rapido(
            codigo=payload.codigo,
            nombre=payload.nombre,
            precio=payload.precio,
            moneda=payload.moneda or "USD",
            familias_lio_ids=payload.familias_lio_ids,
            condicion_toricidad=payload.condicion_toricidad,
            categoria_id=payload.categoria_id,
        )
        if not res.get("success"):
            raise HTTPException(status_code=400, detail=res.get("error", "Error creando nuevo LIO"))
        return res
    except HTTPException:
        raise
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception as e:
        logger.error(f"Error en crear_lio_rapido_api: {e}")
        raise HTTPException(status_code=500, detail=str(e))

class GuardarLiosHabilitadosRequest(BaseModel):
    lios_habilitados: List[str]

@app.post("/api/nomenclador/practicas/{practica_id}/lios-habilitados")
def guardar_lios_habilitados_api(practica_id: str, payload: GuardarLiosHabilitadosRequest):
    """
    Guarda la lista de códigos de LIOs habilitados para una práctica específica.
    """
    try:
        res = guardar_lios_habilitados_practica(practica_id=practica_id, lios_habilitados=payload.lios_habilitados)
        if not res.get("success"):
            raise HTTPException(status_code=400, detail=res.get("error", "Error guardando LIOs habilitados"))
        return res
    except HTTPException:
        raise
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception as e:
        logger.error(f"Error en guardar_lios_habilitados_api: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.delete("/api/nomenclador/practicas-configuradas/{practica_id}")
def eliminar_practica_crm_api(practica_id: str):
    """
    Elimina una práctica del catálogo del CRM.
    """
    try:
        ok = eliminar_practica_crm(practica_id)
        return {"success": ok, "mensaje": "Práctica eliminada del catálogo del CRM."}
    except CrmConflictError as ce:
        raise HTTPException(status_code=409, detail=str(ce))
    except Exception as e:
        logger.error(f"Error al eliminar práctica {practica_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

# ====================================================================
# GUARDADO INTEGRAL Y RESUMEN OPERATIVO MULTIDIMENSIONAL
# ====================================================================

@app.post("/api/nomenclador/guardar-practica-integral")
def guardar_practica_integral_api(payload: Dict[str, Any] = Body(...)):
    """
    Guarda o actualiza una práctica de manera integral con sus reglas multidimensionales:
    Aranceles temporales, Preparación (Plantilla o Custom), Consentimiento (Plantilla o Custom).
    """
    try:
        if not payload.get("codigo") or not payload.get("nombre"):
            raise HTTPException(status_code=400, detail="El código y nombre de la práctica son obligatorios.")
        res = guardar_practica_crm_integral(payload)
        return {
            "success": True,
            "mensaje": f"Práctica {payload.get('codigo')} guardada y configurada exitosamente.",
            "resultado": res
        }
    except HTTPException:
        raise
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except CrmConflictError as ce:
        raise HTTPException(status_code=409, detail=str(ce))
    except Exception as e:
        logger.error(f"Error al guardar práctica integral: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/nomenclador/practica/{practica_id_or_codigo}/resumen-operativo")
def get_resumen_operativo_api(practica_id_or_codigo: str, fecha: Optional[str] = None):
    """
    Resuelve todos los aspectos operativos de una práctica para la fecha dada
    (arancel vigente, preparación resuelta y consentimiento resuelto).
    """
    try:
        res = get_practica_resumen_operativo(practica_id_or_codigo, fecha_consulta=fecha)
        if not res:
            raise HTTPException(status_code=404, detail="Práctica no encontrada en el CRM.")
        return {"success": True, "practica": res}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error al obtener resumen operativo: {e}")
        raise HTTPException(status_code=500, detail=str(e))

# ====================================================================
# ENDPOINTS: PRÁCTICAS RELACIONADAS (ANESTESIA, QUIRÓFANO, INSUMOS)
# ====================================================================

@app.get("/api/nomenclador/practicas/{practica_id}/relacionadas")
def get_practicas_relacionadas_api(practica_id: str, fecha: Optional[str] = None):
    """
    Lista las prácticas conexas vinculadas a una práctica quirúrgica origen,
    con sus aranceles vigentes resueltos para la fecha de consulta.
    """
    try:
        relaciones = get_practicas_relacionadas(practica_id, fecha_consulta=fecha)
        return {
            "success": True,
            "total": len(relaciones),
            "relaciones": relaciones
        }
    except Exception as e:
        logger.error(f"Error al obtener prácticas relacionadas para {practica_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/nomenclador/practicas/{practica_id}/relacionadas")
def guardar_practicas_relacionadas_api(practica_id: str, payload: Dict[str, Any] = Body(...)):
    """
    Guarda o actualiza en bloque las prácticas vinculadas de una práctica quirúrgica.
    """
    try:
        relaciones = payload.get("relaciones", [])
        guardar_practicas_relacionadas(practica_id, relaciones)
        return {
            "success": True,
            "mensaje": f"Se configuraron {len(relaciones)} prácticas relacionadas correctamente."
        }
    except Exception as e:
        logger.error(f"Error al guardar prácticas relacionadas: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.delete("/api/nomenclador/practicas/relaciones/{relacion_id}")
def eliminar_relacion_practica_api(relacion_id: str):
    """
    Elimina un vínculo de práctica relacionada.
    """
    try:
        ok = eliminar_relacion_practica(relacion_id)
        return {"success": ok, "mensaje": "Relación eliminada exitosamente."}
    except Exception as e:
        logger.error(f"Error al eliminar relación de práctica {relacion_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

# ====================================================================
# ENDPOINTS REST: INDICACIONES MÉDICAS GECLISA + CRM + DISEÑADOR PDF
# ====================================================================

@app.get("/api/indicaciones/plantillas-geclisa")
def get_plantillas_indicaciones_geclisa_api(es_internado: Optional[bool] = None):
    """
    Lista en vivo las plantillas de indicaciones médicas configuradas en Geclisa
    (GET /api/IndicacionesMedicas/plantillas-indicaciones-medicas).
    """
    try:
        from app.services.geclisa_client import geclisa_client
        plantillas = geclisa_client.listar_plantillas_indicaciones_geclisa(es_internado=es_internado)
        return {"success": True, "total": len(plantillas), "plantillas": plantillas}
    except Exception as e:
        logger.error(f"Error al consultar plantillas de indicaciones de Geclisa: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/indicaciones/plantillas")
def get_plantillas_indicaciones_crm_api(current_user: Optional[Dict[str, Any]] = Depends(get_optional_user)):
    """
    Lista plantillas de indicaciones médicas visibles para el usuario (personales + globales).
    """
    try:
        if not supabase:
            return {"success": False, "plantillas": []}
        q = supabase.table("plantillas_indicaciones_crm").select("*")
        uid = (current_user or {}).get("user_id") or (current_user or {}).get("id")
        if uid:
            q = q.or_(f"usuario_id.eq.{uid},usuario_id.is.null")
        else:
            q = q.is_("usuario_id", "null")
        res = q.order("titulo").execute()
        return {"success": True, "total": len(res.data or []), "plantillas": res.data or []}
    except Exception as e:
        logger.error(f"Error al listar plantillas de indicaciones CRM: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/indicaciones/plantillas")
def save_plantilla_indicacion_crm_api(
    payload: Dict[str, Any] = Body(...),
    current_user: Optional[Dict[str, Any]] = Depends(get_optional_user),
):
    """
    Crea o actualiza una plantilla de indicación médica en el CRM.
    Plantillas globales (usuario_id IS NULL) solo editables por admin; personales por su creador o admin.
    """
    try:
        if not supabase:
            raise HTTPException(status_code=500, detail="Base de datos no disponible.")

        titulo = payload.get("titulo")
        cuerpo = payload.get("cuerpo_indicaciones") or payload.get("texto_indicaciones")
        if not titulo or not cuerpo:
            raise HTTPException(status_code=400, detail="El título y el cuerpo de indicaciones son obligatorios.")

        uid = (current_user or {}).get("user_id") or (current_user or {}).get("id")
        is_admin = bool(uid and HistoriaOftalmoService._is_user_admin(str(uid)))

        plantilla_id = payload.get("id")
        tipo_prescripcion = payload.get("tipo_prescripcion") or "indicacion"
        if tipo_prescripcion not in ("indicacion", "certificado"):
            raise HTTPException(status_code=422, detail="tipo_prescripcion debe ser 'indicacion' o 'certificado'.")
        datos: Dict[str, Any] = {
            "titulo": titulo,
            "categoria": payload.get("categoria", "Oftalmología"),
            "geclisa_pim_id": payload.get("geclisa_pim_id"),
            "tipo_fase": payload.get("tipo_fase", "postquirurgico"),
            "tipo_prescripcion": tipo_prescripcion,
            "soporta_prescripcion_electronica": bool(payload.get("soporta_prescripcion_electronica", False)),
            "cuerpo_indicaciones": cuerpo,
            "medicamentos": payload.get("medicamentos") or [],
            "cuidados_generales": payload.get("cuidados_generales") or "",
            "pautas_alarma": payload.get("pautas_alarma") or "",
            "config_diseno": payload.get("config_diseno") or {},
            "activo": payload.get("activo", True),
            "updated_at": datetime.now().isoformat()
        }

        if plantilla_id and is_valid_uuid(plantilla_id):
            curr = supabase.table("plantillas_indicaciones_crm").select("id, usuario_id").eq("id", plantilla_id).limit(1).execute()
            if not curr.data:
                raise HTTPException(status_code=404, detail="Plantilla no encontrada.")
            owner_id = curr.data[0].get("usuario_id")
            if owner_id is None and not is_admin:
                raise HTTPException(status_code=403, detail="Solo los administradores pueden editar plantillas globales.")
            if owner_id is not None and (not uid or (str(owner_id) != str(uid) and not is_admin)):
                raise HTTPException(status_code=403, detail="No tenés permiso para editar esta plantilla personal.")
            res = supabase.table("plantillas_indicaciones_crm").update(datos).eq("id", plantilla_id).execute()
        else:
            if not uid:
                raise HTTPException(status_code=401, detail="Sesión requerida para crear plantillas.")
            datos["usuario_id"] = None if (payload.get("es_global") and is_admin) else str(uid)
            res = supabase.table("plantillas_indicaciones_crm").insert(datos).execute()

        item = res.data[0] if res.data else datos
        return {"success": True, "mensaje": "Plantilla guardada exitosamente.", "plantilla": item}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error guardando plantilla de indicación: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.put("/api/indicaciones/plantillas/{plantilla_id}")
def update_plantilla_indicacion_crm_api(
    plantilla_id: str,
    payload: Dict[str, Any] = Body(...),
    current_user: Optional[Dict[str, Any]] = Depends(get_optional_user),
):
    """
    Actualiza una plantilla de indicación médica en el CRM.
    """
    payload["id"] = plantilla_id
    return save_plantilla_indicacion_crm_api(payload, current_user=current_user)

@app.delete("/api/indicaciones/plantillas/{plantilla_id}")
def delete_plantilla_indicacion_crm_api(
    plantilla_id: str,
    current_user: Optional[Dict[str, Any]] = Depends(get_optional_user),
):
    """
    Elimina una plantilla de indicación médica en el CRM.
    """
    try:
        if not supabase or not is_valid_uuid(plantilla_id):
            raise HTTPException(status_code=400, detail="ID de plantilla inválido.")
        curr = supabase.table("plantillas_indicaciones_crm").select("id, usuario_id").eq("id", plantilla_id).limit(1).execute()
        if not curr.data:
            raise HTTPException(status_code=404, detail="Plantilla no encontrada.")
        uid = (current_user or {}).get("user_id") or (current_user or {}).get("id")
        is_admin = bool(uid and HistoriaOftalmoService._is_user_admin(str(uid)))
        owner_id = curr.data[0].get("usuario_id")
        if owner_id is None and not is_admin:
            raise HTTPException(status_code=403, detail="Solo los administradores pueden eliminar plantillas globales.")
        if owner_id is not None and (not uid or (str(owner_id) != str(uid) and not is_admin)):
            raise HTTPException(status_code=403, detail="No tenés permiso para eliminar esta plantilla personal.")
        supabase.table("plantillas_indicaciones_crm").delete().eq("id", plantilla_id).execute()
        return {"success": True, "mensaje": "Plantilla eliminada exitosamente."}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error al eliminar plantilla {plantilla_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.patch("/api/indicaciones/plantillas/{plantilla_id}/toggle-activo")
def toggle_activo_plantilla_indicacion_api(
    plantilla_id: str,
    current_user: Optional[Dict[str, Any]] = Depends(get_optional_user),
):
    """
    Alterna el estado activo/inactivo de una plantilla de indicación médica.
    """
    try:
        if not supabase or not is_valid_uuid(plantilla_id):
            raise HTTPException(status_code=400, detail="ID de plantilla inválido.")
        curr = supabase.table("plantillas_indicaciones_crm").select("activo, usuario_id").eq("id", plantilla_id).limit(1).execute()
        if not curr.data:
            raise HTTPException(status_code=404, detail="Plantilla no encontrada.")
        uid = (current_user or {}).get("user_id") or (current_user or {}).get("id")
        is_admin = bool(uid and HistoriaOftalmoService._is_user_admin(str(uid)))
        owner_id = curr.data[0].get("usuario_id")
        if owner_id is None and not is_admin:
            raise HTTPException(status_code=403, detail="Solo los administradores pueden modificar plantillas globales.")
        if owner_id is not None and (not uid or (str(owner_id) != str(uid) and not is_admin)):
            raise HTTPException(status_code=403, detail="No tenés permiso para modificar esta plantilla personal.")
        nuevo_estado = not curr.data[0]["activo"]
        res = supabase.table("plantillas_indicaciones_crm").update({"activo": nuevo_estado, "updated_at": datetime.now().isoformat()}).eq("id", plantilla_id).execute()
        return {"success": True, "activo": nuevo_estado, "plantilla": res.data[0] if res.data else None}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error al cambiar estado de plantilla {plantilla_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/indicaciones/importar-geclisa/{pim_id}")
def importar_plantilla_geclisa_api(pim_id: int):
    """
    Importa una plantilla de Geclisa (1 de las 107) a la biblioteca de plantillas del CRM.
    """
    try:
        from app.services.indicaciones_service import importar_plantilla_geclisa_a_crm
        res = importar_plantilla_geclisa_a_crm(pim_id)
        if not res.get("success"):
            raise HTTPException(status_code=400, detail=res.get("error", "Error al importar plantilla."))
        return res
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error importando plantilla Geclisa #{pim_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/nomenclador/practicas/{practica_id}/indicaciones")
def get_practicas_indicaciones_api(practica_id: str):
    """
    Lista las indicaciones vinculadas (1 a N) a una práctica quirúrgica.
    """
    try:
        from app.db import get_indicaciones_de_practica
        indicaciones = get_indicaciones_de_practica(practica_id)
        return {
            "success": True,
            "total": len(indicaciones),
            "indicaciones": indicaciones
        }
    except Exception as e:
        logger.error(f"Error al obtener indicaciones de práctica {practica_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/nomenclador/practicas/{practica_id}/indicaciones")
def guardar_practicas_indicaciones_api(practica_id: str, payload: Dict[str, Any] = Body(...)):
    """
    Guarda o actualiza en bloque las indicaciones vinculadas (1 a N) para una práctica quirúrgica.
    """
    try:
        from app.db import guardar_indicaciones_de_practica
        asignaciones = payload.get("indicaciones", [])
        ok = guardar_indicaciones_de_practica(practica_id, asignaciones)
        if not ok:
            raise HTTPException(status_code=500, detail="No se pudieron guardar las indicaciones para la práctica.")
        return {
            "success": True,
            "mensaje": f"Se configuraron {len(asignaciones)} indicaciones correctamente para la práctica."
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error al guardar asignaciones de indicaciones: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/indicaciones/resolver-sugerencia")
def resolver_sugerencia_indicacion_api(payload: Dict[str, Any] = Body(...)):
    """
    Resuelve inteligentemente la plantilla sugerida según médico cirujano, práctica del nomenclador y fase clínica.
    """
    try:
        from app.services.indicaciones_service import resolver_plantilla_sugerida
        res = resolver_plantilla_sugerida(
            practica_nombre=payload.get("practica_nombre"),
            practica_codigo=payload.get("practica_codigo"),
            medico_nombre=payload.get("medico_nombre"),
            practica_id=payload.get("practica_id"),
            prestador_id=payload.get("prestador_id") or payload.get("medico_id"),
            tipo_fase=payload.get("tipo_fase") or payload.get("fase") or payload.get("tipo_documento")
        )
        return res
    except Exception as e:
        logger.error(f"Error al resolver sugerencia de indicación médica: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/indicaciones/preview-pdf")
def preview_pdf_indicacion_api(request: Request, payload: Dict[str, Any] = Body(...)):
    """
    Genera en memoria el PDF de indicación médica con ReportLab y retorna los bytes para previsualización inmediata.
    """
    try:
        from app.services.indicaciones_pdf_service import generar_pdf_indicacion_medica
        from app.auth import resolve_authenticated_physician
        from app.db import supabase
        datos_emision = dict(payload.get("datos_emision") or payload)
        config_diseno = payload.get("config_diseno") or {}

        es_borrador = bool(payload.get("es_borrador"))
        has_real_patient = bool(
            datos_emision.get("paciente_id")
            or payload.get("paciente_id")
            or datos_emision.get("asesoria_id")
            or payload.get("asesoria_id")
        )
        if not es_borrador and has_real_patient:
            try:
                resolve_authenticated_physician(request)
            except HTTPException:
                es_borrador = True

        # Si faltan datos demográficos clave del paciente, consultar en Supabase
        afiliado = datos_emision.get("paciente_afiliado")
        domicilio = datos_emision.get("paciente_domicilio")
        dni = datos_emision.get("paciente_dni")

        if (not afiliado or str(afiliado).strip() == "-" or not domicilio or str(domicilio).strip() == "-") and supabase:
            pac_id = datos_emision.get("paciente_id") or payload.get("paciente_id")
            as_id = payload.get("asesoria_id") or datos_emision.get("asesoria_id")
            p_rec = None
            if pac_id:
                r = supabase.table("pacientes").select("*").eq("id", pac_id).limit(1).execute()
                if r.data: p_rec = r.data[0]
            elif as_id:
                r = supabase.table("asesorias_quirurgicas").select("*, pacientes(*)").eq("id", as_id).limit(1).execute()
                if r.data and r.data[0].get("pacientes"): p_rec = r.data[0]["pacientes"]
            elif dni and str(dni).strip() != "-":
                clean_dni = str(dni).replace(".", "").strip()
                r = supabase.table("pacientes").select("*").ilike("dni", f"%{clean_dni}%").limit(1).execute()
                if r.data: p_rec = r.data[0]

            if p_rec:
                if not datos_emision.get("paciente_dni") or datos_emision.get("paciente_dni") == "-":
                    datos_emision["paciente_dni"] = p_rec.get("dni")
                if not datos_emision.get("paciente_obra_social") or datos_emision.get("paciente_obra_social") == "-":
                    datos_emision["paciente_obra_social"] = p_rec.get("obra_social")
                if not datos_emision.get("paciente_plan"):
                    datos_emision["paciente_plan"] = p_rec.get("plan_cobertura") or ""
                if not afiliado or str(afiliado).strip() == "-":
                    datos_emision["paciente_afiliado"] = p_rec.get("nro_afiliado") or p_rec.get("numero_afiliado") or "-"
                if not domicilio or str(domicilio).strip() == "-":
                    datos_emision["paciente_domicilio"] = p_rec.get("direccion") or p_rec.get("domicilio") or "-"

        # Si viene asesoria_id, asegurar datos de cirujano si no vinieron completos
        as_id = payload.get("asesoria_id") or datos_emision.get("asesoria_id")
        if as_id and supabase and (not datos_emision.get("medico_nombre") or not datos_emision.get("medico_matricula")):
            try:
                r_as = supabase.table("asesorias_quirurgicas").select("medico_cirujano_id, medico_cirujano_nombre, medico_cirujano_matricula").eq("id", as_id).limit(1).execute()
                if r_as.data and len(r_as.data) > 0:
                    d_as = r_as.data[0]
                    if not datos_emision.get("medico_nombre"):
                        datos_emision["medico_nombre"] = d_as.get("medico_cirujano_nombre")
                    if not datos_emision.get("medico_id"):
                        datos_emision["medico_id"] = d_as.get("medico_cirujano_id")
                    if not datos_emision.get("medico_matricula"):
                        datos_emision["medico_matricula"] = d_as.get("medico_cirujano_matricula")
            except Exception as e_as:
                logger.warning(f"Aviso obteniendo cirujano de asesoría en preview: {e_as}")

        resultado = generar_pdf_indicacion_medica(
            datos_emision,
            config_diseno=config_diseno,
            guardar_en_disco=False,
            es_borrador=es_borrador,
        )
        return Response(
            content=resultado["pdf_bytes"],
            media_type="application/pdf",
            headers={
                "Content-Disposition": "inline; filename=preview_indicacion.pdf",
                "Cache-Control": "no-store",
            }
        )
    except Exception as e:
        logger.error(f"Error generando preview de PDF de indicación: {e}")
        raise HTTPException(status_code=500, detail=str(e))

def _resolver_operador_autenticado(request: Request) -> Tuple[str, str]:
    """Extrae operador_id y operador_nombre de forma confiable desde el JWT en request.state.user."""
    user = getattr(request.state, "user", None)
    if not isinstance(user, dict) or not user.get("sub") or str(user.get("role") or "").lower() == "anon":
        raise HTTPException(
            status_code=401,
            detail="Sesión de usuario autenticado requerida para emitir o editar indicaciones."
        )
    op_id = str(user.get("sub"))
    meta = user.get("user_metadata") or {}
    op_nombre = meta.get("nombre_completo") or meta.get("full_name") or meta.get("nombre")
    if not op_nombre and supabase:
        try:
            u_res = supabase.table("usuarios_perfil").select("nombre_completo, email").eq("id", op_id).limit(1).execute()
            if u_res.data:
                u = u_res.data[0]
                op_nombre = u.get("nombre_completo") or u.get("email") or ""
        except Exception:
            pass
    if not op_nombre:
        op_nombre = user.get("email") or op_id
    return op_id, str(op_nombre)


@app.post("/api/expediente-quirurgico/{asesoria_id}/emitir-indicaciones")
def emitir_indicaciones_expediente_api(asesoria_id: str, request: Request, payload: Dict[str, Any] = Body(default={})):
    """
    Emite la indicación médica oficial a través de `prescripciones_service.emitir_directo()`
    cuando la invoca un médico habilitado. Bloquea con HTTP 403 a usuarios no médicos.
    """
    try:
        from app.auth import resolve_authenticated_physician
        from app.services import prescripciones_service as rx_svc
        try:
            physician = resolve_authenticated_physician(request)
        except HTTPException as auth_exc:
            if auth_exc.status_code == 403:
                raise HTTPException(
                    status_code=403,
                    detail="Solo médicos habilitados pueden emitir indicaciones directamente. Creá un borrador vía POST /api/prescripciones/borradores para la Bandeja de Firma Médica.",
                )
            raise

        _verificar_conflicto_prescripcion_legacy("asesoria_id", asesoria_id)
        paciente_id = payload.get("paciente_id")
        if not paciente_id and supabase and is_valid_uuid(asesoria_id):
            as_res = supabase.table("asesorias_quirurgicas").select("paciente_id").eq("id", asesoria_id).limit(1).execute()
            if as_res.data:
                paciente_id = as_res.data[0].get("paciente_id")
        if not paciente_id:
            raise HTTPException(status_code=404, detail="No se pudo resolver el paciente del expediente quirúrgico.")

        modulos = payload.get("modulos") or []
        texto_ind = payload.get("texto_indicaciones") or rx_svc.consolidar_texto_indicacion(modulos=modulos)
        if not (texto_ind and str(texto_ind).strip()):
            raise HTTPException(status_code=422, detail="Debe incluir texto o módulos de indicaciones médicas.")

        emit_res = rx_svc.emitir_directo(
            {
                "tipo": "certificado" if payload.get("tipo_documento") == "certificado" else "indicacion",
                "origen": "asesoramiento",
                "paciente_id": paciente_id,
                "asesoria_id": asesoria_id,
                "idempotency_key": payload.get("idempotency_key") or str(uuid.uuid4()),
                "titulo_documento": payload.get("titulo_documento") or "INDICACIONES MÉDICAS",
                "diagnostico": payload.get("practica_nombre") or "Cirugía oftalmológica",
                "texto_indicacion": texto_ind,
                "enviar_whatsapp": bool(payload.get("enviar_whatsapp", True)),
                "telefono_confirmado": payload.get("telefono_override"),
            },
            physician=physician,
        )
        p = emit_res.get("prescripcion") or {}
        return {
            "success": True,
            "prescripcion": p,
            "geclisa_im_id": p.get("geclisa_im_id"),
            "whatsapp_status": p.get("whatsapp_status"),
            "pdf_url": f"/api/prescripciones/{p['id']}/pdf" if p.get("id") else None,
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error al emitir indicación médica para expediente {asesoria_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/expediente-quirurgico/{asesoria_id}/historial-indicaciones")
def get_historial_indicaciones_expediente_api(asesoria_id: str):
    """
    Consulta el historial de emisiones de indicaciones médicas para un expediente quirúrgico específico.
    """
    try:
        if not supabase or not is_valid_uuid(asesoria_id):
            return {"success": False, "emisiones": []}
        
        res = supabase.table("emisiones_indicaciones_geclisa").select("*").eq("asesoria_id", asesoria_id).order("created_at", desc=True).execute()
        return {"success": True, "total": len(res.data or []), "emisiones": res.data or []}
    except Exception as e:
        logger.error(f"Error consultando historial de indicaciones para expediente {asesoria_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/indicaciones/emisiones")
def get_todas_emisiones_indicaciones_api(limit: int = 50, offset: int = 0):
    """
    Lista el historial global de emisiones de indicaciones médicas para el panel de Ajustes y Auditoría.
    """
    try:
        if not supabase:
            return {"success": False, "emisiones": []}
        res = (
            supabase.table("emisiones_indicaciones_geclisa")
            .select("*, asesorias_quirurgicas(id, codigo, estado, ojo), pacientes(id, nombre, dni, telefono)")
            .order("created_at", desc=True)
            .range(offset, offset + limit - 1)
            .execute()
        )
        return {"success": True, "total": len(res.data or []), "emisiones": res.data or []}
    except Exception as e:
        logger.error(f"Error listando todas las emisiones de indicaciones: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/indicaciones/emisiones/{emision_id}/versiones")
def get_versiones_emision_indicacion_api(emision_id: str):
    """
    Lista el historial versionado e inmutable de una emisión de indicaciones médicas.
    """
    if not supabase or not is_valid_uuid(emision_id):
        raise HTTPException(status_code=400, detail="Identificador de emisión inválido.")
    try:
        em_check = supabase.table("emisiones_indicaciones_geclisa").select("id, version_actual").eq("id", emision_id).limit(1).execute()
        if not em_check.data:
            raise HTTPException(status_code=404, detail="Emisión no encontrada.")
        v_res = (
            supabase.table("emisiones_indicaciones_versiones")
            .select("*")
            .eq("emision_id", emision_id)
            .order("version_numero", desc=True)
            .execute()
        )
        return {
            "success": True,
            "emision_id": emision_id,
            "version_actual": em_check.data[0].get("version_actual") or 1,
            "versiones": v_res.data or []
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error consultando versiones de indicación {emision_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.put("/api/indicaciones/emisiones/{emision_id}/reeditar")
def reeditar_indicacion_api(emision_id: str, request: Request, payload: Dict[str, Any] = Body(...)):
    """
    Permite reeditar una indicación médica emitida únicamente a médicos habilitados (HTTP 403 a no médicos).
    """
    try:
        from app.auth import resolve_authenticated_physician
        try:
            resolve_authenticated_physician(request)
        except HTTPException as auth_exc:
            if auth_exc.status_code == 403:
                raise HTTPException(
                    status_code=403,
                    detail="Solo médicos habilitados pueden emitir o reeditar indicaciones directamente. Creá un borrador vía POST /api/prescripciones/borradores para la Bandeja de Firma Médica.",
                )
            raise
        from app.services.indicaciones_service import reeditar_emision_indicaciones
        operador_id, operador_nombre = _resolver_operador_autenticado(request)
        texto = payload.get("texto_indicaciones") or payload.get("cuerpo_indicaciones")
        modulos = payload.get("modulos")
        if not texto and not modulos:
            raise HTTPException(status_code=400, detail="Debe incluir al menos un módulo o texto de indicaciones.")
        
        meds = payload.get("medicamentos")
        cuidados = payload.get("cuidados_generales")
        alarmas = payload.get("pautas_alarma")
        reenviar_wa = payload.get("reenviar_whatsapp", True)
        usu = payload.get("usu_modificacion") or operador_nombre
        fecha_emision = payload.get("fecha_emision")
        expected_version = payload.get("expected_version")

        res = reeditar_emision_indicaciones(
            emision_id=emision_id,
            texto_indicaciones=texto,
            medicamentos=meds,
            cuidados_generales=cuidados,
            pautas_alarma=alarmas,
            reenviar_whatsapp=reenviar_wa,
            usu_modificacion=usu,
            fecha_emision=fecha_emision,
            operador_id=operador_id,
            operador_nombre=operador_nombre,
            modulos=modulos,
            expected_version=expected_version
        )
        if not res.get("success"):
            status_err = res.get("status_code") or (409 if res.get("conflict") else 400)
            raise HTTPException(status_code=status_err, detail=res.get("error", "Error reeditando indicación."))
        return res
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error al reeditar indicación {emision_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/indicaciones/emisiones/{emision_id}/reenviar-whatsapp")
def reenviar_whatsapp_indicacion_api(emision_id: str, payload: Dict[str, Any] = Body(default={})):
    """
    Reenvía el PDF oficial de una indicación/orden médica previamente emitida por WhatsApp al paciente.
    """
    try:
        from app.services.indicaciones_service import despachar_indicacion_por_whatsapp
        if not supabase or not is_valid_uuid(emision_id):
            raise HTTPException(status_code=400, detail="ID de emisión inválido.")

        res_em = supabase.table("emisiones_indicaciones_geclisa").select("*, pacientes(*)").eq("id", emision_id).limit(1).execute()
        if not res_em.data or len(res_em.data) == 0:
            raise HTTPException(status_code=404, detail="No se encontró el registro de la indicación médica.")

        em = res_em.data[0]
        pac = em.get("pacientes") or {}
        paciente_id = em.get("paciente_id")
        paciente_tel = pac.get("telefono")
        paciente_nom = pac.get("nombre") or em.get("paciente_nombre") or "Paciente"
        practica_nom = em.get("practica_nombre") or "Procedimiento Quirúrgico"
        pdf_url = em.get("pdf_url")
        titulo_doc = em.get("titulo_documento") or "DOCUMENTO MÉDICO OFICIAL"

        if not paciente_tel:
            raise HTTPException(status_code=400, detail="El paciente no tiene un número de WhatsApp registrado.")

        backend_base = (
            os.getenv("BACKEND_PUBLIC_URL")
            or os.getenv("BACKEND_URL")
            or "https://crmagenticonube-production.up.railway.app"
        ).rstrip("/")
        full_pdf_link = f"{backend_base}{pdf_url}"

        mensaje_wa = (
            f"📋 *{titulo_doc.upper()} - CENTRO VISIÓN*\n\n"
            f"Estimado/a *{paciente_nom}*,\n"
            f"Le reenviamos su documento médico oficial correspondiente a *{practica_nom}*.\n\n"
            f"📄 *Descargue su documento aquí:*\n{full_pdf_link}\n\n"
            f"_Centro Visión - Cuidamos su salud visual_"
        )

        operador_id = payload.get("operador_id")
        operador_nombre = payload.get("operador_nombre")

        st_wa, wa_send = despachar_indicacion_por_whatsapp(
            paciente_id=paciente_id,
            paciente_telefono=paciente_tel,
            paciente_nombre=paciente_nom,
            practica_nombre=practica_nom,
            mensaje_wa=mensaje_wa,
            pdf_url=pdf_url,
            emision_uuid=emision_id,
            operador_id=operador_id,
            operador_nombre=operador_nombre
        )

        supabase.table("emisiones_indicaciones_geclisa").update({
            "whatsapp_status": st_wa,
            "whatsapp_mensaje_id": wa_send.get("messages", [{}])[0].get("id") if isinstance(wa_send, dict) and wa_send.get("messages") else None
        }).eq("id", emision_id).execute()

        return {
            "success": True,
            "whatsapp_status": st_wa,
            "mensaje": "Documento reenviado por WhatsApp exitosamente." if st_wa == "enviado" else "El mensaje fue despachado o programado por WhatsApp."
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error reenviando indicación {emision_id} por WhatsApp: {e}")
        raise HTTPException(status_code=500, detail=str(e))

# ====================================================================
# ENDPOINTS: PLANTILLAS MAESTRAS DE PREPARACIONES
# ====================================================================

@app.get("/api/nomenclador/plantillas/preparaciones")
def list_plantillas_preparaciones_api():
    try:
        data = get_plantillas_preparaciones()
        return {"success": True, "total": len(data), "plantillas": data}
    except Exception as e:
        logger.error(f"Error listando plantillas de preparaciones: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/nomenclador/plantillas/preparaciones")
def create_plantilla_preparacion_api(payload: Dict[str, Any] = Body(...)):
    try:
        if not payload.get("titulo") or not payload.get("texto_indicaciones"):
            raise HTTPException(status_code=400, detail="El título y las indicaciones son obligatorios.")
        item = create_plantilla_preparacion(payload)
        return {"success": True, "mensaje": "Plantilla de preparación creada con éxito.", "plantilla": item}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error creando plantilla de preparación: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.put("/api/nomenclador/plantillas/preparaciones/{plantilla_id}")
def update_plantilla_preparacion_api(plantilla_id: str, payload: Dict[str, Any] = Body(...)):
    try:
        item = update_plantilla_preparacion(plantilla_id, payload)
        return {"success": True, "mensaje": "Plantilla de preparación actualizada.", "plantilla": item}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error actualizando plantilla de preparación: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.delete("/api/nomenclador/plantillas/preparaciones/{plantilla_id}")
def delete_plantilla_preparacion_api(plantilla_id: str):
    try:
        ok = delete_plantilla_preparacion(plantilla_id)
        return {"success": ok, "mensaje": "Plantilla de preparación eliminada."}
    except Exception as e:
        logger.error(f"Error eliminando plantilla de preparación: {e}")
        raise HTTPException(status_code=500, detail=str(e))

# ====================================================================
# ENDPOINTS: PLANTILLAS MAESTRAS DE CONSENTIMIENTOS INFORMADOS
# ====================================================================

@app.get("/api/nomenclador/plantillas/consentimientos")
def list_plantillas_consentimientos_api():
    try:
        data = get_plantillas_consentimientos()
        return {"success": True, "total": len(data), "plantillas": data}
    except Exception as e:
        logger.error(f"Error listando plantillas de consentimientos: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/nomenclador/plantillas/consentimientos")
def create_plantilla_consentimiento_api(payload: Dict[str, Any] = Body(...)):
    try:
        if not payload.get("titulo") or not payload.get("cuerpo_legal"):
            raise HTTPException(status_code=400, detail="El título y el cuerpo legal son obligatorios.")
        item = create_plantilla_consentimiento(payload)
        return {"success": True, "mensaje": "Plantilla de consentimiento creada con éxito.", "plantilla": item}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error creando plantilla de consentimiento: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.put("/api/nomenclador/plantillas/consentimientos/{plantilla_id}")
def update_plantilla_consentimiento_api(plantilla_id: str, payload: Dict[str, Any] = Body(...)):
    try:
        item = update_plantilla_consentimiento(plantilla_id, payload)
        return {"success": True, "mensaje": "Plantilla de consentimiento actualizada.", "plantilla": item}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error actualizando plantilla de consentimiento: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.delete("/api/nomenclador/plantillas/consentimientos/{plantilla_id}")
def delete_plantilla_consentimiento_api(plantilla_id: str):
    try:
        ok = delete_plantilla_consentimiento(plantilla_id)
        return {"success": ok, "mensaje": "Plantilla de consentimiento eliminada."}
    except Exception as e:
        logger.error(f"Error eliminando plantilla de consentimiento: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# ====================================================================
# ENDPOINTS: PLANTILLAS DE DESCRIPCIÓN QUIRÚRGICA (NOMENCLADOR)
# ====================================================================

class PlantillaDescripcionCirugiaPayload(BaseModel):
    nombre: str
    contenido: str

class AsociarCodigosDescripcionCirugiaPayload(BaseModel):
    codigos: List[str] = []

@app.get("/api/nomenclador/plantillas-descripcion-cirugia")
def list_plantillas_descripcion_cirugia_api():
    try:
        items = listar_plantillas_descripcion_cirugia()
        return {"success": True, "plantillas": items}
    except Exception as e:
        logger.error(f"Error listando plantillas de descripción quirúrgica: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/nomenclador/plantillas-descripcion-cirugia")
def create_plantilla_descripcion_cirugia_api(payload: PlantillaDescripcionCirugiaPayload):
    try:
        item = guardar_plantilla_descripcion_cirugia(payload.model_dump())
        return {"success": True, "plantilla": item}
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception as e:
        logger.error(f"Error creando plantilla de descripción quirúrgica: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.put("/api/nomenclador/plantillas-descripcion-cirugia/{plantilla_id}")
def update_plantilla_descripcion_cirugia_api(plantilla_id: str, payload: PlantillaDescripcionCirugiaPayload):
    try:
        item = guardar_plantilla_descripcion_cirugia(payload.model_dump(), plantilla_id=plantilla_id)
        return {"success": True, "plantilla": item}
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception as e:
        logger.error(f"Error actualizando plantilla de descripción quirúrgica: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.delete("/api/nomenclador/plantillas-descripcion-cirugia/{plantilla_id}")
def delete_plantilla_descripcion_cirugia_api(plantilla_id: str):
    try:
        ok = eliminar_plantilla_descripcion_cirugia(plantilla_id)
        return {"success": ok}
    except Exception as e:
        logger.error(f"Error eliminando plantilla de descripción quirúrgica: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.put("/api/nomenclador/plantillas-descripcion-cirugia/{plantilla_id}/codigos")
def asociar_codigos_descripcion_cirugia_api(plantilla_id: str, payload: AsociarCodigosDescripcionCirugiaPayload):
    try:
        res = asociar_codigos_plantilla_descripcion_cirugia(plantilla_id, payload.codigos)
        return {"success": True, **res}
    except Exception as e:
        logger.error(f"Error asociando códigos a plantilla de descripción quirúrgica {plantilla_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/nomenclador/descripcion-cirugia/resolver")
def resolver_descripcion_cirugia_api(
    practica_codigo: Optional[str] = None,
    practica_nombre: Optional[str] = None,
):
    try:
        res = resolver_descripcion_cirugia_por_practica(practica_codigo=practica_codigo, practica_nombre=practica_nombre)
        return {"success": True, **res}
    except Exception as e:
        logger.error(f"Error resolviendo descripción quirúrgica: {e}")
        raise HTTPException(status_code=500, detail=str(e))

# ====================================================================
# ENDPOINTS: HISTORIAL Y CRUD DE ARANCELES (1:N) POR PRÁCTICA
# ====================================================================

@app.get("/api/nomenclador/practicas/{practica_id}/aranceles")
def get_aranceles_practica_api(practica_id: str):
    try:
        data = get_aranceles_por_practica(practica_id)
        return {"success": True, "total": len(data), "aranceles": data}
    except Exception as e:
        logger.error(f"Error al obtener aranceles de la práctica {practica_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/nomenclador/practicas/{practica_id}/aranceles")
def crear_arancel_practica_api(practica_id: str, payload: Dict[str, Any] = Body(...)):
    try:
        item = crear_arancel_practica(practica_id, payload)
        return {"success": True, "mensaje": "Tarifa agregada al historial con éxito.", "arancel": item}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error al crear arancel para práctica {practica_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.put("/api/nomenclador/aranceles/{arancel_id}")
def actualizar_arancel_api(arancel_id: str, payload: Dict[str, Any] = Body(...)):
    try:
        item = actualizar_arancel(arancel_id, payload)
        return {"success": True, "mensaje": "Tarifa actualizada con éxito.", "arancel": item}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error al actualizar arancel {arancel_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.delete("/api/nomenclador/aranceles/{arancel_id}")
def eliminar_arancel_api(arancel_id: str):
    try:
        ok = eliminar_arancel(arancel_id)
        return {"success": ok, "mensaje": "Tarifa eliminada del historial."}
    except Exception as e:
        logger.error(f"Error al eliminar arancel {arancel_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/nomencladores")
def get_all_nomencladores():
    """
    Lista todos los nomencladores configurados en el CRM.
    """
    try:
        data = list_nomencladores()
        return {"success": True, "nomencladores": data}
    except Exception as e:
        logger.error(f"Error al obtener nomencladores: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/nomencladores")
def crear_nuevo_nomenclador(payload: Dict[str, Any] = Body(...)):
    """
    Crea un nuevo nomenclador en el CRM (con moneda ARS o USD).
    """
    try:
        if not payload.get("nombre"):
            raise HTTPException(status_code=400, detail="El nombre del nomenclador es obligatorio.")
        creado = create_nomenclador(payload)
        return {"success": True, "mensaje": "Nomenclador creado exitosamente.", "nomenclador": creado}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error al crear nomenclador: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.put("/api/nomencladores/{nomenclador_id}")
def editar_nomenclador(nomenclador_id: str, payload: Dict[str, Any] = Body(...)):
    """
    Actualiza datos de un nomenclador.
    """
    try:
        act = update_nomenclador(nomenclador_id, payload)
        return {"success": True, "mensaje": "Nomenclador actualizado.", "nomenclador": act}
    except Exception as e:
        logger.error(f"Error al actualizar nomenclador {nomenclador_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.delete("/api/nomencladores/{nomenclador_id}")
def borrar_nomenclador(nomenclador_id: str):
    """
    Elimina un nomenclador y todas sus prácticas asociadas.
    """
    try:
        ok = delete_nomenclador(nomenclador_id)
        return {"success": ok, "mensaje": "Nomenclador eliminado exitosamente."}
    except Exception as e:
        logger.error(f"Error al eliminar nomenclador {nomenclador_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/nomenclador/practicas")
def get_practicas_nomenclador(
    nomenclador_id: Optional[str] = None,
    fecha: Optional[str] = None,
    q: Optional[str] = None,
    limit: int = 100,
    offset: int = 0
):
    """
    Lista las prácticas resolviendo el arancel y moneda vigentes para la fecha.
    """
    try:
        res = list_practicas_con_arancel(
            nomenclador_id=nomenclador_id,
            fecha_consulta=fecha,
            q=q,
            limit=limit,
            offset=offset
        )
        return {"success": True, "total": res["total"], "practicas": res["practicas"]}
    except Exception as e:
        logger.error(f"Error al listar prácticas: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/nomenclador/practicas")
def guardar_practica(payload: Dict[str, Any] = Body(...)):
    """
    Crea o actualiza una práctica individual del catálogo.
    """
    try:
        if not payload.get("nomenclador_id") or not payload.get("codigo") or not payload.get("nombre"):
            raise HTTPException(status_code=400, detail="Nomenclador, código y nombre son obligatorios.")
        guardada = create_or_update_practica(payload)
        return {"success": True, "mensaje": "Práctica guardada correctamente.", "practica": guardada}
    except HTTPException:
        raise
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except CrmConflictError as ce:
        raise HTTPException(status_code=409, detail=str(ce))
    except Exception as e:
        logger.error(f"Error al guardar práctica: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.delete("/api/nomenclador/practicas/{practica_id}")
def borrar_practica(practica_id: str):
    """
    Elimina una práctica del catálogo.
    """
    try:
        ok = delete_practica(practica_id)
        return {"success": ok, "mensaje": "Práctica eliminada."}
    except Exception as e:
        logger.error(f"Error al eliminar práctica {practica_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/nomenclador/practicas/{practica_id}/arancel")
def agregar_arancel_vigencia(practica_id: str, payload: Dict[str, Any] = Body(...)):
    """
    Registra un nuevo arancel con fecha de vigencia para una práctica.
    """
    try:
        if "precio" not in payload:
            raise HTTPException(status_code=400, detail="El precio es obligatorio.")
        nuevo_arancel = upsert_arancel_practica(practica_id, payload)
        return {"success": True, "mensaje": "Arancel con vigencia guardado.", "arancel": nuevo_arancel}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error al registrar arancel: {e}")
        raise HTTPException(status_code=500, detail=str(e))



# ====================================================================
# IMPORTADOR Y EXPORTADOR MASIVO EXCEL (.XLSX / .CSV)
# ====================================================================

@app.post("/api/nomenclador/importar-excel")
async def importar_practicas_excel(
    file: UploadFile = File(...),
    nomenclador_id: str = Form(...),
    modo: str = Form("upsert"),
    default_vigencia_desde: Optional[str] = Form(None),
    default_vigencia_hasta: Optional[str] = Form(None),
    default_moneda: str = Form("ARS")
):
    """
    Procesa la importación masiva de prácticas y aranceles desde un archivo Excel o CSV.
    """
    try:
        nom = get_nomenclador_by_id(nomenclador_id)
        if not nom:
            raise HTTPException(status_code=404, detail="El Nomenclador de destino no existe.")
            
        moneda_nom = default_moneda or nom.get("moneda_default", "ARS")
        contents = await file.read()
        filename = (file.filename or "").lower()
        
        parsed_rows = []
        
        if filename.endswith(".xlsx") or filename.endswith(".xls"):
            wb = openpyxl.load_workbook(io.BytesIO(contents), data_only=True)
            sheet = wb.active
            
            headers = []
            for cell in sheet[1]:
                val = str(cell.value or "").strip().lower()
                headers.append(val)
                
            def get_col_idx(names):
                for name in names:
                    for i, h in enumerate(headers):
                        if name in h:
                            return i
                return -1
                
            col_cod = get_col_idx(["cod", "codigo", "código", "id"])
            col_nom = get_col_idx(["nom", "nombre", "practica", "práctica", "descripcion", "descripción"])
            col_cat = get_col_idx(["cat", "categoria", "categoría", "tipo", "rubro"])
            col_pre = get_col_idx(["pre", "precio", "arancel", "valor", "importe", "monto"])
            col_mon = get_col_idx(["mon", "moneda", "currency"])
            col_vdes = get_col_idx(["desde", "vigencia_desde", "inicio"])
            col_vhas = get_col_idx(["hasta", "vigencia_hasta", "fin"])
            
            if col_cod == -1 or col_nom == -1:
                raise HTTPException(status_code=400, detail="El archivo Excel debe contener al menos las columnas 'Código' y 'Nombre/Práctica'.")
                
            for row in sheet.iter_rows(min_row=2, values_only=True):
                if not row or not any(row):
                    continue
                codigo = str(row[col_cod] or "").strip()
                nombre = str(row[col_nom] or "").strip()
                if not codigo or not nombre:
                    continue
                    
                categoria = str(row[col_cat] or "General").strip() if col_cat != -1 and row[col_cat] else "General"
                precio = row[col_pre] if col_pre != -1 and row[col_pre] is not None else 0.0
                moneda = str(row[col_mon] or moneda_nom).strip().upper() if col_mon != -1 and row[col_mon] else moneda_nom
                
                v_desde = None
                if col_vdes != -1 and row[col_vdes]:
                    v_raw = row[col_vdes]
                    v_desde = v_raw.strftime("%Y-%m-%d") if hasattr(v_raw, "strftime") else str(v_raw).strip()
                    
                v_hasta = None
                if col_vhas != -1 and row[col_vhas]:
                    v_raw = row[col_vhas]
                    v_hasta = v_raw.strftime("%Y-%m-%d") if hasattr(v_raw, "strftime") else str(v_raw).strip()
                    
                parsed_rows.append({
                    "codigo": codigo,
                    "nombre": nombre,
                    "categoria": categoria,
                    "precio": precio,
                    "moneda": moneda,
                    "vigencia_desde": v_desde,
                    "vigencia_hasta": v_hasta
                })
        elif filename.endswith(".csv"):
            text_content = contents.decode("utf-8-sig", errors="ignore")
            delimiter = ";" if ";" in text_content[:200] else ","
            reader = csv.DictReader(text_content.splitlines(), delimiter=delimiter)
            
            for row in reader:
                norm_row = {k.strip().lower(): v for k, v in row.items() if k}
                codigo = norm_row.get("codigo") or norm_row.get("código") or norm_row.get("cod") or ""
                nombre = norm_row.get("nombre") or norm_row.get("practica") or norm_row.get("práctica") or norm_row.get("descripcion") or ""
                if not codigo or not nombre:
                    continue
                categoria = norm_row.get("categoria") or norm_row.get("categoría") or "General"
                precio = norm_row.get("precio") or norm_row.get("arancel") or norm_row.get("valor") or 0.0
                moneda = norm_row.get("moneda") or moneda_nom
                v_desde = norm_row.get("vigencia_desde") or norm_row.get("desde")
                v_hasta = norm_row.get("vigencia_hasta") or norm_row.get("hasta")
                
                parsed_rows.append({
                    "codigo": str(codigo).strip(),
                    "nombre": str(nombre).strip(),
                    "categoria": str(categoria).strip(),
                    "precio": precio,
                    "moneda": str(moneda).strip().upper(),
                    "vigencia_desde": v_desde,
                    "vigencia_hasta": v_hasta
                })
        else:
            raise HTTPException(status_code=400, detail="Formato no soportado. Por favor sube un archivo .xlsx o .csv")
            
        if not parsed_rows:
            raise HTTPException(status_code=400, detail="No se encontraron filas con datos válidos en el archivo.")
            
        res_import = bulk_import_practicas_aranceles(
            nomenclador_id=nomenclador_id,
            rows=parsed_rows,
            modo=modo,
            default_vigencia_desde=default_vigencia_desde,
            default_vigencia_hasta=default_vigencia_hasta,
            default_moneda=moneda_nom
        )
        
        return {
            "success": True,
            "mensaje": f"Se procesaron {res_import['total_procesadas']} filas exitosamente ({res_import['insertadas']} aranceles actualizados).",
            "detalle": res_import
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error al importar Excel: {e}")
        raise HTTPException(status_code=500, detail=f"Error durante la importación: {str(e)}")

@app.get("/api/nomenclador/descargar-plantilla")
def descargar_plantilla_excel():
    """
    Genera y descarga un archivo Excel .xlsx oficial con encabezados, instrucciones y filas de muestra en ARS y USD.
    """
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Nomenclador_Plantilla"
    
    headers = ["Codigo", "Nombre", "Categoria", "Precio", "Moneda", "Vigencia_Desde", "Vigencia_Hasta", "Descripcion"]
    ws.append(headers)
    
    header_fill = PatternFill(start_color="1E3A8A", end_color="1E3A8A", fill_type="solid")
    header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    
    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")
        
    ejemplos = [
        ["420101", "Consulta Médica en Consultorio", "Consultas", 8500.00, "ARS", "2026-09-01", "2026-12-31", "Consulta ambulatoria general"],
        ["180104", "Ecografía Ginecológica / Tocoginecológica", "Diagnóstico", 22000.00, "ARS", "2026-09-01", "", "Ecografía pelviana transvaginal"],
        ["FIV-ICSI-01", "Tratamiento FIV + ICSI Alta Complejidad", "Fertilidad", 1500.00, "USD", "2026-09-01", "", "Incluye estimulación y laboratorio"],
        ["KIT-MED-02", "Kit de Medicación y Criopreservación", "Laboratorio", 450.00, "USD", "2026-09-01", "2027-03-01", "Mantenimiento anual"]
    ]
    
    for row in ejemplos:
        ws.append(row)
        
    for col in ws.columns:
        max_len = max(len(str(cell.value or "")) for cell in col)
        col_letter = openpyxl.utils.get_column_letter(col[0].column)
        ws.column_dimensions[col_letter].width = max(max_len + 3, 14)
        
    output = io.BytesIO()
    wb.save(output)
    output.seek(0)
    
    headers_resp = {
        "Content-Disposition": "attachment; filename=plantilla_nomenclador_crm.xlsx"
    }
    return Response(content=output.getvalue(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", headers=headers_resp)

@app.get("/api/nomenclador/exportar-excel")
def exportar_nomenclador_excel(nomenclador_id: Optional[str] = None):
    """
    Exporta el catálogo completo o de un nomenclador específico a un archivo Excel .xlsx descargable.
    """
    try:
        res = list_practicas_con_arancel(nomenclador_id=nomenclador_id, limit=5000)
        practicas = res.get("practicas", [])
        
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Catalogo_Practicas"
        
        headers = ["Nomenclador", "Codigo", "Nombre", "Categoria", "Precio", "Moneda", "Vigencia_Desde", "Vigencia_Hasta", "Estado"]
        ws.append(headers)
        
        header_fill = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")
        header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
        
        for col_idx in range(1, len(headers) + 1):
            cell = ws.cell(row=1, column=col_idx)
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal="center", vertical="center")
            
        for p in practicas:
            estado = "Activa" if p.get("activo") else "Inactiva"
            ws.append([
                p.get("nomenclador_nombre", ""),
                p.get("codigo", ""),
                p.get("nombre", ""),
                p.get("categoria", "General"),
                p.get("precio", 0.0),
                p.get("moneda", "ARS"),
                p.get("vigencia_desde", "") or "",
                p.get("vigencia_hasta", "") or "",
                estado
            ])
            
        for col in ws.columns:
            max_len = max(len(str(cell.value or "")) for cell in col)
            col_letter = openpyxl.utils.get_column_letter(col[0].column)
            ws.column_dimensions[col_letter].width = max(max_len + 3, 14)
            
        output = io.BytesIO()
        wb.save(output)
        output.seek(0)
        
        headers_resp = {
            "Content-Disposition": "attachment; filename=catalogo_nomencladores_crm.xlsx"
        }
        return Response(content=output.getvalue(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", headers=headers_resp)
    except Exception as e:
        logger.error(f"Error al exportar Excel: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# ====================================================================
# ENDPOINTS REST: SISTEMA DE LOGS Y AUDITORÍA EN TIEMPO REAL
# ====================================================================

@app.get("/api/logs")
def consultar_logs_sistema(
    limit: int = 50,
    offset: int = 0,
    nivel: Optional[str] = None,
    modulo: Optional[str] = None,
    search: Optional[str] = None,
    paciente_id: Optional[str] = None,
    desde: Optional[str] = None,
    hasta: Optional[str] = None
):
    """
    Retorna la lista paginada de logs y auditoría del sistema con filtros avanzados.
    """
    try:
        resultado = get_logs(
            limit=limit,
            offset=offset,
            nivel=nivel,
            modulo=modulo,
            search=search,
            paciente_id=paciente_id,
            desde=desde,
            hasta=hasta
        )
        return {
            "success": True,
            "logs": resultado.get("logs", []),
            "total": resultado.get("total", 0)
        }
    except Exception as e:
        logger.error(f"Error al consultar logs: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/logs/stats")
def obtener_estadisticas_logs():
    """
    Retorna métricas consolidadas de salud y volumen de eventos de las últimas 24 horas.
    """
    try:
        stats = get_logs_stats()
        return {"success": True, "stats": stats}
    except Exception as e:
        logger.error(f"Error al calcular estadísticas de logs: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/logs/client")
def registrar_log_desde_cliente(payload: Dict[str, Any] = Body(...)):
    """
    Permite al frontend registrar eventos o errores ocurridos en el navegador del usuario.
    """
    try:
        nivel = payload.get("nivel", "ERROR")
        modulo = payload.get("modulo", "FRONTEND")
        accion = payload.get("accion", "ERROR_CLIENTE")
        mensaje = payload.get("mensaje", "Error reportado desde la interfaz web")
        detalles = payload.get("detalles", {})
        duracion_ms = payload.get("duracion_ms")
        http_status = payload.get("http_status")
        trace = payload.get("trace")

        log_entry = log_event(
            nivel=nivel,
            modulo=modulo,
            accion=accion,
            mensaje=mensaje,
            detalles=detalles,
            duracion_ms=duracion_ms,
            http_status=http_status,
            trace=trace
        )
        return {"success": True, "log": log_entry}
    except Exception as e:
        logger.error(f"Error registrando log de cliente: {e}")
        raise HTTPException(status_code=500, detail=str(e))

# ====================================================================
# ENDPOINTS: MÓDULO DE ASESORÍAS QUIRÚRGICAS (PIPELINE)
# ====================================================================

@app.get("/api/asesorias-quirurgicas/paciente/{paciente_id}")
def obtener_asesorias_paciente(paciente_id: str):
    """
    Retorna el listado de asesorías quirúrgicas de un paciente.
    """
    try:
        asesorias = get_asesorias_by_paciente(paciente_id)
        return {"success": True, "asesorias": asesorias}
    except Exception as e:
        logger.error(f"Error al obtener asesorías del paciente {paciente_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/asesorias-quirurgicas")
@app.post("/api/asesorias-quirurgicas/")
def crear_nueva_asesoria(payload: Dict[str, Any] = Body(...)):
    """
    Crea un nuevo caso de asesoramiento quirúrgico para un paciente.
    """
    if not payload.get("paciente_id"):
        raise HTTPException(status_code=400, detail="El ID del paciente es obligatorio.")
    try:
        asesoria = crear_asesoria_quirurgica(payload)
        return {"success": True, "mensaje": "Caso de asesoría quirúrgica registrado.", "asesoria": asesoria}
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception as e:
        logger.error(f"Error al crear asesoría quirúrgica: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.put("/api/asesorias-quirurgicas/{asesoria_id}")
def actualizar_asesoria(asesoria_id: str, payload: Dict[str, Any] = Body(...)):
    """
    Actualiza estado, fechas, condiciones o notas de un caso quirúrgico.
    """
    try:
        # Validación de obligatoriedad de Práctica Quirúrgica
        if "practica_nombre" in payload:
            nom_p = str(payload.get("practica_nombre") or "").strip()
            if not nom_p or nom_p in ("Nueva Cirugía / Procedimiento", "Práctica Quirúrgica a Determinar", "Cirugía / Procedimiento sin determinar"):
                raise HTTPException(
                    status_code=400,
                    detail="La práctica quirúrgica es obligatoria para guardar el caso quirúrgico."
                )

        # Validación de obligatoriedad de Médico Derivador y Médico Cirujano (Qx)
        if "medico_derivador_nombre" in payload:
            nom_d = str(payload.get("medico_derivador_nombre") or "").strip()
            if not nom_d or nom_d.lower() in ("sin asignar", "a designar", "derivador sin asignar"):
                raise HTTPException(
                    status_code=400,
                    detail="El Médico Derivador es obligatorio para guardar el caso quirúrgico."
                )

        if "medico_cirujano_nombre" in payload:
            nom_c = str(payload.get("medico_cirujano_nombre") or "").strip()
            if not nom_c or nom_c.lower() in ("sin asignar", "cirujano sin asignar", "a designar"):
                raise HTTPException(
                    status_code=400,
                    detail="El Médico Cirujano (Qx) es obligatorio para guardar el caso quirúrgico."
                )
        asesoria = actualizar_asesoria_quirurgica(asesoria_id, payload)
        return {"success": True, "mensaje": "Caso quirúrgico actualizado.", "asesoria": asesoria}
    except HTTPException:
        raise
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception as e:
        logger.error(f"Error al actualizar asesoría {asesoria_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.delete("/api/asesorias-quirurgicas/{asesoria_id}")
def eliminar_asesoria(asesoria_id: str):
    """
    Elimina un caso de asesoría quirúrgica.
    """
    try:
        ok = eliminar_asesoria_quirurgica(asesoria_id)
        return {"success": ok, "mensaje": "Caso quirúrgico eliminado."}
    except Exception as e:
        logger.error(f"Error al eliminar asesoría {asesoria_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

# ====================================================================
# ENDPOINTS: ACCIÓN RÁPIDA RECORDATORIO QUIRÚRGICO (WHATSAPP META UTILITY)
# ====================================================================

@app.get("/api/asesorias-quirurgicas/{asesoria_id}/datos-recordatorio-whatsapp")
def obtener_datos_recordatorio_whatsapp_endpoint(
    asesoria_id: str,
    ojo: Optional[str] = Query(None)
):
    """
    Recupera los datos sugeridos para el recordatorio prequirúrgico:
    cirugía, fecha, horario de citación, preparación médica del nomenclador,
    soporte para ambos ojos en cirugías bilaterales escalonadas y estado de confirmación.
    """
    try:
        datos = get_datos_recordatorio_quirurgico(asesoria_id, ojo=ojo)
        if not datos:
            raise HTTPException(status_code=404, detail="No se encontró el caso quirúrgico solicitado.")
        return {"success": True, **datos}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error al obtener datos de recordatorio para asesoría {asesoria_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/asesorias-quirurgicas/{asesoria_id}/enviar-recordatorio-whatsapp")
async def enviar_recordatorio_whatsapp_endpoint(
    asesoria_id: str,
    payload: Dict[str, Any] = Body(...),
    background_tasks: BackgroundTasks = None
):
    """
    Despacha la plantilla oficial de WhatsApp de Meta (UTILITY) con los parámetros
    validados y editados por el usuario, registrando auditoría, bitácora y evolución.
    """
    to_phone = payload.get("telefono")
    if not to_phone:
        raise HTTPException(status_code=400, detail="El teléfono de destino es obligatorio.")

    template_name = payload.get("template_name") or "recordatorio_cirugia_preparacion_v1"
    language_code = payload.get("language_code") or "es_AR"
    variables = payload.get("variables") or {}

    # 1. Normalizar teléfono a formato internacional de Meta
    from app.services.whatsapp_cloud.normalizer import normalize_to_meta_e164
    from app.services.whatsapp_cloud.client import (
        WhatsAppCloudClient,
        get_whatsapp_cloud_credentials,
        ConversationWindowClosedError,
        TemplateHydratedTextTooLongError
    )
    from app.services.whatsapp_cloud.worker import record_outbound_audit_message

    normalized_to = normalize_to_meta_e164(to_phone)

    # 2. Obtener cliente WABA
    phone_id, token = get_whatsapp_cloud_credentials()
    if not phone_id or not token:
        raise HTTPException(
            status_code=500,
            detail="Credenciales de Meta WhatsApp Cloud API no configuradas en el servidor ni en Ajustes."
        )

    # Validar existencia y estado de homologación de la plantilla en Supabase
    body_text_db = ""
    try:
        tpl_check = supabase.table("whatsapp_templates").select("name, status, body_text").eq("name", template_name).execute()
        if tpl_check.data and len(tpl_check.data) > 0:
            current_status = tpl_check.data[0].get("status", "PENDING")
            body_text_db = tpl_check.data[0].get("body_text") or ""
            if current_status != "APPROVED":
                raise HTTPException(
                    status_code=400,
                    detail=f"La plantilla '{template_name}' se encuentra en estado '{current_status}'. Meta requiere que esté Aprobada (APPROVED) para permitir su envío a pacientes."
                )
        else:
            raise HTTPException(
                status_code=400,
                detail=f"La plantilla '{template_name}' no se encuentra registrada en Meta Cloud API ni en Ajustes. Debe homologarla antes de emitirla."
            )
    except HTTPException:
        raise
    except Exception as e_tpl_val:
        logger.warning(f"Aviso al validar plantilla antes de enviar: {e_tpl_val}")

    # 3. Construir components de la plantilla según el nombre y mapeo
    import re
    def _sanitize_meta_param(v: str, fallback: str = "") -> str:
        s = str(v or fallback).strip()
        lines = [l.strip() for l in s.splitlines() if l.strip()]
        if len(lines) > 1:
            s = " • ".join(lines)
        s = re.sub(r"[\r\n\t]+", " ", s)
        return re.sub(r"\s{2,}", " ", s).strip()

    p_nombre = _sanitize_meta_param(variables.get("paciente_nombre"), "Estimado/a")
    p_cirugia = _sanitize_meta_param(variables.get("cirugia"), "Cirugía Oftalmológica")
    p_fecha = _sanitize_meta_param(variables.get("fecha"), "fecha a confirmar")
    p_hora = _sanitize_meta_param(variables.get("hora"), "horario a confirmar")
    p_prep = _sanitize_meta_param(variables.get("preparacion"), "Sin indicaciones adicionales.")

    # Determinar dinámicamente variables posicionales {{n}} esperadas por la plantilla en Meta
    raw_var_matches = re.findall(r"\{\{(\d+)\}\}", body_text_db)
    num_vars = len(set(raw_var_matches)) if raw_var_matches else 0

    components = []
    if template_name == "turno_cirug_a" or num_vars == 0:
        # Plantilla fija sin variables posicionales
        components = []
    elif template_name in ["recordatorio_turno_quirurgico"]:
        p_medico = _sanitize_meta_param(variables.get("cirujano_nombre"), "Equipo Quirúrgico")
        p_quirofano = _sanitize_meta_param(variables.get("quirofano_nombre"), "Centrovisión")
        candidate_params = [
            {"type": "text", "text": p_nombre},
            {"type": "text", "text": p_fecha},
            {"type": "text", "text": p_hora},
            {"type": "text", "text": p_medico},
            {"type": "text", "text": p_cirugia},
            {"type": "text", "text": p_quirofano}
        ]
        components = [{"type": "body", "parameters": candidate_params[:num_vars] if num_vars > 0 else candidate_params}]
    else:
        # Default recordatorios quirúrgicos (ej: recordatorio_cirugia_preparacion_v1)
        # Auto-adaptación dinámica:
        # - Si la plantilla en Meta tiene 4 variables ({{1}} a {{4}}), despachar exactamente 4 parámetros.
        # - Si la plantilla en Meta tiene 5 variables ({{1}} a {{5}}), despachar los 5 parámetros.
        all_candidate_params = [
            {"type": "text", "text": p_nombre},    # {{1}} Paciente
            {"type": "text", "text": p_cirugia},   # {{2}} Cirugía
            {"type": "text", "text": p_fecha},     # {{3}} Fecha
            {"type": "text", "text": p_hora},      # {{4}} Hora
            {"type": "text", "text": p_prep}       # {{5}} Preparación
        ]
        if num_vars > 0:
            body_params = all_candidate_params[:num_vars]
        else:
            # Fallback seguro si no se pudo leer body_text
            body_params = all_candidate_params[:4]

        components = [{"type": "body", "parameters": body_params}]

    # Validar límite estricto de Meta: el cuerpo total hidratado no puede superar 1024 caracteres (Error 132005)
    if body_text_db:
        cuerpo_estimado = body_text_db
        if num_vars >= 1: cuerpo_estimado = cuerpo_estimado.replace("{{1}}", p_nombre)
        if num_vars >= 2: cuerpo_estimado = cuerpo_estimado.replace("{{2}}", p_cirugia)
        if num_vars >= 3: cuerpo_estimado = cuerpo_estimado.replace("{{3}}", p_fecha)
        if num_vars >= 4: cuerpo_estimado = cuerpo_estimado.replace("{{4}}", p_hora)
        if num_vars >= 5: cuerpo_estimado = cuerpo_estimado.replace("{{5}}", p_prep)
        if len(cuerpo_estimado) > 1024:
            raise HTTPException(
                status_code=400,
                detail=f"El mensaje de la plantilla supera el límite máximo de 1.024 caracteres exigido por Meta WhatsApp (Longitud actual: {len(cuerpo_estimado)} caracteres). Por favor sintetice el contenido para poder emitirlo."
            )

    client = WhatsAppCloudClient(phone_number_id=phone_id, access_token=token)
    try:
        result = await client.send_template(
            to_phone=normalized_to,
            template_name=template_name,
            language_code=language_code,
            components=components
        )
        wamid = result.get("wamid")

        # 4. Registrar auditoría técnica si background_tasks está disponible
        if background_tasks and wamid:
            background_tasks.add_task(
                record_outbound_audit_message,
                to_phone=normalized_to,
                wamid=wamid,
                message_type="template",
                content_text=f"[TEMPLATE: {template_name}] Cirugía: {p_cirugia}",
                payload=payload,
                billing_category="utility"
            )

        # 5. Registrar impacto en CRM (evolución, mensajes de paciente, timestamp y turnos)
        paciente_id = payload.get("paciente_id")
        turno_id = payload.get("turno_id")
        ojo = payload.get("ojo")
        if not paciente_id:
            c_info = get_datos_recordatorio_quirurgico(asesoria_id, ojo=ojo)
            if c_info:
                paciente_id = c_info.get("paciente_id")

        registrar_envio_recordatorio_quirurgico(
            asesoria_id=asesoria_id,
            paciente_id=paciente_id or "",
            telefono=normalized_to,
            template_name=template_name,
            variables=variables,
            wamid=wamid,
            usuario_id=payload.get("usuario_id"),
            usuario_nombre=payload.get("usuario_nombre"),
            texto_renderizado=payload.get("texto_renderizado"),
            turno_id=turno_id,
            ojo=ojo
        )

        return {
            "success": True,
            "mensaje": "Plantilla de recordatorio quirúrgico enviada con éxito.",
            "wamid": wamid,
            "to": normalized_to
        }

    except HTTPException:
        raise
    except TemplateHydratedTextTooLongError as e:
        raise HTTPException(
            status_code=400,
            detail=str(e)
        )
    except ConversationWindowClosedError:
        raise HTTPException(
            status_code=400,
            detail="La ventana de 24 horas está cerrada y Meta rechazó el formato. Verifique que la plantilla esté APROBADA en Ajustes."
        )
    except Exception as e:
        logger.error(f"Error al enviar recordatorio por WhatsApp: {e}")
        raise HTTPException(status_code=500, detail=str(e))

# ====================================================================
# ENDPOINTS: PRESUPUESTOS INTEGRADOS CON EXPEDIENTE DE PACIENTE
# ====================================================================

@app.get("/api/presupuestos/paciente/{paciente_id}")
@app.get("/api/pacientes/{paciente_id}/presupuestos")
def obtener_presupuestos_paciente(paciente_id: str):
    """
    Retorna el listado histórico de presupuestos emitidos a un paciente con sus ítems detallados.
    """
    try:
        presupuestos = get_presupuestos_by_paciente(paciente_id)
        return {"success": True, "presupuestos": presupuestos}
    except Exception as e:
        logger.error(f"Error al obtener presupuestos del paciente {paciente_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.put("/api/presupuestos/{presupuesto_id}/estado")
def actualizar_estado_presupuesto(presupuesto_id: str, payload: Dict[str, Any] = Body(...)):
    """
    Actualiza el estado de un presupuesto ('borrador', 'enviado', 'aprobado', 'rechazado')
    y sincroniza automáticamente el caso quirúrgico vinculado.
    """
    nuevo_estado = payload.get("estado")
    asesoria_id = payload.get("asesoria_id")
    if not nuevo_estado:
        raise HTTPException(status_code=400, detail="El nuevo estado es obligatorio.")
    try:
        presupuesto = cambiar_estado_presupuesto(presupuesto_id, nuevo_estado, asesoria_id)
        return {
            "success": True, 
            "mensaje": f"Presupuesto marcado como {nuevo_estado}.",
            "presupuesto": presupuesto
        }
    except Exception as e:
        logger.error(f"Error al actualizar estado del presupuesto {presupuesto_id}: {e}")
@app.put("/api/presupuestos/{presupuesto_id}/vincular-asesoria")
def vincular_presupuesto_asesoria_api(presupuesto_id: str, payload: Dict[str, Any] = Body(...)):
    """
    Asocia bidireccionalmente un presupuesto existente con un caso quirúrgico.
    """
    asesoria_id = payload.get("asesoria_id")
    if not asesoria_id:
        raise HTTPException(status_code=400, detail="El ID de la asesoría quirúrgica es obligatorio.")
    try:
        presupuesto = vincular_presupuesto_a_asesoria(presupuesto_id, asesoria_id)
        return {"success": True, "mensaje": "Presupuesto vinculado exitosamente al caso quirúrgico.", "presupuesto": presupuesto}
    except Exception as e:
        logger.error(f"Error al vincular presupuesto {presupuesto_id} a asesoría {asesoria_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.put("/api/presupuestos/{presupuesto_id}")
def actualizar_presupuesto_endpoint(presupuesto_id: str, payload: Dict[str, Any] = Body(...)):
    """
    Modifica los ítems y totales de un presupuesto existente, regenerando su PDF membretado oficial
    y actualizando el caso quirúrgico vinculado.
    """
    if not payload.get("items") or len(payload["items"]) == 0:
        raise HTTPException(status_code=400, detail="Debe incluir al menos un ítem o prestación.")
    try:
        presupuesto = actualizar_presupuesto_rapido(presupuesto_id, payload)
        return {
            "success": True,
            "mensaje": "Presupuesto médico actualizado y PDF regenerado correctamente.",
            "presupuesto": presupuesto
        }
    except Exception as e:
        logger.error(f"Error al actualizar presupuesto {presupuesto_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/presupuestos/{presupuesto_id}")
def obtener_presupuesto_detalle_api(presupuesto_id: str):
    """
    Retorna el presupuesto completo con sus ítems, datos de servicios_precios y estado.
    """
    try:
        p_resp = supabase.table("presupuestos")\
            .select("*, pacientes(*), items_presupuesto(*, servicios_precios(*))")\
            .eq("id", presupuesto_id)\
            .execute()
        if not p_resp.data:
            raise HTTPException(status_code=404, detail="Presupuesto no encontrado.")
        return {"success": True, "presupuesto": p_resp.data[0]}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error al obtener detalle del presupuesto {presupuesto_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.delete("/api/presupuestos/{presupuesto_id}")
def eliminar_presupuesto_endpoint(presupuesto_id: str):
    """
    Elimina un presupuesto y sus ítems, desvinculándolo si estaba asociado a una asesoría.
    """
    try:
        ok = eliminar_presupuesto(presupuesto_id)
        return {"success": ok, "mensaje": "Presupuesto eliminado correctamente."}
    except Exception as e:
        logger.error(f"Error al eliminar presupuesto {presupuesto_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/presupuestos")
@app.post("/api/presupuestos/crear-rapido")
def emitir_presupuesto_rapido(payload: Dict[str, Any] = Body(...)):
    """
    Crea un presupuesto con ítems, calcula el total, genera el PDF membretado oficial del CRM
    y vincula el resultado al paciente y su caso quirúrgico.
    """
    if not payload.get("paciente_id"):
        raise HTTPException(status_code=400, detail="El ID del paciente es obligatorio.")
    if not payload.get("items") or len(payload["items"]) == 0:
        raise HTTPException(status_code=400, detail="Debe incluir al menos un ítem o prestación.")
    asesoria_id = payload.get("asesoria_id")
    if asesoria_id is not None and str(asesoria_id).strip() != "":
        import uuid as _uuid
        try:
            _uuid.UUID(str(asesoria_id))
        except ValueError:
            raise HTTPException(
                status_code=400,
                detail="El caso quirúrgico aún está en borrador o tiene un asesoria_id inválido (se requiere UUID)."
            )
    try:
        presupuesto = crear_presupuesto_rapido(payload)
        return {
            "success": True,
            "mensaje": "Presupuesto médico emitido y PDF generado correctamente.",
            "presupuesto": presupuesto
        }
    except Exception as e:
        logger.error(f"Error al emitir presupuesto rápido: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/presupuestos/conciliar-estados")
def conciliar_estados_presupuestos_api():
    """
    Recorre los presupuestos históricos y los concilia de forma reactiva con el pipeline quirúrgico y quirófano.
    Si el caso ya está confirmado o tiene fecha asignada de cirugía, aprueba el presupuesto y vincula su asesoría.
    """
    try:
        resultado = conciliar_estados_presupuestos_historicos()
        return resultado
    except Exception as e:
        logger.error(f"Error al conciliar estados de presupuestos: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/presupuestos")
def listar_todos_presupuestos_api(
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
):
    """
    Retorna la lista paginada de presupuestos con totales discriminados en ARS y USD,
    datos del paciente e ítems asociados.
    """
    try:
        if not supabase:
            return {"success": False, "presupuestos": []}
        resp = supabase.table("presupuestos")\
            .select("id, paciente_id, asesoria_id, estado, total, total_ars, total_usd, pdf_url, created_at, pacientes(id, nombre, telefono, dni), items_presupuesto(id, cantidad, precio_unitario, subtotal, moneda, en_convenio, codigo, nombre_prestacion, servicios_precios(id, codigo, nombre_prestacion))")\
            .order("created_at", desc=True)\
            .range(offset, offset + limit - 1)\
            .execute()
        return {"success": True, "presupuestos": resp.data or []}
    except Exception as e:
        logger.error(f"Error al listar presupuestos: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/presupuestos/{presupuesto_id}/mensaje-sugerido")
def obtener_mensaje_sugerido_presupuesto_api(presupuesto_id: str):
    """
    Genera el borrador de texto ameno de WhatsApp para un presupuesto específico.
    """
    try:
        p_resp = supabase.table("presupuestos")\
            .select("*, pacientes(*), items_presupuesto(*, servicios_precios(*))")\
            .eq("id", presupuesto_id)\
            .execute()
            
        if not p_resp.data:
            raise HTTPException(status_code=404, detail="Presupuesto no encontrado.")
            
        presupuesto = p_resp.data[0]
        paciente = presupuesto.get("pacientes") or {}
        items_raw = presupuesto.get("items_presupuesto") or []
        
        items = []
        for it in items_raw:
            srv = it.get("servicios_precios") or {}
            items.append({
                "codigo": it.get("codigo") or srv.get("codigo") or "",
                "nombre": it.get("nombre_prestacion") or it.get("nombre") or srv.get("nombre_prestacion") or "Prestación Médica",
                "precio_unitario": float(it.get("precio_unitario") or 0.0),
                "cantidad": int(it.get("cantidad") or 1),
                "subtotal": float(it.get("subtotal") or 0.0),
                "moneda": str(it.get("moneda") or srv.get("moneda") or "ARS").upper(),
                "en_convenio": bool(it.get("en_convenio", False))
            })
            
        mensaje = generar_mensaje_ameno_presupuesto(presupuesto, paciente, items)
        
        # 1. Obtener estado de la ventana de 24 horas del paciente
        window_status = check_patient_24h_window(paciente.get("id"), paciente.get("telefono"))

        # 2. URL pública absoluta al repositorio de PDFs
        base_backend_url = os.getenv("BACKEND_PUBLIC_URL", "https://crmagenticonube-production.up.railway.app").rstrip("/")
        pdf_full_url = f"{base_backend_url}/static/presupuesto_{presupuesto_id}.pdf"

        # 3. Formatear datos para la plantilla oficial de Meta 'presupuesto_entrega_pdf'
        practica_principal = items[0]["nombre"] if items else "Tratamiento Médico"
        if len(items) > 1:
            practica_principal = f"{items[0]['nombre']} y otras"

        tot_ars = float(presupuesto.get("total_ars") or 0.0)
        tot_usd = float(presupuesto.get("total_usd") or 0.0)
        if tot_ars > 0 and tot_usd > 0:
            monto_formateado = f"${tot_ars:,.2f} ARS (USD {tot_usd:,.2f})"
        elif tot_usd > 0:
            monto_formateado = f"USD {tot_usd:,.2f}"
        else:
            monto_formateado = f"${tot_ars:,.2f} ARS"

        paciente_nombre_limpio = (paciente.get("nombre") or "Estimado/a").strip().title()
        template_info = {
            "name": "presupuesto_entrega_pdf",
            "status": "APPROVED",
            "category": "UTILITY",
            "header_content": "Presupuesto Médico Disponible",
            "practica_nombre": practica_principal,
            "monto_formateado": monto_formateado,
            "button_text": "Recibir Presupuesto PDF",
            "pdf_full_url": pdf_full_url,
            "variable_1": paciente_nombre_limpio,
            "variable_2": practica_principal,
            "variable_3": f"{monto_formateado} • Ver online: {pdf_full_url}"
        }
        
        return {
            "success": True,
            "presupuesto_id": presupuesto_id,
            "paciente_id": paciente.get("id"),
            "paciente_nombre": paciente.get("nombre"),
            "telefono": paciente.get("telefono"),
            "total_ars": tot_ars,
            "total_usd": tot_usd,
            "pdf_url": presupuesto.get("pdf_url"),
            "pdf_full_url": pdf_full_url,
            "mensaje_sugerido": mensaje,
            "is_window_open": window_status.get("is_open", False),
            "window_status": window_status,
            "template_info": template_info
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error al generar mensaje sugerido para presupuesto {presupuesto_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/presupuestos/{presupuesto_id}/mensaje-seguimiento")
def obtener_mensaje_seguimiento_presupuesto_api(presupuesto_id: str, tipo: str = "seguimiento"):
    """
    Genera un mensaje de re-contacto comercial cordial para seguimiento o aviso por vencimiento.
    """
    try:
        p_resp = supabase.table("presupuestos")\
            .select("*, pacientes(*), items_presupuesto(*, servicios_precios(*))")\
            .eq("id", presupuesto_id)\
            .execute()
            
        if not p_resp.data:
            raise HTTPException(status_code=404, detail="Presupuesto no encontrado.")
            
        presupuesto = p_resp.data[0]
        paciente = presupuesto.get("pacientes") or {}
        items_raw = presupuesto.get("items_presupuesto") or []
        
        items = []
        for it in items_raw:
            srv = it.get("servicios_precios") or {}
            items.append({
                "codigo": it.get("codigo") or srv.get("codigo") or "",
                "nombre": it.get("nombre_prestacion") or it.get("nombre") or srv.get("nombre_prestacion") or "Prestación Médica",
                "precio_unitario": float(it.get("precio_unitario") or 0.0),
                "cantidad": int(it.get("cantidad") or 1),
                "subtotal": float(it.get("subtotal") or 0.0),
                "moneda": str(it.get("moneda") or srv.get("moneda") or "ARS").upper(),
                "en_convenio": bool(it.get("en_convenio", False))
            })
            
        mensaje = generar_mensaje_seguimiento_presupuesto(presupuesto, paciente, items, tipo=tipo)
        
        return {
            "success": True,
            "presupuesto_id": presupuesto_id,
            "paciente_nombre": paciente.get("nombre"),
            "telefono": paciente.get("telefono"),
            "tipo": tipo,
            "mensaje_seguimiento": mensaje
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error al generar mensaje de seguimiento para presupuesto {presupuesto_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/presupuestos/{presupuesto_id}/duplicar")
def duplicar_presupuesto_api(presupuesto_id: str):
    """
    Retorna los datos preformateados de un presupuesto existente para clonarlo en el cotizador.
    """
    try:
        data = obtener_datos_duplicar_presupuesto(presupuesto_id)
        return {"success": True, **data}
    except Exception as e:
        logger.error(f"Error al duplicar presupuesto {presupuesto_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/presupuestos/{presupuesto_id}/enviar-whatsapp")
def enviar_presupuesto_whatsapp_api(presupuesto_id: str, payload: Dict[str, Any] = Body(...)):
    """
    Envía el presupuesto por WhatsApp. Admite modo texto libre ($0 si la ventana está abierta)
    o plantilla oficial homologada de Meta (Utility) si la ventana está cerrada.
    """
    try:
        telefono_override = payload.get("telefono")
        mensaje_custom = payload.get("mensaje")
        modo = payload.get("modo", "auto")
        template_params = payload.get("template_params")
        usuario_id = payload.get("usuario_id")
        usuario_nombre = payload.get("usuario_nombre")
        
        res = enviar_presupuesto_por_whatsapp(
            presupuesto_id=presupuesto_id,
            telefono_override=telefono_override,
            mensaje_custom=mensaje_custom,
            modo=modo,
            template_params=template_params,
            usuario_id=usuario_id,
            usuario_nombre=usuario_nombre
        )
        return res
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception as e:
        logger.error(f"Error al enviar presupuesto {presupuesto_id} por WhatsApp: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/presupuestos/{presupuesto_id}/pdf")
@app.get("/api/presupuestos/pdf/{presupuesto_id}")
@app.get("/static/presupuesto/{presupuesto_id}")
def obtener_pdf_presupuesto(presupuesto_id: str, forzar: bool = False):
    """
    Sirve el archivo PDF membretado oficial de un presupuesto directamente como stream / descarga.
    Garantiza que el PDF canónico esté generado con la plantilla institucional vigente y los datos normalizados.
    Compatible con los botones de URL dinámica {{1}} de Meta WhatsApp Cloud API y descarga en CRM.
    """
    try:
        from app.services.pdf_service import asegurar_pdf_presupuesto_canonica
        asegurar_pdf_presupuesto_canonica(presupuesto_id, forzar_regeneracion=forzar)
    except Exception as e:
        logger.error(f"Error asegurando PDF canónico para presupuesto {presupuesto_id}: {e}")
    return servir_archivo_estatico(f"presupuesto_{presupuesto_id}.pdf")

# ====================================================================
# ENDPOINTS: BITÁCORA Y EVOLUCIONES DE ASESORAMIENTO QUIRÚRGICO
# ====================================================================

@app.get("/api/asesorias-quirurgicas/{asesoria_id}/evoluciones")
def listar_evoluciones_asesoria(asesoria_id: str):
    """
    Retorna el historial cronológico de notas de evolución de un caso quirúrgico.
    """
    if es_borrador_o_nulo(asesoria_id) or not is_valid_uuid(asesoria_id):
        return {"success": True, "evoluciones": []}
    try:
        evoluciones = get_evoluciones_by_asesoria(asesoria_id)
        return {"success": True, "evoluciones": evoluciones}
    except Exception as e:
        logger.error(f"Error al listar evoluciones de asesoría {asesoria_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/asesorias-quirurgicas/{asesoria_id}/evoluciones")
def registrar_evolucion_asesoria(asesoria_id: str, payload: Dict[str, Any] = Body(...)):
    """
    Registra una nueva evolución en la bitácora del asesoramiento quirúrgico.
    """
    if es_borrador_o_nulo(asesoria_id) or not is_valid_uuid(asesoria_id):
        raise HTTPException(
            status_code=400,
            detail="Debe guardar primero el caso quirúrgico antes de registrar evoluciones en la bitácora."
        )
    if not payload.get("paciente_id"):
        raise HTTPException(status_code=400, detail="El ID del paciente es obligatorio.")
    if not payload.get("contenido") or not str(payload["contenido"]).strip():
        raise HTTPException(status_code=400, detail="El contenido de la evolución no puede estar vacío.")
    try:
        payload["asesoria_id"] = asesoria_id
        evolucion = crear_evolucion_asesoria(payload)
        return {
            "success": True,
            "mensaje": "Nota de evolución registrada correctamente.",
            "evolucion": evolucion
        }
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception as e:
        logger.error(f"Error al registrar evolución de asesoría {asesoria_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.delete("/api/asesorias-quirurgicas/evoluciones/{evolucion_id}")
def borrar_evolucion_asesoria(evolucion_id: str):
    """
    Elimina una nota de evolución por su ID.
    """
    if es_borrador_o_nulo(evolucion_id) or not is_valid_uuid(evolucion_id):
        raise HTTPException(status_code=400, detail="ID de evolución inválido.")
    try:
        ok = eliminar_evolucion_asesoria(evolucion_id)
        return {"success": ok, "mensaje": "Evolución eliminada."}
    except Exception as e:
        logger.error(f"Error al eliminar evolución {evolucion_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

# ====================================================================
# ENDPOINTS: CENTRO DE AUTOMATISMOS (GOBERNANZA CENTRAL DE TAREAS Y CRONS)
# ====================================================================

@app.get("/api/settings/automatismos")
def obtener_configuracion_automatismos_endpoint():
    """
    Retorna el estado de todos los automatismos del CRM.
    """
    try:
        from app.db import get_configuracion_automatismos
        config = get_configuracion_automatismos()
        return {"success": True, "automatismos": config}
    except Exception as e:
        logger.error(f"Error al obtener configuración de automatismos: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.put("/api/settings/automatismos")
def guardar_configuracion_automatismos_endpoint(payload: Dict[str, Any] = Body(...)):
    """
    Actualiza la configuración del Centro de Automatismos del CRM.
    """
    try:
        from app.db import actualizar_configuracion_automatismos
        config = actualizar_configuracion_automatismos(payload)
        return {"success": True, "mensaje": "Configuración de automatismos actualizada correctamente.", "automatismos": config}
    except Exception as e:
        logger.error(f"Error al guardar configuración de automatismos: {e}")
        raise HTTPException(status_code=500, detail=str(e))

# ====================================================================
# ENDPOINTS: CONFIGURACIÓN QUIRÚRGICA & PIPELINE LEAD-TO-SURGERY
# ====================================================================

@app.get("/api/configuracion-quirurgica")
def obtener_config_quirurgica():
    """
    Retorna la configuración de SLA, plantillas WhatsApp y checklist quirúrgico.
    """
    try:
        config = get_configuracion_quirurgica()
        return {"success": True, "configuracion": config}
    except Exception as e:
        logger.error(f"Error al obtener configuración quirúrgica: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.put("/api/configuracion-quirurgica")
def guardar_config_quirurgica(payload: Dict[str, Any] = Body(...)):
    """
    Actualiza la configuración de SLA, plantillas de WhatsApp o checklist.
    """
    try:
        config = actualizar_configuracion_quirurgica(payload)
        return {"success": True, "mensaje": "Configuración guardada correctamente.", "configuracion": config}
    except Exception as e:
        logger.error(f"Error al guardar configuración quirúrgica: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/pipeline-quirurgico")
def obtener_pipeline():
    """
    Retorna el tablero global Kanban de cirugías por etapa con KPIs de ingresos.
    """
    try:
        data = get_pipeline_quirurgico()
        return {"success": True, **data}
    except Exception as e:
        logger.error(f"Error al obtener pipeline quirúrgico: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/pipeline-quirurgico/ejecutar-seguimiento-auto")
async def disparar_seguimiento_auto_endpoint():
    """
    Permite gatillar manualmente o por cron el escaneo de cadencias de recontacto.
    """
    try:
        resultado = await asyncio.to_thread(evaluar_y_ejecutar_seguimiento_automatizado)
        return {"success": True, "resultado": resultado}
    except Exception as e:
        logger.error(f"Error al ejecutar seguimiento automático: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/pipeline-quirurgico/analitica-causas")
def obtener_analitica_causas_endpoint():
    """
    Retorna la agregación de Pareto de causas de demora, desistimiento y objeciones de presupuestos.
    """
    try:
        data = obtener_analitica_causas_pareto()
        return {"success": True, **data}
    except Exception as e:
        logger.error(f"Error al obtener analítica de causas: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/asesorias-quirurgicas/{asesoria_id}/seguimiento-accion")
def actualizar_accion_seguimiento_endpoint(asesoria_id: str, payload: Dict[str, Any] = Body(...)):
    """
    Permite pausar/activar seguimiento, aplicar snooze o tipificar causa desde la UI.
    """
    try:
        activo = payload.get("activo", True)
        snooze_dias = payload.get("snooze_dias")
        snooze_hasta = payload.get("snooze_hasta")
        categoria_causa = payload.get("categoria_causa")
        motivo_demora = payload.get("motivo_demora")

        res = actualizar_control_seguimiento(
            caso_id=asesoria_id,
            activo=activo,
            snooze_dias=snooze_dias,
            snooze_hasta=snooze_hasta,
            categoria_causa=categoria_causa,
            motivo_demora=motivo_demora
        )
        return {"success": True, "resultado": res}
    except Exception as e:
        logger.error(f"Error al actualizar seguimiento de asesoría {asesoria_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/pipeline-quirurgico/metricas-recontactos")
def obtener_metricas_recontactos_endpoint():
    """
    Retorna el conteo de recontactos urgentes (del día y vencidos) para la barra lateral
    y filtros prioritarios del Pipeline Quirúrgico.
    """
    try:
        from app.db import obtener_metricas_recontactos_asesoria
        datos = obtener_metricas_recontactos_asesoria()
        return {"success": True, **datos}
    except Exception as e:
        logger.error(f"Error al obtener métricas de recontactos: {e}")
        return {"success": False, "hoy": 0, "vencidos": 0, "total": 0, "urgentes_ids": []}

@app.post("/api/asesorias-quirurgicas/{asesoria_id}/quick-recontacto")
def registrar_quick_recontacto_endpoint(asesoria_id: str, payload: Dict[str, Any] = Body(...)):
    """
    Registra en un solo paso la conclusión de un recontacto de la asesora
    (reprogramar, confirmar, no responde o desistir) y asienta el hito en la Bitácora.
    """
    try:
        from app.db import registrar_quick_recontacto_asesoria
        res = registrar_quick_recontacto_asesoria(asesoria_id, payload)
        return res
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception as e:
        logger.error(f"Error al registrar recontacto rápido en {asesoria_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

# ====================================================================
# ENDPOINTS: ASESORÍAS, BITÁCORA Y PRÓXIMA ACCIÓN PROGRAMADA
# ====================================================================

@app.post("/api/asesorias-quirurgicas/{asesoria_id}/completar-proxima-accion")
def completar_proxima_accion_api(asesoria_id: str, payload: Dict[str, Any] = Body(...)):
    """
    Marca como realizada la próxima acción programada de una asesoría quirúrgica:
    1. Registra un hito de evolución en la Bitácora con la conclusión del contacto.
    2. Limpia proxima_accion_fecha y proxima_accion_texto en la asesoría.
    3. Actualiza ultimo_contacto_at a now().
    """
    if es_borrador_o_nulo(asesoria_id) or not is_valid_uuid(asesoria_id):
        raise HTTPException(status_code=400, detail="Debe guardar primero el caso quirúrgico.")
    try:
        if not supabase:
            raise RuntimeError("Supabase no está conectado.")
            
        # 1. Obtener la asesoría actual
        q_caso = supabase.table("asesorias_quirurgicas").select("*").eq("id", asesoria_id).limit(1).execute()
        if not q_caso.data:
            raise HTTPException(status_code=404, detail="Caso quirúrgico no encontrado.")
            
        caso = q_caso.data[0]
        fecha_pautada = caso.get("proxima_accion_fecha") or "Sin fecha específica"
        texto_pautado = caso.get("proxima_accion_texto") or "Contacto de seguimiento programado"
        resultado_contacto = (payload.get("resultado") or "").strip()
        usuario_nombre = payload.get("usuario_nombre") or "Asesora Quirúrgica"
        tipo_contacto = payload.get("tipo_contacto") or "llamada"
        
        contenido_evolucion = (
            f"✅ ACCIÓN PROGRAMADA CUMPLIDA:\n"
            f"• Tarea pautada: {texto_pautado} (Pautada para: {fecha_pautada})\n"
            f"• Conclusión: {resultado_contacto or 'Realizada con éxito.'}"
        )
        
        # 2. Registrar en la Bitácora
        ev_data = {
            "asesoria_id": asesoria_id,
            "paciente_id": caso.get("paciente_id"),
            "usuario_id": payload.get("usuario_id"),
            "usuario_nombre": usuario_nombre,
            "tipo_contacto": tipo_contacto,
            "contenido": contenido_evolucion,
            "fecha_contacto": "now()"
        }
        res_ev = supabase.table("asesoria_evoluciones").insert(ev_data).execute()
        nueva_evolucion = res_ev.data[0] if res_ev.data else None
        
        # 3. Limpiar próxima acción en el caso
        from datetime import datetime, timezone
        ahora_iso = datetime.now(timezone.utc).isoformat()
        res_upd = supabase.table("asesorias_quirurgicas").update({
            "proxima_accion_fecha": None,
            "proxima_accion_texto": None,
            "ultimo_contacto_at": ahora_iso,
            "updated_at": ahora_iso
        }).eq("id", asesoria_id).execute()
        
        caso_actualizado = res_upd.data[0] if res_upd.data else caso
        
        return {
            "success": True,
            "mensaje": "Acción programada completada y registrada en la bitácora exitosamente.",
            "caso": caso_actualizado,
            "evolucion": nueva_evolucion
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error al completar próxima acción para asesoría {asesoria_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

# ====================================================================
# ENDPOINTS: CONFIGURACIÓN DE QUIRÓFANOS Y CONSENTIMIENTOS
# ====================================================================

@app.get("/api/configuracion-quirofano")
def obtener_config_quirofano():
    try:
        config = get_configuracion_quirofano()
        return {"success": True, "configuracion": config}
    except Exception as e:
        logger.error(f"Error al obtener configuración de quirófano: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.put("/api/configuracion-quirofano")
def guardar_config_quirofano(payload: Dict[str, Any] = Body(...)):
    try:
        config = actualizar_configuracion_quirofano(payload)
        return {"success": True, "mensaje": "Configuración guardada correctamente.", "configuracion": config}
    except Exception as e:
        logger.error(f"Error al actualizar configuración de quirófano: {e}")
        raise HTTPException(status_code=500, detail=str(e))

# Quirófanos / Salas
@app.get("/api/quirofanos")
def listar_quirofanos(
    solo_activos: bool = False,
    solo_pizarra: bool = False,
    solo_recepcion: bool = False,
    solo_agenda: bool = False
):
    try:
        salas = get_quirofanos(
            solo_activos=solo_activos,
            solo_pizarra=solo_pizarra,
            solo_recepcion=solo_recepcion,
            solo_agenda=solo_agenda
        )
        return {"success": True, "quirofanos": salas}
    except Exception as e:
        logger.error(f"Error al listar salas de quirófano: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/quirofanos")
def crear_sala_quirofano(payload: Dict[str, Any] = Body(...)):
    try:
        sala = crear_quirofano(payload)
        return {"success": True, "quirofano": sala}
    except Exception as e:
        logger.error(f"Error al crear sala de quirófano: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.put("/api/quirofanos/{quirofano_id}")
def actualizar_sala_quirofano(quirofano_id: str, payload: Dict[str, Any] = Body(...)):
    try:
        sala = actualizar_quirofano(quirofano_id, payload)
        return {"success": True, "quirofano": sala}
    except Exception as e:
        logger.error(f"Error al actualizar sala de quirófano {quirofano_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.delete("/api/quirofanos/{quirofano_id}")
def eliminar_sala_quirofano(quirofano_id: str):
    try:
        ok = eliminar_quirofano(quirofano_id)
        return {"success": ok}
    except Exception as e:
        logger.error(f"Error al eliminar sala {quirofano_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

# Bloques Médicos
@app.get("/api/quirofanos/bloques-medicos")
def listar_bloques_medicos(quirofano_id: Optional[str] = None):
    try:
        bloques = get_quirofano_bloques(quirofano_id=quirofano_id)
        return {"success": True, "bloques": bloques}
    except Exception as e:
        logger.error(f"Error al listar bloques de quirófano: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/quirofanos/bloques-medicos")
def crear_bloque_medico(payload: Dict[str, Any] = Body(...)):
    try:
        qid = payload.get("quirofano_id")
        dia = payload.get("dia_semana")
        if qid and dia and supabase:
            q_resp = supabase.table("quirofanos").select("dias_operativos, nombre").eq("id", qid).limit(1).execute()
            if q_resp.data:
                dias_op = q_resp.data[0].get("dias_operativos") or [1, 2, 3, 4, 5]
                if int(dia) not in dias_op:
                    raise HTTPException(
                        status_code=400,
                        detail=f"La sala '{q_resp.data[0].get('nombre')}' no opera en el día de la semana seleccionado."
                    )
        bloque = crear_quirofano_bloque(payload)
        return {"success": True, "bloque": bloque}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error al crear bloque médico: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.delete("/api/quirofanos/bloques-medicos/{bloque_id}")
def eliminar_bloque_medico(bloque_id: str):
    try:
        ok = eliminar_quirofano_bloque(bloque_id)
        return {"success": ok}
    except Exception as e:
        logger.error(f"Error al eliminar bloque médico {bloque_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

# Bloqueos de Horario ("No dar turno")
@app.get("/api/quirofano-bloqueos")
def listar_bloqueos(fecha_desde: Optional[str] = None, fecha_hasta: Optional[str] = None):
    try:
        bloqueos = get_quirofano_bloqueos(fecha_desde=fecha_desde, fecha_hasta=fecha_hasta)
        return {"success": True, "bloqueos": bloqueos}
    except Exception as e:
        logger.error(f"Error al listar bloqueos: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/quirofano-bloqueos")
def crear_bloqueo(payload: Dict[str, Any] = Body(...)):
    try:
        bloqueo = crear_quirofano_bloqueo(payload)
        return {"success": True, "bloqueo": bloqueo}
    except Exception as e:
        logger.error(f"Error al crear bloqueo: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.delete("/api/quirofano-bloqueos/{bloqueo_id}")
def eliminar_bloqueo(bloqueo_id: str):
    try:
        ok = eliminar_quirofano_bloqueo(bloqueo_id)
        return {"success": ok}
    except Exception as e:
        logger.error(f"Error al eliminar bloqueo {bloqueo_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

# Turnos Quirúrgicos
# Casos de Asesoramiento Quirúrgico Confirmados Pendientes de Quirófano
@app.get("/api/asesorias-quirurgicas/pendientes-quirofano")
def listar_asesorias_confirmadas():
    try:
        casos = get_asesorias_confirmadas_pendientes()
        return {"success": True, "casos": casos}
    except Exception as e:
        logger.error(f"Error al listar asesorías confirmadas para quirófano: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/admin/reconciliar-pipeline-programados")
def api_reconciliar_pipeline_programados(
    dry_run: bool = Query(True, description="Si es True solo simula y reporta los casos a reconciliar."),
    current_user: Dict[str, Any] = Depends(require_any_module_permission([])),
):
    """
    Reconcilia casos históricos en etapas de quirófano sin turnos reales activos hacia 'confirmado' (u 'operado').
    Requiere rol administrador (admin / superadmin).
    """
    try:
        from app.db import reconciliar_pipeline_programados
        admin_label = str(current_user.get("email") or current_user.get("nombre_completo") or current_user.get("id") or "Admin")
        res = reconciliar_pipeline_programados(dry_run=dry_run, usuario_admin=admin_label)
        if not res.get("success"):
            raise HTTPException(status_code=500, detail=res.get("error") or "Error en reconciliación")
        return res
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error en api_reconciliar_pipeline_programados: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/turnos-quirofano")
def listar_turnos_quirofano(
    fecha_desde: Optional[str] = None,
    fecha_hasta: Optional[str] = None,
    quirofano_id: Optional[str] = None,
    cirujano_id: Optional[int] = None,
    estado: Optional[str] = None,
    incluir_cancelados: bool = True
):
    try:
        if fecha_desde is None and fecha_hasta is None and not estado:
            from datetime import date, timedelta
            hoy = date.today()
            fecha_desde = (hoy - timedelta(days=7)).isoformat()
            fecha_hasta = (hoy + timedelta(days=30)).isoformat()
        turnos = get_turnos_quirofano(
            fecha_desde=fecha_desde,
            fecha_hasta=fecha_hasta,
            quirofano_id=quirofano_id,
            cirujano_id=cirujano_id,
            estado=estado,
            incluir_cancelados=incluir_cancelados
        )
        return {"success": True, "turnos": turnos}
    except Exception as e:
        logger.error(f"Error al listar turnos de quirófano: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/quirofanos/planilla-diaria-pdf")
@app.get("/api/turnos-quirofano/planilla-diaria-pdf")
def descargar_planilla_quirofano_diaria_pdf(
    fecha: str = Query(..., description="Fecha de cirugías (YYYY-MM-DD)"),
    quirofano_id: Optional[str] = Query("all", description="ID de sala o 'all'"),
    tipo_filtro: Optional[str] = Query("todos", description="'todos', 'con_lio', 'sin_lio'")
):
    """
    Genera y entrega en streaming la Planilla Quirúrgica Operativa Diaria en formato A4 Landscape.
    Permite filtrar por sala quirúrgica y por alcance de procedimientos (con LIO o todos).
    """
    try:
        from app.services.pdf_service import generar_pdf_planilla_quirofano_diaria

        # 1. Obtener turnos para la fecha indicada
        qid_filtro = None if not quirofano_id or quirofano_id.lower() == "all" else quirofano_id
        turnos = get_turnos_quirofano(
            fecha_desde=fecha,
            fecha_hasta=fecha,
            quirofano_id=qid_filtro
        )

        # Excluir turnos cancelados
        turnos_activos = [t for t in turnos if str(t.get("estado", "")).lower() not in ("cancelado", "anulado")]

        # 2. Filtrar por tipo de procedimiento si aplica
        if tipo_filtro == "con_lio":
            turnos_filtrados = [
                t for t in turnos_activos 
                if t.get("lleva_lente") or bool(t.get("lente_tipo")) or bool(t.get("lente_dioptria")) or bool(t.get("lente_modelo"))
            ]
        elif tipo_filtro == "sin_lio":
            turnos_filtrados = [
                t for t in turnos_activos 
                if not (t.get("lleva_lente") or bool(t.get("lente_tipo")) or bool(t.get("lente_dioptria")) or bool(t.get("lente_modelo")))
            ]
        else:
            turnos_filtrados = turnos_activos

        # 3. Resolver nombre de sala para el encabezado
        sala_nombre = "Todas las salas"
        if qid_filtro:
            for t in turnos_activos:
                q_info = t.get("quirofanos") or {}
                if str(t.get("quirofano_id")) == str(qid_filtro) and q_info.get("nombre"):
                    sala_nombre = q_info.get("nombre")
                    break

        # 4. Obtener historial de turnos de los pacientes para inferencia de secuencia bilateral (1, 2, U)
        historial_pacientes = {}
        pacientes_ids = list({str(t.get("paciente_id")) for t in turnos_filtrados if t.get("paciente_id")})
        if pacientes_ids and supabase:
            try:
                res_hist = supabase.table("turnos_quirofano").select(
                    "id, paciente_id, fecha_cirugia, hora_inicio, ojo, estado, es_bilateral_escalonada, turno_par_id, secuencia_ojo"
                ).in_("paciente_id", pacientes_ids).neq("estado", "cancelado").execute()
                if res_hist.data:
                    for h_t in res_hist.data:
                        p_id = str(h_t.get("paciente_id"))
                        historial_pacientes.setdefault(p_id, []).append(h_t)
            except Exception as e_hist:
                logger.warning(f"Error consultando historial bilateral de pacientes: {e_hist}")

        # 5. Generar PDF
        filtro_label = "Todos" if tipo_filtro == "todos" else ("Solo con LIO" if tipo_filtro == "con_lio" else "Sin LIO")
        pdf_bytes, sha = generar_pdf_planilla_quirofano_diaria(
            turnos=turnos_filtrados,
            fecha_str=fecha,
            sala_filtro=sala_nombre,
            tipo_filtro=filtro_label,
            turnos_historial_pacientes=historial_pacientes
        )

        filename = f"Planilla_Quirofano_{fecha}_{tipo_filtro}.pdf"
        headers = {
            "Content-Disposition": f"inline; filename={filename}",
            "Content-Type": "application/pdf",
            "X-SHA256-Checksum": sha
        }
        return Response(content=pdf_bytes, media_type="application/pdf", headers=headers)
    except Exception as e:
        logger.error(f"Error generando planilla quirúrgica diaria en PDF: {e}")
        raise HTTPException(status_code=500, detail=f"Error generando planilla PDF: {str(e)}")

@app.post("/api/turnos-quirofano")
def crear_turno(request: Request, payload: Dict[str, Any] = Body(...)):
    try:
        user_info = getattr(request.state, "user", None) or {}
        payload.setdefault(
            "usuario_operador",
            user_info.get("email") or user_info.get("nombre") or "Quirófano",
        )
        qid = payload.get("quirofano_id")
        fecha = payload.get("fecha_cirugia")
        hora = payload.get("hora_inicio")
        dur = payload.get("duracion_minutos") or 20
        cid = payload.get("cirujano_id")
        cnom = payload.get("cirujano_nombre")
        forzar_conflicto = payload.get("forzar_conflicto_cirujano", False)

        if qid and fecha and hora:
            # Validar inmutabilidad de agenda en turnos ya operados antes de verificar solapamiento
            try:
                from app.db import supabase as _sb_op
                if _sb_op:
                    _r_op = _sb_op.table("turnos_quirofano").select("estado, fecha_cirugia, hora_inicio, quirofano_id, duracion_minutos").eq("id", turno_id).limit(1).execute()
                    if _r_op.data and _r_op.data[0].get("estado") == "operado":
                        _tp = _r_op.data[0]
                        if (
                            str(fecha).strip() != str(_tp.get("fecha_cirugia") or "").strip()
                            or str(hora).strip()[:5] != str(_tp.get("hora_inicio") or "").strip()[:5]
                            or str(qid).strip() != str(_tp.get("quirofano_id") or "").strip()
                            or (payload.get("duracion_minutos") is not None and int(payload.get("duracion_minutos")) != int(_tp.get("duracion_minutos") or 20))
                        ):
                            raise HTTPException(
                                status_code=409,
                                detail="No se puede modificar fecha, horario, duración ni sala de un turno que ya fue marcado como operado. Debe revertirlo primero desde la Pizarra en Vivo o crear un nuevo turno."
                            )
            except HTTPException:
                raise
            except Exception:
                pass
            conflicto = verificar_solapamiento_turno_quirofano(
                quirofano_id=qid,
                fecha_cirugia=fecha,
                hora_inicio=hora,
                duracion_minutos=int(dur),
                cirujano_id=int(cid) if cid else None,
                cirujano_nombre=cnom
            )
            if conflicto:
                if conflicto.get("tipo") in ("sala", "sala_cupo_lleno"):
                    raise HTTPException(
                        status_code=409,
                        detail=conflicto.get("mensaje") or f"Superposición de Horario: La sala ya está ocupada por el turno de {conflicto.get('paciente')} de {conflicto.get('hora_inicio')} a {conflicto.get('hora_fin')} hs."
                    )
                elif conflicto.get("tipo") == "cirujano" and not forzar_conflicto:
                    raise HTTPException(
                        status_code=409,
                        detail=f"Conflicto de Cirujano Simultáneo: {cnom or 'El profesional'} ya tiene asignada una cirugía en otra sala ({conflicto.get('sala')}) de {conflicto.get('hora_inicio')} a {conflicto.get('hora_fin')} hs con {conflicto.get('paciente')}. Confirme explícitamente para continuar."
                    )

        turno = crear_turno_quirofano(payload)
        return {"success": True, "turno": turno}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error al crear turno de quirófano: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.put("/api/turnos-quirofano/{turno_id}")
def actualizar_turno(turno_id: str, request: Request, payload: Dict[str, Any] = Body(...)):
    try:
        user_info = getattr(request.state, "user", None) or {}
        payload.setdefault(
            "usuario_operador",
            user_info.get("email") or user_info.get("nombre") or "Quirófano",
        )
        qid = payload.get("quirofano_id")
        fecha = payload.get("fecha_cirugia")
        hora = payload.get("hora_inicio")
        dur = payload.get("duracion_minutos") or 20
        cid = payload.get("cirujano_id")
        cnom = payload.get("cirujano_nombre")
        forzar_conflicto = payload.get("forzar_conflicto_cirujano", False)

        if qid and fecha and hora:
            # Validar inmutabilidad de agenda en turnos ya operados antes de verificar solapamiento
            try:
                from app.db import supabase as _sb_op
                if _sb_op:
                    _r_op = _sb_op.table("turnos_quirofano").select("estado, fecha_cirugia, hora_inicio, quirofano_id, duracion_minutos").eq("id", turno_id).limit(1).execute()
                    if _r_op.data and _r_op.data[0].get("estado") == "operado":
                        _tp = _r_op.data[0]
                        if (
                            str(fecha).strip() != str(_tp.get("fecha_cirugia") or "").strip()
                            or str(hora).strip()[:5] != str(_tp.get("hora_inicio") or "").strip()[:5]
                            or str(qid).strip() != str(_tp.get("quirofano_id") or "").strip()
                            or (payload.get("duracion_minutos") is not None and int(payload.get("duracion_minutos")) != int(_tp.get("duracion_minutos") or 20))
                        ):
                            raise HTTPException(
                                status_code=409,
                                detail="No se puede modificar fecha, horario, duración ni sala de un turno que ya fue marcado como operado. Debe revertirlo primero desde la Pizarra en Vivo o crear un nuevo turno."
                            )
            except HTTPException:
                raise
            except Exception:
                pass
            conflicto = verificar_solapamiento_turno_quirofano(
                quirofano_id=qid,
                fecha_cirugia=fecha,
                hora_inicio=hora,
                duracion_minutos=int(dur),
                cirujano_id=int(cid) if cid else None,
                cirujano_nombre=cnom,
                excluir_turno_id=turno_id
            )
            if conflicto:
                if conflicto.get("tipo") in ("sala", "sala_cupo_lleno"):
                    raise HTTPException(
                        status_code=409,
                        detail=conflicto.get("mensaje") or f"Superposición de Horario: La sala ya está ocupada por el turno de {conflicto.get('paciente')} de {conflicto.get('hora_inicio')} a {conflicto.get('hora_fin')} hs."
                    )
                elif conflicto.get("tipo") == "cirujano" and not forzar_conflicto:
                    raise HTTPException(
                        status_code=409,
                        detail=f"Conflicto de Cirujano Simultáneo: {cnom or 'El profesional'} ya tiene asignada una cirugía en otra sala ({conflicto.get('sala')}) de {conflicto.get('hora_inicio')} a {conflicto.get('hora_fin')} hs con {conflicto.get('paciente')}. Confirme explícitamente para continuar."
                    )

        turno = actualizar_turno_quirofano(turno_id, payload)
        return {"success": True, "turno": turno}
    except CrmConflictError as ce:
        raise HTTPException(status_code=409, detail=str(ce))
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error al actualizar turno de quirófano {turno_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

class ActualizarNotasIntraoperatoriasPayload(BaseModel):
    observaciones_intraoperatorias: Optional[str] = None
    descripcion_cirugia: Optional[str] = None

@app.put("/api/turnos-quirofano/{turno_id}/notas-intraoperatorias")
@app.patch("/api/turnos-quirofano/{turno_id}/notas-intraoperatorias")
def actualizar_notas_intraoperatorias_api(turno_id: str, payload: ActualizarNotasIntraoperatoriasPayload):
    """
    Actualiza las notas intraoperatorias (hallazgos) y/o la descripción de la cirugía de un turno quirúrgico,
    garantizando su persistencia clínica sin disparar comprobaciones de agenda ni reprogramación.
    """
    try:
        if payload.observaciones_intraoperatorias is None and payload.descripcion_cirugia is None:
            raise HTTPException(status_code=400, detail="Debe enviar al menos observaciones_intraoperatorias o descripcion_cirugia")
        res = actualizar_notas_intraoperatorias_turno(
            turno_id,
            notas=payload.observaciones_intraoperatorias,
            descripcion_cirugia=payload.descripcion_cirugia,
        )
        if not res.get("success"):
            raise HTTPException(status_code=400, detail=res.get("error") or "Error al actualizar notas intraoperatorias")
        return res
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error en endpoint notas intraoperatorias {turno_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.delete("/api/turnos-quirofano/{turno_id}")
def eliminar_turno(turno_id: str):
    try:
        ok = eliminar_turno_quirofano(turno_id)
        return {"success": ok}
    except CrmConflictError as ce:
        raise HTTPException(status_code=409, detail=str(ce))
    except Exception as e:
        logger.error(f"Error al eliminar turno {turno_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

# ====================================================================
# TRAZABILIDAD QUIRÚRGICA POR CÓDIGO QR & PULSERAS TÉRMICAS
# ====================================================================

class EscanearQRRequest(BaseModel):
    codigo_qr: str
    estacion: Optional[str] = "General"
    usuario_crm: Optional[str] = None
    accion_deseada: Optional[str] = None
    solo_verificar: Optional[bool] = False

@app.post("/api/turnos-quirofano/escanear-qr")
def escanear_qr_turno_api(payload: EscanearQRRequest):
    """
    Procesa la lectura de un código QR de pulsera médica para identificación
    inequívoca del paciente y transición en tiempo real de estadios quirúrgicos.
    """
    res = procesar_escaneo_qr_turno(
        codigo_qr=payload.codigo_qr,
        estacion=payload.estacion,
        usuario_crm=payload.usuario_crm,
        accion_deseada=payload.accion_deseada,
        solo_verificar=payload.solo_verificar
    )
    if not res.get("success"):
        raise HTTPException(
            status_code=res.get("status_code") or 400,
            detail=res.get("error") or "Error al procesar el código QR."
        )
    return res

@app.get("/api/turnos-quirofano/{turno_id}/datos-pulsera")
def obtener_datos_pulsera_api(turno_id: str):
    """
    Retorna los datos clínicos consolidados para la impresión térmica de la pulsera
    identificatoria en la impresora TSC TDP-225.
    """
    res = obtener_datos_pulsera_turno(turno_id)
    if not res.get("success"):
        raise HTTPException(status_code=404, detail=res.get("error") or "Turno no encontrado.")
    return res

@app.post("/api/turnos-quirofano/{turno_id}/marcar-pulsera-impresa")
def marcar_pulsera_impresa_api(turno_id: str, payload: Optional[Dict[str, Any]] = None):
    """
    Marca que la pulsera identificatoria ha sido impresa y colocada al paciente.
    """
    user = (payload or {}).get("usuario_crm") if isinstance(payload, dict) else None
    res = marcar_pulsera_impresa(turno_id, usuario_crm=user)
    if not res.get("success"):
        raise HTTPException(status_code=400, detail=res.get("error") or "Error al registrar impresión de pulsera.")
    return res

@app.get("/api/turnos-quirofano-lote-pulseras")
def obtener_lote_pulseras_api(fecha: Optional[str] = None, quirofano_id: Optional[str] = None):
    """
    Retorna el listado consolidado de turnos de una fecha para la impresión masiva de pulseras en lote.
    """
    from datetime import date
    f = fecha or date.today().isoformat()
    res = obtener_lote_pulseras_fecha(f, quirofano_id=quirofano_id)
    if not res.get("success"):
        raise HTTPException(status_code=400, detail=res.get("error") or "Error al obtener pulseras del día.")
    return res

@app.post("/api/turnos-quirofano-marcar-pulseras-lote")
def marcar_pulseras_lote_api(payload: Dict[str, Any] = Body(...)):
    """
    Marca en lote una lista de turnos como pulseras impresas.
    """
    turno_ids = payload.get("turno_ids") or []
    user = payload.get("usuario_crm") or "Operador Recepción"
    res = marcar_pulseras_impresas_lote(turno_ids, usuario_crm=user)
    if not res.get("success"):
        raise HTTPException(status_code=400, detail=res.get("error") or "Error al marcar lote de pulseras.")
    return res

# Disparo de Consentimiento por WhatsApp
@app.post("/api/turnos-quirofano/{turno_id}/enviar-consentimiento-wa")
async def enviar_consentimiento_whatsapp(turno_id: str):
    try:
        from app.services.seguimiento_quirurgico_service import despachar_consentimiento_informado_inteligente
        res = await despachar_consentimiento_informado_inteligente(turno_id=turno_id)
        return res
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error al enviar consentimiento por WhatsApp para turno {turno_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

# Disparo de Preparación Prequirúrgica por WhatsApp
@app.post("/api/turnos-quirofano/{turno_id}/enviar-preparacion-wa")
async def enviar_preparacion_whatsapp(turno_id: str):
    """
    Envía por WhatsApp las indicaciones de preparación prequirúrgica y horas de ayuno
    resueltas dinámicamente desde el Nomenclador Multidimensional.
    """
    try:
        turno = get_turno_quirofano_by_id(turno_id)
        if not turno:
            raise HTTPException(status_code=404, detail="Turno no encontrado")
            
        paciente = turno.get("pacientes") or {}
        telefono = paciente.get("telefono")
        if not telefono:
            raise HTTPException(status_code=400, detail="El paciente no tiene teléfono registrado")
            
        practica_cod = turno.get("practica_codigo") or ""
        practica_id = turno.get("practica_id") or ""
        practica_nombre = turno.get("practica_nombre") or ""
        
        # Resolver preparación desde el Nomenclador
        resumen = get_practica_resumen_operativo(practica_id or practica_cod or practica_nombre)
        
        ayuno_horas = 8
        texto_prep = None
        if resumen and resumen.get("habilitar_preparacion"):
            ayuno_horas = resumen.get("ayuno_horas") or 8
            texto_prep = resumen.get("texto_preparacion")
            
        ojo = turno.get("ojo") or "OD"
        ojo_desc = "Ojo Derecho" if ojo == "OD" else "Ojo Izquierdo" if ojo == "OI" else "Ambos Ojos"
        pac_nombre = paciente.get("nombre") or "Paciente"
        cirujano = turno.get("cirujano_nombre") or "Médico Cirujano"
        fecha_qx = str(turno.get("fecha_cirugia") or "")
        hora_qx = str(turno.get("hora_inicio") or "")[:5]
        
        # Plantilla por defecto si la práctica no tiene texto custom
        if not texto_prep:
            texto_prep = (
                f"- Ayuno estricto de {ayuno_horas} horas de sólidos y líquidos previo a la hora de ingreso.\n"
                "- Concurrir con ropa cómoda (camisa o remera con botones al frente).\n"
                "- No usar maquillaje, esmalte de uñas, joyas ni perfumes.\n"
                "- Venir acompañado/a por un adulto responsable.\n"
                "- Traer DNI, carnet de obra social y estudios prequirúrgicos solicitados."
            )
            
        # Reemplazar variables dinámicas en el texto de preparación
        indicaciones_personalizadas = render_consent_template(
            texto_prep,
            {
                "paciente": pac_nombre,
                "dni": paciente.get("dni") or "-",
                "cirujano": cirujano,
                "medico": cirujano,
                "practica": practica_nombre or "Cirugía Oftalmológica",
                "cirugia": practica_nombre or "Cirugía Oftalmológica",
                "ojo_intervenido": ojo_desc,
                "ojo": ojo_desc,
                "fecha": fecha_qx,
                "fecha_cirugia": fecha_qx,
                "hora_cirugia": hora_qx,
                "hora_inicio": hora_qx,
                "ayuno_horas": str(ayuno_horas),
            }
        )
        
        mensaje_final = (
            f"📋 *INDICACIONES PREQUIRÚRGICAS*\n\n"
            f"Estimado/a *{pac_nombre}*, le recordamos las pautas de preparación para su cirugía de *{practica_nombre}* ({ojo_desc}) programada para el día *{fecha_qx}* a las *{hora_qx} hs* con el/la Dr/a. *{cirujano}*:\n\n"
            f"⏳ *Ayuno Requerido:* {ayuno_horas} horas antes del horario indicado.\n\n"
            f"📌 *Indicaciones Médicas:*\n{indicaciones_personalizadas}\n\n"
            f"Ante cualquier duda o consulta urgente, por favor comuníquese por este medio.\n"
            f"Equipo Quirúrgico."
        )
        
        jid = telefono if "@" in telefono else f"{telefono}@s.whatsapp.net"
        res_wa = whatsapp_manager.enviar_mensaje(jid, mensaje_final)
        
        # Guardar estado en checks_adicionales de turnos_quirofano
        from datetime import datetime, timezone
        checks = turno.get("checks_adicionales") or {}
        checks["preparacion_enviada"] = True
        checks["preparacion_enviada_at"] = datetime.now(timezone.utc).isoformat()
        checks["preparacion_ayuno_horas"] = ayuno_horas
        
        actualizar_turno_quirofano(turno_id, {"checks_adicionales": checks})
        
        return {
            "success": True,
            "mensaje": "Indicaciones de preparación enviadas por WhatsApp exitosamente.",
            "resultado_wa": res_wa,
            "ayuno_horas": ayuno_horas
        }
    except Exception as e:
        logger.error(f"Error al enviar preparación por WhatsApp: {e}")
        raise HTTPException(status_code=500, detail=str(e))

# Endpoint Público para la pantalla de firma del paciente
@app.get("/api/consentimiento-publico/{token}")
def obtener_datos_consentimiento_publico(token: str):
    try:
        turno = get_consentimiento_by_token(token)
        if not turno:
            raise HTTPException(status_code=404, detail="El enlace de consentimiento no es válido o ha caducado.")
            
        paciente = turno.get("pacientes") or {}
        # 1. Intentar resolver el texto legal desde el Nomenclador Multidimensional
        practica_cod = turno.get("practica_codigo") or ""
        practica_id = turno.get("practica_id") or ""
        practica_nombre = turno.get("practica_nombre") or ""
        
        # Si el turno no tiene práctica definida o es genérica, buscar en la asesoría quirúrgica vinculada
        if (not practica_cod or not practica_nombre or practica_nombre == "Nueva Cirugía / Procedimiento") and turno.get("asesoria_id"):
            try:
                res_as = supabase.table("asesorias_quirurgicas").select("practica_codigo, practica_nombre, presupuesto_id").eq("id", turno["asesoria_id"]).limit(1).execute()
                if res_as.data:
                    as_row = res_as.data[0]
                    if as_row.get("practica_codigo"):
                        practica_cod = as_row["practica_codigo"]
                    if as_row.get("practica_nombre") and as_row["practica_nombre"] != "Nueva Cirugía / Procedimiento":
                        practica_nombre = as_row["practica_nombre"]
                    elif as_row.get("presupuesto_id"):
                        res_p = supabase.table("presupuestos").select("items_presupuesto(servicios_precios(codigo, nombre_prestacion))").eq("id", as_row["presupuesto_id"]).limit(1).execute()
                        if res_p.data and res_p.data[0].get("items_presupuesto"):
                            item_sp = res_p.data[0]["items_presupuesto"][0].get("servicios_precios") or {}
                            if item_sp.get("codigo"):
                                practica_cod = item_sp["codigo"]
                            if item_sp.get("nombre_prestacion"):
                                practica_nombre = item_sp["nombre_prestacion"]
                    
                    # Actualizar turno con los datos reales encontrados si ya existe turno asignado
                    if practica_nombre and practica_nombre != "Nueva Cirugía / Procedimiento":
                        if turno.get("id"):
                            supabase.table("turnos_quirofano").update({
                                "practica_nombre": practica_nombre,
                                "practica_codigo": practica_cod or None
                            }).eq("id", turno["id"]).execute()
                        turno["practica_nombre"] = practica_nombre
                        turno["practica_codigo"] = practica_cod
            except Exception as e_as:
                logger.warning(f"Aviso al resolver práctica desde asesoría vinculada: {e_as}")

        cuerpo_template = None
        titulo_consentimiento = "Consentimiento Informado Quirúrgico"
        
        resumen_practica = get_practica_resumen_operativo(practica_id or practica_cod or practica_nombre)
        if resumen_practica and resumen_practica.get("habilitar_consentimiento") and resumen_practica.get("texto_consentimiento"):
            cuerpo_template = resumen_practica["texto_consentimiento"]
            titulo_consentimiento = resumen_practica.get("titulo_consentimiento") or "Consentimiento Informado Quirúrgico"
            
        # 2. Fallback a configuración de quirófano general si la práctica no tiene plantilla asignada
        if not cuerpo_template:
            config = get_configuracion_quirofano()
            plantillas = config.get("plantillas_consentimiento") or []
            plantilla_sel = None
            p_nom_low = (practica_nombre or "").lower()
            for pl in plantillas:
                pl_id = str(pl.get("id") or "").lower()
                pl_tipo = str(pl.get("tipo") or "").lower()
                if (pl_id and pl_id in p_nom_low) or (pl_tipo and pl_tipo in p_nom_low):
                    plantilla_sel = pl
                    break
            if not plantilla_sel and len(plantillas) > 0:
                plantilla_sel = plantillas[0]
                
            if plantilla_sel:
                cuerpo_template = plantilla_sel.get("cuerpo")
                titulo_consentimiento = plantilla_sel.get("titulo") or titulo_consentimiento
            else:
                cuerpo_template = (
                    "Por medio de la presente, yo {paciente}, DNI {dni}, declaro que he sido debidamente informado "
                    "por el Dr. {cirujano} acerca de la intervención de {cirugia} en mi {ojo_intervenido} en {quirofano}. "
                    "Comprendo y acepto los riesgos, beneficios y cuidados médicos indicados."
                )
            
        from app.db import resolver_descripcion_ojo_clinico
        ojo_desc = resolver_descripcion_ojo_clinico(turno)
        turno["ojo_desc"] = ojo_desc
        
        # Jerarquía de fecha canónica: 1° fecha_cirugia del propio turno (indispensable para 1° vs 2° ojo en bilaterales)
        # 2° Fallback a la asesoría si el turno no tuviese fecha asignada
        fecha_cirugia_val = str(turno.get("fecha_cirugia") or "")
        if not fecha_cirugia_val and turno.get("asesoria_id"):
            try:
                res_a_f = supabase.table("asesorias_quirurgicas").select("fecha_definitiva_cirugia, fecha_probable_cirugia").eq("id", turno["asesoria_id"]).limit(1).execute()
                if res_a_f.data and res_a_f.data[0].get("fecha_definitiva_cirugia"):
                    fecha_cirugia_val = str(res_a_f.data[0]["fecha_definitiva_cirugia"])
                elif res_a_f.data and not fecha_cirugia_val and res_a_f.data[0].get("fecha_probable_cirugia"):
                    fecha_cirugia_val = str(res_a_f.data[0]["fecha_probable_cirugia"])
            except Exception:
                pass

        fecha_cirugia_formateada = fecha_cirugia_val
        if fecha_cirugia_val and "-" in fecha_cirugia_val:
            try:
                p_f = fecha_cirugia_val.split("T")[0].split("-")
                if len(p_f) == 3 and len(p_f[0]) == 4:
                    fecha_cirugia_formateada = f"{p_f[2]}/{p_f[1]}/{p_f[0]}"
            except Exception:
                pass

        cuerpo_renderizado = render_consent_template(
            cuerpo_template,
            {
                "paciente": paciente.get("nombre") or "Paciente",
                "dni": paciente.get("dni") or "-",
                "cirujano": turno.get("cirujano_nombre") or "Médico Cirujano",
                "medico": turno.get("cirujano_nombre") or "Médico Cirujano",
                "practica": turno.get("practica_nombre") or "Cirugía Oftalmológica",
                "cirugia": turno.get("practica_nombre") or "Cirugía Oftalmológica",
                "ojo_intervenido": ojo_desc,
                "ojo": ojo_desc,
                "quirofano": (turno.get("quirofanos") or {}).get("nombre") or "Quirófano Central",
                "fecha": fecha_cirugia_formateada,
                "fecha_cirugia": fecha_cirugia_formateada,
                "hora_cirugia": str(turno.get("hora_inicio") or "")[:5],
                "hora_inicio": str(turno.get("hora_inicio") or "")[:5]
            }
        )
        
        # Verificar si la preparación está habilitada tanto a nivel global como por práctica
        config_q = get_configuracion_quirofano()
        mostrar_prep_global = config_q.get("mostrar_preparacion_en_consentimiento", True)
        hab_practica = bool(resumen_practica.get("habilitar_preparacion", False)) if resumen_practica else False
        habilitar_prep_final = hab_practica and bool(mostrar_prep_global)

        preparacion_info = {
            "habilitar_preparacion": habilitar_prep_final,
            "ayuno_horas": resumen_practica.get("ayuno_horas") if (habilitar_prep_final and resumen_practica) else None,
            "texto_preparacion": resumen_practica.get("texto_preparacion") if (habilitar_prep_final and resumen_practica) else None,
            "dias_aviso": resumen_practica.get("dias_aviso") if (habilitar_prep_final and resumen_practica) else None
        }

        return {
            "success": True,
            "turno": {
                "id": turno.get("id"),
                "fecha_cirugia": fecha_cirugia_val,
                "fecha_cirugia_formateada": fecha_cirugia_formateada,
                "hora_inicio": turno.get("hora_inicio"),
                "practica_nombre": turno.get("practica_nombre"),
                "ojo": turno.get("ojo"),
                "ojo_desc": ojo_desc,
                "cirujano_nombre": turno.get("cirujano_nombre"),
                "quirofano_nombre": (turno.get("quirofanos") or {}).get("nombre") or "Quirófano",
                "tipo_anestesia": turno.get("tipo_anestesia"),
                "consentimiento_estado": turno.get("consentimiento_estado"),
                "consentimiento_pdf_url": turno.get("consentimiento_pdf_url")
            },
            "paciente": {
                "nombre": paciente.get("nombre"),
                "dni": paciente.get("dni"),
                "nro_hc": paciente.get("nro_hc"),
                "obra_social": paciente.get("obra_social")
            },
            "consentimiento": {
                "titulo": titulo_consentimiento,
                "cuerpo": cuerpo_renderizado
            },
            "preparacion": preparacion_info,
            "clinica": {
                "nombre": (load_settings().get("clinica") or {}).get("nombre") or "Centro Médico Nube",
                "logo_url": (load_settings().get("clinica") or {}).get("logo_url") or (load_settings().get("plantilla_presupuesto") or {}).get("logo_url") or "",
                "whatsapp_telefono": (load_settings().get("clinica") or {}).get("whatsapp") or "5492616859303"
            }
        }
    except Exception as e:
        logger.error(f"Error al obtener consentimiento público: {e}")
        raise HTTPException(status_code=500, detail=str(e))

class FirmaPayload(BaseModel):
    firma_base64: str
    ip_origen: Optional[str] = "127.0.0.1"
    user_agent: Optional[str] = "Mobile-Web"

@app.post("/api/consentimiento-publico/{token}/firmar")
async def firmar_consentimiento_publico(token: str, payload: FirmaPayload, request: Request):
    try:
        # Extraer IP pública real considerando proxies inversos (Railway, Cloudflare, etc.)
        forwarded = request.headers.get("x-forwarded-for")
        real_ip = request.headers.get("x-real-ip")
        cf_ip = request.headers.get("cf-connecting-ip")
        client_host = request.client.host if request.client else None
        
        ip_detectada = (
            cf_ip or 
            (forwarded.split(",")[0].strip() if forwarded else None) or 
            real_ip or 
            client_host or 
            payload.ip_origen or 
            "127.0.0.1"
        )
        user_agent_detectado = request.headers.get("user-agent") or payload.user_agent or "Browser"

        res = registrar_firma_consentimiento(
            token=token,
            firma_base64=payload.firma_base64,
            ip_origen=ip_detectada,
            user_agent=user_agent_detectado
        )
        if not res.get("success"):
            raise HTTPException(status_code=400, detail=res.get("error") or "Error al registrar la firma")
            
        # Opcional: Enviar confirmación por WhatsApp
        turno = get_consentimiento_by_token(token)
        if turno:
            paciente = turno.get("pacientes") or {}
            tel = paciente.get("telefono")
            if tel:
                # 1. Determinar nombre amigable del paciente (evita mayúsculas o 'APELLIDO, NOMBRE' de Geclisa)
                pac_nombre_raw = str(paciente.get("nombre") or "").strip()
                saludo_nombre = pac_nombre_raw
                if "," in pac_nombre_raw:
                    partes = [p.strip() for p in pac_nombre_raw.split(",") if p.strip()]
                    if len(partes) >= 2:
                        saludo_nombre = partes[1].title()
                    elif len(partes) == 1:
                        saludo_nombre = partes[0].title()
                elif pac_nombre_raw:
                    saludo_nombre = pac_nombre_raw.title()
                if not saludo_nombre:
                    saludo_nombre = "Paciente"

                # 2. Formatear fecha de cirugía a formato amigable argentino (DD/MM/YYYY)
                fecha_raw = str(turno.get("fecha_cirugia") or "").strip()
                fecha_formateada = fecha_raw
                if "-" in fecha_raw:
                    try:
                        p_f = fecha_raw.split("T")[0].split("-")
                        if len(p_f) == 3:
                            fecha_formateada = f"{p_f[2]}/{p_f[1]}/{p_f[0]}"
                    except Exception:
                        pass

                # 3. Datos contextuales de práctica, ojo y cirujano
                cirugia_nombre = turno.get("practica_nombre") or turno.get("practica") or "Cirugía Oftalmológica"
                ojo_raw = str(turno.get("ojo") or "").upper()
                ojo_desc = "Ojo Derecho (OD)" if "OD" in ojo_raw else "Ojo Izquierdo (OI)" if "OI" in ojo_raw else (ojo_raw or "Ojo Quirúrgico")
                cirujano = turno.get("cirujano_nombre") or "Médico Cirujano"

                # 4. Determinar indicación de ayuno dinámica según la práctica médica
                practica_id = turno.get("practica_id")
                practica_cod = turno.get("practica_codigo") or turno.get("practica_cod")
                resumen_practica = get_practica_resumen_operativo(practica_id or practica_cod or cirugia_nombre)
                if not isinstance(resumen_practica, dict):
                    resumen_practica = {}

                ayuno_horas = int(resumen_practica.get("ayuno_horas", 8)) if isinstance(resumen_practica.get("ayuno_horas"), (int, float, str)) else 8
                habilitar_prep = bool(resumen_practica.get("habilitar_preparacion", False)) if resumen_practica else False

                if habilitar_prep and ayuno_horas == 0:
                    indicacion_ayuno = "Recordá que para tu intervención no se requiere ayuno estricto (dieta liviana habitual)."
                elif habilitar_prep and ayuno_horas > 0:
                    indicacion_ayuno = f"Recordá concurrir con {ayuno_horas} horas de ayuno total (líquidos y sólidos)."
                elif not habilitar_prep:
                    indicacion_ayuno = ""
                else:
                    indicacion_ayuno = f"Recordá concurrir con {ayuno_horas} horas de ayuno total (líquidos y sólidos)."

                # 5. Obtener plantilla de confirmación de configuracion_quirofano
                config = get_configuracion_quirofano()
                if not isinstance(config, dict):
                    config = {}
                raw_conf = config.get("whatsapp_mensaje_confirmacion")
                conf_msg = str(raw_conf).strip() if isinstance(raw_conf, str) and raw_conf.strip() else ""
                if not conf_msg:
                    conf_msg = (
                        "¡Muchas gracias {paciente}! Hemos registrado tu consentimiento firmado digitalmente para tu cirugía del {fecha_cirugia}."
                    )

                # Reemplazo seguro de variables (evita KeyError de .format())
                msg_ok = conf_msg.replace("{paciente}", saludo_nombre) \
                                 .replace("{fecha_cirugia}", fecha_formateada) \
                                 .replace("{fecha}", fecha_formateada) \
                                 .replace("{cirugia}", cirugia_nombre) \
                                 .replace("{ojo_intervenido}", ojo_desc) \
                                 .replace("{ojo}", ojo_desc) \
                                 .replace("{cirujano}", cirujano) \
                                 .replace("{indicacion_ayuno}", indicacion_ayuno)

                # Limpieza de espacios dobles si indicacion_ayuno no se utilizó
                import re
                msg_ok = re.sub(r"[ \t]+", " ", msg_ok).strip()

                jid = tel if "@" in tel else f"{tel}@s.whatsapp.net"
                try:
                    # Despacho Inteligente de Confirmación Post-Firma (Meta Cloud API / Smart Fallback)
                    from app.services.whatsapp_cloud.normalizer import normalize_to_meta_e164
                    from app.services.whatsapp_cloud.client import (
                        WhatsAppCloudClient,
                        get_whatsapp_cloud_credentials,
                        ConversationWindowClosedError
                    )
                    from app.db import check_patient_24h_window, get_or_create_conversacion, guardar_mensaje
                    from app.services.whatsapp_cloud.worker import record_outbound_audit_message

                    paciente_id = paciente.get("id") or turno.get("paciente_id")
                    phone_id, token_waba = get_whatsapp_cloud_credentials()
                    norm_to = normalize_to_meta_e164(tel)

                    if phone_id and token_waba and norm_to:
                        # 1. Resolver conversación para registrar el historial en el chat
                        conversacion_id = None
                        if paciente_id:
                            try:
                                conv = get_or_create_conversacion(paciente_id)
                                if conv:
                                    conversacion_id = conv.get("id")
                            except Exception as e_conv:
                                logger.warning(f"Error resolviendo conversación para {tel}: {e_conv}")

                        # 2. Evaluar ventana de 24 horas del paciente
                        win_info = check_patient_24h_window(paciente_id, tel)
                        is_window_open = bool(win_info.get("is_open", False))

                        modo_utilizado = "template"
                        template_name = None
                        texto_guardado = msg_ok
                        wamid = None
                        wa_client = WhatsAppCloudClient(phone_number_id=phone_id, access_token=token_waba)

                        if is_window_open:
                            try:
                                logger.info(f"[Confirmación Post-Firma] Ventana 24h abierta para {norm_to}. Intentando texto libre...")
                                res_ft = await wa_client.send_free_text(norm_to, msg_ok)
                                wamid = res_ft.get("wamid")
                                modo_utilizado = "free_text"
                            except (ConversationWindowClosedError, Exception) as e_ft:
                                logger.warning(f"[Confirmación Post-Firma] Texto libre rechazado ({e_ft}). Conmutando a plantilla oficial...")
                                modo_utilizado = "template"

                        if modo_utilizado == "template":
                            # Comprobar si confirmacion_consentimiento_quirurgico_v1 está APPROVED
                            target_tpl = None
                            try:
                                if supabase and hasattr(supabase, "table"):
                                    res_tpl = supabase.table("whatsapp_templates").select("name, status, body_text").eq("name", "confirmacion_consentimiento_quirurgico_v1").limit(1).execute()
                                    data_tpl = getattr(res_tpl, "data", None)
                                    if isinstance(data_tpl, list) and len(data_tpl) > 0 and isinstance(data_tpl[0], dict):
                                        if data_tpl[0].get("status") == "APPROVED":
                                            target_tpl = "confirmacion_consentimiento_quirurgico_v1"
                            except Exception as e_tpl_chk:
                                logger.warning(f"[Confirmación Post-Firma] Error comprobando estado plantilla: {e_tpl_chk}")

                            if target_tpl == "confirmacion_consentimiento_quirurgico_v1":
                                template_name = "confirmacion_consentimiento_quirurgico_v1"
                                components = [
                                    {
                                        "type": "BODY",
                                        "parameters": [
                                            {"type": "text", "text": saludo_nombre},
                                            {"type": "text", "text": fecha_formateada}
                                        ]
                                    }
                                ]
                                texto_guardado = f"¡Muchas gracias {saludo_nombre}! Hemos registrado tu consentimiento firmado digitalmente para tu cirugía del {fecha_formateada} en Centrovisión. Ante cualquier consulta, estamos a tu disposición."
                            else:
                                # Fallback a plantilla de asistencia UTILITY ya aprobada por Meta
                                template_name = "comunicacion_asistencial_paciente_v1"
                                cuerpo_asist = f"Hemos registrado exitosamente su consentimiento informado firmado digitalmente para su intervención del día {fecha_formateada}."
                                components = [
                                    {
                                        "type": "BODY",
                                        "parameters": [
                                            {"type": "text", "text": saludo_nombre},
                                            {"type": "text", "text": cuerpo_asist}
                                        ]
                                    }
                                ]
                                texto_guardado = f"Hola {saludo_nombre}, le escribimos desde el centro de atención médica de Centrovisión en relación a su gestión de asesoramiento:\n\n{cuerpo_asist}\n\nAnte cualquier duda, puede responder a este mensaje y un asesor lo atenderá a la brevedad."

                            logger.info(f"[Confirmación Post-Firma] Despachando plantilla '{template_name}' a {norm_to}...")
                            res_meta = await wa_client.send_template(
                                to_phone=norm_to,
                                template_name=template_name,
                                language_code="es_AR",
                                components=components
                            )
                            wamid = res_meta.get("wamid")

                        # Registrar en auditoría de mensajes salientes
                        if wamid:
                            try:
                                await record_outbound_audit_message(
                                    wamid=wamid,
                                    to_phone=norm_to,
                                    message_type="template" if modo_utilizado == "template" else "text",
                                    content_text=texto_guardado,
                                    payload={"to": norm_to, "modo": modo_utilizado, "template": template_name, "wamid": wamid}
                                )
                            except Exception as e_aud:
                                logger.warning(f"Error en record_outbound_audit_message: {e_aud}")

                        # Registrar en la conversación del paciente para visualización en ChatInbox
                        if conversacion_id and wamid:
                            try:
                                meta_payload = {
                                    "wamid": wamid,
                                    "delivery_status": "enviado",
                                    "provider": "meta_cloud_api",
                                    "operador_nombre": "Sistema Quirófano",
                                    "template_name": template_name,
                                    "modo_utilizado": modo_utilizado
                                }
                                guardar_mensaje(
                                    conversacion_id=conversacion_id,
                                    emisor="operador",
                                    contenido=texto_guardado,
                                    whatsapp_message_id=wamid,
                                    metadata_json=meta_payload
                                )
                            except Exception as e_guardar:
                                logger.warning(f"Error guardando mensaje en conversación: {e_guardar}")
                    else:
                        whatsapp_manager.enviar_mensaje(jid, msg_ok)
                except Exception as err_w:
                    logger.warning(f"No se pudo enviar confirmación por WhatsApp tras firma: {err_w}")
                    
        return res
    except Exception as e:
        logger.error(f"Error al firmar consentimiento: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/consentimiento/verificar/{token}")
def redirect_verificacion_web(token: str):
    """
    Redirecciona la consulta web pericial hacia la aplicación frontend en Vercel.
    """
    return RedirectResponse(f"https://crm-agentico-nube.vercel.app/consentimiento/verificar/{token}", status_code=302)

@app.get("/api/consentimiento/verificar/{token}")
@app.get("/api/consentimiento-publico/{token}/verificar")
def verificar_consentimiento_endpoint(token: str):
    """
    Endpoint pericial público de verificación de autenticidad e integridad del consentimiento informado (Ley 25.506 Art. 5 y Ley 26.529).
    """
    if not supabase:
        raise HTTPException(status_code=500, detail="Sin conexión a BD")
        
    from app.db import is_valid_uuid
    query = supabase.table("turnos_quirofano").select("*, pacientes(*), quirofanos(nombre, codigo)")
    if is_valid_uuid(token):
        t_resp = query.or_(f"consentimiento_token.eq.{token},id.eq.{token}").limit(1).execute()
    else:
        t_resp = query.eq("consentimiento_token", token).limit(1).execute()
    if not t_resp.data:
        raise HTTPException(status_code=404, detail="Consentimiento o turno no encontrado.")
        
    t = t_resp.data[0]
    pac = t.get("pacientes") or {}
    
    firmado_at = t.get("consentimiento_firmado_at")
    ip = t.get("consentimiento_firma_ip") or "No registrada"
    firma_img = t.get("consentimiento_firma_img")
    
    import hashlib
    from datetime import datetime, timezone, timedelta
    
    if firmado_at:
        try:
            dt_str = str(firmado_at).replace("Z", "+00:00")
            dt_utc = datetime.fromisoformat(dt_str)
            ts_utc = dt_utc.strftime("%Y-%m-%d %H:%M:%S")
            dt_art = dt_utc.astimezone(timezone(timedelta(hours=-3)))
            ts_art = dt_art.strftime("%d/%m/%Y %H:%M:%S")
        except Exception:
            ts_utc = str(firmado_at)[:19]
            ts_art = str(firmado_at)[:19]
    else:
        ts_utc = "N/A"
        ts_art = "N/A"
        
    sig_hash = hashlib.sha256((firma_img or "").encode("utf-8")).hexdigest()
    hash_payload = f"{t['id']}:{pac.get('dni')}:{ts_utc}:{ip}:{sig_hash}"
    doc_hash = hashlib.sha256(hash_payload.encode()).hexdigest()
    
    from app.db import resolver_descripcion_ojo_clinico
    ojo_desc = resolver_descripcion_ojo_clinico(t)

    f_cx_raw = str(t.get("fecha_cirugia") or "")
    f_cx_ar = f_cx_raw
    if f_cx_raw and "-" in f_cx_raw:
        try:
            p_f = f_cx_raw.split("T")[0].split("-")
            if len(p_f) == 3 and len(p_f[0]) == 4:
                f_cx_ar = f"{p_f[2]}/{p_f[1]}/{p_f[0]}"
        except Exception:
            pass

    return {
        "success": True,
        "autentico": t.get("consentimiento_estado") == "firmado_digital",
        "estado": t.get("consentimiento_estado"),
        "turno_id": t.get("id"),
        "token": token,
        "paciente": {
            "nombre": pac.get("nombre"),
            "dni_enmascarado": f"{str(pac.get('dni'))[:2]}***{str(pac.get('dni'))[-2:]}" if pac.get("dni") else "N/A",
            "dni": pac.get("dni"),
            "obra_social": t.get("obra_social") or pac.get("obra_social") or "-"
        },
        "cirugia": {
            "practica": t.get("practica_nombre"),
            "ojo": ojo_desc,
            "cirujano": t.get("cirujano_nombre"),
            "fecha": f_cx_ar,
            "fecha_iso": f_cx_raw,
            "hora": str(t.get("hora_inicio") or "")[:5],
            "quirofano": (t.get("quirofanos") or {}).get("nombre") or "Quirófano Central"
        },
        "auditoria": {
            "firmado_at_art": ts_art,
            "firmado_at_utc": ts_utc,
            "ip_origen": ip,
            "hash_sha256": doc_hash,
            "marco_normativo": "Ley Nacional 25.506 (Art. 5) • Ley 26.529 (Arts. 5-10) • CCCN Art. 288",
            "validez": "Documento Médico-Legal Válido e Inalterado"
        },
        "pdf_url": t.get("consentimiento_pdf_url") or f"/static/consentimiento_{t.get('id')}.pdf"
    }




# ====================================================================
# ENDPOINTS: PRESTADORES (INSTRUMENTADORES, ANESTESISTAS)
# ====================================================================

@app.get("/api/prestadores")
def listar_prestadores_endpoint(
    rol: Optional[str] = None,
    solo_activos: bool = False,
    roles: Optional[str] = None,
):
    try:
        roles_list = [r.strip() for r in roles.split(",") if r.strip()] if roles else None
        items = get_prestadores(rol=rol, solo_activos=solo_activos, roles=roles_list)
        return {"success": True, "prestadores": items}
    except Exception as e:
        logger.error(f"Error listando prestadores: {e}")
        raise HTTPException(status_code=500, detail=str(e))

def _verificar_conflicto_prescripcion_legacy(fk_col: str, fk_val: str) -> None:
    if not supabase or not fk_val or not is_valid_uuid(fk_val):
        return
    try:
        res_pe = (
            supabase.table("prescripciones_electronicas")
            .select("id, estado")
            .eq(fk_col, fk_val)
            .not_.in_("estado", ["borrador_pendiente", "anulada", "error_emision"])
            .limit(1)
            .execute()
        )
        if res_pe.data:
            raise HTTPException(
                status_code=409,
                detail="Ya existe una prescripción electrónica emitida para este caso/turno. Anulá y creá un reemplazo desde Prescripciones.",
            )
    except HTTPException:
        raise
    except Exception:
        pass


def _normalizar_campos_pe_prestador(payload: Dict[str, Any]) -> Dict[str, Any]:
    datos = dict(payload)
    if "usuario_perfil_id" in datos:
        raw_uid = str(datos["usuario_perfil_id"] or "").strip()
        datos["usuario_perfil_id"] = raw_uid if (raw_uid and is_valid_uuid(raw_uid)) else None
    if "geclisa_username" in datos:
        raw_user = str(datos["geclisa_username"] or "").strip()
        datos["geclisa_username"] = raw_user or None
    if "id_refeps" in datos:
        raw_refeps = str(datos["id_refeps"] or "").strip()
        datos["id_refeps"] = raw_refeps or None
    if "sexo" in datos:
        raw_sexo = str(datos["sexo"] or "").strip().upper()
        datos["sexo"] = raw_sexo if raw_sexo in ("M", "F") else None
    if "esp_id_default" in datos:
        raw_esp = datos["esp_id_default"]
        try:
            datos["esp_id_default"] = int(raw_esp) if raw_esp not in (None, "") else None
        except (TypeError, ValueError):
            raise HTTPException(status_code=422, detail="esp_id_default debe ser un número entero.")
    return datos


@app.post("/api/prestadores")
def crear_prestador_endpoint(payload: Dict[str, Any] = Body(...)):
    try:
        nuevo = crear_prestador(_normalizar_campos_pe_prestador(payload))
        return {"success": True, "prestador": nuevo}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error creando prestador: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.put("/api/prestadores/{prestador_id}")
def actualizar_prestador_endpoint(
    prestador_id: str,
    payload: Dict[str, Any] = Body(...),
    current_user: Dict[str, Any] = Depends(get_current_user),
):
    try:
        clean_payload = _normalizar_campos_pe_prestador(payload)
        actor_uid = str((current_user or {}).get("sub") or (current_user or {}).get("id") or "").strip() or None
        flag_deleg_present = "permite_emision_delegada" in clean_payload
        if flag_deleg_present and bool(clean_payload.get("permite_emision_delegada")):
            clean_payload["delegacion_habilitada_por"] = actor_uid
            clean_payload["delegacion_habilitada_at"] = datetime.now(timezone.utc).isoformat()
        act = actualizar_prestador(prestador_id, clean_payload)
        # Revocación proactiva de Camino B en Redis si se deshabilita delegación o se desactiva el prestador
        deshabilitado = (flag_deleg_present and not bool(clean_payload.get("permite_emision_delegada"))) or (
            "activo" in clean_payload and clean_payload.get("activo") is False
        )
        if deshabilitado:
            from app.services.geclisa_auth_service import geclisa_physician_session_manager
            geclisa_physician_session_manager.invalidate_delegated_physician(prestador_id)
        if flag_deleg_present and actor_uid:
            from app.services.prescripciones_service import registrar_auditoria_delegada
            registrar_auditoria_delegada(
                accion="cambio_flag_delegacion",
                operador_usuario_id=actor_uid,
                prestador_id=prestador_id,
                modo_emision="delegada_sesion_redis",
                resultado="ok",
                http_status=200,
                detalle_error=f"permite_emision_delegada={bool(clean_payload.get('permite_emision_delegada'))}",
            )
        return {"success": True, "prestador": act}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error actualizando prestador {prestador_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


class LimpiarPrestadoresPayload(BaseModel):
    dry_run: bool = True
    ids_a_deshabilitar: Optional[List[str]] = None


@app.post("/api/prestadores/limpiar-no-usados")
def limpiar_prestadores_no_usados_endpoint(
    payload: LimpiarPrestadoresPayload = Body(default_factory=LimpiarPrestadoresPayload),
    current_user: Dict[str, Any] = Depends(get_current_user),
):
    try:
        from app.db import limpiar_prestadores_no_usados
        from app.services.logger_service import log_event

        resultado = limpiar_prestadores_no_usados(
            dry_run=payload.dry_run,
            ids_a_deshabilitar=payload.ids_a_deshabilitar,
        )
        if not payload.dry_run and resultado.get("actualizados", 0) > 0:
            log_event(
                nivel="INFO",
                modulo="SISTEMA",
                accion="LIMPIEZA_PRESTADORES",
                mensaje=(
                    f"Limpieza de prestadores no utilizados: {resultado['actualizados']} "
                    f"deshabilitado(s) por {current_user.get('email', 'usuario')}."
                ),
                detalles={"ids_deshabilitados": resultado.get("ids_deshabilitados", [])},
            )
        return resultado
    except Exception as e:
        logger.error(f"Error en limpieza de prestadores no utilizados: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.delete("/api/prestadores/{prestador_id}")
def eliminar_prestador_endpoint(prestador_id: str):
    try:
        ok = eliminar_prestador(prestador_id)
        return {"success": ok}
    except Exception as e:
        logger.error(f"Error eliminando prestador {prestador_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/prestadores/{prestador_id}/firma")
async def subir_firma_prestador_endpoint(prestador_id: str, file: UploadFile = File(...)):
    """
    Sube y procesa la imagen de la firma/sello de un prestador:
    - Normaliza orientación EXIF.
    - Remueve el fondo blanco de papel convirtiéndolo en canal alfa transparente.
    - Realiza auto-crop de márgenes.
    - Guarda en backend/app/static/firmas/firma_{prestador_id}.png.
    - Actualiza firma_url en public.prestadores.
    """
    try:
        from app.db import supabase, actualizar_prestador
        from PIL import Image, ImageOps
        import io

        if not file.content_type or not file.content_type.startswith("image/"):
            raise HTTPException(status_code=400, detail="El archivo debe ser una imagen válida (PNG, JPG, JPEG, WebP).")

        file_bytes = await file.read()
        if len(file_bytes) > 10 * 1024 * 1024:
            raise HTTPException(status_code=400, detail="El archivo excede el tamaño máximo permitido (10 MB).")

        with Image.open(io.BytesIO(file_bytes)) as pil_img:
            # 1. Normalizar orientación EXIF
            img = ImageOps.exif_transpose(pil_img).convert('RGBA')

            # 2. Conversión a transparencia (eliminar fondo de papel con Pillow nativo en C)
            gray = img.convert('L')
            # Fondos claros (>215) se vuelven transparentes, trazos oscuros (<140) 100% opacos
            lut = [
                255 if lum <= 140 else 0 if lum >= 215 else int(round((215 - lum) / (215 - 140) * 255))
                for lum in range(256)
            ]
            alpha = gray.point(lut, mode='L')
            result = img.copy()
            result.putalpha(alpha)

            # 3. Auto-crop de márgenes
            bbox = result.getbbox()
            if bbox:
                result = result.crop(bbox)
                padded = Image.new('RGBA', (result.width + 20, result.height + 20), (255, 255, 255, 0))
                padded.paste(result, (10, 10))
                result = padded

            # 4. Guardar archivo local
            firmas_dir = os.path.join(PDF_DIR, "firmas")
            os.makedirs(firmas_dir, exist_ok=True)
            filename = f"firma_{prestador_id}.png"
            local_path = os.path.join(firmas_dir, filename)
            result.save(local_path, format="PNG")

            firma_rel_url = f"/static/firmas/{filename}?t={int(time.time())}"

            # 5. Opcional: Respaldo en Supabase Storage si está configurado
            try:
                out_buf = io.BytesIO()
                result.save(out_buf, format="PNG")
                png_bytes = out_buf.getvalue()
                supabase.storage.from_("branding").upload(
                    path=f"firmas/{filename}",
                    file=png_bytes,
                    file_options={"content-type": "image/png", "upsert": "true"}
                )
                pub_url = supabase.storage.from_("branding").get_public_url(f"firmas/{filename}")
                if pub_url:
                    firma_rel_url = pub_url
            except Exception as e_st:
                logger.warning(f"Aviso subiendo firma a Supabase Storage: {e_st}")

            # 6. Actualizar prestador en BD
            act = actualizar_prestador(prestador_id, {"firma_url": firma_rel_url})
            return {"success": True, "firma_url": firma_rel_url, "prestador": act}

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error procesando firma del prestador {prestador_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.delete("/api/prestadores/{prestador_id}/firma")
def eliminar_firma_prestador_endpoint(prestador_id: str):
    try:
        from app.db import actualizar_prestador
        act = actualizar_prestador(prestador_id, {"firma_url": None})
        return {"success": True, "prestador": act}
    except Exception as e:
        logger.error(f"Error eliminando firma del prestador {prestador_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/prestadores/sincronizar-geclisa")
def sincronizar_prestadores_geclisa_endpoint():
    """
    Sincroniza y actualiza los prestadores médicos desde Geclisa hacia el CRM.
    Si ya existen en CRM, actualiza geclisa_pre_id y matrícula. Si son nuevos, los registra.
    """
    try:
        from app.services.geclisa_client import geclisa_client
        from app.db import (
            get_prestadores,
            crear_prestador,
            actualizar_prestador,
            _normalizar_tokens_prestador,
        )

        geclisa_list = geclisa_client.buscar_prestadores("")
        if not geclisa_list:
            return {"success": False, "error": "No se obtuvieron prestadores desde Geclisa."}

        crm_prestadores = get_prestadores()
        por_pre_id = {p.get("geclisa_pre_id"): p for p in crm_prestadores if p.get("geclisa_pre_id")}
        por_nombre = {p.get("nombre_apellido", "").strip().lower(): p for p in crm_prestadores if p.get("nombre_apellido")}
        por_tokens = {}
        for p in crm_prestadores:
            tk = _normalizar_tokens_prestador(p.get("nombre_apellido") or "")
            if len(tk) >= 2 and tk not in por_tokens:
                por_tokens[tk] = p

        creados = 0
        actualizados = 0

        for g in geclisa_list:
            pre_id = g.get("pre_id")
            nombre = (g.get("nombre") or "").strip()
            matricula = (g.get("matricula") or "").strip()
            especialidad = g.get("especialidad") or "Médico Oftalmólogo"

            if not pre_id or not nombre:
                continue

            # Buscar si ya existe (preservando activo y rol existentes)
            tk_g = _normalizar_tokens_prestador(nombre)
            existente = (
                por_pre_id.get(pre_id)
                or por_nombre.get(nombre.lower())
                or (por_tokens.get(tk_g) if len(tk_g) >= 2 else None)
            )

            if existente:
                upd = {}
                if not existente.get("geclisa_pre_id") and pre_id not in por_pre_id:
                    upd["geclisa_pre_id"] = pre_id
                if matricula and (not existente.get("matricula") or existente.get("matricula") != matricula):
                    upd["matricula"] = matricula
                if upd:
                    actualizar_prestador(existente["id"], upd)
                    actualizados += 1
            else:
                esp_upper = especialidad.upper()
                nom_upper = nombre.upper()
                rol = "Anestesista" if "ANEST" in esp_upper else "Cirujano"
                es_ruido_admin = any(
                    kw in nom_upper or kw in esp_upper
                    for kw in ("RECEPCION", "ASESORAMIENTO", "PEDIDOS MEDICOS", "TECNICO")
                )
                payload = {
                    "nombre_apellido": nombre,
                    "matricula": matricula,
                    "rol": rol,
                    "geclisa_pre_id": pre_id,
                    "especialidad": "Médico Oftalmólogo" if "MEDICO" in esp_upper or "OFTALMO" in esp_upper else especialidad,
                    "activo": not es_ruido_admin,
                }
                crear_prestador(payload)
                creados += 1

        return {
            "success": True,
            "creados": creados,
            "actualizados": actualizados,
            "total_geclisa": len(geclisa_list),
            "mensaje": f"Sincronización completada: {creados} prestadores incorporados, {actualizados} actualizados."
        }
    except Exception as e:
        logger.error(f"Error sincronizando prestadores desde Geclisa: {e}")
        raise HTTPException(status_code=500, detail=str(e))



class EnviarConsentimientoAsesoriaPayload(BaseModel):
    ojo_objetivo: Optional[str] = "primer_ojo"

@app.get("/api/asesorias-quirurgicas/{asesoria_id}/consentimiento")
def obtener_consentimiento_asesoria(asesoria_id: str):
    if not supabase:
        return {"success": False, "ok": False, "consentimiento": None}
    try:
        from app.db import asegurar_turnos_para_consentimiento_asesoria
        info_dual = asegurar_turnos_para_consentimiento_asesoria(asesoria_id, crear_si_no_existe=False)
        if not info_dual:
            return {"success": False, "ok": False, "consentimiento": None}
        return {
            "success": True,
            "ok": True,
            **info_dual
        }
    except Exception as e:
        logger.error(f"Error al obtener consentimiento de asesoría {asesoria_id}: {e}")
        return {"success": False, "ok": False, "error": str(e)}

@app.post("/api/asesorias-quirurgicas/{asesoria_id}/enviar-consentimiento-wa")
async def enviar_consentimiento_asesoria_whatsapp(
    asesoria_id: str,
    ojo_objetivo: Optional[str] = Query(None),
    payload: Optional[EnviarConsentimientoAsesoriaPayload] = Body(None)
):
    """
    Envía el consentimiento informado por WhatsApp directamente desde el caso de asesoría quirúrgica
    usando el Enrutador Inteligente (Smart Template Router) para respetar la ventana de 24h de Meta.
    Soporta cirugías bilaterales escalonadas especificando 'ojo_objetivo' ('primer_ojo', 'segundo_ojo', 'ambos').
    Solo se permite el envío cuando el caso se encuentra formalmente en estado 'programado' (con turno de quirófano).
    """
    try:
        from app.db import supabase
        res_c = supabase.table("asesorias_quirurgicas").select("id, estado, codigo_caso").eq("id", asesoria_id).limit(1).execute()
        if not res_c.data:
            raise HTTPException(status_code=404, detail="Caso quirúrgico no encontrado.")
        caso_est = res_c.data[0].get("estado")
        if caso_est not in ("programado", "en_espera", "pre_quirofano", "en_operacion", "operado"):
            raise HTTPException(
                status_code=400,
                detail=f"El Consentimiento Informado solo puede enviarse para casos quirúrgicos con turno programado en quirófano. El caso actual se encuentra en '{caso_est}'."
            )

        from app.services.seguimiento_quirurgico_service import despachar_consentimiento_informado_inteligente
        obj = ojo_objetivo or (payload.ojo_objetivo if payload else None) or "primer_ojo"
        res = await despachar_consentimiento_informado_inteligente(
            asesoria_id=asesoria_id,
            operador_nombre="Asesoría Quirúrgica",
            ojo_objetivo=obj
        )
        return res
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error al enviar consentimiento de asesoría {asesoria_id} por WhatsApp: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# ====================================================================
# ENDPOINTS: ACCIÓN RÁPIDA CONSENTIMIENTO INFORMADO (META CLOUD API)
# ====================================================================

@app.get("/api/asesorias-quirurgicas/{asesoria_id}/datos-consentimiento-whatsapp")
def obtener_datos_consentimiento_asesoria_endpoint(asesoria_id: str, ojo: Optional[str] = Query(None)):
    """
    Recupera los datos sugeridos y el enlace de firma para el Consentimiento Informado,
    resolviendo la jerarquía de fecha y el estado de la ventana de 24h de Meta.
    Soporta filtro por ojo en cirugías bilaterales escalonadas (?ojo=OD o ?ojo=OI).
    Solo se permite la consulta si el caso se encuentra en estado 'programado' o posterior.
    """
    try:
        from app.db import supabase, get_datos_consentimiento_whatsapp
        res_c = supabase.table("asesorias_quirurgicas").select("id, estado").eq("id", asesoria_id).limit(1).execute()
        if res_c.data:
            caso_est = res_c.data[0].get("estado")
            if caso_est not in ("programado", "en_espera", "pre_quirofano", "en_operacion", "operado"):
                raise HTTPException(
                    status_code=400,
                    detail=f"El Consentimiento Informado solo está disponible para casos con turno programado en quirófano. El caso actual se encuentra en '{caso_est}'."
                )

        datos = get_datos_consentimiento_whatsapp(asesoria_id=asesoria_id, ojo=ojo)
        if not datos:
            raise HTTPException(status_code=404, detail="No se pudo resolver el caso quirúrgico para consentimiento.")
        return {"success": True, "ok": True, **datos}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error al obtener datos de consentimiento para asesoría {asesoria_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/turnos-quirofano/{turno_id}/datos-consentimiento-whatsapp")
def obtener_datos_consentimiento_turno_endpoint(turno_id: str):
    """
    Recupera los datos sugeridos y el enlace de firma para el Consentimiento Informado
    a partir del turno de quirófano, priorizando la fecha definitiva si existe asesoría.
    """
    try:
        from app.db import get_datos_consentimiento_whatsapp
        datos = get_datos_consentimiento_whatsapp(turno_id=turno_id)
        if not datos:
            raise HTTPException(status_code=404, detail="Turno de quirófano no encontrado para consentimiento.")
        return {"success": True, "ok": True, **datos}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error al obtener datos de consentimiento para turno {turno_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

class EnviarConsentimientoWhatsAppPayload(BaseModel):
    asesoria_id: Optional[str] = None
    turno_id: Optional[str] = None
    paciente_id: Optional[str] = None
    telefono: str
    modo_envio: str = "template"  # "template" | "free_text"
    template_name: Optional[str] = "consentimiento_informado_quirurgico_v1"
    language_code: Optional[str] = "es_AR"
    variables: Dict[str, Any] = {}
    texto_renderizado: Optional[str] = None
    enlace_firma: Optional[str] = None
    token: Optional[str] = None
    ojo: Optional[str] = None
    ojo_objetivo: Optional[str] = None

@app.post("/api/consentimiento-whatsapp/enviar")
async def enviar_consentimiento_whatsapp_endpoint(
    payload: EnviarConsentimientoWhatsAppPayload,
    background_tasks: BackgroundTasks = None
):
    """
    Despacha el Consentimiento Informado por WhatsApp con verificación estricta de ventana 24h:
    - Modo free_text: si la ventana está abierta, envía el texto con enlace directo.
    - Modo template con consentimiento_informado_quirurgico_v1: envía la plantilla oficial con sus 5 parámetros.
    - Modo template con apertura_conversacion: envía plantilla de apertura y encola el envío automático del link al responder.
    """
    to_phone = payload.telefono
    if not to_phone or len(to_phone.strip()) < 8:
        raise HTTPException(status_code=400, detail="El teléfono de WhatsApp es obligatorio.")

    from app.db import (
        asegurar_turno_para_consentimiento_asesoria,
        get_turno_quirofano_by_id,
        registrar_envio_consentimiento_quirurgico,
        check_patient_24h_window
    )
    from app.services.whatsapp_cloud.normalizer import normalize_to_meta_e164
    from app.services.whatsapp_cloud.client import (
        WhatsAppCloudClient,
        get_whatsapp_cloud_credentials,
        ConversationWindowClosedError
    )

    t_id = payload.turno_id
    as_id = payload.asesoria_id
    token = payload.token
    enlace = payload.enlace_firma

    from app.db import supabase, asegurar_consentimiento_asesoria
    target_ojo = payload.ojo or payload.ojo_objetivo
    if as_id:
        res_as = supabase.table("asesorias_quirurgicas").select("id, estado, fecha_definitiva_cirugia").eq("id", as_id).limit(1).execute()
        if res_as.data:
            caso_row = res_as.data[0]
            caso_est = caso_row.get("estado")
            if caso_est not in ("programado", "en_espera", "pre_quirofano", "en_operacion", "operado") and not caso_row.get("fecha_definitiva_cirugia"):
                raise HTTPException(
                    status_code=400,
                    detail=f"El Consentimiento Informado solo puede enviarse para casos con Fecha Definitiva fijada o en Quirófano. El caso actual se encuentra en '{caso_est}'."
                )

    if as_id and not t_id:
        c_obj = asegurar_consentimiento_asesoria(as_id, ojo=target_ojo)
        if c_obj:
            t_id = c_obj.get("id")
            if c_obj.get("consentimiento_token"):
                token = c_obj["consentimiento_token"]
            if c_obj.get("ojo") and not target_ojo:
                target_ojo = c_obj.get("ojo")
    elif t_id and not as_id:
        t_obj = get_turno_quirofano_by_id(t_id)
        if t_obj:
            if t_obj.get("consentimiento_token"):
                token = t_obj["consentimiento_token"]
            if t_obj.get("ojo") and not target_ojo:
                target_ojo = t_obj.get("ojo")
            if t_obj.get("asesoria_id"):
                as_id = t_obj["asesoria_id"]
                res_as = supabase.table("asesorias_quirurgicas").select("id, estado, fecha_definitiva_cirugia").eq("id", as_id).limit(1).execute()
                if res_as.data:
                    caso_row = res_as.data[0]
                    caso_est = caso_row.get("estado")
                    if caso_est not in ("programado", "en_espera", "pre_quirofano", "en_operacion", "operado") and not caso_row.get("fecha_definitiva_cirugia"):
                        raise HTTPException(
                            status_code=400,
                            detail=f"El Consentimiento Informado solo puede enviarse para casos con Fecha Definitiva fijada o en Quirófano. El caso actual se encuentra en '{caso_est}'."
                        )

    if not t_id and not as_id:
        raise HTTPException(status_code=400, detail="No se pudo asociar una asesoría ni un turno quirúrgico para el consentimiento.")

    try:
        from app.services.urgencias_service import obtener_base_crm_url
        base_app_url = obtener_base_crm_url()
    except Exception:
        base_app_url = os.getenv("NEXT_PUBLIC_APP_URL") or os.getenv("APP_URL") or "https://crm-agentico-nube.vercel.app"

    if token:
        enlace = f"{base_app_url.rstrip('/')}/consentimiento/{token}"

    normalized_to = normalize_to_meta_e164(to_phone)
    phone_id, token_waba = get_whatsapp_cloud_credentials()
    if not phone_id or not token_waba:
        raise HTTPException(status_code=500, detail="Credenciales de Meta WhatsApp Cloud API no configuradas.")

    client = WhatsAppCloudClient(phone_number_id=phone_id, access_token=token_waba)
    wamid = None
    modo_envio = payload.modo_envio or "template"
    template_name = payload.template_name or "consentimiento_informado_quirurgico_v1"
    en_espera_apertura = False

    try:
        import re
        def _sanitize(v: Any, fallback: str = "") -> str:
            s = str(v or fallback).strip()
            s = re.sub(r"[\r\n\t]+", " ", s)
            return re.sub(r"\s{2,}", " ", s).strip()

        p_nombre = _sanitize(payload.variables.get("paciente_nombre"), "Estimado/a")
        p_cirugia = _sanitize(payload.variables.get("cirugia"), "Cirugía Oftalmológica")
        p_fecha = _sanitize(payload.variables.get("fecha"), "Fecha programada")
        p_cirujano = _sanitize(payload.variables.get("cirujano_nombre"), "Médico Cirujano")
        p_enlace = str(enlace or payload.variables.get("enlace_firma") or "").strip()

        cuerpo_renderizado = payload.texto_renderizado or (
            f"Hola {p_nombre}, le escribimos de Centrovisión respecto a su cirugía de {p_cirugia} "
            f"programada para el día {p_fecha} con el/la Dr/a. {p_cirujano}.\n\n"
            f"📄 Para que pueda leerlo con tranquilidad y firmarlo digitalmente desde su celular antes de asistir a la clínica, "
            f"le compartimos su Consentimiento Informado oficial:\n{p_enlace}\n\n"
            f"Ante cualquier consulta, estamos a su disposición."
        )

        if modo_envio == "free_text":
            win = check_patient_24h_window(payload.paciente_id, to_phone)
            if not win.get("is_open", False):
                raise HTTPException(
                    status_code=400,
                    detail="La ventana de 24 horas de WhatsApp para este paciente se encuentra cerrada. Debe enviar una plantilla oficial autorizada por Meta."
                )
            res_ft = await client.send_free_text(normalized_to, cuerpo_renderizado)
            wamid = res_ft.get("wamid")
        else:
            if template_name == "apertura_conversacion":
                body_params = [{"type": "text", "text": p_nombre}]
                res_tpl = await client.send_template(
                    to_phone=normalized_to,
                    template_name=template_name,
                    language_code=payload.language_code or "es_AR",
                    components=[{"type": "body", "parameters": body_params}]
                )
                wamid = res_tpl.get("wamid")
                en_espera_apertura = True
            elif template_name in ["consentimiento_informado_quirurgico_v1", "consentimiento_informado"]:
                body_params = [
                    {"type": "text", "text": p_nombre},
                    {"type": "text", "text": p_cirugia},
                    {"type": "text", "text": p_fecha},
                    {"type": "text", "text": p_cirujano},
                    {"type": "text", "text": p_enlace}
                ]
                res_tpl = await client.send_template(
                    to_phone=normalized_to,
                    template_name=template_name,
                    language_code=payload.language_code or "es_AR",
                    components=[{"type": "body", "parameters": body_params}]
                )
                wamid = res_tpl.get("wamid")
            else:
                body_params = [{"type": "text", "text": p_nombre}]
                res_tpl = await client.send_template(
                    to_phone=normalized_to,
                    template_name=template_name,
                    language_code=payload.language_code or "es_AR",
                    components=[{"type": "body", "parameters": body_params}]
                )
                wamid = res_tpl.get("wamid")

        registrar_envio_consentimiento_quirurgico(
            turno_id=t_id,
            asesoria_id=as_id,
            paciente_id=payload.paciente_id or "",
            telefono=to_phone,
            modo_envio=modo_envio,
            enlace_firma=p_enlace,
            token=token or "",
            template_name=template_name if modo_envio == "template" else None,
            wamid=wamid,
            texto_renderizado=cuerpo_renderizado,
            en_espera_apertura=en_espera_apertura,
            ojo=target_ojo
        )

        return {
            "success": True,
            "ok": True,
            "mensaje": "Plantilla de apertura enviada con éxito. El link de consentimiento se despachará automáticamente al responder el paciente." if en_espera_apertura else "Consentimiento Informado enviado por WhatsApp exitosamente.",
            "en_espera_apertura": en_espera_apertura,
            "wamid": wamid,
            "enlace_firma": p_enlace,
            "estado": "esperando_apertura" if en_espera_apertura else "enviado_whatsapp"
        }

    except ConversationWindowClosedError:
        raise HTTPException(
            status_code=400,
            detail="La ventana de 24 horas está cerrada para este paciente. Seleccione una plantilla oficial aprobada por Meta para comunicarse."
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error al despachar consentimiento por WhatsApp: {e}")
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        await client.close()

@app.get("/api/asesorias-quirurgicas/{asesoria_id}/consentimiento-pdf")
def descargar_consentimiento_asesoria_pdf(
    asesoria_id: str, 
    modo: Optional[str] = None,
    ojo: Optional[str] = Query(None),
    turno_id: Optional[str] = Query(None)
):
    """
    Sirve el PDF oficial de consentimiento informado:
    - Soporta cirugías bilaterales escalonadas con ?ojo=OD o ?ojo=OI o ?turno_id=...
    - Si está firmado digitalmente, sirve el PDF certificado con firma, hash y QR.
    - Si no está firmado (o si modo='papel'), genera y sirve el PDF en blanco para firma manuscrita en papel.
    """
    try:
        from app.db import (
            asegurar_consentimiento_asesoria,
            get_turno_quirofano_by_id,
            generar_pdf_consentimiento_papel
        )
        turno = None
        if turno_id:
            turno = get_turno_quirofano_by_id(turno_id)
        if not turno:
            turno = asegurar_consentimiento_asesoria(asesoria_id, ojo=ojo)
        if not turno:
            raise HTTPException(status_code=404, detail="Caso quirúrgico no encontrado.")

        t_id = turno.get("id")
        pdf_id = t_id or f"{asesoria_id}_{(turno.get('ojo') or 'QX').upper()}"
        estado_c = turno.get("consentimiento_estado")

        # Si ya está firmado digitalmente y no se pide explícitamente papel en blanco
        if estado_c == "firmado_digital" and modo != "papel":
            return servir_archivo_estatico(f"consentimiento_{pdf_id}.pdf")

        # Si no está firmado o es para papel, generar PDF en blanco
        filename_papel = generar_pdf_consentimiento_papel(turno)
        return servir_archivo_estatico(filename_papel)
    except Exception as e:
        logger.error(f"Error al servir PDF de consentimiento para asesoría {asesoria_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/asesorias-quirurgicas/{asesoria_id}/registrar-firma-papel")
def registrar_firma_papel_endpoint(asesoria_id: str, payload: Dict[str, Any] = Body(...)):
    """
    Registra que el paciente firmó el consentimiento informado en formato físico/papel en la clínica.
    Soporta 'ojo_objetivo' ('primer_ojo', 'segundo_ojo', 'ambos', 'OD', 'OI').
    """
    try:
        from app.db import registrar_firma_papel_asesoria
        obs = payload.get("observaciones") or payload.get("notas") or ""
        ojo_obj = payload.get("ojo_objetivo") or payload.get("ojo")
        res = registrar_firma_papel_asesoria(asesoria_id, observaciones=obs, ojo_objetivo=ojo_obj)
        if not res.get("success"):
            raise HTTPException(status_code=400, detail=res.get("error") or "Error al registrar firma en papel.")
        return res
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error al registrar firma en papel en asesoría {asesoria_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/turnos-quirofano/{turno_id}/consentimiento-pdf")
def descargar_consentimiento_pdf_endpoint(turno_id: str):
    """
    Endpoint directo para obtener/descargar el PDF de consentimiento informado del turno,
    reconstruyéndolo on-demand de forma transparente si el contenedor fue reiniciado.
    """
    return servir_archivo_estatico(f"consentimiento_{turno_id}.pdf")

@app.get("/api/turnos-quirofano/{turno_id}/parte-quirurgico")
def obtener_o_generar_parte_quirurgico(turno_id: str):
    """
    Retorna o genera el Protocolo / Parte Quirúrgico Oficial en PDF para el turno indicado.
    """
    try:
        from app.db import supabase
        from app.services.pdf_service import generar_pdf_parte_quirurgico, PDF_DIR
        if not supabase:
            raise HTTPException(status_code=500, detail="Sin conexión a BD")
            
        t_resp = supabase.table("turnos_quirofano").select("*, pacientes(*), quirofanos(nombre, codigo)").eq("id", turno_id).limit(1).execute()
        if not t_resp.data:
            raise HTTPException(status_code=404, detail="Turno no encontrado")
            
        turno_item = t_resp.data[0]
        existing_url = turno_item.get("parte_quirurgico_pdf_url") or ""
        if existing_url.startswith("/static/"):
            existing_name = existing_url.replace("/static/", "", 1)
            if os.path.exists(os.path.join(PDF_DIR, existing_name)):
                return {
                    "success": True,
                    "pdf_url": existing_url,
                    "filename": existing_name,
                    "turno_id": turno_id
                }

        paciente_data = turno_item.get("pacientes") or {}
        
        pdf_filename = generar_pdf_parte_quirurgico(turno_item, paciente_data)
        pdf_rel_url = f"/static/{pdf_filename}"
        
        supabase.table("turnos_quirofano").update({"parte_quirurgico_pdf_url": pdf_rel_url}).eq("id", turno_id).execute()
        if turno_item.get("asesoria_id"):
            supabase.table("asesorias_quirurgicas").update({"parte_quirurgico_pdf_url": pdf_rel_url}).eq("id", turno_item["asesoria_id"]).execute()
            
        return {
            "success": True,
            "pdf_url": pdf_rel_url,
            "filename": pdf_filename,
            "turno_id": turno_id
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error generando Parte Quirúrgico para turno {turno_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/turnos-quirofano/{turno_id}/preparar-indicaciones-postqx")
def preparar_indicaciones_postqx_api(turno_id: str):
    """
    Prepara y resuelve las indicaciones postquirúrgicas personalizadas para el turno de quirófano,
    incluyendo esquema de gotas por cirujano y paciente, listas para enviar por WhatsApp.
    """
    try:
        from app.services.indicaciones_service import preparar_indicaciones_postqx_turno
        res = preparar_indicaciones_postqx_turno(turno_id)
        if not res.get("success"):
            raise HTTPException(status_code=400, detail=res.get("error", "Error preparando indicaciones"))
        return res
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error preparando indicaciones post-qx para turno {turno_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/turnos-quirofano/{turno_id}/enviar-indicaciones-postqx")
def enviar_indicaciones_postqx_api(turno_id: str, request: Request, payload: Dict[str, Any] = Body(default={})):
    """
    Emite formalmente las indicaciones postquirúrgicas oficiales mediante `prescripciones_service.emitir_directo()`
    cuando la invoca un médico habilitado. Bloquea con HTTP 403 a usuarios no médicos.
    """
    try:
        from app.auth import resolve_authenticated_physician
        from app.services import prescripciones_service as rx_svc
        try:
            physician = resolve_authenticated_physician(request)
        except HTTPException as auth_exc:
            if auth_exc.status_code == 403:
                raise HTTPException(
                    status_code=403,
                    detail="Solo médicos habilitados pueden emitir indicaciones directamente. Creá un borrador vía POST /api/prescripciones/borradores para la Bandeja de Firma Médica.",
                )
            raise

        _verificar_conflicto_prescripcion_legacy("turno_quirofano_id", turno_id)
        paciente_id = payload.get("paciente_id")
        asesoria_id = None
        if not paciente_id and supabase and is_valid_uuid(turno_id):
            t_res = supabase.table("turnos_quirofano").select("paciente_id, asesoria_id").eq("id", turno_id).limit(1).execute()
            if t_res.data:
                paciente_id = t_res.data[0].get("paciente_id")
                asesoria_id = t_res.data[0].get("asesoria_id")
        if not paciente_id:
            raise HTTPException(status_code=404, detail="No se pudo resolver el paciente del turno quirúrgico.")

        modulos = payload.get("modulos") or []
        texto_ind = payload.get("texto_indicaciones") or rx_svc.consolidar_texto_indicacion(modulos=modulos)
        if not (texto_ind and str(texto_ind).strip()):
            raise HTTPException(status_code=422, detail="Debe incluir texto o módulos de indicaciones postquirúrgicas.")

        emit_res = rx_svc.emitir_directo(
            {
                "tipo": "indicacion",
                "origen": "quirofano",
                "paciente_id": paciente_id,
                "asesoria_id": asesoria_id,
                "turno_quirofano_id": turno_id,
                "idempotency_key": payload.get("idempotency_key") or str(uuid.uuid4()),
                "titulo_documento": "INDICACIONES MÉDICAS POSTQUIRÚRGICAS",
                "diagnostico": "Postquirúrgico oftalmológico",
                "texto_indicacion": texto_ind,
                "enviar_whatsapp": True,
                "telefono_confirmado": payload.get("telefono_override"),
            },
            physician=physician,
        )
        p = emit_res.get("prescripcion") or {}
        return {
            "success": True,
            "prescripcion": p,
            "geclisa_im_id": p.get("geclisa_im_id"),
            "whatsapp_status": p.get("whatsapp_status"),
            "pdf_url": f"/api/prescripciones/{p['id']}/pdf" if p.get("id") else None,
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error al enviar indicaciones post-qx para turno {turno_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/turnos-quirofano/{turno_id}/checklist-seguridad")
def registrar_checklist_seguridad(turno_id: str, payload: Dict[str, Any] = Body(...)):
    """
    Registra las verificaciones de la Pausa Quirúrgica OMS (Sign-In / Time-Out / Sign-Out).
    """
    try:
        from app.db import guardar_checklist_seguridad_turno
        res = guardar_checklist_seguridad_turno(turno_id, payload)
        if not res.get("success"):
            raise HTTPException(status_code=400, detail=res.get("error") or "Error guardando checklist")
        return res
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error guardando checklist para turno {turno_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

class ValidarLenteGs1Payload(BaseModel):
    raw_code: str
    gtin: Optional[str] = None
    lote: Optional[str] = None
    vencimiento: Optional[str] = None
    serie: Optional[str] = None

class ConfirmarPausaOmsPayload(BaseModel):
    check_identidad: bool = True
    check_consentimiento: bool = True
    check_lio: bool = True
    check_esterilidad: bool = True
    lente_escaneado: Optional[Dict[str, Any]] = None
    justificacion_cambio_lio: Optional[str] = None
    autorizado_por_cirujano: bool = False

@app.post("/api/turnos-quirofano/{turno_id}/validar-lente-gs1")
def validar_lente_gs1_endpoint(turno_id: str, payload: ValidarLenteGs1Payload):
    """
    Efectúa la validación cruzada en tiempo real entre el código GS1 DataMatrix / QR del blíster
    y el plan quirúrgico biométrico estipulado para el paciente en el turno.
    """
    try:
        from app.services.gs1_lio_validator import parse_gs1_string, validar_lente_blister_contra_turno
        
        # 1. Obtener turno quirúrgico hidratado (respetando override_quirofano vigente)
        turno = get_turno_quirofano_by_id(turno_id)
        if not turno:
            raise HTTPException(status_code=404, detail="Turno quirúrgico no encontrado")

        # 2. Parsear código GS1
        datos_gs1 = parse_gs1_string(payload.raw_code)
        if payload.gtin:
            datos_gs1["gtin"] = payload.gtin
            digits = re.sub(r"\D", "", payload.gtin)
            datos_gs1["gtin_14"] = digits.zfill(14)
        if payload.lote:
            datos_gs1["lote"] = payload.lote
        if payload.vencimiento:
            datos_gs1["vencimiento"] = payload.vencimiento
        if payload.serie:
            datos_gs1["serie"] = payload.serie

        # 3. Validar contra el plan
        res_validacion = validar_lente_blister_contra_turno(turno, datos_gs1)
        return res_validacion
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error al validar lente GS1 para turno {turno_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/turnos-quirofano/{turno_id}/confirmar-pausa-oms")
def confirmar_pausa_oms_endpoint(turno_id: str, payload: ConfirmarPausaOmsPayload):
    """
    Confirma la Pausa Quirúrgica OMS (Time-Out pre-incisión), persiste la trazabilidad del LIO
    (lote, serie, caducidad, GTIN y justificación si hubo cambio justificado de cirujano),
    y pasa el turno a estado 'en_operacion'.
    """
    try:
        from datetime import datetime, timezone
        ahora_iso = datetime.now(timezone.utc).isoformat()

        # 1. Obtener turno actual hidratado (incluye metadatos de override_quirofano si existen)
        turno_actual = get_turno_quirofano_by_id(turno_id)
        if not turno_actual:
            raise HTTPException(status_code=404, detail="Turno quirúrgico no encontrado")
        if turno_actual.get("estado") == "operado":
            raise HTTPException(
                status_code=409,
                detail="No se puede iniciar cirugía sobre un turno ya marcado como operado. Debe revertirlo primero."
            )

        # 2. Preparar payload de actualización
        update_data: Dict[str, Any] = {
            "estado": "en_operacion",
            "updated_at": ahora_iso
        }
        if not turno_actual.get("inicio_cirugia_at"):
            update_data["inicio_cirugia_at"] = ahora_iso
        if not turno_actual.get("llegada_at"):
            update_data["llegada_at"] = ahora_iso
        if not turno_actual.get("ingreso_pre_quirofano_at"):
            update_data["ingreso_pre_quirofano_at"] = ahora_iso

        # 3. Actualizar datos del LIO físico
        if payload.lente_escaneado:
            lente_esc = payload.lente_escaneado
            lote_cand = lente_esc.get("lote")
            if lote_cand and lote_cand not in ("N/D", "COTEJO-VISUAL", "VERIF-VISUAL", "S/D"):
                update_data["lente_lote"] = lote_cand
            elif not turno_actual.get("lente_lote") and lote_cand and lote_cand != "N/D":
                update_data["lente_lote"] = lote_cand

            serie_cand = lente_esc.get("serie")
            if serie_cand and serie_cand not in ("N/D", "S/D"):
                update_data["lente_serie"] = serie_cand
            elif not turno_actual.get("lente_serie") and serie_cand and serie_cand != "N/D":
                update_data["lente_serie"] = serie_cand

            if lente_esc.get("vencimiento") and "Conforme" not in str(lente_esc.get("vencimiento")):
                update_data["lente_vencimiento"] = lente_esc.get("vencimiento")

            # Opción A: Si el cirujano autorizó un cambio médico justificado del lente
            if payload.justificacion_cambio_lio:
                if lente_esc.get("modelo"):
                    update_data["lente_tipo"] = lente_esc.get("modelo")
                if lente_esc.get("dioptria") is not None:
                    update_data["lente_dioptria"] = f"{float(lente_esc['dioptria']):+.2f}"
                if lente_esc.get("es_torico") is not None:
                    update_data["es_torico"] = bool(lente_esc.get("es_torico"))
                if lente_esc.get("torico_valor"):
                    val_tor = str(lente_esc.get("torico_valor")).upper().replace("T", "")
                    if val_tor.isdigit():
                        update_data["lente_torico_valor"] = int(val_tor)

        # 4. Actualizar checklist de seguridad quirúrgica
        prev_check = turno_actual.get("checklist_seguridad_quirurgica") or {}
        new_check = {
            **prev_check,
            "pausa_oms_verificada": True,
            "verificado_at": ahora_iso,
            "checks": {
                "identidad_lateralidad": payload.check_identidad,
                "consentimiento": payload.check_consentimiento,
                "lio_conforme": payload.check_lio,
                "esterilidad_anestesia": payload.check_esterilidad
            },
            "trazabilidad_lio": {
                "escaneado": payload.lente_escaneado,
                "justificacion_cambio": payload.justificacion_cambio_lio,
                "autorizado_por_cirujano": payload.autorizado_por_cirujano,
                **(
                    {"override_quirofano_vigente": turno_actual.get("override_quirofano")}
                    if isinstance(turno_actual.get("override_quirofano"), dict) and turno_actual.get("override_quirofano", {}).get("activo")
                    else {}
                ),
            }
        }
        update_data["checklist_seguridad_quirurgica"] = new_check

        # 5. Guardar en BD
        upd_res = supabase.table("turnos_quirofano").update(update_data).eq("id", turno_id).execute()
        turno_actualizado = upd_res.data[0] if upd_res.data else {**turno_actual, **update_data}

        # 6. Sincronizar estado en asesoria si existe
        asesoria_id = turno_actual.get("asesoria_id")
        if asesoria_id:
            try:
                supabase.table("asesorias_quirurgicas").update({
                    "estado_cirugia": "en_operacion",
                    "updated_at": ahora_iso
                }).eq("id", asesoria_id).execute()
            except Exception as e_ase:
                logger.warning(f"Aviso actualizando asesoria {asesoria_id}: {e_ase}")

        return {
            "success": True,
            "turno": turno_actualizado,
            "mensaje": "Pausa Quirúrgica OMS verificada. Cirugía iniciada con trazabilidad completa."
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error al confirmar Pausa OMS para turno {turno_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/turnos-quirofano/{turno_id}/subir-consentimiento-geclisa")
def subir_consentimiento_geclisa_endpoint(turno_id: str, payload: Optional[Dict[str, Any]] = None):
    """
    Sube el Consentimiento Informado firmado digitalmente a la Historia Clínica de Geclisa.
    """
    try:
        usuario_crm = (payload or {}).get("usuario_crm") if isinstance(payload, dict) else None
        res = subir_consentimiento_turno_a_geclisa(turno_id, usuario_crm=usuario_crm)
        if not res.get("success"):
            raise HTTPException(status_code=400, detail=res.get("error") or "Error al subir consentimiento a Geclisa.")
        return res
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error subiendo consentimiento a Geclisa para turno {turno_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/turnos-quirofano/{turno_id}/subir-parte-quirurgico-geclisa")
def subir_parte_quirurgico_geclisa_endpoint(turno_id: str, payload: Optional[Dict[str, Any]] = None):
    """
    Sube el Protocolo / Parte Quirúrgico Oficial a la Historia Clínica de Geclisa.
    """
    try:
        usuario_crm = (payload or {}).get("usuario_crm") if isinstance(payload, dict) else None
        res = subir_parte_quirurgico_turno_a_geclisa(turno_id, usuario_crm=usuario_crm)
        if not res.get("success"):
            raise HTTPException(status_code=400, detail=res.get("error") or "Error al subir protocolo quirúrgico a Geclisa.")
        return res
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error subiendo protocolo quirúrgico a Geclisa para turno {turno_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.delete("/api/turnos-quirofano/{turno_id}/desvincular-documento-geclisa/{tipo_doc}")
def desvincular_documento_geclisa_endpoint(turno_id: str, tipo_doc: str):
    """
    Elimina el documento en Geclisa y limpia el estado de sincronización.
    """
    if tipo_doc not in ["consentimiento", "parte_quirurgico"]:
        raise HTTPException(status_code=400, detail="tipo_doc debe ser 'consentimiento' o 'parte_quirurgico'.")
    try:
        res = desvincular_documento_geclisa_turno(turno_id, tipo_doc)
        if not res.get("success"):
            raise HTTPException(status_code=400, detail=res.get("error") or "Error al desvincular documento de Geclisa.")
        return res
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error desvinculando documento {tipo_doc} de turno {turno_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/geclisa/pacientes/{paciente_id}/archivos")
def listar_archivos_paciente_geclisa(paciente_id: str):
    """
    Lista todos los documentos y archivos adjuntos en la Historia Clínica de Geclisa para el paciente.
    Soporta paciente_id como UUID del CRM, DNI o Ficha ID directamente.
    """
    try:
        from app.services.geclisa_client import geclisa_client
        ficha_id = None
        paciente_nombre = ""
        paciente_crm_id = None
        dni = None

        # 1. Intentar buscar en Supabase (por UUID, DNI o ficha_id)
        if supabase:
            try:
                res_paciente = None
                # Búsqueda por UUID solo si tiene formato UUID válido
                if len(str(paciente_id)) == 36 and '-' in str(paciente_id):
                    res_paciente = supabase.table("pacientes").select("id, nombre, dni, geclisa_ficha_id").eq("id", paciente_id).execute()

                if not res_paciente or not res_paciente.data:
                    # Búsqueda por geclisa_ficha_id si es numérico
                    if str(paciente_id).isdigit():
                        res_paciente = supabase.table("pacientes").select("id, nombre, dni, geclisa_ficha_id").eq("geclisa_ficha_id", int(paciente_id)).execute()

                if not res_paciente or not res_paciente.data:
                    # Búsqueda por DNI
                    res_paciente = supabase.table("pacientes").select("id, nombre, dni, geclisa_ficha_id").ilike("dni", f"%{paciente_id}%").execute()

                if res_paciente and res_paciente.data and len(res_paciente.data) > 0:
                    pac = res_paciente.data[0]
                    paciente_crm_id = pac.get("id")
                    ficha_id = pac.get("geclisa_ficha_id")
                    dni = pac.get("dni")
                    paciente_nombre = pac.get("nombre") or ""
            except Exception as db_err:
                logger.warning(f"Aviso al consultar paciente en Supabase para archivos: {db_err}")

        # 2. Si no se resolvió ficha_id pero tenemos DNI o entrada numérica
        if not ficha_id:
            if str(paciente_id).isdigit():
                if len(str(paciente_id)) < 7:
                    ficha_id = int(paciente_id)
                else:
                    dni = str(paciente_id)

        if not ficha_id and dni:
            res_d = geclisa_client.buscar_paciente_por_dni(str(dni))
            if res_d.get("encontrado") and res_d.get("ficha_id"):
                ficha_id = int(res_d["ficha_id"])
                if paciente_crm_id and supabase:
                    try:
                        supabase.table("pacientes").update({"geclisa_ficha_id": ficha_id}).eq("id", paciente_crm_id).execute()
                    except Exception as upd_err:
                        logger.warning(f"No se pudo guardar geclisa_ficha_id: {upd_err}")

        if not ficha_id:
            return {"success": False, "encontrado": False, "mensaje": "El paciente no tiene Ficha registrada en Geclisa.", "archivos": []}
            
        archivos_raw = geclisa_client.listar_archivos_historia_clinica(ficha_id)
        archivos_norm = []
        for arc in archivos_raw:
            as_id = arc.get("asId") or arc.get("id")
            if not as_id:
                continue
            ext = (arc.get("extension") or "pdf").lower().replace(".", "")
            titulo = arc.get("titulo") or f"Documento #{as_id}"
            archivos_norm.append({
                "id": arc.get("id") or as_id,
                "as_id": as_id,
                "asId": as_id,
                "titulo": titulo,
                "fecha": arc.get("fecha") or "",
                "hora": arc.get("hora") or "",
                "prestador": arc.get("preNombre") or arc.get("prestador") or "",
                "preNombre": arc.get("preNombre") or "",
                "clase": arc.get("acNombre") or arc.get("clase") or "Clínicos",
                "acNombre": arc.get("acNombre") or "Clínicos",
                "observaciones": arc.get("observaciones") or "",
                "formato": ext,
                "extension": ext,
                "url": f"/api/geclisa/archivos/{as_id}/ver",
                "download_url": f"/api/geclisa/archivos/{as_id}/descargar"
            })
            
        return {
            "success": True,
            "encontrado": True,
            "ficha_id": ficha_id,
            "paciente_nombre": paciente_nombre,
            "archivos": archivos_norm,
            "total_archivos": len(archivos_norm)
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error al listar archivos de Geclisa para paciente {paciente_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/geclisa/archivos/{as_id}/ver")
def ver_archivo_geclisa_endpoint(as_id: int):
    """
    Transmite el contenido binario del archivo de Geclisa para visualización directa en navegadores / iframe.
    """
    try:
        from app.services.geclisa_client import geclisa_client
        file_bytes, content_type, filename = geclisa_client.descargar_archivo_historia_clinica(as_id)
        if not file_bytes:
            raise HTTPException(status_code=404, detail=f"No se pudo obtener el archivo #{as_id} desde Geclisa.")
        return Response(
            content=file_bytes,
            media_type=content_type,
            headers={
                "Content-Disposition": f"inline; filename=\"{filename}\"",
                "Cache-Control": "public, max-age=3600"
            }
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error al visualizar archivo #{as_id} de Geclisa: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/geclisa/archivos/{as_id}/descargar")
def descargar_archivo_geclisa_endpoint(as_id: int, nombre: Optional[str] = None):
    """
    Transmite el archivo de Geclisa forzando la descarga con un nombre de archivo legible.
    """
    try:
        from app.services.geclisa_client import geclisa_client
        import re
        file_bytes, content_type, filename = geclisa_client.descargar_archivo_historia_clinica(as_id)
        if not file_bytes:
            raise HTTPException(status_code=404, detail=f"No se pudo descargar el archivo #{as_id} desde Geclisa.")
            
        download_name = filename
        if nombre:
            ext = filename.split(".")[-1] if "." in filename else "pdf"
            clean_name = re.sub(r'[^a-zA-Z0-9_\-\.]', '_', nombre).strip('_')
            if clean_name:
                if not clean_name.lower().endswith(f".{ext.lower()}"):
                    clean_name += f".{ext}"
                download_name = clean_name
                
        return Response(
            content=file_bytes,
            media_type=content_type,
            headers={
                "Content-Disposition": f"attachment; filename=\"{download_name}\"",
                "Cache-Control": "public, max-age=3600"
            }
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error al descargar archivo #{as_id} de Geclisa: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.delete("/api/geclisa/archivos/{as_id}")
def eliminar_archivo_geclisa_endpoint(as_id: int):
    """
    Elimina un archivo adjunto del repositorio de Geclisa por su ID de archivo (asId / hcaId).
    """
    try:
        from app.services.geclisa_client import geclisa_client
        res = geclisa_client.eliminar_archivo_historia_clinica(as_id, as_id)
        if not res.get("success"):
            raise HTTPException(status_code=400, detail=res.get("mensaje") or "Error al eliminar archivo de Geclisa.")
        return res
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error eliminando archivo #{as_id} de Geclisa: {e}")
        raise HTTPException(status_code=500, detail=str(e))

# ====================================================================
# ENDPOINTS: INTEGRACIÓN GECLISA ELEMENTOS & LENTES INTRAOCULARES
# ====================================================================

@app.get("/api/geclisa/elementos/buscar")
def buscar_elementos_geclisa_endpoint(q: str = Query(..., min_length=1, description="Término de búsqueda o código GTIN")):
    """
    Busca elementos en Geclisa por nombre, código comercial o GTIN vía /api/Elementos/autocomplete.
    """
    try:
        from app.services.geclisa_client import geclisa_client
        elementos = geclisa_client.buscar_elementos(q)
        return {"success": True, "elementos": elementos, "total": len(elementos)}
    except Exception as e:
        logger.error(f"Error al buscar elementos en Geclisa con query '{q}': {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/geclisa/elementos/{ele_id}/stock-lotes")
def obtener_stock_lotes_geclisa_endpoint(ele_id: int, forzar_refresco: bool = False):
    """
    Retorna el stock consolidado de Quirófano (dep 1), Consignación (dep 3) y Farmacia (dep 4) con sus lotes físicos.
    """
    try:
        from app.services.geclisa_client import geclisa_client
        resumen = geclisa_client.obtener_resumen_stock_lotes(ele_id, forzar_refresco=forzar_refresco)
        return {"success": True, "resumen": resumen}
    except Exception as e:
        logger.error(f"Error al obtener stock y lotes para eleId {ele_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/modelos-lio")
def listar_modelos_lio_endpoint(solo_activos: bool = False):
    try:
        items = get_modelos_lio(solo_activos=solo_activos)
        return {"success": True, "modelos": items}
    except Exception as e:
        logger.error(f"Error listando modelos de LIO: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/modelos-lio/normalizar-familias")
def normalizar_familias_lio_endpoint():
    """
    Ejecuta la consolidación idempotente de familias duplicadas en `modelos_lio` por código canónico
    (ej. 'Alcon SA60AT' -> 'Natural SA60AT'), vincula registros huérfanos de `catalogo_maestro_gtin`
    y repara el flag `admite_toricos`.
    """
    try:
        resumen = normalizar_familias_modelos_lio()
        return {"success": True, **resumen}
    except Exception as e:
        logger.error(f"Error normalizando familias LIO: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/modelos-lio/{modelo_id}")
def obtener_modelo_lio_endpoint(modelo_id: str):
    try:
        modelo = get_modelo_lio_por_id(modelo_id)
        if not modelo:
            raise HTTPException(status_code=404, detail="Modelo de LIO no encontrado.")
        items = get_modelos_lio_items(modelo_id)
        modelo["items"] = items
        return {"success": True, "modelo": modelo}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error obteniendo modelo de LIO {modelo_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/modelos-lio")
def crear_modelo_lio_endpoint(payload: Dict[str, Any] = Body(...)):
    try:
        nuevo = crear_modelo_lio(payload)
        return {"success": True, "modelo": nuevo}
    except Exception as e:
        logger.error(f"Error creando modelo de LIO: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.put("/api/modelos-lio/{modelo_id}")
def actualizar_modelo_lio_endpoint(modelo_id: str, payload: Dict[str, Any] = Body(...)):
    try:
        act = actualizar_modelo_lio(modelo_id, payload)
        return {"success": True, "modelo": act}
    except CrmConflictError as ce:
        raise HTTPException(status_code=409, detail=str(ce))
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception as e:
        logger.error(f"Error actualizando modelo de LIO {modelo_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.delete("/api/modelos-lio/{modelo_id}")
def eliminar_modelo_lio_endpoint(modelo_id: str):
    try:
        ok = eliminar_modelo_lio(modelo_id)
        return {"success": ok}
    except CrmConflictError as ce:
        raise HTTPException(status_code=409, detail=str(ce))
    except Exception as e:
        logger.error(f"Error eliminando modelo de LIO {modelo_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/modelos-lio/{modelo_id}/elementos-geclisa")
def listar_elementos_geclisa_modelo_endpoint(modelo_id: str):
    try:
        elementos = get_elementos_geclisa_modelo(modelo_id)
        return {"success": True, "elementos": elementos}
    except Exception as e:
        logger.error(f"Error listando elementos Geclisa para {modelo_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/modelos-lio/{modelo_id}/elementos-geclisa")
def upsert_elemento_geclisa_modelo_endpoint(modelo_id: str, payload: Dict[str, Any] = Body(...)):
    try:
        elem = upsert_elemento_geclisa_modelo(modelo_id, payload)
        return {"success": True, "elemento": elem}
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception as e:
        logger.error(f"Error guardando elemento Geclisa para {modelo_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.delete("/api/modelos-lio/{modelo_id}/elementos-geclisa/{ambito}")
def eliminar_elemento_geclisa_modelo_endpoint(modelo_id: str, ambito: str):
    try:
        ok = eliminar_elemento_geclisa_modelo(modelo_id, ambito)
        return {"success": ok}
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception as e:
        logger.error(f"Error eliminando elemento Geclisa ({modelo_id}, {ambito}): {e}")
        raise HTTPException(status_code=500, detail=str(e))

# --- ÍTEMS / SKUS (MAPEADOS POR GTIN / DIOPTRÍA) ---

@app.get("/api/modelos-lio/{modelo_id}/items")
def listar_items_modelo_lio_endpoint(modelo_id: str):
    try:
        items = get_modelos_lio_items(modelo_id)
        return {"success": True, "items": items, "total": len(items)}
    except Exception as e:
        logger.error(f"Error listando items para modelo LIO {modelo_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/modelos-lio/{modelo_id}/items")
def crear_item_modelo_lio_endpoint(modelo_id: str, payload: Dict[str, Any] = Body(...)):
    try:
        payload["modelo_lio_id"] = modelo_id
        nuevo_item = crear_modelo_lio_item(payload)
        return {"success": True, "item": nuevo_item}
    except Exception as e:
        logger.error(f"Error creando item para modelo LIO {modelo_id}: {e}")
        raise HTTPException(status_code=400, detail=f"No se pudo guardar la graduación (verifique que no esté duplicada): {str(e)}")

@app.delete("/api/modelos-lio/items/{item_id}")
def eliminar_item_modelo_lio_endpoint(item_id: str):
    try:
        ok = eliminar_modelo_lio_item(item_id)
        return {"success": ok}
    except Exception as e:
        logger.error(f"Error eliminando item LIO {item_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/modelos-lio-items")
def listar_todos_items_lio_endpoint(modelo_lio_id: Optional[str] = Query(None), q: Optional[str] = Query(None)):
    try:
        items = get_all_modelos_lio_items(modelo_lio_id, q)
        return {"success": True, "items": items, "total": len(items)}
    except Exception as e:
        logger.error(f"Error listando todos los items LIO: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/modelos-lio/validar-gtin")
def validar_gtin_endpoint(gtin: str = Query(...), exclude_id: Optional[str] = Query(None)):
    try:
        res = validar_gtin_unico(gtin, exclude_id)
        return {"success": True, **res}
    except Exception as e:
        logger.error(f"Error validando GTIN {gtin}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/modelos-lio/sincronizar-masivo-alcon")
def sincronizar_masivo_alcon_endpoint():
    """
    Escanea los elementos de Geclisa para la marca Alcon, los cruza contra el catálogo maestro
    de 3.895 GTINs, y crea/actualiza automáticamente las familias y graduaciones en el CRM.
    """
    try:
        # 1. Búsqueda exhaustiva en Geclisa para encontrar todos los elementos Alcon
        terminos_busqueda = [
            "CLAREON", "PANOPTIX", "VIVITY", "SN60WF", "ACRYSOF", "AU00T0",
            "TFNT", "CNA0", "SY60WF", "MA60AC", "MN60", "SND1", "SV25", "DFT",
            "0038065", "38065", "CNW", "CNA", "ALCON", "ACRY"
        ]
        elementos_dict = {}
        for term in terminos_busqueda:
            try:
                res = geclisa_client.buscar_elementos(term, limite=100)
                for el in res:
                    if el.get("eleId"):
                        elementos_dict[el["eleId"]] = el
            except Exception as ex_t:
                logger.warning(f"Falla al buscar término '{term}' en Geclisa: {ex_t}")

        elementos_geclisa = list(elementos_dict.values())
        logger.info(f"[SINCRONIZACION_ALCON] {len(elementos_geclisa)} elementos únicos obtenidos de Geclisa.")

        # 2. Cruzar contra catálogo Alcon GTIN
        coincidencias = alcon_catalog_service.cruzar_elementos_geclisa(elementos_geclisa)
        logger.info(f"[SINCRONIZACION_ALCON] {len(coincidencias)} coincidencias exactas con el catálogo de 3.895 GTINs.")

        # 3. Sincronizar en DB y consolidar familias canónicas
        resultado = sincronizar_lentes_masivos(coincidencias)
        norm_res = normalizar_familias_modelos_lio()

        return {
            "success": True,
            "total_geclisa_analizados": len(elementos_geclisa),
            "total_coincidencias_gtin": len(coincidencias),
            "resultado": resultado,
            "normalizacion_familias": norm_res,
        }
    except Exception as e:
        logger.error(f"Error en sincronización masiva Alcon: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/alcon/catalogo-completo")
def obtener_catalogo_alcon_completo():
    """
    Retorna la lista completa de los 3.895 SKUs de Alcon con GTIN, Nombres y Dioptrías.
    """
    try:
        items = alcon_catalog_service.get_catalogo_completo()
        return {
            "success": True,
            "total": len(items),
            "items": items
        }
    except Exception as e:
        logger.error(f"Error al obtener catálogo Alcon: {e}")
        raise HTTPException(status_code=500, detail=str(e))

# ====================================================================
# ENDPOINTS: CATÁLOGO MAESTRO UNIFICADO DE GTINs, LENTES E INSUMOS (ABM)
# ====================================================================

class ItemCatalogoMaestroPayload(BaseModel):
    gtin_14: str
    gtin_12: Optional[str] = None
    marca: str = "Alcon"
    nombre_producto: str
    internacional: Optional[str] = None
    categoria: str = "LIO"
    familia_nombre: Optional[str] = None
    modelo_lio_id: Optional[str] = None
    tipo_optica: Optional[str] = "Monofocal Asférico"
    dioptria: Optional[float] = None
    es_torico: bool = False
    torico_valor: Optional[str] = None
    constante_a: Optional[float] = 118.9
    acd_estimado: Optional[float] = 5.0
    geclisa_ele_id: Optional[int] = None
    geclisa_ele_cod: Optional[str] = None
    activo: bool = True
    origen: str = "MANUAL"
    observaciones: Optional[str] = None

class ActualizarItemCatalogoMaestroPayload(BaseModel):
    gtin_14: Optional[str] = None
    gtin_12: Optional[str] = None
    marca: Optional[str] = None
    nombre_producto: Optional[str] = None
    internacional: Optional[str] = None
    categoria: Optional[str] = None
    familia_nombre: Optional[str] = None
    modelo_lio_id: Optional[str] = None
    tipo_optica: Optional[str] = None
    dioptria: Optional[float] = None
    es_torico: Optional[bool] = None
    torico_valor: Optional[str] = None
    constante_a: Optional[float] = None
    acd_estimado: Optional[float] = None
    geclisa_ele_id: Optional[int] = None
    geclisa_ele_cod: Optional[str] = None
    activo: Optional[bool] = None
    observaciones: Optional[str] = None

class GeclisaPreviewPayload(BaseModel):
    te_id: int
    search: Optional[str] = None
    page: int = 1
    page_size: int = 50

class GeclisaImportarItemPayload(BaseModel):
    ele_id: int
    ele_cod: Optional[str] = None
    ele_nombre: Optional[str] = None
    marca: Optional[str] = None
    familia_nombre: Optional[str] = None
    modelo_lio_id: Optional[str] = None
    tipo_optica: Optional[str] = None
    dioptria: Optional[float] = None
    es_torico: Optional[bool] = None
    torico_valor: Optional[str] = None
    constante_a: Optional[float] = None

class GeclisaImportarPayload(BaseModel):
    te_id: int
    items: List[GeclisaImportarItemPayload]

class ResolverRevisionCatalogoPayload(BaseModel):
    accion: str
    gtin_14: Optional[str] = None
    nota: Optional[str] = None

@app.get("/api/geclisa/elementos/tipos")
def listar_tipos_elementos_geclisa_endpoint(
    solo_vigentes: bool = True,
    _user: Dict[str, Any] = Depends(require_any_module_permission([("ajustes", "ver"), ("ajustes", "editar")])),
):
    try:
        from app.services.geclisa_client import geclisa_client
        tipos = geclisa_client.listar_tipos_elementos(solo_vigentes=solo_vigentes)
        return {"success": True, "tipos": tipos}
    except Exception as e:
        logger.error(f"Error al listar tipos de elementos de Geclisa: {e}")
        raise HTTPException(status_code=503, detail=str(e))

@app.post("/api/catalogo-maestro/geclisa-preview")
def preview_importacion_geclisa_endpoint(
    payload: GeclisaPreviewPayload,
    _user: Dict[str, Any] = Depends(require_any_module_permission([("ajustes", "ver"), ("ajustes", "editar")])),
):
    try:
        from app.services.geclisa_client import geclisa_client
        elementos = geclisa_client.buscar_elementos_por_tipo(payload.te_id, search="")
        preview = previsualizar_importacion_geclisa_catalogo_maestro(
            te_id=payload.te_id,
            elementos_geclisa=elementos,
            search=payload.search,
            page=payload.page,
            page_size=payload.page_size,
        )
        return {"success": True, **preview}
    except Exception as e:
        logger.error(f"Error en preview Geclisa te_id={payload.te_id}: {e}")
        raise HTTPException(status_code=503, detail=str(e))

@app.post("/api/catalogo-maestro/geclisa-importar")
def importar_geclisa_catalogo_endpoint(
    payload: GeclisaImportarPayload,
    current_user: Dict[str, Any] = Depends(require_any_module_permission([("ajustes", "editar")])),
):
    try:
        usuario = current_user.get("email") or current_user.get("id") or "sistema"
        resumen = importar_items_geclisa_catalogo_maestro(
            te_id=payload.te_id,
            items=[it.dict() for it in payload.items],
            usuario=str(usuario),
        )
        return {"success": True, **resumen}
    except Exception as e:
        logger.error(f"Error importando items Geclisa te_id={payload.te_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/catalogo-maestro/{item_id}/resolver-revision")
def resolver_revision_catalogo_endpoint(
    item_id: str,
    payload: ResolverRevisionCatalogoPayload,
    current_user: Dict[str, Any] = Depends(require_any_module_permission([("ajustes", "editar")])),
):
    try:
        usuario = current_user.get("email") or current_user.get("id") or "sistema"
        nuevo = resolver_revision_catalogo_maestro(
            item_id=item_id,
            accion=payload.accion,
            gtin_14=payload.gtin_14,
            nota=payload.nota,
            usuario=str(usuario),
        )
        return {"success": True, "item": nuevo}
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except FileExistsError as e:
        raise HTTPException(status_code=409, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    except Exception as e:
        logger.error(f"Error resolviendo revision de item #{item_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/catalogo-maestro")
def listar_catalogo_maestro_endpoint(
    busqueda: Optional[str] = None,
    marca: Optional[str] = "ALL",
    categoria: Optional[str] = "ALL",
    estado_validacion: Optional[str] = "ALL",
    geclisa_te_id: Optional[int] = None,
    solo_activos: bool = True,
    limit: int = 50,
    offset: int = 0,
    _user: Dict[str, Any] = Depends(require_any_module_permission([("ajustes", "ver"), ("ajustes", "editar")])),
):
    try:
        data = get_catalogo_maestro(
            busqueda=busqueda,
            marca=marca,
            categoria=categoria,
            estado_validacion=estado_validacion,
            geclisa_te_id=geclisa_te_id,
            solo_activos=solo_activos,
            limit=limit,
            offset=offset
        )
        return {"success": True, "total": data["total"], "items": data["items"]}
    except Exception as e:
        logger.error(f"Error al listar catalogo maestro: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/catalogo-maestro")
def crear_item_catalogo_maestro_endpoint(
    payload: ItemCatalogoMaestroPayload,
    _user: Dict[str, Any] = Depends(require_any_module_permission([("ajustes", "editar")])),
):
    try:
        nuevo = crear_item_catalogo_maestro(payload.dict())
        return {"success": True, "item": nuevo}
    except Exception as e:
        logger.error(f"Error al crear item en catalogo maestro: {e}")
        raise HTTPException(status_code=400, detail=str(e))

@app.put("/api/catalogo-maestro/{item_id}")
def actualizar_item_catalogo_maestro_endpoint(
    item_id: str,
    payload: ActualizarItemCatalogoMaestroPayload,
    _user: Dict[str, Any] = Depends(require_any_module_permission([("ajustes", "editar")])),
):
    try:
        datos = {k: v for k, v in payload.dict().items() if v is not None}
        act = actualizar_item_catalogo_maestro(item_id, datos)
        return {"success": True, "item": act}
    except Exception as e:
        logger.error(f"Error al actualizar item #{item_id} en catalogo maestro: {e}")
        raise HTTPException(status_code=400, detail=str(e))

@app.delete("/api/catalogo-maestro/{item_id}")
def eliminar_item_catalogo_maestro_endpoint(
    item_id: str,
    fisico: bool = False,
    _user: Dict[str, Any] = Depends(require_any_module_permission([("ajustes", "editar")])),
):
    try:
        ok = eliminar_item_catalogo_maestro(item_id, fisico=fisico)
        return {"success": ok}
    except Exception as e:
        logger.error(f"Error al eliminar item #{item_id} de catalogo maestro: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/catalogo-maestro/sincronizar-geclisa")
def sincronizar_catalogo_maestro_con_geclisa_endpoint():
    """
    Cruza los registros del catálogo maestro contra Geclisa por GTIN o código comercial y asocia los eleId (Modo Estricto B).
    Utiliza barrido concurrente multi-hilo para alto rendimiento.
    """
    try:
        from app.services.geclisa_client import geclisa_client
        from concurrent.futures import ThreadPoolExecutor
        
        # 1. Barrido exhaustivo multi-prefijo en Geclisa (38 términos)
        terminos_busqueda = [
            "0038065", "38065", "CLAREON", "PANOPTIX", "VIVITY", "SN60WF", "ACRYSOF", "AU00T0",
            "TFNT", "CNA0", "SY60WF", "MA60AC", "MN60", "SND1", "SV25", "DFT", "PXY", "CNW", "CNA",
            "ALCON", "TECNIS", "ICB", "ZCB", "DCB", "ZEISS", "LISA", "RAYNER", "EMV", "600U",
            "HOYA", "BAUSCH", "ANILLO", "VISCO", "PROVISC", "DUOVISC", "HEALON", "DISCOVISC", "GAS"
        ]

        elementos_dict = {}

        def _buscar_term(term):
            try:
                return geclisa_client.buscar_elementos(term, limite=200)
            except Exception as e_t:
                logger.warning(f"Error buscando término '{term}' en Geclisa: {e_t}")
                return []

        # Búsqueda concurrente con ThreadPoolExecutor (reduce de 20s a ~2.5s)
        with ThreadPoolExecutor(max_workers=8) as executor:
            resultados = executor.map(_buscar_term, terminos_busqueda)
            for res in resultados:
                for el in res:
                    if el.get("eleId"):
                        elementos_dict[el["eleId"]] = el

        elementos_geclisa = list(elementos_dict.values())
        if not elementos_geclisa:
            return {"success": True, "total_sincronizados": 0, "mensaje": "No se encontraron elementos en Geclisa."}

        # 2. Indexar elementos de Geclisa por GTIN a 14 y 12 dígitos
        ele_map_gtin = {}
        for el in elementos_geclisa:
            g = str(el.get("eleCod") or "").strip()
            if g:
                ele_map_gtin[g.zfill(14)] = el
                ele_map_gtin[g.lstrip("0")] = el

        # 2.5 Normalizar familias canónicas antes de cruzar (consolida 'Alcon SA60AT' -> 'Natural SA60AT')
        norm_pre = normalizar_familias_modelos_lio()

        # 3. Traer todos los ítems de catalogo_maestro_gtin (con paginación interna)
        todos_items = []
        offset = 0
        while True:
            cat_res = supabase.table("catalogo_maestro_gtin").select("id, gtin_14, gtin_12, modelo_lio_id, familia_nombre, dioptria, es_torico, torico_valor, nombre_producto, internacional, geclisa_ele_id, geclisa_ele_cod").range(offset, offset + 999).execute()
            rows = cat_res.data or []
            todos_items.extend(rows)
            if len(rows) < 1000:
                break
            offset += 1000

        sincronizados = 0

        # Traer familias de modelos_lio para asignación automática si no está vinculado
        fam_res = supabase.table("modelos_lio").select("id, modelo, marca, admite_toricos, activo").execute()
        familias_crm = fam_res.data or []
        fam_by_id_crm = {f["id"]: f for f in familias_crm}

        batch_updates = []
        items_lio_sync = []

        for it in todos_items:
            g14 = str(it.get("gtin_14") or "").strip()
            g12 = str(it.get("gtin_12") or "").strip()
            match = ele_map_gtin.get(g14) or (ele_map_gtin.get(g12) if g12 else None)

            if match:
                ele_id = match.get("eleId")
                ele_cod = match.get("eleCod")
                ele_nom = match.get("eleNombre")

                mod_id = it.get("modelo_lio_id")
                it_es_torico = bool(it.get("es_torico", False))
                fam_nombre_canon = it.get("familia_nombre")

                if not mod_id:
                    cod_canon = (
                        _extraer_codigo_canonico_lio(it.get("familia_nombre"))
                        or _extraer_codigo_canonico_lio(it.get("nombre_producto"))
                        or _extraer_codigo_canonico_lio(it.get("internacional"))
                    )
                    if cod_canon:
                        cands_cod = [f for f in familias_crm if f.get("activo", True) and _extraer_codigo_canonico_lio(f.get("modelo")) == cod_canon]
                        if cands_cod:
                            cands_cod.sort(
                                key=lambda f: (
                                    1 if bool(f.get("admite_toricos", False)) == it_es_torico else 0,
                                    1 if str(f.get("modelo") or "").strip().lower() == "natural sa60at" else 0,
                                ),
                                reverse=True,
                            )
                            mod_id = cands_cod[0]["id"]
                            fam_nombre_canon = cands_cod[0]["modelo"]

                if not mod_id and it.get("familia_nombre"):
                    fn = str(it["familia_nombre"]).lower()
                    # Filtrar candidatas estrictamente por compatibilidad de toricidad
                    candidatas = [f for f in familias_crm if bool(f.get("admite_toricos", False)) == it_es_torico]

                    # 1. Búsqueda específica según toricidad
                    for f in candidatas:
                        f_mod = f["modelo"].lower()
                        if it_es_torico:
                            if ("toric" in fn or "tóric" in fn) and ("toric" in f_mod or "tóric" in f_mod):
                                if f_mod in fn or fn in f_mod:
                                    mod_id = f["id"]
                                    fam_nombre_canon = f["modelo"]
                                    break
                        else:
                            if "toric" not in f_mod and "tóric" not in f_mod:
                                if f_mod in fn or fn in f_mod:
                                    mod_id = f["id"]
                                    fam_nombre_canon = f["modelo"]
                                    break

                    # 2. Búsqueda por familia principal si aún no resolvió
                    if not mod_id:
                        for f in candidatas:
                            f_mod = f["modelo"].lower()
                            if ("vivity" in fn and "vivity" in f_mod) or \
                               ("panoptix" in fn and "panoptix" in f_mod) or \
                               ("clareon" in fn and "clareon" in f_mod) or \
                               ("acrysof" in fn and "acrysof" in f_mod):
                                mod_id = f["id"]
                                fam_nombre_canon = f["modelo"]
                                break

                # Solo preparar update si cambió algo o si se resolvió modelo_lio_id huérfano
                if (
                    it.get("geclisa_ele_id") != ele_id
                    or it.get("geclisa_ele_cod") != ele_cod
                    or (mod_id and mod_id != it.get("modelo_lio_id"))
                ):
                    upd_row = {
                        "id": it["id"],
                        "geclisa_ele_id": ele_id,
                        "geclisa_ele_cod": ele_cod,
                        "updated_at": "now()"
                    }
                    if mod_id and not it.get("modelo_lio_id"):
                        upd_row["modelo_lio_id"] = mod_id
                        if fam_nombre_canon:
                            upd_row["familia_nombre"] = fam_nombre_canon
                    batch_updates.append(upd_row)

                if mod_id and it.get("dioptria") is not None:
                    items_lio_sync.append({
                        "modelo_lio_id": mod_id,
                        "geclisa_ele_id": ele_id,
                        "geclisa_ele_cod": ele_cod,
                        "geclisa_nombre": ele_nom,
                        "dioptria": it["dioptria"],
                        "es_torico": it_es_torico,
                        "torico_valor": it.get("torico_valor") if it_es_torico else None
                    })

                sincronizados += 1

        # Ejecutar batch updates a catalogo_maestro_gtin en lotes de 100
        errores_actualizacion = 0
        for i in range(0, len(batch_updates), 100):
            chunk = batch_updates[i:i + 100]
            for ch in chunk:
                try:
                    upd_cat = {
                        "geclisa_ele_id": ch["geclisa_ele_id"],
                        "geclisa_ele_cod": ch["geclisa_ele_cod"],
                        "updated_at": ch["updated_at"]
                    }
                    if ch.get("modelo_lio_id"):
                        upd_cat["modelo_lio_id"] = ch["modelo_lio_id"]
                    if ch.get("familia_nombre"):
                        upd_cat["familia_nombre"] = ch["familia_nombre"]
                    supabase.table("catalogo_maestro_gtin").update(upd_cat).eq("id", ch["id"]).execute()
                except Exception as e_up:
                    errores_actualizacion += 1
                    logger.warning(f"Error actualizando item {ch['id']} en sincronizacion maestro: {e_up}")

        # Sincronizar en modelos_lio_items (temporal mientras dure expand-and-contract)
        errores_legacy = 0
        for item_lio in items_lio_sync:
            try:
                crear_modelo_lio_item(item_lio)
            except Exception as e_lio:
                errores_legacy += 1
                logger.warning(f"Error replicando item en modelos_lio_items: {e_lio}")

        return {
            "success": True,
            "total_geclisa": len(elementos_geclisa),
            "total_catalogo": len(todos_items),
            "total_sincronizados": sincronizados,
            "errores_actualizacion": errores_actualizacion,
            "errores_legacy": errores_legacy,
            "normalizacion_familias": norm_pre,
        }
    except Exception as e:
        logger.error(f"Error en sincronizacion maestro Geclisa: {e}")
        raise HTTPException(status_code=500, detail=str(e))

class ResolverSkuPayload(BaseModel):
    modelo_lio_id: Optional[str] = None
    modelo_nombre: Optional[str] = None
    dioptria: Optional[Union[str, float]] = None
    torico_valor: Optional[str] = None
    es_torico: Optional[bool] = False
    condicion_toricidad: Optional[str] = None

@app.post("/api/modelos-lio/resolver-sku")
def resolver_sku_lio_endpoint(payload: ResolverSkuPayload):
    """
    Resuelve el SKU/GTIN o elemento genérico de Geclisa para una combinación de Modelo, Dioptría y Toricidad,
    y consulta en tiempo real el stock en Quirófano (Dep 1) y Consignación (Dep 3) con sus lotes.
    """
    try:
        item = resolver_sku_lio(
            modelo_lio_id=payload.modelo_lio_id,
            modelo_nombre=payload.modelo_nombre,
            dioptria=payload.dioptria,
            torico_valor=payload.torico_valor,
            es_torico=bool(payload.es_torico),
            condicion_toricidad=payload.condicion_toricidad,
        )
        if not item or not item.get("geclisa_ele_id"):
            return {
                "success": True,
                "mapeado": False,
                "resolucion_tipo": item.get("resolucion_tipo") if isinstance(item, dict) else "sin_mapeo",
                "mensaje": "Graduación o elemento genérico pendiente de mapeo a Geclisa.",
                "item": item,
                "stock": None,
                "resumen": None
            }

        # Consultar stock y lotes en vivo en Geclisa para este eleId
        from app.services.geclisa_client import geclisa_client
        resumen_stock = geclisa_client.obtener_resumen_stock_lotes(item["geclisa_ele_id"])

        return {
            "success": True,
            "mapeado": True,
            "resolucion_tipo": item.get("resolucion_tipo") or "sku_exacto",
            "item": item,
            "stock": resumen_stock,
            "resumen": resumen_stock
        }
    except Exception as e:
        logger.error(f"Error resolviendo SKU LIO: {e}")
        raise HTTPException(status_code=500, detail=str(e))

class ResolverSkuItemPayload(BaseModel):
    id: Optional[str] = None
    modelo_lio_id: Optional[str] = None
    modelo_nombre: Optional[str] = None
    dioptria: Optional[Union[str, float]] = None
    torico_valor: Optional[str] = None
    es_torico: Optional[bool] = False
    condicion_toricidad: Optional[str] = None

class ResolverSkuLotePayload(BaseModel):
    opciones: List[ResolverSkuItemPayload]
    forzar_refresco: Optional[bool] = False

@app.post("/api/modelos-lio/resolver-sku-lote")
def resolver_sku_lote_endpoint(payload: ResolverSkuLotePayload):
    """
    Resuelve múltiples opciones de LIO de forma concurrente con sus existencias de Geclisa.
    Ideal para calculo-lio que evalúa opciones A, B, Tórico y Sulcus simultáneamente.
    """
    try:
        from app.services.geclisa_client import geclisa_client
        from concurrent.futures import ThreadPoolExecutor

        def _resolver_opcion(op: ResolverSkuItemPayload):
            sku = resolver_sku_lio(
                modelo_lio_id=op.modelo_lio_id,
                modelo_nombre=op.modelo_nombre,
                dioptria=op.dioptria,
                torico_valor=op.torico_valor,
                es_torico=bool(op.es_torico),
                condicion_toricidad=op.condicion_toricidad,
            )
            resumen_stock = None
            if sku and sku.get("geclisa_ele_id"):
                try:
                    resumen_stock = geclisa_client.obtener_resumen_stock_lotes(
                        sku["geclisa_ele_id"],
                        forzar_refresco=bool(payload.forzar_refresco)
                    )
                except Exception as e_stk:
                    logger.warning(f"Error al obtener stock para {sku.get('geclisa_ele_id')}: {e_stk}")

            return {
                "id_solicitud": op.id,
                "mapeado": bool(sku and sku.get("geclisa_ele_id")),
                "resolucion_tipo": sku.get("resolucion_tipo") if isinstance(sku, dict) else "sin_mapeo",
                "item": sku,
                "stock": resumen_stock
            }

        with ThreadPoolExecutor(max_workers=5) as executor:
            resultados = list(executor.map(_resolver_opcion, payload.opciones))

        return {
            "success": True,
            "total": len(resultados),
            "resultados": resultados
        }
    except Exception as e:
        logger.error(f"Error en resolver_sku_lote_endpoint: {e}")
        raise HTTPException(status_code=500, detail=str(e))




# ====================================================================
# ENDPOINTS: CONTROL DE QUIRÓFANO EN VIVO & RECEPCIÓN DEL DÍA
# ====================================================================

@app.get("/api/turnos-quirofano-dia")
def listar_turnos_dia_endpoint(
    fecha: str = Query(..., description="Fecha en formato YYYY-MM-DD"),
    quirofano_id: Optional[str] = Query(None),
    solo_pizarra: bool = Query(False),
    solo_recepcion: bool = Query(False),
    incluir_cancelados: bool = Query(False)
):
    try:
        items = get_turnos_dia_ejecucion(
            fecha=fecha, 
            quirofano_id=quirofano_id,
            solo_pizarra=solo_pizarra,
            solo_recepcion=solo_recepcion,
            incluir_cancelados=incluir_cancelados
        )
        return {"success": True, "turnos": items, "fecha": fecha}
    except Exception as e:
        logger.error(f"Error listando turnos del día ({fecha}): {e}")
        raise HTTPException(status_code=500, detail=str(e))

class SuspenderReprogramarPayload(BaseModel):
    modo: str = "reprogramar_sin_fecha"  # 'reprogramar_con_fecha' | 'reprogramar_sin_fecha' | 'cancelar_definitivo'
    motivo: str = "Decisión del paciente"
    observaciones: Optional[str] = None
    usuario_nombre: Optional[str] = None
    nueva_fecha: Optional[str] = None
    quirofano_id: Optional[str] = None
    hora_inicio: Optional[str] = None
    duracion_minutos: Optional[int] = None
    nueva_fecha_probable: Optional[str] = None
    forzar: bool = False

@app.post("/api/turnos-quirofano/{turno_id}/suspender-reprogramar")
def suspender_reprogramar_turno_endpoint(turno_id: str, payload: SuspenderReprogramarPayload):
    """
    Flujo unificado para suspender o reprogramar un turno quirúrgico (incluyendo en el mismo día),
    sincronizando atómicamente Agenda de Quirófano, Recepción, Pizarra en Vivo, Pipeline y Evolución.
    """
    try:
        res = suspender_o_reprogramar_turno_quirofano(turno_id=turno_id, payload=payload.dict())
        if not res.get("success"):
            status_code = int(res.get("status_code") or 400)
            if status_code == 409:
                return JSONResponse(status_code=409, content=res)
            raise HTTPException(status_code=status_code, detail=res.get("error") or "Error al suspender/reprogramar turno")
        return res
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error en endpoint suspender-reprogramar {turno_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

class CambiarEstadoPayload(BaseModel):
    estado: str
    observaciones_intraoperatorias: Optional[str] = None

@app.put("/api/turnos-quirofano/{turno_id}/estado")
@app.put("/api/turnos-quirofano/{turno_id}/cambiar-estado")
@app.post("/api/turnos-quirofano/{turno_id}/cambiar-estado")
def cambiar_estado_turno_endpoint(turno_id: str, payload: CambiarEstadoPayload):
    try:
        res = cambiar_estado_turno_quirofano(
            turno_id=turno_id,
            nuevo_estado=payload.estado,
            observaciones_intraoperatorias=payload.observaciones_intraoperatorias,
        )
        if not res.get("success"):
            raise HTTPException(
                status_code=res.get("status_code") or 400,
                detail=res.get("error") or "Error al actualizar estado"
            )
        return res
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error en endpoint cambiar estado {turno_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


class RevertirOperadoPayload(BaseModel):
    estado_destino: str = "en_operacion"
    motivo: str
    desvincular_geclisa: bool = False


@app.post("/api/turnos-quirofano/{turno_id}/revertir-operado")
def revertir_operado_endpoint(turno_id: str, request: Request, payload: RevertirOperadoPayload):
    """
    Ruta canónica única para revertir un turno quirúrgico marcado como 'operado',
    protegida por permiso de rol (quirofano-en-vivo:revertir_operado) en backend.
    """
    user_info = getattr(request.state, "user", None) or {}
    if not verificar_permiso_usuario(user_info, "quirofano-en-vivo", "revertir_operado"):
        raise HTTPException(
            status_code=403,
            detail="Su rol no tiene permiso para revertir cirugías marcadas como operadas."
        )

    res = revertir_turno_operado(
        turno_id=turno_id,
        estado_destino=payload.estado_destino,
        motivo=payload.motivo,
        usuario_id=user_info.get("sub"),
        usuario_nombre=user_info.get("email") or user_info.get("nombre") or "Operador Quirófano",
        desvincular_geclisa=payload.desvincular_geclisa,
    )
    if not res.get("success"):
        raise HTTPException(
            status_code=res.get("status_code") or 400,
            detail=res.get("error") or "Error al revertir turno operado"
        )
    return res

@app.post("/api/turnos-quirofano/{turno_id}/revertir-recepcion")
@app.put("/api/turnos-quirofano/{turno_id}/revertir-recepcion")
def revertir_recepcion_turno_endpoint(turno_id: str):
    """
    Revierte un turno recepcionado accidentalmente de regreso a 'programado' (citado),
    limpiando los timestamps de llegada y dilatación prequirúrgica.
    """
    try:
        res = cambiar_estado_turno_quirofano(turno_id=turno_id, nuevo_estado="programado")
        if not res.get("success"):
            raise HTTPException(status_code=400, detail=res.get("error") or "Error al revertir recepción de turno")
        return res
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error en endpoint revertir recepcion {turno_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

# ====================================================================
# ENDPOINTS: AGENDA HOSPITALARIA GECLISA & GESTIÓN DE TURNOS
# ====================================================================

@app.get("/api/geclisa/prestadores")
def listar_prestadores_geclisa_endpoint(query: str = Query("", description="Término de búsqueda por nombre o matrícula")):
    """
    Lista el catálogo de prestadores activos de Geclisa para selección en usuarios y agenda.
    """
    try:
        from app.services.geclisa_client import geclisa_client
        prestadores = geclisa_client.buscar_prestadores(query)
        return {"success": True, "prestadores": prestadores, "total": len(prestadores)}
    except Exception as e:
        logger.error(f"Error al listar prestadores de Geclisa: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/geclisa/agenda")
def obtener_agenda_geclisa_endpoint(
    pre_id: Optional[int] = Query(None, description="ID del prestador en Geclisa"),
    fecha: Optional[str] = Query(None, description="Fecha en formato YYYY-MM-DD"),
    usuario_crm_id: Optional[str] = Query(None, description="ID del usuario en el CRM para resolver prestador por defecto")
):
    """
    Obtiene la agenda de turnos en vivo de Geclisa para un prestador o global de toda la clínica.
    Si pre_id no se especifica o es 0/None, obtiene la agenda global consolidada del día.
    """
    try:
        from app.services.geclisa_client import geclisa_client
        from datetime import datetime
        
        fecha_iso = fecha or datetime.now().strftime("%Y-%m-%d")
        prestador_info = None
        
        target_pre_id = pre_id
        prestador_info = None

        # 1. Si no viene pre_id, resolver desde el perfil del usuario del CRM o fallback 969
        if not target_pre_id and usuario_crm_id:
            try:
                p_resp = supabase.table("usuarios_perfil").select("geclisa_pre_id, geclisa_matricula, geclisa_prestador_nombre").eq("id", usuario_crm_id).limit(1).execute()
                if p_resp.data and p_resp.data[0].get("geclisa_pre_id"):
                    target_pre_id = int(p_resp.data[0]["geclisa_pre_id"])
                    prestador_info = {
                        "pre_id": target_pre_id,
                        "matricula": p_resp.data[0].get("geclisa_matricula") or "",
                        "nombre": p_resp.data[0].get("geclisa_prestador_nombre") or f"Prestador #{target_pre_id}"
                    }
            except Exception as e:
                logger.warning(f"Error resolviendo prestador de usuario: {e}")

        if not target_pre_id:
            target_pre_id = 969

        # 2. Consultar turnos del prestador
        turnos = geclisa_client.obtener_agenda_prestador(pre_id=target_pre_id, fecha_iso=fecha_iso)
        
        if not prestador_info:
            p_data = geclisa_client.obtener_prestador_por_id(target_pre_id)
            if p_data.get("encontrado"):
                prestador_info = {
                    "pre_id": target_pre_id,
                    "nombre": p_data.get("nombre"),
                    "matricula": p_data.get("matricula")
                }
            elif turnos:
                prestador_info = {
                    "pre_id": target_pre_id,
                    "nombre": turnos[0].get("prestador_nombre") or f"Prestador #{target_pre_id}",
                    "matricula": ""
                }
            else:
                prestador_info = {"pre_id": target_pre_id, "nombre": f"Prestador #{target_pre_id}", "matricula": ""}
        
        # 3. Calcular métricas agregadas de estados
        metricas = {
            "total": len(turnos),
            "reservado": sum(1 for t in turnos if t.get("estado_key") == "reservado"),
            "confirmado": sum(1 for t in turnos if t.get("estado_key") == "confirmado"),
            "ingresado": sum(1 for t in turnos if t.get("estado_key") == "ingresado"),
            "atendido": sum(1 for t in turnos if t.get("estado_key") == "atendido"),
            "cancelado": sum(1 for t in turnos if t.get("estado_key") == "cancelado")
        }
        
        # 4. Extraer catálogos dinámicos y fusionar con catálogo oficial de Geclisa
        servicios_set = {"ASESORAMIENTO", "CIRUGIA"}
        try:
            cat_oficial = geclisa_client.obtener_servicios()
            for s in cat_oficial:
                if s:
                    servicios_set.add(s)
        except Exception as e_cat:
            logger.warning(f"Error fusionando catálogo de servicios: {e_cat}")

        ubicaciones_set = {"Sede Central (Mitre 540)", "Sede Luján de Cuyo", "Sede Mitre 538", "Sede Palmares"}
        consultorios_set = {"Consultorio Mendoza", "Consultorio Luján", "Consultorio Estudios (3er Piso)", "Consultorio Palmares"}
        prestadores_dict = {}
        if prestador_info and prestador_info.get("pre_id"):
            prestadores_dict[prestador_info["pre_id"]] = prestador_info.get("nombre") or f"Prestador #{prestador_info['pre_id']}"

        for t in turnos:
            if t.get("servicio"):
                servicios_set.add(t["servicio"])
            if t.get("ubicacion"):
                ubicaciones_set.add(t["ubicacion"])
            if t.get("consultorio"):
                consultorios_set.add(t["consultorio"])
            if t.get("prestador_id"):
                prestadores_dict[t["prestador_id"]] = t.get("prestador_nombre") or f"Prestador #{t['prestador_id']}"

        return {
            "success": True,
            "pre_id": target_pre_id,
            "prestador": prestador_info,
            "fecha": fecha_iso,
            "turnos": turnos,
            "metricas": metricas,
            "catalogos": {
                "servicios": sorted(list(servicios_set)),
                "ubicaciones": sorted(list(ubicaciones_set)),
                "consultorios": sorted(list(consultorios_set)),
                "prestadores": [{"pre_id": k, "nombre": v} for k, v in sorted(prestadores_dict.items(), key=lambda x: x[1])]
            }
        }
    except Exception as e:
        logger.error(f"Error al obtener agenda de Geclisa: {e}")
        raise HTTPException(status_code=500, detail=str(e))

class CambiarEstadoTurnoGeclisaPayload(BaseModel):
    nuevo_estado: str # 'reservado' | 'confirmado' | 'ingresado' | 'atendido' | 'cancelado'
    canal: Optional[int] = 7 # 7: WhatsApp, 1: Teléfono, 4: Personal
    motivo_id: Optional[int] = 1
    usuario_crm: Optional[str] = None

@app.put("/api/geclisa/agenda/turnos/{turno_id}/estado")
def cambiar_estado_turno_geclisa_endpoint(turno_id: int, payload: CambiarEstadoTurnoGeclisaPayload):
    """
    Cambia el estado de un turno en Geclisa (Reservado, Confirmado, Ingresado, Atendido, Cancelado).
    """
    try:
        from app.services.geclisa_client import geclisa_client
        res = geclisa_client.cambiar_estado_turno(
            turno_id=turno_id,
            nuevo_estado=payload.nuevo_estado,
            canal=payload.canal or 7,
            motivo_id=payload.motivo_id or 1
        )
        if not res.get("success"):
            raise HTTPException(status_code=400, detail=res.get("error") or "Error al actualizar estado en Geclisa.")
            
        log_event(
            nivel="INFO",
            modulo="GECLISA",
            accion="CAMBIO_ESTADO_TURNO",
            mensaje=f"Turno #{turno_id} cambiado a estado '{payload.nuevo_estado}' por {payload.usuario_crm or 'Usuario'}",
            detalles={"turno_id": turno_id, "nuevo_estado": payload.nuevo_estado, "usuario": payload.usuario_crm}
        )
        return res
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error al cambiar estado de turno #{turno_id} en Geclisa: {e}")
        raise HTTPException(status_code=500, detail=str(e))


def _cargar_indice_requiere_lente() -> tuple:
    """
    Carga en 1 sola consulta el índice de `requiere_lente` por código y nombre para evitar
    consultas N+1 en `_caso_requiere_lente` y `requiere_calculo_lio`.
    """
    codigos_activos: set = set()
    cache = {"by_codigo": {}, "by_nombre": {}}
    if not supabase:
        return codigos_activos, cache
    try:
        resp = supabase.table("nomenclador_practicas").select("codigo, nombre, requiere_lente, activo").execute()
        for r in (resp.data or []):
            req = bool(r.get("requiere_lente"))
            cod = str(r.get("codigo") or "").strip().upper()
            nom = str(r.get("nombre") or "").strip().lower()
            if cod:
                cache["by_codigo"][cod] = req
                if req and r.get("activo", True) is not False:
                    codigos_activos.add(cod)
            if nom:
                cache["by_nombre"][nom] = req
    except Exception:
        pass
    return codigos_activos, cache


def _cargar_codigos_requiere_lente() -> set:
    codigos_activos, _ = _cargar_indice_requiere_lente()
    return codigos_activos


def requiere_calculo_lio(
    nombre_practica: str = "",
    lleva_lente_flag: bool = False,
    practica_codigo: Optional[str] = None,
    codigos_requiere_lente: Optional[set] = None,
) -> bool:
    """
    Retorna True si la práctica quirúrgica requiere cálculo / implante de Lente Intraocular (LIO)
    basado en el atributo estructurado `requiere_lente` del nomenclador.
    """
    if lleva_lente_flag:
        return True
    p_cod = str(practica_codigo or "").strip().upper()
    if p_cod:
        if codigos_requiere_lente is not None:
            return p_cod in codigos_requiere_lente
        if supabase:
            try:
                res = supabase.table("nomenclador_practicas").select("requiere_lente").eq("codigo", p_cod).eq("activo", True).limit(1).execute()
                if res.data:
                    return bool(res.data[0].get("requiere_lente"))
            except Exception:
                pass
    return False


def _resolver_lio_propuesto_ojo(
    as_row: Optional[dict],
    ojo: str = "OD",
    lios_cache: Optional[List[Dict[str, Any]]] = None,
):
    """
    Resuelve el LIO comercial/propuesto desde asesorias_quirurgicas.checklist_prequirurgico._lio_seleccion
    para un ojo específico delegando en `db._construir_lio_propuesto_desde_asesoria`.
    Retorna (lio_propuesto, huella_clinica).
    """
    return _construir_lio_propuesto_desde_asesoria(as_row, ojo, lios_cache=lios_cache)


@app.get("/api/calculo-lio/pacientes")
def listar_pacientes_calculo_lio(
    cirujano_nombre: Optional[str] = None,
    estado_calculo: Optional[str] = "todos", # 'todos' | 'pendientes' | 'calculados'
    busqueda: Optional[str] = None
):
    """
    Lista todos los pacientes asignados a un cirujano (turnos agendados y asesorías confirmadas/programadas
    que requieren LIO y no están 'A Definir') con desdoblamiento automático bilateral OD/OI.
    """
    try:
        items = []
        turnos_ojos_vistos = set() # Set of (asesoria_id, ojo)
        lios_cache = obtener_lios_comerciales()
        codigos_requiere_lente, nomenclador_req_cache = _cargar_indice_requiere_lente()

        # 1. Consultar turnos de quirófano activos (o ya calculados); si hay búsqueda textual, incluir historial no cancelado
        q_turnos = supabase.table("turnos_quirofano").select(
            "*, pacientes(*), quirofanos(nombre, codigo, color), asesorias_quirurgicas(*)"
        )
        if busqueda and busqueda.strip():
            q_turnos = q_turnos.neq("estado", "cancelado")
        else:
            q_turnos = q_turnos.or_("estado.not.in.(cancelado,operado,realizado),lio_calculado.eq.true")
        q_turnos = q_turnos.order("fecha_cirugia", desc=False)

        res_turnos = q_turnos.execute()
        turnos_data = res_turnos.data or []

        for t_raw in turnos_data:
            pac = t_raw.get("pacientes") or {}
            as_id = t_raw.get("asesoria_id")
            as_rel = t_raw.get("asesorias_quirurgicas") or {}
            ojo_turno = t_raw.get("ojo") or "OD"
            if as_id:
                turnos_ojos_vistos.add((as_id, ojo_turno))

            practica_nombre = t_raw.get("practica_nombre") or as_rel.get("practica_nombre") or "Cirugía Oftalmológica"
            practica_codigo = t_raw.get("practica_codigo") or as_rel.get("practica_codigo")
            lleva_lente = (
                bool(t_raw.get("lleva_lente"))
                or bool(t_raw.get("lente_tipo"))
                or bool(t_raw.get("lio_calculado"))
                or requiere_calculo_lio(practica_nombre, practica_codigo=practica_codigo, codigos_requiere_lente=codigos_requiere_lente)
            )
            if not lleva_lente:
                continue

            cirujano = t_raw.get("cirujano_nombre") or as_rel.get("medico_cirujano_nombre") or as_rel.get("medico_derivador_nombre") or "Sin Asignar"
            if cirujano_nombre and cirujano_nombre.lower() != "todos":
                if cirujano_nombre.lower() not in cirujano.lower():
                    continue

            t = _hidratar_lio_metadata_turno(dict(t_raw), as_rel, ojo_override=ojo_turno, lios_cache=lios_cache)
            es_calculado = bool(t.get("lio_calculado"))
            lio_propuesto, huella_actual = (t.get("lio_propuesto"), None)
            if as_rel:
                lio_propuesto, huella_actual = _resolver_lio_propuesto_ojo(as_rel, ojo_turno, lios_cache=lios_cache)

            # Gate G3 en bandeja de Cálculo de LIO para turnos no calculados vinculados a asesoría
            if not es_calculado and as_id and as_rel:
                est_as = str(as_rel.get("estado") or "").strip().lower()
                if est_as not in ("confirmado", "programado"):
                    continue
                if _caso_requiere_lente(as_rel, nomenclador_cache=nomenclador_req_cache):
                    if not lio_propuesto or str(lio_propuesto.get("estado") or "a_definir").strip().lower() == "a_definir":
                        continue

            opciones = list(t.get("lio_calculo_opciones") or [])
            # Solo reconstruir opt-base para registros ya calculados heredados sin JSON opciones (no para pendientes)
            if es_calculado and not opciones and t.get("lente_tipo"):
                opciones = [{
                    "id": "opt-base",
                    "tipo_opcion": "principal",
                    "etiqueta": "Plan A (Principal)",
                    "modelo": t.get("lente_tipo"),
                    "dioptria": t.get("lente_dioptria"),
                    "es_torico": bool(t.get("es_torico")),
                    "torico_valor": t.get("lente_torico_valor"),
                    "torico_eje": t.get("lente_torico_eje"),
                    "es_implantado": True
                }]

            # Extraer códigos institucionales
            codigo_caso = as_rel.get("codigo_caso") or (as_rel.get("checklist_prequirurgico") or {}).get("_codigo_caso") or (asegurar_codigo_caso(as_rel) if as_rel.get("id") else f"QX-26-{str(t.get('id', ''))[:4].upper()}")
            codigo_turno = t.get("codigo_turno") or f"{codigo_caso}-{ojo_turno}"

            chk_as = (as_rel.get("checklist_prequirurgico") or {}) if isinstance(as_rel, dict) else {}
            lio_calc_ojo = chk_as.get(f"_lio_calculo_{ojo_turno}") if isinstance(chk_as, dict) else None
            lio_ref = lio_calc_ojo.get("lio_propuesto_ref") if isinstance(lio_calc_ojo, dict) else None
            lio_cambio_post_calculo = bool(es_calculado and lio_ref and huella_actual and lio_ref != huella_actual)

            item = {
                "tipo_registro": "turno",
                "id_compuesto": t["id"],
                "turno_id": t["id"],
                "asesoria_id": as_id,
                "codigo_caso": codigo_caso,
                "codigo_turno": codigo_turno,
                "sub_ojo_etiqueta": f"Ojo ({ojo_turno})",
                "paciente_id": t.get("paciente_id"),
                "paciente": pac,
                "paciente_nombre": pac.get("nombre") or "Paciente",
                "paciente_dni": pac.get("dni") or "S/D",
                "paciente_telefono": pac.get("telefono") or "S/D",
                "paciente_obra_social": t.get("obra_social") or pac.get("obra_social") or "Particular",
                "geclisa_ficha_id": pac.get("geclisa_ficha_id"),
                "fecha_cirugia": t.get("fecha_cirugia"),
                "fecha_cx": t.get("fecha_cirugia"),
                "hora_inicio": t.get("hora_inicio"),
                "hora_cx": t.get("hora_inicio"),
                "ojo": ojo_turno,
                "practica_nombre": practica_nombre,
                "cirujano_nombre": cirujano,
                "quirofano_nombre": (t.get("quirofanos") or {}).get("nombre") or "Quirófano",
                "estado_turno": t.get("estado"),
                "lio_calculado": es_calculado,
                "lio_calculado_at": t.get("lio_calculado_at"),
                "lio_calculado_por": t.get("lio_calculado_por") or (cirujano if es_calculado else None),
                "lio_calculo_opciones": opciones,
                "lio_propuesto": lio_propuesto,
                "lio_cambio_post_calculo": lio_cambio_post_calculo,
                "origen_calculo": t.get("origen_calculo"),
                "discrepancia_comercial_clinica": t.get("discrepancia_comercial_clinica"),
                "override_quirofano": t.get("override_quirofano"),
                "historial_overrides": t.get("historial_overrides") or [],
                "lio_stock_reservado": bool(t.get("lio_stock_reservado")),
                "lio_stock_reservado_at": t.get("lio_stock_reservado_at"),
                "lio_stock_observaciones": t.get("lio_stock_observaciones") or "",
                "lente_tipo": t.get("lente_tipo"),
                "lente_dioptria": t.get("lente_dioptria"),
                "es_torico": bool(t.get("es_torico")),
                "lente_torico_valor": t.get("lente_torico_valor"),
                "lente_torico_eje": t.get("lente_torico_eje")
            }
            items.append(item)

        # 2. Consultar únicamente asesorías confirmadas o programadas que aún no tengan turno agendado para cada ojo
        q_asesorias = supabase.table("asesorias_quirurgicas").select(
            "*, pacientes(*)"
        ).in_("estado", ["confirmado", "programado"]).order("created_at", desc=True)

        res_as = q_asesorias.execute()
        for a in (res_as.data or []):
            as_id = a["id"]
            practica_nombre = a.get("practica_nombre") or "Cirugía de Catarata"
            ojo_caso = a.get("ojo") or "OD"
            lio_preview, _ = _resolver_lio_propuesto_ojo(a, "OD" if ojo_caso == "AO" else ojo_caso, lios_cache=lios_cache)
            if not requiere_calculo_lio(practica_nombre, practica_codigo=a.get("practica_codigo"), codigos_requiere_lente=codigos_requiere_lente) and not lio_preview:
                continue

            pac = a.get("pacientes") or {}
            cirujano = a.get("medico_cirujano_nombre") or a.get("medico_derivador_nombre") or "Sin Asignar"
            if cirujano_nombre and cirujano_nombre.lower() != "todos":
                if cirujano_nombre.lower() not in cirujano.lower():
                    continue

            chk = a.get("checklist_prequirurgico") or {}
            if not isinstance(chk, dict):
                chk = {}

            codigo_base = a.get("codigo_caso") or chk.get("_codigo_caso") or asegurar_codigo_caso(a)
            meta_bilateral = chk.get("_meta_bilateral") or {}

            def _armar_item_asesoria_ojo(
                ojo_target: str,
                id_compuesto: str,
                sub_etiqueta: str,
                sub_ojo_val: Optional[str],
                fecha_cx_val: Optional[str],
                fallback_top_calc: bool,
            ) -> Optional[Dict[str, Any]]:
                lio_node = chk.get(f"_lio_calculo_{ojo_target}") if isinstance(chk, dict) else None
                es_calc = (
                    bool(lio_node.get("lio_calculado"))
                    if isinstance(lio_node, dict)
                    else (bool(a.get("lio_calculado")) if fallback_top_calc else False)
                )
                opciones_oj = (
                    (lio_node.get("opciones") if isinstance(lio_node, dict) else None)
                    or (a.get("lio_calculo_opciones") if fallback_top_calc else None)
                    or []
                )
                lio_prop, huella_oj = _resolver_lio_propuesto_ojo(a, ojo_target, lios_cache=lios_cache)

                if not es_calc and _caso_requiere_lente(a, nomenclador_cache=nomenclador_req_cache):
                    if not lio_prop or str(lio_prop.get("estado") or "a_definir").strip().lower() == "a_definir":
                        return None

                ref_oj = lio_node.get("lio_propuesto_ref") if isinstance(lio_node, dict) else None
                cambio_oj = bool(es_calc and ref_oj and huella_oj and ref_oj != huella_oj)

                row_oj: Dict[str, Any] = {
                    "tipo_registro": "asesoria",
                    "id_compuesto": id_compuesto,
                    "turno_id": None,
                    "asesoria_id": a["id"],
                    "codigo_caso": codigo_base,
                    "codigo_turno": f"{codigo_base}-{ojo_target}",
                    "sub_ojo_etiqueta": sub_etiqueta,
                    "ojo": ojo_target,
                    "paciente_id": a.get("paciente_id"),
                    "paciente": pac,
                    "paciente_nombre": pac.get("nombre") or "Paciente",
                    "paciente_dni": pac.get("dni") or "S/D",
                    "paciente_telefono": pac.get("telefono") or "S/D",
                    "paciente_obra_social": a.get("cobertura_obra_social") or pac.get("obra_social") or "Particular",
                    "geclisa_ficha_id": pac.get("geclisa_ficha_id"),
                    "fecha_cirugia": fecha_cx_val,
                    "fecha_cx": fecha_cx_val or "A programar",
                    "hora_inicio": None,
                    "hora_cx": None,
                    "practica_nombre": practica_nombre,
                    "cirujano_nombre": cirujano,
                    "quirofano_nombre": "Pendiente de Quirófano",
                    "estado_turno": a.get("estado"),
                    "lio_calculado": es_calc,
                    "lio_calculado_at": (lio_node.get("lio_calculado_at") if isinstance(lio_node, dict) else (a.get("lio_calculado_at") if fallback_top_calc else None)),
                    "lio_calculado_por": (lio_node.get("lio_calculado_por") if isinstance(lio_node, dict) else ((a.get("lio_calculado_por") or cirujano) if es_calc else None)),
                    "lio_calculo_opciones": opciones_oj,
                    "lio_propuesto": lio_prop,
                    "lio_cambio_post_calculo": cambio_oj,
                    "lio_stock_reservado": False,
                    "lio_stock_reservado_at": None,
                    "lio_stock_observaciones": "",
                }
                if sub_ojo_val:
                    row_oj["sub_ojo"] = sub_ojo_val
                return _hidratar_lio_metadata_turno(row_oj, a, ojo_override=ojo_target, lios_cache=lios_cache)

            if ojo_caso == "AO":
                orden = meta_bilateral.get("orden") or "OD_primero"
                ojo_1 = "OD" if orden == "OD_primero" else "OI"
                ojo_2 = "OI" if orden == "OD_primero" else "OD"

                tiene_t1 = (as_id, ojo_1) in turnos_ojos_vistos
                tiene_t2 = (as_id, ojo_2) in turnos_ojos_vistos

                if not tiene_t1:
                    f_1ro = a.get("fecha_definitiva_cirugia") or a.get("fecha_probable_cirugia")
                    cand1 = _armar_item_asesoria_ojo(ojo_1, f"{a['id']}_{ojo_1}", f"1er Ojo ({ojo_1})", ojo_1, f_1ro, True)
                    if cand1:
                        items.append(cand1)

                if not tiene_t2:
                    f_2do = meta_bilateral.get("fecha_definitiva_2do_ojo") or a.get("fecha_definitiva_2do_ojo") or meta_bilateral.get("fecha_probable_2do_ojo") or a.get("fecha_probable_2do_ojo")
                    cand2 = _armar_item_asesoria_ojo(ojo_2, f"{a['id']}_{ojo_2}", f"2do Ojo ({ojo_2})", ojo_2, f_2do, False)
                    if cand2:
                        items.append(cand2)
            else:
                if (as_id, ojo_caso) not in turnos_ojos_vistos:
                    f_uni = a.get("fecha_definitiva_cirugia") or a.get("fecha_probable_cirugia")
                    cand_uni = _armar_item_asesoria_ojo(ojo_caso, a["id"], f"Ojo ({ojo_caso})", None, f_uni, True)
                    if cand_uni:
                        items.append(cand_uni)

        # Filtro de búsqueda por texto inicial
        if busqueda and busqueda.strip():
            b = busqueda.lower().strip()
            items = [
                it for it in items
                if b in it.get("codigo_turno", "").lower()
                or b in it.get("codigo_caso", "").lower()
                or b in it["paciente_nombre"].lower()
                or b in it["paciente_dni"].lower()
                or b in it["cirujano_nombre"].lower()
                or b in it["practica_nombre"].lower()
            ]

        # Extraer lista de cirujanos disponibles
        cirujanos_set = set()
        for it in items:
            if it["cirujano_nombre"] and it["cirujano_nombre"] != "Sin Asignar":
                cirujanos_set.add(it["cirujano_nombre"])

        # Métricas Globales (Calculadas sobre el conjunto completo de este cirujano/búsqueda)
        total_global = len(items)
        pendientes_global = len([it for it in items if not it["lio_calculado"]])
        calculados_global = len([it for it in items if it["lio_calculado"]])
        stock_pendiente_global = len([it for it in items if it["lio_calculado"] and not it["lio_stock_reservado"]])

        # Filtrado opcional por estado de cálculo
        items_filtrados = items
        if estado_calculo == "pendientes":
            items_filtrados = [it for it in items if not it["lio_calculado"]]
        elif estado_calculo == "calculados":
            items_filtrados = [it for it in items if it["lio_calculado"]]
        elif estado_calculo == "stock_pendiente":
            items_filtrados = [it for it in items if it["lio_calculado"] and not it["lio_stock_reservado"]]

        return {
            "success": True,
            "total": total_global,
            "pendientes_count": pendientes_global,
            "calculados_count": calculados_global,
            "stock_pendiente_count": stock_pendiente_global,
            "metricas": {
                "total": total_global,
                "pendientes": pendientes_global,
                "calculados": calculados_global,
                "stock_pendiente": stock_pendiente_global
            },
            "cirujanos": sorted(list(cirujanos_set)),
            "pacientes": items_filtrados
        }
    except Exception as e:
        logger.error(f"Error al listar pacientes para cálculo de LIO: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Error al listar pacientes para cálculo de LIO: {str(e)}")
class OpcionLioItemPayload(BaseModel):
    id: Optional[str] = None
    tipo_opcion: Optional[str] = "principal"
    etiqueta: Optional[str] = None
    modelo: str
    modelo_lio_id: Optional[str] = None
    dioptria: Optional[Union[str, float]] = None
    es_torico: Optional[bool] = False
    torico_valor: Optional[Union[str, int, float]] = None
    torico_eje: Optional[Union[str, int, float]] = None
    lente_incision_grados: Optional[Union[str, int, float]] = None
    target_refractivo: Optional[str] = None
    formula: Optional[str] = None
    observaciones: Optional[str] = None
    es_implantado: Optional[bool] = False
    es_personalizado: Optional[bool] = False
    constante_a_custom: Optional[float] = None

class GuardarCalculoLioPayload(BaseModel):
    turno_id: Optional[str] = None
    asesoria_id: Optional[str] = None
    paciente_id: Optional[str] = None
    lio_calculado_por: Optional[str] = None
    opciones: List[OpcionLioItemPayload]
    confirmar: bool = True
    formula: Optional[str] = None
    target_refractivo: Optional[str] = None
    observaciones: Optional[str] = None
    ojo: Optional[str] = None
    limpiar_override_quirofano: Optional[bool] = False

def normalizar_torico_valor(val: Any) -> Optional[int]:
    """Normaliza valores como 3, '3', 'T3', 't3' a un entero entre 1 y 9."""
    if val is None:
        return None
    s = str(val).strip()
    if not s or s.lower() in ["none", "null", "0"]:
        return None
    match = re.search(r'(\d+)', s)
    if match:
        n = int(match.group(1))
        return n if 1 <= n <= 9 else None
    return None

def normalizar_torico_eje(val: Any) -> Optional[int]:
    """Normaliza el eje quirúrgico al rango fisiológico estándar [0, 180]."""
    if val is None:
        return None
    try:
        eje = int(round(float(val)))
        if 0 <= eje <= 180:
            return eje
    except Exception:
        pass
    return 90

def validar_y_normalizar_dioptria(val: Any, opcional: bool = False) -> Optional[str]:
    """Valida que la dioptría esté dentro del rango médico estándar (-10.00 D a +35.00 D)."""
    if val is None or str(val).strip() == "":
        if opcional:
            return None
        raise HTTPException(status_code=422, detail="La dioptría es obligatoria para familias biométricas.")
    try:
        s = str(val).replace("+", "").replace("D", "").strip()
        d = float(s)
        if not (-10.0 <= d <= 35.0):
            raise ValueError(f"Dioptría {d:+.2f} fuera del rango clínico estándar (-10.0 D a +35.0 D).")
        return f"{d:+.2f}" if d != 0 else "0.00"
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=422, detail=f"Graduación de lente inválida: {val}. {str(e)}")

COLUMN_KEYS_ASESORIAS_QUIRURGICAS = {
    "id", "paciente_id", "medico_derivador_id", "medico_derivador_nombre", "medico_derivador_matricula",
    "medico_cirujano_id", "medico_cirujano_nombre", "medico_cirujano_matricula", "practica_codigo",
    "practica_nombre", "cobertura_obra_social", "monto_extra", "moneda_extra", "presupuesto_id",
    "fecha_probable_cirugia", "fecha_definitiva_cirugia", "estado", "situacion_paciente", "motivo_cancelacion",
    "checklist_prequirurgico", "proxima_accion_fecha", "proxima_accion_texto", "ultimo_contacto_at",
    "created_at", "updated_at", "codigo_caso", "ojo", "estado_pago", "monto_sena", "medio_pago",
    "control_postop_24h", "control_postop_7d", "alta_medica_definitiva", "observaciones_intraoperatorias",
    "parte_quirurgico_pdf_url", "consentimiento_geclisa_archivo_id", "consentimiento_geclisa_sincronizado_at",
    "parte_quirurgico_geclisa_archivo_id", "parte_quirurgico_geclisa_sincronizado_at",
    "lio_calculado", "lio_calculado_at", "lio_calculado_por", "lio_calculo_opciones",
    "lente_lote", "lente_serie", "lente_vencimiento"
}

@app.post("/api/calculo-lio/guardar")
def guardar_calculo_lio_endpoint(payload: GuardarCalculoLioPayload, request: Request):
    """
    Guarda o confirma el cálculo de LIO para un paciente, validando dioptrías,
    normalizando valores tóricos y registrando la firma médico-legal del operador.
    """
    try:
        from datetime import datetime, timezone
        ahora_iso = datetime.now(timezone.utc).isoformat()

        # Extraer operador autenticado del middleware
        user_info = getattr(request.state, "user", None) or {}
        firmado_por = (
            user_info.get("email")
            or user_info.get("nombre")
            or payload.lio_calculado_por
            or "Cirujano"
        )
        
        opciones_raw = payload.opciones or []
        if not opciones_raw:
            raise HTTPException(status_code=422, detail="Debe proporcionar al menos una opción de lente intraocular.")

        # Validar y serializar opciones a diccionario seguro
        modelos_info: Dict[str, Dict[str, Any]] = {}
        try:
            for m_row in (get_modelos_lio(solo_activos=False) or []):
                modelos_info[str(m_row.get("id") or "")] = m_row
        except Exception:
            pass

        opciones_dict: List[Dict[str, Any]] = []
        for op in opciones_raw:
            m_meta = modelos_info.get(str(op.modelo_lio_id or "")) or {}
            nat = str(m_meta.get("naturaleza_clinica") or "").lower()
            es_no_biometrico = (m_meta.get("requiere_biometria") is False) or (nat in ("faquico_icl", "no_biometrico"))
            diop_norm = validar_y_normalizar_dioptria(op.dioptria, opcional=es_no_biometrico)
            t_val = normalizar_torico_valor(op.torico_valor) if op.es_torico else None
            t_eje = normalizar_torico_eje(op.torico_eje) if op.es_torico else None
            inc_raw = getattr(op, "lente_incision_grados", None)
            inc_norm = None
            if inc_raw not in (None, ""):
                try:
                    inc_num = int(round(float(str(inc_raw).replace("°", "").strip())))
                    if 0 <= inc_num <= 360:
                        inc_norm = inc_num
                except Exception:
                    inc_norm = None

            op_item = op.model_dump() if hasattr(op, "model_dump") else op.dict()
            op_item["dioptria"] = diop_norm
            op_item["torico_valor"] = t_val
            op_item["torico_eje"] = t_eje
            op_item["lente_incision_grados"] = inc_norm
            opciones_dict.append(op_item)

        modelo_ppal = None
        dioptria_ppal = None
        es_torico_ppal = False
        torico_valor_ppal = None
        torico_eje_ppal = None
        incision_ppal = None

        # Determinar valores principales del primer lente / plan A
        ppal = next((op for op in opciones_dict if op.get("tipo_opcion") == "principal"), opciones_dict[0])
        modelo_ppal = ppal.get("modelo")
        dioptria_ppal = ppal.get("dioptria")
        es_torico_ppal = bool(ppal.get("es_torico"))
        torico_valor_ppal = ppal.get("torico_valor")
        torico_eje_ppal = ppal.get("torico_eje")
        incision_ppal = ppal.get("lente_incision_grados")

        es_confirmado = bool(payload.confirmar)
        lios_cache = obtener_lios_comerciales()
        disc = None
        ov_final: Dict[str, Any] = {"activo": False}
        hist_final: List[Dict[str, Any]] = []
        limpiar_ov = bool(payload.limpiar_override_quirofano)

        # Pre-cargar estado actual para respetar override_quirofano activo y evaluar discrepancia
        as_existente = None
        chk_existente: Dict[str, Any] = {}
        ojo_guardar = payload.ojo or "OD"
        if payload.asesoria_id:
            as_resp = supabase.table("asesorias_quirurgicas").select("*").eq("id", payload.asesoria_id).execute()
            as_existente = (as_resp.data or [None])[0]
            if as_existente:
                ojo_actual_caso = as_existente.get("ojo") or "OD"
                ojo_guardar = payload.ojo or (ojo_actual_caso if ojo_actual_caso in ("OD", "OI") else "OD")
                chk_existente = as_existente.get("checklist_prequirurgico") or {}
                if not isinstance(chk_existente, dict):
                    chk_existente = {}
                prev_calc = chk_existente.get(f"_lio_calculo_{ojo_guardar}")
                if isinstance(prev_calc, dict):
                    ov_prev = prev_calc.get("override_quirofano")
                    hist_final = list(prev_calc.get("historial_overrides") or [])
                    if isinstance(ov_prev, dict) and ov_prev.get("activo"):
                        if limpiar_ov:
                            ov_final = {
                                "activo": False,
                                "calculo_medico_original": ov_prev.get("calculo_medico_original"),
                                "reconciliado_por": firmado_por,
                                "reconciliado_at": ahora_iso,
                            }
                            hist_final.append({
                                "fecha": ahora_iso,
                                "usuario": firmado_por,
                                "motivo": "Reconciliado / limpiado desde Cálculo de LIO",
                                "anterior": ov_prev.get("lente_aplicado_quirofano"),
                                "nuevo": ppal,
                            })
                        else:
                            ov_final = ov_prev

                lio_prop_ojo, huella_actual = _resolver_lio_propuesto_ojo(as_existente, ojo_guardar, lios_cache=lios_cache)
                disc = _evaluar_discrepancia_comercial_clinica(
                    lio_prop_ojo, ppal, usuario=firmado_por, lios_comerciales_cache=lios_cache
                )
        elif payload.turno_id:
            t_cur_r = supabase.table("turnos_quirofano").select("lio_calculo_opciones").eq("id", payload.turno_id).limit(1).execute()
            opts_t_cur = (t_cur_r.data[0].get("lio_calculo_opciones") if t_cur_r.data else None) or []
            if isinstance(opts_t_cur, list) and opts_t_cur and isinstance(opts_t_cur[0], dict):
                ov_prev_sa = opts_t_cur[0].get("_override_quirofano")
                hist_final = list(opts_t_cur[0].get("_historial_overrides") or [])
                if isinstance(ov_prev_sa, dict) and ov_prev_sa.get("activo"):
                    if limpiar_ov:
                        ov_final = {"activo": False, "reconciliado_por": firmado_por, "reconciliado_at": ahora_iso}
                    else:
                        ov_final = ov_prev_sa

        override_activo = bool(isinstance(ov_final, dict) and ov_final.get("activo"))
        opciones_turno_db = list(opciones_dict)
        if not payload.asesoria_id and opciones_turno_db:
            opciones_turno_db[0] = {
                **opciones_turno_db[0],
                "_origen_calculo": "medico",
                "_override_quirofano": ov_final,
                "_historial_overrides": hist_final,
            }

        upd_data = {
            "lio_calculado": es_confirmado,
            "lio_calculado_at": ahora_iso if es_confirmado else None,
            "lio_calculado_por": firmado_por if es_confirmado else None,
            "lio_calculo_opciones": opciones_turno_db
        }

        def _armar_update_turno_desde_calculo() -> Dict[str, Any]:
            t_upd = {
                **upd_data,
                "lleva_lente": True,
                "updated_at": ahora_iso
            }
            if not override_activo:
                if modelo_ppal:
                    t_upd["lente_tipo"] = modelo_ppal
                if dioptria_ppal:
                    t_upd["lente_dioptria"] = dioptria_ppal
                t_upd["es_torico"] = es_torico_ppal
                if torico_valor_ppal is not None:
                    t_upd["lente_torico_valor"] = torico_valor_ppal
                if torico_eje_ppal is not None:
                    t_upd["lente_torico_eje"] = torico_eje_ppal
                if incision_ppal is not None:
                    t_upd["lente_incision_grados"] = incision_ppal
            return t_upd

        # 1. Si hay turno_id, actualizar turnos_quirofano (sin pisar un override activo de Quirófano)
        if payload.turno_id:
            supabase.table("turnos_quirofano").update(_armar_update_turno_desde_calculo()).eq("id", payload.turno_id).execute()

        # 2. Si hay asesoria_id, sincronizar referencia técnica en asesorías sin sobreescribir lateralidad AO
        if payload.asesoria_id and as_existente:
            ojo_actual_caso = as_existente.get("ojo") or "OD"
            _, huella_actual = _resolver_lio_propuesto_ojo(as_existente, ojo_guardar, lios_cache=lios_cache)
            chk_existente[f"_lio_calculo_{ojo_guardar}"] = {
                "lio_calculado": es_confirmado,
                "lio_calculado_at": ahora_iso if es_confirmado else None,
                "lio_calculado_por": firmado_por if es_confirmado else None,
                "origen_calculo": "medico",
                "opciones": opciones_dict,
                "lio_propuesto_ref": huella_actual,
                "discrepancia_comercial_clinica": disc,
                "override_quirofano": ov_final,
                "historial_overrides": hist_final,
            }

            if ojo_actual_caso == "AO":
                lio_od = chk_existente.get("_lio_calculo_OD") or {}
                lio_oi = chk_existente.get("_lio_calculo_OI") or {}
                ambos_calculados = bool(lio_od.get("lio_calculado")) and bool(lio_oi.get("lio_calculado"))
                as_lio_confirmado = ambos_calculados if es_confirmado else False
            else:
                as_lio_confirmado = es_confirmado

            as_upd = {
                "checklist_prequirurgico": chk_existente,
                "lio_calculado": as_lio_confirmado,
                "lio_calculado_at": ahora_iso if es_confirmado else None,
                "lio_calculado_por": firmado_por if es_confirmado else None,
                "lio_calculo_opciones": opciones_dict,
                "updated_at": ahora_iso
            }

            # Sanitización estricta para evitar PGRST204 por columnas no existentes en asesorias_quirurgicas
            as_upd_limpio = {k: v for k, v in as_upd.items() if k in COLUMN_KEYS_ASESORIAS_QUIRURGICAS}
            supabase.table("asesorias_quirurgicas").update(as_upd_limpio).eq("id", payload.asesoria_id).execute()

            # Si no venía turno_id explícito pero ya existen turnos activos para ese ojo, mantenerlos sincronizados
            if not payload.turno_id:
                try:
                    t_rel = (
                        supabase.table("turnos_quirofano")
                        .select("id, ojo")
                        .eq("asesoria_id", payload.asesoria_id)
                        .neq("estado", "cancelado")
                        .execute()
                        .data
                        or []
                    )
                    for tr in t_rel:
                        tr_ojo = str(tr.get("ojo") or "").strip().upper()
                        if tr_ojo == ojo_guardar or (ojo_actual_caso != "AO" and tr_ojo in ("", "OD", "OI", "AO")):
                            supabase.table("turnos_quirofano").update(_armar_update_turno_desde_calculo()).eq("id", tr["id"]).execute()
                except Exception as e_tsync:
                    logger.warning(f"Aviso sincronizando turnos vinculados en guardar_calculo_lio: {e_tsync}")

        accion_log = "CALCULO_LIO_CONFIRMADO" if es_confirmado else "CALCULO_LIO_BORRADOR"
        mensaje_log = f"Cálculo de LIO {'confirmado' if es_confirmado else 'guardado como borrador'} ({len(opciones_dict)} opciones) para {payload.ojo or 'OD'} por {firmado_por}"

        log_event(
            nivel="INFO",
            modulo="QUIROFANO",
            accion=accion_log,
            mensaje=mensaje_log,
            detalles={
                "turno_id": payload.turno_id,
                "asesoria_id": payload.asesoria_id,
                "ojo": payload.ojo,
                "opciones_count": len(opciones_dict),
                "confirmado": es_confirmado,
                "firmado_por": firmado_por,
                "operador_auth": user_info.get("email")
            }
        )

        return {
            "success": True,
            "mensaje": "Cálculo de LIO confirmado y sellado exitosamente." if es_confirmado else "Borrador de cálculo de LIO guardado.",
            "lio_calculado": es_confirmado,
            "lio_calculado_at": ahora_iso if es_confirmado else None,
            "lio_calculado_por": firmado_por if es_confirmado else None,
            "origen_calculo": "medico",
            "discrepancia_comercial_clinica": disc,
            "override_quirofano": ov_final,
            "opciones": opciones_dict
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error al guardar cálculo de LIO: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))

class ReabrirCalculoPayload(BaseModel):
    turno_id: Optional[str] = None
    asesoria_id: Optional[str] = None
    usuario: Optional[str] = None
    ojo: Optional[str] = None

@app.post("/api/calculo-lio/reabrir")
def reabrir_calculo_lio_endpoint(payload: ReabrirCalculoPayload, request: Request):
    """
    Reabre un cálculo de LIO confirmado para permitir su rectificación médica.
    Cualquier usuario autenticado del sistema puede reabrirlo, registrando la auditoría.
    """
    try:
        from datetime import datetime, timezone
        ahora_iso = datetime.now(timezone.utc).isoformat()

        user_info = getattr(request.state, "user", None) or {}
        usuario_reapertura = (
            user_info.get("email")
            or payload.usuario
            or "Usuario del Sistema"
        )
        
        upd = {
            "lio_calculado": False,
            "updated_at": ahora_iso
        }
        
        if payload.turno_id:
            supabase.table("turnos_quirofano").update(upd).eq("id", payload.turno_id).execute()
        if payload.asesoria_id:
            as_resp = supabase.table("asesorias_quirurgicas").select("*").eq("id", payload.asesoria_id).execute()
            as_existente = (as_resp.data or [{}])[0]
            ojo_actual_caso = as_existente.get("ojo") or "OD"
            chk_existente = as_existente.get("checklist_prequirurgico") or {}
            if not isinstance(chk_existente, dict):
                chk_existente = {}

            ojo_reabrir = payload.ojo or ojo_actual_caso or "OD"
            if f"_lio_calculo_{ojo_reabrir}" in chk_existente and isinstance(chk_existente[f"_lio_calculo_{ojo_reabrir}"], dict):
                chk_existente[f"_lio_calculo_{ojo_reabrir}"]["lio_calculado"] = False
                chk_existente[f"_lio_calculo_{ojo_reabrir}"]["lio_calculado_at"] = None

            as_upd = {
                "checklist_prequirurgico": chk_existente,
                "lio_calculado": False,
                "updated_at": ahora_iso
            }
            as_upd_limpio = {k: v for k, v in as_upd.items() if k in COLUMN_KEYS_ASESORIAS_QUIRURGICAS}
            supabase.table("asesorias_quirurgicas").update(as_upd_limpio).eq("id", payload.asesoria_id).execute()
            
        log_event(
            nivel="INFO",
            modulo="QUIROFANO",
            accion="CALCULO_LIO_REABIERTO",
            mensaje=f"Cálculo de LIO reabierto para edición ({payload.ojo or 'OD'}) por {usuario_reapertura}",
            detalles={
                "turno_id": payload.turno_id,
                "asesoria_id": payload.asesoria_id,
                "ojo": payload.ojo,
                "reabierto_por": usuario_reapertura
            }
        )
        return {"success": True, "mensaje": "Cálculo reabierto para edición.", "lio_calculado": False}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error al reabrir cálculo de LIO: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))

class ReservarStockPayload(BaseModel):
    reservado: bool = True
    observaciones: Optional[str] = None
    usuario: Optional[str] = None

@app.put("/api/turnos-quirofano/{turno_id}/reservar-stock")
def reservar_stock_lio_endpoint(turno_id: str, payload: ReservarStockPayload):
    """
    Marca o desmarca la reserva física / consignación del lente intraocular en Quirófano.
    """
    try:
        from datetime import datetime, timezone
        ahora_iso = datetime.now(timezone.utc).isoformat() if payload.reservado else None

        upd = {
            "lio_stock_reservado": payload.reservado,
            "lio_stock_reservado_at": ahora_iso,
            "lio_stock_observaciones": payload.observaciones or "",
            "updated_at": "now()"
        }

        res = supabase.table("turnos_quirofano").update(upd).eq("id", turno_id).execute()
        if not res.data:
            raise HTTPException(status_code=404, detail="Turno no encontrado")

        log_event(
            nivel="INFO",
            modulo="QUIROFANO",
            accion="RESERVA_STOCK_LIO",
            mensaje=f"Stock de LIO {'reservado' if payload.reservado else 'desmarcado'} para turno #{turno_id}",
            detalles={"turno_id": turno_id, "reservado": payload.reservado, "usuario": payload.usuario}
        )

        return {"success": True, "turno": res.data[0]}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error reservando stock de LIO para turno {turno_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

# ====================================================================
# ENDPOINTS HISTORIA CLÍNICA OFTALMOLÓGICA INTEGRAL
# ====================================================================
from app.services.historia_oftalmo_service import HistoriaOftalmoService, ConflictError
import asyncio
from collections import defaultdict
import time as _time_mod

_DICTADO_RATE_LIMIT: Dict[str, List[float]] = defaultdict(list)

@app.get("/api/oftalmo/historia/{paciente_id}")
def get_historia_oftalmo_endpoint(paciente_id: str):
    """Obtiene la historia clínica oftalmológica completa con visitas, estudios y recetas."""
    try:
        return HistoriaOftalmoService.get_or_create_historia(paciente_id)
    except ValueError as ve:
        raise HTTPException(status_code=404, detail=str(ve))
    except Exception as e:
        logger.error(f"Error al obtener historia oftalmológica para {paciente_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.put("/api/oftalmo/historia/{paciente_id}/antecedentes")
@app.put("/api/oftalmo/{paciente_id}/antecedentes")
def save_antecedentes_oftalmo_endpoint(
    paciente_id: str,
    payload: Dict[str, Any] = Body(...),
    current_user: Optional[Dict[str, Any]] = Depends(get_optional_user),
):
    """Guarda los antecedentes oculares, generales, medicación y alergias fijos (y filiación solo con pacientes:editar)."""
    try:
        return HistoriaOftalmoService.save_antecedentes(paciente_id, payload, user_payload=current_user)
    except PermissionError as pe:
        raise HTTPException(status_code=403, detail=str(pe))
    except Exception as e:
        logger.error(f"Error guardando antecedentes oftalmológicos para {paciente_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/oftalmo/consultas/{paciente_id}")
@app.post("/api/oftalmo/{paciente_id}/consultas")
def save_consulta_oftalmo_endpoint(
    paciente_id: str,
    request: Request,
    payload: Dict[str, Any] = Body(...),
    current_user: Optional[Dict[str, Any]] = Depends(get_optional_user)
):
    """Guarda o actualiza una consulta o control postoperatorio con cálculos automáticos."""
    try:
        ip = request.client.host if request.client else None
        ua = request.headers.get("user-agent")
        return HistoriaOftalmoService.save_consulta(
            paciente_id,
            payload,
            user_payload=current_user,
            ip_address=ip,
            user_agent=ua,
        )
    except PermissionError as pe:
        raise HTTPException(status_code=401, detail=str(pe))
    except ConflictError as ce:
        raise HTTPException(status_code=409, detail=str(ce))
    except ValueError as ve:
        raise HTTPException(status_code=403, detail=str(ve))
    except Exception as e:
        logger.error(f"Error guardando consulta oftalmológica para {paciente_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.delete("/api/oftalmo/consultas/{consulta_id}")
def delete_consulta_oftalmo_endpoint(
    consulta_id: str,
    request: Request,
    current_user: Optional[Dict[str, Any]] = Depends(get_optional_user)
):
    """Elimina una consulta oftalmológica (solo si está en borrador DRAFT)."""
    try:
        ip = request.client.host if request.client else None
        ua = request.headers.get("user-agent")
        return HistoriaOftalmoService.delete_consulta(consulta_id, user_payload=current_user, ip_address=ip, user_agent=ua)
    except ValueError as ve:
        raise HTTPException(status_code=403, detail=str(ve))
    except Exception as e:
        logger.error(f"Error eliminando consulta oftalmológica {consulta_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/oftalmo/consultas/{consulta_id}/firmar")
async def firmar_consulta_oftalmo_endpoint(
    consulta_id: str,
    request: Request,
    payload: Dict[str, Any] = Body(default={}),
    current_user: Optional[Dict[str, Any]] = Depends(get_optional_user)
):
    """
    Firma electrónicamente y bloquea de forma inmutable una consulta médica (Leyes 26.529 y 27.553).
    Genera un hash SHA-256 canónico e inyecta sincrónicamente en Geclisa en 1 solo clic.
    """
    try:
        ip = request.client.host if request.client else None
        ua = request.headers.get("user-agent")
        prof_override = payload.get("profesional")
        res = HistoriaOftalmoService.sign_consulta(
            consulta_id=consulta_id,
            user_payload=current_user,
            profesional_override=prof_override,
            ip_address=ip,
            user_agent=ua
        )
        geclisa_res = res.get("geclisa_result") or {}
        cons = res.get("consulta") or {}
        return {
            **res,
            "grace_until": cons.get("grace_until"),
            "geclisa_sincronizado": bool(geclisa_res.get("success")),
            "geclisa_hc_id": geclisa_res.get("geclisa_hc_id") or cons.get("geclisa_hc_id"),
            "geclisa_error": None if geclisa_res.get("success") else (geclisa_res.get("error") or geclisa_res.get("motivo")),
        }
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception as e:
        logger.error(f"Error firmando consulta {consulta_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/oftalmo/consultas/{consulta_id}/enmiendas")
async def agregar_enmienda_consulta_endpoint(
    consulta_id: str,
    request: Request,
    payload: Dict[str, Any] = Body(...),
    current_user: Optional[Dict[str, Any]] = Depends(get_optional_user)
):
    """
    Registra una adenda/enmienda formal foliada según Ley 26.529 Art. 15 (Salvado de Errores).
    """
    try:
        motivo = payload.get("motivo_enmienda") or payload.get("motivo") or ""
        texto = payload.get("texto_adenda") or payload.get("texto") or ""
        if not motivo or not texto:
            raise HTTPException(status_code=400, detail="El motivo de enmienda y el texto de la adenda son obligatorios.")

        ip = request.client.host if request.client else None
        ua = request.headers.get("user-agent")
        return HistoriaOftalmoService.add_enmienda(
            consulta_id=consulta_id,
            motivo_enmienda=motivo,
            texto_adenda=texto,
            user_payload=current_user,
            ip_address=ip,
            user_agent=ua
        )
    except HTTPException:
        raise
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception as e:
        logger.error(f"Error registrando enmienda para consulta {consulta_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/oftalmo/consultas/{consulta_id}/enmiendas")
def get_enmiendas_consulta_endpoint(consulta_id: str):
    """Obtiene el historial de enmiendas/adendas foliadas de una consulta."""
    try:
        return HistoriaOftalmoService.get_enmiendas(consulta_id)
    except Exception as e:
        logger.error(f"Error obteniendo enmiendas para consulta {consulta_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/oftalmo/audit-logs/{paciente_id}")
def get_hce_audit_logs_endpoint(paciente_id: str, limit: int = 50):
    """Obtiene el historial inmutable de auditoría de HCE para un paciente (Ley 25.326)."""
    try:
        return HistoriaOftalmoService.get_audit_logs(paciente_id, limit=limit)
    except Exception as e:
        logger.error(f"Error obteniendo audit logs para paciente {paciente_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

# ====================================================================
# FASE 3: ENDPOINTS WHATSAPP TRANSACCIONAL, WORKLIST Y LINKS EFÍMEROS
# ====================================================================

@app.post("/api/oftalmo/consultas/{consulta_id}/despachar-whatsapp")
async def despachar_resumen_whatsapp_endpoint(
    consulta_id: str,
    request: Request,
    payload: Dict[str, Any] = Body(...),
    current_user: Optional[Dict[str, Any]] = Depends(get_optional_user)
):
    """
    Despacha el resumen de la consulta directamente al WhatsApp del paciente vía Meta Cloud API
    y lo registra automáticamente en el historial de la conversación en CRM.
    """
    try:
        paciente_id = payload.get("paciente_id")
        texto = payload.get("texto") or payload.get("mensaje") or ""
        if not paciente_id or not texto:
            raise HTTPException(status_code=400, detail="Se requiere paciente_id y el texto del resumen.")

        ip = request.client.host if request.client else None
        ua = request.headers.get("user-agent")
        return await HistoriaOftalmoService.despachar_resumen_whatsapp(
            paciente_id=paciente_id,
            consulta_id=consulta_id,
            texto_mensaje=texto,
            user_payload=current_user,
            ip_address=ip,
            user_agent=ua
        )
    except HTTPException:
        raise
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception as e:
        logger.error(f"Error despachando resumen WhatsApp: {e}")
        raise HTTPException(status_code=500, detail=str(e))

# ====================================================================
# PESTAÑA CONVERSACIÓN HCE: WHATSAPP TRANSACCIONAL CLÍNICO & AUDITORÍA
# ====================================================================

@app.get("/api/oftalmo/pacientes/{paciente_id}/mensajes-hce")
@app.get("/api/oftalmo/{paciente_id}/mensajes-hce")
def get_mensajes_hce_endpoint(paciente_id: str):
    """
    Obtiene el historial de comunicaciones asistenciales transaccionales de la HCE para un paciente.
    Filtra estrictamente los mensajes de origen clínico/asistencial (resúmenes, indicaciones, videos, avisos).
    """
    try:
        return HistoriaOftalmoService.get_mensajes_hce(paciente_id=paciente_id)
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception as e:
        logger.error(f"Error obteniendo mensajes HCE de paciente {paciente_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/oftalmo/pacientes/{paciente_id}/enviar-comunicacion-hce")
@app.post("/api/oftalmo/{paciente_id}/enviar-comunicacion-hce")
@app.post("/api/oftalmo/pacientes/{paciente_id}/despachar-comunicacion")
async def enviar_comunicacion_hce_endpoint(
    paciente_id: str,
    request: Request,
    payload: Dict[str, Any] = Body(...),
    current_user: Optional[Dict[str, Any]] = Depends(get_optional_user)
):
    """
    Despacha una comunicación clínica asistencial desde la HCE (Línea 2 de Estudios / Transaccional Informativa).
    Permite enviar mensajes libres (dentro de ventana de 24h) o mediante plantillas oficiales UTILITY
    (como 'recordatorio_cirugia_preparacion_v1', 'comunicacion_asistencial_paciente_v1', 'confirmacion_consentimiento_quirurgico_v1', etc.).
    Soporta components estructurados de Meta, variables_personalizadas y texto_libre_adicional para notas/consejos médicos.
    """
    try:
        template_name = payload.get("template_name")
        tipo_comunicacion = payload.get("tipo_comunicacion") or ("template_hce" if template_name else "aviso_asistencial")
        texto = payload.get("texto") or payload.get("mensaje") or ""
        components = payload.get("components")
        texto_libre_adicional = payload.get("texto_libre_adicional")
        variables_personalizadas = payload.get("variables_personalizadas") or payload.get("variables")

        if not texto and not template_name:
            raise HTTPException(status_code=400, detail="Se requiere especificar el contenido de texto ('texto') o una plantilla ('template_name').")

        video_url = payload.get("video_url")
        cirujano_nombre = payload.get("cirujano_nombre") or payload.get("medico_nombre")
        medico_nombre = payload.get("medico_nombre") or payload.get("cirujano_nombre")
        fecha_cirugia = payload.get("fecha_cirugia")

        ip = request.client.host if request.client else None
        ua = request.headers.get("user-agent")

        return await HistoriaOftalmoService.despachar_comunicacion_hce(
            paciente_id=paciente_id,
            tipo_comunicacion=tipo_comunicacion,
            texto=texto,
            template_name=template_name,
            components=components,
            texto_libre_adicional=texto_libre_adicional,
            variables_personalizadas=variables_personalizadas,
            video_url=video_url,
            cirujano_nombre=cirujano_nombre,
            medico_nombre=medico_nombre,
            fecha_cirugia=fecha_cirugia,
            user_payload=current_user,
            ip_address=ip,
            user_agent=ua
        )
    except HTTPException:
        raise
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception as e:
        logger.error(f"Error despachando comunicación HCE para paciente {paciente_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/oftalmo/comunicacion-plantillas")
def get_comunicacion_plantillas_endpoint():
    """
    Obtiene el catálogo de plantillas y modelos asistenciales rápidos para la pestaña Conversación HCE.
    """
    try:
        return HistoriaOftalmoService.get_plantillas_comunicacion()
    except Exception as e:
        logger.error(f"Error obteniendo plantillas de comunicación asistencial: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/oftalmo/estudios/{estudio_id}/crear-token-descarga")
async def crear_token_descarga_estudio_endpoint(
    estudio_id: str,
    payload: Dict[str, Any] = Body(default={}),
    current_user: Optional[Dict[str, Any]] = Depends(get_optional_user)
):
    """
    Genera un token de descarga efímero (TTL 72 hs) con validación de DNI para un estudio médico.
    """
    try:
        ttl = int(payload.get("ttl_horas", 72))
        return HistoriaOftalmoService.crear_token_descarga_estudio(estudio_id=estudio_id, ttl_horas=ttl, user_payload=current_user)
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception as e:
        logger.error(f"Error generando token de descarga para estudio {estudio_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/oftalmo/estudios/descargar/{token}")
async def descargar_estudio_token_endpoint(token: str, dni: Optional[str] = None):
    """
    Descarga segura de estudio médico mediante token efímero y validación de últimos 4 dígitos de DNI (Ley 25.326).
    """
    try:
        if dni:
            data = HistoriaOftalmoService.validar_y_obtener_estudio_token(token_hash=token, dni_last4_input=dni)
            archivo_url = data.get("archivo_url")
            if not archivo_url:
                raise HTTPException(status_code=404, detail="Archivo no encontrado.")
            return RedirectResponse(url=archivo_url)

        html_content = f"""
        <!DOCTYPE html>
        <html lang="es">
        <head>
          <meta charset="UTF-8">
          <meta name="viewport" content="width=device-width, initial-scale=1.0">
          <title>Descarga Segura de Estudio Oftalmológico</title>
          <script src="https://cdn.tailwindcss.com"></script>
        </head>
        <body class="bg-slate-50 min-h-screen flex items-center justify-center p-4 font-sans text-slate-800">
          <div class="bg-white max-w-md w-full rounded-2xl shadow-xl border border-slate-200 overflow-hidden">
            <div class="bg-gradient-to-r from-teal-700 to-cyan-800 text-white p-6 text-center">
              <h1 class="text-xl font-bold tracking-wide">Centro Oftalmológico</h1>
              <p class="text-xs text-teal-100 mt-1">Portal de Entrega Segura de Estudios Médicos</p>
            </div>
            <div class="p-6 space-y-4">
              <div class="bg-amber-50 border border-amber-200 rounded-lg p-3 text-xs text-amber-900 leading-relaxed">
                Por disposiciones de la Ley de Protección de Datos Personales (Ley 25.326), ingrese los <strong>últimos 4 dígitos de su DNI</strong> para acceder al informe.
              </div>
              <form method="GET" action="" class="space-y-4">
                <div>
                  <label class="block text-xs font-bold text-slate-700 mb-1">Últimos 4 dígitos del DNI</label>
                  <input type="text" name="dni" maxlength="4" pattern="[0-9]{{4}}" required autofocus placeholder="Ej: 6799"
                    class="w-full text-center tracking-widest text-lg font-bold border border-slate-300 rounded-lg py-2.5 focus:border-teal-600 focus:outline-none focus:ring-2 focus:ring-teal-500/20" />
                </div>
                <button type="submit" class="w-full bg-teal-700 hover:bg-teal-800 text-white font-bold py-2.5 rounded-lg text-sm shadow-md transition-colors">
                  Validar y Descargar Estudio
                </button>
              </form>
              <div class="text-[10px] text-center text-slate-400">
                Enlace seguro con cifrado y expiración a las 72 hs de su emisión.
              </div>
            </div>
          </div>
        </body>
        </html>
        """
        return HTMLResponse(content=html_content)
    except ValueError as ve:
        return HTMLResponse(content=f"""
        <!DOCTYPE html>
        <html lang="es"><head><meta charset="UTF-8"><title>Acceso no disponible</title><script src="https://cdn.tailwindcss.com"></script></head>
        <body class="bg-slate-50 min-h-screen flex items-center justify-center p-4 font-sans text-slate-800">
          <div class="bg-white max-w-md w-full rounded-2xl shadow-xl border border-red-200 p-6 text-center space-y-3">
            <div class="text-red-600 font-bold text-lg">Aviso de Seguridad</div>
            <p class="text-xs text-slate-600">{str(ve)}</p>
            <a href="javascript:history.back()" class="inline-block px-4 py-2 bg-slate-100 hover:bg-slate-200 text-slate-700 rounded-lg text-xs font-bold">Volver a intentar</a>
          </div>
        </body></html>
        """, status_code=400)
    except Exception as e:
        logger.error(f"Error descargando estudio con token {token}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/oftalmo/worklist-estudios")
def get_worklist_estudios_endpoint(estado: str = "PENDIENTE", limit: int = 50):
    """Obtiene la lista de trabajo (Worklist) de estudios complementarios solicitados."""
    try:
        return HistoriaOftalmoService.get_worklist_estudios(estado=estado, limit=limit)
    except Exception as e:
        logger.error(f"Error obteniendo worklist de estudios: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/oftalmo/worklist-estudios/{pedido_id}/completar")
def completar_pedido_worklist_endpoint(
    pedido_id: str,
    payload: Dict[str, Any] = Body(...),
    current_user: Optional[Dict[str, Any]] = Depends(get_optional_user)
):
    """Marca un pedido de estudio como completado y opcionalmente notifica al paciente con link seguro."""
    try:
        estudio_id = payload.get("estudio_id")
        if not estudio_id:
            raise HTTPException(status_code=400, detail="Se requiere el ID del estudio generado.")
        notif = payload.get("notificar_whatsapp", True)
        return HistoriaOftalmoService.completar_pedido_worklist(
            pedido_id=pedido_id,
            estudio_id=estudio_id,
            user_payload=current_user,
            notificar_whatsapp=notif
        )
    except Exception as e:
        logger.error(f"Error completando pedido en worklist: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/oftalmo/consultas/{consulta_id}/sincronizar-geclisa")
def sincronizar_consulta_geclisa_endpoint(
    consulta_id: str,
    current_user: Optional[Dict[str, Any]] = Depends(get_optional_user)
):
    """Inyecta la consulta como evolución de texto libre en la Historia Clínica nativa de Geclisa."""
    try:
        res = HistoriaOftalmoService.sincronizar_con_geclisa(consulta_id, usuario_actual=current_user)
        if not res.get("success"):
            err_msg = res.get("error") or res.get("motivo") or "Error al sincronizar con Geclisa"
            raise HTTPException(status_code=int(res.get("status_code") or 400), detail=err_msg)
        return res
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error sincronizando consulta {consulta_id} con Geclisa: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/oftalmo/consultas/{consulta_id}/validar-geclisa")
def validar_consulta_geclisa_endpoint(consulta_id: str):
    """Consulta en tiempo real a Geclisa si la evolución asociada permite edición o eliminación."""
    try:
        c_res = supabase.table("consultas_oftalmo").select("id, geclisa_hc_id").eq("id", consulta_id).limit(1).execute()
        if not c_res.data:
            raise HTTPException(status_code=404, detail="Consulta no encontrada")
        ghc_id = c_res.data[0].get("geclisa_hc_id")
        if not ghc_id:
            return {"permitido": True, "sincronizado": False}
        geclisa = GeclisaClient()
        return geclisa.validar_editar_eliminar_hc(int(ghc_id))
    except Exception as e:
        logger.error(f"Error validando consulta {consulta_id} en Geclisa: {e}")
        return {"permitido": True, "error": str(e)}

@app.get("/api/oftalmo/pacientes/{paciente_id}/quirofano")
def obtener_quirofano_paciente_hce(
    paciente_id: str,
    current_user: Dict[str, Any] = Depends(get_current_user),
):
    """Retorna turnos quirúrgicos y asesorías sin turno del paciente ordenados de más reciente a más antiguo."""
    try:
        turnos_raw = get_turnos_quirofano(paciente_id=paciente_id, incluir_cancelados=True) or []
        asesorias_raw = get_asesorias_by_paciente(paciente_id) or []

        turnos = sorted(
            turnos_raw,
            key=lambda t: (str(t.get("fecha_cirugia") or ""), str(t.get("hora_inicio") or "")),
            reverse=True,
        )
        for t in turnos:
            as_rel = t.get("asesorias_quirurgicas") or {}
            ck = as_rel.get("checklist_prequirurgico") if isinstance(as_rel.get("checklist_prequirurgico"), dict) else {}
            ojo_t = str(t.get("ojo") or "OD").strip().upper()
            nodo_t = ck.get(f"_lio_calculo_{ojo_t}") if ojo_t in ("OD", "OI") else None
            resolved_t = resolve_effective_lio(nodo_t, fallback=t)
            t.update(resolved_t["effective_lens"])
            t["lio_calculado"] = resolved_t["lio_calculado"]
            t["estado_lio"] = resolved_t["estado_lio"]
            t["lio_calculado_por"] = resolved_t["lio_calculado_por"]
            t["lio_calculado_at"] = resolved_t["lio_calculado_at"]
            t["lio_formula"] = resolved_t["lio_formula"]
            t["lio_target_refractivo"] = resolved_t["lio_target_refractivo"]
            t["override_quirofano"] = resolved_t["override_quirofano"]

        asesoria_ids_con_turno = {str(t.get("asesoria_id")) for t in turnos if t.get("asesoria_id")}
        asesorias_sin_turno = [
            a for a in asesorias_raw
            if str(a.get("id") or "") not in asesoria_ids_con_turno
        ]
        asesorias_sin_turno.sort(
            key=lambda a: str(a.get("fecha_definitiva_cirugia") or a.get("created_at") or ""),
            reverse=True,
        )
        for a in asesorias_sin_turno:
            ck = a.get("checklist_prequirurgico") if isinstance(a.get("checklist_prequirurgico"), dict) else {}
            ojo_a = str(a.get("ojo") or "OD").strip().upper()
            ojos_a = ["OD", "OI"] if ojo_a == "AO" else ([ojo_a] if ojo_a in ("OD", "OI") else ["OD"])
            resumen_ojos = {}
            for oj in ojos_a:
                res_oj = resolve_effective_lio(ck.get(f"_lio_calculo_{oj}"), fallback=a if ojo_a != "AO" else None)
                resumen_ojos[oj] = {
                    **res_oj["effective_lens"],
                    "lio_calculado": res_oj["lio_calculado"],
                    "estado_lio": res_oj["estado_lio"],
                    "lio_calculado_por": res_oj["lio_calculado_por"],
                    "lio_calculado_at": res_oj["lio_calculado_at"],
                    "lio_formula": res_oj["lio_formula"],
                    "lio_target_refractivo": res_oj["lio_target_refractivo"],
                    "override_quirofano": res_oj["override_quirofano"],
                }
            a["lio_por_ojo"] = resumen_ojos
            first_oj = resumen_ojos.get(ojos_a[0]) or {}
            a["estado_lio"] = first_oj.get("estado_lio", "pendiente")
            a["lio_calculado"] = all(v.get("lio_calculado") for v in resumen_ojos.values())
            a["override_quirofano"] = first_oj.get("override_quirofano") or {"activo": False}

        cirugias_completadas = [
            {
                "turno_id": t.get("id"),
                "fecha_cx": t.get("fecha_cirugia") or "",
                "ojo": t.get("ojo") or "OD",
                "cx_realizada": t.get("practica_nombre") or (t.get("asesorias_quirurgicas") or {}).get("practica_nombre") or "",
                "cirujano_nombre": t.get("cirujano_nombre") or "",
                "estado": t.get("estado") or "",
            }
            for t in turnos
            if str(t.get("estado") or "").lower() == "operado" or bool(t.get("parte_quirurgico_pdf_url"))
        ]

        return {
            "success": True,
            "paciente_id": paciente_id,
            "turnos": turnos,
            "asesorias_sin_turno": asesorias_sin_turno,
            "cirugias_completadas": cirugias_completadas,
        }
    except Exception as e:
        logger.error(f"Error obteniendo datos quirúrgicos HCE para paciente {paciente_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/oftalmo/ocr-ticket")
async def ocr_ticket_endpoint(request: Request):
    """
    Procesa un ticket de autorefractometría/queratometría/tonometría con Gemini Flash.
    Soporta:
    - JSON: { "image_base64": "...", "mime_type": "image/jpeg" }
    - JSON: { "raw_text": "..." }
    - Multipart/form-data: archivo en campo 'file'
    """
    import base64
    from app.services.ocr_ticket_service import OcrTicketService

    try:
        content_type = request.headers.get("content-type", "")
        if "multipart/form-data" in content_type:
            form = await request.form()
            upload = form.get("file")
            if not upload:
                raise HTTPException(status_code=400, detail="No se incluyó ningún archivo en la petición.")
            image_bytes = await upload.read()
            mime_type = upload.content_type or "image/jpeg"
            return OcrTicketService.procesar_ticket_imagen(image_bytes, mime_type=mime_type)

        body = await request.json()
        image_base64 = body.get("image_base64")
        if image_base64:
            mime_type = body.get("mime_type", "image/jpeg")
            if "," in image_base64 and "data:" in image_base64:
                header_part, image_base64 = image_base64.split(",", 1)
                if "image/png" in header_part:
                    mime_type = "image/png"
                elif "image/webp" in header_part:
                    mime_type = "image/webp"
                elif "image/jpeg" in header_part or "image/jpg" in header_part:
                    mime_type = "image/jpeg"

            image_bytes = base64.b64decode(image_base64)
            return OcrTicketService.procesar_ticket_imagen(image_bytes, mime_type=mime_type)

        raw_text = body.get("raw_text") or body.get("text")
        if raw_text:
            return OcrTicketService.procesar_ticket_texto(raw_text)

        raise HTTPException(status_code=400, detail="Debe proporcionar 'image_base64', 'raw_text' o un archivo en 'file'.")
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error procesando OCR de ticket con Gemini Flash: {e}")
        raise HTTPException(status_code=500, detail=f"Error en lectura de ticket: {str(e)}")

@app.post("/api/oftalmo/estudios/{paciente_id}")
@app.post("/api/oftalmo/{paciente_id}/estudios")
def add_estudio_oftalmo_endpoint(paciente_id: str, payload: Dict[str, Any] = Body(...)):
    """Registra un estudio complementario oftalmológico (Pentacam, OCT, Topografía, etc.)."""
    try:
        return HistoriaOftalmoService.add_estudio(paciente_id, payload)
    except Exception as e:
        logger.error(f"Error guardando estudio para {paciente_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.delete("/api/oftalmo/estudios/{estudio_id}")
def delete_estudio_oftalmo_endpoint(estudio_id: str):
    """Elimina un estudio complementario."""
    try:
        return HistoriaOftalmoService.delete_estudio(estudio_id)
    except Exception as e:
        logger.error(f"Error eliminando estudio {estudio_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/oftalmo/{paciente_id}/recetas-anteojos")
@app.post("/api/oftalmo/recetas-anteojos/{paciente_id}")
def save_receta_anteojos_endpoint(paciente_id: str, payload: Dict[str, Any] = Body(...)):
    """Guarda o actualiza una receta de anteojos."""
    try:
        return HistoriaOftalmoService.save_receta_anteojos(paciente_id, payload)
    except Exception as e:
        logger.error(f"Error guardando receta de anteojos para {paciente_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.delete("/api/oftalmo/recetas-anteojos/{receta_id}")
def delete_receta_anteojos_endpoint(receta_id: str):
    """Elimina una receta de anteojos."""
    try:
        return HistoriaOftalmoService.delete_receta_anteojos(receta_id)
    except Exception as e:
        logger.error(f"Error eliminando receta de anteojos {receta_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/oftalmo/{paciente_id}/recetas-farmacos")
@app.post("/api/oftalmo/recetas-farmacos/{paciente_id}")
def save_receta_farmacos_endpoint(paciente_id: str, payload: Dict[str, Any] = Body(...)):
    """Guarda o actualiza una receta farmacológica (Rp)."""
    try:
        return HistoriaOftalmoService.save_receta_farmacos(paciente_id, payload)
    except Exception as e:
        logger.error(f"Error guardando receta farmacológica para {paciente_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.delete("/api/oftalmo/recetas-farmacos/{receta_id}")
def delete_receta_farmacos_endpoint(receta_id: str):
    """Elimina una receta farmacológica."""
    try:
        return HistoriaOftalmoService.delete_receta_farmacos(receta_id)
    except Exception as e:
        logger.error(f"Error eliminando receta farmacológica {receta_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/oftalmo/{paciente_id}/pedidos-estudios")
@app.post("/api/oftalmo/pedidos-estudios/{paciente_id}")
def save_pedidos_estudios_endpoint(
    paciente_id: str,
    request: Request,
    payload: Union[List[Dict[str, Any]], Dict[str, Any]] = Body(...),
    current_user: Dict[str, Any] = Depends(get_current_user),
):
    """Guarda una o varias solicitudes de estudios complementarios (solo médicos habilitados; no médicos -> Bandeja de Firma)."""
    try:
        from app.auth import resolve_authenticated_physician
        try:
            resolve_authenticated_physician(request)
        except HTTPException as auth_exc:
            if auth_exc.status_code == 403:
                raise HTTPException(
                    status_code=403,
                    detail="Solo médicos habilitados pueden emitir pedidos de estudios directamente. Creá un borrador vía POST /api/prescripciones/borradores (tipo='pedido_estudios') para la Bandeja de Firma Médica.",
                )
            raise
        return HistoriaOftalmoService.save_pedidos_estudios(paciente_id, payload, user_payload=current_user)
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error guardando pedidos de estudios para {paciente_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.delete("/api/oftalmo/pedidos-estudios/{lote_o_id}")
def delete_pedidos_estudios_endpoint(
    lote_o_id: str,
    current_user: Dict[str, Any] = Depends(get_current_user),
):
    """Elimina pedidos de estudios por ID o por lote agrupado."""
    try:
        return HistoriaOftalmoService.delete_pedidos_estudios(lote_o_id)
    except Exception as e:
        logger.error(f"Error eliminando pedidos de estudios {lote_o_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


class PdfResumenHcRequest(BaseModel):
    secciones_resumen: Optional[List[str]] = None


_TRACK_B_READ_PERMS = [
    ("historias_clinicas", "ver"),
    ("mis-pacientes", "ver"),
    ("pacientes", "ver"),
]


@app.post("/api/oftalmo/{paciente_id}/pdf-evolucion/{consulta_id}")
def exportar_evolucion_hc_pdf_endpoint(
    paciente_id: str,
    consulta_id: str,
    request: Request,
):
    """Genera PDF Track B de una evolución oftalmológica con marco visual compartido y foliado (Ley 26.529)."""
    from app.auth import resolve_authenticated_rbac_actor
    from app.services.indicaciones_pdf_service import generar_pdf_evolucion_hc

    actor = resolve_authenticated_rbac_actor(request, allowed_permissions=_TRACK_B_READ_PERMS, allow_admin_bypass=True)
    if not is_valid_uuid(paciente_id) or not is_valid_uuid(consulta_id):
        raise HTTPException(status_code=422, detail="paciente_id y consulta_id deben ser UUID válidos.")
    if not supabase:
        raise HTTPException(status_code=500, detail="Base de datos no disponible.")

    pac_res = supabase.table("pacientes").select("*").eq("id", paciente_id).limit(1).execute()
    if not pac_res.data:
        raise HTTPException(status_code=404, detail="Paciente no encontrado.")

    con_res = (
        supabase.table("consultas_oftalmo")
        .select("*")
        .eq("id", consulta_id)
        .eq("paciente_id", paciente_id)
        .limit(1)
        .execute()
    )
    if not con_res.data:
        raise HTTPException(status_code=404, detail="Evolución no encontrada para este paciente.")

    HistoriaOftalmoService.registrar_audit_log(
        paciente_id=paciente_id,
        entidad="consulta_oftalmo",
        entidad_id=consulta_id,
        accion="EXPORTAR_HC_PDF",
        usuario_id=actor.usuario_perfil_id,
        usuario_nombre=actor.nombre_completo,
        detalles={"tipo": "evolucion"},
    )

    pdf_bytes = generar_pdf_evolucion_hc(pac_res.data[0], con_res.data[0])
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'inline; filename="evolucion_hc_{consulta_id[:8]}.pdf"',
            "Cache-Control": "no-store",
        },
    )


@app.post("/api/oftalmo/{paciente_id}/pdf-resumen-hc")
def exportar_resumen_hc_pdf_endpoint(
    paciente_id: str,
    request: Request,
    payload: PdfResumenHcRequest = Body(default=PdfResumenHcRequest()),
):
    """Genera PDF Track B de Resumen Cronológico de HC filtrado por `secciones_resumen` (Ley 26.529)."""
    from app.auth import resolve_authenticated_rbac_actor
    from app.services.indicaciones_pdf_service import generar_pdf_resumen_hc

    actor = resolve_authenticated_rbac_actor(request, allowed_permissions=_TRACK_B_READ_PERMS, allow_admin_bypass=True)
    if not is_valid_uuid(paciente_id):
        raise HTTPException(status_code=422, detail="paciente_id debe ser un UUID válido.")
    if not supabase:
        raise HTTPException(status_code=500, detail="Base de datos no disponible.")

    pac_res = supabase.table("pacientes").select("*").eq("id", paciente_id).limit(1).execute()
    if not pac_res.data:
        raise HTTPException(status_code=404, detail="Paciente no encontrado.")

    con_res = (
        supabase.table("consultas_oftalmo")
        .select("*")
        .eq("paciente_id", paciente_id)
        .order("fecha")
        .execute()
    )
    secciones = payload.secciones_resumen if payload else None

    HistoriaOftalmoService.registrar_audit_log(
        paciente_id=paciente_id,
        entidad="historia_clinica",
        entidad_id=paciente_id,
        accion="EXPORTAR_HC_PDF",
        usuario_id=actor.usuario_perfil_id,
        usuario_nombre=actor.nombre_completo,
        detalles={"tipo": "resumen_hc", "secciones_resumen": secciones},
    )

    pdf_bytes = generar_pdf_resumen_hc(pac_res.data[0], con_res.data or [], secciones_resumen=secciones)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'inline; filename="resumen_hc_{paciente_id[:8]}.pdf"',
            "Cache-Control": "no-store",
        },
    )


@app.get("/api/oftalmo/pedidos-estudios/lote/{lote_id}/pdf")
def get_pedidos_estudios_lote_pdf_endpoint(
    lote_id: str,
    current_user: Dict[str, Any] = Depends(get_current_user),
):
    """Genera y retorna el PDF multipágina A5 apaisada para un lote de pedidos de estudios."""
    try:
        pdf_bytes, filename, _, _, _ = HistoriaOftalmoService.generar_pdf_lote_estudios(lote_id)
        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={"Content-Disposition": f'inline; filename="{filename}"'},
        )
    except ValueError as ve:
        raise HTTPException(status_code=404, detail=str(ve))
    except Exception as e:
        logger.error(f"Error generando PDF lote {lote_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/oftalmo/pedidos-estudios/lote/{lote_id}/reenviar-whatsapp")
def reenviar_pedidos_estudios_whatsapp_endpoint(
    lote_id: str,
    payload: Dict[str, Any] = Body(default={}),
    current_user: Dict[str, Any] = Depends(get_current_user),
):
    """Reenvía el PDF multipágina A5 de un lote de pedidos de estudios por WhatsApp."""
    try:
        telefono = payload.get("telefono_confirmado") or payload.get("telefono")
        return HistoriaOftalmoService.enviar_lote_estudios_whatsapp(
            lote_id=lote_id,
            telefono_override=telefono,
            user_payload=current_user,
        )
    except Exception as e:
        logger.error(f"Error reenviando WhatsApp lote {lote_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/oftalmo/pedidos-estudios/lote/{lote_id}/sincronizar-geclisa")
def sincronizar_pedidos_estudios_geclisa_endpoint(
    lote_id: str,
    current_user: Dict[str, Any] = Depends(get_current_user),
):
    """Sincroniza o reintenta la inserción de cada estudio del lote en Indicaciones Médicas de Geclisa."""
    try:
        return HistoriaOftalmoService.sincronizar_lote_estudios_geclisa(
            lote_id=lote_id,
            user_payload=current_user,
        )
    except Exception as e:
        logger.error(f"Error sincronizando lote {lote_id} con Geclisa: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/oftalmo/estudios-config/efectivos")
def get_estudios_config_efectivos_endpoint(current_user: Dict[str, Any] = Depends(get_current_user)):
    """Retorna el catálogo maestro activo y los packs efectivos para el prestador logueado."""
    try:
        uid = current_user.get("user_id") or current_user.get("id")
        return HistoriaOftalmoService.get_estudios_config_efectivos(str(uid) if uid else None)
    except Exception as e:
        logger.error(f"Error obteniendo configuración efectiva de estudios: {e}")
        raise HTTPException(status_code=500, detail=str(e))


def _require_strict_admin(current_user: Dict[str, Any]) -> str:
    uid = str(current_user.get("user_id") or current_user.get("id") or "")
    if not HistoriaOftalmoService._is_strict_admin(uid):
        raise HTTPException(status_code=403, detail="Solo los administradores pueden configurar el catálogo y packs de estudios.")
    return uid


@app.get("/api/oftalmo/estudios-config/admin")
def get_estudios_config_admin_endpoint(current_user: Dict[str, Any] = Depends(get_current_user)):
    """Retorna todo el catálogo maestro, packs por prestador y perfiles médicos (solo admin)."""
    _require_strict_admin(current_user)
    try:
        return HistoriaOftalmoService.get_estudios_config_admin()
    except Exception as e:
        logger.error(f"Error obteniendo configuración admin de estudios: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.put("/api/oftalmo/estudios-config/maestro")
def save_estudios_maestro_endpoint(
    payload: Dict[str, Any] = Body(...),
    current_user: Dict[str, Any] = Depends(get_current_user),
):
    """Guarda el catálogo maestro de estudios (solo admin)."""
    uid = _require_strict_admin(current_user)
    try:
        items = payload.get("items") or []
        return HistoriaOftalmoService.save_estudios_maestro(
            items=items,
            expected_updated_at=payload.get("expected_updated_at"),
            user_id=uid,
        )
    except ConflictError as ce:
        raise HTTPException(status_code=409, detail=str(ce))
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception as e:
        logger.error(f"Error guardando catálogo maestro de estudios: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.put("/api/oftalmo/estudios-config/packs")
def save_estudios_packs_endpoint(
    payload: Dict[str, Any] = Body(...),
    current_user: Dict[str, Any] = Depends(get_current_user),
):
    """Guarda los packs de estudios para la clínica o un prestador médico específico (solo admin)."""
    uid = _require_strict_admin(current_user)
    try:
        return HistoriaOftalmoService.save_estudios_packs(
            prestador_usuario_id=payload.get("prestador_usuario_id") or None,
            packs=payload.get("packs") or [],
            hereda_packs_titular=payload.get("hereda_packs_titular"),
            expected_updated_at=payload.get("expected_updated_at"),
            user_id=uid,
        )
    except ConflictError as ce:
        raise HTTPException(status_code=409, detail=str(ce))
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception as e:
        logger.error(f"Error guardando packs de estudios: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/oftalmo/config")
def get_hce_config_endpoint(current_user: Dict[str, Any] = Depends(get_current_user)):
    """Obtiene los catálogos globales configurables de Historia Clínica."""
    try:
        return HistoriaOftalmoService.get_hce_config()
    except Exception as e:
        logger.error(f"Error obteniendo configuración HCE: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/oftalmo/config/edit-window")
def get_hce_edit_window_endpoint():
    """Obtiene la ventana de edición configurable (horas) para consultas cerradas."""
    try:
        return {"hours": HistoriaOftalmoService.get_edit_window_hours()}
    except Exception as e:
        logger.error(f"Error obteniendo ventana de edición HCE: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.put("/api/oftalmo/config/edit-window")
def set_hce_edit_window_endpoint(
    payload: Dict[str, Any] = Body(...),
    current_user: Dict[str, Any] = Depends(require_any_module_permission([("ajustes", "editar_config_hce"), ("ajustes", "editar")])),
):
    """Actualiza la ventana de edición configurable (0..72 horas) para consultas cerradas."""
    try:
        if "hours" not in payload:
            raise ValueError("El campo 'hours' es requerido")
        user_id = current_user if isinstance(current_user, str) else (current_user.get("sub") or current_user.get("id"))
        return HistoriaOftalmoService.set_edit_window_hours(payload["hours"], user_id=user_id)
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception as e:
        logger.error(f"Error actualizando ventana de edición HCE: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.put("/api/oftalmo/config/ajustes/{clave}")
def save_hce_ajuste_global_endpoint(
    clave: str,
    payload: Dict[str, Any] = Body(...),
    current_user: Dict[str, Any] = Depends(require_any_module_permission([("ajustes", "editar_config_hce")])),
):
    """Guarda una regla global estructural HCE con control de concurrencia optimista."""
    try:
        valor = payload.get("valor")
        if not isinstance(valor, dict):
            raise ValueError("El campo 'valor' debe ser un objeto")
        expected_updated_at = payload.get("expected_updated_at")
        user_id = current_user if isinstance(current_user, str) else (current_user.get("sub") or current_user.get("id"))
        return HistoriaOftalmoService.save_hce_ajuste_global(
            clave=clave,
            valor=valor,
            expected_updated_at=expected_updated_at,
            user_id=user_id,
        )
    except ConflictError as ce:
        raise HTTPException(status_code=409, detail=str(ce))
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception as e:
        logger.error(f"Error guardando ajuste global HCE ({clave}): {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.put("/api/oftalmo/config/{clave}")
def save_hce_config_endpoint(
    clave: str,
    payload: Dict[str, Any] = Body(...),
    current_user: Dict[str, Any] = Depends(require_any_module_permission([("ajustes", "editar_config_hce")])),
):
    """Guarda un catálogo global HCE con control de concurrencia optimista y baja lógica."""
    try:
        items = payload.get("items")
        if not isinstance(items, list):
            raise ValueError("El campo 'items' debe ser una lista")
        expected_updated_at = payload.get("expected_updated_at")
        user_id = current_user if isinstance(current_user, str) else (current_user.get("sub") or current_user.get("id"))
        return HistoriaOftalmoService.save_hce_config(
            clave=clave,
            items=items,
            expected_updated_at=expected_updated_at,
            user_id=user_id,
        )
    except ConflictError as ce:
        raise HTTPException(status_code=409, detail=str(ce))
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception as e:
        logger.error(f"Error guardando configuración HCE ({clave}): {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/oftalmo/pacientes/{paciente_id}/notas-internas")
def get_notas_internas_endpoint(
    paciente_id: str,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    current_user: Dict[str, Any] = Depends(get_current_user),
):
    """Lista las notas internas cronológicas append-only (incluyendo notas legacy en solo lectura)."""
    try:
        return HistoriaOftalmoService.get_notas_internas(paciente_id, limit=limit, offset=offset)
    except Exception as e:
        logger.error(f"Error obteniendo notas internas para {paciente_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/oftalmo/pacientes/{paciente_id}/notas-internas")
def add_nota_interna_endpoint(
    paciente_id: str,
    payload: Dict[str, Any] = Body(...),
    current_user: Dict[str, Any] = Depends(get_current_user),
):
    """Agrega una nueva nota interna append-only derivando la autoría exclusivamente del JWT."""
    try:
        return HistoriaOftalmoService.add_nota_interna(
            paciente_id=paciente_id,
            texto=payload.get("texto", ""),
            user_payload=current_user,
            consulta_id=payload.get("consulta_id"),
            anula_nota_id=payload.get("anula_nota_id"),
        )
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception as e:
        logger.error(f"Error agregando nota interna para {paciente_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/oftalmo/dictado-resumir")
async def resumir_dictado_ia_endpoint(
    payload: Dict[str, Any] = Body(...),
    current_user: Dict[str, Any] = Depends(
        require_any_module_permission([("historias_clinicas", "editar"), ("historias_clinicas", "crear")])
    ),
):
    """Resume una transcripción de dictado y extrae líneas canónicas para Carga Rápida."""
    uid_key = str(current_user.get("sub") or current_user.get("id") or "anon")
    now_ts = _time_mod.time()
    _DICTADO_RATE_LIMIT[uid_key] = [t for t in _DICTADO_RATE_LIMIT[uid_key] if now_ts - t < 60]
    if len(_DICTADO_RATE_LIMIT[uid_key]) >= 10:
        raise HTTPException(status_code=429, detail="Límite de solicitudes de dictado IA alcanzado (10/min)")
    _DICTADO_RATE_LIMIT[uid_key].append(now_ts)

    texto = payload.get("texto") or payload.get("transcripcion") or ""
    try:
        return await asyncio.wait_for(
            asyncio.to_thread(HistoriaOftalmoService.resumir_dictado_ia, texto),
            timeout=15.0,
        )
    except asyncio.TimeoutError:
        raise HTTPException(status_code=504, detail="Tiempo de espera agotado al resumir el dictado con IA")
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception as e:
        logger.error(f"Error en resumir_dictado_ia: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/oftalmo/{paciente_id}")
def get_historia_oftalmo_alias_endpoint(paciente_id: str):
    """Alias compatible para obtener la historia clínica oftalmológica completa por paciente_id."""
    return get_historia_oftalmo_endpoint(paciente_id)


# =========================================================================
# ENDPOINTS ANALÍTICOS Y SISTEMA DE INFORMACIÓN GERENCIAL (SIG)
# =========================================================================

@app.get("/api/analytics/resumen-gerencial")
def get_resumen_gerencial_endpoint(
    dias: int = Query(30, ge=1, le=365),
    fecha_inicio: Optional[str] = Query(None),
    fecha_fin: Optional[str] = Query(None)
):
    """
    Retorna el resumen macro ejecutivo: facturación aprobada ARS/USD,
    conversión de presupuestos, cartera del pipeline, cirugías realizadas y lectura de estudios.
    """
    from app.services.analytics_service import obtener_resumen_gerencial
    return obtener_resumen_gerencial(dias=dias, fecha_inicio=fecha_inicio, fecha_fin=fecha_fin)


@app.get("/api/analytics/productividad-staff")
def get_productividad_staff_endpoint(
    dias: int = Query(30, ge=1, le=365),
    fecha_inicio: Optional[str] = Query(None),
    fecha_fin: Optional[str] = Query(None)
):
    """
    Retorna la productividad consolidada de usuarias/os del staff:
    contactos por canal (llamada, whatsapp, presencial, interno), estudios procesados y última actividad.
    """
    from app.services.analytics_service import obtener_productividad_usuarios
    return obtener_productividad_usuarios(dias=dias, fecha_inicio=fecha_inicio, fecha_fin=fecha_fin)


@app.get("/api/analytics/modulos/{modulo_nombre}")
def get_modulo_analytics_endpoint(
    modulo_nombre: str,
    dias: int = Query(30, ge=1, le=365),
    fecha_inicio: Optional[str] = Query(None),
    fecha_fin: Optional[str] = Query(None)
):
    """
    Retorna métricas específicas por módulo operativo:
    'asesoramiento', 'quirofano', 'estudios'.
    """
    from app.services.analytics_service import obtener_metricas_modulo
    return obtener_metricas_modulo(modulo=modulo_nombre, dias=dias, fecha_inicio=fecha_inicio, fecha_fin=fecha_fin)

