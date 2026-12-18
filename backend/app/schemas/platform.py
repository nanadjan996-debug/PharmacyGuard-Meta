"""Schemas for the platform owner's administration page. Counts only; no patient data."""
from datetime import datetime

from pydantic import BaseModel, Field, field_validator

USERNAME_PATTERN = r"^[A-Za-z0-9._-]+$"
EMAIL_PATTERN = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


class PlatformPharmacySummary(BaseModel):
    id: str
    name: str
    license_number: str
    locality: str
    phone: str
    email: str
    is_active: bool
    is_demo: bool
    created_at: datetime
    staff_count: int
    active_staff_count: int
    chief_accounts: list["PlatformChiefAccount"]
    last_activity_at: datetime | None = None


class PlatformChiefAccount(BaseModel):
    id: str
    username: str
    full_name: str
    is_active: bool
    must_change_password: bool
    last_login_at: datetime | None = None


class PharmacyRegistrationRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=200)
    license_number: str = Field(..., min_length=2, max_length=100)
    address: str = Field(..., min_length=2, max_length=255)
    locality: str = Field(..., min_length=2, max_length=100)
    phone: str = Field(..., min_length=5, max_length=50)
    email: str = Field(..., max_length=100, pattern=EMAIL_PATTERN)
    superintendent_pharmacist_name: str = Field(..., min_length=2, max_length=150)
    superintendent_pharmacist_pin: str = Field(..., min_length=2, max_length=50)
    chief_username: str = Field(..., min_length=3, max_length=50, pattern=USERNAME_PATTERN)
    chief_full_name: str = Field(..., min_length=2, max_length=100)
    chief_email: str = Field(..., max_length=100, pattern=EMAIL_PATTERN)

    @field_validator("*", mode="before")
    @classmethod
    def strip_strings(cls, value):
        return value.strip() if isinstance(value, str) else value


class PharmacyRegistrationResponse(BaseModel):
    pharmacy: PlatformPharmacySummary
    chief_username: str
    temporary_password: str = Field(
        ..., description="Shown once. The chief must replace it at first sign-in."
    )


class PharmacyStatusUpdate(BaseModel):
    is_active: bool


class ChiefPasswordResetRequest(BaseModel):
    user_id: str


class ChiefPasswordResetResponse(BaseModel):
    username: str
    temporary_password: str


class PharmacyUsage(BaseModel):
    pharmacy_id: str
    pharmacy_name: str
    is_active: bool
    patients_registered: int
    consultations: int
    prescription_scans: int
    prescriptions_verified: int
    dispensings_completed: int
    active_staff: int
    ai_requests: int
    ai_input_tokens: int
    ai_output_tokens: int
    ai_estimated_cost_usd: float
    ai_unpriced_requests: int


class PlatformUsageReport(BaseModel):
    month: str
    period_start: datetime
    period_end: datetime
    pharmacies: list[PharmacyUsage]
    totals: PharmacyUsage
    pricing_note: str


class PlatformAuditEntry(BaseModel):
    id: str
    timestamp: datetime
    actor_username: str
    action: str
    entity_type: str
    entity_id: str
    details: str
    ip_address: str | None = None


PlatformPharmacySummary.model_rebuild()
