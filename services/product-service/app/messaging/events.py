"""
Eventos que publica product-service. Mismo formato que el resto del sistema:
{ "event_id", "event_type", "occurred_at", "source", "data" }
"""

import uuid
from datetime import datetime, timezone
from typing import Any

PRODUCT_LOW_STOCK = "product.low_stock"


def build_event(event_type: str, data: dict[str, Any]) -> dict[str, Any]:
    return {
        "event_id": str(uuid.uuid4()),
        "event_type": event_type,
        "occurred_at": datetime.now(timezone.utc).isoformat(),
        "source": "product-service",
        "data": data,
    }


def product_low_stock(
    product_id: uuid.UUID, sku: str, name: str, stock_available: int, threshold: int
) -> dict[str, Any]:
    """notification-service lo usará para avisar por correo a TODOS los ADMIN."""
    return build_event(
        PRODUCT_LOW_STOCK,
        {
            "product_id": str(product_id),
            "sku": sku,
            "name": name,
            "stock_available": stock_available,
            "threshold": threshold,
        },
    )
