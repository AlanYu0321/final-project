from datetime import datetime


DAY_NAMES = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


def _time_to_minutes(value: str) -> int:
    """Convert an HH:MM time string into minutes after midnight."""
    hours, minutes = map(int, value.split(":"))
    if value == "24:00":
        return 24 * 60
    if not (0 <= hours <= 23 and 0 <= minutes <= 59):
        raise ValueError(f"Invalid time: {value}")
    return hours * 60 + minutes


def parse_hours_range(value: str) -> tuple[int, int] | None:
    """Parse a daily hours range or closed marker into minute offsets."""
    normalized = value.strip().lower()
    if normalized == "closed":
        return None

    if "-" not in normalized:
        raise ValueError(f"Invalid hours range: {value}")

    start_text, end_text = normalized.split("-", 1)
    start_minutes = _time_to_minutes(start_text)
    end_minutes = _time_to_minutes(end_text)

    if start_minutes >= end_minutes:
        raise ValueError(f"Open time must be before close time: {value}")

    return start_minutes, end_minutes


def normalize_weekly_hours(hours: dict[str, str]) -> dict[str, str]:
    """Validate and normalize a complete week of store hours."""
    normalized: dict[str, str] = {}
    for day in DAY_NAMES:
        if day not in hours:
            raise ValueError(f"Missing hours for day: {day}")
        value = hours[day].strip().lower()
        parse_hours_range(value)
        normalized[day] = value
    return normalized


def is_store_open_now(hours: dict[str, str], current_dt: datetime | None = None) -> bool:
    """Return whether the supplied weekly hours are open at the chosen time."""
    current_dt = current_dt or datetime.now()
    day_key = DAY_NAMES[current_dt.weekday()]
    day_hours = hours.get(day_key, "closed")

    parsed = parse_hours_range(day_hours)
    if parsed is None:
        return False

    start_minutes, end_minutes = parsed
    current_minutes = current_dt.hour * 60 + current_dt.minute
    return start_minutes <= current_minutes < end_minutes
