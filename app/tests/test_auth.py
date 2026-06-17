from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.core.security import hash_refresh_token
from app.models.auth import RefreshToken


def test_login_returns_access_and_refresh_tokens(client, make_user) -> None:
    """Test that valid login credentials return both token types."""
    make_user(email="admin@test.com", password="Password123!", role="admin", user_id="U1001")

    response = client.post(
        "/api/auth/login",
        json={"email": "admin@test.com", "password": "Password123!"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["access_token"]
    assert body["refresh_token"]


def test_login_rejects_invalid_password(client, make_user) -> None:
    """Test that invalid login credentials are rejected."""
    make_user(email="admin@test.com", password="Password123!", role="admin", user_id="U1001")

    response = client.post(
        "/api/auth/login",
        json={"email": "admin@test.com", "password": "wrong-password"},
    )

    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid credentials"


def test_refresh_returns_new_access_token(client, make_user) -> None:
    """Test that a valid refresh token returns a new access token."""
    make_user(email="admin@test.com", password="Password123!", role="admin", user_id="U1001")
    login_response = client.post(
        "/api/auth/login",
        json={"email": "admin@test.com", "password": "Password123!"},
    )
    refresh_token = login_response.json()["refresh_token"]

    response = client.post("/api/auth/refresh", json={"refresh_token": refresh_token})

    assert response.status_code == 200
    body = response.json()
    assert body["access_token"]
    assert body["refresh_token"] == refresh_token


def test_logout_revokes_refresh_token(client, make_user, db_session: Session) -> None:
    """Test that logout records a refresh-token revocation time."""
    make_user(email="admin@test.com", password="Password123!", role="admin", user_id="U1001")
    login_response = client.post(
        "/api/auth/login",
        json={"email": "admin@test.com", "password": "Password123!"},
    )
    refresh_token = login_response.json()["refresh_token"]

    logout_response = client.post("/api/auth/logout", json={"refresh_token": refresh_token})
    refresh_response = client.post("/api/auth/refresh", json={"refresh_token": refresh_token})

    token_row = db_session.query(RefreshToken).filter(
        RefreshToken.token_hash == hash_refresh_token(refresh_token)
    ).first()

    assert logout_response.status_code == 200
    assert token_row is not None
    assert token_row.revoked_at is not None
    assert refresh_response.status_code == 401


def test_refresh_rejects_expired_token(client, make_user, make_refresh_token) -> None:
    """Test that expired refresh tokens are rejected."""
    user = make_user(email="admin@test.com", password="Password123!", role="admin", user_id="U1001")
    refresh_token = "expired-token"
    make_refresh_token(
        user=user,
        token_hash=hash_refresh_token(refresh_token),
        expires_at=datetime.now(timezone.utc) - timedelta(days=1),
    )

    response = client.post("/api/auth/refresh", json={"refresh_token": refresh_token})

    assert response.status_code == 401
    assert response.json()["detail"] == "Refresh token expired"
