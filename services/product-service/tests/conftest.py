"""
Configuración COMPARTIDA por todas las pruebas de product-service.
(pytest carga este archivo solo, antes que cualquier prueba.)

Las pruebas NO usan SQL Server ni RabbitMQ:
  - Productos y categorías: repositorios reemplazados por MagicMock (como @Mock en Mockito).
  - Stock y reservas: una "BODEGA FALSA" en memoria (FakeWarehouse) que imita los UPDATE
    con condición de SQL Server, el commit y el ROLLBACK. Así se puede comprobar que el stock
    queda EXACTAMENTE igual cuando una reserva falla (todo o nada).
  - Las claves JWT se generan en una carpeta temporal: nunca se usan las reales.
"""

import copy
import os
import tempfile
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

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


_PRIVATE_PEM, _PUBLIC_KEY = _generate_rsa_keys(Path(tempfile.mkdtemp(prefix="product-service-tests-")))

SERVICE_KEY = "clave-interna-de-prueba"

os.environ.update(
    {
        "DATABASE_URL": "mssql+pyodbc://test:test@localhost:1433/test_db?driver=ODBC+Driver+18+for+SQL+Server",
        "INTERNAL_API_KEY": SERVICE_KEY,
        "RABBITMQ_URL": "amqp://test:test@localhost:5672/",
        "JWT_PUBLIC_KEY_PATH": str(_PUBLIC_KEY),
        "STOCK_RESERVATION_TTL_MINUTES": "10",
        "LOW_STOCK_THRESHOLD": "5",
    }
)

# Recién ahora se importa la app (ya con la configuración de prueba).
from sqlalchemy.exc import IntegrityError  # noqa: E402

from app.core.security import JWT_ISSUER  # noqa: E402
from app.models.category import Category  # noqa: E402
from app.models.product import Product  # noqa: E402
from app.models.stock_reservation import RESERVADA, StockReservation  # noqa: E402

# ------------------------------------------------------------
# 2) Tokens (los que en la vida real crea user-service)
# ------------------------------------------------------------


def token_for(user_id: uuid.UUID | str, role: str = "CUSTOMER", minutes: int = 30) -> str:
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


def utc_now() -> datetime:
    """Misma hora que usa el servicio: UTC sin zona."""
    return datetime.now(UTC).replace(tzinfo=None)


# ------------------------------------------------------------
# 3) Datos de prueba
# ------------------------------------------------------------


def make_category(**overrides) -> Category:
    data = {"id": uuid.uuid4(), "name": "Accesorios", "description": None, "created_at": utc_now()}
    data.update(overrides)
    return Category(**data)


def make_product(**overrides) -> Product:
    now = utc_now()
    category = overrides.pop("category", None) or make_category()
    data = {
        "id": uuid.uuid4(),
        "sku": "MOU-001",
        "name": "Mouse",
        "description": None,
        "price": Decimal("10.00"),
        "category_id": category.id,
        "stock_total": 20,
        "stock_reserved": 0,
        "is_active": True,
        "created_at": now,
        "updated_at": now,
    }
    data.update(overrides)
    product = Product(**data)
    product.category = category
    return product


# ------------------------------------------------------------
# 4) La BODEGA FALSA: hace de sesión de BD (db) Y de ReservationRepository.
# ------------------------------------------------------------


class FakeWarehouse:
    """
    Imita a SQL Server para el stock:
      - Cada método de "UPDATE" aplica la MISMA condición que el SQL real.
      - commit() guarda una "foto" del estado; rollback() vuelve a la última foto.
    """

    def __init__(self) -> None:
        self.products: dict[uuid.UUID, Product] = {}
        self.reservations: list[StockReservation] = []
        self.commits = 0
        self.rollbacks = 0
        self.fail_next_commit: Exception | None = None
        self._snapshot = self._take_snapshot()

    # ----- Preparar datos -----

    def add_product(self, **kwargs: Any) -> Product:
        product = make_product(**kwargs)
        self.products[product.id] = product
        self._snapshot = self._take_snapshot()
        return product

    def add_reservation(
        self, order_id: uuid.UUID, product: Product, quantity: int, status: str = RESERVADA, minutes: int = 10
    ) -> StockReservation:
        """Una reserva ya guardada (y el stock apartado/vendido de forma coherente)."""
        r = StockReservation(
            id=uuid.uuid4(),
            order_id=order_id,
            product_id=product.id,
            quantity=quantity,
            status=status,
            expires_at=utc_now() + timedelta(minutes=minutes),
        )
        self.reservations.append(r)
        self._snapshot = self._take_snapshot()
        return r

    def stock(self, product: Product) -> tuple[int, int]:
        """(stock_total, stock_reserved) de un producto."""
        return product.stock_total, product.stock_reserved

    # ----- Como la sesión de BD (db) -----

    def commit(self) -> None:
        if self.fail_next_commit is not None:
            error, self.fail_next_commit = self.fail_next_commit, None
            raise error
        self.commits += 1
        self._snapshot = self._take_snapshot()

    def rollback(self) -> None:
        self.rollbacks += 1
        stock, reservations = self._snapshot
        for pid, (total, reserved, active) in stock.items():
            p = self.products.get(pid)
            if p is not None:
                p.stock_total, p.stock_reserved, p.is_active = total, reserved, active
        self.reservations = [r for r, _ in reservations]
        for r, status in reservations:
            r.status = status

    def expire_all(self) -> None:
        """En la BD real recarga los objetos; aquí ya están al día."""

    def refresh(self, obj: Any) -> None:
        """Igual que expire_all: no hay nada que recargar."""

    def _take_snapshot(self):
        stock = {pid: (p.stock_total, p.stock_reserved, p.is_active) for pid, p in self.products.items()}
        return stock, [(r, r.status) for r in self.reservations]

    # ----- Como ReservationRepository (mismas condiciones que el SQL) -----

    def get_products(self, product_ids: list[uuid.UUID]) -> list[Product]:
        return [self.products[pid] for pid in product_ids if pid in self.products]

    def try_reserve(self, product_id: uuid.UUID, quantity: int) -> bool:
        p = self.products.get(product_id)
        if p is None or not p.is_active or p.stock_total - p.stock_reserved < quantity:
            return False  # 0 filas afectadas
        p.stock_reserved += quantity
        return True

    def move_reserved_to_sold(self, product_id: uuid.UUID, quantity: int) -> None:
        p = self.products[product_id]
        p.stock_total -= quantity
        p.stock_reserved -= quantity

    def unreserve(self, product_id: uuid.UUID, quantity: int) -> None:
        self.products[product_id].stock_reserved -= quantity

    def return_to_stock(self, product_id: uuid.UUID, quantity: int) -> None:
        self.products[product_id].stock_total += quantity

    def list_by_order(self, order_id: uuid.UUID) -> list[StockReservation]:
        return sorted((r for r in self.reservations if r.order_id == order_id), key=lambda r: r.product_id)

    def add(self, reservation: StockReservation) -> None:
        reservation.id = uuid.uuid4()
        self.reservations.append(reservation)

    def change_status(self, reservation_id: uuid.UUID, from_status: str, to_status: str) -> bool:
        for r in self.reservations:
            if r.id == reservation_id and r.status == from_status:
                r.status = to_status
                return True
        return False

    def find_expired_order_ids(self, now: datetime, limit: int = 100) -> list[uuid.UUID]:
        ids = {r.order_id for r in self.reservations if r.status == RESERVADA and r.expires_at < now}
        return list(ids)[:limit]


def integrity_error() -> IntegrityError:
    """Lo que lanza SQL Server cuando se viola un UNIQUE (ej. dos peticiones a la vez)."""
    return IntegrityError("INSERT", {}, Exception("UNIQUE violado"))


def snapshot(warehouse: FakeWarehouse) -> dict:
    """Foto del stock de todos los productos, para comparar antes/después."""
    return copy.deepcopy({pid: warehouse.stock(p) for pid, p in warehouse.products.items()})


# ------------------------------------------------------------
# 5) Fixtures
# ------------------------------------------------------------


@pytest.fixture
def warehouse() -> FakeWarehouse:
    return FakeWarehouse()


@pytest.fixture
def published(monkeypatch) -> Iterator[list[dict[str, Any]]]:
    """Reemplaza publish_event (RabbitMQ) por una lista con los eventos publicados."""
    events: list[dict[str, Any]] = []
    monkeypatch.setattr("app.services.stock_service.publish_event", events.append)
    yield events
