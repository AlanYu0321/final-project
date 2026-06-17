from datetime import datetime
import re
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


ALLOWED_STORE_TYPES = {"flagship", "regular", "outlet", "express"}
ALLOWED_STORE_STATUSES = {"active", "inactive", "temporarily_closed"}
ALLOWED_SERVICES = {
    "pharmacy",
    "pickup",
    "returns",
    "optical",
    "photo_printing",
    "gift_wrapping",
    "automotive",
    "garden_center",
}
HOURS_KEYS = {
    "mon",
    "tue",
    "wed",
    "thu",
    "fri",
    "sat",
    "sun",
}

PHONE_PATTERN = re.compile(r"^\d{3}-\d{3}-\d{4}$")
POSTAL_CODE_PATTERN = re.compile(r"^\d{5}$")
STATE_PATTERN = re.compile(r"^[A-Za-z]{2}$")
COUNTRY_PATTERN = re.compile(r"^[A-Za-z]{3}$")
TIME_PATTERN = re.compile(r"^\d{2}:\d{2}$")
HOURS_PATTERN = re.compile(r"^\d{2}:\d{2}-\d{2}:\d{2}$")


def _validate_store_type(value: str) -> str:
    """Validate that a store type is supported."""
    if value not in ALLOWED_STORE_TYPES:
        raise ValueError(f"store_type must be one of {sorted(ALLOWED_STORE_TYPES)}")
    return value


def _validate_store_status(value: str) -> str:
    """Validate that a store status is supported."""
    if value not in ALLOWED_STORE_STATUSES:
        raise ValueError(f"status must be one of {sorted(ALLOWED_STORE_STATUSES)}")
    return value


def _validate_services(value: list[str]) -> list[str]:
    """Validate service names and remove duplicates while preserving order."""
    cleaned = []
    seen = set()
    for item in value:
        service = item.strip()
        if service not in ALLOWED_SERVICES:
            raise ValueError(f"service must be one of {sorted(ALLOWED_SERVICES)}")
        if service not in seen:
            seen.add(service)
            cleaned.append(service)
    return cleaned


def _validate_phone(value: str) -> str:
    """Validate a phone number in XXX-XXX-XXXX format."""
    if not PHONE_PATTERN.fullmatch(value):
        raise ValueError("phone must match XXX-XXX-XXXX")
    return value


def _validate_postal_code(value: str) -> str:
    """Validate a five-digit postal code."""
    if not POSTAL_CODE_PATTERN.fullmatch(value):
        raise ValueError("address_postal_code must be a 5-digit ZIP code")
    return value


def _validate_state_code(value: str) -> str:
    """Validate and normalize a two-letter state code."""
    if not STATE_PATTERN.fullmatch(value):
        raise ValueError("address_state must be a 2-letter state code")
    return value.upper()


def _validate_country_code(value: str) -> str:
    """Validate and normalize a three-letter country code."""
    if not COUNTRY_PATTERN.fullmatch(value):
        raise ValueError("address_country must be a 3-letter country code")
    return value.upper()


def _time_to_minutes(value: str) -> int:
    """Convert a validated HH:MM time string into minutes after midnight."""
    if not TIME_PATTERN.fullmatch(value):
        raise ValueError("time must match HH:MM")

    hours, minutes = map(int, value.split(":"))
    if value == "24:00":
        return 24 * 60
    if hours > 23 or minutes > 59:
        raise ValueError("time is out of range")
    return hours * 60 + minutes


def _validate_hours_value(value: str) -> str:
    """Validate and normalize one daily hours value."""
    normalized = value.strip().lower()
    if normalized == "closed":
        return "closed"
    if not HOURS_PATTERN.fullmatch(normalized):
        raise ValueError("hours must be 'closed' or match HH:MM-HH:MM")

    open_time, close_time = normalized.split("-", 1)
    start_minutes = _time_to_minutes(open_time)
    end_minutes = _time_to_minutes(close_time)
    if start_minutes >= end_minutes:
        raise ValueError("hours must have open time earlier than close time")
    return normalized


class WeeklyHours(BaseModel):
    mon: str
    tue: str
    wed: str
    thu: str
    fri: str
    sat: str
    sun: str

    @field_validator("*", mode="before")
    @classmethod
    def validate_each_day(cls, value: Any) -> str:
        """Validate each weekly hours field before model creation."""
        if not isinstance(value, str):
            raise ValueError("hours value must be a string")
        return _validate_hours_value(value)


class StoreSearchRequest(BaseModel):
    address: str | None = None
    postal_code: str | None = None
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    radius_miles: float = Field(default=10, gt=0, le=100)
    services: list[str] = Field(default_factory=list)
    store_types: list[str] = Field(default_factory=list)
    open_now: bool | None = None

    @field_validator("address", "postal_code", mode="before")
    @classmethod
    def strip_optional_strings(cls, value: Any) -> Any:
        """Trim optional text search inputs and treat blanks as missing."""
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("must be a string")
        cleaned = value.strip()
        return cleaned or None

    @field_validator("postal_code")
    @classmethod
    def validate_postal_code(cls, value: str | None) -> str | None:
        """Validate an optional postal-code search input."""
        if value is None:
            return value
        return _validate_postal_code(value)

    @field_validator("services")
    @classmethod
    def validate_services(cls, value: list[str]) -> list[str]:
        """Validate requested service filters."""
        return _validate_services(value)

    @field_validator("store_types")
    @classmethod
    def validate_store_types(cls, value: list[str]) -> list[str]:
        """Validate requested store-type filters and remove duplicates."""
        cleaned = []
        seen = set()
        for item in value:
            store_type = item.strip()
            _validate_store_type(store_type)
            if store_type not in seen:
                seen.add(store_type)
                cleaned.append(store_type)
        return cleaned

    @model_validator(mode="after")
    def validate_search_inputs(self) -> "StoreSearchRequest":
        """Require exactly one location search mode."""
        has_address = bool(self.address)
        has_postal_code = bool(self.postal_code)
        has_coordinates = self.latitude is not None or self.longitude is not None

        provided_modes = sum([has_address, has_postal_code, has_coordinates])
        if provided_modes != 1:
            raise ValueError("provide exactly one search mode: address, postal_code, or latitude/longitude")

        if has_coordinates and (self.latitude is None or self.longitude is None):
            raise ValueError("both latitude and longitude are required together")

        return self


class StoreBase(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    store_type: str
    status: str
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    address_street: str = Field(min_length=1, max_length=255)
    address_city: str = Field(min_length=1, max_length=100)
    address_state: str
    address_postal_code: str
    address_country: str
    phone: str
    services: list[str] = Field(default_factory=list)
    hours: WeeklyHours

    @field_validator("store_type")
    @classmethod
    def validate_store_type(cls, value: str) -> str:
        """Validate and normalize the store type field."""
        return _validate_store_type(value.strip())

    @field_validator("status")
    @classmethod
    def validate_status(cls, value: str) -> str:
        """Validate and normalize the store status field."""
        return _validate_store_status(value.strip())

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, value: str) -> str:
        """Validate and normalize the phone field."""
        return _validate_phone(value.strip())

    @field_validator("address_postal_code")
    @classmethod
    def validate_postal_code(cls, value: str) -> str:
        """Validate and normalize the postal-code field."""
        return _validate_postal_code(value.strip())

    @field_validator("address_state")
    @classmethod
    def validate_state_code(cls, value: str) -> str:
        """Validate and normalize the state code field."""
        return _validate_state_code(value.strip())

    @field_validator("address_country")
    @classmethod
    def validate_country_code(cls, value: str) -> str:
        """Validate and normalize the country code field."""
        return _validate_country_code(value.strip())

    @field_validator("services")
    @classmethod
    def validate_services(cls, value: list[str]) -> list[str]:
        """Validate services supplied for a store."""
        return _validate_services(value)


class StoreCreateRequest(StoreBase):
    store_id: str = Field(min_length=1, max_length=20)

    @field_validator("store_id")
    @classmethod
    def validate_store_id(cls, value: str) -> str:
        """Trim and validate the external store id."""
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("store_id is required")
        return cleaned


class StoreUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    phone: str | None = None
    services: list[str] | None = None
    status: str | None = None
    hours: WeeklyHours | None = None

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, value: str | None) -> str | None:
        """Validate an optional updated phone number."""
        if value is None:
            return value
        return _validate_phone(value.strip())

    @field_validator("status")
    @classmethod
    def validate_status(cls, value: str | None) -> str | None:
        """Validate an optional updated status."""
        if value is None:
            return value
        return _validate_store_status(value.strip())

    @field_validator("services")
    @classmethod
    def validate_services(cls, value: list[str] | None) -> list[str] | None:
        """Validate optional updated services."""
        if value is None:
            return value
        return _validate_services(value)

    @model_validator(mode="after")
    def ensure_any_field_present(self) -> "StoreUpdateRequest":
        """Require at least one store update field."""
        if not any(
            value is not None
            for value in (self.name, self.phone, self.services, self.status, self.hours)
        ):
            raise ValueError("at least one updatable field must be provided")
        return self


class StoreResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    store_id: str
    name: str
    store_type: str
    status: str
    latitude: float
    longitude: float
    address_street: str
    address_city: str
    address_state: str
    address_postal_code: str
    address_country: str
    phone: str
    services: list[str]
    hours: dict[str, str]
    distance_miles: float | None = None
    is_open_now: bool | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class SearchMetadata(BaseModel):
    search_latitude: float
    search_longitude: float
    radius_miles: float
    services: list[str] = Field(default_factory=list)
    store_types: list[str] = Field(default_factory=list)
    open_now: bool | None = None
    result_count: int


class StoreSearchResponse(BaseModel):
    stores: list[StoreResponse]
    metadata: SearchMetadata


class CsvImportError(BaseModel):
    row_number: int
    store_id: str | None = None
    message: str


class CsvImportResult(BaseModel):
    total_rows: int
    created: int
    updated: int
    failed: int
    errors: list[CsvImportError] = Field(default_factory=list)
