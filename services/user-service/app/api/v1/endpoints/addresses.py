"""
Direcciones del usuario conectado: /api/v1/users/me/addresses

Todos los endpoints usan get_current_user: cada cliente maneja SOLO sus direcciones.
"""

import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.models.user import User
from app.schemas.address import AddressCreate, AddressResponse, AddressUpdate
from app.services.address_service import AddressService

router = APIRouter(
    responses={401: {"description": "Sin sesión, token inválido o expirado"}},
)

NOT_FOUND = {404: {"description": "La dirección no existe o no es tuya"}}


def get_address_service(db: Session = Depends(get_db)) -> AddressService:
    return AddressService(db)


@router.get("", response_model=list[AddressResponse], summary="Listar mis direcciones")
def list_addresses(
    user: User = Depends(get_current_user),
    service: AddressService = Depends(get_address_service),
):
    return service.list_for_user(user)


@router.post(
    "",
    response_model=AddressResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Agregar una dirección",
    responses={409: {"description": "Llegaste al máximo de direcciones"}},
)
def create_address(
    data: AddressCreate,
    user: User = Depends(get_current_user),
    service: AddressService = Depends(get_address_service),
):
    return service.create(user, data)


@router.get(
    "/{address_id}", response_model=AddressResponse, summary="Ver una dirección", responses=NOT_FOUND
)
def get_address(
    address_id: uuid.UUID,
    user: User = Depends(get_current_user),
    service: AddressService = Depends(get_address_service),
):
    return service.get(user, address_id)


@router.patch(
    "/{address_id}",
    response_model=AddressResponse,
    summary="Editar una dirección",
    responses=NOT_FOUND,
)
def update_address(
    address_id: uuid.UUID,
    data: AddressUpdate,
    user: User = Depends(get_current_user),
    service: AddressService = Depends(get_address_service),
):
    return service.update(user, address_id, data)


@router.patch(
    "/{address_id}/default",
    response_model=AddressResponse,
    summary="Marcar como dirección principal",
    responses=NOT_FOUND,
)
def set_default_address(
    address_id: uuid.UUID,
    user: User = Depends(get_current_user),
    service: AddressService = Depends(get_address_service),
):
    return service.set_default(user, address_id)


@router.delete(
    "/{address_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Borrar una dirección",
    responses=NOT_FOUND,
)
def delete_address(
    address_id: uuid.UUID,
    user: User = Depends(get_current_user),
    service: AddressService = Depends(get_address_service),
):
    service.delete(user, address_id)
