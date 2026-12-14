from fastapi import APIRouter

from app.api.v1.endpoints import addresses, admin_users, auth, users

api_router = APIRouter()

api_router.include_router(auth.router, prefix="/auth", tags=["auth"])
api_router.include_router(users.router, prefix="/users", tags=["users"])
api_router.include_router(addresses.router, prefix="/users/me/addresses", tags=["addresses"])
api_router.include_router(admin_users.router, prefix="/admin/users", tags=["admin"])
