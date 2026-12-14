"""
Pruebas de app/core/security.py: contraseñas (bcrypt) y tokens JWT (RS256).
(En Spring serían las pruebas de PasswordEncoder y de un JwtService.)
"""

import uuid
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from app.core.security import (
    JWT_ISSUER,
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)
from tests.conftest import expired_token_for, make_user

# ============================================================
#  Contraseñas
# ============================================================


def test_hash_no_guarda_la_contrasena_en_texto_plano():
    hashed = hash_password("Segura123!")

    assert hashed != "Segura123!"
    assert hashed.startswith("$2")  # formato bcrypt


def test_la_misma_contrasena_genera_hashes_distintos():
    # bcrypt usa una "sal" aleatoria: dos usuarios con la misma clave tienen hashes diferentes.
    hash_usuario_1 = hash_password("Segura123!")
    hash_usuario_2 = hash_password("Segura123!")

    assert hash_usuario_1 != hash_usuario_2
    assert verify_password("Segura123!", hash_usuario_1)
    assert verify_password("Segura123!", hash_usuario_2)


def test_verify_acepta_la_contrasena_correcta():
    hashed = hash_password("Segura123!")

    assert verify_password("Segura123!", hashed) is True


def test_verify_rechaza_una_contrasena_incorrecta():
    hashed = hash_password("Segura123!")

    assert verify_password("segura123!", hashed) is False  # distinta mayúscula


def test_verify_devuelve_false_si_el_hash_guardado_esta_danado():
    # Nunca debe reventar con un 500: simplemente no coincide.
    assert verify_password("Segura123!", "esto-no-es-un-hash") is False


def test_hash_rechaza_contrasenas_de_mas_de_72_bytes():
    # bcrypt solo usa los primeros 72 bytes: más que eso se rechaza en vez de recortarse en silencio.
    with pytest.raises(ValueError):
        hash_password("A" * 73)


# ============================================================
#  JWT
# ============================================================


def test_token_valido_se_puede_leer_con_la_clave_publica():
    user_id = uuid.uuid4()

    token, expires_in = create_access_token(user_id, "ADMIN")
    payload = decode_access_token(token)

    assert payload["sub"] == str(user_id)
    assert payload["role"] == "ADMIN"
    assert payload["iss"] == JWT_ISSUER
    assert expires_in == 30 * 60  # 30 minutos


def test_token_vencido_es_rechazado():
    token = expired_token_for(make_user())

    with pytest.raises(jwt.ExpiredSignatureError):
        decode_access_token(token)


def test_token_modificado_es_rechazado():
    # Alguien cambia un carácter de la firma intentando falsificarlo.
    token, _ = create_access_token(uuid.uuid4(), "CLIENTE")
    falsificado = token[:-2] + ("A" if token[-2] != "A" else "B") + token[-1]

    with pytest.raises(jwt.InvalidTokenError):
        decode_access_token(falsificado)


def test_token_firmado_con_otra_clave_es_rechazado():
    # Un atacante genera SU propia clave y firma un token diciendo que es ADMIN.
    otra_clave = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = otra_clave.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    )
    now = datetime.now(UTC)
    token = jwt.encode(
        {"sub": str(uuid.uuid4()), "role": "ADMIN", "iss": JWT_ISSUER, "iat": now, "exp": now + timedelta(minutes=5)},
        pem,
        algorithm="RS256",
    )

    with pytest.raises(jwt.InvalidSignatureError):
        decode_access_token(token)


def test_token_sin_firma_alg_none_es_rechazado():
    # Ataque clásico: un token con "alg": "none" (sin firma). Solo se acepta RS256.
    now = datetime.now(UTC)
    token = jwt.encode(
        {"sub": str(uuid.uuid4()), "role": "ADMIN", "iss": JWT_ISSUER, "exp": now + timedelta(minutes=5)},
        key=None,
        algorithm="none",
    )

    with pytest.raises(jwt.InvalidTokenError):
        decode_access_token(token)
