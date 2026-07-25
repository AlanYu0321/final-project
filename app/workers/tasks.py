from app.db.session import sessionLocal
from app.services.kafka import kafka_publisher
from app.services.outbox import publish_pending_outbox_events
from app.workers.celery_app import celery_app


@celery_app.task(
    name="outbox.publish_pending",
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_jitter=True,
    max_retries=5,
)
def publish_pending_outbox_task(limit: int | None = None) -> dict[str, int]:
    """Publish queued outbox events to Kafka from a Celery worker."""
    kafka_publisher.start()
    db = sessionLocal()
    try:
        return publish_pending_outbox_events(db, limit=limit)
    finally:
        db.close()
        kafka_publisher.stop()
