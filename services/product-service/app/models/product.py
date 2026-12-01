import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, Numeric, String, Text, Uuid, func, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.category import Category


class Product(Base):
    """
    Tabla 'products'.

    Stock:
      stock_total     -> unidades físicas en bodega.
      stock_reserved  -> unidades apartadas por pedidos que aún no se pagan.
      disponible      =  stock_total - stock_reserved   (lo que se puede vender)
    La BD garantiza: stock_reserved <= stock_total y nada negativo (CK_products_stock).
    """

    __tablename__ = "products"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, server_default=text("NEWSEQUENTIALID()")
    )
    sku: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)  # código interno
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Numeric(12, 2) = DECIMAL(12,2). En Python es Decimal, NUNCA float (los float pierden centavos).
    price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    category_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("categories.id"), nullable=False
    )
    stock_total: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    stock_reserved: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("1"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.sysutcdatetime()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=func.sysutcdatetime(),
        onupdate=func.sysutcdatetime(),
    )

    # Relación con la categoría (como @ManyToOne). lazy="joined": se trae en la MISMA consulta
    # con un JOIN, así mostrar el nombre de la categoría no hace una consulta extra por producto.
    category: Mapped[Category] = relationship(lazy="joined")

    @property
    def stock_available(self) -> int:
        return self.stock_total - self.stock_reserved

    def __repr__(self) -> str:
        return f"<Product {self.sku} {self.name}>"
