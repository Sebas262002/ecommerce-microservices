from fastapi import APIRouter

from app.api.v1.endpoints import wallet

# Router principal de la versión 1.
api_router = APIRouter()

api_router.include_router(wallet.router, prefix="/wallet", tags=["wallet"])
