import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.user import User


class UserRepository:
    """
    Acceso a datos de la tabla 'users' (equivale a un JpaRepository).

    Regla: el repositorio SOLO habla con la base de datos.
    No valida reglas de negocio ni hace commit: eso lo decide el service.
    """

    def __init__(self, db: Session) -> None:
        self.db = db

    def get_by_id(self, user_id: uuid.UUID) -> User | None:
        return self.db.get(User, user_id)

    def get_by_email(self, email: str) -> User | None:
        # Se compara en minúsculas para que "Ana@Test.com" y "ana@test.com" sean el mismo usuario.
        stmt = select(User).where(User.email == email.lower())
        return self.db.scalar(stmt)

    def exists_by_email(self, email: str) -> bool:
        return self.get_by_email(email) is not None

    def list_paginated(
        self,
        offset: int,
        limit: int,
        role: str | None = None,
        is_active: bool | None = None,
    ) -> tuple[list[User], int]:
        """Devuelve (usuarios de la página, total de usuarios que cumplen los filtros)."""
        filters = []
        if role is not None:
            filters.append(User.role == role)
        if is_active is not None:
            filters.append(User.is_active == is_active)

        total = self.db.scalar(select(func.count()).select_from(User).where(*filters))

        # SQL Server exige ORDER BY para poder usar OFFSET/FETCH (la paginación).
        stmt = (
            select(User)
            .where(*filters)
            .order_by(User.created_at.desc(), User.id)
            .offset(offset)
            .limit(limit)
        )
        return list(self.db.scalars(stmt)), total

    def create(self, user: User) -> User:
        self.db.add(user)
        self.db.flush()      # envía el INSERT (sin confirmar) para que SQL Server genere id y fechas
        self.db.refresh(user)  # recarga esos valores generados en el objeto
        return user
