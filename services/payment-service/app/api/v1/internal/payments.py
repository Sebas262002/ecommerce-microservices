"""
Endpoints INTERNOS de pagos (RF-19 y RF-20). Solo para order-service.

- Ruta: /internal/payments/...  (fuera de /api: el api-gateway NUNCA la expone).
- Seguridad: header "X-Service-Key".
"""

import uuid

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_db, verify_service_key
from app.schemas.payment import (
    ChargeRequest,
    PaymentResponse,
    PaymentStatusResponse,
    RefundRequest,
)
from app.services.payment_service import PaymentService

router = APIRouter(
    dependencies=[Depends(verify_service_key)],
    responses={401: {"description": "Falta o es inválida la X-Service-Key"}},
)


def get_payment_service(db: Session = Depends(get_db)) -> PaymentService:
    return PaymentService(db)


@router.post(
    "/charge",
    response_model=PaymentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="RF-19: cobrar un pedido",
    responses={
        200: {"description": "Ese pedido ya estaba cobrado (reintento): NO se cobró otra vez"},
        402: {"description": "Saldo insuficiente"},
        409: {"description": "El pedido ya tiene un cobro con otro usuario o monto"},
    },
)
def charge(
    data: ChargeRequest,
    response: Response,
    service: PaymentService = Depends(get_payment_service),
):
    payment, created = service.charge(data.order_id, data.user_id, data.amount)
    if not created:
        response.status_code = status.HTTP_200_OK
    return payment


@router.post(
    "/refund",
    response_model=PaymentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="RF-20: reembolsar un pedido (devuelve exactamente lo cobrado)",
    responses={
        200: {"description": "Ya estaba reembolsado (reintento): NO se devolvió otra vez"},
        404: {"description": "Ese pedido no tiene cobro"},
    },
)
def refund(
    data: RefundRequest,
    response: Response,
    service: PaymentService = Depends(get_payment_service),
):
    payment, created = service.refund(data.order_id)
    if not created:
        response.status_code = status.HTTP_200_OK
    return payment


@router.get(
    "/{order_id}",
    response_model=PaymentStatusResponse,
    summary="¿Ese pedido está cobrado / reembolsado?",
)
def payment_status(order_id: uuid.UUID, service: PaymentService = Depends(get_payment_service)):
    return service.status(order_id)
