import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_role
from app.core.config import settings
from app.schemas.common import PageResponse
from app.schemas.product import ProductAdminResponse
from app.services.product_service import ProductService

router = APIRouter(dependencies=[Depends(require_role("ADMIN"))])


def get_product_service(db: Session = Depends(get_db)) -> ProductService:
    return ProductService(db)


@router.get(
    "",
    response_model=PageResponse[ProductAdminResponse],
    summary="Todos los productos con su stock (ADMIN)",
    responses={401: {"description": "Sin token o token inválido"}, 403: {"description": "No eres ADMIN"}},
)
def list_admin_products(
    page: int = Query(1, ge=1),
    size: int = Query(10, ge=1, le=100),
    category_id: uuid.UUID | None = Query(None),
    search: str | None = Query(None, max_length=100, description="Buscar por nombre"),
    status: Literal["active", "inactive"] | None = Query(None, description="Activos / desactivados / todos"),
    low_stock: bool = Query(False, description=f"Solo activos con menos de {settings.low_stock_threshold} disponibles"),
    sort: Literal["newest", "price_asc", "price_desc", "name"] = Query("newest"),
    service: ProductService = Depends(get_product_service),
):
    return service.list_admin(page, size, category_id, search, status, low_stock, sort)
