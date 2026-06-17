from io import BytesIO

from app.models.store import Store


VALID_CSV = """store_id,name,store_type,status,latitude,longitude,address_street,address_city,address_state,address_postal_code,address_country,phone,services,hours_mon,hours_tue,hours_wed,hours_thu,hours_fri,hours_sat,hours_sun
S9001,Import Store,regular,active,41.0,-87.0,100 Main St,Chicago,IL,60601,USA,312-555-0100,pickup|pharmacy,08:00-20:00,08:00-20:00,08:00-20:00,08:00-20:00,08:00-20:00,09:00-18:00,closed
"""

UPDATED_CSV = """store_id,name,store_type,status,latitude,longitude,address_street,address_city,address_state,address_postal_code,address_country,phone,services,hours_mon,hours_tue,hours_wed,hours_thu,hours_fri,hours_sat,hours_sun
S9001,Updated Import Store,regular,inactive,41.0,-87.0,100 Main St,Chicago,IL,60601,USA,312-555-9999,pickup,08:00-20:00,08:00-20:00,08:00-20:00,08:00-20:00,08:00-20:00,09:00-18:00,closed
"""

INVALID_HEADER_CSV = """bad,name
S1,Store
"""

INVALID_ROW_CSV = """store_id,name,store_type,status,latitude,longitude,address_street,address_city,address_state,address_postal_code,address_country,phone,services,hours_mon,hours_tue,hours_wed,hours_thu,hours_fri,hours_sat,hours_sun
S9001,Bad Store,regular,active,41.0,-87.0,100 Main St,Chicago,IL,60601,USA,not-a-phone,pickup,08:00-20:00,08:00-20:00,08:00-20:00,08:00-20:00,08:00-20:00,09:00-18:00,closed
"""


def test_csv_import_rejects_invalid_headers(client, make_user, auth_headers) -> None:
    """Test that CSV import rejects files with unexpected headers."""
    admin = make_user(email="admin@test.com", role="admin", user_id="U1001")

    response = client.post(
        "/api/admin/stores/import",
        headers=auth_headers(admin),
        files={"file": ("stores.csv", BytesIO(INVALID_HEADER_CSV.encode("utf-8")), "text/csv")},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["failed"] == 1
    assert body["errors"][0]["message"] == "Invalid CSV headers"


def test_csv_import_creates_and_updates_store(client, make_user, auth_headers, db_session) -> None:
    """Test that CSV import creates new stores and updates existing stores."""
    admin = make_user(email="admin@test.com", role="admin", user_id="U1001")

    create_response = client.post(
        "/api/admin/stores/import",
        headers=auth_headers(admin),
        files={"file": ("stores.csv", BytesIO(VALID_CSV.encode("utf-8")), "text/csv")},
    )
    update_response = client.post(
        "/api/admin/stores/import",
        headers=auth_headers(admin),
        files={"file": ("stores.csv", BytesIO(UPDATED_CSV.encode("utf-8")), "text/csv")},
    )

    store = db_session.query(Store).filter(Store.store_id == "S9001").first()

    assert create_response.status_code == 200
    assert create_response.json()["created"] == 1
    assert update_response.status_code == 200
    assert update_response.json()["updated"] == 1
    assert store is not None
    assert store.name == "Updated Import Store"
    assert store.status == "inactive"
    assert store.phone == "312-555-9999"


def test_csv_import_rolls_back_invalid_rows(client, make_user, auth_headers, db_session) -> None:
    """Test that invalid CSV rows roll back the import transaction."""
    admin = make_user(email="admin@test.com", role="admin", user_id="U1001")

    response = client.post(
        "/api/admin/stores/import",
        headers=auth_headers(admin),
        files={"file": ("stores.csv", BytesIO(INVALID_ROW_CSV.encode("utf-8")), "text/csv")},
    )

    store = db_session.query(Store).filter(Store.store_id == "S9001").first()

    assert response.status_code == 200
    assert response.json()["failed"] == 1
    assert store is None
