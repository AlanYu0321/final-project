from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from app.core.config import settings
from app.models.store import Store
from app.models.user import User
from app.services.outbox import add_outbox_event


def _now_iso() -> str:
    """Return an ISO-8601 UTC timestamp for event payloads."""
    return datetime.now(timezone.utc).isoformat()


def _actor_payload(actor: User | None) -> dict[str, Any] | None:
    """Serialize the authenticated user that triggered an event."""
    if actor is None:
        return None
    return {
        "user_id": actor.user_id,
        "email": actor.email,
        "role": actor.role,
    }


def _event(event_type: str, entity_type: str, entity_id: str, data: dict[str, Any]) -> dict[str, Any]:
    """Build a stable event envelope for Kafka consumers."""
    return {
        "event_id": str(uuid4()),
        "event_type": event_type,
        "occurred_at": _now_iso(),
        "source": "store-locator-api",
        "entity": {
            "type": entity_type,
            "id": entity_id,
        },
        "data": data,
    }


def enqueue_store_event(db: Any, event_type: str, store: Store, actor: User | None = None) -> None:
    """Add a store lifecycle event to the transactional outbox."""
    event = _event(
        event_type=event_type,
        entity_type="store",
        entity_id=store.store_id,
        data={
            "store_id": store.store_id,
            "name": store.name,
            "store_type": store.store_type,
            "status": store.status,
            "latitude": store.latitude,
            "longitude": store.longitude,
            "services": sorted(service.service_name for service in store.services),
            "actor": _actor_payload(actor),
        },
    )
    add_outbox_event(
        db=db,
        topic=settings.kafka_store_events_topic,
        message_key=store.store_id,
        event_type=event_type,
        aggregate_type="store",
        aggregate_id=store.store_id,
        payload=event,
    )


def enqueue_store_import_event(db: Any, result: Any, actor: User | None = None) -> None:
    """Add a CSV store import event to the transactional outbox."""
    event = _event(
        event_type="store.imported",
        entity_type="store_import",
        entity_id=str(uuid4()),
        data={
            "total_rows": result.total_rows,
            "created": result.created,
            "updated": result.updated,
            "failed": result.failed,
            "actor": _actor_payload(actor),
        },
    )
    add_outbox_event(
        db=db,
        topic=settings.kafka_store_events_topic,
        message_key="store-import",
        event_type="store.imported",
        aggregate_type="store_import",
        aggregate_id=event["entity"]["id"],
        payload=event,
    )


def enqueue_user_event(db: Any, event_type: str, user: User, actor: User | None = None) -> None:
    """Add a user management event to the transactional outbox."""
    event = _event(
        event_type=event_type,
        entity_type="user",
        entity_id=user.user_id,
        data={
            "user_id": user.user_id,
            "email": user.email,
            "role": user.role,
            "is_active": user.is_active,
            "actor": _actor_payload(actor),
        },
    )
    add_outbox_event(
        db=db,
        topic=settings.kafka_user_events_topic,
        message_key=user.user_id,
        event_type=event_type,
        aggregate_type="user",
        aggregate_id=user.user_id,
        payload=event,
    )


def enqueue_auth_event(db: Any, event_type: str, user: User | None, email: str | None = None) -> None:
    """Add an authentication event without including secrets or token values."""
    entity_id = user.user_id if user is not None else (email or "unknown")
    event = _event(
        event_type=event_type,
        entity_type="auth",
        entity_id=entity_id,
        data={
            "user": _actor_payload(user),
            "email": email or (user.email if user is not None else None),
        },
    )
    add_outbox_event(
        db=db,
        topic=settings.kafka_auth_events_topic,
        message_key=entity_id,
        event_type=event_type,
        aggregate_type="auth",
        aggregate_id=entity_id,
        payload=event,
    )
