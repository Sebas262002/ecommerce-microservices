"""
Pruebas del carrito (CartService): reglas 1 a 5 del docstring de cart_service.py.
El repositorio se reemplaza por un MagicMock y product-service por FakeProducts.
"""

import uuid
from decimal import Decimal
from unittest.mock import MagicMock

import pytest
from sqlalchemy.exc import IntegrityError

from app.core.exceptions import (
    CartItemNotFoundError,
    CartLimitExceededError,
    NotEnoughStockError,
    ProductNotAvailableError,
)
from app.schemas.cart import MAX_QUANTITY
from app.services.cart_service import CartService
from tests.conftest import make_cart


def _service(db, products, cart=None) -> CartService:
    """CartService con el repositorio falso: get_by_user devuelve 'cart'."""
    service = CartService(db, products=products)
    service.carts = MagicMock(name="carts")
    service.carts.get_by_user.return_value = cart
    return service


# ---------- Ver el carrito (regla 1 y 5) ----------


def test_view_empty_cart_does_not_call_product_service(db, products, user_id):
    response = _service(db, products, cart=None).view(user_id)

    assert response.items == []
    assert response.total == Decimal("0.00")
    assert response.can_checkout is False
    assert products.calls == []  # sin productos, no hay por qué llamar al catálogo


def test_view_uses_current_prices_in_a_single_call(db, products, user_id):
    mouse = products.add(uuid.uuid4(), name="Mouse", price="10.50")
    teclado = products.add(uuid.uuid4(), name="Teclado", price="25.00")
    cart = make_cart(user_id, [(mouse, 2), (teclado, 1)])

    response = _service(db, products, cart).view(user_id)

    assert response.total == Decimal("46.00")
    assert response.items_count == 3
    assert response.can_checkout is True
    assert [i.subtotal for i in response.items] == [Decimal("21.00"), Decimal("25.00")]
    assert len(products.calls) == 1  # UNA sola llamada para todo el carrito


@pytest.mark.parametrize(
    ("catalog_kwargs", "quantity", "problem"),
    [
        (None, 1, "Este producto ya no existe"),
        ({"active": False}, 1, "Este producto ya no está a la venta"),
        ({"stock": 0}, 1, "Agotado"),
        ({"stock": 2}, 5, "Solo quedan 2 unidades"),
    ],
)
def test_view_marks_unavailable_items_and_blocks_checkout(
    db, products, user_id, catalog_kwargs, quantity, problem
):
    ok = products.add(uuid.uuid4(), price="5.00")
    broken = uuid.uuid4()
    if catalog_kwargs is not None:
        products.add(broken, **catalog_kwargs)
    cart = make_cart(user_id, [(ok, 1), (broken, quantity)])

    response = _service(db, products, cart).view(user_id)

    broken_row = response.items[1]
    assert broken_row.available is False
    assert broken_row.problem == problem
    assert response.can_checkout is False
    assert response.total == Decimal("5.00")  # el total solo suma lo disponible


# ---------- Agregar (reglas 2, 3 y 4) ----------


def test_add_new_product_creates_the_cart(db, products, user_id):
    product = products.add(uuid.uuid4(), stock=10)
    service = _service(db, products, cart=None)
    new_cart = make_cart(user_id, [])
    service.carts.create.return_value = new_cart

    service.add_item(user_id, product, 3)

    service.carts.create.assert_called_once_with(user_id)
    assert [(i.product_id, i.quantity) for i in new_cart.items] == [(product, 3)]
    db.commit.assert_called()


def test_add_existing_product_adds_up_the_quantity(db, products, user_id):
    product = products.add(uuid.uuid4(), stock=10)
    cart = make_cart(user_id, [(product, 2)])

    _service(db, products, cart).add_item(user_id, product, 3)

    assert cart.items[0].quantity == 5  # 2 + 3, no 3


def test_add_more_than_stock_counts_what_is_already_in_the_cart(db, products, user_id):
    product = products.add(uuid.uuid4(), name="Mouse", stock=4)
    cart = make_cart(user_id, [(product, 3)])

    with pytest.raises(NotEnoughStockError, match="Solo quedan 4 unidades de 'Mouse'"):
        _service(db, products, cart).add_item(user_id, product, 2)  # 3 + 2 = 5 > 4

    assert cart.items[0].quantity == 3  # no cambió
    db.commit.assert_not_called()


def test_add_sold_out_product(db, products, user_id):
    product = products.add(uuid.uuid4(), name="Mouse", stock=0)

    with pytest.raises(NotEnoughStockError, match="'Mouse' está agotado"):
        _service(db, products, make_cart(user_id, [])).add_item(user_id, product, 1)


@pytest.mark.parametrize("exists", [False, True])
def test_add_missing_or_inactive_product(db, products, user_id, exists):
    product = uuid.uuid4()
    if exists:
        products.add(product, active=False)

    with pytest.raises(ProductNotAvailableError):
        _service(db, products, make_cart(user_id, [])).add_item(user_id, product, 1)


def test_add_over_max_quantity_does_not_call_product_service(db, products, user_id):
    product = products.add(uuid.uuid4(), stock=1000)
    cart = make_cart(user_id, [(product, MAX_QUANTITY)])

    with pytest.raises(CartLimitExceededError):
        _service(db, products, cart).add_item(user_id, product, 1)

    assert products.calls == []


def test_add_exactly_max_quantity_is_allowed(db, products, user_id):
    product = products.add(uuid.uuid4(), stock=1000)
    cart = make_cart(user_id, [(product, MAX_QUANTITY - 1)])

    _service(db, products, cart).add_item(user_id, product, 1)

    assert cart.items[0].quantity == MAX_QUANTITY


def test_add_when_cart_was_created_at_the_same_time(db, products, user_id):
    """Doble clic: otra petición creó el carrito primero (UQ_carts_user) -> usamos ese."""
    product = products.add(uuid.uuid4())
    other_cart = make_cart(user_id, [])
    service = _service(db, products)
    service.carts.get_by_user.side_effect = [None, other_cart, other_cart]
    service.carts.create.side_effect = IntegrityError("INSERT", {}, Exception("duplicado"))

    service.add_item(user_id, product, 1)

    db.rollback.assert_called_once()
    assert other_cart.items[0].product_id == product


# ---------- Cambiar cantidad ----------


def test_update_sets_the_new_quantity(db, products, user_id):
    product = products.add(uuid.uuid4(), stock=10)
    cart = make_cart(user_id, [(product, 2)])

    _service(db, products, cart).update_item(user_id, product, 7)

    assert cart.items[0].quantity == 7  # se reemplaza, no se suma


def test_update_validates_stock(db, products, user_id):
    product = products.add(uuid.uuid4(), stock=3)
    cart = make_cart(user_id, [(product, 2)])

    with pytest.raises(NotEnoughStockError):
        _service(db, products, cart).update_item(user_id, product, 4)

    assert cart.items[0].quantity == 2


@pytest.mark.parametrize("has_cart", [False, True])
def test_update_product_not_in_cart(db, products, user_id, has_cart):
    cart = make_cart(user_id, [(uuid.uuid4(), 1)]) if has_cart else None

    with pytest.raises(CartItemNotFoundError):
        _service(db, products, cart).update_item(user_id, uuid.uuid4(), 1)


# ---------- Quitar y vaciar ----------


def test_remove_item(db, products, user_id):
    keep = products.add(uuid.uuid4())
    remove = products.add(uuid.uuid4())
    cart = make_cart(user_id, [(keep, 1), (remove, 1)])

    response = _service(db, products, cart).remove_item(user_id, remove)

    assert [i.product_id for i in response.items] == [keep]
    db.commit.assert_called_once()


def test_remove_product_not_in_cart(db, products, user_id):
    with pytest.raises(CartItemNotFoundError):
        _service(db, products, cart=None).remove_item(user_id, uuid.uuid4())


def test_clear_cart(db, products, user_id):
    cart = make_cart(user_id, [(uuid.uuid4(), 1), (uuid.uuid4(), 2)])

    _service(db, products, cart).clear(user_id)

    assert cart.items == []
    db.commit.assert_called_once()


def test_clear_empty_cart_does_nothing(db, products, user_id):
    _service(db, products, cart=None).clear(user_id)

    db.commit.assert_not_called()
