from typing import Any

from app.db.session import SessionLocal
from app.services.notification_service import NotificationService


def handle_event(event: dict[str, Any]) -> None:
    with SessionLocal() as db:
        NotificationService(db).process(event)
