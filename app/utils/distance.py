from math import asin, cos, radians, sin, sqrt


def haversine_miles(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Calculate the great-circle distance between two coordinates in miles."""
    earth_radius_miles = 3958.8
    dlat = radians(lat2 - lat1)
    dlon = radians(lon2 - lon1)
    lat1_r = radians(lat1)
    lat2_r = radians(lat2)

    a = sin(dlat / 2) ** 2 + cos(lat1_r) * cos(lat2_r) * sin(dlon / 2) ** 2
    c = 2 * asin(sqrt(a))
    return earth_radius_miles * c


def build_bounding_box(latitude: float, longitude: float, radius_miles: float) -> tuple[float, float, float, float]:
    """Build a latitude and longitude bounding box around a radius search."""
    lat_delta = radius_miles / 69.0
    lon_delta = radius_miles / (69.0 * max(cos(radians(latitude)), 0.01))
    return (
        latitude - lat_delta,
        latitude + lat_delta,
        longitude - lon_delta,
        longitude + lon_delta,
    )