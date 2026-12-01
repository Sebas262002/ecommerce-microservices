"""
Carrito de compras (RF-21 y RF-22).

Reglas:
  1. El carrito NO guarda precios: al verlo, se piden los ACTUALES a product-service.
  2. Agregar un producto que ya está -> se SUMA la cantidad.
  3. No se puede pedir más de lo que hay en stock (409).
  4. Producto inexistente o desactivado -> no se puede agregar (404).
  5. Si algo del carrito se agota o se desactiva DESPUÉS, el carrito lo marca como
     no disponible y no permite confirmar (can_checkout = false).
"""

import uuid
from decimal import Decimal
from typing import Any

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.clients.product_client import ProductClient, product_client
from app.core.exceptions import (
    CartItemNotFoundError,
    CartLimitExceededError,
    NotEnoughStockError,
    ProductNotAvailableError,
)
from app.models.cart import Cart
from app.models.cart_item import CartItem
from app.repositories.cart_repository import CartRepository
from app.schemas.cart import MAX_QUANTITY, CartItemResponse, CartResponse


class CartService:
    def __init__(self, db: Session, products: ProductClient = product_client) -> None:
        self.db = db
        self.carts = CartRepository(db)
        self.products = products

    # ---------- RF-22: ver el carrito con precios actualizados ----------

    def view(self, user_id: uuid.UUID) -> CartResponse:
        cart = self.carts.get_by_user(user_id)
        return self._build_response(cart.items if cart else [])

    # ---------- RF-21: agregar, cambiar, quitar ----------

    def add_item(self, user_id: uuid.UUID, product_id: uuid.UUID, quantity: int) -> CartResponse:
        cart = self._get_or_create_cart(user_id)
        item = self._find_item(cart, product_id)
        new_quantity = (item.quantity if item else 0) + quantity  # regla 2: se suma

        self._validate(product_id, new_quantity)

        if item:
            item.quantity = new_quantity
        else:
            cart.items.append(CartItem(product_id=product_id, quantity=new_quantity))
        self.db.commit()
        return self.view(user_id)

    def update_item(self, user_id: uuid.UUID, product_id: uuid.UUID, quantity: int) -> CartResponse:
        cart = self.carts.get_by_user(user_id)
        item = self._find_item(cart, product_id) if cart else None
        if item is None:
            raise CartItemNotFoundError()

        self._validate(product_id, quantity)
        item.quantity = quantity  # aquí NO se suma: es la cantidad nueva
        self.db.commit()
        return self.view(user_id)

    def remove_item(self, user_id: uuid.UUID, product_id: uuid.UUID) -> CartResponse:
        cart = self.carts.get_by_user(user_id)
        item = self._find_item(cart, product_id) if cart else None
        if item is None:
            raise CartItemNotFoundError()

        cart.items.remove(item)  # delete-orphan: se borra de la BD
        self.db.commit()
        return self.view(user_id)

    def clear(self, user_id: uuid.UUID) -> None:
        cart = self.carts.get_by_user(user_id)
        if cart and cart.items:
            cart.items.clear()
            self.db.commit()

    # ---------- Ayudantes ----------

    def _get_or_create_cart(self, user_id: uuid.UUID) -> Cart:
        cart = self.carts.get_by_user(user_id)
        if cart is not None:
            return cart
        try:
            cart = self.carts.create(user_id)
            self.db.commit()
            return cart
        except IntegrityError:
            # Se creó al mismo tiempo en otra petición (UQ_carts_user): usamos esa.
            self.db.rollback()
            return self.carts.get_by_user(user_id)

    @staticmethod
    def _find_item(cart: Cart, product_id: uuid.UUID) -> CartItem | None:
        return next((i for i in cart.items if i.product_id == product_id), None)

    def _validate(self, product_id: uuid.UUID, quantity: int) -> None:
        """Reglas 3 y 4: el producto debe existir, estar a la venta y tener stock."""
        if quantity > MAX_QUANTITY:
            raise CartLimitExceededError(f"Máximo {MAX_QUANTITY} unidades por producto")

        info = self._prices([product_id]).get(product_id)
        if info is None or not info["is_active"]:
            raise ProductNotAvailableError()
        if info["stock_available"] <= 0:
            raise NotEnoughStockError(f"'{info['name']}' está agotado")
        if quantity > info["stock_available"]:
            raise NotEnoughStockError(
                f"Solo quedan {info['stock_available']} unidades de '{info['name']}'"
            )

    def _prices(self, product_ids: list[uuid.UUID]) -> dict[uuid.UUID, dict[str, Any]]:
        """Pide a product-service los datos ACTUALES (precio, nombre, stock) de varios productos."""
        if not product_ids:
            return {}
        data = self.products.get_prices(product_ids)
        return {uuid.UUID(p["id"]): p for p in data["items"]}

    def _build_response(self, items: list[CartItem]) -> CartResponse:
        info = self._prices([i.product_id for i in items])  # UNA sola llamada para todo el carrito

        rows: list[CartItemResponse] = []
        total = Decimal("0.00")
        for item in items:
            p = info.get(item.product_id)
            problem = _problem(p, item.quantity)
            price = Decimal(p["price"]) if p else None
            subtotal = price * item.quantity if price is not None else None
            if problem is None:
                total += subtotal

            rows.append(
                CartItemResponse(
                    product_id=item.product_id,
                    sku=p["sku"] if p else None,
                    name=p["name"] if p else None,
                    unit_price=price,
                    quantity=item.quantity,
                    subtotal=subtotal,
                    stock_available=p["stock_available"] if p else 0,
                    available=problem is None,
                    problem=problem,
                )
            )

        return CartResponse(
            items=rows,
            items_count=sum(i.quantity for i in items),
            total=total,
            can_checkout=bool(rows) and all(r.available for r in rows),
        )


def _problem(product: dict[str, Any] | None, quantity: int) -> str | None:
    """Regla 5: ¿por qué este producto del carrito no se puede comprar ahora?"""
    if product is None:
        return "Este producto ya no existe"
    if not product["is_active"]:
        return "Este producto ya no está a la venta"
    if product["stock_available"] <= 0:
        return "Agotado"
    if quantity > product["stock_available"]:
        return f"Solo quedan {product['stock_available']} unidades"
    return None
