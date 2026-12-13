"""
Pydantic Schemas for Persistent Patient Registry & Epistemic Clinical Profiles.
"""
from datetime import datetime, date
from typing import Optional, Literal
from pydantic import BaseModel, Field, ConfigDict, field_validator


EpistemicFactStatus = Literal[
    "CONFIRMED_OBJECTIVE",
    "REPORTED_UNVERIFIED",
    "PATIENT_UNKNOWN",
    "NOT_COLLECTED",
    "CLINICALLY_IRRELEVANT",
    # Legacy aliases normalized to REPORTED_UNVERIFIED on ingest
    "SUSPECTED_PATIENT_REPORTED",
    "PRESUMED_CLINICAL_SIGN",
    "HISTORICAL_UNVERIFIED",
    "REFUTED_INACTIVE",
]

_LEGACY_EPISTEMIC_ALIASES = {
    "SUSPECTED_PATIENT_REPORTED": "REPORTED_UNVERIFIED",
    "PRESUMED_CLINICAL_SIGN": "REPORTED_UNVERIFIED",
    "HISTORICAL_UNVERIFIED": "REPORTED_UNVERIFIED",
}


class PatientClinicalFactCreate(BaseModel):
    category: Literal["ALLERGY", "COMORBIDITY", "DIAGNOSTIC", "WARNING"]
    fact_key: str = Field(..., min_length=1, max_length=100)
    fact_display: str = Field(..., min_length=1, max_length=255)
    epistemic_status: EpistemicFactStatus = "REPORTED_UNVERIFIED"
    reaction_details: Optional[str] = Field(None, max_length=255)
    recorded_by_name: Optional[str] = Field("Supervising Pharmacist", max_length=100)
    source_consultation_id: Optional[str] = None

    @field_validator("epistemic_status", mode="after")
    @classmethod
    def normalize_epistemic_status(cls, value: str) -> str:
        return _LEGACY_EPISTEMIC_ALIASES.get(value, value)


class PatientClinicalFactResponse(BaseModel):
    id: str
    patient_id: str
    category: str
    fact_key: str
    fact_display: str
    epistemic_status: str
    reaction_details: Optional[str] = None
    documented_at: datetime
    recorded_by_name: str
    is_active: bool
    source_consultation_id: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)


class PatientMedicationCreate(BaseModel):
    drug_name: str = Field(..., min_length=1, max_length=150)
    strength: Optional[str] = Field(None, max_length=50)
    dosage_form: Optional[str] = Field(None, max_length=50)
    frequency: Optional[str] = Field(None, max_length=50)
    indication: Optional[str] = Field(None, max_length=150)
    start_date: Optional[date] = None
    notes: Optional[str] = Field(None, max_length=255)
    epistemic_status: EpistemicFactStatus = "REPORTED_UNVERIFIED"
    recorded_by_name: Optional[str] = Field("Supervising Pharmacist", max_length=100)

    @field_validator("epistemic_status", mode="after")
    @classmethod
    def normalize_epistemic_status(cls, value: str) -> str:
        return _LEGACY_EPISTEMIC_ALIASES.get(value, value)


class PatientMedicationResponse(BaseModel):
    id: str
    patient_id: str
    drug_name: str
    strength: Optional[str] = None
    dosage_form: Optional[str] = None
    frequency: Optional[str] = None
    indication: Optional[str] = None
    start_date: Optional[date] = None
    is_active: bool
    notes: Optional[str] = None
    epistemic_status: str = "CONFIRMED_OBJECTIVE"
    last_confirmed_at: Optional[datetime] = None
    recorded_by_name: Optional[str] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class PatientCreate(BaseModel):
    first_name: str = Field(..., min_length=1, max_length=100)
    last_name: str = Field(..., min_length=1, max_length=100)
    date_of_birth: Optional[date] = None
    recorded_age_years: Optional[int] = Field(None, ge=0, le=130)
    recorded_age_months: Optional[int] = Field(None, ge=0, le=60)
    gender: Literal["FEMALE", "MALE", "OTHER", "UNKNOWN"] = "UNKNOWN"
    phone_number: Optional[str] = Field(None, max_length=30)
    address_locality: Optional[str] = Field(None, max_length=255)
    emergency_contact_name: Optional[str] = Field(None, max_length=100)
    emergency_contact_phone: Optional[str] = Field(None, max_length=30)
    emergency_contact_relationship: Optional[str] = Field(None, max_length=50)
    national_id_number: Optional[str] = Field(None, max_length=50)
    initial_allergies: Optional[list[PatientClinicalFactCreate]] = Field(default_factory=list)
    initial_comorbidities: Optional[list[PatientClinicalFactCreate]] = Field(default_factory=list)
    initial_medications: Optional[list[PatientMedicationCreate]] = Field(default_factory=list)


class PatientUpdate(BaseModel):
    first_name: Optional[str] = Field(None, min_length=1, max_length=100)
    last_name: Optional[str] = Field(None, min_length=1, max_length=100)
    date_of_birth: Optional[date] = None
    recorded_age_years: Optional[int] = Field(None, ge=0, le=130)
    recorded_age_months: Optional[int] = Field(None, ge=0, le=60)
    gender: Optional[Literal["FEMALE", "MALE", "OTHER", "UNKNOWN"]] = None
    phone_number: Optional[str] = Field(None, max_length=30)
    address_locality: Optional[str] = Field(None, max_length=255)
    emergency_contact_name: Optional[str] = Field(None, max_length=100)
    emergency_contact_phone: Optional[str] = Field(None, max_length=30)
    emergency_contact_relationship: Optional[str] = Field(None, max_length=50)
    national_id_number: Optional[str] = Field(None, max_length=50)
    is_active: Optional[bool] = None


class PatientListItem(BaseModel):
    id: str
    patient_identifier: str
    first_name: str
    last_name: str
    full_name: str
    age_display: str
    gender: str
    phone_number: Optional[str] = None
    address_locality: Optional[str] = None
    allergies_count: int = 0
    comorbidities_count: int = 0
    active_medications_count: int = 0
    created_at: datetime
    last_visit_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


class PatientDetailResponse(BaseModel):
    id: str
    patient_identifier: str
    first_name: str
    last_name: str
    full_name: str
    date_of_birth: Optional[date] = None
    recorded_age_years: Optional[int] = None
    recorded_age_months: Optional[int] = None
    age_display: str
    gender: str
    phone_number: Optional[str] = None
    address_locality: Optional[str] = None
    emergency_contact_name: Optional[str] = None
    emergency_contact_phone: Optional[str] = None
    emergency_contact_relationship: Optional[str] = None
    national_id_number: Optional[str] = None
    is_active: bool
    created_at: datetime
    updated_at: datetime
    clinical_facts: list[PatientClinicalFactResponse] = Field(default_factory=list)
    medications: list[PatientMedicationResponse] = Field(default_factory=list)
    recent_consultations_count: int = 0

    model_config = ConfigDict(from_attributes=True)


class PatientTimelineItemResponse(BaseModel):
    encounter_id: str
    encounter_type: Literal["CONSULTATION", "PRESCRIPTION_SCAN", "DISPENSING"]
    encounter_number: str
    timestamp: datetime
    summary: str
    status: str
    prescriber_or_clinician: str
    items_count: int = 0
    has_red_flag: bool = False
    referral_urgency: Optional[str] = None
