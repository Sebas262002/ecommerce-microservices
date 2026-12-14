"""
Configuración COMPARTIDA por todas las pruebas de api-gateway.
(pytest carga este archivo solo, antes que cualquier prueba.)

Las pruebas NO necesitan los microservicios prendidos: el cliente HTTP del gateway se conecta
a un "SERVICIO FALSO" (httpx.MockTransport) que anota cada petición que le llega y responde
lo que la prueba le diga. Es como un WireMock en memoria.
"""

import os
from collections.abc import Callable, Iterator

import httpx
import pytest

# ------------------------------------------------------------
# 1) Configuración de PRUEBA, ANTES de importar la app.
# ------------------------------------------------------------

SERVICE_URLS = {
    "USER_SERVICE_URL": "http://user-service.test",
    "PRODUCT_SERVICE_URL": "http://product-service.test",
    "PAYMENT_SERVICE_URL": "http://payment-service.test",
    "ORDER_SERVICE_URL": "http://order-service.test",
    "NOTIFICATION_SERVICE_URL": "http://notification-service.test",
}
os.environ.update({**SERVICE_URLS, "CORS_ORIGINS": "http://localhost:4200"})

# Recién ahora se importa la app (ya con la configuración de prueba).
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from app.proxy.forwarder import forwarder  # noqa: E402

# ------------------------------------------------------------
# 2) El servicio de destino FALSO
# ------------------------------------------------------------

Handler = Callable[[httpx.Request], httpx.Response]


class FakeUpstream:
    """
    'received' = las peticiones que el gateway reenvió.
    'handler'  = qué responder (por defecto: 200 con {"ok": true}).
    """

    def __init__(self) -> None:
        self.received: list[httpx.Request] = []
        self.handler: Handler = lambda request: httpx.Response(200, json={"ok": True})

    def __call__(self, request: httpx.Request) -> httpx.Response:
        request.read()  # guarda el cuerpo para poder revisarlo después
        self.received.append(request)
        return self.handler(request)

    @property
    def last(self) -> httpx.Request:
        return self.received[-1]


# ------------------------------------------------------------
# 3) Fixtures
# ------------------------------------------------------------


@pytest.fixture
def upstream(monkeypatch) -> FakeUpstream:
    """Conecta el cliente HTTP del gateway al servicio falso."""
    fake = FakeUpstream()
    # Se cambia SOLO el "transporte" (la red): el cliente conserva su configuración real
    # (timeout y la política que rechaza cookies).
    monkeypatch.setattr(forwarder._client, "_transport", httpx.MockTransport(fake))
    return fake


@pytest.fixture
def client(upstream) -> Iterator[TestClient]:
    """
    TestClient SIN "with" (no ejecuta el lifespan, que cerraría el cliente HTTP).
    raise_server_exceptions=False: si el gateway tiene un bug, queremos ver la respuesta 500
    que recibe el usuario, no la excepción.
    """
    yield TestClient(app, raise_server_exceptions=False)
