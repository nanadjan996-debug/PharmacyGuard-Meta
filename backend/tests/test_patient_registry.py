"""Automated test suite for Patient Registry, Clinical Fact Epistemic States, and Pharmacy Profile."""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.patient_registry import Patient, PatientClinicalFact, PatientMedicationRecord
from app.models.pharmacy_profile import PharmacyProfile


@pytest.fixture
def pharmacist_token(client: TestClient) -> str:
    response = client.post(
        "/api/v1/auth/login",
        json={"username": "pharmacist_demo", "password": "StaffDemoPassword2026!"},
    )
    assert response.status_code == 200
    return response.json()["access_token"]


@pytest.fixture
def auth_headers(pharmacist_token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {pharmacist_token}"}


class TestPatientRegistry:
    def test_list_seeded_patients(self, client: TestClient, auth_headers: dict[str, str]):
        """Verify seeded community patients are listed with summary counts."""
        response = client.get("/api/v1/patients", headers=auth_headers)
        assert response.status_code == 200
        data = response.json()
        assert len(data) >= 3

        names = [p["full_name"] for p in data]
        assert any("Kwame Mensah" in name for name in names)
        assert any("Abena Osei" in name for name in names)
        assert any("Kofi Boateng" in name for name in names)

    def test_search_patients(self, client: TestClient, auth_headers: dict[str, str]):
        """Verify searching by name and telephone returns matching patient."""
        # Search by name
        res_name = client.get("/api/v1/patients?search=Abena", headers=auth_headers)
        assert res_name.status_code == 200
        data_name = res_name.json()
        assert len(data_name) >= 1
        assert "Abena" in data_name[0]["first_name"]

        # Search by phone substring
        res_phone = client.get("/api/v1/patients?search=0244123456", headers=auth_headers)
        assert res_phone.status_code == 200
        data_phone = res_phone.json()
        assert len(data_phone) >= 1
        assert "Kwame" in data_phone[0]["first_name"]

    def test_create_patient_with_epistemic_facts(self, client: TestClient, auth_headers: dict[str, str]):
        """Register a new patient with epistemic allergy and comorbidity facts."""
        payload = {
            "first_name": "Yaw",
            "last_name": "Appiah",
            "recorded_age_years": 45,
            "gender": "MALE",
            "phone_number": "0501239876",
            "address_locality": "Osu, Accra",
            "emergency_contact_name": "Akua Appiah",
            "emergency_contact_phone": "0509876543",
            "emergency_contact_relationship": "Spouse",
            "initial_allergies": [
                {
                    "category": "ALLERGY",
                    "fact_key": "ciprofloxacin",
                    "fact_display": "Ciprofloxacin (Fluoroquinolones)",
                    "epistemic_status": "SUSPECTED_PATIENT_REPORTED",
                    "reaction_details": "Tendon discomfort reported after prior dose",
                }
            ],
            "initial_comorbidities": [
                {
                    "category": "COMORBIDITY",
                    "fact_key": "hypertension",
                    "fact_display": "Essential Hypertension",
                    "epistemic_status": "CONFIRMED_OBJECTIVE",
                }
            ],
            "initial_medications": [
                {
                    "drug_name": "Losartan",
                    "strength": "50mg",
                    "dosage_form": "Tablet",
                    "frequency": "OD",
                    "indication": "Hypertension",
                }
            ],
        }
        response = client.post("/api/v1/patients", json=payload, headers=auth_headers)
        assert response.status_code == 201
        data = response.json()
        assert data["first_name"] == "Yaw"
        assert data["last_name"] == "Appiah"
        assert data["patient_identifier"].startswith("PT-")
        assert len(data["clinical_facts"]) == 2
        assert len(data["medications"]) == 1

        allergy = next(f for f in data["clinical_facts"] if f["category"] == "ALLERGY")
        assert allergy["fact_key"] == "ciprofloxacin"
        # Legacy SUSPECTED_PATIENT_REPORTED normalizes cleanly to canonical REPORTED_UNVERIFIED
        assert allergy["epistemic_status"] == "REPORTED_UNVERIFIED"

    def test_get_patient_detail(self, client: TestClient, auth_headers: dict[str, str]):
        """Retrieve full patient profile with active clinical facts."""
        list_res = client.get("/api/v1/patients?search=Kwame", headers=auth_headers)
        patient_id = list_res.json()[0]["id"]

        response = client.get(f"/api/v1/patients/{patient_id}", headers=auth_headers)
        assert response.status_code == 200
        data = response.json()
        assert data["id"] == patient_id
        assert data["first_name"] == "Kwame"
        assert any(f["fact_key"] == "hypertension" for f in data["clinical_facts"])
        assert any(m["drug_name"] == "Amlodipine" for m in data["medications"])

    def test_refute_clinical_fact(self, client: TestClient, auth_headers: dict[str, str]):
        """Refuting a fact updates epistemic status to REFUTED_INACTIVE and deactivates it."""
        list_res = client.get("/api/v1/patients?search=Abena", headers=auth_headers)
        patient_id = list_res.json()[0]["id"]

        detail_res = client.get(f"/api/v1/patients/{patient_id}", headers=auth_headers)
        facts = detail_res.json()["clinical_facts"]
        penicillin_fact = next(f for f in facts if f["fact_key"] == "penicillin")
        fact_id = penicillin_fact["id"]

        # Refute the fact
        refute_res = client.put(
            f"/api/v1/patients/{patient_id}/clinical-facts/{fact_id}/refute?rationale=Formal+skin+prick+allergy+testing+completed+negative",
            headers=auth_headers,
        )
        assert refute_res.status_code == 200
        assert refute_res.json()["status"] == "success"

        # Re-fetch patient: the active clinical facts should no longer include the refuted fact
        updated_res = client.get(f"/api/v1/patients/{patient_id}", headers=auth_headers)
        updated_facts = updated_res.json()["clinical_facts"]
        assert not any(f["id"] == fact_id for f in updated_facts)

    def test_get_patient_timeline(self, client: TestClient, auth_headers: dict[str, str]):
        """Retrieve longitudinal consultation timeline for a patient."""
        list_res = client.get("/api/v1/patients?search=Kwame", headers=auth_headers)
        patient_id = list_res.json()[0]["id"]

        response = client.get(f"/api/v1/patients/{patient_id}/timeline", headers=auth_headers)
        assert response.status_code == 200
        timeline = response.json()
        assert isinstance(timeline, list)

    def test_patient_timeline_includes_matched_prescription_scan(
        self, client: TestClient, auth_headers: dict[str, str]
    ):
        patient = client.post(
            "/api/v1/patients",
            json={"first_name": "Ama", "last_name": "Adu", "gender": "FEMALE"},
            headers=auth_headers,
        )
        assert patient.status_code == 201
        patient_id = patient.json()["id"]
        patient_identifier = patient.json()["patient_identifier"]

        scan = client.post(
            "/api/v1/community/prescriptions/upload",
            json={
                "filename": "timeline_scan.jpg",
                "content_type": "image/jpeg",
                "image_base64": "data:image/jpeg;base64,/9j/4AAQSkZJRg==",
                "patient_identifier": patient_identifier,
                "raw_text_override": "Rx: Paracetamol 500mg tablets 1 tablet BID for 2 days",
            },
            headers=auth_headers,
        )
        assert scan.status_code == 201

        timeline = client.get(f"/api/v1/patients/{patient_id}/timeline", headers=auth_headers)
        assert timeline.status_code == 200
        matched = [item for item in timeline.json() if item["encounter_type"] == "PRESCRIPTION_SCAN"]
        assert len(matched) == 1
        assert matched[0]["encounter_number"] == scan.json()["scan_number"]

    def test_operating_pharmacy_profile_requires_administrator(self, client: TestClient, auth_headers: dict[str, str]):
        """Only pharmacy administrators may read profile statutory credentials."""
        assert client.get("/api/v1/pharmacy/profile", headers=auth_headers).status_code == 403
        chief_login = client.post(
            "/api/v1/auth/login",
            json={"username": "chief_demo", "password": "ChiefDemoPassword2026!"},
        )
        chief_headers = {"Authorization": f"Bearer {chief_login.json()['access_token']}"}
        response = client.get("/api/v1/pharmacy/profile", headers=chief_headers)
        assert response.status_code == 200
        profile = response.json()
        assert "name" in profile
        assert profile["license_number"] is not None
        assert profile["is_active"] is True
        denied_update = client.put(
            "/api/v1/pharmacy/profile",
            json={"name": "Unauthorized Pharmacy Change"},
            headers=auth_headers,
        )
        assert denied_update.status_code == 403
        updated = client.put(
            "/api/v1/pharmacy/profile",
            json={"name": "Authorized Pharmacy Change"},
            headers=chief_headers,
        )
        assert updated.status_code == 200
        assert updated.json()["name"] == "Authorized Pharmacy Change"

    def test_ghana_card_masked_and_reads_audited(
        self, client: TestClient, auth_headers: dict[str, str], db_session: Session
    ):
        """Ghana Card PINs are masked in detail responses and reads record AuditEvent entries."""
        from app.models.audit import AuditEvent

        create_res = client.post(
            "/api/v1/patients",
            json={
                "first_name": "Efua",
                "last_name": "Sarpong",
                "gender": "FEMALE",
                "national_id_number": "GHA-123456789-0",
            },
            headers=auth_headers,
        )
        assert create_res.status_code == 201
        created = create_res.json()
        assert created["national_id_number"] == "GHA-*******89-0"

        patient_id = created["id"]
        detail_res = client.get(f"/api/v1/patients/{patient_id}", headers=auth_headers)
        assert detail_res.status_code == 200
        assert detail_res.json()["national_id_number"] == "GHA-*******89-0"

        timeline_res = client.get(f"/api/v1/patients/{patient_id}/timeline", headers=auth_headers)
        assert timeline_res.status_code == 200

        view_events = (
            db_session.query(AuditEvent)
            .filter(
                AuditEvent.entity_id == patient_id,
                AuditEvent.action.in_(["PATIENT_RECORD_VIEWED", "PATIENT_TIMELINE_VIEWED"]),
            )
            .all()
        )
        actions = {e.action for e in view_events}
        assert "PATIENT_RECORD_VIEWED" in actions
        assert "PATIENT_TIMELINE_VIEWED" in actions

    def test_student_denied_patient_registry_and_pharmacy_profile(self, client: TestClient):
        """Pharmacy students cannot access patient registry PII, timelines, or pharmacy profile."""
        login_res = client.post(
            "/api/v1/auth/login",
            json={"username": "student_demo", "password": "StudentDemoPassword2026!"},
        )
        assert login_res.status_code == 200
        student_headers = {"Authorization": f"Bearer {login_res.json()['access_token']}"}

        assert client.get("/api/v1/patients", headers=student_headers).status_code == 403
        assert client.get("/api/v1/pharmacy/profile", headers=student_headers).status_code == 403
        assert client.get("/api/v1/inventory-v2/batches", headers=student_headers).status_code == 403
        assert client.get("/api/v1/dispensing", headers=student_headers).status_code == 403
