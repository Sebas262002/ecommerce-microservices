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


# ---------- Otros microservicios (clients/) ----------


class ServiceUnavailableError(AppException):
    """RNF-03: el servicio destino no respondió a tiempo, está apagado o falló (5xx)."""

    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    error_code = "SERVICE_UNAVAILABLE"
    message = "Un servicio necesario no está disponible. Intenta de nuevo en unos minutos."


# ---------- Carrito ----------


class ProductNotAvailableError(AppException):
    status_code = status.HTTP_404_NOT_FOUND
    error_code = "PRODUCT_NOT_AVAILABLE"
    message = "El producto no existe o no está a la venta"


class NotEnoughStockError(AppException):
    status_code = status.HTTP_409_CONFLICT
    error_code = "NOT_ENOUGH_STOCK"
    message = "No hay stock suficiente"


class CartLimitExceededError(AppException):
    status_code = status.HTTP_409_CONFLICT
    error_code = "CART_LIMIT_EXCEEDED"
    message = "Superaste el máximo de unidades por producto"


class CartItemNotFoundError(AppException):
    status_code = status.HTTP_404_NOT_FOUND
    error_code = "CART_ITEM_NOT_FOUND"
    message = "Ese producto no está en tu carrito"


# ---------- Confirmar compra (Saga) ----------


class CartEmptyError(AppException):
    status_code = status.HTTP_409_CONFLICT
    error_code = "CART_EMPTY"
    message = "Tu carrito está vacío"


class CustomerInactiveError(AppException):
    status_code = status.HTTP_403_FORBIDDEN
    error_code = "CUSTOMER_INACTIVE"
    message = "Tu cuenta está desactivada: no puedes hacer pedidos"


class AddressRequiredError(AppException):
    status_code = status.HTTP_409_CONFLICT
    error_code = "ADDRESS_REQUIRED"
    message = "Agrega una dirección de envío principal antes de comprar"


class CheckoutInProgressError(AppException):
    status_code = status.HTTP_409_CONFLICT
    error_code = "CHECKOUT_IN_PROGRESS"
    message = "Ya se está procesando una compra tuya. Espera unos segundos."


class OrderRejectedError(AppException):
    """
    El pedido se creó, pero la Saga lo RECHAZÓ (sin stock, sin saldo, servicio caído...).
    El código HTTP depende del motivo (409, 402 o 503), por eso se pasa al crearla.
    """

    error_code = "ORDER_REJECTED"

    def __init__(self, status_code: int, error_code: str, message: str) -> None:
        self.status_code = status_code
        self.error_code = error_code
        super().__init__(message)


# ---------- Pedidos ----------


class OrderNotFoundError(AppException):
    status_code = status.HTTP_404_NOT_FOUND
    error_code = "ORDER_NOT_FOUND"
    message = "Pedido no encontrado"


class OrderNotCancellableError(AppException):
    status_code = status.HTTP_409_CONFLICT
    error_code = "ORDER_NOT_CANCELLABLE"
    message = "Este pedido ya no se puede cancelar"


class InvalidStatusTransitionError(AppException):
    status_code = status.HTTP_409_CONFLICT
    error_code = "INVALID_STATUS_TRANSITION"
    message = "No se puede cambiar el pedido a ese estado"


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
