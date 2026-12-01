import uuid

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import (
    CategoryAlreadyExistsError,
    CategoryHasProductsError,
    CategoryNotFoundError,
)
from app.models.category import Category
from app.repositories.category_repository import CategoryRepository
from app.schemas.category import CategoryCreate, CategoryUpdate


class CategoryService:
    """
    Reglas de negocio de categorías:
      1. El nombre es único (sin importar mayúsculas): "Laptops" = "laptops".
      2. No se puede borrar una categoría que tiene productos.
    """

    def __init__(self, db: Session) -> None:
        self.db = db
        self.categories = CategoryRepository(db)

    def list_all(self) -> list[Category]:
        return self.categories.list_all()

    def get(self, category_id: uuid.UUID) -> Category:
        category = self.categories.get_by_id(category_id)
        if category is None:
            raise CategoryNotFoundError()
        return category

    def create(self, data: CategoryCreate) -> Category:
        if self.categories.get_by_name(data.name) is not None:
            raise CategoryAlreadyExistsError()

        category = Category(name=data.name, description=data.description)
        try:
            self.categories.create(category)
            self.db.commit()
        except IntegrityError:
            # Dos ADMIN crearon la misma categoría al mismo tiempo: el UNIQUE de la BD lo frena.
            self.db.rollback()
            raise CategoryAlreadyExistsError()
        return category

    def update(self, category_id: uuid.UUID, data: CategoryUpdate) -> Category:
        category = self.get(category_id)
        changes = data.model_dump(exclude_unset=True)

        new_name = changes.get("name")
        if new_name is not None:
            existing = self.categories.get_by_name(new_name)
            if existing is not None and existing.id != category.id:
                raise CategoryAlreadyExistsError()

        for field, value in changes.items():
            setattr(category, field, value)

        try:
            self.db.commit()
        except IntegrityError:
            self.db.rollback()
            raise CategoryAlreadyExistsError()
        self.db.refresh(category)
        return category

    def delete(self, category_id: uuid.UUID) -> None:
        category = self.get(category_id)
        if self.categories.count_products(category.id) > 0:
            raise CategoryHasProductsError()
        self.categories.delete(category)
        self.db.commit()
