from fastapi import APIRouter

from app.api.v1.endpoints import notifications

# Router principal de la versión 1.
api_router = APIRouter()

api_router.include_router(notifications.router, prefix="/admin/notifications", tags=["admin"])
