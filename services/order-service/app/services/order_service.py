"""
Pedidos después de la compra (RF-24, RF-25 y RF-26).

  Cliente: ver mis pedidos, ver el detalle, CANCELAR (reembolso + devolución de stock).
  ADMIN:   ver todos los pedidos y marcarlos ENVIADO / ENTREGADO.

Estados (sección 4.2 del enunciado):
    PENDIENTE -> CONFIRMADO -> ENVIADO -> ENTREGADO
                     |
                     v
                 CANCELADO (solo desde CONFIRMADO)
"""

import logging
import math
import uuid

from sqlalchemy.orm import Session

from app.clients.base_client import DownstreamError
from app.clients.payment_client import PaymentClient, payment_client
from app.clients.product_client import ProductClient, product_client
from app.core.exceptions import (
    InvalidStatusTransitionError,
    OrderNotCancellableError,
    OrderNotFoundError,
    ServiceUnavailableError,
)
from app.messaging import events
from app.messaging.publisher import publish_event
from app.models.order import CANCELADO, CONFIRMADO, ENTREGADO, ENVIADO, Order
from app.repositories.order_repository import OrderRepository
from app.schemas.common import PageResponse
from app.schemas.order import AdminOrderSummaryResponse, OrderSummaryResponse

logger = logging.getLogger("uvicorn.error")

# Qué cambios de estado puede hacer el ADMIN: estado actual -> estado nuevo permitido.
ADMIN_TRANSITIONS = {
    CONFIRMADO: ENVIADO,
    ENVIADO: ENTREGADO,
}
STATUS_EVENTS = {ENVIADO: events.ORDER_SHIPPED, ENTREGADO: events.ORDER_DELIVERED}


class OrderService:
    def __init__(
        self,
        db: Session,
        products: ProductClient = product_client,
        payments: PaymentClient = payment_client,
    ) -> None:
        self.db = db
        self.orders = OrderRepository(db)
        self.products = products
        self.payments = payments

    # ---------- RF-24: mis pedidos ----------

    def list_mine(
        self, user_id: uuid.UUID, page: int, size: int, status: str | None
    ) -> PageResponse[OrderSummaryResponse]:
        items, total = self.orders.search((page - 1) * size, size, user_id=user_id, status=status)
        return _page(items, total, page, size, OrderSummaryResponse)

    def get_mine(self, user_id: uuid.UUID, order_id: uuid.UUID) -> Order:
        order = self.orders.get(order_id)
        # Si existe pero es de OTRO cliente -> 404 (no le decimos que existe). Caso S3.
        if order is None or order.user_id != user_id:
            raise OrderNotFoundError()
        return order

    # ---------- RF-25: cancelar ----------

    def cancel(self, user_id: uuid.UUID, order_id: uuid.UUID) -> Order:
        order = self.orders.get_for_update(order_id)  # bloqueado hasta el commit
        if order is None or order.user_id != user_id:
            self.db.rollback()
            raise OrderNotFoundError()

        if order.status != CONFIRMADO:
            self.db.rollback()
            if order.status in (ENVIADO, ENTREGADO):
                raise OrderNotCancellableError("El pedido ya fue enviado: no se puede cancelar")
            raise OrderNotCancellableError(
                f"Solo se pueden cancelar pedidos confirmados (este está {order.status})"
            )

        # 1. Devolver el dinero. 2. Devolver el stock a la bodega.
        # Si algo falla, el pedido SIGUE CONFIRMADO y el cliente puede reintentar: las dos
        # operaciones son idempotentes (no devuelven dos veces).
        try:
            self.payments.refund(order.id)
            self.products.release(order.id)
        except (ServiceUnavailableError, DownstreamError) as e:
            self.db.rollback()
            logger.error("Cancelación de %s incompleta: %s", order.code, e)
            raise ServiceUnavailableError(
                "No se pudo completar la cancelación en este momento. Intenta de nuevo en unos minutos."
            ) from e

        order.status = CANCELADO
        self.db.commit()
        self.db.refresh(order)
        logger.info("Pedido %s CANCELADO (dinero y stock devueltos)", order.code)
        publish_event(events.order_event(events.ORDER_CANCELLED, order))
        return order

    # ---------- RF-26: ADMIN ----------

    def admin_list(
        self, page: int, size: int, status: str | None, code: str | None
    ) -> PageResponse[AdminOrderSummaryResponse]:
        items, total = self.orders.search((page - 1) * size, size, status=status, code=code)
        return _page(items, total, page, size, AdminOrderSummaryResponse)

    def admin_get(self, order_id: uuid.UUID) -> Order:
        order = self.orders.get(order_id)
        if order is None:
            raise OrderNotFoundError()
        return order

    def admin_change_status(self, order_id: uuid.UUID, new_status: str) -> Order:
        order = self.orders.get_for_update(order_id)
        if order is None:
            self.db.rollback()
            raise OrderNotFoundError()

        if order.status == new_status:
            self.db.rollback()
            return order  # ya estaba así (reintento): no se hace nada ni se publica otro evento

        if ADMIN_TRANSITIONS.get(order.status) != new_status:
            self.db.rollback()
            raise InvalidStatusTransitionError(
                f"Un pedido {order.status} no se puede marcar como {new_status}"
            )

        order.status = new_status
        self.db.commit()
        self.db.refresh(order)
        logger.info("Pedido %s -> %s", order.code, new_status)
        publish_event(events.order_event(STATUS_EVENTS[new_status], order))
        return order


def _page(orders: list[Order], total: int, page: int, size: int, schema) -> PageResponse:
    return PageResponse(
        items=[
            schema.model_validate(
                {
                    **{k: getattr(o, k) for k in ("id", "code", "status", "total", "created_at", "user_id")},
                    "items_count": sum(i.quantity for i in o.items),
                }
            )
            for o in orders
        ],
        total=total,
        page=page,
        size=size,
        pages=math.ceil(total / size) if total else 0,
    )
