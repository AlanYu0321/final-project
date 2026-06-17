from sqlalchemy import inspect


def test_sqlite_test_database_contains_expected_tables(db_session) -> None:
    """Test that the SQLite test database creates expected tables."""
    inspector = inspect(db_session.bind)
    table_names = set(inspector.get_table_names())

    assert {"stores", "store_services", "users", "refresh_tokens"}.issubset(table_names)


def test_health_endpoint_reports_dependencies_and_app_info(client, monkeypatch) -> None:
    """Test that the health endpoint reports app and dependency status."""
    monkeypatch.setattr("app.main._database_health", lambda: {"status": "ok"})
    monkeypatch.setattr("app.main._redis_health", lambda: {"backend": "redis", "status": "ok"})

    response = client.get("/health")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert set(body["app"].keys()) == {"name", "version", "environment"}
    assert body["app"]["name"] == "store-locator"
    assert body["app"]["version"]
    assert body["app"]["environment"]
    assert body["database"]["status"] == "ok"
    assert body["redis"]["backend"] == "redis"
    assert body["redis"]["status"] == "ok"
