import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import DateTime, Numeric, Uuid, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Wallet(Base):
    """
    Tabla 'wallets': la billetera (saldo) de cada cliente. Una por usuario.
    La BD garantiza: balance >= 0 (CK_wallets_balance) y user_id único (UQ_wallets_user).
    """

    __tablename__ = "wallets"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, server_default=text("NEWSEQUENTIALID()")
    )
    # user_id viene de user-service: NO es FK (cada microservicio tiene su propia BD).
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, unique=True, nullable=False)
    # Dinero: DECIMAL(12,2) -> Decimal en Python, nunca float.
    balance: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, server_default=text("0"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.sysutcdatetime()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=func.sysutcdatetime(),
        onupdate=func.sysutcdatetime(),
    )

    def __repr__(self) -> str:
        return f"<Wallet user={self.user_id} saldo={self.balance}>"
