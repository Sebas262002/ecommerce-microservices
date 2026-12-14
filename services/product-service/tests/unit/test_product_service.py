"""
Pruebas de ProductService y CategoryService (reglas de negocio del catálogo).
Los repositorios se reemplazan por MagicMock.
"""

import uuid
from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from app.core.exceptions import (
    CategoryAlreadyExistsError,
    CategoryHasProductsError,
    CategoryNotFoundError,
    InvalidPriceRangeError,
    ProductNotFoundError,
    ProductSkuAlreadyExistsError,
)
from app.schemas.category import CategoryCreate, CategoryUpdate
from app.schemas.product import ProductCreate, ProductUpdate
from app.services.category_service import CategoryService
from app.services.product_service import ProductService
from tests.conftest import integrity_error, make_category, make_product


@pytest.fixture
def db() -> MagicMock:
    return MagicMock(name="db")


@pytest.fixture
def products_service(db) -> ProductService:
    service = ProductService(db)
    service.products = MagicMock(name="products")
    service.categories = MagicMock(name="categories")
    return service


@pytest.fixture
def categories_service(db) -> CategoryService:
    service = CategoryService(db)
    service.categories = MagicMock(name="categories")
    return service


def _new_product(**overrides) -> ProductCreate:
    data = {"sku": "lap-001", "name": "Laptop", "price": "899.99", "category_id": uuid.uuid4(), "stock_total": 5}
    data.update(overrides)
    return ProductCreate(**data)


# ---------- Listados ----------


def test_public_list_only_shows_active_and_trims_search(products_service):
    products_service.products.search.return_value = ([make_product()], 21)

    page = products_service.list_public(3, 10, None, None, None, "  mouse  ", "newest")

    kwargs = products_service.products.search.call_args.kwargs
    assert (kwargs["offset"], kwargs["only_active"], kwargs["text"]) == (20, True, "mouse")
    assert (page.total, page.pages, page.items[0].stock_available) == (21, 3, 20)


def test_public_list_rejects_inverted_price_range(products_service):
    with pytest.raises(InvalidPriceRangeError):
        products_service.list_public(1, 10, None, Decimal("100"), Decimal("50"), None, "newest")

    products_service.products.search.assert_not_called()


def test_public_list_empty(products_service):
    products_service.products.search.return_value = ([], 0)

    page = products_service.list_public(1, 10, None, Decimal("10"), Decimal("10"), None, "name")

    assert (page.items, page.pages) == ([], 0)


@pytest.mark.parametrize(
    ("status", "low_stock", "is_active", "below"),
    [(None, False, None, None), ("active", True, True, 5), ("inactive", False, False, None)],
)
def test_admin_list_filters(products_service, status, low_stock, is_active, below):
    products_service.products.search.return_value = ([make_product(is_active=False)], 1)

    page = products_service.list_admin(1, 10, None, None, status, low_stock, "newest")

    kwargs = products_service.products.search.call_args.kwargs
    assert (kwargs["only_active"], kwargs["is_active"], kwargs["low_stock_below"]) == (False, is_active, below)
    assert page.items[0].is_active is False  # el ADMIN sí ve los desactivados


# ---------- Ver ----------


def test_public_cannot_see_inactive_product(products_service):
    """Reglas 3 y 4: un producto desactivado "no existe" para el público, pero el ADMIN sí lo ve."""
    product = make_product(is_active=False)
    products_service.products.get_by_id.return_value = product

    with pytest.raises(ProductNotFoundError):
        products_service.get_public(product.id)
    assert products_service.get(product.id) is product


def test_get_missing_product(products_service):
    products_service.products.get_by_id.return_value = None

    with pytest.raises(ProductNotFoundError):
        products_service.get_public(uuid.uuid4())
    with pytest.raises(ProductNotFoundError):
        products_service.get(uuid.uuid4())


# ---------- Crear ----------


def test_create_product_with_sku_in_uppercase(products_service, db):
    products_service.categories.get_by_id.return_value = make_category()
    products_service.products.get_by_sku.return_value = None

    product = products_service.create(_new_product())

    assert (product.sku, product.price) == ("LAP-001", Decimal("899.99"))
    db.commit.assert_called_once()


def test_create_with_missing_category(products_service):
    products_service.categories.get_by_id.return_value = None

    with pytest.raises(CategoryNotFoundError):
        products_service.create(_new_product())


def test_create_with_repeated_sku(products_service):
    products_service.categories.get_by_id.return_value = make_category()
    products_service.products.get_by_sku.return_value = make_product()

    with pytest.raises(ProductSkuAlreadyExistsError):
        products_service.create(_new_product())


def test_create_race_on_sku(products_service, db):
    """Dos ADMIN crean el mismo SKU a la vez: el UNIQUE de la BD frena al segundo."""
    products_service.categories.get_by_id.return_value = make_category()
    products_service.products.get_by_sku.return_value = None
    db.commit.side_effect = integrity_error()

    with pytest.raises(ProductSkuAlreadyExistsError):
        products_service.create(_new_product())

    db.rollback.assert_called_once()


# ---------- Editar, desactivar, reponer ----------


def test_update_only_changes_sent_fields(products_service, db):
    product = make_product(name="Mouse", price=Decimal("10.00"))
    products_service.products.get_by_id.return_value = product

    products_service.update(product.id, ProductUpdate(price="12.50"))

    assert (product.name, product.price) == ("Mouse", Decimal("12.50"))
    db.commit.assert_called_once()


def test_update_to_missing_category(products_service, db):
    product = make_product()
    products_service.products.get_by_id.return_value = product
    products_service.categories.get_by_id.return_value = None

    with pytest.raises(CategoryNotFoundError):
        products_service.update(product.id, ProductUpdate(category_id=uuid.uuid4()))

    db.commit.assert_not_called()


def test_deactivate_is_a_soft_delete(products_service, db):
    product = make_product()
    products_service.products.get_by_id.return_value = product

    products_service.deactivate(product.id)

    assert product.is_active is False  # no se borra: los pedidos viejos lo siguen necesitando
    db.commit.assert_called_once()


def test_restock_adds_inside_the_database(products_service, db):
    product = make_product()
    products_service.products.get_by_id.return_value = product

    products_service.restock(product.id, 15)

    products_service.products.add_stock.assert_called_once_with(product.id, 15)
    db.refresh.assert_called_once_with(product)


# ---------- Categorías ----------


def test_list_and_get_category(categories_service):
    category = make_category()
    categories_service.categories.list_all.return_value = [category]
    categories_service.categories.get_by_id.return_value = category

    assert categories_service.list_all() == [category]
    assert categories_service.get(category.id) is category


def test_get_missing_category(categories_service):
    categories_service.categories.get_by_id.return_value = None

    with pytest.raises(CategoryNotFoundError):
        categories_service.get(uuid.uuid4())


def test_create_category(categories_service, db):
    categories_service.categories.get_by_name.return_value = None

    category = categories_service.create(CategoryCreate(name="  Laptops  "))

    assert category.name == "Laptops"  # se quitan los espacios
    db.commit.assert_called_once()


def test_create_repeated_category(categories_service):
    categories_service.categories.get_by_name.return_value = make_category(name="laptops")

    with pytest.raises(CategoryAlreadyExistsError):
        categories_service.create(CategoryCreate(name="Laptops"))


def test_create_category_race(categories_service, db):
    categories_service.categories.get_by_name.return_value = None
    db.commit.side_effect = integrity_error()

    with pytest.raises(CategoryAlreadyExistsError):
        categories_service.create(CategoryCreate(name="Laptops"))

    db.rollback.assert_called_once()


def test_rename_category(categories_service):
    category = make_category(name="Laptop")
    categories_service.categories.get_by_id.return_value = category
    categories_service.categories.get_by_name.return_value = category  # "laptops" = ella misma

    categories_service.update(category.id, CategoryUpdate(name="Laptops"))

    assert category.name == "Laptops"


def test_rename_category_to_existing_name(categories_service, db):
    category = make_category(name="Laptop")
    categories_service.categories.get_by_id.return_value = category
    categories_service.categories.get_by_name.return_value = make_category(name="Celulares")

    with pytest.raises(CategoryAlreadyExistsError):
        categories_service.update(category.id, CategoryUpdate(name="Celulares"))

    db.commit.assert_not_called()


def test_update_category_race(categories_service, db):
    categories_service.categories.get_by_id.return_value = make_category()
    db.commit.side_effect = integrity_error()

    with pytest.raises(CategoryAlreadyExistsError):
        categories_service.update(uuid.uuid4(), CategoryUpdate(description="Nueva"))


def test_cannot_delete_category_with_products(categories_service):
    categories_service.categories.get_by_id.return_value = make_category()
    categories_service.categories.count_products.return_value = 3

    with pytest.raises(CategoryHasProductsError):
        categories_service.delete(uuid.uuid4())

    categories_service.categories.delete.assert_not_called()


def test_delete_empty_category(categories_service, db):
    category = make_category()
    categories_service.categories.get_by_id.return_value = category
    categories_service.categories.count_products.return_value = 0

    categories_service.delete(category.id)

    categories_service.categories.delete.assert_called_once_with(category)
    db.commit.assert_called_once()
