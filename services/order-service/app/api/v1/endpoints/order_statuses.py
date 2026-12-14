from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.repositories.order_status_repository import OrderStatusRepository
from app.schemas.order_status import OrderStatusResponse

router = APIRouter()


@router.get(
    "",
    response_model=list[OrderStatusResponse],
    summary="Catálogo de estados de pedido (textos, colores e íconos)",
)
def list_order_statuses(db: Session = Depends(get_db)) -> list[OrderStatusResponse]:
    return [OrderStatusResponse.model_validate(s) for s in OrderStatusRepository(db).list_all()]
