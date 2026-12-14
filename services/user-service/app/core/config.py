from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "user-service"
    app_env: str = "development"
    app_port: int = 8001
    log_level: str = "INFO"

    database_url: str


    jwt_algorithm: str = "RS256"
    jwt_private_key_path: str = "keys/jwt_private.pem"
    jwt_public_key_path: str = "keys/jwt_public.pem"
    jwt_access_token_expire_minutes: int = 30

    login_max_attempts: int = 3
    login_lock_minutes: int = 15

    internal_api_key: str

    rabbitmq_url: str
    rabbitmq_exchange: str = "ecommerce.events"

    first_admin_email: str
    first_admin_password: str

    cors_origins: str = "http://localhost:4200"

    cookie_name: str = "access_token"
    cookie_secure: bool = False
    cookie_samesite: str = "strict"

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
