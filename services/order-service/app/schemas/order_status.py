from pydantic import BaseModel, ConfigDict


class OrderStatusResponse(BaseModel):
    """Un estado de pedido con sus textos para la pantalla."""

    model_config = ConfigDict(from_attributes=True)

    code: str  # PENDIENTE, CONFIRMADO, ENVIADO...
    label: str  # "Procesando", "Enviado"...
    description: str
    severity: str  # success | info | warn | danger | secondary | contrast
    icon: str  # pi pi-truck
    sort_order: int
    step_order: int | None  # None = no aparece en la línea de progreso
