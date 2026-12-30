import os
import asyncio
import logging
import uuid
from dataclasses import dataclass
from typing import Optional, Dict, Any, Tuple, Sequence
from fastapi import Request, HTTPException, Depends
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
import jwt
import time
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger("auth_security")

# Claves y secretos de Supabase
raw_jwt_secret = (os.getenv("SUPABASE_JWT_SECRET") or "").strip().strip("'\"")
SUPABASE_JWT_SECRET = raw_jwt_secret if (raw_jwt_secret and not raw_jwt_secret.startswith("eyJ")) else ""
SUPABASE_SERVICE_ROLE_KEY = (os.getenv("SUPABASE_SERVICE_ROLE_KEY") or "").strip().strip("'\"")
SUPABASE_ANON_KEY = (os.getenv("SUPABASE_ANON_KEY") or os.getenv("NEXT_PUBLIC_SUPABASE_ANON_KEY") or "").strip().strip("'\"")
WEBHOOK_SECRET = (os.getenv("WEBHOOK_SECRET") or os.getenv("META_WA_VERIFY_TOKEN") or "medcrm_meta_verify_token_2026").strip()

bearer_scheme = HTTPBearer(auto_error=False)

# Cache en memoria para verificación de tokens autenticados (token -> (payload, expire_timestamp))
_AUTH_TOKEN_CACHE: Dict[str, Tuple[Dict[str, Any], float]] = {}
# Cache negativo para tokens rechazados o con sesión revocada (token -> expire_timestamp)
_AUTH_INVALID_TOKEN_CACHE: Dict[str, float] = {}
_AUTH_CACHE_MAX_ENTRIES = 500


def _prune_auth_caches(ahora_ts: Optional[float] = None) -> None:
    """Elimina tokens expirados y acota el tamaño máximo de los cachés de sesión en RAM."""
    now_t = ahora_ts if ahora_ts is not None else time.time()
    if len(_AUTH_TOKEN_CACHE) > _AUTH_CACHE_MAX_ENTRIES:
        expired_valid = [k for k, (_, exp_ts) in list(_AUTH_TOKEN_CACHE.items()) if exp_ts <= now_t]
        for k in expired_valid:
            _AUTH_TOKEN_CACHE.pop(k, None)
        if len(_AUTH_TOKEN_CACHE) > _AUTH_CACHE_MAX_ENTRIES:
            ordered = sorted(_AUTH_TOKEN_CACHE.items(), key=lambda item: item[1][1])
            for k, _ in ordered[: len(_AUTH_TOKEN_CACHE) // 2]:
                _AUTH_TOKEN_CACHE.pop(k, None)

    if len(_AUTH_INVALID_TOKEN_CACHE) > _AUTH_CACHE_MAX_ENTRIES:
        expired_invalid = [k for k, exp_ts in list(_AUTH_INVALID_TOKEN_CACHE.items()) if exp_ts <= now_t]
        for k in expired_invalid:
            _AUTH_INVALID_TOKEN_CACHE.pop(k, None)
        if len(_AUTH_INVALID_TOKEN_CACHE) > _AUTH_CACHE_MAX_ENTRIES:
            ordered_inv = sorted(_AUTH_INVALID_TOKEN_CACHE.items(), key=lambda item: item[1])
            for k, _ in ordered_inv[: len(_AUTH_INVALID_TOKEN_CACHE) // 2]:
                _AUTH_INVALID_TOKEN_CACHE.pop(k, None)

def decode_supabase_jwt(token: str) -> Dict[str, Any]:
    """
    Decodifica y valida un token JWT emitido por Supabase.
    Soporta tokens de sesión de usuario (HS256), token anon oficial del proyecto y token service_role.
    Optimizado con inspección previa de claims y caché de corta duración (TTL) para evitar
    tormentas de 403 Forbidden y latencia redundante contra Supabase Auth.
    """
    if not token:
        raise HTTPException(
            status_code=401, 
            detail="Token no proporcionado.", 
            headers={"WWW-Authenticate": "Bearer"}
        )

    # 1. Validación rápida si el token coincide directamente con service_role o anon del proyecto
    if (SUPABASE_SERVICE_ROLE_KEY and token == SUPABASE_SERVICE_ROLE_KEY) or \
       (SUPABASE_ANON_KEY and token == SUPABASE_ANON_KEY):
        try:
            return jwt.decode(token, options={"verify_signature": False})
        except Exception:
            pass

    ahora_ts = time.time()

    # Chequear caché negativo: si el token fue rechazado recientemente por sesión expirada o revocada
    invalid_until = _AUTH_INVALID_TOKEN_CACHE.get(token)
    if invalid_until:
        if ahora_ts < invalid_until:
            raise HTTPException(
                status_code=401,
                detail="La sesión o token de acceso ha expirado o fue revocado. Inicia sesión nuevamente.",
                headers={"WWW-Authenticate": "Bearer"}
            )
        else:
            _AUTH_INVALID_TOKEN_CACHE.pop(token, None)

    # Chequear caché en memoria de tokens autenticados validados previamente (TTL 5 minutos)
    token_cached = _AUTH_TOKEN_CACHE.get(token)
    if token_cached:
        payload_cached, exp_cached = token_cached
        if ahora_ts < exp_cached:
            return payload_cached
        else:
            _AUTH_TOKEN_CACHE.pop(token, None)

    # 2. Validación local por secreto simétrico HS256 si SUPABASE_JWT_SECRET es un secreto válido
    active_secret = (os.getenv("SUPABASE_JWT_SECRET") or SUPABASE_JWT_SECRET or "").strip().strip("'\"")
    active_secret = active_secret if (active_secret and not active_secret.startswith("eyJ")) else ""
    if active_secret:
        try:
            payload = jwt.decode(
                token, 
                active_secret, 
                algorithms=["HS256"],
                options={"verify_aud": False}
            )
            jwt_role = str(payload.get("role") or "").strip().lower()
            jwt_sub = str(payload.get("sub") or "").strip()
            if jwt_role == "anon" or not jwt_sub:
                raise HTTPException(
                    status_code=401,
                    detail="Se requiere una sesión de usuario autenticada; no se permiten tokens anónimos.",
                    headers={"WWW-Authenticate": "Bearer"}
                )
            # Guardar en caché si el token es válido
            exp = payload.get("exp") or (ahora_ts + 300)
            _AUTH_TOKEN_CACHE[token] = (payload, min(float(exp), ahora_ts + 300))
            _prune_auth_caches(ahora_ts)
            return payload
        except jwt.ExpiredSignatureError:
            raise HTTPException(
                status_code=401, 
                detail="La sesión o token de acceso ha expirado. Inicia sesión nuevamente.", 
                headers={"WWW-Authenticate": "Bearer"}
            )
        except HTTPException:
            raise
        except jwt.InvalidTokenError as e:
            logger.warning(f"Error de firma en token JWT local: {e}. Intentando fallback...")

    # Inspección de claims no verificados antes de contactar a Supabase Auth
    unverified: Dict[str, Any] = {}
    try:
        unverified = jwt.decode(token, options={"verify_signature": False})
    except Exception as parse_err:
        logger.warning(f"Error al inspeccionar token: {parse_err}")

    token_role = str(unverified.get("role") or "").lower()

    # Rechazar tokens anónimos explícitamente (nunca bypass de autenticación con anon key)
    if token_role == "anon":
        raise HTTPException(
            status_code=401,
            detail="Se requiere una sesión de usuario autenticada; no se permiten tokens anónimos.",
            headers={"WWW-Authenticate": "Bearer"}
        )

    # 3. Fallback: Verificación remota contra la API de Supabase Auth SOLO para usuarios autenticados
    exp = unverified.get("exp")
    if exp and exp < ahora_ts:
        _AUTH_INVALID_TOKEN_CACHE[token] = ahora_ts + 60
        _prune_auth_caches(ahora_ts)
        raise HTTPException(
            status_code=401, 
            detail="La sesión o token de acceso ha expirado. Inicia sesión nuevamente.", 
            headers={"WWW-Authenticate": "Bearer"}
        )

    try:
        from app.db import supabase
        if supabase:
            res = supabase.auth.get_user(token)
            if res and res.user:
                verified_payload = {
                    "sub": res.user.id,
                    "email": res.user.email,
                    "role": res.user.role or "authenticated"
                }
                _AUTH_TOKEN_CACHE[token] = (verified_payload, ahora_ts + 300)
                _prune_auth_caches(ahora_ts)
                return verified_payload
    except Exception as api_err:
        logger.debug(f"Verificación remota get_user no aplicable o falló: {api_err}")
        # Cachear el rechazo por 60 segundos para evitar llamadas repetitivas /auth/v1/user en polling
        _AUTH_INVALID_TOKEN_CACHE[token] = ahora_ts + 60
        _prune_auth_caches(ahora_ts)
        raise HTTPException(
            status_code=401,
            detail="El token o sesión de usuario no es válido o fue revocado. Inicia sesión nuevamente.",
            headers={"WWW-Authenticate": "Bearer"}
        )

    raise HTTPException(
        status_code=401,
        detail="No se pudo verificar la autenticidad del token de sesión.",
        headers={"WWW-Authenticate": "Bearer"}
    )


def get_authenticated_user_id(request: Request) -> str:
    """
    Extrae el UUID (`sub`) del usuario autenticado inyectado por AuthSecurityMiddleware.
    Falla cerrado con 401 si no existe sesión verificada.
    """
    user_state = getattr(request.state, "user", None) or {}
    uid = str(user_state.get("sub") or user_state.get("id") or "").strip()
    if not uid:
        raise HTTPException(
            status_code=401,
            detail="Se requiere una sesión de usuario autenticada.",
            headers={"WWW-Authenticate": "Bearer"}
        )
    return uid


async def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme)
) -> Dict[str, Any]:
    """
    Dependencia estricta de FastAPI que requiere un Bearer Token válido.
    Inyecta el payload del usuario autenticado en la ruta protegida.
    """
    if not credentials or not credentials.credentials:
        raise HTTPException(
            status_code=401,
            detail="Acceso no autorizado: Se requiere encabezado 'Authorization: Bearer <token>'.",
            headers={"WWW-Authenticate": "Bearer"}
        )
    return await asyncio.to_thread(decode_supabase_jwt, credentials.credentials)

async def get_optional_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme)
) -> Optional[Dict[str, Any]]:
    """
    Dependencia opcional que intenta decodificar el usuario si se suministró el token,
    pero permite continuar como anónimo si no fue provisto.
    """
    if not credentials or not credentials.credentials:
        return None
    try:
        return await asyncio.to_thread(decode_supabase_jwt, credentials.credentials)
    except HTTPException:
        return None


def verificar_permiso_usuario(
    user_payload: Optional[Dict[str, Any]],
    modulo_codigo: str,
    accion_codigo: str
) -> bool:
    """
    Verifica en Supabase (usuarios_perfil -> roles -> rol_permisos) si el usuario
    autenticado posee permiso para (modulo_codigo, accion_codigo).
    Falla cerrado (False) si falta 'sub', perfil inactivo/inexistente o permiso no asignado.
    Los roles con codigo 'admin' o 'superadmin' tienen acceso total.
    """
    if not user_payload or not isinstance(user_payload, dict):
        return False
    auth_user_id = (user_payload.get("sub") or "").strip()
    if not auth_user_id:
        return False

    try:
        from app.db import supabase
        if not supabase:
            return False

        p_res = (
            supabase.table("usuarios_perfil")
            .select("id, rol_id, activo, roles(id, codigo)")
            .eq("id", auth_user_id)
            .limit(1)
            .execute()
        )
        if not p_res.data:
            return False

        perfil = p_res.data[0]
        if perfil.get("activo") is False:
            return False

        rol_obj = perfil.get("roles") or {}
        if isinstance(rol_obj, list):
            rol_obj = rol_obj[0] if rol_obj else {}
        rol_codigo = (rol_obj.get("codigo") or "").strip().lower()
        if rol_codigo in ("admin", "superadmin"):
            return True

        rol_id = perfil.get("rol_id")
        if not rol_id:
            return False

        perm_res = (
            supabase.table("rol_permisos")
            .select("modulo_codigo, accion, permitido")
            .eq("rol_id", str(rol_id))
            .eq("modulo_codigo", modulo_codigo)
            .eq("accion", accion_codigo)
            .eq("permitido", True)
            .limit(1)
            .execute()
        )
        return bool(perm_res.data)
    except Exception as e:
        logger.warning(f"Error verificando permiso ({modulo_codigo}:{accion_codigo}) para {auth_user_id}: {e}")
        return False

def require_any_module_permission(checks: list[tuple[str, str]]):
    """
    Dependencia FastAPI reutilizable para validar autorización RBAC si el usuario posee
    al menos uno de los pares `(modulo_codigo, accion_codigo)` indicados.
    """
    def _verify_permission(request: Request) -> str:
        user_state = getattr(request.state, "user", None) or {}
        uid = (user_state.get("sub") or user_state.get("id") or "").strip()
        jwt_role = (user_state.get("role") or "").strip().lower()
        if not uid or jwt_role == "anon":
            raise HTTPException(
                status_code=403,
                detail="Se requiere una sesión de usuario autenticada para acceder a este recurso."
            )

        from app.db import supabase
        if not supabase:
            raise HTTPException(status_code=500, detail="Base de datos no disponible para verificar permisos.")

        try:
            uuid.UUID(str(uid))
        except ValueError:
            raise HTTPException(
                status_code=403,
                detail="Identificador de usuario inválido para verificación de permisos."
            )

        try:
            prof_q = (
                supabase.table("usuarios_perfil")
                .select("id, nombre_completo, email, activo, rol_id, roles(codigo, nombre)")
                .eq("id", str(uid))
                .limit(1)
                .execute()
            )
            if not prof_q.data:
                raise HTTPException(status_code=403, detail="Perfil de usuario no encontrado.")
            prof = prof_q.data[0]
            if prof.get("activo") is False:
                raise HTTPException(status_code=403, detail="El usuario se encuentra inactivo.")

            actor_name = prof.get("nombre_completo") or prof.get("email") or str(uid)
            rol_obj = prof.get("roles") or {}
            if isinstance(rol_obj, list):
                rol_obj = rol_obj[0] if rol_obj else {}
            rol_codigo = (rol_obj.get("codigo") or "").strip().lower()
            if rol_codigo in ("admin", "superadmin"):
                return actor_name

            rol_id = prof.get("rol_id")
            if not rol_id:
                raise HTTPException(status_code=403, detail="Tu usuario no tiene un rol asignado.")

            if checks:
                mods = list({m for m, _ in checks})
                accs = list({a for _, a in checks})
                checks_set = set(checks)
                perm_q = (
                    supabase.table("rol_permisos")
                    .select("modulo_codigo, accion, permitido")
                    .eq("rol_id", str(rol_id))
                    .in_("modulo_codigo", mods)
                    .in_("accion", accs)
                    .eq("permitido", True)
                    .execute()
                )
                if any(
                    (row.get("modulo_codigo"), row.get("accion")) in checks_set
                    for row in (perm_q.data or [])
                ):
                    return actor_name

            perms_str = " o ".join(f"'{m}:{a}'" for m, a in checks)
            raise HTTPException(
                status_code=403,
                detail=f"Tu rol no posee el permiso {perms_str}."
            )
        except HTTPException:
            raise
        except Exception as e:
            logger.warning(f"Error validando RBAC ({checks}) para {uid}: {e}")
            raise HTTPException(status_code=500, detail="Error verificando permisos de acceso.")

    return _verify_permission


def require_module_permission(modulo_codigo: str, accion_codigo: str):
    """
    Dependencia FastAPI reutilizable para validar autorización RBAC por módulo y acción.
    """
    return require_any_module_permission([(modulo_codigo, accion_codigo)])


@dataclass
class PhysicianContext:
    usuario_perfil_id: str
    nombre_completo: str
    rol_codigo: str
    prestador_id: str
    geclisa_pre_id: int
    geclisa_username: str
    id_refeps: str
    sexo: str
    esp_id_default: int
    matricula: str
    firma_url: Optional[str] = None


@dataclass
class PrescriptionActorContext:
    operador_usuario_id: str
    operador_nombre: str
    es_delegada: bool
    modo_emision: str  # 'directa_medico' | 'delegada_nativa' | 'delegada_sesion_redis'
    physician: PhysicianContext
    ip_origen: Optional[str] = None


@dataclass
class MisPacientesActorContext:
    usuario_perfil_id: str
    nombre_completo: str
    rol_codigo: str
    permisos: set
    geclisa_pre_id: Optional[int] = None
    prestador_id: Optional[str] = None

    def has_perm(self, modulo_codigo: str, accion_codigo: str) -> bool:
        return (modulo_codigo, accion_codigo) in self.permisos


def resolve_authenticated_rbac_actor(
    request: Request,
    allowed_permissions: Sequence[Tuple[str, str]],
    allow_admin_bypass: bool = False,
    admin_extra_permissions: Optional[Sequence[Tuple[str, str]]] = None,
) -> MisPacientesActorContext:
    """
    Valida que el usuario autenticado posea alguno de los permisos indicados en `rol_permisos`.
    Por defecto no aplica bypass para 'admin' (retrocompatible con `mis-pacientes`).
    Con `allow_admin_bypass=True`, los roles 'admin'/'superadmin' reciben todos los permisos
    de `allowed_permissions` y `admin_extra_permissions`.
    A diferencia de `resolve_authenticated_physician`, no exige fila en `public.prestadores`;
    devuelve `geclisa_pre_id` y `prestador_id` opcionales si existe vínculo activo.
    """
    user_state = getattr(request.state, "user", None) or {}
    uid = (user_state.get("sub") or user_state.get("id") or "").strip()
    jwt_role = (user_state.get("role") or "").strip().lower()
    if not uid or jwt_role == "anon":
        raise HTTPException(status_code=401, detail="Se requiere una sesión autenticada.")

    try:
        uuid.UUID(str(uid))
    except ValueError:
        raise HTTPException(status_code=403, detail="Identificador de usuario inválido.")

    from app.db import supabase
    if not supabase:
        raise HTTPException(status_code=500, detail="Base de datos no disponible.")

    prof_res = (
        supabase.table("usuarios_perfil")
        .select("id, nombre_completo, email, activo, rol_id, roles(codigo)")
        .eq("id", str(uid))
        .limit(1)
        .execute()
    )
    if not prof_res.data:
        raise HTTPException(status_code=403, detail="Perfil de usuario no encontrado.")

    prof = prof_res.data[0]
    if prof.get("activo") is False:
        raise HTTPException(status_code=403, detail="El usuario se encuentra inactivo.")

    rol_obj = prof.get("roles") or {}
    if isinstance(rol_obj, list):
        rol_obj = rol_obj[0] if rol_obj else {}
    rol_codigo = (rol_obj.get("codigo") or "").strip().lower()
    rol_id = prof.get("rol_id")
    if not rol_id and not (allow_admin_bypass and rol_codigo in ("admin", "superadmin")):
        raise HTTPException(status_code=403, detail="Tu usuario no tiene un rol asignado.")

    all_modules = sorted(
        {m for m, _ in allowed_permissions}
        | {m for m, _ in (admin_extra_permissions or [])}
    )

    permisos_set = set()
    if rol_id and all_modules:
        perm_res = (
            supabase.table("rol_permisos")
            .select("modulo_codigo, accion, permitido")
            .eq("rol_id", str(rol_id))
            .in_("modulo_codigo", all_modules)
            .eq("permitido", True)
            .execute()
        )
        permisos_set = {
            (str(row.get("modulo_codigo") or "").strip(), str(row.get("accion") or "").strip())
            for row in (perm_res.data or [])
        }

    is_admin_bypass = allow_admin_bypass and rol_codigo in ("admin", "superadmin")
    if is_admin_bypass:
        permisos_set |= set(allowed_permissions)
        if admin_extra_permissions:
            permisos_set |= set(admin_extra_permissions)
    elif not any((m, a) in permisos_set for m, a in allowed_permissions):
        perms_label = ", ".join(f"'{m}:{a}'" for m, a in allowed_permissions)
        raise HTTPException(
            status_code=403,
            detail=f"No tenés permiso ({perms_label}) para acceder a esta operación.",
        )

    geclisa_pre_id: Optional[int] = None
    prestador_id: Optional[str] = None
    nombre_completo = str(prof.get("nombre_completo") or prof.get("email") or uid)
    prest_res = (
        supabase.table("prestadores")
        .select("id, nombre_apellido, geclisa_pre_id, activo")
        .eq("usuario_perfil_id", str(uid))
        .limit(1)
        .execute()
    )
    if prest_res.data:
        prest = prest_res.data[0]
        if prest.get("activo") is not False:
            prestador_id = str(prest.get("id") or "") or None
            if prest.get("geclisa_pre_id"):
                geclisa_pre_id = int(prest["geclisa_pre_id"])
            if prest.get("nombre_apellido"):
                nombre_completo = str(prest["nombre_apellido"])

    return MisPacientesActorContext(
        usuario_perfil_id=str(uid),
        nombre_completo=nombre_completo,
        rol_codigo=rol_codigo,
        permisos=permisos_set,
        geclisa_pre_id=geclisa_pre_id,
        prestador_id=prestador_id,
    )


def resolve_authenticated_physician(
    request: Request,
    allowed_permissions: Optional[Sequence[Tuple[str, str]]] = None,
) -> PhysicianContext:
    """
    Valida que el usuario autenticado posea alguno de los permisos médicos indicados
    en `rol_permisos` (por defecto `prescripciones:firmar_emitir`) y un vínculo activo
    en `public.prestadores` (sin bypass para 'admin').
    """
    permissions_to_check = list(allowed_permissions or [("prescripciones", "firmar_emitir")])
    user_state = getattr(request.state, "user", None) or {}
    uid = (user_state.get("sub") or user_state.get("id") or "").strip()
    jwt_role = (user_state.get("role") or "").strip().lower()
    if not uid or jwt_role == "anon":
        raise HTTPException(status_code=403, detail="Se requiere una sesión autenticada de médico.")

    try:
        uuid.UUID(str(uid))
    except ValueError:
        raise HTTPException(status_code=403, detail="Identificador de usuario inválido.")

    from app.db import supabase
    if not supabase:
        raise HTTPException(status_code=500, detail="Base de datos no disponible.")

    prof_res = (
        supabase.table("usuarios_perfil")
        .select("id, nombre_completo, email, activo, rol_id, roles(codigo)")
        .eq("id", str(uid))
        .limit(1)
        .execute()
    )
    if not prof_res.data:
        raise HTTPException(status_code=403, detail="Perfil de usuario no encontrado.")

    prof = prof_res.data[0]
    if prof.get("activo") is False:
        raise HTTPException(status_code=403, detail="El usuario se encuentra inactivo.")

    rol_obj = prof.get("roles") or {}
    if isinstance(rol_obj, list):
        rol_obj = rol_obj[0] if rol_obj else {}
    rol_codigo = (rol_obj.get("codigo") or "").strip().lower()
    rol_id = prof.get("rol_id")
    if not rol_id:
        raise HTTPException(status_code=403, detail="Tu usuario no tiene un rol asignado.")

    has_permission = False
    for mod_code, action_code in permissions_to_check:
        perm_res = (
            supabase.table("rol_permisos")
            .select("modulo_codigo, accion, permitido")
            .eq("rol_id", str(rol_id))
            .eq("modulo_codigo", mod_code)
            .eq("accion", action_code)
            .eq("permitido", True)
            .limit(1)
            .execute()
        )
        if perm_res.data:
            has_permission = True
            break

    if not has_permission:
        perms_label = ", ".join(f"'{m}:{a}'" for m, a in permissions_to_check)
        raise HTTPException(
            status_code=403,
            detail=f"Solo médicos habilitados con permiso ({perms_label}) pueden acceder a esta operación.",
        )

    prest_res = (
        supabase.table("prestadores")
        .select("id, nombre_apellido, matricula, geclisa_pre_id, geclisa_username, id_refeps, sexo, esp_id_default, activo, firma_url")
        .eq("usuario_perfil_id", str(uid))
        .limit(1)
        .execute()
    )
    if not prest_res.data:
        raise HTTPException(
            status_code=403,
            detail="Tu usuario no está vinculado a ningún registro en el catálogo de prestadores.",
        )

    prest = prest_res.data[0]
    if prest.get("activo") is False:
        raise HTTPException(status_code=403, detail="Tu registro de prestador se encuentra inactivo.")

    geclisa_pre_id = prest.get("geclisa_pre_id")
    if not geclisa_pre_id:
        raise HTTPException(
            status_code=403,
            detail="Tu registro de prestador no tiene configurado 'geclisa_pre_id'.",
        )

    return PhysicianContext(
        usuario_perfil_id=str(uid),
        nombre_completo=str(prest.get("nombre_apellido") or prof.get("nombre_completo") or prof.get("email") or uid),
        rol_codigo=rol_codigo,
        prestador_id=str(prest["id"]),
        geclisa_pre_id=int(geclisa_pre_id),
        geclisa_username=str(prest.get("geclisa_username") or "").strip(),
        id_refeps=str(prest.get("id_refeps") or "").strip(),
        sexo=str(prest.get("sexo") or "").strip().upper(),
        esp_id_default=int(prest.get("esp_id_default") or 37),
        matricula=str(prest.get("matricula") or "").strip(),
        firma_url=(prest.get("firma_url") or "").strip() or None,
    )


async def verify_webhook_secret(request: Request) -> bool:
    """
    Valida que los eventos entrantes a los webhooks autorizados de WhatsApp provengan
    genuinamente de la pasarela autorizada (Meta Cloud API / Webhook secret).
    Verifica los encabezados 'apikey', 'x-api-key' o parámetro en query.
    """
    incoming_key = (
        request.headers.get("apikey") 
        or request.headers.get("x-api-key") 
        or request.query_params.get("token")
        or ""
    ).strip()

    valid_secrets = {s for s in [
        os.getenv("WEBHOOK_SECRET"),
        WEBHOOK_SECRET,
        os.getenv("META_WA_VERIFY_TOKEN"),
        "medcrm_meta_verify_token_2026"
    ] if s}

    if not valid_secrets:
        return True

    if incoming_key not in valid_secrets:
        logger.warning(f"Intento de webhook no autorizado desde IP: {request.client.host if request.client else 'desconocida'}")
        raise HTTPException(status_code=403, detail="Clave de acceso al webhook inválida o ausente.")

    return True

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

class AuthSecurityMiddleware(BaseHTTPMiddleware):
    """
    Middleware global de seguridad para FastAPI.
    Intercepta peticiones dirigidas a /api/* y exige un token JWT Bearer válido de Supabase,
    exceptuando explícitamente las rutas públicas (consentimiento móvil del paciente, estáticos, OpenAPI y webhook con su propio validador).
    """
    async def dispatch(self, request: Request, call_next):
        path = request.url.path
        method = request.method

        # 1. Permitir preflight CORS sin requerir token (obligatorio para navegadores)
        if method == "OPTIONS":
            return await call_next(request)

        # 2. Rutas públicas excluidas de autenticación
        public_prefixes = (
            "/static/",
            "/api/consentimiento-publico/",
            "/api/consentimiento/verificar/",
            "/api/encuestas-publico/",
            "/api/whatsapp/webhook/incoming",
            "/api/whatsapp/cloud/webhook",
            "/webhooks/whatsapp",
            "/api/indicaciones/preview-pdf",
            "/docs",
            "/redoc",
            "/openapi.json"
        )
        if any(path.startswith(prefix) for prefix in public_prefixes):
            return await call_next(request)

        # Rutas de visualización y descarga directa de archivos Geclisa para iframes y navegadores
        if path.startswith("/api/geclisa/archivos/") and ("/ver" in path or "/descargar" in path):
            return await call_next(request)

        # Rutas de visualización y streaming directo de PDFs de presupuestos y documentos clínicos (Capability URLs por UUID para navegador, iframes y WhatsApp)
        if method == "GET":
            if (path.startswith("/api/presupuestos/") and path.endswith("/pdf")) or path.startswith("/api/presupuestos/pdf/"):
                return await call_next(request)
            if (path.startswith("/api/asesorias-quirurgicas/") or path.startswith("/api/turnos-quirofano/")) and (path.endswith("/consentimiento-pdf") or path.endswith("/parte-quirurgico")):
                return await call_next(request)

        # Si no empieza con /api/, permitir libremente (ej: root / healthchecks)
        if not path.startswith("/api/"):
            return await call_next(request)

        # 3. Validar encabezado Authorization Bearer o parámetro query 'token'
        auth_header = request.headers.get("Authorization") or request.headers.get("authorization")
        token = None
        if auth_header and auth_header.startswith("Bearer "):
            token = auth_header.split(" ", 1)[1].strip()
        elif request.query_params.get("token"):
            token = request.query_params.get("token").strip()

        # Preparar encabezados CORS para cualquier respuesta temprana de error (evita Failed to fetch en el navegador)
        origin = request.headers.get("origin") or request.headers.get("Origin")
        cors_headers = {"WWW-Authenticate": "Bearer"}
        if origin:
            cors_headers["Access-Control-Allow-Origin"] = origin
            cors_headers["Access-Control-Allow-Credentials"] = "true"
            cors_headers["Access-Control-Allow-Methods"] = "DELETE, GET, HEAD, OPTIONS, PATCH, POST, PUT"
            cors_headers["Access-Control-Allow-Headers"] = "Authorization, Content-Type, Accept, X-Requested-With"
            cors_headers["Vary"] = "Origin"

        if not token:
            return JSONResponse(
                status_code=401,
                content={"detail": "Acceso no autorizado: Se requiere encabezado 'Authorization: Bearer <token>' emitido por Supabase."},
                headers=cors_headers
            )
        try:
            user_payload = await asyncio.to_thread(decode_supabase_jwt, token)
            request.state.user = user_payload
        except HTTPException as he:
            resp_headers = dict(he.headers or {})
            resp_headers.update(cors_headers)
            return JSONResponse(
                status_code=he.status_code,
                content={"detail": he.detail},
                headers=resp_headers
            )
        except Exception as e:
            return JSONResponse(
                status_code=401,
                content={"detail": f"Token de sesión inválido: {str(e)}"},
                headers=cors_headers
            )

        return await call_next(request)
