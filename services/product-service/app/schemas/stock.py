"""DTOs de los endpoints INTERNOS de stock (los usa order-service)."""

import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator

# ---------- RF-11: precios ----------


class PricesRequest(BaseModel):
    product_ids: list[uuid.UUID] = Field(min_length=1, max_length=100)


class ProductPrice(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    sku: str
    name: str
    price: Decimal
    is_active: bool
    stock_available: int


class PricesResponse(BaseModel):
    items: list[ProductPrice]
    missing: list[uuid.UUID]  # ids que no existen (order-service decide qué hacer)


# ---------- RF-12: reservar ----------


class ReservationItemRequest(BaseModel):
    product_id: uuid.UUID
    quantity: int = Field(gt=0, le=1000)


class ReservationRequest(BaseModel):
    order_id: uuid.UUID
    items: list[ReservationItemRequest] = Field(min_length=1, max_length=100)

    @field_validator("items")
    @classmethod
    def no_duplicated_products(cls, items: list[ReservationItemRequest]):
        ids = [i.product_id for i in items]
        if len(ids) != len(set(ids)):
            raise ValueError("Un producto no puede venir repetido: suma las cantidades")
        return items


class ReservationItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    product_id: uuid.UUID
    quantity: int
    status: str


class ReservationResponse(BaseModel):
    order_id: uuid.UUID
    status: str              # RESERVADA, CONFIRMADA o LIBERADA
    expires_at: datetime     # hasta cuándo se mantiene si no se confirma
    items: list[ReservationItemResponse]
