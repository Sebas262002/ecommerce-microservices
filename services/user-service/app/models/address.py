import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, String, Uuid, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Address(Base):
    """Dirección de envío de un usuario (tabla 'addresses'). Equivale a una @Entity."""

    __tablename__ = "addresses"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        primary_key=True,
        server_default=text("NEWSEQUENTIALID()"),
    )
    # ondelete="CASCADE": si se borra el usuario, se borran sus direcciones (igual que en la BD).
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )

    label: Mapped[str] = mapped_column(String(50), nullable=False)        # "Casa", "Oficina"...
    street: Mapped[str] = mapped_column(String(200), nullable=False)
    city: Mapped[str] = mapped_column(String(100), nullable=False)
    state: Mapped[str | None] = mapped_column(String(100), nullable=True)
    postal_code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    country: Mapped[str] = mapped_column(String(100), nullable=False)

    # Solo UNA dirección principal por usuario: lo garantiza el índice UX_addresses_one_default.
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("0"))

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
        return f"<Address {self.label} ({'principal' if self.is_default else 'secundaria'})>"
