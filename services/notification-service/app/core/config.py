from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """
    Lee la configuración desde el archivo .env (equivale al application.properties).
    Si falta una variable obligatoria, la app NO arranca y avisa cuál falta.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "notification-service"
    app_env: str = "development"
    app_port: int = 8005
    log_level: str = "INFO"

    database_url: str

    jwt_algorithm: str = "RS256"
    jwt_public_key_path: str = "../user-service/keys/jwt_public.pem"

    internal_api_key: str
    user_service_url: str
    http_timeout_seconds: float = 5

    rabbitmq_url: str
    rabbitmq_exchange: str = "ecommerce.events"
    rabbitmq_queue: str = "notification-service.events"

    smtp_host: str = "127.0.0.1"
    smtp_port: int = 1025
    smtp_from: str = "no-reply@example.com"
    smtp_from_name: str = "MercaTech"
    email_max_retries: int = 3

    cors_origins: str = "http://localhost:4200"

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
