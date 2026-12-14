"""
Pruebas de StockService: precios, RESERVAR (todo o nada), CONFIRMAR, LIBERAR y reservas vencidas.

Se usa la bodega falsa (FakeWarehouse) para verificar el stock real después de cada operación:
  - "todo o nada": si un producto no alcanza, el stock queda EXACTAMENTE como antes.
  - "idempotente": repetir la misma petición NO mueve el stock dos veces.
"""

import uuid
from datetime import timedelta

import pytest

from app.core.exceptions import (
    InsufficientStockError,
    ReservationConflictError,
    ReservationExpiredError,
    ReservationNotFoundError,
)
from app.messaging import events
from app.models.stock_reservation import CONFIRMADA, LIBERADA, RESERVADA
from app.schemas.stock import ReservationRequest
from app.services.stock_service import StockService
from tests.conftest import integrity_error, snapshot, utc_now

# Ids ordenados a propósito: el servicio reserva en orden de product_id (evita bloqueos cruzados),
# así sabemos que FIRST se reserva antes que LAST.
FIRST = uuid.UUID("00000000-0000-0000-0000-000000000001")
LAST = uuid.UUID("ffffffff-ffff-ffff-ffff-ffffffffffff")


@pytest.fixture
def service(warehouse, published) -> StockService:
    service = StockService(warehouse)  # la bodega hace de "db"...
    service.repo = warehouse  # ...y de repositorio
    return service


def _request(order_id, *items) -> ReservationRequest:
    return ReservationRequest(
        order_id=order_id, items=[{"product_id": p.id, "quantity": q} for p, q in items]
    )


# ---------- RF-11: precios ----------


def test_get_prices_removes_duplicates_and_reports_missing(service, warehouse):
    mouse = warehouse.add_product(name="Mouse", stock_total=8, stock_reserved=3)
    missing = uuid.uuid4()

    response = service.get_prices([mouse.id, mouse.id, missing])

    assert [(p.name, p.stock_available) for p in response.items] == [("Mouse", 5)]
    assert response.missing == [missing]


# ---------- RF-12: reservar ----------


def test_reserve_sets_units_apart(service, warehouse):
    mouse = warehouse.add_product(stock_total=10)
    teclado = warehouse.add_product(sku="TEC-001", stock_total=5)
    order_id = uuid.uuid4()

    response, created = service.reserve(_request(order_id, (mouse, 3), (teclado, 5)))

    assert created is True
    assert response.status == RESERVADA
    assert warehouse.stock(mouse) == (10, 3)  # el total no cambia: solo se APARTA
    assert warehouse.stock(teclado) == (5, 5)  # se puede reservar justo lo disponible
    # Vence en 10 minutos
    assert timedelta(minutes=9) < response.expires_at - utc_now() <= timedelta(minutes=10)


def test_reserve_is_all_or_nothing(service, warehouse):
    """Si el SEGUNDO producto no alcanza, se deshace también lo del PRIMERO."""
    first = warehouse.add_product(id=FIRST, stock_total=10)
    last = warehouse.add_product(id=LAST, name="Teclado", stock_total=1)
    before = snapshot(warehouse)

    with pytest.raises(InsufficientStockError, match="disponible 1, pedido 2"):
        service.reserve(_request(uuid.uuid4(), (first, 3), (last, 2)))

    assert snapshot(warehouse) == before
    assert warehouse.reservations == []
    assert warehouse.rollbacks == 1


def test_reserve_counts_units_already_reserved_by_others(service, warehouse):
    mouse = warehouse.add_product(stock_total=10, stock_reserved=8)

    with pytest.raises(InsufficientStockError):
        service.reserve(_request(uuid.uuid4(), (mouse, 3)))  # disponibles: 2

    assert warehouse.stock(mouse) == (10, 8)


@pytest.mark.parametrize(
    ("setup", "message"),
    [
        ("inactive", "'Mouse' no está a la venta"),
        ("missing", "no existe"),
    ],
)
def test_reserve_explains_why_it_failed(service, warehouse, setup, message):
    mouse = warehouse.add_product(is_active=setup != "inactive")
    if setup == "missing":
        del warehouse.products[mouse.id]

    with pytest.raises(InsufficientStockError, match=message):
        service.reserve(_request(uuid.uuid4(), (mouse, 1)))


def test_reserve_retry_does_not_reserve_twice(service, warehouse):
    """order-service reintenta (se cortó la red): mismo pedido, mismos productos -> nada cambia."""
    mouse = warehouse.add_product(stock_total=10)
    request = _request(uuid.uuid4(), (mouse, 3))
    service.reserve(request)

    response, created = service.reserve(request)

    assert created is False
    assert response.status == RESERVADA
    assert warehouse.stock(mouse) == (10, 3)  # NO 6
    assert len(warehouse.reservations) == 1


def test_reserve_same_order_with_different_items_is_conflict(service, warehouse):
    mouse = warehouse.add_product(stock_total=10)
    order_id = uuid.uuid4()
    service.reserve(_request(order_id, (mouse, 3)))

    with pytest.raises(ReservationConflictError):
        service.reserve(_request(order_id, (mouse, 4)))

    assert warehouse.stock(mouse) == (10, 3)


def test_reserve_race_with_identical_request(service, warehouse):
    """
    Dos peticiones IGUALES llegan a la vez: la otra guardó primero y nuestro commit choca
    con el UNIQUE -> rollback y se responde con la reserva que ya existe.
    """
    mouse = warehouse.add_product(stock_total=10)
    order_id = uuid.uuid4()
    warehouse.fail_next_commit = integrity_error()
    original_rollback = warehouse.rollback

    def rollback_then_other_request_wins():
        original_rollback()
        warehouse.add_reservation(order_id, mouse, 3)  # lo que guardó la otra petición
        mouse.stock_reserved += 3

    warehouse.rollback = rollback_then_other_request_wins

    response, created = service.reserve(_request(order_id, (mouse, 3)))

    assert created is False
    assert response.items[0].quantity == 3
    assert warehouse.stock(mouse) == (10, 3)  # reservado UNA sola vez


# ---------- RF-13: confirmar ----------


def test_confirm_moves_units_out_of_the_warehouse(service, warehouse):
    mouse = warehouse.add_product(stock_total=20)
    order_id = uuid.uuid4()
    service.reserve(_request(order_id, (mouse, 3)))

    response = service.confirm(order_id)

    assert response.status == CONFIRMADA
    assert warehouse.stock(mouse) == (17, 0)


def test_confirm_twice_does_not_sell_twice(service, warehouse):
    mouse = warehouse.add_product(stock_total=20)
    order_id = uuid.uuid4()
    service.reserve(_request(order_id, (mouse, 3)))
    service.confirm(order_id)

    response = service.confirm(order_id)

    assert response.status == CONFIRMADA
    assert warehouse.stock(mouse) == (17, 0)  # NO 14


def test_confirm_unknown_order(service):
    with pytest.raises(ReservationNotFoundError):
        service.confirm(uuid.uuid4())


def test_confirm_released_reservation_fails(service, warehouse):
    mouse = warehouse.add_product(stock_total=20)
    order_id = uuid.uuid4()
    warehouse.add_reservation(order_id, mouse, 3, status=LIBERADA)

    with pytest.raises(ReservationExpiredError):
        service.confirm(order_id)

    assert warehouse.stock(mouse) == (20, 0)


def test_confirm_expired_reservation_releases_it(service, warehouse):
    """Pasaron los 10 minutos: no se vende, y las unidades vuelven a estar disponibles."""
    mouse = warehouse.add_product(stock_total=20, stock_reserved=3)
    order_id = uuid.uuid4()
    reservation = warehouse.add_reservation(order_id, mouse, 3, minutes=-1)

    with pytest.raises(ReservationExpiredError):
        service.confirm(order_id)

    assert reservation.status == LIBERADA
    assert warehouse.stock(mouse) == (20, 0)
    assert warehouse.commits == 1  # la liberación SÍ se guarda aunque se lance el error


def test_confirm_loses_race_against_expiration_job(service, warehouse, monkeypatch):
    """La tarea de vencimiento liberó la reserva justo antes: 0 filas afectadas -> rollback."""
    mouse = warehouse.add_product(stock_total=20, stock_reserved=3)
    order_id = uuid.uuid4()
    warehouse.add_reservation(order_id, mouse, 3)
    monkeypatch.setattr(warehouse, "change_status", lambda *args: False)

    with pytest.raises(ReservationExpiredError):
        service.confirm(order_id)

    assert warehouse.stock(mouse) == (20, 3)
    assert warehouse.rollbacks == 1


# ---------- RF-15: aviso de poco stock ----------


@pytest.mark.parametrize(
    ("stock_total", "quantity", "expected_events"),
    [
        (7, 3, 1),  # 7 -> 4: CRUZA el umbral (5) -> un aviso
        (6, 1, 0),  # 6 -> 5: sigue en el umbral, no está por debajo
        (4, 1, 0),  # 4 -> 3: ya estaba bajo -> no se repite el aviso
        (5, 1, 1),  # 5 -> 4: justo cruza
    ],
)
def test_low_stock_event_only_when_crossing_the_threshold(
    service, warehouse, published, stock_total, quantity, expected_events
):
    mouse = warehouse.add_product(sku="MOU-001", stock_total=stock_total)
    order_id = uuid.uuid4()
    service.reserve(_request(order_id, (mouse, quantity)))

    service.confirm(order_id)

    assert len(published) == expected_events
    if expected_events:
        assert published[0]["event_type"] == events.PRODUCT_LOW_STOCK
        assert published[0]["data"]["stock_available"] == stock_total - quantity
        assert published[0]["data"]["threshold"] == 5


# ---------- RF-14: liberar ----------


def test_release_unpaid_reservation(service, warehouse):
    mouse = warehouse.add_product(stock_total=20)
    order_id = uuid.uuid4()
    service.reserve(_request(order_id, (mouse, 3)))

    response = service.release(order_id)

    assert response.status == LIBERADA
    assert warehouse.stock(mouse) == (20, 0)


def test_release_paid_reservation_returns_units_to_the_warehouse(service, warehouse):
    """Pedido cancelado después de pagar: las unidades vendidas vuelven a la bodega."""
    mouse = warehouse.add_product(stock_total=20)
    order_id = uuid.uuid4()
    service.reserve(_request(order_id, (mouse, 3)))
    service.confirm(order_id)

    service.release(order_id)

    assert warehouse.stock(mouse) == (20, 0)


def test_release_twice_does_not_return_twice(service, warehouse):
    mouse = warehouse.add_product(stock_total=20)
    order_id = uuid.uuid4()
    service.reserve(_request(order_id, (mouse, 3)))
    service.confirm(order_id)
    service.release(order_id)

    service.release(order_id)

    assert warehouse.stock(mouse) == (20, 0)  # NO 23


def test_release_unknown_order(service):
    with pytest.raises(ReservationNotFoundError):
        service.release(uuid.uuid4())


# ---------- Tarea automática: reservas vencidas ----------


def test_release_expired_only_touches_expired_reservations(service, warehouse):
    mouse = warehouse.add_product(stock_total=20, stock_reserved=5)
    expired = warehouse.add_reservation(uuid.uuid4(), mouse, 2, minutes=-1)
    still_valid = warehouse.add_reservation(uuid.uuid4(), mouse, 3, minutes=5)

    released = service.release_expired()

    assert released == 1
    assert (expired.status, still_valid.status) == (LIBERADA, RESERVADA)
    assert warehouse.stock(mouse) == (20, 3)


def test_release_expired_with_nothing_to_do(service, warehouse):
    assert service.release_expired() == 0
    assert warehouse.commits == 0
