from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlalchemy.orm import Session, selectinload

from app.core.permissions import require_roles
from app.db.session import get_db
from app.models.store import Store, StoreService
from app.models.user import User
from app.schemas.store import CsvImportResult, StoreCreateRequest, StoreResponse, StoreUpdateRequest
from app.services.csv_import import import_stores_csv
from app.services.events import enqueue_store_event, enqueue_store_import_event
from app.services.mongodb import mongo_analytics
from app.services.outbox import publish_pending_outbox_events


router = APIRouter(prefix="/api/admin/stores", tags=["admin-stores"])

def _store_to_response(store: Store) -> StoreResponse:
    """Convert a store model into the admin store response schema."""
    return StoreResponse(
        store_id=store.store_id,
        name=store.name,
        store_type=store.store_type,
        status=store.status,
        latitude=store.latitude,
        longitude=store.longitude,
        address_street=store.address_street,
        address_city=store.address_city,
        address_state=store.address_state,
        address_postal_code=store.address_postal_code,
        address_country=store.address_country,
        phone=store.phone,
        services=sorted(service.service_name for service in store.services),
        hours=store.hours_json,
        created_at=store.created_at,
        updated_at=store.updated_at,
    )


def _replace_services(store: Store, services: list[str]) -> None:
    """Replace the store service relationship with unique service names."""
    seen = set()
    unique_services = []
    for service in services:
        if service not in seen:
            seen.add(service)
            unique_services.append(service)
    store.services = [StoreService(service_name=service) for service in unique_services]


@router.post("/", response_model=StoreResponse)
def create_store(
    payload: StoreCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("admin", "marketer")),
) -> StoreResponse:
    """Create a new store record for authorized admin or marketer users."""
    existing = db.query(Store).filter(Store.store_id == payload.store_id).first()
    if existing:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="store_id already exists")

    store = Store(
        store_id=payload.store_id,
        name=payload.name,
        store_type=payload.store_type,
        status=payload.status,
        latitude=payload.latitude,
        longitude=payload.longitude,
        address_street=payload.address_street,
        address_city=payload.address_city,
        address_state=payload.address_state,
        address_postal_code=payload.address_postal_code,
        address_country=payload.address_country,
        phone=payload.phone,
        hours_json=payload.hours.model_dump(),
    )
    _replace_services(store, payload.services)

    db.add(store)
    enqueue_store_event(db, "store.created", store, actor=current_user)
    db.commit()
    db.refresh(store)
    publish_pending_outbox_events(db, limit=10)
    mongo_analytics.record_activity(
        event_type="store.created",
        entity_type="store",
        entity_id=store.store_id,
        actor=current_user,
        data={
            "name": store.name,
            "store_type": store.store_type,
            "status": store.status,
            "services": sorted(service.service_name for service in store.services),
        },
    )
    return _store_to_response(store)


@router.get("/", response_model=list[StoreResponse])
def list_stores(
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin", "marketer", "viewer")),
) -> list[StoreResponse]:
    """List all stores visible to authorized admin users."""
    stores = db.query(Store).options(selectinload(Store.services)).order_by(Store.store_id.asc()).all()
    return [_store_to_response(store) for store in stores]


@router.get("/{store_id}", response_model=StoreResponse)
def get_store(
    store_id: str,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin", "marketer", "viewer")),
) -> StoreResponse:
    """Return one store by store_id or raise a 404 response."""
    store = (
        db.query(Store)
        .options(selectinload(Store.services))
        .filter(Store.store_id == store_id)
        .first()
    )
    if not store:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Store not found")
    return _store_to_response(store)


@router.patch("/{store_id}", response_model=StoreResponse)
def update_store(
    store_id: str,
    payload: StoreUpdateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("admin", "marketer")),
) -> StoreResponse:
    """Apply allowed partial updates to a store record."""
    store = (
        db.query(Store)
        .options(selectinload(Store.services))
        .filter(Store.store_id == store_id)
        .with_for_update()
        .first()
    )
    if not store:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Store not found")

    updates = payload.model_dump(exclude_none=True)
    if "name" in updates:
        store.name = updates["name"]
    if "phone" in updates:
        store.phone = updates["phone"]
    if "status" in updates:
        store.status = updates["status"]
    if "hours" in updates:
        store.hours_json = updates["hours"]
    if "services" in updates:
        store.services.clear()
        db.flush()
        _replace_services(store, updates["services"])

    db.add(store)
    enqueue_store_event(db, "store.updated", store, actor=current_user)
    db.commit()
    db.refresh(store)
    publish_pending_outbox_events(db, limit=10)
    mongo_analytics.record_activity(
        event_type="store.updated",
        entity_type="store",
        entity_id=store.store_id,
        actor=current_user,
        data={
            "updated_fields": sorted(updates.keys()),
            "status": store.status,
            "services": sorted(service.service_name for service in store.services),
        },
    )
    return _store_to_response(store)


@router.delete("/{store_id}")
def delete_store(
    store_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("admin", "marketer")),
) -> dict:
    """Deactivate a store without deleting its database row."""
    store = db.query(Store).filter(Store.store_id == store_id).with_for_update().first()
    if not store:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Store not found")

    store.status = "inactive"
    db.add(store)
    enqueue_store_event(db, "store.deactivated", store, actor=current_user)
    db.commit()
    publish_pending_outbox_events(db, limit=10)
    mongo_analytics.record_activity(
        event_type="store.deactivated",
        entity_type="store",
        entity_id=store.store_id,
        actor=current_user,
        data={"status": store.status},
    )
    return {"message": "Store deactivated"}


@router.post("/import", response_model=CsvImportResult)
def import_stores(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("admin", "marketer")),
) -> CsvImportResult:
    """Import stores from an uploaded CSV file."""
    result = import_stores_csv(file=file, db=db)
    enqueue_store_import_event(db, result, actor=current_user)
    db.commit()
    publish_pending_outbox_events(db, limit=10)
    mongo_analytics.record_activity(
        event_type="store.imported",
        entity_type="store_import",
        entity_id=file.filename or "uploaded-csv",
        actor=current_user,
        data=result.model_dump(),
    )
    return result
