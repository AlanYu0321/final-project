from geopy.exc import GeocoderServiceError, GeocoderTimedOut, GeocoderUnavailable
from geopy.geocoders import Nominatim

from app.core.config import settings
from app.services.cache import cache


GEOCODE_TTL_SECONDS = 30 * 24 * 60 * 60
GEOCODE_TIMEOUT_SECONDS = 5
geolocator = Nominatim(user_agent=settings.geocoder_user_agent, timeout=GEOCODE_TIMEOUT_SECONDS)


class GeocodingError(Exception):
    pass


class GeocodingLookupError(GeocodingError):
    pass


class GeocodingTimeoutError(GeocodingError):
    pass


def _cache_key(kind: str, value: str) -> str:
    """Build a normalized cache key for geocoding lookups."""
    return f"geocode:{kind}:{value.strip().lower()}"


def _lookup(query: str, cache_key: str) -> tuple[float, float]:
    """Resolve coordinates through cache and the configured geocoder."""
    cached = cache.get(cache_key)
    if cached is not None:
        return tuple(cached)

    try:
        result = geolocator.geocode(query)
    except GeocoderTimedOut as exc:
        raise GeocodingTimeoutError(f"Geocoding timed out for: {query}") from exc
    except (GeocoderUnavailable, GeocoderServiceError) as exc:
        raise GeocodingError(f"Geocoding service unavailable for: {query}") from exc

    if result is None:
        raise GeocodingLookupError(f"Unable to geocode: {query}")

    coordinates = (float(result.latitude), float(result.longitude))
    cache.set(cache_key, coordinates, ttl_seconds=GEOCODE_TTL_SECONDS)
    return coordinates


def geocode_address(address: str) -> tuple[float, float]:
    """Geocode a street address into latitude and longitude."""
    return _lookup(address, _cache_key("address", address))


def geocode_postal_code(postal_code: str) -> tuple[float, float]:
    """Geocode a US postal code into latitude and longitude."""
    query = f"{postal_code}, USA"
    return _lookup(query, _cache_key("postal_code", postal_code))
