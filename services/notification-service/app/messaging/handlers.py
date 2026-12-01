"""
Qué hace notification-service con cada evento: armar y enviar el correo.
(Equivale a un método con @RabbitListener de Spring AMQP.)
"""

from typing import Any

from app.db.session import SessionLocal
from app.services.notification_service import NotificationService


def handle_event(event: dict[str, Any]) -> None:
    # Cada evento abre su propia sesión de BD (no hay petición HTTP aquí).
    with SessionLocal() as db:
        NotificationService(db).process(event)
