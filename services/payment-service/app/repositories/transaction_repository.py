import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.transaction import Transaction


class TransactionRepository:
    """Acceso a datos de 'transactions'. Los movimientos solo se AGREGAN: nunca se editan ni borran."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def add(self, tx: Transaction) -> Transaction:
        self.db.add(tx)
        self.db.flush()
        self.db.refresh(tx)
        return tx

    def get_by_order(self, order_id: uuid.UUID, tx_type: str) -> Transaction | None:
        """El COBRO o el REEMBOLSO de un pedido (solo puede haber uno de cada uno)."""
        stmt = select(Transaction).where(Transaction.order_id == order_id, Transaction.type == tx_type)
        return self.db.scalar(stmt)

    def list_by_wallet(
        self, wallet_id: uuid.UUID, offset: int, limit: int
    ) -> tuple[list[Transaction], int]:
        """(movimientos de la página, total). Del más reciente al más antiguo."""
        total = self.db.scalar(
            select(func.count()).select_from(Transaction).where(Transaction.wallet_id == wallet_id)
        ) or 0
        stmt = (
            select(Transaction)
            .where(Transaction.wallet_id == wallet_id)
            .order_by(Transaction.created_at.desc(), Transaction.id.desc())
            .offset(offset)
            .limit(limit)
        )
        return list(self.db.scalars(stmt)), total
