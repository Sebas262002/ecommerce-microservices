from fastapi import APIRouter

from app.api.v1.endpoints import admin_orders, cart, order_statuses, orders

api_router = APIRouter()

api_router.include_router(cart.router, prefix="/cart", tags=["cart"])
api_router.include_router(order_statuses.router, prefix="/orders/statuses", tags=["orders"])
api_router.include_router(orders.router, prefix="/orders", tags=["orders"])
api_router.include_router(admin_orders.router, prefix="/admin/orders", tags=["admin"])
