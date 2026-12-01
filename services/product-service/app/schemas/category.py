import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, model_validator


class CategoryCreate(BaseModel):
    """Body de POST /categories (solo ADMIN)."""

    model_config = ConfigDict(str_strip_whitespace=True)  # "  Laptops " -> "Laptops"

    name: str = Field(min_length=2, max_length=100, examples=["Laptops"])
    description: str | None = Field(default=None, max_length=500, examples=["Portátiles y notebooks"])


class CategoryUpdate(BaseModel):
    """Body de PATCH /categories/{id}: solo los campos que quieras cambiar."""

    model_config = ConfigDict(str_strip_whitespace=True)

    name: str | None = Field(default=None, min_length=2, max_length=100)
    description: str | None = Field(default=None, max_length=500)

    @model_validator(mode="before")
    @classmethod
    def name_not_null(cls, data):
        # Puedes no enviar "name", pero si lo envías no puede ser null.
        if isinstance(data, dict) and "name" in data and data["name"] is None:
            raise ValueError("'name' no puede ser null")
        return data


class CategoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    description: str | None
    created_at: datetime
