"""
Convierte cada EVENTO en uno o varios CORREOS y los envía.

Reglas del enunciado:
  1. IDEMPOTENTE por event_id: si el mismo evento llega dos veces, no se repite el correo.
  2. Hasta 3 intentos por correo; si los 3 fallan, queda FALLIDA (para revisión).
  3. Cada correo queda registrado en la tabla 'notifications' (a quién, asunto, estado).
"""

import logging
import math
import time
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.clients.user_client import UserClient, user_client
from app.core.config import settings
from app.messaging import events as ev
from app.models.notification import ENVIADA, FALLIDA, PENDIENTE, Notification
from app.repositories.notification_repository import NotificationRepository
from app.schemas.common import PageResponse
from app.schemas.notification import NotificationResponse
from app.services import email_service
from app.services.email_service import Email

logger = logging.getLogger("uvicorn.error")

RETRY_DELAYS_SECONDS = [1, 3]  # espera entre el intento 1->2 y 2->3


class NotificationService:
    def __init__(self, db: Session, users: UserClient = user_client) -> None:
        self.db = db
        self.repo = NotificationRepository(db)
        self.users = users

    # ---------- Procesar un evento ----------

    def process(self, event: dict[str, Any]) -> None:
        event_id = uuid.UUID(event["event_id"])
        event_type = event["event_type"]

        if self.repo.is_processed(event_id):
            logger.info("Evento %s (%s) ya procesado: no se repite el correo", event_id, event_type)
            return

        for email in self._build_emails(event_type, event["data"]):
            if self.repo.already_sent(event_id, email.to):
                continue  # se envió en un intento anterior (el servicio se cayó a la mitad)
            self._send_with_retries(event_id, event_type, email)

        try:
            self.repo.mark_processed(event_id, event_type)
            self.db.commit()
        except IntegrityError:
            self.db.rollback()  # otra instancia lo marcó al mismo tiempo: no pasa nada

    # ---------- Qué correo, para quién ----------

    def _build_emails(self, event_type: str, data: dict[str, Any]) -> list[Email]:
        if event_type == ev.USER_REGISTERED:
            name = data.get("full_name") or "cliente"
            return [
                email_service.render(
                    "welcome", data["email"], f"¡Bienvenido a MercaTech, {name}!",
                    f"Hola {name}, te damos la bienvenida a MercaTech.", name=name,
                )
            ]

        if event_type == ev.PRODUCT_LOW_STOCK:
            # A TODOS los ADMIN activos.
            subject = f"⚠️ Stock bajo: {data['name']}"
            text = f"Quedan {data['stock_available']} unidades de {data['name']} (SKU {data['sku']})."
            return [
                email_service.render(
                    "low_stock", admin["email"], subject, text,
                    name=admin["full_name"], product_name=data["name"], sku=data["sku"],
                    stock_available=data["stock_available"], threshold=data["threshold"],
                )
                for admin in self.users.list_admins()
            ]

        if event_type.startswith("order."):
            return self._order_email(event_type, data)

        logger.info("Evento sin correo asociado: %s", event_type)
        return []

    def _order_email(self, event_type: str, data: dict[str, Any]) -> list[Email]:
        # Los eventos de pedidos traen el user_id: el email y el nombre se piden a user-service.
        customer = self.users.get_user(uuid.UUID(data["user_id"]))
        if customer is None:
            logger.warning("El cliente %s ya no existe: no se envía correo", data["user_id"])
            return []

        name, code, to = customer["full_name"], data["code"], customer["email"]
        ctx = {"name": name, "code": code, "total": data["total"], "items": data["items"], "reason": data.get("reason")}

        templates = {
            ev.ORDER_CONFIRMED: ("order_confirmed", f"Tu pedido {code} fue confirmado", f"Tu pedido {code} fue confirmado. Total: ${data['total']}."),
            ev.ORDER_REJECTED: ("order_rejected", f"No pudimos procesar tu pedido {code}", f"Tu pedido {code} fue rechazado: {data.get('reason')}."),
            ev.ORDER_CANCELLED: ("order_cancelled", f"Cancelamos tu pedido {code}", f"Cancelamos tu pedido {code} y te devolvimos ${data['total']}."),
            ev.ORDER_SHIPPED: ("order_shipped", f"Tu pedido {code} va en camino 🚚", f"Tu pedido {code} fue enviado."),
            ev.ORDER_DELIVERED: ("order_delivered", f"Tu pedido {code} fue entregado", f"Tu pedido {code} fue entregado."),
        }
        if event_type not in templates:
            return []
        template, subject, text = templates[event_type]
        return [email_service.render(template, to, subject, text, **ctx)]

    # ---------- Enviar con reintentos ----------

    def _send_with_retries(self, event_id: uuid.UUID, event_type: str, email: Email) -> None:
        notification = self.repo.add(
            Notification(
                event_id=event_id,
                event_type=event_type,
                recipient_email=email.to,
                subject=email.subject[:200],
                status=PENDIENTE,
                attempts=0,
            )
        )
        self.db.commit()

        for attempt in range(1, settings.email_max_retries + 1):
            notification.attempts = attempt
            try:
                email_service.send(email)
                notification.status = ENVIADA
                notification.sent_at = datetime.now(timezone.utc).replace(tzinfo=None)
                notification.last_error = None
                self.db.commit()
                logger.info("Correo '%s' enviado a %s", email.subject, email.to)
                return
            except Exception as e:
                notification.last_error = f"Intento {attempt}: {e}"
                self.db.commit()
                logger.warning("Fallo el envío a %s (intento %s): %s", email.to, attempt, e)
                if attempt < settings.email_max_retries:
                    time.sleep(RETRY_DELAYS_SECONDS[min(attempt - 1, len(RETRY_DELAYS_SECONDS) - 1)])

        notification.status = FALLIDA
        self.db.commit()
        logger.error("Correo a %s FALLIDO tras %s intentos", email.to, settings.email_max_retries)

    # ---------- Panel ADMIN ----------

    def list_notifications(
        self, page: int, size: int, status: str | None
    ) -> PageResponse[NotificationResponse]:
        items, total = self.repo.search((page - 1) * size, size, status)
        return PageResponse[NotificationResponse](
            items=[NotificationResponse.model_validate(n) for n in items],
            total=total,
            page=page,
            size=size,
            pages=math.ceil(total / size) if total else 0,
        )
