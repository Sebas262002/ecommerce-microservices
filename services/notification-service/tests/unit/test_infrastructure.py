"""
Pruebas de la "infraestructura" de notification-service:
  - email_service.send: arma el correo y lo entrega por SMTP (con un servidor SMTP falso).
  - UserClient: cómo se traducen las respuestas de user-service (httpx.MockTransport, sin red).
  - El consumidor de RabbitMQ: qué hace con cada mensaje (ack, reintento o cola de errores).
"""

import json
import uuid
from unittest.mock import MagicMock

import httpx
import pytest

from app.clients.base_client import DownstreamError, ServiceClient
from app.clients.user_client import UserClient
from app.core.exceptions import ServiceUnavailableError
from app.messaging import consumer as consumer_module
from app.messaging import handlers
from app.messaging.consumer import EventConsumer
from app.services import email_service
from tests.conftest import make_event

# ---------- Envío SMTP ----------


class FakeSMTP:
    """Hace de smtplib.SMTP: guarda lo que se "envió"."""

    instances: list[FakeSMTP] = []

    def __init__(self, host, port, timeout):
        self.host, self.port, self.timeout = host, port, timeout
        self.messages = []
        FakeSMTP.instances.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def send_message(self, msg):
        self.messages.append(msg)


def test_send_builds_a_text_and_html_email(monkeypatch):
    FakeSMTP.instances.clear()
    monkeypatch.setattr(email_service.smtplib, "SMTP", FakeSMTP)
    email = email_service.render("welcome", "ana@test.com", "Hola Ana", "Texto plano", name="Ana")

    email_service.send(email)

    [smtp] = FakeSMTP.instances
    assert (smtp.host, smtp.port, smtp.timeout) == ("127.0.0.1", 1025, 10)
    [msg] = smtp.messages
    assert (msg["To"], msg["Subject"]) == ("ana@test.com", "Hola Ana")
    assert msg["From"] == "MercaTech <no-reply@mercatech.test>"
    # Dos versiones: texto plano (para clientes sin HTML) y HTML
    assert [part.get_content_type() for part in msg.iter_parts()] == ["text/plain", "text/html"]


@pytest.mark.parametrize(
    "template",
    [
        "welcome",
        "low_stock",
        "order_confirmed",
        "order_rejected",
        "order_cancelled",
        "order_shipped",
        "order_delivered",
    ],
)
def test_every_template_renders_with_title(template):
    context = {
        "name": "Ana",
        "code": "ORD-1",
        "total": "10.00",
        "items": [{"product_name": "Mouse", "quantity": 1, "unit_price": "10.00", "subtotal": "10.00"}],
        "reason": "Sin stock",
        "product_name": "Mouse",
        "sku": "MOU-001",
        "stock_available": 3,
        "threshold": 5,
    }

    email = email_service.render(template, "a@test.com", "Asunto de prueba", "texto", **context)

    assert "<title>Asunto de prueba</title>" in email.html
    assert "MercaTech" in email.html


# ---------- Cliente de user-service ----------


def _user_client(handler) -> UserClient:
    client = UserClient()
    client._client._http = httpx.Client(
        base_url="http://user-service.test",
        transport=httpx.MockTransport(handler),
        headers={"X-Service-Key": "clave-interna-de-prueba"},
    )
    return client


def test_get_user():
    user_id = uuid.uuid4()

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == f"/internal/users/{user_id}"
        assert request.headers["X-Service-Key"] == "clave-interna-de-prueba"
        return httpx.Response(200, json={"email": "ana@test.com"})

    assert _user_client(handler).get_user(user_id) == {"email": "ana@test.com"}


def test_get_user_that_does_not_exist_is_none():
    client = _user_client(lambda r: httpx.Response(404, json={"error": "USER_NOT_FOUND", "message": "No existe"}))

    assert client.get_user(uuid.uuid4()) is None


def test_get_user_other_errors_are_raised():
    client = _user_client(lambda r: httpx.Response(403, json={"error": "FORBIDDEN", "message": "No"}))

    with pytest.raises(DownstreamError) as exc:
        client.get_user(uuid.uuid4())

    assert (exc.value.status_code, exc.value.error_code) == (403, "FORBIDDEN")


def test_list_admins():
    client = _user_client(lambda r: httpx.Response(200, json=[{"email": "admin@test.com"}]))

    assert client.list_admins() == [{"email": "admin@test.com"}]


@pytest.mark.parametrize(
    "handler",
    [
        lambda r: httpx.Response(500),
        lambda r: (_ for _ in ()).throw(httpx.ReadTimeout("lento")),
        lambda r: (_ for _ in ()).throw(httpx.ConnectError("apagado")),
    ],
    ids=["5xx", "timeout", "apagado"],
)
def test_user_service_down_is_503(handler):
    with pytest.raises(ServiceUnavailableError):
        _user_client(handler).list_admins()


def test_error_without_standard_body():
    client = _user_client(lambda r: httpx.Response(400, text="texto plano"))

    with pytest.raises(DownstreamError) as exc:
        client.list_admins()

    assert (exc.value.error_code, exc.value.message) == ("ERROR", "texto plano")


def test_service_client_close():
    client = ServiceClient("x", "http://x.test")
    client.close()

    assert client._http.is_closed


# ---------- Consumidor de RabbitMQ ----------


def _message(body):
    channel, method = MagicMock(), MagicMock(delivery_tag=9)
    raw = body if isinstance(body, bytes) else json.dumps(body).encode()
    return channel, method, raw


def test_processed_message_is_acked(monkeypatch):
    handled = []
    monkeypatch.setattr(consumer_module, "handle_event", handled.append)
    channel, method, body = _message(make_event("user.registered", {"email": "a@test.com"}))

    EventConsumer()._on_message(channel, method, None, body)

    assert handled[0]["event_type"] == "user.registered"
    channel.basic_ack.assert_called_once_with(delivery_tag=9)


def test_user_service_down_returns_the_message_to_the_queue(monkeypatch):
    """Error TEMPORAL: espera y lo devuelve a la cola (requeue=True) para intentar más tarde."""
    waited = []
    monkeypatch.setattr(consumer_module.time, "sleep", waited.append)
    monkeypatch.setattr(consumer_module, "handle_event", MagicMock(side_effect=ServiceUnavailableError()))
    channel, method, body = _message(make_event("order.confirmed", {}))

    EventConsumer()._on_message(channel, method, None, body)

    channel.basic_nack.assert_called_once_with(delivery_tag=9, requeue=True)
    assert waited == [consumer_module.RETRY_LATER_SECONDS]


def test_broken_message_goes_to_the_dlq(monkeypatch):
    """Error PERMANENTE (mensaje dañado): a la cola de errores, sin reintentar para siempre."""
    channel, method, body = _message(b"esto no es json")

    EventConsumer()._on_message(channel, method, None, body)

    channel.basic_nack.assert_called_once_with(delivery_tag=9, requeue=False)
    channel.basic_ack.assert_not_called()


def test_consumer_stop_without_start_does_not_fail():
    EventConsumer().stop()


def test_handle_event_opens_its_own_session(monkeypatch):
    session = MagicMock()
    service = MagicMock()
    monkeypatch.setattr(handlers, "SessionLocal", lambda: session)
    monkeypatch.setattr(handlers, "NotificationService", lambda db: service)
    event = make_event("user.registered", {})

    handlers.handle_event(event)

    service.process.assert_called_once_with(event)
    session.__exit__.assert_called_once()  # la sesión se cierra siempre
