"""
Endpoints INTERNOS: solo para otros microservicios (order-service, notification-service...).

- Ruta: /internal/users/{id}  (fuera de /api/v1: el api-gateway NUNCA la expone al público).
- Seguridad: header "X-Service-Key" con la clave compartida (INTERNAL_API_KEY del .env).
  No usa el JWT del usuario: aquí quien llama es un SISTEMA, no una persona.
"""

import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_db, verify_service_key
from app.core.exceptions import UserNotFoundError
from app.repositories.address_repository import AddressRepository
from app.repositories.user_repository import UserRepository
from app.schemas.address import AddressResponse
from app.schemas.internal import InternalContactResponse, InternalUserResponse

# dependencies=[...] -> TODOS los endpoints de este router exigen la X-Service-Key.
router = APIRouter(
    dependencies=[Depends(verify_service_key)],
    responses={401: {"description": "Falta o es inválida la X-Service-Key"}},
)


# Va ANTES de "/{user_id}": si no, FastAPI intentaría leer "admins" como si fuera un id.
@router.get(
    "/admins",
    response_model=list[InternalContactResponse],
    summary="ADMIN activos (para avisarles, por ejemplo, de stock bajo)",
)
def list_active_admins(db: Session = Depends(get_db)):
    admins, _ = UserRepository(db).list_paginated(0, 100, role="ADMIN", is_active=True)
    return admins


@router.get(
    "/{user_id}",
    response_model=InternalUserResponse,
    summary="Datos de un cliente para otro microservicio",
    responses={404: {"description": "El usuario no existe"}},
)
def get_user_for_service(user_id: uuid.UUID, db: Session = Depends(get_db)):
    user = UserRepository(db).get_by_id(user_id)
    if user is None:
        raise UserNotFoundError()

    # Devolvemos el usuario aunque esté INACTIVO: es order-service quien decide
    # qué hacer (por ejemplo, rechazar el pedido con 403). user-service solo informa.
    default_address = AddressRepository(db).get_default(user.id)

    return InternalUserResponse(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        phone=user.phone,
        role=user.role,
        is_active=user.is_active,
        default_address=(
            AddressResponse.model_validate(default_address) if default_address else None
        ),
    )
