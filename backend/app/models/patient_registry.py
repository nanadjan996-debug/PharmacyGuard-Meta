"""
Persistent Community Patient Registry Models.
Provides persistent patient identity, 5-state epistemic clinical facts,
and longitudinal chronic/home medication tracking under Ghana Data Protection Act 843.
"""
from datetime import datetime, date, timezone
import uuid
from sqlalchemy import String, Boolean, DateTime, Date, Integer, ForeignKey, Index
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.core.database import Base
from sqlalchemy import UniqueConstraint
from app.core.tenancy import TenantMixin


class Patient(TenantMixin, Base):
    """
    Persistent community patient master index.
    Allows community pharmacies to identify returning patients and retain longitudinal records.
    """
    __tablename__ = "patients"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    patient_identifier: Mapped[str] = mapped_column(String(50), index=True, nullable=False)
    first_name: Mapped[str] = mapped_column(String(100), nullable=False)
    last_name: Mapped[str] = mapped_column(String(100), nullable=False)
    date_of_birth: Mapped[date | None] = mapped_column(Date, nullable=True)
    recorded_age_years: Mapped[int | None] = mapped_column(Integer, nullable=True)
    recorded_age_months: Mapped[int | None] = mapped_column(Integer, nullable=True)
    gender: Mapped[str] = mapped_column(String(20), default="UNKNOWN", nullable=False)
    phone_number: Mapped[str | None] = mapped_column(String(30), index=True, nullable=True)
    address_locality: Mapped[str | None] = mapped_column(String(255), nullable=True)
    emergency_contact_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    emergency_contact_phone: Mapped[str | None] = mapped_column(String(30), nullable=True)
    emergency_contact_relationship: Mapped[str | None] = mapped_column(String(50), nullable=True)
    national_id_number: Mapped[str | None] = mapped_column(String(50), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    # Relationships
    clinical_facts: Mapped[list["PatientClinicalFact"]] = relationship(
        "PatientClinicalFact", back_populates="patient", cascade="all, delete-orphan", order_by="desc(PatientClinicalFact.documented_at)"
    )
    medication_records: Mapped[list["PatientMedicationRecord"]] = relationship(
        "PatientMedicationRecord", back_populates="patient", cascade="all, delete-orphan", order_by="desc(PatientMedicationRecord.created_at)"
    )
    consultations: Mapped[list["CommunityConsultation"]] = relationship(
        "CommunityConsultation", back_populates="patient", foreign_keys="CommunityConsultation.patient_id"
    )

    __table_args__ = (
        UniqueConstraint("pharmacy_id", "patient_identifier", name="uq_patients_pharmacy_identifier"),
        Index("ix_patients_name_lookup", "last_name", "first_name"),
    )


class PatientClinicalFact(TenantMixin, Base):
    """
    Epistemic clinical facts linked to a patient profile.
    Follows the canonical 5-state clinical epistemic model:
      CONFIRMED_OBJECTIVE, REPORTED_UNVERIFIED, PATIENT_UNKNOWN, NOT_COLLECTED, CLINICALLY_IRRELEVANT
    (with REFUTED_INACTIVE reserved exclusively for deactivated/refuted historical records).
    """
    __tablename__ = "patient_clinical_facts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    patient_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("patients.id", ondelete="CASCADE"), nullable=False, index=True
    )
    category: Mapped[str] = mapped_column(String(50), nullable=False)  # ALLERGY, COMORBIDITY, DIAGNOSTIC, WARNING
    fact_key: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    fact_display: Mapped[str] = mapped_column(String(255), nullable=False)
    epistemic_status: Mapped[str] = mapped_column(String(30), default="REPORTED_UNVERIFIED", nullable=False)
    reaction_details: Mapped[str | None] = mapped_column(String(255), nullable=True)
    documented_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False
    )
    recorded_by_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    recorded_by_name: Mapped[str] = mapped_column(String(100), default="Supervising Pharmacist", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    source_consultation_id: Mapped[str | None] = mapped_column(String(36), nullable=True)

    patient: Mapped["Patient"] = relationship("Patient", back_populates="clinical_facts")


class PatientMedicationRecord(TenantMixin, Base):
    """
    Chronic or active home regimen medications reported or dispensed for a patient.
    """
    __tablename__ = "patient_medication_records"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    patient_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("patients.id", ondelete="CASCADE"), nullable=False, index=True
    )
    drug_name: Mapped[str] = mapped_column(String(150), nullable=False)
    strength: Mapped[str | None] = mapped_column(String(50), nullable=True)
    dosage_form: Mapped[str | None] = mapped_column(String(50), nullable=True)
    frequency: Mapped[str | None] = mapped_column(String(50), nullable=True)
    indication: Mapped[str | None] = mapped_column(String(150), nullable=True)
    start_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    epistemic_status: Mapped[str] = mapped_column(String(30), default="CONFIRMED_OBJECTIVE", nullable=False)
    last_confirmed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False
    )
    recorded_by_name: Mapped[str] = mapped_column(String(100), default="Supervising Pharmacist", nullable=False)
    notes: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False
    )

    patient: Mapped["Patient"] = relationship("Patient", back_populates="medication_records")
