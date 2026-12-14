from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db, get_token_payload
from app.core.cookies import clear_auth_cookie, set_auth_cookie
from app.models.user import User
from app.schemas.auth import LoginRequest, RegisterRequest, SessionResponse, TokenResponse
from app.schemas.user import UserResponse
from app.services.auth_service import AuthService

router = APIRouter()


def get_auth_service(db: Session = Depends(get_db)) -> AuthService:
    return AuthService(db)


@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Registrar un nuevo cliente",
    responses={409: {"description": "El email ya está registrado"}},
)
def register(data: RegisterRequest, service: AuthService = Depends(get_auth_service)):
    return service.register(data)


@router.post(
    "/login",
    response_model=TokenResponse,
    summary="Iniciar sesión y obtener un JWT",
    responses={
        401: {"description": "Email o contraseña incorrectos"},
        403: {"description": "Usuario desactivado"},
    },
)
def login(
    data: LoginRequest,
    response: Response,
    service: AuthService = Depends(get_auth_service),
):
    result = service.login(data)
    set_auth_cookie(response, result.access_token)
    return result


@router.get(
    "/session",
    response_model=SessionResponse,
    summary="¿Quién está conectado y cuándo vence su sesión?",
    responses={401: {"description": "Sin sesión, o la sesión expiró"}},
)
def session(
    user: User = Depends(get_current_user),
    payload: dict[str, Any] = Depends(get_token_payload),
):
    return SessionResponse(
        user=UserResponse.model_validate(user),
        expires_at=datetime.fromtimestamp(payload["exp"], tz=UTC),
    )


@router.post(
    "/renew",
    response_model=SessionResponse,
    summary="Renovar la sesión (botón 'Continuar')",
    responses={401: {"description": "Sin sesión, o la sesión ya expiró: hay que hacer login"}},
)
def renew(
    response: Response,
    user: User = Depends(get_current_user),
    service: AuthService = Depends(get_auth_service),
):
    result = service.renew(user)
    set_auth_cookie(response, result.access_token)
    return SessionResponse(
        user=UserResponse.model_validate(user),
        expires_at=datetime.now(UTC) + timedelta(seconds=result.expires_in),
    )


@router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Cerrar sesión (borra la cookie)",
)
def logout(response: Response):
    clear_auth_cookie(response)
