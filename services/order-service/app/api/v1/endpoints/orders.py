"""
Pedidos del cliente: /api/v1/orders

  POST /checkout          -> confirma el carrito ejecutando la SAGA (RF-23)
  GET  /me                -> mis pedidos (RF-24)
  GET  /me/{id}           -> detalle de un pedido mío (RF-24)
  POST /me/{id}/cancel    -> cancelar: reembolso + devolución de stock (RF-25)

El cliente sale del token: nadie puede ver ni cancelar pedidos de otra persona.
"""

import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.deps import CurrentUser, get_current_user, get_db
from app.schemas.common import PageResponse
from app.schemas.order import OrderResponse, OrderStatus, OrderSummaryResponse
from app.services.order_saga import CheckoutSaga
from app.services.order_service import OrderService

router = APIRouter(
    responses={401: {"description": "Sin sesión, token inválido o expirado"}},
)

NOT_FOUND = {404: {"description": "El pedido no existe o no es tuyo"}}


def get_order_service(db: Session = Depends(get_db)) -> OrderService:
    return OrderService(db)


@router.post(
    "/checkout",
    response_model=OrderResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Confirmar mi carrito (ejecuta la Saga)",
    responses={
        402: {"description": "Saldo insuficiente: pedido RECHAZADO, stock devuelto"},
        403: {"description": "Cuenta desactivada: no se crea el pedido"},
        404: {"description": "Un producto del carrito ya no está a la venta"},
        409: {"description": "Carrito vacío, sin dirección, sin stock o compra en proceso"},
        503: {"description": "Un servicio no está disponible: pedido RECHAZADO, todo devuelto"},
    },
)
def checkout(user: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    return CheckoutSaga(db).run(user.id)


@router.get(
    "/me",
    response_model=PageResponse[OrderSummaryResponse],
    summary="Mis pedidos (del más reciente al más antiguo)",
)
def list_my_orders(
    page: int = Query(1, ge=1),
    size: int = Query(10, ge=1, le=100),
    status_filter: OrderStatus | None = Query(None, alias="status", description="Filtrar por estado"),
    user: CurrentUser = Depends(get_current_user),
    service: OrderService = Depends(get_order_service),
):
    return service.list_mine(user.id, page, size, status_filter)


@router.get(
    "/me/{order_id}",
    response_model=OrderResponse,
    summary="Detalle de un pedido mío",
    responses=NOT_FOUND,
)
def get_my_order(
    order_id: uuid.UUID,
    user: CurrentUser = Depends(get_current_user),
    service: OrderService = Depends(get_order_service),
):
    return service.get_mine(user.id, order_id)


@router.post(
    "/me/{order_id}/cancel",
    response_model=OrderResponse,
    summary="Cancelar un pedido CONFIRMADO (devuelve el dinero y el stock)",
    responses={
        **NOT_FOUND,
        409: {"description": "El pedido no se puede cancelar (ya enviado, rechazado...)"},
        503: {"description": "No se pudo devolver el dinero ahora: el pedido sigue CONFIRMADO"},
    },
)
def cancel_my_order(
    order_id: uuid.UUID,
    user: CurrentUser = Depends(get_current_user),
    service: OrderService = Depends(get_order_service),
):
    return service.cancel(user.id, order_id)
