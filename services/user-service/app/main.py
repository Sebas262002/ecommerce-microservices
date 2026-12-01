from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.endpoints import health
from app.api.v1.internal import users as internal_users
from app.api.v1.router import api_router
from app.core.config import settings
from app.core.exceptions import register_exception_handlers
from app.db.seed import seed_first_admin


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Lo que va ANTES del yield se ejecuta al ARRANCAR el servidor.
    seed_first_admin()
    yield
    # Lo que va DESPUÉS del yield se ejecuta al APAGAR el servidor (por ahora nada).


app = FastAPI(
    title=settings.app_name,
    version="1.0.0",
    lifespan=lifespan,
)

register_exception_handlers(app)

# CORS: permite que Angular (localhost:4200) llame a esta API desde el navegador.
# Sin esto, el navegador bloquea la petición (Postman no, porque no es un navegador).
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],   # incluye "Authorization" (el header del JWT)
)

app.include_router(health.router)

app.include_router(api_router, prefix="/api/v1")

# Endpoints INTERNOS (solo microservicios, con X-Service-Key). Van fuera de /api/v1
# para que el api-gateway, que solo publica /api/**, nunca los exponga.
app.include_router(internal_users.router, prefix="/internal/users", tags=["internal"])
