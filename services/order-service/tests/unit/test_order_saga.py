"""
Pruebas de la SAGA de compra (CheckoutSaga).

En cada escenario de fallo se verifica la REGLA DE ORO:
  si el pedido se rechaza, el stock y el saldo quedan EXACTAMENTE como antes
  (es decir: todo lo reservado se libera y todo lo cobrado se reembolsa).
"""

import uuid
from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from app.core.exceptions import (
    AddressRequiredError,
    CartEmptyError,
    CheckoutInProgressError,
    CustomerInactiveError,
    OrderRejectedError,
    ProductNotAvailableError,
)
from app.messaging import events
from app.models.order import CONFIRMADO, PENDIENTE, RECHAZADO
from app.services.order_saga import CheckoutSaga, _format_address
from tests.conftest import CUSTOMER_OK, FakeUsers, downstream, make_cart, unavailable


@pytest.fixture
def users() -> FakeUsers:
    return FakeUsers(customer=CUSTOMER_OK)


@pytest.fixture
def mouse(products) -> uuid.UUID:
    return products.add(uuid.uuid4(), name="Mouse", price="10.00")


@pytest.fixture
def teclado(products) -> uuid.UUID:
    return products.add(uuid.uuid4(), name="Teclado", price="25.50")


@pytest.fixture
def cart(user_id, mouse, teclado):
    return make_cart(user_id, [(mouse, 2), (teclado, 1)])  # total 45.50


@pytest.fixture
def saga(db, users, products, payments, cart, published) -> CheckoutSaga:
    """Saga con todos los servicios falsos y el carrito de arriba. 'published' parchea RabbitMQ."""
    saga = CheckoutSaga(db, users=users, products=products, payments=payments)
    saga.carts = MagicMock(name="carts")
    saga.carts.get_by_user_for_update.return_value = cart
    saga.carts.get_by_user.return_value = cart
    saga.orders = MagicMock(name="orders")
    saga.orders.has_pending.return_value = False
    saga.orders.next_code.return_value = "ORD-2026-000007"
    saga.orders.add.side_effect = _save  # como el INSERT: la BD le asigna el id
    return saga


def _save(order):
    order.id = uuid.uuid4()
    return order


def _created_order(saga):
    """El pedido que la Saga guardó con orders.add(...)."""
    return saga.orders.add.call_args.args[0]


def _assert_golden_rule(products, payments):
    """Regla de oro: si se reservó stock se liberó; si se cobró, se reembolsó."""
    if products.called("reserve"):
        assert products.called("release"), "se reservó stock y no se liberó"
    if payments.called("charge"):
        assert payments.called("refund"), "se cobró y no se reembolsó"


# ---------- Camino feliz ----------


def test_happy_path_confirms_order(saga, db, products, payments, cart, published, user_id, mouse, teclado):
    order = saga.run(user_id)

    assert order.status == CONFIRMADO
    assert order.code == "ORD-2026-000007"
    assert order.total == Decimal("45.50")
    assert order.shipping_address == "Casa: Av. Siempre Viva 742, Quito, Ecuador"
    # Se copian nombre y precio al momento de comprar
    assert [(i.product_name, i.unit_price, i.quantity, i.subtotal) for i in order.items] == [
        ("Mouse", Decimal("10.00"), 2, Decimal("20.00")),
        ("Teclado", Decimal("25.50"), 1, Decimal("25.50")),
    ]
    # Pasos en orden, todos con el id del pedido (llave de idempotencia)
    assert [c[0] for c in products.calls] == ["get_prices", "reserve", "confirm"]
    assert products.calls[1] == ("reserve", order.id, [(mouse, 2), (teclado, 1)])
    assert payments.calls == [("charge", order.id, user_id, Decimal("45.50"))]
    # Carrito vaciado y evento publicado
    assert cart.items == []
    assert [e["event_type"] for e in published] == [events.ORDER_CONFIRMED]
    assert published[0]["data"]["code"] == "ORD-2026-000007"


def test_order_is_saved_pending_before_calling_other_services(saga, db, products, user_id):
    """El pedido se guarda PENDIENTE ANTES de reservar: si el servidor se cae, queda rastro."""
    status_when_reserving = {}

    def reserve(order_id, items):
        status_when_reserving["status"] = _created_order(saga).status
        status_when_reserving["commits"] = db.commit.call_count

    products.reserve = reserve

    saga.run(user_id)

    assert status_when_reserving == {"status": PENDIENTE, "commits": 1}


# ---------- Validaciones previas: NO se crea el pedido ----------


def _assert_nothing_created(saga, products, payments, published):
    saga.orders.add.assert_not_called()
    assert not products.called("reserve")
    assert payments.calls == []
    assert published == []


@pytest.mark.parametrize("cart_value", [None, "empty"])
def test_empty_cart(saga, db, products, payments, published, user_id, cart_value):
    saga.carts.get_by_user_for_update.return_value = None if cart_value is None else make_cart(user_id, [])

    with pytest.raises(CartEmptyError):
        saga.run(user_id)

    db.rollback.assert_called_once()
    _assert_nothing_created(saga, products, payments, published)


def test_checkout_already_in_progress(saga, db, products, payments, published, user_id):
    saga.orders.has_pending.return_value = True

    with pytest.raises(CheckoutInProgressError):
        saga.run(user_id)

    _assert_nothing_created(saga, products, payments, published)


@pytest.mark.parametrize("customer", [None, {**CUSTOMER_OK, "is_active": False}])
def test_inactive_or_missing_customer(saga, users, products, payments, published, user_id, customer):
    users.customer = customer

    with pytest.raises(CustomerInactiveError):
        saga.run(user_id)

    _assert_nothing_created(saga, products, payments, published)


def test_customer_without_address(saga, users, products, payments, published, user_id):
    users.customer = {**CUSTOMER_OK, "default_address": None}

    with pytest.raises(AddressRequiredError):
        saga.run(user_id)

    _assert_nothing_created(saga, products, payments, published)


@pytest.mark.parametrize("deleted", [True, False])
def test_product_no_longer_for_sale(saga, products, payments, published, user_id, teclado, deleted):
    if deleted:
        del products.catalog[teclado]
    else:
        products.catalog[teclado]["is_active"] = False

    with pytest.raises(ProductNotAvailableError):
        saga.run(user_id)

    _assert_nothing_created(saga, products, payments, published)


# ---------- Paso 3: reservar stock ----------


def test_out_of_stock_rejects_without_compensations(saga, products, payments, published, user_id):
    products.fail["reserve"] = downstream("product-service", 409, "NOT_ENOUGH_STOCK", "Sin stock de Mouse")

    with pytest.raises(OrderRejectedError) as exc:
        saga.run(user_id)

    assert (exc.value.status_code, exc.value.error_code) == (409, "OUT_OF_STOCK")
    assert exc.value.message == "Pedido ORD-2026-000007 rechazado: Sin stock de Mouse"
    order = _created_order(saga)
    assert (order.status, order.rejection_reason) == (RECHAZADO, "Sin stock de Mouse")
    # product-service no reservó NADA (todo o nada): no hay qué liberar ni cobrar
    assert not products.called("release")
    assert payments.calls == []
    assert [e["event_type"] for e in published] == [events.ORDER_REJECTED]


def test_catalog_down_while_reserving_releases_just_in_case(saga, products, payments, published, user_id):
    products.fail["reserve"] = unavailable("product-service")

    with pytest.raises(OrderRejectedError) as exc:
        saga.run(user_id)

    assert (exc.value.status_code, exc.value.error_code) == (503, "SERVICE_UNAVAILABLE")
    assert _created_order(saga).status == RECHAZADO
    assert products.called("release")  # pudo haber reservado antes del timeout
    assert payments.calls == []
    _assert_golden_rule(products, payments)


# ---------- Paso 4: cobrar ----------


def test_insufficient_funds_releases_stock(saga, products, payments, published, user_id):
    payments.fail["charge"] = downstream("payment-service", 402, "INSUFFICIENT_BALANCE", "Saldo insuficiente")

    with pytest.raises(OrderRejectedError) as exc:
        saga.run(user_id)

    assert (exc.value.status_code, exc.value.error_code) == (402, "INSUFFICIENT_FUNDS")
    order = _created_order(saga)
    assert (order.status, order.rejection_reason) == (RECHAZADO, "Saldo insuficiente")
    assert products.called("release")
    assert not products.called("confirm")
    assert not payments.called("refund")  # no se cobró: no hay qué reembolsar
    assert [e["event_type"] for e in published] == [events.ORDER_REJECTED]


def test_other_payment_rejection_keeps_its_code(saga, products, payments, user_id):
    payments.fail["charge"] = downstream("payment-service", 404, "WALLET_NOT_FOUND", "No tienes billetera")

    with pytest.raises(OrderRejectedError) as exc:
        saga.run(user_id)

    assert (exc.value.status_code, exc.value.error_code) == (404, "WALLET_NOT_FOUND")
    assert products.called("release")


def test_payments_down_releases_stock_and_refunds_just_in_case(saga, products, payments, user_id):
    payments.fail["charge"] = unavailable("payment-service")
    # Si en realidad no se cobró, el reembolso responde 404: no es un error
    payments.fail["refund"] = downstream("payment-service", 404, "PAYMENT_NOT_FOUND", "No hay cobro")

    with pytest.raises(OrderRejectedError) as exc:
        saga.run(user_id)

    assert exc.value.status_code == 503
    order = _created_order(saga)
    assert (order.status, order.rejection_reason) == (RECHAZADO, "El sistema de pagos no estaba disponible")
    _assert_golden_rule(products, payments)


# ---------- Paso 5: confirmar stock ----------


@pytest.mark.parametrize(
    "error",
    [unavailable("product-service"), downstream("product-service", 409, "RESERVATION_EXPIRED", "Expiró")],
)
def test_confirm_fails_refunds_and_releases(saga, products, payments, published, cart, user_id, error):
    products.fail["confirm"] = error

    with pytest.raises(OrderRejectedError) as exc:
        saga.run(user_id)

    assert exc.value.status_code == 503
    assert "se devolvió tu dinero" in exc.value.message
    order = _created_order(saga)
    assert (order.status, order.rejection_reason) == (RECHAZADO, "No se pudo confirmar el stock")
    _assert_golden_rule(products, payments)
    assert len(cart.items) == 2  # el carrito NO se vacía si la compra falló
    assert [e["event_type"] for e in published] == [events.ORDER_REJECTED]


def test_failed_compensation_is_recorded_and_does_not_stop_the_saga(saga, products, payments, user_id):
    """Pregunta 4 del enunciado: si el reembolso TAMBIÉN falla, queda registrado para revisión."""
    products.fail["confirm"] = unavailable("product-service")
    payments.fail["refund"] = unavailable("payment-service")

    with pytest.raises(OrderRejectedError):
        saga.run(user_id)

    order = _created_order(saga)
    assert order.rejection_reason == "No se pudo confirmar el stock (reembolso PENDIENTE)"
    assert products.called("release")  # aunque el reembolso falló, igual se libera el stock


def test_refund_404_is_not_ignored_when_we_know_we_charged(saga, products, payments, user_id):
    """En el paso 5 SÍ se cobró: un 404 al reembolsar es un problema real, no se ignora."""
    products.fail["confirm"] = unavailable("product-service")
    payments.fail["refund"] = downstream("payment-service", 404, "PAYMENT_NOT_FOUND", "No hay cobro")

    with pytest.raises(OrderRejectedError):
        saga.run(user_id)

    assert _created_order(saga).rejection_reason.endswith("(reembolso PENDIENTE)")


def test_long_rejection_reason_is_truncated(saga, payments, user_id):
    payments.fail["charge"] = downstream("payment-service", 402, "INSUFFICIENT_BALANCE", "x" * 400)

    with pytest.raises(OrderRejectedError):
        saga.run(user_id)

    assert len(_created_order(saga).rejection_reason) == 255  # tamaño de la columna


# ---------- Ayudantes ----------


def test_format_address_skips_empty_parts():
    address = {"label": "Oficina", "street": "Av. República E7-55", "city": "Quito", "state": "", "country": "Ecuador"}

    assert _format_address(address) == "Oficina: Av. República E7-55, Quito, Ecuador"
