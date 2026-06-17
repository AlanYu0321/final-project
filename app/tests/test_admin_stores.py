def test_admin_can_create_store(client, make_user, auth_headers) -> None:
    """Test that an admin can create a store and receive the stored response."""
    admin = make_user(email="admin@test.com", role="admin", user_id="U1001")

    response = client.post(
        "/api/admin/stores/",
        headers=auth_headers(admin),
        json={
            "store_id": "S1001",
            "name": "North Store",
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
            "services": ["pickup", "pharmacy"],
            "hours": {
                "mon": "08:00-20:00",
                "tue": "08:00-20:00",
                "wed": "08:00-20:00",
                "thu": "08:00-20:00",
                "fri": "08:00-20:00",
                "sat": "09:00-18:00",
                "sun": "closed",
            },
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["store_id"] == "S1001"
    assert sorted(body["services"]) == ["pharmacy", "pickup"]


def test_viewer_cannot_create_store(client, make_user, auth_headers) -> None:
    """Test that viewer users are forbidden from creating stores."""
    viewer = make_user(email="viewer@test.com", role="viewer", user_id="U1002")

    response = client.post(
        "/api/admin/stores/",
        headers=auth_headers(viewer),
        json={
            "store_id": "S1001",
            "name": "North Store",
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
            "hours": {
                "mon": "08:00-20:00",
                "tue": "08:00-20:00",
                "wed": "08:00-20:00",
                "thu": "08:00-20:00",
                "fri": "08:00-20:00",
                "sat": "09:00-18:00",
                "sun": "closed",
            },
        },
    )

    assert response.status_code == 403


def test_patch_updates_only_allowed_fields(client, make_user, auth_headers, make_store) -> None:
    """Test that store patch requests update only supported fields."""
    marketer = make_user(email="marketer@test.com", role="marketer", user_id="U1003")
    make_store(store_id="S2001", services=["pickup"], phone="312-555-0100")

    response = client.patch(
        "/api/admin/stores/S2001",
        headers=auth_headers(marketer),
        json={
            "phone": "312-555-9999",
            "services": ["pickup", "pharmacy"],
            "status": "temporarily_closed",
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["phone"] == "312-555-9999"
    assert body["status"] == "temporarily_closed"
    assert sorted(body["services"]) == ["pharmacy", "pickup"]


def test_delete_store_is_soft_delete(client, make_user, auth_headers, make_store) -> None:
    """Test that deleting a store marks it inactive instead of removing it."""
    admin = make_user(email="admin@test.com", role="admin", user_id="U1001")
    make_store(store_id="S3001", status="active")

    delete_response = client.delete("/api/admin/stores/S3001", headers=auth_headers(admin))
    get_response = client.get("/api/admin/stores/S3001", headers=auth_headers(admin))

    assert delete_response.status_code == 200
    assert get_response.status_code == 200
    assert get_response.json()["status"] == "inactive"
