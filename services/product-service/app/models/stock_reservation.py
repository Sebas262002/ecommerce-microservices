import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Uuid, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

# Estados de una reserva:
#   RESERVADA  -> unidades apartadas (aún no se paga). Vence a los 10 minutos.
#   CONFIRMADA -> se pagó: las unidades salieron de la bodega.
#   LIBERADA   -> se devolvieron (pago fallido, vencida o pedido cancelado).
RESERVADA = "RESERVADA"
CONFIRMADA = "CONFIRMADA"
LIBERADA = "LIBERADA"


class StockReservation(Base):
    """Tabla 'stock_reservations': una fila por (pedido, producto)."""

    __tablename__ = "stock_reservations"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, server_default=text("NEWSEQUENTIALID()")
    )
    # order_id viene de order-service: NO es FK (cada microservicio tiene su propia BD).
    order_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    product_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("products.id"), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'RESERVADA'"))
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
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
        return f"<StockReservation order={self.order_id} x{self.quantity} {self.status}>"
