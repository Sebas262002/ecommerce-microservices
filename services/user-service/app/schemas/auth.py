from datetime import datetime

from pydantic import BaseModel, EmailStr, Field

from app.schemas.user import UserResponse


class RegisterRequest(BaseModel):
    """Body de POST /api/v1/auth/register."""

    email: EmailStr
    password: str = Field(min_length=8, max_length=72)
    full_name: str = Field(min_length=2, max_length=150)
    phone: str | None = Field(default=None, max_length=30)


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
