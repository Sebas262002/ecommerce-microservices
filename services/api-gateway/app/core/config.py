from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Lee la configuración desde el archivo .env (equivale al application.yml de Spring Cloud Gateway)."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "api-gateway"
    app_env: str = "development"
    app_port: int = 8000
    log_level: str = "INFO"

    user_service_url: str
    product_service_url: str
    payment_service_url: str
    order_service_url: str
    notification_service_url: str
    http_timeout_seconds: float = 10

    cors_origins: str = "http://localhost:4200"

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def services(self) -> dict[str, str]:
        """nombre del servicio -> URL base."""
        return {
            "user-service": self.user_service_url,
            "product-service": self.product_service_url,
            "payment-service": self.payment_service_url,
            "order-service": self.order_service_url,
            "notification-service": self.notification_service_url,
        }


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
