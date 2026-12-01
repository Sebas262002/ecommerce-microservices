import uuid
from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict

OrderStatus = Literal["PENDIENTE", "CONFIRMADO", "RECHAZADO", "CANCELADO", "ENVIADO", "ENTREGADO"]


class OrderItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    product_id: uuid.UUID
    product_name: str     # copia al momento de comprar
    unit_price: Decimal   # copia al momento de comprar
    quantity: int
    subtotal: Decimal


class OrderResponse(BaseModel):
    """Detalle completo de un pedido."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    code: str             # ORD-2026-000001
    status: str
    total: Decimal
    shipping_address: str
    rejection_reason: str | None
    items: list[OrderItemResponse]
    created_at: datetime
    updated_at: datetime


class OrderSummaryResponse(BaseModel):
    """Una fila de la lista de pedidos (sin el detalle de productos)."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    code: str
    status: str
    total: Decimal
    items_count: int
    created_at: datetime


class AdminOrderSummaryResponse(OrderSummaryResponse):
    """El ADMIN además ve de qué cliente es el pedido."""

    user_id: uuid.UUID


class AdminOrderResponse(OrderResponse):
    user_id: uuid.UUID


class OrderStatusUpdate(BaseModel):
    """Body de PATCH /admin/orders/{id}/status. El ADMIN solo puede despachar o entregar."""

    status: Literal["ENVIADO", "ENTREGADO"]
