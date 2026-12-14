import uuid
from decimal import Decimal

from sqlalchemy import false, func, select, true, update
from sqlalchemy.orm import Session

from app.models.product import Product

# Opciones de orden del listado -> columnas de SQL.
SORTS = {
    "newest": (Product.created_at.desc(), Product.id),
    "price_asc": (Product.price.asc(), Product.id),
    "price_desc": (Product.price.desc(), Product.id),
    "name": (Product.name.asc(), Product.id),
}


class ProductRepository:
    """Acceso a datos de 'products' (equivale a un JpaRepository). No hace commit."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def get_by_id(self, product_id: uuid.UUID) -> Product | None:
        return self.db.get(Product, product_id)

    def get_by_sku(self, sku: str) -> Product | None:
        return self.db.scalar(select(Product).where(Product.sku == sku))

    def search(
        self,
        offset: int,
        limit: int,
        *,
        only_active: bool = True,
        category_id: uuid.UUID | None = None,
        min_price: Decimal | None = None,
        max_price: Decimal | None = None,
        text: str | None = None,
        sort: str = "newest",
        is_active: bool | None = None,
        low_stock_below: int | None = None,
    ) -> tuple[list[Product], int]:
        """
        Devuelve (productos de la página, total que cumple los filtros).

        Solo para el ADMIN (only_active=False):
          - is_active: True = solo activos, False = solo desactivados, None = todos.
          - low_stock_below: solo productos ACTIVOS con menos de N unidades disponibles.
        """
        filters = []
        if only_active:
            filters.append(Product.is_active == true())  # SQL Server: "= 1", no "IS 1"
        if is_active is not None:
            filters.append(Product.is_active == (true() if is_active else false()))
        if low_stock_below is not None:
            filters.append(Product.is_active == true())
            # disponible = total - reservado (calculado en SQL, no en Python)
            filters.append(Product.stock_total - Product.stock_reserved < low_stock_below)
        if category_id is not None:
            filters.append(Product.category_id == category_id)
        if min_price is not None:
            filters.append(Product.price >= min_price)
        if max_price is not None:
            filters.append(Product.price <= max_price)
        if text:
            # autoescape: si el usuario escribe "%" o "_" se buscan como texto, no como comodines.
            filters.append(Product.name.contains(text, autoescape=True))

        total = self.db.scalar(select(func.count()).select_from(Product).where(*filters)) or 0

        stmt = (
            select(Product)
            .where(*filters)
            .order_by(*SORTS[sort])  # SQL Server exige ORDER BY para paginar
            .offset(offset)
            .limit(limit)
        )
        return list(self.db.scalars(stmt)), total

    def create(self, product: Product) -> Product:
        self.db.add(product)
        self.db.flush()
        self.db.refresh(product)
        return product

    def add_stock(self, product_id: uuid.UUID, quantity: int) -> None:
        """
        stock_total = stock_total + quantity, calculado DENTRO de SQL Server.
        Si dos ADMIN reponen al mismo tiempo, se suman las dos cantidades (no se pisa ninguna).
        """
        self.db.execute(
            update(Product)
            .where(Product.id == product_id)
            .values(stock_total=Product.stock_total + quantity)
        )
