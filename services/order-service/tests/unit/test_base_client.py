"""
Pruebas del cliente HTTP base (cómo se traducen las respuestas de los otros servicios).
httpx.MockTransport responde en memoria: no hay red ni servicios reales (como MockRestServiceServer).
"""

import httpx
import pytest

from app.clients.base_client import DownstreamError, ServiceClient
from app.core.exceptions import ServiceUnavailableError


def _client(handler) -> ServiceClient:
    client = ServiceClient("product-service", "http://product-service.test")
    client._http = httpx.Client(
        base_url="http://product-service.test",
        transport=httpx.MockTransport(handler),
        headers=client._http.headers,  # conserva la X-Service-Key real del cliente
    )
    return client


def test_ok_response_sends_the_service_key():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["key"] = request.headers.get("X-Service-Key")
        return httpx.Response(200, json={"ok": True})

    response = _client(handler).request("GET", "/internal/ping")

    assert response.json() == {"ok": True}
    assert seen["key"] == "clave-interna-de-prueba"


@pytest.mark.parametrize(
    "error",
    [httpx.ReadTimeout("lento"), httpx.ConnectError("apagado")],
)
def test_timeout_or_service_down_is_503(error):
    def handler(request):
        raise error

    with pytest.raises(ServiceUnavailableError):
        _client(handler).request("GET", "/internal/ping")


def test_5xx_is_503():
    with pytest.raises(ServiceUnavailableError, match="error interno"):
        _client(lambda r: httpx.Response(500)).request("GET", "/x")


def test_4xx_becomes_downstream_error_with_code_and_message():
    def handler(request):
        return httpx.Response(409, json={"error": "NOT_ENOUGH_STOCK", "message": "Sin stock"})

    with pytest.raises(DownstreamError) as exc:
        _client(handler).request("POST", "/internal/stock/reservations")

    assert (exc.value.status_code, exc.value.error_code, exc.value.message) == (409, "NOT_ENOUGH_STOCK", "Sin stock")


@pytest.mark.parametrize("body", ["texto plano", "[1, 2]"])
def test_4xx_without_standard_json_body(body):
    with pytest.raises(DownstreamError) as exc:
        _client(lambda r: httpx.Response(400, text=body)).request("GET", "/x")

    assert exc.value.error_code == "ERROR"
    assert exc.value.message == body
