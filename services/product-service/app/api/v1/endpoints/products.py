"""
Productos: /api/v1/products

- Listar y ver detalle         -> PÚBLICO (sin login). Solo productos activos y stock disponible.
- Crear, editar, desactivar    -> solo ADMIN.
- Reponer stock (/restock)     -> solo ADMIN (RF-10).
"""

import uuid
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_role
from app.schemas.common import PageResponse
from app.schemas.product import (
    ProductAdminResponse,
    ProductCreate,
    ProductResponse,
    ProductUpdate,
    RestockRequest,
)
from app.services.product_service import ProductService

router = APIRouter()

ADMIN_ONLY = [Depends(require_role("ADMIN"))]
ADMIN_ERRORS = {
    401: {"description": "Sin token, token inválido o expirado"},
    403: {"description": "No eres ADMIN"},
}
NOT_FOUND = {404: {"description": "El producto no existe"}}


def get_product_service(db: Session = Depends(get_db)) -> ProductService:
    return ProductService(db)


# ---------- Públicos ----------


@router.get(
    "",
    response_model=PageResponse[ProductResponse],
    summary="Listar productos con filtros y paginación (público)",
)
def list_products(
    page: int = Query(1, ge=1, description="Número de página (desde 1)"),
    size: int = Query(10, ge=1, le=100, description="Productos por página (máx. 100)"),
    category_id: uuid.UUID | None = Query(None, description="Filtrar por categoría"),
    min_price: Decimal | None = Query(None, ge=0, description="Precio mínimo"),
    max_price: Decimal | None = Query(None, ge=0, description="Precio máximo"),
    search: str | None = Query(None, max_length=100, description="Buscar por nombre"),
    sort: Literal["newest", "price_asc", "price_desc", "name"] = Query("newest"),
    service: ProductService = Depends(get_product_service),
):
    return service.list_public(page, size, category_id, min_price, max_price, search, sort)


@router.get(
    "/{product_id}",
    response_model=ProductResponse,
    summary="Ver detalle de un producto (público)",
    responses=NOT_FOUND,
)
def get_product(product_id: uuid.UUID, service: ProductService = Depends(get_product_service)):
    return service.get_public(product_id)


# ---------- Solo ADMIN ----------


@router.post(
    "",
    response_model=ProductAdminResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Crear producto (ADMIN)",
    dependencies=ADMIN_ONLY,
    responses={
        **ADMIN_ERRORS,
        404: {"description": "La categoría no existe"},
        409: {"description": "SKU repetido"},
    },
)
def create_product(data: ProductCreate, service: ProductService = Depends(get_product_service)):
    return service.create(data)


@router.patch(
    "/{product_id}",
    response_model=ProductAdminResponse,
    summary="Editar producto (ADMIN). Con is_active se activa o desactiva.",
    dependencies=ADMIN_ONLY,
    responses={**ADMIN_ERRORS, 404: {"description": "Producto o categoría no existe"}},
)
def update_product(
    product_id: uuid.UUID,
    data: ProductUpdate,
    service: ProductService = Depends(get_product_service),
):
    return service.update(product_id, data)


@router.delete(
    "/{product_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Desactivar producto (ADMIN). No se borra: deja de mostrarse.",
    dependencies=ADMIN_ONLY,
    responses={**ADMIN_ERRORS, **NOT_FOUND},
)
def delete_product(product_id: uuid.UUID, service: ProductService = Depends(get_product_service)):
    service.deactivate(product_id)


@router.post(
    "/{product_id}/restock",
    response_model=ProductAdminResponse,
    summary="Reponer stock (ADMIN): suma unidades al stock total",
    dependencies=ADMIN_ONLY,
    responses={**ADMIN_ERRORS, **NOT_FOUND},
)
def restock_product(
    product_id: uuid.UUID,
    data: RestockRequest,
    service: ProductService = Depends(get_product_service),
):
    return service.restock(product_id, data.quantity)
