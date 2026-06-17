from sqlalchemy.orm import Session, selectinload

from app.models.store import Store
from app.schemas.store import SearchMetadata, StoreResponse, StoreSearchResponse
from app.utils.distance import build_bounding_box, haversine_miles
from app.utils.hours import is_store_open_now


def _serialize_store(store: Store, distance_miles: float) -> StoreResponse:
    """Convert a store model and distance into the public response schema."""
    service_names = sorted(service.service_name for service in store.services)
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
        services=service_names,
        hours=store.hours_json,
        distance_miles=round(distance_miles, 2),
        is_open_now=is_store_open_now(store.hours_json),
        created_at=store.created_at,
        updated_at=store.updated_at,
    )


def search_stores(
    db: Session,
    latitude: float,
    longitude: float,
    radius_miles: float,
    services: list[str] | None = None,
    store_types: list[str] | None = None,
    open_now: bool | None = None,
) -> StoreSearchResponse:
    """Find active stores inside a radius and apply service, type, and open-now filters."""
    services = services or []
    store_types = store_types or []

    min_lat, max_lat, min_lon, max_lon = build_bounding_box(latitude, longitude, radius_miles)

    query = (
        db.query(Store)
        .options(selectinload(Store.services))
        .filter(Store.status == "active")
        .filter(Store.latitude >= min_lat, Store.latitude <= max_lat)
        .filter(Store.longitude >= min_lon, Store.longitude <= max_lon)
    )

    if store_types:
        query = query.filter(Store.store_type.in_(store_types))

    candidates = query.all()
    results: list[StoreResponse] = []

    for store in candidates:
        distance = haversine_miles(latitude, longitude, store.latitude, store.longitude)
        if distance > radius_miles:
            continue

        store_service_names = {service.service_name for service in store.services}
        if services and not all(service in store_service_names for service in services):
            continue

        is_open = is_store_open_now(store.hours_json)
        if open_now is True and not is_open:
            continue

        serialized = _serialize_store(store, distance)
        serialized.is_open_now = is_open
        results.append(serialized)

    results.sort(key=lambda store: store.distance_miles or 0)

    return StoreSearchResponse(
        stores=results,
        metadata=SearchMetadata(
            search_latitude=latitude,
            search_longitude=longitude,
            radius_miles=radius_miles,
            services=services,
            store_types=store_types,
            open_now=open_now,
            result_count=len(results),
        ),
    )