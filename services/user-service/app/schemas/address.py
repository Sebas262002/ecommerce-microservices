import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, model_validator


class AddressCreate(BaseModel):
    """Body de POST /users/me/addresses."""

    # str_strip_whitespace: quita espacios al inicio y al final ("  Casa " -> "Casa").
    model_config = ConfigDict(str_strip_whitespace=True)

    label: str = Field(min_length=1, max_length=50, examples=["Casa"])
    street: str = Field(min_length=3, max_length=200, examples=["Av. Amazonas N24-123"])
    city: str = Field(min_length=2, max_length=100, examples=["Quito"])
    state: str | None = Field(default=None, max_length=100, examples=["Pichincha"])
    postal_code: str | None = Field(default=None, max_length=20, examples=["170150"])
    country: str = Field(min_length=2, max_length=100, examples=["Ecuador"])
    is_default: bool = False


class AddressUpdate(BaseModel):
    """
    Body de PATCH /users/me/addresses/{id}. Todos los campos son opcionales (actualización parcial).
    'is_default' NO se cambia aquí: para eso existe PATCH /{id}/default.
    """

    model_config = ConfigDict(str_strip_whitespace=True)

    label: str | None = Field(default=None, min_length=1, max_length=50)
    street: str | None = Field(default=None, min_length=3, max_length=200)
    city: str | None = Field(default=None, min_length=2, max_length=100)
    state: str | None = Field(default=None, max_length=100)
    postal_code: str | None = Field(default=None, max_length=20)
    country: str | None = Field(default=None, min_length=2, max_length=100)

    @model_validator(mode="before")
    @classmethod
    def required_fields_not_null(cls, data):
        # Puedes NO enviar 'city', pero si la envías no puede ser null (en la BD es obligatoria).
        if isinstance(data, dict):
            for field in ("label", "street", "city", "country"):
                if field in data and data[field] is None:
                    raise ValueError(f"'{field}' no puede ser null")
        return data


class AddressResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    label: str
    street: str
    city: str
    state: str | None
    postal_code: str | None
    country: str
    is_default: bool
    created_at: datetime
    updated_at: datetime
