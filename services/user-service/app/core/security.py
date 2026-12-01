import uuid
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any

import bcrypt
import jwt

from app.core.config import settings


BCRYPT_MAX_BYTES = 72  


def hash_password(password: str) -> str:

    password_bytes = password.encode("utf-8")
    if len(password_bytes) > BCRYPT_MAX_BYTES:
        raise ValueError("La contraseña supera los 72 bytes permitidos")
    return bcrypt.hashpw(password_bytes, bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    """Compara una contraseña en texto plano con el hash guardado en la BD."""
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except ValueError:
        return False


# ============================================================
#  JWT con RS256
#  - Se FIRMA con la clave PRIVADA (solo user-service la tiene).
#  - Se VERIFICA con la clave PÚBLICA (la tendrán todos los microservicios).
#  Así, aunque hackeen otro microservicio, NO pueden fabricar tokens.
# ============================================================

JWT_ISSUER = "user-service"  # "iss": quién emitió el token
SERVICE_ROOT = Path(__file__).resolve().parents[2]  # carpeta services/user-service


@lru_cache
def _read_key(path: str) -> str:
    """Lee una clave .pem una sola vez y la deja en memoria."""
    key_path = Path(path)
    if not key_path.is_absolute():
        key_path = SERVICE_ROOT / key_path
    if not key_path.exists():
        raise RuntimeError(
            f"No existe la clave {key_path}. Genérala con: python scripts/generate_jwt_keys.py"
        )
    return key_path.read_text(encoding="utf-8")


def create_access_token(user_id: uuid.UUID, role: str) -> tuple[str, int]:
    expires_in = settings.jwt_access_token_expire_minutes * 60
    now = datetime.now(timezone.utc)

    payload: dict[str, Any] = {
        "sub": str(user_id),                          # a quién pertenece el token
        "role": role,
        "iss": JWT_ISSUER,
        "iat": now,
        "exp": now + timedelta(seconds=expires_in),
    }
    private_key = _read_key(settings.jwt_private_key_path)
    token = jwt.encode(payload, private_key, algorithm=settings.jwt_algorithm)
    return token, expires_in


def decode_access_token(token: str) -> dict[str, Any]:
    return jwt.decode(
        token,
        _read_key(settings.jwt_public_key_path),
        # Lista FIJA de algoritmos: evita el ataque de mandar un token con "alg": "none"
        # o firmado con otro algoritmo para engañar al servidor.
        algorithms=[settings.jwt_algorithm],
        issuer=JWT_ISSUER,
        options={"require": ["sub", "exp", "iss"]},
    )
