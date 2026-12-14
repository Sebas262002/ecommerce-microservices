import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_role
from app.models.user import User
from app.schemas.common import PageResponse
from app.schemas.user import UserResponse, UserStatusUpdate
from app.services.user_service import UserService

router = APIRouter(
    dependencies=[Depends(require_role("ADMIN"))],
    responses={
        401: {"description": "Sin token, token inválido o expirado"},
        403: {"description": "El usuario no es ADMIN"},
    },
)


@router.get("", response_model=PageResponse[UserResponse], summary="Listar usuarios (paginado)")
def list_users(
    page: int = Query(1, ge=1, description="Número de página (desde 1)"),
    size: int = Query(10, ge=1, le=100, description="Elementos por página (máx. 100)"),
    role: Literal["CLIENTE", "ADMIN"] | None = Query(None, description="Filtrar por rol"),
    is_active: bool | None = Query(None, description="Filtrar por activos/inactivos"),
    db: Session = Depends(get_db),
):
    return UserService(db).list_users(page, size, role, is_active)


@router.get("/{user_id}", response_model=UserResponse, summary="Ver un usuario por id")
def get_user(user_id: uuid.UUID, db: Session = Depends(get_db)):
    return UserService(db).get_user(user_id)


@router.patch(
    "/{user_id}/unlock",
    response_model=UserResponse,
    summary="Desbloquear un usuario bloqueado por intentos fallidos",
)
def unlock_user(user_id: uuid.UUID, db: Session = Depends(get_db)):
    return UserService(db).unlock(user_id)


@router.patch("/{user_id}/status", response_model=UserResponse, summary="Activar o desactivar un usuario")
def change_status(
    user_id: uuid.UUID,
    data: UserStatusUpdate,
    admin: User = Depends(require_role("ADMIN")),
    db: Session = Depends(get_db),
):
    return UserService(db).set_active(admin, user_id, data.is_active)
