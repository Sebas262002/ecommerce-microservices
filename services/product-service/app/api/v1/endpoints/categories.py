"""
Categorías: /api/v1/categories

- Ver (GET)                     -> PÚBLICO: cualquiera, sin login.
- Crear / editar / borrar       -> solo ADMIN (con el JWT que emitió user-service).
"""

import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_role
from app.schemas.category import CategoryCreate, CategoryResponse, CategoryUpdate
from app.services.category_service import CategoryService

router = APIRouter()

ADMIN_ONLY = [Depends(require_role("ADMIN"))]
ADMIN_ERRORS = {
    401: {"description": "Sin token, token inválido o expirado"},
    403: {"description": "No eres ADMIN"},
}
NOT_FOUND = {404: {"description": "La categoría no existe"}}


def get_category_service(db: Session = Depends(get_db)) -> CategoryService:
    return CategoryService(db)


# ---------- Públicos ----------


@router.get("", response_model=list[CategoryResponse], summary="Listar categorías (público)")
def list_categories(service: CategoryService = Depends(get_category_service)):
    return service.list_all()


@router.get(
    "/{category_id}",
    response_model=CategoryResponse,
    summary="Ver una categoría (público)",
    responses=NOT_FOUND,
)
def get_category(category_id: uuid.UUID, service: CategoryService = Depends(get_category_service)):
    return service.get(category_id)


# ---------- Solo ADMIN ----------


@router.post(
    "",
    response_model=CategoryResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Crear categoría (ADMIN)",
    dependencies=ADMIN_ONLY,
    responses={**ADMIN_ERRORS, 409: {"description": "Ya existe una categoría con ese nombre"}},
)
def create_category(data: CategoryCreate, service: CategoryService = Depends(get_category_service)):
    return service.create(data)


@router.patch(
    "/{category_id}",
    response_model=CategoryResponse,
    summary="Editar categoría (ADMIN)",
    dependencies=ADMIN_ONLY,
    responses={**ADMIN_ERRORS, **NOT_FOUND, 409: {"description": "Nombre repetido"}},
)
def update_category(
    category_id: uuid.UUID,
    data: CategoryUpdate,
    service: CategoryService = Depends(get_category_service),
):
    return service.update(category_id, data)


@router.delete(
    "/{category_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Borrar categoría (ADMIN)",
    dependencies=ADMIN_ONLY,
    responses={**ADMIN_ERRORS, **NOT_FOUND, 409: {"description": "La categoría tiene productos"}},
)
def delete_category(category_id: uuid.UUID, service: CategoryService = Depends(get_category_service)):
    service.delete(category_id)
