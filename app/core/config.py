# Put all environment-driven settings here using `pydantic-settings`.
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    app_name: str = "store-locator"
    app_version: str = "1.0.0"
    app_env: str = "development"
    app_host: str = "127.0.0.1"
    app_port: int = 8000

    database_url: str
    db_schema: str = "store_locator"

    jwt_secret_key: str
    jwt_algorithm: str = "HS256"
    # access_token_expire_minutes: int = 15
    access_token_expire_days: int = 7
    refresh_token_expire_days: int = 7

    cache_backend: str = "memory"
    redis_url: str = "redis://localhost:6379/0"

    geocoder_provider: str = "nominatim"
    geocoder_user_agent: str = "store-locator-app"
    search_results_limit: int = 100

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
    )


settings = Settings()
