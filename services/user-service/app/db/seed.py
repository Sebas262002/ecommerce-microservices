import logging

from sqlalchemy.exc import IntegrityError

from app.core.config import settings
from app.core.security import hash_password
from app.db.session import SessionLocal
from app.models.user import User
from app.repositories.user_repository import UserRepository

logger = logging.getLogger("uvicorn.error")


def seed_first_admin() -> None:
    email = settings.first_admin_email.lower()

    with SessionLocal() as db:
        users = UserRepository(db)

        if users.exists_by_email(email):
            logger.info("Seed: el ADMIN %s ya existe, no se crea de nuevo", email)
            return

        admin = User(
            email=email,
            password_hash=hash_password(settings.first_admin_password),
            full_name="Administrador",
            role="ADMIN", 
        )

        try:
            users.create(admin)
            db.commit()
            logger.info("Seed: ADMIN %s creado", email)
        except IntegrityError:
            db.rollback()
            logger.info("Seed: el ADMIN %s ya fue creado por otra instancia", email)
