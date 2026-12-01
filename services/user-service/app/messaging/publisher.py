"""
Publica eventos en RabbitMQ (equivale a un RabbitTemplate.convertAndSend de Spring).

- Exchange tipo "topic" llamado ecommerce.events (lo declara si no existe).
- La "routing key" es el tipo de evento (user.registered): cada servicio
  se suscribe solo a los eventos que le interesan.
- Mensajes "persistentes": si RabbitMQ se reinicia, no se pierden.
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

    Si RabbitMQ está caído NO lanza error: el registro del usuario ya se guardó
    y no debe fallar por esto. Se deja registrado en el log.
    (Mejora futura para producción: patrón "Outbox", que guarda el evento en la BD
    y lo reintenta hasta que RabbitMQ lo reciba.)
    """
    try:
        params = pika.URLParameters(settings.rabbitmq_url)
        params.socket_timeout = 5

        # pika.Connection (pika 1.5+): conexión thread-safe. Al salir del "with" se cierra
        # esperando a que el mensaje se haya enviado.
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
