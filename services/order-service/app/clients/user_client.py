"""Cliente de user-service: ¿el cliente existe, está activo y cuál es su dirección? (Saga paso 1)"""

import uuid
from typing import Any

from app.clients.base_client import DownstreamError, ServiceClient
from app.core.config import settings


class UserClient:
    def __init__(self) -> None:
        self._client = ServiceClient("user-service", settings.user_service_url)

    def get_user(self, user_id: uuid.UUID) -> dict[str, Any] | None:
        """GET /internal/users/{id}. Devuelve el usuario con su dirección principal, o None si no existe."""
        try:
            return self._client.request("GET", f"/internal/users/{user_id}").json()
        except DownstreamError as e:
            if e.status_code == 404:
                return None
            raise

    def close(self) -> None:
        self._client.close()


user_client = UserClient()
