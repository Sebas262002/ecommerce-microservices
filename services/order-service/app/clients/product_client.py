"""Cliente de product-service: precios y stock (Saga pasos 2, 3 y 5)."""

import uuid
from typing import Any

from app.clients.base_client import ServiceClient
from app.core.config import settings


class ProductClient:
    def __init__(self) -> None:
        self._client = ServiceClient("product-service", settings.product_service_url)

    def get_prices(self, product_ids: list[uuid.UUID]) -> dict[str, Any]:
        """RF-11: {"items": [...precio, nombre, stock disponible...], "missing": [ids que no existen]}"""
        body = {"product_ids": [str(p) for p in product_ids]}
        return self._client.request("POST", "/internal/products/prices", json=body).json()

    def reserve(self, order_id: uuid.UUID, items: list[tuple[uuid.UUID, int]]) -> dict[str, Any]:
        """RF-12: reserva TODO o NADA. Sin stock -> DownstreamError 409."""
        body = {
            "order_id": str(order_id),
            "items": [{"product_id": str(pid), "quantity": qty} for pid, qty in items],
        }
        return self._client.request("POST", "/internal/stock/reservations", json=body).json()

    def confirm(self, order_id: uuid.UUID) -> dict[str, Any]:
        """RF-13: el pago salió bien -> las unidades salen de la bodega."""
        return self._client.request("POST", f"/internal/stock/reservations/{order_id}/confirm").json()

    def release(self, order_id: uuid.UUID) -> dict[str, Any]:
        """RF-14: compensación -> devolver las unidades (reservadas o ya confirmadas)."""
        return self._client.request("POST", f"/internal/stock/reservations/{order_id}/release").json()

    def close(self) -> None:
        self._client.close()


product_client = ProductClient()
