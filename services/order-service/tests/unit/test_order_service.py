"""
Pruebas de OrderService: ver mis pedidos, CANCELAR (reembolso + stock) y cambios de estado del ADMIN.
"""

import uuid
from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from app.core.exceptions import (
    InvalidStatusTransitionError,
    OrderNotCancellableError,
    OrderNotFoundError,
    ServiceUnavailableError,
)
from app.messaging import events
from app.models.order import CANCELADO, CONFIRMADO, ENTREGADO, ENVIADO, PENDIENTE, RECHAZADO
from app.services.order_service import OrderService
from tests.conftest import downstream, make_order, unavailable


@pytest.fixture
def service(db, products, payments, published) -> OrderService:
    service = OrderService(db, products=products, payments=payments)
    service.orders = MagicMock(name="orders")
    return service


# ---------- Mis pedidos ----------


def test_list_mine_paginates_and_counts_units(service, user_id):
    orders = [make_order(user_id), make_order(user_id, code="ORD-2026-000002")]
    service.orders.search.return_value = (orders, 12)

    page = service.list_mine(user_id, page=2, size=5, status=CONFIRMADO)

    service.orders.search.assert_called_once_with(5, 5, user_id=user_id, status=CONFIRMADO)
    assert (page.total, page.page, page.size, page.pages) == (12, 2, 5, 3)
    assert page.items[0].items_count == 2
    assert page.items[0].total == Decimal("20.00")


def test_list_mine_without_orders(service, user_id):
    service.orders.search.return_value = ([], 0)

    page = service.list_mine(user_id, page=1, size=10, status=None)

    assert (page.items, page.pages) == ([], 0)


def test_get_mine(service, user_id):
    order = make_order(user_id)
    service.orders.get.return_value = order

    assert service.get_mine(user_id, order.id) is order


@pytest.mark.parametrize("exists", [False, True])
def test_get_order_of_someone_else_is_404(service, user_id, exists):
    """Caso S3: si el pedido es de OTRO cliente respondemos 404 (ni siquiera decimos que existe)."""
    service.orders.get.return_value = make_order(uuid.uuid4()) if exists else None

    with pytest.raises(OrderNotFoundError):
        service.get_mine(user_id, uuid.uuid4())


# ---------- Cancelar ----------


def test_cancel_refunds_releases_and_publishes(service, db, products, payments, published, user_id):
    order = make_order(user_id, status=CONFIRMADO)
    service.orders.get_for_update.return_value = order

    result = service.cancel(user_id, order.id)

    assert result.status == CANCELADO
    assert payments.calls == [("refund", order.id)]
    assert products.calls == [("release", order.id)]
    db.commit.assert_called_once()
    assert [e["event_type"] for e in published] == [events.ORDER_CANCELLED]


@pytest.mark.parametrize("exists", [False, True])
def test_cancel_order_of_someone_else_is_404(service, payments, user_id, exists):
    service.orders.get_for_update.return_value = make_order(uuid.uuid4()) if exists else None

    with pytest.raises(OrderNotFoundError):
        service.cancel(user_id, uuid.uuid4())

    assert payments.calls == []


@pytest.mark.parametrize("status", [ENVIADO, ENTREGADO])
def test_cannot_cancel_shipped_order(service, db, payments, user_id, status):
    service.orders.get_for_update.return_value = make_order(user_id, status=status)

    with pytest.raises(OrderNotCancellableError, match="ya fue enviado"):
        service.cancel(user_id, uuid.uuid4())

    db.rollback.assert_called_once()
    assert payments.calls == []


@pytest.mark.parametrize("status", [PENDIENTE, RECHAZADO, CANCELADO])
def test_only_confirmed_orders_can_be_cancelled(service, payments, user_id, status):
    service.orders.get_for_update.return_value = make_order(user_id, status=status)

    with pytest.raises(OrderNotCancellableError, match=f"este está {status}"):
        service.cancel(user_id, uuid.uuid4())

    assert payments.calls == []


@pytest.mark.parametrize(
    ("client", "method", "error"),
    [
        ("payments", "refund", unavailable("payment-service")),
        ("products", "release", unavailable("product-service")),
        ("payments", "refund", downstream("payment-service", 409, "ALREADY_REFUNDED", "Ya reembolsado")),
    ],
)
def test_cancel_failure_keeps_order_confirmed(service, db, published, user_id, request, client, method, error):
    """Si algo falla, el pedido SIGUE CONFIRMADO para que el cliente reintente (todo es idempotente)."""
    request.getfixturevalue(client).fail[method] = error
    order = make_order(user_id, status=CONFIRMADO)
    service.orders.get_for_update.return_value = order

    with pytest.raises(ServiceUnavailableError):
        service.cancel(user_id, order.id)

    assert order.status == CONFIRMADO
    db.rollback.assert_called_once()
    db.commit.assert_not_called()
    assert published == []


# ---------- ADMIN ----------


def test_admin_list_filters_by_code_and_includes_customer(service, user_id):
    service.orders.search.return_value = ([make_order(user_id)], 1)

    page = service.admin_list(page=1, size=10, status=None, code="000001")

    service.orders.search.assert_called_once_with(0, 10, status=None, code="000001")
    assert page.items[0].user_id == user_id


def test_admin_get(service, user_id):
    order = make_order(user_id)
    service.orders.get.return_value = order

    assert service.admin_get(order.id) is order


def test_admin_get_missing_order(service):
    service.orders.get.return_value = None

    with pytest.raises(OrderNotFoundError):
        service.admin_get(uuid.uuid4())


@pytest.mark.parametrize(
    ("current", "new", "event"),
    [(CONFIRMADO, ENVIADO, events.ORDER_SHIPPED), (ENVIADO, ENTREGADO, events.ORDER_DELIVERED)],
)
def test_admin_valid_transitions(service, db, published, user_id, current, new, event):
    order = make_order(user_id, status=current)
    service.orders.get_for_update.return_value = order

    result = service.admin_change_status(order.id, new)

    assert result.status == new
    db.commit.assert_called_once()
    assert [e["event_type"] for e in published] == [event]


@pytest.mark.parametrize(
    ("current", "new"),
    [
        (CONFIRMADO, ENTREGADO),  # no se puede entregar algo que no se envió
        (PENDIENTE, ENVIADO),
        (RECHAZADO, ENVIADO),
        (CANCELADO, ENVIADO),
        (ENTREGADO, ENVIADO),  # no se puede volver atrás
    ],
)
def test_admin_invalid_transitions(service, db, published, user_id, current, new):
    order = make_order(user_id, status=current)
    service.orders.get_for_update.return_value = order

    with pytest.raises(InvalidStatusTransitionError):
        service.admin_change_status(order.id, new)

    assert order.status == current
    db.commit.assert_not_called()
    assert published == []


def test_admin_same_status_is_idempotent(service, db, published, user_id):
    """Reintento (doble clic): ya estaba ENVIADO -> no hace nada ni publica otro correo."""
    order = make_order(user_id, status=ENVIADO)
    service.orders.get_for_update.return_value = order

    assert service.admin_change_status(order.id, ENVIADO) is order
    db.commit.assert_not_called()
    assert published == []


def test_admin_change_status_missing_order(service):
    service.orders.get_for_update.return_value = None

    with pytest.raises(OrderNotFoundError):
        service.admin_change_status(uuid.uuid4(), ENVIADO)
