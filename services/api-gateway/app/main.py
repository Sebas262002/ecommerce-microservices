import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings
from app.core.exceptions import error_response
from app.middleware.request_id import RequestIdMiddleware
from app.proxy.forwarder import forwarder
from app.routes import health, proxy

logger = logging.getLogger("uvicorn.error")


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield
    await forwarder.close()


app = FastAPI(
    title=settings.app_name,
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(RequestIdMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Request-ID"],
)

app.include_router(health.router)
app.include_router(proxy.router)


@app.exception_handler(404)
async def not_found(request: Request, _exc):
    """Cualquier ruta que no sea /api/v1/... o /health (por ejemplo /internal/...) -> 404 uniforme."""
    return error_response(request, 404, "NOT_FOUND", "La ruta no existe")


@app.exception_handler(405)
async def method_not_allowed(request: Request, _exc):
    """Por ejemplo DELETE /health -> 405 con el formato uniforme."""
    return error_response(request, 405, "METHOD_NOT_ALLOWED", "Método HTTP no permitido en esta ruta")


@app.exception_handler(Exception)
async def unhandled(request: Request, _exc: Exception):
    """
    Bug inesperado DENTRO del gateway: el detalle va al log (con el request_id para buscarlo),
    y al cliente solo un mensaje genérico, nunca la traza.
    """
    request_id = getattr(request.state, "request_id", "-")
    logger.exception("[%s] Error inesperado en %s %s", request_id, request.method, request.url.path)
    return error_response(request, 500, "INTERNAL_ERROR", "Ocurrió un error inesperado. Intenta de nuevo más tarde.")
