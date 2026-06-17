from app.services.geocoding import GeocodingTimeoutError


def test_search_by_coordinates_sorts_nearest_first(client, make_store) -> None:
    """Test that coordinate search returns stores sorted by distance."""
    make_store(store_id="S0001", latitude=41.001, longitude=-87.001, services=["pickup"])
    make_store(store_id="S0002", latitude=41.05, longitude=-87.05, services=["pickup"])

    response = client.post(
        "/api/stores/search",
        json={
            "latitude": 41.0,
            "longitude": -87.0,
            "radius_miles": 10,
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert [store["store_id"] for store in body["stores"]] == ["S0001", "S0002"]
    assert body["metadata"]["result_count"] == 2


def test_search_by_postal_code_uses_geocoder(client, make_store, monkeypatch) -> None:
    """Test that postal-code searches resolve coordinates through the geocoder."""
    make_store(store_id="S0001", latitude=41.001, longitude=-87.001, services=["pickup"])
    monkeypatch.setattr("app.api.public_stores.geocode_postal_code", lambda postal_code: (41.0, -87.0))

    response = client.post(
        "/api/stores/search",
        json={"postal_code": "60601", "radius_miles": 10},
    )

    assert response.status_code == 200
    assert response.json()["metadata"]["search_latitude"] == 41.0


def test_search_applies_services_and_filter(client, make_store) -> None:
    """Test that search filters by requested services and store types."""
    make_store(store_id="S0001", services=["pickup", "pharmacy"])
    make_store(store_id="S0002", latitude=41.01, longitude=-87.01, services=["pickup"])

    response = client.post(
        "/api/stores/search",
        json={
            "latitude": 41.0,
            "longitude": -87.0,
            "radius_miles": 10,
            "services": ["pickup", "pharmacy"],
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert [store["store_id"] for store in body["stores"]] == ["S0001"]


def test_search_open_now_filters_closed_stores(client, make_store) -> None:
    """Test that open-now search excludes closed stores."""
    always_open_hours = {
        "mon": "00:00-24:00",
        "tue": "00:00-24:00",
        "wed": "00:00-24:00",
        "thu": "00:00-24:00",
        "fri": "00:00-24:00",
        "sat": "00:00-24:00",
        "sun": "00:00-24:00",
    }
    always_closed_hours = {
        "mon": "closed",
        "tue": "closed",
        "wed": "closed",
        "thu": "closed",
        "fri": "closed",
        "sat": "closed",
        "sun": "closed",
    }
    make_store(store_id="S0001", hours=always_open_hours)
    make_store(store_id="S0002", latitude=41.01, longitude=-87.01, hours=always_closed_hours)

    response = client.post(
        "/api/stores/search",
        json={
            "latitude": 41.0,
            "longitude": -87.0,
            "radius_miles": 10,
            "open_now": True,
        },
    )

    assert response.status_code == 200
    assert [store["store_id"] for store in response.json()["stores"]] == ["S0001"]


def test_search_rate_limit_returns_429_after_minute_limit(client, make_store) -> None:
    """Test that repeated public searches hit the minute rate limit."""
    make_store(store_id="S0001")

    for _ in range(10):
        response = client.post(
            "/api/stores/search",
            json={"latitude": 41.0, "longitude": -87.0, "radius_miles": 10},
        )
        assert response.status_code == 200

    blocked = client.post(
        "/api/stores/search",
        json={"latitude": 41.0, "longitude": -87.0, "radius_miles": 10},
    )

    assert blocked.status_code == 429
    assert blocked.json()["detail"] == "Too many requests in the last minute"


def test_search_returns_504_when_geocoder_times_out(client, monkeypatch) -> None:
    """Test that geocoder timeouts become gateway timeout responses."""
    monkeypatch.setattr(
        "app.api.public_stores.geocode_address",
        lambda address: (_ for _ in ()).throw(GeocodingTimeoutError("timeout")),
    )

    response = client.post(
        "/api/stores/search",
        json={"address": "100 Main Street, Chicago, IL", "radius_miles": 10},
    )

    assert response.status_code == 504
    assert response.json()["detail"] == "Geocoding service timed out"
