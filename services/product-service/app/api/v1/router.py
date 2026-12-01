from fastapi import APIRouter

from app.api.v1.endpoints import categories, products

# Router principal de la versión 1: aquí se van incluyendo los grupos de endpoints.
api_router = APIRouter()

api_router.include_router(categories.router, prefix="/categories", tags=["categories"])
api_router.include_router(products.router, prefix="/products", tags=["products"])
