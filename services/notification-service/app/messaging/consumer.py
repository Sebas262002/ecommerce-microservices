"""
Consumidor de RabbitMQ de notification-service (equivale al contenedor de @RabbitListener).

    exchange "ecommerce.events" (topic)
        │  routing keys: user.registered, order.*, product.low_stock
        ▼
    cola "notification-service.events"  (durable)
        │  mensaje dañado -> cola de errores
        ▼
    cola "notification-service.events.dlq"

Reglas:
  - ACK MANUAL: el mensaje se borra de la cola solo cuando terminó de procesarse.
  - Si user-service está caído (no sabemos a quién escribir): se ESPERA 5 s y el mensaje
    vuelve a la cola para reintentarse. Un servicio caído es algo temporal: el correo
    no se pierde.
  - Mensaje dañado (no es JSON, faltan datos...): va a la cola de errores (DLQ).
  - Si RabbitMQ se cae, se reconecta solo cada 5 segundos.
"""

import json
import logging
import threading
import time

import pika

from app.core.config import settings
from app.core.exceptions import ServiceUnavailableError
from app.messaging.events import SUBSCRIPTIONS
from app.messaging.handlers import handle_event

logger = logging.getLogger("uvicorn.error")

RECONNECT_SECONDS = 5
RETRY_LATER_SECONDS = 5


class EventConsumer:
    def __init__(self) -> None:
        self._stopping = threading.Event()
        self._connection_closed = threading.Event()
        self._connection: pika.Connection | None = None
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="rabbitmq-consumer", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stopping.set()
        self._connection_closed.set()
        if self._connection is not None and self._connection.is_open:
            try:
                self._connection.close()
            except Exception:
                pass
        if self._thread is not None:
            self._thread.join(timeout=10)

    def _run(self) -> None:
        while not self._stopping.is_set():
            try:
                self._connect_and_consume()
                self._connection_closed.wait()
            except Exception as exc:
                logger.warning("RabbitMQ no disponible (%s). Reintento en %ss", exc, RECONNECT_SECONDS)
            if not self._stopping.is_set():
                self._stopping.wait(RECONNECT_SECONDS)

    def _connect_and_consume(self) -> None:
        self._connection_closed.clear()
        params = pika.URLParameters(settings.rabbitmq_url)
        params.heartbeat = 30
        self._connection = pika.Connection(
            params,
            on_close_callback=lambda _conn, reason: self._on_connection_closed(reason),
            timeout=10,
        )
        channel = self._connection.channel()

        queue = settings.rabbitmq_queue
        dlq = f"{queue}.dlq"
        channel.exchange_declare(exchange=settings.rabbitmq_exchange, exchange_type="topic", durable=True)
        channel.queue_declare(queue=dlq, durable=True)
        channel.queue_declare(
            queue=queue,
            durable=True,
            arguments={"x-dead-letter-exchange": "", "x-dead-letter-routing-key": dlq},
        )
        for routing_key in SUBSCRIPTIONS:
            channel.queue_bind(queue=queue, exchange=settings.rabbitmq_exchange, routing_key=routing_key)

        # De a UN mensaje: enviar correos es lento y queremos respetar el orden.
        channel.basic_qos(prefetch_count=1)
        channel.basic_consume(queue=queue, on_message_callback=self._on_message, auto_ack=False)
        logger.info("Escuchando la cola '%s' (eventos: %s)", queue, ", ".join(SUBSCRIPTIONS))

    def _on_connection_closed(self, reason) -> None:
        if not self._stopping.is_set():
            logger.warning("Se cerró la conexión con RabbitMQ: %s", reason)
        self._connection_closed.set()

    def _on_message(self, channel, method, properties, body: bytes) -> None:
        try:
            event = json.loads(body)
            handle_event(event)
            channel.basic_ack(delivery_tag=method.delivery_tag)
        except ServiceUnavailableError as e:
            # Temporal (user-service caído): esperamos y lo devolvemos a la cola.
            logger.warning("%s. Se reintenta el evento en %ss", e.message, RETRY_LATER_SECONDS)
            time.sleep(RETRY_LATER_SECONDS)
            channel.basic_nack(delivery_tag=method.delivery_tag, requeue=True)
        except Exception:
            logger.exception("Mensaje con error: se manda a la cola de errores (DLQ)")
            channel.basic_nack(delivery_tag=method.delivery_tag, requeue=False)


consumer = EventConsumer()
