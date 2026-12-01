"""
Manejadores de eventos: QUÉ hace payment-service con cada evento que recibe.
Equivale a los métodos con @RabbitListener de Spring AMQP.

Cada manejador abre su propia sesión de BD (no hay petición HTTP aquí).
Si un manejador lanza una excepción, el consumidor NO confirma el mensaje.
"""

import logging
import uuid
from collections.abc import Callable
from typing import Any

from app.db.session import SessionLocal
from app.messaging.events import USER_REGISTERED
from app.services.wallet_service import WalletService

logger = logging.getLogger("uvicorn.error")


def handle_user_registered(data: dict[str, Any]) -> None:
    """RF-16: alguien se registró -> le creamos su billetera con saldo 0."""
    user_id = uuid.UUID(data["user_id"])
    with SessionLocal() as db:
        wallet, created = WalletService(db).ensure_wallet(user_id)
    if created:
        logger.info("Billetera creada para el usuario %s (%s)", user_id, data.get("email"))
    else:
        logger.info("El usuario %s ya tenía billetera: no se crea otra", user_id)


# Tabla de "tipo de evento -> función que lo maneja".
HANDLERS: dict[str, Callable[[dict[str, Any]], None]] = {
    USER_REGISTERED: handle_user_registered,
}
