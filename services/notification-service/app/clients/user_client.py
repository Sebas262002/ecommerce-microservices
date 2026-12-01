import uuid
from typing import Any

from app.clients.base_client import DownstreamError, ServiceClient
from app.core.config import settings


class UserClient:
    def __init__(self) -> None:
        self._client = ServiceClient("user-service", settings.user_service_url)

    def get_user(self, user_id: uuid.UUID) -> dict[str, Any] | None:
        """Email y nombre de un cliente. None si ya no existe."""
        try:
            return self._client.request("GET", f"/internal/users/{user_id}").json()
        except DownstreamError as e:
            if e.status_code == 404:
                return None
            raise

    def list_admins(self) -> list[dict[str, Any]]:
        """Todos los ADMIN activos (para el aviso de stock bajo)."""
        return self._client.request("GET", "/internal/users/admins").json()

    def close(self) -> None:
        self._client.close()


user_client = UserClient()
