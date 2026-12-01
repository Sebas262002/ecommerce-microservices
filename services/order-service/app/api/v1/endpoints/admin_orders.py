"""
Administración de pedidos (RF-26). SOLO ADMIN: /api/v1/admin/orders

  GET   ""               -> todos los pedidos (filtro por estado y por código)
  GET   /{id}            -> detalle de cualquier pedido
  PATCH /{id}/status     -> marcar ENVIADO o ENTREGADO (publica order.shipped / order.delivered)
"""

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_role
from app.schemas.common import PageResponse
from app.schemas.order import (
    AdminOrderResponse,
    AdminOrderSummaryResponse,
    OrderStatus,
    OrderStatusUpdate,
)
from app.services.order_service import OrderService

router = APIRouter(
    dependencies=[Depends(require_role("ADMIN"))],
    responses={
        401: {"description": "Sin token, token inválido o expirado"},
        403: {"description": "No eres ADMIN"},
    },
)


def get_order_service(db: Session = Depends(get_db)) -> OrderService:
    return OrderService(db)


@router.get("", response_model=PageResponse[AdminOrderSummaryResponse], summary="Todos los pedidos")
def list_orders(
    page: int = Query(1, ge=1),
    size: int = Query(10, ge=1, le=100),
    status_filter: OrderStatus | None = Query(None, alias="status", description="Filtrar por estado"),
    code: str | None = Query(None, max_length=20, description="Buscar por código (ej: 000007)"),
    service: OrderService = Depends(get_order_service),
):
    return service.admin_list(page, size, status_filter, code)


@router.get(
    "/{order_id}",
    response_model=AdminOrderResponse,
    summary="Detalle de cualquier pedido",
    responses={404: {"description": "El pedido no existe"}},
)
def get_order(order_id: uuid.UUID, service: OrderService = Depends(get_order_service)):
    return service.admin_get(order_id)


@router.patch(
    "/{order_id}/status",
    response_model=AdminOrderResponse,
    summary="Marcar el pedido como ENVIADO o ENTREGADO",
    responses={
        404: {"description": "El pedido no existe"},
        409: {"description": "Cambio de estado no permitido (ej: entregar algo no enviado)"},
    },
)
def change_status(
    order_id: uuid.UUID,
    data: OrderStatusUpdate,
    service: OrderService = Depends(get_order_service),
):
    return service.admin_change_status(order_id, data.status)
