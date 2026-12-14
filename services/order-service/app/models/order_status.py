from sqlalchemy import Integer, String, Unicode
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class OrderStatusCatalog(Base):
    """
    Tabla 'order_statuses': catálogo con los TEXTOS de cada estado de pedido
    (nombre visible, descripción, color e ícono). La crea scripts/001_order_statuses.sql.

    orders.status guarda solo el código ("ENVIADO"). El texto que ve el usuario
    sale de esta tabla, así que se puede cambiar sin tocar código.
    (En Spring sería una @Entity de solo lectura.)
    """

    __tablename__ = "order_statuses"

    code: Mapped[str] = mapped_column(String(20), primary_key=True)
    label: Mapped[str] = mapped_column(Unicode(50), nullable=False)
    description: Mapped[str] = mapped_column(Unicode(200), nullable=False)
    severity: Mapped[str] = mapped_column(String(20), nullable=False)  # color del chip en PrimeNG
    icon: Mapped[str] = mapped_column(String(50), nullable=False)  # PrimeIcons
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False)
    step_order: Mapped[int | None] = mapped_column(Integer, nullable=True)  # paso en la línea de progreso
