from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # --- Aplicación ---
    app_name: str = "user-service"
    app_env: str = "development"
    app_port: int = 8001
    log_level: str = "INFO"

    # --- Base de datos ---
    database_url: str

    # --- JWT (RS256: se firma con la clave PRIVADA, se verifica con la PÚBLICA) ---
    # Solo user-service tiene la privada. Los demás servicios solo tendrán la pública.
    jwt_algorithm: str = "RS256"
    jwt_private_key_path: str = "keys/jwt_private.pem"
    jwt_public_key_path: str = "keys/jwt_public.pem"
    jwt_access_token_expire_minutes: int = 30

    # --- Bloqueo por intentos fallidos de login ---
    login_max_attempts: int = 3      # contraseñas mal seguidas antes de bloquear
    login_lock_minutes: int = 15     # cuánto dura el bloqueo

    # --- Endpoints internos ---
    internal_api_key: str

    # --- RabbitMQ ---
    rabbitmq_url: str
    rabbitmq_exchange: str = "ecommerce.events"

    # --- ADMIN inicial ---
    first_admin_email: str
    first_admin_password: str

    # --- CORS (qué frontends pueden llamar a esta API desde el navegador) ---
    # Varios orígenes separados por coma: "http://localhost:4200,http://otra-web.com"
    cors_origins: str = "http://localhost:4200"

    # --- Cookie de sesión (el JWT viaja en una cookie HttpOnly para Angular) ---
    cookie_name: str = "access_token"
    cookie_secure: bool = False        # True en producción (solo viaja por HTTPS)
    cookie_samesite: str = "strict"    # protege contra CSRF: solo se envía desde tu propio sitio

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
