from contextlib import asynccontextmanager

from sqlalchemy import text

from fastapi import FastAPI

from app.api.admin_activity import router as admin_activity_router
from app.api.admin_stores import router as admin_stores_router
from app.api.admin_users import router as admin_users_router
from app.api.auth import router as auth_router
from app.api.public_stores import router as public_stores_router
from app.core.config import settings
from app.db.session import engine
from app.services.cache import cache
from app.services.kafka import kafka_publisher
from app.services.mongodb import mongo_analytics


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Start and stop process-level integrations."""
    kafka_publisher.start()
    mongo_analytics.start()
    try:
        yield
    finally:
        mongo_analytics.stop()
        kafka_publisher.stop()


app = FastAPI(title=settings.app_name, version=settings.app_version, lifespan=lifespan)


def _database_health() -> dict[str, str]:
    """Check whether the configured database accepts a simple query."""
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return {"status": "ok"}
    except Exception:
        return {"status": "error"}


def _redis_health() -> dict[str, str]:
    """Return the configured cache backend health details."""
    return cache.health_status()


def _mongo_health() -> dict[str, str]:
    """Return the configured MongoDB analytics health details."""
    return mongo_analytics.health_status()


@app.get("/health")
def health():
    """Return combined application, database, cache, Kafka, and MongoDB health details."""
    database_status = _database_health()
    redis_status = _redis_health()
    kafka_status = kafka_publisher.health_status()
    mongo_status = _mongo_health()
    overall_status = (
        "ok"
        if database_status["status"] == "ok" and redis_status["status"] in {"ok", "fallback"}
        and kafka_status["status"] in {"ok", "disabled"}
        and mongo_status["status"] in {"ok", "disabled"}
        else "error"
    )
    return {
        "status": overall_status,
        "app": {
            "name": settings.app_name,
            "version": settings.app_version,
            "environment": settings.app_env,
        },
        "database": database_status,
        "redis": redis_status,
        "kafka": kafka_status,
        "mongodb": mongo_status,
    }

@app.get("/")
def index():
    """Return the root endpoint greeting."""
    return "Hello World!!!"

app.include_router(auth_router)
app.include_router(public_stores_router)
app.include_router(admin_stores_router)
app.include_router(admin_users_router)
app.include_router(admin_activity_router)
