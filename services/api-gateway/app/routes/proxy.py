from fastapi import APIRouter, Request

from app.core.exceptions import error_response
from app.proxy.forwarder import forwarder
from app.proxy.routes_table import resolve_service

router = APIRouter()

METHODS = ["GET", "POST", "PUT", "PATCH", "DELETE"]


@router.api_route("/api/v1/{path:path}", methods=METHODS, include_in_schema=False)
async def proxy(request: Request, path: str):
    service = resolve_service(request.url.path)
    if service is None:
        return error_response(request, 404, "NOT_FOUND", "La ruta no existe")
    return await forwarder.forward(request, service)
