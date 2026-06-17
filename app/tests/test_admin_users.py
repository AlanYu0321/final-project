def test_admin_can_create_and_list_users(client, make_user, auth_headers) -> None:
    """Test that admins can create users and list them."""
    admin = make_user(email="admin@test.com", role="admin", user_id="U1001")

    create_response = client.post(
        "/api/admin/users/",
        headers=auth_headers(admin),
        json={
            "email": "new.user@test.com",
            "password": "Password123!",
            "role": "viewer",
        },
    )
    list_response = client.get("/api/admin/users/", headers=auth_headers(admin))

    assert create_response.status_code == 200
    assert list_response.status_code == 200
    emails = [user["email"] for user in list_response.json()]
    assert "new.user@test.com" in emails


def test_marketer_cannot_create_user(client, make_user, auth_headers) -> None:
    """Test that marketer users cannot create users."""
    marketer = make_user(email="marketer@test.com", role="marketer", user_id="U1002")

    response = client.post(
        "/api/admin/users/",
        headers=auth_headers(marketer),
        json={
            "email": "blocked.user@test.com",
            "password": "Password123!",
            "role": "viewer",
        },
    )

    assert response.status_code == 403


def test_admin_can_update_user_role(client, make_user, auth_headers) -> None:
    """Test that admins can update user roles."""
    admin = make_user(email="admin@test.com", role="admin", user_id="U1001")
    target = make_user(email="viewer@test.com", role="viewer", user_id="U1003")

    response = client.put(
        f"/api/admin/users/{target.user_id}",
        headers=auth_headers(admin),
        json={"role": "marketer"},
    )

    assert response.status_code == 200
    assert response.json()["role"] == "marketer"


def test_admin_can_soft_delete_user(client, make_user, auth_headers) -> None:
    """Test that deleting a user marks the user inactive."""
    admin = make_user(email="admin@test.com", role="admin", user_id="U1001")
    target = make_user(email="viewer@test.com", role="viewer", user_id="U1003")

    response = client.delete(f"/api/admin/users/{target.user_id}", headers=auth_headers(admin))
    list_response = client.get("/api/admin/users/", headers=auth_headers(admin))

    assert response.status_code == 200
    users = {user["user_id"]: user for user in list_response.json()}
    assert users[target.user_id]["is_active"] is False
