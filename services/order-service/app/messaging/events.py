"""
Eventos que publica order-service. Formato común del sistema:
{ "event_id", "event_type", "occurred_at", "source", "data" }

notification-service los escuchará para mandar los correos al cliente.
"""

import uuid
from datetime import datetime, timezone
from typing import Any

from app.models.order import Order

ORDER_CONFIRMED = "order.confirmed"
ORDER_REJECTED = "order.rejected"
ORDER_CANCELLED = "order.cancelled"
ORDER_SHIPPED = "order.shipped"
ORDER_DELIVERED = "order.delivered"


def build_event(event_type: str, data: dict[str, Any]) -> dict[str, Any]:
    return {
        "event_id": str(uuid.uuid4()),
        "event_type": event_type,
        "occurred_at": datetime.now(timezone.utc).isoformat(),
        "source": "order-service",
        "data": data,
    }


def order_event(event_type: str, order: Order) -> dict[str, Any]:
    """Todos los eventos de pedidos llevan el resumen del pedido (para armar el correo)."""
    return build_event(
        event_type,
        {
            "order_id": str(order.id),
            "code": order.code,
            "user_id": str(order.user_id),
            "status": order.status,
            "total": str(order.total),
            "reason": order.rejection_reason,
            "items": [
                {
                    "product_name": i.product_name,
                    "quantity": i.quantity,
                    "unit_price": str(i.unit_price),
                    "subtotal": str(i.subtotal),
                }
                for i in order.items
            ],
        },
    )
