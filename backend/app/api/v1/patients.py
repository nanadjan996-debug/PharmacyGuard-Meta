"""
Patient Registry API endpoints for community pharmacy patient identification,
reusable clinical profiles, and longitudinal care timelines.
"""
from datetime import datetime, timezone
import json
import logging
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session
from sqlalchemy import or_, desc, func

from app.api.deps import (
    get_db,
    require_any_pharmacist,
    require_patient_registry_search,
    require_patient_clinical_access,
)
from app.core.sequences import next_sequence_number
from app.models.user import User
from app.models.patient_registry import Patient, PatientClinicalFact, PatientMedicationRecord
from app.models.community import CommunityConsultation, CommunityPrescriptionScan
from app.models.dispensing import DispensingTransaction
from app.models.audit import AuditEvent
from app.schemas.patient_registry import (
    PatientCreate,
    PatientUpdate,
    PatientListItem,
    PatientDetailResponse,
    PatientClinicalFactCreate,
    PatientClinicalFactResponse,
    PatientMedicationCreate,
    PatientMedicationResponse,
    PatientTimelineItemResponse,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/patients", tags=["Patient Registry"])


def _calculate_age_display(patient: Patient) -> str:
    """Format human-readable age for clinical presentation."""
    if patient.recorded_age_years is not None:
        if patient.recorded_age_years < 5 and patient.recorded_age_months is not None:
            return f"{patient.recorded_age_years}y {patient.recorded_age_months}m"
        return f"{patient.recorded_age_years}y"
    if patient.recorded_age_months is not None:
        return f"{patient.recorded_age_months}m"
    if patient.date_of_birth is not None:
        today = datetime.now(timezone.utc).date()
        years = today.year - patient.date_of_birth.year - (
            (today.month, today.day) < (patient.date_of_birth.month, patient.date_of_birth.day)
        )
        return f"{years}y"
    return "Unknown"


def _generate_patient_identifier(db: Session) -> str:
    """Generate concurrency-safe sequential patient identifier PT-YYYY-NNNN."""
    current_year = datetime.now(timezone.utc).year
    prefix = f"PT-{current_year}-"
    return next_sequence_number(
        db,
        prefix=prefix,
        model_cls=Patient,
        column_attr=Patient.patient_identifier,
        padding=4,
    )


def _mask_national_id(raw_id: Optional[str]) -> Optional[str]:
    """Mask Ghana Card / national identifier so full PINs are never exposed in routine API responses."""
    if not raw_id:
        return None
    cleaned = raw_id.strip()
    if not cleaned:
        return None
    if len(cleaned) <= 4:
        return "*" * len(cleaned)
    if cleaned.upper().startswith("GHA-"):
        return f"GHA-{'*' * max(4, len(cleaned) - 8)}{cleaned[-4:]}"
    return f"{'*' * max(4, len(cleaned) - 4)}{cleaned[-4:]}"


def _build_patient_detail_response(patient: Patient) -> PatientDetailResponse:
    """Build patient detail response with masked national ID and active facts/medications."""
    facts = [
        PatientClinicalFactResponse.model_validate(f)
        for f in patient.clinical_facts
        if f.is_active
    ]
    meds = [
        PatientMedicationResponse.model_validate(m)
        for m in patient.medication_records
        if m.is_active
    ]
    return PatientDetailResponse(
        id=patient.id,
        patient_identifier=patient.patient_identifier,
        first_name=patient.first_name,
        last_name=patient.last_name,
        full_name=f"{patient.first_name} {patient.last_name}",
        date_of_birth=patient.date_of_birth,
        recorded_age_years=patient.recorded_age_years,
        recorded_age_months=patient.recorded_age_months,
        age_display=_calculate_age_display(patient),
        gender=patient.gender,
        phone_number=patient.phone_number,
        address_locality=patient.address_locality,
        emergency_contact_name=patient.emergency_contact_name,
        emergency_contact_phone=patient.emergency_contact_phone,
        emergency_contact_relationship=patient.emergency_contact_relationship,
        national_id_number=_mask_national_id(patient.national_id_number),
        is_active=patient.is_active,
        created_at=patient.created_at,
        updated_at=patient.updated_at,
        clinical_facts=facts,
        medications=meds,
        recent_consultations_count=len(patient.consultations),
    )


@router.get("", response_model=list[PatientListItem])
def list_patients(
    search: Optional[str] = Query(None, description="Search by phone, patient identifier, or name"),
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    active_only: bool = Query(True),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_patient_registry_search),
) -> list[PatientListItem]:
    """Search and list persistent patients in the operating pharmacy workspace."""
    query = db.query(Patient)
    if active_only:
        query = query.filter(Patient.is_active.is_(True))

    if search:
        s = f"%{search.strip()}%"
        query = query.filter(
            or_(
                Patient.patient_identifier.ilike(s),
                Patient.first_name.ilike(s),
                Patient.last_name.ilike(s),
                Patient.phone_number.ilike(s),
                Patient.address_locality.ilike(s),
                (Patient.first_name + " " + Patient.last_name).ilike(s),
            )
        )

    patients = query.order_by(desc(Patient.created_at)).offset(offset).limit(limit).all()

    results: list[PatientListItem] = []
    for p in patients:
        active_facts = [f for f in p.clinical_facts if f.is_active]
        allergies_count = sum(1 for f in active_facts if f.category == "ALLERGY")
        comorbidities_count = sum(1 for f in active_facts if f.category == "COMORBIDITY")
        meds_count = sum(1 for m in p.medication_records if m.is_active)
        last_visit = p.consultations[0].created_at if p.consultations else None

        results.append(
            PatientListItem(
                id=p.id,
                patient_identifier=p.patient_identifier,
                first_name=p.first_name,
                last_name=p.last_name,
                full_name=f"{p.first_name} {p.last_name}",
                age_display=_calculate_age_display(p),
                gender=p.gender,
                phone_number=p.phone_number,
                address_locality=p.address_locality,
                allergies_count=allergies_count,
                comorbidities_count=comorbidities_count,
                active_medications_count=meds_count,
                created_at=p.created_at,
                last_visit_at=last_visit,
            )
        )
    return results


@router.post("", response_model=PatientDetailResponse, status_code=status.HTTP_201_CREATED)
def register_patient(
    payload: PatientCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_patient_clinical_access),
) -> PatientDetailResponse:
    """Register a new persistent patient profile with optional initial clinical facts."""
    identifier = _generate_patient_identifier(db)

    # Check for phone duplicate if phone is provided
    if payload.phone_number:
        clean_phone = payload.phone_number.strip().replace(" ", "").replace("-", "")
        existing = db.query(Patient).filter(Patient.phone_number == clean_phone).first()
        if existing:
            # We allow registration but log duplicate note; phone numbers can be shared in households
            logger.info("New patient registered with shared household phone: %s", clean_phone)

    patient = Patient(
        patient_identifier=identifier,
        first_name=payload.first_name.strip(),
        last_name=payload.last_name.strip(),
        date_of_birth=payload.date_of_birth,
        recorded_age_years=payload.recorded_age_years,
        recorded_age_months=payload.recorded_age_months,
        gender=payload.gender,
        phone_number=payload.phone_number.strip() if payload.phone_number else None,
        address_locality=payload.address_locality.strip() if payload.address_locality else None,
        emergency_contact_name=payload.emergency_contact_name.strip() if payload.emergency_contact_name else None,
        emergency_contact_phone=payload.emergency_contact_phone.strip() if payload.emergency_contact_phone else None,
        emergency_contact_relationship=payload.emergency_contact_relationship.strip() if payload.emergency_contact_relationship else None,
        national_id_number=payload.national_id_number.strip() if payload.national_id_number else None,
        is_active=True,
    )
    db.add(patient)
    db.flush()

    # Add initial allergies
    for allergy in payload.initial_allergies:
        fact = PatientClinicalFact(
            patient_id=patient.id,
            category="ALLERGY",
            fact_key=allergy.fact_key.strip().lower(),
            fact_display=allergy.fact_display.strip(),
            epistemic_status=allergy.epistemic_status,
            reaction_details=allergy.reaction_details,
            recorded_by_id=current_user.id,
            recorded_by_name=current_user.full_name,
        )
        db.add(fact)

    # Add initial comorbidities
    for comorb in payload.initial_comorbidities:
        fact = PatientClinicalFact(
            patient_id=patient.id,
            category="COMORBIDITY",
            fact_key=comorb.fact_key.strip().lower(),
            fact_display=comorb.fact_display.strip(),
            epistemic_status=comorb.epistemic_status,
            reaction_details=comorb.reaction_details,
            recorded_by_id=current_user.id,
            recorded_by_name=current_user.full_name,
        )
        db.add(fact)

    # Add initial home medications
    for med in payload.initial_medications:
        m = PatientMedicationRecord(
            patient_id=patient.id,
            drug_name=med.drug_name.strip(),
            strength=med.strength.strip() if med.strength else None,
            dosage_form=med.dosage_form.strip() if med.dosage_form else None,
            frequency=med.frequency.strip() if med.frequency else None,
            indication=med.indication.strip() if med.indication else None,
            start_date=med.start_date,
            notes=med.notes.strip() if med.notes else None,
            epistemic_status=med.epistemic_status,
            last_confirmed_at=datetime.now(timezone.utc),
            recorded_by_name=current_user.full_name,
        )
        db.add(m)

    audit_event = AuditEvent(
        actor_id=current_user.id,
        actor_username=current_user.username,
        actor_role=",".join([r.role_id for r in current_user.roles]),
        action="PATIENT_REGISTERED",
        entity_type="Patient",
        entity_id=patient.id,
        details=json.dumps({
            "patient_identifier": identifier,
            "patient_name": f"{patient.first_name} {patient.last_name}",
            "phone_number": patient.phone_number,
        }),
    )
    db.add(audit_event)
    db.commit()
    db.refresh(patient)

    return _build_patient_detail_response(patient)


@router.get("/{patient_id}", response_model=PatientDetailResponse)
def get_patient_detail(
    patient_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_patient_clinical_access),
) -> PatientDetailResponse:
    """Retrieve complete patient profile, active clinical facts, and medication regimen (audited)."""
    patient = db.query(Patient).filter(Patient.id == patient_id).first()
    if not patient:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Patient with ID {patient_id} not found",
        )

    audit_event = AuditEvent(
        actor_id=current_user.id,
        actor_username=current_user.username,
        actor_role=",".join([r.role_id for r in current_user.roles]),
        action="PATIENT_RECORD_VIEWED",
        entity_type="Patient",
        entity_id=patient.id,
        details=json.dumps({"patient_identifier": patient.patient_identifier}),
    )
    db.add(audit_event)
    db.commit()

    return _build_patient_detail_response(patient)


@router.put("/{patient_id}", response_model=PatientDetailResponse)
def update_patient(
    patient_id: str,
    payload: PatientUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_patient_clinical_access),
) -> PatientDetailResponse:
    """Update patient demographic and contact details."""
    patient = db.query(Patient).filter(Patient.id == patient_id).first()
    if not patient:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Patient with ID {patient_id} not found",
        )

    update_fields = payload.model_dump(exclude_unset=True)
    for field, val in update_fields.items():
        if isinstance(val, str):
            val = val.strip()
        setattr(patient, field, val)

    patient.updated_at = datetime.now(timezone.utc)

    audit_event = AuditEvent(
        actor_id=current_user.id,
        actor_username=current_user.username,
        actor_role=",".join([r.role_id for r in current_user.roles]),
        action="PATIENT_UPDATED",
        entity_type="Patient",
        entity_id=patient.id,
        details=json.dumps({"updated_fields": list(update_fields.keys())}),
    )
    db.add(audit_event)
    db.commit()
    db.refresh(patient)

    return _build_patient_detail_response(patient)


@router.get("/{patient_id}/timeline", response_model=list[PatientTimelineItemResponse])
def get_patient_timeline(
    patient_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_patient_clinical_access),
) -> list[PatientTimelineItemResponse]:
    """Retrieve chronological care history of consultations and dispensing encounters for the patient (audited)."""
    patient = db.query(Patient).filter(Patient.id == patient_id).first()
    if not patient:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Patient with ID {patient_id} not found",
        )

    # Fetch consultations linked to patient_id or matching patient_identifier
    consultations = (
        db.query(CommunityConsultation)
        .filter(
            or_(
                CommunityConsultation.patient_id == patient_id,
                CommunityConsultation.patient_identifier == patient.patient_identifier,
            )
        )
        .order_by(desc(CommunityConsultation.created_at))
        .all()
    )

    dispensing_txs = (
        db.query(DispensingTransaction)
        .filter(DispensingTransaction.patient_id == patient_id)
        .order_by(desc(DispensingTransaction.created_at))
        .all()
    )
    prescription_scans = (
        db.query(CommunityPrescriptionScan)
        .filter(CommunityPrescriptionScan.patient_identifier == patient.patient_identifier)
        .order_by(desc(CommunityPrescriptionScan.created_at))
        .all()
    )

    timeline: list[PatientTimelineItemResponse] = []
    for c in consultations:
        timeline.append(
            PatientTimelineItemResponse(
                encounter_id=c.id,
                encounter_type="CONSULTATION",
                encounter_number=c.consultation_number,
                timestamp=c.created_at,
                summary=c.chief_complaint,
                status=c.status,
                prescriber_or_clinician=c.reviewed_by_name or "Counter Pharmacist",
                items_count=len(c.items),
                has_red_flag=c.referral_triggered,
                referral_urgency=c.referral_urgency,
            )
        )

    for tx in dispensing_txs:
        timeline.append(
            PatientTimelineItemResponse(
                encounter_id=tx.id,
                encounter_type="DISPENSING",
                encounter_number=tx.transaction_number,
                timestamp=tx.dispensed_at or tx.created_at,
                summary=tx.counseling_notes or f"Dispensing encounter ({len(tx.items)} line items)",
                status=tx.status,
                prescriber_or_clinician=tx.dispensed_by_name or tx.authorized_by_name,
                items_count=len(tx.items),
                has_red_flag=False,
                referral_urgency=None,
            )
        )

    for scan in prescription_scans:
        timeline.append(
            PatientTimelineItemResponse(
                encounter_id=scan.id,
                encounter_type="PRESCRIPTION_SCAN",
                encounter_number=scan.scan_number,
                timestamp=scan.created_at,
                summary=f"Prescription scan reviewed ({len(scan.items)} medication item(s))",
                status=scan.status,
                prescriber_or_clinician=scan.pharmacist_confirmed_by or "Unreviewed prescription scan",
                items_count=len(scan.items),
                has_red_flag=False,
                referral_urgency=None,
            )
        )

    timeline.sort(key=lambda item: item.timestamp, reverse=True)

    audit_event = AuditEvent(
        actor_id=current_user.id,
        actor_username=current_user.username,
        actor_role=",".join([r.role_id for r in current_user.roles]),
        action="PATIENT_TIMELINE_VIEWED",
        entity_type="Patient",
        entity_id=patient.id,
        details=json.dumps({
            "patient_identifier": patient.patient_identifier,
            "encounters_count": len(timeline),
        }),
    )
    db.add(audit_event)
    db.commit()

    return timeline


@router.post("/{patient_id}/clinical-facts", response_model=PatientClinicalFactResponse)
def add_patient_clinical_fact(
    patient_id: str,
    payload: PatientClinicalFactCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_any_pharmacist),
) -> PatientClinicalFactResponse:
    """Add a documented allergy or comorbidity fact to a patient profile."""
    patient = db.query(Patient).filter(Patient.id == patient_id).first()
    if not patient:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Patient with ID {patient_id} not found",
        )

    clean_key = payload.fact_key.strip().lower()
    # Check if duplicate active fact exists
    existing = (
        db.query(PatientClinicalFact)
        .filter(
            PatientClinicalFact.patient_id == patient_id,
            PatientClinicalFact.fact_key == clean_key,
            PatientClinicalFact.is_active.is_(True),
        )
        .first()
    )
    if existing:
        # Update existing epistemic status
        existing.epistemic_status = payload.epistemic_status
        existing.fact_display = payload.fact_display.strip()
        existing.reaction_details = payload.reaction_details
        existing.recorded_by_id = current_user.id
        existing.recorded_by_name = current_user.full_name
        existing.documented_at = datetime.now(timezone.utc)
        target = existing
    else:
        target = PatientClinicalFact(
            patient_id=patient.id,
            category=payload.category,
            fact_key=clean_key,
            fact_display=payload.fact_display.strip(),
            epistemic_status=payload.epistemic_status,
            reaction_details=payload.reaction_details,
            recorded_by_id=current_user.id,
            recorded_by_name=current_user.full_name,
            source_consultation_id=payload.source_consultation_id,
            is_active=True,
        )
        db.add(target)

    db.commit()
    db.refresh(target)
    return PatientClinicalFactResponse.model_validate(target)


@router.put("/{patient_id}/clinical-facts/{fact_id}/refute", status_code=status.HTTP_200_OK)
def refute_patient_clinical_fact(
    patient_id: str,
    fact_id: str,
    rationale: str = Query(..., min_length=5, description="Audited clinical reason for refuting this fact"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_any_pharmacist),
):
    """Refute a prior clinical fact (marks epistemic status REFUTED_INACTIVE)."""
    fact = (
        db.query(PatientClinicalFact)
        .filter(
            PatientClinicalFact.id == fact_id,
            PatientClinicalFact.patient_id == patient_id,
        )
        .first()
    )
    if not fact:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Clinical fact not found",
        )

    fact.epistemic_status = "REFUTED_INACTIVE"
    fact.is_active = False
    fact.reaction_details = f"Refuted: {rationale.strip()}"
    fact.recorded_by_id = current_user.id
    fact.recorded_by_name = current_user.full_name

    audit_event = AuditEvent(
        actor_id=current_user.id,
        actor_username=current_user.username,
        actor_role=",".join([r.role_id for r in current_user.roles]),
        action="CLINICAL_FACT_REFUTED",
        entity_type="PatientClinicalFact",
        entity_id=fact.id,
        details=json.dumps({"fact_key": fact.fact_key, "rationale": rationale}),
    )
    db.add(audit_event)
    db.commit()
    return {"status": "success", "message": f"Clinical fact {fact.fact_key} refuted successfully"}


@router.post("/{patient_id}/medications", response_model=PatientMedicationResponse)
def add_patient_medication(
    patient_id: str,
    payload: PatientMedicationCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_patient_clinical_access),
) -> PatientMedicationResponse:
    """Record an active chronic or home medication for the patient."""
    patient = db.query(Patient).filter(Patient.id == patient_id).first()
    if not patient:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Patient with ID {patient_id} not found",
        )

    med = PatientMedicationRecord(
        patient_id=patient.id,
        drug_name=payload.drug_name.strip(),
        strength=payload.strength.strip() if payload.strength else None,
        dosage_form=payload.dosage_form.strip() if payload.dosage_form else None,
        frequency=payload.frequency.strip() if payload.frequency else None,
        indication=payload.indication.strip() if payload.indication else None,
        start_date=payload.start_date,
        notes=payload.notes.strip() if payload.notes else None,
        is_active=True,
        epistemic_status=payload.epistemic_status,
        last_confirmed_at=datetime.now(timezone.utc),
        recorded_by_name=current_user.full_name,
    )
    db.add(med)
    db.commit()
    db.refresh(med)
    return PatientMedicationResponse.model_validate(med)
