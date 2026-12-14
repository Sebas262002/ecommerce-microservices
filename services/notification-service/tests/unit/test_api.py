"""
Pruebas de la API con TestClient: el panel de correos es SOLO para ADMIN.
"""

import uuid
from collections.abc import Iterator
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_db
from app.main import app
from app.models.notification import ENVIADA, FALLIDA, Notification
from tests.conftest import FakeRepository, token_for

API = "/api/v1/admin/notifications"


@pytest.fixture
def repo(monkeypatch) -> FakeRepository:
    repo = FakeRepository()
    monkeypatch.setattr("app.services.notification_service.NotificationRepository", lambda db: repo)
    return repo


@pytest.fixture
def client(repo) -> Iterator[TestClient]:
    """TestClient SIN "with": no arranca el consumidor de RabbitMQ."""

    def fake_db():
        yield MagicMock(name="db")

    app.dependency_overrides[get_db] = fake_db
    yield TestClient(app)
    app.dependency_overrides.clear()


def admin() -> dict[str, str]:
    return {"Authorization": f"Bearer {token_for(uuid.uuid4(), 'ADMIN')}"}


def _notification(repo: FakeRepository, status: str) -> None:
    repo.add(
        Notification(
            event_id=uuid.uuid4(),
            event_type="order.shipped",
            recipient_email="ana@test.com",
            subject="Tu pedido va en camino",
            status=status,
            attempts=1 if status == ENVIADA else 3,
            last_error=None if status == ENVIADA else "Intento 3: apagado",
        )
    )


def test_admin_sees_failed_emails(client, repo):
    _notification(repo, ENVIADA)
    _notification(repo, FALLIDA)

    response = client.get(f"{API}?status=FALLIDA", headers=admin())

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 1
    assert (body["items"][0]["status"], body["items"][0]["attempts"]) == ("FALLIDA", 3)


def test_without_token_is_401(client):
    response = client.get(API)

    assert (response.status_code, response.json()["error"]) == (401, "NOT_AUTHENTICATED")


def test_customer_is_403(client):
    response = client.get(API, headers={"Authorization": f"Bearer {token_for(uuid.uuid4(), 'CUSTOMER')}"})

    assert (response.status_code, response.json()["error"]) == (403, "FORBIDDEN")


@pytest.mark.parametrize(
    ("token", "error"),
    [("no-es-un-jwt", "INVALID_TOKEN"), (token_for(uuid.uuid4(), minutes=-1), "TOKEN_EXPIRED")],
)
def test_bad_tokens(client, token, error):
    response = client.get(API, headers={"Authorization": f"Bearer {token}"})

    assert (response.status_code, response.json()["error"]) == (401, error)


@pytest.mark.parametrize("query", ["status=INVENTADO", "size=500", "page=0"])
def test_invalid_filters_are_422(client, query):
    response = client.get(f"{API}?{query}", headers=admin())

    assert (response.status_code, response.json()["error"]) == (422, "VALIDATION_ERROR")


def test_unknown_route_is_404(client):
    assert client.get("/api/v1/no-existe").json() == {"error": "NOT_FOUND", "message": "La ruta no existe"}


def test_health(client):
    assert client.get("/health").json() == {"status": "ok", "service": "notification-service"}


def test_ready_reports_database_down(client):
    def broken_db():
        db = MagicMock()
        db.execute.side_effect = RuntimeError("SQL Server apagado")
        yield db

    app.dependency_overrides[get_db] = broken_db

    response = client.get("/health/ready")

    assert (response.status_code, response.json()["database"]) == (503, "error")
