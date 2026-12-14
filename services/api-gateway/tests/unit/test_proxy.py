"""
Pruebas del reenvío (proxy): que cada petición llegue COMPLETA al servicio correcto,
que la respuesta vuelva igual al front, y qué pasa cuando un servicio está caído.
"""

import uuid

import httpx
import pytest

from app.routes import health

# ---------- Reenvío de la petición ----------


def test_forwards_method_path_query_and_body(client, upstream):
    response = client.post(
        "/api/v1/cart/items?x=1&x=2",
        json={"product_id": "abc", "quantity": 2},
        headers={"Authorization": "Bearer token-del-cliente"},
    )

    assert response.status_code == 200
    sent = upstream.last
    assert sent.method == "POST"
    assert str(sent.url) == "http://order-service.test/api/v1/cart/items?x=1&x=2"  # parámetros repetidos OK
    assert sent.content == b'{"product_id":"abc","quantity":2}'
    assert sent.headers["Authorization"] == "Bearer token-del-cliente"  # el token llega tal cual


@pytest.mark.parametrize(
    ("path", "host"),
    [
        ("/api/v1/auth/login", "user-service.test"),
        ("/api/v1/products", "product-service.test"),
        ("/api/v1/wallet/me", "payment-service.test"),
        ("/api/v1/orders/me", "order-service.test"),
        ("/api/v1/admin/notifications", "notification-service.test"),
    ],
)
def test_each_route_reaches_its_service(client, upstream, path, host):
    client.get(path)

    assert upstream.last.url.host == host


def test_cookie_with_the_session_is_forwarded(client, upstream):
    """El JWT viaja en una cookie HttpOnly: el gateway debe pasarla al servicio."""
    client.get("/api/v1/users/me", headers={"Cookie": "access_token=abc"})

    assert upstream.last.headers["Cookie"] == "access_token=abc"


def test_adds_tracing_headers_and_drops_dangerous_ones(client, upstream):
    client.get("/api/v1/products", headers={"Origin": "http://localhost:4200", "X-Request-ID": "abc-123"})

    sent = upstream.last.headers
    assert sent["X-Request-ID"] == "abc-123"  # el mismo id en todos los servicios (trazabilidad)
    assert sent["X-Forwarded-Proto"] == "http"
    assert sent["X-Forwarded-Host"] == "testserver"
    assert "X-Forwarded-For" in sent
    assert "Origin" not in sent  # el CORS lo resuelve el gateway, no cada servicio


def test_client_cannot_inject_tracing_headers(client, upstream):
    """
    Seguridad: un request_id inválido NO llega a los logs de los servicios
    (se reemplaza por uno nuevo), y el cliente no puede inventarse su IP con X-Forwarded-For.
    """
    client.get("/api/v1/products", headers={"X-Request-ID": "<script>", "X-Forwarded-For": "1.2.3.4"})

    sent = upstream.last.headers
    assert str(uuid.UUID(sent["X-Request-ID"])) == sent["X-Request-ID"]  # uno solo, y válido
    assert "1.2.3.4" not in sent["X-Forwarded-For"]


# ---------- La respuesta vuelve al front ----------


def test_status_and_body_come_back_unchanged(client, upstream):
    upstream.handler = lambda r: httpx.Response(402, json={"error": "INSUFFICIENT_FUNDS", "message": "Sin saldo"})

    response = client.post("/api/v1/orders/checkout")

    assert response.status_code == 402
    assert response.json() == {"error": "INSUFFICIENT_FUNDS", "message": "Sin saldo"}


def test_login_cookie_reaches_the_browser(client, upstream):
    upstream.handler = lambda r: httpx.Response(
        200, json={}, headers={"Set-Cookie": "access_token=nuevo; HttpOnly; Path=/"}
    )

    response = client.post("/api/v1/auth/login", json={})

    assert "access_token=nuevo" in response.headers["set-cookie"]


def test_gateway_does_not_keep_cookies_between_users(client, upstream):
    """
    Seguridad: el cliente HTTP del gateway es COMPARTIDO por todos los usuarios.
    Si guardara la cookie de login de Ana, se la mandaría al siguiente usuario.
    """
    upstream.handler = lambda r: httpx.Response(200, headers={"Set-Cookie": "access_token=de-ana; Path=/"})
    client.post("/api/v1/auth/login", json={})
    client.cookies.clear()  # el navegador de OTRO usuario, sin cookies

    client.get("/api/v1/users/me")

    assert "Cookie" not in upstream.last.headers


def test_internal_response_headers_are_removed(client, upstream):
    upstream.handler = lambda r: httpx.Response(
        200,
        json={},
        headers={"Server": "uvicorn", "Access-Control-Allow-Origin": "*", "X-Custom": "si"},
    )

    response = client.get("/api/v1/products", headers={"Origin": "http://localhost:4200"})

    assert response.headers["X-Custom"] == "si"
    assert "server" not in response.headers  # no revelamos qué servidor hay detrás
    # CORS: solo el del gateway (el origen del front), nunca el "*" del servicio
    assert response.headers["access-control-allow-origin"] == "http://localhost:4200"


# ---------- Servicio caído ----------


@pytest.mark.parametrize(
    ("error", "message"),
    [
        (httpx.ReadTimeout("lento"), "order-service no respondió a tiempo"),
        (httpx.ConnectError("apagado"), "order-service no está disponible"),
    ],
)
def test_service_down_is_503_with_standard_format(client, upstream, error, message):
    def handler(request):
        raise error

    upstream.handler = handler

    response = client.get("/api/v1/orders/me", headers={"X-Request-ID": "req-1"})

    assert response.status_code == 503
    assert response.json() == {"error": "SERVICE_UNAVAILABLE", "message": message, "request_id": "req-1"}


def test_unexpected_bug_is_500_without_details(client, upstream):
    def handler(request):
        raise ValueError("detalle interno secreto")

    upstream.handler = handler

    response = client.get("/api/v1/products")

    assert response.status_code == 500
    body = response.json()
    assert body["error"] == "INTERNAL_ERROR"
    assert "secreto" not in response.text  # nunca se filtra el detalle al cliente


# ---------- Rutas que no existen ----------


@pytest.mark.parametrize("path", ["/api/v1/no-existe", "/api/v1/productsXYZ", "/internal/users/1", "/otra/cosa"])
def test_unknown_or_internal_routes_are_404(client, upstream, path):
    response = client.get(path)

    assert response.status_code == 404
    assert (response.json()["error"], response.json()["message"]) == ("NOT_FOUND", "La ruta no existe")
    assert upstream.received == []  # NO se reenvió nada


def test_wrong_method_is_405(client):
    response = client.delete("/health")

    assert (response.status_code, response.json()["error"]) == (405, "METHOD_NOT_ALLOWED")


# ---------- X-Request-ID ----------


def test_valid_request_id_is_kept(client):
    response = client.get("/health", headers={"X-Request-ID": "mi-id-123"})

    assert response.headers["X-Request-ID"] == "mi-id-123"


@pytest.mark.parametrize("bad", ["con espacios", "x" * 65, "<script>", ""])
def test_invalid_request_id_is_replaced(client, bad):
    """Seguridad: no se acepta cualquier texto (evita inyectar basura en los logs)."""
    response = client.get("/health", headers={"X-Request-ID": bad})

    assert str(uuid.UUID(response.headers["X-Request-ID"])) == response.headers["X-Request-ID"]


# ---------- CORS ----------


def test_cors_preflight_from_the_front(client):
    response = client.options(
        "/api/v1/products",
        headers={"Origin": "http://localhost:4200", "Access-Control-Request-Method": "POST"},
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:4200"
    assert response.headers["access-control-allow-credentials"] == "true"


def test_cors_rejects_other_origins(client):
    response = client.options(
        "/api/v1/products",
        headers={"Origin": "http://sitio-malicioso.com", "Access-Control-Request-Method": "POST"},
    )

    assert "access-control-allow-origin" not in response.headers


# ---------- Health ----------


def test_health(client):
    assert client.get("/health").json() == {"status": "ok", "service": "api-gateway"}


@pytest.fixture
def services_health(monkeypatch):
    """Respuesta de /health/ready de cada servicio: 'ok', 'error' o 'caido'."""
    states = dict.fromkeys(("user", "product", "payment", "order", "notification"), "ok")
    real_client = httpx.AsyncClient

    def handler(request: httpx.Request) -> httpx.Response:
        state = states[request.url.host.removesuffix("-service.test")]
        if state == "caido":
            raise httpx.ConnectError("apagado")
        return httpx.Response(200 if state == "ok" else 503)

    def fake_client(timeout):
        return real_client(timeout=timeout, transport=httpx.MockTransport(handler))

    monkeypatch.setattr(health.httpx, "AsyncClient", fake_client)
    return states


def test_ready_when_everything_is_up(client, services_health):
    response = client.get("/health/ready")

    assert response.status_code == 200
    assert response.json()["status"] == "ready"
    assert set(response.json()["services"].values()) == {"ok"}


def test_ready_reports_which_service_is_down(client, services_health):
    services_health["payment"] = "caido"
    services_health["order"] = "error"

    response = client.get("/health/ready")

    assert response.status_code == 503
    body = response.json()
    assert body["status"] == "degraded"
    assert (body["services"]["payment-service"], body["services"]["order-service"]) == ("caido", "error")
    assert body["services"]["user-service"] == "ok"
