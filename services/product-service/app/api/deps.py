"""
Dependencias compartidas por los endpoints (equivale a filtros/beans de Spring).

DIFERENCIA con user-service: aquí NO hay tabla de usuarios. El usuario se arma
SOLO con lo que dice el token (id y rol), que ya viene firmado por user-service.
"""

import secrets
import uuid
from collections.abc import Callable, Generator
from dataclasses import dataclass

import jwt
from fastapi import Depends, Header
from fastapi.security import APIKeyCookie, HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.exceptions import (
    ForbiddenError,
    InvalidServiceKeyError,
    InvalidTokenError,
    NotAuthenticatedError,
    TokenExpiredError,
)
from app.core.config import settings
from app.core.security import decode_access_token
from app.db.session import SessionLocal

# ============================================================
#  Base de datos
# ============================================================


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# ============================================================
#  Autenticación con el JWT de user-service
# ============================================================

bearer_scheme = HTTPBearer(auto_error=False)                      # Postman / otros sistemas
cookie_scheme = APIKeyCookie(name="access_token", auto_error=False)  # Angular (cookie HttpOnly)


@dataclass(frozen=True)
class CurrentUser:
    """Quién hace la petición, según el token. No se consulta ninguna base de datos."""

    id: uuid.UUID
    role: str


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    cookie_token: str | None = Depends(cookie_scheme),
) -> CurrentUser:
    token = credentials.credentials if credentials else cookie_token
    if not token:
        raise NotAuthenticatedError()

    try:
        payload = decode_access_token(token)
        return CurrentUser(id=uuid.UUID(payload["sub"]), role=payload["role"])
    except jwt.ExpiredSignatureError:
        raise TokenExpiredError()
    except (jwt.InvalidTokenError, KeyError, ValueError):
        raise InvalidTokenError()


def require_role(*roles: str) -> Callable[..., CurrentUser]:
    """Restringe un endpoint a ciertos roles (como @PreAuthorize("hasRole('ADMIN')"))."""

    def checker(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        if user.role not in roles:
            raise ForbiddenError()
        return user

    return checker


# ============================================================
#  Endpoints internos (/internal/**): solo otros microservicios
# ============================================================


def verify_service_key(
    x_service_key: str | None = Header(default=None, alias="X-Service-Key"),
) -> None:
    if x_service_key is None or not secrets.compare_digest(
        x_service_key, settings.internal_api_key
    ):
        raise InvalidServiceKeyError()
