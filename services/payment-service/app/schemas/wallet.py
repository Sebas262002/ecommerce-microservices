import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

MAX_TOPUP = Decimal("10000.00")
Money = Annotated[Decimal, Field(gt=0, le=MAX_TOPUP, max_digits=12, decimal_places=2)]


class WalletResponse(BaseModel):
    """GET /wallet/me: mi saldo."""

    model_config = ConfigDict(from_attributes=True)

    balance: Decimal
    currency: str = "USD"
    updated_at: datetime


class TopUpRequest(BaseModel):
    """Body de POST /wallet/me/topup: cuánto recargar (simulado)."""

    amount: Money = Field(examples=["100.00"])


class TransactionResponse(BaseModel):
    """Un movimiento del estado de cuenta."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    type: str
    amount: Decimal
    balance_after: Decimal
    order_id: uuid.UUID | None
    created_at: datetime
