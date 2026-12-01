"""
Acceso a datos del stock y de las reservas.

TODAS las operaciones que mueven stock son un UPDATE con condición, ejecutado
DENTRO de SQL Server. Ejemplo para reservar:

    UPDATE products
       SET stock_reserved = stock_reserved + 3
     WHERE id = :id AND is_active = 1
       AND stock_total - stock_reserved >= 3      <- solo si alcanza

Si dos pedidos piden la ÚLTIMA unidad al mismo tiempo, SQL Server bloquea la fila
y ejecuta los UPDATE uno detrás del otro: el primero la reserva (1 fila afectada) y
el segundo ya no cumple el WHERE (0 filas afectadas) -> sin stock. Nunca se venden
unidades que no existen.
"""

import uuid
from datetime import datetime

from sqlalchemy import select, true, update
from sqlalchemy.orm import Session

from app.models.product import Product
from app.models.stock_reservation import CONFIRMADA, LIBERADA, RESERVADA, StockReservation


class ReservationRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    # ---------- Productos ----------

    def get_products(self, product_ids: list[uuid.UUID]) -> list[Product]:
        return list(self.db.scalars(select(Product).where(Product.id.in_(product_ids))))

    def try_reserve(self, product_id: uuid.UUID, quantity: int) -> bool:
        """Aparta unidades SOLO si hay disponibles. True si lo logró."""
        result = self.db.execute(
            update(Product)
            .where(
                Product.id == product_id,
                Product.is_active == true(),
                Product.stock_total - Product.stock_reserved >= quantity,
            )
            .values(stock_reserved=Product.stock_reserved + quantity)
            .execution_options(synchronize_session=False)
        )
        return result.rowcount == 1

    def move_reserved_to_sold(self, product_id: uuid.UUID, quantity: int) -> None:
        """Confirmar: las unidades apartadas salen de la bodega."""
        self.db.execute(
            update(Product)
            .where(Product.id == product_id)
            .values(
                stock_total=Product.stock_total - quantity,
                stock_reserved=Product.stock_reserved - quantity,
            )
            .execution_options(synchronize_session=False)
        )

    def unreserve(self, product_id: uuid.UUID, quantity: int) -> None:
        """Liberar una reserva NO pagada: deja de estar apartada."""
        self.db.execute(
            update(Product)
            .where(Product.id == product_id)
            .values(stock_reserved=Product.stock_reserved - quantity)
            .execution_options(synchronize_session=False)
        )

    def return_to_stock(self, product_id: uuid.UUID, quantity: int) -> None:
        """Liberar una reserva YA pagada (pedido cancelado): las unidades vuelven a la bodega."""
        self.db.execute(
            update(Product)
            .where(Product.id == product_id)
            .values(stock_total=Product.stock_total + quantity)
            .execution_options(synchronize_session=False)
        )

    # ---------- Reservas ----------

    def list_by_order(self, order_id: uuid.UUID) -> list[StockReservation]:
        stmt = (
            select(StockReservation)
            .where(StockReservation.order_id == order_id)
            .order_by(StockReservation.product_id)
        )
        return list(self.db.scalars(stmt))

    def add(self, reservation: StockReservation) -> None:
        self.db.add(reservation)

    def change_status(self, reservation_id: uuid.UUID, from_status: str, to_status: str) -> bool:
        """
        Cambia el estado SOLO si sigue en 'from_status'. True si lo cambió.
        Así, si la tarea de vencimiento y un "confirmar" llegan a la vez,
        solo uno de los dos gana (el otro ve 0 filas afectadas).
        """
        result = self.db.execute(
            update(StockReservation)
            .where(StockReservation.id == reservation_id, StockReservation.status == from_status)
            .values(status=to_status)
            .execution_options(synchronize_session=False)
        )
        return result.rowcount == 1

    def find_expired_order_ids(self, now: datetime, limit: int = 100) -> list[uuid.UUID]:
        """Pedidos con reservas RESERVADA cuyo plazo ya venció (usa el índice status+expires_at)."""
        stmt = (
            select(StockReservation.order_id)
            .where(StockReservation.status == RESERVADA, StockReservation.expires_at < now)
            .distinct()
            .limit(limit)
        )
        return list(self.db.scalars(stmt))


__all__ = ["ReservationRepository", "RESERVADA", "CONFIRMADA", "LIBERADA"]
