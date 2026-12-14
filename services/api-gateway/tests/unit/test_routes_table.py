"""
Pruebas de la tabla de rutas: ¿a qué microservicio va cada URL?
(Equivale a los "predicates" de Spring Cloud Gateway: Path=/api/v1/products/**.)
"""

import pytest

from app.proxy.routes_table import ROUTES, resolve_service


@pytest.mark.parametrize(
    ("path", "service"),
    [
        ("/api/v1/auth/login", "user-service"),
        ("/api/v1/users/me", "user-service"),
        ("/api/v1/admin/users", "user-service"),
        ("/api/v1/products", "product-service"),
        ("/api/v1/products/123", "product-service"),
        ("/api/v1/categories", "product-service"),
        ("/api/v1/admin/products", "product-service"),
        ("/api/v1/wallet/me/topup", "payment-service"),
        ("/api/v1/cart/items", "order-service"),
        ("/api/v1/orders/me", "order-service"),
        ("/api/v1/orders/statuses", "order-service"),
        ("/api/v1/admin/orders/1/status", "order-service"),
        ("/api/v1/admin/notifications", "notification-service"),
    ],
)
def test_each_path_goes_to_its_service(path, service):
    assert resolve_service(path) == service


@pytest.mark.parametrize(
    "path",
    [
        "/internal/users/1",  # las rutas internas NUNCA se publican
        "/internal/payments/charge",
        "/api/v1/productsXYZ",  # el prefijo debe ser exacto o terminar en "/"
        "/api/v1/admin",
        "/api/v1/no-existe",
        "/api/v2/products",
        "/",
    ],
)
def test_unpublished_paths(path):
    assert resolve_service(path) is None


def test_no_internal_route_is_published():
    """Seguridad: ningún prefijo de la tabla puede exponer /internal."""
    assert all(prefix.startswith("/api/v1/") for prefix, _ in ROUTES)
