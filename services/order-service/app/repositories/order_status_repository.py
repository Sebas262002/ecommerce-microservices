from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.order_status import OrderStatusCatalog


class OrderStatusRepository:
    """Acceso de solo lectura al catálogo 'order_statuses'."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def list_all(self) -> list[OrderStatusCatalog]:
        return list(self.db.scalars(select(OrderStatusCatalog).order_by(OrderStatusCatalog.sort_order)))
