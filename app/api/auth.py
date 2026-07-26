from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import (
    create_access_token,
    create_refresh_token,
    hash_refresh_token,
    verify_password,
)
from app.db.session import get_db
from app.models.auth import RefreshToken
from app.models.user import User
from app.schemas.auth import LoginRequest, LogoutRequest, RefreshRequest, TokenResponse
from app.services.events import enqueue_auth_event
from app.services.mongodb import mongo_analytics
from app.services.outbox import publish_pending_outbox_events


router = APIRouter(prefix="/api/auth", tags=["auth"])


def _build_access_payload(user: User) -> dict:
    """Build the claims stored in an access token for a user."""
    return {
        "user_id": user.id,
        "email": user.email,
        "role": user.role,
    }


def _as_utc(value: datetime) -> datetime:
    """Return a timezone-aware UTC datetime for comparisons."""
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> TokenResponse:
    """Authenticate credentials and issue access and refresh tokens."""
    user = db.query(User).filter(User.email == payload.email).first()
    if not user or not user.is_active or not verify_password(payload.password, user.password_hash):
        mongo_analytics.record_activity(
            event_type="auth.login_failed",
            entity_type="auth",
            entity_id=payload.email,
            data={"email": payload.email},
        )
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")

    access_token = create_access_token(_build_access_payload(user))
    refresh_token = create_refresh_token()
    token_row = RefreshToken(
        user_id_fk=user.id,
        token_hash=hash_refresh_token(refresh_token),
        expires_at=datetime.now(timezone.utc) + timedelta(days=settings.refresh_token_expire_days),
    )
    db.add(token_row)
    enqueue_auth_event(db, "auth.login_succeeded", user)
    db.commit()
    publish_pending_outbox_events(db, limit=10)
    mongo_analytics.record_activity(
        event_type="auth.login_succeeded",
        entity_type="auth",
        entity_id=user.user_id,
        actor=user,
        data={"email": user.email},
    )

    return TokenResponse(access_token=access_token, refresh_token=refresh_token)


@router.post("/refresh", response_model=TokenResponse)
def refresh(payload: RefreshRequest, db: Session = Depends(get_db)) -> TokenResponse:
    """Validate a refresh token and issue a new access token."""
    hashed = hash_refresh_token(payload.refresh_token)
    token_row = db.query(RefreshToken).filter(RefreshToken.token_hash == hashed).first()

    if not token_row or token_row.revoked_at is not None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh token")

    if _as_utc(token_row.expires_at) < datetime.now(timezone.utc):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh token expired")

    user = db.query(User).filter(User.id == token_row.user_id_fk, User.is_active.is_(True)).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found")

    access_token = create_access_token(_build_access_payload(user))
    enqueue_auth_event(db, "auth.token_refreshed", user)
    db.commit()
    publish_pending_outbox_events(db, limit=10)
    mongo_analytics.record_activity(
        event_type="auth.token_refreshed",
        entity_type="auth",
        entity_id=user.user_id,
        actor=user,
        data={"email": user.email},
    )
    return TokenResponse(access_token=access_token, refresh_token=payload.refresh_token)


@router.post("/logout")
def logout(payload: LogoutRequest, db: Session = Depends(get_db)) -> dict:
    """Revoke a refresh token when it is still active."""
    hashed = hash_refresh_token(payload.refresh_token)
    token_row = db.query(RefreshToken).filter(RefreshToken.token_hash == hashed).first()
    if token_row and token_row.revoked_at is None:
        token_row.revoked_at = datetime.now(timezone.utc)
        db.add(token_row)
        user = db.query(User).filter(User.id == token_row.user_id_fk).first()
        enqueue_auth_event(db, "auth.logout", user)
        db.commit()
        publish_pending_outbox_events(db, limit=10)
        mongo_analytics.record_activity(
            event_type="auth.logout",
            entity_type="auth",
            entity_id=user.user_id if user else "unknown",
            actor=user,
            data={"email": user.email if user else None},
        )
    return {"message": "Logged out successfully"}
