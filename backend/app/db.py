import os
import copy
import uuid
import logging
import re
from datetime import datetime, timedelta, timezone
from typing import Optional, List, Dict, Any, Union
from dotenv import load_dotenv
from supabase import create_client, Client

load_dotenv()

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

def is_valid_uuid(val: Any) -> bool:
    if not val:
        return False
    try:
        uuid.UUID(str(val))
        return True
    except (ValueError, AttributeError, TypeError):
        return False


def es_borrador_o_nulo(val: Any) -> bool:
    """Detecta IDs temporales de borrador del frontend (draft-...) o valores nulos/vacíos."""
    if not val:
        return True
    s = str(val).strip().lower()
    return s in ("", "null", "undefined", "none") or s.startswith("draft-")

raw_url = (os.getenv("SUPABASE_URL") or os.getenv("NEXT_PUBLIC_SUPABASE_URL") or "").strip().strip("'\"")
SUPABASE_URL = raw_url if raw_url and not "tu_proyecto" in raw_url else None

raw_key = (
    os.getenv("SUPABASE_SERVICE_ROLE_KEY") 
    or os.getenv("SUPABASE_KEY") 
    or os.getenv("SUPABASE_ANON_KEY") 
    or os.getenv("NEXT_PUBLIC_SUPABASE_ANON_KEY") 
    or ""
).strip().strip("'\"")
SUPABASE_KEY = raw_key if raw_key and not "tu_anon" in raw_key and not "tu_service_role" in raw_key else None

from app.services.phone_normalizer import normalize_phone_number

import httpx

def init_supabase_client(url: Optional[str], key: Optional[str]) -> Optional[Client]:
    if not url or not key:
        return None
    try:
        client = create_client(url, key)
        # Configurar transporte HTTP/1.1 con reintentos automáticos para evitar errores ConnectionTerminated
        # producidos por timeouts de sockets inactivos (idle keep-alive) en HTTP/2 con Supabase/Cloudflare
        try:
            custom_transport = httpx.HTTPTransport(http1=True, http2=False, retries=3)
            if hasattr(client, "postgrest") and hasattr(client.postgrest, "session"):
                client.postgrest.session._transport = custom_transport
        except Exception as t_err:
            logger.warning(f"No se pudo personalizar el transport de Supabase: {t_err}")
        return client
    except Exception as e:
        logger.error(f"Error inicializando cliente de Supabase: {e}")
        return None

supabase: Optional[Client] = init_supabase_client(SUPABASE_URL, SUPABASE_KEY)

def is_lid_number(phone_str: str) -> bool:
    """
    Detecta si una cadena corresponde a un WhatsApp LID (Linked Identity Device)
    en lugar de un número telefónico estándar internacional.
    """
    if not phone_str:
        return False
    raw = str(phone_str).strip()
    if "@lid" in raw or raw.startswith("lid_"):
        return True
    digits = "".join(filter(str.isdigit, raw))
    if len(digits) >= 13 and not digits.startswith("549") and not digits.startswith("54"):
        return True
    return False

def get_paciente_by_lid(lid: str):
    """
    Busca si algún paciente tiene asociado este LID en su historial de mensajes o registro.
    """
    if not supabase or not lid:
        return None
    clean_lid = str(lid).strip()
    lid_jid = f"{clean_lid}@lid" if "@" not in clean_lid else clean_lid
    try:
        # 1. Buscar en mensajes anteriores con este LID
        resp = supabase.table("mensajes").select("conversacion_id").filter("metadata_json->>remote_jid", "eq", lid_jid).limit(1).execute()
        if resp.data and len(resp.data) > 0:
            conv_id = resp.data[0]["conversacion_id"]
            conv_resp = supabase.table("conversaciones").select("paciente_id, pacientes(*)").eq("id", conv_id).execute()
            if conv_resp.data and len(conv_resp.data) > 0:
                p_data = conv_resp.data[0].get("pacientes")
                if isinstance(p_data, list) and len(p_data) > 0:
                    return p_data[0]
                elif isinstance(p_data, dict):
                    return p_data

        # 2. Búsqueda por dígitos en metadata o teléfono
        digits = "".join(filter(str.isdigit, clean_lid))
        if len(digits) >= 8:
            resp_p = supabase.table("pacientes").select("*").ilike("telefono", f"%{digits}%").limit(1).execute()
            if resp_p.data and len(resp_p.data) > 0:
                return resp_p.data[0]
        return None
    except Exception as e:
        logger.warning(f"Error buscando paciente por LID {lid}: {e}")
        return None

def get_paciente_by_nombre_aproximado(nombre: str):
    """
    Busca un paciente por coincidencia parcial de nombre (ej: pushName de WhatsApp como 'Sebastian Peña').
    """
    if not supabase or not nombre or len(nombre.strip()) < 3:
        return None
    try:
        terminos = [t.strip() for t in nombre.strip().split() if len(t.strip()) >= 3]
        for term in terminos:
            resp = supabase.table("pacientes").select("*").ilike("nombre", f"%{term}%").limit(1).execute()
            if resp.data and len(resp.data) > 0:
                return resp.data[0]
        return None
    except Exception as e:
        logger.warning(f"Error buscando paciente por nombre aproximado {nombre}: {e}")
        return None

def get_ultimo_paciente_activo():
    """
    Retorna el paciente de la conversación que tuvo actividad más reciente.
    """
    if not supabase:
        return None
    try:
        resp = supabase.table("conversaciones").select("paciente_id, pacientes(*)").order("updated_at", desc=True).limit(1).execute()
        if resp.data and len(resp.data) > 0:
            p_data = resp.data[0].get("pacientes")
            if isinstance(p_data, list) and len(p_data) > 0:
                return p_data[0]
            elif isinstance(p_data, dict):
                return p_data
        return None
    except Exception as e:
        logger.warning(f"Error obteniendo último paciente activo: {e}")
        return None

def get_paciente_by_telefono(telefono: str):
    if not supabase or not telefono:
        return None
    try:
        # Si es un LID, resolver por mapeo de LID
        if is_lid_number(telefono):
            paciente_lid = get_paciente_by_lid(telefono)
            if paciente_lid:
                return paciente_lid

        telefono_norm = normalize_phone_number(telefono) if not str(telefono).startswith("temp_") else str(telefono)
        response = supabase.table("pacientes").select("*").eq("telefono", telefono_norm).execute()
        if response.data and len(response.data) > 0:
            return response.data[0]
        
        # Búsqueda de respaldo por teléfono sin normalizar si difiere
        if telefono_norm != str(telefono):
            resp_fallback = supabase.table("pacientes").select("*").eq("telefono", str(telefono)).execute()
            if resp_fallback.data and len(resp_fallback.data) > 0:
                return resp_fallback.data[0]

        # Búsqueda flexible por los últimos 8 o 10 dígitos para vincular con paciente existente
        clean_digits = "".join(filter(str.isdigit, str(telefono)))
        if len(clean_digits) >= 8 and not is_lid_number(clean_digits):
            last_digits = clean_digits[-8:]
            resp_like = supabase.table("pacientes").select("*").ilike("telefono", f"%{last_digits}%").limit(1).execute()
            if resp_like.data and len(resp_like.data) > 0:
                return resp_like.data[0]

        return None
    except Exception as e:
        logger.error(f"Error al obtener paciente por teléfono {telefono}: {e}")
        return None

def get_paciente_by_dni(dni: str):
    if not supabase or not dni:
        return None
    try:
        dni_limpio = "".join(filter(str.isdigit, str(dni)))
        response = supabase.table("pacientes").select("*").eq("dni", dni_limpio).execute()
        if response.data and len(response.data) > 0:
            return response.data[0]
        return None
    except Exception as e:
        logger.error(f"Error al obtener paciente por DNI {dni}: {e}")
        return None

def get_paciente_by_geclisa_id(ficha_id: int):
    if not supabase or not ficha_id:
        return None
    try:
        response = supabase.table("pacientes").select("*").eq("geclisa_ficha_id", int(ficha_id)).execute()
        if response.data and len(response.data) > 0:
            return response.data[0]
        return None
    except Exception as e:
        logger.error(f"Error al obtener paciente por geclisa_ficha_id {ficha_id}: {e}")
        return None

def crear_paciente(telefono: str, nombre: str = None, email: str = None):
    if not supabase:
        return None
    try:
        # Detectar si los parámetros fueron pasados invertidos
        if any(c.isalpha() for c in str(telefono)) and not any(c.isalpha() for c in str(nombre or "")):
            telefono, nombre = nombre, telefono

        clean_tel = str(telefono or "").strip()
        telefono_norm = normalize_phone_number(clean_tel) if not clean_tel.startswith("temp_") else clean_tel
        final_nombre = nombre or f"Paciente {telefono_norm[-4:] if len(telefono_norm) >= 4 else clean_tel}"

        data = {"telefono": telefono_norm, "nombre": final_nombre}
        if email:
            data["email"] = email
        response = supabase.table("pacientes").insert(data).execute()
        if response.data:
            paciente = response.data[0]
            return paciente
        return None
    except Exception as e:
        logger.error(f"Error al crear paciente {telefono}: {e}")
        return None

def _es_paciente_provisional(pac: Optional[dict]) -> bool:
    """Retorna True si el registro es un contacto rápido/provisional sin DNI ni Ficha Geclisa."""
    if not pac or not isinstance(pac, dict):
        return True
    tiene_ficha = bool(pac.get("geclisa_ficha_id"))
    tiene_dni = bool(str(pac.get("dni") or "").strip())
    return not tiene_ficha and not tiene_dni


def crear_o_actualizar_paciente_geclisa(payload: dict):
    """
    Inserta o actualiza un paciente proveniente de Geclisa,
    garantizando su registro y conversación asociada con teléfono normalizado.
    """
    if not supabase:
        raise RuntimeError("No se pudo conectar con la base de datos Supabase. Verifica SUPABASE_URL y SUPABASE_SERVICE_ROLE_KEY / SUPABASE_ANON_KEY en las variables de entorno de producción.")
    try:
        dni = payload.get("dni")
        ficha_id = payload.get("geclisa_ficha_id") or payload.get("ficha_id")
        raw_telefono = payload.get("telefono") or payload.get("celular")
        
        # Normalizar teléfono si existe, o generar placeholder temp_
        if raw_telefono:
            telefono = normalize_phone_number(raw_telefono)
        else:
            telefono = f"temp_{ficha_id or dni or 'unknown'}"

        paciente_existente = None
        if ficha_id:
            paciente_existente = get_paciente_by_geclisa_id(ficha_id)
        if not paciente_existente and dni:
            paciente_existente = get_paciente_by_dni(dni)
            if not paciente_existente and str(dni).lstrip("0") != str(dni):
                paciente_existente = get_paciente_by_dni(str(dni).lstrip("0"))
        if not paciente_existente and telefono and not telefono.startswith("temp_"):
            cand_tel = get_paciente_by_telefono(telefono)
            # Solo reutilizar por teléfono si el registro existente es provisional (sin DNI ni Ficha Geclisa).
            # Si ya pertenece a otro paciente formal (p.ej. hermano/familiar con mismo teléfono), crear ficha separada.
            if cand_tel and (_es_paciente_provisional(cand_tel) or (not ficha_id and not dni)):
                paciente_existente = cand_tel

        datos = {
            "nombre": payload.get("nombre_completo") or payload.get("nombre") or "Paciente Sin Nombre",
            "telefono": telefono,
            "email": payload.get("email") or None,
            "geclisa_ficha_id": int(ficha_id) if ficha_id else None,
            "dni": str(dni) if dni else None,
            "nro_hc": str(payload.get("nro_hc")) if payload.get("nro_hc") else None,
            "obra_social": payload.get("obra_social") or None,
            "plan_cobertura": payload.get("plan_cobertura") or payload.get("plan") or None,
            "nro_afiliado": str(payload.get("nro_afiliado")).strip() if payload.get("nro_afiliado") else None,
            "fecha_nacimiento": payload.get("fecha_nacimiento") or None,
            "sexo": payload.get("sexo") or None,
            "direccion": payload.get("direccion") or None,
            "telefono_fijo": payload.get("telefono_fijo") or None,
            "medico_cabecera": payload.get("medico_cabecera") or payload.get("medico_cabecera_nombre") or None,
            "medico_cabecera_id": int(payload["medico_cabecera_id"]) if payload.get("medico_cabecera_id") else None,
            "medico_cabecera_nombre": payload.get("medico_cabecera_nombre") or None,
            "medico_cabecera_matricula": str(payload["medico_cabecera_matricula"]) if payload.get("medico_cabecera_matricula") else None,
            "medico_cabecera_especialidad": payload.get("medico_cabecera_especialidad") or None,
        }
        # Filtrar None en campos no obligatorios
        datos_limpios = {k: v for k, v in datos.items() if v is not None}

        if paciente_existente:
            # Actualizar paciente existente
            p_id = paciente_existente["id"]
            # Protección de WhatsApp: si el paciente ya tenía un teléfono verificado en el CRM (no temp_), no pisarlo
            p_tel_actual = (paciente_existente.get("telefono") or "").strip()
            if p_tel_actual and not p_tel_actual.startswith("temp_"):
                datos_limpios["telefono"] = p_tel_actual
            resp = supabase.table("pacientes").update(datos_limpios).eq("id", p_id).execute()
            paciente = resp.data[0] if resp.data else paciente_existente
        else:
            # Insertar nuevo paciente
            resp = supabase.table("pacientes").insert(datos_limpios).execute()
            if not resp.data:
                raise Exception("No se pudo insertar el paciente en Supabase.")
            paciente = resp.data[0]

        return paciente

    except Exception as e:
        err_msg = str(e)
        logger.error(f"Error al crear/actualizar paciente Geclisa: {err_msg}")
        if "Name or service not known" in err_msg or "gaierror" in err_msg or "ConnectError" in err_msg:
            raise RuntimeError(
                f"Error de resolución de DNS/red al conectar con Supabase ({SUPABASE_URL}). "
                "Verifica que la variable SUPABASE_URL esté configurada correctamente en el panel de variables de entorno de producción."
            ) from e
        raise

def vincular_o_fusionar_paciente_con_geclisa(
    paciente_temporal_id: Optional[str], 
    datos_geclisa: dict, 
    telefono_whatsapp: Optional[str] = None
) -> Dict[str, Any]:
    """
    Vincula o fusiona de forma atómica un contacto de WhatsApp con los datos reales de Geclisa:
    1. Si ya existe un paciente en el CRM con ese DNI o Ficha ID, consolida los datos, actualiza el
       teléfono al número actual de WhatsApp y reasigna conversaciones/mensajes/presupuestos.
    2. Si es un paciente que no estaba en el CRM, actualiza el registro temporal con los datos de Geclisa.
    3. Garantiza la integridad referencial y elimina stubs temporales huérfanos.
    """
    if not supabase:
        raise RuntimeError("Supabase no está conectado.")

    try:
        dni = str(datos_geclisa.get("dni") or "").strip()
        ficha_id = datos_geclisa.get("geclisa_ficha_id") or datos_geclisa.get("ficha_id")
        nombre_completo = (datos_geclisa.get("nombre_completo") or datos_geclisa.get("nombre") or "").strip()
        
        clean_phone = normalize_phone_number(telefono_whatsapp) if telefono_whatsapp else None

        # 1. Buscar si ya existe un paciente formal en el CRM con ese DNI o Ficha Geclisa
        paciente_existente = None
        if ficha_id:
            paciente_existente = get_paciente_by_geclisa_id(int(ficha_id))
        if not paciente_existente and dni:
            paciente_existente = get_paciente_by_dni(dni)
            # Intentar búsqueda alternativa sin ceros a la izquierda si aplica
            if not paciente_existente and dni.lstrip("0") != dni:
                paciente_existente = get_paciente_by_dni(dni.lstrip("0"))

        datos_actualizar = {
            "nombre": nombre_completo if nombre_completo else None,
            "dni": dni if dni else None,
            "geclisa_ficha_id": int(ficha_id) if ficha_id else None,
            "nro_hc": str(datos_geclisa.get("nro_hc") or "").strip() or None,
            "obra_social": datos_geclisa.get("obra_social") or datos_geclisa.get("ficObrasoc") or None,
            "plan_cobertura": datos_geclisa.get("plan_cobertura") or datos_geclisa.get("plan") or datos_geclisa.get("ficPlan") or None,
            "fecha_nacimiento": datos_geclisa.get("fecha_nacimiento") or None,
            "sexo": datos_geclisa.get("sexo") or None,
            "direccion": datos_geclisa.get("direccion") or None,
            "telefono_fijo": datos_geclisa.get("telefono_fijo") or None,
            "medico_cabecera": datos_geclisa.get("medico_cabecera") or datos_geclisa.get("medico_cabecera_nombre") or None,
            "etapa_clinica": "PACIENTE_VINCULADO_GECLISA"
        }
        
        # Prioridad de teléfono: registrar el número activo de WhatsApp en el CRM
        if clean_phone and not clean_phone.startswith("temp_"):
            datos_actualizar["telefono"] = clean_phone
            
        datos_limpios = {k: v for k, v in datos_actualizar.items() if v is not None}

        # CASO A: El paciente ya existía en la base de datos de Supabase
        if paciente_existente:
            target_id = paciente_existente["id"]
            logger.info(f"Paciente Geclisa encontrado en CRM (ID: {target_id}). Fusionando y actualizando...")

            # Si el chat estaba asociado a un paciente temporal diferente, transferir registros SOLO si es provisional
            if paciente_temporal_id and paciente_temporal_id != target_id:
                es_provisional = True
                try:
                    t_res = supabase.table("pacientes").select("id, dni, geclisa_ficha_id, nombre").eq("id", paciente_temporal_id).limit(1).execute()
                    if t_res and t_res.data:
                        es_provisional = _es_paciente_provisional(t_res.data[0])
                except Exception:
                    es_provisional = True

                if not es_provisional:
                    logger.info(
                        f"Paciente {paciente_temporal_id} ya es una ficha formal de Geclisa; "
                        f"se conserva separado de {target_id} (teléfono familiar compartido)."
                    )
                else:
                    logger.info(f"Transferir registros de paciente temporal {paciente_temporal_id} -> {target_id}...")
                    
                    # 1. Reasignar presupuestos
                    supabase.table("presupuestos").update({"paciente_id": target_id}).eq("paciente_id", paciente_temporal_id).execute()
                    
                    # 2. Reasignar asesorías quirúrgicas
                    supabase.table("asesorias_quirurgicas").update({"paciente_id": target_id}).eq("paciente_id", paciente_temporal_id).execute()

                    # 3. Reasignar conversaciones y mensajes
                    conv_temp = supabase.table("conversaciones").select("*").eq("paciente_id", paciente_temporal_id).execute()
                    if conv_temp.data:
                        conv_temp_id = conv_temp.data[0]["id"]
                        
                        # Verificar si el paciente real ya tenía una conversación
                        conv_real = supabase.table("conversaciones").select("*").eq("paciente_id", target_id).execute()
                        if conv_real.data:
                            conv_real_id = conv_real.data[0]["id"]
                            # Mover mensajes del chat temporal al chat real
                            supabase.table("mensajes").update({"conversacion_id": conv_real_id}).eq("conversacion_id", conv_temp_id).execute()
                            # Eliminar conversación temporal vacía
                            supabase.table("conversaciones").delete().eq("id", conv_temp_id).execute()
                        else:
                            # Reasignar la conversación directamente al paciente real
                            supabase.table("conversaciones").update({"paciente_id": target_id}).eq("id", conv_temp_id).execute()

                    # 4. Eliminar el registro temporal huérfano
                    try:
                        supabase.table("pacientes").update({"telefono": f"temp_fused_{paciente_temporal_id[:8]}"}).eq("id", paciente_temporal_id).execute()
                        supabase.table("pacientes").delete().eq("id", paciente_temporal_id).execute()
                        logger.info(f"Registro temporal {paciente_temporal_id} eliminado exitosamente tras fusión.")
                    except Exception as del_err:
                        logger.warning(f"No se pudo eliminar paciente temporal {paciente_temporal_id}: {del_err}")

            # Ahora actualizar datos del paciente existente (incluyendo su nuevo teléfono de WhatsApp libre de conflicto)
            resp = supabase.table("pacientes").update(datos_limpios).eq("id", target_id).execute()
            paciente_final = resp.data[0] if resp.data else paciente_existente
            return paciente_final

        # CASO B: El paciente no existía en el CRM (primera vez que se importa desde Geclisa)
        if paciente_temporal_id and is_valid_uuid(paciente_temporal_id):
            logger.info(f"Actualizando paciente temporal {paciente_temporal_id} con datos de Geclisa...")
            resp = supabase.table("pacientes").update(datos_limpios).eq("id", paciente_temporal_id).execute()
            if resp.data:
                return resp.data[0]

        # Si no había temporal válido, insertar nuevo registro
        logger.info(f"Insertando nuevo paciente importado desde Geclisa para DNI {dni}...")
        resp_ins = supabase.table("pacientes").insert(datos_limpios).execute()
        if resp_ins.data:
            nuevo_pac = resp_ins.data[0]
            return nuevo_pac

        raise Exception("No se pudo completar la vinculación del paciente con Geclisa.")

    except Exception as e:
        logger.error(f"Error en vincular_o_fusionar_paciente_con_geclisa: {e}")
        raise

def registrar_dni_paciente_nuevo_crm(
    paciente_id: str, 
    dni: str, 
    nombre_opcional: Optional[str] = None
) -> Dict[str, Any]:
    """
    Registra el DNI de un paciente que no existe en Geclisa para que quede
    dado de alta en el CRM como nuevo paciente/prospecto y continúe su atención.
    """
    if not supabase or not paciente_id:
        return {}
    try:
        clean_dni = str(dni).strip()
        update_data = {
            "dni": clean_dni,
            "etapa_clinica": "NUEVO_PACIENTE"
        }
        
        # Si se proporciona nombre y el paciente actual tiene nombre genérico ("Paciente..."), actualizar
        if nombre_opcional and nombre_opcional.strip():
            update_data["nombre"] = nombre_opcional.strip()

        resp = supabase.table("pacientes").update(update_data).eq("id", paciente_id).execute()
        if resp.data and len(resp.data) > 0:
            logger.info(f"DNI {clean_dni} registrado exitosamente para nuevo paciente CRM {paciente_id}")
            return resp.data[0]
        return {}
    except Exception as e:
        logger.error(f"Error al registrar DNI de nuevo paciente {paciente_id}: {e}")
        return {}


def asignar_medico_paciente(paciente_id: str, medico_payload: dict):
    """
    Asigna o remueve el médico de cabecera a un paciente en el CRM.
    """
    if not supabase:
        return None
    try:
        datos = {
            "medico_cabecera_id": int(medico_payload["pre_id"]) if medico_payload.get("pre_id") else None,
            "medico_cabecera_nombre": medico_payload.get("nombre") or None,
            "medico_cabecera_matricula": str(medico_payload.get("matricula")) if medico_payload.get("matricula") else None,
            "medico_cabecera_especialidad": medico_payload.get("especialidad") or None,
        }
        resp = supabase.table("pacientes").update(datos).eq("id", paciente_id).execute()
        if resp.data and len(resp.data) > 0:
            return resp.data[0]
        return None
    except Exception as e:
        logger.error(f"Error al asignar médico al paciente {paciente_id}: {e}")
        raise


def get_or_create_conversacion(paciente_id: str):
    if not supabase:
        return None
    try:
        # Intentar buscar
        response = supabase.table("conversaciones").select("*").eq("paciente_id", paciente_id).execute()
        if response.data and len(response.data) > 0:
            return response.data[0]
        
        # Crear si no existe
        insert_resp = supabase.table("conversaciones").insert({"paciente_id": paciente_id, "bot_disabled": False}).execute()
        if insert_resp.data:
            return insert_resp.data[0]
        return None
    except Exception as e:
        logger.error(f"Error al obtener/crear conversación para paciente {paciente_id}: {e}")
        return None

def guardar_mensaje(
    conversacion_id: str, 
    emisor: Optional[str] = None, 
    contenido: Optional[str] = None, 
    metadata_json: Optional[dict] = None,
    remitente: Optional[str] = None,
    texto: Optional[str] = None,
    whatsapp_message_id: Optional[str] = None,
    created_at: Optional[str] = None,
    linea: str = "linea_1",
):
    if linea not in ("linea_1", "linea_2"):
        raise ValueError(f"linea inválida: {linea}")
    if not supabase:
        return None
    try:
        raw_emisor = (emisor or remitente or "bot").lower()
        if raw_emisor in ["paciente", "user", "client", "remitente"]:
            final_emisor = "paciente"
        elif raw_emisor in ["operador", "humano", "operator", "admin", "doctor"]:
            final_emisor = "operador"
        else:
            final_emisor = "bot"

        final_contenido = contenido if contenido is not None else (texto or "")
        meta = (metadata_json or {}).copy()
        if whatsapp_message_id:
            meta["whatsapp_message_id"] = whatsapp_message_id

        data = {
            "conversacion_id": conversacion_id,
            "emisor": final_emisor,
            "contenido": final_contenido,
            "metadata_json": meta,
            "whatsapp_message_id": whatsapp_message_id,
            "linea": linea,
        }
        if created_at:
            data["created_at"] = created_at

        # Insertar mensaje en Supabase
        response = supabase.table("mensajes").insert(data).execute()
        
        # Solo Línea 1 actualiza el preview y contador de no leídos en conversaciones (/chat)
        if linea == "linea_1":
            msg_interaction_at = created_at or datetime.now(timezone.utc).isoformat()
            upd_conv = {
                "ultimo_mensaje": final_contenido,
                "ultimo_mensaje_at": msg_interaction_at
            }
            if final_emisor == "operador":
                upd_conv["unread_count"] = 0

            supabase.table("conversaciones").update(upd_conv).eq("id", conversacion_id).execute()
        
        if response.data:
            return response.data[0]
        return None
    except Exception as e:
        logger.error(f"Error al guardar mensaje: {e}")
        return None

def obtener_servicios_activos():
    if not supabase:
        return []
    try:
        response = supabase.table("servicios_precios").select("*").eq("activo", True).execute()
        return response.data or []
    except Exception as e:
        logger.error(f"Error al obtener servicios activos: {e}")
        return []

def buscar_servicio_por_codigo_o_nombre(termino: str):
    if not supabase:
        return []
    try:
        # Búsqueda por código exacto
        response = supabase.table("servicios_precios").select("*").eq("codigo", termino.upper()).eq("activo", True).execute()
        if response.data:
            return response.data
            
        # Si no, búsqueda parcial por nombre
        response = supabase.table("servicios_precios").select("*").ilike("nombre_prestacion", f"%{termino}%").eq("activo", True).execute()
        return response.data or []
    except Exception as e:
        logger.error(f"Error al buscar servicios: {e}")
        return []

def actualizar_bot_disabled(conversacion_id: str, disabled: bool, modo_atencion: Optional[str] = None):
    if not supabase:
        return None
    try:
        update_data = {"bot_disabled": disabled}
        try:
            cur_conv = supabase.table("conversaciones").select("metadata_json").eq("id", conversacion_id).execute()
            c_meta = dict(cur_conv.data[0].get("metadata_json") or {}) if cur_conv.data else {}
            if modo_atencion:
                c_meta["modo_atencion"] = modo_atencion
            elif disabled:
                c_meta["modo_atencion"] = "humano"
            else:
                c_meta["modo_atencion"] = "copiloto"

            if disabled:
                import time
                c_meta["bloqueo_humano_manual"] = True
                c_meta["bloqueado_at"] = datetime.now(timezone.utc).isoformat()
                c_meta["ultimo_mensaje_humano_at"] = time.time()
            else:
                c_meta["bloqueo_humano_manual"] = False
                c_meta["ultimo_mensaje_humano_at"] = 0
                c_meta["fallback_strikes"] = 0
            update_data["metadata_json"] = c_meta
        except Exception as e_meta:
            logger.warning(f"No se pudo sincronizar metadata_json en toggle bot: {e_meta}")

        response = supabase.table("conversaciones").update(update_data).eq("id", conversacion_id).execute()
        if response.data:
            return response.data[0]
        return None
    except Exception as e:
        logger.error(f"Error al actualizar estado bot_disabled en conversación {conversacion_id}: {e}")
        return None

def archivar_conversacion(conversacion_id: str, archivada: bool = True):
    if not supabase:
        return None
    try:
        upd: Dict[str, Any] = {"archivada": archivada}
        if not archivada:
            try:
                cur = supabase.table("conversaciones").select("asignado_a_usuario_id, estado_gestion").eq("id", conversacion_id).execute()
                if cur.data:
                    assigned = cur.data[0].get("asignado_a_usuario_id")
                    upd["estado_gestion"] = "EN_GESTION" if assigned else "SIN_ASIGNAR"
            except Exception:
                upd["estado_gestion"] = "SIN_ASIGNAR"
        else:
            upd["estado_gestion"] = "RESUELTO"

        response = supabase.table("conversaciones").update(upd).eq("id", conversacion_id).execute()

        # Sincronizar en patient_conversations
        try:
            supabase.table("patient_conversations").update({
                "session_status": "ARCHIVED" if archivada else "OPEN"
            }).eq("id", conversacion_id).execute()
        except Exception:
            pass

        if response.data:
            return response.data[0]
        return None
    except Exception as e:
        logger.error(f"Error al cambiar estado archivada en conversación {conversacion_id}: {e}")
        return None

def es_conversacion_activa(c: dict) -> bool:
    """
    Determina si una conversación tiene actividad real (mensajes enviados/recibidos o iniciada por operador),
    excluyendo registros fantasma generados de forma automática sin interacción.
    """
    if not c or not isinstance(c, dict):
        return False
    # 1. Tiene último mensaje no vacío
    ult_msg = c.get("ultimo_mensaje")
    if ult_msg is not None and str(ult_msg).strip() != "":
        return True
    # 2. Fue iniciada explícitamente por un operador / usuario
    meta = c.get("metadata_json") or {}
    if meta.get("iniciada_manualmente") or meta.get("iniciada_por_operador_id") or meta.get("iniciada_por"):
        return True
    # 3. Tiene mensajes sin leer acumulados
    if int(c.get("unread_count") or 0) > 0:
        return True
    return False

def obtener_conversaciones(
    incluir_archivadas: bool = True,
    solo_archivadas: Optional[bool] = None,
    limit: int = 100,
    offset: int = 0,
    q: Optional[str] = None,
    since: Optional[str] = None,
):
    """
    Retorna la lista paginada de conversaciones con proyección de sus pacientes asociados,
    el operador asignado (usuarios_perfil), el estado de gestión del ciclo de vida
    y el conteo de mensajes no leídos (unread_count).
    Soporta filtro server-side (`q`) por nombre/DNI/teléfono de paciente y sync incremental (`since`).
    """
    if not supabase:
        return []
    safe_limit = max(1, min(int(limit or 100), 2000))
    safe_offset = max(0, int(offset or 0))
    pac_projection = (
        "pacientes(id, nombre, telefono, telefono_fijo, dni, nro_hc, "
        "geclisa_ficha_id, obra_social, plan_cobertura, etapa_clinica)"
    )
    try:
        matched_paciente_ids: Optional[list] = None
        if q and str(q).strip():
            import re
            raw_q = str(q).strip()
            digits_only = "".join(filter(str.isdigit, raw_q))
            has_letters = any(c.isalpha() for c in raw_q)
            tokens = [t for t in re.split(r"[\s,]+", raw_q) if t][:5]

            pac_query = supabase.table("pacientes").select("id")
            if digits_only and len(digits_only) >= 4 and not has_letters:
                pac_query = pac_query.or_(f"dni.ilike.%{digits_only}%,telefono.ilike.%{digits_only}%")
            elif len(tokens) > 1:
                for tok in tokens:
                    pac_query = pac_query.ilike("nombre", f"%{tok}%")
            elif tokens:
                tok = tokens[0]
                if digits_only and len(digits_only) >= 4 and digits_only != tok:
                    pac_query = pac_query.or_(
                        f"nombre.ilike.%{tok}%,dni.ilike.%{digits_only}%,telefono.ilike.%{digits_only}%"
                    )
                else:
                    pac_query = pac_query.or_(f"nombre.ilike.%{tok}%,dni.ilike.%{tok}%,telefono.ilike.%{tok}%")

            pac_res = pac_query.limit(50).execute()
            matched_paciente_ids = [r["id"] for r in (pac_res.data or []) if r.get("id")]
            if not matched_paciente_ids:
                return []

        since_clean = str(since).strip() if since and str(since).strip() else None

        try:
            query = supabase.table("conversaciones").select(
                f"id, paciente_id, bot_disabled, archivada, agente_asignado_codigo, asignado_a_usuario_id, estado_gestion, ultimo_mensaje, ultimo_mensaje_at, updated_at, unread_count, metadata_json, {pac_projection}"
            ).not_.is_("ultimo_mensaje", "null")
            if solo_archivadas:
                query = query.or_("archivada.eq.true,estado_gestion.eq.RESUELTO")
            elif not incluir_archivadas:
                query = query.eq("archivada", False).or_("estado_gestion.is.null,estado_gestion.neq.RESUELTO")
            if matched_paciente_ids is not None:
                query = query.in_("paciente_id", matched_paciente_ids)
            if since_clean:
                query = query.gt("updated_at", since_clean)
            response = query.order("ultimo_mensaje_at", desc=True).range(safe_offset, safe_offset + safe_limit - 1).execute()
            convs = response.data or []
        except Exception as sel_err:
            logger.warning(f"Fallback a campos base en conversaciones: {sel_err}")
            query = supabase.table("conversaciones").select(
                f"id, paciente_id, bot_disabled, archivada, agente_asignado_codigo, ultimo_mensaje, ultimo_mensaje_at, updated_at, unread_count, metadata_json, {pac_projection}"
            ).not_.is_("ultimo_mensaje", "null")
            if solo_archivadas:
                query = query.eq("archivada", True)
            elif not incluir_archivadas:
                query = query.eq("archivada", False)
            if matched_paciente_ids is not None:
                query = query.in_("paciente_id", matched_paciente_ids)
            if since_clean:
                query = query.gt("updated_at", since_clean)
            response = query.order("ultimo_mensaje_at", desc=True).range(safe_offset, safe_offset + safe_limit - 1).execute()
            convs = response.data or []

        # Filtrar conversaciones fantasma sin interacción real
        convs = [c for c in convs if es_conversacion_activa(c)]
        if not convs:
            return []

        user_ids = list({str(c.get("asignado_a_usuario_id")) for c in convs if c.get("asignado_a_usuario_id")})
        paciente_ids = list({str(c.get("paciente_id")) for c in convs if c.get("paciente_id")})

        def _fetch_users():
            u_map = {}
            if not user_ids:
                return u_map
            try:
                u_res = supabase.table("usuarios_perfil").select("id, nombre_completo, email, avatar_url, rol_id").in_("id", user_ids).execute()
                if u_res.data:
                    for u in u_res.data:
                        u_map[str(u["id"])] = u
            except Exception as u_err:
                logger.warning(f"Error consultando usuarios_perfil para conversaciones: {u_err}")
            return u_map

        def _fetch_patient_windows():
            p_map = {}
            if not paciente_ids:
                return p_map
            try:
                pc_rows = []
                for idx in range(0, len(paciente_ids), 80):
                    chunk = paciente_ids[idx:idx + 80]
                    pc_res = supabase.table("patient_conversations").select("paciente_id, window_expires_at, session_status, last_inbound_at, wa_chat_id").in_("paciente_id", chunk).execute()
                    if pc_res and pc_res.data:
                        pc_rows.extend(pc_res.data)
                if pc_rows:
                    from datetime import datetime, timezone
                    now_utc = datetime.now(timezone.utc)
                    for pc in pc_rows:
                        p_id = pc.get("paciente_id")
                        w_exp = pc.get("window_expires_at")
                        dt_exp = None
                        if w_exp:
                            try:
                                dt_exp = datetime.fromisoformat(str(w_exp).replace("Z", "+00:00"))
                            except Exception:
                                pass
                        is_open = dt_exp is not None and dt_exp > now_utc
                        rem_sec = int((dt_exp - now_utc).total_seconds()) if is_open else 0
                        p_map[p_id] = {
                            "is_window_open": is_open,
                            "window_expires_at": w_exp,
                            "window_remaining_minutes": rem_sec // 60,
                            "window_hours_left": rem_sec // 3600,
                            "window_minutes_left": (rem_sec % 3600) // 60,
                            "last_inbound_at": pc.get("last_inbound_at"),
                            "wa_chat_id": pc.get("wa_chat_id")
                        }
            except Exception as pc_e:
                logger.warning(f"Error consultando patient_conversations para ventana 24h: {pc_e}")
            return p_map

        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=2) as pool:
            fut_users = pool.submit(_fetch_users)
            fut_windows = pool.submit(_fetch_patient_windows)
            user_map = fut_users.result()
            pc_map = fut_windows.result()

        for c in convs:
            c["unread_count"] = int(c.get("unread_count") or 0)
            p_id = c.get("paciente_id")
            w_info = pc_map.get(p_id, {
                "is_window_open": False,
                "window_expires_at": None,
                "window_remaining_minutes": 0,
                "window_hours_left": 0,
                "window_minutes_left": 0,
                "last_inbound_at": None,
                "wa_chat_id": None
            })
            c.update(w_info)
            op_id = str(c.get("asignado_a_usuario_id") or "")
            c["asignado_a"] = user_map.get(op_id) if op_id else None

            # Asegurar consistencia de estado_gestion
            if not c.get("estado_gestion"):
                if c.get("archivada"):
                    c["estado_gestion"] = "RESUELTO"
                elif op_id:
                    c["estado_gestion"] = "EN_GESTION"
                else:
                    c["estado_gestion"] = "SIN_ASIGNAR"

        return convs
    except Exception as e:
        logger.error(f"Error al obtener conversaciones: {e}")
        return []

def obtener_metricas_conversaciones(usuario_id: Optional[str] = None):
    """
    Calcula en tiempo real los contadores para las pestañas de la bandeja de entrada:
    - mis_chats: Conversaciones asignadas al usuario activo no archivadas
    - mis_no_leidos: Conversaciones con mensajes sin leer asignadas al usuario activo
    - sin_asignar: En espera de atención humana sin operador asignado
    - total_activas: Total de conversaciones abiertas
    - no_leidos_count: Conversaciones con al menos un mensaje no leído
    - total_mensajes_no_leidos: Total de mensajes sin leer
    - derivados_humano: bot_disabled == true
    - bot_activos: bot_disabled == false
    - archivados: archivada == true o estado_gestion == RESUELTO
    """
    default_metrics = {
        "mis_chats": 0,
        "mis_no_leidos": 0,
        "sin_asignar": 0,
        "total_activas": 0,
        "no_leidos_count": 0,
        "total_mensajes_no_leidos": 0,
        "derivados_humano": 0,
        "bot_activos": 0,
        "archivados": 0
    }
    if not supabase:
        return default_metrics
    for attempt in range(2):
        try:
            convs = []
            offset = 0
            page_size = 1000
            while True:
                try:
                    res = (
                        supabase.table("conversaciones")
                        .select("id, bot_disabled, archivada, unread_count, asignado_a_usuario_id, estado_gestion, ultimo_mensaje, metadata_json")
                        .not_.is_("ultimo_mensaje", "null")
                        .order("id")
                        .range(offset, offset + page_size - 1)
                        .execute()
                    )
                except Exception:
                    res = (
                        supabase.table("conversaciones")
                        .select("id, bot_disabled, archivada, unread_count, ultimo_mensaje, metadata_json")
                        .not_.is_("ultimo_mensaje", "null")
                        .order("id")
                        .range(offset, offset + page_size - 1)
                        .execute()
                    )
                batch = res.data or []
                convs.extend(batch)
                if len(batch) < page_size:
                    break
                offset += page_size
            # Excluir conversaciones fantasma sin interacción real
            convs = [c for c in convs if es_conversacion_activa(c)]

            u_id_str = str(usuario_id) if usuario_id else None
            mis_chats = 0
            mis_no_leidos = 0
            sin_asignar = 0

            for c in convs:
                is_archived = bool(c.get("archivada") or c.get("estado_gestion") == "RESUELTO")
                c_asig = str(c.get("asignado_a_usuario_id") or "")
                c_unread = int(c.get("unread_count") or 0)
                c_bot_disabled = bool(c.get("bot_disabled"))

                if not is_archived:
                    if u_id_str and c_asig == u_id_str:
                        mis_chats += 1
                        if c_unread > 0:
                            mis_no_leidos += 1
                    # Sin asignar: cuando bot_disabled o estado_gestion == 'SIN_ASIGNAR' y no tiene operador
                    if not c_asig and (c_bot_disabled or c.get("estado_gestion") == "SIN_ASIGNAR"):
                        sin_asignar += 1

            derivados = sum(1 for c in convs if c.get("bot_disabled") and not (c.get("archivada") or c.get("estado_gestion") == "RESUELTO"))
            bot_activos = sum(1 for c in convs if not c.get("bot_disabled") and not (c.get("archivada") or c.get("estado_gestion") == "RESUELTO"))
            archivados = sum(1 for c in convs if c.get("archivada") or c.get("estado_gestion") == "RESUELTO")
            total_activas = len(convs) - archivados

            no_leidos_count = sum(1 for c in convs if int(c.get("unread_count") or 0) > 0 and not (c.get("archivada") or c.get("estado_gestion") == "RESUELTO"))
            total_mensajes_no_leidos = sum(int(c.get("unread_count") or 0) for c in convs if not (c.get("archivada") or c.get("estado_gestion") == "RESUELTO"))

            return {
                "mis_chats": mis_chats,
                "mis_no_leidos": mis_no_leidos,
                "sin_asignar": sin_asignar,
                "total_activas": total_activas,
                "no_leidos_count": no_leidos_count,
                "total_mensajes_no_leidos": total_mensajes_no_leidos,
                "derivados_humano": derivados,
                "bot_activos": bot_activos,
                "archivados": archivados
            }
        except Exception as e:
            if attempt == 0:
                logger.warning(f"Reintentando cálculo de métricas tras desconexión transitoria: {e}")
                time.sleep(0.15)
                continue
            logger.error(f"Error al calcular métricas de conversaciones: {e}")
            return default_metrics

def tomar_conversacion(conversacion_id: str, usuario_id: str, usuario_nombre: Optional[str] = None):
    """
    Autoasigna una conversación al operador actual, fija el estado a EN_GESTION
    y desactiva el bot para que no interfiera en la conversación.
    """
    if not supabase:
        return None
    try:
        c_meta = {}
        try:
            cur_conv = supabase.table("conversaciones").select("metadata_json").eq("id", conversacion_id).execute()
            if cur_conv.data and cur_conv.data[0].get("metadata_json"):
                c_meta = dict(cur_conv.data[0]["metadata_json"])
        except Exception:
            pass
        c_meta["modo_atencion"] = "humano"
        c_meta["bloqueo_humano_manual"] = True

        payload = {
            "asignado_a_usuario_id": usuario_id,
            "estado_gestion": "EN_GESTION",
            "bot_disabled": True,
            "archivada": False,
            "metadata_json": c_meta
        }
        res = supabase.table("conversaciones").update(payload).eq("id", conversacion_id).execute()
        conv = res.data[0] if res.data else None

        # Sincronizar en patient_conversations si existe
        try:
            supabase.table("patient_conversations").update({
                "assigned_agent_id": usuario_id,
                "bot_mode": "HUMAN_OPERATOR"
            }).eq("id", conversacion_id).execute()
        except Exception:
            pass

        # Registrar nota interna de auditoría
        nombre = usuario_nombre or "Operador CRM"
        try:
            supabase.table("mensajes").insert({
                "conversacion_id": conversacion_id,
                "emisor": "operador",
                "contenido": f"🔒 Caso tomado por {nombre}. Atención humana personalizada en curso.",
                "metadata_json": {
                    "is_internal_note": True,
                    "es_nota_interna": True,
                    "tipo": "nota_interna",
                    "tipo_evento": "ASIGNACION_TOMADA",
                    "operador_id": usuario_id,
                    "operador_nombre": nombre
                }
            }).execute()
        except Exception as err_msg:
            logger.warning(f"Error insertando nota de auditoría de asignación: {err_msg}")

        return conv
    except Exception as e:
        logger.error(f"Error al tomar conversación {conversacion_id}: {e}")
        return None

def derivar_conversacion(
    conversacion_id: str,
    nuevo_usuario_id: str,
    nota_traspaso: Optional[str] = None,
    origen_nombre: Optional[str] = None,
    destino_nombre: Optional[str] = None
):
    """
    Reasigna la conversación a otro operador, preserva el estado EN_GESTION
    e inserta una nota interna privada con el contexto clínico/administrativo de traspaso.
    """
    if not supabase:
        return None
    try:
        c_meta = {}
        prev_unread = 0
        try:
            cur_conv = supabase.table("conversaciones").select("metadata_json, unread_count").eq("id", conversacion_id).execute()
            if cur_conv.data:
                if cur_conv.data[0].get("metadata_json"):
                    c_meta = dict(cur_conv.data[0]["metadata_json"])
                prev_unread = int(cur_conv.data[0].get("unread_count") or 0)
        except Exception:
            pass
        now_iso = datetime.now(timezone.utc).isoformat()
        c_meta["modo_atencion"] = "humano"
        c_meta["bloqueo_humano_manual"] = True
        c_meta["ultima_derivacion_at"] = now_iso
        c_meta["derivado_por_nombre"] = origen_nombre or "Operador"

        payload = {
            "asignado_a_usuario_id": nuevo_usuario_id,
            "estado_gestion": "EN_GESTION",
            "bot_disabled": True,
            "archivada": False,
            "updated_at": now_iso,
            "ultimo_mensaje_at": now_iso,
            "unread_count": max(1, int(prev_unread or 0)),
            "metadata_json": c_meta
        }
        res = supabase.table("conversaciones").update(payload).eq("id", conversacion_id).execute()
        conv = res.data[0] if res.data else None

        # Sincronizar en patient_conversations
        try:
            supabase.table("patient_conversations").update({
                "assigned_agent_id": nuevo_usuario_id,
                "bot_mode": "HUMAN_OPERATOR"
            }).eq("id", conversacion_id).execute()
        except Exception:
            pass

        # Registrar nota interna de traspaso
        origen = origen_nombre or "Operador"
        destino = destino_nombre or "Asesor / Colega"
        detalle = f': "{nota_traspaso.strip()}"' if nota_traspaso and nota_traspaso.strip() else "."
        contenido_nota = f"🔄 Traspaso de caso: {origen} derivó la atención a {destino}{detalle}"

        try:
            supabase.table("mensajes").insert({
                "conversacion_id": conversacion_id,
                "emisor": "operador",
                "contenido": contenido_nota,
                "metadata_json": {
                    "is_internal_note": True,
                    "es_nota_interna": True,
                    "tipo": "nota_interna",
                    "tipo_evento": "DERIVACION_INTERNA",
                    "origen_nombre": origen,
                    "destino_id": nuevo_usuario_id,
                    "destino_nombre": destino,
                    "nota_traspaso": nota_traspaso
                }
            }).execute()
        except Exception as err_msg:
            logger.warning(f"Error insertando nota de traspaso: {err_msg}")

        return conv
    except Exception as e:
        logger.error(f"Error al derivar conversación {conversacion_id}: {e}")
        return None

def finalizar_conversacion(conversacion_id: str, usuario_nombre: Optional[str] = None):
    """
    Finaliza la atención del caso: fija estado_gestion a RESUELTO, archiva el chat,
    libera la asignación y reactiva inmediatamente el Bot IA para futuras consultas.
    """
    if not supabase:
        return None
    try:
        c_meta = {}
        try:
            cur_conv = supabase.table("conversaciones").select("metadata_json").eq("id", conversacion_id).execute()
            if cur_conv.data and cur_conv.data[0].get("metadata_json"):
                c_meta = dict(cur_conv.data[0]["metadata_json"])
        except Exception:
            pass
        c_meta["ultimo_mensaje_humano_at"] = 0
        c_meta["bloqueo_humano_manual"] = False
        c_meta["modo_atencion"] = "autonomo"
        c_meta["fallback_strikes"] = 0

        payload = {
            "estado_gestion": "RESUELTO",
            "archivada": True,
            "asignado_a_usuario_id": None,
            "bot_disabled": False,
            "metadata_json": c_meta
        }
        res = supabase.table("conversaciones").update(payload).eq("id", conversacion_id).execute()
        conv = res.data[0] if res.data else None

        # Sincronizar en patient_conversations
        try:
            supabase.table("patient_conversations").update({
                "assigned_agent_id": None,
                "bot_mode": "AI_AGENT"
            }).eq("id", conversacion_id).execute()
        except Exception:
            pass

        # Registrar nota de cierre
        nombre = usuario_nombre or "Operador CRM"
        try:
            supabase.table("mensajes").insert({
                "conversacion_id": conversacion_id,
                "emisor": "operador",
                "contenido": f"✅ Atención finalizada por {nombre}. El Asistente Virtual Gemini ha sido reactivado para futuras consultas.",
                "metadata_json": {
                    "is_internal_note": True,
                    "es_nota_interna": True,
                    "tipo": "nota_interna",
                    "tipo_evento": "CASO_FINALIZADO",
                    "operador_nombre": nombre
                }
            }).execute()
        except Exception as err_msg:
            logger.warning(f"Error insertando nota de finalización: {err_msg}")

        return conv
    except Exception as e:
        logger.error(f"Error al finalizar conversación {conversacion_id}: {e}")
        return None

def obtener_operadores_activos():
    """
    Retorna la lista de usuarios activos de usuarios_perfil junto con su rol
    para el selector del modal de derivación de casos.
    """
    if not supabase:
        return []
    try:
        res = supabase.table("usuarios_perfil").select(
            "id, email, nombre_completo, rol_id, avatar_url, roles(id, codigo, nombre)"
        ).eq("activo", True).order("nombre_completo").execute()
        return res.data or []
    except Exception as e:
        logger.error(f"Error al obtener operadores activos: {e}")
        return []

def guardar_transcripcion_mensaje(mensaje_id: str, transcripcion: str):
    """
    Actualiza el metadata_json del mensaje agregando el campo transcripcion.
    """
    if not supabase:
        return None
    try:
        res = supabase.table("mensajes").select("id, metadata_json").eq("id", mensaje_id).execute()
        if not res.data:
            return None
        msg = res.data[0]
        meta = msg.get("metadata_json") or {}
        if isinstance(meta, str):
            import json
            meta = json.loads(meta)
        meta["transcripcion"] = transcripcion
        
        update_res = supabase.table("mensajes").update({"metadata_json": meta}).eq("id", mensaje_id).execute()
        if update_res.data:
            return update_res.data[0]
        return None
    except Exception as e:
        logger.error(f"Error guardando transcripción del mensaje {mensaje_id}: {e}")
        return None

def obtener_mensajes_conversacion(
    conversacion_id: str,
    limit: Optional[int] = None,
    before: Optional[str] = None,
    before_id: Optional[str] = None,
    paginated: bool = False,
):
    """
    Retorna mensajes de una conversación ordenados cronológicamente (ASC).
    Si `paginated=True` (o se pasan `limit`/`before`), usa paginación Tail-First con cursor compuesto
    `(created_at, id)` y retorna `{"items", "has_more", "next_cursor"}` cuando `paginated=True`.
    """
    if not supabase:
        return {"items": [], "has_more": False, "next_cursor": None} if paginated else []
    try:
        if not paginated and limit is None and before is None:
            response = (
                supabase.table("mensajes")
                .select("*")
                .eq("conversacion_id", conversacion_id)
                .eq("linea", "linea_1")
                .order("created_at", desc=False)
                .execute()
            )
            return response.data or []

        safe_limit = max(1, min(int(limit or 50), 200))
        query = (
            supabase.table("mensajes")
            .select("*")
            .eq("conversacion_id", conversacion_id)
            .eq("linea", "linea_1")
        )
        if before:
            before_clean = str(before).strip()
            if before_id:
                bid_clean = str(before_id).strip()
                query = query.or_(f"created_at.lt.{before_clean},and(created_at.eq.{before_clean},id.lt.{bid_clean})")
            else:
                query = query.lt("created_at", before_clean)

        response = (
            query.order("created_at", desc=True)
            .order("id", desc=True)
            .limit(safe_limit + 1)
            .execute()
        )
        rows = response.data or []
        has_more = len(rows) > safe_limit
        page_rows = list(reversed(rows[:safe_limit]))

        if not paginated:
            return page_rows

        first_item = page_rows[0] if page_rows else None
        next_cursor = (
            {"created_at": first_item.get("created_at"), "id": first_item.get("id")}
            if (has_more and first_item)
            else None
        )
        return {"items": page_rows, "has_more": has_more, "next_cursor": next_cursor}
    except Exception as e:
        logger.error(f"Error al obtener mensajes para conversación {conversacion_id}: {e}")
        return {"items": [], "has_more": False, "next_cursor": None} if paginated else []

def marcar_mensajes_conversacion_leidos(conversacion_id: str):
    """
    Retorna la lista de whatsapp_message_ids y teléfono del paciente de los mensajes entrantes no leídos,
    resetea el unread_count de la conversación a 0 y actualiza los metadatos de los mensajes con leido_por_operador = True.
    """
    if not supabase:
        return {"whatsapp_message_ids": [], "telefono": None}
    try:
        import datetime
        import json

        # 1. Obtener conversación y teléfono del paciente
        conv_res = supabase.table("conversaciones").select("id, paciente_id, unread_count, metadata_json, pacientes(telefono)").eq("id", conversacion_id).execute()
        if not conv_res.data:
            return {"whatsapp_message_ids": [], "telefono": None}
        
        conv = conv_res.data[0]
        telefono = conv.get("pacientes", {}).get("telefono") if isinstance(conv.get("pacientes"), dict) else None

        # 2. Resetear unread_count a 0 en la conversación
        c_meta = conv.get("metadata_json") or {}
        if isinstance(c_meta, str):
            try:
                c_meta = json.loads(c_meta)
            except Exception:
                c_meta = {}
        current_unread = int(conv.get("unread_count") or 0)
        manual_unread = bool(c_meta.get("manual_unread", False))
        if current_unread > 0 or manual_unread:
            c_meta["manual_unread"] = False
            supabase.table("conversaciones").update({
                "unread_count": 0,
                "metadata_json": c_meta
            }).eq("id", conversacion_id).execute()

        # 3. Marcar mensajes no leídos del paciente
        msg_res = supabase.table("mensajes").select("id, metadata_json").eq("conversacion_id", conversacion_id).eq("emisor", "paciente").execute()
        whatsapp_ids = []
        for m in msg_res.data or []:
            meta = m.get("metadata_json") or {}
            if isinstance(meta, str):
                try:
                    meta = json.loads(meta)
                except Exception:
                    meta = {}
            
            w_id = meta.get("wamid") or meta.get("whatsapp_message_id")
            if not meta.get("leido_por_operador"):
                if w_id and str(w_id).startswith("wamid."):
                    whatsapp_ids.append(w_id)
                meta["leido_por_operador"] = True
                meta["leido_por_operador_at"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
                supabase.table("mensajes").update({"metadata_json": meta}).eq("id", m["id"]).execute()

        return {"whatsapp_message_ids": whatsapp_ids, "telefono": telefono}
    except Exception as e:
        logger.error(f"Error marcando mensajes como leídos en conversación {conversacion_id}: {e}")
        return {"whatsapp_message_ids": [], "telefono": None}

# ====================================================================
# GESTIÓN DE CONFIGURACIÓN DE NOMENCLADOR Y ARANCELES
# ====================================================================

# ====================================================================
# GESTIÓN DE NOMENCLADORES PROPIOS DEL CRM (MULTI-MONEDA: ARS / USD)
# ====================================================================

def list_nomencladores(solo_activos: bool = False):
    """
    Lista todos los nomencladores configurados en el CRM con conteo de prácticas.
    """
    if not supabase:
        return []
    try:
        query = supabase.table("nomencladores").select("*").order("created_at")
        if solo_activos:
            query = query.eq("activo", True)
        resp = query.execute()
        nomencladores = resp.data or []
        
        # Obtener recuento de prácticas por nomenclador
        for nom in nomencladores:
            p_resp = supabase.table("nomenclador_practicas")\
                .select("id", count="exact")\
                .eq("nomenclador_id", nom["id"])\
                .execute()
            nom["total_practicas"] = p_resp.count if p_resp.count is not None else len(p_resp.data or [])
            
        return nomencladores
    except Exception as e:
        logger.error(f"Error al listar nomencladores: {e}")
        return []

def get_nomenclador_by_id(nomenclador_id: str):
    """
    Obtiene un nomenclador por su ID.
    """
    if not supabase:
        return None
    try:
        resp = supabase.table("nomencladores").select("*").eq("id", nomenclador_id).execute()
        return resp.data[0] if resp.data else None
    except Exception as e:
        logger.error(f"Error al obtener nomenclador {nomenclador_id}: {e}")
        return None

def create_nomenclador(payload: dict):
    """
    Crea un nuevo catálogo / nomenclador en el CRM.
    """
    if not supabase:
        return None
    try:
        codigo = str(payload.get("codigo", "")).strip().upper()
        if not codigo:
            # Generar código automático basado en el nombre
            codigo = str(payload.get("nombre", "NOM")).strip().upper().replace(" ", "_")[:20]
        
        data = {
            "codigo": codigo,
            "nombre": str(payload.get("nombre", "")).strip(),
            "moneda_default": payload.get("moneda_default", "ARS").upper(),
            "descripcion": payload.get("descripcion", ""),
            "activo": payload.get("activo", True)
        }
        resp = supabase.table("nomencladores").insert(data).execute()
        return resp.data[0] if resp.data else None
    except Exception as e:
        logger.error(f"Error al crear nomenclador: {e}")
        raise

def update_nomenclador(nomenclador_id: str, payload: dict):
    """
    Actualiza datos de un nomenclador (nombre, moneda, descripción, estado).
    """
    if not supabase:
        return None
    try:
        data = {}
        if "nombre" in payload:
            data["nombre"] = str(payload["nombre"]).strip()
        if "moneda_default" in payload:
            data["moneda_default"] = payload["moneda_default"].upper()
        if "descripcion" in payload:
            data["descripcion"] = payload["descripcion"]
        if "activo" in payload:
            data["activo"] = bool(payload["activo"])

        resp = supabase.table("nomencladores").update(data).eq("id", nomenclador_id).execute()
        return resp.data[0] if resp.data else None
    except Exception as e:
        logger.error(f"Error al actualizar nomenclador {nomenclador_id}: {e}")
        raise

def delete_nomenclador(nomenclador_id: str):
    """
    Elimina un nomenclador y todas sus prácticas/aranceles asociados (en cascada).
    """
    if not supabase:
        return False
    try:
        supabase.table("nomencladores").delete().eq("id", nomenclador_id).execute()
        return True
    except Exception as e:
        logger.error(f"Error al eliminar nomenclador {nomenclador_id}: {e}")
        raise

# ====================================================================
# CATÁLOGO DE PRÁCTICAS Y ARANCELES CON VIGENCIAS Y MULTI-MONEDA
# ====================================================================

def list_practicas_con_arancel(
    nomenclador_id: Optional[str] = None, 
    fecha_consulta: Optional[str] = None,
    q: Optional[str] = None,
    solo_activas: bool = True,
    limit: int = 100,
    offset: int = 0
):
    """
    Lista las prácticas resolviendo el arancel vigente para la fecha indicada (o la fecha de hoy).
    """
    if not supabase:
        return {"total": 0, "practicas": []}
    
    from datetime import date
    fecha_ref = fecha_consulta or date.today().isoformat()
    
    try:
        # 1. Base query de prácticas
        query = supabase.table("nomenclador_practicas").select("*, nomencladores(id, nombre, codigo, moneda_default)")
        
        if nomenclador_id:
            query = query.eq("nomenclador_id", nomenclador_id)
        if solo_activas:
            query = query.eq("activo", True)
        if q and q.strip():
            term = q.strip().upper()
            # Búsqueda por código o nombre
            query = query.or_(f"codigo.ilike.%{term}%,nombre.ilike.%{term}%,categoria.ilike.%{term}%")
            
        resp = query.order("codigo").range(offset, offset + limit - 1).execute()
        practicas = resp.data or []
        
        if not practicas:
            return {"total": 0, "practicas": []}
            
        practica_ids = [p["id"] for p in practicas]
        
        # 2. Consultar aranceles vigentes para estas prácticas
        aranceles_resp = supabase.table("nomenclador_aranceles")\
            .select("*")\
            .in_("practica_id", practica_ids)\
            .lte("vigencia_desde", fecha_ref)\
            .order("vigencia_desde", desc=True)\
            .execute()
            
        aranceles_data = aranceles_resp.data or []
        
        # Mapear el arancel vigente (el primero más reciente cuya vigencia_hasta sea >= fecha_ref o null)
        arancel_vigente_map = {}
        for ar in aranceles_data:
            pid = ar["practica_id"]
            if pid in arancel_vigente_map:
                continue
            v_hasta = ar.get("vigencia_hasta")
            if not v_hasta or v_hasta >= fecha_ref:
                arancel_vigente_map[pid] = ar
                
        # Construir resultado combinado
        cats_map = _cargar_mapa_categorias_nomenclador()
        resultados = []
        for p in practicas:
            cat_info = cats_map.get(str(p.get("categoria_id") or "")) or {}
            nom_info = p.get("nomencladores") or {}
            moneda_default = nom_info.get("moneda_default", "ARS")
            ar = arancel_vigente_map.get(p["id"])
            
            if ar:
                precio = float(ar["precio"])
                moneda = ar.get("moneda", moneda_default)
                vig_desde = ar.get("vigencia_desde")
                vig_hasta = ar.get("vigencia_hasta")
                arancel_id = ar["id"]
                tiene_arancel = True
            else:
                precio = 0.0
                moneda = moneda_default
                vig_desde = None
                vig_hasta = None
                arancel_id = None
                tiene_arancel = False
                
            resultados.append({
                "id": p["id"],
                "nomenclador_id": p["nomenclador_id"],
                "nomenclador_nombre": nom_info.get("nombre", ""),
                "nomenclador_codigo": nom_info.get("codigo", ""),
                "codigo": p["codigo"],
                "nombre": p["nombre"],
                "categoria": p.get("categoria", "General"),
                "descripcion": p.get("descripcion", ""),
                "activo": p["activo"],
                "precio": precio,
                "moneda": moneda,
                "vigencia_desde": vig_desde,
                "vigencia_hasta": vig_hasta,
                "arancel_id": arancel_id,
                "tiene_arancel": tiene_arancel
            })
            
        return {"total": len(resultados), "practicas": resultados}
    except Exception as e:
        logger.error(f"Error al listar practicas con arancel: {e}")
        return {"total": 0, "practicas": []}

class CrmConflictError(Exception):
    """Excepción de conflicto de integridad funcional traducible a HTTP 409."""
    def __init__(self, detail: str, codigo: str = "CATEGORIA_EN_USO", practicas_afectadas: Optional[List[Dict[str, Any]]] = None):
        super().__init__(detail)
        self.detail = detail
        self.codigo = codigo
        self.practicas_afectadas = practicas_afectadas or []


_ALIAS_CATEGORIAS_NOMENCLADOR = {
    "prestaciones oftalmológicas": "prestaciones_oftalmologicas",
    "prestaciones oftalmologicas": "prestaciones_oftalmologicas",
    "cirugia": "cirugias",
    "cirugía": "cirugias",
    "cirugias": "cirugias",
    "cirugías": "cirugias",
    "lasik": "lasik",
    "lentes intraoculares": "lentes_intraoculares",
    "lente": "lentes_intraoculares",
    "lentes": "lentes_intraoculares",
    "antigeogenico": "antiangiogenicos",
    "antiangiogenico": "antiangiogenicos",
    "antiangiogénico": "antiangiogenicos",
    "antiangiogenicos": "antiangiogenicos",
    "antiangiogénicos": "antiangiogenicos",
    "anestesia": "anestesia",
    "material": "materiales_y_elementos",
    "elemento": "materiales_y_elementos",
    "elementos": "materiales_y_elementos",
    "materiales y elementos": "materiales_y_elementos",
    "anillos": "anillos_intracorneales",
    "anillos intracorneales": "anillos_intracorneales",
    "general": "general",
}


def _normalizar_slug_categoria(texto: str) -> str:
    import unicodedata
    s = unicodedata.normalize("NFKD", str(texto or "").strip().lower())
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = re.sub(r"[^a-z0-9]+", "_", s).strip("_")
    return s or "categoria"


def _validar_exclusividad_flags_categoria(
    es_lio_comercial: bool,
    permite_requiere_lente: bool,
    es_insumo: bool,
) -> None:
    if (int(bool(es_lio_comercial)) + int(bool(permite_requiere_lente)) + int(bool(es_insumo))) > 1:
        raise ValueError(
            "Una categoría solo puede tener un rol exclusivo activo: es_lio_comercial, permite_requiere_lente o es_insumo."
        )


def _cargar_mapa_categorias_nomenclador() -> Dict[str, Dict[str, Any]]:
    """Retorna {id_str: categoria_dict} con todas las filas de nomenclador_categorias."""
    if not supabase:
        return {}
    try:
        resp = supabase.table("nomenclador_categorias").select("*").order("orden").order("created_at").execute()
        return {str(c["id"]): c for c in (resp.data or []) if c.get("id")}
    except Exception as e:
        logger.warning(f"Aviso cargando nomenclador_categorias: {e}")
        return {}


def _resolver_categoria_practica(
    categoria_id: Optional[str] = None,
    categoria_texto: Optional[str] = None,
    permitir_fallback_general: bool = False,
) -> Optional[Dict[str, Any]]:
    """Resuelve la categoría en nomenclador_categorias por UUID o nombre/alias."""
    cats_map = _cargar_mapa_categorias_nomenclador()
    if not cats_map:
        return None

    if categoria_id:
        cid = str(categoria_id).strip()
        if cid in cats_map:
            cat = cats_map[cid]
            if not cat.get("activo", True):
                raise ValueError(f"La categoría '{cat.get('nombre')}' está inactiva.")
            return cat
        raise ValueError(f"Categoría con id '{cid}' no existe.")

    raw_txt = str(categoria_texto or "").strip()
    norm_txt = raw_txt.lower()
    if norm_txt:
        for c in cats_map.values():
            if str(c.get("nombre") or "").strip().lower() == norm_txt:
                if not c.get("activo", True):
                    raise ValueError(f"La categoría '{c.get('nombre')}' está inactiva.")
                return c
        slug_alias = _ALIAS_CATEGORIAS_NOMENCLADOR.get(norm_txt)
        if slug_alias:
            for c in cats_map.values():
                if c.get("slug") == slug_alias:
                    return c

    if permitir_fallback_general or not raw_txt:
        for c in cats_map.values():
            if c.get("slug") == "general":
                return c
        return next(iter(cats_map.values()), None)

    raise ValueError(f"Categoría '{raw_txt}' no reconocida en el catálogo de categorías.")


def _validar_codigos_lios_habilitados(codigos: List[str]) -> List[str]:
    """Valida que cada código en lios_habilitados sea un LIO comercial activo con >=1 familia clínica."""
    limpios: List[str] = []
    vistos = set()
    for c in (codigos or []):
        cu = str(c or "").strip().upper()
        if cu and cu not in vistos:
            vistos.add(cu)
            limpios.append(cu)
    if not limpios:
        raise ValueError("Cuando requiere_lente = true debe habilitar al menos un LIO comercial válido en 6. LIOs & Precios.")

    if not supabase:
        return limpios

    cats_map = _cargar_mapa_categorias_nomenclador()
    fam_map = _cargar_mapa_modelos_lio_activos()
    p_resp = supabase.table("nomenclador_practicas").select(
        "id, codigo, nombre, activo, categoria_id, familias_lio_ids"
    ).in_("codigo", limpios).execute()
    por_codigo = {str(p.get("codigo") or "").strip().upper(): p for p in (p_resp.data or [])}

    for cod in limpios:
        p = por_codigo.get(cod)
        if not p or not p.get("activo", True):
            raise ValueError(f"El código '{cod}' en lios_habilitados no existe o está inactivo.")
        cat = cats_map.get(str(p.get("categoria_id") or ""))
        if cats_map and (not cat or not cat.get("es_lio_comercial")):
            raise ValueError(f"El código '{cod}' no pertenece a una categoría con es_lio_comercial = true.")
        fams = [str(f).strip() for f in (p.get("familias_lio_ids") or []) if str(f or "").strip()]
        fams_activas = [fid for fid in fams if fam_map.get(fid, {}).get("activo", True)] if fam_map else fams
        if not fams_activas:
            raise ValueError(f"El LIO comercial '{cod}' debe tener al menos una familia clínica activa vinculada en modelos_lio.")
    return limpios


def _validar_familias_lio_ids_activas(familias_lio_ids: List[str]) -> List[str]:
    limpias: List[str] = []
    vistos = set()
    for fid in (familias_lio_ids or []):
        s = str(fid or "").strip()
        if s and s not in vistos:
            vistos.add(s)
            limpias.append(s)
    if not limpias:
        raise ValueError("Un LIO comercial debe vincularse al menos a una familia clínica activa en modelos_lio.")
    fam_map = _cargar_mapa_modelos_lio_activos()
    if fam_map:
        activas = [fid for fid in limpias if fid in fam_map and fam_map[fid].get("activo", True)]
        if len(activas) != len(limpias):
            raise ValueError("Una o más familias de modelos_lio seleccionadas no existen o están inactivas.")
    return limpias


def _verificar_lio_comercial_en_uso_409(codigo: str) -> None:
    if not supabase or not codigo:
        return
    cod_up = str(codigo).strip().upper()
    resp = supabase.table("nomenclador_practicas").select(
        "id, codigo, nombre, lios_habilitados"
    ).eq("activo", True).contains("lios_habilitados", [cod_up]).execute()
    afectadas = [
        {"id": r["id"], "codigo": r["codigo"], "nombre": r["nombre"], "motivo": f"Referencia al LIO '{cod_up}' en lios_habilitados"}
        for r in (resp.data or [])
        if str(r.get("codigo") or "").upper() != cod_up
    ]
    if afectadas:
        raise CrmConflictError(
            detail=f"No se puede desactivar ni reclasificar el LIO '{cod_up}' porque está habilitado en {len(afectadas)} práctica(s) activa(s).",
            codigo="LIO_EN_USO",
            practicas_afectadas=afectadas,
        )


def _verificar_familia_lio_en_uso_409(modelo_id: str) -> None:
    if not supabase or not modelo_id:
        return
    mid = str(modelo_id).strip()
    resp = supabase.table("nomenclador_practicas").select(
        "id, codigo, nombre, familias_lio_ids"
    ).eq("activo", True).execute()
    afectadas = []
    for r in (resp.data or []):
        fams = [str(f).strip() for f in (r.get("familias_lio_ids") or []) if str(f or "").strip()]
        if mid in fams:
            afectadas.append({
                "id": r["id"],
                "codigo": r["codigo"],
                "nombre": r["nombre"],
                "motivo": "Vinculado a esta familia clínica de LIO",
            })
    if afectadas:
        raise CrmConflictError(
            detail=f"No se puede desactivar o eliminar la familia LIO porque está vinculada a {len(afectadas)} práctica(s) comercial(es) activa(s).",
            codigo="FAMILIA_LIO_EN_USO",
            practicas_afectadas=afectadas,
        )


def listar_categorias_nomenclador(solo_activas: bool = False) -> List[Dict[str, Any]]:
    if not supabase:
        return []
    try:
        q = supabase.table("nomenclador_categorias").select("*")
        if solo_activas:
            q = q.eq("activo", True)
        cats_resp = q.order("orden").order("created_at").execute()
        cats = cats_resp.data or []
        p_resp = supabase.table("nomenclador_practicas").select("id, categoria_id").eq("activo", True).execute()
        conteos: Dict[str, int] = {}
        for p in (p_resp.data or []):
            cid = str(p.get("categoria_id") or "")
            if cid:
                conteos[cid] = conteos.get(cid, 0) + 1
        for c in cats:
            c["practicas_activas_count"] = conteos.get(str(c["id"]), 0)
        return cats
    except Exception as e:
        logger.error(f"Error al listar categorías del nomenclador: {e}")
        return []


def crear_categoria_nomenclador(payload: Dict[str, Any]) -> Dict[str, Any]:
    if not supabase:
        raise RuntimeError("Supabase no está conectado.")
    nombre = str(payload.get("nombre") or "").strip()
    if not nombre:
        raise ValueError("El nombre de la categoría es obligatorio.")
    es_lio = bool(payload.get("es_lio_comercial", False))
    perm_lente = bool(payload.get("permite_requiere_lente", False))
    es_insumo = bool(payload.get("es_insumo", False))
    _validar_exclusividad_flags_categoria(es_lio, perm_lente, es_insumo)

    slug = _normalizar_slug_categoria(payload.get("slug") or nombre)
    orden = int(payload.get("orden") or 100)
    cats_map = _cargar_mapa_categorias_nomenclador()
    for c in cats_map.values():
        if str(c.get("nombre") or "").strip().lower() == nombre.lower() or c.get("slug") == slug:
            raise CrmConflictError(
                detail=f"Ya existe una categoría con el nombre o slug '{nombre}'.",
                codigo="CATEGORIA_DUPLICADA",
                practicas_afectadas=[],
            )
    resp = supabase.table("nomenclador_categorias").insert({
        "nombre": nombre,
        "slug": slug,
        "es_lio_comercial": es_lio,
        "permite_requiere_lente": perm_lente,
        "es_insumo": es_insumo,
        "orden": orden,
        "activo": True,
    }).execute()
    if not resp.data:
        raise RuntimeError("No se pudo crear la categoría.")
    cat = resp.data[0]
    cat["practicas_activas_count"] = 0
    return cat


def actualizar_categoria_nomenclador(categoria_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    if not supabase:
        raise RuntimeError("Supabase no está conectado.")
    cats_map = _cargar_mapa_categorias_nomenclador()
    actual = cats_map.get(str(categoria_id))
    if not actual:
        raise ValueError("Categoría no encontrada.")

    nombre = str(payload.get("nombre") if payload.get("nombre") is not None else actual["nombre"]).strip()
    if not nombre:
        raise ValueError("El nombre de la categoría es obligatorio.")
    es_lio = bool(payload.get("es_lio_comercial") if "es_lio_comercial" in payload else actual.get("es_lio_comercial", False))
    perm_lente = bool(payload.get("permite_requiere_lente") if "permite_requiere_lente" in payload else actual.get("permite_requiere_lente", False))
    es_insumo = bool(payload.get("es_insumo") if "es_insumo" in payload else actual.get("es_insumo", False))
    _validar_exclusividad_flags_categoria(es_lio, perm_lente, es_insumo)

    for cid, c in cats_map.items():
        if cid != str(categoria_id) and str(c.get("nombre") or "").strip().lower() == nombre.lower():
            raise CrmConflictError(
                detail=f"Ya existe otra categoría con el nombre '{nombre}'.",
                codigo="CATEGORIA_DUPLICADA",
                practicas_afectadas=[],
            )

    p_resp = supabase.table("nomenclador_practicas").select(
        "id, codigo, nombre, requiere_lente, familias_lio_ids"
    ).eq("categoria_id", categoria_id).eq("activo", True).execute()
    practicas_cat = p_resp.data or []
    afectadas: List[Dict[str, Any]] = []

    if es_lio and not actual.get("es_lio_comercial"):
        for p in practicas_cat:
            if p.get("requiere_lente"):
                afectadas.append({"id": p["id"], "codigo": p["codigo"], "nombre": p["nombre"], "motivo": "Tiene requiere_lente = true"})
            elif not (p.get("familias_lio_ids") or []):
                afectadas.append({"id": p["id"], "codigo": p["codigo"], "nombre": p["nombre"], "motivo": "No posee familias_lio_ids configuradas"})
    if not perm_lente and actual.get("permite_requiere_lente"):
        for p in practicas_cat:
            if p.get("requiere_lente"):
                afectadas.append({"id": p["id"], "codigo": p["codigo"], "nombre": p["nombre"], "motivo": "Tiene requiere_lente = true"})
    if not es_lio and actual.get("es_lio_comercial"):
        for p in practicas_cat:
            cod_up = str(p.get("codigo") or "").strip().upper()
            if p.get("familias_lio_ids"):
                afectadas.append({"id": p["id"], "codigo": p["codigo"], "nombre": p["nombre"], "motivo": "Posee familias_lio_ids vinculadas"})
            else:
                try:
                    _verificar_lio_comercial_en_uso_409(cod_up)
                except CrmConflictError as ce:
                    afectadas.extend(ce.practicas_afectadas)

    if afectadas:
        raise CrmConflictError(
            detail=f"No se puede cambiar el rol de la categoría '{actual['nombre']}' porque hay {len(afectadas)} práctica(s) incompatible(s).",
            codigo="CATEGORIA_EN_USO",
            practicas_afectadas=afectadas,
        )

    upd: Dict[str, Any] = {
        "nombre": nombre,
        "es_lio_comercial": es_lio,
        "permite_requiere_lente": perm_lente,
        "es_insumo": es_insumo,
        "orden": int(payload.get("orden") if payload.get("orden") is not None else actual.get("orden", 100)),
        "updated_at": "now()",
    }
    if payload.get("slug"):
        upd["slug"] = _normalizar_slug_categoria(payload["slug"])

    resp = supabase.table("nomenclador_categorias").update(upd).eq("id", categoria_id).execute()
    if not resp.data:
        raise ValueError("No se pudo actualizar la categoría.")
    cat = resp.data[0]
    cat["practicas_activas_count"] = len(practicas_cat)
    return cat


def cambiar_estado_categoria_nomenclador(categoria_id: str, activo: bool) -> Dict[str, Any]:
    if not supabase:
        raise RuntimeError("Supabase no está conectado.")
    cats_map = _cargar_mapa_categorias_nomenclador()
    actual = cats_map.get(str(categoria_id))
    if not actual:
        raise ValueError("Categoría no encontrada.")

    if not activo:
        if actual.get("slug") == "general":
            raise CrmConflictError(
                detail="La categoría del sistema 'General' no puede desactivarse porque actúa como respaldo obligatorio.",
                codigo="CATEGORIA_EN_USO",
                practicas_afectadas=[],
            )
        p_resp = supabase.table("nomenclador_practicas").select("id, codigo, nombre").eq("categoria_id", categoria_id).eq("activo", True).execute()
        practicas_activas = p_resp.data or []
        if practicas_activas:
            raise CrmConflictError(
                detail=f"No se puede desactivar la categoría '{actual['nombre']}' porque tiene {len(practicas_activas)} práctica(s) activa(s).",
                codigo="CATEGORIA_EN_USO",
                practicas_afectadas=[
                    {"id": p["id"], "codigo": p["codigo"], "nombre": p["nombre"], "motivo": "Pertenece a esta categoría"}
                    for p in practicas_activas
                ],
            )

    resp = supabase.table("nomenclador_categorias").update({"activo": bool(activo), "updated_at": "now()"}).eq("id", categoria_id).execute()
    if not resp.data:
        raise ValueError("No se pudo cambiar el estado de la categoría.")
    return resp.data[0]


def create_or_update_practica(payload: dict):
    """
    Crea o actualiza una práctica y su arancel inicial.
    """
    if not supabase:
        return None
    from datetime import date
    try:
        nomenclador_id = payload["nomenclador_id"]
        codigo = str(payload["codigo"]).strip().upper()
        nombre = str(payload["nombre"]).strip()
        cat_obj = _resolver_categoria_practica(payload.get("categoria_id"), payload.get("categoria"))
        categoria = cat_obj["nombre"] if cat_obj else str(payload.get("categoria") or "General").strip()
        descripcion = payload.get("descripcion", "")
        activo = payload.get("activo", True)
        
        # 1. Upsert de la práctica
        p_data = {
            "nomenclador_id": nomenclador_id,
            "codigo": codigo,
            "nombre": nombre,
            "categoria": categoria,
            "descripcion": descripcion,
            "activo": activo
        }
        if cat_obj:
            p_data["categoria_id"] = cat_obj["id"]
        if cat_obj and cat_obj.get("es_lio_comercial"):
            p_data["requiere_lente"] = False
            p_data["lios_habilitados"] = []
            if "familias_lio_ids" in payload:
                p_data["familias_lio_ids"] = _validar_familias_lio_ids_activas(payload.get("familias_lio_ids") or [])
        elif payload.get("requiere_lente"):
            if cat_obj and not cat_obj.get("permite_requiere_lente"):
                raise ValueError(f"La categoría '{categoria}' no permite activar requiere_lente.")
            p_data["requiere_lente"] = True
            p_data["lios_habilitados"] = _validar_codigos_lios_habilitados(payload.get("lios_habilitados") or [])

        p_resp = supabase.table("nomenclador_practicas").upsert(
            p_data,
            on_conflict="nomenclador_id,codigo"
        ).execute()
        
        if not p_resp.data:
            raise Exception("No se pudo guardar la práctica.")
        practica = p_resp.data[0]
        
        # 2. Si se especificó precio, crear o actualizar arancel
        if "precio" in payload and payload["precio"] is not None:
            precio = float(payload["precio"])
            moneda = payload.get("moneda", "ARS").upper()
            vig_desde = payload.get("vigencia_desde") or date.today().isoformat()
            vig_hasta = payload.get("vigencia_hasta")
            
            ar_data = {
                "practica_id": practica["id"],
                "precio": precio,
                "moneda": moneda,
                "vigencia_desde": vig_desde,
                "vigencia_hasta": vig_hasta,
                "observaciones": payload.get("observaciones", "Carga inicial"),
                "activo": True
            }
            supabase.table("nomenclador_aranceles").insert(ar_data).execute()
            
        return practica
    except Exception as e:
        logger.error(f"Error al crear/actualizar práctica: {e}")
        raise

def delete_practica(practica_id: str):
    """
    Elimina una práctica del catálogo.
    """
    if not supabase:
        return False
    try:
        supabase.table("nomenclador_practicas").delete().eq("id", practica_id).execute()
        return True
    except Exception as e:
        logger.error(f"Error al eliminar practica {practica_id}: {e}")
        raise

def upsert_arancel_practica(practica_id: str, payload: dict):
    """
    Registra un nuevo arancel con vigencia para una práctica.
    """
    if not supabase:
        return None
    from datetime import date
    try:
        data = {
            "practica_id": practica_id,
            "precio": float(payload["precio"]),
            "moneda": payload.get("moneda", "ARS").upper(),
            "vigencia_desde": payload.get("vigencia_desde") or date.today().isoformat(),
            "vigencia_hasta": payload.get("vigencia_hasta"),
            "observaciones": payload.get("observaciones", ""),
            "activo": payload.get("activo", True)
        }
        resp = supabase.table("nomenclador_aranceles").insert(data).execute()
        return resp.data[0] if resp.data else None
    except Exception as e:
        logger.error(f"Error al guardar arancel para práctica {practica_id}: {e}")
        raise

def enriquecer_practicas_geclisa_con_crm(geclisa_practicas: list) -> list:
    """
    Cruza una lista de prácticas obtenidas de Geclisa con la base de datos local de Supabase.
    Identifica si ya están registradas en el CRM, adjunta su arancel actual, moneda y vigencias.
    """
    if not supabase or not geclisa_practicas:
        return geclisa_practicas
        
    from datetime import date
    today_str = date.today().isoformat()
    
    try:
        # Extraer códigos únicos
        codigos = list(set(str(p.get("nomCod") or p.get("codigo") or "").strip().upper() for p in geclisa_practicas if p.get("nomCod") or p.get("codigo")))
        if not codigos:
            return geclisa_practicas
            
        # Buscar en nomenclador_practicas
        p_resp = supabase.table("nomenclador_practicas")\
            .select("id, codigo, nombre, categoria, descripcion, nomenclador_id, nomencladores(id, nombre, codigo, moneda_default)")\
            .in_("codigo", codigos)\
            .execute()
            
        crm_practicas = p_resp.data or []
        if not crm_practicas:
            for p in geclisa_practicas:
                p["ya_en_crm"] = False
                p["precio_crm"] = 0.0
                p["moneda_crm"] = "ARS"
            return geclisa_practicas
            
        crm_map = {p["codigo"].upper(): p for p in crm_practicas}
        p_ids = [p["id"] for p in crm_practicas]
        
        # Buscar aranceles vigentes
        ar_resp = supabase.table("nomenclador_aranceles")\
            .select("*")\
            .in_("practica_id", p_ids)\
            .order("vigencia_desde", desc=True)\
            .execute()
            
        ar_map = {}
        for ar in (ar_resp.data or []):
            pid = ar["practica_id"]
            if pid not in ar_map:
                ar_map[pid] = ar
                
        resultados = []
        for gp in geclisa_practicas:
            cod = str(gp.get("nomCod") or gp.get("codigo") or "").strip().upper()
            crm_p = crm_map.get(cod)
            
            item = dict(gp)
            item["nomCod"] = cod
            item["nombre"] = gp.get("nombre") or gp.get("practica") or (crm_p["nombre"] if crm_p else f"Práctica {cod}")
            
            if crm_p:
                item["ya_en_crm"] = True
                item["crm_practica_id"] = crm_p["id"]
                item["categoria"] = crm_p.get("categoria", "General")
                nom_info = crm_p.get("nomencladores") or {}
                
                ar = ar_map.get(crm_p["id"])
                if ar:
                    item["precio_crm"] = float(ar.get("precio", 0.0))
                    item["moneda_crm"] = ar.get("moneda") or nom_info.get("moneda_default", "ARS")
                    item["vigencia_desde"] = ar.get("vigencia_desde")
                    item["vigencia_hasta"] = ar.get("vigencia_hasta")
                    item["arancel_activo"] = ar.get("activo", True)
                else:
                    item["precio_crm"] = 0.0
                    item["moneda_crm"] = nom_info.get("moneda_default", "ARS")
                    item["vigencia_desde"] = None
                    item["vigencia_hasta"] = None
                    item["arancel_activo"] = False
            else:
                item["ya_en_crm"] = False
                item["crm_practica_id"] = None
                item["precio_crm"] = 0.0
                item["moneda_crm"] = "ARS"
                item["vigencia_desde"] = None
                item["vigencia_hasta"] = None
                item["arancel_activo"] = False
                
            resultados.append(item)
            
        return resultados
    except Exception as e:
        logger.error(f"Error al enriquecer prácticas Geclisa con CRM: {e}")
        return geclisa_practicas

def guardar_practica_crm_con_arancel(payload: dict):
    """
    Guarda o actualiza una práctica (sea de Geclisa o Manual) y registra su arancel con vigencia.
    """
    if not supabase:
        return None
        
    from datetime import date
    today_str = date.today().isoformat()
    
    try:
        codigo = str(payload.get("codigo") or payload.get("nomCod") or "").strip().upper()
        nombre = str(payload.get("nombre") or payload.get("practica") or "").strip()
        cat_obj = _resolver_categoria_practica(payload.get("categoria_id"), payload.get("categoria"))
        categoria = cat_obj["nombre"] if cat_obj else str(payload.get("categoria") or "General").strip()
        descripcion = str(payload.get("descripcion") or "").strip()
        origen = str(payload.get("origen") or "GECLISA").upper() # 'GECLISA' o 'MANUAL'
        
        precio = float(payload.get("precio", 0.0) or 0.0)
        moneda = str(payload.get("moneda") or "ARS").upper()
        vig_desde = payload.get("vigencia_desde") or today_str
        vig_hasta = payload.get("vigencia_hasta") or None
        
        # 1. Obtener o resolver nomenclador_id basado en la moneda (NOM_ARS o NOM_USD)
        nom_codigo = "NOM_USD" if moneda == "USD" else "NOM_ARS"
        nom_resp = supabase.table("nomencladores").select("id").eq("codigo", nom_codigo).limit(1).execute()
        if nom_resp.data:
            nomenclador_id = nom_resp.data[0]["id"]
        else:
            # Fallback a cualquier nomenclador activo
            nom_any = supabase.table("nomencladores").select("id").limit(1).execute()
            nomenclador_id = nom_any.data[0]["id"] if nom_any.data else None
            
        # 2. Upsert en nomenclador_practicas
        p_data = {
            "nomenclador_id": nomenclador_id,
            "codigo": codigo,
            "nombre": nombre,
            "categoria": categoria,
            "descripcion": f"[ORIGEN:{origen}] {descripcion}".strip(),
            "activo": True
        }
        if cat_obj:
            p_data["categoria_id"] = cat_obj["id"]
        if cat_obj and cat_obj.get("es_lio_comercial"):
            p_data["requiere_lente"] = False
            p_data["lios_habilitados"] = []
            if "familias_lio_ids" in payload:
                p_data["familias_lio_ids"] = _validar_familias_lio_ids_activas(payload.get("familias_lio_ids") or [])
        elif payload.get("requiere_lente"):
            if cat_obj and not cat_obj.get("permite_requiere_lente"):
                raise ValueError(f"La categoría '{categoria}' no permite activar requiere_lente.")
            p_data["requiere_lente"] = True
            p_data["lios_habilitados"] = _validar_codigos_lios_habilitados(payload.get("lios_habilitados") or [])
        
        p_resp = supabase.table("nomenclador_practicas").upsert(
            p_data,
            on_conflict="nomenclador_id,codigo"
        ).execute()
        
        if not p_resp.data:
            raise Exception("No se pudo guardar el registro de la práctica en Supabase.")
            
        practica = p_resp.data[0]
        practica_id = practica["id"]
        
        # 3. Registrar / Actualizar arancel con vigencia
        ar_data = {
            "practica_id": practica_id,
            "precio": precio,
            "moneda": moneda,
            "vigencia_desde": vig_desde,
            "vigencia_hasta": vig_hasta,
            "observaciones": f"Configurado vía CRM ({origen})",
            "activo": True
        }
        
        ar_resp = supabase.table("nomenclador_aranceles").insert(ar_data).execute()
        arancel = ar_resp.data[0] if ar_resp.data else ar_data
        
        return {
            "success": True,
            "practica": practica,
            "arancel": arancel
        }
    except Exception as e:
        logger.error(f"Error al guardar práctica con arancel: {e}")
        raise

def _normalizar_condicion_toricidad(
    valor: Optional[str] = None,
    codigo: Optional[str] = None,
    nombre: Optional[str] = None,
) -> str:
    """Normaliza la condición de toricidad a 'esferico', 'torico' o 'ambos'."""
    v = str(valor or "").strip().lower()
    if v in ("esferico", "torico", "ambos"):
        return v
    cod_up = str(codigo or "").strip().upper()
    nom_low = str(nombre or "").strip().lower()
    if cod_up in ("MULTIFOCAL", "EXPAND"):
        return "ambos"
    if (
        "toric" in nom_low
        or "tóric" in nom_low
        or "toric" in cod_up.lower()
        or cod_up in ("CLAREONT", "TRIFOCALT", "VIVTYT", "ICLHT", "ICLT")
        or (len(cod_up) >= 3 and cod_up.endswith("T"))
    ):
        return "torico"
    return "esferico"


def _extraer_vinculo_lio_practica(practica: Dict[str, Any]) -> tuple:
    """
    Extrae (familias_lio_ids, condicion_toricidad) desde una fila de nomenclador_practicas,
    con fallback a indicaciones_reglas_cirujano._lio_vinculo y heurística por nombre/código
    para tolerar entornos donde la migración SQL aún no se haya ejecutado.
    """
    reglas = practica.get("indicaciones_reglas_cirujano")
    vinculo_fb = reglas.get("_lio_vinculo") if isinstance(reglas, dict) else None
    if not isinstance(vinculo_fb, dict):
        vinculo_fb = {}

    raw_fams = practica.get("familias_lio_ids")
    if raw_fams is None or (isinstance(raw_fams, list) and len(raw_fams) == 0):
        raw_fams = vinculo_fb.get("familias_lio_ids")

    familias_ids: List[str] = []
    if isinstance(raw_fams, list):
        vistos = set()
        for fid in raw_fams:
            s = str(fid or "").strip()
            if s and s not in vistos:
                vistos.add(s)
                familias_ids.append(s)

    cond_raw = practica.get("condicion_toricidad") or vinculo_fb.get("condicion_toricidad")
    condicion = _normalizar_condicion_toricidad(
        cond_raw,
        codigo=practica.get("codigo"),
        nombre=practica.get("nombre"),
    )
    return familias_ids, condicion


def _nombre_canonico_familia_lio(fam: Optional[Dict[str, Any]]) -> Optional[str]:
    if not isinstance(fam, dict) or not fam.get("modelo"):
        return None
    modelo = str(fam.get("modelo") or "").strip()
    marca = str(fam.get("marca") or "").strip()
    return f"{modelo} ({marca})" if marca else modelo


def _cargar_mapa_modelos_lio_activos() -> Dict[str, Dict[str, Any]]:
    """Retorna {id_str: familia_dict} para todas las familias registradas en modelos_lio."""
    if not supabase:
        return {}
    try:
        resp = supabase.table("modelos_lio").select(
            "id, marca, modelo, tipo_optica, constante_a, admite_toricos, apto_sulcus, naturaleza_clinica, requiere_biometria, activo"
        ).execute()
        return {str(f["id"]): f for f in (resp.data or []) if f.get("id")}
    except Exception as e:
        logger.warning(f"Aviso cargando mapa de modelos_lio: {e}")
        return {}


def _normalizar_texto_desc_cirugia(texto: Optional[str]) -> str:
    if not texto:
        return ""
    import unicodedata
    sin_acentos = "".join(
        c for c in unicodedata.normalize("NFD", str(texto))
        if unicodedata.category(c) != "Mn"
    )
    return " ".join(sin_acentos.strip().upper().split())


def _normalizar_codigo_desc_cirugia(codigo: Optional[str]) -> str:
    return str(codigo or "").strip().upper()


def listar_plantillas_descripcion_cirugia() -> List[Dict[str, Any]]:
    if not supabase:
        return []
    try:
        resp = supabase.table("plantillas_descripcion_cirugia").select("*").order("nombre").execute()
        plantillas = resp.data or []
        p_resp = (
            supabase.table("nomenclador_practicas")
            .select("codigo, nombre, descripcion_cirugia_plantilla_id")
            .eq("activo", True)
            .not_.is_("descripcion_cirugia_plantilla_id", "null")
            .execute()
        )
        codigos_por_plantilla: Dict[str, List[str]] = {}
        vistos_por_plantilla: Dict[str, set] = {}
        for row in (p_resp.data or []):
            pid = str(row.get("descripcion_cirugia_plantilla_id") or "").strip()
            cod = _normalizar_codigo_desc_cirugia(row.get("codigo"))
            if not pid or not cod:
                continue
            vistos = vistos_por_plantilla.setdefault(pid, set())
            if cod not in vistos:
                vistos.add(cod)
                codigos_por_plantilla.setdefault(pid, []).append(cod)

        for pl in plantillas:
            pid = str(pl.get("id") or "")
            pl["codigos_asociados"] = sorted(codigos_por_plantilla.get(pid, []))
        return plantillas
    except Exception as e:
        logger.error(f"Error listando plantillas de descripción quirúrgica: {e}")
        return []


def guardar_plantilla_descripcion_cirugia(payload: Dict[str, Any], plantilla_id: Optional[str] = None) -> Dict[str, Any]:
    if not supabase:
        return {}
    nombre = str(payload.get("nombre") or "").strip()
    contenido = str(payload.get("contenido") or "").strip()
    if not nombre or not contenido:
        raise ValueError("El nombre y el contenido de la descripción quirúrgica son obligatorios.")
    data = {
        "nombre": nombre,
        "contenido": contenido,
        "updated_at": "now()",
    }
    if plantilla_id:
        resp = supabase.table("plantillas_descripcion_cirugia").update(data).eq("id", plantilla_id).execute()
    else:
        resp = supabase.table("plantillas_descripcion_cirugia").insert(data).execute()
    if not resp.data:
        raise Exception("No se pudo guardar la plantilla de descripción quirúrgica.")
    return resp.data[0]


def eliminar_plantilla_descripcion_cirugia(plantilla_id: str) -> bool:
    if not supabase or not plantilla_id:
        return False
    supabase.table("plantillas_descripcion_cirugia").delete().eq("id", plantilla_id).execute()
    return True


def asociar_codigos_plantilla_descripcion_cirugia(plantilla_id: str, codigos: List[str]) -> Dict[str, Any]:
    if not supabase or not plantilla_id:
        return {"actualizados": 0, "desvinculados": 0}
    codigos_norm = {_normalizar_codigo_desc_cirugia(c) for c in (codigos or []) if _normalizar_codigo_desc_cirugia(c)}
    filas_resp = (
        supabase.table("nomenclador_practicas")
        .select("id, codigo, descripcion_cirugia_plantilla_id")
        .eq("activo", True)
        .execute()
    )
    ids_vincular: List[str] = []
    ids_desvincular: List[str] = []
    for row in (filas_resp.data or []):
        rid = row.get("id")
        cod = _normalizar_codigo_desc_cirugia(row.get("codigo"))
        cur_pid = str(row.get("descripcion_cirugia_plantilla_id") or "").strip()
        if cod in codigos_norm:
            if cur_pid != str(plantilla_id):
                ids_vincular.append(rid)
        elif cur_pid == str(plantilla_id):
            ids_desvincular.append(rid)

    if ids_desvincular:
        supabase.table("nomenclador_practicas").update({"descripcion_cirugia_plantilla_id": None}).in_("id", ids_desvincular).execute()
    if ids_vincular:
        supabase.table("nomenclador_practicas").update({"descripcion_cirugia_plantilla_id": plantilla_id}).in_("id", ids_vincular).execute()

    return {
        "actualizados": len(ids_vincular),
        "desvinculados": len(ids_desvincular),
        "codigos": sorted(codigos_norm),
    }


def resolver_descripcion_cirugia_por_practica(
    practica_codigo: Optional[str] = None,
    practica_nombre: Optional[str] = None,
) -> Dict[str, Any]:
    vacio = {"encontrada": False, "contenido": None, "plantilla_id": None, "plantilla_nombre": None}
    if not supabase:
        return vacio
    cod_norm = _normalizar_codigo_desc_cirugia(practica_codigo)
    nom_norm = _normalizar_texto_desc_cirugia(practica_nombre)
    if not cod_norm and not nom_norm:
        return vacio
    try:
        resp = (
            supabase.table("nomenclador_practicas")
            .select("id, codigo, nombre, descripcion_cirugia_plantilla_id, plantillas_descripcion_cirugia(id, nombre, contenido)")
            .eq("activo", True)
            .not_.is_("descripcion_cirugia_plantilla_id", "null")
            .execute()
        )
        rows = resp.data or []
        if cod_norm:
            for row in rows:
                if _normalizar_codigo_desc_cirugia(row.get("codigo")) == cod_norm:
                    pl = row.get("plantillas_descripcion_cirugia")
                    if isinstance(pl, list):
                        pl = pl[0] if pl else None
                    if isinstance(pl, dict) and pl.get("contenido"):
                        return {
                            "encontrada": True,
                            "contenido": pl["contenido"],
                            "plantilla_id": pl.get("id"),
                            "plantilla_nombre": pl.get("nombre"),
                        }
        if nom_norm:
            for row in rows:
                if _normalizar_texto_desc_cirugia(row.get("nombre")) == nom_norm:
                    pl = row.get("plantillas_descripcion_cirugia")
                    if isinstance(pl, list):
                        pl = pl[0] if pl else None
                    if isinstance(pl, dict) and pl.get("contenido"):
                        return {
                            "encontrada": True,
                            "contenido": pl["contenido"],
                            "plantilla_id": pl.get("id"),
                            "plantilla_nombre": pl.get("nombre"),
                        }
        return vacio
    except Exception as e:
        logger.warning(f"Aviso resolviendo descripción quirúrgica para ({practica_codigo}, {practica_nombre}): {e}")
        return vacio


def listar_catalogo_completo_crm(
    filtro_moneda: Optional[str] = None,
    filtro_origen: Optional[str] = None,
    q: Optional[str] = None
) -> List[Dict[str, Any]]:
    """
    Lista todas las prácticas configuradas en el CRM con su arancel vigente, moneda, origen y estado de módulos (preparación / consentimiento).
    """
    if not supabase:
        return []
        
    try:
        cols_base = "id, codigo, nombre, categoria_id, categoria, descripcion, activo, created_at, requiere_lente, lios_habilitados, habilitar_arancel, habilitar_preparacion, preparacion_plantilla_id, preparacion_custom_texto, habilitar_consentimiento, consentimiento_plantilla_id, consentimiento_custom_texto, habilitar_indicaciones, plantilla_indicacion_id, geclisa_pim_id_default, indicaciones_reglas_cirujano, descripcion_cirugia_plantilla_id"
        joins_sel = "nomencladores(id, nombre, codigo, moneda_default), plantillas_preparaciones(id, titulo), plantillas_consentimientos(id, titulo), plantillas_descripcion_cirugia(id, nombre)"
        try:
            query = supabase.table("nomenclador_practicas")\
                .select(f"{cols_base}, familias_lio_ids, condicion_toricidad, {joins_sel}")\
                .eq("activo", True)
            term = (q or "").strip().upper()
            if term:
                query = query.or_(f"codigo.ilike.%{term}%,nombre.ilike.%{term}%,categoria.ilike.%{term}%")
            p_resp = query.order("nombre").execute()
        except Exception:
            query = supabase.table("nomenclador_practicas")\
                .select(f"{cols_base}, {joins_sel}")\
                .eq("activo", True)
            term = (q or "").strip().upper()
            if term:
                query = query.or_(f"codigo.ilike.%{term}%,nombre.ilike.%{term}%,categoria.ilike.%{term}%")
            p_resp = query.order("nombre").execute()

        practicas = p_resp.data or []
        if not practicas:
            return []
            
        p_ids = [p["id"] for p in practicas]
        
        # Obtener todos los aranceles ordenados por vigencia
        ar_resp = supabase.table("nomenclador_aranceles")\
            .select("*")\
            .in_("practica_id", p_ids)\
            .order("vigencia_desde", desc=True)\
            .execute()
            
        ar_data = ar_resp.data or []
        ar_map = {}
        ar_counts = {}
        for ar in ar_data:
            pid = ar["practica_id"]
            ar_counts[pid] = ar_counts.get(pid, 0) + 1
            if pid not in ar_map:
                ar_map[pid] = ar

        fam_map = _cargar_mapa_modelos_lio_activos()
        cats_map = _cargar_mapa_categorias_nomenclador()
                
        resultados = []
        for p in practicas:
            cat_info = cats_map.get(str(p.get("categoria_id") or "")) or {}
            desc = p.get("descripcion") or ""
            origen = "MANUAL" if "[ORIGEN:MANUAL]" in desc else "GECLISA"
            
            ar = ar_map.get(p["id"])
            nom_info = p.get("nomencladores") or {}
            
            precio = float(ar.get("precio", 0.0)) if ar else 0.0
            moneda = ar.get("moneda") if ar else nom_info.get("moneda_default", "ARS")
            
            # Filtro por moneda
            if filtro_moneda and filtro_moneda.upper() != "TODAS" and moneda != filtro_moneda.upper():
                continue
                
            # Filtro por origen
            if filtro_origen and filtro_origen.upper() != "TODOS" and origen != filtro_origen.upper():
                continue

            prep_master = p.get("plantillas_preparaciones") or {}
            cons_master = p.get("plantillas_consentimientos") or {}
            familias_ids, cond_tor = _extraer_vinculo_lio_practica(p)
            familias_nombres = [
                _nombre_canonico_familia_lio(fam_map.get(fid))
                for fid in familias_ids
                if fam_map.get(fid)
            ]
            cat_info = cats_map.get(str(p.get("categoria_id") or "")) or {}
                
            resultados.append({
                "id": p["id"],
                "codigo": p["codigo"],
                "nombre": p["nombre"],
                "categoria_id": p.get("categoria_id"),
                "categoria": cat_info.get("nombre") or p.get("categoria", "General"),
                "es_lio_comercial": bool(cat_info.get("es_lio_comercial", False)),
                "permite_requiere_lente": bool(cat_info.get("permite_requiere_lente", False)),
                "es_insumo": bool(cat_info.get("es_insumo", False)),
                "descripcion": desc.replace("[ORIGEN:MANUAL]", "").replace("[ORIGEN:GECLISA]", "").strip(),
                "origen": origen,
                "requiere_lente": bool(p.get("requiere_lente", False)),
                "lios_habilitados": p.get("lios_habilitados"),
                "familias_lio_ids": familias_ids,
                "familias_lio_nombres": familias_nombres,
                "condicion_toricidad": cond_tor,
                "habilitar_arancel": p.get("habilitar_arancel", True),
                "habilitar_preparacion": p.get("habilitar_preparacion", False),
                "preparacion_plantilla_id": p.get("preparacion_plantilla_id"),
                "preparacion_plantilla_titulo": prep_master.get("titulo") if isinstance(prep_master, dict) else None,
                "preparacion_custom_texto": p.get("preparacion_custom_texto"),
                "habilitar_consentimiento": p.get("habilitar_consentimiento", False),
                "consentimiento_plantilla_id": p.get("consentimiento_plantilla_id"),
                "consentimiento_plantilla_titulo": cons_master.get("titulo") if isinstance(cons_master, dict) else None,
                "consentimiento_custom_texto": p.get("consentimiento_custom_texto"),
                "habilitar_indicaciones": bool(p.get("habilitar_indicaciones", False)),
                "plantilla_indicacion_id": p.get("plantilla_indicacion_id"),
                "geclisa_pim_id_default": p.get("geclisa_pim_id_default"),
                "indicaciones_reglas_cirujano": p.get("indicaciones_reglas_cirujano"),
                "precio": precio,
                "moneda": moneda,
                "vigencia_desde": ar.get("vigencia_desde") if ar else None,
                "vigencia_hasta": ar.get("vigencia_hasta") if ar else None,
                "arancel_id": ar.get("id") if ar else None,
                "total_aranceles": ar_counts.get(p["id"], 0),
                "activo": p.get("activo", True),
                "created_at": p.get("created_at")
            })
            
        return resultados
    except Exception as e:
        logger.error(f"Error al listar catálogo completo del CRM: {e}")
        return []
def buscar_practicas_presupuesto(
    query: Optional[str] = None,
    q: Optional[str] = None,
    fecha_consulta: Optional[str] = None,
    filtro_moneda: Optional[str] = None,
    limite: int = 50,
    limit: Optional[int] = None,
    **kwargs
) -> List[Dict[str, Any]]:
    """
    Busca prácticas activas en el nomenclador del CRM y resuelve el arancel y moneda vigentes
    para la fecha de consulta especificada. Retorna el formato estandarizado requerido por:
    - Expedientes de Pacientes / Asesoría Quirúrgica (CasoFormularioActivo)
    - ModalCrearPresupuestoPaciente
    - BudgetGenerator
    """
    if not supabase:
        return []
        
    from datetime import date
    fecha_ref = fecha_consulta or date.today().isoformat()
    term = (query or q or "").strip()
    max_limit = limit or limite or 50
    
    try:
        query_builder = supabase.table("nomenclador_practicas")\
            .select("id, codigo, nombre, categoria_id, categoria, descripcion, requiere_lente, lios_habilitados, habilitar_arancel, habilitar_preparacion, habilitar_consentimiento, nomenclador_id, nomencladores(id, nombre, codigo, moneda_default)")\
            .eq("activo", True)
            
        if term:
            query_builder = query_builder.or_(f"codigo.ilike.%{term}%,nombre.ilike.%{term}%,categoria.ilike.%{term}%")
            
        p_resp = query_builder.order("codigo").limit(max_limit).execute()
        practicas = p_resp.data or []
        if not practicas:
            return []
            
        practica_ids = [p["id"] for p in practicas]
        
        # 1. Obtener aranceles configurados
        ar_resp = supabase.table("nomenclador_aranceles")\
            .select("*")\
            .in_("practica_id", practica_ids)\
            .order("vigencia_desde", desc=True)\
            .execute()
            
        ar_data = ar_resp.data or []
        arancel_map = {}
        
        # Primer pase: buscar coincidencia estrictamente vigente en fecha_ref
        for ar in ar_data:
            pid = ar["practica_id"]
            if pid in arancel_map:
                continue
            v_desde = ar.get("vigencia_desde") or ""
            v_hasta = ar.get("vigencia_hasta")
            if v_desde <= fecha_ref and (not v_hasta or v_hasta >= fecha_ref):
                arancel_map[pid] = ar
                
        # Segundo pase: si no hay vigente estricto, tomar el arancel configurado más reciente
        for ar in ar_data:
            pid = ar["practica_id"]
            if pid not in arancel_map:
                arancel_map[pid] = ar
                
        # 2. Fallback opcional a servicios_precios para compatibilidad histórica
        codigos = [p["codigo"] for p in practicas if p.get("codigo")]
        srv_map = {}
        if codigos:
            try:
                srv_resp = supabase.table("servicios_precios")\
                    .select("codigo, precio, moneda")\
                    .in_("codigo", codigos)\
                    .execute()
                for s in (srv_resp.data or []):
                    if s.get("codigo"):
                        srv_map[s["codigo"]] = s
            except Exception:
                pass
                
        cats_map = _cargar_mapa_categorias_nomenclador()
        resultados = []
        for p in practicas:
            cat_info = cats_map.get(str(p.get("categoria_id") or "")) or {}
            nom_info = p.get("nomencladores") or {}
            moneda_default = nom_info.get("moneda_default") or "ARS"
            ar = arancel_map.get(p["id"])
            srv = srv_map.get(p["codigo"])
            
            hab_arancel = p.get("habilitar_arancel", True)
            
            if ar and hab_arancel and float(ar.get("precio", 0) or 0) > 0:
                precio = float(ar["precio"])
                moneda = ar.get("moneda") or moneda_default
            elif srv and float(srv.get("precio", 0) or 0) > 0:
                precio = float(srv["precio"])
                moneda = srv.get("moneda") or moneda_default
            else:
                precio = float(ar.get("precio", 0.0) or 0.0) if ar else 0.0
                moneda = ar.get("moneda", moneda_default) if ar else (srv.get("moneda", moneda_default) if srv else moneda_default)
            
            # Filtro opcional por moneda
            if filtro_moneda and filtro_moneda.upper() != "TODAS" and moneda.upper() != filtro_moneda.upper():
                continue

            resultados.append({
                "id": p["id"],
                "codigo": p["codigo"],
                "nombre": p["nombre"],
                "categoria_id": p.get("categoria_id"),
                "categoria": cat_info.get("nombre") or p.get("categoria") or "General",
                "es_lio_comercial": bool(cat_info.get("es_lio_comercial", False)),
                "permite_requiere_lente": bool(cat_info.get("permite_requiere_lente", False)),
                "es_insumo": bool(cat_info.get("es_insumo", False)),
                "nomenclador_id": p.get("nomenclador_id") or nom_info.get("id") or "crm",
                "nomenclador_nombre": nom_info.get("nombre") or "Nomenclador CRM",
                "nomenclador_codigo": nom_info.get("codigo") or "CRM",
                "requiere_lente": bool(p.get("requiere_lente", False)),
                "lios_habilitados": p.get("lios_habilitados"),
                "habilitar_arancel": hab_arancel,
                "habilitar_preparacion": p.get("habilitar_preparacion", False),
                "habilitar_consentimiento": p.get("habilitar_consentimiento", False),
                "precio": precio,
                "moneda": moneda,
                "vigencia_desde": ar.get("vigencia_desde") if ar else None,
                "vigencia_hasta": ar.get("vigencia_hasta") if ar else None,
                "tiene_precio": precio > 0 and hab_arancel
            })
            
        return resultados
    except Exception as e:
        logger.error(f"Error en buscar_practicas_presupuesto: {e}")
        return []

def eliminar_practica_crm(practica_id: str) -> bool:
    """
    Desactiva o elimina una práctica y sus aranceles del catálogo del CRM.
    """
    if not supabase:
        return False
    try:
        p_resp = supabase.table("nomenclador_practicas").select("id, codigo, categoria_id").eq("id", practica_id).limit(1).execute()
        if p_resp.data:
            p_row = p_resp.data[0]
            cats_map = _cargar_mapa_categorias_nomenclador()
            cat = cats_map.get(str(p_row.get("categoria_id") or "")) or {}
            if cat.get("es_lio_comercial"):
                _verificar_lio_comercial_en_uso_409(p_row.get("codigo") or "")
        supabase.table("nomenclador_aranceles").delete().eq("practica_id", practica_id).execute()
        supabase.table("nomenclador_practicas").delete().eq("id", practica_id).execute()
        return True
    except Exception as e:
        logger.error(f"Error al eliminar práctica del CRM ({practica_id}): {e}")
        raise

# ====================================================================
# CRUD: PRÁCTICAS RELACIONADAS Y DEPENDENCIAS CLÍNICAS (ANESTESIA/SALA)
# ====================================================================

def get_practicas_relacionadas(
    practica_id: str,
    fecha_consulta: Optional[str] = None
) -> List[Dict[str, Any]]:
    """
    Obtiene las prácticas vinculadas/relacionadas a una práctica quirúrgica origen,
    resolviendo simultáneamente el arancel vigente a la fecha para cada una.
    """
    if not supabase or not practica_id:
        return []
        
    from datetime import date
    fecha_ref = fecha_consulta or date.today().isoformat()
    
    try:
        orig_id = str(practica_id).strip()
        if not is_valid_uuid(orig_id):
            p_find = supabase.table("nomenclador_practicas").select("id").eq("codigo", orig_id.upper()).limit(1).execute()
            if p_find.data:
                orig_id = p_find.data[0]["id"]
            else:
                return []

        rel_resp = supabase.table("nomenclador_practicas_relacionadas")\
            .select("*, practica_relacionada:nomenclador_practicas!practica_relacionada_id(id, codigo, nombre, categoria, activo, nomencladores(id, nombre, codigo, moneda_default))")\
            .eq("practica_origen_id", orig_id)\
            .order("orden")\
            .execute()
            
        relaciones = rel_resp.data or []
        if not relaciones:
            return []
            
        rel_p_ids = [r["practica_relacionada_id"] for r in relaciones if r.get("practica_relacionada")]
        if not rel_p_ids:
            return []
            
        ar_resp = supabase.table("nomenclador_aranceles")\
            .select("*")\
            .in_("practica_id", rel_p_ids)\
            .lte("vigencia_desde", fecha_ref)\
            .order("vigencia_desde", desc=True)\
            .execute()
            
        ar_data = ar_resp.data or []
        ar_vigente_map = {}
        for ar in ar_data:
            pid = ar["practica_id"]
            if pid not in ar_vigente_map:
                v_hasta = ar.get("vigencia_hasta")
                if not v_hasta or v_hasta >= fecha_ref:
                    ar_vigente_map[pid] = ar
                    
        resultados = []
        for r in relaciones:
            p = r.get("practica_relacionada")
            if not p:
                continue
                
            nom_info = p.get("nomencladores") or {}
            ar = ar_vigente_map.get(p["id"])
            
            precio = float(ar.get("precio", 0.0)) if ar else 0.0
            moneda = ar.get("moneda") if ar else (nom_info.get("moneda_default") or "ARS")
            
            resultados.append({
                "id": p["id"],
                "relacion_id": r["id"],
                "practica_origen_id": r["practica_origen_id"],
                "codigo": p["codigo"],
                "nombre": p["nombre"],
                "categoria": p.get("categoria") or "General",
                "tipo_relacion": r.get("tipo_relacion") or "anestesia",
                "es_obligatoria": bool(r.get("es_obligatoria", True)),
                "cantidad_default": int(r.get("cantidad_default", 1)),
                "orden": int(r.get("orden", 0)),
                "notas": r.get("notas") or "",
                "precio": precio,
                "moneda": moneda,
                "vigencia_desde": ar.get("vigencia_desde") if ar else None,
                "tiene_precio": precio > 0
            })
            
        return resultados
    except Exception as e:
        logger.error(f"Error al obtener prácticas relacionadas para {practica_id}: {e}")
        return []


def get_indicaciones_de_practica(practica_id: str) -> List[Dict[str, Any]]:
    """
    Retorna la lista ordenada de indicaciones y reglas asignadas a una práctica,
    incluyendo plantillas institucionales y personalizadas por cirujano y fase.
    """
    if not supabase or not practica_id:
        return []
    try:
        res = (
            supabase.table("nomenclador_practicas_indicaciones")
            .select("id, practica_id, plantilla_indicacion_id, orden, es_obligatoria, activo, created_at, prestador_id, tipo_fase, plantillas_indicaciones_crm(*), prestadores(id, nombre_apellido, rol, geclisa_pre_id, matricula)")
            .eq("practica_id", practica_id)
            .order("orden")
            .execute()
        )
        return res.data or []
    except Exception as e:
        logger.error(f"Error consultando indicaciones de práctica {practica_id}: {e}")
        return []


def guardar_indicaciones_de_practica(practica_id: str, asignaciones: List[Dict[str, Any]]) -> bool:
    """
    Reemplaza o sincroniza en bloque las indicaciones vinculadas (institucionales y por cirujano/fase)
    para una práctica quirúrgica.
    """
    if not supabase or not practica_id:
        return False
    try:
        supabase.table("nomenclador_practicas_indicaciones").delete().eq("practica_id", practica_id).execute()
        if not asignaciones:
            return True
        filas = []
        for idx, a in enumerate(asignaciones):
            pid = a.get("plantilla_indicacion_id") or a.get("id")
            if not pid:
                continue
            
            p_id = a.get("prestador_id")
            if p_id and isinstance(p_id, dict):
                p_id = p_id.get("id")
            if not p_id or str(p_id).strip().lower() in ["", "null", "none", "institucional", "todos"]:
                p_id = None

            tipo_fase = a.get("tipo_fase") or "postquirurgico"
            if isinstance(tipo_fase, str):
                tipo_fase = tipo_fase.strip().lower()

            filas.append({
                "practica_id": practica_id,
                "plantilla_indicacion_id": str(pid),
                "prestador_id": p_id,
                "tipo_fase": tipo_fase,
                "orden": a.get("orden", idx + 1),
                "es_obligatoria": bool(a.get("es_obligatoria", True)),
                "activo": bool(a.get("activo", True))
            })
        if filas:
            supabase.table("nomenclador_practicas_indicaciones").insert(filas).execute()
        return True
    except Exception as e:
        logger.error(f"Error guardando indicaciones para práctica {practica_id}: {e}")
        return False


def guardar_practicas_relacionadas(
    practica_origen_id: str,
    relaciones: List[Dict[str, Any]]
) -> bool:
    """
    Reemplaza o sincroniza la lista de prácticas relacionadas para una práctica quirúrgica.
    """
    if not supabase or not practica_origen_id:
        return False
        
    try:
        supabase.table("nomenclador_practicas_relacionadas")\
            .delete()\
            .eq("practica_origen_id", practica_origen_id)\
            .execute()
            
        if not relaciones:
            return True
            
        filas = []
        for idx, r in enumerate(relaciones):
            rel_id = r.get("practica_relacionada_id") or r.get("id")
            if not rel_id:
                continue
            filas.append({
                "practica_origen_id": practica_origen_id,
                "practica_relacionada_id": rel_id,
                "tipo_relacion": r.get("tipo_relacion") or "anestesia",
                "es_obligatoria": bool(r.get("es_obligatoria", True)),
                "cantidad_default": int(r.get("cantidad_default") or 1),
                "orden": idx,
                "notas": str(r.get("notas") or "")[:255]
            })
            
        if filas:
            supabase.table("nomenclador_practicas_relacionadas").insert(filas).execute()
            
        return True
    except Exception as e:
        logger.error(f"Error al guardar prácticas relacionadas para {practica_origen_id}: {e}")
        raise


def eliminar_relacion_practica(relacion_id: str) -> bool:
    """
    Elimina un vínculo de relación entre dos prácticas.
    """
    if not supabase or not relacion_id:
        return False
    try:
        supabase.table("nomenclador_practicas_relacionadas")\
            .delete()\
            .eq("id", relacion_id)\
            .execute()
        return True
    except Exception as e:
        logger.error(f"Error al eliminar relación de práctica {relacion_id}: {e}")
        raise

# ====================================================================
# CRUD: PLANTILLAS MAESTRAS DE PREPARACIONES PREQUIRÚRGICAS
# ====================================================================

def get_plantillas_preparaciones(activo_only: bool = True) -> List[Dict[str, Any]]:
    if not supabase:
        return []
    try:
        q = supabase.table("plantillas_preparaciones").select("*")
        if activo_only:
            q = q.eq("activo", True)
        resp = q.order("titulo").execute()
        return resp.data or []
    except Exception as e:
        logger.error(f"Error al obtener plantillas de preparaciones: {e}")
        return []

def get_plantilla_preparacion_by_id(plantilla_id: str) -> Optional[Dict[str, Any]]:
    if not supabase:
        return None
    try:
        resp = supabase.table("plantillas_preparaciones").select("*").eq("id", plantilla_id).limit(1).execute()
        return resp.data[0] if resp.data else None
    except Exception as e:
        logger.error(f"Error al obtener plantilla de preparación {plantilla_id}: {e}")
        return None

def create_plantilla_preparacion(payload: Dict[str, Any]) -> Dict[str, Any]:
    if not supabase:
        raise RuntimeError("No hay conexión a Supabase.")
    try:
        data = {
            "titulo": payload.get("titulo"),
            "categoria": payload.get("categoria", "Oftalmología"),
            "texto_indicaciones": payload.get("texto_indicaciones", ""),
            "ayuno_horas": int(payload.get("ayuno_horas", 8)),
            "dias_previos_aviso": int(payload.get("dias_previos_aviso", 2)),
            "observaciones": payload.get("observaciones"),
            "activo": payload.get("activo", True)
        }
        resp = supabase.table("plantillas_preparaciones").insert(data).execute()
        if not resp.data:
            raise Exception("No se pudo crear la plantilla de preparación.")
        return resp.data[0]
    except Exception as e:
        logger.error(f"Error al crear plantilla de preparación: {e}")
        raise

def update_plantilla_preparacion(plantilla_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    if not supabase:
        raise RuntimeError("No hay conexión a Supabase.")
    try:
        data = {k: v for k, v in payload.items() if k in [
            "titulo", "categoria", "texto_indicaciones", "ayuno_horas", "dias_previos_aviso", "observaciones", "activo"
        ]}
        data["updated_at"] = "now()"
        resp = supabase.table("plantillas_preparaciones").update(data).eq("id", plantilla_id).execute()
        if not resp.data:
            raise Exception("No se pudo actualizar la plantilla de preparación.")
        return resp.data[0]
    except Exception as e:
        logger.error(f"Error al actualizar plantilla de preparación {plantilla_id}: {e}")
        raise

def delete_plantilla_preparacion(plantilla_id: str) -> bool:
    if not supabase:
        return False
    try:
        # Desvincular en prácticas primero
        supabase.table("nomenclador_practicas").update({"preparacion_plantilla_id": None}).eq("preparacion_plantilla_id", plantilla_id).execute()
        supabase.table("plantillas_preparaciones").delete().eq("id", plantilla_id).execute()
        return True
    except Exception as e:
        logger.error(f"Error al eliminar plantilla de preparación {plantilla_id}: {e}")
        raise

# ====================================================================
# CRUD: PLANTILLAS MAESTRAS DE CONSENTIMIENTOS INFORMADOS
# ====================================================================

def get_plantillas_consentimientos(activo_only: bool = True) -> List[Dict[str, Any]]:
    if not supabase:
        return []
    try:
        q = supabase.table("plantillas_consentimientos").select("*")
        if activo_only:
            q = q.eq("activo", True)
        resp = q.order("titulo").execute()
        return resp.data or []
    except Exception as e:
        logger.error(f"Error al obtener plantillas de consentimientos: {e}")
        return []

def get_plantilla_consentimiento_by_id(plantilla_id: str) -> Optional[Dict[str, Any]]:
    if not supabase:
        return None
    try:
        resp = supabase.table("plantillas_consentimientos").select("*").eq("id", plantilla_id).limit(1).execute()
        return resp.data[0] if resp.data else None
    except Exception as e:
        logger.error(f"Error al obtener plantilla de consentimiento {plantilla_id}: {e}")
        return None

def create_plantilla_consentimiento(payload: Dict[str, Any]) -> Dict[str, Any]:
    if not supabase:
        raise RuntimeError("No hay conexión a Supabase.")
    try:
        data = {
            "titulo": payload.get("titulo"),
            "especialidad": payload.get("especialidad", "Oftalmología"),
            "cuerpo_legal": payload.get("cuerpo_legal", ""),
            "version": payload.get("version", "1.0"),
            "activo": payload.get("activo", True)
        }
        resp = supabase.table("plantillas_consentimientos").insert(data).execute()
        if not resp.data:
            raise Exception("No se pudo crear la plantilla de consentimiento.")
        return resp.data[0]
    except Exception as e:
        logger.error(f"Error al crear plantilla de consentimiento: {e}")
        raise

def update_plantilla_consentimiento(plantilla_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    if not supabase:
        raise RuntimeError("No hay conexión a Supabase.")
    try:
        data = {k: v for k, v in payload.items() if k in [
            "titulo", "especialidad", "cuerpo_legal", "version", "activo"
        ]}
        data["updated_at"] = "now()"
        resp = supabase.table("plantillas_consentimientos").update(data).eq("id", plantilla_id).execute()
        if not resp.data:
            raise Exception("No se pudo actualizar la plantilla de consentimiento.")
        return resp.data[0]
    except Exception as e:
        logger.error(f"Error al actualizar plantilla de consentimiento {plantilla_id}: {e}")
        raise

def delete_plantilla_consentimiento(plantilla_id: str) -> bool:
    if not supabase:
        return False
    try:
        # Desvincular en prácticas primero
        supabase.table("nomenclador_practicas").update({"consentimiento_plantilla_id": None}).eq("consentimiento_plantilla_id", plantilla_id).execute()
        supabase.table("plantillas_consentimientos").delete().eq("id", plantilla_id).execute()
        return True
    except Exception as e:
        logger.error(f"Error al eliminar plantilla de consentimiento {plantilla_id}: {e}")
        raise

# ====================================================================
# CRUD: ARANCELES E HISTORIAL DE VIGENCIAS POR PRÁCTICA (1:N)
# ====================================================================

def get_aranceles_por_practica(practica_id: str) -> List[Dict[str, Any]]:
    if not supabase:
        return []
    try:
        resp = supabase.table("nomenclador_aranceles")\
            .select("*")\
            .eq("practica_id", practica_id)\
            .order("vigencia_desde", desc=True)\
            .execute()
        return resp.data or []
    except Exception as e:
        logger.error(f"Error al obtener aranceles de la práctica {practica_id}: {e}")
        return []

def crear_arancel_practica(practica_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    if not supabase:
        raise RuntimeError("No hay conexión a Supabase.")
    from datetime import date
    try:
        today_str = date.today().isoformat()
        data = {
            "practica_id": practica_id,
            "precio": float(payload.get("precio", 0.0)),
            "moneda": str(payload.get("moneda", "ARS")).upper(),
            "vigencia_desde": payload.get("vigencia_desde") or today_str,
            "vigencia_hasta": payload.get("vigencia_hasta") or None,
            "observaciones": payload.get("observaciones") or "Nueva tarifa",
            "activo": payload.get("activo", True)
        }
        resp = supabase.table("nomenclador_aranceles").insert(data).execute()
        if not resp.data:
            raise Exception("No se pudo registrar el nuevo arancel.")
        return resp.data[0]
    except Exception as e:
        logger.error(f"Error al crear arancel para práctica {practica_id}: {e}")
        raise

def actualizar_arancel(arancel_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    if not supabase:
        raise RuntimeError("No hay conexión a Supabase.")
    try:
        data = {}
        if "precio" in payload:
            data["precio"] = float(payload["precio"])
        if "moneda" in payload:
            data["moneda"] = str(payload["moneda"]).upper()
        if "vigencia_desde" in payload:
            data["vigencia_desde"] = payload["vigencia_desde"]
        if "vigencia_hasta" in payload:
            data["vigencia_hasta"] = payload["vigencia_hasta"] or None
        if "observaciones" in payload:
            data["observaciones"] = payload["observaciones"]
        if "activo" in payload:
            data["activo"] = payload["activo"]
            
        resp = supabase.table("nomenclador_aranceles").update(data).eq("id", arancel_id).execute()
        if not resp.data:
            raise Exception("No se pudo actualizar el arancel.")
        return resp.data[0]
    except Exception as e:
        logger.error(f"Error al actualizar arancel {arancel_id}: {e}")
        raise

def eliminar_arancel(arancel_id: str) -> bool:
    if not supabase:
        return False
    try:
        supabase.table("nomenclador_aranceles").delete().eq("id", arancel_id).execute()
        return True
    except Exception as e:
        logger.error(f"Error al eliminar arancel {arancel_id}: {e}")
        raise

# ====================================================================
# GUARDADO INTEGRAL DE PRÁCTICA CON SUS 3 MÓDULOS MULTIDIMENSIONALES
# ====================================================================

def guardar_practica_crm_integral(payload: Dict[str, Any]) -> Dict[str, Any]:
    """
    Guarda o actualiza una práctica completa, sus flags de módulos,
    asignaciones de plantillas maestras o textos custom, y su historial de aranceles.
    """
    if not supabase:
        raise RuntimeError("No hay conexión a Supabase.")
        
    from datetime import date
    today_str = date.today().isoformat()
    
    try:
        practica_id = payload.get("id") or payload.get("crm_practica_id")
        codigo = str(payload.get("codigo") or payload.get("nomCod") or "").strip().upper()
        nombre = str(payload.get("nombre") or payload.get("practica") or "").strip()
        cat_obj = _resolver_categoria_practica(payload.get("categoria_id"), payload.get("categoria"))
        categoria = cat_obj["nombre"] if cat_obj else str(payload.get("categoria") or "General").strip()
        descripcion = str(payload.get("descripcion") or "").strip()
        origen = str(payload.get("origen") or "GECLISA").upper()
        
        # Flags y Reglas
        requiere_lente = bool(payload.get("requiere_lente", False))
        habilitar_arancel = bool(payload.get("habilitar_arancel", True))
        habilitar_preparacion = bool(payload.get("habilitar_preparacion", False))
        preparacion_plantilla_id = payload.get("preparacion_plantilla_id") or None
        preparacion_custom_texto = payload.get("preparacion_custom_texto") or None
        
        habilitar_consentimiento = bool(payload.get("habilitar_consentimiento", False))
        consentimiento_plantilla_id = payload.get("consentimiento_plantilla_id") or None
        consentimiento_custom_texto = payload.get("consentimiento_custom_texto") or None
        
        # Datos de Arancel
        precio = float(payload.get("precio", 0.0) or 0.0)
        moneda = str(payload.get("moneda") or "ARS").upper()
        vig_desde = payload.get("vigencia_desde") or today_str
        vig_hasta = payload.get("vigencia_hasta") or None
        
        # Resolver Nomenclador ARS/USD
        nom_codigo = "NOM_USD" if moneda == "USD" else "NOM_ARS"
        nom_resp = supabase.table("nomencladores").select("id").eq("codigo", nom_codigo).limit(1).execute()
        if nom_resp.data:
            nomenclador_id = nom_resp.data[0]["id"]
        else:
            nom_any = supabase.table("nomencladores").select("id").limit(1).execute()
            nomenclador_id = nom_any.data[0]["id"] if nom_any.data else None
            
        modalidad_lat = payload.get("modalidad_lateralidad_defecto") or "unilateral"
        ojo_def = payload.get("ojo_defecto") or ("AO" if "bilateral" in modalidad_lat else "OD")
        duracion_est = int(payload.get("duracion_estimada_minutos") or 20)
        
        # Limpiar tags previos en descripcion si existen
        clean_desc = descripcion or ""
        import re
        clean_desc = re.sub(r'\[ORIGEN:.*?\]', '', clean_desc)
        clean_desc = re.sub(r'\[MODALIDAD:.*?\]', '', clean_desc)
        clean_desc = re.sub(r'\[OJO_DEFECTO:.*?\]', '', clean_desc)
        clean_desc = re.sub(r'\[DURACION:.*?\]', '', clean_desc)
        
        full_desc = f"[ORIGEN:{origen}][MODALIDAD:{modalidad_lat}][OJO_DEFECTO:{ojo_def}][DURACION:{duracion_est}] {clean_desc.strip()}".strip()
        
        p_data = {
            "nomenclador_id": nomenclador_id,
            "codigo": codigo,
            "nombre": nombre,
            "categoria": categoria,
            "descripcion": full_desc,
            "requiere_lente": requiere_lente,
            "habilitar_arancel": habilitar_arancel,
            "habilitar_preparacion": habilitar_preparacion,
            "preparacion_plantilla_id": preparacion_plantilla_id,
            "preparacion_custom_texto": preparacion_custom_texto,
            "habilitar_consentimiento": habilitar_consentimiento,
            "consentimiento_plantilla_id": consentimiento_plantilla_id,
            "consentimiento_custom_texto": consentimiento_custom_texto,
            "activo": True
        }
        if cat_obj:
            p_data["categoria_id"] = cat_obj["id"]

        if "lios_habilitados" in payload:
            p_data["lios_habilitados"] = payload.get("lios_habilitados")

        if "habilitar_indicaciones" in payload:
            p_data["habilitar_indicaciones"] = bool(payload.get("habilitar_indicaciones", False))
        if "plantilla_indicacion_id" in payload:
            p_data["plantilla_indicacion_id"] = payload.get("plantilla_indicacion_id") or None
        if "geclisa_pim_id_default" in payload:
            p_data["geclisa_pim_id_default"] = payload.get("geclisa_pim_id_default") or None

        tiene_desc_cirugia_payload = "descripcion_cirugia_plantilla_id" in payload
        if tiene_desc_cirugia_payload:
            p_data["descripcion_cirugia_plantilla_id"] = payload.get("descripcion_cirugia_plantilla_id") or None
        elif not practica_id and codigo:
            try:
                sib_resp = (
                    supabase.table("nomenclador_practicas")
                    .select("descripcion_cirugia_plantilla_id")
                    .eq("codigo", codigo)
                    .eq("activo", True)
                    .not_.is_("descripcion_cirugia_plantilla_id", "null")
                    .limit(1)
                    .execute()
                )
                if sib_resp.data:
                    p_data["descripcion_cirugia_plantilla_id"] = sib_resp.data[0].get("descripcion_cirugia_plantilla_id")
            except Exception as e_sib:
                logger.warning(f"Aviso heredando descripcion_cirugia_plantilla_id para código {codigo}: {e_sib}")

        reglas_cir = payload.get("indicaciones_reglas_cirujano")
        reglas_cir_dict = dict(reglas_cir) if isinstance(reglas_cir, dict) else {}

        tiene_vinculo_lio = ("familias_lio_ids" in payload) or ("condicion_toricidad" in payload)
        fams_clean: List[str] = []
        cond_clean: Optional[str] = None
        if tiene_vinculo_lio:
            raw_fams = payload.get("familias_lio_ids") or []
            if isinstance(raw_fams, list):
                vistos_f = set()
                for fid in raw_fams:
                    s = str(fid or "").strip()
                    if s and s not in vistos_f:
                        vistos_f.add(s)
                        fams_clean.append(s)
            cond_clean = _normalizar_condicion_toricidad(
                payload.get("condicion_toricidad"),
                codigo=codigo,
                nombre=nombre,
            )
            p_data["familias_lio_ids"] = fams_clean
            p_data["condicion_toricidad"] = cond_clean
            reglas_cir_dict["_lio_vinculo"] = {
                "familias_lio_ids": fams_clean,
                "condicion_toricidad": cond_clean,
            }

        # Validaciones simétricas por rol de categoría
        if practica_id:
            prev_p = supabase.table("nomenclador_practicas").select("codigo, categoria_id, lios_habilitados, familias_lio_ids").eq("id", practica_id).limit(1).execute()
            if prev_p.data:
                prev_row = prev_p.data[0]
                cats_map_prev = _cargar_mapa_categorias_nomenclador()
                prev_cat = cats_map_prev.get(str(prev_row.get("categoria_id") or "")) or {}
                if prev_cat.get("es_lio_comercial") and cat_obj and not cat_obj.get("es_lio_comercial"):
                    _verificar_lio_comercial_en_uso_409(prev_row.get("codigo") or codigo)
                if "lios_habilitados" not in p_data and prev_row.get("lios_habilitados") is not None:
                    p_data["lios_habilitados"] = prev_row.get("lios_habilitados")
                if not tiene_vinculo_lio and prev_row.get("familias_lio_ids") is not None:
                    fams_clean = [str(x).strip() for x in (prev_row.get("familias_lio_ids") or []) if str(x or "").strip()]

        if cat_obj and cat_obj.get("es_lio_comercial"):
            p_data["requiere_lente"] = False
            p_data["lios_habilitados"] = []
            fams_validadas = _validar_familias_lio_ids_activas(fams_clean)
            p_data["familias_lio_ids"] = fams_validadas
            if cond_clean is None:
                cond_clean = _normalizar_condicion_toricidad(payload.get("condicion_toricidad"), codigo=codigo, nombre=nombre)
                p_data["condicion_toricidad"] = cond_clean
            if cond_clean not in ("esferico", "torico", "ambos"):
                raise ValueError("condicion_toricidad debe ser 'esferico', 'torico' o 'ambos'.")
        elif p_data["requiere_lente"]:
            if cat_obj and not cat_obj.get("permite_requiere_lente"):
                raise ValueError(f"La categoría '{categoria}' no permite activar requiere_lente.")
            lios_validados = _validar_codigos_lios_habilitados(p_data.get("lios_habilitados") or [])
            p_data["lios_habilitados"] = lios_validados

        if "indicaciones_reglas_cirujano" in payload or tiene_vinculo_lio:
            p_data["indicaciones_reglas_cirujano"] = reglas_cir_dict

        def _ejecutar_persistencia_practica(payload_dict: Dict[str, Any]):
            if practica_id:
                return supabase.table("nomenclador_practicas").update(payload_dict).eq("id", practica_id).execute()
            return supabase.table("nomenclador_practicas").upsert(
                payload_dict,
                on_conflict="nomenclador_id,codigo"
            ).execute()

        try:
            p_resp = _ejecutar_persistencia_practica(p_data)
        except Exception as e_col:
            err_msg = str(e_col).lower()
            if tiene_vinculo_lio and ("familias_lio_ids" in err_msg or "condicion_toricidad" in err_msg or "42703" in err_msg or "pgrst204" in err_msg):
                logger.warning(f"Columnas familias_lio_ids/condicion_toricidad aún no existen en BD; guardando respaldo en indicaciones_reglas_cirujano: {e_col}")
                p_data_fb = dict(p_data)
                p_data_fb.pop("familias_lio_ids", None)
                p_data_fb.pop("condicion_toricidad", None)
                p_resp = _ejecutar_persistencia_practica(p_data_fb)
            else:
                raise e_col
            
        if not p_resp.data:
            raise Exception("No se pudo persistir la práctica en Supabase.")
            
        practica_guardada = p_resp.data[0]
        practica_final_id = practica_guardada["id"]

        if tiene_desc_cirugia_payload and codigo:
            try:
                supabase.table("nomenclador_practicas").update({
                    "descripcion_cirugia_plantilla_id": p_data.get("descripcion_cirugia_plantilla_id")
                }).eq("codigo", codigo).execute()
            except Exception as e_prop:
                logger.warning(f"Aviso propagando descripcion_cirugia_plantilla_id para código {codigo}: {e_prop}")
        
        # Registrar o actualizar arancel si está habilitado y se proveyó precio
        arancel_res = None
        if habilitar_arancel:
            ar_id = payload.get("arancel_id")
            if ar_id:
                # Actualizar el arancel vigente
                ar_data = {
                    "precio": precio,
                    "moneda": moneda,
                    "vigencia_desde": vig_desde,
                    "vigencia_hasta": vig_hasta,
                    "observaciones": f"Actualizado vía CRM ({origen})",
                    "activo": True
                }
                ar_resp = supabase.table("nomenclador_aranceles").update(ar_data).eq("id", ar_id).execute()
                arancel_res = ar_resp.data[0] if ar_resp.data else None
            else:
                # Verificar si ya existe un arancel idéntico o crear uno nuevo
                existentes = get_aranceles_por_practica(practica_final_id)
                if not existentes or precio > 0:
                    ar_data = {
                        "practica_id": practica_final_id,
                        "precio": precio,
                        "moneda": moneda,
                        "vigencia_desde": vig_desde,
                        "vigencia_hasta": vig_hasta,
                        "observaciones": f"Configurado vía CRM ({origen})",
                        "activo": True
                    }
                    ar_resp = supabase.table("nomenclador_aranceles").insert(ar_data).execute()
                    arancel_res = ar_resp.data[0] if ar_resp.data else None
                    
        return {
            "success": True,
            "practica": practica_guardada,
            "arancel": arancel_res
        }
    except Exception as e:
        logger.error(f"Error en guardar_practica_crm_integral: {e}")
        raise

def render_consent_template(template_str: str, context: Dict[str, Any]) -> str:
    """
    Reemplaza de forma segura y robusta las variables del CRM dentro del texto del consentimiento.
    """
    if not template_str:
        return ""
    rendered = str(template_str)
    
    paciente_val = str(context.get("paciente") or "Paciente")
    dni_val = str(context.get("dni") or "-")
    cirujano_val = str(context.get("cirujano") or context.get("medico") or "Médico Cirujano")
    practica_val = str(context.get("practica") or context.get("cirugia") or "Cirugía Oftalmológica")
    ojo_desc = str(context.get("ojo_intervenido") or context.get("ojo_desc") or "Ojo Correspondiente")
    quirofano_val = str(context.get("quirofano") or "A confirmar por Quirófano")
    fecha_val = str(context.get("fecha") or context.get("fecha_cirugia") or "")
    hora_val = str(context.get("hora_cirugia") or context.get("hora_inicio") or "")[:5]
    
    replacements = {
        "{paciente}": paciente_val,
        "{dni}": dni_val,
        "{cirujano}": cirujano_val,
        "{medico}": cirujano_val,
        "{practica}": practica_val,
        "{cirugia}": practica_val,
        "{ojo_intervenido}": ojo_desc,
        "{ojo}": ojo_desc,
        "{quirofano}": quirofano_val,
        "{fecha}": fecha_val,
        "{fecha_cirugia}": fecha_val,
        "{hora_cirugia}": hora_val,
        "{hora_inicio}": hora_val,
    }
    
    for tag, val in replacements.items():
        rendered = rendered.replace(tag, val)
        
    return rendered

def get_practica_resumen_operativo(practica_id_or_codigo: str, fecha_consulta: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """
    Obtiene la resolución completa de una práctica para uso en Presupuestos, Turnero, Asesoría y WhatsApp.
    Resuelve el arancel vigente para la fecha dada, y el texto exacto de preparación y consentimiento.
    Búsqueda inteligente por ID, código o nombre.
    """
    if not supabase or not practica_id_or_codigo:
        return None
        
    from datetime import date
    fecha_ref = fecha_consulta or date.today().isoformat()
    val_clean = str(practica_id_or_codigo).strip()
    
    try:
        q = supabase.table("nomenclador_practicas")\
            .select("*, plantillas_preparaciones(*), plantillas_consentimientos(*)")\
            .eq("activo", True)
            
        if is_valid_uuid(val_clean):
            p_resp = q.eq("id", val_clean).limit(1).execute()
        else:
            # 1. Buscar por código exacto
            p_resp = q.eq("codigo", val_clean.upper()).limit(1).execute()
            
            # 2. Si no encuentra por código exacto, buscar por nombre o código con OR
            if not p_resp.data:
                p_resp = supabase.table("nomenclador_practicas")\
                    .select("*, plantillas_preparaciones(*), plantillas_consentimientos(*)")\
                    .eq("activo", True)\
                    .or_(f"codigo.eq.{val_clean},nombre.eq.{val_clean},nombre.ilike.%{val_clean}%")\
                    .limit(1)\
                    .execute()
                    
            # 3. Si aún no encuentra y son varias palabras (ej: "CATARATA CON FACOEMULSIFICACION"), buscar por la primera palabra relevante
            if not p_resp.data and len(val_clean) >= 4:
                first_keyword = val_clean.split()[0].replace(",", "").replace(".", "")
                if len(first_keyword) >= 4:
                    p_resp = supabase.table("nomenclador_practicas")\
                        .select("*, plantillas_preparaciones(*), plantillas_consentimientos(*)")\
                        .eq("activo", True)\
                        .ilike("nombre", f"%{first_keyword}%")\
                        .limit(1)\
                        .execute()
            
        if not p_resp.data:
            return None
            
        practica = p_resp.data[0]
        practica_id = practica["id"]
        
        # Resolver arancel para la fecha
        ar_resp = supabase.table("nomenclador_aranceles")\
            .select("*")\
            .eq("practica_id", practica_id)\
            .lte("vigencia_desde", fecha_ref)\
            .order("vigencia_desde", desc=True)\
            .execute()
            
        ar_vigente = None
        for ar in (ar_resp.data or []):
            v_hasta = ar.get("vigencia_hasta")
            if not v_hasta or v_hasta >= fecha_ref:
                ar_vigente = ar
                break
                
        # Resolver texto de preparación
        texto_preparacion = None
        ayuno_horas = None
        dias_aviso = None
        habilitar_preparacion = bool(practica.get("habilitar_preparacion", False))
        if habilitar_preparacion:
            ayuno_horas = 8
            dias_aviso = 2
            if practica.get("preparacion_custom_texto"):
                texto_preparacion = practica.get("preparacion_custom_texto")
            elif practica.get("plantillas_preparaciones"):
                pl = practica["plantillas_preparaciones"]
                texto_preparacion = pl.get("texto_indicaciones")
                ayuno_horas = pl.get("ayuno_horas", 8)
                dias_aviso = pl.get("dias_previos_aviso", 2)
                
        # Resolver texto de consentimiento
        texto_consentimiento = None
        titulo_consentimiento = "Consentimiento Informado Quirúrgico"
        version_consentimiento = "1.0"
        if practica.get("habilitar_consentimiento"):
            if practica.get("consentimiento_custom_texto"):
                texto_consentimiento = practica.get("consentimiento_custom_texto")
                titulo_consentimiento = f"Consentimiento - {practica.get('nombre', 'Cirugía')}"
            elif practica.get("plantillas_consentimientos"):
                pl = practica["plantillas_consentimientos"]
                texto_consentimiento = pl.get("cuerpo_legal")
                titulo_consentimiento = pl.get("titulo", "Consentimiento Informado")
                version_consentimiento = pl.get("version", "1.0")
                
        # Resolver modalidad de lateralidad y agendamiento por defecto
        desc = practica.get("descripcion") or ""
        modalidad_def = "unilateral"
        ojo_def = "OD"
        duracion_def = 20
        
        if "[MODALIDAD:" in desc:
            try:
                modalidad_def = desc.split("[MODALIDAD:")[1].split("]")[0].strip()
            except Exception:
                pass
        else:
            # Preconfiguración médica inteligente
            nom_low = (practica.get("nombre") or "").lower()
            if "catarata" in nom_low or "faco" in nom_low or "lio" in nom_low or "vitrec" in nom_low or "glaucoma" in nom_low or "trabecu" in nom_low:
                modalidad_def = "bilateral_escalonada"
                ojo_def = "AO"
            elif "lasik" in nom_low or "refractiva" in nom_low or "prk" in nom_low or "inyeccion" in nom_low or "inyecci" in nom_low or "blefaro" in nom_low or "parpado" in nom_low:
                modalidad_def = "bilateral_simultanea"
                ojo_def = "AO"
                
        if "[OJO_DEFECTO:" in desc:
            try:
                ojo_def = desc.split("[OJO_DEFECTO:")[1].split("]")[0].strip()
            except Exception:
                pass
                
        if "[DURACION:" in desc:
            try:
                duracion_def = int(desc.split("[DURACION:")[1].split("]")[0].strip())
            except Exception:
                pass

        familias_ids, cond_tor = _extraer_vinculo_lio_practica(practica)
        cats_map = _cargar_mapa_categorias_nomenclador()
        cat_info = cats_map.get(str(practica.get("categoria_id") or "")) or {}
        req_lente = bool(practica.get("requiere_lente", False))
        lios_hab_raw = practica.get("lios_habilitados") or []
        lios_hab_validos: List[str] = []
        if req_lente and lios_hab_raw:
            try:
                lios_hab_validos = _validar_codigos_lios_habilitados(lios_hab_raw)
            except Exception:
                lios_hab_validos = []

        return {
            "id": practica["id"],
            "codigo": practica["codigo"],
            "nombre": practica["nombre"],
            "categoria_id": practica.get("categoria_id"),
            "categoria": cat_info.get("nombre") or practica.get("categoria"),
            "es_lio_comercial": bool(cat_info.get("es_lio_comercial", False)),
            "permite_requiere_lente": bool(cat_info.get("permite_requiere_lente", False)),
            "es_insumo": bool(cat_info.get("es_insumo", False)),
            "descripcion": practica.get("descripcion"),
            "modalidad_lateralidad_defecto": modalidad_def,
            "ojo_defecto": ojo_def,
            "duracion_estimada_minutos": duracion_def,
            "requiere_lente": req_lente,
            "lios_habilitados": practica.get("lios_habilitados"),
            "configuracion_lio_incompleta": bool(req_lente and len(lios_hab_validos) == 0),
            "familias_lio_ids": familias_ids,
            "condicion_toricidad": cond_tor,
            "habilitar_arancel": practica.get("habilitar_arancel", True),
            "precio": float(ar_vigente.get("precio", 0.0)) if ar_vigente else 0.0,
            "moneda": ar_vigente.get("moneda", "ARS") if ar_vigente else "ARS",
            "vigencia_desde": ar_vigente.get("vigencia_desde") if ar_vigente else None,
            "vigencia_hasta": ar_vigente.get("vigencia_hasta") if ar_vigente else None,
            "habilitar_preparacion": practica.get("habilitar_preparacion", False),
            "texto_preparacion": texto_preparacion,
            "ayuno_horas": ayuno_horas,
            "dias_aviso": dias_aviso,
            "habilitar_consentimiento": practica.get("habilitar_consentimiento", False),
            "texto_consentimiento": texto_consentimiento,
            "titulo_consentimiento": titulo_consentimiento,
            "version_consentimiento": version_consentimiento
        }
    except Exception as e:
        logger.error(f"Error al obtener resumen operativo de la práctica {practica_id_or_codigo}: {e}")
        return None


_LIOS_COMERCIALES_CACHE: Dict[str, Any] = {"ts": 0.0, "data": None, "client_id": None}
_LIOS_COMERCIALES_CACHE_TTL_SEC = 30.0


def _invalidar_cache_lios_comerciales() -> None:
    _LIOS_COMERCIALES_CACHE["ts"] = 0.0
    _LIOS_COMERCIALES_CACHE["data"] = None
    _LIOS_COMERCIALES_CACHE["client_id"] = None


def obtener_lios_comerciales(fecha_consulta: Optional[str] = None, practica_id: Optional[str] = None, solo_habilitados: bool = False) -> List[Dict[str, Any]]:
    """
    Retorna el catálogo de Lentes Intraoculares (LIO) comerciales/genéricos
    con sus aranceles vigentes desde nomenclador_practicas / nomenclador_aranceles.
    Consumido por presupuestos, ajustes y por el expediente en la tarjeta de Lateralidad.
    Si se provee practica_id (UUID, código o nombre), añade el flag habilitado_en_practica según lios_habilitados.
    Si solo_habilitados=True y practica_id está definido, filtra solo los habilitados.
    """
    if not supabase:
        return []

    import time as _time
    usar_cache_global = (fecha_consulta is None and practica_id is None and not solo_habilitados)
    sb_id = id(supabase)
    if usar_cache_global:
        ahora = _time.monotonic()
        cached = _LIOS_COMERCIALES_CACHE.get("data")
        if (
            cached is not None
            and _LIOS_COMERCIALES_CACHE.get("client_id") == sb_id
            and (ahora - float(_LIOS_COMERCIALES_CACHE.get("ts") or 0.0)) < _LIOS_COMERCIALES_CACHE_TTL_SEC
        ):
            return [dict(item) for item in cached]
        
    from datetime import date
    fecha_ref = fecha_consulta or date.today().isoformat()
    
    try:
        pid_clean = str(practica_id or "").strip()
        if solo_habilitados and not pid_clean:
            return []

        # Si se consulta para una práctica específica, leer qué LIOs tiene habilitados
        lios_hab_set: Optional[set] = None
        practica_encontrada = False
        if pid_clean:
            try:
                p_query = supabase.table("nomenclador_practicas").select("id, lios_habilitados").eq("activo", True)
                if is_valid_uuid(pid_clean):
                    p_res = p_query.eq("id", pid_clean).limit(1).execute()
                else:
                    p_res = p_query.eq("codigo", pid_clean.upper()).limit(1).execute()

                if p_res.data:
                    practica_encontrada = True
                    hab_list = p_res.data[0].get("lios_habilitados")
                    if isinstance(hab_list, list):
                        lios_hab_set = set(str(c).upper().strip() for c in hab_list if str(c or "").strip())
                    else:
                        lios_hab_set = set()
            except Exception as p_err:
                logger.warning(f"Error leyendo lios_habilitados de práctica {practica_id}: {p_err}")

        if solo_habilitados and not practica_encontrada:
            return []

        cats_map = _cargar_mapa_categorias_nomenclador()
        cats_lio_ids = [cid for cid, c in cats_map.items() if c.get("es_lio_comercial")]
        if cats_map and not cats_lio_ids:
            return []

        sel_cols = "id, codigo, nombre, categoria_id, categoria, descripcion, activo, requiere_lente, indicaciones_reglas_cirujano"
        q_lios = supabase.table("nomenclador_practicas").select(f"{sel_cols}, familias_lio_ids, condicion_toricidad").eq("activo", True)
        if cats_lio_ids:
            q_lios = q_lios.in_("categoria_id", cats_lio_ids)
        else:
            q_lios = q_lios.or_("categoria.ilike.%lente%,categoria.ilike.%lio%")
        res = q_lios.order("nombre").execute()

        practicas = res.data or []
        if not practicas:
            return []
            
        p_ids = [p["id"] for p in practicas]
        
        ar_resp = supabase.table("nomenclador_aranceles")\
            .select("*")\
            .in_("practica_id", p_ids)\
            .order("vigencia_desde", desc=True)\
            .execute()
            
        ar_data = ar_resp.data or []
        ar_map = {}
        for ar in ar_data:
            pid = ar["practica_id"]
            if pid in ar_map:
                continue
            v_desde = ar.get("vigencia_desde") or ""
            v_hasta = ar.get("vigencia_hasta")
            if v_desde <= fecha_ref and (not v_hasta or v_hasta >= fecha_ref):
                ar_map[pid] = ar
                
        for ar in ar_data:
            pid = ar["practica_id"]
            if pid not in ar_map:
                ar_map[pid] = ar

        fam_map = _cargar_mapa_modelos_lio_activos()

        def _inferir_familias_por_defecto(cod_up: str, nom_low: str) -> List[str]:
            activas = [f for f in fam_map.values() if f.get("activo", True)]
            if not activas:
                activas = list(fam_map.values())
            if cod_up in ("TRIFOCAL", "TRIFOCALT") or ("panoptix" in nom_low or "trifocal" in nom_low):
                m = next((f for f in activas if "panoptix" in (f.get("modelo") or "").lower() and "pro" not in (f.get("modelo") or "").lower()), None)
                return [str(m["id"])] if m else []
            if cod_up in ("VIVTY", "VIVTYT") or "vivity" in nom_low:
                m = next((f for f in activas if "vivity" in (f.get("modelo") or "").lower()), None)
                return [str(m["id"])] if m else []
            if cod_up in ("CLAREON", "CLAREONT") or "clareon" in nom_low:
                m = next((f for f in activas if "clareon monofocal" in (f.get("modelo") or "").lower()), None)
                return [str(m["id"])] if m else []
            if cod_up == "MULTIFOCAL":
                ids_m = [
                    str(f["id"]) for f in activas
                    if any(k in (f.get("modelo") or "").lower() or k in (f.get("tipo_optica") or "").lower() for k in ("trifocal", "panoptix", "vivity", "edof", "multifocal"))
                ]
                return ids_m
            return []
                
        resultados = []
        for p in practicas:
            cat_info = cats_map.get(str(p.get("categoria_id") or "")) or {}
            ar = ar_map.get(p["id"])
            precio = float(ar.get("precio", 0.0)) if ar else 0.0
            moneda = (ar.get("moneda") or "USD") if ar else "USD"
            
            nom_low = (p.get("nombre") or "").lower()
            cod_low = (p.get("codigo") or "").lower()
            cod_up = (p.get("codigo") or "").upper().strip()

            familias_ids, condicion_tor = _extraer_vinculo_lio_practica(p)
            reglas_p = p.get("indicaciones_reglas_cirujano")
            explicitamente_configurado = (
                (p.get("familias_lio_ids") is not None and len(p.get("familias_lio_ids") or []) > 0)
                or (isinstance(reglas_p, dict) and "_lio_vinculo" in reglas_p)
            )
            if not familias_ids and not explicitamente_configurado:
                familias_ids = _inferir_familias_por_defecto(cod_up, nom_low)

            familias_clinicas = []
            for fid in familias_ids:
                f_obj = fam_map.get(str(fid))
                if f_obj:
                    familias_clinicas.append({
                        "id": str(f_obj["id"]),
                        "marca": f_obj.get("marca"),
                        "modelo": f_obj.get("modelo"),
                        "tipo_optica": f_obj.get("tipo_optica"),
                        "constante_a": f_obj.get("constante_a"),
                        "admite_toricos": bool(f_obj.get("admite_toricos", False)),
                        "naturaleza_clinica": f_obj.get("naturaleza_clinica") or "pseudofaquico_biometrico",
                        "requiere_biometria": bool(f_obj.get("requiere_biometria", True)),
                        "nombre_completo": _nombre_canonico_familia_lio(f_obj),
                    })

            fam_def = familias_clinicas[0] if familias_clinicas else None
            es_torico = condicion_tor == "torico"
            
            tipo_vision = "Estándar"
            if "trifocal" in nom_low or "panoptix" in nom_low:
                tipo_vision = "Trifocal (Visión Total)"
            elif "vivity" in nom_low or "edof" in nom_low:
                tipo_vision = "EDOF (Rango Extendido)"
            elif "clareon" in nom_low or "monofocal" in nom_low:
                tipo_vision = "Monofocal"
            elif "icl" in nom_low or "faquico" in nom_low:
                tipo_vision = "Fáquico (ICL)"

            habilitado_en_practica = True
            if lios_hab_set is not None:
                habilitado_en_practica = cod_up in lios_hab_set

            if solo_habilitados and lios_hab_set is not None and not habilitado_en_practica:
                continue

            resultados.append({
                "id": p["id"],
                "codigo": p["codigo"],
                "nombre": p["nombre"],
                "categoria": p.get("categoria") or "Lentes Intraoculares",
                "precio": precio,
                "moneda": moneda,
                "vigencia_desde": ar.get("vigencia_desde") if ar else None,
                "vigencia_hasta": ar.get("vigencia_hasta") if ar else None,
                "es_torico": es_torico,
                "condicion_toricidad": condicion_tor,
                "familias_lio_ids": familias_ids,
                "familias_clinicas": familias_clinicas,
                "familias_lio_nombres": [fc["nombre_completo"] for fc in familias_clinicas if fc.get("nombre_completo")],
                "modelo_lio_defecto_id": fam_def["id"] if fam_def else None,
                "modelo_lio_defecto_nombre": fam_def["nombre_completo"] if fam_def else None,
                "tipo_vision": tipo_vision,
                "habilitado_en_practica": habilitado_en_practica
            })
            
        if usar_cache_global:
            _LIOS_COMERCIALES_CACHE["ts"] = _time.monotonic()
            _LIOS_COMERCIALES_CACHE["data"] = [dict(item) for item in resultados]
            _LIOS_COMERCIALES_CACHE["client_id"] = sb_id

        return resultados
    except Exception as e:
        logger.error(f"Error en obtener_lios_comerciales: {e}")
        return []


def actualizar_arancel_lio_rapido(codigo: str, precio: float, moneda: str = "USD") -> Dict[str, Any]:
    """
    Actualiza o crea el arancel vigente de un LIO de forma inmediata por su código.
    """
    if not supabase:
        return {"success": False, "error": "No database client"}
    try:
        cod_clean = codigo.strip().upper()
        p_res = supabase.table("nomenclador_practicas").select("id, codigo, nombre").eq("codigo", cod_clean).execute()
        if not p_res.data:
            p_res = supabase.table("nomenclador_practicas").select("id, codigo, nombre").ilike("codigo", cod_clean).execute()
        if not p_res.data:
            return {"success": False, "error": f"No se encontró el LIO con código {codigo}"}
            
        practica = p_res.data[0]
        pid = practica["id"]
        from datetime import date
        today_str = date.today().isoformat()
        
        ar_exist = supabase.table("nomenclador_aranceles")\
            .select("id")\
            .eq("practica_id", pid)\
            .eq("activo", True)\
            .order("vigencia_desde", desc=True)\
            .limit(1)\
            .execute()
            
        if ar_exist.data:
            ar_id = ar_exist.data[0]["id"]
            supabase.table("nomenclador_aranceles").update({
                "precio": float(precio),
                "moneda": moneda.upper(),
                "vigencia_desde": today_str
            }).eq("id", ar_id).execute()
        else:
            supabase.table("nomenclador_aranceles").insert({
                "practica_id": pid,
                "precio": float(precio),
                "moneda": moneda.upper(),
                "vigencia_desde": today_str,
                "activo": True
            }).execute()
            
        return {
            "success": True,
            "codigo": practica["codigo"],
            "nombre": practica["nombre"],
            "precio": float(precio),
            "moneda": moneda.upper()
        }
    except Exception as e:
        logger.error(f"Error en actualizar_arancel_lio_rapido: {e}")
        return {"success": False, "error": str(e)}


def crear_lio_comercial_rapido(
    codigo: str,
    nombre: str,
    precio: float,
    moneda: str = "USD",
    familias_lio_ids: Optional[List[str]] = None,
    condicion_toricidad: Optional[str] = None,
    categoria_id: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Da de alta un nuevo modelo de LIO en nomenclador_practicas y le asigna su arancel inicial.
    """
    if not supabase:
        return {"success": False, "error": "No database client"}
    try:
        cod = codigo.strip().upper()
        nom_clean = nombre.strip().upper()
        from datetime import date
        today_str = date.today().isoformat()
        
        nom_cod = "NOM_USD" if moneda.upper() == "USD" else "NOM_ARS"
        nom_res = supabase.table("nomencladores").select("id").eq("codigo", nom_cod).limit(1).execute()
        nom_id = nom_res.data[0]["id"] if nom_res.data else None
        
        # Verificar si ya existe
        exist = supabase.table("nomenclador_practicas").select("id").eq("codigo", cod).execute()
        if exist.data:
            return {"success": False, "error": f"Ya existe una práctica o LIO con el código {cod}"}

        fams_clean = [str(fid).strip() for fid in (familias_lio_ids or []) if str(fid or "").strip()]
        if fams_clean:
            fams_clean = _validar_familias_lio_ids_activas(fams_clean)
        cond_clean = _normalizar_condicion_toricidad(condicion_toricidad, codigo=cod, nombre=nom_clean)
        if cond_clean not in ("esferico", "torico", "ambos"):
            raise ValueError(f"condicion_toricidad inválida: '{cond_clean}'. Debe ser 'esferico', 'torico' o 'ambos'.")

        # Resolver categoría comercial de LIO de forma determinista
        cat_obj = None
        if categoria_id:
            cat_obj = _resolver_categoria_practica(categoria_id, None, permitir_fallback_general=False)
            if not cat_obj or not cat_obj.get("es_lio_comercial"):
                raise ValueError("La categoría indicada para el LIO rápido no tiene es_lio_comercial=true.")
        else:
            cats_map = _cargar_mapa_categorias_nomenclador()
            cats_lio = [c for c in cats_map.values() if c.get("es_lio_comercial") and c.get("activo", True)]
            cats_lio.sort(key=lambda c: (int(c.get("orden") or 0), str(c.get("created_at") or "")))
            if cats_lio:
                cat_obj = cats_lio[0]

        p_payload = {
            "nomenclador_id": nom_id,
            "codigo": cod,
            "nombre": nom_clean,
            "categoria": cat_obj["nombre"] if cat_obj else "Lentes Intraoculares",
            "descripcion": "[ORIGEN:MANUAL] Lente Intraocular comercial/genérico",
            "activo": True,
            "habilitar_arancel": True,
            "requiere_lente": False,
            "lios_habilitados": [],
            "familias_lio_ids": fams_clean,
            "condicion_toricidad": cond_clean,
            "indicaciones_reglas_cirujano": {
                "_lio_vinculo": {
                    "familias_lio_ids": fams_clean,
                    "condicion_toricidad": cond_clean,
                }
            },
        }
        if cat_obj:
            p_payload["categoria_id"] = cat_obj["id"]
        try:
            p_ins = supabase.table("nomenclador_practicas").insert(p_payload).execute()
        except Exception as e_ins_col:
            err_msg = str(e_ins_col).lower()
            if "familias_lio_ids" in err_msg or "condicion_toricidad" in err_msg or "42703" in err_msg or "pgrst204" in err_msg:
                p_payload_fb = dict(p_payload)
                p_payload_fb.pop("familias_lio_ids", None)
                p_payload_fb.pop("condicion_toricidad", None)
                p_ins = supabase.table("nomenclador_practicas").insert(p_payload_fb).execute()
            else:
                raise e_ins_col
        
        if not p_ins.data:
            return {"success": False, "error": "Error al insertar práctica LIO"}
            
        pid = p_ins.data[0]["id"]
        supabase.table("nomenclador_aranceles").insert({
            "practica_id": pid,
            "precio": float(precio),
            "moneda": moneda.upper(),
            "vigencia_desde": today_str,
            "activo": True
        }).execute()
        
        return {
            "success": True,
            "id": pid,
            "codigo": cod,
            "nombre": nom_clean,
            "precio": float(precio),
            "moneda": moneda.upper(),
            "familias_lio_ids": fams_clean,
            "condicion_toricidad": cond_clean,
        }
    except Exception as e:
        logger.error(f"Error en crear_lio_comercial_rapido: {e}")
        return {"success": False, "error": str(e)}


def _coincide_lio_comercial(comercial: Dict[str, Any], lente_id: Any = None, lente_codigo: Any = None, lente_nombre: Any = None) -> bool:
    """Evalúa si un ítem de nomenclador LIO coincide por ID, código o nombre."""
    if not isinstance(comercial, dict):
        return False
    cid = str(comercial.get("id") or "").strip()
    ccod = str(comercial.get("codigo") or "").strip().upper()
    cnom = str(comercial.get("nombre") or "").strip().upper()
    if lente_id and cid and str(lente_id).strip() == cid:
        return True
    if lente_codigo and ccod and str(lente_codigo).strip().upper() == ccod:
        return True
    if lente_nombre and cnom and str(lente_nombre).strip().upper() == cnom:
        return True
    return False


def _coincide_modelo_clinico(
    modelo_elegido_id: Optional[str],
    modelo_elegido_nombre: Optional[str],
    fams_ids: List[str],
    fams_clinicas: List[Dict[str, Any]],
    fams_nombres: List[str],
) -> bool:
    """Comprueba si un modelo elegido en Cálculo/Quirófano pertenece a alguna de las familias clínicas permitidas."""
    mid = str(modelo_elegido_id or "").strip()
    if mid and mid in [str(fid).strip() for fid in (fams_ids or []) if str(fid or "").strip()]:
        return True

    nom_raw = str(modelo_elegido_nombre or "").strip()
    if not nom_raw:
        return False
    nom_up = nom_raw.upper()
    nom_sin_marca = re.sub(r"\s*\([^)]*\)\s*$", "", nom_up).strip()
    cod_elegido = _extraer_codigo_canonico_lio(nom_sin_marca or nom_up)

    candidatos_up = set()
    for n in (fams_nombres or []):
        nu = str(n or "").strip().upper()
        if nu:
            candidatos_up.add(nu)
            candidatos_up.add(re.sub(r"\s*\([^)]*\)\s*$", "", nu).strip())
    for fc in (fams_clinicas or []):
        if not isinstance(fc, dict):
            continue
        mod = str(fc.get("modelo") or "").strip().upper()
        nc = str(fc.get("nombre_completo") or "").strip().upper()
        if mod:
            candidatos_up.add(mod)
        if nc:
            candidatos_up.add(nc)
            candidatos_up.add(re.sub(r"\s*\([^)]*\)\s*$", "", nc).strip())

    if nom_up in candidatos_up or (nom_sin_marca and nom_sin_marca in candidatos_up):
        return True
    if cod_elegido:
        for cand in candidatos_up:
            if _extraer_codigo_canonico_lio(cand) == cod_elegido:
                return True
    return False


def _construir_lio_propuesto_desde_asesoria(
    asesoria: Optional[Dict[str, Any]],
    ojo: str = "OD",
    lios_cache: Optional[List[Dict[str, Any]]] = None,
) -> tuple:
    """
    Construye `(lio_propuesto, huella_clinica)` para un ojo a partir de `checklist_prequirurgico._lio_seleccion`,
    enriquecido con `condicion_toricidad`, `familias_lio_ids`, `familias_clinicas` y `modelo_lio_defecto_*`.
    """
    if not isinstance(asesoria, dict) or not asesoria:
        return None, None
    chk = asesoria.get("checklist_prequirurgico") or {}
    if not isinstance(chk, dict):
        return None, None
    sel = chk.get("_lio_seleccion")
    if not isinstance(sel, dict) or not sel:
        return None, None

    ojo_norm = (ojo or asesoria.get("ojo") or "OD").strip().upper()
    caso_ojo = (asesoria.get("ojo") or "OD").strip().upper()
    modalidad = sel.get("modalidad_bilateral") or "mismo_lente"

    if caso_ojo == "AO" and modalidad == "diferenciado":
        if ojo_norm == "OI":
            lente_nombre = sel.get("lente_oi")
            lente_id = sel.get("lente_oi_id")
            lente_codigo = sel.get("lente_oi_codigo")
        else:
            lente_nombre = sel.get("lente_od")
            lente_id = sel.get("lente_od_id")
            lente_codigo = sel.get("lente_od_codigo")
    else:
        lente_nombre = sel.get("lente_nombre") or (sel.get("lente_oi") if ojo_norm == "OI" else sel.get("lente_od"))
        lente_id = sel.get("lente_id") or (sel.get("lente_oi_id") if ojo_norm == "OI" else sel.get("lente_od_id"))
        lente_codigo = sel.get("lente_codigo") or (sel.get("lente_oi_codigo") if ojo_norm == "OI" else sel.get("lente_od_codigo"))

    if not (lente_nombre and str(lente_nombre).strip()):
        return None, None

    nombre_limpio = str(lente_nombre).strip()
    estado = (sel.get("estado") or "a_definir").strip().lower()
    if estado == "confirmado":
        estado_label = "Definitivo"
    elif estado == "a_definir":
        estado_label = "A Definir"
    else:
        estado_label = "Tentativo"

    catalogo_lios = lios_cache if lios_cache is not None else obtener_lios_comerciales()
    lio_com = next(
        (c for c in (catalogo_lios or []) if _coincide_lio_comercial(c, lente_id, lente_codigo, nombre_limpio)),
        None,
    )

    if lio_com:
        condicion_toricidad = lio_com.get("condicion_toricidad") or _normalizar_condicion_toricidad(
            None, codigo=lente_codigo or lio_com.get("codigo"), nombre=nombre_limpio
        )
        familias_lio_ids = list(lio_com.get("familias_lio_ids") or [])
        familias_clinicas = list(lio_com.get("familias_clinicas") or [])
        familias_lio_nombres = list(lio_com.get("familias_lio_nombres") or [])
        modelo_defecto_id = lio_com.get("modelo_lio_defecto_id")
        modelo_defecto_nombre = lio_com.get("modelo_lio_defecto_nombre")
        if not lente_id:
            lente_id = lio_com.get("id")
        if not lente_codigo:
            lente_codigo = lio_com.get("codigo")
    else:
        condicion_toricidad = _normalizar_condicion_toricidad(None, codigo=lente_codigo, nombre=nombre_limpio)
        familias_lio_ids = []
        familias_clinicas = []
        familias_lio_nombres = []
        modelo_defecto_id = None
        modelo_defecto_nombre = None

    lio_propuesto = {
        "lente_nombre": nombre_limpio,
        "lente_codigo": lente_codigo,
        "lente_id": lente_id,
        "estado": estado,
        "estado_label": estado_label,
        "observaciones": sel.get("observaciones"),
        "ojo": ojo_norm,
        "condicion_toricidad": condicion_toricidad,
        "familias_lio_ids": familias_lio_ids,
        "familias_lio_nombres": familias_lio_nombres,
        "familias_clinicas": familias_clinicas,
        "modelo_lio_defecto_id": modelo_defecto_id,
        "modelo_lio_defecto_nombre": modelo_defecto_nombre,
    }
    huella_clinica = {
        "lente_nombre": nombre_limpio,
        "lente_id": lente_id,
        "lente_codigo": lente_codigo,
    }
    return lio_propuesto, huella_clinica


def _evaluar_discrepancia_comercial_clinica(
    lio_propuesto_ojo: Optional[Dict[str, Any]],
    opcion_principal: Optional[Dict[str, Any]],
    usuario: str = "Sistema",
    lios_comerciales_cache: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """
    Evalúa si el modelo clínico/toricidad elegido en Cálculo de LIO o Quirófano diverge
    del LIO Comercial/Propuesto contratado en el Expediente y sugiere la práctica comercial equivalente.
    """
    from datetime import datetime, timezone

    resultado_base = {
        "hay_discrepancia": False,
        "tipo": None,
        "detalle": None,
        "evaluado_at": datetime.now(timezone.utc).isoformat(),
        "evaluado_por": usuario,
        "comercial_esperado": None,
        "clinico_elegido": None,
        "comercial_sugerido": None,
    }
    if not isinstance(lio_propuesto_ojo, dict) or not lio_propuesto_ojo:
        return resultado_base
    if not isinstance(opcion_principal, dict) or not opcion_principal:
        return resultado_base

    modelo_elegido = str(opcion_principal.get("modelo") or opcion_principal.get("lente_tipo") or "").strip()
    modelo_elegido_id = opcion_principal.get("modelo_lio_id")
    if not modelo_elegido and not modelo_elegido_id:
        return resultado_base

    es_torico_calc = bool(opcion_principal.get("es_torico"))
    cond_esperada = _normalizar_condicion_toricidad(
        lio_propuesto_ojo.get("condicion_toricidad"),
        codigo=lio_propuesto_ojo.get("lente_codigo"),
        nombre=lio_propuesto_ojo.get("lente_nombre"),
    )
    fams_ids = [str(fid).strip() for fid in (lio_propuesto_ojo.get("familias_lio_ids") or []) if str(fid or "").strip()]
    fams_clinicas = list(lio_propuesto_ojo.get("familias_clinicas") or [])
    fams_nombres = list(lio_propuesto_ojo.get("familias_lio_nombres") or [])

    err_toricidad = (cond_esperada == "esferico" and es_torico_calc) or (cond_esperada == "torico" and not es_torico_calc)
    err_familia = False
    if fams_ids or fams_clinicas or fams_nombres:
        err_familia = not _coincide_modelo_clinico(
            modelo_elegido_id, modelo_elegido, fams_ids, fams_clinicas, fams_nombres
        )

    hay_discrepancia = bool(err_familia or err_toricidad)
    tipo = "ambos" if (err_familia and err_toricidad) else ("familia_optica" if err_familia else ("toricidad" if err_toricidad else None))

    motivos: List[str] = []
    if err_familia:
        esperados_str = ", ".join(fams_nombres) if fams_nombres else str(lio_propuesto_ojo.get("lente_nombre") or "")
        motivos.append(f"familia óptica calculada '{modelo_elegido or modelo_elegido_id}' difiere de [{esperados_str}]")
    if err_toricidad:
        esp_txt = "Esférico" if cond_esperada == "esferico" else "Tórico"
        calc_txt = "Tórico" if es_torico_calc else "Esférico"
        motivos.append(f"el comercial indica {esp_txt} pero se eligió {calc_txt}")

    comercial_sugerido = None
    if hay_discrepancia:
        catalogo = lios_comerciales_cache if lios_comerciales_cache is not None else obtener_lios_comerciales()
        cond_deseada = "torico" if es_torico_calc else "esferico"
        candidato_exacto = None
        candidato_ambos = None
        for com in (catalogo or []):
            c_fams = [str(fid).strip() for fid in (com.get("familias_lio_ids") or []) if str(fid or "").strip()]
            c_clinicas = list(com.get("familias_clinicas") or [])
            c_noms = list(com.get("familias_lio_nombres") or [])
            if not _coincide_modelo_clinico(modelo_elegido_id, modelo_elegido, c_fams, c_clinicas, c_noms):
                continue
            c_cond = _normalizar_condicion_toricidad(
                com.get("condicion_toricidad"), codigo=com.get("codigo"), nombre=com.get("nombre")
            )
            if c_cond == cond_deseada:
                candidato_exacto = com
                break
            if c_cond == "ambos" and not candidato_ambos:
                candidato_ambos = com
        elegido_com = candidato_exacto or candidato_ambos
        if elegido_com:
            comercial_sugerido = {
                "lente_id": elegido_com.get("id"),
                "lente_codigo": elegido_com.get("codigo"),
                "lente_nombre": elegido_com.get("nombre"),
                "precio": elegido_com.get("precio"),
                "moneda": elegido_com.get("moneda"),
                "condicion_toricidad": elegido_com.get("condicion_toricidad"),
            }

    return {
        "hay_discrepancia": hay_discrepancia,
        "tipo": tipo,
        "detalle": "; ".join(motivos) if motivos else None,
        "evaluado_at": resultado_base["evaluado_at"],
        "evaluado_por": usuario,
        "comercial_esperado": {
            "lente_nombre": lio_propuesto_ojo.get("lente_nombre"),
            "lente_codigo": lio_propuesto_ojo.get("lente_codigo"),
            "lente_id": lio_propuesto_ojo.get("lente_id"),
            "condicion_toricidad": cond_esperada,
            "familias_lio_ids": fams_ids,
            "familias_lio_nombres": fams_nombres,
        },
        "clinico_elegido": {
            "modelo": modelo_elegido,
            "modelo_lio_id": modelo_elegido_id,
            "es_torico": es_torico_calc,
            "torico_valor": opcion_principal.get("torico_valor"),
            "dioptria": opcion_principal.get("dioptria") or opcion_principal.get("lente_dioptria"),
        },
        "comercial_sugerido": comercial_sugerido,
    }


def guardar_lios_habilitados_practica(practica_id: str, lios_habilitados: List[str]) -> Dict[str, Any]:
    """
    Actualiza la lista de LIOs habilitados para una práctica específica validando las reglas de categoría.
    """
    if not supabase:
        return {"success": False, "error": "No database client"}
    try:
        p_resp = supabase.table("nomenclador_practicas").select("id, categoria_id, requiere_lente").eq("id", practica_id).limit(1).execute()
        if not p_resp.data:
            raise ValueError(f"Práctica no encontrada: {practica_id}")
        p_row = p_resp.data[0]
        cats_map = _cargar_mapa_categorias_nomenclador()
        cat_obj = cats_map.get(str(p_row.get("categoria_id") or "")) or {}

        codigos_limpios = _validar_codigos_lios_habilitados(lios_habilitados or [])
        if cat_obj.get("es_lio_comercial") and codigos_limpios:
            raise ValueError("Un LIO comercial no puede tener lios_habilitados asignados.")
        if codigos_limpios and not cat_obj.get("permite_requiere_lente", True):
            raise ValueError(f"La categoría '{cat_obj.get('nombre') or 'actual'}' no permite habilitar lentes intraoculares.")
        if p_row.get("requiere_lente") and not cat_obj.get("permite_requiere_lente", True):
            raise ValueError(f"La categoría '{cat_obj.get('nombre') or 'actual'}' no permite requiere_lente=true.")

        supabase.table("nomenclador_practicas").update({
            "lios_habilitados": codigos_limpios
        }).eq("id", practica_id).execute()
        return {"success": True, "practica_id": practica_id, "lios_habilitados": codigos_limpios}
    except ValueError:
        raise
    except Exception as e:
        logger.error(f"Error en guardar_lios_habilitados_practica: {e}")
        return {"success": False, "error": str(e)}




# ====================================================================
# IMPORTADOR MASIVO EXCEL (BULK IMPORT)
# ====================================================================

def bulk_import_practicas_aranceles(
    nomenclador_id: str,
    rows: List[Dict[str, Any]],
    modo: str = "upsert",
    default_vigencia_desde: Optional[str] = None,
    default_vigencia_hasta: Optional[str] = None,
    default_moneda: str = "ARS"
):
    """
    Importa masivamente prácticas y aranceles a un nomenclador.
    Modo: 'upsert' (actualizar y agregar) o 'replace' (reemplazar catálogo del nomenclador).
    """
    if not supabase:
        raise Exception("Supabase no inicializado.")
    
    from datetime import date
    vig_desde_global = default_vigencia_desde or date.today().isoformat()
    vig_hasta_global = default_vigencia_hasta
    
    # 1. Si es modo replace, eliminar las prácticas del nomenclador
    if modo == "replace":
        supabase.table("nomenclador_practicas").delete().eq("nomenclador_id", nomenclador_id).execute()
        
    insertadas = 0
    actualizadas = 0
    errores = []
    
    for idx, row in enumerate(rows, start=1):
        try:
            codigo = str(row.get("codigo", "")).strip().upper()
            nombre = str(row.get("nombre", "")).strip()
            if not codigo or not nombre:
                continue
                
            categoria_raw = str(row.get("categoria", "General")).strip() or "General"
            cat_obj = _resolver_categoria_practica(row.get("categoria_id"), categoria_raw, permitir_fallback_general=True)
            categoria = cat_obj["nombre"] if cat_obj else categoria_raw
            descripcion = str(row.get("descripcion", "")).strip()
            
            # Limpieza y conversión de precio
            raw_precio = row.get("precio", 0.0)
            if isinstance(raw_precio, str):
                raw_precio = raw_precio.replace("$", "").replace("USD", "").replace("U$D", "").replace(" ", "").replace(".", "").replace(",", ".").strip()
            precio = float(raw_precio) if raw_precio else 0.0
            
            moneda = str(row.get("moneda", default_moneda)).strip().upper()
            if moneda not in ("ARS", "USD"):
                moneda = default_moneda
                
            vig_desde = str(row.get("vigencia_desde") or vig_desde_global).strip()
            vig_hasta = row.get("vigencia_hasta") or vig_hasta_global
            if vig_hasta:
                vig_hasta = str(vig_hasta).strip()

            # Preservar campos LIO existentes en actualización parcial
            prev_row = None
            if modo != "replace":
                prev_q = supabase.table("nomenclador_practicas").select("id, requiere_lente, lios_habilitados, familias_lio_ids").eq("nomenclador_id", nomenclador_id).eq("codigo", codigo).limit(1).execute()
                prev_row = prev_q.data[0] if prev_q.data else None

            # Upsert de práctica
            p_data = {
                "nomenclador_id": nomenclador_id,
                "codigo": codigo,
                "nombre": nombre,
                "categoria": categoria,
                "descripcion": descripcion,
                "activo": True
            }
            if cat_obj:
                p_data["categoria_id"] = cat_obj["id"]

            if prev_row:
                p_data["requiere_lente"] = bool(row["requiere_lente"]) if "requiere_lente" in row else bool(prev_row.get("requiere_lente", False))
                if "lios_habilitados" in row:
                    p_data["lios_habilitados"] = row.get("lios_habilitados") or []
                elif prev_row.get("lios_habilitados") is not None:
                    p_data["lios_habilitados"] = prev_row.get("lios_habilitados")
                if "familias_lio_ids" in row:
                    p_data["familias_lio_ids"] = row.get("familias_lio_ids") or []
                elif prev_row.get("familias_lio_ids") is not None:
                    p_data["familias_lio_ids"] = prev_row.get("familias_lio_ids")
            else:
                if "requiere_lente" in row:
                    p_data["requiere_lente"] = bool(row.get("requiere_lente", False))
                if "lios_habilitados" in row:
                    p_data["lios_habilitados"] = row.get("lios_habilitados") or []
                if "familias_lio_ids" in row:
                    p_data["familias_lio_ids"] = row.get("familias_lio_ids") or []

            if cat_obj:
                if cat_obj.get("es_lio_comercial"):
                    p_data["requiere_lente"] = False
                    p_data["lios_habilitados"] = []
                    if "familias_lio_ids" in p_data and p_data["familias_lio_ids"]:
                        p_data["familias_lio_ids"] = _validar_familias_lio_ids_activas(p_data["familias_lio_ids"])
                elif not cat_obj.get("permite_requiere_lente", True):
                    p_data["requiere_lente"] = False
                    p_data["lios_habilitados"] = []
                elif p_data.get("lios_habilitados"):
                    p_data["lios_habilitados"] = _validar_codigos_lios_habilitados(p_data["lios_habilitados"])

            p_resp = supabase.table("nomenclador_practicas").upsert(
                p_data,
                on_conflict="nomenclador_id,codigo"
            ).execute()
            
            if p_resp.data:
                practica_id = p_resp.data[0]["id"]
                
                # Insertar o actualizar arancel con vigencia
                ar_data = {
                    "practica_id": practica_id,
                    "precio": precio,
                    "moneda": moneda,
                    "vigencia_desde": vig_desde,
                    "vigencia_hasta": vig_hasta,
                    "observaciones": f"Importado Excel {date.today().isoformat()}",
                    "activo": True
                }
                supabase.table("nomenclador_aranceles").insert(ar_data).execute()
                insertadas += 1
        except Exception as row_err:
            errores.append(f"Fila {idx} ({row.get('codigo', '?')}): {str(row_err)}")
            
    return {
        "success": True,
        "total_procesadas": len(rows),
        "insertadas": insertadas,
        "errores": errores
    }

# ====================================================================
# MÓDULO DE ASESORÍAS QUIRÚRGICAS (PIPELINE DE CIRUGÍAS)
# ====================================================================

def generar_siguiente_codigo_caso(year: int = 26) -> str:
    """
    Genera el siguiente número correlativo institucional para un caso quirúrgico.
    Formato: QX-YY-XXXX (ej: QX-26-0013)
    """
    if not supabase:
        return f"QX-{year}-0001"
    try:
        resp = supabase.table("asesorias_quirurgicas").select("id, codigo_caso, checklist_prequirurgico").execute()
        casos = resp.data or []
        
        max_num = 0
        prefix = f"QX-{year}-"
        for c in casos:
            chk = c.get("checklist_prequirurgico") or {}
            code = c.get("codigo_caso") or chk.get("_codigo_caso") or ""
            if code.startswith(prefix):
                try:
                    num_part = int(code.replace(prefix, "").split("-")[0])
                    if num_part > max_num:
                        max_num = num_part
                except Exception:
                    pass
                    
        nuevo_num = max_num + 1
        return f"QX-{year}-{nuevo_num:04d}"
    except Exception as e:
        logger.warning(f"Error generando código de caso secuencial: {e}")
        return f"QX-{year}-0001"

def asegurar_codigo_caso(c: dict) -> str:
    """
    Garantiza que una asesoría quirúrgica tenga un código de caso único y persistido en la base de datos.
    """
    chk = c.get("checklist_prequirurgico") or {}
    if not isinstance(chk, dict):
        chk = {}
    code = c.get("codigo_caso") or chk.get("_codigo_caso")
    if code and str(code).startswith("QX-"):
        c["codigo_caso"] = str(code)
        return str(code)
    
    nuevo_code = generar_siguiente_codigo_caso()
    c["codigo_caso"] = nuevo_code
    chk["_codigo_caso"] = nuevo_code
    c["checklist_prequirurgico"] = chk
    
    asesoria_id = c.get("id")
    if asesoria_id and supabase:
        try:
            supabase.table("asesorias_quirurgicas").update({
                "codigo_caso": nuevo_code,
                "checklist_prequirurgico": chk
            }).eq("id", asesoria_id).execute()
        except Exception as e_p:
            logger.warning(f"Aviso al persistir codigo_caso generado en asesoría {asesoria_id}: {e_p}")
            
    return nuevo_code

def get_asesorias_by_paciente(paciente_id: str) -> List[Dict[str, Any]]:
    """
    Retorna el historial de asesorías quirúrgicas de un paciente ordenadas por fecha reciente
    con su número de caso institucional QX-YY-XXXX y sus turnos de quirófano vinculados.
    """
    if not supabase or not paciente_id:
        return []
    try:
        resp = supabase.table("asesorias_quirurgicas") \
            .select("*, turnos_quirofano(*, quirofanos(nombre, codigo, color))") \
            .eq("paciente_id", paciente_id) \
            .order("created_at", desc=True) \
            .execute()
        casos = resp.data or []
        for c in casos:
            c["codigo_caso"] = asegurar_codigo_caso(c)
            t_list = c.get("turnos_quirofano") or []
            c["turnos_activos"] = [t for t in t_list if t.get("estado") != "cancelado"]
        return casos
    except Exception as e:
        logger.error(f"Error al obtener asesorías quirúrgicas del paciente {paciente_id}: {e}")
        return []

def _validar_campos_obligatorios_asesoria(
    datos: Dict[str, Any],
    validar_practica: bool = True,
    validar_derivador: bool = True,
    validar_cirujano: bool = True,
) -> None:
    """Valida que práctica quirúrgica, médico derivador y cirujano no estén vacíos ni con placeholders."""
    if validar_practica:
        nom_p = str(datos.get("practica_nombre") or "").strip()
        if not nom_p or nom_p in (
            "Nueva Cirugía / Procedimiento",
            "Práctica Quirúrgica a Determinar",
            "Cirugía / Procedimiento sin determinar",
        ):
            raise ValueError("La práctica quirúrgica es obligatoria para guardar el caso quirúrgico.")
    if validar_derivador:
        nom_d = str(datos.get("medico_derivador_nombre") or "").strip()
        if not nom_d or nom_d.lower() in ("sin asignar", "a designar", "derivador sin asignar"):
            raise ValueError("El Médico Derivador es obligatorio para guardar el caso quirúrgico.")
    if validar_cirujano:
        nom_c = str(datos.get("medico_cirujano_nombre") or "").strip()
        if not nom_c or nom_c.lower() in ("sin asignar", "cirujano sin asignar", "a designar"):
            raise ValueError("El Médico Cirujano (Qx) es obligatorio para guardar el caso quirúrgico.")


def _caso_requiere_lente(
    datos: Dict[str, Any],
    nomenclador_cache: Optional[Dict[str, Dict[str, bool]]] = None,
) -> bool:
    """
    Determina si un caso quirúrgico requiere LIO Comercial/Propuesto según su práctica en el Nomenclador
    (con respaldo heurístico si la práctica aún no existe en nomenclador_practicas).
    Si se provee `nomenclador_cache` (`{"by_codigo": ..., "by_nombre": ...}`), evita roundtrips N+1.
    """
    if not isinstance(datos, dict):
        return False
    if "requiere_lente" in datos and isinstance(datos.get("requiere_lente"), bool):
        return bool(datos["requiere_lente"])

    cod = str(datos.get("practica_codigo") or "").strip()
    nom = str(datos.get("practica_nombre") or "").strip()

    if nomenclador_cache is not None:
        by_cod = nomenclador_cache.get("by_codigo") or {}
        by_nom = nomenclador_cache.get("by_nombre") or {}
        if cod and cod.upper() in by_cod:
            return bool(by_cod[cod.upper()])
        if nom and nom.lower() in by_nom:
            return bool(by_nom[nom.lower()])
    elif supabase and (cod or nom):
        try:
            row = None
            if cod:
                r1 = supabase.table("nomenclador_practicas").select("requiere_lente").eq("codigo", cod).limit(1).execute()
                if r1 and r1.data:
                    row = r1.data[0]
            if not row and nom:
                r2 = supabase.table("nomenclador_practicas").select("requiere_lente").ilike("nombre", nom).limit(1).execute()
                if r2 and r2.data:
                    row = r2.data[0]
            if row is not None and "requiere_lente" in row:
                return bool(row.get("requiere_lente"))
        except Exception as e_req:
            logger.debug(f"Aviso consultando requiere_lente para práctica ({cod}/{nom}): {e_req}")

    chk = datos.get("checklist_prequirurgico") or {}
    if isinstance(chk, dict) and isinstance(chk.get("_lio_seleccion"), dict) and chk.get("_lio_seleccion"):
        sel = chk["_lio_seleccion"]
        if isinstance(sel.get("requiere_lente"), bool):
            return bool(sel["requiere_lente"])
        if str(sel.get("estado") or "").strip().lower() in ("tentativo", "confirmado") and (
            sel.get("lente_nombre") or sel.get("lente_od") or sel.get("lente_oi")
        ):
            return True

    nom_up = nom.upper()
    return any(tok in nom_up for tok in ("CATARATA", "FACO", "FACOEMULSIFICACION", "IMPL. LIO", "IMPLANTE LIO", "LENTE INTRAOCULAR"))


def _validar_lio_definido_para_confirmacion(datos: Dict[str, Any]) -> None:
    """
    Gate de consistencia G3: impide confirmar o programar casos que requieren LIO
    mientras el LIO Comercial/Propuesto permanezca en estado 'a_definir' o sin lente asignado.
    """
    estado = str(datos.get("estado") or "").strip().lower()
    if estado not in ("confirmado", "programado"):
        return
    if not _caso_requiere_lente(datos):
        return

    chk = datos.get("checklist_prequirurgico") or {}
    if not isinstance(chk, dict):
        chk = {}
    sel = chk.get("_lio_seleccion")
    if not isinstance(sel, dict) or not sel:
        raise ValueError(
            "No se puede confirmar o programar la cirugía: requiere seleccionar un LIO Comercial/Propuesto (Tentativo o Definitivo)."
        )

    sel_estado = str(sel.get("estado") or "a_definir").strip().lower()
    if sel_estado == "a_definir":
        raise ValueError(
            "No se puede confirmar o programar el caso mientras el LIO Comercial/Propuesto esté 'A Definir'. Seleccione un lente primero."
        )

    ojo = str(datos.get("ojo") or "OD").strip().upper()
    modalidad = str(sel.get("modalidad_bilateral") or sel.get("modalidad_ojo") or "mismo_lente").strip()
    if ojo == "AO" and modalidad == "diferenciado":
        if not (str(sel.get("lente_od") or "").strip() and str(sel.get("lente_oi") or "").strip()):
            raise ValueError(
                "En cirugía bilateral con lentes diferenciados debe seleccionar el LIO Comercial/Propuesto para ambos ojos (OD y OI) antes de confirmar o programar."
            )
    else:
        tiene_lente = bool(str(sel.get("lente_nombre") or sel.get("lente_od") or sel.get("lente_oi") or "").strip())
        if not tiene_lente:
            raise ValueError(
                "Debe seleccionar un LIO Comercial/Propuesto antes de confirmar o programar la cirugía."
            )


def _proteger_y_reevaluar_checklist_lio(
    prev_chk: Dict[str, Any],
    incoming_chk: Dict[str, Any],
    caso_context: Dict[str, Any],
    permitir_sobrescribir: bool = False,
) -> Dict[str, Any]:
    """
    Preserva los nodos clínicos `_lio_calculo_OD` y `_lio_calculo_OI` ya existentes en BD cuando la ficha
    de asesoramiento guarda cambios en paralelo (concurrencia), y re-evalúa `discrepancia_comercial_clinica`
    si el usuario modificó `_lio_seleccion`.
    """
    resultado = dict(incoming_chk or {})
    if not isinstance(prev_chk, dict):
        prev_chk = {}

    if not permitir_sobrescribir:
        for ojo_tag in ("OD", "OI"):
            key_calc = f"_lio_calculo_{ojo_tag}"
            prev_calc = prev_chk.get(key_calc)
            if isinstance(prev_calc, dict) and prev_calc:
                resultado[key_calc] = copy.deepcopy(prev_calc)

    sel_prev = prev_chk.get("_lio_seleccion") if isinstance(prev_chk.get("_lio_seleccion"), dict) else {}
    sel_new = resultado.get("_lio_seleccion") if isinstance(resultado.get("_lio_seleccion"), dict) else {}
    if sel_new != sel_prev:
        lios_cache = obtener_lios_comerciales()
        caso_tmp = {**caso_context, "checklist_prequirurgico": resultado}
        for ojo_tag in ("OD", "OI"):
            key_calc = f"_lio_calculo_{ojo_tag}"
            calc_node = resultado.get(key_calc)
            if not isinstance(calc_node, dict) or not calc_node:
                continue
            ov_qx = calc_node.get("override_quirofano") or {}
            opcion_eval = None
            if isinstance(ov_qx, dict) and ov_qx.get("activo") and isinstance(ov_qx.get("lente_aplicado_quirofano"), dict):
                opcion_eval = ov_qx.get("lente_aplicado_quirofano")
            else:
                opts = calc_node.get("opciones") or []
                opcion_eval = next(
                    (o for o in opts if isinstance(o, dict) and o.get("tipo_opcion") == "principal"),
                    opts[0] if opts else None,
                )
            if opcion_eval:
                lio_prop, _ = _construir_lio_propuesto_desde_asesoria(caso_tmp, ojo_tag, lios_cache=lios_cache)
                disc = _evaluar_discrepancia_comercial_clinica(
                    lio_prop,
                    opcion_eval,
                    usuario="Asesoramiento Quirúrgico",
                    lios_comerciales_cache=lios_cache,
                )
                calc_copy = dict(calc_node)
                calc_copy["discrepancia_comercial_clinica"] = disc
                resultado[key_calc] = calc_copy

    return resultado


def _validar_lios_asignados_en_asesoria(
    practica_codigo: Optional[str],
    chk_nuevo: Optional[Dict[str, Any]],
    chk_prev: Optional[Dict[str, Any]] = None,
    practica_prev_codigo: Optional[str] = None,
    presupuesto_id: Optional[str] = None,
) -> None:
    """
    Valida que los códigos de LIO comercial asignados en checklist_prequirurgico._lio_seleccion
    pertenezcan a un LIO comercial activo y, si la práctica define lios_habilitados, estén habilitados.
    Exime casos provenientes de presupuesto o preservaciones históricas sin cambio.
    """
    if presupuesto_id:
        return
    if not supabase or not isinstance(chk_nuevo, dict):
        return
    sel_new = chk_nuevo.get("_lio_seleccion")
    if not isinstance(sel_new, dict):
        return

    sel_prev = (chk_prev.get("_lio_seleccion") if isinstance(chk_prev, dict) else {}) or {}
    if not isinstance(sel_prev, dict):
        sel_prev = {}
    practica_sin_cambio = bool(practica_prev_codigo and practica_codigo and str(practica_prev_codigo).strip().upper() == str(practica_codigo).strip().upper())

    campos = ("lente_comercial_codigo", "lente_comercial_od_codigo", "lente_comercial_oi_codigo")
    codigos_a_validar: List[str] = []
    for c_key in campos:
        val_new = str(sel_new.get(c_key) or "").strip().upper()
        if not val_new:
            continue
        val_prev = str(sel_prev.get(c_key) or "").strip().upper()
        if practica_sin_cambio and val_new == val_prev:
            continue
        codigos_a_validar.append(val_new)

    if not codigos_a_validar:
        return

    # Verificar que sean LIOs comerciales válidos y activos
    _validar_codigos_lios_habilitados(codigos_a_validar)

    # Verificar contra lios_habilitados de la práctica si la práctica tiene lista configurada
    p_cod = str(practica_codigo or "").strip().upper()
    if not p_cod:
        return
    p_resp = supabase.table("nomenclador_practicas").select("id, codigo, lios_habilitados").eq("codigo", p_cod).eq("activo", True).limit(1).execute()
    if p_resp.data:
        habilitados = [str(x).strip().upper() for x in (p_resp.data[0].get("lios_habilitados") or []) if str(x or "").strip()]
        if habilitados:
            invalidos = [c for c in codigos_a_validar if c not in habilitados]
            if invalidos:
                raise ValueError(f"Los LIOs {', '.join(invalidos)} no están habilitados para la práctica '{p_cod}'.")


ESTADOS_TURNO_ACTIVO_QX = {"programado", "en_espera", "pre_quirofano", "en_operacion"}
ESTADOS_TERMINALES_ASESORIA = {"cancelado", "perdido", "descartado"}


def _turno_tiene_slot_completo(turno: Dict[str, Any]) -> bool:
    if not isinstance(turno, dict):
        return False
    if "fecha_cirugia" in turno and not turno.get("fecha_cirugia"):
        return False
    if "quirofano_id" in turno and not turno.get("quirofano_id"):
        return False
    if "hora_inicio" in turno and not turno.get("hora_inicio"):
        return False
    return True


def _resolver_contexto_bilateral(
    asesoria: Dict[str, Any],
    turnos_no_cancelados: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """
    Fuente única de verdad para lateralidad, ojos operados, turnos activos en quirófano
    y estado de completitud bilateral ('completo' | 'parcial' | 'sin_turnos').
    """
    ojo_caso = str(asesoria.get("ojo") or "OD").upper().strip() or "OD"
    chk = asesoria.get("checklist_prequirurgico") or {}
    if not isinstance(chk, dict):
        chk = {}
    meta_bilateral = chk.get("_meta_bilateral") or {}
    if not isinstance(meta_bilateral, dict):
        meta_bilateral = {}

    modalidad = str(meta_bilateral.get("modalidad") or asesoria.get("modalidad_bilateral") or "").lower().strip()
    nom = str(asesoria.get("practica_nombre") or "").lower()
    if ojo_caso == "AO" and not modalidad:
        if any(k in nom for k in ("catarata", "faco", "lio", "vitrec", "glaucoma", "trabecu")):
            modalidad = "escalonada"
        else:
            modalidad = "simultanea"

    es_bilateral = (ojo_caso == "AO") or (modalidad in ("escalonada", "simultanea"))
    es_escalonada = (ojo_caso == "AO" and modalidad == "escalonada")
    orden = meta_bilateral.get("orden") or asesoria.get("orden_ojos_escalonada") or "OD_primero"
    primer_ojo = "OI" if orden == "OI_primero" else "OD"
    segundo_ojo = "OD" if primer_ojo == "OI" else "OI"

    turnos_validos = [t for t in (turnos_no_cancelados or []) if isinstance(t, dict) and t.get("estado") != "cancelado"]
    turnos_activos = [
        t for t in turnos_validos
        if (t.get("estado") in ESTADOS_TURNO_ACTIVO_QX) and _turno_tiene_slot_completo(t)
    ]
    turnos_operados = [t for t in turnos_validos if t.get("estado") == "operado"]

    prog_b = chk.get("_progreso_bilateral") if isinstance(chk.get("_progreso_bilateral"), dict) else {}
    od_operado = bool(prog_b.get("od_operado")) or any((t.get("ojo") or "").upper() == "OD" for t in turnos_operados)
    oi_operado = bool(prog_b.get("oi_operado")) or any((t.get("ojo") or "").upper() == "OI" for t in turnos_operados)
    ao_operado = bool(prog_b.get("ambos_operados")) or any((t.get("ojo") or "").upper() == "AO" for t in turnos_operados)
    ambos_operados = (od_operado and oi_operado) or ao_operado

    ojos_operados: List[str] = []
    if od_operado or ao_operado:
        ojos_operados.append("OD")
    if oi_operado or ao_operado:
        ojos_operados.append("OI")

    ojos_con_turno_activo = set()
    for t in turnos_activos:
        tojo = str(t.get("ojo") or ojo_caso).upper().strip()
        if tojo == "AO":
            ojos_con_turno_activo.update(["OD", "OI"])
        elif tojo in ("OD", "OI"):
            ojos_con_turno_activo.add(tojo)

    if es_escalonada:
        ojos_cubiertos = set(ojos_operados) | ojos_con_turno_activo
        ojos_pendientes = [o for o in (primer_ojo, segundo_ojo) if o not in ojos_cubiertos]
        if len(ojos_cubiertos) >= 2:
            programacion_bilateral_estado = "completo"
        elif len(turnos_activos) >= 1:
            programacion_bilateral_estado = "parcial"
        else:
            programacion_bilateral_estado = "sin_turnos"
    else:
        if len(turnos_activos) >= 1 or len(turnos_operados) >= 1 or (not es_bilateral and bool(prog_b.get("od_operado") or prog_b.get("oi_operado"))):
            programacion_bilateral_estado = "completo"
            ojos_pendientes = []
        else:
            programacion_bilateral_estado = "sin_turnos"
            ojos_pendientes = [ojo_caso]

    return {
        "ojo_caso": ojo_caso,
        "modalidad": modalidad or ("simultanea" if es_bilateral else "unilateral"),
        "es_bilateral": es_bilateral,
        "es_escalonada": es_escalonada,
        "orden": orden,
        "primer_ojo": primer_ojo,
        "segundo_ojo": segundo_ojo,
        "turnos_activos": turnos_activos,
        "turnos_operados": turnos_operados,
        "od_operado": od_operado,
        "oi_operado": oi_operado,
        "ao_operado": ao_operado,
        "ambos_operados": ambos_operados,
        "ojos_operados": ojos_operados,
        "ojos_con_turno_activo": sorted(ojos_con_turno_activo),
        "ojos_pendientes": ojos_pendientes,
        "programacion_bilateral_estado": programacion_bilateral_estado,
    }


def resolver_estado_caso_quirurgico(
    asesoria: Dict[str, Any],
    turnos_no_cancelados: Optional[List[Dict[str, Any]]] = None,
    presupuesto_estado: Optional[str] = None,
    forzar_etapa_manual: Optional[str] = None,
) -> str:
    """
    Máquina de estados determinista para asesorias_quirurgicas:
    - 'programado' exige al menos 1 turno activo real en turnos_quirofano.
    - 'confirmado' agrupa casos listos para programar (fecha definitiva sin sala/hora,
      Obra Social sin presupuesto, retrocesos desde programado, o bilateral 1/2 operado sin 2do turno).
    """
    est_actual = str(asesoria.get("estado") or "en_asesoramiento").strip().lower()
    if forzar_etapa_manual in ESTADOS_TERMINALES_ASESORIA:
        return str(forzar_etapa_manual)
    if est_actual in ESTADOS_TERMINALES_ASESORIA and forzar_etapa_manual is None:
        return est_actual

    ctx = _resolver_contexto_bilateral(asesoria, turnos_no_cancelados)
    turnos_activos = ctx["turnos_activos"]
    turnos_operados = ctx["turnos_operados"]

    if ctx["es_bilateral"]:
        if ctx["ambos_operados"] and len(turnos_activos) == 0:
            return "operado"
    else:
        if len(turnos_operados) > 0 and len(turnos_activos) == 0:
            return "operado"

    if len(turnos_activos) > 0:
        return "programado"

    etapas_manuales_previas = {"nuevo", "derivado", "en_asesoramiento", "en_analisis", "presupuesto_enviado", "seguimiento"}
    if forzar_etapa_manual in etapas_manuales_previas:
        return str(forzar_etapa_manual)

    chk = asesoria.get("checklist_prequirurgico") or {}
    meta_b = chk.get("_meta_bilateral") if isinstance(chk, dict) and isinstance(chk.get("_meta_bilateral"), dict) else {}
    tiene_fecha_def = bool(asesoria.get("fecha_definitiva_cirugia") or meta_b.get("fecha_definitiva_2do_ojo"))
    p_aprobado = (str(presupuesto_estado or "").strip().lower() == "aprobado")
    estaba_en_qx = est_actual in ("confirmado", "programado", "en_espera", "pre_quirofano", "en_operacion")

    if tiene_fecha_def or p_aprobado or estaba_en_qx:
        try:
            _validar_lio_definido_para_confirmacion({**asesoria, "estado": "confirmado"})
            return "confirmado"
        except ValueError:
            return "en_analisis"

    if est_actual in ("programado", "en_espera", "pre_quirofano", "en_operacion"):
        return "confirmado"
    return est_actual


def crear_asesoria_quirurgica(payload: dict) -> Dict[str, Any]:
    """
    Crea un nuevo caso de asesoramiento quirúrgico para un paciente con su código institucional.
    """
    if not supabase:
        raise RuntimeError("Supabase no está conectado.")
    try:
        _validar_campos_obligatorios_asesoria(payload)
        paciente_id = payload.get("paciente_id")
        nuevo_codigo = generar_siguiente_codigo_caso()
        
        chk_init = payload.get("checklist_prequirurgico") or {}
        if not isinstance(chk_init, dict):
            chk_init = {}
        chk_init["_codigo_caso"] = nuevo_codigo
        _validar_lios_asignados_en_asesoria(
            payload.get("practica_codigo"),
            chk_init,
            presupuesto_id=payload.get("presupuesto_id"),
        )
        
        fecha_def_init = payload.get("fecha_definitiva_cirugia") or None
        estado_init = payload.get("estado") or "en_asesoramiento"
        if fecha_def_init and estado_init not in ("operado", "cancelado", "perdido", "descartado"):
            estado_init = "confirmado"

        datos = {
            "paciente_id": paciente_id,
            "codigo_caso": nuevo_codigo,
            "practica_codigo": payload.get("practica_codigo") or None,
            "practica_nombre": str(payload.get("practica_nombre")).strip(),
            "medico_derivador_id": int(payload.get("medico_derivador_id")) if payload.get("medico_derivador_id") else None,
            "medico_derivador_nombre": str(payload.get("medico_derivador_nombre")).strip(),
            "medico_derivador_matricula": payload.get("medico_derivador_matricula") or None,
            "medico_cirujano_id": int(payload.get("medico_cirujano_id")) if payload.get("medico_cirujano_id") else None,
            "medico_cirujano_nombre": str(payload.get("medico_cirujano_nombre")).strip(),
            "medico_cirujano_matricula": payload.get("medico_cirujano_matricula") or None,
            "cobertura_obra_social": payload.get("cobertura_obra_social") or None,
            "monto_extra": float(payload.get("monto_extra") or 0),
            "moneda_extra": (payload.get("moneda_extra") or "ARS").upper(),
            "monto_sena": float(payload.get("monto_sena") or 0),
            "estado_pago": payload.get("estado_pago") or "pendiente",
            "medio_pago": payload.get("medio_pago") or None,
            "presupuesto_id": payload.get("presupuesto_id") or None,
            "fecha_probable_cirugia": payload.get("fecha_probable_cirugia") or None,
            "fecha_definitiva_cirugia": fecha_def_init,
            "estado": estado_init,
            "ojo": payload.get("ojo") or "OD",
            "situacion_paciente": payload.get("situacion_paciente") or "",
            "checklist_prequirurgico": chk_init,
            "proxima_accion_fecha": payload.get("proxima_accion_fecha") or None,
            "proxima_accion_texto": payload.get("proxima_accion_texto") or None,
            "ultimo_contacto_at": payload.get("ultimo_contacto_at") or "now()",
            "seguimiento_auto_activo": payload.get("seguimiento_auto_activo", True),
            "seguimiento_etapa": payload.get("seguimiento_etapa", 0),
            "seguimiento_estado_actual": payload.get("seguimiento_estado_actual", "en_curso"),
            "snooze_hasta": payload.get("snooze_hasta") or None,
            "categoria_causa": payload.get("categoria_causa") or None,
            "motivo_demora": payload.get("motivo_demora") or None,
            "canal_resolucion": payload.get("canal_resolucion") or None
        }

        # Auto-programación de SLA si se crea en estado 'en_analisis' o 'presupuesto_enviado' sin fecha
        if datos.get("estado") in ["en_analisis", "presupuesto_enviado"] and not datos.get("proxima_accion_fecha"):
            try:
                from datetime import datetime, timezone, timedelta
                conf_auto = get_configuracion_automatismos()
                if conf_auto.get("recontacto_humano_en_analisis_activo", True):
                    plazo_dias = int(conf_auto.get("plazo_recontacto_analisis_dias") or 2)
                    fecha_sla = (datetime.now(timezone.utc) + timedelta(days=plazo_dias)).strftime("%Y-%m-%d")
                    datos["proxima_accion_fecha"] = fecha_sla
                    if not datos.get("proxima_accion_texto"):
                        datos["proxima_accion_texto"] = "Recontacto clínico y comercial (Caso en Análisis)"
                    if not datos.get("snooze_hasta"):
                        datos["snooze_hasta"] = fecha_sla
            except Exception as e_sla_c:
                logger.warning(f"Aviso al evaluar SLA de recontacto en crear_asesoria: {e_sla_c}")
        
        _validar_lio_definido_para_confirmacion(datos)
        resp = supabase.table("asesorias_quirurgicas").insert(datos).execute()
        if not resp.data:
            raise Exception("No se pudo crear la asesoría quirúrgica en Supabase.")
        caso_creado = resp.data[0]
        asesoria_id_c = caso_creado.get("id")
        meta_bil_c = chk_init.get("_meta_bilateral") if isinstance(chk_init.get("_meta_bilateral"), dict) else {}
        fecha_2_c = payload.get("fecha_definitiva_2do_ojo") or meta_bil_c.get("fecha_definitiva_2do_ojo")
        tiene_agenda_1 = bool(fecha_def_init and payload.get("quirofano_id") and payload.get("hora_inicio"))
        tiene_agenda_2 = bool(fecha_2_c and payload.get("quirofano_id_2do_ojo") and payload.get("hora_inicio_2do_ojo"))
        if asesoria_id_c and (tiene_agenda_1 or tiene_agenda_2):
            try:
                sincronizar_turno_quirofano_desde_asesoria(asesoria_id_c, payload, caso_creado)
                res_ev = evaluar_y_sincronizar_estado_caso_quirurgico(asesoria_id_c)
                if res_ev.get("estado"):
                    caso_creado["estado"] = res_ev["estado"]
                res_t = supabase.table("turnos_quirofano").select("*, quirofanos(nombre, codigo, color)").eq("asesoria_id", asesoria_id_c).neq("estado", "cancelado").execute()
                turnos_act = res_t.data or []
                caso_creado["turnos_activos"] = turnos_act
                caso_creado["turnos_quirofano"] = turnos_act
            except Exception as e_sq_c:
                logger.warning(f"Aviso al sincronizar turno al crear asesoría {asesoria_id_c}: {e_sq_c}")
        return caso_creado
    except Exception as e:
        logger.error(f"Error al crear asesoría quirúrgica: {e}")
        raise

def actualizar_asesoria_quirurgica(asesoria_id: str, payload: dict) -> Dict[str, Any]:
    """
    Actualiza el estado, fechas, condiciones o notas de un caso quirúrgico.
    """
    if not supabase:
        raise RuntimeError("Supabase no está conectado.")
    if es_borrador_o_nulo(asesoria_id):
        raise ValueError("El caso quirúrgico aún es un borrador temporal; guárdelo primero antes de actualizarlo.")
    try:
        datos = {}
        campos_permitidos = [
            "medico_derivador_id", "medico_derivador_nombre", "medico_derivador_matricula",
            "medico_cirujano_id", "medico_cirujano_nombre", "medico_cirujano_matricula",
            "practica_codigo", "practica_nombre", "cobertura_obra_social",
            "monto_extra", "moneda_extra", "monto_sena", "estado_pago", "medio_pago", "presupuesto_id",
            "fecha_probable_cirugia", "fecha_definitiva_cirugia", 
            "control_postop_24h", "control_postop_7d", "alta_medica_definitiva",
            "estado", "situacion_paciente", "motivo_cancelacion",
            "checklist_prequirurgico", "proxima_accion_fecha", "proxima_accion_texto", "ultimo_contacto_at",
            "ojo", "modalidad_bilateral",
            "seguimiento_auto_activo", "seguimiento_etapa", "seguimiento_ultimo_toque_at",
            "seguimiento_estado_actual", "snooze_hasta", "categoria_causa", "motivo_demora", "canal_resolucion"
        ]
        
        for k in campos_permitidos:
            if k in payload:
                val = payload[k]
                if k == "practica_nombre":
                    _validar_campos_obligatorios_asesoria(
                        {"practica_nombre": val},
                        validar_practica=True, validar_derivador=False, validar_cirujano=False
                    )
                    datos[k] = str(val).strip()
                elif k == "medico_derivador_nombre":
                    _validar_campos_obligatorios_asesoria(
                        {"medico_derivador_nombre": val},
                        validar_practica=False, validar_derivador=True, validar_cirujano=False
                    )
                    datos[k] = str(val).strip()
                elif k == "medico_cirujano_nombre":
                    _validar_campos_obligatorios_asesoria(
                        {"medico_cirujano_nombre": val},
                        validar_practica=False, validar_derivador=False, validar_cirujano=True
                    )
                    datos[k] = str(val).strip()
                elif k in ["medico_derivador_id", "medico_cirujano_id"]:
                    datos[k] = int(val) if val else None
                elif k in ["monto_extra", "monto_sena"]:
                    datos[k] = float(val) if val is not None and val != "" else 0.0
                elif k == "moneda_extra":
                    datos[k] = str(val).upper() if val else "ARS"
                elif k in ["control_postop_24h", "control_postop_7d", "alta_medica_definitiva"]:
                    datos[k] = bool(val)
                elif k in ["fecha_probable_cirugia", "fecha_definitiva_cirugia", "proxima_accion_fecha", "snooze_hasta", "seguimiento_ultimo_toque_at"]:
                    datos[k] = val if val else None
                elif k == "checklist_prequirurgico":
                    datos[k] = val if isinstance(val, dict) else {}
                else:
                    datos[k] = val

        # Obtener estado y fechas previas para detectar transiciones, retrocesos y cambios de fecha definitiva
        prev_row_estado: Dict[str, Any] = {}
        try:
            q_est = supabase.table("asesorias_quirurgicas").select(
                "estado, paciente_id, checklist_prequirurgico, fecha_definitiva_cirugia, ojo, modalidad_bilateral, practica_codigo, practica_nombre"
            ).eq("id", asesoria_id).limit(1).execute()
            prev_row_estado = q_est.data[0] if (q_est and q_est.data) else {}
        except Exception as e_prev_est:
            logger.warning(f"Aviso leyendo estado previo en asesoría {asesoria_id}, reintentando SELECT *: {e_prev_est}")
            try:
                q_est_fb = supabase.table("asesorias_quirurgicas").select("*").eq("id", asesoria_id).limit(1).execute()
                prev_row_estado = q_est_fb.data[0] if (q_est_fb and q_est_fb.data) else {}
            except Exception as e_prev_fb:
                logger.warning(f"Aviso en fallback SELECT * para asesoría {asesoria_id}: {e_prev_fb}")

        prev_est = prev_row_estado.get("estado")
        prev_chk = prev_row_estado.get("checklist_prequirurgico") or {}
        if not isinstance(prev_chk, dict):
            prev_chk = {}
        if "checklist_prequirurgico" in datos:
            _validar_lios_asignados_en_asesoria(
                datos.get("practica_codigo") or prev_row_estado.get("practica_codigo"),
                datos["checklist_prequirurgico"],
                chk_prev=prev_chk,
                practica_prev_codigo=prev_row_estado.get("practica_codigo"),
                presupuesto_id=datos.get("presupuesto_id"),
            )
            datos["checklist_prequirurgico"] = _proteger_y_reevaluar_checklist_lio(
                prev_chk,
                datos["checklist_prequirurgico"],
                {**prev_row_estado, **datos},
                permitir_sobrescribir=bool(payload.get("_permitir_sobrescribir_calculo_lio")),
            )
        prev_meta_b = prev_chk.get("_meta_bilateral") or {}
        if not isinstance(prev_meta_b, dict):
            prev_meta_b = {}

        # Transición automática a 'confirmado' al fijar fecha definitiva sin turno completo en quirófano
        fecha_def_nueva = datos.get("fecha_definitiva_cirugia")
        chk_nuevo = datos.get("checklist_prequirurgico") if isinstance(datos.get("checklist_prequirurgico"), dict) else prev_chk
        meta_b_nuevo = chk_nuevo.get("_meta_bilateral") if isinstance(chk_nuevo, dict) else {}
        if not isinstance(meta_b_nuevo, dict):
            meta_b_nuevo = {}
        fecha_def_2_nueva = payload.get("fecha_definitiva_2do_ojo") or meta_b_nuevo.get("fecha_definitiva_2do_ojo")

        estado_solicitado = datos.get("estado")
        if fecha_def_nueva and estado_solicitado not in ("cancelado", "operado", "perdido", "descartado") and prev_est not in ("operado", "cancelado", "perdido", "descartado"):
            if prev_est not in ("programado", "en_espera", "pre_quirofano", "en_operacion"):
                datos["estado"] = "confirmado"
        elif fecha_def_2_nueva and prev_est == "operado" and estado_solicitado not in ("cancelado", "operado", "perdido", "descartado"):
            prog_b_chk = (chk_nuevo.get("_progreso_bilateral") or {}) if isinstance(chk_nuevo, dict) else {}
            orden_b_chk = meta_b_nuevo.get("orden") or "OD_primero"
            segundo_operado = bool(prog_b_chk.get("od_operado")) if orden_b_chk == "OI_primero" else bool(prog_b_chk.get("oi_operado"))
            if not segundo_operado:
                datos["estado"] = "confirmado"
        elif "fecha_definitiva_cirugia" in payload and not fecha_def_nueva and not fecha_def_2_nueva:
            if prev_est == "programado" and (not estado_solicitado or estado_solicitado == "programado"):
                datos["estado"] = "confirmado"

        # Detectar si la asesoría retrocede desde 'programado'/'confirmado' hacia una etapa previa
        nuevo_est = datos.get("estado")
        retrocedio_desde_programado = False
        if nuevo_est and prev_est in ["programado", "confirmado"] and nuevo_est in [
            "nuevo", "en_asesoramiento", "en_analisis", "presupuesto_enviado", "seguimiento"
        ]:
            retrocedio_desde_programado = True
            if not payload.get("fecha_definitiva_cirugia"):
                datos["fecha_definitiva_cirugia"] = None
            chk_base = dict(datos.get("checklist_prequirurgico") or prev_chk or {})
            meta_b = dict(chk_base.get("_meta_bilateral") or {})
            prog_b = chk_base.get("_progreso_bilateral") or {}
            orden_b = meta_b.get("orden") or "OD_primero"
            segundo_ojo_operado = bool(prog_b.get("od_operado")) if orden_b == "OI_primero" else bool(prog_b.get("oi_operado"))
            if meta_b and not segundo_ojo_operado and not payload.get("fecha_definitiva_2do_ojo"):
                meta_b["fecha_definitiva_2do_ojo"] = None
                chk_base["_meta_bilateral"] = meta_b
                datos["checklist_prequirurgico"] = chk_base

        # Detectar cambio o limpieza de fecha definitiva (1er ojo / 2do ojo) para liberar turno asignado si no se envía sala/hora
        prev_f1_str = str(prev_row_estado.get("fecha_definitiva_cirugia") or "")[:10]
        new_f1_str = str(datos.get("fecha_definitiva_cirugia") or "")[:10] if "fecha_definitiva_cirugia" in datos else prev_f1_str
        fecha_1_cambio = ("fecha_definitiva_cirugia" in datos) and (new_f1_str != prev_f1_str)

        prev_f2_str = str(prev_meta_b.get("fecha_definitiva_2do_ojo") or "")[:10]
        if "fecha_definitiva_2do_ojo" in payload or ("checklist_prequirurgico" in datos and "_meta_bilateral" in chk_nuevo):
            new_f2_str = str(fecha_def_2_nueva or "")[:10]
            fecha_2_cambio = (new_f2_str != prev_f2_str)
        else:
            fecha_2_cambio = False

        # Auto-programación de SLA si el caso transiciona a 'en_analisis' o 'presupuesto_enviado'
        if nuevo_est in ["en_analisis", "presupuesto_enviado"]:
            try:
                from datetime import datetime, timezone, timedelta
                conf_auto = get_configuracion_automatismos()
                if conf_auto.get("recontacto_humano_en_analisis_activo", True):
                    tiene_fecha_en_payload = bool(datos.get("proxima_accion_fecha"))
                    if not tiene_fecha_en_payload:
                        # Verificar si la asesoría ya tiene una fecha futura programada
                        q_prev = supabase.table("asesorias_quirurgicas").select("proxima_accion_fecha, proxima_accion_texto, snooze_hasta").eq("id", asesoria_id).limit(1).execute()
                        prev_row = q_prev.data[0] if (q_prev.data and len(q_prev.data) > 0) else {}
                        fecha_existente = prev_row.get("proxima_accion_fecha")
                        hoy_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
                        if not fecha_existente or fecha_existente < hoy_str:
                            plazo_dias = int(conf_auto.get("plazo_recontacto_analisis_dias") or 2)
                            fecha_sla = (datetime.now(timezone.utc) + timedelta(days=plazo_dias)).strftime("%Y-%m-%d")
                            datos["proxima_accion_fecha"] = fecha_sla
                            if not datos.get("proxima_accion_texto"):
                                datos["proxima_accion_texto"] = "Recontacto clínico y comercial (Caso en Análisis)"
                            if not datos.get("snooze_hasta") and not prev_row.get("snooze_hasta"):
                                datos["snooze_hasta"] = fecha_sla
            except Exception as e_sla_upd:
                logger.warning(f"Aviso al evaluar SLA de recontacto en actualizar_asesoria {asesoria_id}: {e_sla_upd}")

        _validar_lio_definido_para_confirmacion({**prev_row_estado, **datos})
        datos["updated_at"] = "now()"
        
        resp = supabase.table("asesorias_quirurgicas").update(datos).eq("id", asesoria_id).execute()
        if not resp.data:
            raise Exception(f"No se encontró la asesoría {asesoria_id} para actualizar.")
        
        # 1. Cancelación o Cierre en cascada hacia turnos_quirofano
        if datos.get("estado") == "cancelado":
            try:
                supabase.table("turnos_quirofano").update({
                    "estado": "cancelado",
                    "llegada_at": None,
                    "ingreso_pre_quirofano_at": None,
                    "updated_at": "now()"
                }).eq("asesoria_id", asesoria_id).neq("estado", "operado").execute()
                logger.info(f"Turnos de quirófano cancelados automáticamente para asesoría cancelada {asesoria_id}")
            except Exception as e_c:
                logger.warning(f"Aviso al cancelar turnos de quirófano en cascada: {e_c}")
        elif retrocedio_desde_programado:
            try:
                res_t_act = supabase.table("turnos_quirofano") \
                    .select("id, fecha_cirugia, hora_inicio, ojo, estado") \
                    .eq("asesoria_id", asesoria_id) \
                    .in_("estado", ["programado", "en_espera", "pre_quirofano"]) \
                    .execute()
                turnos_a_liberar = res_t_act.data or []
                if turnos_a_liberar:
                    supabase.table("turnos_quirofano").update({
                        "estado": "cancelado",
                        "llegada_at": None,
                        "ingreso_pre_quirofano_at": None,
                        "observaciones": f"Turno liberado automáticamente al retroceder caso a '{nuevo_est}'.",
                        "updated_at": "now()"
                    }).eq("asesoria_id", asesoria_id).in_("estado", ["programado", "en_espera", "pre_quirofano"]).execute()
                    logger.info(f"Liberados {len(turnos_a_liberar)} turnos de quirófano al retroceder asesoría {asesoria_id} a '{nuevo_est}'.")
                    pac_id_ev = prev_row_estado.get("paciente_id") or (resp.data[0].get("paciente_id") if resp.data else None)
                    if pac_id_ev:
                        fechas_lib = ", ".join(f"{t.get('fecha_cirugia')} ({t.get('ojo') or 'Qx'})" for t in turnos_a_liberar)
                        supabase.table("asesoria_evoluciones").insert({
                            "asesoria_id": asesoria_id,
                            "paciente_id": pac_id_ev,
                            "usuario_nombre": payload.get("usuario_nombre") or "Sistema CRM (Pipeline Qx)",
                            "tipo_contacto": "interno",
                            "contenido": f"🔄 Caso retrocedido a etapa '{nuevo_est}'. Se liberaron los turnos de quirófano pendientes ({fechas_lib}).",
                            "fecha_contacto": "now()"
                        }).execute()
            except Exception as e_ret_lib:
                logger.warning(f"Aviso al liberar turnos tras retroceso de etapa en {asesoria_id}: {e_ret_lib}")
        elif datos.get("estado") == "operado":
            try:
                # Obtener la asesoría actual para chequear lateralidad
                as_actual = resp.data[0] if resp.data else {}
                ojo_as = (as_actual.get("ojo") or "").upper()
                es_bilat = (ojo_as == "AO") or (as_actual.get("modalidad_bilateral") in ["escalonada", "simultanea"])
                
                from datetime import datetime, timezone
                ahora_iso = datetime.now(timezone.utc).isoformat()
                
                if not es_bilat:
                    # En casos unilaterales, sincronizar el turno activo a operado
                    supabase.table("turnos_quirofano").update({
                        "estado": "operado",
                        "fin_cirugia_at": ahora_iso,
                        "updated_at": ahora_iso
                    }).eq("asesoria_id", asesoria_id).neq("estado", "cancelado").execute()
                    logger.info(f"Turno de quirófano unilateral sincronizado a 'operado' para asesoría cerrada {asesoria_id}")
                else:
                    # En casos bilaterales AO, NO cerrar en bloque turnos futuros;
                    # se preserva la independencia clínica de cada ojo y turno.
                    logger.info(f"Asesoría bilateral {asesoria_id} en 'operado': se preserva la independencia de cada turno.")
            except Exception as e_op_t:
                logger.warning(f"Aviso al actualizar turnos de quirófano a operado: {e_op_t}")

        # 2. Sincronizar hacia turnos de quirófano vinculados a esta asesoría
        if "practica_nombre" in datos or "practica_codigo" in datos or "medico_cirujano_nombre" in datos or "medico_cirujano_id" in datos or "ojo" in datos:
            upd_turno = {}
            if "practica_nombre" in datos and datos["practica_nombre"] and datos["practica_nombre"] != "Nueva Cirugía / Procedimiento":
                upd_turno["practica_nombre"] = datos["practica_nombre"]
            if "practica_codigo" in datos and datos["practica_codigo"]:
                upd_turno["practica_codigo"] = datos["practica_codigo"]
            if "medico_cirujano_nombre" in datos and datos["medico_cirujano_nombre"]:
                upd_turno["cirujano_nombre"] = datos["medico_cirujano_nombre"]
            if "medico_cirujano_id" in datos and datos["medico_cirujano_id"]:
                upd_turno["cirujano_id"] = datos["medico_cirujano_id"]
            if "ojo" in datos and datos["ojo"] and datos["ojo"] != "AO":
                upd_turno["ojo"] = datos["ojo"]
                
            if upd_turno:
                try:
                    supabase.table("turnos_quirofano").update(upd_turno).eq("asesoria_id", asesoria_id).neq("estado", "cancelado").execute()
                except Exception as e_t:
                    logger.warning(f"Aviso al sincronizar turno desde asesoría {asesoria_id}: {e_t}")

        # 2.b Liberar turnos previos si cambió/se limpió fecha definitiva sin asignar nueva sala/hora, o sincronizar si Quirófano envió sala/hora
        tiene_agenda_explicita_1 = bool(payload.get("quirofano_id") and payload.get("hora_inicio"))
        tiene_agenda_explicita_2 = bool(payload.get("quirofano_id_2do_ojo") and payload.get("hora_inicio_2do_ojo"))
        turnos_liberados_por_fecha = False

        if not retrocedio_desde_programado and datos.get("estado") != "cancelado" and (
            (fecha_1_cambio and not tiene_agenda_explicita_1) or (fecha_2_cambio and not tiene_agenda_explicita_2)
        ):
            try:
                as_actual_upd = resp.data[0] if resp.data else prev_row_estado
                ojo_as_upd = (as_actual_upd.get("ojo") or "OD").upper()
                chk_upd = as_actual_upd.get("checklist_prequirurgico") or {}
                meta_upd = chk_upd.get("_meta_bilateral") if isinstance(chk_upd, dict) else {}
                mod_upd = (meta_upd or {}).get("modalidad") or as_actual_upd.get("modalidad_bilateral")
                es_esc_upd = (ojo_as_upd == "AO" and str(mod_upd or "").lower() == "escalonada")

                ojos_a_liberar = []
                if es_esc_upd:
                    orden_upd = (meta_upd or {}).get("orden") or "OD_primero"
                    p1_ojo_upd = "OI" if orden_upd == "OI_primero" else "OD"
                    p2_ojo_upd = "OD" if p1_ojo_upd == "OI" else "OI"
                    if fecha_1_cambio and not tiene_agenda_explicita_1:
                        ojos_a_liberar.append(p1_ojo_upd)
                    if fecha_2_cambio and not tiene_agenda_explicita_2:
                        ojos_a_liberar.append(p2_ojo_upd)

                q_lib = supabase.table("turnos_quirofano") \
                    .select("id, ojo, fecha_cirugia, estado") \
                    .eq("asesoria_id", asesoria_id) \
                    .in_("estado", ["programado", "en_espera", "pre_quirofano"]) \
                    .execute()
                candidatos_lib = q_lib.data or []
                ids_a_cancelar = [
                    t["id"] for t in candidatos_lib
                    if (not es_esc_upd) or (t.get("ojo") in ojos_a_liberar)
                ]
                if ids_a_cancelar:
                    supabase.table("turnos_quirofano").update({
                        "estado": "cancelado",
                        "motivo_cancelacion": "reprogramado_asesoramiento",
                        "llegada_at": None,
                        "ingreso_pre_quirofano_at": None,
                        "observaciones": "Turno liberado por cambio de fecha definitiva en Asesoramiento.",
                        "updated_at": "now()"
                    }).in_("id", ids_a_cancelar).execute()
                    turnos_liberados_por_fecha = True
                    logger.info(f"Liberados {len(ids_a_cancelar)} turno(s) de quirófano por cambio de fecha en asesoría {asesoria_id}.")
            except Exception as e_lib_f:
                logger.warning(f"Aviso al liberar turno por cambio de fecha en asesoría {asesoria_id}: {e_lib_f}")

        if (not retrocedio_desde_programado and not turnos_liberados_por_fecha and datos.get("estado") != "cancelado" and any(k in payload for k in [
            "quirofano_id", "hora_inicio", "duracion_minutos", "cancelar_turno_1",
            "quirofano_id_2do_ojo", "hora_inicio_2do_ojo", "duracion_minutos_2do_ojo", "cancelar_turno_2",
            "modalidad_bilateral", "ojo"
        ])) or (tiene_agenda_explicita_1 or tiene_agenda_explicita_2):
            try:
                sincronizar_turno_quirofano_desde_asesoria(asesoria_id, payload, resp.data[0])
            except Exception as e_sq:
                logger.warning(f"Aviso al sincronizar turno de quirófano desde asesoría {asesoria_id}: {e_sq}")

        # Reconciliar estado autoritativo contra turnos reales en turnos_quirofano
        if datos.get("estado") not in ESTADOS_TERMINALES_ASESORIA:
            try:
                res_ev_upd = evaluar_y_sincronizar_estado_caso_quirurgico(
                    asesoria_id,
                    forzar_etapa_manual=datos.get("estado") if retrocedio_desde_programado else None,
                )
                if res_ev_upd.get("estado"):
                    datos["estado"] = res_ev_upd["estado"]
            except Exception as e_ev_u:
                logger.warning(f"Aviso reconciliando estado de asesoría {asesoria_id}: {e_ev_u}")

        # 3. Sincronizar automáticamente hacia la tabla presupuestos
        try:
            sincronizar_presupuesto_desde_caso_quirurgico(
                asesoria_id=asesoria_id,
                nuevo_estado_asesoria=datos.get("estado"),
                checklist=datos.get("checklist_prequirurgico"),
                origen="ACTUALIZACION_ASESORIA"
            )
        except Exception as e_sync:
            logger.warning(f"Aviso al sincronizar presupuesto desde asesoría {asesoria_id}: {e_sync}")

        # Cargar asesoría con turnos activos actualizados para respuesta atómica
        try:
            res_as = supabase.table("asesorias_quirurgicas").select("*").eq("id", asesoria_id).limit(1).execute()
            caso_res = res_as.data[0] if (res_as and res_as.data) else resp.data[0]
            res_t = supabase.table("turnos_quirofano").select("*, quirofanos(nombre, codigo, color)").eq("asesoria_id", asesoria_id).neq("estado", "cancelado").execute()
            turnos_act = res_t.data or []
            caso_res["turnos_activos"] = turnos_act
            caso_res["turnos_quirofano"] = turnos_act
            return caso_res
        except Exception as e_ret_t:
            logger.warning(f"Aviso enriqueciendo asesoría actualizada con turnos: {e_ret_t}")

        return resp.data[0]
    except Exception as e:
        logger.error(f"Error al actualizar asesoría quirúrgica {asesoria_id}: {e}")
        raise

def eliminar_asesoria_quirurgica(asesoria_id: str) -> bool:
    """
    Elimina un caso de asesoría quirúrgica y limpia sus turnos asociados.
    """
    if not supabase:
        return False
    try:
        try:
            supabase.table("turnos_quirofano").delete().eq("asesoria_id", asesoria_id).execute()
        except Exception as e_td:
            logger.warning(f"Aviso al limpiar turnos vinculados al eliminar asesoría {asesoria_id}: {e_td}")

        supabase.table("asesorias_quirurgicas").delete().eq("id", asesoria_id).execute()
        return True
    except Exception as e:
        logger.error(f"Error al eliminar asesoría quirúrgica {asesoria_id}: {e}")
        raise

# ====================================================================
# RECORDATORIO PREQUIRÚRGICO OFICIAL POR WHATSAPP (META UTILITY)
# ====================================================================

def get_datos_recordatorio_quirurgico(asesoria_id: str, ojo: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """
    Resuelve todos los datos requeridos para la plantilla de recordatorio prequirúrgico:
    1. Paciente (nombre y teléfono)
    2. Práctica quirúrgica (nombre, código, ojo, cirujano)
    3. Bilateralidad: Si es bilateral escalonada (AO en días separados), resuelve la secuencia
       del 1° y 2° ojo con sus respectivos turnos de quirófano, fechas, horarios y estados de confirmación.
    4. Preparación médica (desde nomenclador_practicas / plantillas_preparaciones)
    5. Listado de plantillas de WhatsApp registradas en Meta (whatsapp_templates) con su estado
    """
    if not supabase or not asesoria_id:
        return None
    try:
        # 1. Obtener asesoría con paciente y turnos
        resp = supabase.table("asesorias_quirurgicas") \
            .select("*, pacientes(*), turnos_quirofano(*, quirofanos(nombre, codigo, color))") \
            .eq("id", asesoria_id) \
            .limit(1) \
            .execute()

        casos = resp.data or []
        if not casos:
            return None
        caso = casos[0]

        # 2. Obtener datos del paciente
        paciente = caso.get("pacientes") or {}
        if not paciente and caso.get("paciente_id"):
            p_res = supabase.table("pacientes").select("*").eq("id", caso["paciente_id"]).limit(1).execute()
            if p_res.data:
                paciente = p_res.data[0]

        paciente_nombre = paciente.get("nombre") or ""
        telefono_paciente = paciente.get("telefono") or ""

        # Formatear nombre para saludo informal y cálido si es posible
        saludo_nombre = paciente_nombre
        if "," in paciente_nombre:
            partes = [p.strip() for p in paciente_nombre.split(",") if p.strip()]
            if len(partes) >= 2:
                saludo_nombre = partes[1].title()
            elif len(partes) == 1:
                saludo_nombre = partes[0].title()
        elif paciente_nombre:
            saludo_nombre = paciente_nombre.title()

        # 3. Datos de la cirugía base
        cirugia_nombre = caso.get("practica_nombre") or "Procedimiento Quirúrgico"
        ojo_caso = (caso.get("ojo") or "").upper()
        cirujano_nombre = caso.get("medico_cirujano_nombre") or ""

        # 4. Evaluar bilateralidad escalonada
        chk = caso.get("checklist_prequirurgico") or {}
        if not isinstance(chk, dict):
            chk = {}
        meta_bilateral = chk.get("_meta_bilateral") or {}
        if not isinstance(meta_bilateral, dict):
            meta_bilateral = {}

        modalidad = meta_bilateral.get("modalidad") or caso.get("modalidad_bilateral")
        es_bilateral_escalonada = (ojo_caso == "AO" and str(modalidad or "").lower() == "escalonada")

        # Helpers de formateo
        def _fmt_fecha(f_val: Optional[str]) -> str:
            if not f_val:
                return "Fecha a confirmar"
            if "-" in str(f_val):
                try:
                    from datetime import datetime
                    dt = datetime.strptime(str(f_val)[:10], "%Y-%m-%d")
                    dias = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]
                    meses = ["Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio", "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre"]
                    dia_semana = dias[dt.weekday()]
                    mes_nombre = meses[dt.month - 1]
                    return f"{dia_semana} {dt.day} de {mes_nombre} ({dt.strftime('%d/%m/%Y')})"
                except Exception:
                    return str(f_val)
            return str(f_val)

        def _fmt_hora(h_val: Optional[str]):
            if h_val:
                h_clean = str(h_val)[:5]
                try:
                    from datetime import datetime, timedelta
                    t_obj = datetime.strptime(h_clean, "%H:%M")
                    t_cit = t_obj - timedelta(minutes=40)
                    h_cit = t_cit.strftime("%H:%M")
                    return f"{h_cit} hs (Procedimiento {h_clean} hs)", h_clean, h_cit
                except Exception:
                    return f"{h_clean} hs", h_clean, h_clean
            return "", "", ""

        def _extraer_estado_rec(t_obj: Optional[Dict[str, Any]], chk_eye: Optional[Dict[str, Any]] = None):
            t_chk = (t_obj.get("checks_adicionales") or {}) if t_obj else {}
            if not isinstance(t_chk, dict):
                t_chk = {}
            a_chk = chk_eye or {}
            if not isinstance(a_chk, dict):
                a_chk = {}
            est = (
                t_chk.get("recordatorio_estado")
                or a_chk.get("estado")
                or ("enviado" if (t_chk.get("recordatorio_enviado") or a_chk.get("enviado_at")) else "pendiente")
            )
            return {
                "estado": est,
                "enviado_at": t_chk.get("recordatorio_fecha") or a_chk.get("enviado_at"),
                "respondido_at": t_chk.get("recordatorio_respondido_at") or a_chk.get("respondido_at"),
                "respuesta_texto": t_chk.get("recordatorio_respuesta_texto") or a_chk.get("respuesta_texto"),
                "template": t_chk.get("recordatorio_template") or a_chk.get("template")
            }

        def _describir_ojo(cod: Optional[str]) -> str:
            c = str(cod or "").strip().upper()
            if c == "OD":
                return "OJO DERECHO"
            elif c == "OI":
                return "OJO IZQUIERDO"
            elif c == "AO":
                return "AMBOS OJOS"
            return c

        def _formatear_cirugia_con_ojo_completo(base_nombre: str, cod_ojo: Optional[str]) -> str:
            import re
            base = str(base_nombre or "Cirugía Oftalmológica").strip()
            ojo_desc = _describir_ojo(cod_ojo)
            if not ojo_desc:
                return base

            # Limpiar sufijos previos al final como (OD), (OI), (AO), (OJO DERECHO), - OD, etc.
            base_limpia = re.sub(
                r"\s*(\((OD|OI|AO|OJO DERECHO|OJO IZQUIERDO|AMBOS OJOS)\)|-\s*(OD|OI|AO|OJO DERECHO|OJO IZQUIERDO|AMBOS OJOS))\s*$",
                "",
                base,
                flags=re.IGNORECASE
            ).strip()

            if ojo_desc in base_limpia.upper():
                return base_limpia

            return f"{base_limpia} ({ojo_desc})"

        # Turnos activos
        turnos = caso.get("turnos_quirofano") or []
        turnos_activos = [t for t in turnos if t.get("estado") != "cancelado"]
        turnos_activos.sort(key=lambda x: str(x.get("fecha_cirugia", "")))

        primer_ojo_info = None
        segundo_ojo_info = None
        seleccionado = None

        if es_bilateral_escalonada:
            orden = meta_bilateral.get("orden") or "OD_primero"
            primer_ojo = "OI" if orden == "OI_primero" else "OD"
            segundo_ojo = "OD" if primer_ojo == "OI" else "OI"

            fecha_1 = caso.get("fecha_definitiva_cirugia") or caso.get("fecha_probable_cirugia")
            fecha_2 = meta_bilateral.get("fecha_definitiva_2do_ojo") or meta_bilateral.get("fecha_probable_2do_ojo") or fecha_1

            # Emparejamiento posicional y cronológico riguroso (1° turno -> fecha_1/primer_ojo; 2° turno -> fecha_2/segundo_ojo)
            turnos_candidatos = sorted(turnos_activos, key=lambda x: (str(x.get("fecha_cirugia") or ""), str(x.get("hora_inicio") or "")))
            candidatos_pool = list(turnos_candidatos)

            turno_1 = None
            if fecha_1:
                for t in candidatos_pool:
                    if str(t.get("fecha_cirugia") or "") == str(fecha_1):
                        turno_1 = t
                        candidatos_pool.remove(t)
                        break
            if not turno_1 and candidatos_pool:
                turno_1 = candidatos_pool.pop(0)

            turno_2 = None
            if fecha_2:
                for t in candidatos_pool:
                    if str(t.get("fecha_cirugia") or "") == str(fecha_2):
                        turno_2 = t
                        candidatos_pool.remove(t)
                        break
            if not turno_2 and candidatos_pool:
                turno_2 = candidatos_pool.pop(0)

            # Saneamiento proactivo en BD si la lateralidad del turno físico difiere de la planificación quirúrgica
            if turno_1 and (turno_1.get("ojo") or "").upper() != primer_ojo:
                try:
                    supabase.table("turnos_quirofano").update({"ojo": primer_ojo, "updated_at": "now()"}).eq("id", turno_1["id"]).execute()
                    turno_1["ojo"] = primer_ojo
                except Exception as e_upd_o1:
                    logger.warning(f"Aviso actualizando lateralidad de turno 1 en recordatorio: {e_upd_o1}")

            if turno_2 and (turno_2.get("ojo") or "").upper() != segundo_ojo:
                try:
                    supabase.table("turnos_quirofano").update({"ojo": segundo_ojo, "updated_at": "now()"}).eq("id", turno_2["id"]).execute()
                    turno_2["ojo"] = segundo_ojo
                except Exception as e_upd_o2:
                    logger.warning(f"Aviso actualizando lateralidad de turno 2 en recordatorio: {e_upd_o2}")

            rec_qx = chk.get("_recordatorio_qx") or {}
            if not isinstance(rec_qx, dict):
                rec_qx = {}
            p1_chk = rec_qx.get("primer_ojo")
            p2_chk = rec_qx.get("segundo_ojo")

            p1_rec = _extraer_estado_rec(turno_1, p1_chk)
            p2_rec = _extraer_estado_rec(turno_2, p2_chk)

            f1_iso = (turno_1.get("fecha_cirugia") if turno_1 else None) or fecha_1
            h1_disp, h1_cir, h1_cit = _fmt_hora(turno_1.get("hora_inicio") if turno_1 else None)
            q1_nom = (turno_1.get("quirofanos") or {}).get("nombre") if (turno_1 and turno_1.get("quirofanos")) else "A confirmar por Quirófano"

            f2_iso = (turno_2.get("fecha_cirugia") if turno_2 else None) or fecha_2
            h2_disp, h2_cir, h2_cit = _fmt_hora(turno_2.get("hora_inicio") if turno_2 else None)
            q2_nom = (turno_2.get("quirofanos") or {}).get("nombre") if (turno_2 and turno_2.get("quirofanos")) else "A confirmar por Quirófano"

            p1_desc = _describir_ojo(primer_ojo)
            p2_desc = _describir_ojo(segundo_ojo)

            primer_ojo_info = {
                "turno_id": turno_1.get("id") if turno_1 else None,
                "ojo": primer_ojo,
                "ojo_label": f"1° Ojo ({p1_desc.title()})",
                "ojo_desc": f"1° Ojo a Operar ({p1_desc} - {primer_ojo})",
                "etapa": "1er_ojo",
                "cirugia": _formatear_cirugia_con_ojo_completo(cirugia_nombre, primer_ojo),
                "fecha": _fmt_fecha(f1_iso),
                "fecha_iso": str(f1_iso or ""),
                "hora": h1_disp,
                "hora_cirugia": h1_cir,
                "hora_citacion": h1_cit,
                "quirofano_nombre": q1_nom,
                "recordatorio_estado": p1_rec["estado"],
                "recordatorio_enviado_at": p1_rec["enviado_at"],
                "recordatorio_respondido_at": p1_rec["respondido_at"],
                "recordatorio_respuesta_texto": p1_rec["respuesta_texto"],
                "recordatorio_template": p1_rec["template"]
            }

            segundo_ojo_info = {
                "turno_id": turno_2.get("id") if turno_2 else None,
                "ojo": segundo_ojo,
                "ojo_label": f"2° Ojo ({p2_desc.title()})",
                "ojo_desc": f"2° Ojo a Operar ({p2_desc} - {segundo_ojo})",
                "etapa": "2do_ojo",
                "cirugia": _formatear_cirugia_con_ojo_completo(cirugia_nombre, segundo_ojo),
                "fecha": _fmt_fecha(f2_iso),
                "fecha_iso": str(f2_iso or ""),
                "hora": h2_disp,
                "hora_cirugia": h2_cir,
                "hora_citacion": h2_cit,
                "quirofano_nombre": q2_nom,
                "recordatorio_estado": p2_rec["estado"],
                "recordatorio_enviado_at": p2_rec["enviado_at"],
                "recordatorio_respondido_at": p2_rec["respondido_at"],
                "recordatorio_respuesta_texto": p2_rec["respuesta_texto"],
                "recordatorio_template": p2_rec["template"]
            }

            ojo_solicitado = (ojo or "").lower()
            if ojo_solicitado in ["segundo_ojo", "2do_ojo", segundo_ojo.lower()]:
                seleccionado = segundo_ojo_info
            else:
                seleccionado = primer_ojo_info
        else:
            # Caso Unilateral o Bilateral Simultáneo (1 solo acto)
            cirugia_completa = _formatear_cirugia_con_ojo_completo(cirugia_nombre, ojo_caso)
            ojo_desc_uni = _describir_ojo(ojo_caso)
            turno_elegido = turnos_activos[0] if turnos_activos else None
            fecha_cirugia = caso.get("fecha_definitiva_cirugia") or (turno_elegido.get("fecha_cirugia") if turno_elegido else None) or caso.get("fecha_probable_cirugia")
            hora_cirugia = turno_elegido.get("hora_inicio") if turno_elegido else None
            q_nom = (turno_elegido.get("quirofanos") or {}).get("nombre") if (turno_elegido and turno_elegido.get("quirofanos")) else "A confirmar por Quirófano"
            h_disp, h_cir, h_cit = _fmt_hora(hora_cirugia)

            rec_qx = chk.get("_recordatorio_qx") or {}
            rec_meta = _extraer_estado_rec(turno_elegido, rec_qx)

            seleccionado = {
                "turno_id": turno_elegido.get("id") if turno_elegido else None,
                "ojo": ojo_caso or "OD",
                "ojo_label": f"{ojo_desc_uni.title()} ({ojo_caso})" if ojo_caso else "Cirugía",
                "ojo_desc": f"Cirugía {ojo_desc_uni}" if ojo_desc_uni else "Cirugía Quirúrgica",
                "etapa": "unico",
                "cirugia": cirugia_completa,
                "fecha": _fmt_fecha(fecha_cirugia),
                "fecha_iso": str(fecha_cirugia or ""),
                "hora": h_disp,
                "hora_cirugia": h_cir,
                "hora_citacion": h_cit,
                "quirofano_nombre": q_nom,
                "recordatorio_estado": rec_meta["estado"],
                "recordatorio_enviado_at": rec_meta["enviado_at"],
                "recordatorio_respondido_at": rec_meta["respondido_at"],
                "recordatorio_respuesta_texto": rec_meta["respuesta_texto"],
                "recordatorio_template": rec_meta["template"]
            }

        # 5. Resolver preparación médica desde el nomenclador
        preparacion_texto = ""
        ayuno_horas = 8
        try:
            resumen_op = get_practica_resumen_operativo(caso.get("practica_codigo") or caso.get("practica_nombre"))
            if resumen_op:
                if resumen_op.get("texto_preparacion"):
                    preparacion_texto = resumen_op["texto_preparacion"]
                if resumen_op.get("ayuno_horas"):
                    ayuno_horas = resumen_op["ayuno_horas"]
        except Exception as e_prep:
            logger.warning(f"Aviso al obtener resumen operativo de práctica: {e_prep}")

        if preparacion_texto:
            preparacion_texto = (
                preparacion_texto
                .replace("{paciente}", saludo_nombre or paciente_nombre or "")
                .replace("{practica}", seleccionado["cirugia"] or "")
                .replace("{fecha_cirugia}", seleccionado["fecha"] or "")
                .replace("{fecha}", seleccionado["fecha"] or "")
            )
            lineas_prep = [l.strip() for l in preparacion_texto.splitlines() if l.strip()]
            if lineas_prep and any(w in lineas_prep[0].lower() for w in ["estimado", "para su cirugía", "para su cirugia", "hola"]):
                lineas_prep = lineas_prep[1:]
                preparacion_texto = "\n".join(lineas_prep)

        if not preparacion_texto:
            preparacion_texto = (
                f"- Ayuno de {ayuno_horas} horas de alimentos sólidos y líquidos.\n"
                f"- Concurrir con DNI, credencial médica y estudios prequirúrgicos solicitados.\n"
                f"- Asistir acompañado por un adulto responsable.\n"
                f"- Concurrir con ropa cómoda (camisa o prenda con botones al frente), sin maquillaje, alhajas ni esmalte de uñas."
            )

        # 6. Obtener plantillas registradas en Meta
        plantillas_list = []
        try:
            tpl_res = supabase.table("whatsapp_templates").select("id, name, category, status, body_text, buttons").execute()
            plantillas_list = tpl_res.data or []
        except Exception as e_tpl:
            logger.warning(f"Aviso al consultar plantillas whatsapp: {e_tpl}")

        return {
            "caso_id": caso.get("id"),
            "codigo_caso": caso.get("codigo_caso"),
            "paciente_id": caso.get("paciente_id"),
            "paciente_nombre": paciente_nombre,
            "saludo_nombre": saludo_nombre,
            "telefono": telefono_paciente,
            "cirugia": seleccionado["cirugia"],
            "cirujano_nombre": cirujano_nombre,
            "fecha": seleccionado["fecha"],
            "fecha_iso": seleccionado["fecha_iso"],
            "hora": seleccionado["hora"],
            "hora_cirugia": seleccionado["hora_cirugia"],
            "hora_citacion": seleccionado["hora_citacion"],
            "quirofano_nombre": seleccionado["quirofano_nombre"],
            "preparacion": preparacion_texto,
            "ayuno_horas": ayuno_horas,
            "turno_id": seleccionado["turno_id"],
            "ojo": seleccionado.get("ojo") or ojo_caso,
            "recordatorio_estado": seleccionado.get("recordatorio_estado") or "pendiente",
            "recordatorio_enviado_at": seleccionado.get("recordatorio_enviado_at"),
            "recordatorio_respondido_at": seleccionado.get("recordatorio_respondido_at"),
            "recordatorio_respuesta_texto": seleccionado.get("recordatorio_respuesta_texto"),
            "plantillas": plantillas_list,
            "plantilla_recomendada": "recordatorio_cirugia_preparacion_v1",
            "es_bilateral_escalonada": es_bilateral_escalonada,
            "primer_ojo": primer_ojo_info,
            "segundo_ojo": segundo_ojo_info,
            "whatsapp_mensaje_envio": (get_configuracion_quirofano() or {}).get("whatsapp_mensaje_envio"),
            "whatsapp_mensaje_confirmacion": (get_configuracion_quirofano() or {}).get("whatsapp_mensaje_confirmacion")
        }
    except Exception as e:
        logger.error(f"Error al obtener datos de recordatorio quirúrgico: {e}")
        return None

def registrar_envio_recordatorio_quirurgico(
    asesoria_id: str,
    paciente_id: str,
    telefono: str,
    template_name: str,
    variables: Dict[str, Any],
    wamid: Optional[str] = None,
    usuario_id: Optional[str] = None,
    usuario_nombre: Optional[str] = None,
    texto_renderizado: Optional[str] = None,
    turno_id: Optional[str] = None,
    ojo: Optional[str] = None
) -> bool:
    """
    Registra el impacto del envío del recordatorio quirúrgico en:
    - Ultimo contacto y checklist prequirúrgico en la asesoría (discriminando 1° y 2° ojo si es bilateral escalonada)
    - Nota de evolución cronológica formal del caso
    - Mensaje en la conversación de chat de WhatsApp del paciente
    - Check de recordatorio enviado en el turno de quirófano correspondiente
    """
    if not supabase:
        return False
    try:
        from datetime import datetime, timezone
        ahora_iso = datetime.now(timezone.utc).isoformat()

        # 1. Actualizar ultimo_contacto_at y checklist_prequirurgico en asesorías quirúrgicas
        try:
            caso_chk_res = supabase.table("asesorias_quirurgicas").select("ojo, checklist_prequirurgico").eq("id", asesoria_id).limit(1).execute()
            chk_pre = {}
            as_row = {}
            if caso_chk_res.data:
                as_row = caso_chk_res.data[0]
                if isinstance(as_row.get("checklist_prequirurgico"), dict):
                    chk_pre = dict(as_row["checklist_prequirurgico"])

            meta_bi = chk_pre.get("_meta_bilateral") or {}
            es_bi = (as_row.get("ojo") == "AO" and str(meta_bi.get("modalidad") or "").lower() == "escalonada")

            rec_item = {
                "estado": "enviado",
                "enviado_at": ahora_iso,
                "template": template_name,
                "telefono": telefono,
                "wamid": wamid,
                "turno_id": turno_id,
                "ojo": ojo
            }

            prev_rec = chk_pre.get("_recordatorio_qx") or {}
            if not isinstance(prev_rec, dict):
                prev_rec = {}

            if es_bi:
                p1_ojo = "OI" if meta_bi.get("orden") == "OI_primero" else "OD"
                p2_ojo = "OD" if p1_ojo == "OI" else "OI"

                stage_key = "segundo_ojo" if (ojo and (ojo.upper() == p2_ojo or ojo in ["segundo_ojo", "2do_ojo"])) else "primer_ojo"
                prev_rec["es_bilateral_escalonada"] = True
                prev_rec[stage_key] = rec_item

                p1_est = (prev_rec.get("primer_ojo") or {}).get("estado", "pendiente")
                p2_est = (prev_rec.get("segundo_ojo") or {}).get("estado", "pendiente")
                if p1_est == "confirmado" and p2_est == "confirmado":
                    prev_rec["estado"] = "ambos_confirmados"
                elif p1_est in ["enviado", "confirmado"] and p2_est in ["enviado", "confirmado"]:
                    prev_rec["estado"] = "ambos_enviados"
                else:
                    prev_rec["estado"] = "parcial_enviado"

                chk_pre["_recordatorio_qx"] = prev_rec
            else:
                chk_pre["_recordatorio_qx"] = rec_item

            supabase.table("asesorias_quirurgicas") \
                .update({
                    "ultimo_contacto_at": ahora_iso,
                    "checklist_prequirurgico": chk_pre
                }) \
                .eq("id", asesoria_id) \
                .execute()
        except Exception as e_ac:
            logger.warning(f"Error actualizando ultimo_contacto_at y checklist en asesoria {asesoria_id}: {e_ac}")

        # 2. Registrar evolución formal en la bitácora del caso
        cirugia_txt = variables.get("cirugia") or "Cirugía"
        fecha_txt = variables.get("fecha") or "Fecha programada"
        hora_txt = variables.get("hora") or "Horario programado"
        ojo_tag = f" ({ojo})" if ojo and ojo not in cirugia_txt else ""

        texto_evolucion = (
            f"Recordatorio prequirúrgico enviado por WhatsApp Oficial (Plantilla Meta UTILITY: '{template_name}').\n"
            f"• Procedimiento: {cirugia_txt}{ojo_tag}\n"
            f"• Fecha: {fecha_txt}\n"
            f"• Horario: {hora_txt}\n"
            f"• Teléfono de envío: {telefono}"
        )
        if wamid:
            texto_evolucion += f"\n• Meta WAMID: {wamid}"

        try:
            crear_evolucion_asesoria({
                "asesoria_id": asesoria_id,
                "paciente_id": paciente_id,
                "usuario_id": usuario_id,
                "usuario_nombre": usuario_nombre or "Asesora Quirúrgica",
                "tipo_contacto": "whatsapp",
                "contenido": texto_evolucion,
                "fecha_contacto": ahora_iso
            })
        except Exception as e_ev:
            logger.warning(f"Error creando evolución de asesoría para recordatorio: {e_ev}")

        # 3. Guardar en tabla mensajes de la conversación
        try:
            conv = get_or_create_conversacion(paciente_id)
            if conv and conv.get("id"):
                meta_extra = {
                    "tipo": "template",
                    "template_name": template_name,
                    "categoria": "UTILITY",
                    "wamid": wamid,
                    "variables": variables,
                    "provider": "meta_cloud_api",
                    "asesoria_id": asesoria_id,
                    "turno_id": turno_id,
                    "ojo": ojo
                }
                c_texto = texto_renderizado or f"[Plantilla WhatsApp Meta: {template_name}]\n{cirugia_txt}{ojo_tag} - {fecha_txt} - {hora_txt}"
                guardar_mensaje(
                    conversacion_id=conv["id"],
                    emisor="operador",
                    contenido=c_texto,
                    texto=c_texto,
                    metadata_json=meta_extra,
                    whatsapp_message_id=wamid
                )
        except Exception as e_msg:
            logger.warning(f"Error registrando mensaje de plantilla en conversación: {e_msg}")

        # 4. Actualizar checks_adicionales en turnos_quirofano
        try:
            if turno_id:
                t_res = supabase.table("turnos_quirofano").select("id, checks_adicionales").eq("id", turno_id).execute()
            elif ojo:
                t_res = supabase.table("turnos_quirofano").select("id, checks_adicionales").eq("asesoria_id", asesoria_id).eq("ojo", ojo).execute()
                if not t_res.data:
                    t_res = supabase.table("turnos_quirofano").select("id, checks_adicionales").eq("asesoria_id", asesoria_id).execute()
            else:
                t_res = supabase.table("turnos_quirofano").select("id, checks_adicionales").eq("asesoria_id", asesoria_id).execute()

            for t in (t_res.data or []):
                chk = t.get("checks_adicionales") or {}
                if not isinstance(chk, dict):
                    chk = {}
                chk["recordatorio_enviado"] = True
                chk["recordatorio_fecha"] = ahora_iso
                chk["recordatorio_template"] = template_name
                chk["recordatorio_estado"] = "enviado"
                chk["wamid"] = wamid
                if ojo:
                    chk["ojo"] = ojo
                supabase.table("turnos_quirofano").update({"checks_adicionales": chk, "updated_at": ahora_iso}).eq("id", t["id"]).execute()
        except Exception as e_chk:
            logger.warning(f"Aviso al actualizar checks de turno_quirofano: {e_chk}")

        return True
    except Exception as e:
        logger.error(f"Error general registrando impacto de recordatorio quirúrgico: {e}")
        return False


# ====================================================================
# CONSENTIMIENTO INFORMADO QUIRÚRGICO OFICIAL POR WHATSAPP (META CLOUD)
# ====================================================================

def get_datos_consentimiento_whatsapp(
    asesoria_id: Optional[str] = None,
    turno_id: Optional[str] = None,
    ojo: Optional[str] = None
) -> Optional[Dict[str, Any]]:
    """
    Resuelve todos los datos requeridos para la emisión y edición del Consentimiento Informado por WhatsApp:
    1. Si es bilateral escalonada, permite resolver los datos específicos por ojo ('OD', 'OI', 'primer_ojo', 'segundo_ojo').
    2. Aplica jerarquía de fecha y construye enlace de firma digital seguro.
    3. Evalúa estado de la ventana de 24h de Meta y plantillas disponibles.
    """
    if not supabase:
        return None
    try:
        from app.services.urgencias_service import obtener_base_crm_url
        base_app_url = obtener_base_crm_url()
    except Exception:
        base_app_url = os.getenv("NEXT_PUBLIC_APP_URL") or os.getenv("APP_URL") or "https://crm-agentico-nube.vercel.app"

    try:
        turno = None
        caso = None
        paciente = None
        es_bilateral_escalonada = False
        primer_ojo_info = None
        segundo_ojo_info = None

        # 1. Resolver turno y asesoría según el origen
        if asesoria_id:
            info_dual = asegurar_turnos_para_consentimiento_asesoria(asesoria_id)
            es_bilateral_escalonada = info_dual.get("es_bilateral_escalonada", False)
            if es_bilateral_escalonada:
                primer_ojo_info = info_dual.get("primer_ojo")
                segundo_ojo_info = info_dual.get("segundo_ojo")

                # Si el usuario seleccionó un ojo específico
                ojo_req = (ojo or "").lower()
                p2_ojo = (segundo_ojo_info.get("ojo") if segundo_ojo_info else "OI").lower()
                if ojo_req in ["segundo_ojo", "2do_ojo", p2_ojo] and segundo_ojo_info and segundo_ojo_info.get("turno_id"):
                    turno = get_turno_quirofano_by_id(segundo_ojo_info["turno_id"])
                else:
                    p1_id = primer_ojo_info.get("turno_id") if primer_ojo_info else None
                    if p1_id:
                        turno = get_turno_quirofano_by_id(p1_id)
            else:
                try:
                    turno = asegurar_turno_para_consentimiento_asesoria(asesoria_id, ojo=ojo)
                except Exception as e_t:
                    logger.warning(f"Aviso asegurando turno para asesoria {asesoria_id}: {e_t}")

            res_c = supabase.table("asesorias_quirurgicas").select("*, pacientes(*)").eq("id", asesoria_id).limit(1).execute()
            if res_c.data:
                caso = res_c.data[0]
                paciente = caso.get("pacientes") or {}
        elif turno_id:
            res_t = supabase.table("turnos_quirofano").select("*, pacientes(*), quirofanos(nombre, codigo)").eq("id", turno_id).limit(1).execute()
            if res_t.data:
                turno = res_t.data[0]
                paciente = turno.get("pacientes") or {}
                if turno.get("asesoria_id"):
                    res_c = supabase.table("asesorias_quirurgicas").select("*, pacientes(*)").eq("id", turno["asesoria_id"]).limit(1).execute()
                    if res_c.data:
                        caso = res_c.data[0]
                        if not paciente:
                            paciente = caso.get("pacientes") or {}

        if not turno and not caso:
            return None

        # Si no hay turno aún pero existe asesoría, generar/leer consentimiento directo sobre asesorias_quirurgicas
        if not turno and caso:
            import secrets
            chk_c = caso.get("checklist_prequirurgico") or {}
            if not isinstance(chk_c, dict):
                chk_c = {}
            ojo_caso_raw = (caso.get("ojo") or "OD").upper()
            meta_bi_c = chk_c.get("_meta_bilateral") or {}
            es_esc_c = (ojo_caso_raw == "AO") and (str(meta_bi_c.get("modalidad") or "").lower() == "escalonada")
            orden_c = meta_bi_c.get("orden") or "OD_primero"
            p1_c = "OI" if orden_c == "OI_primero" else "OD"
            p2_c = "OD" if p1_c == "OI" else "OI"

            ojo_target = ojo_caso_raw
            fecha_target = caso.get("fecha_definitiva_cirugia") or caso.get("fecha_probable_cirugia")
            if es_esc_c:
                ojo_req_l = (ojo or "").lower()
                if ojo_req_l in ("segundo_ojo", "2do_ojo", p2_c.lower()):
                    ojo_target = p2_c
                    fecha_target = meta_bi_c.get("fecha_definitiva_2do_ojo") or meta_bi_c.get("fecha_probable_2do_ojo") or fecha_target
                else:
                    ojo_target = p1_c
                c_key = f"_consentimiento_qx_{ojo_target}"
            else:
                c_key = "_consentimiento_qx"

            c_obj = dict(chk_c.get(c_key) or {})
            tok = c_obj.get("token") or (caso.get("consentimiento_token") if c_key == "_consentimiento_qx" else None)
            if not tok:
                tok = secrets.token_urlsafe(24)
                c_obj["token"] = tok
                if not c_obj.get("estado"):
                    c_obj["estado"] = "pendiente_envio"
                chk_c[c_key] = c_obj
                try:
                    supabase.table("asesorias_quirurgicas").update({
                        "checklist_prequirurgico": chk_c,
                        "updated_at": "now()"
                    }).eq("id", caso["id"]).execute()
                except Exception:
                    pass

            turno = {
                "id": None,
                "asesoria_id": caso.get("id"),
                "paciente_id": caso.get("paciente_id"),
                "consentimiento_token": tok,
                "consentimiento_estado": c_obj.get("estado") or "pendiente_envio",
                "practica_nombre": caso.get("practica_nombre"),
                "practica_codigo": caso.get("practica_codigo"),
                "ojo": ojo_target,
                "es_bilateral_escalonada": es_esc_c,
                "cirujano_nombre": caso.get("medico_cirujano_nombre"),
                "fecha_cirugia": fecha_target,
                "hora_inicio": None,
                "quirofanos": {"nombre": "A confirmar por Quirófano"}
            }

        paciente_id = (paciente.get("id") if paciente else None) or (turno.get("paciente_id") if turno else None)
        paciente_nombre = (paciente.get("nombre") if paciente else "") or ""
        telefono_paciente = (paciente.get("telefono") if paciente else "") or ""

        # Saludo informal cálido
        saludo_nombre = paciente_nombre
        if "," in paciente_nombre:
            partes = [p.strip() for p in paciente_nombre.split(",") if p.strip()]
            if len(partes) >= 2:
                saludo_nombre = partes[1].title()
            elif len(partes) == 1:
                saludo_nombre = partes[0].title()
        elif paciente_nombre:
            saludo_nombre = paciente_nombre.title()

        # Token y Enlace de firma
        token = turno.get("consentimiento_token") if turno else None
        if not token:
            import secrets
            token = secrets.token_urlsafe(24)
            if turno and turno.get("id"):
                supabase.table("turnos_quirofano").update({"consentimiento_token": token, "updated_at": "now()"}).eq("id", turno["id"]).execute()
            elif caso and caso.get("id"):
                try:
                    supabase.table("asesorias_quirurgicas").update({"consentimiento_token": token, "updated_at": "now()"}).eq("id", caso["id"]).execute()
                except Exception:
                    pass
            if turno:
                turno["consentimiento_token"] = token
        
        enlace_firma = f"{base_app_url.rstrip('/')}/consentimiento/{token}"

        # 2. Fecha Quirúrgica
        fecha_cirugia = turno.get("fecha_cirugia") or (caso.get("fecha_definitiva_cirugia") if caso else None) or (caso.get("fecha_probable_cirugia") if caso else None)
        fecha_origen = "turno_quirofano"

        fecha_texto = str(fecha_cirugia or "")
        if fecha_cirugia and "-" in str(fecha_cirugia):
            try:
                from datetime import datetime
                dt = datetime.strptime(str(fecha_cirugia)[:10], "%Y-%m-%d")
                dias = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]
                meses = ["Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio", "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre"]
                dia_semana = dias[dt.weekday()]
                mes_nombre = meses[dt.month - 1]
                fecha_texto = f"{dia_semana} {dt.day} de {mes_nombre} ({dt.strftime('%d/%m/%Y')})"
            except Exception:
                fecha_texto = str(fecha_cirugia)

        # 3. Práctica, Ojo y Cirujano
        cirugia_nombre = turno.get("practica_nombre") or (caso.get("practica_nombre") if caso else None) or "Cirugía Oftalmológica"
        ojo_val = turno.get("ojo") or (caso.get("ojo") if caso else None) or "OD"
        
        if es_bilateral_escalonada:
            p1_ojo = (primer_ojo_info.get("ojo") if primer_ojo_info else "OD").upper()
            if ojo_val == p1_ojo:
                ojo_desc = f"1° Ojo a Operar: {'Ojo Derecho (OD)' if ojo_val == 'OD' else 'Ojo Izquierdo (OI)'}"
            else:
                ojo_desc = f"2° Ojo a Operar: {'Ojo Derecho (OD)' if ojo_val == 'OD' else 'Ojo Izquierdo (OI)'}"
        elif ojo_val == "AO":
            ojo_desc = "Ambos Ojos (AO) - En el Mismo Acto Quirúrgico"
        else:
            ojo_desc = "Ojo Derecho (OD)" if ojo_val == "OD" else "Ojo Izquierdo (OI)" if ojo_val == "OI" else ojo_val

        cirugia_completa = f"{cirugia_nombre} ({ojo_desc})"

        cirujano_nombre = turno.get("cirujano_nombre") or (caso.get("medico_cirujano_nombre") if caso else None) or "Médico Cirujano"
        quirofano_nombre = ((turno.get("quirofanos") or {}).get("nombre") if isinstance(turno.get("quirofanos"), dict) else None) or "A confirmar por Quirófano"
        hora_cirugia = str(turno.get("hora_inicio") or "")[:5] or "A confirmar"

        # 4. Estado de la Ventana de 24 horas de Meta
        is_window_open = False
        hours_left = 0
        minutes_left = 0
        try:
            window_info = check_patient_24h_window(paciente_id, telefono_paciente)
            is_window_open = bool(window_info.get("is_open", False))
            hours_left = window_info.get("hours_left", 0)
            minutes_left = window_info.get("minutes_left", 0)
        except Exception as e_win:
            logger.warning(f"Aviso consultando ventana 24h para consentimiento: {e_win}")

        # 5. Plantillas Meta disponibles
        plantillas_list = []
        try:
            tpl_res = supabase.table("whatsapp_templates").select("id, name, category, status, body_text, buttons").execute()
            plantillas_list = tpl_res.data or []
        except Exception as e_tpl:
            logger.warning(f"Aviso al consultar plantillas whatsapp: {e_tpl}")

        return {
            "caso_id": caso.get("id") if caso else turno.get("asesoria_id"),
            "turno_id": turno.get("id"),
            "token": token,
            "enlace_firma": enlace_firma,
            "paciente_id": paciente_id,
            "paciente_nombre": paciente_nombre,
            "saludo_nombre": saludo_nombre,
            "telefono": telefono_paciente,
            "cirugia": cirugia_completa,
            "cirugia_nombre_puro": cirugia_nombre,
            "ojo": ojo_val,
            "ojo_desc": ojo_desc,
            "cirujano_nombre": cirujano_nombre,
            "fecha": fecha_texto,
            "fecha_iso": str(fecha_cirugia or ""),
            "fecha_origen": fecha_origen,
            "hora": hora_cirugia,
            "quirofano_nombre": quirofano_nombre,
            "is_window_open": is_window_open,
            "window_hours_left": hours_left,
            "window_minutes_left": minutes_left,
            "plantillas": plantillas_list,
            "plantilla_recomendada": "consentimiento_informado_quirurgico_v1",
            "consentimiento_estado": turno.get("consentimiento_estado") or "pendiente_envio",
            "pdf_url": turno.get("consentimiento_pdf_url"),
            "es_bilateral_escalonada": es_bilateral_escalonada,
            "primer_ojo": primer_ojo_info,
            "segundo_ojo": segundo_ojo_info
        }
    except Exception as e:
        logger.error(f"Error al obtener datos de consentimiento whatsapp: {e}")
        return None


def registrar_envio_consentimiento_quirurgico(
    turno_id: Optional[str],
    asesoria_id: Optional[str],
    paciente_id: str,
    telefono: str,
    modo_envio: str,
    enlace_firma: str,
    token: str,
    template_name: Optional[str] = None,
    wamid: Optional[str] = None,
    usuario_nombre: Optional[str] = None,
    texto_renderizado: Optional[str] = None,
    en_espera_apertura: bool = False,
    ojo: Optional[str] = None
) -> bool:
    """
    Registra el impacto del envío del consentimiento en:
    - asesorias_quirurgicas.checklist_prequirurgico (fuente canónica por ojo)
    - turnos_quirofano (si existe turno asignado)
    - Bitácora de evolución clínica del caso
    - Conversación de chat de WhatsApp
    """
    if not supabase or (not turno_id and not asesoria_id):
        return False
    try:
        from datetime import datetime, timezone, timedelta
        ahora_utc = datetime.now(timezone.utc)
        ahora_iso = ahora_utc.isoformat()
        now_art_str = ahora_utc.astimezone(timezone(timedelta(hours=-3))).strftime("%d/%m/%Y %H:%M")

        nuevo_estado = "esperando_apertura" if en_espera_apertura else "enviado_whatsapp"

        # 1. Actualizar turnos_quirofano solo si existe turno real
        if turno_id:
            upd_turno = {
                "consentimiento_estado": "enviado_whatsapp",
                "consentimiento_enviado_at": ahora_iso,
                "updated_at": ahora_iso
            }
            supabase.table("turnos_quirofano").update(upd_turno).eq("id", turno_id).execute()

        # 2. Actualizar asesorias_quirurgicas (propiedad canónica única por ojo)
        if asesoria_id:
            try:
                caso_res = supabase.table("asesorias_quirurgicas").select("ojo, checklist_prequirurgico").eq("id", asesoria_id).limit(1).execute()
                row_as = caso_res.data[0] if caso_res.data else {}
                chk = dict(row_as.get("checklist_prequirurgico")) if isinstance(row_as.get("checklist_prequirurgico"), dict) else {}
                meta_bi = chk.get("_meta_bilateral") or {}
                es_esc = (str(row_as.get("ojo") or "").upper() == "AO") and (str(meta_bi.get("modalidad") or "").lower() == "escalonada")
                c_key = f"_consentimiento_qx_{ojo.upper()}" if (es_esc and ojo and ojo.upper() in ("OD", "OI")) else "_consentimiento_qx"
                c_prev = dict(chk.get(c_key) or {})
                c_prev.update({
                    "estado": nuevo_estado,
                    "enviado_at": ahora_iso,
                    "modo": modo_envio,
                    "template": template_name,
                    "enlace_firma": enlace_firma,
                    "token": token,
                    "wamid": wamid,
                    "ojo": (ojo.upper() if ojo else row_as.get("ojo") or "OD")
                })
                chk[c_key] = c_prev
                if c_key != "_consentimiento_qx":
                    chk["_consentimiento_qx"] = c_prev
                supabase.table("asesorias_quirurgicas").update({
                    "ultimo_contacto_at": ahora_iso,
                    "checklist_prequirurgico": chk,
                    "updated_at": ahora_iso
                }).eq("id", asesoria_id).execute()
            except Exception as e_as:
                logger.warning(f"Aviso actualizando checklist en asesoria {asesoria_id}: {e_as}")

        # 3. Evolución en la bitácora
        detalle_envio = (
            f"📲 Consentimiento Informado Quirúrgico enviado por WhatsApp ({modo_envio}).\n"
            f"• Enlace oficial de firma: {enlace_firma}\n"
            f"• Teléfono: {telefono}"
        )
        if en_espera_apertura:
            detalle_envio = (
                f"⏳ Plantilla de Apertura de WhatsApp ('{template_name}') enviada al paciente ({telefono}).\n"
                f"El enlace de firma ({enlace_firma}) se enviará automáticamente al recibir respuesta del paciente."
            )
        elif template_name:
            detalle_envio += f"\n• Plantilla Meta UTILITY: '{template_name}'"
        if wamid:
            detalle_envio += f"\n• WAMID: {wamid}"

        if asesoria_id:
            try:
                crear_evolucion_asesoria({
                    "asesoria_id": asesoria_id,
                    "paciente_id": paciente_id,
                    "usuario_nombre": usuario_nombre or "Asesora Quirúrgica",
                    "tipo_contacto": "whatsapp",
                    "contenido": detalle_envio,
                    "fecha_contacto": ahora_iso
                })
            except Exception as e_ev:
                logger.warning(f"Error creando evolución para consentimiento: {e_ev}")

        # 4. Guardar en tabla mensajes de la conversación
        try:
            conv = get_or_create_conversacion(paciente_id)
            if conv and conv.get("id"):
                meta_extra = {
                    "tipo": "template" if modo_envio == "template" else "text",
                    "template_name": template_name,
                    "wamid": wamid,
                    "provider": "meta_cloud_api",
                    "consentimiento_evento": nuevo_estado,
                    "token": token,
                    "enlace_firma": enlace_firma,
                    "turno_id": turno_id,
                    "asesoria_id": asesoria_id
                }
                if en_espera_apertura:
                    meta_extra["pending_consentimiento_delivery"] = {
                        "turno_id": turno_id,
                        "asesoria_id": asesoria_id,
                        "token": token,
                        "enlace_firma": enlace_firma,
                        "mensaje_preparado": texto_renderizado
                    }

                c_texto = texto_renderizado or detalle_envio
                guardar_mensaje(
                    conversacion_id=conv["id"],
                    emisor="operador",
                    contenido=c_texto,
                    texto=c_texto,
                    metadata_json=meta_extra,
                    whatsapp_message_id=wamid
                )
        except Exception as e_msg:
            logger.warning(f"Error registrando mensaje de consentimiento en conversación: {e_msg}")

        return True
    except Exception as e:
        logger.error(f"Error registrando envío de consentimiento quirúrgico: {e}")
        return False

# ====================================================================
# GESTIÓN INTEGRADA DE PRESUPUESTOS (NATIVO CRM)
# ====================================================================

def get_presupuestos_by_paciente(paciente_id: str) -> List[Dict[str, Any]]:
    """
    Retorna el historial de presupuestos emitidos a un paciente con sus ítems detallados.
    """
    if not supabase or not paciente_id:
        return []
    try:
        resp = supabase.table("presupuestos") \
            .select("""
                id,
                paciente_id,
                asesoria_id,
                estado,
                total,
                total_ars,
                total_usd,
                pdf_url,
                motivo_desistimiento,
                desestimado_at,
                desestimado_por,
                created_at,
                items_presupuesto (
                    *,
                    servicios_precios (
                        *
                    )
                ),
                asesorias_quirurgicas!presupuestos_asesoria_id_fkey (
                    practica_nombre,
                    practica_codigo
                )
            """) \
            .eq("paciente_id", paciente_id) \
            .order("created_at", desc=True) \
            .execute()
        return resp.data or []
    except Exception as e:
        logger.error(f"Error al obtener presupuestos del paciente {paciente_id}: {e}")
        return []

def cambiar_estado_presupuesto(
    presupuesto_id: str, 
    nuevo_estado: str, 
    asesoria_id: Optional[str] = None,
    motivo: Optional[str] = None,
    origen: str = "IA_WHATSAPP",
    categoria_objecion: Optional[str] = None,
    toque_resolucion: Optional[int] = None,
    canal_resolucion: Optional[str] = None
) -> Dict[str, Any]:
    """
    Actualiza el estado de un presupuesto ('borrador', 'enviado', 'aprobado', 'rechazado').
    Si el nuevo estado es 'aprobado' y está vinculado a una asesoría, sincroniza la etapa a 'confirmado'.
    Si el nuevo estado es 'rechazado' / 'desestimado', registra el motivo y pasa la asesoría a 'cancelado'.
    """
    if not supabase:
        raise RuntimeError("Supabase no está conectado.")
    try:
        estado_normalizado = "rechazado" if nuevo_estado in ["desestimado", "rechazado", "cancelado"] else nuevo_estado
        
        datos_update = {"estado": estado_normalizado}
        if categoria_objecion:
            datos_update["categoria_objecion"] = categoria_objecion
        if toque_resolucion is not None:
            datos_update["toque_resolucion"] = toque_resolucion
        if canal_resolucion:
            datos_update["canal_resolucion"] = canal_resolucion

        if estado_normalizado == "rechazado":
            datos_update["motivo_desistimiento"] = motivo or "Desistido por el paciente"
            datos_update["desestimado_at"] = "now()"
            datos_update["desestimado_por"] = origen
        elif estado_normalizado in ["aprobado", "operado"]:
            datos_update["motivo_desistimiento"] = None
            datos_update["desestimado_at"] = None
            datos_update["desestimado_por"] = None

        resp = supabase.table("presupuestos") \
            .update(datos_update) \
            .eq("id", presupuesto_id) \
            .execute()
            
        if not resp.data:
            fetch_resp = supabase.table("presupuestos").select("*").eq("id", presupuesto_id).execute()
            if not fetch_resp.data:
                raise Exception(f"No se encontró el presupuesto {presupuesto_id}.")
            presupuesto = fetch_resp.data[0]
        else:
            presupuesto = resp.data[0]
        
        # Sincronizar asesoría quirúrgica vinculada
        target_asesoria_id = asesoria_id or presupuesto.get("asesoria_id")

        # Si no tiene asesoría asociada directa, buscar si el paciente tiene un caso quirúrgico en proceso
        if not target_asesoria_id and presupuesto.get("paciente_id"):
            try:
                p_as = supabase.table("asesorias_quirurgicas") \
                    .select("id, estado") \
                    .eq("paciente_id", presupuesto["paciente_id"]) \
                    .in_("estado", ["en_analisis", "en_asesoramiento", "derivado", "confirmado", "programado", "operado"]) \
                    .order("created_at", desc=True) \
                    .limit(1) \
                    .execute()
                if p_as.data:
                    target_asesoria_id = p_as.data[0]["id"]
                    supabase.table("presupuestos").update({"asesoria_id": target_asesoria_id}).eq("id", presupuesto_id).execute()
                    logger.info(f"Presupuesto {presupuesto_id} auto-vinculado a asesoría activa {target_asesoria_id} del paciente.")
            except Exception as as_err:
                logger.warning(f"Error auto-vinculando asesoría activa a presupuesto {presupuesto_id}: {as_err}")

        if target_asesoria_id:
            if estado_normalizado == "operado":
                supabase.table("asesorias_quirurgicas") \
                    .update({
                        "estado": "operado",
                        "presupuesto_id": presupuesto_id,
                        "updated_at": "now()"
                    }) \
                    .eq("id", target_asesoria_id) \
                    .execute()
            elif estado_normalizado == "aprobado":
                # a & b) Hidratar _lio_seleccion desde items_presupuesto si hace falta y evaluar gate LIO antes de confirmar
                curr_checklist = {}
                as_curr = None
                as_curr_row = {}
                lectura_as_ok = False
                try:
                    as_curr = (
                        supabase.table("asesorias_quirurgicas")
                        .select("checklist_prequirurgico, paciente_id, practica_codigo, practica_nombre, ojo, modalidad_bilateral, estado")
                        .eq("id", target_asesoria_id)
                        .execute()
                    )
                    if as_curr and as_curr.data:
                        as_curr_row = as_curr.data[0]
                        curr_checklist = as_curr_row.get("checklist_prequirurgico") or {}
                        lectura_as_ok = True
                except Exception as chk_err:
                    logger.warning(f"Error leyendo checklist actual de asesoría {target_asesoria_id}, reintentando SELECT *: {chk_err}")
                    try:
                        as_curr = (
                            supabase.table("asesorias_quirurgicas")
                            .select("*")
                            .eq("id", target_asesoria_id)
                            .limit(1)
                            .execute()
                        )
                        if as_curr and as_curr.data:
                            as_curr_row = as_curr.data[0]
                            curr_checklist = as_curr_row.get("checklist_prequirurgico") or {}
                            lectura_as_ok = True
                    except Exception as chk_err_fb:
                        logger.error(f"Error crítico leyendo asesoría {target_asesoria_id} (fallback SELECT *): {chk_err_fb}")

                if not isinstance(curr_checklist, dict):
                    curr_checklist = {}
                curr_checklist = dict(curr_checklist)
                if lectura_as_ok:
                    curr_checklist["presupuesto_aceptado"] = True

                sel_actual = curr_checklist.get("_lio_seleccion") if lectura_as_ok else None
                if lectura_as_ok and (not isinstance(sel_actual, dict) or str(sel_actual.get("estado") or "a_definir").strip().lower() == "a_definir"):
                    try:
                        p_items = (
                            supabase.table("items_presupuesto")
                            .select("id, servicio_id, codigo, nombre_prestacion, cantidad")
                            .eq("presupuesto_id", presupuesto_id)
                            .execute()
                            .data
                            or []
                        )
                        lios_catalogo = obtener_lios_comerciales()
                        lio_items_ppto = []
                        for pit in p_items:
                            match_com = next(
                                (
                                    c for c in lios_catalogo
                                    if _coincide_lio_comercial(c, pit.get("servicio_id"), pit.get("codigo"), pit.get("nombre_prestacion"))
                                ),
                                None,
                            )
                            if match_com:
                                lio_items_ppto.append(match_com)

                        ojo_caso = str(as_curr_row.get("ojo") or "OD").strip().upper()
                        base_sel = dict(sel_actual) if isinstance(sel_actual, dict) else {}
                        if len(lio_items_ppto) == 1:
                            c1 = lio_items_ppto[0]
                            curr_checklist["_lio_seleccion"] = {
                                **base_sel,
                                "estado": "confirmado",
                                "modalidad_ojo": "mismo_lente",
                                "modalidad_bilateral": "mismo_lente",
                                "lente_id": c1.get("id"),
                                "lente_codigo": c1.get("codigo"),
                                "lente_nombre": c1.get("nombre"),
                                "lente_od": c1.get("nombre"),
                                "lente_od_id": c1.get("id"),
                                "lente_od_codigo": c1.get("codigo"),
                                "lente_oi": c1.get("nombre"),
                                "lente_oi_id": c1.get("id"),
                                "lente_oi_codigo": c1.get("codigo"),
                            }
                        elif len(lio_items_ppto) >= 2 and ojo_caso == "AO":
                            c1, c2 = lio_items_ppto[0], lio_items_ppto[1]
                            curr_checklist["_lio_seleccion"] = {
                                **base_sel,
                                "estado": "confirmado",
                                "modalidad_ojo": "diferenciado",
                                "modalidad_bilateral": "diferenciado",
                                "lente_od": c1.get("nombre"),
                                "lente_od_id": c1.get("id"),
                                "lente_od_codigo": c1.get("codigo"),
                                "lente_oi": c2.get("nombre"),
                                "lente_oi_id": c2.get("id"),
                                "lente_oi_codigo": c2.get("codigo"),
                                "lente_nombre": c1.get("nombre"),
                                "lente_id": c1.get("id"),
                                "lente_codigo": c1.get("codigo"),
                            }
                    except Exception as e_hid_ppto:
                        logger.warning(f"Aviso hidratando LIO desde items_presupuesto ({presupuesto_id}): {e_hid_ppto}")

                puede_confirmar_as = True if lectura_as_ok else False
                if lectura_as_ok:
                    try:
                        _validar_lio_definido_para_confirmacion({
                            **as_curr_row,
                            "estado": "confirmado",
                            "checklist_prequirurgico": curr_checklist,
                        })
                    except ValueError:
                        puede_confirmar_as = False

                update_as_aprobado = {
                    "estado": "confirmado" if puede_confirmar_as else "en_analisis",
                    "presupuesto_id": presupuesto_id,
                    "monto_extra": float(presupuesto.get("total") or 0.0),
                    "canal_resolucion": canal_resolucion or ("whatsapp_bot" if origen == "IA_WHATSAPP" else "presencial"),
                    "updated_at": "now()"
                }
                if lectura_as_ok:
                    update_as_aprobado["checklist_prequirurgico"] = curr_checklist
                else:
                    logger.warning(f"Se omitió actualizar checklist_prequirurgico en asesoría {target_asesoria_id} porque falló la lectura previa (protección anti-sobrescritura).")
                from zoneinfo import ZoneInfo
                hoy_ar = datetime.now(ZoneInfo("America/Argentina/Buenos_Aires")).strftime("%Y-%m-%d")
                if puede_confirmar_as:
                    update_as_aprobado["seguimiento_auto_activo"] = False
                    update_as_aprobado["seguimiento_estado_actual"] = "convertido"
                    if not as_curr_row.get("fecha_definitiva_cirugia"):
                        update_as_aprobado["proxima_accion_fecha"] = hoy_ar
                        update_as_aprobado["proxima_accion_texto"] = "Presupuesto aprobado: coordinar fecha y turno Qx"
                else:
                    presupuesto["requiere_definir_lio"] = True
                    update_as_aprobado["proxima_accion_fecha"] = hoy_ar
                    update_as_aprobado["proxima_accion_texto"] = "Presupuesto aprobado: definir LIO comercial y fecha Qx"

                supabase.table("asesorias_quirurgicas") \
                    .update(update_as_aprobado) \
                    .eq("id", target_asesoria_id) \
                    .execute()

                # c) Registrar evolución clínica en asesoria_evoluciones (con deduplicación por ventana de 2 minutos)
                p_id = presupuesto.get("paciente_id") or (as_curr.data[0].get("paciente_id") if as_curr and as_curr.data else None)
                if p_id:
                    try:
                        prefix_id = str(presupuesto_id)[:8]
                        dos_min_atras = (datetime.now(timezone.utc) - timedelta(minutes=2)).isoformat()
                        check_ev = supabase.table("asesoria_evoluciones") \
                            .select("id") \
                            .eq("asesoria_id", target_asesoria_id) \
                            .ilike("contenido", f"%Presupuesto #{prefix_id}%aprobado%") \
                            .gte("created_at", dos_min_atras) \
                            .limit(1) \
                            .execute()
                        if not check_ev.data:
                            msg_estado = (
                                "Caso quirúrgico confirmado automáticamente."
                                if puede_confirmar_as
                                else "Presupuesto aceptado; permanece en 'En Análisis' hasta definir el LIO Comercial/Propuesto."
                            )
                            crear_evolucion_asesoria({
                                "asesoria_id": target_asesoria_id,
                                "paciente_id": p_id,
                                "usuario_nombre": "Asistente IA WhatsApp" if origen == "IA_WHATSAPP" else "Sistema CRM",
                                "tipo_contacto": "whatsapp" if origen == "IA_WHATSAPP" else "presencial",
                                "contenido": f"Presupuesto #{str(presupuesto_id)[:8]} aprobado ({origen}). {msg_estado}",
                                "fecha_contacto": "now()"
                            })
                        else:
                            logger.info(f"Evolución de aprobación para presupuesto #{prefix_id} ya registrada en los últimos 2 minutos. Omitiendo duplicado.")
                    except Exception as ev_err:
                        logger.warning(f"Error registrando evolución de asesoría tras aprobar presupuesto: {ev_err}")

            elif estado_normalizado == "enviado":
                supabase.table("asesorias_quirurgicas") \
                    .update({
                        "estado": "en_analisis",
                        "presupuesto_id": presupuesto_id,
                        "monto_extra": float(presupuesto.get("total") or 0.0),
                        "updated_at": "now()"
                    }) \
                    .eq("id", target_asesoria_id) \
                    .execute()

            elif estado_normalizado == "rechazado":
                update_as_cancel = {
                    "estado": "cancelado",
                    "motivo_cancelacion": motivo or "Presupuesto desistido / rechazado por el paciente",
                    "seguimiento_auto_activo": False,
                    "seguimiento_estado_actual": "desistido",
                    "canal_resolucion": canal_resolucion or ("whatsapp_bot" if origen == "IA_WHATSAPP" else "presencial"),
                    "updated_at": "now()"
                }
                if categoria_objecion:
                    update_as_cancel["categoria_causa"] = categoria_objecion
                if motivo:
                    update_as_cancel["motivo_demora"] = motivo

                supabase.table("asesorias_quirurgicas") \
                    .update(update_as_cancel) \
                    .eq("id", target_asesoria_id) \
                    .execute()

                # Registrar evolución clínica de desistimiento (con deduplicación por ventana de 2 minutos)
                p_id = presupuesto.get("paciente_id")
                if p_id:
                    try:
                        prefix_id = str(presupuesto_id)[:8]
                        dos_min_atras = (datetime.now(timezone.utc) - timedelta(minutes=2)).isoformat()
                        check_ev = supabase.table("asesoria_evoluciones") \
                            .select("id") \
                            .eq("asesoria_id", target_asesoria_id) \
                            .ilike("contenido", f"%Presupuesto #{prefix_id}%desestimado%") \
                            .gte("created_at", dos_min_atras) \
                            .limit(1) \
                            .execute()
                        if not check_ev.data:
                            crear_evolucion_asesoria({
                                "asesoria_id": target_asesoria_id,
                                "paciente_id": p_id,
                                "usuario_nombre": "Asistente IA WhatsApp" if origen == "IA_WHATSAPP" else "Sistema CRM",
                                "tipo_contacto": "whatsapp" if origen == "IA_WHATSAPP" else "presencial",
                                "contenido": f"Presupuesto #{str(presupuesto_id)[:8]} desestimado ({origen}). Motivo: {motivo or 'No especificado'}. Caso quirúrgico cancelado.",
                                "fecha_contacto": "now()"
                            })
                        else:
                            logger.info(f"Evolución de desistimiento para presupuesto #{prefix_id} ya registrada en los últimos 2 minutos. Omitiendo duplicado.")
                    except Exception as ev_err:
                        logger.warning(f"Error registrando evolución de asesoría tras rechazar presupuesto: {ev_err}")
                    
        return presupuesto
    except Exception as e:
        logger.error(f"Error al cambiar estado del presupuesto {presupuesto_id}: {e}")
        raise

def vincular_presupuesto_a_asesoria(presupuesto_id: str, asesoria_id: str) -> Dict[str, Any]:
    """
    Vincula bidireccionalmente un presupuesto existente con una asesoría quirúrgica.
    """
    if not supabase:
        raise RuntimeError("Supabase no está conectado.")
    try:
        # 1. Actualizar asesoria_id en el presupuesto
        p_resp = supabase.table("presupuestos").update({"asesoria_id": asesoria_id}).eq("id", presupuesto_id).execute()
        if not p_resp.data:
            raise Exception(f"No se encontró el presupuesto {presupuesto_id}.")
        pres = p_resp.data[0]
        
        # 2. Actualizar presupuesto_id y monto en la asesoría
        monto = float(pres.get("total_ars") or pres.get("total") or 0.0)
        moneda = "USD" if (pres.get("total_usd") and pres.get("total_usd") > 0) else "ARS"
        if moneda == "USD":
            monto = float(pres.get("total_usd") or 0.0)

        supabase.table("asesorias_quirurgicas").update({
            "presupuesto_id": presupuesto_id,
            "monto_extra": monto,
            "moneda_extra": moneda,
            "updated_at": "now()"
        }).eq("id", asesoria_id).execute()

        # Si la asesoría ya estaba en un estado quirúrgico avanzado, auto-aprobar el presupuesto vinculado
        sincronizar_presupuesto_desde_caso_quirurgico(asesoria_id=asesoria_id, origen="VINCULACION_PRESUPUESTO")

        return pres
    except Exception as e:
        logger.error(f"Error al vincular presupuesto {presupuesto_id} a asesoría {asesoria_id}: {e}")
        raise

def sincronizar_presupuesto_desde_caso_quirurgico(
    asesoria_id: str, 
    nuevo_estado_asesoria: Optional[str] = None, 
    checklist: Optional[Dict[str, Any]] = None,
    origen: str = "PIPELINE_QUIRURGICO"
) -> Optional[Dict[str, Any]]:
    """
    Sincroniza automáticamente el estado del presupuesto ('aprobado' o 'rechazado')
    cuando el caso quirúrgico avanza en el pipeline (confirmado, fecha_programada, programado, operado)
    o cuando se tilda 'presupuesto_aceptado' en el checklist prequirúrgico.
    Si el caso se cancela, transiciona los presupuestos no aprobados a 'rechazado'.
    """
    if not supabase or not asesoria_id:
        return None
    try:
        # 1. Obtener la asesoría
        res_a = supabase.table("asesorias_quirurgicas")\
            .select("id, paciente_id, estado, presupuesto_id, checklist_prequirurgico, fecha_definitiva_cirugia")\
            .eq("id", asesoria_id)\
            .limit(1)\
            .execute()
        if not res_a.data:
            return None
            
        asesoria = res_a.data[0]
        estado_caso = nuevo_estado_asesoria or asesoria.get("estado") or ""
        chk = checklist if checklist is not None else (asesoria.get("checklist_prequirurgico") or {})
        pres_aceptado_chk = bool(chk.get("presupuesto_aceptado"))
        pres_id = asesoria.get("presupuesto_id")
        paciente_id = asesoria.get("paciente_id")
        
        # 2. Si no hay presupuesto_id vinculado directo, verificar únicamente si existe un presupuesto emitido para esta asesoría
        if not pres_id and asesoria_id:
            try:
                # Buscar presupuesto que tenga asignada explícitamente esta asesoria_id
                r_p = supabase.table("presupuestos")\
                    .select("id, estado")\
                    .eq("asesoria_id", asesoria_id)\
                    .order("created_at", desc=True)\
                    .limit(1)\
                    .execute()
                if r_p.data:
                    pres_id = r_p.data[0]["id"]
                    supabase.table("asesorias_quirurgicas")\
                        .update({"presupuesto_id": pres_id, "updated_at": "now()"})\
                        .eq("id", asesoria_id)\
                        .execute()
                    logger.info(f"Presupuesto propio {pres_id} asociado con asesoría {asesoria_id}")
            except Exception as e_vinc:
                logger.warning(f"Aviso al verificar presupuesto propio de la asesoría: {e_vinc}")

        if not pres_id:
            # El caso no tiene cotización oficial propia: no sincronizar ni robar presupuestos ajenos del paciente
            return None

        # 3. Determinar transición según estado del caso quirúrgico
        r_curr = supabase.table("presupuestos").select("id, estado").eq("id", pres_id).limit(1).execute()
        estado_actual_pres = r_curr.data[0].get("estado") if r_curr.data else ""

        if estado_caso == "operado":
            if estado_actual_pres != "operado":
                supabase.table("presupuestos").update({
                    "estado": "operado",
                    "motivo_desistimiento": None,
                    "desestimado_at": None,
                    "desestimado_por": None
                }).eq("id", pres_id).execute()
                
                logger.info(f"Presupuesto {pres_id} auto-sincronizado a 'operado' desde asesoría {asesoria_id} ({origen})")
                
                # Registrar evolución clínica con deduplicación por ventana de 2 minutos
                if paciente_id:
                    try:
                        prefix_id = str(pres_id)[:8]
                        dos_min_atras = (datetime.now(timezone.utc) - timedelta(minutes=2)).isoformat()
                        check_ev = supabase.table("asesoria_evoluciones")\
                            .select("id")\
                            .eq("asesoria_id", asesoria_id)\
                            .ilike("contenido", f"%Presupuesto #{prefix_id}%operado%")\
                            .gte("created_at", dos_min_atras)\
                            .limit(1)\
                            .execute()
                        if not check_ev.data:
                            crear_evolucion_asesoria({
                                "asesoria_id": asesoria_id,
                                "paciente_id": paciente_id,
                                "usuario_nombre": "Sistema CRM (Pipeline Qx / Quirófano)",
                                "tipo_contacto": "interno",
                                "contenido": f"Presupuesto #{prefix_id} marcado como OPERADO automáticamente tras confirmarse la realización de la cirugía.",
                                "fecha_contacto": "now()"
                            })
                    except Exception as ev_err:
                        logger.warning(f"Aviso registrando evolución en sincronización de presupuesto operado: {ev_err}")
                return {"id": pres_id, "estado": "operado"}

        elif estado_caso in ["confirmado", "fecha_programada", "programado"] or pres_aceptado_chk or bool(asesoria.get("fecha_definitiva_cirugia")):
            # Solo actualizar a aprobado si no está ya en operado
            if estado_actual_pres not in ["aprobado", "operado"]:
                supabase.table("presupuestos").update({
                    "estado": "aprobado",
                    "motivo_desistimiento": None,
                    "desestimado_at": None,
                    "desestimado_por": None
                }).eq("id", pres_id).execute()
                
                logger.info(f"Presupuesto {pres_id} auto-sincronizado a 'aprobado' desde asesoría {asesoria_id} ({origen}, estado={estado_caso})")
                
                # Registrar evolución clínica con deduplicación por ventana de 2 minutos
                if paciente_id:
                    try:
                        prefix_id = str(pres_id)[:8]
                        dos_min_atras = (datetime.now(timezone.utc) - timedelta(minutes=2)).isoformat()
                        check_ev = supabase.table("asesoria_evoluciones")\
                            .select("id")\
                            .eq("asesoria_id", asesoria_id)\
                            .ilike("contenido", f"%Presupuesto #{prefix_id}%aprobado%")\
                            .gte("created_at", dos_min_atras)\
                            .limit(1)\
                            .execute()
                        if not check_ev.data:
                            crear_evolucion_asesoria({
                                "asesoria_id": asesoria_id,
                                "paciente_id": paciente_id,
                                "usuario_nombre": "Sistema CRM (Pipeline Qx)",
                                "tipo_contacto": "interno",
                                "contenido": f"Presupuesto #{prefix_id} marcado como APROBADO automáticamente tras avanzar caso quirúrgico a '{estado_caso}'.",
                                "fecha_contacto": "now()"
                            })
                    except Exception as ev_err:
                        logger.warning(f"Aviso registrando evolución en sincronización de presupuesto: {ev_err}")
                return {"id": pres_id, "estado": "aprobado"}

        elif estado_caso == "cancelado":
            if estado_actual_pres in ["enviado", "borrador"]:
                supabase.table("presupuestos").update({
                    "estado": "rechazado",
                    "motivo_desistimiento": "Caso quirúrgico cancelado/desestimado en el expediente",
                    "desestimado_at": "now()",
                    "desestimado_por": origen
                }).eq("id", pres_id).execute()
                logger.info(f"Presupuesto {pres_id} auto-sincronizado a 'rechazado' tras cancelar asesoría {asesoria_id}")
                return {"id": pres_id, "estado": "rechazado"}

        return None
    except Exception as e:
        logger.error(f"Error en sincronizar_presupuesto_desde_caso_quirurgico ({asesoria_id}): {e}")
        return None

def conciliar_estados_presupuestos_historicos() -> Dict[str, Any]:
    """
    Recorre los presupuestos históricos en estado 'enviado' o 'borrador'
    y los concilia automáticamente con las asesorías quirúrgicas y turnos de quirófano.
    Si el paciente ya tiene el caso confirmado, programado, operado, checklist aceptado
    o un turno quirúrgico agendado, actualiza el presupuesto a 'aprobado'.
    """
    if not supabase:
        raise RuntimeError("Supabase no está conectado.")
        
    try:
        # 1. Obtener presupuestos pendientes de aprobación
        r_pres = supabase.table("presupuestos")\
            .select("id, paciente_id, asesoria_id, estado, created_at, pacientes(id, nombre)")\
            .in_("estado", ["enviado", "borrador"])\
            .order("created_at", desc=True)\
            .execute()
            
        presupuestos_pendientes = r_pres.data or []
        total_evaluados = len(presupuestos_pendientes)
        conciliados = []
        
        for p in presupuestos_pendientes:
            p_id = p["id"]
            pac_id = p.get("paciente_id")
            as_id = p.get("asesoria_id")
            pac_nombre = (p.get("pacientes") or {}).get("nombre") or "Paciente"
            
            # Buscar asesoría asociada
            as_data = None
            if as_id:
                ra = supabase.table("asesorias_quirurgicas")\
                    .select("id, estado, fecha_definitiva_cirugia, checklist_prequirurgico, presupuesto_id")\
                    .eq("id", as_id)\
                    .limit(1)\
                    .execute()
                if ra.data:
                    as_data = ra.data[0]
            elif pac_id:
                # Buscar asesoría activa del paciente
                ra = supabase.table("asesorias_quirurgicas")\
                    .select("id, estado, fecha_definitiva_cirugia, checklist_prequirurgico, presupuesto_id")\
                    .eq("paciente_id", pac_id)\
                    .in_("estado", ["confirmado", "fecha_programada", "programado", "operado"])\
                    .order("created_at", desc=True)\
                    .limit(1)\
                    .execute()
                if ra.data:
                    as_data = ra.data[0]
                    # Vincular asesoria_id que faltaba
                    supabase.table("presupuestos").update({"asesoria_id": as_data["id"]}).eq("id", p_id).execute()
                    if not as_data.get("presupuesto_id"):
                        supabase.table("asesorias_quirurgicas").update({"presupuesto_id": p_id}).eq("id", as_data["id"]).execute()
            
            # Buscar turnos de quirófano activos del paciente
            t_data = []
            if pac_id:
                rt = supabase.table("turnos_quirofano")\
                    .select("id, estado, fecha_cirugia")\
                    .eq("paciente_id", pac_id)\
                    .neq("estado", "cancelado")\
                    .limit(1)\
                    .execute()
                t_data = rt.data or []
                
            motivo_aprobacion = None
            if as_data:
                chk = as_data.get("checklist_prequirurgico") or {}
                st_as = as_data.get("estado")
                f_def = as_data.get("fecha_definitiva_cirugia")
                if chk.get("presupuesto_aceptado") is True:
                    motivo_aprobacion = f"Checklist prequirúrgico 'presupuesto_aceptado' confirmado en caso #{as_data['id'][:8]}"
                elif st_as in ["confirmado", "fecha_programada", "programado", "operado"]:
                    motivo_aprobacion = f"Caso quirúrgico en etapa '{st_as}'" + (f" (Fecha: {f_def})" if f_def else "")
            
            if not motivo_aprobacion and t_data:
                t0 = t_data[0]
                motivo_aprobacion = f"Turno de quirófano programado para {t0.get('fecha_cirugia')} (Estado: {t0.get('estado')})"
                
            if motivo_aprobacion:
                nuevo_est_pres = "operado" if (as_data and as_data.get("estado") == "operado") else "aprobado"
                supabase.table("presupuestos").update({
                    "estado": nuevo_est_pres,
                    "motivo_desistimiento": None,
                    "desestimado_at": None,
                    "desestimado_por": None
                }).eq("id", p_id).execute()
                
                conciliados.append({
                    "presupuesto_id": p_id,
                    "paciente": pac_nombre,
                    "motivo": motivo_aprobacion,
                    "nuevo_estado": nuevo_est_pres
                })
                logger.info(f"Conciliado históricamente presupuesto {p_id} de {pac_nombre} a '{nuevo_est_pres}': {motivo_aprobacion}")
                
        return {
            "success": True,
            "total_evaluados": total_evaluados,
            "total_conciliados": len(conciliados),
            "conciliados": conciliados
        }
    except Exception as e:
        logger.error(f"Error en conciliar_estados_presupuestos_historicos: {e}")
        raise

def eliminar_presupuesto(presupuesto_id: str) -> bool:
    """
    Elimina un presupuesto y desvincula la referencia en asesorias_quirurgicas si estaba asociado.
    """
    if not supabase:
        return False
    try:
        # Desvincular de asesorias_quirurgicas
        supabase.table("asesorias_quirurgicas").update({"presupuesto_id": None, "updated_at": "now()"}).eq("presupuesto_id", presupuesto_id).execute()
        # Eliminar items del presupuesto
        supabase.table("items_presupuesto").delete().eq("presupuesto_id", presupuesto_id).execute()
        # Eliminar presupuesto
        resp = supabase.table("presupuestos").delete().eq("id", presupuesto_id).execute()
        return True
    except Exception as e:
        logger.error(f"Error al eliminar presupuesto {presupuesto_id}: {e}")
        raise

def crear_presupuesto_rapido(payload: dict) -> Dict[str, Any]:
    """
    Crea un presupuesto con ítems, calcula el total, genera el PDF membretado oficial y vincula al paciente/asesoría.
    """
    if not supabase:
        raise RuntimeError("Supabase no está conectado.")
    from app.services.pdf_service import generar_pdf_presupuesto
    import uuid
    
    try:
        paciente_id = payload["paciente_id"]
        asesoria_id = payload.get("asesoria_id")
        items_in = payload.get("items", [])
        moneda = payload.get("moneda", "ARS").upper()
        
        if not items_in:
            raise ValueError("El presupuesto debe contener al menos una prestación o ítem.")
            
        # 1. Obtener datos del paciente
        p_resp = supabase.table("pacientes").select("*").eq("id", paciente_id).execute()
        if not p_resp.data:
            raise Exception("Paciente no encontrado.")
        paciente = p_resp.data[0]
        
        # 2. Obtener o asegurar un servicio base para los items
        servicios_resp = supabase.table("servicios_precios").select("id, nombre_prestacion").limit(1).execute()
        default_servicio_id = servicios_resp.data[0]["id"] if servicios_resp.data else None
        
        # 3. Calcular totales independientes por moneda (cero mezcla ARS + USD)
        total_ars = 0.0
        total_usd = 0.0
        items_db = []
        items_para_pdf = []
        
        for idx, item in enumerate(items_in):
            en_conv = bool(item.get("en_convenio", False))
            cant = int(item.get("cantidad", 1))
            pu = 0.0 if en_conv else float(item.get("precio_unitario", 0.0))
            sub = 0.0 if en_conv else (cant * pu)
            item_moneda = str(item.get("moneda") or moneda).upper()
            
            if not en_conv:
                if item_moneda == "USD":
                    total_usd += sub
                else:
                    total_ars += sub
            
            nombre_item = item.get("nombre_prestacion") or item.get("nombre") or "Prestación Médica"
            codigo_item = str(item.get("codigo") or item.get("codigo_servicio") or f"PRACT-{idx+1}").strip().upper()
            
            # Códigos genéricos/manuales que nunca deben sobreescribir el catálogo de servicios
            codigos_genericos = {"EXTRA", "MANUAL", "QUIR-01", "PRAC", "S/C", "SC", "VARIOS", "OTRO", "OTRA"}
            es_manual = (codigo_item in codigos_genericos) or codigo_item.startswith("PRACT-") or codigo_item.startswith("PRAC-")
            
            srv_id = default_servicio_id
            try:
                if not es_manual:
                    # Si es un código oficial, consultar si ya existe para reusar su ID sin pisar el maestro
                    srv_existente = supabase.table("servicios_precios").select("id").eq("codigo", codigo_item).limit(1).execute()
                    if srv_existente.data:
                        srv_id = srv_existente.data[0]["id"]
                    else:
                        # Si no existe, crearlo como nueva prestación de catálogo
                        ins_srv = supabase.table("servicios_precios").insert({
                            "codigo": codigo_item,
                            "nombre_prestacion": nombre_item,
                            "precio": pu,
                            "moneda": item_moneda,
                            "activo": True
                        }).execute()
                        if ins_srv.data:
                            srv_id = ins_srv.data[0]["id"]
                else:
                    # Para ítems manuales o fuera de nomenclador, asociar al servicio base genérico si existe
                    srv_manual = supabase.table("servicios_precios").select("id").eq("codigo", "EXTRA").limit(1).execute()
                    if srv_manual.data:
                        srv_id = srv_manual.data[0]["id"]
            except Exception as srv_err:
                logger.warning(f"No se pudo resolver servicio {codigo_item}: {srv_err}")

            items_db.append({
                "servicio_id": srv_id,
                "codigo": codigo_item,
                "nombre_prestacion": nombre_item,
                "cantidad": cant,
                "precio_unitario": pu,
                "subtotal": sub,
                "moneda": item_moneda,
                "en_convenio": en_conv
            })
            
            items_para_pdf.append({
                "codigo": codigo_item,
                "nombre": nombre_item,
                "nombre_prestacion": nombre_item,
                "cantidad": cant,
                "precio_unitario": pu,
                "subtotal": sub,
                "moneda": item_moneda,
                "en_convenio": en_conv
            })
            
        presupuesto_id = str(uuid.uuid4())
        total_escalar = total_ars if total_ars > 0 else total_usd
        pdf_filename = f"presupuesto_{presupuesto_id}.pdf"
        pdf_url = f"/static/{pdf_filename}"
        
        # Resolver cobertura médica explícita o desde asesoría vinculada
        cobertura_in = payload.get("cobertura") or payload.get("obra_social")
        if not cobertura_in and asesoria_id:
            try:
                as_cob = supabase.table("asesorias_quirurgicas").select("cobertura_obra_social").eq("id", asesoria_id).limit(1).execute()
                if as_cob.data and as_cob.data[0].get("cobertura_obra_social"):
                    cobertura_in = as_cob.data[0]["cobertura_obra_social"]
            except Exception as e_cob:
                logger.warning(f"No se pudo consultar cobertura de asesoría {asesoria_id}: {e_cob}")

        if not cobertura_in:
            cobertura_in = paciente.get("obra_social") or "Particular"

        # Resolver fecha de emisión y validez comercial
        fecha_emision = payload.get("fecha_emision")
        validez_dias = payload.get("validez_dias") or 30
        try:
            validez_dias = int(validez_dias)
        except Exception:
            validez_dias = 30

        # 4. Insertar cabecera de presupuesto en Supabase (obtiene numero_presupuesto correlativo de la BD)
        pres_data = {
            "id": presupuesto_id,
            "paciente_id": paciente_id,
            "asesoria_id": asesoria_id or None,
            "cobertura": cobertura_in,
            "estado": payload.get("estado", "enviado"),
            "total": total_escalar,
            "total_ars": total_ars,
            "total_usd": total_usd,
            "validez_dias": validez_dias,
            "pdf_url": pdf_url
        }
        if fecha_emision:
            pres_data["fecha_emision"] = str(fecha_emision).strip()
        p_ins = supabase.table("presupuestos").insert(pres_data).execute()
        if not p_ins.data:
            raise Exception("No se pudo crear la cabecera del presupuesto.")
        presupuesto_db = p_ins.data[0]
            
        # 5. Generar PDF membretado oficial del CRM con número correlativo y totales discriminados
        pdf_dict = {
            "id": presupuesto_id,
            "numero_presupuesto": presupuesto_db.get("numero_presupuesto"),
            "total": total_escalar,
            "total_ars": total_ars,
            "total_usd": total_usd,
            "moneda": "USD" if (total_usd > 0 and total_ars == 0) else "ARS",
            "cobertura": cobertura_in,
            "created_at": presupuesto_db.get("created_at") or "now()",
            "fecha_emision": presupuesto_db.get("fecha_emision") or fecha_emision,
            "validez_dias": validez_dias
        }
        generar_pdf_presupuesto(pdf_dict, paciente, items_para_pdf)
            
        # 6. Insertar ítems
        for it in items_db:
            it["presupuesto_id"] = presupuesto_id
            if it["servicio_id"]:
                try:
                    supabase.table("items_presupuesto").insert(it).execute()
                except Exception as it_err:
                    logger.warning(f"No se pudo registrar item {it}: {it_err}")
                    
        # 7. Si hay asesoría vinculada o activa del paciente, actualizar presupuesto_id y monto_extra
        estado_asesoria_actual = None
        if not asesoria_id and paciente_id:
            try:
                p_as = supabase.table("asesorias_quirurgicas") \
                    .select("id, estado") \
                    .eq("paciente_id", paciente_id) \
                    .in_("estado", ["en_asesoramiento", "derivado", "en_analisis", "confirmado", "fecha_programada", "programado"]) \
                    .order("created_at", desc=True) \
                    .limit(1) \
                    .execute()
                if p_as.data:
                    asesoria_id = p_as.data[0]["id"]
                    estado_asesoria_actual = p_as.data[0]["estado"]
                    supabase.table("presupuestos").update({"asesoria_id": asesoria_id}).eq("id", presupuesto_id).execute()
                    logger.info(f"Presupuesto {presupuesto_id} auto-vinculado a asesoría activa {asesoria_id} ({estado_asesoria_actual}) en crear_presupuesto_rapido_crm.")
            except Exception as e_as:
                logger.warning(f"Error auto-vinculando asesoría activa en crear_presupuesto_rapido_crm: {e_as}")

        if asesoria_id:
            if not estado_asesoria_actual:
                try:
                    r_st = supabase.table("asesorias_quirurgicas").select("estado").eq("id", asesoria_id).limit(1).execute()
                    if r_st.data:
                        estado_asesoria_actual = r_st.data[0]["estado"]
                except Exception:
                    pass

            moneda_as = "USD" if (total_usd > 0 and total_ars == 0) else "ARS"
            monto_as = total_usd if moneda_as == "USD" else (total_ars if total_ars > 0 else total_escalar)
            upd_as = {
                "presupuesto_id": presupuesto_id,
                "monto_extra": monto_as,
                "moneda_extra": moneda_as,
                "updated_at": "now()"
            }
            # Solo si el caso estaba en etapas iniciales se pasa a en_analisis, preservando estados avanzados
            if estado_asesoria_actual in ["en_asesoramiento", "derivado"]:
                upd_as["estado"] = "en_analisis"

            supabase.table("asesorias_quirurgicas").update(upd_as).eq("id", asesoria_id).execute()

            # Si el caso ya estaba en estado avanzado (confirmado / programado), auto-aprobar el presupuesto
            if estado_asesoria_actual in ["confirmado", "fecha_programada", "programado", "operado"]:
                try:
                    sincronizar_presupuesto_desde_caso_quirurgico(asesoria_id=asesoria_id, origen="CREAR_PRESUPUESTO_CASO_AVANZADO")
                    pres_data["estado"] = "aprobado"
                except Exception as e_s:
                    logger.warning(f"Aviso auto-aprobando presupuesto en caso avanzado: {e_s}")
                
        return {
            "id": presupuesto_id,
            "numero_presupuesto": presupuesto_db.get("numero_presupuesto"),
            "paciente_id": paciente_id,
            "asesoria_id": asesoria_id,
            "estado": pres_data["estado"],
            "total": total_escalar,
            "total_ars": total_ars,
            "total_usd": total_usd,
            "pdf_url": pdf_url,
            "items": items_para_pdf,
            "items_presupuesto": items_para_pdf
        }
    except Exception as e:
        logger.error(f"Error al crear presupuesto rápido: {e}")
        raise

def actualizar_presupuesto_rapido(presupuesto_id: str, payload: dict) -> Dict[str, Any]:
    """
    Actualiza los ítems y totales de un presupuesto existente, regenera el PDF oficial con el mismo número correlativo,
    y sincroniza el monto y moneda en la asesoría quirúrgica vinculada.
    """
    if not supabase:
        raise RuntimeError("Supabase no está conectado.")
    from app.services.pdf_service import generar_pdf_presupuesto

    try:
        # 1. Obtener presupuesto actual
        p_curr = supabase.table("presupuestos").select("*").eq("id", presupuesto_id).execute()
        if not p_curr.data:
            raise Exception(f"No se encontró el presupuesto con ID {presupuesto_id}.")
        presupuesto_db = p_curr.data[0]

        paciente_id = payload.get("paciente_id") or presupuesto_db.get("paciente_id")
        asesoria_id = payload.get("asesoria_id") or presupuesto_db.get("asesoria_id")
        items_in = payload.get("items", [])
        moneda_base = payload.get("moneda", "ARS").upper()

        if not items_in:
            raise ValueError("El presupuesto debe contener al menos una prestación o ítem.")

        # 2. Obtener datos del paciente
        p_resp = supabase.table("pacientes").select("*").eq("id", paciente_id).execute()
        paciente = p_resp.data[0] if p_resp.data else {}

        # 3. Servicio base para items
        servicios_resp = supabase.table("servicios_precios").select("id, nombre_prestacion").limit(1).execute()
        default_servicio_id = servicios_resp.data[0]["id"] if servicios_resp.data else None

        # 4. Calcular totales independientes por moneda
        total_ars = 0.0
        total_usd = 0.0
        items_db = []
        items_para_pdf = []

        for idx, item in enumerate(items_in):
            en_conv = bool(item.get("en_convenio", False))
            cant = int(item.get("cantidad", 1))
            pu = 0.0 if en_conv else float(item.get("precio_unitario", 0.0))
            sub = 0.0 if en_conv else (cant * pu)
            item_moneda = str(item.get("moneda") or moneda_base).upper()

            if not en_conv:
                if item_moneda == "USD":
                    total_usd += sub
                else:
                    total_ars += sub

            nombre_item = item.get("nombre_prestacion") or item.get("nombre") or "Prestación Médica"
            codigo_item = str(item.get("codigo") or item.get("codigo_servicio") or f"PRACT-{idx+1}").strip().upper()

            # Códigos genéricos/manuales que nunca deben sobreescribir el catálogo de servicios
            codigos_genericos = {"EXTRA", "MANUAL", "QUIR-01", "PRAC", "S/C", "SC", "VARIOS", "OTRO", "OTRA"}
            es_manual = (codigo_item in codigos_genericos) or codigo_item.startswith("PRACT-") or codigo_item.startswith("PRAC-")

            srv_id = default_servicio_id
            try:
                if not es_manual:
                    srv_existente = supabase.table("servicios_precios").select("id").eq("codigo", codigo_item).limit(1).execute()
                    if srv_existente.data:
                        srv_id = srv_existente.data[0]["id"]
                    else:
                        ins_srv = supabase.table("servicios_precios").insert({
                            "codigo": codigo_item,
                            "nombre_prestacion": nombre_item,
                            "precio": pu,
                            "moneda": item_moneda,
                            "activo": True
                        }).execute()
                        if ins_srv.data:
                            srv_id = ins_srv.data[0]["id"]
                else:
                    srv_manual = supabase.table("servicios_precios").select("id").eq("codigo", "EXTRA").limit(1).execute()
                    if srv_manual.data:
                        srv_id = srv_manual.data[0]["id"]
            except Exception as srv_err:
                logger.warning(f"No se pudo resolver servicio {codigo_item} en actualización: {srv_err}")

            items_db.append({
                "servicio_id": srv_id,
                "codigo": codigo_item,
                "nombre_prestacion": nombre_item,
                "cantidad": cant,
                "precio_unitario": pu,
                "subtotal": sub,
                "moneda": item_moneda,
                "en_convenio": en_conv
            })

            items_para_pdf.append({
                "codigo": codigo_item,
                "nombre": nombre_item,
                "nombre_prestacion": nombre_item,
                "cantidad": cant,
                "precio_unitario": pu,
                "subtotal": sub,
                "moneda": item_moneda,
                "en_convenio": en_conv
            })

        total_escalar = total_ars if total_ars > 0 else total_usd
        pdf_filename = f"presupuesto_{presupuesto_id}.pdf"
        pdf_url = f"/static/{pdf_filename}"

        # Resolver cobertura médica
        cobertura_in = payload.get("cobertura") or payload.get("obra_social") or presupuesto_db.get("cobertura")
        if not cobertura_in and asesoria_id:
            try:
                as_cob = supabase.table("asesorias_quirurgicas").select("cobertura_obra_social").eq("id", asesoria_id).limit(1).execute()
                if as_cob.data and as_cob.data[0].get("cobertura_obra_social"):
                    cobertura_in = as_cob.data[0]["cobertura_obra_social"]
            except Exception:
                pass
        if not cobertura_in:
            cobertura_in = paciente.get("obra_social") or "Particular"

        # 5. Actualizar cabecera de presupuesto
        update_data = {
            "total": total_escalar,
            "total_ars": total_ars,
            "total_usd": total_usd,
            "cobertura": cobertura_in,
            "pdf_url": pdf_url,
            "updated_at": "now()"
        }
        if "estado" in payload and payload["estado"]:
            update_data["estado"] = payload["estado"]
        if asesoria_id:
            update_data["asesoria_id"] = asesoria_id
        if "fecha_emision" in payload and payload["fecha_emision"]:
            update_data["fecha_emision"] = str(payload["fecha_emision"]).strip()
        if "validez_dias" in payload and payload["validez_dias"]:
            try:
                update_data["validez_dias"] = int(payload["validez_dias"])
            except Exception:
                pass

        p_upd = supabase.table("presupuestos").update(update_data).eq("id", presupuesto_id).execute()
        if p_upd.data:
            presupuesto_db = p_upd.data[0]

        # 6. Reemplazar items en items_presupuesto
        supabase.table("items_presupuesto").delete().eq("presupuesto_id", presupuesto_id).execute()
        for it in items_db:
            it["presupuesto_id"] = presupuesto_id
            if it["servicio_id"]:
                try:
                    supabase.table("items_presupuesto").insert(it).execute()
                except Exception as it_err:
                    logger.warning(f"No se pudo registrar item {it} en actualización: {it_err}")

        # 7. Regenerar PDF membretado oficial preservando numero correlativo
        pdf_dict = {
            "id": presupuesto_id,
            "numero_presupuesto": presupuesto_db.get("numero_presupuesto"),
            "total": total_escalar,
            "total_ars": total_ars,
            "total_usd": total_usd,
            "moneda": "USD" if (total_usd > 0 and total_ars == 0) else "ARS",
            "cobertura": cobertura_in,
            "created_at": presupuesto_db.get("created_at") or "now()",
            "fecha_emision": presupuesto_db.get("fecha_emision"),
            "validez_dias": presupuesto_db.get("validez_dias") or 30
        }
        try:
            generar_pdf_presupuesto(pdf_dict, paciente, items_para_pdf)
        except Exception as pdf_err:
            logger.error(f"Error al regenerar PDF de presupuesto {presupuesto_id}: {pdf_err}")

        # 8. Sincronizar montos en la asesoría vinculada si correspondía
        if asesoria_id:
            try:
                moneda_as = "USD" if (total_usd > 0 and total_ars == 0) else "ARS"
                monto_as = total_usd if moneda_as == "USD" else (total_ars if total_ars > 0 else total_escalar)
                supabase.table("asesorias_quirurgicas") \
                    .update({
                        "monto_extra": monto_as,
                        "moneda_extra": moneda_as,
                        "updated_at": "now()"
                    }) \
                    .eq("id", asesoria_id) \
                    .execute()
            except Exception as e_as:
                logger.warning(f"Error sincronizando asesoría {asesoria_id} en actualizar_presupuesto_rapido: {e_as}")

        return {
            "id": presupuesto_id,
            "numero_presupuesto": presupuesto_db.get("numero_presupuesto"),
            "paciente_id": paciente_id,
            "asesoria_id": asesoria_id,
            "estado": presupuesto_db.get("estado"),
            "total": total_escalar,
            "total_ars": total_ars,
            "total_usd": total_usd,
            "pdf_url": pdf_url,
            "items": items_para_pdf,
            "items_presupuesto": items_para_pdf
        }
    except Exception as e:
        logger.error(f"Error al actualizar presupuesto rápido {presupuesto_id}: {e}")
        raise

def generar_mensaje_ameno_presupuesto(
    presupuesto: dict, 
    paciente: dict, 
    items: list, 
    clinica_config: Optional[dict] = None
) -> str:
    """
    Construye un mensaje de WhatsApp empático, cordial y estructurado con el resumen del presupuesto.
    """
    from app.services.config_service import load_settings
    settings = load_settings(force_refresh=True)
    plantilla = settings.get("plantilla_presupuesto", {})
    clinica = settings.get("clinica", {})
    
    nombre_paciente = (paciente.get("nombre") or "Estimado/a").strip().title()
    nombre_clinica = plantilla.get("nombre_institucion") or clinica.get("nombre") or "Centro Médico Nube"
    validez_dias = plantilla.get("validez_dias", 30)
    
    # Calcular totales
    total_ars = float(presupuesto.get("total_ars") or sum(float(it.get("subtotal") or 0.0) for it in items if str(it.get("moneda") or "").upper() == "ARS"))
    total_usd = float(presupuesto.get("total_usd") or sum(float(it.get("subtotal") or 0.0) for it in items if str(it.get("moneda") or "").upper() == "USD"))
    
    # Armar lista de prestaciones
    lineas_items = []
    for it in items:
        nom = it.get("nombre") or it.get("nombre_prestacion") or "Prestación Médica"
        cod = it.get("codigo") or it.get("codigo_servicio") or ""
        mon = str(it.get("moneda") or "ARS").upper()
        sub = float(it.get("subtotal") or it.get("precio_unitario") or 0.0)
        en_conv = bool(it.get("en_convenio", False))
        if en_conv:
            sub_str = "✅ *En convenio* (Cubierto por Cobertura Médica)"
        else:
            sub_str = f"USD {sub:,.2f}" if mon == "USD" else f"${sub:,.2f}"

        if cod:
            lineas_items.append(f"• *[{cod}]* {nom}: {sub_str}")
        else:
            lineas_items.append(f"• *{nom}*: {sub_str}")
            
    items_texto = "\n".join(lineas_items) if lineas_items else "• Prestaciones médicas detalladas en el archivo adjunto"
    
    # Armar sección de totales
    totales_lineas = []
    if total_ars > 0 and total_usd > 0:
        totales_lineas.append(f"🇦🇷 *Total en Pesos:* ${total_ars:,.2f} ARS")
        totales_lineas.append(f"🇺🇸 *Total en Dólares:* USD {total_usd:,.2f}")
    elif total_usd > 0:
        totales_lineas.append(f"🇺🇸 *Total en Dólares:* USD {total_usd:,.2f}")
    else:
        totales_lineas.append(f"🇦🇷 *Total en Pesos:* ${total_ars:,.2f} ARS")
        
    totales_texto = "\n".join(totales_lineas)
    
    mensaje = f"""¡Hola {nombre_paciente}! 👋 Esperamos que te encuentres muy bien.

Te compartimos adjunto tu *Presupuesto Médico Oficial* emitido por *{nombre_clinica}*.

📋 *Detalle de Prestaciones Cotizadas:*
{items_texto}

💰 *Monto Total Estimado:*
{totales_texto}

⏳ *Validez del presupuesto:* {validez_dias} días corridos.
💳 *Medios de pago:* Transferencia bancaria, Tarjetas de crédito/débito y Efectivo en administración.

Quedamos a tu entera disposición para resolver cualquier duda sobre el tratamiento o coordinar la reserva de tu turno/intervención. 🩺✨"""

    return mensaje.strip()

def generar_mensaje_seguimiento_presupuesto(
    presupuesto: dict,
    paciente: dict,
    items: list,
    tipo: str = "seguimiento"
) -> str:
    """
    Construye un mensaje de WhatsApp para el seguimiento comercial de un presupuesto ya emitido:
    - tipo == 'seguimiento': Seguimiento cordial a 3-5 días de emisión.
    - tipo == 'vencimiento': Recordatorio de próximo vencimiento / validez de aranceles.
    """
    from app.services.config_service import load_settings
    settings = load_settings(force_refresh=True)
    plantilla = settings.get("plantilla_presupuesto", {})
    clinica = settings.get("clinica", {})
    
    nombre_paciente = (paciente.get("nombre") or "Estimado/a").strip().title()
    nombre_clinica = plantilla.get("nombre_institucion") or clinica.get("nombre") or "Centro Médico Nube"
    
    nombres_items = [it.get("nombre") or it.get("nombre_prestacion") or "tratamiento" for it in items[:2]]
    items_resumen = ", ".join(nombres_items) if nombres_items else "procedimiento médico"
    if len(items) > 2:
        items_resumen += f" y {len(items)-2} prestación(es) más"
        
    if tipo == "vencimiento":
        return f"""¡Hola {nombre_paciente}! 👋 Te saludamos cordialmente desde *{nombre_clinica}*.

Nos ponemos en contacto para recordarte que tu *Presupuesto Médico Oficial* por *{items_resumen}* está próximo a cumplir su período de validez.

Si deseas coordinar la reserva de quirófano/turno o congelar los aranceles vigentes, avísanos por este medio para ayudarte con todos los detalles.

¡Quedamos a tu entera disposición! 🩺✨""".strip()
    else:
        return f"""¡Hola {nombre_paciente}! 👋 Esperamos que te encuentres muy bien.

Te escribimos desde *{nombre_clinica}* para consultarte si tuviste oportunidad de revisar el *Presupuesto Médico* que te enviamos recientemente por *{items_resumen}*.

Si tienes alguna duda médica, consulta sobre coberturas o formas de pago disponibles, estamos a tu disposición para asesorarte y acompañarte. 🩺✨""".strip()

def obtener_datos_duplicar_presupuesto(presupuesto_id: str) -> dict:
    """
    Obtiene la estructura completa de un presupuesto previo para clonarlo y cargarlo en el cotizador.
    """
    import uuid
    p_resp = supabase.table("presupuestos")\
        .select("*, pacientes(*), items_presupuesto(*, servicios_precios(*))")\
        .eq("id", presupuesto_id)\
        .execute()
    if not p_resp.data:
        raise ValueError("Presupuesto no encontrado")
    
    p = p_resp.data[0]
    pac = p.get("pacientes") or {}
    items_raw = p.get("items_presupuesto") or []
    
    items = []
    for it in items_raw:
        srv = it.get("servicios_precios") or {}
        items.append({
            "id": srv.get("id") or str(uuid.uuid4()),
            "codigo": it.get("codigo") or srv.get("codigo") or "PRACT",
            "nombre": it.get("nombre_prestacion") or it.get("nombre") or srv.get("nombre_prestacion") or "Prestación Médica",
            "cantidad": int(it.get("cantidad") or 1),
            "precio_unitario": float(it.get("precio_unitario") or 0.0),
            "moneda": str(it.get("moneda") or srv.get("moneda") or "ARS").upper(),
            "subtotal": float(it.get("subtotal") or 0.0),
            "en_convenio": bool(it.get("en_convenio", False))
        })
        
    return {
        "paciente": pac,
        "paciente_id": p.get("paciente_id"),
        "total_ars": float(p.get("total_ars") or 0.0),
        "total_usd": float(p.get("total_usd") or 0.0),
        "items": items
    }

def check_patient_24h_window(paciente_id: Optional[str], telefono: Optional[str] = None) -> Dict[str, Any]:
    """
    Evalúa si la ventana de 24 horas de Meta WhatsApp Cloud API está abierta para un paciente.
    """
    try:
        from datetime import datetime, timezone, timedelta
        
        conv_id = None
        if paciente_id:
            c_res = supabase.table("conversaciones").select("id").eq("paciente_id", paciente_id).limit(1).execute()
            if c_res.data and len(c_res.data) > 0:
                conv_id = c_res.data[0]["id"]
                
        if not conv_id and telefono:
            from app.services.phone_normalizer import normalize_phone_number
            clean_tel = normalize_phone_number(telefono)
            if clean_tel:
                p_res = supabase.table("pacientes").select("id").eq("telefono", clean_tel).limit(1).execute()
                if p_res.data and len(p_res.data) > 0:
                    c_res = supabase.table("conversaciones").select("id").eq("paciente_id", p_res.data[0]["id"]).limit(1).execute()
                    if c_res.data and len(c_res.data) > 0:
                        conv_id = c_res.data[0]["id"]

        if not conv_id:
            return {"is_open": False, "hours_left": 0, "minutes_left": 0, "status": "NO_CONVERSATION"}

        m_res = supabase.table("mensajes")\
            .select("created_at")\
            .eq("conversacion_id", conv_id)\
            .eq("emisor", "paciente")\
            .order("created_at", desc=True)\
            .limit(1)\
            .execute()

        if not m_res.data or len(m_res.data) == 0:
            return {"is_open": False, "hours_left": 0, "minutes_left": 0, "status": "NO_PATIENT_MESSAGES"}

        last_created_str = m_res.data[0]["created_at"]
        last_dt = datetime.fromisoformat(last_created_str.replace("Z", "+00:00"))
        now_dt = datetime.now(timezone.utc)
        elapsed = now_dt - last_dt
        twenty_four_hours = timedelta(hours=24)

        if elapsed >= twenty_four_hours:
            return {"is_open": False, "hours_left": 0, "minutes_left": 0, "status": "EXPIRED", "last_message_at": last_created_str}

        remaining = twenty_four_hours - elapsed
        hours_left = int(remaining.total_seconds() // 3600)
        minutes_left = int((remaining.total_seconds() % 3600) // 60)
        return {
            "is_open": True,
            "hours_left": hours_left,
            "minutes_left": minutes_left,
            "status": "OPEN",
            "last_message_at": last_created_str
        }
    except Exception as e:
        logger.warning(f"Error verificando ventana 24h para paciente {paciente_id}: {e}")
        return {"is_open": False, "hours_left": 0, "minutes_left": 0, "status": "ERROR"}

def enviar_presupuesto_por_whatsapp(
    presupuesto_id: str, 
    telefono_override: Optional[str] = None, 
    mensaje_custom: Optional[str] = None,
    modo: str = "auto",
    template_params: Optional[Dict[str, str]] = None,
    usuario_id: Optional[str] = None,
    usuario_nombre: Optional[str] = None
) -> Dict[str, Any]:
    """
    Envía el PDF de un presupuesto generado por WhatsApp junto con el mensaje protocolar ameno
    o mediante plantilla oficial homologada de Meta (Utility) si la ventana de 24 horas está cerrada.
    Actualiza el estado del presupuesto a 'enviado' y sincroniza el pipeline quirúrgico.
    """
    import os
    import asyncio
    from datetime import datetime, timezone
    from app.whatsapp import whatsapp_manager
    from app.services.phone_normalizer import normalize_phone_number
    from app.services.pdf_service import PDF_DIR
    
    # 1. Obtener presupuesto
    p_resp = supabase.table("presupuestos")\
        .select("*, pacientes(*), items_presupuesto(*, servicios_precios(*))")\
        .eq("id", presupuesto_id)\
        .execute()
        
    if not p_resp.data:
        raise ValueError(f"Presupuesto con ID {presupuesto_id} no encontrado.")
        
    presupuesto = p_resp.data[0]
    paciente = presupuesto.get("pacientes") or {}
    items_raw = presupuesto.get("items_presupuesto") or []
    
    items = []
    for it in items_raw:
        srv = it.get("servicios_precios") or {}
        srv_cod = it.get("codigo") or srv.get("codigo") or ""
        srv_nom = it.get("nombre_prestacion") or it.get("nombre") or srv.get("nombre_prestacion") or "Prestación Médica"
        
        # Detectar moneda real de la práctica
        it_moneda = it.get("moneda") or srv.get("moneda")
        codigos_genericos = {"EXTRA", "MANUAL", "QUIR-01", "PRAC", "S/C", "SC", "VARIOS", "OTRO", "OTRA"}
        if not it_moneda and srv_cod and srv_cod not in codigos_genericos and not srv_cod.startswith("PRACT-"):
            try:
                p_find = supabase.table("nomenclador_practicas")\
                    .select("nombre, categoria, nomencladores(moneda_default)")\
                    .eq("codigo", srv_cod)\
                    .limit(1)\
                    .execute()
                if p_find.data:
                    it_moneda = (p_find.data[0].get("nomencladores") or {}).get("moneda_default")
                    if not srv_nom or srv_nom == "Prestación Médica":
                        srv_nom = p_find.data[0].get("nombre") or srv_nom
            except Exception:
                pass
                
        if not it_moneda:
            it_moneda = "USD" if (float(presupuesto.get("total_usd") or 0) > 0 and float(it.get("precio_unitario") or 0) <= float(presupuesto.get("total_usd") or 0)) else "ARS"
                
        items.append({
            "codigo": srv_cod,
            "nombre": srv_nom,
            "precio_unitario": float(it.get("precio_unitario") or 0.0),
            "cantidad": int(it.get("cantidad") or 1),
            "subtotal": float(it.get("subtotal") or 0.0),
            "moneda": str(it_moneda).upper()
        })
        
    # 2. Resolver teléfono y mensaje
    raw_tel = telefono_override or paciente.get("telefono") or ""
    clean_phone = normalize_phone_number(raw_tel)
    if not clean_phone:
        raise ValueError("El paciente no tiene un número de teléfono válido registrado para WhatsApp.")
        
    mensaje_final = mensaje_custom or generar_mensaje_ameno_presupuesto(presupuesto, paciente, items)
    
    # 3. Regenerar y asegurar archivo PDF con la plantilla institucional vigente y función canónica
    from app.services.pdf_service import asegurar_pdf_presupuesto_canonica, PDF_DIR
    pdf_filename = asegurar_pdf_presupuesto_canonica(presupuesto_id, forzar_regeneracion=True)
    pdf_path = os.path.join(PDF_DIR, pdf_filename)
        
    # 4. Obtener o crear conversación en Supabase
    conv = get_or_create_conversacion(paciente.get("id"))
    conv_id = conv.get("id") if conv else None

    # 5. Evaluar estado de la ventana de 24 horas
    window_info = check_patient_24h_window(paciente.get("id"), clean_phone)
    is_window_open = window_info.get("is_open", False)

    effective_mode = modo
    if effective_mode == "auto":
        effective_mode = "free_text" if is_window_open else "template"

    w_res = None
    wamid = None

    # 6. Despacho según el modo seleccionado
    if effective_mode == "template":
        from app.services.whatsapp_cloud.client import (
            WhatsAppCloudClient,
            get_whatsapp_cloud_credentials
        )
        from app.services.whatsapp_cloud.normalizer import normalize_to_meta_e164
        phone_id, token = get_whatsapp_cloud_credentials()
        if not phone_id or not token:
            raise ValueError("Credenciales de Meta WhatsApp Cloud API no configuradas en el servidor ni base de datos.")

        norm_meta_phone = normalize_to_meta_e164(clean_phone)
        client = WhatsAppCloudClient(phone_number_id=phone_id, access_token=token)

        # Resolver los 3 parámetros de la plantilla oficial 'presupuesto_entrega_pdf'
        param_1 = (template_params or {}).get("1") or (paciente.get("nombre") or "Estimado/a").strip().title()
        
        param_2 = (template_params or {}).get("2")
        if not param_2:
            practica_principal = items[0]["nombre"] if items else "Tratamiento Médico"
            if len(items) > 1:
                practica_principal = f"{items[0]['nombre']} y otras"
            param_2 = practica_principal
            
        base_backend_url = os.getenv("BACKEND_PUBLIC_URL", "https://crmagenticonube-production.up.railway.app").rstrip("/")
        pdf_full_url = f"{base_backend_url}/static/presupuesto_{presupuesto_id}.pdf"
        
        param_3 = (template_params or {}).get("3")
        if not param_3:
            tot_ars = float(presupuesto.get("total_ars") or 0.0)
            tot_usd = float(presupuesto.get("total_usd") or 0.0)
            monto_str = f"${tot_ars:,.2f} ARS" if tot_ars > 0 else (f"USD {tot_usd:,.2f}" if tot_usd > 0 else "$0")
            param_3 = f"{monto_str}. Link online: {pdf_full_url}"

        # Sanitización estricta de parámetros para Meta (Error #132018: no permite \r, \n, \t ni >4 espacios)
        def _clean_meta_param(val: Any, max_len: int = 200) -> str:
            s = str(val or "").strip()
            s = re.sub(r"[\r\n\t]+", " ", s)
            s = re.sub(r" {4,}", "   ", s)
            return s[:max_len].strip()

        clean_p1 = _clean_meta_param(param_1, 60)
        clean_p2 = _clean_meta_param(param_2, 60)
        clean_p3 = _clean_meta_param(param_3, 200)

        # Determinar qué plantilla de presupuesto usar según disponibilidad aprobada en Meta/Supabase
        # Prioridad 1: 'presupuesto_entrega_pdf' si ya está APPROVED en Meta
        # Prioridad 2: 'plantilla_presupuesto' (que ya está aprobada en Meta)
        active_template_name = "plantilla_presupuesto"
        try:
            tpl_check = supabase.table("whatsapp_templates")\
                .select("name, status")\
                .eq("name", "presupuesto_entrega_pdf")\
                .limit(1)\
                .execute()
            if tpl_check.data and tpl_check.data[0].get("status") == "APPROVED":
                active_template_name = "presupuesto_entrega_pdf"
        except Exception as te:
            logger.debug(f"Error consultando estado de presupuesto_entrega_pdf: {te}")

        # Construir componentes y texto de registro según la plantilla seleccionada
        if active_template_name == "presupuesto_entrega_pdf":
            components = [
                {
                    "type": "body",
                    "parameters": [
                        {"type": "text", "text": clean_p1},
                        {"type": "text", "text": clean_p2},
                        {"type": "text", "text": clean_p3}
                    ]
                }
            ]
            rendered_msg = (
                f"📄 [PLANTILLA OFICIAL: Presupuesto Médico Disponible]\n\n"
                f"Hola {param_1}, ya se encuentra listo el presupuesto para su procedimiento de {param_2}. "
                f"El monto total estimado es {param_3}.\n\n"
                f"Presione el botón inferior si desea recibir el archivo PDF oficial con el membrete directamente en este chat de WhatsApp.\n\n"
                f"[Botón: Recibir Presupuesto PDF]"
            )
        else:
            # 'plantilla_presupuesto' cuenta con 2 parámetros aprobados en Meta: {{1}} y {{2}}
            components = [
                {
                    "type": "body",
                    "parameters": [
                        {"type": "text", "text": clean_p1},
                        {"type": "text", "text": clean_p2}
                    ]
                }
            ]
            rendered_msg = (
                f"📄 [PLANTILLA OFICIAL: Presupuesto Médico Disponible]\n\n"
                f"Presupuesto Médico Disponible\n"
                f"Hola {param_1}, ya se encuentra listo el presupuesto para su procedimiento de {param_2}. "
                f"¿Desea que se lo enviemos por este medio?"
            )

        try:
            loop = asyncio.get_event_loop()
            if loop.is_closed():
                loop = asyncio.new_event_loop()
                asyncio.set_event_loop(loop)
        except RuntimeError:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)

        tpl_res = loop.run_until_complete(
            client.send_template(
                to_phone=norm_meta_phone,
                template_name=active_template_name,
                language_code="es_AR",
                components=components
            )
        )
        wamid = tpl_res.get("wamid")
        w_res = {
            "success": True,
            "wamid": wamid,
            "provider": "meta_cloud_api",
            "template_name": active_template_name
        }

        # Guardar en la conversación del CRM
        if conv_id:
            try:
                tpl_meta: Dict[str, Any] = {
                    "tipo": "template",
                    "template_name": active_template_name,
                    "wamid": wamid,
                    "delivery_status": "enviado",
                    "provider": "meta_cloud_api",
                    "presupuesto_id": presupuesto_id
                }
                if usuario_id:
                    tpl_meta["operador_id"] = usuario_id
                if usuario_nombre:
                    tpl_meta["operador_nombre"] = usuario_nombre

                supabase.table("mensajes").insert({
                    "conversacion_id": conv_id,
                    "emisor": "operador",
                    "contenido": rendered_msg,
                    "metadata_json": tpl_meta
                }).execute()
                now_iso = datetime.now(timezone.utc).isoformat()
                supabase.table("conversaciones").update({
                    "ultimo_mensaje": "📄 Presupuesto Médico Disponible (Plantilla)",
                    "ultimo_mensaje_at": now_iso,
                    "unread_count": 0,
                    "updated_at": now_iso
                }).eq("id", conv_id).execute()
            except Exception as msg_err:
                logger.warning(f"Error guardando plantilla de presupuesto en mensajes: {msg_err}")
    else:
        # Modo texto libre + PDF adjunto
        if not is_window_open and modo == "free_text":
            raise ValueError("La ventana de 24 horas de WhatsApp está cerrada para este paciente. Meta prohíbe enviar mensajes de texto libre o archivos fuera de la ventana. Debes utilizar la Plantilla Oficial homologada.")

        w_res = whatsapp_manager.enviar_documento(
            telefono_o_jid=clean_phone,
            filepath=pdf_path,
            filename=pdf_filename,
            caption=mensaje_final,
            conversacion_id=conv_id
        )
        if w_res.get("code") == "WINDOW_CLOSED" or w_res.get("enviado_real") is False:
            raise ValueError(w_res.get("error") or "Ventana de 24 horas cerrada. Meta exige enviar la plantilla oficial homologada de presupuesto.")

        # Guardar en la conversación del CRM para que el operador y el equipo médico vean el presupuesto enviado
        if conv_id and w_res.get("success"):
            try:
                base_backend_url = os.getenv("BACKEND_PUBLIC_URL", "https://crmagenticonube-production.up.railway.app").rstrip("/")
                pdf_rel_or_full = f"{base_backend_url}/static/presupuesto_{presupuesto_id}.pdf"
                doc_meta: Dict[str, Any] = {
                    "tipo": "documento",
                    "media_url": pdf_rel_or_full,
                    "file_name": pdf_filename,
                    "caption": mensaje_final,
                    "wamid": w_res.get("wamid"),
                    "delivery_status": "enviado",
                    "provider": "meta_cloud_api",
                    "presupuesto_id": presupuesto_id
                }
                if usuario_id:
                    doc_meta["operador_id"] = usuario_id
                if usuario_nombre:
                    doc_meta["operador_nombre"] = usuario_nombre

                supabase.table("mensajes").insert({
                    "conversacion_id": conv_id,
                    "emisor": "operador",
                    "contenido": mensaje_final,
                    "metadata_json": doc_meta,
                    "whatsapp_message_id": w_res.get("wamid")
                }).execute()
                now_iso = datetime.now(timezone.utc).isoformat()
                supabase.table("conversaciones").update({
                    "ultimo_mensaje": f"📄 Presupuesto: {mensaje_final[:50]}...",
                    "ultimo_mensaje_at": now_iso,
                    "unread_count": 0,
                    "updated_at": now_iso
                }).eq("id", conv_id).execute()
            except Exception as msg_err:
                logger.warning(f"Error guardando presupuesto de texto libre en mensajes: {msg_err}")
    
    # 7. Actualizar estado del presupuesto a 'enviado'
    supabase.table("presupuestos").update({
        "estado": "enviado"
    }).eq("id", presupuesto_id).execute()
    
    # 8. Sincronizar asesoría quirúrgica si existe y registrar evolución clínica
    asesoria_actualizada = None
    target_asesoria_id = presupuesto.get("asesoria_id")

    # Si no tiene asesoría asociada directa, buscar si el paciente tiene un caso quirúrgico activo
    if not target_asesoria_id and paciente.get("id"):
        try:
            p_as = supabase.table("asesorias_quirurgicas") \
                .select("id, estado") \
                .eq("paciente_id", paciente["id"]) \
                .in_("estado", ["en_asesoramiento", "derivado", "en_analisis"]) \
                .order("created_at", desc=True) \
                .limit(1) \
                .execute()
            if p_as.data:
                target_asesoria_id = p_as.data[0]["id"]
                supabase.table("presupuestos").update({"asesoria_id": target_asesoria_id}).eq("id", presupuesto_id).execute()
                logger.info(f"Presupuesto {presupuesto_id} auto-vinculado a asesoría activa {target_asesoria_id} del paciente al enviar por WhatsApp.")
        except Exception as as_err:
            logger.warning(f"Error auto-vinculando asesoría activa al enviar presupuesto {presupuesto_id}: {as_err}")

    if target_asesoria_id:
        res_as = supabase.table("asesorias_quirurgicas") \
            .update({
                "estado": "en_analisis",
                "presupuesto_id": presupuesto_id,
                "monto_extra": float(presupuesto.get("total_ars") or 0.0) if float(presupuesto.get("total_ars") or 0.0) > 0 else float(presupuesto.get("total_usd") or presupuesto.get("total") or 0.0),
                "moneda_extra": "USD" if float(presupuesto.get("total_usd") or 0.0) > 0 and float(presupuesto.get("total_ars") or 0.0) == 0 else "ARS",
                "ultimo_contacto_at": datetime.now(timezone.utc).isoformat(),
                "updated_at": "now()"
            }) \
            .eq("id", target_asesoria_id) \
            .execute()
        if res_as.data:
            asesoria_actualizada = res_as.data[0]

        try:
            modo_desc = "Plantilla Oficial Meta (Utility)" if effective_mode == "template" else "Texto Libre y PDF adjunto"
            crear_evolucion_asesoria({
                "asesoria_id": target_asesoria_id,
                "paciente_id": paciente.get("id"),
                "usuario_id": usuario_id,
                "usuario_nombre": usuario_nombre or "Asesoramiento Quirúrgico (Sistema)",
                "tipo_contacto": "whatsapp",
                "contenido": f"Presupuesto médico oficial #{presupuesto_id[:8]} enviado exitosamente por WhatsApp al número {clean_phone} [{modo_desc}]. Caso quirúrgico avanza a etapa 'En Análisis'."
            })
        except Exception as err_ev:
            logger.warning(f"No se pudo registrar evolución automática al enviar presupuesto: {err_ev}")
            
    return {
        "success": True,
        "mensaje": "Presupuesto enviado exitosamente por WhatsApp.",
        "modo_utilizado": effective_mode,
        "whatsapp_result": w_res,
        "telefono": clean_phone,
        "caption": mensaje_final if effective_mode != "template" else None,
        "asesoria_id": target_asesoria_id,
        "nuevo_estado": "en_analisis" if target_asesoria_id else None,
        "asesoria": asesoria_actualizada
    }


# ====================================================================
# BITÁCORA Y EVOLUCIONES DE ASESORAMIENTO QUIRÚRGICO
# ====================================================================

def get_evoluciones_by_asesoria(asesoria_id: str) -> List[Dict[str, Any]]:
    """
    Retorna la lista cronológica de evoluciones de un caso quirúrgico.
    """
    if not supabase or es_borrador_o_nulo(asesoria_id) or not is_valid_uuid(asesoria_id):
        return []
    try:
        resp = supabase.table("asesoria_evoluciones") \
            .select("*") \
            .eq("asesoria_id", asesoria_id) \
            .order("fecha_contacto", desc=True) \
            .execute()
        return resp.data or []
    except Exception as e:
        logger.error(f"Error al obtener evoluciones de asesoría {asesoria_id}: {e}")
        return []

def crear_evolucion_asesoria(payload: dict) -> Dict[str, Any]:
    """
    Registra una nueva evolución en la bitácora del asesoramiento quirúrgico.
    """
    if not supabase:
        raise RuntimeError("Supabase no está conectado.")
    try:
        asesoria_id = payload.get("asesoria_id")
        if es_borrador_o_nulo(asesoria_id) or not is_valid_uuid(asesoria_id):
            raise ValueError("Debe guardar primero el caso quirúrgico antes de registrar evoluciones en la bitácora.")
        paciente_id = payload.get("paciente_id")
        if es_borrador_o_nulo(paciente_id) or not is_valid_uuid(paciente_id):
            raise ValueError("El ID del paciente es obligatorio y debe ser válido.")

        contenido = (payload.get("contenido") or "").strip()
        if not contenido:
            raise ValueError("El contenido de la evolución no puede estar vacío.")
            
        data_ins = {
            "asesoria_id": asesoria_id,
            "paciente_id": paciente_id,
            "usuario_id": payload.get("usuario_id"),
            "usuario_nombre": payload.get("usuario_nombre") or "Asesora Quirúrgica",
            "tipo_contacto": payload.get("tipo_contacto", "llamada"),
            "contenido": contenido,
            "fecha_contacto": payload.get("fecha_contacto") or "now()"
        }
        
        resp = supabase.table("asesoria_evoluciones").insert(data_ins).execute()
        if not resp.data:
            raise Exception("No se pudo insertar el registro de evolución.")
            
        # Actualizar updated_at en el caso quirúrgico
        supabase.table("asesorias_quirurgicas").update({"updated_at": "now()"}).eq("id", asesoria_id).execute()
        
        return resp.data[0]
    except Exception as e:
        logger.error(f"Error al crear evolución de asesoría: {e}")
        raise

def eliminar_evolucion_asesoria(evolucion_id: str) -> bool:
    """
    Elimina una entrada de evolución por su ID.
    """
    if not supabase or es_borrador_o_nulo(evolucion_id) or not is_valid_uuid(evolucion_id):
        return False
    try:
        supabase.table("asesoria_evoluciones").delete().eq("id", evolucion_id).execute()
        return True
    except Exception as e:
        logger.error(f"Error al eliminar evolución {evolucion_id}: {e}")
        raise

def get_paciente_contexto_360(paciente_id: str) -> Dict[str, Any]:
    """
    Recupera la visión integral 360° del paciente para el contexto del agente de IA:
    - Ficha de filiación (nombre, apellido, DNI, teléfono, obra social, plan, etapa clínica, médico cabecera)
    - Presupuestos recientes emitidos y su estado (borrador, enviado, aprobado, rechazado)
    - Casos de asesoría quirúrgica y cirugías pendientes
    """
    if not supabase or not paciente_id:
        return {}
    try:
        # 1. Ficha del paciente
        p_resp = supabase.table("pacientes") \
            .select("id, nombre, dni, telefono, email, obra_social, plan_cobertura, etapa_clinica, medico_cabecera, medico_cabecera_nombre, historial_notas") \
            .eq("id", paciente_id) \
            .limit(1) \
            .execute()
            
        if not p_resp.data:
            return {}
            
        paciente = p_resp.data[0]
        
        # 2. Presupuestos emitidos recientes (con detalle de ítems)
        presupuestos = get_presupuestos_by_paciente(paciente_id)
        
        # 3. Asesorías quirúrgicas activas
        asesorias = []
        try:
            a_resp = supabase.table("asesorias_quirurgicas") \
                .select("id, estado, practica_codigo, practica_nombre, medico_cirujano_nombre, monto_extra, moneda_extra, fecha_probable_cirugia, situacion_paciente, presupuesto_id") \
                .eq("paciente_id", paciente_id) \
                .order("created_at", desc=True) \
                .limit(3) \
                .execute()
            if a_resp.data:
                asesorias = a_resp.data
        except Exception as ae:
            logger.warning(f"Error consultando asesorias de paciente {paciente_id}: {ae}")

        return {
            "paciente": paciente,
            "presupuestos": presupuestos[:4],
            "asesorias": asesorias
        }
    except Exception as e:
        logger.error(f"Error al obtener contexto 360 del paciente {paciente_id}: {e}")
        return {}

# ====================================================================
# CONFIGURACIÓN QUIRÚRGICA & PIPELINE LEAD-TO-SURGERY
# ====================================================================

def get_configuracion_quirurgica() -> Dict[str, Any]:
    """
    Recupera la configuración global del módulo quirúrgico (SLA, plantillas y checklist).
    """
    if not supabase:
        return {}
    try:
        resp = supabase.table("configuracion_quirurgica").select("*").eq("id", "default").limit(1).execute()
        if resp.data:
            data = resp.data[0]
            if "seguimiento_automatizado_activo" not in data:
                data["seguimiento_automatizado_activo"] = True
            return data
        return {
            "id": "default",
            "sla_dias_alerta": 3,
            "sla_dias_critico": 6,
            "checklist_items": [],
            "plantillas_whatsapp": [],
            "seguimiento_automatizado_activo": True
        }
    except Exception as e:
        logger.error(f"Error al obtener configuración quirúrgica: {e}")
        return {}

def actualizar_configuracion_quirurgica(payload: dict) -> Dict[str, Any]:
    """
    Actualiza la configuración de SLA, plantillas o checklist del módulo quirúrgico.
    """
    if not supabase:
        raise RuntimeError("Supabase no está conectado.")
    try:
        datos = {}
        if "sla_dias_alerta" in payload:
            datos["sla_dias_alerta"] = int(payload["sla_dias_alerta"])
        if "sla_dias_critico" in payload:
            datos["sla_dias_critico"] = int(payload["sla_dias_critico"])
        if "checklist_items" in payload:
            datos["checklist_items"] = payload["checklist_items"]
        if "plantillas_whatsapp" in payload:
            datos["plantillas_whatsapp"] = payload["plantillas_whatsapp"]
        if "seguimiento_automatizado_activo" in payload:
            datos["seguimiento_automatizado_activo"] = bool(payload["seguimiento_automatizado_activo"])
            
        datos["updated_at"] = "now()"
        
        resp = supabase.table("configuracion_quirurgica").upsert({"id": "default", **datos}).execute()
        if resp.data and len(resp.data) > 0:
            return resp.data[0]
            
        resp_fallback = supabase.table("configuracion_quirurgica").select("*").eq("id", "default").limit(1).execute()
        if resp_fallback.data and len(resp_fallback.data) > 0:
            return resp_fallback.data[0]
            
        return {"id": "default", **datos}
    except Exception as e:
        logger.error(f"Error al actualizar configuración quirúrgica: {e}")
        raise

# ====================================================================
# CENTRO DE AUTOMATISMOS: GOBERNANZA CENTRALIZADA DE TAREAS Y CRONS
# ====================================================================

DEFAULT_AUTOMATISMOS_CONFIG: Dict[str, Any] = {
    "seguimiento_quirurgico_activo": True,
    "consentimiento_anticipado_activo": False,
    "consentimiento_respetar_ventana_meta": True,
    "bot_gemini_activo": True,
    "purga_multimedia_activa": True,
    "dias_retencion_multimedia": 30,
    "recontacto_humano_en_analisis_activo": True,
    "plazo_recontacto_analisis_dias": 2,
    "notificar_recontactos_en_crm": True
}

def get_configuracion_automatismos() -> Dict[str, Any]:
    """
    Recupera el estado de todos los automatismos del CRM desde configuracion_sistema.
    Sincroniza dinámicamente con configuracion_quirurgica (seguimiento).
    """
    config = dict(DEFAULT_AUTOMATISMOS_CONFIG)
    if not supabase:
        return config
    try:
        resp = supabase.table("configuracion_sistema").select("valor").eq("clave", "automatismos_crm").limit(1).execute()
        if resp.data and len(resp.data) > 0 and resp.data[0].get("valor"):
            stored = resp.data[0]["valor"]
            if isinstance(stored, dict):
                config.update(stored)
        
        # Sincronizar bidireccionalmente con configuracion_quirurgica para seguimiento
        try:
            cq = get_configuracion_quirurgica()
            if "seguimiento_automatizado_activo" in cq:
                config["seguimiento_quirurgico_activo"] = bool(cq["seguimiento_automatizado_activo"])
        except Exception:
            pass

        return config
    except Exception as e:
        logger.error(f"Error al obtener configuración de automatismos: {e}")
        return config

def actualizar_configuracion_automatismos(payload: Dict[str, Any]) -> Dict[str, Any]:
    """
    Actualiza la configuración central de automatismos en configuracion_sistema y
    replica cambios en los módulos dependientes (quirúrgico, bot, etc.).
    """
    if not supabase:
        raise RuntimeError("Supabase no está conectado.")
    try:
        actual = get_configuracion_automatismos()
        for k in DEFAULT_AUTOMATISMOS_CONFIG.keys():
            if k in payload:
                actual[k] = payload[k]

        # Guardar en configuracion_sistema
        resp = supabase.table("configuracion_sistema").upsert({
            "clave": "automatismos_crm",
            "valor": actual,
            "updated_at": "now()"
        }, on_conflict="clave").execute()

        # Si cambió seguimiento_quirurgico_activo, sincronizar con configuracion_quirurgica
        if "seguimiento_quirurgico_activo" in payload:
            try:
                actualizar_configuracion_quirurgica({
                    "seguimiento_automatizado_activo": bool(payload["seguimiento_quirurgico_activo"])
                })
            except Exception as e_q:
                logger.warning(f"No se pudo sincronizar switch de seguimiento con configuracion_quirurgica: {e_q}")

        # Si cambió bot_gemini_activo, sincronizar con settings del bot
        if "bot_gemini_activo" in payload:
            try:
                from app.services.config_service import load_settings, save_settings
                s = load_settings()
                if s.get("bot", {}).get("enabled") != bool(payload["bot_gemini_activo"]):
                    save_settings({"bot": {"enabled": bool(payload["bot_gemini_activo"])}})
            except Exception as e_b:
                logger.warning(f"No se pudo sincronizar switch del bot en config_service: {e_b}")

        return actual
    except Exception as e:
        logger.error(f"Error al actualizar configuración de automatismos: {e}")
        raise

def es_bot_activo_globalmente() -> bool:
    """
    Verifica con prioridad de corte estricto si el Agente IA Gemini está activo globalmente.
    Si está pausado en Ajustes > Centro de Automatismos ('bot_gemini_activo': false)
    o en Configuración General del Bot ('bot.enabled': false), retorna False.
    """
    try:
        auto_cfg = get_configuracion_automatismos()
        if not auto_cfg.get("bot_gemini_activo", True):
            return False
    except Exception as e:
        logger.warning(f"Error verificando automatismos de bot: {e}")

    try:
        from app.services.config_service import load_settings
        settings = load_settings()
        if not settings.get("bot", {}).get("enabled", True):
            return False
    except Exception as e:
        logger.warning(f"Error verificando settings de bot: {e}")

    return True



def _fetch_all_paginated(build_query, page_size: int = 1000) -> List[Dict[str, Any]]:
    """Pagina resultados de PostgREST con .range() para evitar truncamiento silencioso a 1000 filas."""
    all_rows: List[Dict[str, Any]] = []
    offset = 0
    while True:
        resp = build_query().range(offset, offset + page_size - 1).execute()
        batch = resp.data or []
        all_rows.extend(batch)
        if len(batch) < page_size:
            break
        offset += page_size
    return all_rows


_PIPELINE_ASESORIAS_COLS = (
    "id, codigo_caso, ojo, modalidad_bilateral, paciente_id, presupuesto_id, "
    "practica_codigo, practica_nombre, medico_cirujano_nombre, medico_derivador_nombre, "
    "cobertura_obra_social, monto_extra, moneda_extra, monto_sena, estado_pago, medio_pago, "
    "fecha_probable_cirugia, fecha_definitiva_cirugia, estado, situacion_paciente, "
    "motivo_cancelacion, categoria_causa, motivo_demora, canal_resolucion, "
    "proxima_accion_fecha, proxima_accion_texto, ultimo_contacto_at, snooze_hasta, "
    "seguimiento_auto_activo, seguimiento_estado_actual, lio_calculado, "
    "indicaciones_pdf_url, parte_quirurgico_pdf_url, checklist_prequirurgico, "
    "created_at, updated_at"
)


def get_pipeline_quirurgico() -> Dict[str, Any]:
    """
    Retorna el tablero global del embudo quirúrgico (Lead-to-Surgery):
    - Casos activos organizados por etapas
    - Métricas globales de ingresos en juego (ARS y USD)
    - Tasa de conversión y casos con alerta SLA
    """
    if not supabase:
        return {"etapas": {}, "metricas": {}}
    try:
        # 1. Obtener asesorías con proyección explícita (sin lio_calculo_opciones ni blobs)
        casos = _fetch_all_paginated(
            lambda: supabase.table("asesorias_quirurgicas")
            .select(f"{_PIPELINE_ASESORIAS_COLS}, pacientes(id, nombre, dni, telefono, obra_social, email, nro_afiliado, direccion)")
            .order("created_at", desc=True)
        )

        # Enriquecer con todos los turnos no cancelados de quirófano (ordenados cronológicamente) y presupuestos aprobados en una consulta paginada
        turnos_por_asesoria: Dict[str, List[Dict[str, Any]]] = {}
        try:
            turnos_rows = _fetch_all_paginated(
                lambda: supabase.table("turnos_quirofano")
                .select("id, asesoria_id, ojo, fecha_cirugia, hora_inicio, quirofano_id, estado, checks_adicionales, quirofanos(nombre, codigo), consentimiento_estado, consentimiento_token, consentimiento_enviado_at, consentimiento_firmado_at, consentimiento_pdf_url")
                .neq("estado", "cancelado")
                .order("fecha_cirugia", desc=False)
            )
            for t in turnos_rows:
                as_id = t.get("asesoria_id")
                if as_id:
                    turnos_por_asesoria.setdefault(as_id, []).append(t)
            for as_id, lista_t in turnos_por_asesoria.items():
                lista_t.sort(key=lambda x: (str(x.get("fecha_cirugia") or ""), str(x.get("hora_inicio") or "")))
        except Exception as e_t:
            logger.warning(f"Aviso enriqueciendo turnos en pipeline: {e_t}")

        presupuestos_aprobados_por_id: Dict[str, bool] = {}
        presupuestos_aprobados_por_asesoria: Dict[str, bool] = {}
        try:
            presupuestos_rows = _fetch_all_paginated(
                lambda: supabase.table("presupuestos")
                .select("id, asesoria_id")
                .eq("estado", "aprobado")
            )
            for pr in presupuestos_rows:
                if pr.get("id"):
                    presupuestos_aprobados_por_id[str(pr["id"])] = True
                if pr.get("asesoria_id"):
                    presupuestos_aprobados_por_asesoria[str(pr["asesoria_id"])] = True
        except Exception as e_pr_pipe:
            logger.warning(f"Aviso enriqueciendo presupuestos aprobados en pipeline: {e_pr_pipe}")

        # 2. Configuración de SLA
        config = get_configuracion_quirurgica()
        sla_alerta = config.get("sla_dias_alerta", 3)
        sla_critico = config.get("sla_dias_critico", 6)
        
        from datetime import datetime, timezone
        now = datetime.now(timezone.utc)
        
        etapas_map = {
            "derivado": [],
            "en_asesoramiento": [],
            "en_analisis": [],
            "confirmado": [],
            "programado": [],
            "operado": [],
            "cancelado": []
        }
        
        total_monto_ars = 0.0
        total_monto_usd = 0.0
        casos_activos_count = 0
        casos_en_alerta_count = 0
        
        for c in casos:
            est = c.get("estado") or "en_asesoramiento"
            if est not in etapas_map:
                etapas_map[est] = []
                
            # Enriquecer con todos los turnos no cancelados y contexto bilateral
            turnos_caso_lista = turnos_por_asesoria.get(c.get("id"), [])
            ctx_bil = _resolver_contexto_bilateral(c, turnos_caso_lista)
            turnos_activos_caso = ctx_bil["turnos_activos"]
            turnos_operados_caso = ctx_bil["turnos_operados"]

            def _serializar_turno_pipe(t_obj: Dict[str, Any]) -> Dict[str, Any]:
                return {
                    "id": t_obj.get("id"),
                    "ojo": t_obj.get("ojo") or c.get("ojo") or "OD",
                    "fecha": t_obj.get("fecha_cirugia"),
                    "fecha_cirugia": t_obj.get("fecha_cirugia"),
                    "hora": t_obj.get("hora_inicio"),
                    "hora_inicio": t_obj.get("hora_inicio"),
                    "estado": t_obj.get("estado"),
                    "quirofano_id": t_obj.get("quirofano_id"),
                    "quirofano_nombre": t_obj.get("quirofanos", {}).get("nombre") if isinstance(t_obj.get("quirofanos"), dict) else None,
                    "quirofano_codigo": t_obj.get("quirofanos", {}).get("codigo") if isinstance(t_obj.get("quirofanos"), dict) else None,
                }

            c["turnos_activos"] = [_serializar_turno_pipe(t_item) for t_item in turnos_activos_caso]
            c["turnos_operados"] = [_serializar_turno_pipe(t_item) for t_item in turnos_operados_caso]
            c["programacion_bilateral_estado"] = ctx_bil["programacion_bilateral_estado"]
            c["ojos_operados"] = ctx_bil["ojos_operados"]
            c["ojos_pendientes"] = ctx_bil["ojos_pendientes"]
            c["presupuesto_aprobado"] = bool(
                presupuestos_aprobados_por_asesoria.get(str(c.get("id") or ""))
                or presupuestos_aprobados_por_id.get(str(c.get("presupuesto_id") or ""))
            )

            t_asoc = turnos_activos_caso[0] if turnos_activos_caso else (turnos_operados_caso[0] if turnos_operados_caso else None)
            if t_asoc:
                if not c.get("fecha_definitiva_cirugia") and t_asoc.get("fecha_cirugia"):
                    c["fecha_definitiva_cirugia"] = t_asoc.get("fecha_cirugia")
                c["turno_quirofano_info"] = {
                    "id": t_asoc.get("id"),
                    "fecha": t_asoc.get("fecha_cirugia"),
                    "hora": t_asoc.get("hora_inicio"),
                    "estado": t_asoc.get("estado"),
                    "checks_adicionales": t_asoc.get("checks_adicionales"),
                    "quirofano_nombre": t_asoc.get("quirofanos", {}).get("nombre") if isinstance(t_asoc.get("quirofanos"), dict) else None
                }

            # Resolver estado unificado de recordatorio quirúrgico (prioriza asesorias, fallback a turnos)
            chk_c = c.get("checklist_prequirurgico") or {}
            rec_chk = chk_c.get("_recordatorio_qx") if isinstance(chk_c, dict) else None
            t_chk = (t_asoc.get("checks_adicionales") or {}) if (t_asoc and isinstance(t_asoc, dict)) else {}

            rec_estado = "no_enviado"
            rec_enviado_at = None
            rec_respondido_at = None
            rec_respuesta_tipo = None
            rec_respuesta_texto = None
            rec_template = None

            if rec_chk and isinstance(rec_chk, dict) and rec_chk.get("estado"):
                rec_estado = rec_chk.get("estado")
                rec_enviado_at = rec_chk.get("enviado_at")
                rec_respondido_at = rec_chk.get("respondido_at")
                rec_respuesta_tipo = rec_chk.get("respuesta_tipo")
                rec_respuesta_texto = rec_chk.get("respuesta_texto")
                rec_template = rec_chk.get("template")
            elif t_chk.get("recordatorio_estado"):
                rec_estado = t_chk.get("recordatorio_estado")
                rec_enviado_at = t_chk.get("recordatorio_fecha")
                rec_respondido_at = t_chk.get("recordatorio_respondido_at")
                rec_respuesta_tipo = t_chk.get("recordatorio_estado")
                rec_respuesta_texto = t_chk.get("recordatorio_respuesta_texto")
                rec_template = t_chk.get("recordatorio_template")
            elif t_chk.get("recordatorio_enviado"):
                rec_estado = "enviado"
                rec_enviado_at = t_chk.get("recordatorio_fecha")
                rec_template = t_chk.get("recordatorio_template")

            c["recordatorio_qx"] = {
                "estado": rec_estado,
                "enviado_at": rec_enviado_at,
                "respondido_at": rec_respondido_at,
                "respuesta_tipo": rec_respuesta_tipo,
                "respuesta_texto": rec_respuesta_texto,
                "template": rec_template
            }

            # Resolver estado unificado de consentimiento informado
            ci_estado = "pendiente"
            ci_token = None
            ci_enviado_at = None
            ci_firmado_at = None
            ci_pdf_url = None
            ci_turno_id = t_asoc.get("id") if t_asoc else None

            if t_asoc:
                ci_token = t_asoc.get("consentimiento_token")
                ci_pdf_url = t_asoc.get("consentimiento_pdf_url")
                ci_firmado_at = t_asoc.get("consentimiento_firmado_at")
                ci_enviado_at = t_asoc.get("consentimiento_enviado_at")
                raw_ci_est = t_asoc.get("consentimiento_estado")
                if raw_ci_est in ("firmado_digital", "firmado_papel"):
                    ci_estado = raw_ci_est
                elif raw_ci_est == "enviado_whatsapp":
                    ci_estado = "enviado_whatsapp"

            chk_ci = chk_c.get("_consentimiento_qx") if isinstance(chk_c, dict) else None
            if isinstance(chk_ci, dict):
                if chk_ci.get("estado") in ("firmado_digital", "firmado_papel"):
                    ci_estado = chk_ci["estado"]
                    if not ci_pdf_url and chk_ci.get("pdf_url"):
                        ci_pdf_url = chk_ci.get("pdf_url")
                    if not ci_firmado_at and chk_ci.get("firmado_at"):
                        ci_firmado_at = chk_ci.get("firmado_at")
                elif chk_ci.get("estado") in ("enviado", "enviado_whatsapp", "esperando_apertura") and ci_estado == "pendiente":
                    ci_estado = chk_ci["estado"]
                if chk_ci.get("token") and not ci_token:
                    ci_token = chk_ci["token"]

            if chk_c.get("consentimiento_firmado") and ci_estado == "pendiente":
                ci_estado = "firmado_digital"

            if ci_estado in ("firmado_digital", "firmado_papel"):
                chk_c["consentimiento_firmado"] = True

            c["consentimiento_info"] = {
                "estado": ci_estado,
                "token": ci_token,
                "enviado_at": ci_enviado_at,
                "firmado_at": ci_firmado_at,
                "pdf_url": ci_pdf_url,
                "turno_id": ci_turno_id
            }

            # Cálculo de días sin contacto
            ultimo_c = c.get("ultimo_contacto_at") or c.get("created_at")
            dias_sin_contacto = 0
            if ultimo_c:
                try:
                    dt = datetime.fromisoformat(ultimo_c.replace("Z", "+00:00"))
                    dias_sin_contacto = (now - dt).days
                except Exception:
                    dias_sin_contacto = 0
                    
            c["dias_sin_contacto"] = max(0, dias_sin_contacto)
            c["es_critico"] = dias_sin_contacto >= sla_critico
            c["es_alerta"] = dias_sin_contacto >= sla_alerta and not c["es_critico"]
            # Código Institucional de Caso
            c["codigo_caso"] = asegurar_codigo_caso(c)
            
            # Acumuladores de métricas y mapeo de etapas activas al Kanban
            monto = float(c.get("monto_extra") or 0.0)
            moneda = (c.get("moneda_extra") or "ARS").upper()
            
            # Normalizar etapa destino para las 5 columnas del Kanban
            dest_etapa = est
            if est in ["en_espera", "pre_quirofano", "en_operacion"]:
                dest_etapa = "programado"
            elif est == "presupuesto_enviado":
                dest_etapa = "en_analisis"

            if dest_etapa in ["derivado", "en_asesoramiento", "en_analisis", "confirmado", "programado"]:
                casos_activos_count += 1
                if moneda == "USD":
                    total_monto_usd += monto
                else:
                    total_monto_ars += monto
                    
                if c["es_critico"] or c["es_alerta"]:
                    casos_en_alerta_count += 1

            if dest_etapa in etapas_map:
                etapas_map[dest_etapa].append(c)
            else:
                etapas_map[dest_etapa] = etapas_map.get(dest_etapa, []) + [c]
            
        casos_operados_count = len(etapas_map.get("operado", []))
        casos_cancelados_count = len(etapas_map.get("cancelado", []))
        casos_cerrados_totales = casos_operados_count + casos_cancelados_count
        tasa_conversion = round((casos_operados_count / casos_cerrados_totales * 100), 1) if casos_cerrados_totales > 0 else 0.0

        total_operado_ars = 0.0
        total_operado_usd = 0.0
        for c in etapas_map.get("operado", []):
            m = float(c.get("monto_extra") or 0.0)
            if (c.get("moneda_extra") or "ARS").upper() == "USD":
                total_operado_usd += m
            else:
                total_operado_ars += m

        # Métricas de seguimiento y snooze
        hoy_str = now.strftime("%Y-%m-%d")
        casos_snooze_count = sum(1 for c in casos if c.get("snooze_hasta") and str(c.get("snooze_hasta")) > hoy_str)
        casos_reactivados_count = sum(1 for c in casos if c.get("seguimiento_estado_actual") == "reactivado" or (c.get("snooze_hasta") and str(c.get("snooze_hasta")) <= hoy_str))

        return {
            "etapas": etapas_map,
            "metricas": {
                "total_casos": len(casos),
                "casos_activos": casos_activos_count,
                "casos_en_alerta": casos_en_alerta_count,
                "casos_snooze": casos_snooze_count,
                "casos_reactivados_hoy": casos_reactivados_count,
                "casos_operados": casos_operados_count,
                "casos_cancelados": casos_cancelados_count,
                "tasa_conversion": tasa_conversion,
                "total_monto_ars": total_monto_ars,
                "total_monto_usd": total_monto_usd,
                "total_operado_ars": total_operado_ars,
                "total_operado_usd": total_operado_usd,
                "sla_dias_alerta": sla_alerta,
                "sla_dias_critico": sla_critico
            }
        }
    except Exception as e:
        logger.error(f"Error al obtener pipeline quirúrgico: {e}")
        return {"etapas": {}, "metricas": {}}


# ====================================================================
# MÓDULO DE COORDINACIÓN, QUIRÓFANOS Y CONSENTIMIENTO INFORMADO
# ====================================================================

def get_configuracion_quirofano() -> Dict[str, Any]:
    """Obtiene la configuración global de quirófanos y plantillas de consentimiento."""
    if not supabase or not hasattr(supabase, "table"):
        return {}
    try:
        resp = supabase.table("configuracion_quirofano").select("*").eq("id", "default").limit(1).execute()
        data = getattr(resp, "data", None)
        if isinstance(data, list) and len(data) > 0 and isinstance(data[0], dict):
            cfg = data[0]
            duraciones = cfg.get("duraciones_prestaciones") or {}
            cfg["mostrar_preparacion_en_consentimiento"] = duraciones.get("mostrar_preparacion_en_consentimiento", True)
            return cfg
        # Crear default si no existe
        nuevo = {
            "id": "default",
            "duraciones_prestaciones": {
                "inyeccion": 10,
                "catarata_faco": 20,
                "catarata_compleja": 30,
                "vitrectomia": 60,
                "lasik": 15,
                "mostrar_preparacion_en_consentimiento": True
            },
            "vigencia_enlace_horas": 72
        }
        res_ins = supabase.table("configuracion_quirofano").insert(nuevo).execute()
        res_data = res_ins.data[0] if res_ins.data else nuevo
        res_data["mostrar_preparacion_en_consentimiento"] = True
        return res_data
    except Exception as e:
        logger.error(f"Error al obtener configuración de quirófano: {e}")
        return {}

def actualizar_configuracion_quirofano(datos: Dict[str, Any]) -> Dict[str, Any]:
    """Actualiza la configuración de quirófano, duraciones y plantillas."""
    if not supabase:
        return {}
    try:
        columnas_validas = {
            "duraciones_prestaciones", "plantillas_consentimiento",
            "whatsapp_mensaje_envio", "whatsapp_mensaje_confirmacion",
            "vigencia_enlace_horas", "hora_apertura_general",
            "hora_cierre_general", "slot_intervalo_general"
        }
        payload = {k: v for k, v in datos.items() if k in columnas_validas}

        # Manejo de flag global mostrar_preparacion_en_consentimiento dentro de duraciones_prestaciones
        if "mostrar_preparacion_en_consentimiento" in datos:
            duraciones = dict(payload.get("duraciones_prestaciones") or {})
            if not duraciones:
                # Si no vino duraciones_prestaciones en el payload, traer las actuales
                cfg_actual = get_configuracion_quirofano()
                duraciones = dict(cfg_actual.get("duraciones_prestaciones") or {})
            duraciones["mostrar_preparacion_en_consentimiento"] = bool(datos["mostrar_preparacion_en_consentimiento"])
            payload["duraciones_prestaciones"] = duraciones

        payload["updated_at"] = "now()"
        resp = supabase.table("configuracion_quirofano").update(payload).eq("id", "default").execute()
        if resp.data and len(resp.data) > 0:
            res_dict = resp.data[0]
            duraciones = res_dict.get("duraciones_prestaciones") or {}
            res_dict["mostrar_preparacion_en_consentimiento"] = duraciones.get("mostrar_preparacion_en_consentimiento", True)
            return res_dict
        return {}
    except Exception as e:
        logger.error(f"Error al actualizar configuración de quirófano: {e}")
        return {}

def get_quirofanos(
    solo_activos: bool = False,
    solo_pizarra: bool = False,
    solo_recepcion: bool = False,
    solo_agenda: bool = False
) -> List[Dict[str, Any]]:
    """Lista las salas de quirófano configuradas con filtros opcionales de ámbito y visibilidad."""
    if not supabase:
        return []
    try:
        query = supabase.table("quirofanos").select("*").order("orden", desc=False)
        if solo_activos:
            query = query.eq("activo", True)
        if solo_pizarra:
            query = query.eq("mostrar_en_pizarra", True)
        if solo_recepcion:
            query = query.eq("mostrar_en_recepcion", True)
        if solo_agenda:
            query = query.eq("mostrar_en_agenda", True)
        resp = query.execute()
        return resp.data or []
    except Exception as e:
        logger.error(f"Error al listar quirófanos: {e}")
        return []

ALLOWED_KEYS_QUIROFANO = {
    "nombre", "codigo", "descripcion", "color", "activo", "orden", 
    "duracion_slot_minutos", "equipamiento", "mostrar_en_agenda", "mostrar_en_pizarra", 
    "mostrar_en_recepcion", "tipo_sala", "permite_simultaneos", "capacidad_simultanea",
    "hora_inicio", "hora_fin", "dias_operativos"
}

def crear_quirofano(datos: Dict[str, Any]) -> Dict[str, Any]:
    if not supabase:
        return {}
    try:
        clean_data = {k: v for k, v in datos.items() if k in ALLOWED_KEYS_QUIROFANO}
        resp = supabase.table("quirofanos").insert(clean_data).execute()
        return resp.data[0] if resp.data else {}
    except Exception as e:
        logger.error(f"Error al crear quirófano: {e}")
        return {}

def actualizar_quirofano(quirofano_id: str, datos: Dict[str, Any]) -> Dict[str, Any]:
    if not supabase:
        return {}
    try:
        clean_data = {k: v for k, v in datos.items() if k in ALLOWED_KEYS_QUIROFANO}
        resp = supabase.table("quirofanos").update(clean_data).eq("id", quirofano_id).execute()
        return resp.data[0] if resp.data else {}
    except Exception as e:
        logger.error(f"Error al actualizar quirófano: {e}")
        return {}

def eliminar_quirofano(quirofano_id: str) -> bool:
    if not supabase:
        return False
    try:
        supabase.table("quirofanos").delete().eq("id", quirofano_id).execute()
        return True
    except Exception as e:
        logger.error(f"Error al eliminar quirófano: {e}")
        return False

# Bloques Médicos
def get_quirofano_bloques(quirofano_id: Optional[str] = None) -> List[Dict[str, Any]]:
    if not supabase:
        return []
    try:
        q = supabase.table("quirofano_bloques_medicos").select("*, quirofanos(nombre, codigo, color)")
        if quirofano_id:
            q = q.eq("quirofano_id", quirofano_id)
        resp = q.execute()
        return resp.data or []
    except Exception as e:
        logger.error(f"Error al obtener bloques de quirófano: {e}")
        return []

def crear_quirofano_bloque(datos: Dict[str, Any]) -> Dict[str, Any]:
    if not supabase:
        return {}
    try:
        resp = supabase.table("quirofano_bloques_medicos").insert(datos).execute()
        return resp.data[0] if resp.data else {}
    except Exception as e:
        logger.error(f"Error al crear bloque médico de quirófano: {e}")
        return {}

def eliminar_quirofano_bloque(bloque_id: str) -> bool:
    if not supabase:
        return False
    try:
        supabase.table("quirofano_bloques_medicos").delete().eq("id", bloque_id).execute()
        return True
    except Exception as e:
        logger.error(f"Error al eliminar bloque médico: {e}")
        return False

# Bloqueos de Horario ("No dar turno")
def get_quirofano_bloqueos(fecha_desde: Optional[str] = None, fecha_hasta: Optional[str] = None) -> List[Dict[str, Any]]:
    if not supabase:
        return []
    try:
        q = supabase.table("quirofano_bloqueos").select("*, quirofanos(nombre, codigo, color)")
        if fecha_desde:
            q = q.gte("fecha", fecha_desde)
        if fecha_hasta:
            q = q.lte("fecha", fecha_hasta)
        resp = q.order("fecha").execute()
        return resp.data or []
    except Exception as e:
        logger.error(f"Error al listar bloqueos de quirófano: {e}")
        return []

def crear_quirofano_bloqueo(datos: Dict[str, Any]) -> Dict[str, Any]:
    if not supabase:
        return {}
    try:
        resp = supabase.table("quirofano_bloqueos").insert(datos).execute()
        return resp.data[0] if resp.data else {}
    except Exception as e:
        logger.error(f"Error al crear bloqueo de quirófano: {e}")
        return {}

def eliminar_quirofano_bloqueo(bloqueo_id: str) -> bool:
    if not supabase:
        return False
    try:
        supabase.table("quirofano_bloqueos").delete().eq("id", bloqueo_id).execute()
        return True
    except Exception as e:
        logger.error(f"Error al eliminar bloqueo de quirófano: {e}")
        return False

def _hidratar_lio_metadata_turno(
    row: Dict[str, Any],
    as_rel: Optional[Dict[str, Any]] = None,
    ojo_override: Optional[str] = None,
    lios_cache: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """
    Adjunta metadatos unificados de LIO (`lio_propuesto`, `origen_calculo`, `discrepancia_comercial_clinica`,
    `override_quirofano`, `historial_overrides`) sobre un turno o pendiente y proyecta el override activo
    de Quirófano sobre los campos operativos sin sobrescribir las opciones originales del médico.
    """
    if not isinstance(row, dict):
        return row

    as_dict = as_rel if isinstance(as_rel, dict) else (row.get("asesorias_quirurgicas") if isinstance(row.get("asesorias_quirurgicas"), dict) else None)
    ojo_norm = str(ojo_override or row.get("sub_ojo") or row.get("ojo") or (as_dict or {}).get("ojo") or "OD").strip().upper()
    if ojo_norm not in ("OD", "OI"):
        ojo_norm = "OD"

    chk = (as_dict or row).get("checklist_prequirurgico") or {}
    if not isinstance(chk, dict):
        chk = {}

    lio_propuesto = row.get("lio_propuesto")
    if lio_propuesto is None and as_dict:
        caso_ctx = {**as_dict, "checklist_prequirurgico": chk}
        lio_propuesto, _ = _construir_lio_propuesto_desde_asesoria(caso_ctx, ojo_norm, lios_cache=lios_cache)
    elif lio_propuesto is None and row.get("checklist_prequirurgico"):
        lio_propuesto, _ = _construir_lio_propuesto_desde_asesoria(row, ojo_norm, lios_cache=lios_cache)

    calc_node = chk.get(f"_lio_calculo_{ojo_norm}")
    if not isinstance(calc_node, dict):
        calc_node = {}

    opciones = list(calc_node.get("opciones") or row.get("lio_calculo_opciones") or [])
    standalone_meta = {}
    if not calc_node and opciones and isinstance(opciones[0], dict):
        standalone_meta = opciones[0]

    origen_calculo = (
        row.get("origen_calculo")
        or calc_node.get("origen_calculo")
        or standalone_meta.get("_origen_calculo")
        or standalone_meta.get("origen_calculo")
        or ("medico" if (row.get("lio_calculado") or calc_node.get("lio_calculado")) else None)
    )
    override_qx = (
        row.get("override_quirofano")
        or calc_node.get("override_quirofano")
        or standalone_meta.get("_override_quirofano")
        or standalone_meta.get("override_quirofano")
    )
    historial_ov = list(
        row.get("historial_overrides")
        or calc_node.get("historial_overrides")
        or standalone_meta.get("_historial_overrides")
        or standalone_meta.get("historial_overrides")
        or []
    )

    if calc_node:
        if row.get("lio_calculado") is None and calc_node.get("lio_calculado") is not None:
            row["lio_calculado"] = bool(calc_node.get("lio_calculado"))
        if not row.get("lio_calculado_por") and calc_node.get("lio_calculado_por"):
            row["lio_calculado_por"] = calc_node.get("lio_calculado_por")
        if not row.get("lio_calculado_at") and calc_node.get("lio_calculado_at"):
            row["lio_calculado_at"] = calc_node.get("lio_calculado_at")
        if not row.get("lio_calculo_opciones") and opciones:
            row["lio_calculo_opciones"] = opciones

    if isinstance(override_qx, dict) and override_qx.get("activo") and isinstance(override_qx.get("lente_aplicado_quirofano"), dict):
        app = override_qx["lente_aplicado_quirofano"]
        if app.get("modelo"):
            row["lente_tipo"] = app["modelo"]
        if app.get("dioptria") is not None and str(app.get("dioptria")).strip() != "":
            row["lente_dioptria"] = str(app["dioptria"])
        row["es_torico"] = bool(app.get("es_torico"))
        if app.get("torico_valor") is not None:
            row["lente_torico_valor"] = app.get("torico_valor")
        if app.get("torico_eje") is not None:
            row["lente_torico_eje"] = app.get("torico_eje")
        row["lleva_lente"] = True

    disc = row.get("discrepancia_comercial_clinica") or calc_node.get("discrepancia_comercial_clinica")
    if lio_propuesto and (disc is None or isinstance(disc, dict) and not disc.get("evaluado_at")):
        opcion_operativa = None
        if isinstance(override_qx, dict) and override_qx.get("activo") and isinstance(override_qx.get("lente_aplicado_quirofano"), dict):
            opcion_operativa = override_qx["lente_aplicado_quirofano"]
        elif opciones:
            opcion_operativa = next((o for o in opciones if isinstance(o, dict) and o.get("tipo_opcion") == "principal"), opciones[0])
        elif row.get("lente_tipo"):
            opcion_operativa = {
                "modelo": row.get("lente_tipo"),
                "dioptria": row.get("lente_dioptria"),
                "es_torico": bool(row.get("es_torico")),
                "torico_valor": row.get("lente_torico_valor"),
            }
        if opcion_operativa:
            disc = _evaluar_discrepancia_comercial_clinica(
                lio_propuesto, opcion_operativa, lios_comerciales_cache=lios_cache
            )

    row["lio_propuesto"] = lio_propuesto
    row["origen_calculo"] = origen_calculo
    row["discrepancia_comercial_clinica"] = disc
    row["override_quirofano"] = override_qx
    row["historial_overrides"] = historial_ov
    return row


# Turnos Quirúrgicos
_TURNOS_QUIROFANO_LIST_COLS = (
    "id, asesoria_id, paciente_id, quirofano_id, fecha_cirugia, hora_inicio, hora_citacion_paciente, "
    "duracion_minutos, ojo, es_bilateral_escalonada, turno_par_id, secuencia_ojo, "
    "cirujano_id, cirujano_nombre, ayudante_nombre, anestesiologo_nombre, medico_derivador_nombre, instrumentador_nombre, "
    "practica_codigo, practica_nombre, codigo_obra_social, obra_social, plan_obra_social, token_autorizacion, "
    "lleva_lente, lente_tipo, lente_dioptria, lente_lote, lente_serie, lente_vencimiento, lente_foto_url, "
    "es_torico, lente_torico_valor, lente_torico_eje, lente_incision_grados, "
    "tipo_anestesia, checks_adicionales, checklist_seguridad_quirurgica, estado, motivo_cancelacion, "
    "observaciones, observaciones_quirofano, observaciones_intraoperatorias, usuario_alta, created_at, updated_at, "
    "llegada_at, ingreso_pre_quirofano_at, inicio_cirugia_at, fin_cirugia_at, "
    "consentimiento_estado, consentimiento_token, consentimiento_pdf_url, consentimiento_enviado_at, consentimiento_firmado_at, "
    "parte_quirurgico_pdf_url, indicaciones_postqx_enviadas, indicaciones_postqx_enviadas_at, indicaciones_postqx_pdf_url, "
    "lio_calculado, lio_calculado_at, lio_calculado_por, lio_calculo_opciones, "
    "lio_stock_reservado, lio_stock_reservado_at, lio_stock_observaciones, lio_opcion_implantada_id, codigo_turno"
)
_PACIENTES_RESUMEN_COLS = "id, nombre, dni, telefono, email, obra_social, plan_cobertura, geclisa_ficha_id, fecha_nacimiento, nro_hc"


def get_turnos_quirofano(
    fecha_desde: Optional[str] = None, 
    fecha_hasta: Optional[str] = None,
    quirofano_id: Optional[str] = None,
    cirujano_id: Optional[int] = None,
    estado: Optional[str] = None,
    incluir_cancelados: bool = True,
    paciente_id: Optional[str] = None,
) -> List[Dict[str, Any]]:
    if not supabase:
        return []
    try:
        select_expr = (
            f"{_TURNOS_QUIROFANO_LIST_COLS}, "
            f"pacientes({_PACIENTES_RESUMEN_COLS}), "
            "quirofanos(id, nombre, codigo, color, mostrar_en_pizarra, mostrar_en_recepcion, tipo_sala, permite_simultaneos, capacidad_simultanea), "
            "asesorias_quirurgicas(medico_derivador_nombre, medico_derivador_matricula, practica_nombre, practica_codigo, ojo, checklist_prequirurgico)"
        )
        q = supabase.table("turnos_quirofano").select(select_expr)
        if paciente_id:
            q = q.eq("paciente_id", paciente_id)
        if fecha_desde:
            q = q.gte("fecha_cirugia", fecha_desde)
        if fecha_hasta:
            q = q.lte("fecha_cirugia", fecha_hasta)
        if quirofano_id:
            q = q.eq("quirofano_id", quirofano_id)
        if cirujano_id:
            q = q.eq("cirujano_id", cirujano_id)
        if estado:
            q = q.eq("estado", estado)
        elif not incluir_cancelados:
            q = q.neq("estado", "cancelado")
        
        resp = q.order("fecha_cirugia").order("hora_inicio").execute()
        rows = resp.data or []
        necesita_lios = any(
            r.get("lio_propuesto") is None and (r.get("asesorias_quirurgicas") or r.get("checklist_prequirurgico"))
            for r in rows
        )
        lios_cache = obtener_lios_comerciales() if necesita_lios else []
        return [_hidratar_lio_metadata_turno(r, lios_cache=lios_cache) for r in rows]
    except Exception as e:
        logger.error(f"Error al obtener turnos de quirófano: {e}")
        return []

def get_turno_quirofano_by_id(turno_id: str) -> Optional[Dict[str, Any]]:
    if not supabase or not turno_id:
        return None
    try:
        resp = supabase.table("turnos_quirofano").select("*, pacientes(*), quirofanos(id, nombre, codigo, color, mostrar_en_pizarra, mostrar_en_recepcion, tipo_sala, permite_simultaneos, capacidad_simultanea), asesorias_quirurgicas(medico_derivador_nombre, medico_derivador_matricula, practica_nombre, practica_codigo, ojo, checklist_prequirurgico)").eq("id", turno_id).limit(1).execute()
        if resp.data and len(resp.data) > 0:
            lios_cache = obtener_lios_comerciales()
            return _hidratar_lio_metadata_turno(resp.data[0], lios_cache=lios_cache)
        return None
    except Exception as e:
        logger.error(f"Error al obtener turno por ID {turno_id}: {e}")
        return None

COLUMN_KEYS_TURNOS_QUIROFANO = {
    "lleva_lente", "es_torico", "lente_torico_valor", "lente_torico_eje", "lente_incision_grados", "observaciones_quirofano", "llegada_at", "ingreso_pre_quirofano_at", "inicio_cirugia_at", "fin_cirugia_at",
    "instrumentador_nombre", "medico_derivador_nombre", "observaciones_intraoperatorias", "descripcion_cirugia",
    "asesoria_id", "paciente_id", "quirofano_id", "fecha_cirugia", "hora_inicio", "hora_citacion_paciente", "secuencia_ojo",
    "duracion_minutos", "ojo", "es_bilateral_escalonada", "turno_par_id", "cirujano_id",
    "cirujano_nombre", "ayudante_nombre", "anestesiologo_nombre", "medico_derivador_nombre",
    "practica_codigo", "practica_nombre", "codigo_obra_social", "obra_social", "plan_obra_social",
    "token_autorizacion", "lente_tipo", "lente_dioptria", "lente_lote", "lente_serie", "lente_vencimiento", "lente_foto_url",
    "checklist_seguridad_quirurgica", "parte_quirurgico_pdf_url", "tipo_anestesia",
    "checks_adicionales", "estado", "motivo_cancelacion", "consentimiento_estado", "consentimiento_token",
    "consentimiento_pdf_url", "consentimiento_enviado_at", "consentimiento_firmado_at",
    "consentimiento_firma_ip", "consentimiento_firma_img", "observaciones", "usuario_alta",
    "lio_calculado", "lio_calculado_at", "lio_calculado_por", "lio_calculo_opciones",
    "lio_stock_reservado", "lio_stock_reservado_at", "lio_stock_observaciones", "lio_opcion_implantada_id"
}

def verificar_solapamiento_turno_quirofano(
    quirofano_id: str,
    fecha_cirugia: str,
    hora_inicio: str,
    duracion_minutos: int = 20,
    cirujano_id: Optional[int] = None,
    cirujano_nombre: Optional[str] = None,
    excluir_turno_id: Optional[str] = None
) -> Optional[Dict[str, Any]]:
    """
    Verifica si existe solapamiento:
    1. En la misma sala y fecha ('sala').
    2. Del mismo cirujano en otra sala en el mismo horario ('cirujano').
    """
    if not supabase or not quirofano_id or not fecha_cirugia or not hora_inicio:
        return None
    try:
        def a_minutos(h_str: str) -> int:
            partes = str(h_str)[:5].split(":")
            return int(partes[0]) * 60 + int(partes[1])

        def minutos_a_hora(m: int) -> str:
            return f"{m // 60:02d}:{m % 60:02d}"

        h_ini_min = a_minutos(hora_inicio)
        h_fin_min = h_ini_min + (duracion_minutos or 20)

        # 0. Consultar configuración de la sala (simultaneidad y capacidad máxima)
        permite_simultaneos = False
        capacidad_max = 1
        sala_nombre = "Sala"
        try:
            q_conf = supabase.table("quirofanos").select("id, nombre, permite_simultaneos, capacidad_simultanea").eq("id", quirofano_id).limit(1).execute()
            if q_conf.data and len(q_conf.data) > 0:
                sala_info = q_conf.data[0]
                sala_nombre = sala_info.get("nombre") or "Sala"
                permite_simultaneos = bool(sala_info.get("permite_simultaneos", False))
                capacidad_max = max(1, int(sala_info.get("capacidad_simultanea") or 1)) if permite_simultaneos else 1
        except Exception as e_q:
            logger.warning(f"Aviso al consultar capacidad de quirófano {quirofano_id}: {e_q}")

        # 1. Comprobar turnos en la misma sala
        res_sala = supabase.table("turnos_quirofano").select(
            "id, hora_inicio, duracion_minutos, estado, quirofano_id, pacientes(nombre)"
        ).eq("quirofano_id", quirofano_id).eq("fecha_cirugia", fecha_cirugia).neq("estado", "cancelado").execute()
        turnos_sala = res_sala.data or []

        turnos_solapados = []
        for t in turnos_sala:
            if excluir_turno_id and str(t.get("id")) == str(excluir_turno_id):
                continue
            if not t.get("hora_inicio"):
                continue
            t_ini = a_minutos(t["hora_inicio"])
            t_dur = t.get("duracion_minutos") or 20
            t_fin = t_ini + t_dur

            if max(h_ini_min, t_ini) < min(h_fin_min, t_fin):
                pac_nombre = (t.get("pacientes") or {}).get("nombre") or "Otro Paciente"
                turnos_solapados.append({
                    "turno_id": t.get("id"),
                    "paciente": pac_nombre,
                    "hora_inicio": t.get("hora_inicio", "")[:5],
                    "hora_fin": minutos_a_hora(t_fin)
                })

        if permite_simultaneos:
            if len(turnos_solapados) >= capacidad_max:
                primer_conflicto = turnos_solapados[0]
                nombres_pac = ", ".join([ts["paciente"] for ts in turnos_solapados[:3]])
                return {
                    "tipo": "sala_cupo_lleno",
                    "capacidad": capacidad_max,
                    "ocupados": len(turnos_solapados),
                    "paciente": nombres_pac,
                    "hora_inicio": primer_conflicto["hora_inicio"],
                    "hora_fin": primer_conflicto["hora_fin"],
                    "mensaje": f"Cupo Completo: La sala '{sala_nombre}' ya alcanzó su capacidad máxima de {capacidad_max} pacientes simultáneos en este horario ({nombres_pac})."
                }
        else:
            if len(turnos_solapados) > 0:
                primer_conflicto = turnos_solapados[0]
                return {
                    "tipo": "sala",
                    "turno_id": primer_conflicto["turno_id"],
                    "paciente": primer_conflicto["paciente"],
                    "hora_inicio": primer_conflicto["hora_inicio"],
                    "hora_fin": primer_conflicto["hora_fin"],
                    "mensaje": f"Superposición de Horario: La sala '{sala_nombre}' ya está ocupada por el turno de {primer_conflicto['paciente']} de {primer_conflicto['hora_inicio']} a {primer_conflicto['hora_fin']} hs."
                }

        # 2. Comprobar turnos del mismo cirujano en otras salas
        c_norm = (cirujano_nombre or "").strip().lower()
        if cirujano_id or c_norm:
            res_cirujano = supabase.table("turnos_quirofano").select(
                "id, hora_inicio, duracion_minutos, estado, quirofano_id, cirujano_id, cirujano_nombre, quirofanos(nombre), pacientes(nombre)"
            ).eq("fecha_cirugia", fecha_cirugia).neq("estado", "cancelado").neq("quirofano_id", quirofano_id).execute()
            turnos_otros = res_cirujano.data or []

            for t in turnos_otros:
                if excluir_turno_id and str(t.get("id")) == str(excluir_turno_id):
                    continue
                if not t.get("hora_inicio"):
                    continue

                mismo_id = cirujano_id and t.get("cirujano_id") and int(t["cirujano_id"]) == int(cirujano_id)
                mismo_nom = c_norm and (t.get("cirujano_nombre") or "").strip().lower() == c_norm

                if mismo_id or mismo_nom:
                    t_ini = a_minutos(t["hora_inicio"])
                    t_dur = t.get("duracion_minutos") or 20
                    t_fin = t_ini + t_dur

                    if max(h_ini_min, t_ini) < min(h_fin_min, t_fin):
                        pac_nombre = (t.get("pacientes") or {}).get("nombre") or "Otro Paciente"
                        sala_nom = (t.get("quirofanos") or {}).get("nombre") or "Otra Sala"
                        return {
                            "tipo": "cirujano",
                            "turno_id": t.get("id"),
                            "paciente": pac_nombre,
                            "sala": sala_nom,
                            "hora_inicio": t.get("hora_inicio", "")[:5],
                            "hora_fin": minutos_a_hora(t_fin)
                        }

        return None
    except Exception as e:
        logger.warning(f"Error verificando solapamiento: {e}")
        return None

def get_asesorias_confirmadas_pendientes() -> List[Dict[str, Any]]:
    """
    Retorna los casos de cirugías confirmadas o en proceso desde asesoramiento quirúrgico con sus pacientes
    que tienen turnos pendientes de agendamiento en quirófano.
    Desdobla automáticamente los casos bilaterales escalonados en 1er Ojo y 2do Ojo
    para permitir agendarlos en fechas quirúrgicas independientes.
    """
    if not supabase:
        return []
    try:
        resp = supabase.table("asesorias_quirurgicas").select(f"*, pacientes({_PACIENTES_RESUMEN_COLS})").in_("estado", ["confirmado", "programado"]).order("created_at", desc=True).execute()
        casos = resp.data or []
        
        # Optimización: Obtener turnos existentes de todas las asesorías en lotes acotados (evita N+1 y URLs enormes)
        casos_ids = [str(c["id"]) for c in casos if c.get("id") and not es_borrador_o_nulo(c.get("id"))]
        turnos_por_asesoria: Dict[str, List[Dict[str, Any]]] = {}
        reprogramados_por_asesoria: Dict[str, set] = {}
        if casos_ids:
            try:
                for i in range(0, len(casos_ids), 80):
                    chunk_ids = casos_ids[i:i + 80]
                    t_resp = supabase.table("turnos_quirofano") \
                        .select("id, asesoria_id, ojo, fecha_cirugia, hora_inicio, estado, motivo_cancelacion") \
                        .in_("asesoria_id", chunk_ids) \
                        .execute()
                    for t in (t_resp.data or []):
                        as_id = t.get("asesoria_id")
                        if not as_id:
                            continue
                        if t.get("estado") == "cancelado":
                            if t.get("motivo_cancelacion") == "reprogramado_asesoramiento":
                                reprogramados_por_asesoria.setdefault(as_id, set()).add((t.get("ojo") or "OD").upper())
                            continue
                        turnos_por_asesoria.setdefault(as_id, []).append(t)
            except Exception as e_t:
                logger.warning(f"Aviso al cargar turnos en lote para asesorias confirmadas: {e_t}")

        resultado = []
        lios_cache = obtener_lios_comerciales() if casos else []
        for caso in casos:
            asesoria_id = caso["id"]
            turnos_existentes = turnos_por_asesoria.get(asesoria_id, [])
            
            ojo_caso = caso.get("ojo") or "OD"
            
            # Extraer metadata bilateral
            chk = caso.get("checklist_prequirurgico") or {}
            meta_bilateral = chk.get("_meta_bilateral") if isinstance(chk, dict) else {}
            modalidad = (meta_bilateral or {}).get("modalidad") or caso.get("modalidad_bilateral")
            
            # Si no está explícito pero es catarata/faco/vitrec y ojo == AO, asumir escalonada
            nom = (caso.get("practica_nombre") or "").lower()
            if ojo_caso == "AO" and not modalidad:
                if "catarata" in nom or "faco" in nom or "lio" in nom or "vitrec" in nom or "glaucoma" in nom or "trabecu" in nom:
                    modalidad = "escalonada"
                else:
                    modalidad = "simultanea"
                    
            if ojo_caso == "AO" and modalidad == "escalonada":
                orden = (meta_bilateral or {}).get("orden") or caso.get("orden_ojos_escalonada") or "OD_primero"
                ojo_1 = "OD" if orden == "OD_primero" else "OI"
                ojo_2 = "OI" if orden == "OD_primero" else "OD"
                
                tiene_t1 = any(t.get("ojo") == ojo_1 for t in turnos_existentes)
                tiene_t2 = any(t.get("ojo") == ojo_2 for t in turnos_existentes)
                
                f_2do = (meta_bilateral or {}).get("fecha_definitiva_2do_ojo") or (meta_bilateral or {}).get("fecha_probable_2do_ojo") or caso.get("fecha_probable_2do_ojo")
                reprog_ojos = reprogramados_por_asesoria.get(asesoria_id, set())
                
                codigo_base = asegurar_codigo_caso(caso)

                if not tiene_t1:
                    c1 = dict(caso)
                    c1["sub_ojo"] = ojo_1
                    c1["es_sub_turno"] = True
                    c1["sub_ojo_etiqueta"] = f"1er Ojo ({ojo_1})"
                    c1["id_compuesto"] = f"{caso['id']}_{ojo_1}"
                    c1["codigo_caso"] = codigo_base
                    c1["codigo_turno"] = f"{codigo_base}-{ojo_1}"
                    c1["fecha_sugerida"] = caso.get("fecha_definitiva_cirugia") or caso.get("fecha_probable_cirugia")
                    c1["ojo_pendiente"] = ojo_1
                    c1["fecha_sugerida_pendiente"] = c1["fecha_sugerida"]
                    c1["reprogramado_asesoramiento"] = ojo_1 in reprog_ojos

                    # Extraer datos de cálculo de LIO para Ojo 1
                    lio_1 = (chk.get(f"_lio_calculo_{ojo_1}") if isinstance(chk, dict) else None)
                    opciones_1 = (lio_1.get("opciones") if isinstance(lio_1, dict) else None) or caso.get("lio_calculo_opciones") or []
                    es_calc_1 = bool(lio_1.get("lio_calculado")) if isinstance(lio_1, dict) else bool(caso.get("lio_calculado"))
                    por_1 = (lio_1.get("lio_calculado_por") if isinstance(lio_1, dict) else None) or caso.get("lio_calculado_por")

                    c1["lio_calculado"] = es_calc_1
                    c1["lio_calculado_por"] = por_1
                    c1["lio_calculo_opciones"] = opciones_1

                    if opciones_1:
                        ppal_1 = next((op for op in opciones_1 if op.get("tipo_opcion") == "principal"), opciones_1[0])
                        c1["lente_tipo"] = ppal_1.get("modelo")
                        c1["lente_dioptria"] = ppal_1.get("dioptria")
                        c1["es_torico"] = bool(ppal_1.get("es_torico"))
                        c1["lente_torico_valor"] = int(ppal_1.get("torico_valor")) if str(ppal_1.get("torico_valor")).isdigit() else (3 if ppal_1.get("es_torico") else 0)
                        c1["lente_torico_eje"] = int(ppal_1.get("torico_eje")) if str(ppal_1.get("torico_eje")).isdigit() else 90
                        c1["lio_formula"] = ppal_1.get("formula")
                        c1["lio_target_refractivo"] = ppal_1.get("target_refractivo")
                        c1["lleva_lente"] = True

                    _hidratar_lio_metadata_turno(c1, caso, ojo_override=ojo_1, lios_cache=lios_cache)
                    resultado.append(c1)
                    
                if not tiene_t2:
                    c2 = dict(caso)
                    c2["sub_ojo"] = ojo_2
                    c2["es_sub_turno"] = True
                    c2["sub_ojo_etiqueta"] = f"2do Ojo ({ojo_2})"
                    c2["id_compuesto"] = f"{caso['id']}_{ojo_2}"
                    c2["codigo_caso"] = codigo_base
                    c2["codigo_turno"] = f"{codigo_base}-{ojo_2}"
                    c2["fecha_sugerida"] = f_2do
                    c2["ojo_pendiente"] = ojo_2
                    c2["fecha_sugerida_pendiente"] = f_2do
                    c2["reprogramado_asesoramiento"] = ojo_2 in reprog_ojos

                    # Extraer datos de cálculo de LIO para Ojo 2
                    lio_2 = (chk.get(f"_lio_calculo_{ojo_2}") if isinstance(chk, dict) else None)
                    opciones_2 = (lio_2.get("opciones") if isinstance(lio_2, dict) else None) or []
                    es_calc_2 = bool(lio_2.get("lio_calculado")) if isinstance(lio_2, dict) else False
                    por_2 = (lio_2.get("lio_calculado_por") if isinstance(lio_2, dict) else None) or caso.get("lio_calculado_por")

                    c2["lio_calculado"] = es_calc_2
                    c2["lio_calculado_por"] = por_2
                    c2["lio_calculo_opciones"] = opciones_2

                    if opciones_2:
                        ppal_2 = next((op for op in opciones_2 if op.get("tipo_opcion") == "principal"), opciones_2[0])
                        c2["lente_tipo"] = ppal_2.get("modelo")
                        c2["lente_dioptria"] = ppal_2.get("dioptria")
                        c2["es_torico"] = bool(ppal_2.get("es_torico"))
                        c2["lente_torico_valor"] = int(ppal_2.get("torico_valor")) if str(ppal_2.get("torico_valor")).isdigit() else (3 if ppal_2.get("es_torico") else 0)
                        c2["lente_torico_eje"] = int(ppal_2.get("torico_eje")) if str(ppal_2.get("torico_eje")).isdigit() else 90
                        c2["lio_formula"] = ppal_2.get("formula")
                        c2["lio_target_refractivo"] = ppal_2.get("target_refractivo")
                        c2["lleva_lente"] = True

                    _hidratar_lio_metadata_turno(c2, caso, ojo_override=ojo_2, lios_cache=lios_cache)
                    resultado.append(c2)
            else:
                # Caso Unilateral (OD u OI) o AO Simultáneo: pendiente si no tiene turno activo y está confirmado o programado
                if len(turnos_existentes) == 0 and caso.get("estado") in ["confirmado", "programado"]:
                    codigo_base = asegurar_codigo_caso(caso)
                    c_uni = dict(caso)
                    c_uni["id_compuesto"] = caso["id"]
                    c_uni["codigo_caso"] = codigo_base
                    c_uni["codigo_turno"] = f"{codigo_base}-{ojo_caso}"
                    c_uni["fecha_sugerida"] = caso.get("fecha_definitiva_cirugia") or caso.get("fecha_probable_cirugia")
                    c_uni["ojo_pendiente"] = ojo_caso
                    c_uni["fecha_sugerida_pendiente"] = c_uni["fecha_sugerida"]
                    c_uni["reprogramado_asesoramiento"] = bool(reprogramados_por_asesoria.get(asesoria_id))

                    lio_u = (chk.get(f"_lio_calculo_{ojo_caso}") if isinstance(chk, dict) else None)
                    opciones_u = (lio_u.get("opciones") if isinstance(lio_u, dict) else None) or caso.get("lio_calculo_opciones") or []
                    es_calc_u = bool(lio_u.get("lio_calculado")) if isinstance(lio_u, dict) else bool(caso.get("lio_calculado"))
                    por_u = (lio_u.get("lio_calculado_por") if isinstance(lio_u, dict) else None) or caso.get("lio_calculado_por")

                    c_uni["lio_calculado"] = es_calc_u
                    c_uni["lio_calculado_por"] = por_u
                    c_uni["lio_calculo_opciones"] = opciones_u

                    if opciones_u:
                        ppal_u = next((op for op in opciones_u if op.get("tipo_opcion") == "principal"), opciones_u[0])
                        c_uni["lente_tipo"] = ppal_u.get("modelo")
                        c_uni["lente_dioptria"] = ppal_u.get("dioptria")
                        c_uni["es_torico"] = bool(ppal_u.get("es_torico"))
                        c_uni["lente_torico_valor"] = int(ppal_u.get("torico_valor")) if str(ppal_u.get("torico_valor")).isdigit() else (3 if ppal_u.get("es_torico") else 0)
                        c_uni["lente_torico_eje"] = int(ppal_u.get("torico_eje")) if str(ppal_u.get("torico_eje")).isdigit() else 90
                        c_uni["lio_formula"] = ppal_u.get("formula")
                        c_uni["lio_target_refractivo"] = ppal_u.get("target_refractivo")
                        c_uni["lleva_lente"] = True

                    _hidratar_lio_metadata_turno(c_uni, caso, ojo_override=ojo_caso, lios_cache=lios_cache)
                    resultado.append(c_uni)
                    
        return resultado
    except Exception as e:
        logger.error(f"Error al listar asesorías confirmadas para quirófano: {e}")
        return []

def evaluar_y_sincronizar_estado_caso_quirurgico(
    asesoria_id: str,
    turno_origen: Optional[Dict[str, Any]] = None,
    nuevo_estado_turno: Optional[str] = None,
    forzar_etapa_manual: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Único wrapper de persistencia de máquina de estados sobre `resolver_estado_caso_quirurgico`.
    Consulta `turnos_quirofano` estrictamente por `asesoria_id` (sin fallback por `paciente_id`).
    """
    if not supabase or not asesoria_id:
        return {}
    try:
        res_a = supabase.table("asesorias_quirurgicas").select("*").eq("id", asesoria_id).limit(1).execute()
        if not res_a.data:
            return {}
        asesoria = res_a.data[0]
        checklist = dict(asesoria.get("checklist_prequirurgico") or {})
        meta_bilateral = dict(checklist.get("_meta_bilateral") or {})

        res_turnos = supabase.table("turnos_quirofano").select("*").eq("asesoria_id", asesoria_id).neq("estado", "cancelado").execute()
        turnos = res_turnos.data or []

        ctx = _resolver_contexto_bilateral(asesoria, turnos)
        es_bilateral = ctx["es_bilateral"]
        od_operado = ctx["od_operado"]
        oi_operado = ctx["oi_operado"]
        ambos_operados = ctx["ambos_operados"]

        presupuesto_estado = None
        if asesoria.get("presupuesto_id"):
            try:
                rp_e = supabase.table("presupuestos").select("estado").eq("id", asesoria["presupuesto_id"]).limit(1).execute()
                if rp_e.data:
                    presupuesto_estado = rp_e.data[0].get("estado")
            except Exception:
                pass

        estado_resuelto = resolver_estado_caso_quirurgico(
            asesoria,
            turnos,
            presupuesto_estado=presupuesto_estado,
            forzar_etapa_manual=forzar_etapa_manual,
        )

        payload_upd: Dict[str, Any] = {"updated_at": "now()", "estado": estado_resuelto}

        if not es_bilateral:
            if estado_resuelto == "operado":
                if turno_origen and turno_origen.get("fecha_cirugia"):
                    payload_upd["fecha_definitiva_cirugia"] = turno_origen["fecha_cirugia"]
                if turno_origen and turno_origen.get("parte_quirurgico_pdf_url"):
                    payload_upd["parte_quirurgico_pdf_url"] = turno_origen["parte_quirurgico_pdf_url"]
        else:
            progreso_bilateral = {
                "es_bilateral": True,
                "od_operado": od_operado,
                "oi_operado": oi_operado,
                "ambos_operados": ambos_operados,
                "total_ojos_operados": 2 if ambos_operados else (1 if (od_operado or oi_operado) else 0),
                "total_ojos_requeridos": 2,
            }
            primer_ojo = ctx["primer_ojo"]
            segundo_ojo = ctx["segundo_ojo"]
            turnos_primer_ojo = [t for t in turnos if (t.get("ojo") or "").upper() in (primer_ojo, "AO")]
            turnos_segundo_ojo = [t for t in turnos if (t.get("ojo") or "").upper() in (segundo_ojo, "AO")]

            if turnos_primer_ojo and turnos_primer_ojo[0].get("fecha_cirugia"):
                payload_upd["fecha_definitiva_cirugia"] = turnos_primer_ojo[0]["fecha_cirugia"]
            if turnos_segundo_ojo and turnos_segundo_ojo[0].get("fecha_cirugia"):
                meta_bilateral["fecha_definitiva_2do_ojo"] = turnos_segundo_ojo[0]["fecha_cirugia"]

            payload_upd["checklist_prequirurgico"] = {
                **checklist,
                "_progreso_bilateral": progreso_bilateral,
                "_meta_bilateral": meta_bilateral,
            }
            if estado_resuelto == "operado" and turno_origen and turno_origen.get("parte_quirurgico_pdf_url"):
                payload_upd["parte_quirurgico_pdf_url"] = turno_origen["parte_quirurgico_pdf_url"]

        supabase.table("asesorias_quirurgicas").update(payload_upd).eq("id", asesoria_id).execute()
        logger.info(f"Asesoría {asesoria_id} sincronizada integralmente: estado '{estado_resuelto}' (Bilateral: {es_bilateral}, Ambos operados: {ambos_operados})")

        # Sincronizar automáticamente hacia el presupuesto
        if payload_upd.get("estado"):
            try:
                sincronizar_presupuesto_desde_caso_quirurgico(
                    asesoria_id=asesoria_id,
                    nuevo_estado_asesoria=payload_upd.get("estado"),
                    origen="QUIROFANO_EVALUACION"
                )
            except Exception as e_sp_q:
                logger.warning(f"Aviso al sincronizar presupuesto desde quirofano: {e_sp_q}")

        return payload_upd
    except Exception as e:
        logger.error(f"Error en evaluar_y_sincronizar_estado_caso_quirurgico para asesoria {asesoria_id}: {e}")
        return {}

def _resolver_modelo_lio_id_por_nombre(modelo_nombre: Optional[str]) -> Optional[str]:
    """Busca el UUID en `modelos_lio` a partir del nombre comercial/clínico ('Modelo (Marca)' o 'Modelo')."""
    raw = str(modelo_nombre or "").strip()
    if not raw or not supabase:
        return None
    try:
        modelos = get_modelos_lio(solo_activos=False)
        raw_up = raw.upper()
        sin_marca = re.sub(r"\s*\([^)]*\)\s*$", "", raw_up).strip()
        for m in modelos:
            mod_up = str(m.get("modelo") or "").strip().upper()
            full_up = f"{mod_up} ({str(m.get('marca') or '').strip().upper()})".strip()
            if raw_up == full_up or raw_up == mod_up or (sin_marca and sin_marca == mod_up):
                return m.get("id")
        cod = _extraer_codigo_canonico_lio(sin_marca or raw_up)
        if cod:
            for m in modelos:
                if _extraer_codigo_canonico_lio(m.get("modelo")) == cod and m.get("activo", True):
                    return m.get("id")
    except Exception as e_res_id:
        logger.debug(f"Aviso resolviendo modelo_lio_id para '{raw}': {e_res_id}")
    return None


def _norm_diop_cmp(val: Any) -> str:
    s = str(val or "").strip().replace(",", ".").replace("+", "")
    if not s:
        return ""
    try:
        return f"{float(s):.2f}"
    except Exception:
        return s.upper()


def resolve_effective_lio(
    nodo_lio: Optional[Dict[str, Any]],
    fallback: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Resolver único de LIO efectivo para HCE, modales de quirófano y Protocolo Quirúrgico PDF.
    Retorna:
      - effective_lens: los 6 campos ópticos vigentes (override si está activo, o plan médico principal).
      - original_medical_plan: plan original sellado por el cirujano (preservado).
      - is_overridden: bool indicando si existe un override activo desde quirófano.
      - audit: { modificado_por, modificado_at, motivo } o None.
      - estado_lio: 'sellado' | 'borrador' | 'pendiente'.
    """
    nodo = nodo_lio if isinstance(nodo_lio, dict) else {}
    fb = fallback if isinstance(fallback, dict) else {}
    opciones = list(nodo.get("opciones") or fb.get("lio_calculo_opciones") or [])
    ppal = next(
        (o for o in opciones if isinstance(o, dict) and o.get("tipo_opcion") == "principal"),
        opciones[0] if (opciones and isinstance(opciones[0], dict)) else {},
    )
    ov = nodo.get("override_quirofano") if isinstance(nodo.get("override_quirofano"), dict) else (
        fb.get("override_quirofano") if isinstance(fb.get("override_quirofano"), dict) else {}
    )
    is_overridden = bool(ov.get("activo"))
    lente_qx = ov.get("lente_aplicado_quirofano") if (is_overridden and isinstance(ov.get("lente_aplicado_quirofano"), dict)) else {}
    orig_med = (
        ov.get("calculo_medico_original")
        if isinstance(ov.get("calculo_medico_original"), dict)
        else (
            {
                "modelo": ppal.get("modelo"),
                "dioptria": ppal.get("dioptria"),
                "es_torico": bool(ppal.get("es_torico")),
                "torico_valor": ppal.get("torico_valor"),
                "torico_eje": ppal.get("torico_eje"),
                "lente_incision_grados": ppal.get("lente_incision_grados"),
                "calculado_por": nodo.get("lio_calculado_por") or fb.get("lio_calculado_por"),
                "calculado_at": nodo.get("lio_calculado_at") or fb.get("lio_calculado_at"),
            }
            if ppal
            else None
        )
    )

    src = lente_qx if is_overridden else (ppal or {})
    effective_lens = {
        "lente_tipo": src.get("modelo") or src.get("lente_tipo") or fb.get("lente_tipo") or "",
        "lente_dioptria": src.get("dioptria") or src.get("lente_dioptria") or fb.get("lente_dioptria") or "",
        "es_torico": bool(src.get("es_torico") if "es_torico" in src else fb.get("es_torico", False)),
        "lente_torico_valor": src.get("torico_valor") if "torico_valor" in src else (
            src.get("lente_torico_valor") if "lente_torico_valor" in src else fb.get("lente_torico_valor")
        ),
        "lente_torico_eje": src.get("torico_eje") if "torico_eje" in src else (
            src.get("lente_torico_eje") if "lente_torico_eje" in src else fb.get("lente_torico_eje")
        ),
        "lente_incision_grados": src.get("lente_incision_grados") if "lente_incision_grados" in src else fb.get("lente_incision_grados"),
    }

    lio_calculado = bool(nodo.get("lio_calculado") if "lio_calculado" in nodo else fb.get("lio_calculado", False))
    if lio_calculado:
        estado_lio = "sellado"
    elif len(opciones) > 0:
        estado_lio = "borrador"
    else:
        estado_lio = "pendiente"

    audit = (
        {
            "modificado_por": ov.get("modificado_por"),
            "modificado_at": ov.get("modificado_at"),
            "motivo": ov.get("motivo"),
        }
        if is_overridden
        else None
    )

    return {
        "effective_lens": effective_lens,
        "original_medical_plan": orig_med,
        "is_overridden": is_overridden,
        "audit": audit,
        "override_quirofano": ov if ov else {"activo": False},
        "lio_calculado": lio_calculado,
        "estado_lio": estado_lio,
        "lio_calculado_por": nodo.get("lio_calculado_por") or fb.get("lio_calculado_por"),
        "lio_calculado_at": nodo.get("lio_calculado_at") or fb.get("lio_calculado_at"),
        "lio_formula": ppal.get("formula") or fb.get("lio_formula"),
        "lio_target_refractivo": ppal.get("target_refractivo") or fb.get("lio_target_refractivo"),
        "lio_calculo_opciones": opciones,
    }


def _procesar_lio_desde_quirofano(
    calc_prev: Optional[Dict[str, Any]],
    datos_turno: Dict[str, Any],
    lio_propuesto: Optional[Dict[str, Any]],
    huella_actual: Any,
    lios_cache: Optional[List[Dict[str, Any]]] = None,
) -> Optional[Dict[str, Any]]:
    """
    Ejecuta Escenario A (si el ojo aún no estaba calculado y Quirófano ingresa modelo + dioptría)
    y Escenario B (si ya estaba calculado y Quirófano cambia modelo/dioptría/toricidad: preserva
    las opciones originales del médico y registra `override_quirofano` + historial).
    Retorna el nuevo nodo `_lio_calculo_{ojo}` o None si no hubo carga ni cambios de LIO.
    """
    if datos_turno.get("lleva_lente") is False:
        return None

    modelo_qx = str(datos_turno.get("lente_tipo") or "").strip()
    dioptria_qx = str(datos_turno.get("lente_dioptria") or "").strip()
    if not modelo_qx and not dioptria_qx:
        return None

    estaba_calculado = bool(isinstance(calc_prev, dict) and calc_prev.get("lio_calculado"))
    es_torico_qx = bool(datos_turno.get("es_torico", False))
    t_val_raw = datos_turno.get("lente_torico_valor")
    t_eje_raw = datos_turno.get("lente_torico_eje")
    torico_valor_qx = str(t_val_raw).strip() if (es_torico_qx and t_val_raw not in (None, "", 0, "0")) else None
    torico_eje_qx = str(t_eje_raw).strip() if (es_torico_qx and t_eje_raw not in (None, "", 0, "0")) else None
    inc_raw = datos_turno.get("lente_incision_grados")
    incision_qx = str(inc_raw).strip() if inc_raw not in (None, "") else None

    usuario = str(datos_turno.get("usuario_operador") or datos_turno.get("modificado_por") or "Quirófano").strip()
    motivo = str(datos_turno.get("motivo_override") or "").strip() or None
    ahora_iso = datetime.now(timezone.utc).isoformat()
    modelo_lio_id_qx = datos_turno.get("modelo_lio_id") or _resolver_modelo_lio_id_por_nombre(modelo_qx)

    # ESCENARIO A: no estaba calculado y Quirófano carga modelo + dioptría válidos
    if not estaba_calculado:
        if not modelo_qx or not dioptria_qx:
            return None
        opcion_qx = {
            "id": "opt-quirofano",
            "tipo_opcion": "principal",
            "modelo": modelo_qx,
            "modelo_lio_id": modelo_lio_id_qx,
            "dioptria": dioptria_qx,
            "es_torico": es_torico_qx,
            "torico_valor": torico_valor_qx,
            "torico_eje": torico_eje_qx,
            "lente_incision_grados": incision_qx,
            "origen": "quirofano",
        }
        disc = _evaluar_discrepancia_comercial_clinica(
            lio_propuesto, opcion_qx, usuario=usuario, lios_comerciales_cache=lios_cache
        )
        return {
            "lio_calculado": True,
            "lio_calculado_at": ahora_iso,
            "lio_calculado_por": f"{usuario} (Cargado en Quirófano)",
            "origen_calculo": "quirofano",
            "opciones": [opcion_qx],
            "lio_propuesto_ref": huella_actual,
            "discrepancia_comercial_clinica": disc,
            "override_quirofano": {"activo": False},
            "historial_overrides": list((calc_prev or {}).get("historial_overrides") or []),
        }

    # ESCENARIO B: ya estaba calculado; verificar si hubo modificación real respecto al estado operativo vigente
    if not modelo_qx:
        return None

    opciones_prev = list((calc_prev or {}).get("opciones") or [])
    ppal_prev = next((o for o in opciones_prev if isinstance(o, dict) and o.get("tipo_opcion") == "principal"), opciones_prev[0] if opciones_prev else {})
    prev_ov = (calc_prev or {}).get("override_quirofano") or {}
    op_vigente = (
        prev_ov.get("lente_aplicado_quirofano")
        if (isinstance(prev_ov, dict) and prev_ov.get("activo") and isinstance(prev_ov.get("lente_aplicado_quirofano"), dict))
        else ppal_prev
    ) or {}

    def _firma(op: Dict[str, Any]):
        es_t = bool(op.get("es_torico"))
        tv = str(op.get("torico_valor") or op.get("lente_torico_valor") or "").strip() if es_t else ""
        te = str(op.get("torico_eje") or op.get("lente_torico_eje") or "").strip() if es_t else ""
        inc = str(op.get("lente_incision_grados") if op.get("lente_incision_grados") not in (None, "") else "").strip()
        return (
            str(op.get("modelo") or op.get("lente_tipo") or "").strip().upper(),
            _norm_diop_cmp(op.get("dioptria") or op.get("lente_dioptria")),
            es_t,
            "" if tv in ("0", "None") else tv.upper(),
            "" if te in ("0", "None") else te.upper(),
            "" if inc == "None" else inc,
        )

    nuevo_op = {
        "modelo": modelo_qx,
        "modelo_lio_id": modelo_lio_id_qx,
        "dioptria": dioptria_qx or str(op_vigente.get("dioptria") or ""),
        "es_torico": es_torico_qx,
        "torico_valor": torico_valor_qx,
        "torico_eje": torico_eje_qx,
        "lente_incision_grados": incision_qx,
    }
    if _firma(nuevo_op) == _firma(op_vigente):
        return None

    calc_medico_original = (
        prev_ov.get("calculo_medico_original")
        if (isinstance(prev_ov, dict) and isinstance(prev_ov.get("calculo_medico_original"), dict))
        else {
            "modelo": ppal_prev.get("modelo"),
            "modelo_lio_id": ppal_prev.get("modelo_lio_id"),
            "dioptria": ppal_prev.get("dioptria"),
            "es_torico": bool(ppal_prev.get("es_torico")),
            "torico_valor": ppal_prev.get("torico_valor"),
            "torico_eje": ppal_prev.get("torico_eje"),
            "lente_incision_grados": ppal_prev.get("lente_incision_grados"),
            "calculado_por": (calc_prev or {}).get("lio_calculado_por"),
            "calculado_at": (calc_prev or {}).get("lio_calculado_at"),
            "origen": (calc_prev or {}).get("origen_calculo") or "medico",
        }
    )

    historial = list((calc_prev or {}).get("historial_overrides") or [])
    historial.append({
        "fecha": ahora_iso,
        "usuario": usuario,
        "motivo": motivo,
        "anterior": {
            "modelo": op_vigente.get("modelo"),
            "dioptria": op_vigente.get("dioptria"),
            "es_torico": bool(op_vigente.get("es_torico")),
            "torico_valor": op_vigente.get("torico_valor"),
            "torico_eje": op_vigente.get("torico_eje"),
            "lente_incision_grados": op_vigente.get("lente_incision_grados"),
        },
        "nuevo": copy.deepcopy(nuevo_op),
    })

    # Si Quirófano revirtió al plan original del médico
    reconciliado_con_original = (_firma(nuevo_op) == _firma(ppal_prev)) if ppal_prev else False
    override_obj = (
        {"activo": False, "calculo_medico_original": calc_medico_original, "revertido_por": usuario, "revertido_at": ahora_iso}
        if reconciliado_con_original
        else {
            "activo": True,
            "calculo_medico_original": calc_medico_original,
            "lente_aplicado_quirofano": nuevo_op,
            "modificado_por": usuario,
            "modificado_at": ahora_iso,
            "motivo": motivo,
        }
    )
    disc = _evaluar_discrepancia_comercial_clinica(
        lio_propuesto,
        ppal_prev if reconciliado_con_original else nuevo_op,
        usuario=usuario,
        lios_comerciales_cache=lios_cache,
    )

    return {
        **copy.deepcopy(calc_prev or {}),
        "lio_calculado": True,
        "origen_calculo": (calc_prev or {}).get("origen_calculo") or "medico",
        "opciones": opciones_prev,  # Se preservan intactas las opciones originales del cirujano
        "lio_propuesto_ref": huella_actual or (calc_prev or {}).get("lio_propuesto_ref"),
        "discrepancia_comercial_clinica": disc,
        "override_quirofano": override_obj,
        "historial_overrides": historial,
    }


def _campos_lio_para_turno_desde_asesoria(
    checklist: Dict[str, Any],
    asesoria_db: Dict[str, Any],
    ojo_turno: str,
) -> Dict[str, Any]:
    """
    Extrae campos operativos de LIO para poblar `turnos_quirofano` desde `_lio_calculo_{ojo_turno}`,
    respetando `override_quirofano.lente_aplicado_quirofano` cuando está activo.
    """
    ojo_key = (ojo_turno or asesoria_db.get("ojo") or "OD").strip().upper()
    if ojo_key not in ("OD", "OI"):
        ojo_key = "OD"
    calc_node = checklist.get(f"_lio_calculo_{ojo_key}") if isinstance(checklist, dict) else None
    if not isinstance(calc_node, dict):
        calc_node = {}

    opciones = calc_node.get("opciones") or (asesoria_db.get("lio_calculo_opciones") if not calc_node else None) or []
    es_calc = bool(calc_node.get("lio_calculado")) if calc_node else bool(asesoria_db.get("lio_calculado"))
    por = calc_node.get("lio_calculado_por") or (asesoria_db.get("lio_calculado_por") if not calc_node else None)
    calc_at = calc_node.get("lio_calculado_at") or (asesoria_db.get("lio_calculado_at") if not calc_node else None)

    out: Dict[str, Any] = {}
    if calc_node or opciones:
        out["lio_calculado"] = es_calc
        if por:
            out["lio_calculado_por"] = por
        if calc_at:
            out["lio_calculado_at"] = calc_at
        if opciones:
            out["lio_calculo_opciones"] = opciones

    ov = calc_node.get("override_quirofano")
    fuente_op = None
    if isinstance(ov, dict) and ov.get("activo") and isinstance(ov.get("lente_aplicado_quirofano"), dict):
        fuente_op = ov["lente_aplicado_quirofano"]
    elif opciones:
        fuente_op = next((o for o in opciones if isinstance(o, dict) and o.get("tipo_opcion") == "principal"), opciones[0])

    if isinstance(fuente_op, dict) and (fuente_op.get("modelo") or fuente_op.get("dioptria")):
        out["lleva_lente"] = True
        if fuente_op.get("modelo"):
            out["lente_tipo"] = fuente_op.get("modelo")
        if fuente_op.get("dioptria") is not None and str(fuente_op.get("dioptria")).strip() != "":
            out["lente_dioptria"] = str(fuente_op.get("dioptria"))
        es_t = bool(fuente_op.get("es_torico"))
        out["es_torico"] = es_t
        tv = fuente_op.get("torico_valor")
        te = fuente_op.get("torico_eje")
        if tv is not None and str(tv).strip().isdigit():
            out["lente_torico_valor"] = int(str(tv).strip())
        elif es_t:
            out["lente_torico_valor"] = 3
        if te is not None and str(te).strip().isdigit():
            out["lente_torico_eje"] = int(str(te).strip())

    return out


def sincronizar_asesoria_desde_quirofano(asesoria_id: str, datos_turno: Dict[str, Any], nuevo_estado: Optional[str] = "programado"):
    """
    Sincroniza atómicamente la ficha de asesoramiento quirúrgico (paciente)
    cuando el personal de quirófano programa o actualiza el turno.
    Maneja fechas definitivas tanto de 1° ojo como de 2° ojo en cirugías bilaterales,
    e implementa Escenario A (cálculo desde Quirófano) y Escenario B (override auditado sin pisar plan médico).
    """
    if not supabase or not asesoria_id:
        return
    try:
        # Obtener la asesoría para evaluar lateralidad
        res_a = supabase.table("asesorias_quirurgicas").select("*").eq("id", asesoria_id).limit(1).execute()
        if not res_a.data:
            return
        asesoria = res_a.data[0]
        ojo_caso = (asesoria.get("ojo") or "OD").upper()
        checklist = copy.deepcopy(asesoria.get("checklist_prequirurgico") or {})
        if not isinstance(checklist, dict):
            checklist = {}
        meta_bilateral = dict(checklist.get("_meta_bilateral") or {})
        es_bilateral = (ojo_caso == "AO") or bool(meta_bilateral) or (asesoria.get("modalidad_bilateral") in ["escalonada", "simultanea"])

        orden = meta_bilateral.get("orden") or "OD_primero"
        primer_ojo = "OI" if orden == "OI_primero" else "OD"
        segundo_ojo = "OD" if primer_ojo == "OI" else "OI"

        ojo_turno = (datos_turno.get("ojo") or "").upper()
        fecha_turno = datos_turno.get("fecha_cirugia")

        payload_asesoria: Dict[str, Any] = {"updated_at": "now()"}

        estado_turno = datos_turno.get("estado")
        if estado_turno == "cancelado":
            # Si el turno se canceló en quirófano, verificar si quedan otros turnos activos
            res_rest = supabase.table("turnos_quirofano").select("id, fecha_cirugia, ojo").eq("asesoria_id", asesoria_id).neq("estado", "cancelado").execute()
            turnos_rest = [t for t in (res_rest.data or []) if t.get("id") != datos_turno.get("id")]
            if es_bilateral:
                if ojo_turno == segundo_ojo:
                    meta_bilateral["fecha_definitiva_2do_ojo"] = None
                    checklist["_meta_bilateral"] = meta_bilateral
                    payload_asesoria["checklist_prequirurgico"] = checklist
                else:
                    payload_asesoria["fecha_definitiva_cirugia"] = None
            else:
                payload_asesoria["fecha_definitiva_cirugia"] = None

            if not turnos_rest:
                payload_asesoria["fecha_definitiva_cirugia"] = None
                payload_asesoria["estado"] = "confirmado"
                nuevo_estado = "confirmado"
        elif fecha_turno:
            if es_bilateral:
                if ojo_turno == segundo_ojo:
                    # El turno corresponde al segundo ojo
                    meta_bilateral["fecha_definitiva_2do_ojo"] = fecha_turno
                    checklist["_meta_bilateral"] = meta_bilateral
                    payload_asesoria["checklist_prequirurgico"] = checklist
                else:
                    # El turno corresponde al primer ojo o es bilateral simultáneo
                    payload_asesoria["fecha_definitiva_cirugia"] = fecha_turno
                    if meta_bilateral.get("modalidad") == "simultanea" or ojo_turno == "AO":
                        meta_bilateral["fecha_definitiva_2do_ojo"] = fecha_turno
                        checklist["_meta_bilateral"] = meta_bilateral
                        payload_asesoria["checklist_prequirurgico"] = checklist
            else:
                payload_asesoria["fecha_definitiva_cirugia"] = fecha_turno

        if "cirujano_nombre" in datos_turno and datos_turno["cirujano_nombre"]:
            payload_asesoria["medico_cirujano_nombre"] = datos_turno["cirujano_nombre"]
        if "cirujano_id" in datos_turno and datos_turno["cirujano_id"]:
            payload_asesoria["medico_cirujano_id"] = datos_turno["cirujano_id"]
        if "practica_nombre" in datos_turno and datos_turno["practica_nombre"]:
            payload_asesoria["practica_nombre"] = datos_turno["practica_nombre"]
        if "practica_codigo" in datos_turno and datos_turno["practica_codigo"]:
            payload_asesoria["practica_codigo"] = datos_turno["practica_codigo"]
        if "obra_social" in datos_turno and datos_turno["obra_social"]:
            payload_asesoria["cobertura_obra_social"] = datos_turno["obra_social"]
        if "observaciones" in datos_turno and datos_turno["observaciones"]:
            payload_asesoria["situacion_paciente"] = datos_turno["observaciones"]

        # G5: Escenario A / Escenario B de LIO desde Quirófano (solo si el turno no se está cancelando)
        if estado_turno != "cancelado" and (datos_turno.get("lente_tipo") or datos_turno.get("lente_dioptria")):
            ojos_a_eval = ["OD", "OI"] if (ojo_turno == "AO" or (ojo_caso == "AO" and not ojo_turno)) else [ojo_turno if ojo_turno in ("OD", "OI") else (ojo_caso if ojo_caso in ("OD", "OI") else "OD")]
            lios_cache = obtener_lios_comerciales()
            hubo_calc_qx = False
            ultimo_calc_node = None
            for ojo_eval in ojos_a_eval:
                key_calc = f"_lio_calculo_{ojo_eval}"
                calc_prev = checklist.get(key_calc) if isinstance(checklist.get(key_calc), dict) else None
                if not calc_prev and asesoria.get("lio_calculado"):
                    calc_prev = {
                        "lio_calculado": True,
                        "lio_calculado_at": asesoria.get("lio_calculado_at"),
                        "lio_calculado_por": asesoria.get("lio_calculado_por"),
                        "origen_calculo": "medico",
                        "opciones": asesoria.get("lio_calculo_opciones") or [],
                    }
                lio_prop, huella = _construir_lio_propuesto_desde_asesoria(asesoria, ojo_eval, lios_cache=lios_cache)
                nuevo_calc = _procesar_lio_desde_quirofano(calc_prev, datos_turno, lio_prop, huella, lios_cache=lios_cache)
                if nuevo_calc:
                    checklist[key_calc] = nuevo_calc
                    hubo_calc_qx = True
                    ultimo_calc_node = nuevo_calc

            if hubo_calc_qx and ultimo_calc_node:
                payload_asesoria["checklist_prequirurgico"] = checklist
                if ojo_caso == "AO":
                    od_c = checklist.get("_lio_calculo_OD") or {}
                    oi_c = checklist.get("_lio_calculo_OI") or {}
                    payload_asesoria["lio_calculado"] = bool(od_c.get("lio_calculado")) and bool(oi_c.get("lio_calculado"))
                else:
                    payload_asesoria["lio_calculado"] = bool(ultimo_calc_node.get("lio_calculado"))
                if ultimo_calc_node.get("lio_calculado_at") and not asesoria.get("lio_calculado_at"):
                    payload_asesoria["lio_calculado_at"] = ultimo_calc_node.get("lio_calculado_at")
                if ultimo_calc_node.get("lio_calculado_por") and not asesoria.get("lio_calculado_por"):
                    payload_asesoria["lio_calculado_por"] = ultimo_calc_node.get("lio_calculado_por")
                payload_asesoria["lio_calculo_opciones"] = ultimo_calc_node.get("opciones") or []

                # Reflejar estado calculado y trazabilidad en el turno de quirófano
                if datos_turno.get("id"):
                    try:
                        supabase.table("turnos_quirofano").update({
                            "lio_calculado": bool(ultimo_calc_node.get("lio_calculado")),
                            "lio_calculado_at": ultimo_calc_node.get("lio_calculado_at"),
                            "lio_calculado_por": ultimo_calc_node.get("lio_calculado_por"),
                            "lio_calculo_opciones": ultimo_calc_node.get("opciones") or [],
                            "lleva_lente": True,
                            "updated_at": "now()",
                        }).eq("id", datos_turno["id"]).execute()
                    except Exception as e_tupd:
                        logger.warning(f"Aviso actualizando estado LIO en turno {datos_turno.get('id')}: {e_tupd}")

        if payload_asesoria:
            supabase.table("asesorias_quirurgicas").update(payload_asesoria).eq("id", asesoria_id).execute()
        
        # Evaluar estado de la asesoría con reglas de bilateralidad y asignación completa de fechas
        evaluar_y_sincronizar_estado_caso_quirurgico(asesoria_id, datos_turno, nuevo_estado)
        # Sincronizar automáticamente hacia presupuestos
        try:
            sincronizar_presupuesto_desde_caso_quirurgico(asesoria_id=asesoria_id, nuevo_estado_asesoria=nuevo_estado, origen="SINCRONIZAR_QUIROFANO")
        except Exception as e_pr2:
            logger.warning(f"Aviso sincronizando presupuesto en sincronizar_asesoria_desde_quirofano: {e_pr2}")
    except Exception as e:
        logger.error(f"Error sincronizando asesoría {asesoria_id} desde quirófano: {e}")


def _aplicar_audit_lio_turno_independiente(
    turno_row: Dict[str, Any],
    datos_orig: Dict[str, Any],
    calc_prev_standalone: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Aplica Escenario A y Escenario B para turnos creados/editados directamente en Quirófano
    sin `asesoria_id`, persistiendo metadatos auditables dentro de `lio_calculo_opciones`.
    """
    calc_node = _procesar_lio_desde_quirofano(calc_prev_standalone, datos_orig, None, None)
    if not calc_node:
        return turno_row
    opciones_meta = copy.deepcopy(calc_node.get("opciones") or [])
    if not opciones_meta:
        opciones_meta = [{}]
    opciones_meta[0] = {
        **opciones_meta[0],
        "_origen_calculo": calc_node.get("origen_calculo"),
        "_override_quirofano": calc_node.get("override_quirofano"),
        "_historial_overrides": calc_node.get("historial_overrides") or [],
    }
    upd_campos = {
        "lio_calculado": bool(calc_node.get("lio_calculado")),
        "lio_calculado_at": calc_node.get("lio_calculado_at"),
        "lio_calculado_por": calc_node.get("lio_calculado_por"),
        "lio_calculo_opciones": opciones_meta,
        "lleva_lente": True,
        "updated_at": "now()",
    }
    try:
        supabase.table("turnos_quirofano").update(upd_campos).eq("id", turno_row["id"]).execute()
        turno_row.update(upd_campos)
    except Exception as e_sa:
        logger.warning(f"Aviso persistiendo auditoría LIO en turno manual {turno_row.get('id')}: {e_sa}")
    return turno_row


def crear_turno_quirofano(datos: Dict[str, Any]) -> Dict[str, Any]:
    """
    Crea un turno de quirófano sanitizando columnas y generando token de consentimiento.
    Transiciona el caso en Asesoramiento Quirúrgico al estado 'programado'.
    """
    if not supabase:
        return {}
    import secrets
    try:
        datos_orig = dict(datos)
        # Sanitizar payload para enviar solo columnas válidas de turnos_quirofano
        payload = {k: v for k, v in datos_orig.items() if k in COLUMN_KEYS_TURNOS_QUIROFANO and v is not None and v != ""}
        
        token = secrets.token_urlsafe(24)
        payload["consentimiento_token"] = token
        payload["consentimiento_estado"] = payload.get("consentimiento_estado") or "pendiente_envio"
        payload["estado"] = payload.get("estado") or "programado"
        payload["created_at"] = "now()"
        payload["updated_at"] = "now()"
        
        # Si hay asesoría, completar datos faltantes (paciente_id, medico_derivador_nombre, practica_nombre, etc.)
        if payload.get("asesoria_id"):
            res_as = supabase.table("asesorias_quirurgicas").select("paciente_id, medico_derivador_nombre, practica_nombre, practica_codigo, cobertura_obra_social, medico_cirujano_nombre").eq("id", payload["asesoria_id"]).limit(1).execute()
            if res_as.data:
                as_data = res_as.data[0]
                if not payload.get("paciente_id"):
                    payload["paciente_id"] = as_data.get("paciente_id")
                if not payload.get("medico_derivador_nombre") and as_data.get("medico_derivador_nombre"):
                    payload["medico_derivador_nombre"] = as_data.get("medico_derivador_nombre")
                if not payload.get("practica_nombre") and as_data.get("practica_nombre"):
                    payload["practica_nombre"] = as_data.get("practica_nombre")
                if not payload.get("practica_codigo") and as_data.get("practica_codigo"):
                    payload["practica_codigo"] = as_data.get("practica_codigo")
                if not payload.get("cirujano_nombre"):
                    payload["cirujano_nombre"] = as_data.get("medico_cirujano_nombre") or "A designar"

        if not payload.get("cirujano_nombre"):
            payload["cirujano_nombre"] = "A designar"

        if "descripcion_cirugia" in datos_orig and datos_orig["descripcion_cirugia"] is not None:
            payload["descripcion_cirugia"] = str(datos_orig["descripcion_cirugia"])
        else:
            res_desc = resolver_descripcion_cirugia_por_practica(
                payload.get("practica_codigo"),
                payload.get("practica_nombre"),
            )
            if res_desc.get("encontrada") and res_desc.get("contenido"):
                payload["descripcion_cirugia"] = res_desc["contenido"]

        resp = supabase.table("turnos_quirofano").insert(payload).execute()
        if not resp.data or len(resp.data) == 0:
            logger.error(f"No se pudo insertar turno en BD: respuesta vacía.")
            return {}
        
        turno_creado = resp.data[0]
        
        # Sincronización bidireccional y cambio de estado a 'programado'
        if payload.get("asesoria_id"):
            try:
                r_pa = supabase.table("asesorias_quirurgicas").select("proxima_accion_texto").eq("id", payload["asesoria_id"]).limit(1).execute()
                pa_txt = (r_pa.data[0].get("proxima_accion_texto") or "") if (r_pa and r_pa.data) else ""
                if pa_txt.startswith("Presupuesto aprobado:"):
                    supabase.table("asesorias_quirurgicas").update({
                        "proxima_accion_fecha": None,
                        "proxima_accion_texto": None,
                        "updated_at": "now()",
                    }).eq("id", payload["asesoria_id"]).execute()
            except Exception as e_clr_pa:
                logger.warning(f"Aviso limpiando proxima_accion tras agendar turno: {e_clr_pa}")
            sincronizar_asesoria_desde_quirofano(
                payload["asesoria_id"],
                {**datos_orig, **payload, "id": turno_creado.get("id")},
                nuevo_estado="programado",
            )
            try:
                sincronizar_presupuesto_desde_caso_quirurgico(asesoria_id=payload["asesoria_id"], nuevo_estado_asesoria="programado", origen="CREAR_TURNO_QUIROFANO")
            except Exception as e_pr:
                logger.warning(f"Aviso al auto-aprobar presupuesto desde turno quirofano: {e_pr}")
        elif payload.get("lleva_lente") is not False and payload.get("lente_tipo") and payload.get("lente_dioptria"):
            turno_creado = _aplicar_audit_lio_turno_independiente(turno_creado, datos_orig)
                
        return turno_creado
    except Exception as e:
        logger.error(f"Error al crear turno de quirófano: {e}")
        return {}

def actualizar_turno_quirofano(turno_id: str, datos: Dict[str, Any]) -> Dict[str, Any]:
    if not supabase or not turno_id:
        return {}
    try:
        datos_orig = dict(datos)
        turno_previo = None
        try:
            rp = (
                supabase.table("turnos_quirofano")
                .select("estado, fecha_cirugia, hora_inicio, quirofano_id, duracion_minutos, asesoria_id, lio_calculado, lio_calculado_at, lio_calculado_por, lio_calculo_opciones")
                .eq("id", turno_id)
                .limit(1)
                .execute()
            )
            turno_previo = rp.data[0] if rp.data else None
        except Exception:
            turno_previo = None

        if turno_previo and turno_previo.get("estado") == "operado":
            cambios_agenda = []
            if "fecha_cirugia" in datos_orig and datos_orig["fecha_cirugia"] is not None:
                if str(datos_orig["fecha_cirugia"]).strip() != str(turno_previo.get("fecha_cirugia") or "").strip():
                    cambios_agenda.append("fecha_cirugia")
            if "hora_inicio" in datos_orig and datos_orig["hora_inicio"] is not None:
                if str(datos_orig["hora_inicio"]).strip()[:5] != str(turno_previo.get("hora_inicio") or "").strip()[:5]:
                    cambios_agenda.append("hora_inicio")
            if "quirofano_id" in datos_orig and datos_orig["quirofano_id"] is not None:
                if str(datos_orig["quirofano_id"]).strip() != str(turno_previo.get("quirofano_id") or "").strip():
                    cambios_agenda.append("quirofano_id")
            if "duracion_minutos" in datos_orig and datos_orig["duracion_minutos"] is not None:
                try:
                    if int(datos_orig["duracion_minutos"]) != int(turno_previo.get("duracion_minutos") or 20):
                        cambios_agenda.append("duracion_minutos")
                except (TypeError, ValueError):
                    cambios_agenda.append("duracion_minutos")
            if cambios_agenda:
                raise CrmConflictError(
                    "No se puede modificar fecha, horario, duración ni sala de un turno que ya fue marcado como operado. Debe revertirlo primero desde la Pizarra en Vivo o crear un nuevo turno."
                )

        payload = {k: v for k, v in datos_orig.items() if k in COLUMN_KEYS_TURNOS_QUIROFANO and v is not None}
        if any(k in payload for k in ("descripcion_cirugia", "observaciones_intraoperatorias", "observaciones")):
            payload["parte_quirurgico_pdf_url"] = None
        payload["updated_at"] = "now()"
        
        resp = supabase.table("turnos_quirofano").update(payload).eq("id", turno_id).execute()
        if not resp.data or len(resp.data) == 0:
            return {}
        
        turno_actualizado = resp.data[0]
        
        asesoria_id = payload.get("asesoria_id") or turno_actualizado.get("asesoria_id")
        if asesoria_id:
            # Preservar el estado existente o el provisto en el payload sin forzar 'programado'
            estado_destino = payload.get("estado") or turno_actualizado.get("estado")
            sincronizar_asesoria_desde_quirofano(
                asesoria_id,
                {**datos_orig, **payload, "id": turno_id},
                nuevo_estado=estado_destino,
            )
        elif payload.get("estado") != "cancelado" and (datos_orig.get("lente_tipo") or datos_orig.get("lente_dioptria")):
            tp = turno_previo or {}
            opts_prev = tp.get("lio_calculo_opciones") or []
            meta0 = opts_prev[0] if (isinstance(opts_prev, list) and opts_prev and isinstance(opts_prev[0], dict)) else {}
            calc_prev_sa = None
            if tp.get("lio_calculado"):
                calc_prev_sa = {
                    "lio_calculado": True,
                    "lio_calculado_at": tp.get("lio_calculado_at"),
                    "lio_calculado_por": tp.get("lio_calculado_por"),
                    "origen_calculo": meta0.get("_origen_calculo") or meta0.get("origen_calculo") or "medico",
                    "opciones": opts_prev,
                    "override_quirofano": meta0.get("_override_quirofano") or meta0.get("override_quirofano"),
                    "historial_overrides": meta0.get("_historial_overrides") or meta0.get("historial_overrides") or [],
                }
            turno_actualizado = _aplicar_audit_lio_turno_independiente(turno_actualizado, datos_orig, calc_prev_standalone=calc_prev_sa)

        # Enriquecer retorno con relaciones completas para preservar pacientes y quirofanos en el frontend
        try:
            res_full = supabase.table("turnos_quirofano") \
                .select("*, pacientes(*), quirofanos(id, nombre, codigo, color, duracion_slot_minutos, mostrar_en_pizarra, mostrar_en_recepcion, tipo_sala), asesorias_quirurgicas(*)") \
                .eq("id", turno_id).limit(1).execute()
            if res_full.data and len(res_full.data) > 0:
                return _hidratar_lio_metadata_turno(res_full.data[0])
        except Exception as e_full:
            logger.warning(f"Aviso recuperando joins de turno {turno_id}: {e_full}")

        return _hidratar_lio_metadata_turno(turno_actualizado)
    except CrmConflictError:
        raise
    except Exception as e:
        logger.error(f"Error al actualizar turno de quirófano: {e}")
        return {}

def actualizar_notas_intraoperatorias_turno(
    turno_id: str,
    notas: Optional[str] = None,
    descripcion_cirugia: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Actualiza las notas intraoperatorias (hallazgos) y/o la descripción de la cirugía de un turno quirúrgico
    sin disparar validaciones de agenda o reprogramación, invalidando el caché del protocolo PDF.
    """
    if not supabase or not turno_id:
        return {"success": False, "error": "No database connection"}
    if notas is None and descripcion_cirugia is None:
        return {"success": False, "error": "Debe enviar al menos notas o descripcion_cirugia"}
    try:
        upd: Dict[str, Any] = {
            "parte_quirurgico_pdf_url": None,
            "updated_at": "now()",
        }
        if notas is not None:
            upd["observaciones_intraoperatorias"] = notas
        if descripcion_cirugia is not None:
            upd["descripcion_cirugia"] = descripcion_cirugia

        resp = supabase.table("turnos_quirofano").update(upd).eq("id", turno_id).execute()
        if not resp.data or len(resp.data) == 0:
            return {"success": False, "error": "Turno no encontrado"}
        
        turno_db = resp.data[0]
        asesoria_id = turno_db.get("asesoria_id")
        if asesoria_id and notas is not None:
            try:
                supabase.table("asesorias_quirurgicas").update({
                    "observaciones_intraoperatorias": notas,
                    "updated_at": "now()"
                }).eq("id", asesoria_id).execute()
            except Exception as e_as:
                logger.warning(f"Aviso actualizando notas en asesoría {asesoria_id}: {e_as}")

        try:
            res_full = supabase.table("turnos_quirofano") \
                .select("*, pacientes(*), quirofanos(id, nombre, codigo, color, duracion_slot_minutos, mostrar_en_pizarra, mostrar_en_recepcion, tipo_sala), asesorias_quirurgicas(*)") \
                .eq("id", turno_id).limit(1).execute()
            if res_full.data and len(res_full.data) > 0:
                return {"success": True, "turno": res_full.data[0]}
        except Exception as e_full:
            logger.warning(f"Aviso recuperando joins de turno {turno_id}: {e_full}")
        
        return {"success": True, "turno": turno_db}
    except Exception as e:
        logger.error(f"Error al actualizar notas intraoperatorias del turno {turno_id}: {e}")
        return {"success": False, "error": str(e)}

def eliminar_turno_quirofano(turno_id: str) -> bool:
    if not supabase or not turno_id:
        return False
    try:
        # Obtener turno antes de borrar para verificar bloqueo operado y si tenía asesoría vinculada
        res_t = supabase.table("turnos_quirofano").select("estado, asesoria_id, ojo").eq("id", turno_id).limit(1).execute()
        turno_previo = res_t.data[0] if res_t.data else None
        if turno_previo and turno_previo.get("estado") == "operado":
            raise CrmConflictError(
                "No se puede eliminar un turno que ya fue marcado como operado. Debe revertirlo primero desde la Pizarra en Vivo."
            )
        asesoria_id = turno_previo.get("asesoria_id") if turno_previo else None

        supabase.table("turnos_quirofano").delete().eq("id", turno_id).execute()

        # Si tenía asesoría, reconciliar estado determinista contra turnos restantes
        if asesoria_id:
            res_rest = supabase.table("turnos_quirofano").select("id, estado, fecha_cirugia, ojo, quirofano_id, hora_inicio").eq("asesoria_id", asesoria_id).neq("estado", "cancelado").execute()
            turnos_rest = res_rest.data or []
            if not turnos_rest:
                supabase.table("asesorias_quirurgicas").update({
                    "fecha_definitiva_cirugia": None,
                    "updated_at": "now()"
                }).eq("id", asesoria_id).execute()
            evaluar_y_sincronizar_estado_caso_quirurgico(asesoria_id)

        return True
    except CrmConflictError:
        raise
    except Exception as e:
        logger.error(f"Error al eliminar turno de quirófano: {e}")
        return False

def sincronizar_turno_quirofano_desde_asesoria(asesoria_id: str, payload_agenda: Dict[str, Any], asesoria_db: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """
    Sincroniza atómicamente la agenda de quirófano (turnos_quirofano) cuando la asesora
    asigna o actualiza la fecha definitiva, quirofano, hora de inicio y duración en el expediente quirúrgico.
    Soporta:
    - Casos unilaterales (OD o OI).
    - Casos bilaterales simultáneos (AO - mismo día).
    - Casos bilaterales escalonados (AO - 1° y 2° ojo independientes).
    - Auto-promoción del estado a 'programado' cuando hay turno y fecha asignada.
    - Cancelación de turno si la asesora borra o cancela la fecha definitiva.
    """
    if not supabase or not asesoria_id:
        return []
    
    try:
        if not asesoria_db:
            res_as = supabase.table("asesorias_quirurgicas").select("*").eq("id", asesoria_id).limit(1).execute()
            if not res_as.data:
                return []
            asesoria_db = res_as.data[0]

        ojo_caso = (asesoria_db.get("ojo") or "OD").upper()
        checklist = asesoria_db.get("checklist_prequirurgico") or {}
        if not isinstance(checklist, dict):
            checklist = {}

        if _caso_requiere_lente(asesoria_db):
            try:
                _validar_lio_definido_para_confirmacion({
                    **asesoria_db,
                    "estado": "programado",
                    "checklist_prequirurgico": checklist,
                })
            except ValueError as e_gate:
                logger.info(f"Sincronización a quirófano omitida para asesoría {asesoria_id} (Gate LIO): {e_gate}")
                return []

        meta_bilateral = checklist.get("_meta_bilateral") or {}
        if not isinstance(meta_bilateral, dict):
            meta_bilateral = {}
        modalidad = payload_agenda.get("modalidad_bilateral") or meta_bilateral.get("modalidad") or asesoria_db.get("modalidad_bilateral")
        es_bilateral_escalonada = (ojo_caso == "AO" and str(modalidad or "").lower() == "escalonada")

        orden = meta_bilateral.get("orden") or "OD_primero"
        primer_ojo = "OI" if orden == "OI_primero" else "OD"
        segundo_ojo = "OD" if primer_ojo == "OI" else "OI"

        # Buscar turnos existentes activos de esta asesoría
        res_t = supabase.table("turnos_quirofano").select("*").eq("asesoria_id", asesoria_id).neq("estado", "cancelado").execute()
        turnos_existentes = res_t.data or []

        if not es_bilateral_escalonada and len(turnos_existentes) > 1:
            # Cancelar turnos secundarios para evitar turnos huérfanos al conmutar a unilateral o simultáneo
            for t in turnos_existentes[1:]:
                try:
                    supabase.table("turnos_quirofano").update({"estado": "cancelado", "updated_at": "now()"}).eq("id", t["id"]).execute()
                    logger.info(f"Turno secundario huérfano {t['id']} cancelado al conmutar a caso unilateral o simultáneo.")
                except Exception as e_c_sob:
                    logger.warning(f"Aviso cancelando turno secundario huérfano: {e_c_sob}")
            turnos_existentes = [turnos_existentes[0]]

        turnos_procesados = []

        # -------------------------------------------------------------
        # EMPAREJAMIENTO DE TURNOS EXISTENTES (BILATERAL ESCALONADA VS UNILATERAL)
        # -------------------------------------------------------------
        fecha_p1 = payload_agenda.get("fecha_definitiva_cirugia") if "fecha_definitiva_cirugia" in payload_agenda else asesoria_db.get("fecha_definitiva_cirugia")
        fecha_p2 = (payload_agenda.get("fecha_definitiva_2do_ojo") or meta_bilateral.get("fecha_definitiva_2do_ojo")) if es_bilateral_escalonada else None

        turno_p1 = None
        turno_p2 = None

        if es_bilateral_escalonada:
            # Ordenar turnos activos cronológicamente
            turnos_ordenados = sorted(turnos_existentes, key=lambda x: (str(x.get("fecha_cirugia") or ""), str(x.get("hora_inicio") or "")))
            candidatos = list(turnos_ordenados)

            # 1. Emparejar turno 1 por fecha_definitiva_cirugia
            if fecha_p1:
                for t in candidatos:
                    if str(t.get("fecha_cirugia") or "") == str(fecha_p1):
                        turno_p1 = t
                        candidatos.remove(t)
                        break

            # 2. Emparejar turno 2 por fecha_definitiva_2do_ojo
            if fecha_p2:
                for t in candidatos:
                    if str(t.get("fecha_cirugia") or "") == str(fecha_p2):
                        turno_p2 = t
                        candidatos.remove(t)
                        break

            # 3. Asignación cronológica de respaldo para slots no emparejados por fecha
            if not turno_p1 and candidatos:
                turno_p1 = candidatos.pop(0)
            if not turno_p2 and candidatos:
                turno_p2 = candidatos.pop(0)

            # 4. Cancelar turnos excedentes/huérfanos en caso bilateral (ej: duplicaciones concurrentes)
            for t_excedente in candidatos:
                if t_excedente.get("estado") == "programado":
                    try:
                        supabase.table("turnos_quirofano").update({
                            "estado": "cancelado",
                            "observaciones": "Cancelado automáticamente por purga de turno excedente en caso bilateral.",
                            "updated_at": "now()"
                        }).eq("id", t_excedente["id"]).execute()
                        logger.info(f"Turno excedente huérfano {t_excedente['id']} cancelado automáticamente en asesoría {asesoria_id}.")
                    except Exception as e_c_ex:
                        logger.warning(f"Aviso cancelando turno bilateral excedente {t_excedente['id']}: {e_c_ex}")
        else:
            if turnos_existentes:
                turno_p1 = turnos_existentes[0]

        # -------------------------------------------------------------
        # 1. PROCESAR TURNO PRINCIPAL / 1° OJO
        # -------------------------------------------------------------
        ojo_p1 = primer_ojo if es_bilateral_escalonada else ojo_caso

        quirofano_p1 = payload_agenda.get("quirofano_id") or (turno_p1.get("quirofano_id") if turno_p1 else None)
        hora_p1 = payload_agenda.get("hora_inicio") or (turno_p1.get("hora_inicio") if turno_p1 else None)
        dur_p1 = int(payload_agenda.get("duracion_minutos") or (turno_p1.get("duracion_minutos") if turno_p1 else 45) or 45)

        # Si se borró la fecha definitiva o se pide cancelar
        if ("fecha_definitiva_cirugia" in payload_agenda and not payload_agenda["fecha_definitiva_cirugia"]) or payload_agenda.get("cancelar_turno_1"):
            if turno_p1:
                supabase.table("turnos_quirofano").update({"estado": "cancelado", "updated_at": "now()"}).eq("id", turno_p1["id"]).execute()
                logger.info(f"Turno de quirófano {turno_p1['id']} cancelado al limpiar fecha en asesoría {asesoria_id}")
        elif fecha_p1 and quirofano_p1 and hora_p1:
            lio_p1 = _campos_lio_para_turno_desde_asesoria(checklist, asesoria_db, ojo_p1)
            datos_turno_1 = {
                "asesoria_id": asesoria_id,
                "paciente_id": asesoria_db.get("paciente_id"),
                "quirofano_id": quirofano_p1,
                "fecha_cirugia": fecha_p1,
                "hora_inicio": hora_p1,
                "duracion_minutos": dur_p1,
                "ojo": ojo_p1,
                "es_bilateral_escalonada": es_bilateral_escalonada,
                "cirujano_id": asesoria_db.get("medico_cirujano_id"),
                "cirujano_nombre": asesoria_db.get("medico_cirujano_nombre") or "A designar",
                "practica_codigo": asesoria_db.get("practica_codigo"),
                "practica_nombre": asesoria_db.get("practica_nombre"),
                "obra_social": asesoria_db.get("cobertura_obra_social"),
                "estado": "programado",
                **lio_p1,
            }
            if turno_p1:
                if turno_p1.get("estado") == "operado":
                    # Invariante: nunca sobrescribir agenda ni estado de un turno ya operado desde Asesoramiento
                    turnos_procesados.append(turno_p1)
                else:
                    # Actualizar turno existente preservando estado si ya avanzó en quirófano
                    if turno_p1.get("estado") in ["en_espera", "pre_quirofano", "en_operacion"]:
                        datos_turno_1["estado"] = turno_p1.get("estado")
                    payload_upd = {k: v for k, v in datos_turno_1.items() if k in COLUMN_KEYS_TURNOS_QUIROFANO and v is not None}
                    payload_upd["updated_at"] = "now()"
                    upd_res = supabase.table("turnos_quirofano").update(payload_upd).eq("id", turno_p1["id"]).execute()
                    if upd_res.data:
                        turnos_procesados.append(upd_res.data[0])
            else:
                # Heredar consentimiento previo asentado en asesorias_quirurgicas
                c1_chk = (checklist.get(f"_consentimiento_qx_{ojo_p1}") if es_bilateral_escalonada else None) or checklist.get("_consentimiento_qx") or {}
                if isinstance(c1_chk, dict):
                    if c1_chk.get("token"):
                        datos_turno_1["consentimiento_token"] = c1_chk["token"]
                    if c1_chk.get("estado"):
                        datos_turno_1["consentimiento_estado"] = c1_chk["estado"]
                    if c1_chk.get("pdf_url"):
                        datos_turno_1["consentimiento_pdf_url"] = c1_chk["pdf_url"]
                    if c1_chk.get("firmado_at"):
                        datos_turno_1["consentimiento_firmado_at"] = c1_chk["firmado_at"]
                # Crear nuevo turno en turnos_quirofano
                t_nuevo = crear_turno_quirofano(datos_turno_1)
                if t_nuevo:
                    turnos_procesados.append(t_nuevo)

        # -------------------------------------------------------------
        # 2. PROCESAR 2° OJO (EN CASO DE BILATERAL ESCALONADA)
        # -------------------------------------------------------------
        if es_bilateral_escalonada:
            fecha_p2 = payload_agenda.get("fecha_definitiva_2do_ojo") or meta_bilateral.get("fecha_definitiva_2do_ojo")
            quirofano_p2 = payload_agenda.get("quirofano_id_2do_ojo") or meta_bilateral.get("quirofano_id_2do_ojo") or (turno_p2.get("quirofano_id") if turno_p2 else None)
            hora_p2 = payload_agenda.get("hora_inicio_2do_ojo") or meta_bilateral.get("hora_inicio_2do_ojo") or (turno_p2.get("hora_inicio") if turno_p2 else None)
            dur_p2 = int(payload_agenda.get("duracion_minutos_2do_ojo") or meta_bilateral.get("duracion_minutos_2do_ojo") or dur_p1 or 45)

            if ("fecha_definitiva_2do_ojo" in payload_agenda and not payload_agenda["fecha_definitiva_2do_ojo"]) or payload_agenda.get("cancelar_turno_2"):
                if turno_p2:
                    supabase.table("turnos_quirofano").update({"estado": "cancelado", "updated_at": "now()"}).eq("id", turno_p2["id"]).execute()
                    logger.info(f"Turno de 2° ojo {turno_p2['id']} cancelado al limpiar fecha en asesoría {asesoria_id}")
            elif fecha_p2 and quirofano_p2 and hora_p2:
                lio_p2 = _campos_lio_para_turno_desde_asesoria(checklist, asesoria_db, segundo_ojo)
                datos_turno_2 = {
                    "asesoria_id": asesoria_id,
                    "paciente_id": asesoria_db.get("paciente_id"),
                    "quirofano_id": quirofano_p2,
                    "fecha_cirugia": fecha_p2,
                    "hora_inicio": hora_p2,
                    "duracion_minutos": dur_p2,
                    "ojo": segundo_ojo,
                    "es_bilateral_escalonada": True,
                    "cirujano_id": asesoria_db.get("medico_cirujano_id"),
                    "cirujano_nombre": asesoria_db.get("medico_cirujano_nombre") or "A designar",
                    "practica_codigo": asesoria_db.get("practica_codigo"),
                    "practica_nombre": asesoria_db.get("practica_nombre"),
                    "obra_social": asesoria_db.get("cobertura_obra_social"),
                    "estado": "programado",
                    **lio_p2,
                }
                if turno_p2:
                    if turno_p2.get("estado") == "operado":
                        # Invariante: nunca sobrescribir agenda ni estado de un turno ya operado desde Asesoramiento
                        turnos_procesados.append(turno_p2)
                    else:
                        # Actualizar turno existente preservando estado si ya avanzó en quirófano
                        if turno_p2.get("estado") in ["en_espera", "pre_quirofano", "en_operacion"]:
                            datos_turno_2["estado"] = turno_p2.get("estado")
                        payload_upd2 = {k: v for k, v in datos_turno_2.items() if k in COLUMN_KEYS_TURNOS_QUIROFANO and v is not None}
                        payload_upd2["updated_at"] = "now()"
                        upd_res2 = supabase.table("turnos_quirofano").update(payload_upd2).eq("id", turno_p2["id"]).execute()
                        if upd_res2.data:
                            turnos_procesados.append(upd_res2.data[0])
                else:
                    c2_chk = checklist.get(f"_consentimiento_qx_{segundo_ojo}") or {}
                    if isinstance(c2_chk, dict):
                        if c2_chk.get("token"):
                            datos_turno_2["consentimiento_token"] = c2_chk["token"]
                        if c2_chk.get("estado"):
                            datos_turno_2["consentimiento_estado"] = c2_chk["estado"]
                        if c2_chk.get("pdf_url"):
                            datos_turno_2["consentimiento_pdf_url"] = c2_chk["pdf_url"]
                        if c2_chk.get("firmado_at"):
                            datos_turno_2["consentimiento_firmado_at"] = c2_chk["firmado_at"]
                    t_nuevo2 = crear_turno_quirofano(datos_turno_2)
                    if t_nuevo2:
                        turnos_procesados.append(t_nuevo2)

        if turnos_procesados:
            evaluar_y_sincronizar_estado_caso_quirurgico(asesoria_id)

        return turnos_procesados
    except Exception as e:
        logger.error(f"Error sincronizando turno de quirófano desde asesoría {asesoria_id}: {e}")
        return []



def _extraer_consent_key_y_obj(chk: Dict[str, Any], token: str) -> Optional[tuple]:
    """Busca un token en las claves de consentimiento dentro de checklist_prequirurgico."""
    if not isinstance(chk, dict) or not token:
        return None
    for key in ("_consentimiento_qx_OD", "_consentimiento_qx_OI", "_consentimiento_qx"):
        obj = chk.get(key)
        if isinstance(obj, dict) and obj.get("token") == token:
            return key, obj
    return None


def get_consentimiento_by_token(token: str) -> Optional[Dict[str, Any]]:
    """
    Obtiene los datos del procedimiento y paciente por su token público seguro.
    Fuente canónica: asesorias_quirurgicas.checklist_prequirurgico (por ojo).
    Respaldo de solo lectura: turnos_quirofano.consentimiento_token para enlaces históricos.
    """
    if not supabase or not token:
        return None
    try:
        # 1. Buscar primero en asesorias_quirurgicas (fuente canónica)
        try:
            res_as = supabase.table("asesorias_quirurgicas").select("*, pacientes(*)").execute()
            for as_row in (res_as.data or []):
                chk = as_row.get("checklist_prequirurgico") or {}
                match = _extraer_consent_key_y_obj(chk, token)
                if match or as_row.get("consentimiento_token") == token:
                    key, c_obj = match if match else ("_consentimiento_qx", {})
                    ojo_key = "OD" if key.endswith("_OD") else ("OI" if key.endswith("_OI") else (as_row.get("ojo") or "OD"))
                    meta_bi = (chk.get("_meta_bilateral") or {}) if isinstance(chk, dict) else {}
                    es_esc = (str(as_row.get("ojo") or "").upper() == "AO") and (str(meta_bi.get("modalidad") or "").lower() == "escalonada")
                    orden = meta_bi.get("orden") or "OD_primero"
                    p1_ojo = "OI" if orden == "OI_primero" else "OD"
                    fecha_obj = as_row.get("fecha_definitiva_cirugia") or as_row.get("fecha_probable_cirugia")
                    if es_esc and ojo_key != p1_ojo:
                        fecha_obj = meta_bi.get("fecha_definitiva_2do_ojo") or meta_bi.get("fecha_probable_2do_ojo") or fecha_obj

                    # Buscar si ya existe turno activo asignado en Quirófano para heredar sala/horario reales
                    turno_activo = None
                    try:
                        q_t = supabase.table("turnos_quirofano").select("*, quirofanos(nombre, codigo)").eq("asesoria_id", as_row["id"]).neq("estado", "cancelado")
                        if es_esc and ojo_key in ("OD", "OI"):
                            q_t = q_t.eq("ojo", ojo_key)
                        r_t = q_t.limit(1).execute()
                        if r_t.data:
                            turno_activo = r_t.data[0]
                    except Exception:
                        pass

                    return {
                        "id": turno_activo.get("id") if turno_activo else None,
                        "asesoria_id": as_row["id"],
                        "paciente_id": as_row.get("paciente_id"),
                        "pacientes": as_row.get("pacientes") or {},
                        "quirofanos": (turno_activo.get("quirofanos") if turno_activo else None) or {"nombre": "A confirmar por Quirófano"},
                        "fecha_cirugia": (turno_activo.get("fecha_cirugia") if turno_activo else None) or fecha_obj,
                        "hora_inicio": turno_activo.get("hora_inicio") if turno_activo else None,
                        "ojo": ojo_key,
                        "es_bilateral_escalonada": es_esc,
                        "practica_codigo": (turno_activo.get("practica_codigo") if turno_activo else None) or as_row.get("practica_codigo"),
                        "practica_nombre": (turno_activo.get("practica_nombre") if turno_activo else None) or as_row.get("practica_nombre"),
                        "cirujano_nombre": (turno_activo.get("cirujano_nombre") if turno_activo else None) or as_row.get("medico_cirujano_nombre"),
                        "consentimiento_token": token,
                        "consentimiento_estado": c_obj.get("estado") or (turno_activo.get("consentimiento_estado") if turno_activo else None) or as_row.get("consentimiento_estado") or "pendiente_envio",
                        "consentimiento_pdf_url": c_obj.get("pdf_url") or (turno_activo.get("consentimiento_pdf_url") if turno_activo else None),
                        "consentimiento_firmado_at": c_obj.get("firmado_at") or (turno_activo.get("consentimiento_firmado_at") if turno_activo else None),
                        "_consent_key": key,
                    }
        except Exception as e_as_tok:
            logger.warning(f"Aviso buscando token en asesorias_quirurgicas: {e_as_tok}")

        # 2. Respaldo de solo lectura en turnos_quirofano (enlaces históricos)
        resp = supabase.table("turnos_quirofano").select("*, pacientes(*), quirofanos(nombre, codigo)").eq("consentimiento_token", token).limit(1).execute()
        if resp.data and len(resp.data) > 0:
            return resp.data[0]
        return None
    except Exception as e:
        logger.error(f"Error al buscar consentimiento por token: {e}")
        return None

def resolver_descripcion_ojo_clinico(turno: Optional[Dict[str, Any]]) -> str:
    """
    Resuelve la descripción canónica y pericial de la lateralidad para turnos y consentimientos,
    distinguiendo rigurosamente:
    - 1° Ojo a Intervenir: OJO IZQUIERDO (OI) - 1° ETAPA QUIRÚRGICA
    - 2° Ojo a Intervenir: OJO DERECHO (OD) - 2° ETAPA QUIRÚRGICA
    - AMBOS OJOS (AO) - EN EL MISMO ACTO QUIRÚRGICO
    - OJO DERECHO (OD) / OJO IZQUIERDO (OI) en intervenciones unilaterales.
    """
    if not turno:
        return "OJO DERECHO (OD)"

    ojo_desc_prev = turno.get("ojo_desc")
    if ojo_desc_prev and ("ETAPA" in str(ojo_desc_prev).upper() or "ACTO" in str(ojo_desc_prev).upper()):
        return str(ojo_desc_prev).strip()

    ojo = (turno.get("ojo") or "OD").upper()
    ojo_lado = "OJO DERECHO (OD)" if ojo == "OD" else "OJO IZQUIERDO (OI)" if ojo == "OI" else "AMBOS OJOS (AO)"
    
    es_escalonada = bool(turno.get("es_bilateral_escalonada"))
    as_id = turno.get("asesoria_id")
    
    if as_id and supabase:
        try:
            res_as = supabase.table("asesorias_quirurgicas").select("ojo, checklist_prequirurgico, fecha_definitiva_cirugia").eq("id", as_id).limit(1).execute()
            if res_as.data:
                as_row = res_as.data[0]
                chk = as_row.get("checklist_prequirurgico") or {}
                meta_bi = chk.get("_meta_bilateral") or {}
                if as_row.get("ojo") == "AO" and str(meta_bi.get("modalidad") or "").lower() == "escalonada":
                    es_escalonada = True
                    orden = meta_bi.get("orden") or "OD_primero"
                    p1_ojo = "OI" if orden == "OI_primero" else "OD"
                    p2_ojo = "OD" if p1_ojo == "OI" else "OI"
                    
                    if ojo == p1_ojo and ojo != p2_ojo:
                        return f"1° OJO A INTERVENIR: {ojo_lado} - 1° ETAPA QUIRÚRGICA"
                    elif ojo == p2_ojo and ojo != p1_ojo:
                        return f"2° OJO A INTERVENIR: {ojo_lado} - 2° ETAPA QUIRÚRGICA"
                    
                    f_turno = str(turno.get("fecha_cirugia") or "")
                    f_def1 = str(as_row.get("fecha_definitiva_cirugia") or "")
                    f_def2 = str(meta_bi.get("fecha_definitiva_2do_ojo") or "")
                    if f_turno and f_turno == f_def1:
                        return f"1° OJO A INTERVENIR: {ojo_lado} - 1° ETAPA QUIRÚRGICA"
                    elif f_turno and f_turno == f_def2:
                        return f"2° OJO A INTERVENIR: {ojo_lado} - 2° ETAPA QUIRÚRGICA"
        except Exception as e_res:
            logger.warning(f"Aviso resolviendo lateralidad clínica extendida: {e_res}")

    if es_escalonada:
        etapa = str(turno.get("etapa") or turno.get("etapa_quirurgica") or "").lower()
        if etapa in ("1er_ojo", "primer_ojo", "1") or turno.get("es_primer_ojo"):
            return f"1° OJO A INTERVENIR: {ojo_lado} - 1° ETAPA QUIRÚRGICA"
        elif etapa in ("2do_ojo", "segundo_ojo", "2") or turno.get("es_segundo_ojo"):
            return f"2° OJO A INTERVENIR: {ojo_lado} - 2° ETAPA QUIRÚRGICA"
        return f"{ojo_lado} - ETAPA QUIRÚRGICA INDEPENDIENTE"

    if ojo == "AO":
        return "AMBOS OJOS (AO) - EN EL MISMO ACTO QUIRÚRGICO"
    elif ojo == "OI":
        return "OJO IZQUIERDO (OI)"
    return "OJO DERECHO (OD)"


def registrar_firma_consentimiento(
    token: str,
    firma_base64: str,
    ip_origen: str,
    user_agent: str
) -> Dict[str, Any]:
    """
    Registra la firma del paciente, genera el PDF definitivo y actualiza el turno a 'firmado_digital'.
    """
    import hashlib
    from datetime import datetime, timezone, timedelta
    from app.services.pdf_service import generar_pdf_consentimiento_informado
    
    turno = get_consentimiento_by_token(token)
    if not turno:
        return {"success": False, "error": "Token de consentimiento inválido o expirado."}
    
    paciente = turno.get("pacientes") or {}
    config = get_configuracion_quirofano()
    plantillas = config.get("plantillas_consentimiento") or []
    
    # Determinar texto legal correspondiente
    practica_nombre = turno.get("practica_nombre") or ""
    practica_cod = turno.get("practica_codigo") or ""
    practica_id = turno.get("practica_id") or ""
    
    # 1. Intentar resolver desde las reglas del Nomenclador
    cuerpo_template = None
    resumen_practica = get_practica_resumen_operativo(practica_id or practica_cod or practica_nombre)
    if resumen_practica and resumen_practica.get("habilitar_consentimiento") and resumen_practica.get("texto_consentimiento"):
        cuerpo_template = resumen_practica["texto_consentimiento"]
        
    # 2. Fallback a plantillas de quirófano general
    if not cuerpo_template:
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
            
        cuerpo_template = (plantilla_sel.get("cuerpo") if plantilla_sel else "") or (
            "Por medio de la presente, yo {paciente}, DNI {dni}, declaro que he sido debidamente informado "
            "por el Dr. {cirujano} acerca de la intervención quirúrgica de {cirugia} a realizarse en mi "
            "ojo {ojo_intervenido} en {quirofano}. He comprendido los beneficios, riesgos inherentes y cuidados postoperatorios, "
            "otorgando mi consentimiento libre e informado."
        )
    
    # Reemplazo seguro de variables dinámicas con descripción pericial de lateralidad
    ojo_desc = resolver_descripcion_ojo_clinico(turno)
    turno["ojo_desc"] = ojo_desc
    # Jerarquía estricta de fecha para el documento legal:
    # 1° fecha_cirugia del propio turno (indispensable para 1° y 2° ojo en bilaterales escalonadas)
    # 2° Fallback a fecha_definitiva_cirugia si el turno no tuviese fecha asignada
    fecha_cirugia_val = str(turno.get("fecha_cirugia") or "")
    if not fecha_cirugia_val and turno.get("asesoria_id"):
        try:
            res_a_f = supabase.table("asesorias_quirurgicas").select("fecha_definitiva_cirugia").eq("id", turno["asesoria_id"]).limit(1).execute()
            if res_a_f.data and res_a_f.data[0].get("fecha_definitiva_cirugia"):
                fecha_cirugia_val = str(res_a_f.data[0]["fecha_definitiva_cirugia"])
        except Exception:
            pass

    cuerpo_final = render_consent_template(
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
            "quirofano": (turno.get("quirofanos") or {}).get("nombre") or "Quirófano",
            "fecha": fecha_cirugia_val,
            "fecha_cirugia": fecha_cirugia_val,
            "hora_cirugia": str(turno.get("hora_inicio") or "")[:5],
            "hora_inicio": str(turno.get("hora_inicio") or "")[:5],
        }
    )
    
    now_dt_utc = datetime.now(timezone.utc)
    now_utc_str = now_dt_utc.strftime("%Y-%m-%d %H:%M:%S")
    now_art_dt = now_dt_utc.astimezone(timezone(timedelta(hours=-3)))
    now_art_str = now_art_dt.strftime("%d/%m/%Y %H:%M:%S")
    
    # Hash integral de trazabilidad (Ley 25.506 Art. 5)
    sig_hash = hashlib.sha256(firma_base64.encode("utf-8")).hexdigest()
    id_traza = turno.get("id") or turno.get("asesoria_id") or token
    hash_payload = f"{id_traza}:{paciente.get('dni')}:{now_utc_str}:{ip_origen}:{user_agent}:{sig_hash}"
    doc_hash = hashlib.sha256(hash_payload.encode()).hexdigest()
    
    metadata = {
        "timestamp": now_utc_str,
        "timestamp_utc": now_utc_str,
        "timestamp_art": now_art_str,
        "fecha_hora": now_art_str,
        "ip": ip_origen,
        "ip_origen": ip_origen,
        "user_agent": user_agent,
        "hash": doc_hash,
        "token": token
    }
    
    try:
        pdf_filename = generar_pdf_consentimiento_informado(
            turno=turno,
            paciente=paciente,
            texto_consentimiento=cuerpo_final,
            firma_img_base64=firma_base64,
            firma_metadata=metadata
        )
        pdf_url = f"/static/{pdf_filename}"
        
        # Actualizar turnos_quirofano solo si existe turno real vinculado
        if turno.get("id"):
            update_payload = {
                "consentimiento_estado": "firmado_digital",
                "consentimiento_firmado_at": now_dt_utc.isoformat(),
                "consentimiento_firma_ip": ip_origen,
                "consentimiento_firma_img": firma_base64, # 100% completo para estampar en el PDF
                "consentimiento_pdf_url": pdf_url,
                "updated_at": "now()"
            }
            supabase.table("turnos_quirofano").update(update_payload).eq("id", turno["id"]).execute()

            # Si el turno del token fue reemplazado/cancelado después de enviar el enlace,
            # propagar la firma digital al turno activo actual de la misma asesoría (y mismo ojo si es escalonada)
            if turno.get("asesoria_id"):
                try:
                    prop_query = (
                        supabase.table("turnos_quirofano")
                        .update(update_payload)
                        .eq("asesoria_id", turno["asesoria_id"])
                        .neq("id", turno["id"])
                        .neq("estado", "cancelado")
                    )
                    ojo_prop = str(turno.get("ojo") or "").upper()
                    if bool(turno.get("es_bilateral_escalonada")) and ojo_prop in ("OD", "OI"):
                        prop_query = prop_query.eq("ojo", ojo_prop)
                    prop_query.execute()
                except Exception as prop_err:
                    logger.warning(f"No se pudo propagar firma de consentimiento a turnos activos de asesoría {turno.get('asesoria_id')}: {prop_err}")

        # Actualizar fuente canónica en asesorias_quirurgicas.checklist_prequirurgico (por ojo)
        if turno.get("asesoria_id"):
            try:
                as_id = turno["asesoria_id"]
                res_a = supabase.table("asesorias_quirurgicas").select("ojo, checklist_prequirurgico, paciente_id").eq("id", as_id).limit(1).execute()
                if res_a.data:
                    row_a = res_a.data[0]
                    chk = row_a.get("checklist_prequirurgico") or {}
                    if not isinstance(chk, dict):
                        chk = {}
                    meta_bi = chk.get("_meta_bilateral") or {}
                    es_esc = bool(turno.get("es_bilateral_escalonada")) or (
                        str(row_a.get("ojo") or "").upper() == "AO" and str(meta_bi.get("modalidad") or "").lower() == "escalonada"
                    )
                    ojo_t = str(turno.get("ojo") or "").upper()
                    c_key = turno.get("_consent_key") or (
                        f"_consentimiento_qx_{ojo_t}" if (es_esc and ojo_t in ("OD", "OI")) else "_consentimiento_qx"
                    )
                    chk["consentimiento_firmado"] = True
                    chk["_consentimiento_modo"] = "digital"
                    chk["_consentimiento_firmado_at"] = now_dt_utc.isoformat()
                    consent_entry = {
                        "estado": "firmado_digital",
                        "firmado_at": now_dt_utc.isoformat(),
                        "modo": "digital",
                        "token": token,
                        "pdf_url": pdf_url,
                        "ojo": ojo_t or row_a.get("ojo") or "OD"
                    }
                    chk[c_key] = consent_entry
                    if c_key != "_consentimiento_qx":
                        chk["_consentimiento_qx"] = consent_entry
                    supabase.table("asesorias_quirurgicas").update({
                        "checklist_prequirurgico": chk,
                        "ultimo_contacto_at": now_dt_utc.isoformat(),
                        "updated_at": "now()"
                    }).eq("id", as_id).execute()

                    crear_evolucion_asesoria({
                        "asesoria_id": as_id,
                        "paciente_id": res_a.data[0].get("paciente_id") or paciente.get("id"),
                        "tipo": "hito_clinico",
                        "contenido": f"✍️ Consentimiento Informado Quirúrgico firmado digitalmente desde celular ({now_art_str}). Documento oficial: {pdf_url}",
                        "autor": "Paciente (Portal Web)",
                        "fecha": now_art_str[:10]
                    })
            except Exception as e_as_sync:
                logger.warning(f"Aviso sincronizando firma digital de consentimiento con asesoría: {e_as_sync}")
        
        return {
            "success": True,
            "pdf_url": pdf_url,
            "hash": doc_hash,
            "timestamp": now_utc_str,
            "timestamp_art": now_art_str,
            "ip": ip_origen,
            "paciente_nombre": paciente.get("nombre"),
            "fecha_cirugia": turno.get("fecha_cirugia"),
            "hora_inicio": turno.get("hora_inicio"),
            "practica_nombre": turno.get("practica_nombre"),
            "ojo": turno.get("ojo")
        }
    except Exception as e:
        logger.error(f"Error generando y registrando firma de consentimiento: {e}")
        return {"success": False, "error": str(e)}


def asegurar_turno_para_consentimiento_asesoria(
    asesoria_id: str, 
    ojo: Optional[str] = None,
    crear_si_no_existe: bool = False
) -> Optional[Dict[str, Any]]:
    """
    Garantiza que exista un registro de procedimiento en turnos_quirofano vinculado a la asesoría,
    con su token seguro de consentimiento, paciente y práctica resueltos.
    Si se especifica ojo ('OD' o 'OI'), busca o asegura el turno específico para ese ojo.
    Si ya existe un turno activo, lo reutiliza sin duplicar.
    Si no existe y crear_si_no_existe es False (comportamiento por defecto), retorna None sin crear turnos espurios.
    Si no existe y crear_si_no_existe es True, crea un registro de procedimiento formal.
    """
    if not supabase or not asesoria_id:
        return None
    try:
        import secrets
        from datetime import date
        
        # Leer datos actuales de la asesoría para jerarquía de fecha y consistencia clínica
        res_a = supabase.table("asesorias_quirurgicas").select("*, pacientes(*)").eq("id", asesoria_id).limit(1).execute()
        as_data = res_a.data[0] if (res_a.data and len(res_a.data) > 0) else {}
        fecha_oficial = as_data.get("fecha_definitiva_cirugia") or as_data.get("fecha_probable_cirugia")

        # 1. Buscar turno existente no cancelado
        q = supabase.table("turnos_quirofano").select("*, pacientes(*), quirofanos(nombre, codigo)").eq("asesoria_id", asesoria_id).neq("estado", "cancelado")
        if ojo:
            q = q.eq("ojo", ojo.upper())
        resp = q.order("created_at", desc=False).limit(1).execute()

        if resp.data and len(resp.data) > 0:
            turno = resp.data[0]
            upd_payload = {}
            if not turno.get("consentimiento_token"):
                tok = secrets.token_urlsafe(24)
                upd_payload["consentimiento_token"] = tok
                turno["consentimiento_token"] = tok
            
            # Sincronizar fecha definitiva si el turno tiene fecha distinta y no está en curso o completado
            if not ojo and fecha_oficial and str(turno.get("fecha_cirugia") or "") != str(fecha_oficial) and turno.get("estado") in ("programado", "solicitado", "pendiente", "agendado"):
                upd_payload["fecha_cirugia"] = str(fecha_oficial)
                turno["fecha_cirugia"] = str(fecha_oficial)

            # Sincronizar cirujano o práctica si cambió en el expediente
            if as_data.get("practica_nombre") and as_data["practica_nombre"] != "Nueva Cirugía / Procedimiento" and turno.get("practica_nombre") != as_data["practica_nombre"]:
                upd_payload["practica_nombre"] = as_data["practica_nombre"]
                upd_payload["practica_codigo"] = as_data.get("practica_codigo") or None
                turno["practica_nombre"] = as_data["practica_nombre"]
                turno["practica_codigo"] = as_data.get("practica_codigo") or None

            if as_data.get("medico_cirujano_nombre") and turno.get("cirujano_nombre") != as_data["medico_cirujano_nombre"]:
                upd_payload["cirujano_nombre"] = as_data["medico_cirujano_nombre"]
                upd_payload["cirujano_id"] = as_data.get("medico_cirujano_id") or None
                turno["cirujano_nombre"] = as_data["medico_cirujano_nombre"]
                turno["cirujano_id"] = as_data.get("medico_cirujano_id") or None

            if upd_payload:
                upd_payload["updated_at"] = "now()"
                supabase.table("turnos_quirofano").update(upd_payload).eq("id", turno["id"]).execute()

            return turno

        # 2. Nunca crear turnos ficticios en turnos_quirofano sin sala/horario reales
        return None
    except Exception as e:
        logger.error(f"Error en asegurar_turno_para_consentimiento_asesoria ({asesoria_id}): {e}")
        raise


def asegurar_consentimiento_asesoria(
    asesoria_id: str,
    ojo: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """
    Obtiene el contexto de consentimiento para una asesoría y ojo ('OD'/'OI' o unilateral):
    - Si existe turno activo en turnos_quirofano, lo retorna.
    - Si NO existe turno en Quirófano, persiste/lee el token y estado directamente en
      asesorias_quirurgicas.checklist_prequirurgico sin crear turnos ficticios.
    """
    if not supabase or not asesoria_id:
        return None
    try:
        import secrets
        res_a = supabase.table("asesorias_quirurgicas").select("*, pacientes(*)").eq("id", asesoria_id).limit(1).execute()
        if not res_a.data:
            return None
        as_data = res_a.data[0]
        pac = as_data.get("pacientes") or {}
        chk = dict(as_data.get("checklist_prequirurgico") or {}) if isinstance(as_data.get("checklist_prequirurgico"), dict) else {}
        meta_bi = chk.get("_meta_bilateral") or {}
        ojo_caso = (as_data.get("ojo") or "OD").upper()
        es_esc = (ojo_caso == "AO") and (str(meta_bi.get("modalidad") or "").lower() == "escalonada")
        orden = meta_bi.get("orden") or "OD_primero"
        p1_ojo = "OI" if orden == "OI_primero" else "OD"
        p2_ojo = "OD" if p1_ojo == "OI" else "OI"

        ojo_target = ojo_caso
        fecha_target = as_data.get("fecha_definitiva_cirugia") or as_data.get("fecha_probable_cirugia")
        if es_esc:
            ojo_l = (ojo or "").lower()
            if ojo_l in ("segundo_ojo", "2do_ojo", p2_ojo.lower()):
                ojo_target = p2_ojo
                fecha_target = meta_bi.get("fecha_definitiva_2do_ojo") or meta_bi.get("fecha_probable_2do_ojo") or fecha_target
            else:
                ojo_target = p1_ojo
            c_key = f"_consentimiento_qx_{ojo_target}"
        else:
            if ojo and ojo.upper() in ("OD", "OI"):
                ojo_target = ojo.upper()
            c_key = "_consentimiento_qx"

        turno_real = asegurar_turno_para_consentimiento_asesoria(
            asesoria_id,
            ojo=ojo_target if es_esc else (ojo.upper() if ojo and ojo.upper() in ("OD", "OI") else None),
            crear_si_no_existe=False
        )
        if turno_real:
            return turno_real

        c_obj = dict(chk.get(c_key) or {})
        tok = c_obj.get("token") or (as_data.get("consentimiento_token") if c_key == "_consentimiento_qx" else None)
        if not tok:
            tok = secrets.token_urlsafe(24)
            c_obj["token"] = tok
            if not c_obj.get("estado"):
                c_obj["estado"] = "pendiente_envio"
            c_obj["ojo"] = ojo_target
            chk[c_key] = c_obj
            supabase.table("asesorias_quirurgicas").update({
                "checklist_prequirurgico": chk,
                "updated_at": "now()"
            }).eq("id", asesoria_id).execute()

        return {
            "id": None,
            "asesoria_id": asesoria_id,
            "paciente_id": as_data.get("paciente_id") or pac.get("id"),
            "pacientes": pac,
            "quirofanos": {"nombre": "A confirmar por Quirófano"},
            "fecha_cirugia": str(fecha_target) if fecha_target else None,
            "hora_inicio": None,
            "ojo": ojo_target,
            "es_bilateral_escalonada": es_esc,
            "cirujano_id": as_data.get("medico_cirujano_id"),
            "cirujano_nombre": as_data.get("medico_cirujano_nombre") or "Médico Cirujano",
            "practica_codigo": as_data.get("practica_codigo"),
            "practica_nombre": as_data.get("practica_nombre") or "Cirugía Oftalmológica",
            "consentimiento_token": tok,
            "consentimiento_estado": c_obj.get("estado") or "pendiente_envio",
            "consentimiento_pdf_url": c_obj.get("pdf_url"),
            "consentimiento_firmado_at": c_obj.get("firmado_at"),
            "_consent_key": c_key,
        }
    except Exception as e_ac:
        logger.error(f"Error en asegurar_consentimiento_asesoria ({asesoria_id}): {e_ac}")
        return None


def asegurar_turnos_para_consentimiento_asesoria(
    asesoria_id: str,
    crear_si_no_existe: bool = False
) -> Dict[str, Any]:
    """
    Evalúa la asesoría quirúrgica. Si es bilateral escalonada (2 días separados),
    gestiona turnos independientes para el 1° y 2° ojo con sus respectivos
    tokens de consentimiento, fechas y lateralidades específicas.
    Si crear_si_no_existe es False (comportamiento por defecto para lectura/GET),
    no genera ningún registro espurio en turnos_quirofano.
    Retorna un diccionario estructurado con la información de ambos ojos y compatibilidad consolidada.
    """
    if not supabase or es_borrador_o_nulo(asesoria_id):
        if crear_si_no_existe and es_borrador_o_nulo(asesoria_id):
            raise ValueError("Debe guardar primero el caso quirúrgico antes de gestionar turnos o consentimientos.")
        return {"es_bilateral_escalonada": False, "tiene_turno": False, "consentimiento": None}
    try:
        import secrets
        from datetime import date

        # 1. Leer datos de la asesoría
        res_a = supabase.table("asesorias_quirurgicas").select("*, pacientes(*)").eq("id", asesoria_id).limit(1).execute()
        if not res_a.data or len(res_a.data) == 0:
            return {"es_bilateral_escalonada": False, "tiene_turno": False, "consentimiento": None}
        as_data = res_a.data[0]
        pac = as_data.get("pacientes") or {}
        pac_id = as_data.get("paciente_id") or pac.get("id")

        chk = as_data.get("checklist_prequirurgico") or {}
        if not isinstance(chk, dict):
            chk = {}
        meta_bilateral = chk.get("_meta_bilateral") or {}
        if not isinstance(meta_bilateral, dict):
            meta_bilateral = {}

        ojo_caso = (as_data.get("ojo") or "").upper()
        modalidad = meta_bilateral.get("modalidad") or as_data.get("modalidad_bilateral")
        es_bilateral_escalonada = (ojo_caso == "AO" and str(modalidad or "").lower() == "escalonada")

        if not es_bilateral_escalonada:
            # Caso Unilateral o Bilateral Simultáneo (1 solo acto / 1 solo consentimiento)
            t_unico = asegurar_turno_para_consentimiento_asesoria(asesoria_id, ojo=ojo_caso if ojo_caso in ("OD", "OI") else None, crear_si_no_existe=crear_si_no_existe)
            ojo_desc_unico = (
                "Ambos Ojos (AO) - En el Mismo Acto Quirúrgico" if ojo_caso == "AO"
                else "Ojo Derecho (OD)" if ojo_caso == "OD"
                else "Ojo Izquierdo (OI)" if ojo_caso == "OI"
                else ojo_caso
            )
            f_unica = as_data.get("fecha_definitiva_cirugia") or as_data.get("fecha_probable_cirugia")
            if not t_unico:
                c_uni_chk = dict(chk.get("_consentimiento_qx") or {})
                c_est_u = c_uni_chk.get("estado") or ("firmado_papel" if chk.get("consentimiento_firmado") else "pendiente")
                es_firmado_u = bool(c_uni_chk.get("firmado_at") or chk.get("consentimiento_firmado") or c_est_u in ("firmado_digital", "firmado_papel", "firmado"))
                return {
                    "ok": True,
                    "es_bilateral_escalonada": False,
                    "tiene_turno": False,
                    "turno_principal": None,
                    "primer_ojo": None,
                    "segundo_ojo": None,
                    "consentimiento": {
                        "turno_id": None,
                        "ojo": ojo_caso or "OD",
                        "ojo_desc": ojo_desc_unico,
                        "estado": c_est_u,
                        "firmado": es_firmado_u,
                        "modo_firma": "papel" if c_est_u == "firmado_papel" else ("digital" if es_firmado_u else None),
                        "token": c_uni_chk.get("token") or as_data.get("consentimiento_token"),
                        "pdf_url": c_uni_chk.get("pdf_url"),
                        "firmado_at": c_uni_chk.get("firmado_at") or chk.get("_consentimiento_firmado_at"),
                        "fecha": f_unica,
                        "fecha_cirugia": f_unica,
                        "hora_inicio": None,
                        "practica_nombre": as_data.get("practica_nombre"),
                        "cirujano_nombre": as_data.get("medico_cirujano_nombre")
                    }
                }

            c_est = t_unico.get("consentimiento_estado") or "pendiente_envio"
            f_turno_unica = t_unico.get("fecha_cirugia") or f_unica
            return {
                "ok": True,
                "es_bilateral_escalonada": False,
                "tiene_turno": True,
                "turno_principal": t_unico,
                "primer_ojo": None,
                "segundo_ojo": None,
                "consentimiento": {
                    "turno_id": t_unico.get("id"),
                    "ojo": t_unico.get("ojo") or ojo_caso or "OD",
                    "ojo_desc": ojo_desc_unico,
                    "estado": c_est,
                    "firmado": c_est in ("firmado_digital", "firmado_papel", "firmado"),
                    "modo_firma": "papel" if c_est == "firmado_papel" else ("digital" if c_est in ("firmado_digital", "firmado") else None),
                    "token": t_unico.get("consentimiento_token"),
                    "pdf_url": t_unico.get("consentimiento_pdf_url"),
                    "firmado_at": t_unico.get("consentimiento_firmado_at"),
                    "fecha": f_turno_unica,
                    "fecha_cirugia": f_turno_unica,
                    "hora_inicio": t_unico.get("hora_inicio"),
                    "practica_nombre": t_unico.get("practica_nombre") or as_data.get("practica_nombre"),
                    "cirujano_nombre": t_unico.get("cirujano_nombre") or as_data.get("medico_cirujano_nombre")
                }
            }

        # Caso Bilateral Escalonada (2 Actos Quirúrgicos Independientes)
        orden = meta_bilateral.get("orden") or "OD_primero"
        primer_ojo = "OI" if orden == "OI_primero" else "OD"
        segundo_ojo = "OD" if primer_ojo == "OI" else "OI"

        fecha_1 = as_data.get("fecha_definitiva_cirugia") or as_data.get("fecha_probable_cirugia") or date.today().isoformat()
        fecha_2 = meta_bilateral.get("fecha_definitiva_2do_ojo") or meta_bilateral.get("fecha_probable_2do_ojo") or fecha_1

        # Obtener turnos existentes activos de esta asesoría
        res_t = supabase.table("turnos_quirofano").select("*, pacientes(*), quirofanos(nombre, codigo)").eq("asesoria_id", asesoria_id).neq("estado", "cancelado").execute()
        turnos = res_t.data or []

        primer_ojo_label = f"1° Ojo ({'Ojo Derecho - OD' if primer_ojo == 'OD' else 'Ojo Izquierdo - OI'})"
        segundo_ojo_label = f"2° Ojo ({'Ojo Derecho - OD' if segundo_ojo == 'OD' else 'Ojo Izquierdo - OI'})"

        primer_ojo_desc = f"1° Ojo a Operar ({'OD' if primer_ojo == 'OD' else 'OI'})"
        segundo_ojo_desc = f"2° Ojo a Operar ({'OD' if segundo_ojo == 'OD' else 'OI'})"

        if not turnos:
            c1 = dict(chk.get(f"_consentimiento_qx_{primer_ojo}") or chk.get("_consentimiento_qx") or {})
            c2 = dict(chk.get(f"_consentimiento_qx_{segundo_ojo}") or {})
            est1 = c1.get("estado") or "pendiente"
            est2 = c2.get("estado") or "pendiente"
            f1_b = bool(c1.get("firmado_at") or est1 in ("firmado_digital", "firmado_papel", "firmado"))
            f2_b = bool(c2.get("firmado_at") or est2 in ("firmado_digital", "firmado_papel", "firmado"))
            p1_mock = {
                "turno_id": None,
                "ojo": primer_ojo,
                "ojo_label": primer_ojo_label,
                "ojo_desc": primer_ojo_desc,
                "etapa": "1er_ojo",
                "etapa_texto": "1° Acto Quirúrgico",
                "fecha": str(fecha_1),
                "fecha_cirugia": str(fecha_1),
                "hora_inicio": None,
                "estado": est1,
                "firmado": f1_b,
                "modo_firma": "papel" if est1 == "firmado_papel" else ("digital" if est1 in ("firmado_digital", "firmado") else None),
                "token": c1.get("token"),
                "pdf_url": c1.get("pdf_url"),
                "firmado_at": c1.get("firmado_at"),
                "practica_nombre": as_data.get("practica_nombre"),
                "cirujano_nombre": as_data.get("medico_cirujano_nombre")
            }
            p2_mock = {
                "turno_id": None,
                "ojo": segundo_ojo,
                "ojo_label": segundo_ojo_label,
                "ojo_desc": segundo_ojo_desc,
                "etapa": "2do_ojo",
                "etapa_texto": "2° Acto Quirúrgico",
                "fecha": str(fecha_2),
                "fecha_cirugia": str(fecha_2),
                "hora_inicio": None,
                "estado": est2,
                "firmado": f2_b,
                "modo_firma": "papel" if est2 == "firmado_papel" else ("digital" if est2 in ("firmado_digital", "firmado") else None),
                "token": c2.get("token"),
                "pdf_url": c2.get("pdf_url"),
                "firmado_at": c2.get("firmado_at"),
                "practica_nombre": as_data.get("practica_nombre"),
                "cirujano_nombre": as_data.get("medico_cirujano_nombre")
            }
            ambos_f = f1_b and f2_b
            alguno_f = f1_b or f2_b
            alguno_env = est1 in ("enviado_wa", "enviado_whatsapp") or est2 in ("enviado_wa", "enviado_whatsapp")
            est_cons = "firmado_digital" if ambos_f else ("parcialmente_firmado" if alguno_f else ("enviado_whatsapp" if alguno_env else "pendiente"))
            return {
                "ok": True,
                "es_bilateral_escalonada": True,
                "tiene_turno": False,
                "primer_ojo": p1_mock,
                "segundo_ojo": p2_mock,
                "turno_principal": None,
                "consentimiento": {
                    **p1_mock,
                    "estado_consolidado": est_cons,
                    "ambos_firmados": ambos_f
                }
            }

        # Ordenar turnos cronológicamente por fecha de cirugía y hora
        turnos_ordenados = sorted(turnos, key=lambda x: (str(x.get("fecha_cirugia") or ""), str(x.get("hora_inicio") or "")))
        turnos_candidatos = list(turnos_ordenados)

        # 1. Emparejar turno del 1° ojo (prioridad: fecha_1; respaldo: 1er turno cronológico)
        turno_1 = None
        if fecha_1:
            for t in turnos_candidatos:
                if str(t.get("fecha_cirugia") or "") == str(fecha_1):
                    turno_1 = t
                    turnos_candidatos.remove(t)
                    break
        if not turno_1 and turnos_candidatos:
            turno_1 = turnos_candidatos.pop(0)

        # Garantizar que el turno_1 tenga la lateralidad correcta del 1° ojo
        if turno_1 and (turno_1.get("ojo") or "").upper() != primer_ojo:
            try:
                supabase.table("turnos_quirofano").update({"ojo": primer_ojo, "updated_at": "now()"}).eq("id", turno_1["id"]).execute()
                turno_1["ojo"] = primer_ojo
            except Exception as e_upd_o1:
                logger.warning(f"Aviso actualizando lateralidad de turno 1 en consentimiento: {e_upd_o1}")

        # Nunca crear turnos ficticios si falta turno_1 o turno_2; usar checklist_prequirurgico como respaldo
        if turno_1 and not turno_1.get("consentimiento_token"):
            tok1 = (chk.get(f"_consentimiento_qx_{primer_ojo}") or {}).get("token") or secrets.token_urlsafe(24)
            supabase.table("turnos_quirofano").update({"consentimiento_token": tok1, "updated_at": "now()"}).eq("id", turno_1["id"]).execute()
            turno_1["consentimiento_token"] = tok1

        # 2. Emparejar turno del 2° ojo (prioridad: fecha_2; respaldo: siguiente turno cronológico)
        turno_2 = None
        if fecha_2:
            for t in turnos_candidatos:
                if str(t.get("fecha_cirugia") or "") == str(fecha_2):
                    turno_2 = t
                    turnos_candidatos.remove(t)
                    break
        if not turno_2 and turnos_candidatos:
            turno_2 = turnos_candidatos.pop(0)

        # Garantizar que el turno_2 tenga la lateralidad correcta del 2° ojo
        if turno_2 and (turno_2.get("ojo") or "").upper() != segundo_ojo:
            try:
                supabase.table("turnos_quirofano").update({"ojo": segundo_ojo, "updated_at": "now()"}).eq("id", turno_2["id"]).execute()
                turno_2["ojo"] = segundo_ojo
            except Exception as e_upd_o2:
                logger.warning(f"Aviso actualizando lateralidad de turno 2 en consentimiento: {e_upd_o2}")

        if turno_2 and not turno_2.get("consentimiento_token"):
            tok2 = (chk.get(f"_consentimiento_qx_{segundo_ojo}") or {}).get("token") or secrets.token_urlsafe(24)
            supabase.table("turnos_quirofano").update({"consentimiento_token": tok2, "updated_at": "now()"}).eq("id", turno_2["id"]).execute()
            turno_2["consentimiento_token"] = tok2

        # Armar estructuras por ojo (heredando de checklist_prequirurgico si un ojo aún no tiene turno)
        c1_chk = dict(chk.get(f"_consentimiento_qx_{primer_ojo}") or chk.get("_consentimiento_qx") or {})
        c2_chk = dict(chk.get(f"_consentimiento_qx_{segundo_ojo}") or {})
        c_est1 = ((turno_1.get("consentimiento_estado") if turno_1 else None) or c1_chk.get("estado") or "pendiente")
        c_est2 = ((turno_2.get("consentimiento_estado") if turno_2 else None) or c2_chk.get("estado") or "pendiente")

        f1_val = str((turno_1.get("fecha_cirugia") if turno_1 else None) or fecha_1 or "")
        f2_val = str((turno_2.get("fecha_cirugia") if turno_2 else None) or fecha_2 or "")

        primer_ojo_info = {
            "turno_id": turno_1.get("id") if turno_1 else None,
            "ojo": primer_ojo,
            "ojo_label": primer_ojo_label,
            "ojo_desc": primer_ojo_desc,
            "etapa": "1er_ojo",
            "etapa_texto": "1° Acto Quirúrgico",
            "fecha": f1_val,
            "fecha_cirugia": f1_val,
            "hora_inicio": turno_1.get("hora_inicio") if turno_1 else None,
            "estado": c_est1,
            "firmado": c_est1 in ("firmado_digital", "firmado_papel", "firmado"),
            "modo_firma": "papel" if c_est1 == "firmado_papel" else ("digital" if c_est1 in ("firmado_digital", "firmado") else None),
            "token": turno_1.get("consentimiento_token") if turno_1 else None,
            "pdf_url": turno_1.get("consentimiento_pdf_url") if turno_1 else None,
            "firmado_at": turno_1.get("consentimiento_firmado_at") if turno_1 else None,
            "practica_nombre": turno_1.get("practica_nombre") if turno_1 else as_data.get("practica_nombre"),
            "cirujano_nombre": turno_1.get("cirujano_nombre") if turno_1 else as_data.get("medico_cirujano_nombre")
        }

        segundo_ojo_info = {
            "turno_id": turno_2.get("id") if turno_2 else None,
            "ojo": segundo_ojo,
            "ojo_label": segundo_ojo_label,
            "ojo_desc": segundo_ojo_desc,
            "etapa": "2do_ojo",
            "etapa_texto": "2° Acto Quirúrgico",
            "fecha": f2_val,
            "fecha_cirugia": f2_val,
            "hora_inicio": turno_2.get("hora_inicio") if turno_2 else None,
            "estado": c_est2,
            "firmado": c_est2 in ("firmado_digital", "firmado_papel", "firmado"),
            "modo_firma": "papel" if c_est2 == "firmado_papel" else ("digital" if c_est2 in ("firmado_digital", "firmado") else None),
            "token": turno_2.get("consentimiento_token") if turno_2 else None,
            "pdf_url": turno_2.get("consentimiento_pdf_url") if turno_2 else None,
            "firmado_at": turno_2.get("consentimiento_firmado_at") if turno_2 else None,
            "practica_nombre": (turno_2.get("practica_nombre") if turno_2 else (turno_1.get("practica_nombre") if turno_1 else as_data.get("practica_nombre"))),
            "cirujano_nombre": (turno_2.get("cirujano_nombre") if turno_2 else (turno_1.get("cirujano_nombre") if turno_1 else as_data.get("medico_cirujano_nombre")))
        }

        # Estado consolidado para retrocompatibilidad
        ambos_firmados = primer_ojo_info["firmado"] and segundo_ojo_info["firmado"]
        al_menos_uno_firmado = primer_ojo_info["firmado"] or segundo_ojo_info["firmado"]
        al_menos_uno_enviado = (c_est1 in ("enviado_wa", "enviado_whatsapp") or c_est2 in ("enviado_wa", "enviado_whatsapp"))

        estado_consolidado = "firmado_digital" if ambos_firmados else (
            "parcialmente_firmado" if al_menos_uno_firmado else (
                "enviado_whatsapp" if al_menos_uno_enviado else "pendiente"
            )
        )

        return {
            "ok": True,
            "es_bilateral_escalonada": True,
            "tiene_turno": bool(turno_1 or turno_2),
            "primer_ojo": primer_ojo_info,
            "segundo_ojo": segundo_ojo_info,
            "turno_principal": turno_1,
            "consentimiento": {
                **primer_ojo_info,
                "estado_consolidado": estado_consolidado,
                "ambos_firmados": ambos_firmados
            }
        }
    except Exception as e:
        logger.error(f"Error en asegurar_turnos_para_consentimiento_asesoria ({asesoria_id}): {e}", exc_info=True)
        return {"ok": False, "es_bilateral_escalonada": False, "tiene_turno": False, "consentimiento": None, "error": str(e)}


def registrar_firma_papel_asesoria(
    asesoria_id: str, 
    observaciones: Optional[str] = None,
    ojo_objetivo: Optional[str] = None
) -> Dict[str, Any]:
    """
    Registra que el paciente firmó el consentimiento informado en formato físico/papel en la clínica.
    Soporta cirugías bilaterales escalonadas permitiendo asentar la firma por ojo ('primer_ojo', 'segundo_ojo', 'OD', 'OI' o 'ambos').
    Actualiza el turno en Quirófano, marca el checklist prequirúrgico y asienta el hito en la bitácora.
    """
    if not supabase or not asesoria_id:
        return {"success": False, "error": "Datos inválidos"}
    try:
        from datetime import datetime, timezone, timedelta
        now_utc = datetime.now(timezone.utc)
        now_art = now_utc.astimezone(timezone(timedelta(hours=-3)))
        now_art_str = now_art.strftime("%d/%m/%Y %H:%M")
        
        info_dual = asegurar_turnos_para_consentimiento_asesoria(asesoria_id)
        es_bilateral = info_dual.get("es_bilateral_escalonada", False)

        turnos_a_firmar = []
        detalle_ojo = ""

        if es_bilateral:
            obj = (ojo_objetivo or "primer_ojo").lower()
            p1 = info_dual.get("primer_ojo") or {}
            p2 = info_dual.get("segundo_ojo") or {}

            if obj in ["segundo_ojo", "2do_ojo", (p2.get("ojo") or "").lower()]:
                if p2.get("turno_id"):
                    turnos_a_firmar.append(p2["turno_id"])
                    detalle_ojo = f" (2° Ojo - {p2.get('ojo')})"
            elif obj in ["ambos", "ambos_ojos", "ao"]:
                if p1.get("turno_id"):
                    turnos_a_firmar.append(p1["turno_id"])
                if p2.get("turno_id"):
                    turnos_a_firmar.append(p2["turno_id"])
                detalle_ojo = " (Ambos Ojos)"
            else:
                if p1.get("turno_id"):
                    turnos_a_firmar.append(p1["turno_id"])
                    detalle_ojo = f" (1° Ojo - {p1.get('ojo')})"
        else:
            t = info_dual.get("turno_principal") or asegurar_turno_para_consentimiento_asesoria(asesoria_id)
            if t and t.get("id"):
                turnos_a_firmar.append(t["id"])

        if not turnos_a_firmar:
            return {"success": False, "error": "No se encontraron turnos para asentar la firma."}

        # 1. Actualizar turnos_quirofano
        upd_turno = {
            "consentimiento_estado": "firmado_papel",
            "consentimiento_firmado_at": now_utc.isoformat(),
            "updated_at": "now()"
        }
        for tid in turnos_a_firmar:
            supabase.table("turnos_quirofano").update(upd_turno).eq("id", tid).execute()
        
        # 2. Sincronizar checklist prequirúrgico en asesorias_quirurgicas
        res_a = supabase.table("asesorias_quirurgicas").select("checklist_prequirurgico, paciente_id").eq("id", asesoria_id).limit(1).execute()
        if res_a.data:
            chk = res_a.data[0].get("checklist_prequirurgico") or {}
            if not isinstance(chk, dict):
                chk = {}
            chk["consentimiento_firmado"] = True
            chk["_consentimiento_firmado_at"] = now_utc.isoformat()
            chk["_consentimiento_tipo"] = "papel"
            supabase.table("asesorias_quirurgicas").update({
                "checklist_prequirurgico": chk,
                "updated_at": "now()"
            }).eq("id", asesoria_id).execute()
            
            # 3. Asentar nota en la bitácora
            crear_evolucion_asesoria({
                "asesoria_id": asesoria_id,
                "paciente_id": res_a.data[0].get("paciente_id"),
                "tipo": "hito_clinico",
                "contenido": f"📝 Consentimiento Informado Quirúrgico{detalle_ojo} firmado en formato físico/papel en clínica ({now_art_str}).{f' Observaciones: {observaciones}' if observaciones else ''}",
                "autor": "Asesoría Quirúrgica",
                "fecha": now_art_str[:10]
            })
            
        return {
            "success": True,
            "mensaje": f"Consentimiento en papel{detalle_ojo} registrado exitosamente.",
            "estado": "firmado_papel",
            "firmado_at": now_art_str
        }
    except Exception as e:
        logger.error(f"Error al registrar firma en papel para asesoría {asesoria_id}: {e}")
        return {"success": False, "error": str(e)}
    except Exception as e:
        logger.error(f"Error al registrar firma en papel para asesoría {asesoria_id}: {e}")
        return {"success": False, "error": str(e)}


def generar_pdf_consentimiento_papel(turno_o_asesoria: Dict[str, Any]) -> str:
    """
    Genera el PDF del consentimiento informado en modo 'Para Firma Manuscrita en Papel'
    (sin firma digital, con líneas punteadas para paciente y cirujano).
    """
    from app.services.pdf_service import generar_pdf_consentimiento_informado
    
    turno = turno_o_asesoria
    paciente = turno.get("pacientes") or {}
    
    # Resolver texto de la plantilla
    practica_cod = turno.get("practica_codigo") or ""
    practica_id = turno.get("practica_id") or ""
    practica_nombre = turno.get("practica_nombre") or ""
    
    cuerpo_template = None
    resumen_practica = get_practica_resumen_operativo(practica_id or practica_cod or practica_nombre)
    if resumen_practica and resumen_practica.get("habilitar_consentimiento") and resumen_practica.get("texto_consentimiento"):
        cuerpo_template = resumen_practica["texto_consentimiento"]
        
    if not cuerpo_template:
        config = get_configuracion_quirofano()
        plantillas = config.get("plantillas_consentimiento") or []
        cuerpo_template = plantillas[0]["cuerpo"] if plantillas else "Consentimiento informado para procedimiento quirúrgico."
        
    ojo_desc = resolver_descripcion_ojo_clinico(turno)
    turno["ojo_desc"] = ojo_desc
    
    cuerpo_final = render_consent_template(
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
            "quirofano": (turno.get("quirofanos") or {}).get("nombre") or "A confirmar por Quirófano",
            "fecha": str(turno.get("fecha_cirugia") or ""),
            "fecha_cirugia": str(turno.get("fecha_cirugia") or ""),
            "hora_cirugia": str(turno.get("hora_inicio") or "")[:5],
            "hora_inicio": str(turno.get("hora_inicio") or "")[:5]
        }
    )
    
    # Generar PDF pasando firma_img_base64=None para que use el bloque de firma manuscrita en papel
    pdf_filename = generar_pdf_consentimiento_informado(
        turno=turno,
        paciente=paciente,
        texto_consentimiento=cuerpo_final,
        firma_img_base64=None,
        firma_metadata=None
    )
    return pdf_filename






# ====================================================================
# PRESTADORES DEL EQUIPO QUIRÚRGICO (INSTRUMENTADORES, ANESTESISTAS, ETC.)
# ====================================================================

def get_prestadores(
    rol: Optional[str] = None,
    solo_activos: bool = False,
    roles: Optional[List[str]] = None,
) -> List[Dict[str, Any]]:
    if not supabase:
        return []
    try:
        q = supabase.table("prestadores").select("*")
        if roles:
            q = q.in_("rol", roles)
        elif rol:
            q = q.eq("rol", rol)
        if solo_activos:
            q = q.eq("activo", True)
        resp = q.order("nombre_apellido").execute()
        return resp.data or []
    except Exception as e:
        logger.error(f"Error al listar prestadores: {e}")
        return []

def crear_prestador(datos: Dict[str, Any]) -> Dict[str, Any]:
    if not supabase:
        return {}
    try:
        payload = {**datos, "created_at": "now()", "updated_at": "now()"}
        resp = supabase.table("prestadores").insert(payload).execute()
        return resp.data[0] if resp.data else {}
    except Exception as e:
        logger.error(f"Error al crear prestador: {e}")
        return {}

def actualizar_prestador(prestador_id: str, datos: Dict[str, Any]) -> Dict[str, Any]:
    if not supabase or not prestador_id:
        return {}
    try:
        payload = {**datos, "updated_at": "now()"}
        resp = supabase.table("prestadores").update(payload).eq("id", prestador_id).execute()
        return resp.data[0] if resp.data else {}
    except Exception as e:
        logger.error(f"Error al actualizar prestador {prestador_id}: {e}")
        return {}

def eliminar_prestador(prestador_id: str) -> bool:
    if not supabase or not prestador_id:
        return False
    try:
        supabase.table("prestadores").delete().eq("id", prestador_id).execute()
        return True
    except Exception as e:
        logger.error(f"Error al eliminar prestador {prestador_id}: {e}")
        return False


_PRESTADOR_HONORIFICOS = {"dr", "dra", "lic", "prof", "med", "ing"}
_ROLES_LIMPIABLES_PRESTADOR = ("Cirujano", "Otro", "Anestesista")


def _normalizar_tokens_prestador(nombre: str) -> frozenset:
    """Normaliza un nombre de prestador a un conjunto de tokens sin tildes ni honoríficos."""
    if not nombre:
        return frozenset()
    import unicodedata
    texto = unicodedata.normalize("NFKD", str(nombre))
    texto = "".join(ch for ch in texto if not unicodedata.combining(ch)).lower()
    texto = re.sub(r"\([^)]*\)", " ", texto)
    texto = re.sub(r"[^a-z0-9\s]", " ", texto)
    tokens = [t for t in texto.split() if t and t not in _PRESTADOR_HONORIFICOS]
    return frozenset(tokens)


def _fetch_all_rows(table: str, columns: str, page_size: int = 1000) -> List[Dict[str, Any]]:
    """Lee todas las filas de una tabla en bloques para evitar el truncamiento a 1000 filas de PostgREST."""
    if not supabase:
        return []
    rows: List[Dict[str, Any]] = []
    offset = 0
    while True:
        resp = supabase.table(table).select(columns).range(offset, offset + page_size - 1).execute()
        batch = resp.data or []
        rows.extend(batch)
        if len(batch) < page_size:
            break
        offset += page_size
    return rows


def limpiar_prestadores_no_usados(
    dry_run: bool = True,
    ids_a_deshabilitar: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """
    Evalúa prestadores activos (Cirujano, Otro, Anestesista) contra asesorias_quirurgicas
    y turnos_quirofano, excluyendo estrictamente Instrumentador.
    """
    if not supabase:
        return {
            "success": False,
            "total_evaluados": 0,
            "usados_count": 0,
            "excluidos_instrumentador_count": 0,
            "candidatos_deshabilitar": [],
            "actualizados": 0,
            "ids_deshabilitados": [],
        }

    activos = get_prestadores(solo_activos=True)
    excluidos_instrumentador_count = sum(1 for p in activos if p.get("rol") == "Instrumentador")
    evaluados = [p for p in activos if p.get("rol") in _ROLES_LIMPIABLES_PRESTADOR]

    asesorias = _fetch_all_rows(
        "asesorias_quirurgicas",
        "medico_derivador_id, medico_cirujano_id, medico_derivador_nombre, medico_cirujano_nombre",
    )
    turnos = _fetch_all_rows(
        "turnos_quirofano",
        "cirujano_id, cirujano_nombre, medico_derivador_nombre, anestesiologo_nombre",
    )

    ids_usados: set = set()
    nombres_tokens_usados: set = set()

    for row in asesorias:
        for col_id in ("medico_derivador_id", "medico_cirujano_id"):
            val = row.get(col_id)
            if val is not None:
                try:
                    ids_usados.add(int(val))
                except (TypeError, ValueError):
                    pass
        for col_nom in ("medico_derivador_nombre", "medico_cirujano_nombre"):
            tokens = _normalizar_tokens_prestador(row.get(col_nom) or "")
            if len(tokens) >= 2:
                nombres_tokens_usados.add(tokens)

    for row in turnos:
        val = row.get("cirujano_id")
        if val is not None:
            try:
                ids_usados.add(int(val))
            except (TypeError, ValueError):
                pass
        for col_nom in ("cirujano_nombre", "medico_derivador_nombre", "anestesiologo_nombre"):
            tokens = _normalizar_tokens_prestador(row.get(col_nom) or "")
            if len(tokens) >= 2:
                nombres_tokens_usados.add(tokens)

    nombres_tokens_con_id_usado: set = set()
    for p in evaluados:
        pid = p.get("geclisa_pre_id")
        if pid is not None and pid in ids_usados:
            tokens = _normalizar_tokens_prestador(p.get("nombre_apellido") or "")
            if len(tokens) >= 2:
                nombres_tokens_con_id_usado.add(tokens)

    usados_count = 0
    candidatos_deshabilitar: List[Dict[str, Any]] = []

    for p in evaluados:
        pid = p.get("geclisa_pre_id")
        tokens = _normalizar_tokens_prestador(p.get("nombre_apellido") or "")
        usado_por_id = pid is not None and pid in ids_usados
        usado_por_nombre = (
            len(tokens) >= 2
            and tokens in nombres_tokens_usados
            and tokens not in nombres_tokens_con_id_usado
        )
        posible_duplicado = (
            not usado_por_id
            and len(tokens) >= 2
            and tokens in nombres_tokens_con_id_usado
        )

        if usado_por_id or usado_por_nombre:
            usados_count += 1
        else:
            candidatos_deshabilitar.append(
                {
                    "id": p.get("id"),
                    "nombre_apellido": p.get("nombre_apellido"),
                    "rol": p.get("rol"),
                    "matricula": p.get("matricula"),
                    "especialidad": p.get("especialidad"),
                    "geclisa_pre_id": pid,
                    "tiene_firma": bool(p.get("firma_url")),
                    "posible_duplicado": posible_duplicado,
                }
            )

    if dry_run:
        return {
            "success": True,
            "total_evaluados": len(evaluados),
            "usados_count": usados_count,
            "excluidos_instrumentador_count": excluidos_instrumentador_count,
            "candidatos_deshabilitar": candidatos_deshabilitar,
        }

    evaluados_ids = {p.get("id") for p in evaluados if p.get("id")}
    if ids_a_deshabilitar is not None:
        if len(ids_a_deshabilitar) == 0:
            return {"success": True, "actualizados": 0, "ids_deshabilitados": []}
        target_ids = [pid for pid in ids_a_deshabilitar if pid in evaluados_ids]
    else:
        target_ids = [c["id"] for c in candidatos_deshabilitar if c.get("id")]

    if not target_ids:
        return {"success": True, "actualizados": 0, "ids_deshabilitados": []}

    supabase.table("prestadores").update(
        {"activo": False, "updated_at": "now()"}
    ).in_("id", target_ids).in_("rol", list(_ROLES_LIMPIABLES_PRESTADOR)).execute()

    return {
        "success": True,
        "actualizados": len(target_ids),
        "ids_deshabilitados": target_ids,
    }


def _seleccionar_mejor_prestador_candidato(candidatos: List[Dict[str, Any]], clean_nom: str) -> Optional[Dict[str, Any]]:
    """
    Evalúa una lista de candidatos devueltos por la base de datos y selecciona
    el registro legítimo y vigente, priorizando coincidencia exacta, activos y con teléfono celular,
    y penalizando aliases o registros marcados como 'NO USAR' o 'ESPECIALES -'.
    """
    if not candidatos:
        return None
    target_clean = clean_nom.strip().lower()

    def score(c: Dict[str, Any]) -> int:
        s = 0
        nom = (c.get("nombre_apellido") or "").strip()
        nom_lower = nom.lower()

        # Coincidencia exacta con el nombre buscado
        if nom_lower == target_clean:
            s += 1000

        # Priorizar prestador activo
        if c.get("activo", True):
            s += 200

        # Priorizar prestador que posea número celular registrado
        tel = (c.get("telefono") or "").strip()
        digits = re.sub(r'\D', '', tel)
        if len(digits) >= 8:
            s += 500

        # Penalizar registros deprecados u obsoletos
        if "no usar" in nom_lower or "no utilizar" in nom_lower or "baja" in nom_lower:
            s -= 2000
        if "especiales -" in nom_lower or "especiales-" in nom_lower:
            s -= 800

        # Penalizar diferencia de longitud respecto al nombre buscado
        s -= abs(len(nom) - len(clean_nom)) * 2
        return s

    return max(candidatos, key=score)


def obtener_prestador_por_cirujano(medico_id: Optional[Any] = None, medico_nombre: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """
    Resuelve el prestador en la base de datos de CRM buscando prioritariamente por
    geclisa_pre_id o por coincidencia en nombre_apellido. Si no está en BD, consulta
    el catálogo de Geclisa como fallback para obtener la matrícula oficial y especialidad.
    Prioriza registros activos, con teléfono celular y no obsoletos.
    """
    if not supabase:
        return None
    try:
        # 1. Búsqueda prioritaria por UUID (prestadores.id) o geclisa_pre_id en BD Supabase
        if medico_id:
            try:
                import uuid as _uuid_mod
                _uuid_mod.UUID(str(medico_id))
                res_uuid = supabase.table("prestadores").select("*").eq("id", str(medico_id)).limit(1).execute()
                if res_uuid.data and len(res_uuid.data) > 0:
                    return res_uuid.data[0]
            except (ValueError, TypeError, AttributeError):
                pass
            try:
                mid_int = int(medico_id)
                res = supabase.table("prestadores").select("*").eq("geclisa_pre_id", mid_int).execute()
                if res.data and len(res.data) > 0:
                    return _seleccionar_mejor_prestador_candidato(res.data, medico_nombre or "")
            except (ValueError, TypeError):
                pass

        # 2. Búsqueda por nombre_apellido en BD Supabase
        if medico_nombre:
            clean_nom = medico_nombre.replace("Dr.", "").replace("Dra.", "").replace("Dr", "").replace("Dra", "").strip()
            if clean_nom:
                # 2.a Probar coincidencia exacta
                res_exact = supabase.table("prestadores").select("*").ilike("nombre_apellido", clean_nom).execute()
                if res_exact.data and len(res_exact.data) > 0:
                    return _seleccionar_mejor_prestador_candidato(res_exact.data, clean_nom)

                # 2.b Probar coincidencia parcial (substring)
                res_nom = supabase.table("prestadores").select("*").ilike("nombre_apellido", f"%{clean_nom}%").execute()
                if res_nom.data and len(res_nom.data) > 0:
                    return _seleccionar_mejor_prestador_candidato(res_nom.data, clean_nom)
                
                # 2.c Probar coincidencia de palabras clave (ej: 'GRAS')
                partes = [p.strip().rstrip(",") for p in clean_nom.split() if len(p.strip().rstrip(",")) >= 3]
                candidatos_kw = []
                for part in partes:
                    res_part = supabase.table("prestadores").select("*").ilike("nombre_apellido", f"%{part}%").execute()
                    if res_part.data:
                        candidatos_kw.extend(res_part.data)
                if candidatos_kw:
                    uniques = {c.get("id"): c for c in candidatos_kw if c.get("id")}
                    return _seleccionar_mejor_prestador_candidato(list(uniques.values()), clean_nom)

        # 3. Fallback: Consultar catálogo de Geclisa para recuperar matrícula oficial
        if medico_nombre or medico_id:
            try:
                from app.services.geclisa_client import geclisa_client
                query_gec = medico_nombre or str(medico_id)
                partes_g = query_gec.replace("Dr.", "").replace("Dra.", "").strip().split()
                q_term = partes_g[0].rstrip(",") if partes_g else query_gec
                matches = geclisa_client.buscar_prestadores(q_term)
                if matches:
                    matched = None
                    if medico_id:
                        for m in matches:
                            if m.get("pre_id") == int(medico_id):
                                matched = m
                                break
                    if not matched and medico_nombre:
                        c_lower = medico_nombre.lower()
                        for m in matches:
                            if m.get("nombre", "").lower() in c_lower or c_lower in m.get("nombre", "").lower():
                                matched = m
                                break
                    if not matched and matches:
                        matched = matches[0]

                    if matched:
                        return {
                            "geclisa_pre_id": matched.get("pre_id"),
                            "nombre_apellido": matched.get("nombre"),
                            "matricula": matched.get("matricula"),
                            "rol": "Cirujano",
                            "especialidad": "Médico Oftalmólogo",
                            "firma_url": None
                        }
            except Exception as e_gec:
                logger.warning(f"Aviso en fallback Geclisa para prestador: {e_gec}")

    except Exception as e:
        logger.error(f"Error resolviendo prestador por cirujano ({medico_id}, {medico_nombre}): {e}")

    return None


# ====================================================================
# MODELOS DE LENTES INTRAOCULARES (LIO) Y SKUS GECLISA (GTIN)
# ====================================================================

_ALIAS_CANONICOS_LIO = (
    (r"\bSA60AT\b", "SA60AT"),
    (r"\bSN60WF\b", "SN60WF"),
    (r"\bCNA0T0\b", "CNA0T0"),
    (r"\bCNW0T[0-9A-Z]*\b", "CNW0T"),
    (r"\bTFNT(?:00|[0-9]{2})?\b", "TFNT"),
    (r"\bDFT(?:015|[0-9]{3})?\b", "DFT"),
    (r"\bMA60AC\b", "MA60AC"),
    (r"\bMA60MA\b", "MA60MA"),
)

_MODELO_CANONICO_PREFERIDO_POR_CODIGO = {
    "SA60AT": "Natural SA60AT",
}


def _extraer_codigo_canonico_lio(texto: Optional[str]) -> Optional[str]:
    """
    Extrae el código canónico de serie clínica LIO (SA60AT, SN60WF, CNA0T0, CNW0T, TFNT, DFT, MA60AC, MA60MA)
    desde el nombre de familia, producto o referencia técnica para deduplicar variantes del catálogo.
    """
    raw = str(texto or "").strip().upper()
    if not raw:
        return None
    clean = re.sub(r"[^A-Z0-9]+", " ", raw).strip()
    for patron, codigo in _ALIAS_CANONICOS_LIO:
        if re.search(patron, clean):
            return codigo
    return None


def _buscar_familia_existente_por_nombre_o_codigo(
    familias_existentes: List[Dict[str, Any]],
    marca: str,
    familia_nombre: str,
    texto_referencia: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Resuelve una familia existente priorizando coincidencia exacta y luego código canónico."""
    marca_up = str(marca or "").strip().upper()
    modelo_up = str(familia_nombre or "").strip().upper()

    for f in familias_existentes:
        if (
            str(f.get("marca") or "").strip().upper() == marca_up
            and str(f.get("modelo") or "").strip().upper() == modelo_up
        ):
            return f

    codigo = _extraer_codigo_canonico_lio(familia_nombre) or _extraer_codigo_canonico_lio(texto_referencia)
    if not codigo:
        return None

    preferido_up = str(_MODELO_CANONICO_PREFERIDO_POR_CODIGO.get(codigo) or "").strip().upper()
    candidatos = [
        f for f in familias_existentes
        if (not marca_up or str(f.get("marca") or "").strip().upper() == marca_up)
        and _extraer_codigo_canonico_lio(f.get("modelo")) == codigo
    ]
    if not candidatos:
        return None

    def _rank(f: Dict[str, Any]):
        mod_up = str(f.get("modelo") or "").strip().upper()
        return (
            1 if (preferido_up and mod_up == preferido_up) else 0,
            1 if f.get("activo", True) else 0,
            int(f.get("items_count") or 0),
        )

    candidatos.sort(key=_rank, reverse=True)
    return candidatos[0]


def normalizar_familias_modelos_lio() -> Dict[str, Any]:
    """
    Consolida familias clínicas duplicadas en `modelos_lio` que comparten código canónico
    (ej. 'Alcon SA60AT' -> 'Natural SA60AT'), re-vincula `modelos_lio_items` y `catalogo_maestro_gtin`
    huérfanos o con familia duplicada, y repara `admite_toricos = True` cuando existan ítems tóricos.
    """
    resumen = {
        "familias_consolidadas": 0,
        "items_migrados": 0,
        "items_duplicados_eliminados": 0,
        "catalogo_maestro_vinculados": 0,
        "familias_toricos_reparadas": 0,
    }
    if not supabase:
        return resumen
    try:
        familias = get_modelos_lio(solo_activos=False)
        if not familias:
            return resumen

        por_grupo: Dict[tuple, List[Dict[str, Any]]] = {}
        for fam in familias:
            cod = _extraer_codigo_canonico_lio(fam.get("modelo"))
            if not cod:
                continue
            marca_up = str(fam.get("marca") or "").strip().upper()
            por_grupo.setdefault((marca_up, cod), []).append(fam)

        sobrevivientes_por_codigo: Dict[str, Dict[str, Any]] = {}
        reemplazos_id: Dict[str, Dict[str, Any]] = {}

        for (marca_up, cod), grupo in por_grupo.items():
            preferido_up = str(_MODELO_CANONICO_PREFERIDO_POR_CODIGO.get(cod) or "").strip().upper()
            grupo.sort(
                key=lambda f: (
                    1 if (preferido_up and str(f.get("modelo") or "").strip().upper() == preferido_up) else 0,
                    1 if f.get("activo", True) else 0,
                    int(f.get("items_count") or 0),
                ),
                reverse=True,
            )
            survivor = grupo[0]
            sobrevivientes_por_codigo[cod] = survivor
            if len(grupo) > 1:
                for dup in grupo[1:]:
                    reemplazos_id[dup["id"]] = survivor

        # 1. Migrar modelos_lio_items de duplicados al sobreviviente respetando constraint único
        for dup_id, survivor in reemplazos_id.items():
            surv_id = survivor["id"]
            surv_items = (
                supabase.table("modelos_lio_items")
                .select("id, dioptria, torico_valor")
                .eq("modelo_lio_id", surv_id)
                .execute()
                .data
                or []
            )
            surv_keys = {(row.get("dioptria"), row.get("torico_valor")) for row in surv_items}
            dup_items = (
                supabase.table("modelos_lio_items")
                .select("id, dioptria, torico_valor")
                .eq("modelo_lio_id", dup_id)
                .execute()
                .data
                or []
            )
            for it in dup_items:
                k = (it.get("dioptria"), it.get("torico_valor"))
                if k in surv_keys:
                    supabase.table("modelos_lio_items").delete().eq("id", it["id"]).execute()
                    resumen["items_duplicados_eliminados"] += 1
                else:
                    supabase.table("modelos_lio_items").update({
                        "modelo_lio_id": surv_id,
                        "updated_at": "now()",
                    }).eq("id", it["id"]).execute()
                    surv_keys.add(k)
                    resumen["items_migrados"] += 1

            supabase.table("modelos_lio").update({"activo": False, "updated_at": "now()"}).eq("id", dup_id).execute()
            resumen["familias_consolidadas"] += 1

        # 2. Vincular / re-apuntar catalogo_maestro_gtin huérfanos o con alias/duplicados (paginado en lotes de 1000)
        cat_rows = []
        offset = 0
        while True:
            batch = (
                supabase.table("catalogo_maestro_gtin")
                .select("id, modelo_lio_id, familia_nombre, nombre_producto, internacional, marca, es_torico")
                .range(offset, offset + 999)
                .execute()
                .data
                or []
            )
            cat_rows.extend(batch)
            if len(batch) < 1000:
                break
            offset += 1000
        toricos_detectados_por_fam: set = set()
        for row in cat_rows:
            mid = row.get("modelo_lio_id")
            if mid and mid in reemplazos_id:
                surv = reemplazos_id[mid]
                supabase.table("catalogo_maestro_gtin").update({
                    "modelo_lio_id": surv["id"],
                    "familia_nombre": surv["modelo"],
                    "updated_at": "now()",
                }).eq("id", row["id"]).execute()
                resumen["catalogo_maestro_vinculados"] += 1
                mid = surv["id"]
            elif not mid or str(row.get("familia_nombre") or "").strip().lower() == "alcon sa60at":
                cod = (
                    _extraer_codigo_canonico_lio(row.get("familia_nombre"))
                    or _extraer_codigo_canonico_lio(row.get("nombre_producto"))
                    or _extraer_codigo_canonico_lio(row.get("internacional"))
                )
                surv = sobrevivientes_por_codigo.get(cod) if cod else None
                if surv and (mid != surv["id"] or row.get("familia_nombre") != surv["modelo"]):
                    supabase.table("catalogo_maestro_gtin").update({
                        "modelo_lio_id": surv["id"],
                        "familia_nombre": surv["modelo"],
                        "updated_at": "now()",
                    }).eq("id", row["id"]).execute()
                    resumen["catalogo_maestro_vinculados"] += 1
                    mid = surv["id"]
            if mid and row.get("es_torico"):
                toricos_detectados_por_fam.add(mid)

        # 3. Reparar admite_toricos = True para familias que ya tienen ítems tóricos registrados
        items_toricos = (
            supabase.table("modelos_lio_items")
            .select("modelo_lio_id")
            .eq("es_torico", True)
            .execute()
            .data
            or []
        )
        for it in items_toricos:
            if it.get("modelo_lio_id"):
                toricos_detectados_por_fam.add(it["modelo_lio_id"])

        for fam in familias:
            if fam["id"] in toricos_detectados_por_fam and not fam.get("admite_toricos"):
                supabase.table("modelos_lio").update({
                    "admite_toricos": True,
                    "updated_at": "now()",
                }).eq("id", fam["id"]).execute()
                resumen["familias_toricos_reparadas"] += 1

        return resumen
    except Exception as e:
        logger.error(f"Error al normalizar familias modelos_lio: {e}")
        return resumen


def _cargar_elementos_geclisa_por_modelo(modelo_ids: Optional[List[str]] = None) -> Dict[str, List[Dict[str, Any]]]:
    if not supabase:
        return {}
    try:
        q = supabase.table("modelos_lio_elementos_geclisa").select("*").eq("activo", True)
        if modelo_ids:
            q = q.in_("modelo_lio_id", modelo_ids)
        resp = q.order("ambito").execute()
        res: Dict[str, List[Dict[str, Any]]] = {}
        for row in (resp.data or []):
            mid = str(row.get("modelo_lio_id") or "")
            if mid:
                res.setdefault(mid, []).append(row)
        return res
    except Exception as e:
        logger.debug(f"modelos_lio_elementos_geclisa no disponible aún: {e}")
        return {}


def get_modelos_lio(solo_activos: bool = False) -> List[Dict[str, Any]]:
    if not supabase:
        return []
    try:
        q = supabase.table("modelos_lio").select("*, modelos_lio_items(count)")
        if solo_activos:
            q = q.eq("activo", True)
        resp = q.order("marca").order("modelo").execute()
        modelos = resp.data or []
        elem_map = _cargar_elementos_geclisa_por_modelo([str(m["id"]) for m in modelos if m.get("id")])
        for m in modelos:
            # Parse count of items
            items_info = m.get("modelos_lio_items")
            if isinstance(items_info, list) and len(items_info) > 0 and "count" in items_info[0]:
                m["items_count"] = items_info[0]["count"]
            else:
                m["items_count"] = 0
            if "modelos_lio_items" in m:
                del m["modelos_lio_items"]
            m["elementos_geclisa"] = elem_map.get(str(m.get("id") or ""), [])
        return modelos
    except Exception as e:
        logger.error(f"Error al listar modelos de LIO con conteo: {e}")
        try:
            q2 = supabase.table("modelos_lio").select("*")
            if solo_activos:
                q2 = q2.eq("activo", True)
            resp2 = q2.order("marca").order("modelo").execute()
            return resp2.data or []
        except Exception as e2:
            logger.error(f"Error en fallback listar modelos de LIO: {e2}")
            return []

def get_modelo_lio_por_id(modelo_id: str) -> Optional[Dict[str, Any]]:
    if not supabase or not modelo_id:
        return None
    try:
        resp = supabase.table("modelos_lio").select("*").eq("id", modelo_id).execute()
        if not resp.data:
            return None
        row = resp.data[0]
        row["elementos_geclisa"] = _cargar_elementos_geclisa_por_modelo([str(modelo_id)]).get(str(modelo_id), [])
        return row
    except Exception as e:
        logger.error(f"Error al obtener modelo de LIO {modelo_id}: {e}")
        return None

COLUMNAS_VALIDAS_MODELO_LIO = {
    "marca", "modelo", "tipo_optica", "descripcion", "constante_a",
    "acd_estimado", "rango_dioptrias_min", "rango_dioptrias_max",
    "paso_dioptrias", "admite_toricos", "apto_sulcus", "activo",
    "deposito_defecto_id", "naturaleza_clinica", "requiere_biometria"
}

def crear_modelo_lio(datos: Dict[str, Any]) -> Dict[str, Any]:
    if not supabase:
        return {}
    try:
        payload = {k: v for k, v in datos.items() if k in COLUMNAS_VALIDAS_MODELO_LIO}
        payload["created_at"] = "now()"
        payload["updated_at"] = "now()"
        resp = supabase.table("modelos_lio").insert(payload).execute()
        return resp.data[0] if resp.data else {}
    except Exception as e:
        logger.error(f"Error al crear modelo de LIO: {e}")
        raise e

def actualizar_modelo_lio(modelo_id: str, datos: Dict[str, Any]) -> Dict[str, Any]:
    if not supabase or not modelo_id:
        return {}
    try:
        payload = {k: v for k, v in datos.items() if k in COLUMNAS_VALIDAS_MODELO_LIO}
        if payload.get("activo") is False:
            _verificar_familia_lio_en_uso_409(modelo_id)
        payload["updated_at"] = "now()"
        
        if "constante_a" in payload and payload["constante_a"] is not None:
            payload["constante_a"] = float(payload["constante_a"])
        if "acd_estimado" in payload and payload["acd_estimado"] is not None:
            payload["acd_estimado"] = float(payload["acd_estimado"])

        resp = supabase.table("modelos_lio").update(payload).eq("id", modelo_id).execute()
        if not resp.data:
            raise ValueError(f"No se pudo actualizar la familia con ID {modelo_id}")
        return resp.data[0]
    except CrmConflictError:
        raise
    except Exception as e:
        logger.error(f"Error al actualizar modelo de LIO {modelo_id}: {e}")
        raise e

def eliminar_modelo_lio(modelo_id: str) -> bool:
    if not supabase or not modelo_id:
        return False
    try:
        _verificar_familia_lio_en_uso_409(modelo_id)
        supabase.table("modelos_lio").delete().eq("id", modelo_id).execute()
        return True
    except CrmConflictError:
        raise
    except Exception as e:
        logger.error(f"Error al eliminar modelo de LIO {modelo_id}: {e}")
        return False


def get_elementos_geclisa_modelo(modelo_id: str) -> List[Dict[str, Any]]:
    if not supabase or not modelo_id:
        return []
    try:
        resp = (
            supabase.table("modelos_lio_elementos_geclisa")
            .select("*")
            .eq("modelo_lio_id", modelo_id)
            .order("ambito")
            .execute()
        )
        return resp.data or []
    except Exception as e:
        logger.error(f"Error al listar elementos Geclisa para modelo {modelo_id}: {e}")
        return []


def upsert_elemento_geclisa_modelo(modelo_id: str, datos: Dict[str, Any]) -> Dict[str, Any]:
    if not supabase:
        raise RuntimeError("Supabase no inicializado")
    ambito = str(datos.get("ambito") or "ambos").strip().lower()
    if ambito not in ("esferico", "torico", "ambos"):
        raise ValueError(f"Ámbito inválido: '{ambito}'. Debe ser 'esferico', 'torico' o 'ambos'.")
    if not datos.get("geclisa_ele_id"):
        raise ValueError("geclisa_ele_id es obligatorio.")
    payload = {
        "modelo_lio_id": modelo_id,
        "ambito": ambito,
        "geclisa_ele_id": int(datos["geclisa_ele_id"]),
        "geclisa_ele_cod": str(datos.get("geclisa_ele_cod") or "").strip(),
        "geclisa_nombre": str(datos.get("geclisa_nombre") or "").strip(),
        "es_generico": bool(datos.get("es_generico", True)),
        "activo": bool(datos.get("activo", True)),
        "updated_at": "now()",
    }
    resp = (
        supabase.table("modelos_lio_elementos_geclisa")
        .upsert(payload, on_conflict="modelo_lio_id,ambito")
        .execute()
    )
    return resp.data[0] if resp.data else payload


def eliminar_elemento_geclisa_modelo(modelo_id: str, ambito: str) -> bool:
    if not supabase or not modelo_id:
        return False
    amb = str(ambito or "").strip().lower()
    if amb not in ("esferico", "torico", "ambos"):
        raise ValueError(f"Ámbito inválido: '{amb}'.")
    supabase.table("modelos_lio_elementos_geclisa").delete().eq("modelo_lio_id", modelo_id).eq("ambito", amb).execute()
    return True

# --- ÍTEMS / SKUS DE LIO (MAPEADOS POR GTIN / DIOPTRÍA) ---

def get_modelos_lio_items(modelo_lio_id: str) -> List[Dict[str, Any]]:
    if not supabase or not modelo_lio_id:
        return []
    try:
        resp = supabase.table("modelos_lio_items").select("*").eq("modelo_lio_id", modelo_lio_id).order("dioptria").order("torico_valor").execute()
        return resp.data or []
    except Exception as e:
        logger.error(f"Error al listar items de modelo LIO {modelo_lio_id}: {e}")
        return []

def crear_modelo_lio_item(datos: Dict[str, Any]) -> Dict[str, Any]:
    if not supabase:
        return {}
    try:
        modelo_lio_id = datos.get("modelo_lio_id")
        es_torico = bool(datos.get("es_torico", False))

        # Validación Estricta de Toricidad: No permitir GTINs tóricos si la familia es puramente esférica
        if es_torico and modelo_lio_id:
            fam_check = supabase.table("modelos_lio").select("admite_toricos, modelo").eq("id", modelo_lio_id).limit(1).execute()
            if fam_check.data and not fam_check.data[0].get("admite_toricos", False):
                raise ValueError(f"La familia clínica '{fam_check.data[0].get('modelo')}' está configurada como puramente esférica y no admite lentes tóricos (T2 a T9).")

        payload = {
            "modelo_lio_id": modelo_lio_id,
            "geclisa_ele_id": int(datos.get("geclisa_ele_id")),
            "geclisa_ele_cod": str(datos.get("geclisa_ele_cod", "")).strip(),
            "geclisa_nombre": re.sub(r'[\x00-\x1f\x7f-\x9f]', '', str(datos.get("geclisa_nombre") or "")).strip(),
            "dioptria": float(datos.get("dioptria")),
            "es_torico": es_torico,
            "torico_valor": datos.get("torico_valor") if es_torico else None,
            "updated_at": "now()"
        }

        # 1. Comprobación de preexistencia para Upsert idempotente sin 409
        q_exist = supabase.table("modelos_lio_items")\
            .select("id")\
            .eq("modelo_lio_id", modelo_lio_id)\
            .eq("dioptria", payload["dioptria"])

        if es_torico and payload.get("torico_valor"):
            q_exist = q_exist.eq("torico_valor", payload["torico_valor"])
        else:
            q_exist = q_exist.is_("torico_valor", "null")

        exist_res = q_exist.limit(1).execute()
        if exist_res.data:
            item_id = exist_res.data[0]["id"]
            up_res = supabase.table("modelos_lio_items").update(payload).eq("id", item_id).execute()
            return up_res.data[0] if up_res.data else {}

        # 2. Inserción nueva con captura defensiva de carrera
        try:
            payload["created_at"] = "now()"
            resp = supabase.table("modelos_lio_items").insert(payload).execute()
            return resp.data[0] if resp.data else {}
        except Exception as e_ins:
            err_str = str(e_ins).lower()
            if "23505" in err_str or "duplicate key" in err_str or "uq_modelo_dioptria_torico" in err_str:
                # Si ocurrió inserción concurrente, recuperar y actualizar
                rec_res = q_exist.limit(1).execute()
                if rec_res.data:
                    item_id = rec_res.data[0]["id"]
                    payload.pop("created_at", None)
                    up_res = supabase.table("modelos_lio_items").update(payload).eq("id", item_id).execute()
                    return up_res.data[0] if up_res.data else {}
            raise e_ins
    except Exception as e:
        logger.error(f"Error al crear/actualizar item de modelo LIO: {e}")
        raise e

def eliminar_modelo_lio_item(item_id: str) -> bool:
    if not supabase or not item_id:
        return False
    try:
        supabase.table("modelos_lio_items").delete().eq("id", item_id).execute()
        return True
    except Exception as e:
        logger.error(f"Error al eliminar item LIO {item_id}: {e}")
        return False

def get_all_modelos_lio_items(modelo_lio_id: Optional[str] = None, busqueda: Optional[str] = None) -> List[Dict[str, Any]]:
    """
    Lista todos los ítems/GTINs mapeados en el CRM, incluyendo la información de su familia.
    """
    if not supabase:
        return []
    try:
        q = supabase.table("modelos_lio_items").select("*, modelos_lio(id, marca, modelo, tipo_optica, constante_a)")
        if modelo_lio_id:
            q = q.eq("modelo_lio_id", modelo_lio_id)
        if busqueda and busqueda.strip():
            b = busqueda.strip()
            q = q.or_(f"geclisa_ele_cod.ilike.%{b}%,geclisa_nombre.ilike.%{b}%")
        resp = q.order("created_at", desc=True).execute()
        return resp.data or []
    except Exception as e:
        logger.error(f"Error al listar todos los items LIO: {e}")
        return []

def validar_gtin_unico(gtin: str, exclude_item_id: Optional[str] = None) -> Dict[str, Any]:
    """
    Valida si un código GTIN ya se encuentra registrado en el CRM.
    """
    if not supabase or not gtin:
        return {"existe": False}
    try:
        clean_gtin = str(gtin).strip()
        q = supabase.table("modelos_lio_items").select("*, modelos_lio(id, marca, modelo, tipo_optica)").eq("geclisa_ele_cod", clean_gtin)
        if exclude_item_id:
            q = q.neq("id", exclude_item_id)
        resp = q.limit(1).execute()
        if resp.data and len(resp.data) > 0:
            return {"existe": True, "item": resp.data[0]}
        return {"existe": False}
    except Exception as e:
        logger.error(f"Error al validar unicidad de GTIN {gtin}: {e}")
        return {"existe": False}

def sincronizar_lentes_masivos(items_coincidentes: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Sincroniza en bloque un lote de lentes pre-analizados con su familia y graduación en el CRM.
    Crea las familias que no existan y registra los items por GTIN garantizando no duplicados.
    """
    if not supabase or not items_coincidentes:
        return {
            "total_analizados": 0,
            "nuevas_familias_creadas": 0,
            "nuevos_items_creados": 0,
            "items_preexistentes": 0,
            "items": []
        }

    try:
        # 1. Obtener todas las familias existentes para no duplicar (match exacto + código canónico)
        familias_existentes = get_modelos_lio(solo_activos=False)
        fam_map = {}
        fam_by_id = {}
        for f in familias_existentes:
            fam_by_id[f["id"]] = f
            key = f"{str(f.get('marca') or '').strip().upper()}__{str(f.get('modelo') or '').strip().upper()}"
            fam_map[key] = f["id"]

        # 2. Obtener todos los GTINs existentes para no duplicar
        gtin_resp = supabase.table("modelos_lio_items").select("geclisa_ele_cod").execute()
        gtins_existentes = set(str(row["geclisa_ele_cod"]).strip() for row in (gtin_resp.data or []))

        nuevas_familias_count = 0
        nuevos_items_count = 0
        preexistentes_count = 0
        resultado_items = []
        familias_con_torico_pendiente: set = set()

        for item in items_coincidentes:
            marca = str(item.get("marca", "Alcon")).strip()
            familia_nombre = str(item.get("familia_nombre", "Alcon LIO")).strip()
            codigo_canon = (
                _extraer_codigo_canonico_lio(familia_nombre)
                or _extraer_codigo_canonico_lio(item.get("geclisa_nombre"))
            )
            fam_key = f"{marca.upper()}__{familia_nombre.upper()}"

            # Asegurar que la familia exista sin crear alias duplicados (ej. Alcon SA60AT -> Natural SA60AT)
            fam_id = fam_map.get(fam_key)
            fam_match = fam_by_id.get(fam_id) if fam_id else None
            if not fam_id:
                fam_match = _buscar_familia_existente_por_nombre_o_codigo(
                    familias_existentes,
                    marca,
                    familia_nombre,
                    item.get("geclisa_nombre"),
                )
                if fam_match:
                    fam_id = fam_match["id"]
                    fam_map[fam_key] = fam_id

            if not fam_id:
                modelo_a_crear = (
                    _MODELO_CANONICO_PREFERIDO_POR_CODIGO.get(codigo_canon, familia_nombre)
                    if codigo_canon
                    else familia_nombre
                )
                nueva_fam_payload = {
                    "marca": marca,
                    "modelo": modelo_a_crear,
                    "tipo_optica": item.get("tipo_optica", "Monofocal Asférico"),
                    "constante_a": item.get("constante_a", 118.9),
                    "acd_estimado": item.get("acd_estimado", 5.0),
                    "admite_toricos": bool(item.get("admite_toricos", False) or item.get("es_torico", False)),
                    "apto_sulcus": item.get("apto_sulcus", False),
                    "activo": True,
                    "created_at": "now()",
                    "updated_at": "now()"
                }
                crear_res = supabase.table("modelos_lio").insert(nueva_fam_payload).execute()
                if crear_res.data:
                    fam_nueva = crear_res.data[0]
                    fam_id = fam_nueva["id"]
                    familias_existentes.append(fam_nueva)
                    fam_by_id[fam_id] = fam_nueva
                    fam_map[fam_key] = fam_id
                    fam_map[f"{marca.upper()}__{modelo_a_crear.upper()}"] = fam_id
                    nuevas_familias_count += 1
                else:
                    continue
            elif item.get("es_torico") and fam_match and not fam_match.get("admite_toricos"):
                familias_con_torico_pendiente.add(fam_id)

            # Verificar si el GTIN ya está registrado
            gtin_cod = str(item.get("geclisa_ele_cod", "")).strip()
            if gtin_cod in gtins_existentes:
                preexistentes_count += 1
                resultado_items.append({**item, "estado": "PREEXISTENTE", "modelo_lio_id": fam_id})
                continue

            # Crear el item en modelos_lio_items
            clean_nombre = re.sub(r'[\x00-\x1f\x7f-\x9f]', '', str(item.get("geclisa_nombre") or "")).strip()
            nuevo_item_payload = {
                "modelo_lio_id": fam_id,
                "geclisa_ele_id": int(item.get("geclisa_ele_id")),
                "geclisa_ele_cod": gtin_cod,
                "geclisa_nombre": clean_nombre,
                "dioptria": float(item.get("dioptria", 0.0)),
                "es_torico": bool(item.get("es_torico", False)),
                "torico_valor": item.get("torico_valor") if item.get("es_torico") else None,
                "created_at": "now()",
                "updated_at": "now()"
            }
            try:
                res_item = crear_modelo_lio_item(nuevo_item_payload)
                if res_item and res_item.get("id"):
                    nuevos_items_count += 1
                    gtins_existentes.add(gtin_cod)
                    resultado_items.append({**item, "estado": "SINCRONIZADO", "modelo_lio_id": fam_id, "id": res_item["id"]})
            except Exception as e_s:
                logger.warning(f"Aviso sync item {gtin_cod}: {e_s}")

        for fid in familias_con_torico_pendiente:
            try:
                supabase.table("modelos_lio").update({
                    "admite_toricos": True,
                    "updated_at": "now()"
                }).eq("id", fid).execute()
            except Exception as e_tor:
                logger.warning(f"Aviso actualización admite_toricos familia {fid}: {e_tor}")

        return {
            "total_analizados": len(items_coincidentes),
            "nuevas_familias_creadas": nuevas_familias_count,
            "nuevos_items_creados": nuevos_items_count,
            "items_preexistentes": preexistentes_count,
            "items": resultado_items
        }
    except Exception as e:
        logger.error(f"Error al sincronizar lentes masivos: {e}")
        raise e

def _buscar_elemento_geclisa_para_modelo(
    modelo_id: Optional[str],
    es_torico: bool = False,
    condicion_toricidad: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    if not supabase or not modelo_id:
        return None
    try:
        resp = (
            supabase.table("modelos_lio_elementos_geclisa")
            .select("*")
            .eq("modelo_lio_id", modelo_id)
            .eq("activo", True)
            .execute()
        )
        rows = resp.data or []
        if not rows:
            return None
        amb_preferido = "torico" if (es_torico or condicion_toricidad == "torico") else "esferico"
        for target_amb in (amb_preferido, "ambos"):
            hit = next((r for r in rows if str(r.get("ambito") or "").lower() == target_amb), None)
            if hit:
                return hit
        return rows[0] if condicion_toricidad == "ambos" else None
    except Exception as e:
        logger.debug(f"Error buscando elemento Geclisa en modelos_lio_elementos_geclisa: {e}")
        return None


def resolver_sku_lio(
    modelo_lio_id: Optional[str] = None,
    modelo_nombre: Optional[str] = None,
    dioptria: Optional[Union[str, float]] = None,
    torico_valor: Optional[str] = None,
    es_torico: bool = False,
    condicion_toricidad: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """
    Resuelve el elemento/SKU de Geclisa en dos niveles:
    - Nivel 1: SKU biométrico exacto por modelo + dioptría (+ toricidad) en modelos_lio_items / catalogo_maestro_gtin.
    - Nivel 2A: Familias sin biometría (ej. ICL / no_biometrico) contra modelos_lio_elementos_geclisa.
    - Nivel 2B: Familias biométricas sin dioptría cargada (biometria_pendiente) o sin SKU exacto.
    """
    if not supabase:
        return None
    try:
        m_id = modelo_lio_id
        clean = ""
        familias: List[Dict[str, Any]] = []
        m_res = supabase.table("modelos_lio").select("id, modelo, marca, constante_a, naturaleza_clinica, requiere_biometria").execute()
        familias = m_res.data or []

        if not m_id and modelo_nombre:
            clean = str(modelo_nombre).strip()
            clean = re.sub(r'^[^\—\-]+[\—\-]\s*', '', clean).strip()
            clean = re.sub(r'\s*\([^)]*\)', '', clean).strip()
            if not clean:
                clean = str(modelo_nombre).strip()

            clean_low = clean.lower()
            for fam in familias:
                f_low = fam["modelo"].lower()
                if f_low == clean_low or f_low in clean_low or clean_low in f_low:
                    m_id = fam["id"]
                    break

            if not m_id:
                tokens = [t for t in re.split(r'[\s\-_]+', clean_low) if len(t) >= 4]
                for fam in familias:
                    f_low = fam["modelo"].lower()
                    if any(tk in f_low for tk in tokens):
                        m_id = fam["id"]
                        break

        fam_act = next((f for f in familias if f["id"] == m_id), None) if m_id else None
        requiere_bio = True
        if fam_act is not None:
            nat = str(fam_act.get("naturaleza_clinica") or "").lower()
            if fam_act.get("requiere_biometria") is False or nat in ("faquico_icl", "no_biometrico"):
                requiere_bio = False

        es_tor = bool(es_torico or (torico_valor and str(torico_valor).strip() not in ["", "null", "None", "0"]) or condicion_toricidad == "torico")

        # Nivel 2A: Familias no biométricas (ICL, expansores, etc.) -> elemento genérico Geclisa
        if not requiere_bio and m_id:
            elem = _buscar_elemento_geclisa_para_modelo(m_id, es_torico=es_tor, condicion_toricidad=condicion_toricidad)
            if elem:
                return {
                    "id": elem.get("id"),
                    "modelo_lio_id": m_id,
                    "geclisa_ele_id": elem.get("geclisa_ele_id"),
                    "geclisa_ele_cod": elem.get("geclisa_ele_cod"),
                    "geclisa_nombre": elem.get("geclisa_nombre"),
                    "dioptria": None,
                    "es_torico": es_tor,
                    "torico_valor": torico_valor,
                    "modelos_lio": fam_act,
                    "mapeado": True,
                    "resolucion_tipo": "elemento_generico",
                }
            return {
                "modelo_lio_id": m_id,
                "modelos_lio": fam_act,
                "mapeado": False,
                "resolucion_tipo": "elemento_generico_pendiente",
            }

        # Nivel 2B-1: Familia biométrica sin dioptría cargada aún
        if dioptria is None or str(dioptria).strip() == "":
            elem = _buscar_elemento_geclisa_para_modelo(m_id, es_torico=es_tor, condicion_toricidad=condicion_toricidad) if m_id else None
            return {
                "modelo_lio_id": m_id,
                "geclisa_ele_id": elem.get("geclisa_ele_id") if elem else None,
                "geclisa_ele_cod": elem.get("geclisa_ele_cod") if elem else None,
                "geclisa_nombre": elem.get("geclisa_nombre") if elem else None,
                "modelos_lio": fam_act,
                "mapeado": bool(elem),
                "resolucion_tipo": "biometria_pendiente",
            }

        diop_val = round(float(dioptria), 2)

        # Nivel 1A: Buscar SKU biométrico exacto en modelos_lio_items
        if m_id:
            q = supabase.table("modelos_lio_items").select("*, modelos_lio(id, marca, modelo, tipo_optica, constante_a)").eq("modelo_lio_id", m_id).eq("dioptria", diop_val)
            
            if es_torico or (torico_valor and str(torico_valor).strip() not in ["", "null", "None", "0"]):
                t_match = re.search(r'[Tt]?(\d)', str(torico_valor or ''))
                t_num = t_match.group(1) if t_match else ''
                if t_num:
                    q = q.ilike("torico_valor", f"%T{t_num}%")
                else:
                    q = q.eq("es_torico", True)
            else:
                q = q.or_("torico_valor.is.null,es_torico.eq.false")

            resp = q.limit(1).execute()
            if resp.data and len(resp.data) > 0:
                hit = dict(resp.data[0])
                hit["mapeado"] = True
                hit["resolucion_tipo"] = "sku_exacto"
                return hit

        # Nivel 1B: Fallback: Buscar en catalogo_maestro_gtin (unificado)
        q_cat = supabase.table("catalogo_maestro_gtin").select("*, modelos_lio(id, marca, modelo, tipo_optica, constante_a)").eq("dioptria", diop_val).eq("activo", True)
        
        fam_nom = fam_act["modelo"] if fam_act else clean

        if m_id and fam_nom:
            q_cat = q_cat.or_(f"modelo_lio_id.eq.{m_id},familia_nombre.ilike.%{fam_nom}%")
        elif m_id:
            q_cat = q_cat.eq("modelo_lio_id", m_id)
        elif fam_nom:
            q_cat = q_cat.ilike("familia_nombre", f"%{fam_nom}%")

        if es_torico or (torico_valor and str(torico_valor).strip() not in ["", "null", "None", "0"]):
            t_match = re.search(r'[Tt]?(\d)', str(torico_valor or ''))
            t_num = t_match.group(1) if t_match else ''
            if t_num:
                q_cat = q_cat.ilike("torico_valor", f"%T{t_num}%")
            else:
                q_cat = q_cat.eq("es_torico", True)
        else:
            q_cat = q_cat.or_("torico_valor.is.null,es_torico.eq.false")

        resp_cat = q_cat.limit(1).execute()
        if resp_cat.data and len(resp_cat.data) > 0:
            row = resp_cat.data[0]
            return {
                "id": row["id"],
                "modelo_lio_id": row.get("modelo_lio_id") or m_id,
                "geclisa_ele_id": row.get("geclisa_ele_id"),
                "geclisa_ele_cod": row.get("geclisa_ele_cod") or row.get("gtin_14"),
                "geclisa_nombre": row.get("nombre_producto"),
                "dioptria": row.get("dioptria"),
                "es_torico": row.get("es_torico", False),
                "torico_valor": row.get("torico_valor"),
                "modelos_lio": row.get("modelos_lio"),
                "mapeado": True,
                "resolucion_tipo": "sku_exacto",
            }

        # Nivel 2B-2: Familia biométrica con dioptría cargada pero sin SKU exacto -> elemento genérico si existe
        if m_id:
            elem = _buscar_elemento_geclisa_para_modelo(m_id, es_torico=es_tor, condicion_toricidad=condicion_toricidad)
            if elem:
                return {
                    "id": elem.get("id"),
                    "modelo_lio_id": m_id,
                    "geclisa_ele_id": elem.get("geclisa_ele_id"),
                    "geclisa_ele_cod": elem.get("geclisa_ele_cod"),
                    "geclisa_nombre": elem.get("geclisa_nombre"),
                    "dioptria": diop_val,
                    "es_torico": es_tor,
                    "torico_valor": torico_valor,
                    "modelos_lio": fam_act,
                    "mapeado": True,
                    "resolucion_tipo": "dioptria_sin_sku_exacto",
                }

        return None
    except Exception as e:
        logger.error(f"Error al resolver SKU LIO ({modelo_lio_id}, {modelo_nombre}, {dioptria}, {torico_valor}, {es_torico}): {e}")
        return None


# ====================================================================
# EJECUCIÓN QUIRÚRGICA EN VIVO & SINCRONIZACIÓN DE ESTADOS
# ====================================================================

def get_turnos_dia_ejecucion(
    fecha: str, 
    quirofano_id: Optional[str] = None,
    solo_pizarra: bool = False,
    solo_recepcion: bool = False,
    incluir_cancelados: bool = False
) -> List[Dict[str, Any]]:
    """Obtiene los turnos programados para una fecha específica con todos sus joins y filtros de visibilidad."""
    if not supabase or not fecha:
        return []
    try:
        q = supabase.table("turnos_quirofano") \
            .select("*, pacientes(id, nombre, dni, telefono, obra_social, email, fecha_nacimiento), quirofanos(id, nombre, codigo, color, duracion_slot_minutos, mostrar_en_pizarra, mostrar_en_recepcion, tipo_sala), asesorias_quirurgicas(id, estado, ojo, codigo_caso, lio_calculado, lio_calculo_opciones, lente_lote, lente_serie, lente_vencimiento, indicaciones_pdf_url, observaciones_intraoperatorias)") \
            .eq("fecha_cirugia", fecha)
            
        if not incluir_cancelados:
            q = q.neq("estado", "cancelado")
            
        if quirofano_id and quirofano_id != "todos":
            q = q.eq("quirofano_id", quirofano_id)
            
        resp = q.order("hora_inicio").execute()
        turnos = resp.data or []

        if solo_pizarra:
            turnos = [t for t in turnos if (t.get("quirofanos") or {}).get("mostrar_en_pizarra", True)]
        if solo_recepcion:
            turnos = [t for t in turnos if (t.get("quirofanos") or {}).get("mostrar_en_recepcion", True)]

        return turnos
    except Exception as e:
        logger.error(f"Error al obtener turnos del día ({fecha}): {e}")
        raise

def cambiar_estado_turno_quirofano(
    turno_id: str,
    nuevo_estado: str,
    observaciones_intraoperatorias: Optional[str] = None
) -> Dict[str, Any]:
    """
    Cambia el estado de un turno quirúrgico ('programado', 'en_espera', 'en_operacion', 'operado', 'cancelado')
    estampando los timestamps correspondientes y sincronizando automáticamente con asesorias_quirurgicas.
    """
    if not supabase or not turno_id:
        return {"success": False, "error": "No database connection"}
        
    try:
        # 1. Obtener turno actual
        t_resp = supabase.table("turnos_quirofano").select("*").eq("id", turno_id).limit(1).execute()
        if not t_resp.data:
            return {"success": False, "error": "Turno no encontrado"}
            
        turno_actual = t_resp.data[0]
        if turno_actual.get("estado") == "operado" and nuevo_estado != "operado":
            return {
                "success": False,
                "status_code": 409,
                "error": "Un turno operado solo puede revertirse desde la acción autorizada 'Revertir Operado' (POST /api/turnos-quirofano/{turno_id}/revertir-operado)."
            }
        asesoria_id = turno_actual.get("asesoria_id")
        
        # 2. Preparar payload de actualización con timestamps
        update_payload: Dict[str, Any] = {
            "estado": nuevo_estado,
            "updated_at": "now()"
        }
        if observaciones_intraoperatorias and observaciones_intraoperatorias.strip():
            obs_prev = (turno_actual.get("observaciones_intraoperatorias") or "").strip()
            obs_nueva = observaciones_intraoperatorias.strip()
            update_payload["observaciones_intraoperatorias"] = (
                f"{obs_prev}\n{obs_nueva}" if obs_prev and obs_nueva not in obs_prev else obs_nueva
            )
        
        from datetime import datetime, timezone
        ahora_iso = datetime.now(timezone.utc).isoformat()
        
        if nuevo_estado == "programado":
            # Revertir / deshacer recepción accidental: limpia timestamps de avance clínico
            update_payload["llegada_at"] = None
            update_payload["ingreso_pre_quirofano_at"] = None
            update_payload["inicio_cirugia_at"] = None
            update_payload["fin_cirugia_at"] = None
        elif nuevo_estado == "en_espera":
            if not turno_actual.get("llegada_at"):
                update_payload["llegada_at"] = ahora_iso
            # Al retroceder a En Espera, limpia timestamps de pre-quirófano e intraoperatorios
            update_payload["ingreso_pre_quirofano_at"] = None
            update_payload["inicio_cirugia_at"] = None
            update_payload["fin_cirugia_at"] = None
        elif nuevo_estado == "pre_quirofano":
            if not turno_actual.get("llegada_at"):
                update_payload["llegada_at"] = ahora_iso
            if not turno_actual.get("ingreso_pre_quirofano_at"):
                update_payload["ingreso_pre_quirofano_at"] = ahora_iso
            # Al retroceder a Pre-Quirófano, limpia timestamps intraoperatorios
            update_payload["inicio_cirugia_at"] = None
            update_payload["fin_cirugia_at"] = None
        elif nuevo_estado == "en_operacion":
            if not turno_actual.get("llegada_at"):
                update_payload["llegada_at"] = ahora_iso
            if not turno_actual.get("ingreso_pre_quirofano_at"):
                update_payload["ingreso_pre_quirofano_at"] = ahora_iso
            if not turno_actual.get("inicio_cirugia_at"):
                update_payload["inicio_cirugia_at"] = ahora_iso
            # Si se reabre una cirugía, limpia fin_cirugia_at
            update_payload["fin_cirugia_at"] = None
        elif nuevo_estado == "operado":
            if not turno_actual.get("llegada_at"):
                update_payload["llegada_at"] = ahora_iso
            if not turno_actual.get("ingreso_pre_quirofano_at"):
                update_payload["ingreso_pre_quirofano_at"] = ahora_iso
            if not turno_actual.get("inicio_cirugia_at"):
                update_payload["inicio_cirugia_at"] = ahora_iso
            if not turno_actual.get("fin_cirugia_at"):
                update_payload["fin_cirugia_at"] = ahora_iso
            
        # 3. Actualizar turnos_quirofano
        t_upd = supabase.table("turnos_quirofano").update(update_payload).eq("id", turno_id).execute()
        turno_modificado = t_upd.data[0] if t_upd.data else {}
        
        # 4. Sincronizar bidireccionalmente con asesorias_quirurgicas
        if not asesoria_id and turno_actual.get("paciente_id"):
            try:
                res_a = supabase.table("asesorias_quirurgicas").select("id").eq("paciente_id", turno_actual["paciente_id"]).in_("estado", ["programado", "en_espera", "pre_quirofano", "en_operacion", "confirmado"]).order("created_at", desc=True).limit(1).execute()
                if res_a.data and len(res_a.data) > 0:
                    asesoria_id = res_a.data[0]["id"]
                    supabase.table("turnos_quirofano").update({"asesoria_id": asesoria_id}).eq("id", turno_id).execute()
            except Exception as e_as:
                logger.warning(f"No se pudo resolver asesoria_id para paciente {turno_actual.get('paciente_id')}: {e_as}")

        # 5. Si pasa a 'operado', generar automáticamente el Protocolo / Parte Quirúrgico Oficial en PDF
        if nuevo_estado == "operado":
            try:
                from app.services.pdf_service import generar_pdf_parte_quirurgico
                t_full = supabase.table("turnos_quirofano").select("*, pacientes(*), quirofanos(nombre, codigo)").eq("id", turno_id).limit(1).execute()
                if t_full.data:
                    t_item = t_full.data[0]
                    paciente_data = t_item.get("pacientes") or {}
                    pdf_filename = generar_pdf_parte_quirurgico(t_item, paciente_data)
                    pdf_rel_url = f"/static/{pdf_filename}"
                    supabase.table("turnos_quirofano").update({"parte_quirurgico_pdf_url": pdf_rel_url}).eq("id", turno_id).execute()
                    turno_modificado["parte_quirurgico_pdf_url"] = pdf_rel_url
                    logger.info(f"Parte quirúrgico PDF generado exitosamente para turno {turno_id}: {pdf_rel_url}")
            except Exception as e_pdf:
                logger.error(f"Error generando Parte Quirúrgico PDF al operar turno {turno_id}: {e_pdf}")

        if asesoria_id:
            evaluar_y_sincronizar_estado_caso_quirurgico(asesoria_id, turno_modificado, nuevo_estado)
            
        return {"success": True, "turno": turno_modificado, "nuevo_estado": nuevo_estado}
    except Exception as e:
        logger.error(f"Error al cambiar estado de turno {turno_id} a {nuevo_estado}: {e}")
        return {"success": False, "error": str(e)}


def revertir_turno_operado(
    turno_id: str,
    estado_destino: str,
    motivo: str,
    usuario_id: Optional[str] = None,
    usuario_nombre: Optional[str] = None,
    desvincular_geclisa: bool = False
) -> Dict[str, Any]:
    """
    Ruta canónica única para revertir un turno marcado como 'operado' hacia un estado previo
    ('programado', 'en_espera', 'pre_quirofano', 'en_operacion').
    Limpia fin_cirugia_at (y timestamps posteriores según estado_destino), limpia parte_quirurgico_pdf_url,
    desvincula opcionalmente de Geclisa, resincroniza asesorias_quirurgicas y registra auditoría.
    """
    if not supabase or not turno_id:
        return {"success": False, "status_code": 500, "error": "No database connection"}

    estados_validos = ("programado", "en_espera", "pre_quirofano", "en_operacion")
    if estado_destino not in estados_validos:
        return {
            "success": False,
            "status_code": 400,
            "error": f"Estado destino inválido '{estado_destino}'. Valores permitidos: {', '.join(estados_validos)}"
        }

    motivo_limpio = (motivo or "").strip()
    if not motivo_limpio:
        return {
            "success": False,
            "status_code": 400,
            "error": "El motivo de reversión es obligatorio."
        }

    try:
        t_resp = supabase.table("turnos_quirofano").select("*").eq("id", turno_id).limit(1).execute()
        if not t_resp.data:
            return {"success": False, "status_code": 404, "error": "Turno no encontrado"}

        turno_actual = t_resp.data[0]
        if turno_actual.get("estado") != "operado":
            return {
                "success": False,
                "status_code": 409,
                "error": f"El turno no está en estado 'operado' (estado actual: {turno_actual.get('estado')})."
            }

        asesoria_id = turno_actual.get("asesoria_id")
        update_payload: Dict[str, Any] = {
            "estado": estado_destino,
            "parte_quirurgico_pdf_url": None,
            "fin_cirugia_at": None,
            "updated_at": "now()",
        }

        if estado_destino == "programado":
            update_payload["llegada_at"] = None
            update_payload["ingreso_pre_quirofano_at"] = None
            update_payload["inicio_cirugia_at"] = None
        elif estado_destino == "en_espera":
            update_payload["ingreso_pre_quirofano_at"] = None
            update_payload["inicio_cirugia_at"] = None
        elif estado_destino == "pre_quirofano":
            update_payload["inicio_cirugia_at"] = None

        t_upd = supabase.table("turnos_quirofano").update(update_payload).eq("id", turno_id).execute()
        turno_modificado = t_upd.data[0] if t_upd.data else {**turno_actual, **update_payload}

        # Limpiar parte_quirurgico_pdf_url en asesorias_quirurgicas solo si no hay otro turno hermano operado
        if asesoria_id:
            try:
                otros_op = (
                    supabase.table("turnos_quirofano")
                    .select("id")
                    .eq("asesoria_id", asesoria_id)
                    .eq("estado", "operado")
                    .neq("id", turno_id)
                    .limit(1)
                    .execute()
                )
                if not otros_op.data:
                    supabase.table("asesorias_quirurgicas").update({
                        "parte_quirurgico_pdf_url": None,
                        "updated_at": "now()",
                    }).eq("id", asesoria_id).execute()
            except Exception as e_pdf_as:
                logger.warning(f"Aviso limpiando parte_quirurgico_pdf_url en asesoría {asesoria_id}: {e_pdf_as}")

            evaluar_y_sincronizar_estado_caso_quirurgico(asesoria_id, turno_modificado, estado_destino)

        advertencias: List[str] = []
        if desvincular_geclisa and turno_actual.get("parte_quirurgico_geclisa_archivo_id"):
            try:
                res_g = desvincular_documento_geclisa_turno(turno_id, "parte_quirurgico")
                if not res_g.get("success"):
                    advertencias.append(
                        f"El turno se revirtió en el CRM, pero no se pudo eliminar el archivo en Geclisa: {res_g.get('error') or 'Error externo'}"
                    )
                elif res_g.get("turno"):
                    turno_modificado = {**turno_modificado, **res_g["turno"]}
            except Exception as e_g:
                advertencias.append(f"El turno se revirtió en el CRM, pero falló la desvinculación en Geclisa: {e_g}")

        # Auditoría en system_logs y asesoria_evoluciones
        op_nombre = (usuario_nombre or "Operador Quirófano").strip()
        try:
            supabase.table("system_logs").insert({
                "modulo": "QUIROFANO",
                "accion": "REVERSION_TURNO_OPERADO",
                "detalles": {
                    "turno_id": turno_id,
                    "asesoria_id": asesoria_id,
                    "paciente_id": turno_actual.get("paciente_id"),
                    "estado_anterior": "operado",
                    "estado_destino": estado_destino,
                    "motivo": motivo_limpio,
                    "usuario_id": usuario_id,
                    "usuario_nombre": op_nombre,
                    "desvincular_geclisa": desvincular_geclisa,
                },
            }).execute()
        except Exception as e_log:
            logger.warning(f"No se pudo registrar auditoría en system_logs para reversión {turno_id}: {e_log}")

        if asesoria_id:
            try:
                supabase.table("asesoria_evoluciones").insert({
                    "asesoria_id": asesoria_id,
                    "paciente_id": turno_actual.get("paciente_id"),
                    "usuario_nombre": op_nombre,
                    "tipo_contacto": "SISTEMA_QUIROFANO",
                    "contenido": f"Reversión de cirugía marcada como operada hacia '{estado_destino}'. Motivo: {motivo_limpio}",
                }).execute()
            except Exception as e_ev:
                logger.warning(f"No se pudo registrar evolución de reversión en asesoría {asesoria_id}: {e_ev}")

        # Enriquecer retorno con joins para preservar pacientes y quirofanos en la Pizarra
        try:
            res_full = (
                supabase.table("turnos_quirofano")
                .select("*, pacientes(id, nombre, dni, telefono, obra_social, email, fecha_nacimiento), quirofanos(id, nombre, codigo, color, duracion_slot_minutos, mostrar_en_pizarra, mostrar_en_recepcion, tipo_sala), asesorias_quirurgicas(id, estado, ojo, codigo_caso, lio_calculado, lio_calculo_opciones, lente_lote, lente_serie, lente_vencimiento, indicaciones_pdf_url, observaciones_intraoperatorias)")
                .eq("id", turno_id)
                .limit(1)
                .execute()
            )
            if res_full.data:
                turno_modificado = res_full.data[0]
        except Exception as e_full:
            logger.warning(f"Aviso recuperando joins tras reversión de turno {turno_id}: {e_full}")

        return {
            "success": True,
            "turno": turno_modificado,
            "nuevo_estado": estado_destino,
            "advertencias": advertencias,
        }
    except Exception as e:
        logger.error(f"Error revirtiendo turno operado {turno_id}: {e}")
        return {"success": False, "status_code": 500, "error": str(e)}

def suspender_o_reprogramar_turno_quirofano(turno_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    """
    Gestiona de manera atómica e integrada (Asesoramiento + Quirófano) la suspensión o
    reprogramación de un turno quirúrgico (incluyendo cancelaciones/reprogramaciones el mismo día).
    Modos soportados:
    - 'reprogramar_con_fecha': libera el turno actual ('cancelado') y agenda uno nuevo con la nueva fecha/sala/hora.
    - 'reprogramar_sin_fecha': libera el turno actual ('cancelado'), limpia la fecha definitiva del ojo y devuelve el caso a 'en_analisis' (salvo otro ojo activo en bilaterales).
    - 'cancelar_definitivo': libera el turno actual ('cancelado') y cierra la asesoría como 'cancelado' (salvo otro ojo operado/activo en bilaterales).
    """
    if not supabase or not turno_id:
        return {"success": False, "error": "No hay conexión a base de datos"}

    try:
        from datetime import datetime, timezone, timedelta
        ahora_iso = datetime.now(timezone.utc).isoformat()

        t_resp = supabase.table("turnos_quirofano") \
            .select("*, pacientes(*), quirofanos(id, nombre, codigo)") \
            .eq("id", turno_id).limit(1).execute()
        if not t_resp.data:
            return {"success": False, "error": "Turno quirúrgico no encontrado", "status_code": 404}

        turno_actual = t_resp.data[0]
        estado_actual = turno_actual.get("estado")
        if estado_actual == "operado":
            return {"success": False, "error": "No es posible suspender o reprogramar una cirugía ya finalizada (operado).", "status_code": 400}
        if estado_actual == "cancelado":
            return {"success": False, "error": "El turno ya se encuentra cancelado.", "status_code": 400}

        modo = (payload.get("modo") or "reprogramar_sin_fecha").strip()
        if modo not in ["reprogramar_con_fecha", "reprogramar_sin_fecha", "cancelar_definitivo"]:
            return {"success": False, "error": f"Modo inválido: {modo}", "status_code": 400}

        motivo = (payload.get("motivo") or "Decisión del paciente").strip()
        observaciones = (payload.get("observaciones") or "").strip()
        usuario_nombre = (payload.get("usuario_nombre") or "Equipo Quirúrgico / Asesoramiento").strip()

        asesoria_id = turno_actual.get("asesoria_id")
        paciente_id = turno_actual.get("paciente_id")
        ojo_turno = (turno_actual.get("ojo") or "OD").upper()
        fecha_anterior = turno_actual.get("fecha_cirugia")
        hora_anterior = str(turno_actual.get("hora_inicio") or "")[:5]

        nuevo_turno = None
        if modo == "reprogramar_con_fecha":
            nueva_fecha = (payload.get("nueva_fecha") or "").strip()
            if not nueva_fecha:
                return {"success": False, "error": "Debe indicar la nueva fecha quirúrgica.", "status_code": 400}
            nuevo_q_id = payload.get("quirofano_id") or turno_actual.get("quirofano_id")
            nueva_hora = (payload.get("hora_inicio") or hora_anterior or "08:30").strip()[:5]
            nueva_dur = int(payload.get("duracion_minutos") or turno_actual.get("duracion_minutos") or 20)
            forzar = bool(payload.get("forzar", False))

            if not forzar and nuevo_q_id:
                conflicto = verificar_solapamiento_turno_quirofano(
                    quirofano_id=nuevo_q_id,
                    fecha_cirugia=nueva_fecha,
                    hora_inicio=nueva_hora,
                    duracion_minutos=nueva_dur,
                    cirujano_id=turno_actual.get("cirujano_id"),
                    cirujano_nombre=turno_actual.get("cirujano_nombre"),
                    excluir_turno_id=turno_id
                )
                if conflicto:
                    return {
                        "success": False,
                        "error": f"Conflicto de agenda: {conflicto.get('mensaje') or 'Slot ocupado'}",
                        "conflicto": conflicto,
                        "status_code": 409
                    }

            # Heredar datos clínicos y de consentimiento para el nuevo turno reprogramado
            datos_nuevo = {
                "asesoria_id": asesoria_id,
                "paciente_id": paciente_id,
                "quirofano_id": nuevo_q_id,
                "fecha_cirugia": nueva_fecha,
                "hora_inicio": nueva_hora,
                "duracion_minutos": nueva_dur,
                "ojo": turno_actual.get("ojo") or "OD",
                "es_bilateral_escalonada": bool(turno_actual.get("es_bilateral_escalonada")),
                "cirujano_id": turno_actual.get("cirujano_id"),
                "cirujano_nombre": turno_actual.get("cirujano_nombre") or "A designar",
                "ayudante_nombre": turno_actual.get("ayudante_nombre"),
                "anestesiologo_nombre": turno_actual.get("anestesiologo_nombre"),
                "instrumentador_nombre": turno_actual.get("instrumentador_nombre"),
                "medico_derivador_nombre": turno_actual.get("medico_derivador_nombre"),
                "practica_codigo": turno_actual.get("practica_codigo"),
                "practica_nombre": turno_actual.get("practica_nombre"),
                "codigo_obra_social": turno_actual.get("codigo_obra_social"),
                "obra_social": turno_actual.get("obra_social"),
                "plan_obra_social": turno_actual.get("plan_obra_social"),
                "lleva_lente": bool(turno_actual.get("lleva_lente")),
                "lente_tipo": turno_actual.get("lente_tipo"),
                "lente_dioptria": turno_actual.get("lente_dioptria"),
                "es_torico": bool(turno_actual.get("es_torico")),
                "lente_torico_valor": turno_actual.get("lente_torico_valor"),
                "lente_torico_eje": turno_actual.get("lente_torico_eje"),
                "tipo_anestesia": turno_actual.get("tipo_anestesia") or "Local Asistida",
                "lio_calculado": bool(turno_actual.get("lio_calculado")),
                "lio_calculo_opciones": turno_actual.get("lio_calculo_opciones") or [],
                "observaciones": f"Reprogramado desde {fecha_anterior} {hora_anterior} hs ({motivo}). {observaciones}".strip(),
                "descripcion_cirugia": turno_actual.get("descripcion_cirugia") or "",
                "usuario_alta": usuario_nombre,
                "estado": "programado"
            }
            nuevo_turno = crear_turno_quirofano(datos_nuevo)

        # 1. Cancelar y liberar el turno original en turnos_quirofano
        etiqueta_modo = {
            "reprogramar_con_fecha": "Reprogramado a nueva fecha",
            "reprogramar_sin_fecha": "Suspendido / A reprogramar",
            "cancelar_definitivo": "Cancelado definitivamente"
        }[modo]
        nota_cancelacion = f"[{etiqueta_modo}] Motivo: {motivo}" + (f" | {observaciones}" if observaciones else "") + f" (por {usuario_nombre})"

        upd_cancel = {
            "estado": "cancelado",
            "llegada_at": None,
            "ingreso_pre_quirofano_at": None,
            "inicio_cirugia_at": None,
            "lio_stock_reservado": False,
            "observaciones": nota_cancelacion,
            "updated_at": ahora_iso
        }
        res_cancel = supabase.table("turnos_quirofano").update(upd_cancel).eq("id", turno_id).execute()
        turno_cancelado = res_cancel.data[0] if res_cancel.data else {**turno_actual, **upd_cancel}

        # 2. Sincronizar con asesorias_quirurgicas y registrar evolución clínica/administrativa
        nuevo_estado_asesoria = None
        if asesoria_id:
            res_as = supabase.table("asesorias_quirurgicas").select("*").eq("id", asesoria_id).limit(1).execute()
            if res_as.data:
                asesoria_db = res_as.data[0]
                chk = dict(asesoria_db.get("checklist_prequirurgico") or {})
                meta_b = dict(chk.get("_meta_bilateral") or {})
                agenda_qx = dict(chk.get("_agenda_qx") or {})

                es_bilateral_esc = ((asesoria_db.get("ojo") or "").upper() == "AO") and (
                    str(meta_b.get("modalidad") or asesoria_db.get("modalidad_bilateral") or "").lower() == "escalonada"
                )
                orden_b = meta_b.get("orden") or "OD_primero"
                segundo_ojo_code = "OD" if orden_b == "OI_primero" else "OI"
                es_segundo_ojo = es_bilateral_esc and (ojo_turno == segundo_ojo_code)

                # Consultar turnos restantes (no cancelados) de la asesoría
                res_rem = supabase.table("turnos_quirofano") \
                    .select("id, estado, ojo, fecha_cirugia") \
                    .eq("asesoria_id", asesoria_id) \
                    .neq("estado", "cancelado") \
                    .execute()
                turnos_rem = res_rem.data or []
                hay_otro_activo = any(t.get("estado") in ["programado", "en_espera", "pre_quirofano", "en_operacion"] for t in turnos_rem)
                hay_otro_operado = any(t.get("estado") == "operado" for t in turnos_rem)

                upd_as: Dict[str, Any] = {"updated_at": ahora_iso}

                if modo == "reprogramar_con_fecha":
                    if es_segundo_ojo:
                        meta_b["fecha_definitiva_2do_ojo"] = payload.get("nueva_fecha")
                        meta_b["quirofano_id_2do_ojo"] = payload.get("quirofano_id") or turno_actual.get("quirofano_id")
                        meta_b["hora_inicio_2do_ojo"] = (payload.get("hora_inicio") or hora_anterior)[:5]
                        chk["_meta_bilateral"] = meta_b
                    else:
                        upd_as["fecha_definitiva_cirugia"] = payload.get("nueva_fecha")
                        agenda_qx["quirofano_id"] = payload.get("quirofano_id") or turno_actual.get("quirofano_id")
                        agenda_qx["hora_inicio"] = (payload.get("hora_inicio") or hora_anterior)[:5]
                        chk["_agenda_qx"] = agenda_qx
                    upd_as["checklist_prequirurgico"] = chk
                    upd_as["estado"] = "programado"
                    nuevo_estado_asesoria = "programado"

                elif modo == "reprogramar_sin_fecha":
                    nueva_prob = (payload.get("nueva_fecha_probable") or "").strip() or None
                    if es_segundo_ojo:
                        meta_b["fecha_definitiva_2do_ojo"] = None
                        if nueva_prob:
                            meta_b["fecha_probable_2do_ojo"] = nueva_prob
                        chk["_meta_bilateral"] = meta_b
                    else:
                        upd_as["fecha_definitiva_cirugia"] = None
                        if nueva_prob:
                            upd_as["fecha_probable_cirugia"] = nueva_prob
                    upd_as["checklist_prequirurgico"] = chk

                    if not hay_otro_activo:
                        upd_as["estado"] = "confirmado"
                        nuevo_estado_asesoria = "confirmado"
                        manana_str = (datetime.now(timezone.utc) + timedelta(days=1)).strftime("%Y-%m-%d")
                        upd_as["proxima_accion_fecha"] = manana_str
                        upd_as["proxima_accion_texto"] = f"Reprogramar cirugía ({motivo})"
                    else:
                        nuevo_estado_asesoria = asesoria_db.get("estado") or "programado"

                elif modo == "cancelar_definitivo":
                    if es_segundo_ojo:
                        meta_b["fecha_definitiva_2do_ojo"] = None
                        chk["_meta_bilateral"] = meta_b
                    else:
                        upd_as["fecha_definitiva_cirugia"] = None
                    upd_as["checklist_prequirurgico"] = chk

                    if not hay_otro_activo and not hay_otro_operado:
                        upd_as["estado"] = "cancelado"
                        nuevo_estado_asesoria = "cancelado"
                    elif hay_otro_operado and not hay_otro_activo:
                        upd_as["estado"] = "operado"
                        nuevo_estado_asesoria = "operado"
                    else:
                        nuevo_estado_asesoria = asesoria_db.get("estado")

                supabase.table("asesorias_quirurgicas").update(upd_as).eq("id", asesoria_id).execute()
                if modo != "cancelar_definitivo":
                    res_ev_sr = evaluar_y_sincronizar_estado_caso_quirurgico(asesoria_id)
                    if res_ev_sr.get("estado"):
                        nuevo_estado_asesoria = res_ev_sr["estado"]

                # Sincronizar presupuesto si cambió estado
                if nuevo_estado_asesoria:
                    try:
                        sincronizar_presupuesto_desde_caso_quirurgico(
                            asesoria_id=asesoria_id,
                            nuevo_estado_asesoria=nuevo_estado_asesoria,
                            origen="SUSPENDER_REPROGRAMAR_TURNO"
                        )
                    except Exception as e_sp:
                        logger.warning(f"Aviso sincronizando presupuesto en suspender/reprogramar: {e_sp}")

                # Registrar evolución clínica/administrativa en el caso
                if paciente_id:
                    detalle_nuevo = ""
                    if modo == "reprogramar_con_fecha" and nuevo_turno:
                        detalle_nuevo = f"\n• Nuevo turno asignado: {nuevo_turno.get('fecha_cirugia')} a las {str(nuevo_turno.get('hora_inicio') or '')[:5]} hs."
                    elif modo == "reprogramar_sin_fecha":
                        detalle_nuevo = "\n• Caso devuelto a 'En Análisis' para coordinar nueva fecha." + (f" Fecha probable: {payload.get('nueva_fecha_probable')}." if payload.get("nueva_fecha_probable") else "")
                    elif modo == "cancelar_definitivo":
                        detalle_nuevo = "\n• Caso marcado como Cancelado." if nuevo_estado_asesoria == "cancelado" else "\n• Turno cancelado parcialmente (preservando otro ojo activo/operado)."

                    contenido_ev = (
                        f"🗓️ {etiqueta_modo} ({ojo_turno}) — Turno del {fecha_anterior} {hora_anterior} hs.\n"
                        f"• Motivo: {motivo}"
                        + (f"\n• Observaciones: {observaciones}" if observaciones else "")
                        + detalle_nuevo
                    )
                    try:
                        supabase.table("asesoria_evoluciones").insert({
                            "asesoria_id": asesoria_id,
                            "paciente_id": paciente_id,
                            "usuario_nombre": usuario_nombre,
                            "tipo_contacto": "interno",
                            "contenido": contenido_ev,
                            "fecha_contacto": ahora_iso
                        }).execute()
                    except Exception as e_ev:
                        logger.warning(f"Aviso registrando evolución al suspender/reprogramar turno {turno_id}: {e_ev}")

        return {
            "success": True,
            "modo": modo,
            "turno_cancelado": turno_cancelado,
            "nuevo_turno": nuevo_turno,
            "nuevo_estado_asesoria": nuevo_estado_asesoria
        }
    except Exception as e:
        logger.error(f"Error en suspender_o_reprogramar_turno_quirofano {turno_id}: {e}")
        return {"success": False, "error": str(e)}

def guardar_checklist_seguridad_turno(turno_id: str, checklist_data: Dict[str, Any]) -> Dict[str, Any]:
    """
    Guarda el checklist de seguridad quirúrgica (Pausa Quirúrgica OMS) en turnos_quirofano.
    """
    if not supabase or not turno_id:
        return {"success": False, "error": "No database connection"}
    try:
        from datetime import datetime, timezone
        ahora_iso = datetime.now(timezone.utc).isoformat()
        
        # Merge de checklist
        t_resp = supabase.table("turnos_quirofano").select("checklist_seguridad_quirurgica").eq("id", turno_id).limit(1).execute()
        prev_check = t_resp.data[0].get("checklist_seguridad_quirurgica") or {} if t_resp.data else {}
        
        updated_check = {**prev_check, **checklist_data, "updated_at": ahora_iso}
        res = supabase.table("turnos_quirofano").update({
            "checklist_seguridad_quirurgica": updated_check,
            "updated_at": ahora_iso
        }).eq("id", turno_id).execute()
        
        return {"success": True, "checklist": updated_check}
    except Exception as e:
        logger.error(f"Error al guardar checklist de seguridad para turno {turno_id}: {e}")
        return {"success": False, "error": str(e)}

# ====================================================================
# SUBIDA DE DOCUMENTOS QUIRÚRGICOS A GECLISA (/api/Archivo)
# ====================================================================

def _resolver_ficha_geclisa_paciente(paciente: Dict[str, Any]) -> Optional[int]:
    """
    Obtiene o busca la FichaId de Geclisa para el paciente. Si no está en BD, busca por DNI.
    """
    if not paciente:
        return None
    ficha_id = paciente.get("geclisa_ficha_id")
    if ficha_id:
        return int(ficha_id)
        
    dni = paciente.get("dni")
    if dni and supabase:
        try:
            from app.services.geclisa_client import geclisa_client
            res_g = geclisa_client.buscar_paciente_por_dni(str(dni))
            if res_g.get("encontrado") and res_g.get("ficha_id"):
                f_id = int(res_g["ficha_id"])
                supabase.table("pacientes").update({"geclisa_ficha_id": f_id}).eq("id", paciente["id"]).execute()
                logger.info(f"Ficha #{f_id} de Geclisa vinculada automáticamente al paciente {paciente.get('nombre')}")
                return f_id
        except Exception as e:
            logger.warning(f"No se pudo resolver Ficha Geclisa por DNI {dni}: {e}")
    return None

_GECLISA_PRESTADORES_CACHE: Dict[str, Any] = {}


def _resolver_pre_id_geclisa(cirujano_nombre: Optional[str], cirujano_id: Optional[Any] = None) -> Optional[int]:
    """
    Resuelve el ID de Prestador (PreId) en Geclisa para asociar el archivo en la historia clínica.
    Busca por nombre en el catálogo de prestadores de Geclisa (con caché TTL 15 min) para máxima precisión.
    """
    if cirujano_nombre:
        try:
            import time
            from app.services.geclisa_client import geclisa_client
            partes = cirujano_nombre.replace("Dr.", "").replace("Dra.", "").replace("Dr", "").replace("Dra", "").strip().split()
            query = partes[0].rstrip(",") if partes else cirujano_nombre
            cache_key = query.lower().strip()
            now_m = time.monotonic()
            cached = _GECLISA_PRESTADORES_CACHE.get(cache_key)
            if cached and now_m < cached["expires_at"]:
                matches = cached["data"]
            else:
                matches = geclisa_client.buscar_prestadores(query)
                if matches:
                    if len(_GECLISA_PRESTADORES_CACHE) > 256:
                        expired_keys = [k for k, v in list(_GECLISA_PRESTADORES_CACHE.items()) if now_m >= v.get("expires_at", 0)]
                        for k in expired_keys:
                            _GECLISA_PRESTADORES_CACHE.pop(k, None)
                        if len(_GECLISA_PRESTADORES_CACHE) > 256:
                            _GECLISA_PRESTADORES_CACHE.clear()
                    _GECLISA_PRESTADORES_CACHE[cache_key] = {"data": matches, "expires_at": now_m + 900}
            if matches:
                # 1. Priorizar coincidencia completa de todos los nombres/apellidos
                for m in matches:
                    m_nom = (m.get("nombre") or "").lower().replace(",", " ")
                    if all(part.lower().rstrip(",") in m_nom for part in partes):
                        return int(m["pre_id"])
                # 2. Priorizar coincidencia de primeros 2 nombres/apellidos
                for m in matches:
                    m_nom = (m.get("nombre") or "").lower().replace(",", " ")
                    if all(part.lower().rstrip(",") in m_nom for part in partes[:2]):
                        return int(m["pre_id"])
                for m in matches:
                    if query.lower() in (m.get("nombre") or "").lower():
                        return int(m["pre_id"])
                return int(matches[0]["pre_id"])
        except Exception as e:
            logger.warning(f"Aviso resolviendo pre_id para cirujano '{cirujano_nombre}': {e}")

    if cirujano_id:
        try:
            val = int(cirujano_id)
            if val < 100000:
                return val
        except (ValueError, TypeError):
            pass
            
    return None

def subir_consentimiento_turno_a_geclisa(turno_id: str, usuario_crm: Optional[str] = None) -> Dict[str, Any]:
    """
    Sube el Consentimiento Informado firmado en PDF a la Historia Clínica en Geclisa.
    """
    if not supabase or not turno_id:
        return {"success": False, "error": "Sin conexión a la base de datos."}
    try:
        from pathlib import Path
        import os
        from datetime import datetime, timezone
        from app.services.geclisa_client import geclisa_client
        from app.services.pdf_service import PDF_DIR, generar_pdf_consentimiento
        
        t_resp = supabase.table("turnos_quirofano").select("*, pacientes(*)").eq("id", turno_id).limit(1).execute()
        if not t_resp.data:
            return {"success": False, "error": f"No se encontró el turno quirúrgico {turno_id}."}
            
        turno = t_resp.data[0]
        paciente = turno.get("pacientes") or {}
        
        ficha_id = _resolver_ficha_geclisa_paciente(paciente)
        if not ficha_id:
            return {
                "success": False,
                "error": f"El paciente '{paciente.get('nombre')}' no tiene Ficha ID de Geclisa ni pudo localizarse por DNI ({paciente.get('dni') or 'sin DNI'})."
            }
            
        # 1. Localizar o regenerar el PDF del Consentimiento
        pdf_rel = turno.get("consentimiento_pdf_url") or f"/static/consentimiento_{turno_id}.pdf"
        pdf_filename = os.path.basename(pdf_rel)
        pdf_path = Path(PDF_DIR) / pdf_filename
        
        if not pdf_path.exists():
            generated_fn = generar_pdf_consentimiento(turno, paciente)
            pdf_path = Path(PDF_DIR) / generated_fn
            pdf_rel = f"/static/{generated_fn}"
            supabase.table("turnos_quirofano").update({"consentimiento_pdf_url": pdf_rel}).eq("id", turno_id).execute()
            turno["consentimiento_pdf_url"] = pdf_rel
                
        if not pdf_path.exists():
            return {"success": False, "error": "No se encontró el archivo PDF del consentimiento en el servidor."}
            
        with open(pdf_path, "rb") as f:
            file_bytes = f.read()
            
        # 2. Preparar metadatos para Geclisa
        practica_nom = (turno.get("practica_nombre") or "Cirugia").replace("/", "-").replace("\\", "-")
        ojo = turno.get("ojo") or ""
        titulo = f"Consentimiento - {practica_nom}"
        if ojo:
            titulo += f" ({ojo})"
        titulo = titulo[:45]
            
        firmado_at = turno.get("consentimiento_firmado_at") or datetime.now().isoformat()
        user_info = f" (Subido vía CRM por {usuario_crm})" if usuario_crm else ""
        obs = f"Consentimiento firmado digitalmente. Paciente: {paciente.get('nombre')} - Cirujano: {turno.get('cirujano_nombre') or 'No especificado'}{user_info}."
        
        cirujano_id_geclisa = _resolver_pre_id_geclisa(turno.get("cirujano_nombre"), turno.get("cirujano_id"))
                
        # 3. Invocar API de Geclisa con el cirujano asignado (PreId) y la hora actual
        res_g = geclisa_client.adjuntar_archivo_historia_clinica(
            ficha_id=ficha_id,
            file_bytes=file_bytes,
            filename=f"Consentimiento_{paciente.get('nombre', 'Paciente').replace(' ', '_')}_{turno_id[:8]}.pdf",
            titulo=titulo,
            observaciones=obs,
            pre_id=cirujano_id_geclisa,
            clase_id=1,
            fecha_iso=firmado_at[:19] if firmado_at else None
        )
        
        if not res_g.get("success"):
            return {"success": False, "error": res_g.get("error") or "Error al subir consentimiento a Geclisa."}
            
        archivo_id = res_g.get("archivo_id")
        ahora_iso = datetime.now(timezone.utc).isoformat()
        
        # 4. Actualizar BD Supabase
        upd_data = {
            "consentimiento_geclisa_archivo_id": archivo_id,
            "consentimiento_geclisa_sincronizado_at": ahora_iso,
            "updated_at": ahora_iso
        }
        res_u = supabase.table("turnos_quirofano").update(upd_data).eq("id", turno_id).execute()
        turno_upd = res_u.data[0] if res_u.data else {**turno, **upd_data}
        if turno.get("asesoria_id"):
            supabase.table("asesorias_quirurgicas").update(upd_data).eq("id", turno["asesoria_id"]).execute()
            
        return {
            "success": True,
            "mensaje": f"Consentimiento Informado subido exitosamente a la Historia Clínica de Geclisa (Ficha #{ficha_id}).",
            "archivo_id": archivo_id,
            "sincronizado_at": ahora_iso,
            "ficha_id": ficha_id,
            "turno": turno_upd
        }
    except Exception as e:
        logger.error(f"Error subiendo consentimiento a Geclisa para turno {turno_id}: {e}")
        return {"success": False, "error": str(e)}

def subir_parte_quirurgico_turno_a_geclisa(turno_id: str, usuario_crm: Optional[str] = None) -> Dict[str, Any]:
    """
    Sube el Protocolo / Parte Quirúrgico Oficial en PDF a la Historia Clínica en Geclisa.
    """
    if not supabase or not turno_id:
        return {"success": False, "error": "Sin conexión a la base de datos."}
    try:
        from pathlib import Path
        import os
        from datetime import datetime, timezone
        from app.services.geclisa_client import geclisa_client
        from app.services.pdf_service import PDF_DIR, generar_pdf_parte_quirurgico
        
        t_resp = supabase.table("turnos_quirofano").select("*, pacientes(*), quirofanos(nombre, codigo)").eq("id", turno_id).limit(1).execute()
        if not t_resp.data:
            return {"success": False, "error": f"No se encontró el turno quirúrgico {turno_id}."}
            
        turno = t_resp.data[0]
        paciente = turno.get("pacientes") or {}
        
        ficha_id = _resolver_ficha_geclisa_paciente(paciente)
        if not ficha_id:
            return {
                "success": False,
                "error": f"El paciente '{paciente.get('nombre')}' no tiene Ficha ID de Geclisa ni pudo localizarse por DNI ({paciente.get('dni') or 'sin DNI'})."
            }
            
        # 1. Localizar o regenerar el PDF del Protocolo Quirúrgico
        pdf_rel = turno.get("parte_quirurgico_pdf_url") or f"/static/parte_quirurgico_{turno_id}.pdf"
        pdf_filename = os.path.basename(pdf_rel)
        pdf_path = Path(PDF_DIR) / pdf_filename
        
        if not pdf_path.exists():
            generated_fn = generar_pdf_parte_quirurgico(turno, paciente)
            pdf_path = Path(PDF_DIR) / generated_fn
            pdf_rel = f"/static/{generated_fn}"
            supabase.table("turnos_quirofano").update({"parte_quirurgico_pdf_url": pdf_rel}).eq("id", turno_id).execute()
            turno["parte_quirurgico_pdf_url"] = pdf_rel
                
        if not pdf_path.exists():
            return {"success": False, "error": "No se pudo generar ni localizar el PDF del protocolo quirúrgico."}
            
        with open(pdf_path, "rb") as f:
            file_bytes = f.read()
            
        # 2. Metadatos para Geclisa
        practica_nom = (turno.get("practica_nombre") or "Cirugia").replace("/", "-").replace("\\", "-")
        ojo = turno.get("ojo") or ""
        titulo = f"Protocolo Qx - {practica_nom}"
        if ojo:
            titulo += f" ({ojo})"
        titulo = titulo[:45]
            
        user_info = f" (Subido vía CRM por {usuario_crm})" if usuario_crm else ""
        lente_info = f"LIO: {turno.get('lente_tipo') or 'N/A'} ({turno.get('lente_dioptria') or 'N/A'} D) - Lote: {turno.get('lente_lote') or 'N/A'}"
        obs = f"Cirugía completada. {lente_info} - Cirujano: {turno.get('cirujano_nombre') or 'N/A'}{user_info}."
        
        fecha_cirugia = turno.get("fecha_cirugia")
        fecha_iso = f"{fecha_cirugia}T12:00:00" if fecha_cirugia else None
        
        cirujano_id_geclisa = _resolver_pre_id_geclisa(turno.get("cirujano_nombre"), turno.get("cirujano_id"))
        
        # 3. Invocar API de Geclisa con cirujano asignado (PreId) y hora actual
        res_g = geclisa_client.adjuntar_archivo_historia_clinica(
            ficha_id=ficha_id,
            file_bytes=file_bytes,
            filename=f"ProtocoloQuirurgico_{paciente.get('nombre', 'Paciente').replace(' ', '_')}_{turno_id[:8]}.pdf",
            titulo=titulo,
            observaciones=obs,
            pre_id=cirujano_id_geclisa,
            clase_id=1,
            fecha_iso=fecha_iso
        )
        
        if not res_g.get("success"):
            return {"success": False, "error": res_g.get("error") or "Error al subir protocolo quirúrgico a Geclisa."}
            
        archivo_id = res_g.get("archivo_id")
        ahora_iso = datetime.now(timezone.utc).isoformat()
        
        # 4. Actualizar BD Supabase
        upd_data = {
            "parte_quirurgico_geclisa_archivo_id": archivo_id,
            "parte_quirurgico_geclisa_sincronizado_at": ahora_iso,
            "updated_at": ahora_iso
        }
        res_u = supabase.table("turnos_quirofano").update(upd_data).eq("id", turno_id).execute()
        turno_upd = res_u.data[0] if res_u.data else {**turno, **upd_data}
        if turno.get("asesoria_id"):
            supabase.table("asesorias_quirurgicas").update(upd_data).eq("id", turno["asesoria_id"]).execute()
            
        return {
            "success": True,
            "mensaje": f"Protocolo Quirúrgico subido exitosamente a la Historia Clínica de Geclisa (Ficha #{ficha_id}).",
            "archivo_id": archivo_id,
            "sincronizado_at": ahora_iso,
            "ficha_id": ficha_id,
            "turno": turno_upd
        }
    except Exception as e:
        logger.error(f"Error subiendo protocolo quirúrgico a Geclisa para turno {turno_id}: {e}")
        return {"success": False, "error": str(e)}

def desvincular_documento_geclisa_turno(turno_id: str, tipo_doc: str) -> Dict[str, Any]:
    """
    Elimina el documento en Geclisa (si tiene ID) y limpia el estado de sincronización en CRM.
    """
    if not supabase or not turno_id:
        return {"success": False, "error": "Sin conexión a la base de datos."}
    try:
        from app.services.geclisa_client import geclisa_client
        t_resp = supabase.table("turnos_quirofano").select("id, consentimiento_geclisa_archivo_id, parte_quirurgico_geclisa_archivo_id, asesoria_id").eq("id", turno_id).limit(1).execute()
        if not t_resp.data:
            return {"success": False, "error": "Turno no encontrado."}
            
        turno = t_resp.data[0]
        col_id = "consentimiento_geclisa_archivo_id" if tipo_doc == "consentimiento" else "parte_quirurgico_geclisa_archivo_id"
        col_at = "consentimiento_geclisa_sincronizado_at" if tipo_doc == "consentimiento" else "parte_quirurgico_geclisa_sincronizado_at"
        
        archivo_id = turno.get(col_id)
        if archivo_id:
            try:
                geclisa_client.eliminar_archivo_historia_clinica(int(archivo_id))
            except Exception as e_del:
                logger.warning(f"No se pudo eliminar archivo #{archivo_id} en Geclisa: {e_del}")
                
        upd = {col_id: None, col_at: None, "updated_at": "now()"}
        res_u = supabase.table("turnos_quirofano").update(upd).eq("id", turno_id).execute()
        turno_upd = res_u.data[0] if res_u.data else {**turno, **upd}
        if turno.get("asesoria_id"):
            supabase.table("asesorias_quirurgicas").update(upd).eq("id", turno["asesoria_id"]).execute()
            
        return {
            "success": True, 
            "mensaje": f"Documento {tipo_doc} eliminado de Geclisa y desvinculado correctamente.",
            "turno": turno_upd
        }
    except Exception as e:
        logger.error(f"Error al desvincular documento {tipo_doc} de Geclisa para turno {turno_id}: {e}")
        return {"success": False, "error": str(e)}

def get_active_jid_for_paciente_o_conversacion(
    conversacion_id: Optional[str] = None,
    paciente_id: Optional[str] = None,
    telefono: Optional[str] = None
) -> Optional[str]:
    """
    Recupera el JID activo (@lid o @s.whatsapp.net) del paciente para garantizar
    el enrutamiento criptográfico correcto de mensajes salientes en WhatsApp.
    """
    if not supabase:
        return None
    try:
        if conversacion_id:
            res = supabase.table("mensajes").select("metadata_json").eq("conversacion_id", conversacion_id).order("created_at", desc=True).limit(20).execute()
            if res.data:
                for r in res.data:
                    m = r.get("metadata_json") or {}
                    if isinstance(m, dict):
                        rj = m.get("remote_jid") or m.get("whatsapp_lid") or m.get("dispatched_jid")
                        if rj and "@lid" in str(rj):
                            return str(rj)

        p_id = paciente_id
        if not p_id and telefono:
            pac = get_paciente_by_telefono(telefono)
            if pac:
                p_id = pac.get("id")

        if p_id:
            convs = supabase.table("conversaciones").select("id").eq("paciente_id", p_id).execute()
            if convs.data:
                for c in convs.data:
                    cid = c["id"]
                    res = supabase.table("mensajes").select("metadata_json").eq("conversacion_id", cid).order("created_at", desc=True).limit(20).execute()
                    if res.data:
                        for r in res.data:
                            m = r.get("metadata_json") or {}
                            if isinstance(m, dict):
                                rj = m.get("remote_jid") or m.get("whatsapp_lid") or m.get("dispatched_jid")
                                if rj and "@lid" in str(rj):
                                    return str(rj)
    except Exception as e:
        logger.warning(f"Error resolviendo active_jid para paciente/conversacion: {e}")
    return None

# ====================================================================
# CATÁLOGO MAESTRO UNIFICADO DE GTINs, LENTES E INSUMOS
# ====================================================================

def get_catalogo_maestro(
    busqueda: Optional[str] = None,
    marca: Optional[str] = None,
    categoria: Optional[str] = None,
    solo_activos: bool = True,
    estado_validacion: Optional[str] = None,
    geclisa_te_id: Optional[int] = None,
    limit: int = 50,
    offset: int = 0
) -> Dict[str, Any]:
    """
    Lista ítems del catálogo maestro unificado con filtros multivariable y conteo total.
    """
    if not supabase:
        return {"items": [], "total": 0}
    try:
        q = supabase.table("catalogo_maestro_gtin").select("*, modelos_lio(id, modelo, marca, tipo_optica, constante_a)", count="exact")

        if solo_activos:
            q = q.eq("activo", True)

        if marca and marca.upper() != "ALL":
            q = q.ilike("marca", f"%{marca}%")

        if categoria and categoria.upper() != "ALL":
            q = q.eq("categoria", categoria)

        if estado_validacion and estado_validacion.upper() != "ALL":
            q = q.eq("estado_validacion", estado_validacion.upper())

        if geclisa_te_id is not None:
            q = q.eq("geclisa_te_id", int(geclisa_te_id))

        if busqueda and busqueda.strip():
            b = busqueda.strip()
            # Búsqueda por GTIN, codigo_raw, internacional o nombre_producto
            q = q.or_(f"gtin_14.ilike.%{b}%,codigo_raw.ilike.%{b}%,internacional.ilike.%{b}%,nombre_producto.ilike.%{b}%,familia_nombre.ilike.%{b}%")

        q = q.order("marca").order("nombre_producto").range(offset, offset + limit - 1)
        res = q.execute()

        return {
            "items": res.data or [],
            "total": res.count or len(res.data or [])
        }
    except Exception as e:
        logger.error(f"Error consultando catalogo maestro: {e}")
        return {"items": [], "total": 0}

def _lio_tiene_datos_clinicos_completos(row: Dict[str, Any]) -> bool:
    """Verifica si un ítem LIO cumple el mínimo clínico para estado_validacion = 'VALIDO'."""
    if str(row.get("categoria") or "LIO").upper() != "LIO":
        return True
    if not row.get("modelo_lio_id") or row.get("dioptria") is None:
        return False
    if row.get("constante_a") is not None:
        return True
    tipo = str(row.get("tipo_optica") or "").lower()
    return any(k in tipo for k in ("icl", "fáquic", "faquic", "sulcus"))


def crear_item_catalogo_maestro(datos: Dict[str, Any]) -> Dict[str, Any]:
    """
    Crea o actualiza un SKU / Insumo en el catálogo maestro (fuente única de verdad).
    Valida GTIN-14 con dígito verificador Mod-10 GS1 y evita defaults clínicos ficticios.
    """
    if not supabase:
        return {}
    try:
        from app.services.gs1_lio_validator import validar_gtin_14_mod10

        raw_gtin = str(datos.get("gtin_14") or "").strip()
        es_gtin_ok, gtin_14, motivo_rechazo, _ = validar_gtin_14_mod10(raw_gtin)
        if not es_gtin_ok or not gtin_14:
            raise ValueError(
                f"Código GTIN-14 inválido ({motivo_rechazo or 'FORMATO_INVALIDO'}): '{raw_gtin}'. "
                "Debe contener exactamente 14 dígitos numéricos con dígito verificador Mod-10 válido."
            )

        constante_a_raw = datos.get("constante_a")
        constante_a = (
            float(constante_a_raw)
            if constante_a_raw is not None and str(constante_a_raw).strip() != ""
            else None
        )
        acd_raw = datos.get("acd_estimado")
        acd_estimado = (
            float(acd_raw)
            if acd_raw is not None and str(acd_raw).strip() != ""
            else None
        )

        payload = {
            "gtin_14": gtin_14,
            "gtin_12": str(datos.get("gtin_12", "")).strip() or gtin_14.lstrip("0"),
            "marca": str(datos.get("marca") or "").strip() or "Sin marca",
            "nombre_producto": str(datos.get("nombre_producto", "")).strip(),
            "internacional": str(datos.get("internacional", "")).strip() or None,
            "categoria": datos.get("categoria") or "LIO",
            "familia_nombre": datos.get("familia_nombre") or None,
            "modelo_lio_id": datos.get("modelo_lio_id") or None,
            "tipo_optica": datos.get("tipo_optica") or "Monofocal Asférico",
            "dioptria": float(datos.get("dioptria")) if datos.get("dioptria") is not None and str(datos.get("dioptria")).strip() != "" else None,
            "es_torico": bool(datos.get("es_torico", False)),
            "torico_valor": datos.get("torico_valor") if datos.get("es_torico") else None,
            "constante_a": constante_a,
            "acd_estimado": acd_estimado,
            "geclisa_ele_id": int(datos.get("geclisa_ele_id")) if datos.get("geclisa_ele_id") else None,
            "geclisa_ele_cod": str(datos.get("geclisa_ele_cod", "")).strip() or None,
            "geclisa_te_id": int(datos.get("geclisa_te_id")) if datos.get("geclisa_te_id") is not None else None,
            "codigo_raw": str(datos.get("codigo_raw") or raw_gtin).strip() or None,
            "motivo_rechazo": None,
            "activo": bool(datos.get("activo", True)),
            "origen": datos.get("origen") or "MANUAL",
            "observaciones": datos.get("observaciones") or None,
            "created_at": "now()",
            "updated_at": "now()"
        }

        if payload.get("categoria") == "LIO" and (
            not payload.get("modelo_lio_id")
            or str(payload.get("familia_nombre") or "").strip().lower() == "alcon sa60at"
        ):
            try:
                familias_act = get_modelos_lio(solo_activos=False)
                fam_resuelta = _buscar_familia_existente_por_nombre_o_codigo(
                    familias_act,
                    payload.get("marca") or "",
                    payload.get("familia_nombre") or "",
                    f"{payload.get('nombre_producto') or ''} {datos.get('internacional') or datos.get('ref_fabricante') or ''}",
                )
                if fam_resuelta:
                    payload["modelo_lio_id"] = fam_resuelta["id"]
                    payload["familia_nombre"] = fam_resuelta.get("modelo") or payload.get("familia_nombre")
            except Exception as e_fam:
                logger.warning(f"Aviso resolución familia canónica en catalogo maestro: {e_fam}")

        payload["estado_validacion"] = (
            "VALIDO" if _lio_tiene_datos_clinicos_completos(payload) else "PENDIENTE_DATOS_CLINICOS"
        )

        res = supabase.table("catalogo_maestro_gtin").upsert(payload, on_conflict="gtin_14").execute()
        item_creado = res.data[0] if res.data else {}

        if payload.get("categoria") == "LIO" and payload.get("modelo_lio_id") and payload.get("es_torico"):
            try:
                supabase.table("modelos_lio").update({
                    "admite_toricos": True,
                    "updated_at": "now()"
                }).eq("id", payload["modelo_lio_id"]).execute()
            except Exception as e_m:
                logger.warning(f"No se pudo actualizar admite_toricos en modelos_lio: {e_m}")

        return item_creado
    except Exception as e:
        logger.error(f"Error al crear item en catalogo maestro: {e}")
        raise e

def actualizar_item_catalogo_maestro(item_id: str, datos: Dict[str, Any]) -> Dict[str, Any]:
    """
    Actualiza los datos de un ítem en el catálogo maestro.
    Promueve automáticamente PENDIENTE_DATOS_CLINICOS -> VALIDO cuando los datos
    clínicos requeridos y el GTIN-14 válido están completos.
    """
    if not supabase or not item_id:
        return {}
    try:
        from app.services.gs1_lio_validator import validar_gtin_14_mod10

        actual_res = supabase.table("catalogo_maestro_gtin").select("*").eq("id", item_id).limit(1).execute()
        if not actual_res.data:
            raise ValueError(f"Ítem #{item_id} no encontrado en catálogo maestro.")
        actual = actual_res.data[0]

        payload = {**datos, "updated_at": "now()"}
        payload.pop("id", None)
        payload.pop("created_at", None)

        if "dioptria" in payload:
            payload["dioptria"] = (
                float(payload["dioptria"])
                if payload["dioptria"] is not None and str(payload["dioptria"]).strip() != ""
                else None
            )
        if "constante_a" in payload:
            payload["constante_a"] = (
                float(payload["constante_a"])
                if payload["constante_a"] is not None and str(payload["constante_a"]).strip() != ""
                else None
            )
        if "gtin_14" in payload and payload["gtin_14"] is not None and str(payload["gtin_14"]).strip() != "":
            ok_gtin, g14_norm, motivo, _ = validar_gtin_14_mod10(payload["gtin_14"])
            if not ok_gtin:
                raise ValueError(f"GTIN-14 inválido ({motivo}): '{payload['gtin_14']}'")
            payload["gtin_14"] = g14_norm

        merged = {**actual, **payload}
        if merged.get("estado_validacion") == "PENDIENTE_DATOS_CLINICOS" and merged.get("gtin_14"):
            if _lio_tiene_datos_clinicos_completos(merged):
                payload["estado_validacion"] = "VALIDO"
                payload["motivo_rechazo"] = None

        res = supabase.table("catalogo_maestro_gtin").update(payload).eq("id", item_id).execute()
        return res.data[0] if res.data else {}
    except Exception as e:
        logger.error(f"Error al actualizar item #{item_id} en catalogo maestro: {e}")
        raise e

def eliminar_item_catalogo_maestro(item_id: str, fisico: bool = False) -> bool:
    """
    Elimina físicamente o desactiva (baja lógica) un ítem del catálogo maestro.
    """
    if not supabase or not item_id:
        return False
    try:
        if fisico:
            supabase.table("catalogo_maestro_gtin").delete().eq("id", item_id).execute()
        else:
            supabase.table("catalogo_maestro_gtin").update({"activo": False, "updated_at": "now()"}).eq("id", item_id).execute()
        return True
    except Exception as e:
        logger.error(f"Error al eliminar item #{item_id} de catalogo maestro: {e}")
        return False


def _cargar_catalogo_indexado() -> tuple:
    """Carga catalogo_maestro_gtin paginado y devuelve (por_ele_id, por_gtin_14)."""
    por_ele_id: Dict[int, Dict[str, Any]] = {}
    por_gtin: Dict[str, Dict[str, Any]] = {}
    if not supabase:
        return por_ele_id, por_gtin
    offset = 0
    while True:
        rows = (
            supabase.table("catalogo_maestro_gtin")
            .select("id, gtin_14, codigo_raw, geclisa_ele_id, geclisa_te_id, nombre_producto, estado_validacion, modelo_lio_id, dioptria, constante_a, tipo_optica, marca, familia_nombre")
            .range(offset, offset + 999)
            .execute()
            .data
            or []
        )
        for r in rows:
            if r.get("geclisa_ele_id") is not None:
                por_ele_id[int(r["geclisa_ele_id"])] = r
            if r.get("gtin_14"):
                por_gtin[str(r["gtin_14"]).strip()] = r
        if len(rows) < 1000:
            break
        offset += 1000
    return por_ele_id, por_gtin


def previsualizar_importacion_geclisa_catalogo_maestro(
    te_id: int,
    elementos_geclisa: List[Dict[str, Any]],
    search: Optional[str] = None,
    page: int = 1,
    page_size: int = 50,
) -> Dict[str, Any]:
    """
    Clasifica los elementos de una categoría de Geclisa contra catalogo_maestro_gtin
    sin escribir en BD. Devuelve lista paginada con diff canónico.
    """
    from app.services.gs1_lio_validator import validar_gtin_14_mod10
    from app.services.alcon_catalog_service import alcon_catalog_service

    por_ele_id, por_gtin = _cargar_catalogo_indexado()
    filtro = str(search or "").strip().lower()
    clasificados: List[Dict[str, Any]] = []

    for el in elementos_geclisa:
        ele_id = el.get("eleId")
        if ele_id is None:
            continue
        ele_id_int = int(ele_id)
        ele_cod = str(el.get("eleCod") or "").strip()
        ele_nom = re.sub(r"[\x00-\x1f\x7f-\x9f]", "", str(el.get("eleNombre") or "")).strip()

        if filtro and filtro not in ele_nom.lower() and filtro not in ele_cod.lower():
            continue

        ok_gtin, g14_norm, motivo, sugerencia = validar_gtin_14_mod10(ele_cod)
        match_local = por_ele_id.get(ele_id_int) or (por_gtin.get(g14_norm) if g14_norm else None)
        match_alcon = alcon_catalog_service.buscar_por_gtin(g14_norm) if g14_norm else None

        if match_local:
            est_local = match_local.get("estado_validacion") or "VALIDO"
            cod_local = str(match_local.get("codigo_raw") or match_local.get("gtin_14") or "").strip()
            if est_local == "DESCARTADO" and cod_local == ele_cod:
                clasificacion = "DESCARTADO_IGNORADO"
            elif cod_local != ele_cod or match_local.get("geclisa_te_id") != int(te_id):
                clasificacion = "CAMBIO_EN_GECLISA"
            else:
                clasificacion = "EXISTE_SIN_CAMBIOS"
        elif not ok_gtin:
            clasificacion = "NUEVO_CODIGO_INVALIDO"
        elif match_alcon and match_alcon.get("dioptria") is not None and match_alcon.get("constante_a") is not None:
            clasificacion = "NUEVO_VALIDO"
        else:
            clasificacion = "NUEVO_PENDIENTE_DATOS"

        clasificados.append({
            "ele_id": ele_id_int,
            "ele_cod": ele_cod,
            "ele_nombre": ele_nom,
            "te_id": int(te_id),
            "clasificacion": clasificacion,
            "gtin_14_valido": g14_norm if ok_gtin else None,
            "motivo_rechazo": None if ok_gtin else motivo,
            "sugerencia_gtin": sugerencia,
            "local_id": match_local.get("id") if match_local else None,
            "estado_validacion_local": match_local.get("estado_validacion") if match_local else None,
            "marca_sugerida": (match_local.get("marca") if match_local else None) or (match_alcon.get("marca") if match_alcon else None),
            "familia_sugerida": (match_local.get("familia_nombre") if match_local else None) or (match_alcon.get("familia_nombre") if match_alcon else None),
            "dioptria_sugerida": match_local.get("dioptria") if match_local else (match_alcon.get("dioptria") if match_alcon else None),
        })

    total = len(clasificados)
    p = max(1, int(page or 1))
    ps = max(1, min(200, int(page_size or 50)))
    ini = (p - 1) * ps
    return {
        "items": clasificados[ini : ini + ps],
        "total": total,
        "page": p,
        "page_size": ps,
        "resultado_posiblemente_truncado": False,
    }


def importar_items_geclisa_catalogo_maestro(
    te_id: int,
    items: List[Dict[str, Any]],
    usuario: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Importa los ítems seleccionados por el usuario desde Geclisa hacia catalogo_maestro_gtin.
    Respeta precedencia campo por campo:
    - Geclisa actualiza solo identidad externa (geclisa_ele_id, codigo_raw, geclisa_te_id).
    - Nunca sobrescribe campos clínicos del CRM (marca, modelo_lio_id, dioptria, constante_a, etc.).
    - Un ítem DESCARTADO solo se reabre a PENDIENTE_REVISION si cambia codigo_raw.
    """
    from app.services.gs1_lio_validator import validar_gtin_14_mod10
    from app.services.alcon_catalog_service import alcon_catalog_service
    from app.services.logger_service import log_event

    resumen: Dict[str, Any] = {
        "importados": 0,
        "actualizados": 0,
        "en_revision": 0,
        "pendiente_datos": 0,
        "errores": [],
    }
    if not supabase:
        return resumen

    por_ele_id, por_gtin = _cargar_catalogo_indexado()
    familias_act = get_modelos_lio(solo_activos=False)

    for it in items:
        ele_id = it.get("ele_id")
        ele_cod = str(it.get("ele_cod") or "").strip()
        ele_nom = re.sub(r"[\x00-\x1f\x7f-\x9f]", "", str(it.get("ele_nombre") or "")).strip()
        if ele_id is None:
            resumen["errores"].append({"ele_id": None, "codigo": "ELE_ID_VACIO", "mensaje": "Falta ele_id."})
            continue
        ele_id_int = int(ele_id)

        try:
            ok_gtin, g14_norm, motivo, _ = validar_gtin_14_mod10(ele_cod)
            existente = por_ele_id.get(ele_id_int) or (por_gtin.get(g14_norm) if g14_norm else None)

            if existente:
                est_actual = existente.get("estado_validacion") or "VALIDO"
                cod_previo = str(existente.get("codigo_raw") or existente.get("gtin_14") or "").strip()
                upd: Dict[str, Any] = {
                    "geclisa_ele_id": ele_id_int,
                    "geclisa_te_id": int(te_id),
                    "codigo_raw": ele_cod or None,
                    "geclisa_ele_cod": ele_cod or None,
                    "updated_at": "now()",
                }
                if est_actual == "DESCARTADO" and cod_previo != ele_cod:
                    upd["estado_validacion"] = "PENDIENTE_REVISION"
                    upd["motivo_rechazo"] = None if ok_gtin else motivo
                    resumen["en_revision"] += 1
                elif not ok_gtin and cod_previo != ele_cod and not existente.get("gtin_14"):
                    upd["estado_validacion"] = "PENDIENTE_REVISION"
                    upd["motivo_rechazo"] = motivo
                    resumen["en_revision"] += 1
                supabase.table("catalogo_maestro_gtin").update(upd).eq("id", existente["id"]).execute()
                resumen["actualizados"] += 1
                continue

            if not ok_gtin:
                payload = {
                    "gtin_14": None,
                    "gtin_12": None,
                    "codigo_raw": ele_cod or None,
                    "motivo_rechazo": motivo,
                    "estado_validacion": "PENDIENTE_REVISION",
                    "marca": str(it.get("marca") or "").strip() or "Sin marca",
                    "nombre_producto": ele_nom or f"Elemento Geclisa #{ele_id_int}",
                    "categoria": "LIO",
                    "geclisa_ele_id": ele_id_int,
                    "geclisa_ele_cod": ele_cod or None,
                    "geclisa_te_id": int(te_id),
                    "origen": "GECLISA",
                    "activo": True,
                }
                supabase.table("catalogo_maestro_gtin").insert(payload).execute()
                resumen["en_revision"] += 1
                continue

            match_alcon = alcon_catalog_service.buscar_por_gtin(g14_norm) or {}
            marca = str(it.get("marca") or match_alcon.get("marca") or "").strip() or "Sin marca"
            familia_nombre = it.get("familia_nombre") or match_alcon.get("familia_nombre") or None
            modelo_lio_id = it.get("modelo_lio_id") or None
            if not modelo_lio_id and familia_nombre:
                fam_res = _buscar_familia_existente_por_nombre_o_codigo(
                    familias_act, marca, familia_nombre, ele_nom
                )
                if fam_res:
                    modelo_lio_id = fam_res["id"]
                    familia_nombre = fam_res.get("modelo") or familia_nombre

            dioptria_raw = it.get("dioptria") if it.get("dioptria") is not None else match_alcon.get("dioptria")
            constante_a_raw = it.get("constante_a") if it.get("constante_a") is not None else match_alcon.get("constante_a")

            payload = {
                "gtin_14": g14_norm,
                "gtin_12": g14_norm.lstrip("0"),
                "codigo_raw": ele_cod,
                "motivo_rechazo": None,
                "marca": marca,
                "nombre_producto": ele_nom or match_alcon.get("nombre_producto") or f"LIO {g14_norm}",
                "internacional": match_alcon.get("internacional") or None,
                "categoria": "LIO",
                "familia_nombre": familia_nombre,
                "modelo_lio_id": modelo_lio_id,
                "tipo_optica": it.get("tipo_optica") or match_alcon.get("tipo_optica") or None,
                "dioptria": float(dioptria_raw) if dioptria_raw is not None and str(dioptria_raw).strip() != "" else None,
                "es_torico": bool(it.get("es_torico") if it.get("es_torico") is not None else match_alcon.get("es_torico", False)),
                "torico_valor": it.get("torico_valor") or match_alcon.get("torico_valor") or None,
                "constante_a": float(constante_a_raw) if constante_a_raw is not None and str(constante_a_raw).strip() != "" else None,
                "geclisa_ele_id": ele_id_int,
                "geclisa_ele_cod": ele_cod,
                "geclisa_te_id": int(te_id),
                "origen": "GECLISA",
                "activo": True,
            }
            if _lio_tiene_datos_clinicos_completos(payload):
                payload["estado_validacion"] = "VALIDO"
                resumen["importados"] += 1
            else:
                payload["estado_validacion"] = "PENDIENTE_DATOS_CLINICOS"
                resumen["pendiente_datos"] += 1

            supabase.table("catalogo_maestro_gtin").insert(payload).execute()
        except Exception as e_it:
            logger.error(f"Error importando ele_id={ele_id_int}: {e_it}")
            resumen["errores"].append({"ele_id": ele_id_int, "codigo": "IMPORT_ERROR", "mensaje": str(e_it)})

    log_event(
        modulo="GECLISA",
        accion="IMPORTACION_CATALOGO_POR_CATEGORIA",
        nivel="INFO" if not resumen["errores"] else "WARNING",
        mensaje=f"Importación Geclisa teId={te_id}: {resumen['importados']} válidos, {resumen['pendiente_datos']} pendientes datos, {resumen['en_revision']} en revisión, {len(resumen['errores'])} errores.",
        detalles={"te_id": int(te_id), "usuario": usuario, **resumen},
    )
    return resumen


def resolver_revision_catalogo_maestro(
    item_id: str,
    accion: str,
    gtin_14: Optional[str] = None,
    nota: Optional[str] = None,
    usuario: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Resuelve un ítem de la cola PENDIENTE_REVISION / DESCARTADO.
    Acciones permitidas: CORREGIR_GTIN | DESCARTAR | REABRIR.
    """
    from app.services.gs1_lio_validator import validar_gtin_14_mod10
    from app.services.logger_service import log_event

    if not supabase or not item_id:
        raise ValueError("item_id requerido.")

    act_res = supabase.table("catalogo_maestro_gtin").select("*").eq("id", item_id).limit(1).execute()
    if not act_res.data:
        raise LookupError(f"Ítem #{item_id} no encontrado.")
    actual = act_res.data[0]
    accion_up = str(accion or "").strip().upper()
    upd: Dict[str, Any] = {"updated_at": "now()"}
    if nota:
        upd["observaciones"] = nota

    if accion_up == "CORREGIR_GTIN":
        ok_gtin, g14_norm, motivo, _ = validar_gtin_14_mod10(gtin_14)
        if not ok_gtin or not g14_norm:
            raise ValueError(f"GTIN-14 inválido ({motivo}): '{gtin_14}'")
        dup_res = (
            supabase.table("catalogo_maestro_gtin")
            .select("id")
            .eq("gtin_14", g14_norm)
            .neq("id", item_id)
            .limit(1)
            .execute()
        )
        if dup_res.data:
            raise FileExistsError(f"El GTIN-14 '{g14_norm}' ya existe en el catálogo maestro.")
        upd["gtin_14"] = g14_norm
        upd["gtin_12"] = g14_norm.lstrip("0")
        upd["motivo_rechazo"] = None
        merged = {**actual, **upd}
        upd["estado_validacion"] = "VALIDO" if _lio_tiene_datos_clinicos_completos(merged) else "PENDIENTE_DATOS_CLINICOS"
    elif accion_up == "DESCARTAR":
        upd["estado_validacion"] = "DESCARTADO"
    elif accion_up == "REABRIR":
        if actual.get("estado_validacion") != "DESCARTADO":
            raise ValueError("Solo se pueden reabrir ítems en estado DESCARTADO.")
        upd["estado_validacion"] = "PENDIENTE_REVISION"
    else:
        raise ValueError(f"Acción inválida: '{accion}'. Use CORREGIR_GTIN, DESCARTAR o REABRIR.")

    res = supabase.table("catalogo_maestro_gtin").update(upd).eq("id", item_id).execute()
    nuevo = res.data[0] if res.data else {}

    log_event(
        modulo="DATABASE",
        accion="CATALOGO_RESOLVER_REVISION",
        nivel="INFO",
        mensaje=f"Revisión resuelta ({accion_up}) en item {item_id}.",
        detalles={
            "item_id": item_id,
            "accion": accion_up,
            "usuario": usuario,
            "valor_anterior": {"gtin_14": actual.get("gtin_14"), "estado_validacion": actual.get("estado_validacion")},
            "valor_nuevo": {"gtin_14": nuevo.get("gtin_14"), "estado_validacion": nuevo.get("estado_validacion")},
            "nota": nota,
        },
    )
    return nuevo

# ====================================================================
# TRAZABILIDAD QUIRÚRGICA INEQUÍVOCA Y PULSERAS TÉRMICAS QR
# ====================================================================

def normalizar_distorsion_teclado_escaner(raw_input: str) -> str:
    """
    Normaliza y sanitiza cadenas leídas por lectores de códigos de barras / QR (modo USB HID)
    cuando el escáner emite scancodes en distribución de EE.UU. (US layout)
    pero el sistema operativo de la computadora tiene la distribución en Español (Latinoamérica / España).

    Ejemplos de distorsión resueltos:
    - Dos puntos ":" (Shift + ;) interpretados como "Ñ" o "ñ" -> MEDCRMÑQXÑ... -> MEDCRM:QX:...
    - Guiones "-" interpretados como apóstrofe "'" en UUIDs -> a0f831d4'9e29'4fcf... -> a0f831d4-9e29-4fcf...
    - Paréntesis de DataMatrix GS1: ")01=" -> "(01)", ")17=" -> "(17)", etc.
    """
    if not raw_input or not isinstance(raw_input, str):
        return ""
    import re
    s = raw_input.strip()

    # 1. Prefijo institucional MEDCRM:QX: (cuando ":" fue tipeado como "Ñ", "ñ" o "_")
    s = re.sub(r"MEDCRM[Ññ_]QX[Ññ_]", "MEDCRM:QX:", s, flags=re.IGNORECASE)
    s = re.sub(r"^QX[Ññ_]", "QX:", s, flags=re.IGNORECASE)

    # 2. Normalizar UUIDs distorsionados con comillas simples en vez de guiones
    s = re.sub(
        r"([0-9a-fA-F]{8})[']([0-9a-fA-F]{4})[']([0-9a-fA-F]{4})[']([0-9a-fA-F]{4})[']([0-9a-fA-F]{12})",
        r"\1-\2-\3-\4-\5",
        s
    )

    # 3. Normalizar paréntesis GS1 distorsionados
    s = s.replace(")01=", "(01)")
    s = s.replace(")17=", "(17)")
    s = s.replace(")10=", "(10)")
    s = s.replace(")21=", "(21)")
    s = s.replace(")00=", "(00)")
    s = s.replace(")02=", "(02)")
    s = s.replace(")30=", "(30)")

    return s

def es_uuid_valido(val: str) -> bool:
    if not val or not isinstance(val, str):
        return False
    import re
    return bool(re.match(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$", val.strip()))

def extraer_turno_id_de_qr(codigo_qr: str) -> Optional[str]:
    """
    Decodifica de forma flexible el ID de turno desde múltiples formatos de QR:
    - 'MEDCRM:QX:<uuid>' o 'MEDCRMÑQXÑ<uuid-distorsionado>'
    - 'QX-<uuid>' o 'QX:<uuid>'
    - 'https://...?t=<uuid>'
    - '<uuid>'
    - 'QX-26-XXXX' / 'QX-26-XXXX-OD'
    """
    if not codigo_qr:
        return None
    raw = normalizar_distorsion_teclado_escaner(codigo_qr)
    
    # 1. Prefijo institucional MEDCRM:QX:
    if raw.upper().startswith("MEDCRM:QX:"):
        partes = raw.split(":")
        if len(partes) >= 3 and partes[2].strip():
            return partes[2].strip()
            
    # 2. Formato simple QX: o QX-
    if raw.upper().startswith("QX:"):
        return raw[3:].strip()
    if raw.upper().startswith("QX-"):
        candidato = raw[3:].strip()
        if es_uuid_valido(candidato):
            return candidato
        return raw
        
    # 3. URL con query param ?t= o ?turno_id=
    if "http" in raw and ("?t=" in raw or "?turno_id=" in raw):
        import urllib.parse
        parsed = urllib.parse.urlparse(raw)
        qs = urllib.parse.parse_qs(parsed.query)
        if "t" in qs and qs["t"]:
            return qs["t"][0].strip()
        if "turno_id" in qs and qs["turno_id"]:
            return qs["turno_id"][0].strip()
            
    # 4. Asumir UUID directo si coincide con formato de UUID
    if es_uuid_valido(raw):
        return raw
        
    return raw

def obtener_datos_pulsera_turno(turno_id: str) -> Dict[str, Any]:
    """
    Recupera y formatea los datos clínicos normalizados para la impresión térmica
    de la pulsera identificatoria en la impresora TSC TDP-225.
    """
    if not supabase or not turno_id:
        return {"success": False, "error": "Sin conexión o ID de turno inválido."}
    try:
        identificador = extraer_turno_id_de_qr(turno_id)
        id_str = identificador.strip() if identificador else turno_id.strip()
        turno = None

        if es_uuid_valido(id_str):
            resp = supabase.table("turnos_quirofano").select(
                "*, pacientes(*), quirofanos(nombre, codigo), asesorias_quirurgicas(medico_derivador_nombre, practica_nombre, practica_codigo, codigo_caso)"
            ).eq("id", id_str).limit(1).execute()
            if resp.data and len(resp.data) > 0:
                turno = resp.data[0]

        if not turno:
            resp_cod = supabase.table("turnos_quirofano").select(
                "*, pacientes(*), quirofanos(nombre, codigo), asesorias_quirurgicas(medico_derivador_nombre, practica_nombre, practica_codigo, codigo_caso)"
            ).ilike("codigo_turno", f"%{id_str}%").limit(1).execute()
            if resp_cod.data and len(resp_cod.data) > 0:
                turno = resp_cod.data[0]

        if not turno:
            return {"success": False, "error": f"Turno {turno_id} no encontrado."}
            
        pac = turno.get("pacientes") or {}
        asesoria = turno.get("asesorias_quirurgicas") or {}
        ojo = turno.get("ojo") or "OD"

        # Garantizar persistencia de codigo_turno si estaba nulo
        if not turno.get("codigo_turno"):
            cod_caso = asesoria.get("codigo_caso") or f"QX-26-{str(turno['id'])[:4].upper()}"
            cod_derivado = f"{cod_caso}-{ojo}"
            try:
                supabase.table("turnos_quirofano").update({"codigo_turno": cod_derivado}).eq("id", turno["id"]).execute()
                turno["codigo_turno"] = cod_derivado
            except Exception:
                pass
        
        # Calcular edad si tiene fecha de nacimiento
        edad_str = ""
        fn = pac.get("fecha_nacimiento")
        if fn:
            try:
                from datetime import date
                fn_date = date.fromisoformat(str(fn)[:10])
                today = date.today()
                edad = today.year - fn_date.year - ((today.month, today.day) < (fn_date.month, fn_date.day))
                edad_str = f"{edad} años"
            except Exception:
                pass
                
        ojo_texto = "OJO DERECHO (OD)" if ojo == "OD" else "OJO IZQUIERDO (OI)" if ojo == "OI" else "AMBOS OJOS (AO)"
        
        practica_nombre = turno.get("practica_nombre") or asesoria.get("practica_nombre") or "Cirugía Oftalmológica"
        practica_codigo = turno.get("practica_codigo") or asesoria.get("practica_codigo") or ""
        
        qr_payload = f"MEDCRM:QX:{turno['id']}"
        
        return {
            "success": True,
            "turno_id": turno["id"],
            "qr_payload": qr_payload,
            "paciente": {
                "id": pac.get("id"),
                "nombre": pac.get("nombre") or turno.get("paciente_nombre") or "PACIENTE SIN NOMBRE",
                "dni": pac.get("dni") or turno.get("paciente_dni") or "S/D",
                "edad": edad_str,
                "fecha_nacimiento": pac.get("fecha_nacimiento"),
                "obra_social": pac.get("obra_social") or turno.get("obra_social") or "Particular",
                "nro_afiliado": pac.get("nro_afiliado") or "",
                "telefono": pac.get("telefono") or turno.get("paciente_telefono") or "S/D",
                "alergias": pac.get("alergias") or "Sin alergias declaradas"
            },
            "cirugia": {
                "codigo_turno": turno.get("codigo_turno"),
                "fecha": turno.get("fecha_cirugia"),
                "hora": str(turno.get("hora_inicio") or "")[:5],
                "ojo": ojo,
                "ojo_texto": ojo_texto,
                "practica_codigo": practica_codigo,
                "practica_nombre": practica_nombre,
                "cirujano_nombre": turno.get("cirujano_nombre") or "No asignado",
                "quirofano_nombre": (turno.get("quirofanos") or {}).get("nombre") or "Quirófano",
                "tipo_anestesia": turno.get("tipo_anestesia") or "Tópica + Sedación",
                "lleva_lente": turno.get("lleva_lente", False),
                "lente_tipo": turno.get("lente_tipo"),
                "lente_dioptria": turno.get("lente_dioptria"),
                "es_torico": turno.get("es_torico", False),
                "lente_torico_valor": turno.get("lente_torico_valor"),
                "lente_torico_eje": turno.get("lente_torico_eje"),
                "lente_incision_grados": turno.get("lente_incision_grados"),
                "observaciones_quirofano": turno.get("observaciones_quirofano"),
                "lente_lote": turno.get("lente_lote")
            },
            "estado": turno.get("estado"),
            "pulsera_impresa": bool(turno.get("pulsera_impresa")),
            "pulsera_impresa_at": turno.get("pulsera_impresa_at")
        }
    except Exception as e:
        logger.error(f"Error obteniendo datos de pulsera para turno {turno_id}: {e}")
        return {"success": False, "error": str(e)}

def marcar_pulsera_impresa(turno_id: str, usuario_crm: Optional[str] = None) -> Dict[str, Any]:
    """
    Registra que la pulsera térmica ha sido impresa exitosamente.
    """
    if not supabase or not turno_id:
        return {"success": False, "error": "Parámetros inválidos."}
    try:
        now_iso = datetime.now().isoformat()
        upd = {
            "pulsera_impresa": True,
            "pulsera_impresa_at": now_iso,
            "updated_at": "now()"
        }
        supabase.table("turnos_quirofano").update(upd).eq("id", turno_id).execute()
        
        # Registrar log
        try:
            supabase.table("system_logs").insert({
                "action": "IMPRESION_PULSERA_QR",
                "description": f"Pulsera térmica QR impresa para turno {turno_id} por {usuario_crm or 'Operador'}",
                "level": "INFO",
                "created_at": "now()"
            }).execute()
        except Exception:
            pass
            
        return {"success": True, "turno_id": turno_id, "pulsera_impresa_at": now_iso}
    except Exception as e:
        logger.error(f"Error marcando pulsera impresa para turno {turno_id}: {e}")
        return {"success": False, "error": str(e)}

def obtener_lote_pulseras_fecha(fecha: str, quirofano_id: Optional[str] = None) -> Dict[str, Any]:
    """
    Recupera y formatea todos los turnos confirmados/programados de una fecha
    para la impresión masiva continua de pulseras ArgusID en TSC TDP-225.
    """
    if not supabase or not fecha:
        return {"success": False, "error": "Parámetros inválidos."}
    try:
        q = supabase.table("turnos_quirofano").select(
            "*, pacientes(*), quirofanos(nombre, codigo), asesorias_quirurgicas(medico_derivador_nombre, practica_nombre, practica_codigo, codigo_caso)"
        ).eq("fecha_cirugia", fecha).neq("estado", "cancelado").order("hora_inicio", desc=False)
        
        if quirofano_id and quirofano_id != "todos":
            q = q.eq("quirofano_id", quirofano_id)
            
        resp = q.execute()
        turnos = resp.data or []
        
        from datetime import date
        today = date.today()
        
        pulseras = []
        for turno in turnos:
            pac = turno.get("pacientes") or {}
            asesoria = turno.get("asesorias_quirurgicas") or {}
            ojo = turno.get("ojo") or "OD"
            
            # Garantizar persistencia de codigo_turno si estaba nulo
            if not turno.get("codigo_turno"):
                cod_caso = asesoria.get("codigo_caso") or f"QX-26-{str(turno['id'])[:4].upper()}"
                cod_derivado = f"{cod_caso}-{ojo}"
                try:
                    supabase.table("turnos_quirofano").update({"codigo_turno": cod_derivado}).eq("id", turno["id"]).execute()
                    turno["codigo_turno"] = cod_derivado
                except Exception:
                    pass
                    
            edad_str = ""
            fn = pac.get("fecha_nacimiento")
            if fn:
                try:
                    fn_date = date.fromisoformat(str(fn)[:10])
                    edad = today.year - fn_date.year - ((today.month, today.day) < (fn_date.month, fn_date.day))
                    edad_str = f"{edad} años"
                except Exception:
                    pass
                    
            ojo_texto = "OJO DERECHO (OD)" if ojo == "OD" else "OJO IZQUIERDO (OI)" if ojo == "OI" else "AMBOS OJOS (AO)"
            practica_nombre = turno.get("practica_nombre") or asesoria.get("practica_nombre") or "Cirugía Oftalmológica"
            practica_codigo = turno.get("practica_codigo") or asesoria.get("practica_codigo") or ""
            
            pulseras.append({
                "turno_id": turno["id"],
                "qr_payload": f"MEDCRM:QX:{turno['id']}",
                "paciente": {
                    "id": pac.get("id"),
                    "nombre": pac.get("nombre") or turno.get("paciente_nombre") or "PACIENTE SIN NOMBRE",
                    "dni": pac.get("dni") or turno.get("paciente_dni") or "S/D",
                    "edad": edad_str,
                    "fecha_nacimiento": pac.get("fecha_nacimiento"),
                    "obra_social": pac.get("obra_social") or turno.get("obra_social") or "Particular",
                    "nro_afiliado": pac.get("nro_afiliado") or "",
                    "telefono": pac.get("telefono") or turno.get("paciente_telefono") or "S/D",
                    "alergias": pac.get("alergias") or "Sin alergias declaradas"
                },
                "cirugia": {
                    "codigo_turno": turno.get("codigo_turno"),
                    "fecha": turno.get("fecha_cirugia"),
                    "hora": str(turno.get("hora_inicio") or "")[:5],
                    "ojo": ojo,
                    "ojo_texto": ojo_texto,
                    "practica_codigo": practica_codigo,
                    "practica_nombre": practica_nombre,
                    "cirujano_nombre": turno.get("cirujano_nombre") or "No asignado",
                    "quirofano_nombre": (turno.get("quirofanos") or {}).get("nombre") or "Quirófano",
                    "quirofano_id": turno.get("quirofano_id"),
                    "lleva_lente": turno.get("lleva_lente", False),
                    "lente_tipo": turno.get("lente_tipo"),
                    "lente_dioptria": turno.get("lente_dioptria"),
                    "lente_lote": turno.get("lente_lote")
                },
                "estado": turno.get("estado"),
                "pulsera_impresa": bool(turno.get("pulsera_impresa")),
                "pulsera_impresa_at": turno.get("pulsera_impresa_at")
            })
            
        return {"success": True, "fecha": fecha, "pulseras": pulseras, "total": len(pulseras)}
    except Exception as e:
        logger.error(f"Error obteniendo lote de pulseras para fecha {fecha}: {e}")
        return {"success": False, "error": str(e), "pulseras": []}

def marcar_pulseras_impresas_lote(turno_ids: List[str], usuario_crm: Optional[str] = None) -> Dict[str, Any]:
    """
    Marca en lote que las pulseras térmicas han sido impresas exitosamente.
    """
    if not supabase or not turno_ids:
        return {"success": False, "error": "Lista de turnos vacía."}
    try:
        now_iso = datetime.now().isoformat()
        upd = {
            "pulsera_impresa": True,
            "pulsera_impresa_at": now_iso,
            "updated_at": "now()"
        }
        supabase.table("turnos_quirofano").update(upd).in_("id", turno_ids).execute()
        
        # Registrar log de auditoría
        try:
            supabase.table("system_logs").insert({
                "action": "IMPRESION_LOTE_PULSERAS_QR",
                "description": f"Lote de {len(turno_ids)} pulseras térmicas QR impresas por {usuario_crm or 'Operador'}",
                "level": "INFO",
                "created_at": "now()"
            }).execute()
        except Exception:
            pass
            
        return {"success": True, "total_marcadas": len(turno_ids), "pulsera_impresa_at": now_iso}
    except Exception as e:
        logger.error(f"Error marcando lote de pulseras impresas: {e}")
        return {"success": False, "error": str(e)}

def procesar_escaneo_qr_turno(
    codigo_qr: str,
    estacion: Optional[str] = None,
    usuario_crm: Optional[str] = None,
    accion_deseada: Optional[str] = None,
    solo_verificar: Optional[bool] = False
) -> Dict[str, Any]:
    """
    Procesa un escaneo de pulsera QR para la identificación inequívoca y
    el avance automático seguro de estadios quirúrgicos según la estación física.
    Soporta resolución polimórfica (UUID, código de turno, código de caso o DNI)
    y normaliza distorsiones de escáneres con distribución de teclado de EE.UU. en Windows Español.
    """
    if not supabase or not codigo_qr:
        return {"success": False, "error": "Código QR no proporcionado o base de datos no disponible."}
        
    identificador = extraer_turno_id_de_qr(codigo_qr)
    if not identificador:
        return {"success": False, "error": "No se pudo extraer el identificador desde el código QR."}
        
    try:
        turno = None
        id_str = identificador.strip()

        # 1. Búsqueda por UUID primario
        if es_uuid_valido(id_str):
            resp = supabase.table("turnos_quirofano").select(
                "*, pacientes(*), quirofanos(nombre, codigo, color), asesorias_quirurgicas(medico_derivador_nombre, practica_nombre, practica_codigo, codigo_caso)"
            ).eq("id", id_str).limit(1).execute()
            if resp.data and len(resp.data) > 0:
                turno = resp.data[0]

        # 2. Búsqueda por codigo_turno (ej. 'QX-26-0001-OD' o 'QX-26-0012-OD')
        if not turno:
            resp_cod = supabase.table("turnos_quirofano").select(
                "*, pacientes(*), quirofanos(nombre, codigo, color), asesorias_quirurgicas(medico_derivador_nombre, practica_nombre, practica_codigo, codigo_caso)"
            ).ilike("codigo_turno", f"%{id_str}%").limit(1).execute()
            if resp_cod.data and len(resp_cod.data) > 0:
                turno = resp_cod.data[0]

        # 3. Búsqueda a través de asesorias_quirurgicas.codigo_caso (ej. 'QX-26-0001' o 'QX-26-0012')
        if not turno:
            ojo_solicitado = None
            id_str_upper = id_str.upper()
            if id_str_upper.endswith("-OD") or ":OD" in id_str_upper:
                ojo_solicitado = "OD"
            elif id_str_upper.endswith("-OI") or ":OI" in id_str_upper:
                ojo_solicitado = "OI"

            from datetime import datetime
            import zoneinfo
            try:
                tz_ar = zoneinfo.ZoneInfo("America/Argentina/Buenos_Aires")
                fecha_hoy_ar = datetime.now(tz_ar).strftime("%Y-%m-%d")
            except Exception:
                fecha_hoy_ar = datetime.utcnow().strftime("%Y-%m-%d")

            cod_limpio = id_str.replace("QX-", "").replace("qx-", "").replace("-OD", "").replace("-OI", "").replace("-od", "").replace("-oi", "").strip()
            as_resp = supabase.table("asesorias_quirurgicas").select("id").ilike("codigo_caso", f"%{cod_limpio}%").limit(1).execute()
            if as_resp.data and len(as_resp.data) > 0:
                as_id = as_resp.data[0]["id"]
                resp_as = supabase.table("turnos_quirofano").select(
                    "*, pacientes(*), quirofanos(nombre, codigo, color), asesorias_quirurgicas(medico_derivador_nombre, practica_nombre, practica_codigo, codigo_caso)"
                ).eq("asesoria_id", as_id).neq("estado", "cancelado").execute()
                candidatos = resp_as.data or []
                
                # 3.a Si se indicó lateralidad en el código escaneado, filtrar por ese ojo
                if ojo_solicitado:
                    candidatos_ojo = [c for c in candidatos if (c.get("ojo") or "").upper() == ojo_solicitado]
                    if candidatos_ojo:
                        candidatos = candidatos_ojo

                # 3.b Priorizar turno de la fecha quirúrgica de hoy
                candidatos_hoy = [c for c in candidatos if c.get("fecha_cirugia") == fecha_hoy_ar]
                if candidatos_hoy:
                    activos_hoy = [c for c in candidatos_hoy if c.get("estado") != "operado"]
                    turno = activos_hoy[0] if activos_hoy else candidatos_hoy[0]
                elif candidatos:
                    # 3.c Si no hay turno hoy, ordenar por fecha más próxima ascendente (priorizando no operados)
                    activos = [c for c in candidatos if c.get("estado") != "operado"]
                    lista_a_ordenar = activos if activos else candidatos
                    lista_a_ordenar.sort(key=lambda x: x.get("fecha_cirugia") or "")
                    turno = lista_a_ordenar[0]

        # 4. Si es numérico (DNI de paciente)
        if not turno and id_str.isdigit():
            from datetime import datetime
            import zoneinfo
            try:
                tz_ar = zoneinfo.ZoneInfo("America/Argentina/Buenos_Aires")
                fecha_hoy_ar = datetime.now(tz_ar).strftime("%Y-%m-%d")
            except Exception:
                fecha_hoy_ar = datetime.utcnow().strftime("%Y-%m-%d")

            dni_raw = id_str.strip()
            dni_sin_ceros = dni_raw.lstrip("0") or dni_raw
            dni_zfill8 = dni_sin_ceros.zfill(8)
            dni_zfill9 = dni_sin_ceros.zfill(9)
            pac_resp = supabase.table("pacientes").select("id").in_("dni", [dni_raw, dni_sin_ceros, dni_zfill8, dni_zfill9]).limit(1).execute()
            if pac_resp.data and len(pac_resp.data) > 0:
                pac_id = pac_resp.data[0]["id"]
                resp_pac = supabase.table("turnos_quirofano").select(
                    "*, pacientes(*), quirofanos(nombre, codigo, color), asesorias_quirurgicas(medico_derivador_nombre, practica_nombre, practica_codigo, codigo_caso)"
                ).eq("paciente_id", pac_id).neq("estado", "cancelado").execute()
                candidatos_pac = resp_pac.data or []
                
                # 4.a Priorizar turno de la fecha quirúrgica de hoy
                candidatos_hoy = [c for c in candidatos_pac if c.get("fecha_cirugia") == fecha_hoy_ar]
                if candidatos_hoy:
                    activos_hoy = [c for c in candidatos_hoy if c.get("estado") != "operado"]
                    turno = activos_hoy[0] if activos_hoy else candidatos_hoy[0]
                elif candidatos_pac:
                    # 4.b Si no hay turno hoy, seleccionar el turno activo más próximo en el tiempo (ascendente)
                    activos = [c for c in candidatos_pac if c.get("estado") != "operado"]
                    lista_a_ordenar = activos if activos else candidatos_pac
                    lista_a_ordenar.sort(key=lambda x: x.get("fecha_cirugia") or "")
                    turno = lista_a_ordenar[0]

        if not turno:
            return {"success": False, "error": f"No se encontró ningún turno quirúrgico activo para '{identificador}'."}
            
        turno_id = turno["id"]
        estado_anterior = turno.get("estado") or "programado"
        pac = turno.get("pacientes") or {}
        asesoria = turno.get("asesorias_quirurgicas") or {}

        # Sincronizar codigo_turno si está nulo
        if not turno.get("codigo_turno"):
            cod_caso = asesoria.get("codigo_caso") or f"QX-26-{str(turno['id'])[:4].upper()}"
            ojo_t = turno.get("ojo") or "OD"
            cod_gen = f"{cod_caso}-{ojo_t}"
            try:
                supabase.table("turnos_quirofano").update({"codigo_turno": cod_gen}).eq("id", turno["id"]).execute()
                turno["codigo_turno"] = cod_gen
            except Exception:
                pass
        
        est_norm = (estacion or "general").lower()

        # Determinar nuevo estado según la estación y modo
        nuevo_estado = estado_anterior
        if solo_verificar:
            # Modo consulta: no altera el estado del turno
            nuevo_estado = estado_anterior
        elif accion_deseada and accion_deseada in ["programado", "en_espera", "pre_quirofano", "en_operacion", "operado", "cancelado"]:
            nuevo_estado = accion_deseada
        elif "recep" in est_norm:
            # Estación Recepción: Solo avanza de programado -> en_espera. Si ya llegó o está en quirófano, no lo avanza más
            if estado_anterior == "programado":
                nuevo_estado = "en_espera"
            else:
                nuevo_estado = estado_anterior
        elif "pre" in est_norm or "dilata" in est_norm:
            # Estación Pre-Quirófano / Dilatación: Solo avanza de en_espera/programado -> pre_quirofano.
            # Si ya está en pre_quirofano, se mantiene para chequeo seguro de lateralidad y gotas
            if estado_anterior in ["programado", "en_espera"]:
                nuevo_estado = "pre_quirofano"
            else:
                nuevo_estado = estado_anterior
        elif "quirofano" in est_norm or "pizarra" in est_norm or "sala" in est_norm:
            # Estación Quirófano / Pizarra en Vivo
            if estado_anterior == "programado":
                nuevo_estado = "en_espera"
            elif estado_anterior == "en_espera":
                nuevo_estado = "pre_quirofano"
            elif estado_anterior == "pre_quirofano":
                nuevo_estado = "en_operacion"
            elif estado_anterior == "en_operacion":
                nuevo_estado = "operado"
            elif estado_anterior == "operado":
                nuevo_estado = "operado"

        if not solo_verificar and estado_anterior == "operado" and nuevo_estado != "operado":
            return {
                "success": False,
                "status_code": 409,
                "error": "No se puede revertir un turno operado mediante escaneo QR. Use la acción autorizada 'Revertir Operado' en la Pizarra en Vivo."
            }
        else:
            # Cascada general por defecto
            if estado_anterior == "programado":
                nuevo_estado = "en_espera"
            elif estado_anterior == "en_espera":
                nuevo_estado = "pre_quirofano"
            elif estado_anterior == "pre_quirofano":
                nuevo_estado = "en_operacion"
            elif estado_anterior == "en_operacion":
                nuevo_estado = "operado"
            elif estado_anterior == "operado":
                nuevo_estado = "operado"

        if not solo_verificar and estado_anterior == "operado" and nuevo_estado != "operado":
            return {
                "success": False,
                "status_code": 409,
                "error": "No se puede revertir un turno operado mediante escaneo QR. Use la acción autorizada 'Revertir Operado' en la Pizarra en Vivo."
            }
                
        # Actualizar en Supabase si hubo cambio de estado o registrar timestamp
        from datetime import datetime, timezone
        now_iso = datetime.now(timezone.utc).isoformat()
        update_payload: Dict[str, Any] = {
            "estado": nuevo_estado,
            "updated_at": "now()"
        }
        
        # Registrar timestamps de auditoría de trazabilidad
        if nuevo_estado == "en_espera":
            if not turno.get("llegada_at"):
                update_payload["llegada_at"] = now_iso
        elif nuevo_estado == "pre_quirofano":
            if not turno.get("llegada_at"):
                update_payload["llegada_at"] = now_iso
            if not turno.get("ingreso_pre_quirofano_at"):
                update_payload["ingreso_pre_quirofano_at"] = now_iso
        elif nuevo_estado == "en_operacion":
            if not turno.get("llegada_at"):
                update_payload["llegada_at"] = now_iso
            if not turno.get("ingreso_pre_quirofano_at"):
                update_payload["ingreso_pre_quirofano_at"] = now_iso
            if not turno.get("inicio_cirugia_at"):
                update_payload["inicio_cirugia_at"] = now_iso
        elif nuevo_estado == "operado":
            if not turno.get("llegada_at"):
                update_payload["llegada_at"] = now_iso
            if not turno.get("ingreso_pre_quirofano_at"):
                update_payload["ingreso_pre_quirofano_at"] = now_iso
            if not turno.get("inicio_cirugia_at"):
                update_payload["inicio_cirugia_at"] = now_iso
            if not turno.get("fin_cirugia_at"):
                update_payload["fin_cirugia_at"] = now_iso

            # Generar automáticamente el Protocolo / Parte Quirúrgico Oficial en PDF
            try:
                from app.services.pdf_service import generar_pdf_parte_quirurgico
                t_full = supabase.table("turnos_quirofano").select("*, pacientes(*), quirofanos(nombre, codigo)").eq("id", turno_id).limit(1).execute()
                if t_full.data:
                    t_item = t_full.data[0]
                    paciente_data = t_item.get("pacientes") or {}
                    pdf_filename = generar_pdf_parte_quirurgico(t_item, paciente_data)
                    pdf_rel_url = f"/static/{pdf_filename}"
                    update_payload["parte_quirurgico_pdf_url"] = pdf_rel_url
            except Exception as e_pdf:
                logger.warning(f"Aviso generando PDF de parte quirúrgico en escaneo QR: {e_pdf}")
            
        res_upd = supabase.table("turnos_quirofano").update(update_payload).eq("id", turno_id).execute()
        turno_actualizado = res_upd.data[0] if res_upd.data else {**turno, **update_payload}
        
        # Si tiene asesoría vinculada, reflejar estado con evaluación bilateral
        if turno.get("asesoria_id"):
            try:
                as_estado = "en_espera" if nuevo_estado in ["en_espera", "pre_quirofano"] else "en_operacion" if nuevo_estado == "en_operacion" else "operado" if nuevo_estado == "operado" else "programado" if nuevo_estado == "programado" else None
                if as_estado:
                    evaluar_y_sincronizar_estado_caso_quirurgico(turno["asesoria_id"], turno_actualizado, as_estado)
            except Exception as e_as:
                logger.warning(f"Aviso actualizando asesoria {turno.get('asesoria_id')} desde escaneo QR: {e_as}")
                
        # Registrar log del evento
        try:
            desc = f"Escaneo QR Pulsera: Paciente {pac.get('nombre')} ({turno.get('ojo')}) avanzado de '{estado_anterior}' a '{nuevo_estado}' en estación '{estacion or 'General'}' por {usuario_crm or 'Operador'}."
            supabase.table("system_logs").insert({
                "action": "ESCANEO_QR_QUIROFANO",
                "description": desc,
                "level": "INFO",
                "created_at": "now()"
            }).execute()
        except Exception:
            pass
            
        ojo = turno.get("ojo") or "OD"
        ojo_texto = "OJO DERECHO (OD)" if ojo == "OD" else "OJO IZQUIERDO (OI)" if ojo == "OI" else "AMBOS OJOS (AO)"
        
        return {
            "success": True,
            "mensaje": f"Paciente {pac.get('nombre')} verificado. Estado actualizado a '{nuevo_estado}'.",
            "turno": turno_actualizado,
            "estado_anterior": estado_anterior,
            "nuevo_estado": nuevo_estado,
            "estacion": estacion or "General",
            "seguridad": {
                "paciente_nombre": pac.get("nombre") or turno.get("paciente_nombre"),
                "paciente_dni": pac.get("dni") or turno.get("paciente_dni"),
                "ojo": ojo,
                "ojo_texto": ojo_texto,
                "practica_nombre": turno.get("practica_nombre"),
                "cirujano_nombre": turno.get("cirujano_nombre"),
                "quirofano": (turno.get("quirofanos") or {}).get("nombre") or "Quirófano",
                "lleva_lente": turno.get("lleva_lente", False),
                "lente_info": f"{turno.get('lente_tipo') or ''} ({turno.get('lente_dioptria') or ''} D) Lote: {turno.get('lente_lote') or 'S/D'}" if turno.get("lleva_lente") else "No requiere LIO",
                "alergias": pac.get("alergias") or "Sin alergias declaradas"
            }
        }
    except Exception as e:
        logger.error(f"Error procesando escaneo QR para turno {turno_id}: {e}")
        return {"success": False, "error": str(e)}


# ====================================================================
# SEGUIMIENTO Y RECONTACTO ASISTIDO DE CASOS QUIRÚRGICOS EN ANÁLISIS
# ====================================================================

def obtener_metricas_recontactos_asesoria() -> Dict[str, Any]:
    """
    Calcula el conteo de recontactos pendientes hoy, vencidos y totales
    para casos quirúrgicos en etapas activas (en_asesoramiento, en_analisis, derivado, confirmado, programado).
    Alimenta el badge del menú de navegación y los filtros rápidos del Pipeline.
    """
    if not supabase:
        return {"hoy": 0, "vencidos": 0, "total": 0, "urgentes_ids": []}
    try:
        from datetime import datetime, timezone
        ahora_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")

        # Casos activos con proxima_accion_fecha definida
        resp = supabase.table("asesorias_quirurgicas") \
            .select("id, proxima_accion_fecha, proxima_accion_texto, estado, paciente_id") \
            .in_("estado", ["derivado", "en_asesoramiento", "en_analisis", "presupuesto_enviado", "confirmado", "programado"]) \
            .not_.is_("proxima_accion_fecha", "null") \
            .execute()

        casos = resp.data or []
        hoy_count = 0
        vencidos_count = 0
        urgentes_ids = []

        for c in casos:
            p_fecha = str(c.get("proxima_accion_fecha") or "").strip()
            if not p_fecha:
                continue
            if p_fecha == ahora_str:
                hoy_count += 1
                urgentes_ids.append(c["id"])
            elif p_fecha < ahora_str:
                vencidos_count += 1
                urgentes_ids.append(c["id"])

        return {
            "hoy": hoy_count,
            "vencidos": vencidos_count,
            "total": hoy_count + vencidos_count,
            "urgentes_ids": urgentes_ids
        }
    except Exception as e:
        logger.error(f"Error al obtener métricas de recontactos: {e}")
        return {"hoy": 0, "vencidos": 0, "total": 0, "urgentes_ids": []}


def registrar_quick_recontacto_asesoria(asesoria_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    """
    Permite a la asesora registrar el resultado de un recontacto en un solo paso:
    - accion: 'reprogramar', 'confirmado', 'no_responde', 'desiste'
    - nota: detalle u observación para la bitácora
    - nueva_fecha: YYYY-MM-DD (para reprogramar o reintento)
    - categoria_causa / motivo_demora: si el paciente desiste
    - autor: nombre de la asesora u operador
    """
    if not supabase or not asesoria_id:
        raise ValueError("ID de asesoría no especificado.")

    try:
        from datetime import datetime, timezone, timedelta
        ahora = datetime.now(timezone.utc)
        ahora_iso = ahora.isoformat()
        ahora_fecha = ahora.strftime("%Y-%m-%d")

        accion = payload.get("accion") or "reprogramar"
        nota = (payload.get("nota") or "").strip()
        nueva_fecha = payload.get("nueva_fecha")
        autor = payload.get("autor") or "Asesora Quirúrgica"

        # 1. Obtener la asesoría actual
        q_caso = supabase.table("asesorias_quirurgicas").select("*, pacientes(*)").eq("id", asesoria_id).limit(1).execute()
        if not q_caso.data:
            raise ValueError(f"Asesoría {asesoria_id} no encontrada.")
        caso = q_caso.data[0]
        paciente = caso.get("pacientes") or {}

        datos_upd = {
            "ultimo_contacto_at": ahora_iso,
            "updated_at": "now()"
        }
        evolucion_texto = ""

        if accion == "confirmado":
            datos_upd["estado"] = "confirmado"
            datos_upd["proxima_accion_fecha"] = None
            datos_upd["proxima_accion_texto"] = None
            _validar_lio_definido_para_confirmacion({**caso, **datos_upd})
            evolucion_texto = f"🎉 [Recontacto Exitoso] El paciente confirmó su decisión quirúrgica. Avanza a etapa 'Confirmados'."
            if nota:
                evolucion_texto += f" Detalle: {nota}"

        elif accion == "desiste":
            cat = payload.get("categoria_causa") or "Económica / Presupuesto"
            motivo = payload.get("motivo_demora") or nota or "Desistimiento informado en recontacto"
            datos_upd["estado"] = "cancelado"
            datos_upd["categoria_causa"] = cat
            datos_upd["motivo_cancelacion"] = motivo
            datos_upd["proxima_accion_fecha"] = None
            datos_upd["proxima_accion_texto"] = None
            evolucion_texto = f"❌ [Recontacto - Desiste] El paciente desestimó la cirugía. Causa: {cat}. Motivo: {motivo}."

        elif accion == "no_responde":
            if not nueva_fecha:
                nueva_fecha = (ahora + timedelta(days=1)).strftime("%Y-%m-%d")
            datos_upd["proxima_accion_fecha"] = nueva_fecha
            datos_upd["proxima_accion_texto"] = "Reintento de contacto (No respondió llamada/WhatsApp)"
            datos_upd["snooze_hasta"] = nueva_fecha
            evolucion_texto = f"📞 [Recontacto - No Responde] Se intentó comunicar pero no atendió/respondió. Se reprogramó un nuevo reintento para el {nueva_fecha}."
            if nota:
                evolucion_texto += f" Observación: {nota}"

        else: # reprogramar / sigue evaluando
            if not nueva_fecha:
                nueva_fecha = (ahora + timedelta(days=2)).strftime("%Y-%m-%d")
            datos_upd["proxima_accion_fecha"] = nueva_fecha
            datos_upd["proxima_accion_texto"] = nota or "Recontacto pautado (Sigue evaluando propuesta)"
            datos_upd["snooze_hasta"] = nueva_fecha
            evolucion_texto = f"💬 [Recontacto - Sigue Evaluando] Paciente contactado. Continúa en análisis. Próximo contacto pautado para el {nueva_fecha}."
            if nota:
                evolucion_texto += f" Resumen: {nota}"

        # 2. Actualizar asesorías quirúrgicas
        upd_res = supabase.table("asesorias_quirurgicas").update(datos_upd).eq("id", asesoria_id).execute()
        caso_actualizado = upd_res.data[0] if upd_res.data else {**caso, **datos_upd}

        # 3. Registrar hito en la bitácora oficial de evoluciones
        ev_creada = None
        try:
            ev_payload = {
                "asesoria_id": asesoria_id,
                "nota": evolucion_texto,
                "autor": autor
            }
            ev_creada = crear_evolucion_asesoria(ev_payload)
        except Exception as e_ev:
            logger.warning(f"Aviso al crear evolución en quick-recontacto: {e_ev}")

        return {
            "success": True,
            "mensaje": "Recontacto registrado exitosamente en el expediente.",
            "caso": caso_actualizado,
            "evolucion": ev_creada
        }
    except Exception as e:
        logger.error(f"Error en registrar_quick_recontacto_asesoria ({asesoria_id}): {e}")
        raise




# ==============================================================================
# NOTIFICACIONES AUTOMATIZADAS DE AGENDAS A PRESTADORES
# ==============================================================================

DEFAULT_NOTIFICACIONES_PRESTADORES_CONFIG = {
    "enabled": True,
    "anticipacion_dias_habiles": 2,
    "hora_corte": "19:00",
    "timezone": "America/Argentina/Buenos_Aires",
    "linea_waba": "estudios",
    "plantilla_nombre": "agenda_quirurgica_prestador",
    "idioma_plantilla": "es_AR",
    "incluir_sabados": False
}

def get_configuracion_notificaciones_prestadores() -> Dict[str, Any]:
    """
    Recupera la configuración de notificación de agendas quirúrgicas a prestadores desde configuracion_sistema.
    """
    config = dict(DEFAULT_NOTIFICACIONES_PRESTADORES_CONFIG)
    if not supabase:
        return config
    try:
        resp = supabase.table("configuracion_sistema").select("valor").eq("clave", "notificaciones_cirugias_prestadores").limit(1).execute()
        if resp.data and len(resp.data) > 0 and resp.data[0].get("valor"):
            stored = resp.data[0]["valor"]
            if isinstance(stored, dict):
                config.update(stored)
        return config
    except Exception as e:
        logger.error(f"Error al obtener configuracion_notificaciones_prestadores: {e}")
        return config

def update_configuracion_notificaciones_prestadores(payload: Dict[str, Any]) -> Dict[str, Any]:
    """
    Actualiza la configuración de notificación de agendas quirúrgicas a prestadores.
    """
    if not supabase:
        raise RuntimeError("Supabase no está conectado.")
    try:
        actual = get_configuracion_notificaciones_prestadores()
        for k in DEFAULT_NOTIFICACIONES_PRESTADORES_CONFIG.keys():
            if k in payload:
                actual[k] = payload[k]

        supabase.table("configuracion_sistema").upsert({
            "clave": "notificaciones_cirugias_prestadores",
            "valor": actual,
            "updated_at": "now()"
        }, on_conflict="clave").execute()

        return actual
    except Exception as e:
        logger.error(f"Error al actualizar configuracion_notificaciones_prestadores: {e}")
        raise

def registrar_log_notificacion_prestador(datos: Dict[str, Any]) -> Dict[str, Any]:
    """
    Registra un intento de notificación (exitoso o fallido) en notificaciones_prestadores_logs
    en modo append-only para preservar trazabilidad completa de reintentos.
    """
    if not supabase:
        return {}
    try:
        payload = dict(datos)
        if "meta_wamid" in payload and not payload.get("meta_wamid"):
            payload["meta_wamid"] = None
        resp = supabase.table("notificaciones_prestadores_logs").insert(payload).execute()
        return resp.data[0] if resp.data else payload
    except Exception as e:
        logger.error(f"Error al registrar log de notificación de prestador: {e}")
        return datos

def obtener_logs_notificaciones_prestadores(
    fecha_cirugia: Optional[str] = None,
    fecha_corte: Optional[str] = None,
    limit: int = 50
) -> List[Dict[str, Any]]:
    """
    Consulta los logs de notificación de agendas quirúrgicas ordenados descendentemente.
    """
    if not supabase:
        return []
    try:
        query = supabase.table("notificaciones_prestadores_logs").select("*").order("created_at", desc=True).limit(limit)
        if fecha_cirugia:
            query = query.eq("fecha_cirugia", fecha_cirugia)
        if fecha_corte:
            query = query.eq("fecha_corte", fecha_corte)
        resp = query.execute()
        return resp.data or []
    except Exception as e:
        logger.error(f"Error al obtener logs de notificaciones de prestadores: {e}")
        return []

def obtener_ultimos_logs_por_fecha_cirugia(fecha_cirugia: str) -> Dict[str, Dict[str, Any]]:
    """
    Retorna el último log registrado para cada prestador en una fecha_cirugia dada
    (independiente de fecha_corte), indexado por str(prestador_id) y por 'name_<NOMBRE>'.
    """
    if not supabase or not fecha_cirugia:
        return {}
    try:
        resp = (
            supabase.table("notificaciones_prestadores_logs")
            .select("*")
            .eq("fecha_cirugia", fecha_cirugia)
            .order("created_at", desc=True)
            .limit(500)
            .execute()
        )
        ultimos: Dict[str, Dict[str, Any]] = {}
        for row in (resp.data or []):
            p_id = row.get("prestador_id")
            p_nom = str(row.get("prestador_nombre") or "").strip().upper()
            if p_id is not None and str(p_id).strip():
                k_id = str(p_id).strip()
                if k_id not in ultimos:
                    ultimos[k_id] = row
            if p_nom:
                k_nom = f"name_{p_nom}"
                if k_nom not in ultimos:
                    ultimos[k_nom] = row
        return ultimos
    except Exception as e:
        logger.warning(f"Error al obtener últimos logs por fecha_cirugia={fecha_cirugia}: {e}")
        return {}

def verificar_envio_previo_prestador(
    fecha_cirugia: str,
    fecha_corte: Optional[str] = None,
    prestador_id: Optional[str] = None,
    prestador_nombre: Optional[str] = None
) -> bool:
    """
    Verifica si el último intento registrado para la fecha_cirugia y prestador
    fue enviado sin fallo asíncrono (estado == 'ENVIADO' y wa_status != 'failed').
    """
    if not supabase or not fecha_cirugia:
        return False
    try:
        ultimos = obtener_ultimos_logs_por_fecha_cirugia(fecha_cirugia)
        row = None
        if prestador_id is not None and str(prestador_id).strip():
            row = ultimos.get(str(prestador_id).strip())
        if row is None and prestador_nombre:
            row = ultimos.get(f"name_{str(prestador_nombre).strip().upper()}")
        if not row:
            return False
        return row.get("estado") == "ENVIADO" and row.get("wa_status") != "failed"
    except Exception as e:
        logger.warning(f"Error al verificar envío previo para prestador {prestador_id or prestador_nombre}: {e}")
        return False

def actualizar_estado_wa_log_prestador(
    wamid: str,
    status_name: str,
    dt_event: Optional[str] = None,
    error_code: Optional[str] = None,
    error_message: Optional[str] = None
) -> bool:
    """
    Actualiza atómicamente el estado WhatsApp en notificaciones_prestadores_logs mediante RPC monotónica.
    """
    if not supabase or not wamid or not status_name:
        return False
    try:
        params: Dict[str, Any] = {
            "p_wamid": str(wamid).strip(),
            "p_status": str(status_name).strip().lower(),
            "p_event_at": dt_event,
            "p_error_code": str(error_code) if error_code is not None else None,
            "p_error_message": str(error_message)[:500] if error_message else None,
        }
        res = supabase.rpc("actualizar_wa_status_notificacion_prestador", params).execute()
        return bool(res.data)
    except Exception as e:
        logger.warning(f"Error actualizando wa_status en notificaciones_prestadores_logs para wamid={wamid}: {e}")
        return False


def reconciliar_pipeline_programados(dry_run: bool = True, usuario_admin: str = "Sistema Admin") -> Dict[str, Any]:
    """
    Reconcilia casos históricos en etapas de quirófano ('programado', 'en_espera',
    'pre_quirofano', 'en_operacion') que no poseen turnos reales activos en `turnos_quirofano`.
    Usa `resolver_estado_caso_quirurgico` por fila, sin disparar WhatsApp ni modificar presupuestos.
    """
    if not supabase:
        return {"success": False, "error": "Supabase no conectado", "dry_run": dry_run}
    try:
        estados_objetivo = ["programado", "en_espera", "pre_quirofano", "en_operacion"]
        resp_as = (
            supabase.table("asesorias_quirurgicas")
            .select("*")
            .in_("estado", estados_objetivo)
            .execute()
        )
        candidatos = resp_as.data or []
        if not candidatos:
            return {"success": True, "dry_run": dry_run, "total_evaluados": 0, "total_reconciliables": 0, "a_confirmado": 0, "a_operado": 0, "casos": []}

        as_ids = [str(c["id"]) for c in candidatos if c.get("id")]
        turnos_por_as: Dict[str, List[Dict[str, Any]]] = {}
        for i in range(0, len(as_ids), 80):
            chunk = as_ids[i:i + 80]
            rt = supabase.table("turnos_quirofano").select("*").in_("asesoria_id", chunk).neq("estado", "cancelado").execute()
            for t in (rt.data or []):
                if t.get("asesoria_id"):
                    turnos_por_as.setdefault(str(t["asesoria_id"]), []).append(t)

        cambios = []
        a_confirmado = 0
        a_operado = 0
        for caso in candidatos:
            cid = str(caso["id"])
            turnos_c = turnos_por_as.get(cid, [])
            estado_dest = resolver_estado_caso_quirurgico(caso, turnos_c)
            if estado_dest != caso.get("estado"):
                cambios.append({
                    "id": cid,
                    "codigo_caso": caso.get("codigo_caso"),
                    "estado_anterior": caso.get("estado"),
                    "estado_nuevo": estado_dest,
                    "fecha_definitiva_cirugia": caso.get("fecha_definitiva_cirugia"),
                })
                if estado_dest == "confirmado":
                    a_confirmado += 1
                elif estado_dest == "operado":
                    a_operado += 1
                if not dry_run:
                    supabase.table("asesorias_quirurgicas").update({
                        "estado": estado_dest,
                        "updated_at": "now()",
                    }).eq("id", cid).in_("estado", estados_objetivo).execute()

        if not dry_run and cambios:
            try:
                from app.services.logger_service import log_event
                log_event(
                    nivel="INFO",
                    modulo="PIPELINE_QX",
                    accion="RECONCILIAR_PROGRAMADOS",
                    mensaje=f"Reconciliados {len(cambios)} casos históricos hacia estado consistente ({a_confirmado} a confirmado, {a_operado} a operado) por {usuario_admin}.",
                    detalles={"total": len(cambios), "a_confirmado": a_confirmado, "a_operado": a_operado, "codigos": [c.get("codigo_caso") for c in cambios[:50]]},
                )
            except Exception as e_log:
                logger.warning(f"Aviso registrando auditoría de reconciliación: {e_log}")

        return {
            "success": True,
            "dry_run": dry_run,
            "total_evaluados": len(candidatos),
            "total_reconciliables": len(cambios),
            "a_confirmado": a_confirmado,
            "a_operado": a_operado,
            "casos": cambios,
        }
    except Exception as e:
        logger.error(f"Error en reconciliar_pipeline_programados: {e}")
        return {"success": False, "error": str(e), "dry_run": dry_run}


def _purgar_tabla_por_lotes(
    tabla: str,
    col_fecha: str,
    cutoff_iso: str,
    estados: Optional[List[str]] = None,
    batch_size: int = 1000,
    max_batches: int = 20,
    sleep_sec: float = 0.2,
) -> int:
    """Elimina filas antiguas por lotes (SELECT id + DELETE IN) compatible con PostgREST."""
    if not supabase:
        return 0
    import time

    total_eliminados = 0
    for idx in range(max_batches):
        q = supabase.table(tabla).select("id").lt(col_fecha, cutoff_iso)
        if estados:
            q = q.in_("status", estados)
        res = q.limit(batch_size).execute()
        ids = [r["id"] for r in (res.data or []) if r.get("id")]
        if not ids:
            break
        supabase.table(tabla).delete().in_("id", ids).execute()
        total_eliminados += len(ids)
        if len(ids) < batch_size:
            break
        if idx + 1 < max_batches and sleep_sec > 0:
            time.sleep(sleep_sec)
    return total_eliminados


def purgar_logs_y_inbox_antiguos(
    dias_logs: int = 3,
    dias_inbox: int = 7,
    dias_inbox_fallidos: int = 30,
    batch_size: int = 1000,
    max_batches: int = 20,
) -> Dict[str, int]:
    """
    Purga registros históricos de `system_logs` (> dias_logs) y `whatsapp_webhook_inbox`
    (`processed` > dias_inbox; `failed`/`dead_letter` > dias_inbox_fallidos) en lotes acotados.
    """
    resultado = {"system_logs": 0, "inbox_processed": 0, "inbox_failed": 0}
    if not supabase:
        return resultado

    now_dt = datetime.now(timezone.utc)
    cutoff_logs = (now_dt - timedelta(days=max(1, int(dias_logs)))).isoformat()
    cutoff_inbox_ok = (now_dt - timedelta(days=max(1, int(dias_inbox)))).isoformat()
    cutoff_inbox_err = (now_dt - timedelta(days=max(1, int(dias_inbox_fallidos)))).isoformat()

    try:
        resultado["system_logs"] = _purgar_tabla_por_lotes(
            "system_logs", "created_at", cutoff_logs, batch_size=batch_size, max_batches=max_batches
        )
    except Exception as e_logs:
        logger.warning(f"[Purga Auto] Error purgando system_logs: {e_logs}")

    try:
        resultado["inbox_processed"] = _purgar_tabla_por_lotes(
            "whatsapp_webhook_inbox",
            "received_at",
            cutoff_inbox_ok,
            estados=["processed"],
            batch_size=batch_size,
            max_batches=max_batches,
        )
        resultado["inbox_failed"] = _purgar_tabla_por_lotes(
            "whatsapp_webhook_inbox",
            "received_at",
            cutoff_inbox_err,
            estados=["failed", "dead_letter"],
            batch_size=batch_size,
            max_batches=max_batches,
        )
    except Exception as e_inbox:
        logger.warning(f"[Purga Auto] Error purgando whatsapp_webhook_inbox: {e_inbox}")

    return resultado
