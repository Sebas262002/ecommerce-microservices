import secrets
import uuid
from collections.abc import Callable, Generator
from typing import Any

import jwt
from fastapi import Depends, Header
from fastapi.security import APIKeyCookie, HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.exceptions import (
    ForbiddenError,
    InvalidServiceKeyError,
    InvalidTokenError,
    NotAuthenticatedError,
    TokenExpiredError,
    UserInactiveError,
)
from app.core.security import decode_access_token
from app.db.session import SessionLocal
from app.models.user import User
from app.repositories.user_repository import UserRepository

# ============================================================
#  Base de datos
# ============================================================


def get_db() -> Generator[Session, None, None]:
    """
    Entrega una sesión de BD a cada endpoint y la cierra al terminar,
    aunque ocurra un error.
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# ============================================================
#  Autenticación (equivale al filtro JWT de Spring Security)
# ============================================================

# El token puede llegar de DOS formas:
#   1. Header "Authorization: Bearer <token>"  -> Postman, apps móviles, otros sistemas.
#   2. Cookie HttpOnly "access_token"           -> Angular (el navegador la envía sola).
# auto_error=False → si falta, NO responde solo: lo manejamos nosotros para
# devolver siempre 401 con nuestro formato de error.
# Además hace que Swagger (/docs) muestre el botón "Authorize".
bearer_scheme = HTTPBearer(auto_error=False)
cookie_scheme = APIKeyCookie(name=settings.cookie_name, auto_error=False)


def get_token(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    cookie_token: str | None = Depends(cookie_scheme),
) -> str:
    """Obtiene el token: primero el header (si viene), si no, la cookie."""
    if credentials is not None:
        return credentials.credentials
    if cookie_token:
        return cookie_token
    raise NotAuthenticatedError()


def get_token_payload(token: str = Depends(get_token)) -> dict[str, Any]:
    """Valida firma y expiración, y devuelve el contenido del token (sub, role, exp...)."""
    try:
        payload = decode_access_token(token)
        uuid.UUID(payload["sub"])  # el "sub" debe ser un UUID válido
    except jwt.ExpiredSignatureError:
        raise TokenExpiredError()
    except (jwt.InvalidTokenError, KeyError, ValueError):
        raise InvalidTokenError()
    return payload


def get_current_user(
    payload: dict[str, Any] = Depends(get_token_payload),
    db: Session = Depends(get_db),
) -> User:
    """
    Devuelve el usuario dueño del token. Úsalo en cualquier endpoint protegido:
        def mi_endpoint(user: User = Depends(get_current_user)): ...
    """
    user_id = uuid.UUID(payload["sub"])

    # 3. ¿El usuario sigue existiendo y está activo?
    #    (un ADMIN pudo desactivarlo después de que se emitió el token)
    user = UserRepository(db).get_by_id(user_id)
    if user is None:
        raise InvalidTokenError()
    if not user.is_active:
        raise UserInactiveError()

    return user


# ============================================================
#  Endpoints internos (/internal/**): solo otros microservicios
# ============================================================


def verify_service_key(
    x_service_key: str | None = Header(default=None, alias="X-Service-Key"),
) -> None:
    """
    Verifica el header "X-Service-Key" (la clave compartida entre microservicios).
    No es un JWT de usuario: identifica a un SISTEMA de confianza, no a una persona.
    """
    # compare_digest compara en tiempo constante: no deja adivinar la clave
    # midiendo cuánto tarda la respuesta (ataque de tiempo).
    if x_service_key is None or not secrets.compare_digest(
        x_service_key, settings.internal_api_key
    ):
        raise InvalidServiceKeyError()


def require_role(*roles: str) -> Callable[..., User]:
    """
    Restringe un endpoint a ciertos roles (equivale a @PreAuthorize("hasRole(...)")):
        def solo_admin(user: User = Depends(require_role("ADMIN"))): ...
    """

    def checker(user: User = Depends(get_current_user)) -> User:
        if user.role not in roles:
            raise ForbiddenError()
        return user

    return checker
