"""
Panel del ADMIN: ver los correos enviados y los FALLIDOS. /api/v1/admin/notifications
"""

from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_role
from app.schemas.common import PageResponse
from app.schemas.notification import NotificationResponse
from app.services.notification_service import NotificationService

router = APIRouter(
    dependencies=[Depends(require_role("ADMIN"))],
    responses={401: {"description": "Sin sesión"}, 403: {"description": "No eres ADMIN"}},
)


@router.get(
    "",
    response_model=PageResponse[NotificationResponse],
    summary="Correos enviados (filtra por estado para ver los FALLIDOS)",
)
def list_notifications(
    page: int = Query(1, ge=1),
    size: int = Query(10, ge=1, le=100),
    status: Literal["PENDIENTE", "ENVIADA", "FALLIDA"] | None = Query(None),
    db: Session = Depends(get_db),
):
    return NotificationService(db).list_notifications(page, size, status)
