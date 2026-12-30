"""
Gestor de sesiones efímeras para autenticación Geclisa por médico y delegación híbrida (C + B).
Mantiene únicamente el JWT de Geclisa cifrado en Redis (o RAM solo para flujo directo 1:1);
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
from typing import Any, Dict, List, Optional

from cryptography.fernet import Fernet, InvalidToken

logger = logging.getLogger(__name__)

MAX_SHIFT_SECONDS = 12 * 3600
MAX_IDLE_SECONDS = 4 * 3600

DELEGATED_MAX_SHIFT_SECONDS = int(os.getenv("GECLISA_DELEGATED_MAX_SHIFT_SECONDS") or str(8 * 3600))
DELEGATED_MAX_IDLE_SECONDS = int(os.getenv("GECLISA_DELEGATED_IDLE_SECONDS") or str(2 * 3600))
DELEGATED_LOGIN_MAX_FAILS = 3
DELEGATED_LOGIN_FAIL_WINDOW_SECONDS = 300
LAST_USED_THROTTLE_SECONDS = 60
REDIS_RETRY_BACKOFF_SECONDS = 15.0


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
    loaded_by_usuario_id: Optional[str] = None
    max_shift_seconds: int = MAX_SHIFT_SECONDS
    max_idle_seconds: int = MAX_IDLE_SECONDS

    @property
    def effective_expires_at(self) -> float:
        return min(
            self.jwt_expires_at,
            self.login_at + int(self.max_shift_seconds or MAX_SHIFT_SECONDS),
            self.last_used_at + int(self.max_idle_seconds or MAX_IDLE_SECONDS),
        )

    def is_expired(self, now: Optional[float] = None) -> bool:
        t = now if now is not None else time.time()
        return t >= self.effective_expires_at - 30


class GeclisaPhysicianSessionManager:
    """
    Almacén thread-safe para tokens JWT Geclisa.
    - Flujo directo 1:1 / Camino C: clave `geclisa:physician_session:{usuario_perfil_id}`.
    - Flujo delegado Camino B: clave `geclisa:delegated_physician:{prestador_id}`,
      exige `REDIS_URL` activa y `GECLISA_SESSION_SECRET` dedicada (mín. 32 chars).
    """

    def __init__(self) -> None:
        self._sessions: Dict[str, GeclisaPhysicianSession] = {}
        self._lock = threading.Lock()
        self._redis_client: Any = None
        self._redis_last_attempt: float = 0.0
        self._fernet: Optional[Fernet] = self._init_fernet()
        self._delegated_fernet: Optional[Fernet] = self._init_dedicated_delegated_fernet()
        self._get_redis_client(force=True)

    @staticmethod
    def _init_dedicated_delegated_fernet() -> Optional[Fernet]:
        secret = (os.getenv("GECLISA_SESSION_SECRET") or "").strip()
        if len(secret) < 32:
            return None
        digest = hashlib.sha256(secret.encode("utf-8")).digest()
        return Fernet(base64.urlsafe_b64encode(digest))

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

    def _get_redis_client(self, force: bool = False) -> Any:
        now = time.time()
        if self._redis_client is not None:
            return self._redis_client
        if not force and (now - self._redis_last_attempt) < REDIS_RETRY_BACKOFF_SECONDS:
            return None
        self._redis_last_attempt = now
        redis_url = (os.getenv("REDIS_URL") or "").strip()
        if not redis_url:
            if force:
                logger.error("REDIS_URL no configurada; sesiones Geclisa directas caerán a RAM local y delegación Camino B devolverá HTTP 503.")
            return None
        try:
            import redis

            client = redis.Redis.from_url(
                redis_url,
                decode_responses=False,
                socket_connect_timeout=1.0,
                socket_timeout=1.0,
            )
            client.ping()
            with self._lock:
                self._redis_client = client
            return client
        except Exception as exc:
            logger.warning(f"Redis no disponible para sesiones Geclisa: {exc}")
            with self._lock:
                self._redis_client = None
            return None

    def _require_delegated_infra(self) -> tuple[Any, Fernet]:
        # Reevaluar secreto dedicado por si se inyectó en env luego del import (tests/runtime)
        if self._delegated_fernet is None:
            self._delegated_fernet = self._init_dedicated_delegated_fernet()
        if self._delegated_fernet is None:
            raise GeclisaAuthError(
                "GECLISA_SESSION_SECRET no está configurada o tiene menos de 32 caracteres. Operación delegada bloqueada.",
                status_code=503,
            )
        client = self._get_redis_client()
        if client is None:
            raise GeclisaAuthError(
                "Redis no está disponible para gestionar sesiones delegadas de Geclisa.",
                status_code=503,
            )
        return client, self._delegated_fernet

    @staticmethod
    def _redis_key(usuario_perfil_id: str) -> str:
        return f"geclisa:physician_session:{usuario_perfil_id}"

    @staticmethod
    def _delegated_redis_key(prestador_id: str) -> str:
        return f"geclisa:delegated_physician:{prestador_id}"

    @staticmethod
    def _login_fail_redis_key(prestador_id: str) -> str:
        return f"geclisa:login_fail:{prestador_id}"

    def _mark_redis_down(self, exc: Exception) -> None:
        logger.warning(f"Error de conexión Redis en sesiones Geclisa: {exc}")
        with self._lock:
            self._redis_client = None

    def _save_session(self, session: GeclisaPhysicianSession) -> None:
        key = str(session.usuario_perfil_id)
        client = self._get_redis_client()
        if client is not None and self._fernet is not None:
            try:
                payload = self._fernet.encrypt(json.dumps(asdict(session)).encode("utf-8"))
                ttl = max(60, int(session.effective_expires_at - time.time()))
                client.setex(self._redis_key(key), ttl, payload)
                return
            except Exception as exc:
                self._mark_redis_down(exc)
        with self._lock:
            self._sessions[key] = session

    def _load_session(self, usuario_perfil_id: str) -> Optional[GeclisaPhysicianSession]:
        key = str(usuario_perfil_id)
        client = self._get_redis_client()
        if client is not None and self._fernet is not None:
            try:
                raw = client.get(self._redis_key(key))
                if raw:
                    data = json.loads(self._fernet.decrypt(raw).decode("utf-8"))
                    return GeclisaPhysicianSession(**data)
            except InvalidToken:
                logger.warning(f"Token cifrado corrupto en Redis para usuario {key}; eliminando clave.")
                self._delete_session(key)
                return None
            except Exception as exc:
                self._mark_redis_down(exc)
        with self._lock:
            return self._sessions.get(key)

    def _delete_session(self, usuario_perfil_id: str) -> None:
        key = str(usuario_perfil_id)
        client = self._get_redis_client()
        if client is not None:
            try:
                client.delete(self._redis_key(key))
            except Exception as exc:
                self._mark_redis_down(exc)
        with self._lock:
            self._sessions.pop(key, None)

    def _save_delegated_session(self, session: GeclisaPhysicianSession) -> None:
        client, fernet = self._require_delegated_infra()
        payload = fernet.encrypt(json.dumps(asdict(session)).encode("utf-8"))
        ttl = max(60, int(session.effective_expires_at - time.time()))
        try:
            client.setex(self._delegated_redis_key(session.prestador_id), ttl, payload)
        except Exception as exc:
            self._mark_redis_down(exc)
            raise GeclisaAuthError("No se pudo guardar la sesión delegada en Redis.", status_code=503) from exc

    def _load_delegated_session(self, prestador_id: str) -> Optional[GeclisaPhysicianSession]:
        client, fernet = self._require_delegated_infra()
        rkey = self._delegated_redis_key(str(prestador_id))
        try:
            raw = client.get(rkey)
        except Exception as exc:
            self._mark_redis_down(exc)
            raise GeclisaAuthError("No se pudo consultar la sesión delegada en Redis.", status_code=503) from exc
        if not raw:
            return None
        try:
            data = json.loads(fernet.decrypt(raw).decode("utf-8"))
            return GeclisaPhysicianSession(**data)
        except (InvalidToken, ValueError, TypeError):
            logger.warning(f"Sesión delegada corrupta o con secreto rotado en Redis para prestador {prestador_id}; eliminando.")
            try:
                client.delete(rkey)
            except Exception:
                pass
            return None

    def _check_login_rate_limit(self, prestador_id: str) -> None:
        client, _ = self._require_delegated_infra()
        try:
            raw_count = client.get(self._login_fail_redis_key(str(prestador_id)))
            count = int(raw_count) if raw_count else 0
            if count >= DELEGATED_LOGIN_MAX_FAILS:
                raise GeclisaAuthError(
                    "Demasiados intentos fallidos para este médico. Esperá 5 minutos antes de reintentar para evitar bloquear su cuenta en Geclisa.",
                    status_code=429,
                )
        except GeclisaAuthError:
            raise
        except Exception as exc:
            self._mark_redis_down(exc)

    def _record_login_failure(self, prestador_id: str) -> None:
        client = self._get_redis_client()
        if client is None:
            return
        fkey = self._login_fail_redis_key(str(prestador_id))
        try:
            new_val = client.incr(fkey)
            if int(new_val) == 1:
                client.expire(fkey, DELEGATED_LOGIN_FAIL_WINDOW_SECONDS)
        except Exception as exc:
            self._mark_redis_down(exc)

    def _clear_login_failures(self, prestador_id: str) -> None:
        client = self._get_redis_client()
        if client is None:
            return
        try:
            client.delete(self._login_fail_redis_key(str(prestador_id)))
        except Exception as exc:
            self._mark_redis_down(exc)

    def _authenticate_against_geclisa(
        self,
        username: str,
        password: str,
        expected_geclisa_username: Optional[str],
        base_url: Optional[str] = None,
    ) -> tuple[str, int, Dict[str, Any]]:
        from app.services.geclisa_client import geclisa_client

        clean_user = (username or "").strip()
        clean_expected = (expected_geclisa_username or "").strip()
        if not clean_user or not password:
            raise GeclisaAuthError("Debés ingresar tu usuario y contraseña de Geclisa.", status_code=400)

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
        expected_check = clean_expected or clean_user
        if not actual_nom or actual_nom.lower() != expected_check.lower():
            raise GeclisaAuthError(
                f"La sesión Geclisa iniciada ('{actual_nom or 'desconocido'}') no coincide con el usuario asignado ('{expected_check}').",
                status_code=403,
            )

        return access_token, expires_in, current_info

    def login(
        self,
        usuario_perfil_id: str,
        prestador_id: str,
        expected_geclisa_username: str,
        username: str,
        password: str,
        base_url: Optional[str] = None,
        allow_unlinked_coordinator: bool = False,
    ) -> Dict[str, Any]:
        clean_expected = (expected_geclisa_username or "").strip()
        if not clean_expected and not allow_unlinked_coordinator:
            raise GeclisaAuthError(
                "Tu perfil de prestador no tiene configurado 'geclisa_username'. Solicitá la vinculación en Ajustes.",
                status_code=403,
            )

        access_token, expires_in, current_info = self._authenticate_against_geclisa(
            username=username,
            password=password,
            expected_geclisa_username=clean_expected or None,
            base_url=base_url,
        )

        now = time.time()
        session = GeclisaPhysicianSession(
            usuario_perfil_id=str(usuario_perfil_id),
            prestador_id=str(prestador_id or ""),
            geclisa_username=(current_info.get("usuarioNom") or "").strip(),
            geclisa_usuario_id=current_info.get("usuarioId"),
            access_token=access_token,
            login_at=now,
            last_used_at=now,
            jwt_expires_at=now + expires_in,
            loaded_by_usuario_id=str(usuario_perfil_id),
            max_shift_seconds=MAX_SHIFT_SECONDS,
            max_idle_seconds=MAX_IDLE_SECONDS,
        )

        self._save_session(session)
        return self._serialize_status(session)

    def login_delegated_physician(
        self,
        prestador_id: str,
        expected_geclisa_username: str,
        username: str,
        password: str,
        loaded_by_usuario_id: str,
        base_url: Optional[str] = None,
    ) -> Dict[str, Any]:
        clean_expected = (expected_geclisa_username or "").strip()
        if not clean_expected:
            raise GeclisaAuthError(
                "El prestador seleccionado no tiene configurado 'geclisa_username' en Ajustes.",
                status_code=403,
            )

        self._check_login_rate_limit(prestador_id)

        try:
            access_token, expires_in, current_info = self._authenticate_against_geclisa(
                username=username,
                password=password,
                expected_geclisa_username=clean_expected,
                base_url=base_url,
            )
        except GeclisaAuthError as exc:
            if exc.status_code in (401, 403):
                self._record_login_failure(prestador_id)
            raise

        self._clear_login_failures(prestador_id)

        now = time.time()
        session = GeclisaPhysicianSession(
            usuario_perfil_id=str(loaded_by_usuario_id),
            prestador_id=str(prestador_id),
            geclisa_username=(current_info.get("usuarioNom") or "").strip(),
            geclisa_usuario_id=current_info.get("usuarioId"),
            access_token=access_token,
            login_at=now,
            last_used_at=now,
            jwt_expires_at=now + expires_in,
            loaded_by_usuario_id=str(loaded_by_usuario_id),
            max_shift_seconds=DELEGATED_MAX_SHIFT_SECONDS,
            max_idle_seconds=DELEGATED_MAX_IDLE_SECONDS,
        )

        self._save_delegated_session(session)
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
        if (now - sess.last_used_at) >= LAST_USED_THROTTLE_SECONDS:
            sess.last_used_at = now
            client = self._get_redis_client()
            if client is not None and self._fernet is not None:
                try:
                    # Solo actualizar si la clave aún existe (evita resucitar un logout concurrente)
                    payload = self._fernet.encrypt(json.dumps(asdict(sess)).encode("utf-8"))
                    ttl = max(60, int(sess.effective_expires_at - now))
                    client.set(self._redis_key(key), payload, ex=ttl, xx=True)
                except Exception as exc:
                    self._mark_redis_down(exc)
            else:
                with self._lock:
                    if key in self._sessions:
                        self._sessions[key] = sess
        return sess.access_token

    def get_delegated_physician_token(
        self,
        prestador_id: str,
        direct_usuario_perfil_id: Optional[str] = None,
    ) -> Optional[str]:
        sess = self._load_delegated_session(prestador_id)
        now = time.time()
        if sess:
            if sess.is_expired(now):
                self.invalidate_delegated_physician(prestador_id)
                sess = None
            else:
                if (now - sess.last_used_at) >= LAST_USED_THROTTLE_SECONDS:
                    client, fernet = self._require_delegated_infra()
                    sess.last_used_at = now
                    try:
                        payload = fernet.encrypt(json.dumps(asdict(sess)).encode("utf-8"))
                        ttl = max(60, int(sess.effective_expires_at - now))
                        client.set(self._delegated_redis_key(str(prestador_id)), payload, ex=ttl, xx=True)
                    except Exception as exc:
                        self._mark_redis_down(exc)
                return sess.access_token

        # Evitar split-brain: si el médico ya tiene sesión directa activa, reutilizarla
        if direct_usuario_perfil_id:
            return self.get_active_token(direct_usuario_perfil_id)
        return None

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

    def get_delegated_physician_status(
        self,
        prestador_id: str,
        direct_usuario_perfil_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        try:
            sess = self._load_delegated_session(prestador_id)
        except GeclisaAuthError:
            return {"activa": False, "geclisa_username": None, "expires_at": None, "infra_unavailable": True}
        now = time.time()
        if sess:
            if sess.is_expired(now):
                self.invalidate_delegated_physician(prestador_id)
            else:
                out = self._serialize_status(sess)
                out["origen_sesion"] = "delegada"
                return out
        if direct_usuario_perfil_id:
            direct = self.get_session_status(direct_usuario_perfil_id)
            if direct.get("activa"):
                direct["origen_sesion"] = "directa"
                return direct
        return {"activa": False, "geclisa_username": None, "expires_at": None}

    def list_delegated_statuses(self, prestadores: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
        """Consulta por MGET en Redis el estado de Camino B para múltiples prestadores."""
        result: Dict[str, Dict[str, Any]] = {}
        if not prestadores:
            return result
        try:
            client, fernet = self._require_delegated_infra()
        except GeclisaAuthError:
            for p in prestadores:
                result[str(p["id"])] = {
                    "activa": False,
                    "geclisa_username": None,
                    "expires_at": None,
                    "infra_unavailable": True,
                }
            return result

        ids = [str(p["id"]) for p in prestadores]
        keys = [self._delegated_redis_key(pid) for pid in ids]
        try:
            raw_list = client.mget(keys)
        except Exception as exc:
            self._mark_redis_down(exc)
            for pid in ids:
                result[pid] = {
                    "activa": False,
                    "geclisa_username": None,
                    "expires_at": None,
                    "infra_unavailable": True,
                }
            return result

        now = time.time()
        for p, pid, raw in zip(prestadores, ids, raw_list):
            if raw:
                try:
                    data = json.loads(fernet.decrypt(raw).decode("utf-8"))
                    sess = GeclisaPhysicianSession(**data)
                    if not sess.is_expired(now):
                        out = self._serialize_status(sess)
                        out["origen_sesion"] = "delegada"
                        result[pid] = out
                        continue
                    self.invalidate_delegated_physician(pid)
                except (InvalidToken, ValueError, TypeError):
                    self.invalidate_delegated_physician(pid)
            direct_uid = p.get("usuario_perfil_id")
            if direct_uid:
                direct = self.get_session_status(str(direct_uid))
                if direct.get("activa"):
                    direct["origen_sesion"] = "directa"
                    result[pid] = direct
                    continue
            result[pid] = {"activa": False, "geclisa_username": None, "expires_at": None}
        return result

    def invalidate_session(self, usuario_perfil_id: str) -> None:
        self._delete_session(str(usuario_perfil_id))

    def invalidate_delegated_physician(self, prestador_id: str) -> None:
        client = self._get_redis_client()
        if client is not None:
            try:
                client.delete(self._delegated_redis_key(str(prestador_id)))
            except Exception as exc:
                self._mark_redis_down(exc)

    @staticmethod
    def _serialize_status(sess: GeclisaPhysicianSession) -> Dict[str, Any]:
        tz_ar = timezone(timedelta(hours=-3))
        exp_dt = datetime.fromtimestamp(sess.effective_expires_at, tz=tz_ar)
        return {
            "activa": True,
            "geclisa_username": sess.geclisa_username,
            "geclisa_usuario_id": sess.geclisa_usuario_id,
            "expires_at": exp_dt.isoformat(),
            "loaded_by_usuario_id": sess.loaded_by_usuario_id,
        }


geclisa_physician_session_manager = GeclisaPhysicianSessionManager()
