import uuid
from datetime import datetime

from sqlalchemy import DateTime, String, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class ProcessedEvent(Base):
    """
    Tabla 'processed_events': los eventos YA procesados (IDEMPOTENCIA por event_id).

    RabbitMQ garantiza entregar cada mensaje "al menos una vez": a veces lo entrega
    DOS veces. Si el event_id ya está aquí, se ignora y el cliente no recibe el
    mismo correo dos veces.
    """

    __tablename__ = "processed_events"

    event_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    event_type: Mapped[str] = mapped_column(String(50), nullable=False)
    processed_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.sysutcdatetime()
    )
