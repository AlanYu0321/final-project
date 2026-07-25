from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.outbox import OutboxEvent
from app.services.kafka import kafka_publisher


def add_outbox_event(
    *,
    db: Session,
    topic: str,
    message_key: str,
    event_type: str,
    aggregate_type: str,
    aggregate_id: str,
    payload: dict[str, Any],
) -> OutboxEvent | None:
    """Persist an event in the current database transaction when Kafka is enabled."""
    if not settings.kafka_enabled:
        return None

    event = OutboxEvent(
        topic=topic,
        message_key=message_key,
        event_type=event_type,
        aggregate_type=aggregate_type,
        aggregate_id=aggregate_id,
        payload=payload,
    )
    db.add(event)
    return event


def _retry_delay(attempts: int) -> int:
    """Return bounded exponential backoff seconds for outbox retries."""
    delay = settings.outbox_retry_base_seconds * (2 ** max(0, attempts - 1))
    return min(delay, settings.outbox_retry_max_seconds)


def publish_pending_outbox_events(db: Session, limit: int | None = None) -> dict[str, int]:
    """Publish pending outbox rows to Kafka and record retry state on failure."""
    if not settings.kafka_enabled:
        return {"published": 0, "failed": 0}

    now = datetime.now(timezone.utc)
    batch_limit = limit or settings.outbox_publish_batch_size
    events = (
        db.query(OutboxEvent)
        .filter(OutboxEvent.status.in_(("pending", "failed")))
        .filter(OutboxEvent.next_attempt_at <= now)
        .order_by(OutboxEvent.id.asc())
        .with_for_update(skip_locked=True)
        .limit(batch_limit)
        .all()
    )

    published = 0
    failed = 0
    for event in events:
        payload = dict(event.payload)
        payload["event_id"] = event.event_id
        try:
            kafka_publisher.publish(event.topic, payload, key=event.message_key)
            event.status = "published"
            event.published_at = now
            event.last_error = None
            published += 1
        except Exception as exc:
            event.attempts += 1
            event.status = "failed"
            event.last_error = str(exc)
            event.next_attempt_at = now + timedelta(seconds=_retry_delay(event.attempts))
            failed += 1
        db.add(event)

    db.commit()
    return {"published": published, "failed": failed}
