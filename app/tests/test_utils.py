from datetime import datetime

from app.core.security import hash_password, verify_password
from app.utils.distance import build_bounding_box, haversine_miles
from app.utils.hours import is_store_open_now, normalize_weekly_hours, parse_hours_range


def test_haversine_miles_zero_distance() -> None:
    """Test that identical coordinates have zero distance."""
    assert haversine_miles(41.0, -87.0, 41.0, -87.0) == 0


def test_build_bounding_box_expands_search_area() -> None:
    """Test that bounding boxes expand around a coordinate."""
    min_lat, max_lat, min_lon, max_lon = build_bounding_box(41.0, -87.0, 10)
    assert min_lat < 41.0 < max_lat
    assert min_lon < -87.0 < max_lon


def test_parse_hours_range_supports_24_00() -> None:
    """Test that hours parsing accepts 24:00 as a closing time."""
    assert parse_hours_range("07:00-24:00") == (420, 1440)


def test_normalize_weekly_hours_lowercases_and_validates() -> None:
    """Test that weekly hours are normalized and validated."""
    normalized = normalize_weekly_hours(
        {
            "mon": "Closed",
            "tue": "08:00-20:00",
            "wed": "08:00-20:00",
            "thu": "08:00-20:00",
            "fri": "08:00-20:00",
            "sat": "08:00-20:00",
            "sun": "08:00-20:00",
        }
    )
    assert normalized["mon"] == "closed"


def test_is_store_open_now_respects_current_day_and_time() -> None:
    """Test that open-now checks use the current day and time."""
    hours = {
        "mon": "09:00-17:00",
        "tue": "closed",
        "wed": "closed",
        "thu": "closed",
        "fri": "closed",
        "sat": "closed",
        "sun": "closed",
    }
    monday_noon = datetime(2026, 4, 27, 12, 0)
    monday_evening = datetime(2026, 4, 27, 18, 0)
    assert is_store_open_now(hours, monday_noon) is True
    assert is_store_open_now(hours, monday_evening) is False


def test_password_hash_and_verify_round_trip() -> None:
    """Test that hashed passwords verify against the original password."""
    password_hash = hash_password("Password123!")
    assert verify_password("Password123!", password_hash) is True
    assert verify_password("wrong-password", password_hash) is False
