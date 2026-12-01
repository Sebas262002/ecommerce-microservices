import uuid
from datetime import datetime, timezone

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.models.order import PENDIENTE, Order


class OrderRepository:
    """Acceso a datos de 'orders' y 'order_items'. No hace commit."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def next_code(self) -> str:
        """
        Código legible ORD-AAAA-NNNNNN usando la SEQUENCE de SQL Server (order_code_seq).
        La SEQUENCE nunca entrega el mismo número dos veces, aunque lleguen dos compras
        al mismo tiempo (a diferencia de "contar los pedidos y sumar 1").
        """
        number = self.db.execute(text("SELECT NEXT VALUE FOR dbo.order_code_seq")).scalar_one()
        year = datetime.now(timezone.utc).year
        return f"ORD-{year}-{number:06d}"

    def add(self, order: Order) -> Order:
        self.db.add(order)
        self.db.flush()
        self.db.refresh(order)
        return order

    def get(self, order_id: uuid.UUID) -> Order | None:
        return self.db.get(Order, order_id)

    def get_for_update(self, order_id: uuid.UUID) -> Order | None:
        """
        Lee el pedido y lo BLOQUEA hasta el commit (WITH (UPDLOCK, ROWLOCK)).
        Así, si el cliente cancela y el ADMIN lo despacha al mismo tiempo,
        una operación espera a la otra y solo una gana.
        """
        stmt = (
            select(Order)
            .with_hint(Order, "WITH (UPDLOCK, ROWLOCK)", "mssql")
            .where(Order.id == order_id)
            .execution_options(populate_existing=True)  # leer SIEMPRE el estado real de la BD
        )
        return self.db.scalar(stmt)

    def has_pending(self, user_id: uuid.UUID) -> bool:
        """¿El usuario tiene una compra EN PROCESO (pedido PENDIENTE)?"""
        stmt = select(Order.id).where(Order.user_id == user_id, Order.status == PENDIENTE).limit(1)
        return self.db.scalar(stmt) is not None

    def search(
        self,
        offset: int,
        limit: int,
        *,
        user_id: uuid.UUID | None = None,
        status: str | None = None,
        code: str | None = None,
    ) -> tuple[list[Order], int]:
        """(pedidos de la página, total). Del más reciente al más antiguo."""
        filters = []
        if user_id is not None:
            filters.append(Order.user_id == user_id)
        if status is not None:
            filters.append(Order.status == status)
        if code:
            filters.append(Order.code.contains(code.strip().upper(), autoescape=True))

        total = self.db.scalar(select(func.count()).select_from(Order).where(*filters)) or 0
        stmt = (
            select(Order)
            .where(*filters)
            .order_by(Order.created_at.desc(), Order.id.desc())
            .offset(offset)
            .limit(limit)
        )
        return list(self.db.scalars(stmt)), total
