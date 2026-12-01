"""
Manejo de la cookie de sesión.

El JWT se guarda en una cookie HttpOnly:
  - HttpOnly  -> JavaScript NO puede leerla (un ataque XSS no puede robar el token).
  - SameSite  -> el navegador solo la envía desde tu propio sitio (protege contra CSRF).
  - Secure    -> solo viaja por HTTPS (se activa en producción con COOKIE_SECURE=true).
"""

from fastapi import Response

from app.core.config import settings


def set_auth_cookie(response: Response, token: str) -> None:
    # SIN max_age = "cookie de SESIÓN": vive solo en la memoria del navegador,
    # nunca se escribe en el disco y desaparece al cerrar el navegador.
    # Los 30 minutos los sigue controlando el token (su "exp"): pasado ese tiempo -> 401.
    response.set_cookie(
        key=settings.cookie_name,
        value=token,
        httponly=True,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
        path="/",
    )


def clear_auth_cookie(response: Response) -> None:
    response.delete_cookie(
        key=settings.cookie_name,
        httponly=True,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
        path="/",
    )
