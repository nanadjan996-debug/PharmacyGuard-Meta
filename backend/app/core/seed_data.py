"""Synthetic benchmark dataset and demo user seeder for PharmacyGuard.

All patient records, clinical rules, and inventory levels are completely synthetic
demonstration artifacts for the Meta Global AI Developer Hackathon.
"""
from datetime import datetime, date, timezone
from sqlalchemy.orm import Session
from app.core.security import hash_password
from app.models.user import User, Role, UserRole
from app.models.patient import SyntheticPatient, PatientDiagnosis, PatientAllergy
from app.models.reference import (
    MedicationReference,
    IndicationRule,
    AllergyCrossReactivityRule,
    DrugInteractionRule,
    DosageRule,
)
from app.models.prescription import Prescription, PrescriptionItem
from app.models.inventory import InventoryItem, InventoryTransaction
from app.models.review import PharmacistReview, ReviewFinding
from app.models.audit import AuditEvent
from app.models.education import EducationalCase
from app.models.pharmacy_profile import PharmacyProfile
from app.core.tenancy import pharmacy_scope, unscoped
from app.models.patient_registry import Patient, PatientClinicalFact, PatientMedicationRecord
from app.models.multi_batch_inventory import (
    InventorySupplier,
    InventoryMedicine,
    InventoryBatch,
    InventoryMovement,
)
from app.models.community import (
    ClinicalRuleMeta,
    CommunityConsultation,
    CommunityConsultationItem,
    CommunityFinding,
)


def seed_system_roles(db: Session) -> int:
    """Seed canonical operational and simulation roles idempotently."""
    roles_data = [
        {"id": "pharmacy_admin", "name": "Pharmacy Administrator", "description": "Manage pharmacy settings, provision/deactivate staff, assign roles, manage inventory & suppliers, and view audit logs."},
        {"id": "staff_pharmacist", "name": "Pharmacist", "description": "Access patient profiles, consultations, prescription verification, dispensing authorization & handover."},
        {"id": "chief_pharmacist", "name": "Chief Pharmacist", "description": "Superintendent oversight, escalation resolution, override audit ledger, staff governance, and inventory control."},
        {"id": "pharmacy_technician", "name": "Pharmacy Technician", "description": "Register stock receipts, audited stock adjustments, search patients, assist intake, and prepare dispensing."},
        {"id": "cashier", "name": "Cashier", "description": "Access permitted point-of-sale payment summaries without access to clinical histories or clinical authorization."},
        {"id": "pharmacy_student", "name": "Pharmacy Student", "description": "Educational simulation cases and determination scoring only. Blocked from real patient records and stock operations."},
    ]
    added = 0
    for r in roles_data:
        existing_role = db.query(Role).filter_by(id=r["id"]).first()
        if not existing_role:
            db.add(Role(**r))
            added += 1
        else:
            existing_role.name = r["name"]
            existing_role.description = r["description"]
    db.commit()
    return added


DEMO_PHARMACY_ID = "pharm-demo-0001"


def ensure_demo_pharmacy(db: Session) -> str:
    """Return the id of the demonstration pharmacy, creating it if needed."""
    with unscoped(db):
        existing = db.query(PharmacyProfile).filter(PharmacyProfile.is_demo.is_(True)).first()
        if existing:
            return existing.id
        db.add(
            PharmacyProfile(
                id=DEMO_PHARMACY_ID,
                name="PharmacyGuard Community Health Pharmacy (Demo)",
                license_number="PC-GH-2026-DEMO-0042",
                superintendent_pharmacist_name="Dr. Sarah Lin, PharmD",
                superintendent_pharmacist_pin="PHARM-PCGH-88219",
                address="Plot 14, Independence Avenue, Osu, Accra, Ghana",
                locality="Accra Metropolitan",
                phone="+233 30 277 8899",
                email="dispensary@pharmacyguard.demo",
                is_active=True,
                is_demo=True,
            )
        )
        db.commit()
    return DEMO_PHARMACY_ID


def seed_database(db: Session) -> dict[str, int]:
    """
    Idempotent demonstration seeder. All demo records belong to the demonstration pharmacy,
    never to a real pharmacy.
    """
    demo_id = ensure_demo_pharmacy(db)
    with pharmacy_scope(db, demo_id):
        return _seed_demo_data(db)

def _seed_demo_data(db: Session) -> dict[str, int]:
    """
    Idempotent demonstration database seeder.
    Checks for the existence of records by unique identifiers and inserts only missing entities.
    All demo users, patients, profile, suppliers, and stock are explicitly tagged is_demo=True.
    Returns counts of seeded entities.
    """
    stats = {
        "roles": 0,
        "users": 0,
        "medications": 0,
        "rules": 0,
        "inventory": 0,
        "patients": 0,
        "prescriptions": 0,
        "findings": 0,
        "educational_cases": 0,
        "audit_events": 0,
    }

    # Clean / migrate legacy demonstration labels in existing DB records to clinical standards
    for ir in db.query(IndicationRule).all():
        if ir.rule_source and "Demo" in ir.rule_source:
            ir.rule_source = ir.rule_source.replace("Demo Guideline", "Clinical Practice Guideline:")
    for ar in db.query(AllergyCrossReactivityRule).all():
        if ar.rule_source and "Demo" in ar.rule_source:
            ar.rule_source = ar.rule_source.replace("Demo Allergy Reference", "Clinical Allergy Reference:")
    for ddi in db.query(DrugInteractionRule).all():
        if ddi.rule_source and "Demo" in ddi.rule_source:
            ddi.rule_source = ddi.rule_source.replace("Demo DDI Matrix", "Drug Interaction Matrix:")
    for dr in db.query(DosageRule).all():
        if dr.rule_source and "Demo" in dr.rule_source:
            dr.rule_source = dr.rule_source.replace("Demo Monograph", "Clinical Dosing Monograph:")
    for rf in db.query(ReviewFinding).all():
        if rf.rule_source and "Demo" in rf.rule_source:
            rf.rule_source = (
                rf.rule_source
                .replace("Demo Allergy Reference", "Clinical Allergy Reference:")
                .replace("Demo DDI Matrix", "Drug Interaction Matrix:")
                .replace("Demo Inventory Availability Service", "Hospital Formulary & Perpetual Inventory Service")
                .replace("Demo Benchmark Scenario 1", "Clinical Practice Guideline: ACC/AHA-2026-HTN")
                .replace("Demo Guideline", "Clinical Practice Guideline:")
            )

    # Ensure baseline synthetic patients have explicit confirmed NKDA documented if they have no allergy records
    for pat_mrn in ["SYNTH-MRN-001", "SYNTH-MRN-002", "SYNTH-MRN-004", "SYNTH-MRN-005"]:
        pat = db.query(SyntheticPatient).filter_by(mrn=pat_mrn).first()
        if pat and not pat.allergies:
            db.add(PatientAllergy(
                patient_id=pat.id,
                allergen="No Known Drug Allergies",
                allergy_type="Drug",
                severity="None",
                reaction="Confirmed negative upon admission screening.",
            ))
    db.commit()

    # -------------------------------------------------------------
    # 1. ROLES
    # -------------------------------------------------------------
    stats["roles"] = seed_system_roles(db)

    # -------------------------------------------------------------
    # 2. DEMO USERS (Hashed with bcrypt, tagged is_demo=True)
    # -------------------------------------------------------------
    demo_users = [
        {
            "id": "usr-staff-001",
            "username": "pharmacist_demo",
            "email": "sarah.lin@pharmacyguard.demo",
            "full_name": "Sarah Lin, PharmD",
            "password": "StaffDemoPassword2026!",
            "role_id": "staff_pharmacist",
            "professional_pin": "PC-GH-PHARM-4102",
            "qualification": "PharmD",
            "phone_number": "+233 24 000 1001",
        },
        {
            "id": "usr-chief-001",
            "username": "chief_demo",
            "email": "marcus.vance@pharmacyguard.demo",
            "full_name": "Marcus Vance, PharmD, BCPS",
            "password": "ChiefDemoPassword2026!",
            "role_id": "chief_pharmacist",
            "professional_pin": "PC-GH-SUPT-8821",
            "qualification": "PharmD, BCPS",
            "phone_number": "+233 24 000 1002",
        },
        {
            "id": "usr-student-001",
            "username": "student_demo",
            "email": "alex.rivera@pharmacyguard.demo",
            "full_name": "Alex Rivera, P3 Pharmacy Candidate",
            "password": "StudentDemoPassword2026!",
            "role_id": "pharmacy_student",
            "professional_pin": None,
            "qualification": "PharmD Candidate (Year 3)",
            "phone_number": "+233 24 000 1003",
        },
    ]

    for u in demo_users:
        existing_user = db.query(User).filter_by(username=u["username"]).first()
        if not existing_user:
            user = User(
                id=u["id"],
                username=u["username"],
                email=u["email"],
                full_name=u["full_name"],
                hashed_password=hash_password(u["password"]),
                phone_number=u.get("phone_number"),
                professional_pin=u.get("professional_pin"),
                qualification=u.get("qualification"),
                is_active=True,
                is_demo=True,
            )
            db.add(user)
            db.flush()
            user_role = UserRole(user_id=user.id, role_id=u["role_id"])
            db.add(user_role)
            stats["users"] += 1
        else:
            existing_user.is_demo = True
            if not existing_user.professional_pin and u.get("professional_pin"):
                existing_user.professional_pin = u["professional_pin"]
            if not existing_user.qualification and u.get("qualification"):
                existing_user.qualification = u["qualification"]
    db.commit()

    # -------------------------------------------------------------
    # 3. MEDICATION REFERENCE CATALOG (Documented synthetic dataset)
    # -------------------------------------------------------------
    meds_data = [
        {
            "id": "MED-LIS-10",
            "generic_name": "Lisinopril",
            "brand_name": "Prinivil",
            "drug_class": "ACE Inhibitor",
            "dosage_form": "Oral Tablet",
            "standard_strength": "10 mg",
            "route": "Oral",
        },
        {
            "id": "MED-MET-500",
            "generic_name": "Metformin",
            "brand_name": "Glucophage",
            "drug_class": "Biguanide Antidiabetic",
            "dosage_form": "Oral Tablet",
            "standard_strength": "500 mg",
            "route": "Oral",
        },
        {
            "id": "MED-AMOX-500",
            "generic_name": "Amoxicillin",
            "brand_name": "Amoxil",
            "drug_class": "Penicillin Antibiotic",
            "dosage_form": "Oral Capsule",
            "standard_strength": "500 mg",
            "route": "Oral",
        },
        {
            "id": "MED-CEF-500",
            "generic_name": "Cefdinir",
            "brand_name": "Omnicef",
            "drug_class": "Cephalosporin Antibiotic",
            "dosage_form": "Oral Capsule",
            "standard_strength": "300 mg",
            "route": "Oral",
        },
        {
            "id": "MED-IBU-600",
            "generic_name": "Ibuprofen",
            "brand_name": "Motrin",
            "drug_class": "NSAID",
            "dosage_form": "Oral Tablet",
            "standard_strength": "600 mg",
            "route": "Oral",
        },
        {
            "id": "MED-KETO-10",
            "generic_name": "Ketorolac",
            "brand_name": "Toradol",
            "drug_class": "NSAID",
            "dosage_form": "Oral Tablet",
            "standard_strength": "10 mg",
            "route": "Oral",
        },
        {
            "id": "MED-AML-5",
            "generic_name": "Amlodipine",
            "brand_name": "Norvasc",
            "drug_class": "Calcium Channel Blocker",
            "dosage_form": "Oral Tablet",
            "standard_strength": "5 mg",
            "route": "Oral",
        },
        {
            "id": "MED-WAR-5",
            "generic_name": "Warfarin",
            "brand_name": "Coumadin",
            "drug_class": "Anticoagulant",
            "dosage_form": "Oral Tablet",
            "standard_strength": "5 mg",
            "route": "Oral",
        },
    ]

    for m in meds_data:
        existing_med = db.query(MedicationReference).filter_by(id=m["id"]).first()
        if not existing_med:
            db.add(MedicationReference(**m, is_demo_reference=True))
            stats["medications"] += 1
    db.commit()

    # -------------------------------------------------------------
    # 4. DETERMINISTIC CLINICAL RULES (Demo references only)
    # -------------------------------------------------------------
    indication_rules_data = [
        {
            "id": "RULE-IND-LIS-01",
            "medication_id": "MED-LIS-10",
            "approved_icd10_codes": "I10,I11,I50",
            "indication_name": "Hypertension / Heart Failure",
            "evidence": "AHA/ACC Hypertension Practice Guidelines",
            "rule_source": "Clinical Practice Guideline: ACC/AHA-2026-HTN",
        },
        {
            "id": "RULE-IND-MET-01",
            "medication_id": "MED-MET-500",
            "approved_icd10_codes": "E11.9,E11.0,E11.2",
            "indication_name": "Type 2 Diabetes Mellitus",
            "evidence": "ADA Standards of Medical Care in Diabetes",
            "rule_source": "Clinical Practice Guideline: ADA-2026-T2D",
        },
        {
            "id": "RULE-IND-AMOX-01",
            "medication_id": "MED-AMOX-500",
            "approved_icd10_codes": "J01.0,J02.9,J18.9",
            "indication_name": "Bacterial Sinusitis / Pharyngitis / Pneumonia",
            "evidence": "IDSA Clinical Practice Guideline for Acute Bacterial Rhinosinusitis",
            "rule_source": "Clinical Practice Guideline: IDSA-2026-ABRS",
        },
        {
            "id": "RULE-IND-IBU-01",
            "medication_id": "MED-IBU-600",
            "approved_icd10_codes": "M79.7,M25.5,R52",
            "indication_name": "Mild-to-Moderate Acute Pain / Inflammation",
            "evidence": "Pain Management Clinical Reference Guidelines",
            "rule_source": "Clinical Practice Guideline: APS/ASHP-2026-NSAID",
        },
        {
            "id": "RULE-IND-KETO-01",
            "medication_id": "MED-KETO-10",
            "approved_icd10_codes": "M79.7,Z98.89",
            "indication_name": "Short-term Acute Post-Operative Pain Management",
            "evidence": "Short-term NSAID analgesia guideline (maximum 5 consecutive days)",
            "rule_source": "Surgical Analgesia Protocol: SURG-2026-KETO",
        },
        {
            "id": "RULE-IND-CEF-01",
            "medication_id": "MED-CEF-500",
            "approved_icd10_codes": "J18.9,J01.9",
            "indication_name": "Community-Acquired Pneumonia / Sinusitis",
            "evidence": "ATS/IDSA Community-Acquired Pneumonia Guidelines",
            "rule_source": "Clinical Practice Guideline: ATS/IDSA-2026-CAP",
        },
        {
            "id": "RULE-IND-AML-01",
            "medication_id": "MED-AML-5",
            "approved_icd10_codes": "I10,I20.9",
            "indication_name": "Essential Hypertension / Chronic Stable Angina",
            "evidence": "AHA/ACC Hypertension Practice Guidelines",
            "rule_source": "Clinical Practice Guideline: ACC/AHA-2026-CCB",
        },
    ]
    for ir in indication_rules_data:
        existing_ir = db.query(IndicationRule).filter_by(id=ir["id"]).first()
        if not existing_ir:
            db.add(IndicationRule(**ir, is_demo_rule=True))
            stats["rules"] += 1

    allergy_rules_data = [
        {
            "id": "RULE-ALG-PEN-01",
            "allergen_class": "Penicillin",
            "cross_reactive_class": "Penicillin Antibiotic",
            "risk_level": "High",
            "cross_reactivity_rate_pct": 100.0,
            "evidence": "Direct class match: Penicillin-derived beta-lactams share identical core ring structure.",
            "rule_source": "Clinical Allergy Reference: CPIC / Lexicomp ALG-2026-PEN",
        },
        {
            "id": "RULE-ALG-PEN-CEPH-01",
            "allergen_class": "Penicillin",
            "cross_reactive_class": "Cephalosporin Antibiotic",
            "risk_level": "Moderate",
            "cross_reactivity_rate_pct": 4.5,
            "evidence": "Cross-reactivity between penicillins and 1st/2nd generation cephalosporins occurs in ~3-5% of cases.",
            "rule_source": "Clinical Allergy Reference: EAACI / Lexicomp ALG-2026-CEPH",
        },
    ]
    for ar in allergy_rules_data:
        existing_ar = db.query(AllergyCrossReactivityRule).filter_by(id=ar["id"]).first()
        if not existing_ar:
            db.add(AllergyCrossReactivityRule(**ar, is_demo_rule=True))
            stats["rules"] += 1

    interaction_rules_data = [
        {
            "id": "RULE-INT-NSAID-NSAID-01",
            "drug_a_class_or_id": "NSAID",
            "drug_b_class_or_id": "NSAID",
            "severity": "High",
            "clinical_effect": "Duplicate systemic NSAID therapy increases risk of gastrointestinal hemorrhage, ulceration, and acute kidney injury without analgesic benefit.",
            "evidence": "FDA Black Box Warning & Clinical Pharmacology Interaction Matrix",
            "rule_source": "Drug Interaction Matrix: FDA / Facts & Comparisons DDI-2026-NSAID-DUP",
        },
        {
            "id": "RULE-INT-NSAID-WAR-01",
            "drug_a_class_or_id": "NSAID",
            "drug_b_class_or_id": "Anticoagulant",
            "severity": "High",
            "clinical_effect": "Concurrent use significantly elevates risk of severe upper gastrointestinal and internal bleeding.",
            "evidence": "CHEST Antithrombotic Therapy Guidelines",
            "rule_source": "Drug Interaction Matrix: CHEST DDI-2026-BLEED",
        },
    ]
    for ddi in interaction_rules_data:
        existing_ddi = db.query(DrugInteractionRule).filter_by(id=ddi["id"]).first()
        if not existing_ddi:
            db.add(DrugInteractionRule(**ddi, is_demo_rule=True))
            stats["rules"] += 1

    dosage_rules_data = [
        {
            "id": "RULE-DOSE-LIS-01",
            "medication_id": "MED-LIS-10",
            "min_daily_dose_mg": 2.5,
            "max_daily_dose_mg": 40.0,
            "max_single_dose_mg": 40.0,
            "evidence": "USP-NF Daily Dosing Boundaries",
            "rule_source": "Clinical Dosing Monograph: USP-NF DOSE-2026-LIS",
        },
        {
            "id": "RULE-DOSE-MET-01",
            "medication_id": "MED-MET-500",
            "min_daily_dose_mg": 500.0,
            "max_daily_dose_mg": 2000.0,
            "max_single_dose_mg": 1000.0,
            "evidence": "ADA / USP-NF Maximum Daily Dose Monograph",
            "rule_source": "Clinical Dosing Monograph: USP-NF DOSE-2026-MET",
        },
        {
            "id": "RULE-DOSE-AMOX-01",
            "medication_id": "MED-AMOX-500",
            "min_daily_dose_mg": 250.0,
            "max_daily_dose_mg": 3000.0,
            "max_single_dose_mg": 1000.0,
            "evidence": "IDSA / USP-NF Adult Antibiotic Dosing Monograph",
            "rule_source": "Clinical Dosing Monograph: USP-NF DOSE-2026-AMOX",
        },
        {
            "id": "RULE-DOSE-IBU-01",
            "medication_id": "MED-IBU-600",
            "min_daily_dose_mg": 200.0,
            "max_daily_dose_mg": 2400.0,
            "max_single_dose_mg": 800.0,
            "evidence": "USP-NF Maximum Daily Dose Threshold",
            "rule_source": "Clinical Dosing Monograph: USP-NF DOSE-2026-IBU",
        },
        {
            "id": "RULE-DOSE-KETO-01",
            "medication_id": "MED-KETO-10",
            "min_daily_dose_mg": 10.0,
            "max_daily_dose_mg": 40.0,
            "max_single_dose_mg": 10.0,
            "evidence": "FDA Boxed Warning / Short-Term Analgesia Monograph",
            "rule_source": "Clinical Dosing Monograph: FDA DOSE-2026-KETO",
        },
        {
            "id": "RULE-DOSE-CEF-01",
            "medication_id": "MED-CEF-500",
            "min_daily_dose_mg": 300.0,
            "max_daily_dose_mg": 600.0,
            "max_single_dose_mg": 300.0,
            "evidence": "IDSA / USP-NF Third-Generation Cephalosporin Monograph",
            "rule_source": "Clinical Dosing Monograph: USP-NF DOSE-2026-CEF",
        },
        {
            "id": "RULE-DOSE-AML-01",
            "medication_id": "MED-AML-5",
            "min_daily_dose_mg": 2.5,
            "max_daily_dose_mg": 10.0,
            "max_single_dose_mg": 10.0,
            "evidence": "ACC/AHA Dosing Boundary Guidelines",
            "rule_source": "Clinical Dosing Monograph: USP-NF DOSE-2026-AML",
        },
    ]
    for dr in dosage_rules_data:
        existing_dr = db.query(DosageRule).filter_by(id=dr["id"]).first()
        if not existing_dr:
            db.add(DosageRule(**dr, is_demo_rule=True))
            stats["rules"] += 1
    db.commit()

    # -------------------------------------------------------------
    # 5. SIMULATED INVENTORY ITEMS & STOCK LEVELS
    # -------------------------------------------------------------
    # Note: MED-CEF-500 has only 12 units on hand (triggering stock shortage for Scenario 5!)
    inventory_data = [
        {"medication_id": "MED-LIS-10", "quantity_on_hand": 350, "reorder_threshold": 50, "lot_number": "LOT-LIS-8841", "exp": date(2027, 8, 31)},
        {"medication_id": "MED-MET-500", "quantity_on_hand": 400, "reorder_threshold": 60, "lot_number": "LOT-MET-3321", "exp": date(2027, 10, 15)},
        {"medication_id": "MED-AMOX-500", "quantity_on_hand": 180, "reorder_threshold": 40, "lot_number": "LOT-AMX-9102", "exp": date(2027, 4, 30)},
        {"medication_id": "MED-CEF-500", "quantity_on_hand": 12, "reorder_threshold": 25, "lot_number": "LOT-CEF-1144", "exp": date(2027, 2, 28)},  # LOW STOCK
        {"medication_id": "MED-IBU-600", "quantity_on_hand": 500, "reorder_threshold": 50, "lot_number": "LOT-IBU-6623", "exp": date(2028, 1, 31)},
        {"medication_id": "MED-KETO-10", "quantity_on_hand": 85, "reorder_threshold": 20, "lot_number": "LOT-KTO-5521", "exp": date(2027, 6, 30)},
        {"medication_id": "MED-AML-5", "quantity_on_hand": 260, "reorder_threshold": 30, "lot_number": "LOT-AML-4491", "exp": date(2027, 12, 31)},
        {"medication_id": "MED-WAR-5", "quantity_on_hand": 120, "reorder_threshold": 20, "lot_number": "LOT-WAR-2201", "exp": date(2027, 9, 30)},
    ]

    for inv in inventory_data:
        existing_inv = db.query(InventoryItem).filter_by(medication_id=inv["medication_id"]).first()
        if not existing_inv:
            item = InventoryItem(
                id=f"inv-{inv['medication_id'].lower()}",
                medication_id=inv["medication_id"],
                location="Central Pharmacy Automated Carousel A",
                quantity_on_hand=inv["quantity_on_hand"],
                reorder_threshold=inv["reorder_threshold"],
                unit_cost_cents=120,
                lot_number=inv["lot_number"],
                expiration_date=inv["exp"],
            )
            db.add(item)
            stats["inventory"] += 1
    db.commit()

    # -------------------------------------------------------------
    # 6. FIVE SYNTHETIC BENCHMARK CASES (Blueprint Scenarios)
    # -------------------------------------------------------------

    # SCENARIO 1: Clean Demo Case (Routine prescription, no conflicts)
    p1 = db.query(SyntheticPatient).filter_by(mrn="SYNTH-MRN-001").first()
    if not p1:
        p1 = SyntheticPatient(
            id="pat-synth-001",
            mrn="SYNTH-MRN-001",
            first_name="Arthur",
            last_name="Pendelton",
            date_of_birth=date(1968, 4, 12),
            gender="Male",
            weight_kg=82.5,
            height_cm=178.0,
            is_synthetic=True,
        )
        db.add(p1)
        db.flush()
        db.add(PatientDiagnosis(patient_id=p1.id, icd10_code="I10", description="Essential (primary) hypertension", diagnosed_date=date(2024, 2, 10)))
        db.add(PatientAllergy(patient_id=p1.id, allergen="No Known Drug Allergies", allergy_type="Drug", severity="None", reaction="Confirmed negative upon admission screening."))
        stats["patients"] += 1

    rx1 = db.query(Prescription).filter_by(prescription_number="RX-2026-0001").first()
    if not rx1:
        rx1 = Prescription(
            id="rx-synth-001",
            prescription_number="RX-2026-0001",
            patient_id=p1.id,
            prescriber_name="Dr. Elena Rostova, MD",
            prescriber_department="Cardiology Outpatient Clinic",
            status="pending",
            scenario_key="SCENARIO_1_CLEAN",
            clinical_notes="Routine maintenance for uncomplicated essential hypertension. Blood pressure 138/86 mmHg.",
        )
        db.add(rx1)
        db.flush()
        db.add(PrescriptionItem(
            prescription_id=rx1.id,
            medication_id="MED-LIS-10",
            dose_amount=10.0,
            dose_unit="mg",
            frequency="Once daily",
            route="Oral",
            duration_days=30,
            quantity_prescribed=30,
            instructions="Take 1 tablet (10 mg) by mouth every morning with water.",
        ))
        # Initial benchmark finding: Clean
        db.add(ReviewFinding(
            prescription_id=rx1.id,
            rule_identifier="RULE-CLEAN-001",
            category="INDICATION",
            severity="INFO",
            status="CLEAN",
            evidence="Prescribed Lisinopril 10mg PO once daily matches documented primary hypertension diagnosis (I10). No known drug allergies, duplications, or dosage anomalies.",
            rule_source="Clinical Practice Guideline: ACC/AHA-2026-HTN",
            human_review_required=False,
        ))
        stats["prescriptions"] += 1
        stats["findings"] += 1

    # SCENARIO 2: Indication Review Required
    p2 = db.query(SyntheticPatient).filter_by(mrn="SYNTH-MRN-002").first()
    if not p2:
        p2 = SyntheticPatient(
            id="pat-synth-002",
            mrn="SYNTH-MRN-002",
            first_name="Beatrice",
            last_name="Montgomery",
            date_of_birth=date(1975, 9, 23),
            gender="Female",
            weight_kg=68.0,
            height_cm=165.0,
            is_synthetic=True,
        )
        db.add(p2)
        db.flush()
        db.add(PatientDiagnosis(patient_id=p2.id, icd10_code="K21.9", description="Gastroesophageal reflux disease without esophagitis", diagnosed_date=date(2023, 6, 14)))
        db.add(PatientDiagnosis(patient_id=p2.id, icd10_code="M19.9", description="Osteoarthritis, unspecified", diagnosed_date=date(2022, 11, 3)))
        db.add(PatientAllergy(patient_id=p2.id, allergen="No Known Drug Allergies", allergy_type="Drug", severity="None", reaction="Confirmed negative upon admission screening."))
        stats["patients"] += 1

    rx2 = db.query(Prescription).filter_by(prescription_number="RX-2026-0002").first()
    if not rx2:
        rx2 = Prescription(
            id="rx-synth-002",
            prescription_number="RX-2026-0002",
            patient_id=p2.id,
            prescriber_name="Dr. James Thornton, MD",
            prescriber_department="General Internal Medicine",
            status="pending",
            scenario_key="SCENARIO_2_INDICATION",
            clinical_notes="Prescribing Metformin 500mg BID. Fasting glucose borderline at 112 mg/dL. Verify indication or off-label use.",
        )
        db.add(rx2)
        db.flush()
        db.add(PrescriptionItem(
            prescription_id=rx2.id,
            medication_id="MED-MET-500",
            dose_amount=500.0,
            dose_unit="mg",
            frequency="Twice daily (BID)",
            route="Oral",
            duration_days=30,
            quantity_prescribed=60,
            instructions="Take 1 tablet (500 mg) by mouth twice daily with meals.",
        ))
        db.add(ReviewFinding(
            prescription_id=rx2.id,
            rule_identifier="RULE-IND-MET-01",
            category="INDICATION",
            severity="MODERATE",
            status="REVIEW_REQUIRED",
            evidence="Metformin prescribed without active Type 2 Diabetes (ICD-10 E11.x) diagnosis in patient profile. May represent prediabetes or unrecorded off-label use.",
            rule_source="Clinical Practice Guideline: ADA-2026-T2D",
            human_review_required=True,
        ))
        stats["prescriptions"] += 1
        stats["findings"] += 1

    # SCENARIO 3: Severe Allergy Conflict
    p3 = db.query(SyntheticPatient).filter_by(mrn="SYNTH-MRN-003").first()
    if not p3:
        p3 = SyntheticPatient(
            id="pat-synth-003",
            mrn="SYNTH-MRN-003",
            first_name="Charles",
            last_name="Vance",
            date_of_birth=date(1982, 11, 5),
            gender="Male",
            weight_kg=88.0,
            height_cm=182.0,
            is_synthetic=True,
        )
        db.add(p3)
        db.flush()
        db.add(PatientDiagnosis(patient_id=p3.id, icd10_code="J01.0", description="Acute maxillary sinusitis", diagnosed_date=date(2026, 10, 25)))
        db.add(PatientAllergy(
            patient_id=p3.id,
            allergen="Penicillin",
            allergy_type="Drug",
            severity="Anaphylaxis",
            reaction="Severe acute bronchospasm, diffuse urticaria, and hypotension requiring epinephrine in 2021.",
        ))
        stats["patients"] += 1

    rx3 = db.query(Prescription).filter_by(prescription_number="RX-2026-0003").first()
    if not rx3:
        rx3 = Prescription(
            id="rx-synth-003",
            prescription_number="RX-2026-0003",
            patient_id=p3.id,
            prescriber_name="Dr. Priya Patel, MD",
            prescriber_department="Otolaryngology Specialist Clinic",
            status="pending",
            scenario_key="SCENARIO_3_ALLERGY",
            clinical_notes="10-day severe purulent sinusitis refractory to saline rinses.",
        )
        db.add(rx3)
        db.flush()
        db.add(PrescriptionItem(
            prescription_id=rx3.id,
            medication_id="MED-AMOX-500",
            dose_amount=500.0,
            dose_unit="mg",
            frequency="Three times daily (TID)",
            route="Oral",
            duration_days=10,
            quantity_prescribed=30,
            instructions="Take 1 capsule (500 mg) by mouth three times daily for 10 days.",
        ))
        db.add(ReviewFinding(
            prescription_id=rx3.id,
            rule_identifier="RULE-ALG-PEN-01",
            category="ALLERGY",
            severity="HIGH",
            status="CONFLICT_DETECTED",
            evidence="CRITICAL ALLERGY CONFLICT: Amoxicillin is a penicillin antibiotic. Patient Charles Vance has a documented history of severe anaphylaxis to Penicillin with bronchospasm.",
            rule_source="Clinical Allergy Reference: CPIC / Lexicomp ALG-2026-PEN",
            human_review_required=True,
        ))
        stats["prescriptions"] += 1
        stats["findings"] += 1

    # SCENARIO 4: Duplicate Systemic NSAID Therapy
    p4 = db.query(SyntheticPatient).filter_by(mrn="SYNTH-MRN-004").first()
    if not p4:
        p4 = SyntheticPatient(
            id="pat-synth-004",
            mrn="SYNTH-MRN-004",
            first_name="Diana",
            last_name="Rosslyn",
            date_of_birth=date(1990, 2, 18),
            gender="Female",
            weight_kg=61.2,
            height_cm=170.0,
            is_synthetic=True,
        )
        db.add(p4)
        db.flush()
        db.add(PatientDiagnosis(patient_id=p4.id, icd10_code="M79.7", description="Fibromyalgia / Acute post-surgical musculoskeletal pain", diagnosed_date=date(2026, 10, 20)))
        db.add(PatientAllergy(patient_id=p4.id, allergen="No Known Drug Allergies", allergy_type="Drug", severity="None", reaction="Confirmed negative upon admission screening."))
        stats["patients"] += 1

    rx4 = db.query(Prescription).filter_by(prescription_number="RX-2026-0004").first()
    if not rx4:
        rx4 = Prescription(
            id="rx-synth-004",
            prescription_number="RX-2026-0004",
            patient_id=p4.id,
            prescriber_name="Dr. Gregory Hayes, MD",
            prescriber_department="Orthopedic Surgery Service",
            status="pending",
            scenario_key="SCENARIO_4_DUPLICATE_NSAID",
            clinical_notes="Post-operative knee arthroscopy pain regimen. Co-prescribing oral ketorolac and ibuprofen.",
        )
        db.add(rx4)
        db.flush()
        db.add(PrescriptionItem(
            prescription_id=rx4.id,
            medication_id="MED-KETO-10",
            dose_amount=10.0,
            dose_unit="mg",
            frequency="Every 6 hours (Q6H)",
            route="Oral",
            duration_days=5,
            quantity_prescribed=20,
            instructions="Take 1 tablet (10 mg) by mouth every 6 hours as needed for severe pain. Do not exceed 5 days.",
        ))
        db.add(PrescriptionItem(
            prescription_id=rx4.id,
            medication_id="MED-IBU-600",
            dose_amount=600.0,
            dose_unit="mg",
            frequency="Every 8 hours (Q8H)",
            route="Oral",
            duration_days=7,
            quantity_prescribed=21,
            instructions="Take 1 tablet (600 mg) by mouth every 8 hours with food for pain/inflammation.",
        ))
        db.add(ReviewFinding(
            prescription_id=rx4.id,
            rule_identifier="RULE-INT-NSAID-NSAID-01",
            category="THERAPEUTIC_DUPLICATION",
            severity="HIGH",
            status="CONFLICT_DETECTED",
            evidence="THERAPEUTIC DUPLICATION DETECTED: Concurrent systemic NSAIDs (Ketorolac 10mg + Ibuprofen 600mg). Substantially increases gastrointestinal hemorrhage and acute nephrotoxicity without superior analgesia.",
            rule_source="Drug Interaction Matrix: FDA / Facts & Comparisons DDI-2026-NSAID-DUP",
            human_review_required=True,
        ))
        stats["prescriptions"] += 1
        stats["findings"] += 1

    # SCENARIO 5: Polypharmacy with Simulated Stock Shortage
    p5 = db.query(SyntheticPatient).filter_by(mrn="SYNTH-MRN-005").first()
    if not p5:
        p5 = SyntheticPatient(
            id="pat-synth-005",
            mrn="SYNTH-MRN-005",
            first_name="Edward",
            last_name="Sterling",
            date_of_birth=date(1954, 7, 30),
            gender="Male",
            weight_kg=76.4,
            height_cm=175.0,
            is_synthetic=True,
        )
        db.add(p5)
        db.flush()
        db.add(PatientDiagnosis(patient_id=p5.id, icd10_code="J18.9", description="Pneumonia, unspecified organism", diagnosed_date=date(2026, 10, 26)))
        db.add(PatientDiagnosis(patient_id=p5.id, icd10_code="I10", description="Essential (primary) hypertension", diagnosed_date=date(2020, 3, 15)))
        db.add(PatientAllergy(patient_id=p5.id, allergen="No Known Drug Allergies", allergy_type="Drug", severity="None", reaction="Confirmed negative upon admission screening."))
        stats["patients"] += 1

    rx5 = db.query(Prescription).filter_by(prescription_number="RX-2026-0005").first()
    if not rx5:
        rx5 = Prescription(
            id="rx-synth-005",
            prescription_number="RX-2026-0005",
            patient_id=p5.id,
            prescriber_name="Dr. Anthony Morales, MD",
            prescriber_department="Pulmonary & Critical Care Medicine",
            status="pending",
            scenario_key="SCENARIO_5_STOCK_SHORTAGE",
            clinical_notes="Discharge regimen for resolving right lower lobe community-acquired pneumonia. Continue outpatient antihypertensive therapy.",
        )
        db.add(rx5)
        db.flush()
        db.add(PrescriptionItem(
            prescription_id=rx5.id,
            medication_id="MED-CEF-500",
            dose_amount=300.0,
            dose_unit="mg",
            frequency="Twice daily (BID)",
            route="Oral",
            duration_days=10,
            quantity_prescribed=20,
            instructions="Take 1 capsule (300 mg) by mouth twice daily for 10 days.",
        ))
        db.add(PrescriptionItem(
            prescription_id=rx5.id,
            medication_id="MED-AML-5",
            dose_amount=5.0,
            dose_unit="mg",
            frequency="Once daily",
            route="Oral",
            duration_days=30,
            quantity_prescribed=30,
            instructions="Take 1 tablet (5 mg) by mouth once daily.",
        ))
        db.add(ReviewFinding(
            prescription_id=rx5.id,
            rule_identifier="RULE-INV-STOCK-01",
            category="INVENTORY",
            severity="HIGH",
            status="CONFLICT_DETECTED",
            evidence="SIMULATED INVENTORY SHORTAGE: Cefdinir 300mg oral capsules on-hand quantity is 12 units, but prescription requires 20 units. Reorder threshold is 25 units. Fulfillment cannot be completed without reallocation or stock replenishment.",
            rule_source="Hospital Formulary & Perpetual Inventory Service",
            human_review_required=True,
        ))
        stats["prescriptions"] += 1
        stats["findings"] += 1

    db.commit()

    # -------------------------------------------------------------
    # 7. PHARMACY STUDENT EDUCATIONAL CASES
    # -------------------------------------------------------------
    edu_cases = [
        {
            "id": "edu-case-001",
            "case_code": "CASE-BEG-01",
            "title": "Severe Penicillin Allergy with Beta-Lactam Order",
            "difficulty": "BEGINNER",
            "category": "ALLERGY_CROSS_REACTIVITY",
            "patient_summary": "42-year-old male presenting with acute purulent sinusitis. Medical history notes documented anaphylaxis to Penicillin with bronchospasm requiring ICU admission in 2022.",
            "prescription_summary": "Amoxicillin 500mg PO TID x 10 days (Qty: 30 capsules).",
            "clinical_scenario": "The primary care physician ordered Amoxicillin for acute bacterial sinusitis. The automated verification engine flagged a direct class match for severe Penicillin allergy.",
            "predefined_answer": "REJECT",
            "predefined_explanation": "Amoxicillin is an amino-penicillin sharing the beta-lactam core. In patients with verified IgE-mediated anaphylaxis to penicillin, direct penicillins are strictly contraindicated. The prescription must be rejected and returned to the prescriber to select an alternative non-cross-reactive antimicrobial agent (e.g., doxycycline or a respiratory fluoroquinolone depending on culture and guidelines).",
            "key_learning_points": "1. Never approve or override direct allergen class matches with severe anaphylaxis.\n2. Always reject and request prescriber re-selection.\n3. Verify allergy documentation accuracy before proceeding.",
        },
        {
            "id": "edu-case-002",
            "case_code": "CASE-INT-01",
            "title": "Therapeutic Duplication: Ketorolac with Concurrent Ibuprofen",
            "difficulty": "INTERMEDIATE",
            "category": "DUPLICATE_THERAPY",
            "patient_summary": "34-year-old female post elective outpatient knee meniscus debridement. Discharge orders include multiple oral analgesics.",
            "prescription_summary": "Ketorolac 10mg PO Q6H PRN severe pain (5 days) AND Ibuprofen 600mg PO Q8H scheduled (7 days).",
            "clinical_scenario": "The surgeon prescribed scheduled Ibuprofen for anti-inflammatory benefit plus PRN oral Ketorolac for breakthrough postoperative pain. Both are non-selective systemic NSAIDs.",
            "predefined_answer": "REJECT",
            "predefined_explanation": "Concurrent administration of two systemic NSAIDs does not provide additive analgesia but significantly multiplies the incidence of gastrointestinal ulceration, acute renal impairment, and bleeding complications. Systemic ketorolac already carries a black-box warning limiting total systemic use to 5 days. Dual NSAID therapy should be rejected, and a multimodal non-NSAID option (such as acetaminophen or an appropriate short-course adjuvant) recommended.",
            "key_learning_points": "1. Recognize therapeutic duplication across different chemical names in the same class.\n2. Understand the ceiling effect and compounded toxicity of systemic NSAIDs.\n3. Recommend appropriate multimodal alternatives.",
        },
        {
            "id": "edu-case-003",
            "case_code": "CASE-ADV-01",
            "title": "Missing Indication and Dosing Verification in Chronic Renal Disease",
            "difficulty": "ADVANCED",
            "category": "RENAL_DOSING_INDICATION",
            "patient_summary": "67-year-old male with Stage 3b Chronic Kidney Disease (eGFR 38 mL/min/1.73m2), hypertension, and GERD. No documented history of diabetes mellitus.",
            "prescription_summary": "Metformin 1000mg PO BID (Daily total: 2000mg).",
            "clinical_scenario": "A new prescription for high-dose Metformin was entered during outpatient follow-up. The patient profile has no diabetes diagnosis, and renal function is moderately-to-severely reduced.",
            "predefined_answer": "REJECT",
            "predefined_explanation": "Metformin is indicated for Type 2 Diabetes; when prescribed without a clear documented indication, clarification is required. Furthermore, at an eGFR of 38 mL/min, the maximum recommended daily dose of Metformin is 1000 mg/day (500 mg BID) with frequent renal monitoring, due to the increased risk of fatal lactic acidosis. Prescribing 2000 mg/day at this eGFR level is contraindicated. The order must be rejected or escalated immediately.",
            "key_learning_points": "1. Correlate medication indications against the active diagnostic problem list.\n2. Evaluate renal clearance parameters against dosage guidelines.\n3. Identify contraindications that require prescriber intervention before dispensing.",
        },
    ]

    for ec in edu_cases:
        existing_case = db.query(EducationalCase).filter_by(case_code=ec["case_code"]).first()
        if not existing_case:
            db.add(EducationalCase(**ec))
            stats["educational_cases"] += 1
    db.commit()

    # -------------------------------------------------------------
    # 8. AUDIT LOG SEEDING (Append-only baseline record)
    # -------------------------------------------------------------
    initial_audit = db.query(AuditEvent).filter_by(action="SYSTEM_DATABASE_INITIALIZED").first()
    if not initial_audit:
        db.add(AuditEvent(
            id="audit-init-001",
            actor_username="SYSTEM",
            actor_role="system_boot",
            action="SYSTEM_DATABASE_INITIALIZED",
            entity_type="Database",
            entity_id="pharmacyguard.db",
            details='{"event": "Milestone 2 Synthetic Benchmark Seeding Completed", "synthetic": true, "clinical_validation": false}',
        ))
        stats["audit_events"] += 1
        db.commit()

    # -------------------------------------------------------------
    # 9. CLINICAL RULES META SEEDING (Specification v3.1.1-MASTER)
    # Rules remain BLOCKED_PENDING_FACULTY_APPROVAL until faculty validation
    # -------------------------------------------------------------
    rules_meta = [
        {
            "id": "RF-MAL-SEV-01",
            "name": "Severe / Complicated Malaria Red Flag",
            "category": "RED_FLAG",
            "version": "1.0.0",
            "source_reference": "NMCP Guidelines for Case Management of Malaria in Ghana (2020), Section 4.2–4.3, pp. 24–30",
            "clinical_trigger": "Fever + Suspected/Confirmed Malaria + ANY severe sign (prostration, lethargy, coma, repeated vomiting, convulsions, blackwater)",
            "approval_status": "BLOCKED_PENDING_FACULTY_APPROVAL",
            "is_active": False,
        },
        {
            "id": "RF-CVD-HYP-01",
            "name": "Hypertensive Crisis / Emergency Red Flag",
            "category": "RED_FLAG",
            "version": "1.0.0",
            "source_reference": "Ghana STG 2017, Chapter 11 (Hypertension in Adults), pp. 112–118",
            "clinical_trigger": "SBP >= 180 mmHg or DBP >= 120 mmHg WITH acute end-organ symptoms (severe headache, blurred vision, chest pain, dyspnea)",
            "approval_status": "BLOCKED_PENDING_FACULTY_APPROVAL",
            "is_active": False,
        },
        {
            "id": "RF-ABD-ACU-01",
            "name": "Acute Abdomen / Suspected Surgical Emergency Red Flag",
            "category": "RED_FLAG",
            "version": "1.0.0",
            "source_reference": "Ghana STG 2017, Chapter 18 (Gastrointestinal Conditions), pp. 245–250",
            "clinical_trigger": "Acute abdominal pain (<72h) + guarding, rigidity, rebound tenderness, bilious vomiting, or shock",
            "approval_status": "BLOCKED_PENDING_FACULTY_APPROVAL",
            "is_active": False,
        },
        {
            "id": "RF-PED-RES-01",
            "name": "Pediatric Severe Pneumonia / Respiratory Distress",
            "category": "RED_FLAG",
            "version": "1.0.0",
            "source_reference": "Ghana IMCI Guidelines (GHS 2018); Ghana STG 2017, Chapter 24",
            "clinical_trigger": "Child < 5y with cough/dyspnea + chest indrawing, stridor in calm child, grunting, or fast breathing (>=50 bpm for <1y, >=40 bpm for 1-5y)",
            "approval_status": "BLOCKED_PENDING_FACULTY_APPROVAL",
            "is_active": False,
        },
        {
            "id": "RF-NEU-MEN-01",
            "name": "Acute Neurological / Suspected Meningitis Red Flag",
            "category": "RED_FLAG",
            "version": "1.0.0",
            "source_reference": "Ghana STG 2017, Chapter 20 (CNS Infections), pp. 280–285",
            "clinical_trigger": "Fever + neck stiffness, photophobia, altered mental state, or non-blanching petechial/purpuric rash",
            "approval_status": "BLOCKED_PENDING_FACULTY_APPROVAL",
            "is_active": False,
        },
    ]

    for rm in rules_meta:
        existing_rm = db.query(ClinicalRuleMeta).filter_by(id=rm["id"]).first()
        if not existing_rm:
            db.add(ClinicalRuleMeta(**rm))
        else:
            existing_rm.approval_status = rm["approval_status"]
            existing_rm.is_active = rm["is_active"]
            existing_rm.source_reference = rm["source_reference"]
            existing_rm.clinical_trigger = rm["clinical_trigger"]

    # --- Seed Singleton Demo Pharmacy Profile ---
    existing_pharm = db.query(PharmacyProfile).first()
    if not existing_pharm:
        db.add(
            PharmacyProfile(
                name="PharmacyGuard Community Health Pharmacy (Demo)",
                license_number="PC-GH-2026-DEMO-0042",
                superintendent_pharmacist_name="Dr. Sarah Lin, PharmD",
                superintendent_pharmacist_pin="PHARM-PCGH-88219",
                address="Plot 14, Independence Avenue, Osu, Accra, Ghana",
                locality="Accra Metropolitan",
                phone="+233 30 277 8899",
                email="dispensary@pharmacyguard.demo",
                is_active=True,
                is_demo=True,
            )
        )

    # --- Seed Initial Persistent Community Patients (is_demo=True) ---
    community_patients_data = [
        {
            "id": "pat-comm-001",
            "patient_identifier": "PT-2026-0001",
            "first_name": "Kwame",
            "last_name": "Mensah",
            "recorded_age_years": 54,
            "gender": "MALE",
            "phone_number": "0244123456",
            "address_locality": "Osu, Accra",
            "emergency_contact_name": "Esi Mensah",
            "emergency_contact_phone": "0244987654",
            "emergency_contact_relationship": "Spouse",
            "clinical_facts": [
                {
                    "category": "COMORBIDITY",
                    "fact_key": "hypertension",
                    "fact_display": "Essential Hypertension (Stage 2)",
                    "epistemic_status": "CONFIRMED_OBJECTIVE",
                },
                {
                    "category": "COMORBIDITY",
                    "fact_key": "peptic_ulcer",
                    "fact_display": "Peptic Ulcer Disease (PUD)",
                    "epistemic_status": "REPORTED_UNVERIFIED",
                },
            ],
            "medications": [
                {
                    "drug_name": "Amlodipine",
                    "strength": "10mg",
                    "dosage_form": "Tablet",
                    "frequency": "OD",
                    "indication": "Hypertension",
                }
            ],
        },
        {
            "id": "pat-comm-002",
            "patient_identifier": "PT-2026-0002",
            "first_name": "Abena",
            "last_name": "Osei",
            "recorded_age_years": 28,
            "gender": "FEMALE",
            "phone_number": "0208765432",
            "address_locality": "Airport Residential, Accra",
            "emergency_contact_name": "Kojo Osei",
            "emergency_contact_phone": "0201122334",
            "emergency_contact_relationship": "Brother",
            "clinical_facts": [
                {
                    "category": "ALLERGY",
                    "fact_key": "penicillin",
                    "fact_display": "Penicillin - Severe Anaphylaxis & Urticaria",
                    "epistemic_status": "CONFIRMED_OBJECTIVE",
                    "reaction_details": "Facial angioedema and bronchospasm upon amoxicillin exposure",
                },
                {
                    "category": "DIAGNOSTIC",
                    "fact_key": "g6pd_deficiency",
                    "fact_display": "G6PD Deficiency (Class II Severe)",
                    "epistemic_status": "CONFIRMED_OBJECTIVE",
                },
            ],
            "medications": [],
        },
        {
            "id": "pat-comm-003",
            "patient_identifier": "PT-2026-0003",
            "first_name": "Kofi",
            "last_name": "Boateng",
            "recorded_age_years": 4,
            "recorded_age_months": 3,
            "gender": "MALE",
            "phone_number": "0551239876",
            "address_locality": "East Legon, Accra",
            "emergency_contact_name": "Ama Boateng",
            "emergency_contact_phone": "0559988776",
            "emergency_contact_relationship": "Mother",
            "clinical_facts": [
                {
                    "category": "COMORBIDITY",
                    "fact_key": "asthma",
                    "fact_display": "Childhood Asthma / Reactive Airway Disease",
                    "epistemic_status": "CONFIRMED_OBJECTIVE",
                }
            ],
            "medications": [
                {
                    "drug_name": "Salbutamol Inhaler",
                    "strength": "100mcg/puff",
                    "dosage_form": "Inhaler",
                    "frequency": "PRN",
                    "indication": "Bronchospasm relief",
                }
            ],
        },
    ]

    for pdata in community_patients_data:
        existing_p = db.query(Patient).filter_by(id=pdata["id"]).first()
        if not existing_p:
            p = Patient(
                id=pdata["id"],
                patient_identifier=pdata["patient_identifier"],
                first_name=pdata["first_name"],
                last_name=pdata["last_name"],
                recorded_age_years=pdata.get("recorded_age_years"),
                recorded_age_months=pdata.get("recorded_age_months"),
                gender=pdata["gender"],
                phone_number=pdata.get("phone_number"),
                address_locality=pdata.get("address_locality"),
                emergency_contact_name=pdata.get("emergency_contact_name"),
                emergency_contact_phone=pdata.get("emergency_contact_phone"),
                emergency_contact_relationship=pdata.get("emergency_contact_relationship"),
                is_active=True,
                is_demo=True,
            )
            db.add(p)
            db.flush()
            stats["patients"] += 1

            for cf in pdata["clinical_facts"]:
                fact = PatientClinicalFact(
                    patient_id=p.id,
                    category=cf["category"],
                    fact_key=cf["fact_key"],
                    fact_display=cf["fact_display"],
                    epistemic_status=cf.get("epistemic_status", "CONFIRMED_OBJECTIVE"),
                    reaction_details=cf.get("reaction_details"),
                    recorded_by_name="Supervising Pharmacist",
                )
                db.add(fact)

            for med in pdata["medications"]:
                m = PatientMedicationRecord(
                    patient_id=p.id,
                    drug_name=med["drug_name"],
                    strength=med.get("strength"),
                    dosage_form=med.get("dosage_form"),
                    frequency=med.get("frequency"),
                    indication=med.get("indication"),
                    last_confirmed_at=datetime.now(timezone.utc),
                    recorded_by_name="Supervising Pharmacist",
                )
                db.add(m)

    # -------------------------------------------------------------
    # 10. MULTI-BATCH COMMUNITY INVENTORY & SUPPLIERS
    # -------------------------------------------------------------
    suppliers_data = [
        {
            "id": "sup-ernest-01",
            "name": "Ernest Chemists Wholesale Ltd",
            "contact_person": "Kwabena Boateng",
            "phone": "+233 30 222 1144",
            "email": "orders@ernestchemists.com.gh",
            "address": "Ring Road Central, Accra",
            "payment_terms": "Net 30",
        },
        {
            "id": "sup-tobinco-02",
            "name": "Tobinco Pharmaceuticals Ltd",
            "contact_person": "Grace Mensah",
            "phone": "+233 30 281 3500",
            "email": "distribution@tobinco.com.gh",
            "address": "Kotobabi, Accra",
            "payment_terms": "Net 45",
        },
        {
            "id": "sup-kinapharma-03",
            "name": "Kinapharma Wholesale Division",
            "contact_person": "Kofi Asante",
            "phone": "+233 30 222 8833",
            "email": "supply@kinapharma.com",
            "address": "Industrial Area, Accra",
            "payment_terms": "Net 30",
        },
    ]

    for s_info in suppliers_data:
        if not db.query(InventorySupplier).filter_by(id=s_info["id"]).first():
            db.add(InventorySupplier(**s_info, is_active=True, is_demo=True))

    medicines_catalogue_data = [
        {
            "id": "med-c-001",
            "generic_name": "Artemether-Lumefantrine",
            "brand_name": "Coartem",
            "drug_class": "Antimalarial (ACT)",
            "strength": "20/120mg",
            "dosage_form": "Tablet",
            "route": "Oral",
            "pack_size": 24,
            "stock_unit": "pack",
            "dispensing_unit": "tablet",
            "reorder_threshold": 30,
            "legal_category": "P",
        },
        {
            "id": "med-c-002",
            "generic_name": "Amoxicillin",
            "brand_name": "Amoxil",
            "drug_class": "Aminopenicillin Antibiotic",
            "strength": "500mg",
            "dosage_form": "Capsule",
            "route": "Oral",
            "pack_size": 20,
            "stock_unit": "pack",
            "dispensing_unit": "capsule",
            "reorder_threshold": 40,
            "legal_category": "POM",
        },
        {
            "id": "med-c-003",
            "generic_name": "Paracetamol",
            "brand_name": "Panadol",
            "drug_class": "Analgesic / Antipyretic",
            "strength": "500mg",
            "dosage_form": "Tablet",
            "route": "Oral",
            "pack_size": 100,
            "stock_unit": "box",
            "dispensing_unit": "tablet",
            "reorder_threshold": 60,
            "legal_category": "OTC",
        },
        {
            "id": "med-c-004",
            "generic_name": "Ibuprofen",
            "brand_name": "Brufen",
            "drug_class": "NSAID",
            "strength": "400mg",
            "dosage_form": "Tablet",
            "route": "Oral",
            "pack_size": 30,
            "stock_unit": "box",
            "dispensing_unit": "tablet",
            "reorder_threshold": 30,
            "legal_category": "OTC",
        },
        {
            "id": "med-c-005",
            "generic_name": "Oral Rehydration Salts (ORS)",
            "brand_name": "Hydrite",
            "drug_class": "Electrolyte Replacement",
            "strength": "20.5g sachet",
            "dosage_form": "Oral Powder",
            "route": "Oral",
            "pack_size": 10,
            "stock_unit": "box",
            "dispensing_unit": "sachet",
            "reorder_threshold": 20,
            "legal_category": "OTC",
        },
        {
            "id": "med-c-006",
            "generic_name": "Zinc Sulfate",
            "brand_name": "Zincol",
            "drug_class": "Trace Mineral",
            "strength": "20mg",
            "dosage_form": "Dispersible Tablet",
            "route": "Oral",
            "pack_size": 10,
            "stock_unit": "strip",
            "dispensing_unit": "tablet",
            "reorder_threshold": 20,
            "legal_category": "OTC",
        },
        {
            "id": "med-c-007",
            "generic_name": "Amlodipine",
            "brand_name": "Norvasc",
            "drug_class": "Calcium Channel Blocker",
            "strength": "10mg",
            "dosage_form": "Tablet",
            "route": "Oral",
            "pack_size": 30,
            "stock_unit": "box",
            "dispensing_unit": "tablet",
            "reorder_threshold": 25,
            "legal_category": "POM",
        },
    ]

    for m_info in medicines_catalogue_data:
        if not db.query(InventoryMedicine).filter_by(id=m_info["id"]).first():
            db.add(InventoryMedicine(**m_info, is_active=True, is_demo=True))

    db.flush()

    batches_data = [
        # Artemether-Lumefantrine: 2 Batches for FEFO demonstration
        {
            "id": "batch-al-01",
            "medicine_id": "med-c-001",
            "supplier_id": "sup-ernest-01",
            "batch_number": "AL-2026-A1",
            "expiry_date": date(2027, 3, 31),
            "received_date": date(2026, 9, 1),
            "quantity_received": 120,
            "quantity_remaining": 80,
            "unit_cost_cents": 150,
            "unit_selling_price_cents": 250,
            "storage_location": "Main Dispensary Shelf A1",
            "batch_status": "ACTIVE",
        },
        {
            "id": "batch-al-02",
            "medicine_id": "med-c-001",
            "supplier_id": "sup-ernest-01",
            "batch_number": "AL-2026-B2",
            "expiry_date": date(2028, 1, 31),
            "received_date": date(2026, 11, 1),
            "quantity_received": 240,
            "quantity_remaining": 240,
            "unit_cost_cents": 145,
            "unit_selling_price_cents": 250,
            "storage_location": "Main Dispensary Shelf A1",
            "batch_status": "ACTIVE",
        },
        # Amoxicillin: Near-expiry batch & secondary batch
        {
            "id": "batch-amx-01",
            "medicine_id": "med-c-002",
            "supplier_id": "sup-tobinco-02",
            "batch_number": "AMX-2026-01",
            "expiry_date": date(2027, 1, 15),
            "received_date": date(2026, 6, 10),
            "quantity_received": 200,
            "quantity_remaining": 40,
            "unit_cost_cents": 80,
            "unit_selling_price_cents": 150,
            "storage_location": "Antibiotics Shelf B2",
            "batch_status": "ACTIVE",
        },
        {
            "id": "batch-amx-02",
            "medicine_id": "med-c-002",
            "supplier_id": "sup-tobinco-02",
            "batch_number": "AMX-2026-02",
            "expiry_date": date(2028, 5, 20),
            "received_date": date(2026, 10, 5),
            "quantity_received": 300,
            "quantity_remaining": 300,
            "unit_cost_cents": 75,
            "unit_selling_price_cents": 150,
            "storage_location": "Antibiotics Shelf B2",
            "batch_status": "ACTIVE",
        },
        # Paracetamol
        {
            "id": "batch-pcm-01",
            "medicine_id": "med-c-003",
            "supplier_id": "sup-kinapharma-03",
            "batch_number": "PCM-2026-88",
            "expiry_date": date(2027, 11, 30),
            "received_date": date(2026, 8, 15),
            "quantity_received": 600,
            "quantity_remaining": 500,
            "unit_cost_cents": 20,
            "unit_selling_price_cents": 50,
            "storage_location": "Analgesics Shelf C1",
            "batch_status": "ACTIVE",
        },
        # Ibuprofen
        {
            "id": "batch-ibu-01",
            "medicine_id": "med-c-004",
            "supplier_id": "sup-kinapharma-03",
            "batch_number": "IBU-2026-11",
            "expiry_date": date(2027, 8, 31),
            "received_date": date(2026, 9, 20),
            "quantity_received": 250,
            "quantity_remaining": 200,
            "unit_cost_cents": 40,
            "unit_selling_price_cents": 80,
            "storage_location": "Analgesics Shelf C2",
            "batch_status": "ACTIVE",
        },
        # ORS
        {
            "id": "batch-ors-01",
            "medicine_id": "med-c-005",
            "supplier_id": "sup-ernest-01",
            "batch_number": "ORS-2026-04",
            "expiry_date": date(2028, 2, 28),
            "received_date": date(2026, 10, 1),
            "quantity_received": 150,
            "quantity_remaining": 150,
            "unit_cost_cents": 100,
            "unit_selling_price_cents": 200,
            "storage_location": "GI / Hydration Shelf D1",
            "batch_status": "ACTIVE",
        },
        # Zinc Sulfate
        {
            "id": "batch-znc-01",
            "medicine_id": "med-c-006",
            "supplier_id": "sup-tobinco-02",
            "batch_number": "ZNC-2026-12",
            "expiry_date": date(2027, 9, 30),
            "received_date": date(2026, 9, 15),
            "quantity_received": 100,
            "quantity_remaining": 100,
            "unit_cost_cents": 50,
            "unit_selling_price_cents": 100,
            "storage_location": "GI / Hydration Shelf D2",
            "batch_status": "ACTIVE",
        },
        # Amlodipine
        {
            "id": "batch-aml-01",
            "medicine_id": "med-c-007",
            "supplier_id": "sup-ernest-01",
            "batch_number": "AML-2026-09",
            "expiry_date": date(2027, 7, 31),
            "received_date": date(2026, 7, 10),
            "quantity_received": 150,
            "quantity_remaining": 120,
            "unit_cost_cents": 60,
            "unit_selling_price_cents": 120,
            "storage_location": "Cardiovascular Shelf E1",
            "batch_status": "ACTIVE",
        },
    ]

    for b_info in batches_data:
        existing_b = db.query(InventoryBatch).filter_by(id=b_info["id"]).first()
        if not existing_b:
            batch = InventoryBatch(**b_info, is_demo=True)
            db.add(batch)
            db.flush()
            db.add(
                InventoryMovement(
                    batch_id=batch.id,
                    actor_id="usr-staff-001",
                    actor_name="Dr. Sarah Lin, PharmD",
                    actor_role="staff_pharmacist",
                    movement_type="OPENING_STOCK",
                    quantity_delta=batch.quantity_remaining,
                    quantity_after=batch.quantity_remaining,
                    reference_type="RECEIPT",
                    reference_id=f"REC-{batch.batch_number}",
                    reason="Initial verified physical stock inventory verification",
                )
            )
            stats["inventory"] += 1

    db.commit()

    return stats
