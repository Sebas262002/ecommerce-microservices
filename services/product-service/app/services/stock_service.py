"""
Reservas de stock (RF-11 a RF-14). Las usa order-service al crear un pedido:

    1. reserve()  -> aparta las unidades (vencen en 10 min si no se confirman)
    2. confirm()  -> el pago salió bien: las unidades salen de la bodega
       release()  -> el pago falló / pedido cancelado: las unidades vuelven
    3. release_expired() -> tarea automática: libera las reservas vencidas

Todas las operaciones son IDEMPOTENTES: si order-service repite la misma petición
(por ejemplo, porque se cortó la red y reintenta), el resultado es el mismo y el stock
NO se mueve dos veces.
"""

import logging
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.exceptions import (
    InsufficientStockError,
    ReservationConflictError,
    ReservationExpiredError,
    ReservationNotFoundError,
)
from app.messaging import events
from app.messaging.publisher import publish_event
from app.models.stock_reservation import CONFIRMADA, LIBERADA, RESERVADA, StockReservation
from app.repositories.reservation_repository import ReservationRepository
from app.schemas.stock import (
    PricesResponse,
    ProductPrice,
    ReservationItemResponse,
    ReservationRequest,
    ReservationResponse,
)

logger = logging.getLogger("uvicorn.error")


def _utc_now() -> datetime:
    """Hora UTC sin zona (igual que SYSUTCDATETIME() de SQL Server)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class StockService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.repo = ReservationRepository(db)

    # ---------- RF-11: precios actuales ----------

    def get_prices(self, product_ids: list[uuid.UUID]) -> PricesResponse:
        unique_ids = list(dict.fromkeys(product_ids))  # quita repetidos manteniendo el orden
        products = self.repo.get_products(unique_ids)
        found = {p.id for p in products}
        return PricesResponse(
            items=[ProductPrice.model_validate(p) for p in products],
            missing=[pid for pid in unique_ids if pid not in found],
        )

    # ---------- RF-12: reservar (todo o nada) ----------

    def reserve(self, data: ReservationRequest) -> tuple[ReservationResponse, bool]:
        """Devuelve (reserva, creada_ahora). creada_ahora=False si ya existía (reintento)."""
        existing = self.repo.list_by_order(data.order_id)
        if existing:
            return self._same_reservation_or_conflict(existing, data), False

        expires_at = _utc_now() + timedelta(minutes=settings.stock_reservation_ttl_minutes)

        # Se reservan en orden de product_id: si dos pedidos piden los mismos productos,
        # ambos bloquean las filas en el MISMO orden y no se quedan esperándose (deadlock).
        for item in sorted(data.items, key=lambda i: str(i.product_id)):
            if not self.repo.try_reserve(item.product_id, item.quantity):
                # TODO O NADA: deshacemos también lo que ya se había reservado de este pedido.
                self.db.rollback()
                raise InsufficientStockError(self._why_not_available(item.product_id, item.quantity))

            self.repo.add(
                StockReservation(
                    order_id=data.order_id,
                    product_id=item.product_id,
                    quantity=item.quantity,
                    status=RESERVADA,
                    expires_at=expires_at,
                )
            )

        try:
            self.db.commit()
        except IntegrityError:
            # El mismo pedido se reservó dos veces AL MISMO TIEMPO: el UNIQUE(order_id, product_id)
            # frenó al segundo. Devolvemos la reserva que ganó.
            self.db.rollback()
            existing = self.repo.list_by_order(data.order_id)
            return self._same_reservation_or_conflict(existing, data), False

        return self._response(data.order_id), True

    # ---------- RF-13: confirmar ----------

    def confirm(self, order_id: uuid.UUID) -> ReservationResponse:
        reservations = self._get_reservations(order_id)
        statuses = {r.status for r in reservations}

        if statuses == {CONFIRMADA}:
            return self._response(order_id)  # ya estaba confirmada (reintento): no se toca nada
        if LIBERADA in statuses:
            raise ReservationExpiredError()

        # Si venció pero la tarea automática todavía no pasó, la liberamos aquí mismo.
        if any(r.expires_at < _utc_now() for r in reservations):
            self._release_all(reservations)
            self.db.commit()
            raise ReservationExpiredError()

        for r in reservations:
            # Solo se confirma si SIGUE en RESERVADA (la tarea de vencimiento pudo ganar justo ahora).
            if not self.repo.change_status(r.id, RESERVADA, CONFIRMADA):
                self.db.rollback()
                raise ReservationExpiredError()
            self.repo.move_reserved_to_sold(r.product_id, r.quantity)

        self.db.commit()
        # Después del commit: solo avisamos de ventas que de verdad quedaron guardadas.
        self._notify_low_stock(reservations)
        return self._response(order_id)

    # ---------- RF-14: liberar ----------

    def release(self, order_id: uuid.UUID) -> ReservationResponse:
        """
        - Reserva NO pagada (RESERVADA)  -> deja de estar apartada.
        - Reserva YA pagada (CONFIRMADA) -> pedido cancelado: las unidades vuelven a la bodega.
        - Ya liberada                    -> no hace nada (idempotente).
        """
        reservations = self._get_reservations(order_id)
        self._release_all(reservations)
        self.db.commit()
        return self._response(order_id)

    # ---------- Tarea automática: reservas vencidas ----------

    def release_expired(self) -> int:
        """Libera las reservas que pasaron sus 10 minutos sin confirmarse. Devuelve cuántas."""
        released = 0
        for order_id in self.repo.find_expired_order_ids(_utc_now()):
            for r in self.repo.list_by_order(order_id):
                if r.status == RESERVADA and self.repo.change_status(r.id, RESERVADA, LIBERADA):
                    self.repo.unreserve(r.product_id, r.quantity)
                    released += 1
            self.db.commit()  # un commit por pedido: si uno falla, los demás ya quedaron
        return released

    # ---------- RF-15: aviso de poco stock ----------

    def _notify_low_stock(self, sold: list[StockReservation]) -> None:
        """
        Publica product.low_stock SOLO si esta venta hizo CRUZAR el umbral
        (de 5 o más disponibles a menos de 5). Así el ADMIN recibe un aviso,
        no uno por cada venta mientras el stock sigue bajo.
        """
        threshold = settings.low_stock_threshold
        self.db.expire_all()  # releemos el stock real después de la venta
        products = {p.id: p for p in self.repo.get_products([r.product_id for r in sold])}

        for r in sold:
            p = products.get(r.product_id)
            if p is None:
                continue
            available_now = p.stock_available
            # Antes de reservar este pedido había 'quantity' unidades más disponibles.
            available_before = available_now + r.quantity
            if available_now < threshold <= available_before:
                publish_event(
                    events.product_low_stock(p.id, p.sku, p.name, available_now, threshold)
                )

    # ---------- Ayudantes ----------

    def _get_reservations(self, order_id: uuid.UUID) -> list[StockReservation]:
        reservations = self.repo.list_by_order(order_id)
        if not reservations:
            raise ReservationNotFoundError()
        return reservations

    def _release_all(self, reservations: list[StockReservation]) -> None:
        for r in reservations:
            if r.status == RESERVADA and self.repo.change_status(r.id, RESERVADA, LIBERADA):
                self.repo.unreserve(r.product_id, r.quantity)
            elif r.status == CONFIRMADA and self.repo.change_status(r.id, CONFIRMADA, LIBERADA):
                self.repo.return_to_stock(r.product_id, r.quantity)

    def _same_reservation_or_conflict(
        self, existing: list[StockReservation], data: ReservationRequest
    ) -> ReservationResponse:
        asked = {(i.product_id, i.quantity) for i in data.items}
        stored = {(r.product_id, r.quantity) for r in existing}
        if asked != stored:
            raise ReservationConflictError()
        return self._response(data.order_id)

    def _why_not_available(self, product_id: uuid.UUID, quantity: int) -> str:
        products = self.repo.get_products([product_id])
        if not products:
            return f"El producto {product_id} no existe"
        p = products[0]
        if not p.is_active:
            return f"'{p.name}' no está a la venta"
        return f"No hay stock suficiente de '{p.name}': disponible {p.stock_available}, pedido {quantity}"

    def _response(self, order_id: uuid.UUID) -> ReservationResponse:
        # Los UPDATE se hicieron directo en SQL: olvidamos lo que había en memoria y releemos.
        self.db.expire_all()
        reservations = self.repo.list_by_order(order_id)
        statuses = {r.status for r in reservations}
        return ReservationResponse(
            order_id=order_id,
            status=statuses.pop() if len(statuses) == 1 else "MIXTA",
            expires_at=min(r.expires_at for r in reservations),
            items=[ReservationItemResponse.model_validate(r) for r in reservations],
        )
