"""
Configuración COMPARTIDA por todas las pruebas de user-service.
(pytest carga este archivo solo, antes que cualquier prueba.)

Las pruebas NO usan tu SQL Server ni RabbitMQ:
  - La base de datos se reemplaza por objetos falsos (mocks), igual que @Mock en Mockito.
  - Las claves JWT de prueba se generan en una carpeta temporal: nunca se usan las reales.
Así corren igual en tu PC y en el pipeline de GitHub.
"""

import os
import tempfile
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

# ------------------------------------------------------------
# 1) Configuración de PRUEBA, ANTES de importar la app.
#    La app lee la configuración al importarse (app.core.config),
#    por eso esto va arriba de todo y no dentro de un fixture.
# ------------------------------------------------------------


def _generate_rsa_keys(folder: Path) -> tuple[Path, Path]:
    """Crea un par de claves RSA nuevo (como scripts/generate_jwt_keys.py), solo para las pruebas."""
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    private_path = folder / "jwt_private.pem"
    public_path = folder / "jwt_public.pem"
    private_path.write_bytes(
        private_key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    public_path.write_bytes(
        private_key.public_key().public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
        )
    )
    return private_path, public_path


_PRIVATE_KEY, _PUBLIC_KEY = _generate_rsa_keys(Path(tempfile.mkdtemp(prefix="user-service-tests-")))

# Las variables de entorno tienen prioridad sobre el .env: las pruebas nunca usan tus datos reales.
os.environ.update(
    {
        "DATABASE_URL": "mssql+pyodbc://test:test@localhost:1433/test_db?driver=ODBC+Driver+18+for+SQL+Server",
        "INTERNAL_API_KEY": "clave-interna-de-prueba",
        "RABBITMQ_URL": "amqp://test:test@localhost:5672/",
        "FIRST_ADMIN_EMAIL": "admin@test.com",
        "FIRST_ADMIN_PASSWORD": "Admin12345!",
        "JWT_PRIVATE_KEY_PATH": str(_PRIVATE_KEY),
        "JWT_PUBLIC_KEY_PATH": str(_PUBLIC_KEY),
        "LOGIN_MAX_ATTEMPTS": "3",
        "LOGIN_LOCK_MINUTES": "15",
    }
)

# Recién ahora se importa la app (ya con la configuración de prueba).
from fastapi.testclient import TestClient  # noqa: E402

from app.api import deps  # noqa: E402
from app.core.security import JWT_ISSUER, create_access_token  # noqa: E402
from app.main import app  # noqa: E402

# ------------------------------------------------------------
# 2) Datos de prueba
# ------------------------------------------------------------


def make_user(**overrides) -> SimpleNamespace:
    """
    Un usuario FALSO con los mismos campos que el modelo User.
    Se puede cambiar cualquier campo: make_user(role="ADMIN", is_active=False).
    """
    data = {
        "id": uuid.uuid4(),
        "email": "cliente@test.com",
        "full_name": "Cliente de Prueba",
        "phone": None,
        "role": "CLIENTE",
        "is_active": True,
        "password_hash": "",
        "failed_login_attempts": 0,
        "locked_until": None,
        "created_at": datetime(2026, 1, 1, 12, 0, 0),
    }
    data.update(overrides)
    return SimpleNamespace(**data)


def token_for(user: SimpleNamespace) -> str:
    """Un JWT VÁLIDO para ese usuario, firmado con la clave de prueba."""
    token, _ = create_access_token(user.id, user.role)
    return token


def expired_token_for(user: SimpleNamespace) -> str:
    """Un JWT bien firmado pero VENCIDO hace 1 minuto."""
    past = datetime.now(UTC) - timedelta(minutes=31)
    payload = {
        "sub": str(user.id),
        "role": user.role,
        "iss": JWT_ISSUER,
        "iat": past,
        "exp": past + timedelta(minutes=30),
    }
    return jwt.encode(payload, _PRIVATE_KEY.read_text(), algorithm="RS256")


# ------------------------------------------------------------
# 3) Cliente HTTP para probar los endpoints (equivale a MockMvc)
# ------------------------------------------------------------


class FakeUserRepository:
    """Reemplaza a UserRepository: busca en un diccionario en memoria en vez de en SQL Server."""

    users: dict[uuid.UUID, SimpleNamespace] = {}

    def __init__(self, _db) -> None:
        pass

    def get_by_id(self, user_id: uuid.UUID) -> SimpleNamespace | None:
        return self.users.get(user_id)


def _fake_db() -> Iterator[object]:
    """Reemplaza a get_db: entrega un objeto vacío en lugar de una sesión de SQL Server."""
    yield object()


@pytest.fixture
def users_in_db() -> Iterator[dict[uuid.UUID, SimpleNamespace]]:
    """Los usuarios que "existen" en la base falsa durante UNA prueba (se vacía al terminar)."""
    FakeUserRepository.users = {}
    yield FakeUserRepository.users
    FakeUserRepository.users = {}


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch, users_in_db) -> Iterator[TestClient]:
    """
    Cliente que llama a la app EN MEMORIA (sin levantar uvicorn).
    - get_db entrega un objeto vacío: ninguna prueba toca la base real.
    - UserRepository se cambia por FakeUserRepository.
    Sin "with TestClient(...)" NO corre el lifespan (no intenta crear el admin en la BD).
    """
    app.dependency_overrides[deps.get_db] = _fake_db
    monkeypatch.setattr(deps, "UserRepository", FakeUserRepository)
    yield TestClient(app)
    app.dependency_overrides.clear()
