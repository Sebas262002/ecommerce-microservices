"""
Genera el par de claves RSA para firmar los JWT con RS256.

    python scripts/generate_jwt_keys.py

Crea:
  keys/jwt_private.pem  -> SECRETA. Solo la tiene user-service (firma los tokens). NUNCA a git.
  keys/jwt_public.pem   -> Pública. Se copia a los demás microservicios (solo verifican).

Si las claves ya existen, NO las sobrescribe (cambiarlas invalidaría todas las sesiones).
"""

from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

KEYS_DIR = Path(__file__).resolve().parent.parent / "keys"
PRIVATE = KEYS_DIR / "jwt_private.pem"
PUBLIC = KEYS_DIR / "jwt_public.pem"


def main() -> None:
    if PRIVATE.exists() or PUBLIC.exists():
        print(f"Las claves ya existen en {KEYS_DIR}. No se sobrescriben.")
        return

    KEYS_DIR.mkdir(exist_ok=True)
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    PRIVATE.write_bytes(
        private_key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        )
    )
    PUBLIC.write_bytes(
        private_key.public_key().public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        )
    )
    print(f"Claves creadas en {KEYS_DIR}")


if __name__ == "__main__":
    main()
