import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import DateTime, ForeignKey, Numeric, String, Uuid, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

# Tipos de movimiento:
RECARGA = "RECARGA"      # el cliente agrega saldo
COBRO = "COBRO"          # se paga un pedido
REEMBOLSO = "REEMBOLSO"  # se devuelve el dinero de un pedido


class Transaction(Base):
    """
    Tabla 'transactions': CADA movimiento de una billetera (el "estado de cuenta").
    Nunca se edita ni se borra: el historial es la prueba de qué pasó con el dinero.
    La BD garantiza: amount > 0 y que un pedido no tenga dos COBROS ni dos REEMBOLSOS
    (índice único filtrado UX_transactions_order_type).
    """

    __tablename__ = "transactions"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, server_default=text("NEWSEQUENTIALID()")
    )
    wallet_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("wallets.id"), nullable=False)
    type: Mapped[str] = mapped_column(String(20), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    balance_after: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)  # saldo después
    order_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)  # solo COBRO/REEMBOLSO
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.sysutcdatetime()
    )

    def __repr__(self) -> str:
        return f"<Transaction {self.type} {self.amount}>"
