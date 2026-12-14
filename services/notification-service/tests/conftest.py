"""
Configuración COMPARTIDA por todas las pruebas de notification-service.
(pytest carga este archivo solo, antes que cualquier prueba.)

Las pruebas NO usan SQL Server, RabbitMQ, user-service ni un servidor de correo:
  - FakeRepository: guarda en memoria los correos y los eventos ya procesados.
  - FakeUsers: hace de user-service (datos del cliente y lista de ADMIN).
  - mailbox: reemplaza el envío SMTP; guarda los correos "enviados" y puede simular fallos.
  - Las esperas entre reintentos (time.sleep) se reemplazan: las pruebas no esperan de verdad.
"""

import os
import tempfile
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

# ------------------------------------------------------------
# 1) Configuración de PRUEBA, ANTES de importar la app.
# ------------------------------------------------------------


def _generate_rsa_keys(folder: Path) -> tuple[bytes, Path]:
    """Par de claves RSA solo para las pruebas: la privada firma los tokens, la pública los verifica."""
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    private_pem = private_key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    public_path = folder / "jwt_public.pem"
    public_path.write_bytes(
        private_key.public_key().public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
        )
    )
    return private_pem, public_path


_PRIVATE_PEM, _PUBLIC_KEY = _generate_rsa_keys(Path(tempfile.mkdtemp(prefix="notification-service-tests-")))

os.environ.update(
    {
        "DATABASE_URL": "mssql+pyodbc://test:test@localhost:1433/test_db?driver=ODBC+Driver+18+for+SQL+Server",
        "INTERNAL_API_KEY": "clave-interna-de-prueba",
        "USER_SERVICE_URL": "http://user-service.test",
        "RABBITMQ_URL": "amqp://test:test@localhost:5672/",
        "JWT_PUBLIC_KEY_PATH": str(_PUBLIC_KEY),
        "SMTP_FROM": "no-reply@mercatech.test",
        "EMAIL_MAX_RETRIES": "3",
    }
)

# Recién ahora se importa la app (ya con la configuración de prueba).
from sqlalchemy.exc import IntegrityError  # noqa: E402

from app.core.security import JWT_ISSUER  # noqa: E402
from app.models.notification import ENVIADA, Notification  # noqa: E402
from app.services import email_service  # noqa: E402
from app.services.email_service import Email  # noqa: E402

# ------------------------------------------------------------
# 2) Tokens (los que en la vida real crea user-service)
# ------------------------------------------------------------


def token_for(user_id: uuid.UUID | str, role: str = "ADMIN", minutes: int = 30) -> str:
    now = datetime.now(UTC)
    payload = {
        "sub": str(user_id),
        "role": role,
        "iss": JWT_ISSUER,
        "iat": now,
        "exp": now + timedelta(minutes=minutes),
    }
    return jwt.encode(payload, _PRIVATE_PEM, algorithm="RS256")


def integrity_error() -> IntegrityError:
    """Lo que lanza SQL Server cuando se viola una PRIMARY KEY / UNIQUE."""
    return IntegrityError("INSERT", {}, Exception("PK violada"))


# ------------------------------------------------------------
# 3) Eventos de prueba (mismo formato que publican los otros servicios)
# ------------------------------------------------------------


def make_event(event_type: str, data: dict[str, Any], event_id: uuid.UUID | None = None) -> dict[str, Any]:
    return {
        "event_id": str(event_id or uuid.uuid4()),
        "event_type": event_type,
        "occurred_at": datetime.now(UTC).isoformat(),
        "source": "test",
        "data": data,
    }


CUSTOMER_ID = uuid.uuid4()
CUSTOMER = {"id": str(CUSTOMER_ID), "email": "ana@test.com", "full_name": "Ana Pérez"}
ADMINS = [
    {"email": "admin1@test.com", "full_name": "Admin Uno"},
    {"email": "admin2@test.com", "full_name": "Admin Dos"},
]


def order_data(**overrides) -> dict[str, Any]:
    data = {
        "order_id": str(uuid.uuid4()),
        "code": "ORD-2026-000007",
        "user_id": str(CUSTOMER_ID),
        "status": "CONFIRMADO",
        "total": "45.50",
        "reason": None,
        "items": [{"product_name": "Mouse", "quantity": 2, "unit_price": "10.00", "subtotal": "20.00"}],
    }
    data.update(overrides)
    return data


# ------------------------------------------------------------
# 4) Dobles de prueba
# ------------------------------------------------------------


class FakeRepository:
    """Hace de NotificationRepository: 'notifications' y 'processed_events' en memoria."""

    def __init__(self) -> None:
        self.notifications: list[Notification] = []
        self.processed: dict[uuid.UUID, str] = {}

    def is_processed(self, event_id: uuid.UUID) -> bool:
        return event_id in self.processed

    def mark_processed(self, event_id: uuid.UUID, event_type: str) -> None:
        self.processed[event_id] = event_type

    def already_sent(self, event_id: uuid.UUID, recipient: str) -> bool:
        return any(
            n.event_id == event_id and n.recipient_email == recipient and n.status == ENVIADA
            for n in self.notifications
        )

    def add(self, notification: Notification) -> Notification:
        notification.id = uuid.uuid4()
        notification.created_at = datetime.now(UTC).replace(tzinfo=None)
        self.notifications.append(notification)
        return notification

    def search(self, offset: int, limit: int, status: str | None) -> tuple[list[Notification], int]:
        found = [n for n in reversed(self.notifications) if status is None or n.status == status]
        return found[offset : offset + limit], len(found)


class FakeUsers:
    """Hace de user-service. 'fail' = excepción que lanzará (ej. servicio caído)."""

    def __init__(self) -> None:
        self.users: dict[uuid.UUID, dict[str, Any]] = {CUSTOMER_ID: CUSTOMER}
        self.admins = list(ADMINS)
        self.fail: Exception | None = None

    def get_user(self, user_id: uuid.UUID) -> dict[str, Any] | None:
        if self.fail:
            raise self.fail
        return self.users.get(user_id)

    def list_admins(self) -> list[dict[str, Any]]:
        if self.fail:
            raise self.fail
        return self.admins


class Mailbox:
    """
    Reemplaza el envío SMTP. 'sent' = correos que salieron.
    'failures' = cuántas veces seguidas fallará el envío antes de funcionar.
    """

    def __init__(self) -> None:
        self.sent: list[Email] = []
        self.attempts = 0
        self.failures = 0
        self.broken_addresses: set[str] = set()  # a estos destinatarios SIEMPRE falla

    def send(self, email: Email) -> None:
        self.attempts += 1
        if email.to in self.broken_addresses:
            raise ConnectionRefusedError(f"buzón de {email.to} no disponible")
        if self.failures > 0:
            self.failures -= 1
            raise ConnectionRefusedError("servidor de correo apagado")
        self.sent.append(email)

    def to(self) -> list[str]:
        return [e.to for e in self.sent]


# ------------------------------------------------------------
# 5) Fixtures
# ------------------------------------------------------------


@pytest.fixture
def repo() -> FakeRepository:
    return FakeRepository()


@pytest.fixture
def users() -> FakeUsers:
    return FakeUsers()


@pytest.fixture
def db() -> MagicMock:
    return MagicMock(name="db")


@pytest.fixture
def mailbox(monkeypatch) -> Mailbox:
    box = Mailbox()
    monkeypatch.setattr(email_service, "send", box.send)
    return box


@pytest.fixture
def sleeps(monkeypatch) -> list[float]:
    """Las esperas entre reintentos se ANOTAN en vez de esperar de verdad."""
    waited: list[float] = []
    monkeypatch.setattr("app.services.notification_service.time.sleep", waited.append)
    return waited
