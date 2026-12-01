import uuid

from sqlalchemy import func, select, true, update
from sqlalchemy.orm import Session

from app.models.address import Address


class AddressRepository:
    """
    Acceso a datos de la tabla 'addresses' (equivale a un JpaRepository).
    Todas las búsquedas filtran por user_id: un usuario NUNCA puede ver direcciones ajenas.

    Ojo SQL Server: para comparar un BIT se usa "== true()" (genera "= 1").
    ".is_(True)" genera "IS 1", que SQL Server no acepta.
    """

    def __init__(self, db: Session) -> None:
        self.db = db

    def list_by_user(self, user_id: uuid.UUID) -> list[Address]:
        # La principal primero; luego las más recientes.
        stmt = (
            select(Address)
            .where(Address.user_id == user_id)
            .order_by(Address.is_default.desc(), Address.created_at.desc())
        )
        return list(self.db.scalars(stmt))

    def get_for_user(self, address_id: uuid.UUID, user_id: uuid.UUID) -> Address | None:
        stmt = select(Address).where(Address.id == address_id, Address.user_id == user_id)
        return self.db.scalar(stmt)

    def get_default(self, user_id: uuid.UUID) -> Address | None:
        stmt = select(Address).where(Address.user_id == user_id, Address.is_default == true())
        return self.db.scalar(stmt)

    def count_by_user(self, user_id: uuid.UUID) -> int:
        stmt = select(func.count()).select_from(Address).where(Address.user_id == user_id)
        return self.db.scalar(stmt) or 0

    def get_most_recent(self, user_id: uuid.UUID) -> Address | None:
        stmt = (
            select(Address)
            .where(Address.user_id == user_id)
            .order_by(Address.created_at.desc())
            .limit(1)
        )
        return self.db.scalar(stmt)

    def clear_default(self, user_id: uuid.UUID) -> None:
        """Quita la marca de principal a TODAS las direcciones del usuario."""
        self.db.execute(
            update(Address)
            .where(Address.user_id == user_id, Address.is_default == true())
            .values(is_default=False)
        )
        # flush: se envía YA a SQL Server, antes de marcar la nueva principal.
        # Si no, el índice único "una principal por usuario" vería 2 principales a la vez.
        self.db.flush()

    def create(self, address: Address) -> Address:
        self.db.add(address)
        self.db.flush()
        self.db.refresh(address)
        return address

    def delete(self, address: Address) -> None:
        self.db.delete(address)
        self.db.flush()
