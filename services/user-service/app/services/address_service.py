import uuid

from sqlalchemy.orm import Session

from app.core.exceptions import AddressLimitReachedError, AddressNotFoundError
from app.models.address import Address
from app.models.user import User
from app.repositories.address_repository import AddressRepository
from app.schemas.address import AddressCreate, AddressUpdate

MAX_ADDRESSES_PER_USER = 10


class AddressService:
    """
    Lógica de negocio de las direcciones del usuario.

    Reglas:
      1. Máximo 10 direcciones por usuario.
      2. La PRIMERA dirección queda como principal automáticamente.
      3. Solo una principal: al marcar una nueva, la anterior deja de serlo.
      4. Si se borra la principal y quedan otras, la más reciente pasa a ser la principal.
      5. Un usuario solo ve/modifica las suyas (si no es suya -> 404, sin revelar que existe).
    """

    def __init__(self, db: Session) -> None:
        self.db = db
        self.addresses = AddressRepository(db)

    def list_for_user(self, user: User) -> list[Address]:
        return self.addresses.list_by_user(user.id)

    def get(self, user: User, address_id: uuid.UUID) -> Address:
        address = self.addresses.get_for_user(address_id, user.id)
        if address is None:
            raise AddressNotFoundError()
        return address

    def create(self, user: User, data: AddressCreate) -> Address:
        total = self.addresses.count_by_user(user.id)
        if total >= MAX_ADDRESSES_PER_USER:
            raise AddressLimitReachedError(
                f"Alcanzaste el máximo de {MAX_ADDRESSES_PER_USER} direcciones"
            )

        # Regla 2: si es la primera, es la principal aunque no lo pida.
        make_default = data.is_default or total == 0
        if make_default:
            self.addresses.clear_default(user.id)  # regla 3

        address = Address(user_id=user.id, **data.model_dump(exclude={"is_default"}))
        address.is_default = make_default

        self.addresses.create(address)
        self.db.commit()
        self.db.refresh(address)
        return address

    def update(self, user: User, address_id: uuid.UUID, data: AddressUpdate) -> Address:
        address = self.get(user, address_id)

        # exclude_unset: solo los campos que el cliente ENVIÓ (actualización parcial).
        for field, value in data.model_dump(exclude_unset=True).items():
            setattr(address, field, value)

        self.db.commit()
        self.db.refresh(address)
        return address

    def set_default(self, user: User, address_id: uuid.UUID) -> Address:
        address = self.get(user, address_id)
        if not address.is_default:
            self.addresses.clear_default(user.id)  # primero quito la anterior...
            address.is_default = True              # ...luego marco la nueva
            self.db.commit()
            self.db.refresh(address)
        return address

    def delete(self, user: User, address_id: uuid.UUID) -> None:
        address = self.get(user, address_id)
        was_default = address.is_default

        self.addresses.delete(address)

        # Regla 4: si borró la principal, la más reciente de las que quedan pasa a serlo.
        if was_default:
            replacement = self.addresses.get_most_recent(user.id)
            if replacement is not None:
                replacement.is_default = True

        self.db.commit()
