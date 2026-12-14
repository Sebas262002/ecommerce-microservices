"""
Pruebas de WalletService (la billetera del cliente) y de la creación automática de la billetera
cuando alguien se registra (evento user.registered que llega por RabbitMQ).
"""

import json
from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from app.messaging import handlers
from app.messaging.consumer import EventConsumer
from app.messaging.events import USER_REGISTERED
from app.models.transaction import RECARGA
from app.services.wallet_service import WalletService
from tests.conftest import integrity_error


@pytest.fixture
def service(bank) -> WalletService:
    return WalletService(bank)


# ---------- Crear la billetera (idempotente) ----------


def test_ensure_wallet_creates_it_with_zero_balance(service, bank, user_id):
    wallet, created = service.ensure_wallet(user_id)

    assert created is True
    assert wallet.balance == Decimal("0.00")
    assert bank.commits == 1


def test_ensure_wallet_twice_does_not_create_another(service, bank, user_id):
    """RabbitMQ puede entregar el mismo evento dos veces: la segunda no crea nada."""
    first, _ = service.ensure_wallet(user_id)

    second, created = service.ensure_wallet(user_id)

    assert created is False
    assert second is first
    assert len(bank.wallets) == 1


def test_ensure_wallet_race(service, bank, user_id, monkeypatch):
    """Dos peticiones a la vez: la otra la creó primero (UQ_wallets_user) -> se usa esa."""
    other = bank.open_wallet(user_id, balance="5.00")
    lookups = iter([None, other])  # la 1.ª búsqueda aún no la ve; la 2.ª (tras el rollback) sí
    monkeypatch.setattr(bank, "get_by_user", lambda uid: next(lookups))
    monkeypatch.setattr(bank, "create", MagicMock(side_effect=integrity_error()))

    wallet, created = service.ensure_wallet(user_id)

    assert (wallet, created) == (other, False)
    assert bank.rollbacks == 1


# ---------- Recargar ----------


def test_top_up_adds_balance_and_records_movement(service, bank, user_id):
    bank.open_wallet(user_id, balance="10.00")

    wallet = service.top_up(user_id, Decimal("25.50"))

    assert wallet.balance == Decimal("35.50")
    assert bank.movements(user_id) == [(RECARGA, Decimal("25.50"))]
    assert bank.transactions[0].balance_after == Decimal("35.50")
    assert bank.transactions[0].order_id is None  # una recarga no es de ningún pedido


def test_top_up_without_wallet_creates_it(service, bank, user_id):
    wallet = service.top_up(user_id, Decimal("20.00"))

    assert wallet.balance == Decimal("20.00")


# ---------- Estado de cuenta ----------


def test_transactions_newest_first_and_paginated(service, bank, user_id):
    bank.open_wallet(user_id)
    for amount in ("1.00", "2.00", "3.00"):
        service.top_up(user_id, Decimal(amount))

    page1 = service.list_my_transactions(user_id, page=1, size=2)
    page2 = service.list_my_transactions(user_id, page=2, size=2)

    assert [t.amount for t in page1.items] == [Decimal("3.00"), Decimal("2.00")]
    assert [t.amount for t in page2.items] == [Decimal("1.00")]
    assert (page1.total, page1.pages) == (3, 2)


def test_transactions_of_new_user(service, user_id):
    page = service.list_my_transactions(user_id, page=1, size=10)

    assert (page.items, page.total, page.pages) == ([], 0, 0)


# ---------- Evento user.registered (RabbitMQ) ----------


@pytest.fixture
def session_from_bank(bank, monkeypatch):
    """El manejador abre su propia sesión con SessionLocal(): se reemplaza por el banco falso."""
    session = MagicMock()
    session.__enter__.return_value = bank
    monkeypatch.setattr(handlers, "SessionLocal", lambda: session)
    return bank


def test_user_registered_creates_the_wallet(session_from_bank, user_id):
    handlers.handle_user_registered({"user_id": str(user_id), "email": "ana@test.com"})
    handlers.handle_user_registered({"user_id": str(user_id), "email": "ana@test.com"})  # repetido

    assert len(session_from_bank.wallets) == 1


def _message(body: dict | bytes):
    channel, method = MagicMock(), MagicMock(delivery_tag=7)
    raw = body if isinstance(body, bytes) else json.dumps(body).encode()
    return channel, method, raw


def test_consumer_acks_processed_events(session_from_bank, user_id):
    channel, method, body = _message({"event_type": USER_REGISTERED, "data": {"user_id": str(user_id)}})

    EventConsumer()._on_message(channel, method, None, body)

    channel.basic_ack.assert_called_once_with(delivery_tag=7)
    assert len(session_from_bank.wallets) == 1


def test_consumer_ignores_events_it_does_not_handle():
    channel, method, body = _message({"event_type": "order.confirmed", "data": {}})

    EventConsumer()._on_message(channel, method, None, body)

    channel.basic_ack.assert_called_once_with(delivery_tag=7)


@pytest.mark.parametrize(
    "body",
    [b"esto no es json", {"sin": "event_type"}, {"event_type": USER_REGISTERED, "data": {"user_id": "x"}}],
)
def test_consumer_sends_broken_messages_to_the_dlq(session_from_bank, body):
    """Un mensaje que no se puede procesar va a la cola de errores (DLQ): no se reintenta para siempre."""
    channel, method, raw = _message(body)

    EventConsumer()._on_message(channel, method, None, raw)

    channel.basic_nack.assert_called_once_with(delivery_tag=7, requeue=False)
    channel.basic_ack.assert_not_called()


def test_consumer_stop_without_start_does_not_fail():
    EventConsumer().stop()


def test_handlers_are_registered():
    assert handlers.HANDLERS[USER_REGISTERED] is handlers.handle_user_registered
