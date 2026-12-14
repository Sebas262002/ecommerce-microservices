"""
Configuración COMPARTIDA por todas las pruebas de payment-service.
(pytest carga este archivo solo, antes que cualquier prueba.)

Las pruebas NO usan SQL Server ni RabbitMQ: se usa un "BANCO FALSO" en memoria (FakeBank)
que hace de sesión de BD y de los dos repositorios (billeteras y movimientos). Imita lo que
garantiza SQL Server:
  - "restar solo si alcanza" (UPDATE ... WHERE balance >= monto),
  - el índice único que impide DOS cobros o DOS reembolsos del mismo pedido,
  - commit / ROLLBACK.
Así cada prueba puede revisar el SALDO real después de cada operación.
"""

import os
import tempfile
import uuid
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


_PRIVATE_PEM, _PUBLIC_KEY = _generate_rsa_keys(Path(tempfile.mkdtemp(prefix="payment-service-tests-")))

SERVICE_KEY = "clave-interna-de-prueba"

os.environ.update(
    {
        "DATABASE_URL": "mssql+pyodbc://test:test@localhost:1433/test_db?driver=ODBC+Driver+18+for+SQL+Server",
        "INTERNAL_API_KEY": SERVICE_KEY,
        "RABBITMQ_URL": "amqp://test:test@localhost:5672/",
        "JWT_PUBLIC_KEY_PATH": str(_PUBLIC_KEY),
    }
)

# Recién ahora se importa la app (ya con la configuración de prueba).
from sqlalchemy.exc import IntegrityError  # noqa: E402

from app.core.security import JWT_ISSUER  # noqa: E402
from app.models.transaction import Transaction  # noqa: E402
from app.models.wallet import Wallet  # noqa: E402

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


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def integrity_error() -> IntegrityError:
    """Lo que lanza SQL Server cuando se viola un UNIQUE."""
    return IntegrityError("INSERT", {}, Exception("UNIQUE violado"))


# ------------------------------------------------------------
# 3) El BANCO FALSO: hace de "db", de WalletRepository y de TransactionRepository.
# ------------------------------------------------------------


class FakeBank:
    def __init__(self) -> None:
        self.wallets: dict[uuid.UUID, Wallet] = {}
        self.transactions: list[Transaction] = []
        self.commits = 0
        self.rollbacks = 0
        # Para simular dos peticiones A LA VEZ: la próxima búsqueda de ese tipo (COBRO o
        # REEMBOLSO) "no ve" lo que ya existe, como si la otra petición aún no lo hubiera guardado.
        self.hide_next_lookup: str | None = None
        self._snapshot = self._take_snapshot()

    # ----- Preparar datos -----

    def open_wallet(self, user_id: uuid.UUID, balance: str = "0.00") -> Wallet:
        """Una billetera ya guardada, con saldo."""
        now = _now()
        wallet = Wallet(id=uuid.uuid4(), user_id=user_id, balance=Decimal(balance), created_at=now, updated_at=now)
        self.wallets[wallet.id] = wallet
        self._snapshot = self._take_snapshot()
        return wallet

    def balance(self, user_id: uuid.UUID) -> Decimal:
        return next(w.balance for w in self.wallets.values() if w.user_id == user_id)

    def movements(self, user_id: uuid.UUID) -> list[tuple[str, Decimal]]:
        """(tipo, monto) de los movimientos de un usuario, en orden."""
        wallet_ids = {w.id for w in self.wallets.values() if w.user_id == user_id}
        return [(t.type, t.amount) for t in self.transactions if t.wallet_id in wallet_ids]

    # ----- Como la sesión de BD -----

    def commit(self) -> None:
        self.commits += 1
        self._snapshot = self._take_snapshot()

    def rollback(self) -> None:
        self.rollbacks += 1
        wallets, transactions = self._snapshot
        self.wallets = {w.id: w for w, _ in wallets}
        for w, balance in wallets:
            w.balance = balance
        self.transactions = list(transactions)

    def refresh(self, obj: Any) -> None:
        """En la BD real recarga el objeto; aquí ya está al día."""

    def execute(self, *args: Any) -> None:
        """Para /health/ready (SELECT 1)."""

    def _take_snapshot(self):
        return [(w, w.balance) for w in self.wallets.values()], list(self.transactions)

    # ----- Como WalletRepository -----

    def get_by_user(self, user_id: uuid.UUID) -> Wallet | None:
        return next((w for w in self.wallets.values() if w.user_id == user_id), None)

    def get_by_id(self, wallet_id: uuid.UUID) -> Wallet | None:
        return self.wallets.get(wallet_id)

    def create(self, wallet: Wallet) -> Wallet:
        if self.get_by_user(wallet.user_id) is not None:
            raise integrity_error()  # UQ_wallets_user
        now = _now()
        wallet.id, wallet.balance, wallet.created_at, wallet.updated_at = uuid.uuid4(), Decimal("0.00"), now, now
        self.wallets[wallet.id] = wallet
        return wallet

    def add_balance(self, wallet_id: uuid.UUID, amount: Decimal) -> Decimal:
        wallet = self.wallets[wallet_id]
        wallet.balance += amount
        return wallet.balance

    def subtract_if_enough(self, wallet_id: uuid.UUID, amount: Decimal) -> Decimal | None:
        wallet = self.wallets[wallet_id]
        if wallet.balance < amount:
            return None  # 0 filas afectadas
        wallet.balance -= amount
        return wallet.balance

    # ----- Como TransactionRepository -----

    def add(self, tx: Transaction) -> Transaction:
        if tx.order_id is not None and self._find(tx.order_id, tx.type) is not None:
            raise integrity_error()  # UX_transactions_order_type: un solo COBRO / REEMBOLSO por pedido
        tx.id, tx.created_at = uuid.uuid4(), _now()
        self.transactions.append(tx)
        return tx

    def get_by_order(self, order_id: uuid.UUID, tx_type: str) -> Transaction | None:
        if self.hide_next_lookup == tx_type:
            self.hide_next_lookup = None
            return None
        return self._find(order_id, tx_type)

    def list_by_wallet(self, wallet_id: uuid.UUID, offset: int, limit: int) -> tuple[list[Transaction], int]:
        mine = [t for t in reversed(self.transactions) if t.wallet_id == wallet_id]  # más reciente primero
        return mine[offset : offset + limit], len(mine)

    def _find(self, order_id: uuid.UUID, tx_type: str) -> Transaction | None:
        return next((t for t in self.transactions if t.order_id == order_id and t.type == tx_type), None)


# ------------------------------------------------------------
# 4) Fixtures
# ------------------------------------------------------------


@pytest.fixture
def bank(monkeypatch) -> FakeBank:
    """
    El banco falso. Los servicios crean sus repositorios con WalletRepository(db) y
    TransactionRepository(db): se reemplazan para que TODOS devuelvan este mismo banco.
    """
    bank = FakeBank()
    for module in ("app.services.wallet_service", "app.services.payment_service"):
        monkeypatch.setattr(f"{module}.WalletRepository", lambda db: bank)
        monkeypatch.setattr(f"{module}.TransactionRepository", lambda db: bank)
    return bank


@pytest.fixture
def user_id() -> uuid.UUID:
    return uuid.uuid4()


@pytest.fixture
def order_id() -> uuid.UUID:
    return uuid.uuid4()

