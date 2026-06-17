from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from app.core.rate_limit import rate_limit_public_search
from app.db.session import get_db
from app.schemas.store import StoreSearchRequest, StoreSearchResponse
from app.services.geocoding import (
    GeocodingError,
    GeocodingLookupError,
    GeocodingTimeoutError,
    geocode_address,
    geocode_postal_code,
)
from app.services.search import search_stores


router = APIRouter(prefix="/api/stores", tags=["public-stores"])


@router.post("/search", response_model=StoreSearchResponse)
def search_store_locations(
    payload: StoreSearchRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> StoreSearchResponse:
    """Resolve the requested search location and return matching stores."""
    rate_limit_public_search(request=request, response=response)
    try:
        if payload.address:
            latitude, longitude = geocode_address(payload.address)
        elif payload.postal_code:
            latitude, longitude = geocode_postal_code(payload.postal_code)
        else:
            latitude = payload.latitude
            longitude = payload.longitude
    except GeocodingLookupError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    except GeocodingTimeoutError as exc:
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="Geocoding service timed out",
        ) from exc
    except GeocodingError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Geocoding service unavailable",
        ) from exc

    return search_stores(
        db=db,
        latitude=latitude,
        longitude=longitude,
        radius_miles=payload.radius_miles,
        services=payload.services,
        store_types=payload.store_types,
        open_now=payload.open_now,
    )
