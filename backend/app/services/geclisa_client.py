import os
import json
import time
import threading
from datetime import datetime, date, timedelta, timezone
import logging
import requests
import urllib3
from typing import Optional, List, Dict, Any, Union
from dotenv import load_dotenv

# Deshabilitar advertencias de certificados no verificados en conexiones a Geclisa
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# Cargar variables de entorno
load_dotenv()

from app.services.logger_service import log_event

logger = logging.getLogger(__name__)

GECLISA_INT32_MAX = 2_147_483_647

_redis_client_lock = threading.Lock()
_redis_client_instance: Any = None
_redis_client_initialized: bool = False

# Mamparo no bloqueante para lecturas de Mis Pacientes hacia Geclisa (máx 3 llamadas concurrentes por worker)
_geclisa_bulkhead = threading.Semaphore(3)
_CIRCUIT_REDIS_KEY = "geclisa:circuit_open_until"
_CATALOG_SYNC_CIRCUIT_REDIS_KEY = "geclisa:catalog_sync_circuit_open_until"
_PATIENT_SEARCH_CIRCUIT_REDIS_KEY = "geclisa:patient_search_circuit_open_until"
_ELEMENTOS_TIPOS_CACHE_KEY = "geclisa:elementos_tipos:v1"


def get_geclisa_redis_client() -> Any:
    """Retorna un cliente Redis compartido con timeouts cortos (0.5 s) o None si no está disponible."""
    global _redis_client_instance, _redis_client_initialized
    if _redis_client_initialized:
        return _redis_client_instance
    with _redis_client_lock:
        if _redis_client_initialized:
            return _redis_client_instance
        redis_url = (os.getenv("REDIS_URL") or "").strip()
        if not redis_url:
            _redis_client_initialized = True
            return None
        try:
            import redis

            client = redis.Redis.from_url(
                redis_url,
                decode_responses=True,
                socket_connect_timeout=0.5,
                socket_timeout=0.5,
            )
            client.ping()
            _redis_client_instance = client
        except Exception as exc:
            logger.warning(f"[GeclisaRedis] No disponible ({exc}); operando en modo pass-through local.")
            _redis_client_instance = None
        _redis_client_initialized = True
        return _redis_client_instance


def _redis_get_json(key: str) -> Any:
    client = get_geclisa_redis_client()
    if client is None:
        return None
    try:
        raw = client.get(key)
        if not raw:
            return None
        return json.loads(raw)
    except Exception:
        return None


def _redis_set_json(key: str, value: Any, ttl_seconds: int) -> None:
    client = get_geclisa_redis_client()
    if client is None:
        return
    try:
        client.setex(key, max(1, int(ttl_seconds)), json.dumps(value, default=str))
    except Exception:
        pass


def _redis_delete_keys(*keys: str) -> None:
    client = get_geclisa_redis_client()
    if client is None or not keys:
        return
    try:
        client.delete(*keys)
    except Exception:
        pass


class GeclisaUnauthorizedError(Exception):
    """Se lanza cuando Geclisa rechaza un token de médico con HTTP 401."""
    pass


class GeclisaBulkheadFull(Exception):
    """Se lanza de inmediato cuando el mamparo de concurrencia hacia Geclisa está saturado."""
    pass


def es_ficha_geclisa_valida(ficha_id: Any) -> bool:
    """
    Valida que el ID de ficha Geclisa sea un entero positivo dentro del rango Int32
    y no corresponda a un número telefónico guardado accidentalmente.
    """
    if ficha_id is None or isinstance(ficha_id, bool):
        return False
    s = str(ficha_id).strip()
    if not s or not s.isdigit() or len(s) >= 10:
        return False
    try:
        val = int(s)
        return 1 <= val <= GECLISA_INT32_MAX
    except (ValueError, OverflowError):
        return False

class GeclisaClient:
    """
    Cliente de Integración de Lectura (GET) para la API de Geclisa (CREO Mendoza).
    Maneja la autenticación JWT y expone métodos seguros de consulta.
    """
    def __init__(self):
        raw_url = os.getenv("GECLISA_API_BASE_URL", "https://creogeclisa.fertilidadmendoza.com.ar:98").strip().strip("'\"")
        if raw_url and not raw_url.startswith("http"):
            raw_url = f"https://{raw_url}"
        self.base_url = raw_url.rstrip("/") if raw_url else "https://creogeclisa.fertilidadmendoza.com.ar:98"
        
        raw_user = os.getenv("GECLISA_USERNAME", "")
        self.username = raw_user.strip().strip("'\"") if raw_user else None
        
        raw_pass = os.getenv("GECLISA_PASSWORD", "")
        self.password = raw_pass.strip().strip("'\"") if raw_pass else None
        
        # Sesión HTTP persistente con SSL verify desactivado y pool ampliado para concurrencia
        self.session = requests.Session()
        self.session.verify = False
        adapter = requests.adapters.HTTPAdapter(pool_connections=50, pool_maxsize=50, max_retries=0)
        self.session.mount("http://", adapter)
        self.session.mount("https://", adapter)
        
        # Caché de Token y Cerrojo Concurrente
        self._token = None
        self._token_expires_at = 0
        import threading
        self._token_lock = threading.Lock()
        self._circuit_open_until: float = 0.0
        self._catalog_circuit_open_until: float = 0.0
        self._patient_search_circuit_open_until: float = 0.0

        # Caché en memoria para stock de LIOs (TTL 45 segundos)
        self._stock_lotes_cache: Dict[int, Any] = {}
        self._stock_cache_ttl: float = 45.0

        # Caché en memoria para pre-chequeo de prescripción electrónica (TTL 600 s)
        self._pe_prestadores_cache: Dict[str, Any] = {"data": None, "expires_at": 0.0}
        self._pe_componentes_cache: Dict[str, Any] = {"data": None, "expires_at": 0.0}
        self._pe_plantillas_cache: Dict[str, Any] = {"data": None, "expires_at": 0.0}
        self._pe_duraciones_cache: Dict[str, Any] = {"data": None, "expires_at": 0.0}
        self._pe_frecuencias_cache: Dict[str, Any] = {"data": None, "expires_at": 0.0}
        self._pe_cache_ttl: float = 600.0

    def _circuit_keys(self, circuit_scope: str = "default"):
        if circuit_scope == "catalog_sync":
            return "_catalog_circuit_open_until", _CATALOG_SYNC_CIRCUIT_REDIS_KEY
        if circuit_scope == "patient_search":
            return "_patient_search_circuit_open_until", _PATIENT_SEARCH_CIRCUIT_REDIS_KEY
        return "_circuit_open_until", _CIRCUIT_REDIS_KEY

    def _is_circuit_open(self, circuit_scope: str = "default") -> bool:
        attr_name, redis_key = self._circuit_keys(circuit_scope)
        now_cb = time.time()
        if now_cb < getattr(self, attr_name, 0.0):
            return True
        client = get_geclisa_redis_client()
        if client is not None:
            try:
                val = client.get(redis_key)
                if val and float(val) > now_cb:
                    setattr(self, attr_name, float(val))
                    return True
            except Exception:
                pass
        return False

    def _set_circuit_open(self, until_ts: float, circuit_scope: str = "default") -> None:
        attr_name, redis_key = self._circuit_keys(circuit_scope)
        setattr(self, attr_name, until_ts)
        client = get_geclisa_redis_client()
        if client is not None:
            try:
                ttl = max(1, int(until_ts - time.time()))
                client.setex(redis_key, ttl, str(until_ts))
            except Exception:
                pass

    def _reset_circuit(self, circuit_scope: str = "default") -> None:
        attr_name, redis_key = self._circuit_keys(circuit_scope)
        setattr(self, attr_name, 0.0)
        _redis_delete_keys(redis_key)

    def _do_request(self, method: str, url: str, **kwargs) -> requests.Response:
        """
        Ejecuta una petición HTTP contra Geclisa con reintento automático, connect timeout acotado,
        circuit breaker ante caídas prolongadas y fallback por IP si falla la resolución DNS.
        Cuando allow_retry=False (escrituras legales), no reintenta ni abre el circuit breaker,
        y restringe el fallback IP estrictamente a errores DNS previos a la conexión.
        """
        allow_retry = kwargs.pop("allow_retry", True)
        use_bulkhead = bool(kwargs.pop("use_bulkhead", False))
        max_attempts_override = kwargs.pop("max_attempts", None)
        circuit_scope = str(kwargs.pop("circuit_scope", "default") or "default")

        if allow_retry and self._is_circuit_open(circuit_scope):
            raise requests.exceptions.ConnectionError(
                f"Geclisa temporalmente inalcanzable (circuit breaker '{circuit_scope}' activo)."
            )

        is_file_upload = bool(kwargs.get("files"))
        timeout = kwargs.pop("timeout", 18)
        if isinstance(timeout, (int, float)):
            if is_file_upload:
                req_timeout = (min(25.0, float(timeout)), max(90.0, float(timeout)))
                fallback_timeout = (15.0, max(60.0, float(timeout)))
            else:
                req_timeout = (min(4.0, float(timeout)), float(timeout))
                fallback_timeout = (3.0, min(10.0, float(timeout)))
        else:
            req_timeout = timeout
            fallback_timeout = timeout
        headers = kwargs.pop("headers", {}) or {}

        if use_bulkhead:
            if not _geclisa_bulkhead.acquire(blocking=False):
                raise GeclisaBulkheadFull(
                    "Geclisa alcanzó el límite de concurrencia del mamparo; reintente en unos segundos."
                )

        try:
            max_attempts = int(max_attempts_override) if max_attempts_override is not None else (2 if allow_retry else 1)
            for intento in range(max_attempts):
                try:
                    resp = self.session.request(method, url, headers=headers, timeout=req_timeout, **kwargs)
                    if allow_retry:
                        self._reset_circuit(circuit_scope)
                    return resp
                except (requests.exceptions.ConnectionError, requests.exceptions.Timeout) as err:
                    err_str = str(err)
                    logger.warning(f"Intento {intento + 1}/{max_attempts} falló para {url} ({err_str}).")

                    # Nunca reintentar ni hacer fallback tras ReadTimeout en uploads, escrituras o lecturas acotadas (max_attempts==1)
                    if isinstance(err, requests.exceptions.ReadTimeout) and (is_file_upload or not allow_retry or max_attempts == 1):
                        if allow_retry and not is_file_upload and intento == max_attempts - 1:
                            self._set_circuit_open(time.time() + 15.0, circuit_scope)
                        raise

                    err_lower = err_str.lower()
                    is_dns_failure = any(
                        k in err_lower
                        for k in ("getaddrinfo", "nameresolution", "failed to resolve", "name or service not known")
                    )
                    should_try_ip_fallback = is_dns_failure if (is_file_upload or not allow_retry) else True

                    # Fallback por IP si falla DNS o (en consultas con allow_retry=True) timeout en hostname
                    if should_try_ip_fallback and "apigeclisa.centrovision.com.ar" in url:
                        fallback_url = url.replace("apigeclisa.centrovision.com.ar", "190.231.99.200")
                        headers_copy = dict(headers)
                        headers_copy["Host"] = "apigeclisa.centrovision.com.ar"
                        try:
                            logger.warning(f"Reintentando por IP directa Centro Visión: {fallback_url}")
                            resp_fb = self.session.request(method, fallback_url, headers=headers_copy, timeout=fallback_timeout, **kwargs)
                            if allow_retry:
                                self._reset_circuit(circuit_scope)
                            return resp_fb
                        except Exception:
                            pass
                    elif should_try_ip_fallback and "creogeclisa.fertilidadmendoza.com.ar" in url:
                        fallback_url = url.replace("creogeclisa.fertilidadmendoza.com.ar", "190.15.197.191")
                        headers_copy = dict(headers)
                        headers_copy["Host"] = "creogeclisa.fertilidadmendoza.com.ar"
                        try:
                            logger.warning(f"Reintentando por IP directa CREO: {fallback_url}")
                            resp_fb = self.session.request(method, fallback_url, headers=headers_copy, timeout=fallback_timeout, **kwargs)
                            if allow_retry:
                                self._reset_circuit(circuit_scope)
                            return resp_fb
                        except Exception:
                            pass

                    if intento == max_attempts - 1:
                        if allow_retry and not is_file_upload:
                            self._set_circuit_open(time.time() + 15.0, circuit_scope)
                        raise
                    time.sleep(1.0 if is_file_upload else 0.4)
        finally:
            if use_bulkhead:
                _geclisa_bulkhead.release()

    def _obtener_token(self) -> str:
        """
        Realiza el login contra el servidor OAuth2 y retorna el token JWT de acceso.
        """
        # Si el token ya está en caché y sigue vigente, lo retornamos
        ahora = time.time()
        if self._token and ahora < self._token_expires_at - 60: # 60 segundos de holgura
            return self._token

        with self._token_lock:
            # Doble comprobación atómica
            if self._token and time.time() < self._token_expires_at - 60:
                return self._token

            if not self.username or not self.password:
                raise ValueError("Faltan las variables de entorno GECLISA_USERNAME o GECLISA_PASSWORD en el servidor.")

            token_url = f"{self.base_url}/connect/token"
            payload = {
                "userName": self.username,
                "password": self.password,
                "grant_type": "password",
                "client_id": "geclisaWeb"
            }

            logger.info(f"Solicitando nuevo Token JWT a Geclisa en: {token_url}...")
        t_start = time.time()
        try:
            # Petición Form URL Encoded usando _do_request
            response = self._do_request("POST", token_url, data=payload, timeout=15)
            duracion = int((time.time() - t_start) * 1000)
            response.raise_for_status()
            
            data = response.json()
            self._token = data["access_token"]
            expires_in = data.get("expires_in", 3600)
            self._token_expires_at = ahora + expires_in
            
            log_event(
                nivel="INFO",
                modulo="GECLISA",
                accion="AUTENTICACION_TOKEN",
                mensaje=f"Token JWT obtenido exitosamente de Geclisa para usuario '{self.username}'",
                detalles={"endpoint": token_url, "expires_in": expires_in},
                duracion_ms=duracion,
                http_status=response.status_code
            )
            return self._token

        except requests.exceptions.ConnectionError as conn_err:
            duracion = int((time.time() - t_start) * 1000)
            log_event(
                nivel="ERROR",
                modulo="GECLISA",
                accion="ERROR_CONEXION_TOKEN",
                mensaje=f"Fallo de conexión o resolución DNS al autenticar con Geclisa ({self.base_url})",
                detalles={"endpoint": token_url, "error": str(conn_err)},
                duracion_ms=duracion,
                http_status=0
            )
            raise RuntimeError(
                f"No se pudo resolver o conectar al servidor de Geclisa ({self.base_url}). "
                "Verifica que el servidor de producción tenga salida a internet y DNS configurado."
            ) from conn_err
        except Exception as e:
            duracion = int((time.time() - t_start) * 1000)
            log_event(
                nivel="ERROR",
                modulo="GECLISA",
                accion="ERROR_AUTENTICACION_TOKEN",
                mensaje=f"Error inesperado al solicitar Token JWT de Geclisa: {str(e)}",
                detalles={"endpoint": token_url, "error": str(e)},
                duracion_ms=duracion
            )
            raise

    def _get_headers(self, token_override: Optional[str] = None) -> dict:
        """
        Retorna las cabeceras HTTP necesarias para las llamadas protegidas con JWT Bearer.
        """
        token = token_override if token_override else self._obtener_token()
        return {
            "Authorization": f"Bearer {token}",
            "Accept": "application/json"
        }

    # ====================================================================
    # MÉTODOS DE CONSULTA (LECTURA SEGURA)
    # ====================================================================

    def obtener_usuario_actual(self, token_override: Optional[str] = None) -> dict:
        """
        Consulta los datos del usuario autenticado en la sesión de Geclisa.
        Ruta: GET /api/Usuarios/current
        """
        url = f"{self.base_url}/api/Usuarios/current"
        try:
            headers = self._get_headers(token_override=token_override)
            response = self._do_request("GET", url, headers=headers, timeout=10)
            if response.status_code == 401 and token_override:
                raise GeclisaUnauthorizedError("Token médico Geclisa rechazado (HTTP 401).")
            response.raise_for_status()
            return response.json()
        except GeclisaUnauthorizedError:
            raise
        except Exception as e:
            logger.error(f"Error en obtener_usuario_actual: {e}")
            return {"error": str(e)}

    def obtener_cobertura_paciente(self, ficha_id: int) -> dict:
        """
        Consulta y resuelve la obra social, plan y número de afiliado activo de la ficha del paciente
        utilizando prioritariamente /api/Pacientes/os-plan/{fichaId} (con detección de 'ultimoUsado')
        y /api/Ficha/ficha-plan?fichaId={fichaId} (módulo Ficha oficial).
        """
        obra_social = None
        plan = None
        nro_afiliado = None
        planes_disponibles = []
        try:
            headers = self._get_headers()
        except Exception as auth_err:
            logger.error(f"Error de autenticación obteniendo cobertura para ficha {ficha_id}: {auth_err}")
            return {"obra_social": None, "plan_cobertura": None, "nro_afiliado": None, "planes": []}

        # 1. Consulta A: /api/Pacientes/os-plan/{fichaId}
        try:
            url_os = f"{self.base_url}/api/Pacientes/os-plan/{ficha_id}"
            resp_os = self._do_request("GET", url_os, headers=headers, timeout=8)
            if resp_os.status_code == 200:
                raw_os = resp_os.json()
                items = []
                if isinstance(raw_os, dict) and "data" in raw_os and isinstance(raw_os["data"], list):
                    items = raw_os["data"]
                elif isinstance(raw_os, list):
                    items = raw_os

                for it in items:
                    os_nom = str(it.get("osNombre") or it.get("osSigla") or "").strip()
                    p_nom = str(it.get("planNombre") or "").strip()
                    n_afi = str(it.get("nroAfiliado") or "").strip()
                    ult_usado = bool(it.get("ultimoUsado"))

                    planes_disponibles.append({
                        "os_id": it.get("osId"),
                        "obra_social": os_nom,
                        "os_sigla": it.get("osSigla"),
                        "plan_id": it.get("planId"),
                        "plan": p_nom,
                        "nro_afiliado": n_afi,
                        "ultimo_usado": ult_usado
                    })

                    # Si es el último usado y no es "PARTICULAR" (o el único disponible)
                    if ult_usado and os_nom:
                        obra_social = it.get("osNombre") or it.get("osSigla") or os_nom
                        plan = p_nom
                        nro_afiliado = n_afi
        except Exception as os_err:
            logger.warning(f"Error consultando /api/Pacientes/os-plan para ficha {ficha_id}: {os_err}")

        # 2. Consulta B: /api/Ficha/ficha-plan?fichaId={fichaId} (Endpoint específico de /api/Ficha)
        if not obra_social or len(planes_disponibles) == 0:
            try:
                url_fp = f"{self.base_url}/api/Ficha/ficha-plan?fichaId={ficha_id}"
                resp_fp = self._do_request("GET", url_fp, headers=headers, timeout=8)
                if resp_fp.status_code == 200:
                    raw_fp = resp_fp.json()
                    items_fp = raw_fp if isinstance(raw_fp, list) else (raw_fp.get("data") if isinstance(raw_fp, dict) else [])
                    for fp in items_fp:
                        os_nom = str(fp.get("osNombre") or "").strip()
                        p_nom = str(fp.get("planNombre") or "").strip()
                        n_afi = str(fp.get("nroAfiliado") or "").strip()

                        planes_disponibles.append({
                            "os_id": fp.get("osId"),
                            "obra_social": os_nom,
                            "plan_id": fp.get("planId"),
                            "plan": p_nom,
                            "nro_afiliado": n_afi,
                            "ultimo_usado": False
                        })
                        if not obra_social and os_nom and os_nom.upper() != "PARTICULAR":
                            obra_social = os_nom
                            plan = p_nom
                            nro_afiliado = n_afi
            except Exception as fp_err:
                logger.warning(f"Error consultando /api/Ficha/ficha-plan para ficha {ficha_id}: {fp_err}")

        # Fallback: Si aún no se seleccionó ninguna, tomar la primera cobertura no particular de la lista
        if not obra_social and planes_disponibles:
            no_part = [p for p in planes_disponibles if (p.get("obra_social") or "").upper() != "PARTICULAR"]
            elegido = no_part[0] if no_part else planes_disponibles[0]
            obra_social = elegido.get("obra_social")
            plan = elegido.get("plan")
            nro_afiliado = elegido.get("nro_afiliado")

        return {
            "obra_social": obra_social,
            "plan_cobertura": plan,
            "nro_afiliado": nro_afiliado,
            "planes": planes_disponibles
        }

    def obtener_ficha_completa(self, ficha_id: int) -> dict:
        """
        Consulta la ficha detallada (FichaPatientDTO) y la obra social/plan asociado.
        Ruta: GET /api/Pacientes/patient/{fichaId} y GET /api/Pacientes/os-plan/{fichaId}
        """
        try:
            headers = self._get_headers()
            
            # 1. Datos del paciente
            url_paciente = f"{self.base_url}/api/Pacientes/patient/{ficha_id}"
            resp_paciente = self._do_request("GET", url_paciente, headers=headers, timeout=10)
            if resp_paciente.status_code == 404:
                # Fallback a /api/Ficha
                url_fallback = f"{self.base_url}/api/Ficha?fichaId={ficha_id}"
                resp_paciente = self._do_request("GET", url_fallback, headers=headers, timeout=10)
                
            resp_paciente.raise_for_status()
            paciente_data = resp_paciente.json()
            
            if not paciente_data:
                return {"encontrado": False, "mensaje": f"Ficha {ficha_id} no encontrada."}

            # 2. Obra Social / Plan / Afiliado (Consulta exhaustiva con /api/Pacientes/os-plan y /api/Ficha/ficha-plan)
            cobertura_info = self.obtener_cobertura_paciente(ficha_id)
            obra_social_nombre = cobertura_info.get("obra_social")
            plan_nombre = cobertura_info.get("plan_cobertura")
            nro_afiliado = cobertura_info.get("nro_afiliado")

            # Fallback en datos del paciente si vinieran directamente
            if not obra_social_nombre and isinstance(paciente_data, dict):
                obra_social_nombre = (
                    paciente_data.get("osNombre") 
                    or paciente_data.get("obraSocial") 
                    or paciente_data.get("ficObrasoc") 
                    or paciente_data.get("osDescrip")
                )
                plan_nombre = plan_nombre or paciente_data.get("planNombre") or paciente_data.get("ficPlan") or paciente_data.get("plan")

            if obra_social_nombre:
                obra_social_nombre = str(obra_social_nombre).strip()
            if plan_nombre:
                plan_nombre = str(plan_nombre).strip()
            if nro_afiliado:
                nro_afiliado = str(nro_afiliado).strip()

            # 3. Formatear y normalizar
            nombre = (paciente_data.get("ficNombre") or paciente_data.get("nombre") or "").strip()
            apellido = (paciente_data.get("ficApe") or paciente_data.get("apellido") or "").strip()
            nombre_completo = f"{apellido}, {nombre}".strip(" ,") if apellido else nombre
            
            celular = (paciente_data.get("ficCel") or paciente_data.get("celular") or "").strip()
            telefono_fijo = (paciente_data.get("ficTele") or paciente_data.get("telefono") or "").strip()
            telefono_principal = celular if celular else telefono_fijo
            
            calle = paciente_data.get("ficCalle") or ""
            nro = paciente_data.get("ficNro") or ""
            localidad = paciente_data.get("locNombre") or ""
            direccion = f"{calle} {nro} {localidad}".strip()
            
            fecha_nac = paciente_data.get("ficFechanac") or paciente_data.get("fechaNacimiento")
            if fecha_nac and "T" in str(fecha_nac):
                fecha_nac = str(fecha_nac).split("T")[0]

            normalizado = {
                "encontrado": True,
                "ficha_id": paciente_data.get("fichaId") or ficha_id,
                "nombre": nombre,
                "apellido": apellido,
                "nombre_completo": nombre_completo,
                "dni": self._normalizar_documento_numerico(paciente_data.get("ficNrodoc") or paciente_data.get("nroDoc")),
                "tipo_documento": str(paciente_data.get("ficTipodoc") or paciente_data.get("tipoDoc") or "").strip(),
                "nro_hc": str(paciente_data.get("ficHistoriac") or paciente_data.get("nroHc") or "").strip(),
                "telefono": telefono_principal,
                "celular": celular,
                "telefono_fijo": telefono_fijo,
                "email": (paciente_data.get("ficEmail") or paciente_data.get("email") or "").strip(),
                "fecha_nacimiento": fecha_nac,
                "sexo": paciente_data.get("ficSexo") or paciente_data.get("sexo"),
                "obra_social": obra_social_nombre,
                "plan_cobertura": plan_nombre,
                "nro_afiliado": nro_afiliado,
                "planes_disponibles": cobertura_info.get("planes", []),
                "direccion": direccion,
                "raw": paciente_data
            }
            return normalizado

        except Exception as e:
            logger.error(f"Error al obtener ficha {ficha_id}: {e}")
            return {"encontrado": False, "error": str(e)}

    @staticmethod
    def _normalizar_documento_numerico(doc: Any) -> str:
        """Extrae solo dígitos y remueve ceros a la izquierda (ej. '06163071' -> '6163071')."""
        digits = "".join(filter(str.isdigit, str(doc or "")))
        if not digits:
            return ""
        return digits.lstrip("0") or "0"

    def _enriquecer_o_normalizar_item(self, paciente_item: dict, dni_limpio: str, duracion: int) -> dict:
        """Enriquece un item de Geclisa vía obtener_ficha_completa o lo normaliza como fallback."""
        ficha_id = paciente_item.get("fichaId") or paciente_item.get("id") or paciente_item.get("ficId")
        tipo_doc_item = str(paciente_item.get("ficTipodoc") or paciente_item.get("tipoDoc") or "").strip()
        dni_item = self._normalizar_documento_numerico(paciente_item.get("ficNrodoc") or paciente_item.get("nroDoc")) or dni_limpio

        if ficha_id:
            try:
                ficha_completa = self.obtener_ficha_completa(int(ficha_id))
                if ficha_completa.get("encontrado"):
                    if not ficha_completa.get("dni"):
                        ficha_completa["dni"] = dni_item
                    if not ficha_completa.get("tipo_documento") and tipo_doc_item:
                        ficha_completa["tipo_documento"] = tipo_doc_item
                    log_event(
                        nivel="INFO",
                        modulo="GECLISA",
                        accion="PACIENTE_ENCONTRADO_DNI",
                        mensaje=f"Paciente '{ficha_completa.get('nombre_completo')}' (DNI {ficha_completa.get('dni')}) encontrado en Geclisa (Ficha #{ficha_id})",
                        detalles={
                            "dni": ficha_completa.get("dni"),
                            "tipo_documento": ficha_completa.get("tipo_documento"),
                            "ficha_id": ficha_id,
                            "nombre": ficha_completa.get("nombre_completo"),
                            "obra_social": ficha_completa.get("obra_social"),
                        },
                        duracion_ms=duracion,
                        http_status=200
                    )
                    return ficha_completa
            except Exception as enrich_err:
                logger.warning(f"No se pudo enriquecer ficha completa #{ficha_id} ({enrich_err}), usando datos básicos.")

        nombre = paciente_item.get("ficNombre") or paciente_item.get("nombre") or ""
        apellido = paciente_item.get("ficApellido") or paciente_item.get("ficApe") or paciente_item.get("apellido") or ""
        nombre_completo = paciente_item.get("ficNombreApe") or f"{apellido}, {nombre}".strip(" ,")

        res_paciente = {
            "encontrado": True,
            "ficha_id": ficha_id,
            "nombre": nombre,
            "apellido": apellido,
            "nombre_completo": nombre_completo,
            "dni": dni_item,
            "tipo_documento": tipo_doc_item,
            "nro_hc": str(paciente_item.get("nroHc") or paciente_item.get("ficHistoriac") or ""),
            "telefono": paciente_item.get("celular") or paciente_item.get("telefono") or "",
            "celular": paciente_item.get("celular") or "",
            "telefono_fijo": paciente_item.get("telefono") or "",
            "email": paciente_item.get("email") or paciente_item.get("ficEmail") or "",
            "fecha_nacimiento": paciente_item.get("fechaNacimiento"),
            "sexo": paciente_item.get("sexo"),
            "obra_social": None,
            "plan_cobertura": None,
            "direccion": f"{paciente_item.get('ficCalle', '')} {paciente_item.get('ficNro', '')} {paciente_item.get('locNombre', '')}".strip(),
            "raw": paciente_item
        }
        log_event(
            nivel="INFO",
            modulo="GECLISA",
            accion="PACIENTE_ENCONTRADO_DNI",
            mensaje=f"Paciente '{nombre_completo}' (DNI {dni_item}) encontrado en Geclisa",
            detalles={"dni": dni_item, "tipo_documento": tipo_doc_item, "ficha_id": ficha_id, "nombre": nombre_completo},
            duracion_ms=duracion,
            http_status=200
        )
        return res_paciente

    def _buscar_exactos_activos_por_dni(self, dni: str) -> tuple[list[dict], str, int, Optional[dict]]:
        """
        Consulta GET /api/Pacientes/Documento/{dni} y filtra únicamente fichas activas
        con coincidencia exacta normalizada (sin ceros a la izquierda).
        Retorna: (exactos_activos, dni_limpio, duracion_ms, error_response_o_None)
        """
        dni_limpio = self._normalizar_documento_numerico(dni)
        if not dni_limpio:
            return [], "", 0, {"encontrado": False, "mensaje": "Número de DNI no válido."}

        url = f"{self.base_url}/api/Pacientes/Documento/{dni_limpio}"
        t_start = time.time()
        try:
            headers = self._get_headers()
            response = self._do_request("GET", url, headers=headers, timeout=10)
            duracion = int((time.time() - t_start) * 1000)

            if response.status_code == 404:
                log_event(
                    nivel="WARNING",
                    modulo="GECLISA",
                    accion="PACIENTE_NO_ENCONTRADO_DNI",
                    mensaje=f"DNI {dni_limpio} no encontrado en padrón de Geclisa",
                    detalles={"dni": dni_limpio, "endpoint": url},
                    duracion_ms=duracion,
                    http_status=404
                )
                return [], dni_limpio, duracion, {"encontrado": False, "mensaje": f"No se encontró paciente con DNI {dni_limpio} en Geclisa."}

            response.raise_for_status()
            data = response.json()

            if isinstance(data, list):
                items = data
            elif isinstance(data, dict) and isinstance(data.get("data"), list):
                items = data["data"]
            elif isinstance(data, dict) and data:
                items = [data]
            else:
                items = []

            exactos_activos = [
                item for item in items
                if isinstance(item, dict)
                and item.get("pacienteHabilitado") is not False
                and self._normalizar_documento_numerico(item.get("ficNrodoc") or item.get("nroDoc")) == dni_limpio
            ]

            if not exactos_activos:
                log_event(
                    nivel="WARNING",
                    modulo="GECLISA",
                    accion="PACIENTE_NO_ENCONTRADO_DNI",
                    mensaje=f"DNI {dni_limpio} sin coincidencias activas exactas en Geclisa (recibidos={len(items)})",
                    detalles={"dni": dni_limpio, "total_recibidos_geclisa": len(items)},
                    duracion_ms=duracion,
                    http_status=200
                )
                return [], dni_limpio, duracion, {"encontrado": False, "mensaje": f"No se encontró paciente activo con DNI exacto {dni_limpio} en Geclisa."}

            return exactos_activos, dni_limpio, duracion, None
        except Exception as e:
            duracion = int((time.time() - t_start) * 1000)
            log_event(
                nivel="ERROR",
                modulo="GECLISA",
                accion="ERROR_BUSQUEDA_DNI",
                mensaje=f"Error consultando DNI {dni_limpio} en Geclisa: {str(e)}",
                detalles={"dni": dni_limpio, "endpoint": url, "error": str(e)},
                duracion_ms=duracion
            )
            logger.error(f"Error al buscar paciente por DNI {dni_limpio}: {e}")
            return [], dni_limpio, duracion, {"encontrado": False, "error": str(e)}

    def buscar_candidatos_por_dni(self, dni: str) -> dict:
        """
        Retorna todas las fichas activas con coincidencia exacta normalizada para permitir
        desambiguación en UI cuando existan múltiples registros para el mismo número.
        """
        exactos_activos, dni_limpio, duracion, err = self._buscar_exactos_activos_por_dni(dni)
        if err:
            return err

        candidatos = []
        for item in exactos_activos:
            ficha_id = item.get("fichaId") or item.get("id") or item.get("ficId")
            nombre = item.get("ficNombre") or item.get("nombre") or ""
            apellido = item.get("ficApellido") or item.get("ficApe") or item.get("apellido") or ""
            nombre_completo = item.get("ficNombreApe") or (f"{apellido}, {nombre}".strip(" ,") if apellido else nombre)
            candidatos.append({
                "ficha_id": int(ficha_id) if ficha_id is not None else None,
                "nombre_completo": nombre_completo,
                "tipo_documento": str(item.get("ficTipodoc") or item.get("tipoDoc") or "").strip() or "D.N.I.",
                "dni": self._normalizar_documento_numerico(item.get("ficNrodoc") or item.get("nroDoc")) or dni_limpio,
                "fecha_nacimiento": item.get("fechaNacimiento"),
                "celular": item.get("celular") or item.get("telefono") or "",
            })

        return {
            "encontrado": True,
            "dni": dni_limpio,
            "duracion_ms": duracion,
            "exactos_activos": exactos_activos,
            "candidatos": candidatos,
        }

    def buscar_paciente_por_dni(self, dni: str) -> dict:
        """
        Busca al paciente por número de DNI y retorna su ficha normalizada y completa.
        Exige coincidencia exacta normalizada (sin ceros a la izquierda) sobre fichas activas.
        """
        exactos_activos, dni_limpio, duracion, err = self._buscar_exactos_activos_por_dni(dni)
        if err:
            return err

        if len(exactos_activos) > 1:
            log_event(
                nivel="WARNING",
                modulo="GECLISA",
                accion="PACIENTE_DUPLICADO_DNI",
                mensaje=f"Múltiples fichas activas exactas para DNI {dni_limpio} ({len(exactos_activos)} registros)",
                detalles={
                    "dni": dni_limpio,
                    "fichas": [
                        {
                            "ficha_id": it.get("fichaId") or it.get("id"),
                            "tipo_doc": it.get("ficTipodoc"),
                            "nombre": it.get("ficNombreApe"),
                        }
                        for it in exactos_activos
                    ],
                },
                duracion_ms=duracion,
                http_status=200
            )
            # Priorizar D.N.I. y luego fichaId más reciente
            exactos_activos = sorted(
                exactos_activos,
                key=lambda it: (
                    1 if "DNI" in str(it.get("ficTipodoc") or "").replace(".", "").upper() else 0,
                    int(it.get("fichaId") or it.get("id") or it.get("ficId") or 0),
                ),
                reverse=True,
            )

        return self._enriquecer_o_normalizar_item(exactos_activos[0], dni_limpio, duracion)

    def buscar_paciente_por_ficha(self, ficha_id: int) -> dict:
        """
        Busca al paciente directamente por su ID de Ficha en Geclisa.
        """
        return self.obtener_ficha_completa(ficha_id)

    def _map_search_exception_status(self, exc: Exception) -> str:
        """Mapea excepciones de red/concurrencia a códigos de estado para búsqueda clínica."""
        if isinstance(exc, GeclisaBulkheadFull):
            return "bulkhead_full"
        if isinstance(exc, requests.exceptions.Timeout):
            return "timeout"
        if "circuit breaker" in str(exc).lower():
            return "circuit_open"
        return "degraded"

    def _normalizar_item_busqueda_geclisa(self, item: dict) -> dict:
        """
        Normaliza un item devuelto por GET /api/Pacientes o GET /api/Pacientes/Patient
        sin ejecutar llamadas adicionales de cobertura (enriquecimiento diferido al importar).
        """
        raw_id = item.get("id") or item.get("fichaId") or item.get("ficId")
        ficha_id = int(raw_id) if raw_id is not None and str(raw_id).isdigit() else None
        nombre = str(item.get("nombre") or item.get("ficNombre") or "").strip()
        apellido = str(item.get("apellido") or item.get("ficApe") or item.get("ficApellido") or "").strip()
        nombre_completo = f"{apellido}, {nombre}".strip(" ,") if apellido else nombre

        dni = self._normalizar_documento_numerico(item.get("nroDoc") or item.get("ficNrodoc"))
        nro_hc = str(item.get("nroHc") or item.get("ficHistoriac") or "").strip() or None
        celular = str(item.get("celular") or item.get("ficCel") or "").strip() or None
        telefono_fijo = str(item.get("telefono") or item.get("ficTele") or "").strip() or None
        telefono = celular or telefono_fijo
        email = str(item.get("email") or item.get("ficEmail") or "").strip() or None
        fecha_nac = item.get("fechaNacimiento") or item.get("ficFechanac")
        if fecha_nac and "T" in str(fecha_nac):
            fecha_nac = str(fecha_nac).split("T")[0]
        sexo = str(item.get("sexo") or item.get("ficSexo") or "").strip() or None
        tipo_doc = str(item.get("tipoDoc") or item.get("ficTipodoc") or "").strip() or None

        return {
            "id": f"geclisa_{ficha_id}" if ficha_id else None,
            "nombre": nombre_completo or "Paciente Geclisa",
            "nombre_pila": nombre,
            "apellido": apellido,
            "dni": dni or None,
            "tipo_documento": tipo_doc,
            "nro_hc": nro_hc,
            "geclisa_ficha_id": ficha_id,
            "telefono": telefono,
            "celular": celular,
            "telefono_fijo": telefono_fijo,
            "email": email,
            "fecha_nacimiento": fecha_nac,
            "sexo": sexo,
            "obra_social": None,
            "plan_cobertura": None,
            "nro_afiliado": None,
            "direccion": None,
            "medico_cabecera": None,
            "origen": "geclisa",
            "ya_en_crm": False,
            "requiere_enriquecimiento": True,
        }

    def buscar_paciente_por_nro_hc_exacto(self, nro_hc: str, timeout: float = 4.5) -> dict:
        """
        Consulta coincidencia exacta por nroHc en Geclisa.
        Ruta: GET /api/Pacientes?nroHc={val}&PageIndex=1&PageSize=5
        Envelope real: {"data": [...], "pageIndex": int, "totalPages": int, "totalItems": int}
        """
        nro_hc_limpio = str(nro_hc or "").strip()
        if not nro_hc_limpio:
            return {"status": "ok", "items": [], "total_items": 0, "error": None}

        if self._is_circuit_open("patient_search"):
            return {"status": "circuit_open", "items": [], "total_items": 0, "error": "circuit_open"}

        url = f"{self.base_url}/api/Pacientes"
        try:
            headers = self._get_headers()
            response = self._do_request(
                "GET",
                url,
                headers=headers,
                params={"nroHc": nro_hc_limpio, "PageIndex": 1, "PageSize": 5},
                circuit_scope="patient_search",
                use_bulkhead=True,
                max_attempts=1,
                timeout=timeout,
            )
            response.raise_for_status()
            data = response.json()
            raw_items = data.get("data", []) if isinstance(data, dict) else (data if isinstance(data, list) else [])
            total_items = int(data.get("totalItems", len(raw_items))) if isinstance(data, dict) else len(raw_items)

            items = [
                self._normalizar_item_busqueda_geclisa(it)
                for it in raw_items
                if isinstance(it, dict) and it.get("pacienteHabilitado") is not False
            ]
            return {"status": "ok", "items": items, "total_items": total_items, "error": None}
        except Exception as exc:
            status = self._map_search_exception_status(exc)
            logger.warning(f"[Geclisa] Error en buscar_paciente_por_nro_hc_exacto({nro_hc_limpio}): {status} - {exc}")
            return {"status": status, "items": [], "total_items": 0, "error": str(exc)}

    def buscar_pacientes_paginado(self, query: str, page_size: int = 15, timeout: float = 4.5) -> dict:
        """
        Búsqueda paginada en Geclisa por apellido/nombre, DNI o subcadena de nroHc.
        Ruta: GET /api/Pacientes/Patient?searchString={q}&PageIndex=1&PageSize={page_size}
        Envelope real: {"data": [...], "pageIndex": int, "totalPages": int, "totalItems": int}
        """
        sanitized = " ".join(str(query or "").replace(",", " ").split()).strip()
        if not sanitized:
            return {"status": "ok", "items": [], "total_items": 0, "has_more": False, "error": None}

        if self._is_circuit_open("patient_search"):
            return {"status": "circuit_open", "items": [], "total_items": 0, "has_more": False, "error": "circuit_open"}

        url = f"{self.base_url}/api/Pacientes/Patient"
        try:
            headers = self._get_headers()
            response = self._do_request(
                "GET",
                url,
                headers=headers,
                params={"searchString": sanitized, "PageIndex": 1, "PageSize": page_size},
                circuit_scope="patient_search",
                use_bulkhead=True,
                max_attempts=1,
                timeout=timeout,
            )
            response.raise_for_status()
            data = response.json()
            raw_items = data.get("data", []) if isinstance(data, dict) else (data if isinstance(data, list) else [])
            total_items = int(data.get("totalItems", len(raw_items))) if isinstance(data, dict) else len(raw_items)

            items = [
                self._normalizar_item_busqueda_geclisa(it)
                for it in raw_items
                if isinstance(it, dict) and it.get("pacienteHabilitado") is not False
            ]
            has_more = total_items > len(raw_items)
            return {
                "status": "ok",
                "items": items,
                "total_items": total_items,
                "has_more": has_more,
                "error": None,
            }
        except Exception as exc:
            status = self._map_search_exception_status(exc)
            logger.warning(f"[Geclisa] Error en buscar_pacientes_paginado('{sanitized}'): {status} - {exc}")
            return {"status": status, "items": [], "total_items": 0, "has_more": False, "error": str(exc)}

    def buscar_prestadores(self, query: str = "") -> list:
        """
        Busca prestadores médicos en Geclisa por nombre, apellido o matrícula.
        Operación estrictamente a demanda y de lectura.
        Ruta primaria: GET /api/Prestadores/SimplePorFiltro?filtro={query}
        Fallback: GET /api/Prestadores/por-matricula-nombre?query={query}
        """
        termino = (query or "").strip()
        headers = self._get_headers()
        items = []

        try:
            # 1. Intentar con SimplePorFiltro (robusto, no falla con término vacío)
            url_simple = f"{self.base_url}/api/Prestadores/SimplePorFiltro"
            params_simple = {"filtro": termino} if termino else {}
            resp_simple = self._do_request("GET", url_simple, headers=headers, params=params_simple, timeout=10)
            
            if resp_simple.status_code == 200:
                data = resp_simple.json()
                items = data if isinstance(data, list) else data.get("data", [])

            # 2. Si no hubo resultados y hay término, intentar con por-matricula-nombre
            if not items and termino:
                url_mn = f"{self.base_url}/api/Prestadores/por-matricula-nombre"
                resp_mn = self._do_request("GET", url_mn, headers=headers, params={"query": termino}, timeout=10)
                if resp_mn.status_code == 200:
                    data_mn = resp_mn.json()
                    items = data_mn if isinstance(data_mn, list) else data_mn.get("data", [])

            # 3. Si aún no hay resultados y hay término, obtener catálogo completo y filtrar en memoria por nombre o matrícula
            if not items and termino:
                resp_all = self._do_request("GET", url_simple, headers=headers, params={}, timeout=10)
                if resp_all.status_code == 200:
                    data_all = resp_all.json()
                    items_all = data_all if isinstance(data_all, list) else data_all.get("data", [])
                    t_lower = termino.lower()
                    for item in items_all:
                        pre_nom = (item.get("preNom") or item.get("nombre") or "").strip()
                        pre_mat = str(item.get("preMatp") or item.get("matp") or "").strip()
                        if t_lower in pre_nom.lower() or (pre_mat and t_lower in pre_mat.lower()):
                            items.append(item)

            prestadores_normalizados = []
            for item in items:
                pre_id = item.get("preId") or item.get("id")
                if not pre_id:
                    continue
                
                nombre = (item.get("preNom") or item.get("nombre") or "").strip()
                matricula = str(item.get("preMatp") or item.get("matp") or "").strip()
                profesion = (item.get("profesion") or item.get("profNombre") or item.get("preEsp") or "").strip()
                
                prestadores_normalizados.append({
                    "pre_id": int(pre_id),
                    "nombre": nombre,
                    "matricula": matricula if matricula and matricula != "None" else None,
                    "especialidad": profesion if profesion else "Médico General",
                    "np_id": item.get("npId", 0),
                    "cant_max_turnos": item.get("cantMaxEntreTurPre")
                })

            # Si el usuario ingresó un término de búsqueda, garantizar que la lista devuelta contenga la coincidencia
            if termino:
                t_clean = termino.lower()
                prestadores_normalizados = [
                    p for p in prestadores_normalizados
                    if t_clean in p["nombre"].lower() or (p.get("matricula") and t_clean in str(p["matricula"]).lower())
                ]

            return prestadores_normalizados

        except Exception as e:
            logger.error(f"Error al buscar prestadores con término '{termino}': {e}")
            return []


    def obtener_prestador_por_id(self, pre_id: int) -> dict:
        """
        Obtiene los datos detallados de un prestador por su ID en Geclisa.
        Ruta: GET /api/Prestadores/por-id/{preId}
        """
        url = f"{self.base_url}/api/Prestadores/por-id/{pre_id}"
        try:
            headers = self._get_headers()
            response = self._do_request("GET", url, headers=headers, timeout=10)
            response.raise_for_status()
            data = response.json()
            if not data:
                return {"encontrado": False}
            
            item = data[0] if isinstance(data, list) and len(data) > 0 else data if isinstance(data, dict) else {}
            if not item:
                return {"encontrado": False}

            return {
                "encontrado": True,
                "pre_id": item.get("preId"),
                "nombre": (item.get("preNom") or item.get("nombre") or "").strip(),
                "matricula": str(item.get("preMatp") or item.get("matp") or "").strip(),
                "especialidad": (item.get("profesion") or item.get("preEsp") or "").strip()
            }
        except Exception as e:
            logger.error(f"Error al obtener prestador por ID {pre_id}: {e}")
            return {"encontrado": False, "error": str(e)}

    def listar_areas(self) -> list:
        """
        Obtiene el catálogo de áreas médicas de la clínica (Taxonomy).
        Ruta: GET /api/Areas/ListarAreas
        """
        url = f"{self.base_url}/api/Areas/ListarAreas"
        try:
            headers = self._get_headers()
            response = self._do_request("GET", url, headers=headers, timeout=10)
            response.raise_for_status()
            return response.json()
        except Exception as e:
            logger.error(f"Error en listar_areas: {e}")
            return []

    def buscar_turnos_disponibles(self, especialidad_id: int, rango_dias: int = 7) -> dict:
        """
        Consulta la agenda de turnos disponibles de lectura para una especialidad.
        Nota: Aunque el protocolo HTTP de este endpoint de consulta es POST,
        se trata de una operación estrictamente de lectura (no modifica datos).
        Ruta: POST /api/Cronogramas/turnos-disponibles
        """
        url = f"{self.base_url}/api/Cronogramas/turnos-disponibles"
        
        # Parámetros del filtro
        # En producción esto debería recibir parámetros flexibles
        from datetime import datetime, timedelta
        fecha_inicio = datetime.utcnow().strftime("%Y-%m-%dT00:00:00Z")
        fecha_fin = (datetime.utcnow() + timedelta(days=rango_dias)).strftime("%Y-%m-%dT23:59:59Z")
        
        payload = {
            "servId": especialidad_id,
            "fechaDesde": fecha_inicio,
            "fechaHasta": fecha_fin
        }
        
        try:
            headers = self._get_headers()
            # El endpoint de turnos-disponibles espera un JSON como payload
            response = self._do_request("POST", url, json=payload, headers=headers, timeout=10)
            response.raise_for_status()
            return response.json()
        except Exception as e:
            logger.error(f"Error al buscar turnos en Geclisa: {e}")
            return {"error": str(e)}

    def obtener_turnos_pendientes_ficha(self, ficha_id: int) -> dict:
        """
        Consulta los turnos asignados/pendientes de un paciente en Geclisa por fichaId.
        Ruta: GET /api/Turnos/pendientes/{fichaId}
        """
        if not es_ficha_geclisa_valida(ficha_id):
            return {"success": True, "turnos": [], "mensaje": "ID de ficha inválido o fuera de rango Int32."}

        url = f"{self.base_url}/api/Turnos/pendientes/{ficha_id}"
        t_start = time.time()
        try:
            headers = self._get_headers()
            response = self._do_request("GET", url, headers=headers, timeout=15)
            duracion = int((time.time() - t_start) * 1000)
            response.raise_for_status()
            res_json = response.json()
            
            # Formatear la lista de turnos según venga dict o array
            raw_turnos = res_json.get("data") if isinstance(res_json, dict) else (res_json if isinstance(res_json, list) else [])
            
            turnos_normalizados = []
            for t in raw_turnos:
                # Mapear campos exactos devueltos por Geclisa
                es_cancelado = bool(t.get("cancelado"))
                es_confirmado = bool(t.get("confirmado"))
                estado_calculado = "Cancelado" if es_cancelado else ("Confirmado" if es_confirmado else (t.get("estadoNombre") or t.get("estado") or "Pendiente"))

                especialidad_str = t.get("nombrePractica") or t.get("practica") or t.get("servicioNombre") or t.get("servNombre") or "Consulta Médica"
                profesional_str = t.get("nombrePrestador") or t.get("profNombre") or t.get("profesional") or t.get("medico")
                consultorio_str = t.get("nombreConsultorio") or t.get("consultorio") or t.get("consNombre") or "CREO Mendoza"

                turnos_normalizados.append({
                    "id": t.get("turnoId") or t.get("turId") or t.get("id"),
                    "fecha_hora": t.get("fecha") or t.get("turFechaHora") or t.get("fechaHora"),
                    "profesional_nombre": profesional_str,
                    "especialidad": especialidad_str,
                    "estado": estado_calculado,
                    "consultorio": consultorio_str,
                    "observaciones": t.get("observaciones") or t.get("turObs") or t.get("obs") or "",
                    "sobreturno": bool(t.get("esSobreturno") or t.get("sobreturno")),
                    "practica": t.get("practica") or t.get("nombrePractica") or "",
                    "obra_social_plan": t.get("osPlan") or "",
                    "raw": t
                })
                
            log_event(
                nivel="INFO",
                modulo="GECLISA",
                accion="TURNOS_PENDIENTES_FICHA",
                mensaje=f"Consultados {len(turnos_normalizados)} turnos pendientes para fichaId {ficha_id}",
                detalles={"ficha_id": ficha_id, "cantidad": len(turnos_normalizados)},
                duracion_ms=duracion,
                http_status=response.status_code
            )
            return {"success": True, "turnos": turnos_normalizados, "raw": res_json}
        except Exception as e:
            duracion = int((time.time() - t_start) * 1000)
            logger.error(f"Error consultando turnos pendientes en Geclisa para fichaId {ficha_id}: {e}")
            log_event(
                nivel="ERROR",
                modulo="GECLISA",
                accion="TURNOS_PENDIENTES_FICHA_ERROR",
                mensaje=f"Error consultando turnos pendientes: {e}",
                detalles={"ficha_id": ficha_id, "error": str(e)},
                duracion_ms=duracion
            )
            return {"success": False, "turnos": [], "error": str(e)}

    def obtener_servicios(self) -> list:
        """
        Retorna el catálogo completo oficial de servicios médicos en Geclisa.
        Ruta: GET /api/Turnos/asistente/servicios
        """
        ahora = time.time()
        if hasattr(self, "_servicios_cache") and self._servicios_cache and ahora < getattr(self, "_servicios_cache_exp", 0):
            return self._servicios_cache

        url = f"{self.base_url}/api/Turnos/asistente/servicios"
        try:
            headers = self._get_headers()
            res = self._do_request("GET", url, headers=headers, timeout=10)
            res.raise_for_status()
            data = res.json()
            items = data if isinstance(data, list) else (data.get("data", []) if isinstance(data, dict) else [])
            servicios_nom = []
            for s in items:
                nombre = (s.get("nombre") or "").strip()
                if nombre and nombre not in servicios_nom:
                    servicios_nom.append(nombre)
            if not servicios_nom:
                servicios_nom = ["ASESORAMIENTO", "CIRUGIA", "CONSULTAS", "ESTUDIOS VARIOS", "ANESTESISTAS", "ESPECIALES", "ESTETICA", "INVESTIGACION"]
            self._servicios_cache = sorted(servicios_nom)
            self._servicios_cache_exp = ahora + 3600
            return self._servicios_cache
        except Exception as e:
            logger.warning(f"Error obteniendo servicios de asistente en Geclisa: {e}")
            return ["ASESORAMIENTO", "CIRUGIA", "CONSULTAS", "ESTUDIOS VARIOS", "ANESTESISTAS", "ESPECIALES", "ESTETICA", "INVESTIGACION"]

    def obtener_turno_por_id(self, turno_id: int) -> dict:
        """
        Obtiene el detalle completo de un turno específico en Geclisa.
        Ruta: GET /api/Turnos/{turnoId}
        """
        url = f"{self.base_url}/api/Turnos/{turno_id}"
        try:
            headers = self._get_headers()
            res = self._do_request("GET", url, headers=headers, timeout=8)
            if res.status_code == 200:
                return res.json()
            return {}
        except Exception as e:
            logger.debug(f"Error consultando detalle de turno #{turno_id}: {e}")
            return {}

    def obtener_agenda_prestador(self, pre_id: int, fecha_iso: str, raise_on_error: bool = False) -> list:
        """
        Obtiene la agenda de turnos asignados a un prestador específico para una fecha determinada,
        enriqueciendo concurrentemente cada turno con su estado real de sala de espera y atención médica.
        Ruta: GET /api/Turnos/prestador/{preId}?fechaDesde={fecha_iso}T00:00:00
        """
        token = self._obtener_token()
        from datetime import datetime
        from concurrent.futures import ThreadPoolExecutor, as_completed

        fecha_limpia = fecha_iso.split("T")[0] if fecha_iso else datetime.now().strftime("%Y-%m-%d")
        url = f"{self.base_url}/api/Turnos/prestador/{pre_id}?fechaDesde={fecha_limpia}T00:00:00"
        headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
        
        t_start = time.time()
        try:
            res = self._do_request("GET", url, headers=headers, timeout=15)
            duracion = int((time.time() - t_start) * 1000)
            res.raise_for_status()
            data = res.json()
            items = data if isinstance(data, list) else data.get("data", []) if isinstance(data, dict) else []
            
            # 1. Filtrar solo los turnos que correspondan al día solicitado
            items_del_dia = []
            for t in items:
                fecha_tur = t.get("fecha") or ""
                if fecha_limpia and fecha_tur and not fecha_tur.startswith(fecha_limpia):
                    continue
                items_del_dia.append(t)

            # 2. Enriquecimiento concurrente: consultar /api/Turnos/{id} para obtener turFechaAtendido, turFechaEspera y nomNombre
            detalles_map = {}
            if items_del_dia:
                tids = [t.get("turnoId") or t.get("id") for t in items_del_dia if (t.get("turnoId") or t.get("id"))]
                if tids:
                    with ThreadPoolExecutor(max_workers=min(6, len(tids))) as executor:
                        future_to_tid = {executor.submit(self.obtener_turno_por_id, tid): tid for tid in tids}
                        for future in as_completed(future_to_tid):
                            tid = future_to_tid[future]
                            try:
                                det = future.result()
                                if det:
                                    detalles_map[tid] = det
                            except Exception:
                                pass

            # 3. Mapear y normalizar turnos con estados exactos
            turnos_normalizados = []
            for t in items_del_dia:
                t_id = t.get("turnoId") or t.get("id")
                det = detalles_map.get(t_id, {})
                fecha_tur = t.get("fecha") or ""

                cancelado = bool(t.get("cancelado") or det.get("cancelado"))
                # En Geclisa la atención se registra en turFechaAtendido / turHoraAtendido
                asistio = bool(t.get("asistio") or det.get("turFechaAtendido") or det.get("turHoraAtendido"))
                # La espera / recepción se registra en turFechaEspera / turHoraEspera
                en_espera = bool(t.get("enEspera") or det.get("turFechaEspera") or det.get("turHoraEspera"))
                confirmado = bool(t.get("confirmado") or det.get("confirmado"))
                
                if cancelado:
                    estado_key = "cancelado"
                    estado_label = "Cancelado"
                elif asistio:
                    estado_key = "atendido"
                    estado_label = "Atendido"
                elif en_espera:
                    estado_key = "ingresado"
                    estado_label = "Ingresado"
                elif confirmado:
                    estado_key = "confirmado"
                    estado_label = "Confirmado"
                else:
                    estado_key = "reservado"
                    estado_label = "Reservado"
                    
                # Extraer hora HH:mm
                hora_str = ""
                if det.get("turHoraIncio"):
                    hora_str = str(det.get("turHoraIncio")).strip()
                elif fecha_tur and "T" in fecha_tur:
                    hora_str = fecha_tur.split("T")[1][:5]
                elif t.get("hsIni"):
                    h = str(t.get("hsIni")).zfill(4)
                    hora_str = f"{h[:2]}:{h[2:]}"

                # Extraer práctica o estudio médico (nomNombre es el más fidedigno en el detalle)
                practica_str = (
                    det.get("nomNombre")
                    or det.get("nombrePractica")
                    or t.get("nombrePractica")
                    or t.get("practica")
                    or t.get("nomNombre")
                    or ""
                ).strip()
                if not practica_str:
                    nom_cod = (det.get("nomCodigo") or t.get("nomCod") or "").strip()
                    if nom_cod:
                        practica_str = f"Práctica {nom_cod}"
                    else:
                        practica_str = det.get("servNombre") or t.get("servicioNombre") or "Consulta Médica"

                # Desglosar consultorio, servicio y ubicación oficiales de Geclisa
                raw_cons = (
                    det.get("consNombre")
                    or t.get("nombreConsultorio")
                    or t.get("consultorio")
                    or "MENDOZA"
                ).strip()

                ubic_id = det.get("ubicId")
                ubic_id_raw = ubic_id
                ubic_nombre = (det.get("ubicNombre") or "").strip()
                ubicacion_raw = ubic_nombre or None
                consultorio_raw = (
                    det.get("consNombre")
                    or t.get("nombreConsultorio")
                    or t.get("consultorio")
                    or ""
                ).strip() or None
                if not ubic_nombre:
                    if "Mitre 540" in raw_cons or "MENDOZA" in raw_cons.upper():
                        ubic_id = ubic_id or 3
                        ubic_nombre = "Mitre 540 - Ciudad de Mendoza"
                    elif "Mitre 538" in raw_cons or "3er Piso" in raw_cons or "ESTUDIOS" in raw_cons.upper():
                        ubic_id = ubic_id or 6
                        ubic_nombre = "Mitre 538 3er Piso Dpto 4 - Ciudad de Mendoza"
                    elif "Roca" in raw_cons:
                        ubic_id = ubic_id or 4
                        ubic_nombre = "Roca 71 - Luján de Cuyo"
                    elif "Boedo" in raw_cons or "LUJAN" in raw_cons.upper():
                        ubic_id = ubic_id or 7
                        ubic_nombre = "Boedo 2879 Oficina Q (portero 18) - Lujan de Cuyo"
                    else:
                        ubic_id = ubic_id or 3
                        ubic_nombre = "Mitre 540 - Ciudad de Mendoza"

                consultorio_str = raw_cons
                ubicacion_str = ubic_nombre
                serv_id = det.get("servId")
                servicio_raw = (det.get("servNombre") or t.get("servicioNombre") or t.get("servicio") or "").strip() or None
                serv_nombre = (servicio_raw or "CONSULTAS").upper()

                # Datos del paciente combinados
                dni_val = str(det.get("pacNroDoc") or t.get("nroDoc") or "").strip() or None
                celular_raw = det.get("pacCelular") or t.get("celular") or None
                tel_val = det.get("pacTelefono") or celular_raw or t.get("telefono")
                fecha_atendido_val = det.get("turFechaAtendido") or det.get("turHoraAtendido") or None
                email_val = det.get("pacEmail") or t.get("email")
                os_plan_val = t.get("osPlan") or (f"{det.get('osNombre', '')} {det.get('planNombre', '')}".strip() if det.get('osNombre') else "Particular")
                obs_val = (det.get("turObs") or t.get("observaciones") or "").strip()
                
                turnos_normalizados.append({
                    "turno_id": t_id,
                    "fecha_hora": fecha_tur,
                    "hora": hora_str or "00:00",
                    "paciente": t.get("paciente") or (f"{det.get('pacApe', '')} {det.get('pacNombre', '')}".strip() if det.get("pacApe") else f"Paciente #{t.get('fichaId')}"),
                    "ficha_id": t.get("fichaId") or det.get("pacFichaId"),
                    "dni": dni_val,
                    "telefono": tel_val,
                    "celular_raw": celular_raw,
                    "email": email_val,
                    "obra_social": os_plan_val or "Particular",
                    "servicio": serv_nombre,
                    "servicio_id": serv_id,
                    "servicio_nombre": serv_nombre,
                    "servicio_raw": servicio_raw,
                    "practica": practica_str,
                    "consultorio": consultorio_str,
                    "consultorio_id": det.get("consId"),
                    "consultorio_nombre": consultorio_str,
                    "consultorio_raw": consultorio_raw,
                    "ubicacion": ubicacion_str,
                    "ubicacion_id": ubic_id,
                    "ubicacion_id_raw": ubic_id_raw,
                    "ubicacion_nombre": ubicacion_str,
                    "ubicacion_raw": ubicacion_raw,
                    "fecha_atendido": fecha_atendido_val,
                    "sala_id": det.get("salaId"),
                    "sala_nombre": det.get("salaNombre"),
                    "prestador_id": t.get("preId") or det.get("preId") or pre_id,
                    "prestador_nombre": t.get("nombrePrestador") or det.get("preNombre") or "",
                    "observaciones": obs_val,
                    "es_sobreturno": bool(t.get("esSobreturno") or det.get("turEsSobreTurno")),
                    "estado_key": estado_key,
                    "estado_label": estado_label,
                    "confirmado": confirmado,
                    "en_espera": en_espera,
                    "asistio": asistio,
                    "cancelado": cancelado,
                    "raw": t,
                    "detalle_geclisa": det
                })
                
            turnos_normalizados.sort(key=lambda x: x.get("hora") or "00:00")
            return turnos_normalizados
        except Exception as e:
            logger.error(f"Error al obtener agenda para prestador #{pre_id} en fecha {fecha_iso}: {e}")
            if raise_on_error:
                raise
            return []

    def obtener_agenda_global(self, fecha_iso: str, raise_on_error: bool = False) -> list:
        """
        Consulta en paralelo la agenda de los prestadores activos de la clínica
        para consolidar la vista global del día.
        """
        from concurrent.futures import ThreadPoolExecutor, as_completed
        prestadores = self.buscar_prestadores("")
        if not prestadores:
            prestadores = [
                {"pre_id": 969, "nombre": "ASESORAMIENTO"},
                {"pre_id": 961, "nombre": "BONANNO, PABLO ANTONIO"},
                {"pre_id": 945, "nombre": "GRAS, HERNAN"},
                {"pre_id": 1025, "nombre": "GRAS, HERNAN (Cirugía)"},
                {"pre_id": 1067, "nombre": "ABRAHAM, GABRIELA"},
                {"pre_id": 2084, "nombre": "ASESORAMIENTO LUJAN"},
                {"pre_id": 2090, "nombre": "TECNICO OFTALMOLOGO"},
            ]
        
        all_turnos = []
        def _es_prestador_asistencial(p: dict) -> bool:
            nombre = str(p.get("nombre") or "").upper().strip()
            if not nombre:
                return False
            excluir_prefix = ("A RECEPCION", "ARCHIVADO", "ADMINISTRACION", "SECRETARIA", "SISTEMAS", "MANTENIMIENTO", "PRUEBA")
            if any(nombre.startswith(pref) for pref in excluir_prefix):
                return False
            if "ARCHIVAD" in nombre or "NO USAR" in nombre:
                return False
            return True

        prestadores_a_consultar = [p for p in prestadores if _es_prestador_asistencial(p)] or prestadores

        with ThreadPoolExecutor(max_workers=16) as executor:
            future_to_pre = {
                executor.submit(self.obtener_agenda_prestador, p.get("pre_id"), fecha_iso, raise_on_error): p
                for p in prestadores_a_consultar if p.get("pre_id")
            }
            for future in as_completed(future_to_pre):
                try:
                    res_turnos = future.result()
                    if res_turnos:
                        all_turnos.extend(res_turnos)
                except Exception as e:
                    logger.warning(f"Error consultando turnos para prestador en agenda global: {e}")
                    if raise_on_error:
                        raise
                    
        # Eliminar duplicados por turno_id y ordenar cronológicamente
        seen_ids = set()
        unique_turnos = []
        for t in all_turnos:
            t_id = t.get("turno_id")
            if t_id and t_id not in seen_ids:
                seen_ids.add(t_id)
                unique_turnos.append(t)
            elif not t_id:
                unique_turnos.append(t)
                
        unique_turnos.sort(key=lambda x: x.get("hora") or "00:00")
        return unique_turnos

    def cambiar_estado_turno(
        self,
        turno_id: int,
        nuevo_estado: str,
        canal: int = 7,
        motivo_id: int = 1,
        obs: Optional[str] = None
    ) -> dict:
        """
        Cambia el estado de un turno en Geclisa:
        - 'confirmado': POST /api/Turnos/{turnoId}/confirmar?canal={canal}
        - 'reservado': POST /api/Turnos/{turnoId}/cancelar-confirmacion
        - 'ingresado': POST /api/Turnos/NumeroRecepcion (salaId)
        - 'atendido': PUT /api/Turnos/marcar-atendido/{turnoId} (con auto-espera si Geclisa lo exige)
        - 'cancelado': POST /api/Turnos/{turnoId}/cancelar?mctId={motivo_id}
        """
        token = self._obtener_token()
        headers = {"Authorization": f"Bearer {token}", "Accept": "application/json", "Content-Type": "application/json"}
        estado = nuevo_estado.lower().strip()
        t_start = time.time()
        
        try:
            if estado == "confirmado":
                url = f"{self.base_url}/api/Turnos/{turno_id}/confirmar?canal={canal}"
                res = self._do_request("POST", url, headers=headers, timeout=15)
                res.raise_for_status()
                return {"success": True, "estado": "confirmado", "mensaje": "Turno confirmado en Geclisa."}
                
            elif estado == "reservado":
                url = f"{self.base_url}/api/Turnos/{turno_id}/cancelar-confirmacion"
                res = self._do_request("POST", url, headers=headers, timeout=15)
                res.raise_for_status()
                return {"success": True, "estado": "reservado", "mensaje": "Confirmación cancelada. Turno en estado Reservado."}
                
            elif estado == "ingresado":
                sala_id = 1
                try:
                    det = self.obtener_turno_por_id(turno_id)
                    if det.get("salaId"):
                        sala_id = int(det["salaId"])
                except Exception:
                    pass

                url = f"{self.base_url}/api/Turnos/NumeroRecepcion"
                payload = {
                    "salaId": sala_id,
                    "turnoId": int(turno_id),
                    "motivo": 1000
                }
                res = self._do_request("POST", url, headers=headers, json=payload, timeout=15)
                res.raise_for_status()
                return {"success": True, "estado": "ingresado", "mensaje": "Paciente ingresado a Sala de Espera en Geclisa."}
                
            elif estado == "atendido":
                url = f"{self.base_url}/api/Turnos/marcar-atendido/{turno_id}"
                res = self._do_request("PUT", url, headers=headers, timeout=15)
                
                # Si Geclisa rechaza porque el turno debe estar en espera primero, auto-ingresar a sala y reintentar
                if res.status_code == 400 and "en espera" in res.text.lower():
                    sala_id = 1
                    try:
                        det = self.obtener_turno_por_id(turno_id)
                        if det.get("salaId"):
                            sala_id = int(det["salaId"])
                    except Exception:
                        pass
                    recep_url = f"{self.base_url}/api/Turnos/NumeroRecepcion"
                    self._do_request("POST", recep_url, headers=headers, json={"salaId": sala_id, "turnoId": int(turno_id), "motivo": 1000}, timeout=10)
                    # Reintentar marcar atendido
                    res = self._do_request("PUT", url, headers=headers, timeout=15)

                if res.status_code == 400:
                    err_msg = res.json().get("error", [res.text])[0] if isinstance(res.json().get("error"), list) else res.text
                    return {"success": False, "error": f"Geclisa: {err_msg}"}

                res.raise_for_status()
                return {"success": True, "estado": "atendido", "mensaje": "Turno marcado como Atendido en Geclisa."}
                
            elif estado == "cancelado":
                url = f"{self.base_url}/api/Turnos/{turno_id}/cancelar?mctId={motivo_id}&forceDelete=false"
                res = self._do_request("POST", url, headers=headers, timeout=15)
                res.raise_for_status()
                return {"success": True, "estado": "cancelado", "mensaje": "Turno cancelado en Geclisa."}
                
            else:
                return {"success": False, "error": f"Estado '{nuevo_estado}' no reconocido."}
        except Exception as e:
            duracion = int((time.time() - t_start) * 1000)
            logger.error(f"Error cambiando estado de turno #{turno_id} a '{nuevo_estado}': {e}")
            return {"success": False, "error": str(e)}

    # ====================================================================
    # MÉTODOS DE NOMENCLADOR Y VALORIZACIÓN (PRESUPUESTOS)
    # ====================================================================

    def obtener_tipos_nomenclador(self) -> list:
        """
        Consulta los tipos de nomenclador disponibles en Geclisa (Prestaciones Médicas, Bioquímicas, NBU, Creo).
        Ruta: GET /api/Nomenclador/tipos
        """
        url = f"{self.base_url}/api/Nomenclador/tipos"
        try:
            headers = self._get_headers()
            response = self._do_request("GET", url, headers=headers, timeout=10)
            response.raise_for_status()
            return response.json()
        except Exception as e:
            logger.error(f"Error al obtener tipos de nomenclador en Geclisa: {e}")
            return []

    def buscar_practicas_geclisa(self, search_string: str = "", nom_id: int = None) -> list:
        """
        Busca prácticas en el Nomenclador de Geclisa por código o texto descriptivo.
        Ruta: GET /api/Nomenclador/practicaByTipo
        """
        url = f"{self.base_url}/api/Nomenclador/practicaByTipo"
        params = {}
        if search_string:
            params["searchString"] = search_string.strip()
        if nom_id:
            params["nomId"] = nom_id

        try:
            headers = self._get_headers()
            response = self._do_request("GET", url, params=params, headers=headers, timeout=12)
            response.raise_for_status()
            data = response.json()
            if isinstance(data, dict):
                return data.get("data", [])
            elif isinstance(data, list):
                return data
            return []
        except Exception as e:
            logger.error(f"Error al buscar prácticas en Nomenclador Geclisa: {e}")
            return []

    def obtener_conceptos_practica(self, nom_cod: str, nom_id: int, serv_id: int = 1, area: str = "A") -> list:
        """
        Consulta los conceptos de desglose (honorarios, gastos, etc.) de una práctica.
        Ruta: GET /api/Nomenclador/practica/conceptos
        """
        url = f"{self.base_url}/api/Nomenclador/practica/conceptos"
        params = {
            "nomCod": nom_cod,
            "nomId": nom_id,
            "servId": serv_id,
            "area": area
        }
        try:
            headers = self._get_headers()
            response = self._do_request("GET", url, params=params, headers=headers, timeout=10)
            if response.status_code == 200:
                return response.json()
            return []
        except Exception as e:
            logger.error(f"Error al obtener conceptos de práctica {nom_cod}: {e}")
            return []

    def valorizar_practica_particular(
        self,
        nom_id: int,
        nom_cod: str,
        os_id: int = 8118,
        plan_id: int = 215,
        cantidad: int = 1,
        area: str = "A"
    ) -> dict:
        """
        Calcula el valor vigente oficial de una práctica médica en Geclisa para la Obra Social PARTICULAR.
        Ruta: POST /api/Presupuestos/valorizar-practica
        """
        url = f"{self.base_url}/api/Presupuestos/valorizar-practica"
        payload = {
            "presPacienteEncaId": 1, # ID de cabecera de referencia para pa_ValorizaModulo
            "cantidad": cantidad,
            "nomId": nom_id,
            "nomCod": str(nom_cod),
            "osId": os_id,
            "planId": plan_id,
            "prestadores": [],
            "area": area
        }
        try:
            headers = self._get_headers()
            response = self._do_request("POST", url, json=payload, headers=headers, timeout=10)
            if response.status_code == 200:
                data = response.json()
                total = data.get("total") or data.get("totalUnitario") or 0.0
                return {
                    "exito": True,
                    "total": float(total),
                    "coseguro_neto": float(data.get("coseguroNeto") or 0.0),
                    "coseguro_iva": float(data.get("coseguroIva") or 0.0),
                    "iva_porc": float(data.get("ivaPorc") or 0.0),
                    "honorarios": float(data.get("coseguroNetoHonorarios") or 0.0),
                    "gastos": float(data.get("coseguroNetoGastos") or 0.0),
                    "raw": data
                }
            else:
                err_data = response.json() if response.text else {}
                err_msg = err_data.get("error", [f"HTTP {response.status_code}"])[0] if isinstance(err_data.get("error"), list) else str(err_data)
                return {
                    "exito": False,
                    "total": 0.0,
                    "mensaje": f"No valorizado en Geclisa: {err_msg}"
                }
        except Exception as e:
            logger.error(f"Error al valorizar práctica {nom_cod} en Geclisa: {e}")
            return {
                "exito": False,
                "total": 0.0,
                "mensaje": str(e)
            }

    # ====================================================================
    # HISTORIA CLÍNICA (LECTURA ON-DEMAND)
    # ====================================================================

    def obtener_historia_clinica_resumen(self, ficha_id: int) -> dict:
        """
        Consulta en vivo el resumen de Historia Clínica de un paciente en Geclisa.
        Ruta: GET /api/HistoriaClinicaResumen/{pacienteId}
        """
        if not ficha_id:
            return {"encontrado": False, "mensaje": "Ficha ID no proporcionada."}

        url = f"{self.base_url}/api/HistoriaClinicaResumen/{ficha_id}"
        try:
            headers = self._get_headers()
            response = self._do_request("GET", url, headers=headers, timeout=12)
            
            if response.status_code == 404:
                return {
                    "encontrado": False,
                    "mensaje": f"No se encontró historia clínica para la Ficha #{ficha_id} en Geclisa."
                }
                
            response.raise_for_status()
            data = response.json()
            
            # Normalizar evoluciones recientes
            raw_evoluciones = data.get("evolucionesRecientes") or []
            evoluciones_normalizadas = []
            for ev in raw_evoluciones:
                evoluciones_normalizadas.append({
                    "hc_id": ev.get("hcId"),
                    "fecha": ev.get("fecha") or "",
                    "fecha_hora": ev.get("fechaDateTime") or "",
                    "hora": ev.get("hora") or "",
                    "prestador": (ev.get("prestador") or "").strip(),
                    "especialidad": (ev.get("especialidad") or "").strip(),
                    "area": ev.get("area") or "",
                    "texto": (ev.get("texto") or "").strip(),
                    "nombre_plantilla": (ev.get("nombrePlantilla") or "").strip()
                })

            return {
                "encontrado": True,
                "ficha_id": ficha_id,
                "fecha_generacion": data.get("fechaGeneracion"),
                "evoluciones_recientes": evoluciones_normalizadas,
                "total_evoluciones": len(evoluciones_normalizadas),
                "raw": data
            }

        except Exception as e:
            logger.error(f"Error al consultar HistoriaClinicaResumen para ficha {ficha_id}: {e}")
            return {
                "encontrado": False,
                "error": str(e),
                "mensaje": f"No se pudo consultar la historia clínica en Geclisa: {str(e)}"
            }

    def grabar_texto_libre_hc(
        self,
        ficha_id: int,
        evolucion: str,
        fecha_evolucion: Optional[str] = None,
        hora_evolucion: Optional[str] = None,
        hc_id: Optional[int] = None,
        me_id: Optional[int] = None,
        pre_id: Optional[int] = None,
        esp_id: Optional[int] = None,
        tev_cod: str = "HC",
        token_override: Optional[str] = None,
        exclude_hc_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """
        Inserta o actualiza una evolución clínica de texto libre estructurado en Geclisa.
        Ruta: POST /api/Pantallas/texto-libre/{tevCod}
        - tev_cod: 'HC' (Historia Clínica), '4' (Evolución), etc.
        - Si hc_id es None o 0: Se inserta un nuevo registro y Geclisa asigna el próximo hcId.
        - Si hc_id > 0: Geclisa actualiza la evolución existente.
        """
        clean_override = (token_override or "").strip()
        used_physician_token = bool(clean_override)
        token = clean_override or self._obtener_token()
        url = f"{self.base_url}/api/Pantallas/texto-libre/{tev_cod}"
        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Accept": "application/json"
        }

        from datetime import datetime, timezone, timedelta
        tz_mza = timezone(timedelta(hours=-3))
        now_mza = datetime.now(tz_mza)

        # Geclisa en .NET concatena fechaEvolucion + horaEvolucion directamente para DateTime.Parse.
        # Debe asegurarse un espacio intermedio ('YYYY-MM-DD ' + 'HH:MM') para evitar errores de parseo.
        fecha_raw = (fecha_evolucion or now_mza.strftime("%Y-%m-%d")).strip()
        fecha_str = f"{fecha_raw} "
        hora_str = (hora_evolucion or now_mza.strftime("%H:%M")).strip()

        target_hc_id = int(hc_id) if (hc_id and int(hc_id) > 0) else None

        # En Geclisa DTO, meId y preId son enteros requeridos no nulos (int32).
        # Si no se proveen, deben enviarse como 0 en lugar de null.
        payload = {
            "fichaId": int(ficha_id),
            "meId": int(me_id) if me_id else 0,
            "preId": int(pre_id) if pre_id else 0,
            "espId": int(esp_id) if esp_id else None,
            "hcId": target_hc_id,
            "fechaEvolucion": fecha_str,
            "horaEvolucion": hora_str,
            "evolucion": evolucion,
            "apdId": None,
            "nivelPrivacidad": None,
            "esNutricionista": False,
            "esEvolucionAsistida": False
        }

        t_start = time.time()
        try:
            resp = self._do_request("POST", url, headers=headers, json=payload, timeout=20)
            duracion = int((time.time() - t_start) * 1000)

            if resp.status_code >= 400:
                err_body = resp.text
                logger.error(f"Error Geclisa grabar_texto_libre_hc ({resp.status_code}): {err_body}")
                return {
                    "success": False,
                    "status_code": resp.status_code,
                    "error": f"Error Geclisa HTTP {resp.status_code}: {err_body}"
                }

            res_data = None
            try:
                res_data = resp.json()
            except Exception:
                res_data = {"raw": resp.text}

            assigned_hc_id = None
            if isinstance(res_data, int):
                assigned_hc_id = res_data
            elif isinstance(res_data, str) and res_data.strip().isdigit():
                assigned_hc_id = int(res_data.strip())
            elif isinstance(res_data, dict):
                assigned_hc_id = res_data.get("hcId") or res_data.get("id") or target_hc_id

            if not assigned_hc_id and resp.text and resp.text.strip().isdigit():
                assigned_hc_id = int(resp.text.strip())

            # Si era nuevo y no vino el hcId en la respuesta, intentar rescate seguro por coincidencia de contenido
            if not assigned_hc_id and not target_hc_id:
                try:
                    resumen = self.obtener_historia_clinica_resumen(int(ficha_id))
                    if resumen and resumen.get("encontrado"):
                        evs = resumen.get("evoluciones_recientes") or []
                        probe = " ".join((evolucion or "").split())[:60].lower()
                        excl_int = int(exclude_hc_id) if (exclude_hc_id and int(exclude_hc_id) > 0) else None
                        for ev in evs:
                            cand_id = ev.get("hc_id")
                            if not cand_id:
                                continue
                            if excl_int is not None and int(cand_id) == excl_int:
                                continue
                            cand_text = " ".join(str(ev.get("evolucion") or ev.get("texto") or "").split()).lower()
                            if probe and cand_text and probe in cand_text:
                                assigned_hc_id = cand_id
                                break
                except Exception as ex_rec:
                    logger.warning(f"No se pudo recuperar hcId de evoluciones recientes: {ex_rec}")

            log_event(
                nivel="INFO",
                modulo="GECLISA",
                accion="GRABAR_TEXTO_LIBRE_HC",
                mensaje=f"Evolución grabada en Geclisa para ficha #{ficha_id} (hcId asignado: {assigned_hc_id})",
                detalles={"hc_id": assigned_hc_id, "tev_cod": tev_cod, "used_physician_token": used_physician_token},
                duracion_ms=duracion,
                http_status=resp.status_code
            )

            return {
                "success": True,
                "hc_id": assigned_hc_id,
                "used_physician_token": used_physician_token,
                "data": res_data
            }

        except Exception as e:
            duracion = int((time.time() - t_start) * 1000)
            logger.error(f"Excepción en grabar_texto_libre_hc para ficha {ficha_id}: {e}")
            return {
                "success": False,
                "error": str(e)
            }

    def eliminar_hc(
        self,
        hc_id: int,
        token_override: Optional[str] = None,
        allow_technical_fallback: bool = True,
    ) -> Dict[str, Any]:
        """
        Elimina una evolución en Geclisa.
        Ruta: DELETE /api/HistoriaClinica/eliminar-hc/{hcId}
        """
        if not hc_id or int(hc_id) <= 0:
            return {"success": False, "error": "hcId inválido"}
        clean_override = (token_override or "").strip()
        used_physician_token = bool(clean_override)
        if clean_override:
            token = clean_override
        elif allow_technical_fallback:
            token = self._obtener_token()
        else:
            return {"success": False, "error": "Se requiere sesión médica activa en Geclisa para eliminar la evolución previa."}
        url = f"{self.base_url}/api/HistoriaClinica/eliminar-hc/{hc_id}"
        headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/json"
        }
        t_start = time.time()
        try:
            resp = self._do_request("DELETE", url, headers=headers, timeout=15, allow_retry=False)
            duracion = int((time.time() - t_start) * 1000)
            if resp.status_code >= 400:
                return {
                    "success": False,
                    "status_code": resp.status_code,
                    "used_physician_token": used_physician_token,
                    "error": resp.text,
                }

            res_data = None
            try:
                res_data = resp.json()
            except Exception:
                res_data = resp.text

            return {"success": True, "hc_id": hc_id, "used_physician_token": used_physician_token, "data": res_data}
        except Exception as e:
            return {"success": False, "used_physician_token": used_physician_token, "error": str(e)}

    def validar_editar_eliminar_hc(self, hc_id: int, token_override: Optional[str] = None) -> Dict[str, Any]:
        """
        Consulta si una evolución en Geclisa puede ser editada o eliminada según las reglas de negocio.
        Ruta: GET /api/HistoriaClinica/validar-editar-eliminar-hc/{hcId}
        """
        if not hc_id or int(hc_id) <= 0:
            return {"permitido": True, "mensaje": "Registro nuevo sin sincronizar previo"}
        clean_override = (token_override or "").strip()
        token = clean_override or self._obtener_token()
        url = f"{self.base_url}/api/HistoriaClinica/validar-editar-eliminar-hc/{hc_id}"
        headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/json"
        }
        try:
            resp = self._do_request("GET", url, headers=headers, timeout=10)
            if resp.status_code == 200:
                try:
                    data = resp.json()
                    if isinstance(data, bool):
                        return {"permitido": data, "data": data}
                    elif isinstance(data, dict):
                        permitido = data.get("puedeEditar", True) and data.get("puedeEliminar", True)
                        return {"permitido": permitido, "data": data}
                    return {"permitido": True, "data": data}
                except Exception:
                    return {"permitido": True, "raw": resp.text}
            elif resp.status_code == 404:
                return {"permitido": False, "motivo": "Evolución no encontrada en Geclisa (posiblemente eliminada externamente)."}
            else:
                return {"permitido": False, "motivo": f"Validación de Geclisa rechazó acción (HTTP {resp.status_code})"}
        except Exception as e:
            logger.warning(f"Error consultando validar_editar_eliminar_hc para hcId {hc_id}: {e}")
            return {"permitido": True, "advertencia": str(e)}

    def obtener_detalle_hc(self, hc_id: int) -> Dict[str, Any]:
        """
        Consulta el detalle de una evolución clínica en Geclisa por su hcId.
        Ruta: GET /api/Pantallas/historia-clinica/{hcId}
        """
        if not hc_id:
            return {"encontrado": False, "mensaje": "hcId no especificado"}
        token = self._obtener_token()
        url = f"{self.base_url}/api/Pantallas/historia-clinica/{hc_id}"
        headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/json"
        }
        try:
            resp = self._do_request("GET", url, headers=headers, timeout=10)
            if resp.status_code == 200:
                return {"encontrado": True, "data": resp.json()}
            elif resp.status_code == 404:
                return {"encontrado": False, "mensaje": "Evolución no encontrada en Geclisa"}
            else:
                return {"encontrado": False, "status_code": resp.status_code, "error": resp.text}
        except Exception as e:
            return {"encontrado": False, "error": str(e)}

    def obtener_indicaciones_medicas(self, ficha_id: int) -> dict:
        """
        Consulta en vivo todas las indicaciones médicas, protocolos de medicación y recetas
        asociadas a la ficha del paciente en Geclisa.
        Operación 100% de lectura (no escribe nada en Geclisa).
        """
        if not es_ficha_geclisa_valida(ficha_id):
            return {"encontrado": False, "indicaciones": [], "mensaje": "Ficha ID inválida o fuera de rango Int32."}

        indicaciones_unificadas = []
        headers = self._get_headers()

        # 1. Consultar Indicaciones Médicas directas por Ficha
        try:
            url_ind = f"{self.base_url}/api/IndicacionesMedicas/ficha"
            resp_ind = self._do_request("POST", url_ind, headers=headers, json={"id": ficha_id}, timeout=10)
            if resp_ind.status_code == 200:
                raw_ind = resp_ind.json()
                items_ind = raw_ind if isinstance(raw_ind, list) else []
                for item in items_ind:
                    indicaciones_unificadas.append({
                        "id": item.get("imId") or item.get("id"),
                        "tipo": "INDICACION",
                        "tipo_label": "Indicación Médica",
                        "fecha": item.get("fecha") or item.get("imFecha") or "",
                        "hora": item.get("hora") or "",
                        "prestador": (item.get("prestador") or item.get("preNom") or "").strip(),
                        "especialidad": (item.get("especialidad") or item.get("profNombre") or "").strip(),
                        "titulo": item.get("imTitulo") or item.get("titulo") or "Indicación Clínica",
                        "texto": (item.get("imTexto") or item.get("texto") or "").strip(),
                        "plantilla": item.get("pimNombre") or ""
                    })
        except Exception as e_ind:
            logger.warning(f"Aviso al consultar IndicacionesMedicas/ficha para {ficha_id}: {e_ind}")

        # 2. Consultar Protocolos / Plantillas de Medicación desde HistoriaClinicaResumen
        try:
            url_hc = f"{self.base_url}/api/HistoriaClinicaResumen/{ficha_id}"
            resp_hc = self._do_request("GET", url_hc, headers=headers, timeout=10)
            if resp_hc.status_code == 200:
                data_hc = resp_hc.json()
                
                # Protocolos de medicación y esquemas
                protocolos = data_hc.get("protocolosQuirurgicosAnestesicos") or []
                for prot in protocolos:
                    titulo = prot.get("nombrePlantilla") or "Protocolo de Medicación"
                    indicaciones_unificadas.append({
                        "id": prot.get("hcId"),
                        "tipo": "MEDICACION_PROTOCOLO",
                        "tipo_label": "Protocolo / Medicación",
                        "fecha": prot.get("fecha") or "",
                        "hora": prot.get("hora") or "",
                        "prestador": (prot.get("prestador") or "").strip(),
                        "especialidad": (prot.get("especialidad") or "").strip(),
                        "titulo": titulo,
                        "texto": (prot.get("texto") or "").strip(),
                        "plantilla": prot.get("nombrePlantilla") or ""
                    })

                # Medicación activa declarada
                med_activa = data_hc.get("medicacionActiva") or []
                for med in med_activa:
                    indicaciones_unificadas.append({
                        "id": med.get("id"),
                        "tipo": "MEDICACION_ACTIVA",
                        "tipo_label": "Medicación Activa",
                        "fecha": med.get("fecha") or "",
                        "hora": "",
                        "prestador": (med.get("prestador") or "").strip(),
                        "especialidad": "",
                        "titulo": med.get("medicamento") or med.get("droga") or "Fármaco Activo",
                        "texto": f"Dosis: {med.get('dosis', '')} - Frecuencia: {med.get('frecuencia', '')}".strip(" -"),
                        "plantilla": ""
                    })
        except Exception as e_hc:
            logger.warning(f"Aviso al consultar protocolos de medicación para {ficha_id}: {e_hc}")

        # 3. Consultar Recetas
        try:
            url_rec = f"{self.base_url}/api/Recetas/filtrar"
            payload_rec = {
                "fichaId": ficha_id,
                "fechaInicio": "2020-01-01T00:00:00.000Z",
                "fechaFin": "2030-12-31T23:59:59.000Z"
            }
            resp_rec = self._do_request("POST", url_rec, headers=headers, json=payload_rec, timeout=10)
            if resp_rec.status_code == 200:
                raw_rec = resp_rec.json()
                items_rec = raw_rec if isinstance(raw_rec, list) else []
                for rec in items_rec:
                    indicaciones_unificadas.append({
                        "id": rec.get("recEncaId") or rec.get("id"),
                        "tipo": "RECETA",
                        "tipo_label": "Receta Médica",
                        "fecha": rec.get("recFecha") or rec.get("fecha") or "",
                        "hora": "",
                        "prestador": (rec.get("preNom") or rec.get("prestador") or "").strip(),
                        "especialidad": "",
                        "titulo": f"Receta #{rec.get('recNumero') or rec.get('recEncaId', '')}".strip(),
                        "texto": (rec.get("recObservaciones") or rec.get("diagnostico") or "Prescripción de medicamentos").strip(),
                        "plantilla": ""
                    })
        except Exception as e_rec:
            logger.warning(f"Aviso al consultar recetas para {ficha_id}: {e_rec}")

        return {
            "encontrado": True,
            "ficha_id": ficha_id,
            "indicaciones": indicaciones_unificadas,
            "total_indicaciones": len(indicaciones_unificadas)
        }

    # ====================================================================
    # NOMENCLADORES Y PRÁCTICAS MÉDICAS (CENTRO VISIÓN / GECLISA)
    # ====================================================================
    def obtener_tipos_nomenclador(self) -> List[Dict[str, Any]]:
        """
        Obtiene los tipos de nomencladores disponibles en Geclisa (GET /api/Nomenclador/tipos).
        Retorna lista de objetos: [{ "nomId": 1, "nomNom": "Prestaciones Oftalmológicas" }, ...]
        """
        token = self._obtener_token()
        url = f"{self.base_url}/api/Nomenclador/tipos"
        headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
        
        t_start = time.time()
        try:
            res = self._do_request("GET", url, headers=headers, timeout=12)
            duracion = int((time.time() - t_start) * 1000)
            res.raise_for_status()
            tipos = res.json() or []
            return tipos
        except Exception as e:
            duracion = int((time.time() - t_start) * 1000)
            logger.error(f"Error al consultar tipos de nomenclador en Geclisa: {e}")
            log_event(
                nivel="ERROR",
                modulo="GECLISA",
                accion="NOMENCLADOR_TIPOS",
                mensaje=f"Error consultando tipos de nomenclador: {e}",
                duracion_ms=duracion
            )
            return []

    def buscar_practicas_nomenclador(self, nom_id: Optional[int] = None, search_string: str = "") -> List[Dict[str, Any]]:
        """
        Busca prácticas en vivo dentro del nomenclador de Geclisa (GET /api/Nomenclador/practicaByTipo).
        Retorna lista de prácticas con nomCod, nombre, tipo, etc.
        """
        token = self._obtener_token()
        params = {}
        if nom_id:
            params["nomId"] = nom_id
        if search_string:
            params["searchString"] = search_string.strip()
            
        url = f"{self.base_url}/api/Nomenclador/practicaByTipo"
        headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
        
        t_start = time.time()
        try:
            res = self._do_request("GET", url, headers=headers, params=params, timeout=15)
            duracion = int((time.time() - t_start) * 1000)
            res.raise_for_status()
            data = res.json()
            
            # Geclisa devuelve un dict con {"data": [...], "totalItems": N} o directamente una lista
            if isinstance(data, dict):
                return data.get("data") or []
            elif isinstance(data, list):
                return data
            return []
        except Exception as e:
            duracion = int((time.time() - t_start) * 1000)
            logger.error(f"Error al buscar prácticas en Geclisa ({nom_id}, '{search_string}'): {e}")
            log_event(
                nivel="ERROR",
                modulo="GECLISA",
                accion="NOMENCLADOR_BUSCAR",
                mensaje=f"Error buscando prácticas en nomenclador {nom_id}: {e}",
                detalles={"nomId": nom_id, "search": search_string},
                duracion_ms=duracion
            )
    # ====================================================================
    # GESTIÓN DOCUMENTAL Y ARCHIVOS (HISTORIA CLÍNICA)
    # ====================================================================

    def adjuntar_archivo_historia_clinica(
        self,
        ficha_id: int,
        file_bytes: bytes,
        filename: str,
        titulo: str,
        observaciones: str = "",
        pre_id: Optional[int] = None,
        me_id: Optional[int] = None,
        turno_id: Optional[int] = None,
        clase_id: int = 1,
        fecha_iso: Optional[str] = None,
        hora: Optional[int] = None,
        content_type: Optional[str] = None,
        **kwargs
    ) -> dict:
        """
        Sube un archivo PDF o imagen a la historia clínica del paciente en Geclisa.
        Ruta: POST /api/Archivo/adjuntar-archivo-historia-clinica (multipart/form-data)
        """
        token = self._obtener_token()
        url = f"{self.base_url}/api/Archivo/adjuntar-archivo-historia-clinica"
        headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/json"
        }
        
        from datetime import datetime, timezone, timedelta
        # Zona horaria Argentina/Mendoza (UTC-3) con margen de seguridad de 2 minutos
        # para evitar rechazo 'No es posible registrar con fecha y hora a futuro' por desfase de reloj en servidor Geclisa
        tz_mza = timezone(timedelta(hours=-3))
        now_mza = datetime.now(tz_mza) - timedelta(minutes=2)
        hoy_str = now_mza.strftime("%Y-%m-%d")
        
        if fecha_iso:
            fecha_parte = fecha_iso.split("T")[0]
            if fecha_parte > hoy_str:
                fecha_parte = hoy_str
        else:
            fecha_parte = hoy_str
            
        fecha_str = f"{fecha_parte}T00:00:00"
        
        # Calcular hora entera en formato HHmm (ej: 09:20 -> 920, 14:35 -> 1435)
        if hora is not None:
            hora_int = int(hora)
        else:
            hora_int = now_mza.hour * 100 + now_mza.minute
        
        import unicodedata, re, os
        def _clean_str(s: str, max_len: int = 45) -> str:
            if not s:
                return ""
            nfkd = unicodedata.normalize('NFKD', str(s))
            ascii_text = "".join([c for c in nfkd if not unicodedata.combining(c)])
            # Eliminar caracteres prohibidos en rutas de archivos Windows (\ / : * ? " < > |)
            sanitized = re.sub(r'[^a-zA-Z0-9 \-_().,]', ' ', ascii_text)
            sanitized = re.sub(r'\s+', ' ', sanitized).strip()
            return sanitized[:max_len]

        titulo_limpio = _clean_str(titulo or filename, 45)
        obs_limpia = _clean_str(observaciones or "", 100)

        # Sanitizar nombre de archivo preservando SIEMPRE la extensión original (.pdf, .jpg, .png)
        base_name, file_ext = os.path.splitext(filename or "estudio.pdf")
        clean_ext = file_ext.lower().strip()
        if not clean_ext:
            if content_type and "pdf" in content_type.lower():
                clean_ext = ".pdf"
            elif content_type and "jpeg" in content_type.lower():
                clean_ext = ".jpg"
            elif content_type and "png" in content_type.lower():
                clean_ext = ".png"
            else:
                clean_ext = ".pdf"

        # Acotar base para que base + extensión nunca superen 45 caracteres en Geclisa
        max_base_len = max(10, 45 - len(clean_ext))
        clean_base = _clean_str(base_name, max_base_len).replace(" ", "_")
        fn_limpio = f"{clean_base}{clean_ext}"

        if content_type:
            eff_content_type = content_type
        elif clean_ext == ".pdf":
            eff_content_type = "application/pdf"
        elif clean_ext in (".jpg", ".jpeg"):
            eff_content_type = "image/jpeg"
        elif clean_ext == ".png":
            eff_content_type = "image/png"
        else:
            eff_content_type = "application/octet-stream"

        files = {
            "Archivo": (fn_limpio, file_bytes, eff_content_type)
        }
        data = {
            "FichaId": str(int(ficha_id)),
            "Fecha": fecha_str,
            "Hora": str(hora_int),
            "Titulo": titulo_limpio,
            "Observaciones": obs_limpia,
            "ClaseId": str(int(clase_id)),
            "AmId": "1"
        }
        if pre_id:
            data["PreId"] = str(int(pre_id))
        if me_id:
            data["MeId"] = str(int(me_id))
        if turno_id:
            data["TurnoId"] = str(int(turno_id))
            
        t_start = time.time()
        try:
            res = self._do_request("POST", url, headers=headers, data=data, files=files, timeout=90)
            duracion = int((time.time() - t_start) * 1000)
            res.raise_for_status()
            res_data = res.json() if res.content else {}
            
            archivo_id = None
            as_id = None
            if isinstance(res_data, dict):
                archivo_id = res_data.get("hcaId") or res_data.get("id")
                as_id = res_data.get("asId")
            elif isinstance(res_data, int) and not isinstance(res_data, bool):
                archivo_id = res_data
                
            # Si no devolvió ID explícito o vino bool True, buscar el archivo recién subido en la historia clínica
            # acotando por título + fecha (+ preId si está presente). Si hay ambigüedad (>1 match), fallar cerrado.
            if not archivo_id or not as_id or isinstance(archivo_id, bool):
                try:
                    archivos_recientes = sorted(
                        self.listar_archivos_historia_clinica(ficha_id),
                        key=lambda x: int(x.get("asId") or x.get("id") or 0),
                        reverse=True
                    )
                    target_titles = {titulo_limpio, (titulo or filename).strip()}
                    candidates = []
                    for a in archivos_recientes:
                        a_titulo = (a.get("titulo") or "").strip()
                        if a_titulo not in target_titles:
                            continue
                        a_fecha_raw = str(a.get("fecha") or "").strip()
                        if a_fecha_raw and fecha_parte:
                            # Soportar formatos ISO (YYYY-MM-DD...) o DD/MM/YYYY
                            a_fecha_norm = a_fecha_raw.split("T")[0]
                            if "/" in a_fecha_norm:
                                parts = a_fecha_norm.split("/")
                                if len(parts) == 3 and len(parts[2]) == 4:
                                    a_fecha_norm = f"{parts[2]}-{parts[1].zfill(2)}-{parts[0].zfill(2)}"
                            if a_fecha_norm != fecha_parte:
                                continue
                        a_pre_id = a.get("preId") or a.get("pre_id")
                        if pre_id and a_pre_id is not None and int(a_pre_id) != int(pre_id):
                            continue
                        candidates.append(a)
                    if len(candidates) == 1:
                        archivo_id = candidates[0].get("id")
                        as_id = candidates[0].get("asId")
                    elif len(candidates) > 1:
                        logger.warning(
                            f"[Geclisa] Fallback ambiguo al resolver asId para Ficha #{ficha_id} "
                            f"(titulo='{titulo_limpio}', fecha='{fecha_parte}', preId={pre_id}): {len(candidates)} coincidencias."
                        )
                        archivo_id = None
                        as_id = None
                except Exception as fb_err:
                    logger.warning(f"[Geclisa] Error en fallback de asId para Ficha #{ficha_id}: {fb_err}")
                
            final_id = as_id or archivo_id
            log_event(
                nivel="INFO",
                modulo="GECLISA",
                accion="ADJUNTAR_DOCUMENTO_HC",
                mensaje=f"Documento '{titulo}' adjuntado con éxito a Ficha #{ficha_id} en Geclisa",
                detalles={"ficha_id": ficha_id, "titulo": titulo, "archivo_id": final_id, "as_id": as_id, "filename": filename},
                duracion_ms=duracion,
                http_status=res.status_code
            )
            return {
                "success": True,
                "mensaje": "Documento adjuntado exitosamente en Geclisa.",
                "archivo_id": final_id,
                "as_id": as_id,
                "hca_id": archivo_id if not isinstance(archivo_id, bool) else None,
                "raw": res_data
            }
        except Exception as e:
            duracion = int((time.time() - t_start) * 1000)
            logger.error(f"Error al adjuntar archivo en Geclisa (Ficha #{ficha_id}): {e}")
            log_event(
                nivel="ERROR",
                modulo="GECLISA",
                accion="ERROR_ADJUNTAR_DOCUMENTO_HC",
                mensaje=f"Error adjuntando documento '{titulo}' en Geclisa (Ficha #{ficha_id}): {e}",
                detalles={"ficha_id": ficha_id, "titulo": titulo, "error": str(e)},
                duracion_ms=duracion
            )
            return {
                "success": False,
                "error": str(e)
            }

    def eliminar_archivo_historia_clinica(self, archivo_id: int, as_id: Optional[int] = None) -> dict:
        """
        Elimina un archivo adjunto del repositorio de Geclisa.
        Ruta primaria: DELETE /api/Archivo?asId={asId}
        Ruta secundaria: DELETE /api/Archivo/historia-clinica-archivo/{hcaId} (solo si se dispone de hcaId)
        """
        token = self._obtener_token()
        target_as_id = as_id or archivo_id
        url_as = f"{self.base_url}/api/Archivo?asId={target_as_id}"
        headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
        
        t_start = time.time()
        last_status_code: Optional[int] = None
        last_error: Optional[str] = None
        try:
            res = self._do_request("DELETE", url_as, headers=headers, timeout=15)
            duracion = int((time.time() - t_start) * 1000)
            last_status_code = res.status_code
            body_lower = (res.text or "").lower()
            if res.status_code == 200:
                log_event(
                    nivel="INFO",
                    modulo="GECLISA",
                    accion="ELIMINAR_DOCUMENTO_HC",
                    mensaje=f"Documento (asId #{target_as_id}) eliminado de Geclisa",
                    detalles={"asId": target_as_id},
                    duracion_ms=duracion,
                    http_status=res.status_code
                )
                return {
                    "success": True,
                    "status_code": res.status_code,
                    "not_found": False,
                    "mensaje": f"Archivo #{target_as_id} eliminado de Geclisa."
                }
            elif res.status_code == 404 or (
                res.status_code == 400 and ("no encontrado" in body_lower or "no existe" in body_lower)
            ):
                log_event(
                    nivel="INFO",
                    modulo="GECLISA",
                    accion="ELIMINAR_DOCUMENTO_HC",
                    mensaje=f"Documento (asId #{target_as_id}) ya no existía en Geclisa",
                    detalles={"asId": target_as_id, "respuesta": res.text},
                    duracion_ms=duracion,
                    http_status=res.status_code
                )
                return {
                    "success": True,
                    "status_code": res.status_code,
                    "not_found": True,
                    "mensaje": f"Archivo #{target_as_id} ya estaba eliminado en Geclisa."
                }
            else:
                last_error = f"HTTP {res.status_code}: {res.text}"
                logger.warning(f"DELETE {url_as} devolvió {last_error}")
        except Exception as err_as:
            last_error = str(err_as)
            logger.warning(f"Error en DELETE {url_as}: {err_as}")
            
        # Fallback a historia-clinica-archivo solo si archivo_id es un hcaId explícito distinto de target_as_id
        if archivo_id and as_id and int(archivo_id) != int(as_id):
            try:
                url_hca = f"{self.base_url}/api/Archivo/historia-clinica-archivo/{archivo_id}"
                res = self._do_request("DELETE", url_hca, headers=headers, timeout=15)
                duracion = int((time.time() - t_start) * 1000)
                last_status_code = res.status_code
                if res.status_code == 200:
                    return {
                        "success": True,
                        "status_code": res.status_code,
                        "not_found": False,
                        "mensaje": f"Archivo #{archivo_id} eliminado de Geclisa."
                    }
                if res.status_code == 404:
                    return {
                        "success": True,
                        "status_code": 404,
                        "not_found": True,
                        "mensaje": f"Archivo #{archivo_id} ya estaba eliminado en Geclisa."
                    }
                res.raise_for_status()
            except Exception as e:
                duracion = int((time.time() - t_start) * 1000)
                logger.error(f"Error eliminando archivo #{archivo_id} en Geclisa: {e}")
                return {
                    "success": False,
                    "status_code": last_status_code,
                    "not_found": False,
                    "error": str(e)
                }

        return {
            "success": False,
            "status_code": last_status_code,
            "not_found": False,
            "error": last_error or f"Geclisa no confirmó la eliminación del archivo #{target_as_id}."
        }

    def listar_archivos_historia_clinica(
        self,
        ficha_id: int,
        fecha_desde: Optional[str] = None,
        fecha_hasta: Optional[str] = None,
        es_administrativo: bool = False
    ) -> list:
        """
        Lista los archivos y documentos adjuntos en la historia clínica del paciente en Geclisa.
        Ruta: POST /api/Archivo/historias-clinicas-archivos
        """
        token = self._obtener_token()
        url = f"{self.base_url}/api/Archivo/historias-clinicas-archivos"
        headers = {"Authorization": f"Bearer {token}", "Accept": "application/json", "Content-Type": "application/json"}
        
        payload = {
            "fichaId": int(ficha_id),
            "fechaInicio": fecha_desde or "2000-01-01T00:00:00",
            "fechaFin": fecha_hasta or "2099-12-31T23:59:59",
            "esAdministrativo": es_administrativo,
            "hcProbIds": []
        }
        
        t_start = time.time()
        try:
            res = self._do_request("POST", url, headers=headers, json=payload, timeout=15)
            duracion = int((time.time() - t_start) * 1000)
            res.raise_for_status()
            data = res.json()
            items = data if isinstance(data, list) else data.get("data", [])

            def _fix_mojibake(val: Any) -> Any:
                if not isinstance(val, str) or ("Ã" not in val and "Â" not in val):
                    return val
                try:
                    return val.encode("latin-1").decode("utf-8")
                except (UnicodeEncodeError, UnicodeDecodeError):
                    return val

            normalized = []
            for item in items:
                if isinstance(item, dict):
                    fixed = dict(item)
                    for key in ("acNombre", "titulo", "observaciones", "preNombre", "clase"):
                        if key in fixed:
                            fixed[key] = _fix_mojibake(fixed[key])
                    normalized.append(fixed)
                else:
                    normalized.append(item)
            return normalized
        except Exception as e:
            logger.error(f"Error listando archivos de historia clínica para Ficha #{ficha_id}: {e}")
            return []

    def descargar_archivo_historia_clinica(self, as_id: int, am_id: int = 1) -> tuple:
        """
        Descarga el contenido binario de un archivo o estudio de la historia clínica en Geclisa.
        Ruta: GET /api/Archivo/archivos-modulos/{asId}?amId={amId}
        Retorna: (contenido_bytes, content_type, filename_sugerido)
        """
        token = self._obtener_token()
        url = f"{self.base_url}/api/Archivo/archivos-modulos/{as_id}?amId={am_id}"
        headers = {"Authorization": f"Bearer {token}"}
        
        t_start = time.time()
        try:
            res = self._do_request("GET", url, headers=headers, timeout=30)
            duracion = int((time.time() - t_start) * 1000)
            res.raise_for_status()
            
            content_type = res.headers.get("Content-Type") or "application/pdf"
            ext = "pdf"
            if "jpeg" in content_type.lower() or "jpg" in content_type.lower():
                ext = "jpg"
            elif "png" in content_type.lower():
                ext = "png"
                
            filename = f"Archivo_Geclisa_{as_id}.{ext}"
            return (res.content, content_type, filename)
        except Exception as e:
            logger.error(f"Error descargando archivo #{as_id} de Geclisa: {e}")
            return (None, "application/octet-stream", f"Archivo_{as_id}.bin")

    # ====================================================================
    # MÓDULO ELEMENTOS / LENTES INTRAOCULARES / INSUMOS
    # ====================================================================
    def buscar_elementos(self, search_term: str, limite: int = 50) -> List[Dict[str, Any]]:
        """
        Busca elementos en Geclisa por nombre, código comercial o GTIN vía /api/Elementos/autocomplete.
        """
        if not search_term or not search_term.strip():
            return []
        try:
            token = self._obtener_token()
            headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
            url = f"{self.base_url}/api/Elementos/autocomplete"
            res = self._do_request("GET", url, params={"search": search_term.strip()}, headers=headers, timeout=10)
            res.raise_for_status()
            data = res.json()
            if isinstance(data, list):
                return data[:limite]
            return []
        except Exception as e:
            logger.error(f"Error al buscar elementos en Geclisa con término '{search_term}': {e}")
            return []

    def listar_tipos_elementos(self, solo_vigentes: bool = True) -> List[Dict[str, Any]]:
        """
        Lista las categorías/tipos de elementos de Geclisa vía /api/Taxonomy/tipos-elementos.
        Usa circuit_scope='catalog_sync' y caché Redis con TTL de 600 s.
        """
        cache_key = f"{_ELEMENTOS_TIPOS_CACHE_KEY}:{int(bool(solo_vigentes))}"
        cached = _redis_get_json(cache_key)
        if isinstance(cached, list) and cached:
            return cached

        token = self._obtener_token()
        headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
        url = f"{self.base_url}/api/Taxonomy/tipos-elementos"
        res = self._do_request(
            "GET",
            url,
            params={"soloVigentes": bool(solo_vigentes)},
            headers=headers,
            timeout=10,
            circuit_scope="catalog_sync",
        )
        res.raise_for_status()
        data = res.json()
        resultado = [
            {"te_id": item.get("id"), "nombre": str(item.get("value") or "").strip()}
            for item in (data if isinstance(data, list) else [])
            if item.get("id") is not None
        ]
        if resultado:
            _redis_set_json(cache_key, resultado, ttl_seconds=600)
        return resultado

    def buscar_elementos_por_tipo(self, te_id: int, search: str = "") -> List[Dict[str, Any]]:
        """
        Lista elementos de una categoría de Geclisa vía /api/Elementos/autocomplete-por-tipo.
        Verificado en OQ1: acepta search='' y devuelve la categoría completa sin truncar.
        Usa circuit_scope='catalog_sync' para aislar el breaker clínico global.
        """
        token = self._obtener_token()
        headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
        url = f"{self.base_url}/api/Elementos/autocomplete-por-tipo"
        res = self._do_request(
            "GET",
            url,
            params={"search": str(search or "").strip(), "teId": int(te_id)},
            headers=headers,
            timeout=15,
            circuit_scope="catalog_sync",
        )
        res.raise_for_status()
        data = res.json()
        return data if isinstance(data, list) else []

    def obtener_stock_elemento(self, ele_id: int, dep_id: int = 1) -> float:
        """
        Obtiene el stock actual de un elemento en un depósito específico (1=Quirófano, 3=Consignación, 4=Farmacia).
        """
        try:
            token = self._obtener_token()
            headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
            url = f"{self.base_url}/api/Elementos/stock-ele-deposito"
            res = self._do_request("GET", url, params={"eleId": ele_id, "depId": dep_id}, headers=headers, timeout=8)
            res.raise_for_status()
            data = res.json()
            if isinstance(data, (int, float)):
                return float(data)
            return 0.0
        except Exception as e:
            logger.error(f"Error al consultar stock de eleId={ele_id} en depId={dep_id}: {e}")
            return 0.0

    def obtener_lotes_elemento(self, ele_id: int, dep_id: Optional[int] = 1) -> List[Dict[str, Any]]:
        """
        Obtiene los lotes físicos disponibles de un elemento en un depósito.
        """
        try:
            token = self._obtener_token()
            headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
            url = f"{self.base_url}/api/Elementos/lotes"
            params = {"eleId": ele_id}
            if dep_id is not None:
                params["depId"] = dep_id
            res = self._do_request("GET", url, params=params, headers=headers, timeout=8)
            res.raise_for_status()
            data = res.json()
            if isinstance(data, list):
                return data
            return []
        except Exception as e:
            logger.error(f"Error al consultar lotes de eleId={ele_id}: {e}")
            return []

    def limpiar_cache_stock(self, ele_id: Optional[int] = None):
        """Limpia la caché de stock en memoria y Redis para un elemento específico o toda la caché."""
        if ele_id is not None:
            self._stock_lotes_cache.pop(ele_id, None)
            _redis_delete_keys(f"geclisa:stock_lotes:{ele_id}")
        else:
            self._stock_lotes_cache.clear()

    def obtener_resumen_stock_lotes(self, ele_id: int, forzar_refresco: bool = False) -> Dict[str, Any]:
        """
        Retorna un resumen consolidado de stock en Quirófano (dep 1), Consignación (dep 3) y Farmacia/Almacén (dep 4) con sus lotes activos.
        Utiliza ThreadPoolExecutor para consultar los 3 depósitos y lotes en paralelo y caché TTL de 45 segundos.
        """
        now = time.time()
        redis_key = f"geclisa:stock_lotes:{ele_id}"
        if not forzar_refresco:
            cached_redis = _redis_get_json(redis_key)
            if isinstance(cached_redis, dict):
                return cached_redis
            if ele_id in self._stock_lotes_cache:
                ts, cached_data = self._stock_lotes_cache[ele_id]
                if (now - ts) < self._stock_cache_ttl:
                    return cached_data

        from concurrent.futures import ThreadPoolExecutor

        try:
            with ThreadPoolExecutor(max_workers=6) as executor:
                fut_s1 = executor.submit(self.obtener_stock_elemento, ele_id, dep_id=1)
                fut_s3 = executor.submit(self.obtener_stock_elemento, ele_id, dep_id=3)
                fut_s4 = executor.submit(self.obtener_stock_elemento, ele_id, dep_id=4)
                fut_l1 = executor.submit(self.obtener_lotes_elemento, ele_id, dep_id=1)
                fut_l3 = executor.submit(self.obtener_lotes_elemento, ele_id, dep_id=3)
                fut_l4 = executor.submit(self.obtener_lotes_elemento, ele_id, dep_id=4)

                stock_quirofano = fut_s1.result()
                stock_consignacion = fut_s3.result()
                stock_farmacia = fut_s4.result()
                lotes_quirofano = fut_l1.result()
                lotes_consignacion = fut_l3.result()
                lotes_farmacia = fut_l4.result()
        except Exception as e_pool:
            logger.warning(f"Error en consulta concurrente de stock para eleId={ele_id}, fallback secuencial: {e_pool}")
            stock_quirofano = self.obtener_stock_elemento(ele_id, dep_id=1)
            stock_consignacion = self.obtener_stock_elemento(ele_id, dep_id=3)
            stock_farmacia = self.obtener_stock_elemento(ele_id, dep_id=4)
            lotes_quirofano = self.obtener_lotes_elemento(ele_id, dep_id=1)
            lotes_consignacion = self.obtener_lotes_elemento(ele_id, dep_id=3)
            lotes_farmacia = self.obtener_lotes_elemento(ele_id, dep_id=4)

        resumen = {
            "ele_id": ele_id,
            "stock_quirofano": stock_quirofano,
            "stock_consignacion": stock_consignacion,
            "stock_farmacia": stock_farmacia,
            "stock_total": stock_quirofano + stock_consignacion + stock_farmacia,
            "lotes_quirofano": lotes_quirofano,
            "lotes_consignacion": lotes_consignacion,
            "lotes_farmacia": lotes_farmacia,
            "cached_at": now
        }

        if len(self._stock_lotes_cache) > 200:
            expired_ele = [k for k, (ts, _) in list(self._stock_lotes_cache.items()) if (now - ts) >= self._stock_cache_ttl]
            for k in expired_ele:
                self._stock_lotes_cache.pop(k, None)
            if len(self._stock_lotes_cache) > 200:
                self._stock_lotes_cache.clear()
        self._stock_lotes_cache[ele_id] = (now, resumen)
        _redis_set_json(redis_key, resumen, int(self._stock_cache_ttl))
        return resumen

    # ====================================================================
    # SCRIPT DE DIAGNÓSTICO E INICIALIZACIÓN
    # ====================================================================
    def test_read_connection(self) -> bool:
        """
        Realiza un chequeo rápido de lectura contra la API de Geclisa y reporta estado.
        """
        print(f"Probando conexion de lectura con: {self.base_url}")
        try:
            # 1. Obtener Token
            token = self._obtener_token()
            print("[OK] Autenticacion exitosa. Token obtenido.")
            
            # 2. Consultar Usuario
            user = self.obtener_usuario_actual()
            if "error" not in user:
                print(f"[OK] Acceso seguro verificado. Usuario: {user.get('nombre') or user.get('userName')}")
            else:
                print(f"[ERROR] Al consultar usuario actual: {user['error']}")
                return False
                
            # 3. Listar Áreas (Catálogo)
            areas = self.listar_areas()
            print(f"[OK] Catalogo de areas verificado. Encontradas: {len(areas)}")
            
            print("\n¡Configuracion inicial de Geclisa completada correctamente y activa!")
            return True
        except Exception as e:
            print(f"[ERROR] Fallo el chequeo de configuracion inicial de Geclisa: {e}")
            return False

    def listar_plantillas_indicaciones_geclisa(self, me_id: Optional[int] = None, es_internado: Optional[bool] = None) -> List[Dict[str, Any]]:
        """
        Obtiene el catálogo en vivo de plantillas de indicaciones médicas configuradas en Geclisa
        (GET /api/IndicacionesMedicas/plantillas-indicaciones-medicas).
        """
        try:
            headers = self._get_headers()
            url = f"{self.base_url}/api/IndicacionesMedicas/plantillas-indicaciones-medicas"
            params = {}
            if me_id is not None:
                params["MeId"] = me_id
            if es_internado is not None:
                params["EsInternado"] = str(es_internado).lower()

            resp = self._do_request("GET", url, headers=headers, params=params, timeout=12)
            if resp.status_code == 200:
                data = resp.json()
                return data if isinstance(data, list) else []
            else:
                logger.warning(f"Error listando plantillas de indicaciones en Geclisa: HTTP {resp.status_code} {resp.text[:200]}")
                return []
        except Exception as e:
            logger.error(f"Excepción al consultar plantillas de indicaciones en Geclisa: {e}")
            return []

    def emitir_indicacion_medica_geclisa(
        self,
        ficha_id: int,
        pre_id: int,
        texto_indicacion: str,
        es_internado: bool = False,
        fecha_str: Optional[str] = None,
        hora_val: Optional[int] = None,
        usu_alta: str = "asesoria_crm",
        plan_id: Optional[int] = None,
        os_plan: Optional[str] = None,
        esp_id: Optional[int] = 37, # Oftalmología en Geclisa (espId=37)
        me_id: Optional[int] = None,
        nro_afiliado: Optional[str] = None,
        token_override: Optional[str] = None,
        allow_retry: bool = False,
    ) -> Dict[str, Any]:
        """
        Emite una nueva Indicación Médica formal en la base de datos de Geclisa (POST /api/IndicacionesMedicas)
        asociando legalmente el prestador/médico cirujano (preId) y la historia clínica/ficha (fichaId).
        """
        if not ficha_id or not pre_id or not texto_indicacion:
            return {
                "success": False,
                "error": "Parámetros incompletos: se requiere ficha_id, pre_id y texto_indicacion."
            }

        # Zona horaria oficial de Argentina (UTC-3)
        tz_ar = timezone(timedelta(hours=-3))
        now_ar = datetime.now(tz_ar)

        if fecha_str:
            fecha_solo_dia = str(fecha_str).split("T")[0].strip()
            fecha_final = f"{fecha_solo_dia}T00:00:00"
        else:
            fecha_final = now_ar.strftime("%Y-%m-%dT00:00:00")

        if hora_val is None:
            hora_val = now_ar.hour * 100 + now_ar.minute

        payload = {
            "imId": None,
            "preId": int(pre_id),
            "fichaId": int(ficha_id),
            "meId": me_id,
            "osPlan": os_plan or "",
            "planId": plan_id,
            "espId": int(esp_id) if esp_id else 37,
            "nroAfiliado": str(nro_afiliado or ""),
            "imTexto": texto_indicacion.strip(),
            "usuAlta": usu_alta,
            "esInternado": es_internado,
            "fecha": fecha_final,
            "hora": hora_val,
            "fechaHasta": None,
            "horaHasta": None
        }

        try:
            headers = self._get_headers(token_override=token_override)
            url = f"{self.base_url}/api/IndicacionesMedicas"
            resp = self._do_request("POST", url, headers=headers, json=payload, timeout=15, allow_retry=allow_retry)
            if resp.status_code == 401 and token_override:
                raise GeclisaUnauthorizedError("La sesión Geclisa del médico expiró o fue rechazada (HTTP 401).")

            if resp.status_code in [200, 201]:
                res_body = None
                try:
                    res_body = resp.json()
                except Exception:
                    res_body = resp.text

                im_id = None
                if isinstance(res_body, int):
                    im_id = res_body
                elif isinstance(res_body, dict):
                    im_id = res_body.get("imId") or res_body.get("id") or res_body.get("im_id")
                elif isinstance(res_body, str) and res_body.strip().isdigit():
                    im_id = int(res_body.strip())

                logger.info(f"Indicación médica emitida con éxito en Geclisa: imId={im_id} (preId={pre_id}, fichaId={ficha_id})")
                return {
                    "success": True,
                    "im_id": im_id,
                    "mensaje": "Indicación médica registrada exitosamente en Geclisa.",
                    "data": res_body
                }
            else:
                err_msg = f"Geclisa rechazó la emisión: HTTP {resp.status_code} - {resp.text[:300]}"
                logger.error(err_msg)
                return {
                    "success": False,
                    "status_code": resp.status_code,
                    "error": err_msg
                }
        except (GeclisaUnauthorizedError, requests.exceptions.Timeout):
            raise
        except Exception as e:
            logger.error(f"Error al emitir indicación médica en Geclisa: {e}")
            return {
                "success": False,
                "error": str(e)
            }

    def obtener_pdf_indicacion_geclisa(self, im_id: int, token_override: Optional[str] = None) -> Optional[bytes]:
        """
        Descarga el stream del PDF generado nativamente por Geclisa (GET /api/IndicacionesMedicas/reporte-pdf/{imId}).
        """
        if not im_id:
            return None
        try:
            headers = self._get_headers(token_override=token_override)
            url = f"{self.base_url}/api/IndicacionesMedicas/reporte-pdf/{im_id}"
            resp = self._do_request("GET", url, headers=headers, timeout=20)
            if resp.status_code == 401 and token_override:
                raise GeclisaUnauthorizedError("Token médico Geclisa rechazado (HTTP 401).")
            if resp.status_code == 200:
                return resp.content
            return None
        except GeclisaUnauthorizedError:
            raise
        except Exception as e:
            logger.error(f"Error al obtener PDF nativo de Geclisa para indicación {im_id}: {e}")
            return None

    # ====================================================================
    # PRESCRIPCIONES ELECTRÓNICAS (v3.25 — RECETAS, INDICACIONES, CERTIFICADOS)
    # ====================================================================

    def buscar_medicamentos(
        self,
        descripcion: Optional[str] = None,
        nro_reg: Optional[int] = None,
        por_droga: bool = False,
        os_id: Optional[int] = None,
        page_number: int = 1,
        page_size: int = 20,
    ) -> Dict[str, Any]:
        params: Dict[str, Any] = {"PageNumber": page_number, "PageSize": page_size, "PorDroga": str(por_droga).lower()}
        if descripcion:
            params["Descripcion"] = descripcion.strip()
        if nro_reg is not None:
            params["NroReg"] = nro_reg
        if os_id is not None:
            params["OsId"] = os_id
        url = f"{self.base_url}/api/Medicamentos/Buscar"
        resp = self._do_request("GET", url, headers=self._get_headers(), params=params, timeout=15)
        resp.raise_for_status()
        return resp.json()

    DEFAULT_DURACIONES_MEDICACION: List[Dict[str, Any]] = [
        {"madId": 1, "madDescripcion": "1 día", "madDias": 1, "madObservaciones": "Uso puntual / dosis única"},
        {"madId": 2, "madDescripcion": "3 días", "madDias": 3, "madObservaciones": "Tratamientos muy cortos, analgesia inicial"},
        {"madId": 3, "madDescripcion": "5 días", "madDias": 5, "madObservaciones": "Antibióticos cortos"},
        {"madId": 4, "madDescripcion": "7 días", "madDias": 7, "madObservaciones": "Tratamiento estándar frecuente"},
        {"madId": 5, "madDescripcion": "10 días", "madDias": 10, "madObservaciones": "Antibióticos clásicos"},
        {"madId": 6, "madDescripcion": "14 días", "madDias": 14, "madObservaciones": "Tratamientos subagudos"},
        {"madId": 7, "madDescripcion": "21 días", "madDias": 21, "madObservaciones": "Tratamientos prolongados subagudos"},
        {"madId": 8, "madDescripcion": "30 días", "madDias": 30, "madObservaciones": "Tratamiento mensual"},
        {"madId": 9, "madDescripcion": "60 días", "madDias": 60, "madObservaciones": "Tratamientos prolongados"},
        {"madId": 10, "madDescripcion": "90 días", "madDias": 90, "madObservaciones": "Tratamiento trimestral"},
        {"madId": 11, "madDescripcion": "180 días", "madDias": 180, "madObservaciones": "Tratamientos prolongados / mantenimiento"},
        {"madId": 12, "madDescripcion": "365 días", "madDias": 365, "madObservaciones": "Tratamiento anual con control"},
        {"madId": 13, "madDescripcion": "Crónico", "madDias": None, "madObservaciones": "Deja abierta la fecha de vigencia"},
    ]

    def listar_duraciones_medicacion(self, force_refresh: bool = False) -> List[Dict[str, Any]]:
        now = time.time()
        if not force_refresh:
            cached_redis = _redis_get_json("geclisa:pe:duraciones")
            if isinstance(cached_redis, list) and len(cached_redis) > 0:
                return cached_redis
            if self._pe_duraciones_cache["data"] is not None and now < self._pe_duraciones_cache["expires_at"]:
                return self._pe_duraciones_cache["data"]
        try:
            url = f"{self.base_url}/api/MedicacionActiva/duraciones"
            resp = self._do_request("GET", url, headers=self._get_headers(), timeout=15)
            resp.raise_for_status()
            data = resp.json() or []
            if isinstance(data, list) and len(data) > 0:
                self._pe_duraciones_cache = {"data": data, "expires_at": now + 900.0}
                _redis_set_json("geclisa:pe:duraciones", data, 900)
                return data
        except Exception as exc:
            logger.warning(f"No se pudo consultar catálogo de duraciones Geclisa; usando fallback estándar: {exc}")
        return list(self.DEFAULT_DURACIONES_MEDICACION)

    DEFAULT_FRECUENCIAS_MEDICACION: List[Dict[str, Any]] = [
        {"id": 1, "value": "1c/8 hs", "dispenser": None},
        {"id": 2, "value": "1c/4hs", "dispenser": None},
        {"id": 3, "value": "1c/12hs", "dispenser": None},
        {"id": 4, "value": "1c/6hs", "dispenser": None},
    ]

    def listar_frecuencias_medicacion(self, force_refresh: bool = False) -> List[Dict[str, Any]]:
        now = time.time()
        if not force_refresh:
            cached_redis = _redis_get_json("geclisa:pe:frecuencias")
            if isinstance(cached_redis, list) and len(cached_redis) > 0:
                return cached_redis
            if self._pe_frecuencias_cache["data"] is not None and now < self._pe_frecuencias_cache["expires_at"]:
                return self._pe_frecuencias_cache["data"]
        try:
            url = f"{self.base_url}/api/Taxonomy/frecuencias-amb"
            resp = self._do_request("GET", url, headers=self._get_headers(), timeout=15)
            resp.raise_for_status()
            data = resp.json() or []
            if isinstance(data, list) and len(data) > 0:
                self._pe_frecuencias_cache = {"data": data, "expires_at": now + 900.0}
                _redis_set_json("geclisa:pe:frecuencias", data, 900)
                return data
        except Exception as exc:
            logger.warning(f"No se pudo consultar catálogo de frecuencias Geclisa; usando fallback estándar: {exc}")
        return list(self.DEFAULT_FRECUENCIAS_MEDICACION)

    def listar_prestadores_prescripcion_electronica(
        self,
        search: str = "",
        force_refresh: bool = False,
    ) -> List[Dict[str, Any]]:
        now = time.time()
        if not force_refresh and not search:
            cached_redis = _redis_get_json("geclisa:pe:prestadores")
            if isinstance(cached_redis, list):
                return cached_redis
            if self._pe_prestadores_cache["data"] is not None and now < self._pe_prestadores_cache["expires_at"]:
                return self._pe_prestadores_cache["data"]
        url = f"{self.base_url}/api/Prestadores/prescripcion-electronica"
        resp = self._do_request(
            "GET",
            url,
            headers=self._get_headers(),
            params={"search": search, "exportarTodos": "true"},
            timeout=20,
        )
        resp.raise_for_status()
        data = resp.json() or []
        if not search:
            self._pe_prestadores_cache = {"data": data, "expires_at": now + self._pe_cache_ttl}
            _redis_set_json("geclisa:pe:prestadores", data, int(self._pe_cache_ttl))
        return data

    def obtener_componentes_receta_os(self, force_refresh: bool = False) -> Dict[str, Any]:
        now = time.time()
        if not force_refresh:
            cached_redis = _redis_get_json("geclisa:pe:componentes")
            if isinstance(cached_redis, dict):
                return cached_redis
            if self._pe_componentes_cache["data"] is not None and now < self._pe_componentes_cache["expires_at"]:
                return self._pe_componentes_cache["data"]
        headers = self._get_headers()
        r_status = self._do_request(
            "GET",
            f"{self.base_url}/api/ObrasSociales/componentes-recetas-electronicas-status",
            headers=headers,
            timeout=15,
        )
        r_status.raise_for_status()
        status_data = r_status.json() or {}
        componentes: List[Dict[str, Any]] = []
        try:
            r_comp = self._do_request(
                "GET",
                f"{self.base_url}/api/ObrasSociales/componentes-recetas-electronicas",
                headers=headers,
                timeout=15,
            )
            if r_comp.status_code == 200:
                componentes = r_comp.json() or []
        except Exception as e:
            logger.warning(f"Aviso consultando componentes-recetas-electronicas: {e}")

        combined = {"status": status_data, "componentes": componentes}
        self._pe_componentes_cache = {"data": combined, "expires_at": now + self._pe_cache_ttl}
        _redis_set_json("geclisa:pe:componentes", combined, int(self._pe_cache_ttl))
        return combined

    def obtener_config_plantillas_prescripcion(self, force_refresh: bool = False) -> List[Dict[str, Any]]:
        now = time.time()
        if not force_refresh:
            cached_redis = _redis_get_json("geclisa:pe:plantillas")
            if isinstance(cached_redis, list):
                return cached_redis
            if self._pe_plantillas_cache["data"] is not None and now < self._pe_plantillas_cache["expires_at"]:
                return self._pe_plantillas_cache["data"]
        url = f"{self.base_url}/api/IndicacionesMedicas/plantillas-prescripcion-indicacion-config"
        resp = self._do_request("GET", url, headers=self._get_headers(), timeout=15)
        resp.raise_for_status()
        data = resp.json() or []
        self._pe_plantillas_cache = {"data": data, "expires_at": now + self._pe_cache_ttl}
        _redis_set_json("geclisa:pe:plantillas", data, int(self._pe_cache_ttl))
        return data

    def crear_receta(self, payload: Dict[str, Any], token: str) -> Dict[str, Any]:
        url = f"{self.base_url}/api/Recetas"
        headers = self._get_headers(token_override=token)
        resp = self._do_request("POST", url, headers=headers, json=payload, timeout=40, allow_retry=False)
        if resp.status_code == 401:
            raise GeclisaUnauthorizedError("La sesión Geclisa del médico expiró o fue rechazada (HTTP 401).")
        if resp.status_code in (200, 201):
            try:
                body = resp.json()
            except Exception:
                body = resp.text
            rec_id = None
            if isinstance(body, int):
                rec_id = body
            elif isinstance(body, dict):
                rec_id = body.get("recEncaId") or body.get("recetaId") or body.get("id")
            elif isinstance(body, str) and body.strip().isdigit():
                rec_id = int(body.strip())
            return {"success": True, "receta_id": rec_id, "data": body, "status_code": resp.status_code}
        return {
            "success": False,
            "status_code": resp.status_code,
            "error": resp.text[:500] or f"HTTP {resp.status_code}",
        }

    def filtrar_recetas(self, params: Dict[str, Any], token_override: Optional[str] = None) -> List[Dict[str, Any]]:
        url = f"{self.base_url}/api/Recetas/filtrar"
        headers = self._get_headers(token_override=token_override)
        resp = self._do_request("POST", url, headers=headers, json=params, timeout=15)
        if resp.status_code == 401 and token_override:
            raise GeclisaUnauthorizedError("Token médico Geclisa rechazado (HTTP 401).")
        if resp.status_code == 200:
            data = resp.json()
            return data if isinstance(data, list) else (data.get("items") or [])
        return []

    def obtener_links_receta(self, receta_id: int, token_override: Optional[str] = None) -> Any:
        url = f"{self.base_url}/api/Recetas/links/{receta_id}"
        headers = self._get_headers(token_override=token_override)
        resp = self._do_request("GET", url, headers=headers, timeout=15)
        if resp.status_code == 401 and token_override:
            raise GeclisaUnauthorizedError("Token médico Geclisa rechazado (HTTP 401).")
        if resp.status_code == 200:
            try:
                return resp.json()
            except Exception:
                return resp.text
        return None

    def obtener_pdf_receta(self, receta_id: int, token_override: Optional[str] = None) -> Optional[bytes]:
        url = f"{self.base_url}/api/Recetas/reporte-pdf/{receta_id}"
        headers = self._get_headers(token_override=token_override)
        resp = self._do_request("GET", url, headers=headers, timeout=20)
        if resp.status_code == 401 and token_override:
            raise GeclisaUnauthorizedError("Token médico Geclisa rechazado (HTTP 401).")
        if resp.status_code == 200:
            return resp.content
        return None

    def validar_permiso_receta(
        self,
        receta_id: int,
        es_eliminar: bool = True,
        token_override: Optional[str] = None,
    ) -> Dict[str, Any]:
        url = f"{self.base_url}/api/Recetas/validar-permiso/{receta_id}"
        headers = self._get_headers(token_override=token_override)
        resp = self._do_request(
            "GET",
            url,
            headers=headers,
            params={"esEliminar": str(es_eliminar).lower(), "duplica": "false"},
            timeout=15,
        )
        if resp.status_code == 401 and token_override:
            raise GeclisaUnauthorizedError("Token médico Geclisa rechazado (HTTP 401).")
        try:
            body = resp.json()
        except Exception:
            body = resp.text
        return {"status_code": resp.status_code, "data": body}

    def crear_receta_recipe(self, receta_id: int, token: str) -> Dict[str, Any]:
        """Paso 2 para recetas: emite electrónicamente la receta vía QBI2/APIRecipe en Geclisa."""
        url = f"{self.base_url}/api/ObrasSociales/crear-receta-recipe"
        headers = self._get_headers(token_override=token)
        resp = self._do_request(
            "POST",
            url,
            headers=headers,
            params={"idReceta": int(receta_id)},
            timeout=30,
            allow_retry=False,
        )
        if resp.status_code == 401:
            raise GeclisaUnauthorizedError("La sesión Geclisa del médico expiró o fue rechazada (HTTP 401).")
        try:
            body = resp.json() if resp.content else {}
        except Exception:
            body = resp.text
        if resp.status_code in (200, 201):
            return {"success": True, "status_code": resp.status_code, "data": body}
        err_msg = None
        if isinstance(body, dict):
            err_msg = body.get("error") or body.get("message") or body.get("detail")
        elif isinstance(body, str) and body.strip():
            err_msg = body.strip()
        return {
            "success": False,
            "status_code": resp.status_code,
            "error": str(err_msg or resp.text or f"HTTP {resp.status_code}")[:500],
            "data": body,
        }

    def anular_receta_recipe(self, receta_id: int, token: str) -> Dict[str, Any]:
        """Anula el comprobante electrónico QBI2/APIRecipe asociado a una receta Geclisa."""
        url = f"{self.base_url}/api/ObrasSociales/anular-receta-recipe"
        headers = self._get_headers(token_override=token)
        resp = self._do_request(
            "DELETE",
            url,
            headers=headers,
            params={"idReceta": int(receta_id)},
            timeout=20,
            allow_retry=False,
        )
        if resp.status_code == 401:
            raise GeclisaUnauthorizedError("Token médico Geclisa rechazado (HTTP 401).")
        if resp.status_code in (200, 204):
            return {"success": True, "status_code": resp.status_code, "error": None}
        return {
            "success": False,
            "status_code": resp.status_code,
            "error": resp.text[:500] or f"HTTP {resp.status_code}",
        }

    def anular_receta(self, receta_id: int, token: str) -> Dict[str, Any]:
        url = f"{self.base_url}/api/Recetas/{receta_id}"
        headers = self._get_headers(token_override=token)
        resp = self._do_request("DELETE", url, headers=headers, timeout=15, allow_retry=False)
        if resp.status_code == 401:
            raise GeclisaUnauthorizedError("Token médico Geclisa rechazado (HTTP 401).")
        if resp.status_code in (200, 204):
            return {"success": True, "status_code": resp.status_code}
        return {"success": False, "status_code": resp.status_code, "error": resp.text[:400] or f"HTTP {resp.status_code}"}

    def emitir_prescripcion_electronica_indicacion(self, payload: Dict[str, Any], token: str) -> Dict[str, Any]:
        url = f"{self.base_url}/api/IndicacionesMedicas/emitir-prescripcion-electronica-indicacion"
        headers = self._get_headers(token_override=token)
        resp = self._do_request("POST", url, headers=headers, json=payload, timeout=40, allow_retry=False)
        if resp.status_code == 401:
            raise GeclisaUnauthorizedError("Token médico Geclisa rechazado (HTTP 401).")
        if resp.status_code in (200, 201):
            try:
                body = resp.json()
            except Exception:
                body = resp.text
            return {"success": True, "data": body, "status_code": resp.status_code}
        return {"success": False, "status_code": resp.status_code, "error": resp.text[:500] or f"HTTP {resp.status_code}"}

    def obtener_link_prescripcion_indicacion(self, im_id: int, token_override: Optional[str] = None) -> Any:
        url = f"{self.base_url}/api/IndicacionesMedicas/prescripcion-electronica-link/{im_id}"
        headers = self._get_headers(token_override=token_override)
        resp = self._do_request("GET", url, headers=headers, timeout=15)
        if resp.status_code == 401 and token_override:
            raise GeclisaUnauthorizedError("Token médico Geclisa rechazado (HTTP 401).")
        if resp.status_code == 200:
            try:
                return resp.json()
            except Exception:
                return resp.text
        return None

    def validar_permiso_indicacion(self, doc_or_pre_id: int, token_override: Optional[str] = None) -> Dict[str, Any]:
        url = f"{self.base_url}/api/IndicacionesMedicas/puede-editar-eliminar-indicacion-medica/{doc_or_pre_id}"
        headers = self._get_headers(token_override=token_override)
        resp = self._do_request("GET", url, headers=headers, timeout=15)
        if resp.status_code == 401 and token_override:
            raise GeclisaUnauthorizedError("Token médico Geclisa rechazado (HTTP 401).")
        try:
            body = resp.json()
        except Exception:
            body = resp.text
        return {"status_code": resp.status_code, "data": body}

    def anular_indicacion(self, im_id: int, token: str) -> Dict[str, Any]:
        url = f"{self.base_url}/api/IndicacionesMedicas/{im_id}"
        headers = self._get_headers(token_override=token)
        resp = self._do_request("DELETE", url, headers=headers, timeout=15, allow_retry=False)
        if resp.status_code == 401:
            raise GeclisaUnauthorizedError("Token médico Geclisa rechazado (HTTP 401).")
        if resp.status_code in (200, 204):
            return {"success": True, "status_code": resp.status_code}
        return {"success": False, "status_code": resp.status_code, "error": resp.text[:400] or f"HTTP {resp.status_code}"}

    # ====================================================================
    # MÓDULO MIS PACIENTES (AUTENTICACIÓN MÉDICA INDIVIDUAL OBLIGATORIA)
    # ====================================================================

    def _request_with_physician_token(
        self,
        method: str,
        path: str,
        token_override: str,
        *,
        allow_retry: bool = True,
        allow_404_none: bool = False,
        params: Optional[Dict[str, Any]] = None,
        json_body: Optional[Dict[str, Any]] = None,
        timeout: Optional[Any] = None,
    ) -> Any:
        """
        Ejecuta una petición contra Geclisa exigiendo el token del médico (sin fallback
        al token técnico) y traduce HTTP 401 en GeclisaUnauthorizedError.
        Las lecturas GET usan el mamparo no bloqueante (max 3/worker) y timeouts (3.0, 7.0) con 0 reintentos.
        """
        clean_token = (token_override or "").strip()
        if not clean_token:
            raise GeclisaUnauthorizedError("Se requiere token activo de médico en Geclisa.")

        is_read = method.upper() == "GET"
        effective_timeout = timeout if timeout is not None else ((3.0, 7.0) if is_read else 15)
        url = f"{self.base_url}{path}"
        headers = self._get_headers(token_override=clean_token)
        resp = self._do_request(
            method,
            url,
            headers=headers,
            params=params,
            json=json_body,
            timeout=effective_timeout,
            allow_retry=allow_retry,
            use_bulkhead=is_read,
            max_attempts=1 if is_read else None,
        )
        if resp.status_code == 401:
            raise GeclisaUnauthorizedError("La sesión Geclisa del médico expiró o fue rechazada (HTTP 401).")
        if allow_404_none and resp.status_code == 404:
            return None
        resp.raise_for_status()
        if resp.status_code == 204 or not (resp.text or "").strip():
            return {"success": True, "status_code": resp.status_code}
        try:
            return resp.json()
        except Exception:
            return {"raw": resp.text, "status_code": resp.status_code}

    def get_mis_pacientes_datos_iniciales(self, token_override: str) -> Any:
        return self._request_with_physician_token("GET", "/api/mis-pacientes/datos-iniciales", token_override)

    def get_mis_pacientes_servicios(self, pre_id: int, token_override: str) -> Any:
        return self._request_with_physician_token("GET", f"/api/mis-pacientes/servicios/{pre_id}", token_override)

    def get_mis_pacientes_consultorios(self, pre_id: int, token_override: str) -> Any:
        return self._request_with_physician_token("GET", f"/api/mis-pacientes/consultorios/{pre_id}", token_override)

    def get_mis_pacientes_ubicaciones(self, pre_id: int, token_override: str) -> Any:
        return self._request_with_physician_token(
            "GET", f"/api/mis-pacientes/ubicaciones-por-profesional/{pre_id}", token_override
        )

    def get_prestadores_cronogramas_vigentes(self, token_override: str) -> Any:
        return self._request_with_physician_token(
            "GET", "/api/mis-pacientes/prestadores-cronogramas-vigentes", token_override
        )

    def get_cronogramas_turnos(self, vigencia_al: str, token_override: str) -> Any:
        return self._request_with_physician_token(
            "POST",
            "/api/Cronogramas/cronogramas-turnos",
            token_override,
            json_body={"vigenciaAl": vigencia_al, "servicios": []},
            allow_retry=False,
        )

    def get_niveles_privacidad(self, token_override: str) -> Any:
        return self._request_with_physician_token("GET", "/api/Taxonomy/niveles-privacidad", token_override)

    def get_mis_pacientes_turnos_por_dia(
        self,
        pre_id: int,
        token_override: str,
        *,
        fecha: Optional[str] = None,
        serv_id: Optional[int] = None,
        cons_id: Optional[int] = None,
        ubic_id: Optional[int] = None,
        ocultar_turnos_libres: bool = False,
        ocultar_atendidos_no_recep: bool = False,
        solo_sin_diagnostico: bool = False,
    ) -> Any:
        params: Dict[str, Any] = {
            "preId": pre_id,
            "ocultarTurnosLibres": ocultar_turnos_libres,
            "ocultarAtendidosNoRecep": ocultar_atendidos_no_recep,
            "soloSinDiagnostico": solo_sin_diagnostico,
        }
        if fecha:
            params["fecha"] = fecha
        if serv_id is not None:
            params["servId"] = serv_id
        if cons_id is not None:
            params["consId"] = cons_id
        if ubic_id is not None:
            params["ubicId"] = ubic_id
        return self._request_with_physician_token(
            "GET", "/api/mis-pacientes/turnos-por-dia", token_override, params=params
        )

    def get_paciente_en_curso(self, pre_id: int, token_override: str) -> Any:
        return self._request_with_physician_token(
            "GET",
            f"/api/mis-pacientes/paciente-en-curso/{pre_id}",
            token_override,
            allow_404_none=True,
        )

    def guardar_config_turnos_profesional(
        self,
        pre_id: int,
        oculta_turnos_libres: bool,
        oculta_turnos_aten_y_no_recep: bool,
        token_override: str,
    ) -> Any:
        return self._request_with_physician_token(
            "POST",
            "/api/Prestadores/config-turnos-patient-per-day-by-profesional",
            token_override,
            allow_retry=False,
            params={
                "preId": pre_id,
                "OcultaTurnosLibres": oculta_turnos_libres,
                "OcultaTurnosAtenyNoRecep": oculta_turnos_aten_y_no_recep,
            },
        )

    def actualizar_nivel_privacidad(self, payload: Dict[str, Any], token_override: str) -> Any:
        return self._request_with_physician_token(
            "POST",
            "/api/mis-pacientes/actualizar-nivel-privacidad",
            token_override,
            allow_retry=False,
            json_body=payload,
        )

    def marcar_paciente_en_curso(self, payload: Dict[str, Any], token_override: str) -> Any:
        return self._request_with_physician_token(
            "POST",
            "/api/mis-pacientes/marcar-paciente-en-curso",
            token_override,
            allow_retry=False,
            json_body=payload,
        )

    def cerrar_paciente_en_curso(self, pre_id: int, token_override: str) -> Any:
        return self._request_with_physician_token(
            "POST",
            f"/api/mis-pacientes/cerrar-paciente-en-curso/{pre_id}",
            token_override,
            allow_retry=False,
        )

    def marcar_atendido(self, payload: Dict[str, Any], token_override: str) -> Any:
        return self._request_with_physician_token(
            "POST",
            "/api/mis-pacientes/marcar-atendido",
            token_override,
            allow_retry=False,
            json_body=payload,
        )

    def marcar_no_atendido(self, payload: Dict[str, Any], token_override: str) -> Any:
        return self._request_with_physician_token(
            "POST",
            "/api/mis-pacientes/marcar-no-atendido",
            token_override,
            allow_retry=False,
            json_body=payload,
        )

    def verificar_deuda_atencion(self, me_id: int, token_override: str) -> Any:
        return self._request_with_physician_token(
            "GET", f"/api/mis-pacientes/verificar-deuda-atencion/{me_id}", token_override
        )

    def verificar_deuda_turno(self, payload: Dict[str, Any], token_override: str) -> Any:
        return self._request_with_physician_token(
            "POST",
            "/api/mis-pacientes/verificar-deuda-turno",
            token_override,
            allow_retry=False,
            json_body=payload,
        )

    def validar_carga_atencion(
        self,
        me_id: int,
        token_override: str,
        *,
        turno_id: Optional[int] = None,
        es_copia: bool = False,
        origen_atencion: str = "MIS_PACIENTES",
    ) -> Any:
        params: Dict[str, Any] = {
            "esCopia": es_copia,
            "origenAtencion": origen_atencion,
        }
        if turno_id is not None:
            params["turnoId"] = int(turno_id)
        return self._request_with_physician_token(
            "GET",
            f"/api/Atenciones/validar-carga/{me_id}",
            token_override,
            params=params,
        )

    def get_turno_detalle(self, turno_id: int, token_override: str) -> Any:
        return self._request_with_physician_token(
            "GET",
            f"/api/Turnos/{int(turno_id)}",
            token_override,
            allow_404_none=True,
        )

    def get_obras_sociales_all(self, token_override: str) -> Any:
        return self._request_with_physician_token(
            "GET",
            "/api/ObrasSociales/all",
            token_override,
        )

# Instancia global reutilizable
geclisa_client = GeclisaClient()

# Código de ejecución si se corre el script directamente
if __name__ == "__main__":
    client = GeclisaClient()
    client.test_read_connection()

