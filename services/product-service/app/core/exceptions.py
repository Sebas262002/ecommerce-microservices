from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse


class AppException(Exception):
    """Base de todas las excepciones de negocio. Formato de error: {"error", "message"}."""

    status_code: int = status.HTTP_400_BAD_REQUEST
    error_code: str = "BAD_REQUEST"
    message: str = "Solicitud inválida"

    def __init__(self, message: str | None = None) -> None:
        if message:
            self.message = message
        super().__init__(self.message)


# ---------- Autenticación (mismos códigos que user-service) ----------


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


class InvalidServiceKeyError(AppException):
    status_code = status.HTTP_401_UNAUTHORIZED
    error_code = "INVALID_SERVICE_KEY"
    message = "Falta o es inválida la clave interna de servicio"


# ---------- Categorías ----------


class CategoryNotFoundError(AppException):
    status_code = status.HTTP_404_NOT_FOUND
    error_code = "CATEGORY_NOT_FOUND"
    message = "Categoría no encontrada"


class CategoryAlreadyExistsError(AppException):
    status_code = status.HTTP_409_CONFLICT
    error_code = "CATEGORY_ALREADY_EXISTS"
    message = "Ya existe una categoría con ese nombre"


class CategoryHasProductsError(AppException):
    status_code = status.HTTP_409_CONFLICT
    error_code = "CATEGORY_HAS_PRODUCTS"
    message = "No se puede borrar: la categoría tiene productos"


# ---------- Productos ----------


class ProductNotFoundError(AppException):
    status_code = status.HTTP_404_NOT_FOUND
    error_code = "PRODUCT_NOT_FOUND"
    message = "Producto no encontrado"


class ProductSkuAlreadyExistsError(AppException):
    status_code = status.HTTP_409_CONFLICT
    error_code = "PRODUCT_SKU_ALREADY_EXISTS"
    message = "Ya existe un producto con ese SKU"


class InvalidPriceRangeError(AppException):
    status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
    error_code = "INVALID_PRICE_RANGE"
    message = "min_price no puede ser mayor que max_price"


# ---------- Stock / reservas ----------


class InsufficientStockError(AppException):
    status_code = status.HTTP_409_CONFLICT
    error_code = "INSUFFICIENT_STOCK"
    message = "No hay stock suficiente"


class ReservationNotFoundError(AppException):
    status_code = status.HTTP_404_NOT_FOUND
    error_code = "RESERVATION_NOT_FOUND"
    message = "No existe una reserva para ese pedido"


class ReservationExpiredError(AppException):
    status_code = status.HTTP_409_CONFLICT
    error_code = "RESERVATION_EXPIRED"
    message = "La reserva venció o fue liberada: el stock ya no está apartado"


class ReservationConflictError(AppException):
    status_code = status.HTTP_409_CONFLICT
    error_code = "RESERVATION_CONFLICT"
    message = "Ya existe una reserva distinta para ese pedido"


# ---------- Manejadores ----------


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
        {
            "field": ".".join(str(p) for p in err["loc"] if p != "body") or "body",
            "message": err["msg"],
        }
        for err in exc.errors()
    ]
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        content=_error_body("VALIDATION_ERROR", "Datos inválidos", details),
    )


def register_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AppException, app_exception_handler)
    app.add_exception_handler(RequestValidationError, validation_exception_handler)
