import re
from datetime import datetime

from pydantic import BaseModel, EmailStr, Field, field_validator

from app.schemas.user import UserResponse

PASSWORD_RULES: list[tuple[str, str]] = [
    (r"[A-Z]", "una mayúscula"),
    (r"[a-z]", "una minúscula"),
    (r"\d", "un número"),
    (r"[^A-Za-z0-9]", "un carácter especial (!@#$%&*...)"),
]


class RegisterRequest(BaseModel):
    """Body de POST /api/v1/auth/register."""

    email: EmailStr
    password: str = Field(min_length=8, max_length=72)
    full_name: str = Field(min_length=2, max_length=150)
    phone: str | None = Field(default=None, max_length=30)

    @field_validator("password")
    @classmethod
    def strong_password(cls, value: str) -> str:
        """
        La regla de VERDAD está aquí, en el backend: aunque alguien se salte el front
        (por ejemplo, llamando a la API con Postman), no puede crear una contraseña débil.
        """
        missing = [label for pattern, label in PASSWORD_RULES if not re.search(pattern, value)]
        if missing:
            raise ValueError("La contraseña debe tener al menos " + ", ".join(missing))
        return value


class LoginRequest(BaseModel):
    """Body de POST /api/v1/auth/login."""

    email: EmailStr
    password: str


class TokenResponse(BaseModel):
    """Respuesta del login."""

    access_token: str
    token_type: str = "bearer"
    expires_in: int


class SessionResponse(BaseModel):
    """
    Respuesta de /auth/session y /auth/renew.
    NO incluye el token: Angular no lo necesita (viaja en la cookie HttpOnly).
    Solo le dice quién es el usuario y cuándo vence la sesión (para el aviso de los 28 min).
    """

    user: UserResponse
    expires_at: datetime
