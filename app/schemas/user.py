from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator


ALLOWED_USER_ROLES = {"admin", "marketer", "viewer"}


def _validate_role(value: str) -> str:
    """Normalize and validate a supported user role."""
    cleaned = value.strip().lower()
    if cleaned not in ALLOWED_USER_ROLES:
        raise ValueError(f"role must be one of {sorted(ALLOWED_USER_ROLES)}")
    return cleaned


class UserCreateRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    role: str

    @field_validator("role")
    @classmethod
    def validate_role(cls, value: str) -> str:
        """Validate the role supplied while creating a user."""
        return _validate_role(value)


class UserUpdateRequest(BaseModel):
    role: str | None = None
    is_active: bool | None = None

    @field_validator("role")
    @classmethod
    def validate_role(cls, value: str | None) -> str | None:
        """Validate an optional role supplied while updating a user."""
        if value is None:
            return value
        return _validate_role(value)

    @model_validator(mode="after")
    def ensure_any_field_present(self) -> "UserUpdateRequest":
        """Require at least one user update field."""
        if self.role is None and self.is_active is None:
            raise ValueError("at least one field must be provided")
        return self


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    user_id: str
    email: EmailStr
    role: str
    is_active: bool
    created_at: datetime | None = None
    updated_at: datetime | None = None
