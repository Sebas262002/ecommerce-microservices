import uuid
from datetime import datetime

from sqlalchemy import DateTime, Uuid, func, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.cart_item import CartItem


class Cart(Base):
    """
    Tabla 'carts': el carrito de cada cliente (uno por usuario: UQ_carts_user).
    NO guarda precios: solo QUÉ productos y CUÁNTOS. Los precios se piden a product-service
    cada vez que se ve el carrito, así siempre están actualizados.
    """

    __tablename__ = "carts"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, server_default=text("NEWSEQUENTIALID()")
    )
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, unique=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.sysutcdatetime()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=func.sysutcdatetime(),
        onupdate=func.sysutcdatetime(),
    )

    # @OneToMany: los productos del carrito. "selectin" los trae en una sola consulta extra.
    # cascade "delete-orphan": si quitas un item de esta lista, se borra de la BD.
    items: Mapped[list[CartItem]] = relationship(
        lazy="selectin",
        cascade="all, delete-orphan",
        order_by=CartItem.created_at,
    )
