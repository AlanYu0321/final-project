from datetime import datetime, timedelta, timezone
import json
import sys
from types import ModuleType, SimpleNamespace

import jwt
import pytest

from app import main
from app.core.permissions import get_current_user, require_roles
from app.core import rate_limit
from app.db import session as db_session_module
from app.models.outbox import OutboxEvent
from app.services import cache as cache_module
from app.services import geocoding, kafka, mongodb, outbox
from app.utils import validators
from app.workers import tasks


class FakeRedis:
    def __init__(self) -> None:
        self.values = {}
        self.deleted = []
        self.fail = False
        self.ping_value = True

    def get(self, key: str):
        if self.fail:
            raise cache_module.redis.RedisError("redis down")
        return self.values.get(key)

    def setex(self, key: str, ttl_seconds: int, value: str) -> None:
        if self.fail:
            raise cache_module.redis.RedisError("redis down")
        self.values[key] = value

    def delete(self, *keys: str) -> None:
        if self.fail:
            raise cache_module.redis.RedisError("redis down")
        self.deleted.extend(keys)
        for key in keys:
            self.values.pop(key, None)

    def ping(self) -> bool:
        if self.fail:
            raise cache_module.redis.RedisError("redis down")
        return self.ping_value


def test_memory_cache_expires_and_clears_values() -> None:
    """Test memory cache hit, expiry, delete, clear, and health branches."""
    cache = cache_module.MemoryCache()

    assert cache.get("missing") is None
    cache.set("fresh", {"value": 1}, ttl_seconds=60)
    assert cache.get("fresh") == {"value": 1}

    cache.set("expired", "old", ttl_seconds=0)
    assert cache.get("expired") is None

    cache.delete("fresh")
    assert cache.get("fresh") is None
    cache.set("another", "value", ttl_seconds=60)
    cache.clear()
    assert cache.get("another") is None
    assert cache.health_status() == {"backend": "memory", "status": "ok"}


def test_redis_cache_uses_redis_and_fallback(monkeypatch) -> None:
    """Test Redis cache success paths and RedisError fallback paths."""
    fake_redis = FakeRedis()
    monkeypatch.setattr(cache_module.redis.Redis, "from_url", lambda *args, **kwargs: fake_redis)
    cache = cache_module.RedisCache("redis://example/0")

    assert cache.get("missing") is None
    cache.set("key", {"nested": True}, ttl_seconds=30)
    assert cache.get("key") == {"nested": True}
    assert cache._used_keys == {"key"}
    assert cache.health_status() == {"backend": "redis", "status": "ok"}

    fake_redis.ping_value = False
    assert cache.health_status() == {"backend": "redis", "status": "error"}

    cache.delete("key")
    assert "key" in fake_redis.deleted
    assert cache._used_keys == set()

    fake_redis.fail = True
    cache.set("fallback", {"offline": True}, ttl_seconds=30)
    assert cache.get("fallback") == {"offline": True}
    cache.delete("fallback")
    assert cache.get("fallback") is None
    cache.set("fallback", "value", ttl_seconds=30)
    cache._used_keys.add("fallback")
    cache.clear()
    assert cache.get("fallback") is None
    assert cache.health_status() == {"backend": "redis", "status": "fallback"}


class FakeRateRedis:
    def __init__(self) -> None:
        self.counts = {}
        self.expired = []
        self.deleted = []
        self.fail = False

    def incr(self, key: str) -> int:
        if self.fail:
            raise rate_limit.redis.RedisError("redis down")
        self.counts[key] = self.counts.get(key, 0) + 1
        return self.counts[key]

    def expire(self, key: str, window_seconds: int) -> None:
        self.expired.append((key, window_seconds))

    def ttl(self, key: str) -> int:
        return 12

    def scan_iter(self, match: str):
        return iter(["rate_limit:old"])

    def delete(self, *keys: str) -> None:
        if self.fail:
            raise rate_limit.redis.RedisError("redis down")
        self.deleted.extend(keys)


def test_redis_rate_limiter_counts_limits_clears_and_falls_back(monkeypatch) -> None:
    """Test Redis rate limiter success, limit, clear, and fallback branches."""
    fake_redis = FakeRateRedis()
    monkeypatch.setattr(rate_limit.redis.Redis, "from_url", lambda *args, **kwargs: fake_redis)
    limiter = rate_limit.RedisRateLimiter("redis://example/0")

    assert limiter.hit("rate_limit:ip:minute", limit=2, window_seconds=60) == (1, 0)
    assert fake_redis.expired == [("rate_limit:ip:minute", 60)]
    assert limiter.hit("rate_limit:ip:minute", limit=2, window_seconds=60) == (2, 0)
    assert limiter.hit("rate_limit:ip:minute", limit=2, window_seconds=60) == (3, 12)

    limiter.clear()
    assert set(fake_redis.deleted) == {"rate_limit:ip:minute", "rate_limit:old"}

    fake_redis.fail = True
    assert limiter.hit("rate_limit:fallback", limit=1, window_seconds=60) == (1, 0)
    limiter.clear()
    assert limiter.fallback.storage == {}


def test_public_rate_limit_uses_forwarded_ip_and_hour_limit() -> None:
    """Test public search rate limit headers and hour-limit response path."""
    request = SimpleNamespace(
        headers={"x-forwarded-for": "203.0.113.10, 10.0.0.1"},
        client=SimpleNamespace(host="127.0.0.1"),
    )
    response = SimpleNamespace(headers={})

    assert rate_limit._client_ip(request) == "203.0.113.10"
    for _ in range(10):
        rate_limit.rate_limit_public_search(request, response)

    with pytest.raises(Exception) as blocked:
        rate_limit.rate_limit_public_search(request, response)

    assert blocked.value.status_code == 429
    assert blocked.value.headers["Retry-After"]


def test_public_rate_limit_hour_limit(monkeypatch) -> None:
    """Test hour-limit branch when minute limit has remaining quota."""
    calls = []

    class FakeLimiter:
        def hit(self, key: str, limit: int, window_seconds: int):
            calls.append((key, limit, window_seconds))
            if window_seconds == 60:
                return 1, 0
            return 101, 30

    monkeypatch.setattr(rate_limit, "rate_limiter", FakeLimiter())
    request = SimpleNamespace(headers={}, client=SimpleNamespace(host="127.0.0.1"))
    response = SimpleNamespace(headers={})

    with pytest.raises(Exception) as blocked:
        rate_limit.rate_limit_public_search(request, response)

    assert blocked.value.status_code == 429
    assert blocked.value.detail == "Too many requests in the last hour"
    assert calls == [
        ("rate_limit:127.0.0.1:minute", 10, 60),
        ("rate_limit:127.0.0.1:hour", 100, 3600),
    ]


class FakeLocation:
    latitude = "41.1"
    longitude = "-87.2"


class FakeGeolocator:
    def __init__(self, result=None, error=None) -> None:
        self.result = result
        self.error = error
        self.queries = []

    def geocode(self, query: str):
        self.queries.append(query)
        if self.error:
            raise self.error
        return self.result


def test_geocoding_uses_cache_before_geocoder(monkeypatch) -> None:
    """Test that cached geocoding results avoid external geocoder calls."""
    fake_geolocator = FakeGeolocator(result=FakeLocation())
    monkeypatch.setattr(geocoding, "geolocator", fake_geolocator)
    monkeypatch.setattr(geocoding.cache, "get", lambda key: [41.5, -87.5])

    assert geocoding.geocode_address(" 100 Main St ") == (41.5, -87.5)
    assert fake_geolocator.queries == []


def test_geocoding_success_sets_cache(monkeypatch) -> None:
    """Test successful postal-code geocoding and cache writes."""
    stored = {}
    fake_geolocator = FakeGeolocator(result=FakeLocation())
    monkeypatch.setattr(geocoding, "geolocator", fake_geolocator)
    monkeypatch.setattr(geocoding.cache, "get", lambda key: None)
    monkeypatch.setattr(
        geocoding.cache,
        "set",
        lambda key, value, ttl_seconds: stored.update(
            {"key": key, "value": value, "ttl_seconds": ttl_seconds}
        ),
    )

    assert geocoding.geocode_postal_code("60601") == (41.1, -87.2)
    assert fake_geolocator.queries == ["60601, USA"]
    assert stored == {
        "key": "geocode:postal_code:60601",
        "value": (41.1, -87.2),
        "ttl_seconds": geocoding.GEOCODE_TTL_SECONDS,
    }


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (geocoding.GeocoderTimedOut("timeout"), geocoding.GeocodingTimeoutError),
        (geocoding.GeocoderUnavailable("unavailable"), geocoding.GeocodingError),
        (geocoding.GeocoderServiceError("service error"), geocoding.GeocodingError),
    ],
)
def test_geocoding_maps_geopy_errors(monkeypatch, error, expected) -> None:
    """Test geopy exceptions are translated into app geocoding errors."""
    monkeypatch.setattr(geocoding, "geolocator", FakeGeolocator(error=error))
    monkeypatch.setattr(geocoding.cache, "get", lambda key: None)

    with pytest.raises(expected):
        geocoding.geocode_address("100 Main St")


def test_geocoding_raises_lookup_error_for_empty_result(monkeypatch) -> None:
    """Test missing geocoder results become lookup errors."""
    monkeypatch.setattr(geocoding, "geolocator", FakeGeolocator(result=None))
    monkeypatch.setattr(geocoding.cache, "get", lambda key: None)

    with pytest.raises(geocoding.GeocodingLookupError):
        geocoding.geocode_address("Nowhere")


def test_public_search_maps_lookup_and_service_geocoding_errors(client, monkeypatch) -> None:
    """Test public search response mapping for geocoding lookup and service errors."""
    monkeypatch.setattr(
        "app.api.public_stores.geocode_address",
        lambda address: (_ for _ in ()).throw(geocoding.GeocodingLookupError("not found")),
    )

    lookup_response = client.post(
        "/api/stores/search",
        json={"address": "unknown", "radius_miles": 10},
    )

    monkeypatch.setattr(
        "app.api.public_stores.geocode_address",
        lambda address: (_ for _ in ()).throw(geocoding.GeocodingError("offline")),
    )

    service_response = client.post(
        "/api/stores/search",
        json={"address": "unknown", "radius_miles": 10},
    )

    assert lookup_response.status_code == 400
    assert lookup_response.json()["detail"] == "not found"
    assert service_response.status_code == 503
    assert service_response.json()["detail"] == "Geocoding service unavailable"


def test_public_search_records_mongodb_search_log(client, make_store, monkeypatch) -> None:
    """Test successful public searches are written to MongoDB analytics."""
    logged = []
    make_store(store_id="SLOG1", latitude=41.001, longitude=-87.001)
    monkeypatch.setattr(
        "app.api.public_stores.mongo_analytics.record_search",
        lambda **kwargs: logged.append(kwargs),
    )

    response = client.post(
        "/api/stores/search",
        headers={"x-forwarded-for": "203.0.113.20"},
        json={
            "latitude": 41.0,
            "longitude": -87.0,
            "radius_miles": 10,
            "services": ["pickup"],
            "open_now": False,
        },
    )

    assert response.status_code == 200
    assert logged == [
        {
            "client_ip": "203.0.113.20",
            "search_mode": "coordinates",
            "query": {
                "address": None,
                "postal_code": None,
                "latitude": 41.0,
                "longitude": -87.0,
            },
            "filters": {
                "radius_miles": 10.0,
                "services": ["pickup"],
                "store_types": [],
                "open_now": False,
            },
            "resolved_location": {"latitude": 41.0, "longitude": -87.0},
            "result_count": 1,
        }
    ]


class FakeMessage:
    def topic(self) -> str:
        return "events"

    def partition(self) -> int:
        return 1

    def offset(self) -> int:
        return 42


class FakeProducer:
    last_config = None

    def __init__(
        self,
        *,
        fail_first: bool = False,
        flush_remaining: int = 0,
        delivery_error: Exception | None = None,
        produce_error: Exception | None = None,
    ) -> None:
        self.fail_first = fail_first
        self.flush_remaining = flush_remaining
        self.delivery_error = delivery_error
        self.produce_error = produce_error
        self.produced = []
        self.polled = []
        self.flushed = []

    @classmethod
    def from_config(cls, config):
        cls.last_config = config
        return cls()

    def produce(self, *, topic, key, value, callback) -> None:
        if self.produce_error:
            raise self.produce_error
        if self.fail_first:
            self.fail_first = False
            raise BufferError("queue full")
        self.produced.append({"topic": topic, "key": key, "value": value})
        callback(self.delivery_error, FakeMessage())

    def poll(self, timeout: int) -> None:
        self.polled.append(timeout)

    def flush(self, timeout: int) -> int:
        self.flushed.append(timeout)
        return self.flush_remaining


def enabled_publisher(producer=None) -> kafka.KafkaPublisher:
    publisher = kafka.KafkaPublisher()
    publisher.enabled = True
    publisher._producer = producer
    return publisher


def test_kafka_start_stop_publish_and_health(monkeypatch) -> None:
    """Test Kafka publisher start, publish, stop, and health states."""
    fake_module = ModuleType("confluent_kafka")
    fake_module.Producer = FakeProducer.from_config
    monkeypatch.setitem(__import__("sys").modules, "confluent_kafka", fake_module)

    publisher = enabled_publisher()
    assert publisher.health_status() == {"enabled": "true", "status": "not_started"}

    publisher.start()
    assert FakeProducer.last_config["enable.idempotence"] is True
    assert publisher.health_status() == {"enabled": "true", "status": "ok"}

    publisher.publish("events", {"b": 2, "a": 1}, key="store-1")
    assert publisher._producer.produced == [
        {
            "topic": "events",
            "key": b"store-1",
            "value": b'{"a":1,"b":2}',
        }
    ]

    publisher.stop()
    assert publisher._producer is None


def test_kafka_disabled_publish_is_noop() -> None:
    """Test disabled Kafka publisher returns disabled health and no-ops."""
    publisher = kafka.KafkaPublisher()
    publisher.enabled = False
    publisher.publish("topic", {"event": "ignored"})
    publisher.start()

    assert publisher.health_status() == {"enabled": "false", "status": "disabled"}


def test_kafka_publish_requires_started_producer() -> None:
    """Test enabled Kafka publisher raises before producer startup."""
    with pytest.raises(RuntimeError, match="has not been started"):
        enabled_publisher().publish("events", {})


def test_kafka_publish_retries_after_buffer_error() -> None:
    """Test producer queue saturation is retried after polling."""
    producer = FakeProducer(fail_first=True)
    publisher = enabled_publisher(producer)

    publisher.publish("events", {"ok": True})

    assert producer.polled == [1]
    assert len(producer.produced) == 1


def test_kafka_publish_reports_flush_timeout_and_delivery_errors() -> None:
    """Test Kafka publish failure branches after produce succeeds."""
    timeout_publisher = enabled_publisher(FakeProducer(flush_remaining=2))
    with pytest.raises(RuntimeError, match="2 undelivered"):
        timeout_publisher.publish("events", {})

    delivery_publisher = enabled_publisher(FakeProducer(delivery_error=RuntimeError("not delivered")))
    with pytest.raises(RuntimeError, match="not delivered"):
        delivery_publisher.publish("events", {})
    assert delivery_publisher.health_status() == {
        "enabled": "true",
        "status": "error",
        "error": "not delivered",
    }


def test_kafka_publish_records_unexpected_errors() -> None:
    """Test unexpected producer errors update publisher health."""
    publisher = enabled_publisher(FakeProducer(produce_error=ValueError("boom")))

    with pytest.raises(ValueError, match="boom"):
        publisher.publish("events", {})

    assert publisher.health_status() == {
        "enabled": "true",
        "status": "error",
        "error": "boom",
    }


class FakeMongoCursor:
    def __init__(self, documents: list[dict]) -> None:
        self.documents = documents
        self.sort_args = None
        self.limit_value = None

    def sort(self, *args):
        self.sort_args = args
        return self

    def limit(self, limit: int):
        self.limit_value = limit
        return self.documents[:limit]


class FakeMongoCollection:
    def __init__(self) -> None:
        self.indexes = []
        self.inserted = []
        self.documents = []
        self.fail_writes = False
        self.fail_reads = False

    def create_index(self, index) -> None:
        self.indexes.append(index)

    def insert_one(self, document: dict) -> None:
        if self.fail_writes:
            raise RuntimeError("write failed")
        self.inserted.append(document)
        self.documents.append(document)

    def find(self, query: dict):
        if self.fail_reads:
            raise RuntimeError("read failed")
        return FakeMongoCursor(self.documents)


class FakeMongoDatabase:
    def __init__(self) -> None:
        self.collections = {}

    def __getitem__(self, name: str) -> FakeMongoCollection:
        self.collections.setdefault(name, FakeMongoCollection())
        return self.collections[name]


class FakeMongoAdmin:
    def __init__(self, client) -> None:
        self.client = client

    def command(self, command: str) -> dict:
        if self.client.fail_ping:
            raise RuntimeError("ping failed")
        return {"ok": 1}


class FakeMongoClient:
    last_url = None
    last_kwargs = None

    def __init__(self, url: str, **kwargs) -> None:
        FakeMongoClient.last_url = url
        FakeMongoClient.last_kwargs = kwargs
        self.databases = {}
        self.admin = FakeMongoAdmin(self)
        self.closed = False
        self.fail_ping = False

    def __getitem__(self, name: str) -> FakeMongoDatabase:
        self.databases.setdefault(name, FakeMongoDatabase())
        return self.databases[name]

    def close(self) -> None:
        self.closed = True


def test_mongodb_disabled_is_noop() -> None:
    """Test disabled MongoDB analytics no-ops and reports disabled health."""
    analytics = mongodb.MongoAnalytics()
    analytics.enabled = False

    analytics.start()
    analytics.record_search(
        client_ip="127.0.0.1",
        search_mode="coordinates",
        query={},
        filters={},
        resolved_location={"latitude": 1.0, "longitude": 2.0},
        result_count=0,
    )

    assert analytics.list_search_logs() == []
    assert analytics.list_activity_logs() == []
    assert analytics.health_status() == {"enabled": "false", "status": "disabled"}


def test_mongodb_start_records_lists_health_and_stop(monkeypatch) -> None:
    """Test MongoDB analytics startup, inserts, reads, health, and shutdown."""
    fake_module = ModuleType("pymongo")
    fake_module.ASCENDING = 1
    fake_module.DESCENDING = -1
    fake_module.MongoClient = FakeMongoClient
    monkeypatch.setitem(sys.modules, "pymongo", fake_module)
    monkeypatch.setattr(mongodb.settings, "mongo_url", "mongodb://mongo:27017")
    monkeypatch.setattr(mongodb.settings, "mongo_database", "store_locator")
    monkeypatch.setattr(mongodb.settings, "mongo_search_logs_collection", "search_logs")
    monkeypatch.setattr(mongodb.settings, "mongo_activity_logs_collection", "activity_logs")

    analytics = mongodb.MongoAnalytics()
    analytics.enabled = True
    analytics.start()

    assert FakeMongoClient.last_url == "mongodb://mongo:27017"
    assert FakeMongoClient.last_kwargs == {"serverSelectionTimeoutMS": 500}
    assert analytics.health_status() == {"enabled": "true", "status": "ok"}

    actor = SimpleNamespace(user_id="U1", email="admin@test.com", role="admin")
    analytics.record_search(
        client_ip="203.0.113.20",
        search_mode="postal_code",
        query={"postal_code": "60601"},
        filters={"radius_miles": 10},
        resolved_location={"latitude": 41.0, "longitude": -87.0},
        result_count=3,
    )
    analytics.record_activity(
        event_type="store.created",
        entity_type="store",
        entity_id="S1",
        actor=actor,
        data={"status": "active"},
    )

    search_logs = analytics.list_search_logs(limit=1)
    activity_logs = analytics.list_activity_logs(limit=1)

    assert search_logs[0]["client_ip"] == "203.0.113.20"
    assert activity_logs[0]["actor"] == {
        "user_id": "U1",
        "email": "admin@test.com",
        "role": "admin",
    }
    assert activity_logs[0]["entity"] == {"type": "store", "id": "S1"}

    client = analytics._client
    analytics.stop()
    assert client.closed is True
    assert analytics._client is None


def test_mongodb_records_errors_without_raising(monkeypatch) -> None:
    """Test MongoDB analytics stores startup/read/write errors as health details."""
    analytics = mongodb.MongoAnalytics()
    analytics.enabled = True
    assert analytics.health_status() == {"enabled": "true", "status": "not_started"}

    analytics._database = FakeMongoDatabase()
    analytics.search_logs.fail_writes = True
    analytics.record_search(
        client_ip="127.0.0.1",
        search_mode="coordinates",
        query={},
        filters={},
        resolved_location={"latitude": 1.0, "longitude": 2.0},
        result_count=0,
    )
    assert analytics._last_error == "write failed"

    analytics.search_logs.fail_reads = True
    assert analytics.list_search_logs() == []
    assert analytics._last_error == "read failed"

    analytics._client = FakeMongoClient("mongodb://example")
    analytics._client.fail_ping = True
    assert analytics.health_status() == {
        "enabled": "true",
        "status": "error",
        "error": "ping failed",
    }


def test_outbox_skips_when_kafka_disabled(db_session, monkeypatch) -> None:
    """Test outbox helpers no-op when Kafka is disabled."""
    monkeypatch.setattr(outbox.settings, "kafka_enabled", False)

    event = outbox.add_outbox_event(
        db=db_session,
        topic="events",
        message_key="key",
        event_type="created",
        aggregate_type="store",
        aggregate_id="S1",
        payload={"store_id": "S1"},
    )

    assert event is None
    assert outbox.publish_pending_outbox_events(db_session) == {"published": 0, "failed": 0}


def test_outbox_adds_and_publishes_pending_events(db_session, monkeypatch) -> None:
    """Test pending outbox rows are published and marked published."""
    published = []
    monkeypatch.setattr(outbox.settings, "kafka_enabled", True)
    monkeypatch.setattr(
        outbox.kafka_publisher,
        "publish",
        lambda topic, event, key=None: published.append((topic, event, key)),
    )

    event = outbox.add_outbox_event(
        db=db_session,
        topic="store-events",
        message_key="S1",
        event_type="store.created",
        aggregate_type="store",
        aggregate_id="S1",
        payload={"name": "Store"},
    )
    db_session.commit()

    result = outbox.publish_pending_outbox_events(db_session, limit=5)

    assert result == {"published": 1, "failed": 0}
    assert published == [("store-events", {"name": "Store", "event_id": event.event_id}, "S1")]
    db_session.refresh(event)
    assert event.status == "published"
    assert event.published_at is not None
    assert event.last_error is None


def test_outbox_records_failed_publish_with_retry(db_session, monkeypatch) -> None:
    """Test failed publishes update status, attempts, error, and retry time."""
    monkeypatch.setattr(outbox.settings, "kafka_enabled", True)
    monkeypatch.setattr(outbox.settings, "outbox_retry_base_seconds", 10)
    monkeypatch.setattr(outbox.settings, "outbox_retry_max_seconds", 60)
    monkeypatch.setattr(
        outbox.kafka_publisher,
        "publish",
        lambda topic, event, key=None: (_ for _ in ()).throw(RuntimeError("kafka down")),
    )
    event = OutboxEvent(
        topic="store-events",
        message_key="S1",
        event_type="store.created",
        aggregate_type="store",
        aggregate_id="S1",
        payload={"name": "Store"},
        next_attempt_at=datetime.now(timezone.utc) - timedelta(seconds=1),
    )
    db_session.add(event)
    db_session.commit()

    before = datetime.now(timezone.utc)
    result = outbox.publish_pending_outbox_events(db_session)

    assert result == {"published": 0, "failed": 1}
    db_session.refresh(event)
    assert event.status == "failed"
    assert event.attempts == 1
    assert event.last_error == "kafka down"
    assert event.next_attempt_at.replace(tzinfo=timezone.utc) >= before + timedelta(seconds=9)


def test_permissions_reject_bad_auth_headers_and_roles(db_session, make_user) -> None:
    """Test auth dependency rejects malformed headers and unauthorized roles."""
    viewer = make_user(role="viewer")
    role_dependency = require_roles("admin")

    with pytest.raises(Exception) as invalid_header:
        get_current_user("Token abc", db_session)
    assert invalid_header.value.status_code == 401

    with pytest.raises(Exception) as forbidden:
        role_dependency(viewer)
    assert forbidden.value.status_code == 403


def test_permissions_reject_invalid_tokens_and_missing_users(db_session, monkeypatch) -> None:
    """Test token decode and missing-user branches in current-user dependency."""
    monkeypatch.setattr(
        "app.core.permissions.decode_token",
        lambda token: (_ for _ in ()).throw(jwt.InvalidTokenError("bad token")),
    )
    with pytest.raises(Exception) as invalid:
        get_current_user("Bearer token", db_session)
    assert invalid.value.status_code == 401

    monkeypatch.setattr(
        "app.core.permissions.decode_token",
        lambda token: {"user_id": 999999},
    )
    with pytest.raises(Exception) as missing:
        get_current_user("Bearer token", db_session)
    assert missing.value.status_code == 401


def test_db_get_db_yields_and_closes_session(monkeypatch) -> None:
    """Test database dependency closes sessions after yielding."""
    calls = []

    class FakeSession:
        def close(self) -> None:
            calls.append("close")

    fake_session = FakeSession()
    monkeypatch.setattr(db_session_module, "sessionLocal", lambda: fake_session)

    dependency = db_session_module.get_db()
    assert next(dependency) is fake_session
    with pytest.raises(StopIteration):
        next(dependency)
    assert calls == ["close"]


def test_main_health_helpers_and_root(monkeypatch) -> None:
    """Test main module health helper branches and root endpoint."""
    class BrokenEngine:
        def connect(self):
            raise RuntimeError("database down")

    monkeypatch.setattr(main, "engine", BrokenEngine())
    monkeypatch.setattr(main.cache, "health_status", lambda: {"backend": "memory", "status": "ok"})
    monkeypatch.setattr(main.kafka_publisher, "health_status", lambda: {"status": "disabled"})
    monkeypatch.setattr(main.mongo_analytics, "health_status", lambda: {"status": "disabled"})

    assert main._database_health() == {"status": "error"}
    assert main._redis_health() == {"backend": "memory", "status": "ok"}
    assert main._mongo_health() == {"status": "disabled"}
    assert main.health()["status"] == "error"
    assert main.index() == "Hello World!!!"


def test_validators_constants_are_available() -> None:
    """Test shared validator constants are importable."""
    assert validators.ALLOWED_USER_ROLES == {"admin", "marketer", "viewer"}
    assert "pickup" in validators.ALLOWED_SERVICES


def test_worker_publish_pending_task_closes_session(monkeypatch) -> None:
    """Test Celery task starts Kafka, delegates publishing, and closes the session."""
    calls = []

    class FakeSession:
        def close(self) -> None:
            calls.append("close")

    fake_session = FakeSession()
    monkeypatch.setattr(tasks.kafka_publisher, "start", lambda: calls.append("start"))
    monkeypatch.setattr(tasks.kafka_publisher, "stop", lambda: calls.append("stop"))
    monkeypatch.setattr(tasks, "sessionLocal", lambda: fake_session)
    monkeypatch.setattr(
        tasks,
        "publish_pending_outbox_events",
        lambda db, limit=None: {"db": db is fake_session, "limit": limit},
    )

    result = tasks.publish_pending_outbox_task.run(limit=3)

    assert result == {"db": True, "limit": 3}
    assert calls == ["start", "close", "stop"]


def test_auth_records_success_and_failed_activity(client, make_user, monkeypatch) -> None:
    """Test auth routes write success and failure activity logs."""
    logs = []
    make_user(email="admin@test.com", password="Password123!", role="admin", user_id="U1001")
    monkeypatch.setattr("app.api.auth.mongo_analytics.record_activity", lambda **kwargs: logs.append(kwargs))

    success = client.post(
        "/api/auth/login",
        json={"email": "admin@test.com", "password": "Password123!"},
    )
    failed = client.post(
        "/api/auth/login",
        json={"email": "admin@test.com", "password": "wrong"},
    )

    assert success.status_code == 200
    assert failed.status_code == 401
    assert [log["event_type"] for log in logs] == ["auth.login_succeeded", "auth.login_failed"]
    assert logs[0]["entity_id"] == "U1001"
    assert logs[1]["entity_id"] == "admin@test.com"


def test_admin_routes_record_activity_logs(client, make_user, auth_headers, weekly_hours, monkeypatch) -> None:
    """Test admin store and user writes create activity logs."""
    logs = []
    admin = make_user(email="admin@test.com", role="admin", user_id="U1001")
    monkeypatch.setattr(
        "app.api.admin_stores.mongo_analytics.record_activity",
        lambda **kwargs: logs.append(kwargs),
    )
    monkeypatch.setattr(
        "app.api.admin_users.mongo_analytics.record_activity",
        lambda **kwargs: logs.append(kwargs),
    )

    store_response = client.post(
        "/api/admin/stores/",
        headers=auth_headers(admin),
        json={
            "store_id": "S9001",
            "name": "Logged Store",
            "store_type": "regular",
            "status": "active",
            "latitude": 41.0,
            "longitude": -87.0,
            "address_street": "100 Main St",
            "address_city": "Chicago",
            "address_state": "IL",
            "address_postal_code": "60601",
            "address_country": "USA",
            "phone": "312-555-0100",
            "services": ["pickup"],
            "hours": weekly_hours,
        },
    )
    user_response = client.post(
        "/api/admin/users/",
        headers=auth_headers(admin),
        json={
            "email": "new-user@test.com",
            "password": "Password123!",
            "role": "viewer",
        },
    )

    assert store_response.status_code == 200
    assert user_response.status_code == 200
    assert [log["event_type"] for log in logs] == ["store.created", "user.created"]
    assert logs[0]["entity_id"] == "S9001"
    assert logs[1]["data"]["email"] == "new-user@test.com"


def test_admin_activity_endpoints_return_mongodb_logs(client, make_user, auth_headers, monkeypatch) -> None:
    """Test admin activity endpoints expose MongoDB search and audit logs."""
    admin = make_user(email="admin@test.com", role="admin", user_id="U1001")
    monkeypatch.setattr(
        "app.api.admin_activity.mongo_analytics.list_search_logs",
        lambda limit=100: [{"kind": "search", "limit": limit}],
    )
    monkeypatch.setattr(
        "app.api.admin_activity.mongo_analytics.list_activity_logs",
        lambda limit=100: [{"kind": "audit", "limit": limit}],
    )

    search_response = client.get(
        "/api/admin/activity/search-logs?limit=5",
        headers=auth_headers(admin),
    )
    audit_response = client.get(
        "/api/admin/activity/audit-logs?limit=7",
        headers=auth_headers(admin),
    )

    assert search_response.status_code == 200
    assert audit_response.status_code == 200
    assert search_response.json() == [{"kind": "search", "limit": 5}]
    assert audit_response.json() == [{"kind": "audit", "limit": 7}]
