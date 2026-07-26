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

    kafka_enabled: bool = False
    kafka_bootstrap_servers: str = "localhost:9092"
    kafka_client_id: str = "store-locator-api"
    kafka_store_events_topic: str = "store-events"
    kafka_user_events_topic: str = "user-events"
    kafka_auth_events_topic: str = "auth-events"

    mongo_enabled: bool = False
    mongo_url: str = "mongodb://localhost:27017"
    mongo_database: str = "store_locator"
    mongo_search_logs_collection: str = "search_logs"
    mongo_activity_logs_collection: str = "activity_logs"

    celery_broker_url: str = "redis://localhost:6379/1"
    celery_result_backend: str = "redis://localhost:6379/2"
    outbox_publish_batch_size: int = 50
    outbox_retry_base_seconds: int = 30
    outbox_retry_max_seconds: int = 1800

    geocoder_provider: str = "nominatim"
    geocoder_user_agent: str = "store-locator-app"
    search_results_limit: int = 100

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
    )


settings = Settings()
