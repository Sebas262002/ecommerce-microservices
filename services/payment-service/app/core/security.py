from functools import lru_cache
from pathlib import Path
from typing import Any

import jwt

from app.core.config import settings

JWT_ISSUER = "user-service"
SERVICE_ROOT = Path(__file__).resolve().parents[2]


@lru_cache
def _public_key() -> str:
    key_path = Path(settings.jwt_public_key_path)
    if not key_path.is_absolute():
        key_path = SERVICE_ROOT / key_path
    if not key_path.exists():
        raise RuntimeError(
            f"No existe la clave pública {key_path}. "
            "Genérala en user-service con: python scripts/generate_jwt_keys.py"
        )
    return key_path.read_text(encoding="utf-8")


def decode_access_token(token: str) -> dict[str, Any]:
    return jwt.decode(
        token,
        _public_key(),
        algorithms=[settings.jwt_algorithm],
        issuer=JWT_ISSUER,
        options={"require": ["sub", "exp", "iss"]},
    )
