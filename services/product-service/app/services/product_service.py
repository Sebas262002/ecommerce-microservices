import math
import uuid
from decimal import Decimal

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.exceptions import (
    CategoryNotFoundError,
    InvalidPriceRangeError,
    ProductNotFoundError,
    ProductSkuAlreadyExistsError,
)
from app.models.product import Product
from app.repositories.category_repository import CategoryRepository
from app.repositories.product_repository import ProductRepository
from app.schemas.common import PageResponse
from app.schemas.product import ProductAdminResponse, ProductCreate, ProductResponse, ProductUpdate


class ProductService:
    """
    Reglas de negocio de productos:
      1. El SKU es único.
      2. La categoría debe existir.
      3. "Borrar" = desactivar (soft delete): los pedidos viejos siguen sabiendo qué se vendió.
      4. El público solo ve productos ACTIVOS.
      5. Reponer stock suma dentro de SQL Server (seguro con ADMIN simultáneos).
    """

    def __init__(self, db: Session) -> None:
        self.db = db
        self.products = ProductRepository(db)
        self.categories = CategoryRepository(db)

    # ---------- Público ----------

    def list_public(
        self,
        page: int,
        size: int,
        category_id: uuid.UUID | None,
        min_price: Decimal | None,
        max_price: Decimal | None,
        search: str | None,
        sort: str,
    ) -> PageResponse[ProductResponse]:
        if min_price is not None and max_price is not None and min_price > max_price:
            raise InvalidPriceRangeError()

        items, total = self.products.search(
            offset=(page - 1) * size,
            limit=size,
            only_active=True,
            category_id=category_id,
            min_price=min_price,
            max_price=max_price,
            text=search.strip() if search else None,
            sort=sort,
        )
        return PageResponse[ProductResponse](
            items=[ProductResponse.model_validate(p) for p in items],
            total=total,
            page=page,
            size=size,
            pages=math.ceil(total / size) if total else 0,
        )

    def list_admin(
        self,
        page: int,
        size: int,
        category_id: uuid.UUID | None,
        search: str | None,
        status: str | None,
        low_stock: bool,
        sort: str,
    ) -> PageResponse[ProductAdminResponse]:
        """
        Lista para el panel ADMIN: incluye desactivados y el detalle del stock.
        status: "active" | "inactive" | None (todos). low_stock: solo los que tienen poco stock.
        """
        items, total = self.products.search(
            offset=(page - 1) * size,
            limit=size,
            only_active=False,
            category_id=category_id,
            text=search.strip() if search else None,
            sort=sort,
            is_active={"active": True, "inactive": False}.get(status or ""),
            low_stock_below=settings.low_stock_threshold if low_stock else None,
        )
        return PageResponse[ProductAdminResponse](
            items=[ProductAdminResponse.model_validate(p) for p in items],
            total=total,
            page=page,
            size=size,
            pages=math.ceil(total / size) if total else 0,
        )

    def get_public(self, product_id: uuid.UUID) -> Product:
        product = self.products.get_by_id(product_id)
        if product is None or not product.is_active:
            raise ProductNotFoundError()  # un producto desactivado "no existe" para el público
        return product

    # ---------- ADMIN ----------

    def get(self, product_id: uuid.UUID) -> Product:
        product = self.products.get_by_id(product_id)
        if product is None:
            raise ProductNotFoundError()
        return product

    def create(self, data: ProductCreate) -> Product:
        if self.categories.get_by_id(data.category_id) is None:
            raise CategoryNotFoundError()
        if self.products.get_by_sku(data.sku) is not None:
            raise ProductSkuAlreadyExistsError()

        product = Product(**data.model_dump())
        try:
            self.products.create(product)
            self.db.commit()
        except IntegrityError:
            self.db.rollback()
            raise ProductSkuAlreadyExistsError() from None
        self.db.refresh(product)
        return product

    def update(self, product_id: uuid.UUID, data: ProductUpdate) -> Product:
        product = self.get(product_id)
        changes = data.model_dump(exclude_unset=True)

        if "category_id" in changes and self.categories.get_by_id(changes["category_id"]) is None:
            raise CategoryNotFoundError()

        for field, value in changes.items():
            setattr(product, field, value)

        self.db.commit()
        self.db.refresh(product)
        return product

    def deactivate(self, product_id: uuid.UUID) -> None:
        product = self.get(product_id)
        product.is_active = False
        self.db.commit()

    def restock(self, product_id: uuid.UUID, quantity: int) -> Product:
        product = self.get(product_id)
        self.products.add_stock(product.id, quantity)
        self.db.commit()
        self.db.refresh(product)  # recarga el stock_total ya sumado por SQL Server
        return product
