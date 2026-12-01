"""
Mi billetera: /api/v1/wallet/me   (RF-17 y RF-18)

Cada usuario maneja SOLO su billetera: el id sale del token (nunca de la URL),
así nadie puede ver ni recargar la billetera de otra persona.
"""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import CurrentUser, get_current_user, get_db
from app.schemas.common import PageResponse
from app.schemas.wallet import TopUpRequest, TransactionResponse, WalletResponse
from app.services.wallet_service import WalletService

router = APIRouter(
    responses={401: {"description": "Sin sesión, token inválido o expirado"}},
)


def get_wallet_service(db: Session = Depends(get_db)) -> WalletService:
    return WalletService(db)


@router.get("/me", response_model=WalletResponse, summary="Ver mi saldo")
def get_my_wallet(
    user: CurrentUser = Depends(get_current_user),
    service: WalletService = Depends(get_wallet_service),
):
    return service.get_my_wallet(user.id)


@router.get(
    "/me/transactions",
    response_model=PageResponse[TransactionResponse],
    summary="Mis movimientos (estado de cuenta), del más reciente al más antiguo",
)
def list_my_transactions(
    page: int = Query(1, ge=1),
    size: int = Query(10, ge=1, le=100),
    user: CurrentUser = Depends(get_current_user),
    service: WalletService = Depends(get_wallet_service),
):
    return service.list_my_transactions(user.id, page, size)


@router.post(
    "/me/topup",
    response_model=WalletResponse,
    summary="Recargar saldo (simulado, máximo 10.000 por recarga)",
)
def top_up(
    data: TopUpRequest,
    user: CurrentUser = Depends(get_current_user),
    service: WalletService = Depends(get_wallet_service),
):
    return service.top_up(user.id, data.amount)
