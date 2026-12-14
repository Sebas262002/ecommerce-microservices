"""
Pruebas de PaymentService: COBRAR y REEMBOLSAR pedidos (los usa la Saga de order-service).

Lo más importante: son IDEMPOTENTES. Si order-service repite la petición (se cortó la red,
timeout...), el dinero NO se mueve dos veces. Se verifica revisando el SALDO real del banco falso.
"""

import uuid
from decimal import Decimal

import pytest

from app.core.exceptions import InsufficientFundsError, PaymentConflictError, PaymentNotFoundError
from app.models.transaction import COBRO, RECARGA, REEMBOLSO
from app.services.payment_service import PaymentService
from app.services.wallet_service import WalletService


@pytest.fixture
def service(bank) -> PaymentService:
    return PaymentService(bank)


# ---------- RF-19: cobrar ----------


def test_charge_subtracts_and_records_the_movement(service, bank, user_id, order_id):
    bank.open_wallet(user_id, balance="100.00")

    payment, created = service.charge(order_id, user_id, Decimal("45.50"))

    assert created is True
    assert (payment.type, payment.amount, payment.balance_after) == (COBRO, Decimal("45.50"), Decimal("54.50"))
    assert payment.order_id == order_id
    assert bank.balance(user_id) == Decimal("54.50")
    assert bank.movements(user_id) == [(COBRO, Decimal("45.50"))]


def test_charge_exactly_the_whole_balance(service, bank, user_id, order_id):
    bank.open_wallet(user_id, balance="45.50")

    service.charge(order_id, user_id, Decimal("45.50"))

    assert bank.balance(user_id) == Decimal("0.00")


def test_insufficient_funds_does_not_touch_the_balance(service, bank, user_id, order_id):
    bank.open_wallet(user_id, balance="10.00")

    with pytest.raises(InsufficientFundsError, match="tienes 10.00 y el pedido cuesta 45.50"):
        service.charge(order_id, user_id, Decimal("45.50"))

    assert bank.balance(user_id) == Decimal("10.00")  # nunca negativo
    assert bank.movements(user_id) == []


def test_charge_creates_the_wallet_if_missing(service, bank, user_id, order_id):
    """Usuario registrado antes de que existiera payment-service: se le crea la billetera (saldo 0)."""
    with pytest.raises(InsufficientFundsError):
        service.charge(order_id, user_id, Decimal("1.00"))

    assert bank.get_by_user(user_id) is not None
    assert bank.balance(user_id) == Decimal("0.00")


def test_charge_retry_does_not_charge_twice(service, bank, user_id, order_id):
    bank.open_wallet(user_id, balance="100.00")
    first, _ = service.charge(order_id, user_id, Decimal("45.50"))

    retry, created = service.charge(order_id, user_id, Decimal("45.50"))

    assert created is False
    assert retry.transaction_id == first.transaction_id  # el MISMO cobro
    assert bank.balance(user_id) == Decimal("54.50")  # NO 9.00
    assert len(bank.movements(user_id)) == 1


@pytest.mark.parametrize("change", ["other_amount", "other_user"])
def test_same_order_with_different_data_is_conflict(service, bank, user_id, order_id, change):
    bank.open_wallet(user_id, balance="100.00")
    other_user = uuid.uuid4()
    bank.open_wallet(other_user, balance="100.00")
    service.charge(order_id, user_id, Decimal("45.50"))

    with pytest.raises(PaymentConflictError):
        if change == "other_amount":
            service.charge(order_id, user_id, Decimal("99.00"))
        else:
            service.charge(order_id, other_user, Decimal("45.50"))

    assert bank.balance(user_id) == Decimal("54.50")
    assert bank.balance(other_user) == Decimal("100.00")


def test_two_identical_charges_at_the_same_time(service, bank, user_id, order_id):
    """
    Dos peticiones iguales llegan a la vez: las dos ven "no hay cobro" y las dos restan,
    pero el índice único frena a la segunda -> ROLLBACK (se devuelve lo restado) y
    responde con el cobro que ya existe.
    """
    bank.open_wallet(user_id, balance="100.00")
    first, _ = service.charge(order_id, user_id, Decimal("45.50"))
    bank.hide_next_lookup = COBRO  # la segunda petición "no alcanzó a ver" el primer cobro

    second, created = service.charge(order_id, user_id, Decimal("45.50"))

    assert created is False
    assert second.transaction_id == first.transaction_id
    assert bank.balance(user_id) == Decimal("54.50")  # se cobró UNA sola vez
    assert bank.rollbacks == 1


# ---------- RF-20: reembolsar ----------


def test_refund_returns_exactly_what_was_charged(service, bank, user_id, order_id):
    bank.open_wallet(user_id, balance="100.00")
    service.charge(order_id, user_id, Decimal("45.50"))

    payment, created = service.refund(order_id)

    assert created is True
    assert (payment.type, payment.amount, payment.user_id) == (REEMBOLSO, Decimal("45.50"), user_id)
    assert bank.balance(user_id) == Decimal("100.00")  # quedó EXACTAMENTE como antes
    assert bank.movements(user_id) == [(COBRO, Decimal("45.50")), (REEMBOLSO, Decimal("45.50"))]


def test_refund_retry_does_not_refund_twice(service, bank, user_id, order_id):
    bank.open_wallet(user_id, balance="100.00")
    service.charge(order_id, user_id, Decimal("45.50"))
    first, _ = service.refund(order_id)

    retry, created = service.refund(order_id)

    assert created is False
    assert retry.transaction_id == first.transaction_id
    assert bank.balance(user_id) == Decimal("100.00")  # NO 145.50


def test_two_identical_refunds_at_the_same_time(service, bank, user_id, order_id):
    bank.open_wallet(user_id, balance="100.00")
    service.charge(order_id, user_id, Decimal("45.50"))
    service.refund(order_id)
    bank.hide_next_lookup = REEMBOLSO  # la segunda petición "no alcanzó a ver" el primer reembolso

    _, created = service.refund(order_id)

    assert created is False
    assert bank.balance(user_id) == Decimal("100.00")  # devuelto UNA sola vez
    assert bank.rollbacks == 1


def test_refund_without_charge_is_404(service, bank, user_id, order_id):
    """La Saga usa este 404 para saber que no había nada que devolver (ignore_404)."""
    bank.open_wallet(user_id, balance="100.00")

    with pytest.raises(PaymentNotFoundError):
        service.refund(order_id)

    assert bank.balance(user_id) == Decimal("100.00")


# ---------- Estado de un pedido ----------


def test_status_follows_the_order_lifecycle(service, bank, user_id, order_id):
    bank.open_wallet(user_id, balance="100.00")

    nothing = service.status(order_id)
    service.charge(order_id, user_id, Decimal("45.50"))
    charged = service.status(order_id)
    service.refund(order_id)
    refunded = service.status(order_id)

    assert (nothing.charged, nothing.refunded, nothing.amount) == (False, False, None)
    assert (charged.charged, charged.refunded, charged.amount) == (True, False, Decimal("45.50"))
    assert (refunded.charged, refunded.refunded) == (True, True)


def test_top_ups_are_not_confused_with_charges(service, bank, user_id, order_id):
    """Una RECARGA no tiene pedido: no cuenta como cobro de nadie."""
    bank.open_wallet(user_id, balance="0.00")

    WalletService(bank).top_up(user_id, Decimal("50.00"))

    assert service.status(order_id).charged is False
    assert bank.movements(user_id) == [(RECARGA, Decimal("50.00"))]
