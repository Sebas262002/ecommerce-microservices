ROUTES: list[tuple[str, str]] = [
    ("/api/v1/admin/notifications", "notification-service"),
    ("/api/v1/admin/products", "product-service"),
    ("/api/v1/admin/orders", "order-service"),
    ("/api/v1/admin/users", "user-service"),
    ("/api/v1/auth", "user-service"),
    ("/api/v1/users", "user-service"),
    ("/api/v1/categories", "product-service"),
    ("/api/v1/products", "product-service"),
    ("/api/v1/wallet", "payment-service"),
    ("/api/v1/cart", "order-service"),
    ("/api/v1/orders", "order-service"),
]


def resolve_service(path: str) -> str | None:
    """
    Devuelve a qué servicio va la ruta, o None si no está publicada.
    "/api/v1/products/123" -> "product-service"
    "/api/v1/productsXYZ"  -> None   (el prefijo debe terminar en "/" o ser exacto)
    "/internal/users/1"    -> None   (las rutas internas NUNCA se publican)
    """
    for prefix, service in ROUTES:
        if path == prefix or path.startswith(prefix + "/"):
            return service
    return None
