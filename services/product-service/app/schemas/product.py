import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

# Dinero: Decimal con máximo 2 decimales y mayor que 0 (nunca float: pierde centavos).
Price = Annotated[Decimal, Field(gt=0, max_digits=12, decimal_places=2, examples=["899.99"])]


class ProductCreate(BaseModel):
    """Body de POST /products (solo ADMIN)."""

    model_config = ConfigDict(str_strip_whitespace=True)

    # SKU = código interno del producto. Se guarda en MAYÚSCULAS: "lap-len-001" -> "LAP-LEN-001".
    sku: str = Field(min_length=3, max_length=50, pattern=r"^[A-Za-z0-9-]+$", examples=["LAP-LEN-001"])
    name: str = Field(min_length=2, max_length=150, examples=["Lenovo IdeaPad 3"])
    description: str | None = Field(default=None, max_length=5000)
    price: Price
    category_id: uuid.UUID
    stock_total: int = Field(default=0, ge=0, le=1_000_000, examples=[10])  # stock inicial

    @field_validator("sku")
    @classmethod
    def sku_upper(cls, v: str) -> str:
        return v.upper()


class ProductUpdate(BaseModel):
    """
    Body de PATCH /products/{id}: solo lo que quieras cambiar.
    El SKU no se cambia, y el stock tampoco: para eso existe /restock.
    """

    model_config = ConfigDict(str_strip_whitespace=True)

    name: str | None = Field(default=None, min_length=2, max_length=150)
    description: str | None = Field(default=None, max_length=5000)
    price: Price | None = None
    category_id: uuid.UUID | None = None
    is_active: bool | None = None

    @model_validator(mode="before")
    @classmethod
    def required_fields_not_null(cls, data):
        if isinstance(data, dict):
            for field in ("name", "price", "category_id", "is_active"):
                if field in data and data[field] is None:
                    raise ValueError(f"'{field}' no puede ser null")
        return data


class RestockRequest(BaseModel):
    """Body de POST /products/{id}/restock: cuántas unidades llegaron a bodega."""

    quantity: int = Field(gt=0, le=100_000, examples=[20])


class CategorySummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str


class ProductResponse(BaseModel):
    """Lo que ve CUALQUIERA (público): solo el stock disponible."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    sku: str
    name: str
    description: str | None
    price: Decimal
    category: CategorySummary
    stock_available: int
    created_at: datetime
    updated_at: datetime


class ProductAdminResponse(ProductResponse):
    """Lo que ve el ADMIN: además, el detalle del stock y si está activo."""

    stock_total: int
    stock_reserved: int
    is_active: bool
