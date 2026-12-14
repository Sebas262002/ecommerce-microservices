import logging

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException


class AppException(Exception):
    """Base de todas las excepciones de negocio."""

    status_code: int = status.HTTP_400_BAD_REQUEST
    error_code: str = "BAD_REQUEST"
    message: str = "Solicitud inválida"

    def __init__(self, message: str | None = None) -> None:
        if message:
            self.message = message
        super().__init__(self.message)


class EmailAlreadyExistsError(AppException):
    status_code = status.HTTP_409_CONFLICT
    error_code = "EMAIL_ALREADY_EXISTS"
    message = "Ya existe un usuario registrado con ese email"


class InvalidCredentialsError(AppException):
    status_code = status.HTTP_401_UNAUTHORIZED
    error_code = "INVALID_CREDENTIALS"
    message = "Email o contraseña incorrectos"


class UserInactiveError(AppException):
    status_code = status.HTTP_403_FORBIDDEN
    error_code = "USER_INACTIVE"
    message = "El usuario está desactivado"


class AccountLockedError(AppException):
    status_code = status.HTTP_423_LOCKED
    error_code = "ACCOUNT_LOCKED"
    message = "Cuenta bloqueada por intentos fallidos. Intenta de nuevo más tarde."

    def __init__(self, minutes_left: int | None = None) -> None:
        if minutes_left is not None:
            unit = "minuto" if minutes_left == 1 else "minutos"
            super().__init__(
                "Cuenta bloqueada por intentos fallidos. "
                f"Intenta de nuevo en {minutes_left} {unit}."
            )
        else:
            super().__init__()


class NotAuthenticatedError(AppException):
    status_code = status.HTTP_401_UNAUTHORIZED
    error_code = "NOT_AUTHENTICATED"
    message = "Falta el token de acceso"


class InvalidTokenError(AppException):
    status_code = status.HTTP_401_UNAUTHORIZED
    error_code = "INVALID_TOKEN"
    message = "Token inválido"


class TokenExpiredError(AppException):
    status_code = status.HTTP_401_UNAUTHORIZED
    error_code = "TOKEN_EXPIRED"
    message = "El token expiró, inicia sesión de nuevo"


class ForbiddenError(AppException):
    status_code = status.HTTP_403_FORBIDDEN
    error_code = "FORBIDDEN"
    message = "No tienes permisos para realizar esta acción"


class UserNotFoundError(AppException):
    status_code = status.HTTP_404_NOT_FOUND
    error_code = "USER_NOT_FOUND"
    message = "Usuario no encontrado"


class InvalidServiceKeyError(AppException):
    status_code = status.HTTP_401_UNAUTHORIZED
    error_code = "INVALID_SERVICE_KEY"
    message = "Falta o es inválida la clave interna de servicio"


class AddressNotFoundError(AppException):
    status_code = status.HTTP_404_NOT_FOUND
    error_code = "ADDRESS_NOT_FOUND"
    message = "Dirección no encontrada"


class AddressLimitReachedError(AppException):
    status_code = status.HTTP_409_CONFLICT
    error_code = "ADDRESS_LIMIT_REACHED"
    message = "Alcanzaste el máximo de direcciones permitidas"


class CannotChangeOwnStatusError(AppException):
    status_code = status.HTTP_409_CONFLICT
    error_code = "CANNOT_CHANGE_OWN_STATUS"
    message = "No puedes activar ni desactivar tu propia cuenta"



def _error_body(error_code: str, message: str, details: list | None = None) -> dict:
    body: dict = {"error": error_code, "message": message}
    if details:
        body["details"] = details
    return body


async def app_exception_handler(_: Request, exc: AppException) -> JSONResponse:
    headers = None
    if exc.status_code == status.HTTP_401_UNAUTHORIZED:
        headers = {"WWW-Authenticate": "Bearer"}
    return JSONResponse(
        status_code=exc.status_code,
        content=_error_body(exc.error_code, exc.message),
        headers=headers,
    )


async def validation_exception_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
    details = [
        # JSON mal escrito: no hay un campo concreto, el problema es todo el cuerpo.
        {"field": "body", "message": "El cuerpo no es un JSON válido"}
        if err["type"] == "json_invalid"
        else {
            "field": ".".join(str(p) for p in err["loc"] if p != "body") or "body",
            "message": err["msg"].removeprefix("Value error, "),
        }
        for err in exc.errors()
    ]
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        content=_error_body("VALIDATION_ERROR", "Datos inválidos", details),
    )


logger = logging.getLogger("uvicorn.error")

_HTTP_ERRORS = {
    404: ("NOT_FOUND", "La ruta no existe"),
    405: ("METHOD_NOT_ALLOWED", "Método HTTP no permitido en esta ruta"),
}


async def http_exception_handler(_: Request, exc: StarletteHTTPException) -> JSONResponse:
    """404 de ruta inexistente, 405... con el MISMO formato que el resto de errores."""
    error_code, message = _HTTP_ERRORS.get(exc.status_code, ("HTTP_ERROR", str(exc.detail)))
    return JSONResponse(
        status_code=exc.status_code,
        content=_error_body(error_code, message),
        headers=getattr(exc, "headers", None),
    )


async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """
    Red de seguridad para errores INESPERADOS (bugs): como @ExceptionHandler(Exception.class)
    en un @ControllerAdvice de Spring.
      - En el LOG queda todo el detalle (traza completa) para que el desarrollador lo arregle.
      - Al CLIENTE solo le llega un mensaje genérico: nunca la traza ni detalles internos
        (nombres de tablas, rutas de archivos...), que ayudarían a un atacante.
    """
    logger.exception("Error inesperado en %s %s", request.method, request.url.path)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content=_error_body("INTERNAL_ERROR", "Ocurrió un error inesperado. Intenta de nuevo más tarde."),
    )


def register_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AppException, app_exception_handler)
    app.add_exception_handler(RequestValidationError, validation_exception_handler)
    app.add_exception_handler(StarletteHTTPException, http_exception_handler)
    app.add_exception_handler(Exception, unhandled_exception_handler)
