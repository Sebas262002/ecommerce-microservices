"""
Configuración COMPARTIDA por todas las pruebas de order-service.
(pytest carga este archivo solo, antes que cualquier prueba.)

Las pruebas NO usan SQL Server, RabbitMQ ni los otros microservicios:
  - La base de datos y los repositorios se reemplazan por mocks (como @Mock en Mockito).
  - user-service, product-service y payment-service se reemplazan por clases FALSAS
    que anotan cada llamada y se pueden configurar para fallar (como un WireMock en memoria).
  - Las claves JWT se generan en una carpeta temporal: nunca se usan las reales.
"""

import os
import tempfile
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

# ------------------------------------------------------------
# 1) Configuración de PRUEBA, ANTES de importar la app.
#    La app lee la configuración al importarse (app.core.config).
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


_PRIVATE_PEM, _PUBLIC_KEY = _generate_rsa_keys(Path(tempfile.mkdtemp(prefix="order-service-tests-")))

os.environ.update(
    {
        "DATABASE_URL": "mssql+pyodbc://test:test@localhost:1433/test_db?driver=ODBC+Driver+18+for+SQL+Server",
        "INTERNAL_API_KEY": "clave-interna-de-prueba",
        "USER_SERVICE_URL": "http://user-service.test",
        "PRODUCT_SERVICE_URL": "http://product-service.test",
        "PAYMENT_SERVICE_URL": "http://payment-service.test",
        "RABBITMQ_URL": "amqp://test:test@localhost:5672/",
        "JWT_PUBLIC_KEY_PATH": str(_PUBLIC_KEY),
    }
)

# Recién ahora se importa la app (ya con la configuración de prueba).
from app.clients.base_client import DownstreamError  # noqa: E402
from app.core.exceptions import ServiceUnavailableError  # noqa: E402
from app.core.security import JWT_ISSUER  # noqa: E402
from app.models.cart import Cart  # noqa: E402
from app.models.cart_item import CartItem  # noqa: E402
from app.models.order import CONFIRMADO, Order  # noqa: E402
from app.models.order_item import OrderItem  # noqa: E402

# ------------------------------------------------------------
# 2) Tokens (los que en la vida real crea user-service)
# ------------------------------------------------------------


def token_for(user_id: uuid.UUID, role: str = "CUSTOMER", minutes: int = 30) -> str:
    """Firma un token con la clave privada de PRUEBA. minutes negativo = token expirado."""
    now = datetime.now(UTC)
    payload = {
        "sub": str(user_id),
        "role": role,
        "iss": JWT_ISSUER,
        "iat": now,
        "exp": now + timedelta(minutes=minutes),
    }
    return jwt.encode(payload, _PRIVATE_PEM, algorithm="RS256")


# ------------------------------------------------------------
# 3) Datos de prueba (objetos del modelo, sin base de datos)
# ------------------------------------------------------------


def product_info(
    product_id: uuid.UUID,
    *,
    name: str = "Mouse",
    price: str = "10.00",
    stock: int = 50,
    active: bool = True,
) -> dict[str, Any]:
    """Lo que responde product-service en /internal/products/prices para un producto."""
    return {
        "id": str(product_id),
        "sku": f"SKU-{str(product_id)[:4]}",
        "name": name,
        "price": price,
        "stock_available": stock,
        "is_active": active,
    }


def make_cart(user_id: uuid.UUID, items: list[tuple[uuid.UUID, int]]) -> Cart:
    """Un carrito con (product_id, cantidad)."""
    cart = Cart(user_id=user_id)
    cart.id = uuid.uuid4()
    for product_id, quantity in items:
        cart.items.append(CartItem(product_id=product_id, quantity=quantity))
    return cart


def make_order(user_id: uuid.UUID, status: str = CONFIRMADO, **overrides) -> Order:
    """Un pedido ya guardado, con un producto (2 x 10.00)."""
    now = datetime.now(UTC)
    order = Order(
        id=overrides.pop("id", uuid.uuid4()),
        code=overrides.pop("code", "ORD-2026-000001"),
        user_id=user_id,
        status=status,
        total=Decimal("20.00"),
        shipping_address="Casa: Av. Siempre Viva 742, Quito, Ecuador",
        rejection_reason=None,
        created_at=now,
        updated_at=now,
        items=[
            OrderItem(
                product_id=uuid.uuid4(),
                product_name="Mouse",
                unit_price=Decimal("10.00"),
                quantity=2,
                subtotal=Decimal("20.00"),
            )
        ],
    )
    for key, value in overrides.items():
        setattr(order, key, value)
    return order


CUSTOMER_OK: dict[str, Any] = {
    "is_active": True,
    "default_address": {
        "label": "Casa",
        "street": "Av. Siempre Viva 742",
        "city": "Quito",
        "state": None,
        "postal_code": None,
        "country": "Ecuador",
    },
}


# ------------------------------------------------------------
# 4) Microservicios FALSOS
#    Cada uno guarda las llamadas en "calls" para verificarlas después
#    (como verify(mock).metodo(...) de Mockito).
#    En "fail" se pone la excepción que debe lanzar un método: fail["charge"] = DownstreamError(...)
# ------------------------------------------------------------


class _FakeService:
    def __init__(self) -> None:
        self.calls: list[tuple[str, Any]] = []
        self.fail: dict[str, Exception] = {}

    def _call(self, method: str, *args: Any) -> None:
        self.calls.append((method, *args))
        if method in self.fail:
            raise self.fail[method]

    def called(self, method: str) -> bool:
        return any(c[0] == method for c in self.calls)


class FakeUsers(_FakeService):
    def __init__(self, customer: dict[str, Any] | None = None) -> None:
        super().__init__()
        self.customer = customer

    def get_user(self, user_id: uuid.UUID) -> dict[str, Any] | None:
        self._call("get_user", user_id)
        return self.customer


class FakeProducts(_FakeService):
    def __init__(self) -> None:
        super().__init__()
        self.catalog: dict[uuid.UUID, dict[str, Any]] = {}

    def add(self, product_id: uuid.UUID, **kwargs: Any) -> uuid.UUID:
        self.catalog[product_id] = product_info(product_id, **kwargs)
        return product_id

    def get_prices(self, product_ids: list[uuid.UUID]) -> dict[str, Any]:
        self._call("get_prices", list(product_ids))
        return {"items": [self.catalog[p] for p in product_ids if p in self.catalog]}

    def reserve(self, order_id: uuid.UUID, items: list[tuple[uuid.UUID, int]]) -> dict[str, Any]:
        self._call("reserve", order_id, items)
        return {}

    def confirm(self, order_id: uuid.UUID) -> dict[str, Any]:
        self._call("confirm", order_id)
        return {}

    def release(self, order_id: uuid.UUID) -> dict[str, Any]:
        self._call("release", order_id)
        return {}


class FakePayments(_FakeService):
    def charge(self, order_id: uuid.UUID, user_id: uuid.UUID, amount: Decimal) -> dict[str, Any]:
        self._call("charge", order_id, user_id, amount)
        return {}

    def refund(self, order_id: uuid.UUID) -> dict[str, Any]:
        self._call("refund", order_id)
        return {}


def downstream(service: str, status_code: int, error_code: str, message: str) -> DownstreamError:
    """Atajo para simular un 4xx de otro servicio."""
    return DownstreamError(service, status_code, error_code, message)


def unavailable(service: str = "servicio") -> ServiceUnavailableError:
    """Atajo para simular un servicio caído o un timeout."""
    return ServiceUnavailableError(f"{service} no está disponible")


# ------------------------------------------------------------
# 5) Fixtures
# ------------------------------------------------------------


@pytest.fixture
def user_id() -> uuid.UUID:
    return uuid.uuid4()


@pytest.fixture
def db() -> MagicMock:
    """Sesión de base de datos falsa: commit, rollback y refresh no hacen nada."""
    return MagicMock(name="db")


@pytest.fixture
def products() -> FakeProducts:
    return FakeProducts()


@pytest.fixture
def payments() -> FakePayments:
    return FakePayments()


@pytest.fixture
def published(monkeypatch) -> Iterator[list[dict[str, Any]]]:
    """
    Reemplaza publish_event (RabbitMQ) por una lista: cada evento publicado queda ahí.
    Se parchea en CADA módulo que lo importó con "from ... import publish_event".
    """
    events: list[dict[str, Any]] = []
    for module in ("app.services.order_saga", "app.services.order_service"):
        monkeypatch.setattr(f"{module}.publish_event", events.append)
    yield events
