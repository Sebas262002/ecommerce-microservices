import math
import uuid
from decimal import Decimal

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.transaction import RECARGA, Transaction
from app.models.wallet import Wallet
from app.repositories.transaction_repository import TransactionRepository
from app.repositories.wallet_repository import WalletRepository
from app.schemas.common import PageResponse
from app.schemas.wallet import TransactionResponse


class WalletService:
    """Lógica de negocio de las billeteras."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.wallets = WalletRepository(db)
        self.transactions = TransactionRepository(db)

    def ensure_wallet(self, user_id: uuid.UUID) -> tuple[Wallet, bool]:
        """
        Devuelve la billetera del usuario y la CREA (saldo 0) si no existe.
        Devuelve (billetera, creada_ahora).

        Es IDEMPOTENTE: si se llama dos veces (por ejemplo, porque RabbitMQ entregó el
        mismo evento dos veces), la segunda vez no crea nada, solo devuelve la que ya existe.
        También cubre a los usuarios que se registraron ANTES de que existiera payment-service.
        """
        existing = self.wallets.get_by_user(user_id)
        if existing is not None:
            return existing, False

        try:
            wallet = self.wallets.create(Wallet(user_id=user_id))
            self.db.commit()
            return wallet, True
        except IntegrityError:
            # Dos procesos la crearon AL MISMO TIEMPO: el UNIQUE(user_id) frenó al segundo.
            self.db.rollback()
            return self.wallets.get_by_user(user_id), False

    # ---------- RF-17: saldo y movimientos ----------

    def get_my_wallet(self, user_id: uuid.UUID) -> Wallet:
        wallet, _ = self.ensure_wallet(user_id)
        return wallet

    def list_my_transactions(
        self, user_id: uuid.UUID, page: int, size: int
    ) -> PageResponse[TransactionResponse]:
        wallet = self.get_my_wallet(user_id)
        items, total = self.transactions.list_by_wallet(wallet.id, (page - 1) * size, size)
        return PageResponse[TransactionResponse](
            items=[TransactionResponse.model_validate(t) for t in items],
            total=total,
            page=page,
            size=size,
            pages=math.ceil(total / size) if total else 0,
        )

    # ---------- RF-18: recargar (simulado) ----------

    def top_up(self, user_id: uuid.UUID, amount: Decimal) -> Wallet:
        """
        Suma saldo y registra el movimiento RECARGA, en UNA sola transacción:
        o quedan las dos cosas (saldo + movimiento) o ninguna.
        """
        wallet = self.get_my_wallet(user_id)

        new_balance = self.wallets.add_balance(wallet.id, amount)
        self.transactions.add(
            Transaction(wallet_id=wallet.id, type=RECARGA, amount=amount, balance_after=new_balance)
        )
        self.db.commit()

        self.db.refresh(wallet)  # trae el saldo y la fecha actualizados
        return wallet
