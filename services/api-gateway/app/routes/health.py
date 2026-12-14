import asyncio

import httpx
from fastapi import APIRouter
from fastapi.responses import JSONResponse

from app.core.config import settings

router = APIRouter(tags=["health"])


@router.get("/health", summary="¿El gateway está vivo?")
async def health():
    return {"status": "ok", "service": settings.app_name}


@router.get("/health/ready", summary="¿Están listos todos los microservicios?")
async def ready():
    async with httpx.AsyncClient(timeout=3) as client:

        async def check(name: str, url: str) -> tuple[str, str]:
            try:
                r = await client.get(f"{url}/health/ready")
                return name, "ok" if r.status_code == 200 else "error"
            except httpx.HTTPError:
                return name, "caido"

        results = dict(await asyncio.gather(*(check(n, u) for n, u in settings.services.items())))

    all_ok = all(v == "ok" for v in results.values())
    return JSONResponse(
        status_code=200 if all_ok else 503,
        content={"status": "ready" if all_ok else "degraded", "services": results},
    )
