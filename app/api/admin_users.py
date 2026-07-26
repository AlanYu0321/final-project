from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.permissions import require_roles
from app.core.security import hash_password
from app.db.session import get_db
from app.models.user import User
from app.schemas.user import UserCreateRequest, UserResponse, UserUpdateRequest
from app.services.events import enqueue_user_event
from app.services.mongodb import mongo_analytics
from app.services.outbox import publish_pending_outbox_events


router = APIRouter(prefix="/api/admin/users", tags=["admin-users"])


def _user_to_response(user: User) -> UserResponse:
    """Convert a user model into the admin user response schema."""
    return UserResponse(
        user_id=user.user_id,
        email=user.email,
        role=user.role,
        is_active=user.is_active,
        created_at=user.created_at,
        updated_at=user.updated_at,
    )


@router.post("/", response_model=UserResponse)
def create_user(
    payload: UserCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("admin")),
) -> UserResponse:
    """Create an active user with a generated public user id."""
    existing = db.query(User).filter(User.email == payload.email).first()
    if existing:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already exists")

    user = User(
        user_id=f"U{uuid4().hex[:8].upper()}",
        email=payload.email,
        password_hash=hash_password(payload.password),
        role=payload.role,
        is_active=True,
    )
    db.add(user)
    enqueue_user_event(db, "user.created", user, actor=current_user)
    db.commit()
    db.refresh(user)
    publish_pending_outbox_events(db, limit=10)
    mongo_analytics.record_activity(
        event_type="user.created",
        entity_type="user",
        entity_id=user.user_id,
        actor=current_user,
        data={
            "email": user.email,
            "role": user.role,
            "is_active": user.is_active,
        },
    )
    return _user_to_response(user)


@router.get("/", response_model=list[UserResponse])
def list_users(
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin")),
) -> list[UserResponse]:
    """List users in email order for administrators."""
    users = db.query(User).order_by(User.email.asc()).all()
    return [_user_to_response(user) for user in users]


@router.put("/{user_id}", response_model=UserResponse)
def update_user(
    user_id: str,
    payload: UserUpdateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("admin")),
) -> UserResponse:
    """Apply role or active-state updates to a user."""
    user = db.query(User).filter(User.user_id == user_id).with_for_update().first()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    updates = payload.model_dump(exclude_none=True)
    if "role" in updates:
        user.role = updates["role"]
    if "is_active" in updates:
        user.is_active = updates["is_active"]

    db.add(user)
    enqueue_user_event(db, "user.updated", user, actor=current_user)
    db.commit()
    db.refresh(user)
    publish_pending_outbox_events(db, limit=10)
    mongo_analytics.record_activity(
        event_type="user.updated",
        entity_type="user",
        entity_id=user.user_id,
        actor=current_user,
        data={
            "updated_fields": sorted(updates.keys()),
            "email": user.email,
            "role": user.role,
            "is_active": user.is_active,
        },
    )
    return _user_to_response(user)


@router.delete("/{user_id}")
def delete_user(
    user_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("admin")),
) -> dict:
    """Deactivate a user without deleting the database row."""
    user = db.query(User).filter(User.user_id == user_id).with_for_update().first()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    user.is_active = False
    db.add(user)
    enqueue_user_event(db, "user.deactivated", user, actor=current_user)
    db.commit()
    publish_pending_outbox_events(db, limit=10)
    mongo_analytics.record_activity(
        event_type="user.deactivated",
        entity_type="user",
        entity_id=user.user_id,
        actor=current_user,
        data={
            "email": user.email,
            "role": user.role,
            "is_active": user.is_active,
        },
    )
    return {"message": "User deactivated"}
