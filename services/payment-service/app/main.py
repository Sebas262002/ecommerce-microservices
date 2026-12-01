from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.endpoints import health
from app.api.v1.internal import payments as internal_payments
from app.api.v1.router import api_router
from app.core.config import settings
from app.core.exceptions import register_exception_handlers
from app.messaging.consumer import consumer


@asynccontextmanager
async def lifespan(app: FastAPI):
    # AL ARRANCAR: empieza a escuchar RabbitMQ en segundo plano (no bloquea la API).
    consumer.start()
    yield
    # AL APAGAR: deja de escuchar limpiamente.
    consumer.stop()


app = FastAPI(
    title=settings.app_name,
    version="1.0.0",
    lifespan=lifespan,
)

register_exception_handlers(app)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health.router)
app.include_router(api_router, prefix="/api/v1")

# Endpoints INTERNOS (solo microservicios, con X-Service-Key). Fuera de /api: el gateway no los expone.
app.include_router(internal_payments.router, prefix="/internal/payments", tags=["internal"])
