from __future__ import annotations

from datetime import datetime, timezone
import logging
from typing import Any

from app.core.config import settings


logger = logging.getLogger(__name__)


def _now() -> datetime:
    """Return a timezone-aware UTC timestamp for MongoDB documents."""
    return datetime.now(timezone.utc)


def _actor_payload(actor: Any | None) -> dict[str, Any] | None:
    """Serialize an optional authenticated user for activity logs."""
    if actor is None:
        return None
    return {
        "user_id": getattr(actor, "user_id", None),
        "email": getattr(actor, "email", None),
        "role": getattr(actor, "role", None),
    }


def _normalize_document(document: dict[str, Any]) -> dict[str, Any]:
    """Convert MongoDB-specific values into JSON-safe API response values."""
    normalized = dict(document)
    if "_id" in normalized:
        normalized["_id"] = str(normalized["_id"])
    return normalized


class MongoAnalytics:
    """Store flexible search and activity documents in MongoDB when enabled."""

    def __init__(self) -> None:
        self.enabled = settings.mongo_enabled
        self._client: Any | None = None
        self._database: Any | None = None
        self._last_error: str | None = None

    def start(self) -> None:
        """Initialize the MongoDB client and indexes for analytics collections."""
        if not self.enabled:
            return

        try:
            from pymongo import ASCENDING, DESCENDING, MongoClient
        except ImportError as exc:
            self._last_error = (
                "MongoDB is enabled but pymongo is not installed. "
                "Run `pip install -r requirements.txt`."
            )
            logger.error(self._last_error)
            return

        try:
            self._client = MongoClient(settings.mongo_url, serverSelectionTimeoutMS=500)
            self._database = self._client[settings.mongo_database]
            self.search_logs.create_index([("occurred_at", DESCENDING)])
            self.search_logs.create_index([("client_ip", ASCENDING), ("occurred_at", DESCENDING)])
            self.activity_logs.create_index([("occurred_at", DESCENDING)])
            self.activity_logs.create_index([("event_type", ASCENDING), ("occurred_at", DESCENDING)])
            self._last_error = None
        except Exception as exc:
            self._client = None
            self._database = None
            self._last_error = str(exc)
            logger.error("MongoDB startup failed: %s", exc)

    def stop(self) -> None:
        """Close the MongoDB client if it was started."""
        if self._client is not None:
            self._client.close()
        self._client = None
        self._database = None

    @property
    def search_logs(self) -> Any:
        """Return the configured search-log collection."""
        return self._database[settings.mongo_search_logs_collection]

    @property
    def activity_logs(self) -> Any:
        """Return the configured activity-log collection."""
        return self._database[settings.mongo_activity_logs_collection]

    def record_search(
        self,
        *,
        client_ip: str,
        search_mode: str,
        query: dict[str, Any],
        filters: dict[str, Any],
        resolved_location: dict[str, float],
        result_count: int,
    ) -> None:
        """Insert a public store-search log document."""
        if not self.enabled or self._database is None:
            return

        document = {
            "occurred_at": _now(),
            "client_ip": client_ip,
            "search_mode": search_mode,
            "query": query,
            "filters": filters,
            "resolved_location": resolved_location,
            "result_count": result_count,
        }
        self._insert(self.search_logs, document)

    def record_activity(
        self,
        *,
        event_type: str,
        entity_type: str,
        entity_id: str,
        actor: Any | None = None,
        data: dict[str, Any] | None = None,
    ) -> None:
        """Insert an auth/admin activity log document."""
        if not self.enabled or self._database is None:
            return

        document = {
            "occurred_at": _now(),
            "event_type": event_type,
            "entity": {
                "type": entity_type,
                "id": entity_id,
            },
            "actor": _actor_payload(actor),
            "data": data or {},
        }
        self._insert(self.activity_logs, document)

    def list_search_logs(self, limit: int = 100) -> list[dict[str, Any]]:
        """Return recent search logs, newest first."""
        if not self.enabled or self._database is None:
            return []
        return self._list_recent(self.search_logs, limit)

    def list_activity_logs(self, limit: int = 100) -> list[dict[str, Any]]:
        """Return recent activity logs, newest first."""
        if not self.enabled or self._database is None:
            return []
        return self._list_recent(self.activity_logs, limit)

    def _insert(self, collection: Any, document: dict[str, Any]) -> None:
        """Insert a document and remember write errors without failing the API."""
        try:
            collection.insert_one(document)
            self._last_error = None
        except Exception as exc:
            self._last_error = str(exc)
            logger.error("MongoDB insert failed: %s", exc)

    def _list_recent(self, collection: Any, limit: int) -> list[dict[str, Any]]:
        """Read recent documents and return JSON-safe dictionaries."""
        try:
            documents = collection.find({}).sort("occurred_at", -1).limit(limit)
            self._last_error = None
            return [_normalize_document(document) for document in documents]
        except Exception as exc:
            self._last_error = str(exc)
            logger.error("MongoDB read failed: %s", exc)
            return []

    def health_status(self) -> dict[str, str]:
        """Return MongoDB integration status for health checks."""
        if not self.enabled:
            return {"enabled": "false", "status": "disabled"}
        if self._client is None:
            status = {"enabled": "true", "status": "not_started"}
            if self._last_error is not None:
                status["error"] = self._last_error
            return status
        try:
            self._client.admin.command("ping")
            self._last_error = None
            return {"enabled": "true", "status": "ok"}
        except Exception as exc:
            self._last_error = str(exc)
            return {"enabled": "true", "status": "error", "error": self._last_error}


mongo_analytics = MongoAnalytics()
