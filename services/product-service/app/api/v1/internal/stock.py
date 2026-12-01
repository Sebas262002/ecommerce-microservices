"""
Endpoints INTERNOS de stock (RF-11 a RF-14). Solo para order-service.

- Ruta: /internal/...  (fuera de /api: el api-gateway NUNCA la expone al público).
- Seguridad: header "X-Service-Key" (la misma INTERNAL_API_KEY en todos los servicios).
"""

import uuid

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_db, verify_service_key
from app.schemas.stock import PricesRequest, PricesResponse, ReservationRequest, ReservationResponse
from app.services.stock_service import StockService

router = APIRouter(
    dependencies=[Depends(verify_service_key)],
    responses={401: {"description": "Falta o es inválida la X-Service-Key"}},
)

NOT_FOUND = {404: {"description": "No hay reserva para ese pedido"}}


def get_stock_service(db: Session = Depends(get_db)) -> StockService:
    return StockService(db)


@router.post(
    "/products/prices",
    response_model=PricesResponse,
    summary="RF-11: precios actuales de varios productos",
)
def get_prices(data: PricesRequest, service: StockService = Depends(get_stock_service)):
    return service.get_prices(data.product_ids)


@router.post(
    "/stock/reservations",
    response_model=ReservationResponse,
    status_code=status.HTTP_201_CREATED,
    summary="RF-12: reservar stock de un pedido (todo o nada)",
    responses={
        200: {"description": "Ya existía esa misma reserva (reintento): no se reservó otra vez"},
        409: {"description": "Sin stock suficiente, o ya hay una reserva distinta para el pedido"},
    },
)
def reserve(
    data: ReservationRequest,
    response: Response,
    service: StockService = Depends(get_stock_service),
):
    reservation, created = service.reserve(data)
    if not created:
        response.status_code = status.HTTP_200_OK
    return reservation


@router.post(
    "/stock/reservations/{order_id}/confirm",
    response_model=ReservationResponse,
    summary="RF-13: confirmar la reserva (el pago salió bien)",
    responses={**NOT_FOUND, 409: {"description": "La reserva venció o fue liberada"}},
)
def confirm(order_id: uuid.UUID, service: StockService = Depends(get_stock_service)):
    return service.confirm(order_id)


@router.post(
    "/stock/reservations/{order_id}/release",
    response_model=ReservationResponse,
    summary="RF-14: liberar la reserva (pago fallido o pedido cancelado)",
    responses=NOT_FOUND,
)
def release(order_id: uuid.UUID, service: StockService = Depends(get_stock_service)):
    return service.release(order_id)
