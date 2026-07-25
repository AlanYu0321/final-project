from __future__ import annotations

import json
import logging
from typing import Any

from app.core.config import settings


logger = logging.getLogger(__name__)


class KafkaPublisher:
    """Publish JSON events to Kafka when Kafka is enabled."""

    def __init__(self) -> None:
        self.enabled = settings.kafka_enabled
        self._producer: Any | None = None
        self._last_error: str | None = None

    def start(self) -> None:
        """Initialize the Kafka producer for the application process."""
        if not self.enabled:
            return

        try:
            from confluent_kafka import Producer
        except ImportError as exc:
            raise RuntimeError(
                "Kafka is enabled but confluent-kafka is not installed. "
                "Run `pip install -r requirements.txt`."
            ) from exc

        self._producer = Producer(
            {
                "bootstrap.servers": settings.kafka_bootstrap_servers,
                "client.id": settings.kafka_client_id,
                "enable.idempotence": True,
                "acks": "all",
            }
        )
        self._last_error = None

    def stop(self) -> None:
        """Flush any queued Kafka messages before shutdown."""
        if self._producer is not None:
            self._producer.flush(5)
        self._producer = None

    def publish(self, topic: str, event: dict[str, Any], key: str | None = None) -> None:
        """Queue a JSON event for Kafka delivery."""
        if not self.enabled:
            return
        if self._producer is None:
            raise RuntimeError("Kafka producer has not been started")

        self._last_error = None
        payload = json.dumps(event, separators=(",", ":"), sort_keys=True, default=str).encode("utf-8")
        message_key = key.encode("utf-8") if key is not None else None

        def delivery_report(error: Any, message: Any) -> None:
            if error is not None:
                self._last_error = str(error)
                logger.error("Kafka delivery failed for topic %s: %s", topic, error)
            else:
                self._last_error = None
                logger.debug(
                    "Kafka event delivered to %s[%s]@%s",
                    message.topic(),
                    message.partition(),
                    message.offset(),
                )

        try:
            self._producer.produce(
                topic=topic,
                key=message_key,
                value=payload,
                callback=delivery_report,
            )
            self._producer.poll(0)
        except BufferError:
            self._producer.poll(1)
            self._producer.produce(
                topic=topic,
                key=message_key,
                value=payload,
                callback=delivery_report,
            )
        except Exception as exc:
            self._last_error = str(exc)
            raise

        remaining = self._producer.flush(5)
        if remaining:
            raise RuntimeError(f"Kafka publish timed out with {remaining} undelivered message(s)")
        if self._last_error is not None:
            raise RuntimeError(self._last_error)

    def health_status(self) -> dict[str, str]:
        """Return the current Kafka publisher status."""
        if not self.enabled:
            return {"enabled": "false", "status": "disabled"}
        if self._producer is None:
            return {"enabled": "true", "status": "not_started"}
        if self._last_error is not None:
            return {"enabled": "true", "status": "error", "error": self._last_error}
        return {"enabled": "true", "status": "ok"}


kafka_publisher = KafkaPublisher()
