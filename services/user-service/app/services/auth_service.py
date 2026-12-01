import math
from datetime import datetime, timedelta, timezone

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.exceptions import (
    AccountLockedError,
    EmailAlreadyExistsError,
    InvalidCredentialsError,
    UserInactiveError,
)
from app.core.security import create_access_token, hash_password, verify_password
from app.messaging import events
from app.messaging.publisher import publish_event
from app.models.user import User
from app.repositories.user_repository import UserRepository
from app.schemas.auth import LoginRequest, RegisterRequest, TokenResponse


_DUMMY_HASH = hash_password("dummy-password-para-igualar-tiempos")


def _utc_now() -> datetime:
    """Hora actual en UTC, sin zona (igual que guarda SQL Server con SYSUTCDATETIME())."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _minutes_until(moment: datetime, now: datetime) -> int:
    """Minutos que faltan hasta 'moment', redondeando hacia arriba (59 s -> 1 minuto)."""
    return max(1, math.ceil((moment - now).total_seconds() / 60))


class AuthService:
    """Lógica de negocio de registro y login (equivale a un @Service)."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.users = UserRepository(db)

    def register(self, data: RegisterRequest) -> User:
        email = data.email.lower()
        if self.users.exists_by_email(email):
            raise EmailAlreadyExistsError()

        user = User(
            email=email,
            password_hash=hash_password(data.password),  # Regla 2: nunca en texto plano
            full_name=data.full_name.strip(),
            phone=data.phone,
        )

        try:
            self.users.create(user)
            self.db.commit()
        except IntegrityError:
            self.db.rollback()
            raise EmailAlreadyExistsError()

        # Se publica DESPUÉS del commit: solo avisamos de usuarios que de verdad quedaron guardados.
        # notification-service lo escuchará para mandar el correo de bienvenida.
        publish_event(events.user_registered(user.id, user.email, user.full_name))

        return user


    def login(self, data: LoginRequest) -> TokenResponse:
        user = self.users.get_by_email(data.email)

        # 1. El email no existe: mismo mensaje y mismo tiempo que una contraseña mal.
        #    (No hay cuenta que bloquear, así que no se cuenta nada.)
        if user is None:
            verify_password(data.password, _DUMMY_HASH)
            raise InvalidCredentialsError()

        now = _utc_now()

        # 2. ¿Está bloqueada? Se rechaza SIN mirar la contraseña:
        #    si no, un atacante podría seguir probando durante el bloqueo.
        if user.locked_until is not None and user.locked_until > now:
            raise AccountLockedError(_minutes_until(user.locked_until, now))

        # 3. Contraseña incorrecta: suma un intento y, si llegó al límite, bloquea.
        if not verify_password(data.password, user.password_hash):
            if self._register_failed_attempt(user, now):
                raise AccountLockedError(settings.login_lock_minutes)
            raise InvalidCredentialsError()

        # 4. Contraseña correcta: si tenía intentos fallidos o un bloqueo vencido, se limpia.
        if user.failed_login_attempts or user.locked_until is not None:
            user.failed_login_attempts = 0
            user.locked_until = None
            self.db.commit()

        if not user.is_active:
            raise UserInactiveError()

        token, expires_in = create_access_token(user.id, user.role)
        return TokenResponse(access_token=token, expires_in=expires_in)

    def _register_failed_attempt(self, user: User, now: datetime) -> bool:
        """Suma 1 intento fallido. Devuelve True si con este intento la cuenta quedó bloqueada."""
        # "failed + 1" se calcula DENTRO de SQL Server (UPDATE ... SET x = x + 1), no en Python:
        # así, si llegan 2 intentos al mismo tiempo, ninguno se pierde.
        user.failed_login_attempts = User.failed_login_attempts + 1
        self.db.flush()
        self.db.refresh(user)

        locked = user.failed_login_attempts >= settings.login_max_attempts
        if locked:
            user.locked_until = now + timedelta(minutes=settings.login_lock_minutes)
            user.failed_login_attempts = 0  # el contador empieza de cero después del bloqueo

        self.db.commit()
        return locked

    def renew(self, user: User) -> TokenResponse:
        """
        Da un token NUEVO (otros 30 min) al usuario que pulsa "Continuar".
        Solo se llega aquí con un token TODAVÍA válido y un usuario activo
        (lo garantiza get_current_user): si el token ya venció, hay que hacer login.
        """
        token, expires_in = create_access_token(user.id, user.role)
        return TokenResponse(access_token=token, expires_in=expires_in)
