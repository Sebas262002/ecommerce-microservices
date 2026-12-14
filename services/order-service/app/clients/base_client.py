"""
Cliente HTTP base para hablar con los OTROS microservicios (por sus endpoints /internal).
Equivale a un RestTemplate / WebClient configurado de Spring (o a la base de un @FeignClient).

Hace el trabajo común de todas las llamadas:
  - Manda la "X-Service-Key" (la clave compartida entre microservicios).
  - TIMEOUT (RNF-03): si el otro servicio no responde a tiempo -> ServiceUnavailableError (503).
  - Si el otro servicio está APAGADO o responde 5xx            -> ServiceUnavailableError (503).
  - Si responde 4xx (error de negocio: sin stock, sin saldo...) -> DownstreamError,
    para que quien llamó decida qué hacer (por ejemplo, la Saga).
"""

import logging
from typing import Any

import httpx

from app.core.config import settings
from app.core.exceptions import ServiceUnavailableError

logger = logging.getLogger("uvicorn.error")


class DownstreamError(Exception):
    """El otro servicio respondió, pero con un error de negocio (4xx)."""

    def __init__(self, service: str, status_code: int, error_code: str, message: str) -> None:
        self.service = service
        self.status_code = status_code
        self.error_code = error_code
        self.message = message
        super().__init__(f"{service} -> {status_code} {error_code}: {message}")


class ServiceClient:
    def __init__(self, name: str, base_url: str) -> None:
        self.name = name
        # Un solo httpx.Client por servicio: reutiliza las conexiones (connection pooling).
        self._http = httpx.Client(
            base_url=base_url,
            timeout=settings.http_timeout_seconds,
            headers={"X-Service-Key": settings.internal_api_key},
        )

    def request(self, method: str, path: str, json: Any = None) -> httpx.Response:
        """Hace la llamada. Devuelve la respuesta si es 2xx; si no, lanza la excepción adecuada."""
        try:
            response = self._http.request(method, path, json=json)
        except httpx.TimeoutException:
            logger.warning("%s no respondió a tiempo (%s %s)", self.name, method, path)
            raise ServiceUnavailableError(f"{self.name} no respondió a tiempo") from None
        except httpx.TransportError:
            # Apagado, puerto cerrado, red caída...
            logger.warning("%s no está disponible (%s %s)", self.name, method, path)
            raise ServiceUnavailableError(f"{self.name} no está disponible") from None

        if response.status_code >= 500:
            logger.warning("%s respondió %s (%s %s)", self.name, response.status_code, method, path)
            raise ServiceUnavailableError(f"{self.name} tuvo un error interno")

        if response.status_code >= 400:
            body = _safe_json(response)
            raise DownstreamError(
                self.name,
                response.status_code,
                body.get("error", "ERROR"),
                body.get("message", response.text[:200]),
            )
        return response

    def close(self) -> None:
        self._http.close()


def _safe_json(response: httpx.Response) -> dict:
    try:
        data = response.json()
        return data if isinstance(data, dict) else {}
    except ValueError:
        return {}
