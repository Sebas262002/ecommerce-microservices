import asyncio
import contextlib
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.endpoints import health
from app.api.v1.internal import stock as internal_stock
from app.api.v1.router import api_router
from app.core.config import settings
from app.core.exceptions import register_exception_handlers
from app.jobs import expire_reservations


@asynccontextmanager
async def lifespan(app: FastAPI):
    # AL ARRANCAR: inicia la tarea que libera reservas vencidas (cada minuto).
    task = asyncio.create_task(expire_reservations.run_forever())
    yield
    # AL APAGAR: detiene la tarea limpiamente.
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task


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
app.include_router(internal_stock.router, prefix="/internal", tags=["internal"])
