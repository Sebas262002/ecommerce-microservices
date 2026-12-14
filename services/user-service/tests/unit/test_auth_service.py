"""
Pruebas de la LÓGICA de negocio de login y registro (app/services/auth_service.py).

La base de datos y el repositorio se reemplazan por MagicMock, igual que @Mock en Mockito:
así se prueba SOLO la lógica, sin SQL Server.
"""

from datetime import datetime, timedelta
from unittest.mock import MagicMock

import pytest
from sqlalchemy.exc import IntegrityError

from app.core.config import settings
from app.core.exceptions import (
    AccountLockedError,
    EmailAlreadyExistsError,
    InvalidCredentialsError,
    UserInactiveError,
)
from app.core.security import decode_access_token, hash_password, verify_password
from app.schemas.auth import LoginRequest, RegisterRequest
from app.services import auth_service as auth_module
from app.services.auth_service import AuthService
from tests.conftest import make_user

PASSWORD = "Correcta123!"
PASSWORD_HASH = hash_password(PASSWORD)  # se calcula UNA vez: bcrypt es lento a propósito


def fake_db_counting_attempts(user) -> MagicMock:
    """
    Una sesión de BD falsa. El servicio suma el intento fallido EN LA BD
    (UPDATE ... SET failed_login_attempts = failed_login_attempts + 1) y luego hace refresh().
    Aquí refresh() simula eso: deja en el usuario el número que tendría la base.
    """
    db = MagicMock()
    counter = {"value": user.failed_login_attempts}

    def refresh(u):
        counter["value"] += 1
        u.failed_login_attempts = counter["value"]

    db.refresh.side_effect = refresh
    return db


def service_with(user, db=None) -> AuthService:
    """AuthService con un repositorio falso que "encuentra" a ese usuario (o a nadie si user es None)."""
    service = AuthService(db or fake_db_counting_attempts(user or make_user()))
    service.users = MagicMock()
    service.users.get_by_email.return_value = user
    return service


def login(service: AuthService, password: str = PASSWORD):
    return service.login(LoginRequest(email="cliente@test.com", password=password))


# ============================================================
#  LOGIN
# ============================================================


def test_login_correcto_devuelve_un_token_del_usuario():
    user = make_user(password_hash=PASSWORD_HASH, role="ADMIN")

    result = login(service_with(user))

    payload = decode_access_token(result.access_token)
    assert payload["sub"] == str(user.id)
    assert payload["role"] == "ADMIN"
    assert result.token_type == "bearer"


def test_email_que_no_existe_da_credenciales_invalidas():
    # Mismo error que una contraseña mala: así no se revela qué emails están registrados.
    with pytest.raises(InvalidCredentialsError):
        login(service_with(None))


def test_contrasena_incorrecta_da_credenciales_invalidas_y_suma_un_intento():
    user = make_user(password_hash=PASSWORD_HASH)

    with pytest.raises(InvalidCredentialsError):
        login(service_with(user), password="Mala123456!")

    assert user.failed_login_attempts == 1
    assert user.locked_until is None


def test_al_tercer_intento_fallido_la_cuenta_se_bloquea():
    user = make_user(password_hash=PASSWORD_HASH)
    service = service_with(user)

    for _ in range(settings.login_max_attempts - 1):  # intentos 1 y 2
        with pytest.raises(InvalidCredentialsError):
            login(service, password="Mala123456!")

    with pytest.raises(AccountLockedError):  # intento 3
        login(service, password="Mala123456!")

    assert user.locked_until is not None
    assert user.failed_login_attempts == 0  # el contador se reinicia al bloquear


def test_cuenta_bloqueada_no_entra_ni_con_la_contrasena_correcta():
    user = make_user(password_hash=PASSWORD_HASH, locked_until=datetime.now() + timedelta(days=365))

    with pytest.raises(AccountLockedError):
        login(service_with(user))


def test_el_bloqueo_dice_cuantos_minutos_faltan():
    ahora = auth_module._utc_now()
    user = make_user(password_hash=PASSWORD_HASH, locked_until=ahora + timedelta(minutes=10))

    with pytest.raises(AccountLockedError) as error:
        login(service_with(user))

    assert "10" in error.value.message


def test_cuando_el_bloqueo_ya_paso_puede_entrar_y_se_limpia_el_contador():
    user = make_user(
        password_hash=PASSWORD_HASH,
        failed_login_attempts=2,
        locked_until=auth_module._utc_now() - timedelta(minutes=1),  # venció hace 1 minuto
    )
    db = MagicMock()

    login(service_with(user, db))

    assert user.failed_login_attempts == 0
    assert user.locked_until is None
    db.commit.assert_called_once()


def test_usuario_desactivado_no_puede_entrar():
    user = make_user(password_hash=PASSWORD_HASH, is_active=False)

    with pytest.raises(UserInactiveError):
        login(service_with(user))


def test_usuario_desactivado_con_contrasena_mala_recibe_credenciales_invalidas():
    # Primero se valida la contraseña: a un atacante no se le confirma que la cuenta existe.
    user = make_user(password_hash=PASSWORD_HASH, is_active=False)

    with pytest.raises(InvalidCredentialsError):
        login(service_with(user), password="Mala123456!")


# ============================================================
#  REGISTRO
# ============================================================


def nuevo_registro(**overrides) -> RegisterRequest:
    data = {"email": "Nuevo@Test.com", "password": "Segura123!", "full_name": "  Usuario Nuevo  "}
    data.update(overrides)
    return RegisterRequest(**data)


@pytest.fixture
def publish_event(monkeypatch) -> MagicMock:
    """Reemplaza el envío a RabbitMQ: la prueba solo revisa QUÉ se iba a publicar."""
    fake = MagicMock()
    monkeypatch.setattr(auth_module, "publish_event", fake)
    return fake


def test_registro_guarda_al_usuario_con_la_contrasena_hasheada(publish_event):
    db = MagicMock()
    service = AuthService(db)
    service.users = MagicMock()
    service.users.exists_by_email.return_value = False

    user = service.register(nuevo_registro())

    assert user.email == "nuevo@test.com"  # se guarda en minúsculas
    assert user.full_name == "Usuario Nuevo"  # sin espacios al inicio y al final
    assert user.password_hash != "Segura123!"
    assert verify_password("Segura123!", user.password_hash)
    service.users.create.assert_called_once_with(user)
    db.commit.assert_called_once()


def test_registro_publica_el_evento_de_bienvenida(publish_event):
    service = AuthService(MagicMock())
    service.users = MagicMock()
    service.users.exists_by_email.return_value = False

    service.register(nuevo_registro())

    publish_event.assert_called_once()
    evento = publish_event.call_args.args[0]
    assert evento["event_type"] == "user.registered"


def test_registro_con_email_repetido_es_rechazado(publish_event):
    service = AuthService(MagicMock())
    service.users = MagicMock()
    service.users.exists_by_email.return_value = True

    with pytest.raises(EmailAlreadyExistsError):
        service.register(nuevo_registro())

    service.users.create.assert_not_called()
    publish_event.assert_not_called()


def test_dos_registros_simultaneos_con_el_mismo_email(publish_event):
    # Carrera: los dos pasan el "exists", pero la BD (índice UNIQUE) rechaza al segundo.
    db = MagicMock()
    db.commit.side_effect = IntegrityError("INSERT", {}, Exception("UNIQUE"))
    service = AuthService(db)
    service.users = MagicMock()
    service.users.exists_by_email.return_value = False

    with pytest.raises(EmailAlreadyExistsError):
        service.register(nuevo_registro())

    db.rollback.assert_called_once()
    publish_event.assert_not_called()
