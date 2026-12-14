import logging
from http.cookiejar import CookieJar, DefaultCookiePolicy

import httpx
from fastapi import Request
from fastapi.responses import Response

from app.core.config import settings
from app.core.exceptions import error_response
from app.middleware.request_id import REQUEST_ID_HEADER

logger = logging.getLogger("uvicorn.error")

REQUEST_HEADERS_TO_DROP = {
    "host", "connection", "keep-alive", "content-length", "transfer-encoding",
    "te", "trailer", "upgrade", "proxy-connection", "origin",
    # Las pone el GATEWAY (abajo). Si se copiaran las del cliente, llegarían duplicadas
    # ("abc, abc") y un cliente podría colar un request_id inválido en los logs o inventarse su IP.
    "x-request-id", "x-forwarded-for", "x-forwarded-proto", "x-forwarded-host",
}
RESPONSE_HEADERS_TO_DROP = {
    "connection", "keep-alive", "content-length", "transfer-encoding", "content-encoding",
    "server", "date",
}


class _RejectAllCookies(DefaultCookiePolicy):
    """Política que NO acepta ni envía ninguna cookie."""

    def set_ok(self, cookie, request) -> bool:  # noqa: ANN001
        return False

    def return_ok(self, cookie, request) -> bool:  # noqa: ANN001
        return False


class Forwarder:
    def __init__(self) -> None:
        self._client = httpx.AsyncClient(
            timeout=settings.http_timeout_seconds,
            cookies=CookieJar(policy=_RejectAllCookies()),
        )

    async def forward(self, request: Request, service: str) -> Response:
        base_url = settings.services[service]
        url = f"{base_url}{request.url.path}"

        headers = {
            k: v for k, v in request.headers.items() if k.lower() not in REQUEST_HEADERS_TO_DROP
        }
        headers[REQUEST_ID_HEADER] = request.state.request_id
        headers["X-Forwarded-For"] = request.client.host if request.client else ""
        headers["X-Forwarded-Proto"] = request.url.scheme
        headers["X-Forwarded-Host"] = request.headers.get("host", "")

        try:
            upstream = await self._client.request(
                request.method,
                url,
                params=request.query_params.multi_items(),
                headers=headers,
                content=await request.body(),
            )
        except httpx.TimeoutException:
            logger.warning("[%s] %s no respondió a tiempo", request.state.request_id, service)
            return error_response(request, 503, "SERVICE_UNAVAILABLE", f"{service} no respondió a tiempo")
        except httpx.TransportError:
            logger.warning("[%s] %s no está disponible", request.state.request_id, service)
            return error_response(request, 503, "SERVICE_UNAVAILABLE", f"{service} no está disponible")

        response = Response(content=upstream.content, status_code=upstream.status_code)
        for name, value in upstream.headers.multi_items():
            lower = name.lower()
            if lower in RESPONSE_HEADERS_TO_DROP or lower.startswith("access-control-"):
                continue
            response.headers.append(name, value)
        return response

    async def close(self) -> None:
        await self._client.aclose()


forwarder = Forwarder()
