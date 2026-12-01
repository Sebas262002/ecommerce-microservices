import uuid

from pydantic import BaseModel, ConfigDict

from app.schemas.address import AddressResponse


class InternalUserResponse(BaseModel):
    """
    Lo que user-service le cuenta a OTRO microservicio (por ejemplo order-service)
    sobre un cliente: si existe, si está activo y a dónde enviarle el pedido.
    """

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    full_name: str
    phone: str | None
    role: str
    is_active: bool
    default_address: AddressResponse | None  # None = el cliente aún no tiene dirección


class InternalContactResponse(BaseModel):
    """Datos mínimos para escribirle a alguien (lo usa notification-service)."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    full_name: str
