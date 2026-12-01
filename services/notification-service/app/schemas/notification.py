import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class NotificationResponse(BaseModel):
    """Un correo enviado (o intentado). Lo ve el ADMIN para revisar los FALLIDOS."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    event_id: uuid.UUID
    event_type: str
    recipient_email: str
    subject: str
    status: str          # PENDIENTE, ENVIADA o FALLIDA
    attempts: int
    last_error: str | None
    created_at: datetime
    sent_at: datetime | None
