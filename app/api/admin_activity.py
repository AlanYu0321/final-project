from typing import Any

from fastapi import APIRouter, Depends, Query

from app.core.permissions import require_roles
from app.models.user import User
from app.services.mongodb import mongo_analytics


router = APIRouter(prefix="/api/admin/activity", tags=["admin-activity"])


@router.get("/search-logs")
def list_search_logs(
    limit: int = Query(default=100, ge=1, le=500),
    _: User = Depends(require_roles("admin")),
) -> list[dict[str, Any]]:
    """Return recent public store-search logs from MongoDB."""
    return mongo_analytics.list_search_logs(limit=limit)


@router.get("/audit-logs")
def list_audit_logs(
    limit: int = Query(default=100, ge=1, le=500),
    _: User = Depends(require_roles("admin")),
) -> list[dict[str, Any]]:
    """Return recent auth/admin activity logs from MongoDB."""
    return mongo_analytics.list_activity_logs(limit=limit)
