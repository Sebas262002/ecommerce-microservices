import uuid
from datetime import datetime

from sqlalchemy import DateTime, Integer, String, Text, Uuid, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

# Estados de un correo:
PENDIENTE = "PENDIENTE"  # se está intentando enviar
ENVIADA = "ENVIADA"      # llegó al servidor de correo
FALLIDA = "FALLIDA"      # falló 3 veces: queda para revisión


class Notification(Base):
    """Tabla 'notifications': un correo enviado (o intentado) por un evento."""

    __tablename__ = "notifications"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, server_default=text("NEWSEQUENTIALID()")
    )
    event_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)  # qué evento lo generó
    event_type: Mapped[str] = mapped_column(String(50), nullable=False)
    recipient_email: Mapped[str] = mapped_column(String(255), nullable=False)
    subject: Mapped[str] = mapped_column(String(200), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'PENDIENTE'"))
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.sysutcdatetime()
    )
    sent_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
