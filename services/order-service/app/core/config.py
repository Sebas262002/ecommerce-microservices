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

    # --- Aplicación ---
    app_name: str = "order-service"
    app_env: str = "development"
    app_port: int = 8004
    log_level: str = "INFO"

    # --- Base de datos ---
    database_url: str

    # --- JWT (RS256): este servicio SOLO verifica con la clave pública ---
    jwt_algorithm: str = "RS256"
    jwt_public_key_path: str = "../user-service/keys/jwt_public.pem"

    # --- Llamadas a otros microservicios (clients/) ---
    internal_api_key: str                 # la X-Service-Key compartida
    user_service_url: str
    product_service_url: str
    payment_service_url: str
    http_timeout_seconds: float = 5       # RNF-03: si no responde en 5 s -> 503

    # --- RabbitMQ ---
    rabbitmq_url: str
    rabbitmq_exchange: str = "ecommerce.events"

    # --- CORS ---
    cors_origins: str = "http://localhost:4200"

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
