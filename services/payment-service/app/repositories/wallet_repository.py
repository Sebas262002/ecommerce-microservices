import uuid
from decimal import Decimal

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models.wallet import Wallet


class WalletRepository:
    """Acceso a datos de 'wallets' (equivale a un JpaRepository). No hace commit."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def get_by_user(self, user_id: uuid.UUID) -> Wallet | None:
        return self.db.scalar(select(Wallet).where(Wallet.user_id == user_id))

    def create(self, wallet: Wallet) -> Wallet:
        self.db.add(wallet)
        self.db.flush()
        self.db.refresh(wallet)
        return wallet

    def add_balance(self, wallet_id: uuid.UUID, amount: Decimal) -> Decimal:
        """
        saldo = saldo + monto, calculado DENTRO de SQL Server, y devuelve el saldo NUEVO.

        RETURNING (en SQL Server: "OUTPUT inserted.balance") devuelve el valor ya sumado
        en la MISMA instrucción: si llegan dos recargas a la vez, cada una recibe su
        saldo correcto y no se pierde ninguna.
        """
        stmt = (
            update(Wallet)
            .where(Wallet.id == wallet_id)
            .values(balance=Wallet.balance + amount)
            .returning(Wallet.balance)
            .execution_options(synchronize_session=False)
        )
        return self.db.execute(stmt).scalar_one()

    def subtract_if_enough(self, wallet_id: uuid.UUID, amount: Decimal) -> Decimal | None:
        """
        saldo = saldo - monto, SOLO si alcanza. Devuelve el saldo nuevo, o None si no alcanzó.

            UPDATE wallets SET balance = balance - :monto
            OUTPUT inserted.balance
            WHERE id = :id AND balance >= :monto      <- solo si alcanza

        Si dos cobros llegan a la vez y solo alcanza para uno, SQL Server los ejecuta
        en fila: el primero pasa y el segundo ya no cumple el WHERE (0 filas -> None).
        El saldo NUNCA queda negativo.
        """
        stmt = (
            update(Wallet)
            .where(Wallet.id == wallet_id, Wallet.balance >= amount)
            .values(balance=Wallet.balance - amount)
            .returning(Wallet.balance)
            .execution_options(synchronize_session=False)
        )
        return self.db.execute(stmt).scalar_one_or_none()

    def get_by_id(self, wallet_id: uuid.UUID) -> Wallet | None:
        return self.db.get(Wallet, wallet_id)
