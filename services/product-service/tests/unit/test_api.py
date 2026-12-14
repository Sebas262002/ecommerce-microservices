"""
Pruebas de la API con TestClient (como MockMvc de Spring): seguridad, validaciones y formato de errores.
Incluye los endpoints INTERNOS (/internal/**) que usa order-service con la X-Service-Key.
"""

import uuid
from collections.abc import Iterator
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_db
from app.jobs import expire_reservations
from app.main import app
from tests.conftest import SERVICE_KEY, FakeWarehouse, make_category, make_product, token_for

API = "/api/v1"
INTERNAL = {"X-Service-Key": SERVICE_KEY}


@pytest.fixture
def client(monkeypatch, warehouse, published) -> Iterator[TestClient]:
    """
    TestClient SIN "with": no arranca el lifespan (ni la tarea de reservas vencidas).
      client.products / client.categories -> repositorios falsos (MagicMock)
      warehouse                           -> la bodega falsa para los endpoints de stock
    """
    products, categories = MagicMock(name="products"), MagicMock(name="categories")
    monkeypatch.setattr("app.services.product_service.ProductRepository", lambda db: products)
    monkeypatch.setattr("app.services.product_service.CategoryRepository", lambda db: categories)
    monkeypatch.setattr("app.services.category_service.CategoryRepository", lambda db: categories)
    monkeypatch.setattr("app.services.stock_service.ReservationRepository", lambda db: warehouse)

    def fake_db():
        yield warehouse

    app.dependency_overrides[get_db] = fake_db
    test_client = TestClient(app)
    test_client.products, test_client.categories = products, categories
    yield test_client
    app.dependency_overrides.clear()


def admin() -> dict[str, str]:
    return {"Authorization": f"Bearer {token_for(uuid.uuid4(), 'ADMIN')}"}


def customer() -> dict[str, str]:
    return {"Authorization": f"Bearer {token_for(uuid.uuid4(), 'CUSTOMER')}"}


# ---------- Públicos ----------


def test_catalog_is_public(client):
    client.products.search.return_value = ([make_product(stock_total=7, stock_reserved=2)], 1)

    response = client.get(f"{API}/products?sort=price_asc")

    assert response.status_code == 200
    item = response.json()["items"][0]
    assert item["stock_available"] == 5
    assert "stock_reserved" not in item  # el público NO ve el detalle interno del stock


def test_product_detail_is_public(client):
    product = make_product(name="Mouse")
    client.products.get_by_id.return_value = product

    response = client.get(f"{API}/products/{product.id}")

    assert (response.status_code, response.json()["name"]) == (200, "Mouse")


def test_inactive_product_is_404_for_the_public(client):
    client.products.get_by_id.return_value = make_product(is_active=False)

    response = client.get(f"{API}/products/{uuid.uuid4()}")

    assert (response.status_code, response.json()["error"]) == (404, "PRODUCT_NOT_FOUND")


def test_inverted_price_range_is_422(client):
    response = client.get(f"{API}/products?min_price=100&max_price=10")

    assert (response.status_code, response.json()["error"]) == (422, "INVALID_PRICE_RANGE")


def test_categories_are_public(client):
    client.categories.list_all.return_value = [make_category(name="Laptops")]

    response = client.get(f"{API}/categories")

    assert response.json()[0]["name"] == "Laptops"


# ---------- Seguridad: 401 y 403 ----------


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("post", "/products"),
        ("patch", f"/products/{uuid.uuid4()}"),
        ("delete", f"/products/{uuid.uuid4()}"),
        ("post", f"/products/{uuid.uuid4()}/restock"),
        ("get", "/admin/products"),
        ("post", "/categories"),
        ("delete", f"/categories/{uuid.uuid4()}"),
    ],
)
def test_admin_endpoints_need_admin(client, method, path):
    without_token = client.request(method.upper(), f"{API}{path}", json={})
    as_customer = client.request(method.upper(), f"{API}{path}", json={}, headers=customer())

    assert (without_token.status_code, without_token.json()["error"]) == (401, "NOT_AUTHENTICATED")
    assert (as_customer.status_code, as_customer.json()["error"]) == (403, "FORBIDDEN")


@pytest.mark.parametrize("token", ["no-es-un-jwt", token_for("no-es-uuid", "ADMIN")])
def test_invalid_token(client, token):
    response = client.get(f"{API}/admin/products", headers={"Authorization": f"Bearer {token}"})

    assert (response.status_code, response.json()["error"]) == (401, "INVALID_TOKEN")


def test_expired_token(client):
    token = token_for(uuid.uuid4(), "ADMIN", minutes=-1)

    response = client.get(f"{API}/admin/products", headers={"Authorization": f"Bearer {token}"})

    assert (response.status_code, response.json()["error"]) == (401, "TOKEN_EXPIRED")


def test_token_in_cookie_is_accepted(client):
    client.products.search.return_value = ([], 0)
    client.cookies.set("access_token", token_for(uuid.uuid4(), "ADMIN"))

    assert client.get(f"{API}/admin/products").status_code == 200


# ---------- ADMIN ----------


def test_admin_creates_product(client):
    category = make_category()
    client.categories.get_by_id.return_value = category
    client.products.get_by_sku.return_value = None
    client.products.create.side_effect = lambda p: _as_saved(p, category)

    response = client.post(
        f"{API}/products",
        json={"sku": "lap-001", "name": "Laptop", "price": "899.99", "category_id": str(category.id)},
        headers=admin(),
    )

    assert response.status_code == 201
    assert (response.json()["sku"], response.json()["stock_total"]) == ("LAP-001", 0)


def _as_saved(product, category):
    """Lo que haría la BD al insertar: id, fechas y valores por defecto."""
    saved = make_product(
        id=uuid.uuid4(),
        sku=product.sku,
        name=product.name,
        price=product.price,
        stock_total=product.stock_total,
        category=category,
    )
    for field in ("id", "created_at", "updated_at", "stock_reserved", "is_active", "category"):
        setattr(product, field, getattr(saved, field))
    return product


def test_admin_list_includes_stock_detail(client):
    client.products.search.return_value = ([make_product(stock_total=7, stock_reserved=2)], 1)

    response = client.get(f"{API}/admin/products?low_stock=true&status=active", headers=admin())

    item = response.json()["items"][0]
    assert (item["stock_total"], item["stock_reserved"], item["is_active"]) == (7, 2, True)


def test_admin_deactivates_product(client):
    product = make_product()
    client.products.get_by_id.return_value = product

    response = client.delete(f"{API}/products/{product.id}", headers=admin())

    assert response.status_code == 204
    assert product.is_active is False


@pytest.mark.parametrize(
    ("path", "body"),
    [
        ("/products", {"sku": "con espacios", "name": "X", "price": "1", "category_id": str(uuid.uuid4())}),
        ("/products", {"sku": "LAP-1", "name": "Laptop", "price": "0", "category_id": str(uuid.uuid4())}),
        ("/products", {"sku": "LAP-1", "name": "Laptop", "price": "1.999", "category_id": str(uuid.uuid4())}),
        (f"/products/{uuid.uuid4()}/restock", {"quantity": 0}),
        ("/categories", {"name": "X"}),
    ],
)
def test_invalid_admin_input_is_422(client, path, body):
    response = client.post(f"{API}{path}", json=body, headers=admin())

    assert (response.status_code, response.json()["error"]) == (422, "VALIDATION_ERROR")


@pytest.mark.parametrize("field", ["name", "price", "is_active"])
def test_update_cannot_set_required_fields_to_null(client, field):
    response = client.patch(f"{API}/products/{uuid.uuid4()}", json={field: None}, headers=admin())

    assert response.status_code == 422


# ---------- Internos (/internal): solo otros microservicios ----------


@pytest.mark.parametrize("headers", [{}, {"X-Service-Key": "clave-equivocada"}, admin()])
def test_internal_endpoints_need_the_service_key(client, headers):
    """Ni siquiera un ADMIN puede llamarlos: son solo para microservicios."""
    response = client.post("/internal/products/prices", json={"product_ids": [str(uuid.uuid4())]}, headers=headers)

    assert (response.status_code, response.json()["error"]) == (401, "INVALID_SERVICE_KEY")


def test_internal_prices(client, warehouse: FakeWarehouse):
    mouse = warehouse.add_product(stock_total=5)
    missing = uuid.uuid4()

    response = client.post(
        "/internal/products/prices", json={"product_ids": [str(mouse.id), str(missing)]}, headers=INTERNAL
    )

    assert response.status_code == 200
    assert response.json()["missing"] == [str(missing)]


def test_internal_reservation_flow(client, warehouse: FakeWarehouse):
    """Lo que hace la Saga de order-service: reservar (201), reintentar (200), confirmar."""
    mouse = warehouse.add_product(stock_total=10)
    order_id = str(uuid.uuid4())
    body = {"order_id": order_id, "items": [{"product_id": str(mouse.id), "quantity": 3}]}

    first = client.post("/internal/stock/reservations", json=body, headers=INTERNAL)
    retry = client.post("/internal/stock/reservations", json=body, headers=INTERNAL)
    confirm = client.post(f"/internal/stock/reservations/{order_id}/confirm", headers=INTERNAL)

    assert (first.status_code, retry.status_code, confirm.status_code) == (201, 200, 200)
    assert confirm.json()["status"] == "CONFIRMADA"
    assert warehouse.stock(mouse) == (7, 0)


def test_internal_reservation_without_stock_is_409(client, warehouse: FakeWarehouse):
    mouse = warehouse.add_product(stock_total=1)
    body = {"order_id": str(uuid.uuid4()), "items": [{"product_id": str(mouse.id), "quantity": 2}]}

    response = client.post("/internal/stock/reservations", json=body, headers=INTERNAL)

    assert (response.status_code, response.json()["error"]) == (409, "INSUFFICIENT_STOCK")


def test_internal_release_unknown_order_is_404(client):
    response = client.post(f"/internal/stock/reservations/{uuid.uuid4()}/release", headers=INTERNAL)

    assert (response.status_code, response.json()["error"]) == (404, "RESERVATION_NOT_FOUND")


def test_internal_reservation_rejects_repeated_products(client):
    product_id = str(uuid.uuid4())
    body = {
        "order_id": str(uuid.uuid4()),
        "items": [{"product_id": product_id, "quantity": 1}, {"product_id": product_id, "quantity": 2}],
    }

    response = client.post("/internal/stock/reservations", json=body, headers=INTERNAL)

    assert response.status_code == 422


# ---------- Errores del framework y health ----------


def test_unknown_route_is_404(client):
    response = client.get(f"{API}/no-existe")

    assert response.json() == {"error": "NOT_FOUND", "message": "La ruta no existe"}


def test_wrong_method_is_405(client):
    response = client.put(f"{API}/categories")

    assert (response.status_code, response.json()["error"]) == (405, "METHOD_NOT_ALLOWED")


def test_health(client):
    assert client.get("/health").json() == {"status": "ok", "service": "product-service"}


def test_ready_reports_database_down(client):
    def broken_db():
        db = MagicMock()
        db.execute.side_effect = RuntimeError("SQL Server apagado")
        yield db

    app.dependency_overrides[get_db] = broken_db

    response = client.get("/health/ready")

    assert (response.status_code, response.json()["database"]) == (503, "error")


# ---------- Tarea automática ----------


def test_expiration_job_opens_its_own_session(monkeypatch, warehouse, published):
    """release_expired_once abre su propia sesión (no hay petición HTTP) y libera lo vencido."""
    mouse = warehouse.add_product(stock_total=10, stock_reserved=2)
    warehouse.add_reservation(uuid.uuid4(), mouse, 2, minutes=-1)
    session = MagicMock()
    session.__enter__.return_value = warehouse
    monkeypatch.setattr(expire_reservations, "SessionLocal", lambda: session)
    monkeypatch.setattr("app.services.stock_service.ReservationRepository", lambda db: warehouse)

    assert expire_reservations.release_expired_once() == 1
    assert warehouse.stock(mouse) == (10, 0)
