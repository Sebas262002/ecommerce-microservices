import math
import uuid

from sqlalchemy.orm import Session

from app.core.exceptions import CannotChangeOwnStatusError, UserNotFoundError
from app.models.user import User
from app.repositories.user_repository import UserRepository
from app.schemas.common import PageResponse
from app.schemas.user import UserResponse, UserUpdate


class UserService:
    """Lógica de negocio del perfil del usuario y de la administración de usuarios."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.users = UserRepository(db)

    def update_profile(self, user: User, data: UserUpdate) -> User:
        changes = data.model_dump(exclude_unset=True)

        if "full_name" in changes:
            if changes["full_name"] is None:
                changes.pop("full_name")          # el nombre no puede quedar vacío
            else:
                changes["full_name"] = changes["full_name"].strip()

        for field, value in changes.items():
            setattr(user, field, value)

        self.db.commit()
        self.db.refresh(user)
        return user

    # ---------- Solo ADMIN (RF-05) ----------

    def list_users(
        self,
        page: int,
        size: int,
        role: str | None = None,
        is_active: bool | None = None,
    ) -> PageResponse[UserResponse]:
        offset = (page - 1) * size   # página 1 → salta 0, página 2 → salta 'size', etc.
        users, total = self.users.list_paginated(offset, size, role, is_active)

        return PageResponse[UserResponse](
            items=[UserResponse.model_validate(u) for u in users],
            total=total,
            page=page,
            size=size,
            pages=math.ceil(total / size) if total else 0,
        )

    def get_user(self, user_id: uuid.UUID) -> User:
        user = self.users.get_by_id(user_id)
        if user is None:
            raise UserNotFoundError()
        return user

    def unlock(self, user_id: uuid.UUID) -> User:
        """Quita el bloqueo por intentos fallidos (por ejemplo, si el cliente llamó a soporte)."""
        user = self.get_user(user_id)
        user.failed_login_attempts = 0
        user.locked_until = None
        self.db.commit()
        self.db.refresh(user)
        return user

    def set_active(self, admin: User, user_id: uuid.UUID, is_active: bool) -> User:
        # Regla: un ADMIN no puede desactivarse a sí mismo (se quedaría sin acceso).
        if admin.id == user_id:
            raise CannotChangeOwnStatusError()

        user = self.get_user(user_id)
        user.is_active = is_active
        self.db.commit()
        self.db.refresh(user)
        return user
