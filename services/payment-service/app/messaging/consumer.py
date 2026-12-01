"""
Consumidor de RabbitMQ: escucha la cola de payment-service en segundo plano.
Equivale al contenedor de @RabbitListener de Spring AMQP.

Cómo queda armado en RabbitMQ:

    exchange "ecommerce.events" (topic)
        │  routing key "user.registered"
        ▼
    cola "payment-service.events"  (durable: sobrevive a reinicios)
        │  si un mensaje falla -> se aparta a la cola de errores
        ▼
    cola "payment-service.events.dlq"  (dead letter queue, para revisarlo a mano)

Reglas:
  - ACK MANUAL: el mensaje se borra de la cola SOLO cuando el manejador terminó bien.
    Si el servicio se cae a la mitad, RabbitMQ lo vuelve a entregar.
  - Mensaje dañado o error al procesarlo: NACK sin reencolar -> va a la cola de errores
    (así un mensaje "envenenado" no se reintenta infinitamente bloqueando a los demás).
  - Si RabbitMQ se cae, se reconecta solo cada 5 segundos.
"""

import json
import logging
import threading

import pika

from app.core.config import settings
from app.messaging.events import SUBSCRIBED_EVENTS
from app.messaging.handlers import HANDLERS

logger = logging.getLogger("uvicorn.error")

RECONNECT_SECONDS = 5


class EventConsumer:
    def __init__(self) -> None:
        self._stopping = threading.Event()
        self._connection_closed = threading.Event()
        self._connection: pika.Connection | None = None
        self._thread: threading.Thread | None = None

    # ---------- Ciclo de vida (lo llama main.py al arrancar / apagar) ----------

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

    # ---------- Conexión con reintentos ----------

    def _run(self) -> None:
        while not self._stopping.is_set():
            try:
                self._connect_and_consume()
                # Queda escuchando hasta que la conexión se cierre (o apaguemos el servicio).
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

        # 1. El exchange donde publican todos los servicios.
        channel.exchange_declare(
            exchange=settings.rabbitmq_exchange, exchange_type="topic", durable=True
        )
        # 2. La cola de errores (dead letter queue).
        channel.queue_declare(queue=dlq, durable=True)
        # 3. La cola de este servicio: lo que falle se manda a la dlq.
        channel.queue_declare(
            queue=queue,
            durable=True,
            arguments={
                "x-dead-letter-exchange": "",       # "" = exchange por defecto (usa el nombre de cola)
                "x-dead-letter-routing-key": dlq,
            },
        )
        # 4. Suscripción: "de ecommerce.events, quiero estos tipos de evento".
        for event_type in SUBSCRIBED_EVENTS:
            channel.queue_bind(queue=queue, exchange=settings.rabbitmq_exchange, routing_key=event_type)

        # De a 10 mensajes a la vez como máximo (no acaparar la cola).
        channel.basic_qos(prefetch_count=10)
        channel.basic_consume(queue=queue, on_message_callback=self._on_message, auto_ack=False)
        logger.info("Escuchando la cola '%s' (eventos: %s)", queue, ", ".join(SUBSCRIBED_EVENTS))

    def _on_connection_closed(self, reason) -> None:
        if not self._stopping.is_set():
            logger.warning("Se cerró la conexión con RabbitMQ: %s", reason)
        self._connection_closed.set()

    # ---------- Procesar cada mensaje ----------

    def _on_message(self, channel, method, properties, body: bytes) -> None:
        try:
            event = json.loads(body)
            event_type = event["event_type"]
            handler = HANDLERS.get(event_type)
            if handler is None:
                logger.info("Evento ignorado (no hay manejador): %s", event_type)
            else:
                handler(event["data"])
            channel.basic_ack(delivery_tag=method.delivery_tag)  # ✅ listo: se borra de la cola
        except Exception:
            logger.exception("Error procesando un mensaje: se manda a la cola de errores (DLQ)")
            channel.basic_nack(delivery_tag=method.delivery_tag, requeue=False)


consumer = EventConsumer()
