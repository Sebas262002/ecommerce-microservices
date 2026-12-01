import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import DateTime, Numeric, String, Uuid, func, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.order_item import OrderItem

# Estados del pedido (sección 4.2 del enunciado):
#   PENDIENTE -> CONFIRMADO -> ENVIADO -> ENTREGADO
#       |            |
#       v            v
#   RECHAZADO    CANCELADO (reembolso + devolución de stock)
PENDIENTE = "PENDIENTE"
CONFIRMADO = "CONFIRMADO"
RECHAZADO = "RECHAZADO"
CANCELADO = "CANCELADO"
ENVIADO = "ENVIADO"
ENTREGADO = "ENTREGADO"


class Order(Base):
    """Tabla 'orders': un pedido. El código legible es ORD-AAAA-NNNNNN (ej. ORD-2026-000001)."""

    __tablename__ = "orders"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, server_default=text("NEWSEQUENTIALID()")
    )
    code: Mapped[str] = mapped_column(String(20), unique=True, nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'PENDIENTE'"))
    total: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    # Copia de la dirección al momento de comprar (si después la cambia, el pedido no cambia).
    shipping_address: Mapped[str] = mapped_column(String(500), nullable=False)
    rejection_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.sysutcdatetime()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=func.sysutcdatetime(),
        onupdate=func.sysutcdatetime(),
    )

    items: Mapped[list[OrderItem]] = relationship(lazy="selectin", cascade="all, delete-orphan")

    def __repr__(self) -> str:
        return f"<Order {self.code} {self.status}>"
