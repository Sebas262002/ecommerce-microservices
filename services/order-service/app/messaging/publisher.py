"""
Publica eventos en RabbitMQ (equivale a RabbitTemplate.convertAndSend de Spring).
Igual que en user-service: exchange "topic" ecommerce.events, routing key = tipo de evento.
"""

import json
import logging
from typing import Any

import pika

from app.core.config import settings

logger = logging.getLogger("uvicorn.error")


def publish_event(event: dict[str, Any]) -> bool:
    """
    Publica el evento. Devuelve True si se publicó.
    Si RabbitMQ está caído NO lanza error: el pedido ya quedó guardado y no debe fallar
    por un aviso (el correo). Queda registrado en el log.
    """
    try:
        params = pika.URLParameters(settings.rabbitmq_url)
        params.socket_timeout = 5

        with pika.Connection(params, timeout=5) as connection:
            channel = connection.channel()
            channel.exchange_declare(
                exchange=settings.rabbitmq_exchange, exchange_type="topic", durable=True
            )
            channel.basic_publish(
                exchange=settings.rabbitmq_exchange,
                routing_key=event["event_type"],
                body=json.dumps(event).encode("utf-8"),
                properties=pika.BasicProperties(
                    content_type="application/json",
                    delivery_mode=pika.DeliveryMode.Persistent,
                    message_id=event["event_id"],
                ),
            )

        logger.info("Evento publicado: %s (%s)", event["event_type"], event["event_id"])
        return True
    except Exception:
        logger.exception("No se pudo publicar el evento %s", event.get("event_type"))
        return False
