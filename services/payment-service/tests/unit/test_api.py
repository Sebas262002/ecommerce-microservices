"""
Pruebas de la API con TestClient (como MockMvc de Spring): seguridad, validaciones y formato de errores.
Incluye los endpoints INTERNOS (/internal/payments) que usa la Saga de order-service.
"""

import uuid
from collections.abc import Iterator
from decimal import Decimal
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_db
from app.main import app
from tests.conftest import SERVICE_KEY, FakeBank, token_for

API = "/api/v1"
INTERNAL = {"X-Service-Key": SERVICE_KEY}


@pytest.fixture
def client(bank: FakeBank) -> Iterator[TestClient]:
    """TestClient SIN "with": no arranca el consumidor de RabbitMQ. La BD es el banco falso."""

    def fake_db():
        yield bank

    app.dependency_overrides[get_db] = fake_db
    yield TestClient(app)
    app.dependency_overrides.clear()


def auth(user_id: uuid.UUID) -> dict[str, str]:
    return {"Authorization": f"Bearer {token_for(user_id)}"}


# ---------- Mi billetera ----------


def test_my_wallet_comes_from_the_token(client, bank, user_id):
    bank.open_wallet(user_id, balance="12.34")
    bank.open_wallet(uuid.uuid4(), balance="999.00")  # la de otro cliente: no se ve

    response = client.get(f"{API}/wallet/me", headers=auth(user_id))

    assert response.status_code == 200
    assert (response.json()["balance"], response.json()["currency"]) == ("12.34", "USD")


def test_top_up(client, bank, user_id):
    response = client.post(f"{API}/wallet/me/topup", json={"amount": "50.00"}, headers=auth(user_id))

    assert (response.status_code, response.json()["balance"]) == (200, "50.00")
    assert bank.balance(user_id) == Decimal("50.00")


def test_my_transactions(client, user_id):
    client.post(f"{API}/wallet/me/topup", json={"amount": "5.00"}, headers=auth(user_id))

    response = client.get(f"{API}/wallet/me/transactions?page=1&size=5", headers=auth(user_id))

    body = response.json()
    assert (body["total"], body["items"][0]["type"]) == (1, "RECARGA")


@pytest.mark.parametrize("amount", ["0", "-5", "10000.01", "1.999", "abc"])
def test_invalid_top_up_is_422(client, bank, user_id, amount):
    response = client.post(f"{API}/wallet/me/topup", json={"amount": amount}, headers=auth(user_id))

    assert (response.status_code, response.json()["error"]) == (422, "VALIDATION_ERROR")
    assert bank.wallets == {}  # no se tocó nada


def test_max_top_up_is_allowed(client, user_id):
    response = client.post(f"{API}/wallet/me/topup", json={"amount": "10000.00"}, headers=auth(user_id))

    assert response.status_code == 200


# ---------- Autenticación ----------


def test_without_token_is_401(client):
    response = client.get(f"{API}/wallet/me")

    assert (response.status_code, response.json()["error"]) == (401, "NOT_AUTHENTICATED")
    assert response.headers["WWW-Authenticate"] == "Bearer"


@pytest.mark.parametrize(
    ("token", "error"),
    [
        ("no-es-un-jwt", "INVALID_TOKEN"),
        (token_for("no-es-uuid"), "INVALID_TOKEN"),
        (token_for(uuid.uuid4(), minutes=-1), "TOKEN_EXPIRED"),
    ],
)
def test_bad_tokens_are_401(client, token, error):
    response = client.get(f"{API}/wallet/me", headers={"Authorization": f"Bearer {token}"})

    assert (response.status_code, response.json()["error"]) == (401, error)


def test_token_in_cookie_is_accepted(client, user_id):
    client.cookies.set("access_token", token_for(user_id))

    assert client.get(f"{API}/wallet/me").status_code == 200


# ---------- Internos: lo que hace la Saga ----------


@pytest.mark.parametrize("headers", [{}, {"X-Service-Key": "clave-equivocada"}])
def test_internal_endpoints_need_the_service_key(client, headers, user_id):
    """Un cliente con token NO puede cobrarle a nadie: solo los microservicios con la clave interna."""
    response = client.post(
        "/internal/payments/charge",
        json={"order_id": str(uuid.uuid4()), "user_id": str(user_id), "amount": "1.00"},
        headers={**headers, **auth(user_id)},
    )

    assert (response.status_code, response.json()["error"]) == (401, "INVALID_SERVICE_KEY")


def test_charge_retry_and_refund_flow(client, bank, user_id, order_id):
    """Cobrar (201), reintentar (200, sin cobrar otra vez), reembolsar (201), reintentar (200)."""
    bank.open_wallet(user_id, balance="100.00")
    charge = {"order_id": str(order_id), "user_id": str(user_id), "amount": "45.50"}
    refund = {"order_id": str(order_id)}

    codes = [
        client.post("/internal/payments/charge", json=charge, headers=INTERNAL).status_code,
        client.post("/internal/payments/charge", json=charge, headers=INTERNAL).status_code,
        client.post("/internal/payments/refund", json=refund, headers=INTERNAL).status_code,
        client.post("/internal/payments/refund", json=refund, headers=INTERNAL).status_code,
    ]
    status = client.get(f"/internal/payments/{order_id}", headers=INTERNAL).json()

    assert codes == [201, 200, 201, 200]
    assert bank.balance(user_id) == Decimal("100.00")
    assert (status["charged"], status["refunded"], status["amount"]) == (True, True, "45.50")


def test_charge_without_funds_is_402(client, bank, user_id, order_id):
    bank.open_wallet(user_id, balance="1.00")

    response = client.post(
        "/internal/payments/charge",
        json={"order_id": str(order_id), "user_id": str(user_id), "amount": "45.50"},
        headers=INTERNAL,
    )

    assert (response.status_code, response.json()["error"]) == (402, "INSUFFICIENT_FUNDS")


def test_refund_without_charge_is_404(client):
    response = client.post("/internal/payments/refund", json={"order_id": str(uuid.uuid4())}, headers=INTERNAL)

    assert (response.status_code, response.json()["error"]) == (404, "PAYMENT_NOT_FOUND")


def test_charge_conflict_is_409(client, bank, user_id, order_id):
    bank.open_wallet(user_id, balance="100.00")
    body = {"order_id": str(order_id), "user_id": str(user_id), "amount": "10.00"}
    client.post("/internal/payments/charge", json=body, headers=INTERNAL)

    response = client.post("/internal/payments/charge", json={**body, "amount": "20.00"}, headers=INTERNAL)

    assert (response.status_code, response.json()["error"]) == (409, "PAYMENT_CONFLICT")


@pytest.mark.parametrize("amount", ["0", "-1", "1.001"])
def test_invalid_charge_amount_is_422(client, user_id, amount):
    response = client.post(
        "/internal/payments/charge",
        json={"order_id": str(uuid.uuid4()), "user_id": str(user_id), "amount": amount},
        headers=INTERNAL,
    )

    assert response.status_code == 422


# ---------- Errores del framework y health ----------


def test_unknown_route_is_404(client):
    assert client.get(f"{API}/no-existe").json() == {"error": "NOT_FOUND", "message": "La ruta no existe"}


def test_wrong_method_is_405(client, user_id):
    response = client.delete(f"{API}/wallet/me", headers=auth(user_id))

    assert (response.status_code, response.json()["error"]) == (405, "METHOD_NOT_ALLOWED")


def test_health(client):
    assert client.get("/health").json() == {"status": "ok", "service": "payment-service"}


def test_ready(client):
    assert client.get("/health/ready").json()["database"] == "ok"


def test_ready_reports_database_down(client):
    def broken_db():
        db = MagicMock()
        db.execute.side_effect = RuntimeError("SQL Server apagado")
        yield db

    app.dependency_overrides[get_db] = broken_db

    response = client.get("/health/ready")

    assert (response.status_code, response.json()["database"]) == (503, "error")
