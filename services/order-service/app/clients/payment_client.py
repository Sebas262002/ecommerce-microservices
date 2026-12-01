"""Cliente de payment-service: cobrar y reembolsar (Saga paso 4 y compensaciones)."""

import uuid
from decimal import Decimal
from typing import Any

from app.clients.base_client import ServiceClient
from app.core.config import settings


class PaymentClient:
    def __init__(self) -> None:
        self._client = ServiceClient("payment-service", settings.payment_service_url)

    def charge(self, order_id: uuid.UUID, user_id: uuid.UUID, amount: Decimal) -> dict[str, Any]:
        """RF-19: cobrar. Saldo insuficiente -> DownstreamError 402. Idempotente por order_id."""
        body = {"order_id": str(order_id), "user_id": str(user_id), "amount": str(amount)}
        return self._client.request("POST", "/internal/payments/charge", json=body).json()

    def refund(self, order_id: uuid.UUID) -> dict[str, Any]:
        """RF-20: compensación -> devolver exactamente lo cobrado. Idempotente."""
        return self._client.request(
            "POST", "/internal/payments/refund", json={"order_id": str(order_id)}
        ).json()

    def status(self, order_id: uuid.UUID) -> dict[str, Any]:
        """¿Ese pedido está cobrado / reembolsado?"""
        return self._client.request("GET", f"/internal/payments/{order_id}").json()

    def close(self) -> None:
        self._client.close()


payment_client = PaymentClient()
