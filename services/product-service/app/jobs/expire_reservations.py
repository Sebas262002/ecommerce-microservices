"""
Tarea automática: libera las reservas que pasaron sus 10 minutos sin confirmarse.

Equivale a un @Scheduled(fixedDelay = 60000) de Spring: corre en segundo plano cada minuto
mientras el servicio esté prendido.
"""

import asyncio
import logging

from app.db.session import SessionLocal
from app.services.stock_service import StockService

logger = logging.getLogger("uvicorn.error")

INTERVAL_SECONDS = 60


def release_expired_once() -> int:
    """Una pasada: abre su propia sesión de BD (no hay petición HTTP aquí)."""
    with SessionLocal() as db:
        return StockService(db).release_expired()


async def run_forever() -> None:
    while True:
        try:
            # La consulta a la BD es "bloqueante": la mandamos a otro hilo para no frenar la API.
            released = await asyncio.to_thread(release_expired_once)
            if released:
                logger.info("Reservas vencidas liberadas: %s", released)
        except Exception:
            # Si falla una pasada (ej. la BD se reinicia), lo registramos y seguimos en la próxima.
            logger.exception("Error liberando reservas vencidas")
        await asyncio.sleep(INTERVAL_SECONDS)
