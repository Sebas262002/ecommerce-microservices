"""DTOs de los endpoints INTERNOS de pagos (los usa order-service)."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, Field

Amount = Annotated[Decimal, Field(gt=0, max_digits=12, decimal_places=2)]


class ChargeRequest(BaseModel):
    """RF-19: cobrar un pedido."""

    order_id: uuid.UUID
    user_id: uuid.UUID
    amount: Amount = Field(examples=["449.00"])


class RefundRequest(BaseModel):
    """RF-20: reembolsar un pedido (se devuelve EXACTAMENTE lo que se cobró)."""

    order_id: uuid.UUID


class PaymentResponse(BaseModel):
    """Un cobro o un reembolso."""

    order_id: uuid.UUID
    user_id: uuid.UUID
    transaction_id: uuid.UUID
    type: str              # COBRO o REEMBOLSO
    amount: Decimal
    balance_after: Decimal
    created_at: datetime


class PaymentStatusResponse(BaseModel):
    """Estado de pago de un pedido (para que order-service sepa qué pasó si se cayó a la mitad)."""

    order_id: uuid.UUID
    charged: bool
    refunded: bool
    amount: Decimal | None
