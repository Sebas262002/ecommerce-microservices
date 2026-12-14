"""
SAGA ORQUESTADA para confirmar una compra (RF-23, sección 4 del enunciado).

order-service es el "director de orquesta": llama a cada servicio, ESPERA su respuesta
y decide el siguiente paso. Si algo falla, ejecuta las COMPENSACIONES (deshacer lo hecho):

  1. user-service     ¿cliente activo y con dirección?   -> si no: 403/409 (no se crea pedido)
  2. product-service  precios actuales                    -> se crea el pedido PENDIENTE
  3. product-service  RESERVAR stock                      -> sin stock: RECHAZADO (409)
  4. payment-service  COBRAR                              -> sin saldo: liberar stock, RECHAZADO (402)
                                                             caído: liberar stock, RECHAZADO (503)
  5. product-service  CONFIRMAR stock                     -> falla: reembolsar + liberar, RECHAZADO (503)
  6. CONFIRMADO, se vacía el carrito y se publica order.confirmed

REGLA DE ORO: si el pedido se rechaza, el stock y el saldo quedan EXACTAMENTE como antes.

Todas las llamadas usan el id del pedido como "llave de idempotencia": si algo se reintenta,
product-service y payment-service NO reservan ni cobran dos veces.
"""

import logging
import uuid
from collections.abc import Callable
from decimal import Decimal
from typing import Any

from fastapi import status
from sqlalchemy.orm import Session

from app.clients.base_client import DownstreamError
from app.clients.payment_client import PaymentClient, payment_client
from app.clients.product_client import ProductClient, product_client
from app.clients.user_client import UserClient, user_client
from app.core.exceptions import (
    AddressRequiredError,
    CartEmptyError,
    CheckoutInProgressError,
    CustomerInactiveError,
    OrderRejectedError,
    ProductNotAvailableError,
    ServiceUnavailableError,
)
from app.messaging import events
from app.messaging.publisher import publish_event
from app.models.order import CONFIRMADO, PENDIENTE, RECHAZADO, Order
from app.models.order_item import OrderItem
from app.repositories.cart_repository import CartRepository
from app.repositories.order_repository import OrderRepository

logger = logging.getLogger("uvicorn.error")


class CheckoutSaga:
    def __init__(
        self,
        db: Session,
        users: UserClient = user_client,
        products: ProductClient = product_client,
        payments: PaymentClient = payment_client,
    ) -> None:
        self.db = db
        self.carts = CartRepository(db)
        self.orders = OrderRepository(db)
        self.users = users
        self.products = products
        self.payments = payments

    def run(self, user_id: uuid.UUID) -> Order:
        order = self._create_pending_order(user_id)  # pasos 0, 1 y 2
        logger.info("Saga %s: pedido creado PENDIENTE (total %s)", order.code, order.total)

        # ---------- Paso 3: RESERVAR stock ----------
        try:
            self.products.reserve(order.id, [(i.product_id, i.quantity) for i in order.items])
        except DownstreamError as e:
            # Sin stock: product-service no reservó NADA (todo o nada). No hay qué compensar.
            self._reject(order, e.message)
            raise OrderRejectedError(status.HTTP_409_CONFLICT, "OUT_OF_STOCK", self._msg(order, e.message)) from e
        except ServiceUnavailableError:
            # No sabemos si alcanzó a reservar (timeout): liberamos por si acaso (es idempotente).
            self._compensate(order, "liberar stock", lambda: self.products.release(order.id))
            self._reject(order, "El catálogo no estaba disponible")
            raise OrderRejectedError(
                status.HTTP_503_SERVICE_UNAVAILABLE,
                "SERVICE_UNAVAILABLE",
                self._msg(order, "el catálogo no está disponible, intenta en unos minutos"),
            ) from None

        # ---------- Paso 4: COBRAR ----------
        try:
            self.payments.charge(order.id, user_id, order.total)
        except DownstreamError as e:
            # Saldo insuficiente (402) u otro rechazo: devolvemos el stock reservado.
            self._compensate(order, "liberar stock", lambda: self.products.release(order.id))
            self._reject(order, e.message)
            code = "INSUFFICIENT_FUNDS" if e.status_code == 402 else e.error_code
            raise OrderRejectedError(e.status_code, code, self._msg(order, e.message)) from e
        except ServiceUnavailableError:
            # payment-service caído: devolvemos el stock. Si fue un timeout, pudo haber cobrado:
            # intentamos reembolsar por si acaso (si no hubo cobro, responde 404 y no pasa nada).
            self._compensate(order, "liberar stock", lambda: self.products.release(order.id))
            self._compensate(order, "reembolsar", lambda: self.payments.refund(order.id), ignore_404=True)
            self._reject(order, "El sistema de pagos no estaba disponible")
            raise OrderRejectedError(
                status.HTTP_503_SERVICE_UNAVAILABLE,
                "SERVICE_UNAVAILABLE",
                self._msg(order, "el sistema de pagos no está disponible, intenta en unos minutos"),
            ) from None

        # ---------- Paso 5: CONFIRMAR el stock ----------
        try:
            self.products.confirm(order.id)
        except (DownstreamError, ServiceUnavailableError) as e:
            # Ya se cobró: hay que DEVOLVER el dinero y el stock.
            refunded = self._compensate(order, "reembolsar", lambda: self.payments.refund(order.id))
            self._compensate(order, "liberar stock", lambda: self.products.release(order.id))
            reason = "No se pudo confirmar el stock" + ("" if refunded else " (reembolso PENDIENTE)")
            self._reject(order, reason)
            logger.warning("Saga %s: falló la confirmación del stock: %s", order.code, e)
            raise OrderRejectedError(
                status.HTTP_503_SERVICE_UNAVAILABLE,
                "SERVICE_UNAVAILABLE",
                self._msg(order, "no se pudo completar la compra; se devolvió tu dinero"),
            ) from e

        # ---------- Paso 6: ¡CONFIRMADO! ----------
        order.status = CONFIRMADO
        cart = self.carts.get_by_user(user_id)
        if cart is not None:
            cart.items.clear()  # la compra se hizo: se vacía el carrito
        self.db.commit()
        self.db.refresh(order)
        logger.info("Saga %s: CONFIRMADO", order.code)
        publish_event(events.order_event(events.ORDER_CONFIRMED, order))
        return order

    # ---------- Pasos 0, 1 y 2: validar y crear el pedido PENDIENTE ----------

    def _create_pending_order(self, user_id: uuid.UUID) -> Order:
        # Bloqueamos el carrito: si llega OTRA compra del mismo usuario a la vez (doble clic),
        # espera aquí hasta que esta transacción termine.
        cart = self.carts.get_by_user_for_update(user_id)
        if cart is None or not cart.items:
            self.db.rollback()
            raise CartEmptyError()
        if self.orders.has_pending(user_id):
            self.db.rollback()
            raise CheckoutInProgressError()

        # Paso 1: el cliente
        customer = self.users.get_user(user_id)
        if customer is None or not customer["is_active"]:
            self.db.rollback()
            raise CustomerInactiveError()
        address = customer.get("default_address")
        if not address:
            self.db.rollback()
            raise AddressRequiredError()

        # Paso 2: precios ACTUALES (se copian al pedido)
        prices = {
            uuid.UUID(p["id"]): p
            for p in self.products.get_prices([i.product_id for i in cart.items])["items"]
        }
        items: list[OrderItem] = []
        for item in cart.items:
            p = prices.get(item.product_id)
            if p is None or not p["is_active"]:
                self.db.rollback()
                raise ProductNotAvailableError(
                    "Un producto de tu carrito ya no está a la venta: quítalo para continuar"
                )
            price = Decimal(p["price"])
            items.append(
                OrderItem(
                    product_id=item.product_id,
                    product_name=p["name"],
                    unit_price=price,
                    quantity=item.quantity,
                    subtotal=price * item.quantity,
                )
            )

        order = Order(
            code=self.orders.next_code(),
            user_id=user_id,
            status=PENDIENTE,
            total=sum((i.subtotal for i in items), Decimal("0.00")),
            shipping_address=_format_address(address),
            items=items,
        )
        self.orders.add(order)
        self.db.commit()  # el pedido queda guardado ANTES de llamar a los demás servicios
        return order

    # ---------- Ayudantes ----------

    def _reject(self, order: Order, reason: str) -> None:
        order.status = RECHAZADO
        order.rejection_reason = reason[:255]
        self.db.commit()
        self.db.refresh(order)
        logger.info("Saga %s: RECHAZADO (%s)", order.code, reason)
        publish_event(events.order_event(events.ORDER_REJECTED, order))

    def _compensate(
        self, order: Order, action: str, fn: Callable[[], Any], ignore_404: bool = False
    ) -> bool:
        """
        Ejecuta una compensación. Si falla, NO detiene la Saga: lo registra en el log.
        (Pregunta 4 del enunciado: qué pasa si la compensación también falla -> queda
        registrado para revisión manual; en producción se reintentaría con una cola.)
        """
        try:
            fn()
            logger.info("Saga %s: compensación '%s' OK", order.code, action)
            return True
        except DownstreamError as e:
            if ignore_404 and e.status_code == 404:
                return True  # no había nada que compensar
            logger.error("Saga %s: compensación '%s' FALLÓ: %s", order.code, action, e)
        except Exception as e:
            logger.error("Saga %s: compensación '%s' FALLÓ: %s", order.code, action, e)
        return False

    @staticmethod
    def _msg(order: Order, reason: str) -> str:
        return f"Pedido {order.code} rechazado: {reason}"


def _format_address(a: dict[str, Any]) -> str:
    """Copia de la dirección como texto: 'Oficina: Av. República E7-55, Quito, Ecuador'."""
    parts = [a.get("street"), a.get("city"), a.get("state"), a.get("postal_code"), a.get("country")]
    return f"{a.get('label')}: " + ", ".join(p for p in parts if p)
