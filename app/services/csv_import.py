import csv
import io

from fastapi import UploadFile
from sqlalchemy.orm import Session, selectinload

from app.models.store import Store, StoreService
from app.schemas.store import CsvImportError, CsvImportResult, StoreCreateRequest, WeeklyHours


EXPECTED_HEADERS = [
    "store_id",
    "name",
    "store_type",
    "status",
    "latitude",
    "longitude",
    "address_street",
    "address_city",
    "address_state",
    "address_postal_code",
    "address_country",
    "phone",
    "services",
    "hours_mon",
    "hours_tue",
    "hours_wed",
    "hours_thu",
    "hours_fri",
    "hours_sat",
    "hours_sun",
]


def _build_payload(row: dict[str, str]) -> StoreCreateRequest:
    """Convert a CSV row into the validated store creation schema."""
    return StoreCreateRequest(
        store_id=row["store_id"],
        name=row["name"],
        store_type=row["store_type"],
        status=row["status"],
        latitude=float(row["latitude"]),
        longitude=float(row["longitude"]),
        address_street=row["address_street"],
        address_city=row["address_city"],
        address_state=row["address_state"],
        address_postal_code=row["address_postal_code"],
        address_country=row["address_country"],
        phone=row["phone"],
        services=[item for item in row["services"].split("|") if item],
        hours=WeeklyHours(
            mon=row["hours_mon"],
            tue=row["hours_tue"],
            wed=row["hours_wed"],
            thu=row["hours_thu"],
            fri=row["hours_fri"],
            sat=row["hours_sat"],
            sun=row["hours_sun"],
        ),
    )


def _replace_services(store: Store, services: list[str]) -> None:
    """Replace a store service collection with unique service names."""
    seen = set()
    unique_services = []
    for service in services:
        if service not in seen:
            seen.add(service)
            unique_services.append(service)
    store.services = [StoreService(service_name=service) for service in unique_services]


def import_stores_csv(file: UploadFile, db: Session) -> CsvImportResult:
    """Import stores from an uploaded CSV, committing only when all rows validate."""
    content = file.file.read().decode("utf-8")
    reader = csv.DictReader(io.StringIO(content))

    if reader.fieldnames != EXPECTED_HEADERS:
        return CsvImportResult(
            total_rows=0,
            created=0,
            updated=0,
            failed=1,
            errors=[CsvImportError(row_number=0, message="Invalid CSV headers")],
        )

    rows = list(reader)
    created = 0
    updated = 0
    errors: list[CsvImportError] = []

    try:
        for row_number, row in enumerate(rows, start=2):
            try:
                payload = _build_payload(row)
                store = (
                    db.query(Store)
                    .options(selectinload(Store.services))
                    .filter(Store.store_id == payload.store_id)
                    .with_for_update()
                    .first()
                )

                if store is None:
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
                    created += 1
                else:
                    store.name = payload.name
                    store.store_type = payload.store_type
                    store.status = payload.status
                    store.latitude = payload.latitude
                    store.longitude = payload.longitude
                    store.address_street = payload.address_street
                    store.address_city = payload.address_city
                    store.address_state = payload.address_state
                    store.address_postal_code = payload.address_postal_code
                    store.address_country = payload.address_country
                    store.phone = payload.phone
                    store.hours_json = payload.hours.model_dump()
                    store.services.clear()
                    db.flush()
                    _replace_services(store, payload.services)
                    db.add(store)
                    updated += 1
            except Exception as exc:
                errors.append(
                    CsvImportError(
                        row_number=row_number,
                        store_id=row.get("store_id"),
                        message=str(exc),
                    )
                )

        if errors:
            db.rollback()
        else:
            db.flush()

    except Exception:
        db.rollback()
        raise

    return CsvImportResult(
        total_rows=len(rows),
        created=created if not errors else 0,
        updated=updated if not errors else 0,
        failed=len(errors),
        errors=errors,
    )
