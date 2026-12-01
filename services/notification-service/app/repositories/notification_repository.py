import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.notification import ENVIADA, Notification
from app.models.processed_event import ProcessedEvent


class NotificationRepository:
    """Acceso a 'notifications' y 'processed_events'. No hace commit."""

    def __init__(self, db: Session) -> None:
        self.db = db

    # ---------- Idempotencia ----------

    def is_processed(self, event_id: uuid.UUID) -> bool:
        return self.db.get(ProcessedEvent, event_id) is not None

    def mark_processed(self, event_id: uuid.UUID, event_type: str) -> None:
        self.db.add(ProcessedEvent(event_id=event_id, event_type=event_type))

    def already_sent(self, event_id: uuid.UUID, recipient: str) -> bool:
        """¿Ya se le envió a esta persona el correo de este evento?"""
        stmt = select(Notification.id).where(
            Notification.event_id == event_id,
            Notification.recipient_email == recipient,
            Notification.status == ENVIADA,
        )
        return self.db.scalar(stmt) is not None

    # ---------- Notificaciones ----------

    def add(self, notification: Notification) -> Notification:
        self.db.add(notification)
        self.db.flush()
        self.db.refresh(notification)
        return notification

    def search(self, offset: int, limit: int, status: str | None) -> tuple[list[Notification], int]:
        filters = [Notification.status == status] if status else []
        total = self.db.scalar(select(func.count()).select_from(Notification).where(*filters)) or 0
        stmt = (
            select(Notification)
            .where(*filters)
            .order_by(Notification.created_at.desc())
            .offset(offset)
            .limit(limit)
        )
        return list(self.db.scalars(stmt)), total
