"""
Pruebas de la API con TestClient (como MockMvc de Spring): seguridad, validaciones y formato de errores.
La lógica de negocio ya se probó en los otros archivos; aquí se prueba la "capa web".
"""

import uuid
from collections.abc import Iterator
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_db
from app.api.v1.endpoints.cart import get_cart_service
from app.main import app
from app.models.order import CONFIRMADO, ENVIADO
from app.services.cart_service import CartService
from tests.conftest import FakeProducts, make_cart, make_order, token_for

API = "/api/v1"


def _fake_db() -> Iterator[MagicMock]:
    yield MagicMock(name="db")


@pytest.fixture
def client(monkeypatch, published) -> Iterator[TestClient]:
    """
    TestClient SIN "with": no ejecuta el lifespan (no hace falta cerrar clientes HTTP).
    Los repositorios de pedidos se reemplazan por un MagicMock compartido: 'client.orders'.
    """
    orders = MagicMock(name="orders")
    monkeypatch.setattr("app.services.order_service.OrderRepository", lambda db: orders)
    app.dependency_overrides[get_db] = _fake_db
    test_client = TestClient(app)
    test_client.orders = orders
    yield test_client
    app.dependency_overrides.clear()


def auth(user_id: uuid.UUID, role: str = "CUSTOMER") -> dict[str, str]:
    return {"Authorization": f"Bearer {token_for(user_id, role)}"}


# ---------- Autenticación (401) ----------


def test_without_token_is_401(client):
    response = client.get(f"{API}/orders/me")

    assert response.status_code == 401
    assert response.json()["error"] == "NOT_AUTHENTICATED"
    assert response.headers["WWW-Authenticate"] == "Bearer"


def test_expired_token_is_401(client, user_id):
    expired = token_for(user_id, minutes=-1)

    response = client.get(f"{API}/orders/me", headers={"Authorization": f"Bearer {expired}"})

    assert (response.status_code, response.json()["error"]) == (401, "TOKEN_EXPIRED")


@pytest.mark.parametrize(
    "token",
    [
        "esto-no-es-un-jwt",
        # Firmado con OTRA clave (HS256 con un secreto): no lo creó user-service
        "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIiwicm9sZSI6IkFETUlOIn0.firma",
    ],
)
def test_invalid_token_is_401(client, token):
    response = client.get(f"{API}/orders/me", headers={"Authorization": f"Bearer {token}"})

    assert (response.status_code, response.json()["error"]) == (401, "INVALID_TOKEN")


def test_token_with_invalid_subject_is_401(client):
    """sub que no es un UUID -> INVALID_TOKEN (no un 500)."""
    token = token_for("no-es-uuid")  # type: ignore[arg-type]

    response = client.get(f"{API}/orders/me", headers={"Authorization": f"Bearer {token}"})

    assert (response.status_code, response.json()["error"]) == (401, "INVALID_TOKEN")


def test_token_in_cookie_is_accepted(client, user_id):
    client.orders.search.return_value = ([], 0)
    client.cookies.set("access_token", token_for(user_id))

    response = client.get(f"{API}/orders/me")

    assert response.status_code == 200


# ---------- Autorización (403) ----------


def test_customer_cannot_use_admin_endpoints(client, user_id):
    response = client.get(f"{API}/admin/orders", headers=auth(user_id, "CUSTOMER"))

    assert (response.status_code, response.json()["error"]) == (403, "FORBIDDEN")
    client.orders.search.assert_not_called()


def test_admin_can_list_all_orders(client, user_id):
    client.orders.search.return_value = ([make_order(user_id)], 1)

    response = client.get(f"{API}/admin/orders?code=000001", headers=auth(uuid.uuid4(), "ADMIN"))

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 1
    assert body["items"][0]["user_id"] == str(user_id)


# ---------- Pedidos ----------


def test_my_orders_uses_the_user_from_the_token(client, user_id):
    client.orders.search.return_value = ([make_order(user_id)], 1)

    response = client.get(f"{API}/orders/me?status=CONFIRMADO&page=1&size=5", headers=auth(user_id))

    assert response.status_code == 200
    client.orders.search.assert_called_once_with(0, 5, user_id=user_id, status=CONFIRMADO)


def test_order_detail_of_someone_else_is_404(client, user_id):
    client.orders.get.return_value = make_order(uuid.uuid4())

    response = client.get(f"{API}/orders/me/{uuid.uuid4()}", headers=auth(user_id))

    assert (response.status_code, response.json()["error"]) == (404, "ORDER_NOT_FOUND")


def test_order_detail(client, user_id):
    order = make_order(user_id)
    client.orders.get.return_value = order

    response = client.get(f"{API}/orders/me/{order.id}", headers=auth(user_id))

    assert response.status_code == 200
    body = response.json()
    assert (body["code"], body["total"], len(body["items"])) == (order.code, "20.00", 1)


def test_cancel_shipped_order_is_409(client, user_id):
    client.orders.get_for_update.return_value = make_order(user_id, status=ENVIADO)

    response = client.post(f"{API}/orders/me/{uuid.uuid4()}/cancel", headers=auth(user_id))

    assert (response.status_code, response.json()["error"]) == (409, "ORDER_NOT_CANCELLABLE")


def test_admin_change_status(client, user_id):
    order = make_order(user_id, status=CONFIRMADO)
    client.orders.get_for_update.return_value = order

    response = client.patch(
        f"{API}/admin/orders/{order.id}/status", json={"status": "ENVIADO"}, headers=auth(user_id, "ADMIN")
    )

    assert (response.status_code, response.json()["status"]) == (200, ENVIADO)


# ---------- Validaciones (422) ----------


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("get", "/orders/me?size=500", None),  # size máximo 100
        ("get", "/orders/me?status=INVENTADO", None),
        ("get", "/orders/me/no-es-un-uuid", None),
        ("post", "/cart/items", {"product_id": "no-es-uuid", "quantity": 1}),
        ("post", "/cart/items", {"product_id": str(uuid.uuid4()), "quantity": 0}),
        ("post", "/cart/items", {"product_id": str(uuid.uuid4()), "quantity": 101}),
    ],
)
def test_invalid_input_is_422(client, user_id, method, path, body):
    response = client.request(method.upper(), f"{API}{path}", json=body, headers=auth(user_id))

    assert response.status_code == 422
    assert response.json()["error"] == "VALIDATION_ERROR"


def test_admin_cannot_set_arbitrary_status(client, user_id):
    """El ADMIN solo puede poner ENVIADO o ENTREGADO (CANCELADO lo hace el cliente con reembolso)."""
    response = client.patch(
        f"{API}/admin/orders/{uuid.uuid4()}/status", json={"status": "CANCELADO"}, headers=auth(user_id, "ADMIN")
    )

    assert response.status_code == 422
    client.orders.get_for_update.assert_not_called()


def test_malformed_json_is_422(client, user_id):
    response = client.post(
        f"{API}/cart/items",
        content="{esto no es json",
        headers={**auth(user_id), "Content-Type": "application/json"},
    )

    assert response.status_code == 422
    assert response.json()["details"] == [{"field": "body", "message": "El cuerpo no es un JSON válido"}]


# ---------- Carrito (con product-service falso) ----------


def test_add_to_cart(client, user_id):
    products = FakeProducts()
    product = products.add(uuid.uuid4(), price="12.00", stock=5)
    cart_service = CartService(MagicMock(name="db"), products=products)
    cart_service.carts = MagicMock(name="carts")
    cart_service.carts.get_by_user.return_value = make_cart(user_id, [])
    app.dependency_overrides[get_cart_service] = lambda: cart_service

    response = client.post(f"{API}/cart/items", json={"product_id": str(product), "quantity": 2}, headers=auth(user_id))

    assert response.status_code == 200
    body = response.json()
    assert (body["items_count"], body["total"], body["can_checkout"]) == (2, "24.00", True)


# ---------- Catálogo de estados y errores del framework ----------


def test_order_statuses_is_public(client, monkeypatch):
    status = SimpleNamespace(
        code="ENVIADO",
        label="Enviado",
        description="Va en camino",
        severity="info",
        icon="pi pi-truck",
        sort_order=4,
        step_order=3,
    )
    repo = MagicMock()
    repo.list_all.return_value = [status]
    monkeypatch.setattr("app.api.v1.endpoints.order_statuses.OrderStatusRepository", lambda db: repo)

    response = client.get(f"{API}/orders/statuses")  # sin token

    assert response.status_code == 200
    assert response.json()[0]["label"] == "Enviado"


def test_unknown_route_is_404_with_standard_format(client):
    response = client.get(f"{API}/no-existe")

    assert response.status_code == 404
    assert response.json() == {"error": "NOT_FOUND", "message": "La ruta no existe"}


def test_wrong_method_is_405(client, user_id):
    response = client.delete(f"{API}/orders/me", headers=auth(user_id))

    assert (response.status_code, response.json()["error"]) == (405, "METHOD_NOT_ALLOWED")


def test_health(client):
    response = client.get("/health")

    assert response.json() == {"status": "ok", "service": "order-service"}


def test_ready_reports_database_down(client):
    def broken_db():
        db = MagicMock()
        db.execute.side_effect = RuntimeError("SQL Server apagado")
        yield db

    app.dependency_overrides[get_db] = broken_db

    response = client.get("/health/ready")

    assert response.status_code == 503
    assert response.json()["database"] == "error"
