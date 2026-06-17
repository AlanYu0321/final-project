from collections.abc import Callable, Iterator
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.rate_limit import rate_limiter
from app.core.security import create_access_token, hash_password
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.models.auth import RefreshToken
from app.models.store import Store, StoreService
from app.models.user import User


@pytest.fixture
def session_factory(tmp_path) -> Iterator[sessionmaker]:
    """Create a temporary SQLite session factory for each test."""
    db_file = tmp_path / "test.db"
    engine = create_engine(
        f"sqlite:///{db_file}",
        future=True,
        connect_args={"check_same_thread": False},
    )
    TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)

    Base.metadata.create_all(engine)
    try:
        yield TestingSessionLocal
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


@pytest.fixture
def db_session(session_factory: sessionmaker) -> Iterator[Session]:
    """Provide a database session backed by the temporary test database."""
    session = session_factory()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture(autouse=True)
def clear_rate_limiter() -> Iterator[None]:
    """Reset rate-limit state before and after each test."""
    rate_limiter.clear()
    yield
    rate_limiter.clear()


@pytest.fixture
def client(session_factory: sessionmaker) -> Iterator[TestClient]:
    """Provide a FastAPI test client with database dependencies overridden."""
    def override_get_db() -> Iterator[Session]:
        """Yield database sessions from the test session factory."""
        db = session_factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture
def weekly_hours() -> dict[str, str]:
    """Return default always-open weekly hours for tests."""
    return {
        "mon": "00:00-24:00",
        "tue": "00:00-24:00",
        "wed": "00:00-24:00",
        "thu": "00:00-24:00",
        "fri": "00:00-24:00",
        "sat": "00:00-24:00",
        "sun": "00:00-24:00",
    }


@pytest.fixture
def make_user(db_session: Session) -> Callable[..., User]:
    """Return a factory for creating persisted test users."""
    def factory(
        *,
        email: str = "user@example.com",
        password: str = "Password123!",
        role: str = "viewer",
        user_id: str = "U0001",
        is_active: bool = True,
    ) -> User:
        """Create and persist a user with optional field overrides."""
        user = User(
            user_id=user_id,
            email=email,
            password_hash=hash_password(password),
            role=role,
            is_active=is_active,
        )
        db_session.add(user)
        db_session.commit()
        db_session.refresh(user)
        return user

    return factory


@pytest.fixture
def auth_headers() -> Callable[[User], dict[str, str]]:
    """Return a factory that builds bearer-token auth headers."""
    def factory(user: User) -> dict[str, str]:
        """Create authorization headers for a specific user."""
        token = create_access_token(
            {
                "user_id": user.id,
                "email": user.email,
                "role": user.role,
            }
        )
        return {"Authorization": f"Bearer {token}"}

    return factory


@pytest.fixture
def make_store(db_session: Session, weekly_hours: dict[str, str]) -> Callable[..., Store]:
    """Return a factory for creating persisted test stores."""
    def factory(
        *,
        store_id: str = "S0001",
        name: str = "Test Store",
        store_type: str = "regular",
        status: str = "active",
        latitude: float = 41.0,
        longitude: float = -87.0,
        services: list[str] | None = None,
        hours: dict[str, str] | None = None,
        address_street: str = "100 Main St",
        address_city: str = "Chicago",
        address_state: str = "IL",
        address_postal_code: str = "60601",
        address_country: str = "USA",
        phone: str = "312-555-0100",
    ) -> Store:
        """Create and persist a store with optional field overrides."""
        store = Store(
            store_id=store_id,
            name=name,
            store_type=store_type,
            status=status,
            latitude=latitude,
            longitude=longitude,
            address_street=address_street,
            address_city=address_city,
            address_state=address_state,
            address_postal_code=address_postal_code,
            address_country=address_country,
            phone=phone,
            hours_json=hours or dict(weekly_hours),
        )
        store.services = [StoreService(service_name=service) for service in (services or ["pickup"])]
        db_session.add(store)
        db_session.commit()
        db_session.refresh(store)
        return store

    return factory


@pytest.fixture
def make_refresh_token(db_session: Session) -> Callable[..., RefreshToken]:
    """Return a factory for creating persisted refresh-token rows."""
    def factory(
        *,
        user: User,
        token_hash: str,
        expires_at: datetime | None = None,
        revoked_at: datetime | None = None,
    ) -> RefreshToken:
        """Create and persist a refresh token row for a user."""
        token = RefreshToken(
            user_id_fk=user.id,
            token_hash=token_hash,
            expires_at=expires_at or datetime.now(timezone.utc),
            revoked_at=revoked_at,
        )
        db_session.add(token)
        db_session.commit()
        db_session.refresh(token)
        return token

    return factory
