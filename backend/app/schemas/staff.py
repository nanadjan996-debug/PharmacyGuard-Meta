"""Pydantic schemas for pharmacy staff administration."""
from datetime import datetime
from pydantic import BaseModel, Field, ConfigDict, field_validator


class StaffCreate(BaseModel):
    username: str = Field(..., min_length=3, max_length=50, pattern=r"^[A-Za-z0-9._-]+$")
    email: str = Field(..., min_length=3, max_length=100, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    full_name: str = Field(..., min_length=1, max_length=100)
    password: str = Field(..., min_length=12, max_length=72)
    phone_number: str | None = Field(None, max_length=30)
    professional_pin: str | None = Field(None, max_length=50)
    qualification: str | None = Field(None, max_length=100)
    role_ids: list[str] = Field(..., min_length=1)

    @field_validator("full_name")
    @classmethod
    def full_name_must_not_be_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Full name cannot be blank.")
        return value

    @field_validator("password")
    @classmethod
    def password_must_fit_bcrypt(cls, value: str) -> str:
        if len(value.encode("utf-8")) > 72:
            raise ValueError("Password must be no more than 72 UTF-8 bytes.")
        return value


class StaffPasswordReset(BaseModel):
    temporary_password: str = Field(..., min_length=12, max_length=72)

    @field_validator("temporary_password")
    @classmethod
    def fit_bcrypt(cls, value: str) -> str:
        if len(value.encode("utf-8")) > 72:
            raise ValueError("Password must be no more than 72 UTF-8 bytes.")
        return value


class StaffUpdate(BaseModel):
    is_active: bool | None = None
    role_ids: list[str] | None = Field(None, min_length=1)


class StaffResponse(BaseModel):
    id: str
    username: str
    email: str
    full_name: str
    phone_number: str | None = None
    professional_pin: str | None = None
    qualification: str | None = None
    roles: list[str]
    is_active: bool
    must_change_password: bool = False
    last_login_at: datetime | None = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
