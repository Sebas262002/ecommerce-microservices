import uuid
from decimal import Decimal

from pydantic import BaseModel, Field

MAX_QUANTITY = 100  # máximo de unidades de un mismo producto en el carrito


class AddItemRequest(BaseModel):
    """Body de POST /cart/items."""

    product_id: uuid.UUID
    quantity: int = Field(default=1, gt=0, le=MAX_QUANTITY, examples=[2])


class UpdateItemRequest(BaseModel):
    """Body de PATCH /cart/items/{product_id}: la cantidad NUEVA (no se suma)."""

    quantity: int = Field(gt=0, le=MAX_QUANTITY, examples=[3])


class CartItemResponse(BaseModel):
    """Un producto del carrito, con el precio ACTUAL que dio product-service."""

    product_id: uuid.UUID
    sku: str | None
    name: str | None
    unit_price: Decimal | None
    quantity: int
    subtotal: Decimal | None
    stock_available: int
    available: bool        # ¿se puede comprar tal cual?
    problem: str | None    # si no, por qué ("Agotado", "Solo quedan 2"...)


class CartResponse(BaseModel):
    items: list[CartItemResponse]
    items_count: int       # unidades en total
    total: Decimal         # suma de los productos disponibles
    can_checkout: bool     # ¿se puede confirmar la compra?
