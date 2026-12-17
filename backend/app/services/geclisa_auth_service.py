"""
Gestor de sesiones efímeras en RAM para autenticación Geclisa por médico prescriptor.
Mantiene únicamente el JWT de Geclisa en memoria indexado por usuario_perfil_id;
jamás persiste contraseñas ni escribe tokens médicos en base de datos o logs.
"""

import base64
import hashlib
import json
import logging
import os
import threading
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

from cryptography.fernet import Fernet, InvalidToken

logger = logging.getLogger(__name__)

MAX_SHIFT_SECONDS = 12 * 3600
MAX_IDLE_SECONDS = 4 * 3600


class GeclisaAuthError(Exception):
    """Error de autenticación o discrepancia de identidad contra Geclisa."""

    def __init__(self, message: str, status_code: int = 401):
        super().__init__(message)
        self.status_code = status_code


@dataclass
class GeclisaPhysicianSession:
    usuario_perfil_id: str
    prestador_id: str
    geclisa_username: str
    geclisa_usuario_id: Optional[int]
    access_token: str
    login_at: float
    last_used_at: float
    jwt_expires_at: float

    @property
    def effective_expires_at(self) -> float:
        return min(
            self.jwt_expires_at,
            self.login_at + MAX_SHIFT_SECONDS,
            self.last_used_at + MAX_IDLE_SECONDS,
        )

    def is_expired(self, now: Optional[float] = None) -> bool:
        t = now if now is not None else time.time()
        return t >= self.effective_expires_at - 30


class GeclisaPhysicianSessionManager:
    """
    Almacén thread-safe para tokens JWT Geclisa por médico.
    Usa almacén efímero cifrado en Redis cuando `REDIS_URL` está configurado (multi-worker),
    con fallback automático a memoria del proceso cuando no hay Redis disponible.
    """

    def __init__(self) -> None:
        self._sessions: Dict[str, GeclisaPhysicianSession] = {}
        self._lock = threading.Lock()
        self._redis_client = self._init_redis_client()
        self._fernet = self._init_fernet()

    @staticmethod
    def _init_fernet() -> Optional[Fernet]:
        secret = (
            os.getenv("GECLISA_SESSION_SECRET")
            or os.getenv("SUPABASE_JWT_SECRET")
            or os.getenv("WEBHOOK_SECRET")
            or ""
        ).strip()
        if not secret:
            return None
        digest = hashlib.sha256(secret.encode("utf-8")).digest()
        return Fernet(base64.urlsafe_b64encode(digest))

    @staticmethod
    def _init_redis_client() -> Any:
        redis_url = (os.getenv("REDIS_URL") or "").strip()
        if not redis_url:
            logger.error("REDIS_URL no configurada; sesiones Geclisa caerán a RAM local y pueden fallar entre múltiples workers.")
            return None
        try:
            import redis

            client = redis.Redis.from_url(
                redis_url,
                decode_responses=False,
                socket_connect_timeout=0.5,
                socket_timeout=0.5,
            )
            client.ping()
            return client
        except Exception as exc:
            logger.warning(f"Redis no disponible para sesiones Geclisa, usando RAM local: {exc}")
            return None

    @staticmethod
    def _redis_key(usuario_perfil_id: str) -> str:
        return f"geclisa:physician_session:{usuario_perfil_id}"

    def _save_session(self, session: GeclisaPhysicianSession) -> None:
        key = str(session.usuario_perfil_id)
        if self._redis_client is not None and self._fernet is not None:
            try:
                payload = self._fernet.encrypt(json.dumps(asdict(session)).encode("utf-8"))
                ttl = max(60, int(session.effective_expires_at - time.time()))
                self._redis_client.setex(self._redis_key(key), ttl, payload)
                return
            except Exception as exc:
                logger.warning(f"Error guardando sesión Geclisa en Redis, usando RAM: {exc}")
        with self._lock:
            self._sessions[key] = session

    def _load_session(self, usuario_perfil_id: str) -> Optional[GeclisaPhysicianSession]:
        key = str(usuario_perfil_id)
        if self._redis_client is not None and self._fernet is not None:
            try:
                raw = self._redis_client.get(self._redis_key(key))
                if raw:
                    data = json.loads(self._fernet.decrypt(raw).decode("utf-8"))
                    return GeclisaPhysicianSession(**data)
            except (InvalidToken, Exception) as exc:
                logger.warning(f"No se pudo leer sesión Geclisa desde Redis: {exc}")
        with self._lock:
            return self._sessions.get(key)

    def _delete_session(self, usuario_perfil_id: str) -> None:
        key = str(usuario_perfil_id)
        if self._redis_client is not None:
            try:
                self._redis_client.delete(self._redis_key(key))
            except Exception as exc:
                logger.warning(f"Error eliminando sesión Geclisa en Redis: {exc}")
        with self._lock:
            self._sessions.pop(key, None)

    def login(
        self,
        usuario_perfil_id: str,
        prestador_id: str,
        expected_geclisa_username: str,
        username: str,
        password: str,
        base_url: Optional[str] = None,
    ) -> Dict[str, Any]:
        from app.services.geclisa_client import geclisa_client

        clean_user = (username or "").strip()
        clean_expected = (expected_geclisa_username or "").strip()
        if not clean_user or not password:
            raise GeclisaAuthError("Debés ingresar tu usuario y contraseña de Geclisa.", status_code=400)
        if not clean_expected:
            raise GeclisaAuthError(
                "Tu perfil de prestador no tiene configurado 'geclisa_username'. Solicitá la vinculación en Ajustes.",
                status_code=403,
            )

        target_base = (base_url or geclisa_client.base_url).rstrip("/")
        token_url = f"{target_base}/connect/token"

        try:
            resp = geclisa_client._do_request(
                "POST",
                token_url,
                data={
                    "userName": clean_user,
                    "password": password,
                    "grant_type": "password",
                    "client_id": "geclisaWeb",
                },
                timeout=15,
                allow_retry=False,
            )
        except Exception as exc:
            raise GeclisaAuthError(f"No se pudo conectar con Geclisa para autenticar: {exc}", status_code=502) from exc

        if resp.status_code in (400, 401, 403):
            raise GeclisaAuthError("Credenciales de Geclisa inválidas o usuario no habilitado.", status_code=401)
        if resp.status_code >= 400:
            raise GeclisaAuthError(f"Geclisa rechazó la autenticación (HTTP {resp.status_code}).", status_code=502)

        token_data = resp.json()
        access_token = token_data.get("access_token")
        if not access_token:
            raise GeclisaAuthError("Geclisa no devolvió access_token válido.", status_code=502)

        expires_in = int(token_data.get("expires_in") or 3600)

        # Validación cruzada de identidad contra /api/Usuarios/current usando el token recién emitido
        current_info = geclisa_client.obtener_usuario_actual(token_override=access_token)
        if not isinstance(current_info, dict) or current_info.get("error"):
            raise GeclisaAuthError(
                "No se pudo verificar la identidad del usuario autenticado en Geclisa (/api/Usuarios/current).",
                status_code=502,
            )

        actual_nom = (current_info.get("usuarioNom") or "").strip()
        if not actual_nom or actual_nom.lower() != clean_expected.lower():
            raise GeclisaAuthError(
                f"La sesión Geclisa iniciada ('{actual_nom or 'desconocido'}') no coincide con tu usuario médico asignado ('{clean_expected}').",
                status_code=403,
            )

        now = time.time()
        session = GeclisaPhysicianSession(
            usuario_perfil_id=str(usuario_perfil_id),
            prestador_id=str(prestador_id),
            geclisa_username=actual_nom,
            geclisa_usuario_id=current_info.get("usuarioId"),
            access_token=access_token,
            login_at=now,
            last_used_at=now,
            jwt_expires_at=now + expires_in,
        )

        self._save_session(session)

        return self._serialize_status(session)

    def get_active_token(self, usuario_perfil_id: str) -> Optional[str]:
        key = str(usuario_perfil_id)
        sess = self._load_session(key)
        if not sess:
            return None
        now = time.time()
        if sess.is_expired(now):
            self._delete_session(key)
            return None
        sess.last_used_at = now
        self._save_session(sess)
        return sess.access_token

    def get_session_status(self, usuario_perfil_id: str) -> Dict[str, Any]:
        key = str(usuario_perfil_id)
        sess = self._load_session(key)
        if not sess:
            return {"activa": False, "geclisa_username": None, "expires_at": None}
        now = time.time()
        if sess.is_expired(now):
            self._delete_session(key)
            return {"activa": False, "geclisa_username": None, "expires_at": None}
        return self._serialize_status(sess)

    def invalidate_session(self, usuario_perfil_id: str) -> None:
        self._delete_session(str(usuario_perfil_id))

    @staticmethod
    def _serialize_status(sess: GeclisaPhysicianSession) -> Dict[str, Any]:
        tz_ar = timezone(timedelta(hours=-3))
        exp_dt = datetime.fromtimestamp(sess.effective_expires_at, tz=tz_ar)
        return {
            "activa": True,
            "geclisa_username": sess.geclisa_username,
            "geclisa_usuario_id": sess.geclisa_usuario_id,
            "expires_at": exp_dt.isoformat(),
        }


geclisa_physician_session_manager = GeclisaPhysicianSessionManager()
