"""
Eventos que publica user-service (el "contrato" que leen los demás microservicios).

Formato común de TODOS los eventos del sistema:
{
  "event_id":    "uuid único (para no procesar dos veces el mismo evento)",
  "event_type":  "user.registered",
  "occurred_at": "2026-11-27T15:00:00Z",
  "source":      "user-service",
  "data":        { ...datos propios del evento... }
}
"""

import uuid
from datetime import datetime, timezone
from typing import Any

USER_REGISTERED = "user.registered"


def build_event(event_type: str, data: dict[str, Any]) -> dict[str, Any]:
    return {
        "event_id": str(uuid.uuid4()),
        "event_type": event_type,
        "occurred_at": datetime.now(timezone.utc).isoformat(),
        "source": "user-service",
        "data": data,
    }


def user_registered(user_id: uuid.UUID, email: str, full_name: str) -> dict[str, Any]:
    """notification-service lo usará para mandar el correo de bienvenida."""
    return build_event(
        USER_REGISTERED,
        {"user_id": str(user_id), "email": email, "full_name": full_name},
    )
