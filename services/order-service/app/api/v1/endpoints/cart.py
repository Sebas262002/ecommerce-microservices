"""
Mi carrito: /api/v1/cart   (RF-21 y RF-22)

El usuario sale del token (nunca de la URL): cada uno ve y modifica SOLO su carrito.
"""

import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.api.deps import CurrentUser, get_current_user, get_db
from app.schemas.cart import AddItemRequest, CartResponse, UpdateItemRequest
from app.services.cart_service import CartService

router = APIRouter(
    responses={
        401: {"description": "Sin sesión, token inválido o expirado"},
        503: {"description": "product-service no está disponible"},
    },
)


def get_cart_service(db: Session = Depends(get_db)) -> CartService:
    return CartService(db)


@router.get("", response_model=CartResponse, summary="Ver mi carrito (con precios actualizados)")
def view_cart(
    user: CurrentUser = Depends(get_current_user),
    service: CartService = Depends(get_cart_service),
):
    return service.view(user.id)


@router.post(
    "/items",
    response_model=CartResponse,
    summary="Agregar un producto (si ya estaba, se suma la cantidad)",
    responses={
        404: {"description": "El producto no existe o no está a la venta"},
        409: {"description": "No hay stock suficiente"},
    },
)
def add_item(
    data: AddItemRequest,
    user: CurrentUser = Depends(get_current_user),
    service: CartService = Depends(get_cart_service),
):
    return service.add_item(user.id, data.product_id, data.quantity)


@router.patch(
    "/items/{product_id}",
    response_model=CartResponse,
    summary="Cambiar la cantidad de un producto",
    responses={404: {"description": "Ese producto no está en tu carrito"}, 409: {"description": "Sin stock"}},
)
def update_item(
    product_id: uuid.UUID,
    data: UpdateItemRequest,
    user: CurrentUser = Depends(get_current_user),
    service: CartService = Depends(get_cart_service),
):
    return service.update_item(user.id, product_id, data.quantity)


@router.delete(
    "/items/{product_id}",
    response_model=CartResponse,
    summary="Quitar un producto del carrito",
    responses={404: {"description": "Ese producto no está en tu carrito"}},
)
def remove_item(
    product_id: uuid.UUID,
    user: CurrentUser = Depends(get_current_user),
    service: CartService = Depends(get_cart_service),
):
    return service.remove_item(user.id, product_id)


@router.delete("", status_code=status.HTTP_204_NO_CONTENT, summary="Vaciar mi carrito")
def clear_cart(
    user: CurrentUser = Depends(get_current_user),
    service: CartService = Depends(get_cart_service),
):
    service.clear(user.id)
