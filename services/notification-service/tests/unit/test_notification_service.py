"""
Pruebas de NotificationService: qué correo se manda por cada evento, a quién,
que NO se repita si RabbitMQ entrega el evento dos veces, y los reintentos si el correo falla.
"""

import uuid

import pytest

from app.core.exceptions import ServiceUnavailableError
from app.messaging import events as ev
from app.models.notification import ENVIADA, FALLIDA
from app.services.notification_service import NotificationService
from tests.conftest import ADMINS, CUSTOMER, integrity_error, make_event, order_data


@pytest.fixture
def service(db, repo, users, mailbox, sleeps) -> NotificationService:
    service = NotificationService(db, users=users)
    service.repo = repo
    return service


# ---------- Qué correo, para quién ----------


def test_welcome_email(service, mailbox, repo):
    event = make_event(ev.USER_REGISTERED, {"email": "nuevo@test.com", "full_name": "Luis"})

    service.process(event)

    [email] = mailbox.sent
    assert (email.to, email.subject) == ("nuevo@test.com", "¡Bienvenido a MercaTech, Luis!")
    assert "Luis" in email.html and "Luis" in email.text
    assert repo.notifications[0].status == ENVIADA


def test_welcome_without_name(service, mailbox):
    service.process(make_event(ev.USER_REGISTERED, {"email": "nuevo@test.com", "full_name": None}))

    assert mailbox.sent[0].subject == "¡Bienvenido a MercaTech, cliente!"


@pytest.mark.parametrize(
    ("event_type", "subject", "in_text"),
    [
        (ev.ORDER_CONFIRMED, "Tu pedido ORD-2026-000007 fue confirmado", "Total: $45.50"),
        (ev.ORDER_REJECTED, "No pudimos procesar tu pedido ORD-2026-000007", "Saldo insuficiente"),
        (ev.ORDER_CANCELLED, "Cancelamos tu pedido ORD-2026-000007", "te devolvimos $45.50"),
        (ev.ORDER_SHIPPED, "Tu pedido ORD-2026-000007 va en camino 🚚", "fue enviado"),
        (ev.ORDER_DELIVERED, "Tu pedido ORD-2026-000007 fue entregado", "fue entregado"),
    ],
)
def test_order_emails_go_to_the_customer(service, mailbox, event_type, subject, in_text):
    service.process(make_event(event_type, order_data(reason="Saldo insuficiente")))

    [email] = mailbox.sent
    assert (email.to, email.subject) == (CUSTOMER["email"], subject)
    assert in_text in email.text
    assert "Ana Pérez" in email.html  # el nombre lo da user-service, no viene en el evento


def test_order_confirmed_lists_the_products(service, mailbox):
    service.process(make_event(ev.ORDER_CONFIRMED, order_data()))

    html = mailbox.sent[0].html
    assert "Mouse" in html and "20.00" in html and "45.50" in html


def test_low_stock_goes_to_every_admin(service, mailbox):
    data = {"product_id": str(uuid.uuid4()), "sku": "MOU-001", "name": "Mouse", "stock_available": 3, "threshold": 5}

    service.process(make_event(ev.PRODUCT_LOW_STOCK, data))

    assert mailbox.to() == [a["email"] for a in ADMINS]
    assert mailbox.sent[0].subject == "⚠️ Stock bajo: Mouse"
    assert "Quedan 3 unidades de Mouse (SKU MOU-001)" in mailbox.sent[0].text


def test_customer_that_no_longer_exists_gets_no_email(service, mailbox, users, repo):
    users.users.clear()
    event = make_event(ev.ORDER_SHIPPED, order_data())

    service.process(event)

    assert mailbox.sent == []
    assert uuid.UUID(event["event_id"]) in repo.processed  # igual queda procesado: no se reintenta


@pytest.mark.parametrize("event_type", ["order.unknown", "payment.whatever"])
def test_events_without_email(service, mailbox, event_type):
    service.process(make_event(event_type, order_data()))

    assert mailbox.sent == []


def test_user_service_down_propagates_so_the_event_is_retried(service, users, repo):
    """Si user-service está caído, el error sube: el consumidor devuelve el evento a la cola."""
    users.fail = ServiceUnavailableError("user-service no está disponible")
    event = make_event(ev.ORDER_CONFIRMED, order_data())

    with pytest.raises(ServiceUnavailableError):
        service.process(event)

    assert repo.processed == {}  # NO se marca: se volverá a intentar


def test_html_is_escaped(service, mailbox):
    """Seguridad: un nombre con HTML no se "ejecuta" en el correo (autoescape de Jinja)."""
    service.process(make_event(ev.USER_REGISTERED, {"email": "x@test.com", "full_name": "<script>alert(1)</script>"}))

    html = mailbox.sent[0].html
    assert "<script>" not in html
    assert "&lt;script&gt;" in html


# ---------- Idempotencia: RabbitMQ puede entregar el mismo evento dos veces ----------


def test_same_event_twice_sends_one_email(service, mailbox):
    event = make_event(ev.ORDER_CONFIRMED, order_data())

    service.process(event)
    service.process(event)

    assert len(mailbox.sent) == 1


def test_reprocessing_only_sends_the_missing_emails(service, mailbox, repo):
    """
    Aviso de stock: al admin 1 le llegó, al admin 2 no (su correo falló).
    Si el evento se procesa otra vez, SOLO se manda el del admin 2.
    """
    data = {"product_id": str(uuid.uuid4()), "sku": "MOU-001", "name": "Mouse", "stock_available": 3, "threshold": 5}
    event = make_event(ev.PRODUCT_LOW_STOCK, data)
    mailbox.broken_addresses = {ADMINS[1]["email"]}
    service.process(event)
    assert mailbox.to() == [ADMINS[0]["email"]]

    del repo.processed[uuid.UUID(event["event_id"])]  # como si llegara otra vez
    mailbox.broken_addresses = set()
    mailbox.sent.clear()
    service.process(event)

    assert mailbox.to() == [ADMINS[1]["email"]]  # el admin 1 NO recibe el aviso repetido


def test_mark_processed_race_is_ignored(service, db, mailbox):
    """Dos copias del evento a la vez: la otra marcó primero -> rollback, sin error."""
    db.commit.side_effect = [None, None, integrity_error()]

    service.process(make_event(ev.USER_REGISTERED, {"email": "x@test.com", "full_name": "X"}))

    db.rollback.assert_called_once()
    assert len(mailbox.sent) == 1


# ---------- Reintentos del envío ----------


def test_retries_until_it_works(service, mailbox, repo, sleeps):
    mailbox.failures = 2

    service.process(make_event(ev.ORDER_SHIPPED, order_data()))

    notification = repo.notifications[0]
    assert (notification.status, notification.attempts, notification.last_error) == (ENVIADA, 3, None)
    assert notification.sent_at is not None
    assert sleeps == [1, 3]  # espera 1 s y luego 3 s


def test_gives_up_after_max_retries(service, mailbox, repo, sleeps):
    mailbox.failures = 99

    service.process(make_event(ev.ORDER_SHIPPED, order_data()))

    notification = repo.notifications[0]
    assert (notification.status, notification.attempts) == (FALLIDA, 3)
    assert notification.last_error == "Intento 3: servidor de correo apagado"
    assert sleeps == [1, 3]  # no espera después del último intento
    assert mailbox.sent == []


def test_failed_email_is_retried_when_the_event_comes_again(service, mailbox, repo):
    """Un correo FALLIDO no cuenta como enviado: si el evento llega otra vez, se intenta de nuevo."""
    event = make_event(ev.ORDER_SHIPPED, order_data())
    mailbox.failures = 99
    service.process(event)
    del repo.processed[uuid.UUID(event["event_id"])]
    mailbox.failures = 0

    service.process(event)

    assert len(mailbox.sent) == 1


def test_long_subject_is_truncated(service, repo, mailbox):
    service.process(make_event(ev.USER_REGISTERED, {"email": "x@test.com", "full_name": "N" * 300}))

    assert len(repo.notifications[0].subject) == 200  # tamaño de la columna


# ---------- Panel ADMIN ----------


def test_list_notifications_filters_and_paginates(service, mailbox):
    mailbox.failures = 99
    service.process(make_event(ev.ORDER_SHIPPED, order_data()))
    mailbox.failures = 0
    service.process(make_event(ev.ORDER_DELIVERED, order_data()))

    failed = service.list_notifications(page=1, size=10, status=FALLIDA)
    everything = service.list_notifications(page=1, size=1, status=None)

    assert [n.event_type for n in failed.items] == [ev.ORDER_SHIPPED]
    assert (everything.total, everything.pages, everything.items[0].event_type) == (2, 2, ev.ORDER_DELIVERED)


def test_list_without_notifications(service):
    page = service.list_notifications(page=1, size=10, status=None)

    assert (page.items, page.total, page.pages) == ([], 0, 0)
