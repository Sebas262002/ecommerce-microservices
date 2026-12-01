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
    app_name: str = "payment-service"
    app_env: str = "development"
    app_port: int = 8003
    log_level: str = "INFO"

    # --- Base de datos ---
    database_url: str

    # --- JWT (RS256): este servicio SOLO verifica con la clave pública ---
    jwt_algorithm: str = "RS256"
    jwt_public_key_path: str = "../user-service/keys/jwt_public.pem"

    # --- Endpoints internos ---
    internal_api_key: str

    # --- RabbitMQ: este servicio ESCUCHA eventos (es un "consumidor") ---
    rabbitmq_url: str
    rabbitmq_exchange: str = "ecommerce.events"
    rabbitmq_queue: str = "payment-service.events"  # el "buzón" propio de este servicio

    # --- CORS ---
    cors_origins: str = "http://localhost:4200"

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
