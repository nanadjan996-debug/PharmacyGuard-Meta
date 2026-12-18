"""
Two-pharmacy isolation tests. Nothing one pharmacy does may be visible to, or change, another.

Pharmacy A is the seeded demonstration pharmacy. Pharmacy B is created here.
"""
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text, update

from app.core.security import hash_password
from app.core.seed_data import DEMO_PHARMACY_ID
from app.core.tenancy import (
    TenantContextError,
    TenantViolation,
    _tenant_classes,
    pharmacy_scope,
    unscoped,
)
from app.models.audit import AuditEvent
from app.models.patient_registry import Patient
from app.models.pharmacy_profile import PharmacyProfile
from app.models.user import Role, User, UserRole
from tests.conftest import TestingSessionLocal

PHARMACY_A = DEMO_PHARMACY_ID
PHARMACY_B = "pharm-b-isolation-test"
B_PASSWORD = "PharmacyBPassword123!"
A_CHIEF = ("chief_demo", "ChiefDemoPassword2026!")
A_STAFF = ("pharmacist_demo", "StaffDemoPassword2026!")


@pytest.fixture
def pharmacy_b(db_session):
    """Create pharmacy B with its own chief and staff pharmacist (idempotent)."""
    with unscoped(db_session):
        if not db_session.get(PharmacyProfile, PHARMACY_B):
            db_session.add(
                PharmacyProfile(
                    id=PHARMACY_B,
                    name="Pharmacy B",
                    license_number="PC-B-0001",
                    superintendent_pharmacist_name="Chief B",
                    superintendent_pharmacist_pin="PIN-B",
                    address="B Street",
                    locality="Kumasi",
                    phone="0200000000",
                    email="b@example.test",
                    is_active=True,
                    is_demo=False,
                )
            )
            db_session.flush()
            for username, role_id in (("chief_b", "chief_pharmacist"), ("staff_b", "staff_pharmacist")):
                db_session.add(
                    User(
                        username=username,
                        email=f"{username}@example.test",
                        full_name=username,
                        hashed_password=hash_password(B_PASSWORD),
                        pharmacy_id=PHARMACY_B,
                        roles=[UserRole(role=db_session.get(Role, role_id), pharmacy_id=PHARMACY_B)],
                    )
                )
            db_session.commit()
    return PHARMACY_B


def _headers(client: TestClient, username: str, password: str) -> dict[str, str]:
    res = client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def _a_ids(db_session, model) -> list[str]:
    with pharmacy_scope(db_session, PHARMACY_A):
        return [row.id for row in db_session.query(model).all()]


# ----------------------------------------------------------------- ORM-level guarantees


def test_every_tenant_table_is_confined_to_its_own_pharmacy(db_session, pharmacy_b):
    classes = _tenant_classes()
    assert len(classes) >= 32  # 31 tenant tables + the pharmacy record itself
    rows_seen = 0
    for cls, (column, optional) in classes.items():
        table = cls.__tablename__
        for pid in (PHARMACY_A, PHARMACY_B):
            with pharmacy_scope(db_session, pid):
                orm_count = db_session.query(cls).count()
                raw_count = db_session.execute(
                    text(f"SELECT COUNT(*) FROM {table} WHERE {column} = :pid"), {"pid": pid}
                ).scalar_one()
                assert orm_count == raw_count, f"{table}: scoped ORM count differs from rows owned by {pid}"
                if column == "pharmacy_id":
                    foreign = db_session.query(cls).filter(getattr(cls, column) != pid).count()
                    assert foreign == 0, f"{table}: {foreign} rows from another pharmacy visible to {pid}"
                rows_seen += orm_count
        if column == "pharmacy_id" and not optional:
            with unscoped(db_session):
                orphans = db_session.execute(
                    text(f"SELECT COUNT(*) FROM {table} WHERE pharmacy_id IS NULL")
                ).scalar_one()
            assert orphans == 0, f"{table} has rows owned by no pharmacy"
    assert rows_seen > 0


def test_query_without_pharmacy_context_is_refused():
    session = TestingSessionLocal()
    try:
        with pytest.raises(TenantContextError):
            session.query(Patient).all()
        with pytest.raises(TenantContextError):
            session.query(User).first()
        with pytest.raises(TenantContextError):
            session.add(Patient(first_name="X", last_name="Y", patient_identifier="PT-X"))
            session.flush()
    finally:
        session.rollback()
        session.close()


def test_cannot_write_into_or_move_data_between_pharmacies(db_session, pharmacy_b):
    with pharmacy_scope(db_session, PHARMACY_A):
        db_session.add(
            Patient(first_name="Leak", last_name="Test", patient_identifier="PT-LEAK-1", pharmacy_id=PHARMACY_B)
        )
        with pytest.raises(TenantViolation):
            db_session.flush()
        db_session.rollback()

        patient = db_session.query(Patient).first()
        patient.pharmacy_id = PHARMACY_B
        with pytest.raises(TenantViolation):
            db_session.flush()
        db_session.rollback()


def test_bulk_update_and_delete_cannot_touch_another_pharmacy(db_session, pharmacy_b):
    with unscoped(db_session):
        before = db_session.execute(
            text("SELECT COUNT(*), MIN(first_name) FROM patients WHERE pharmacy_id = :p"), {"p": PHARMACY_A}
        ).one()
    assert before[0] > 0

    with pharmacy_scope(db_session, PHARMACY_B):
        db_session.execute(update(Patient).values(first_name="HACKED"))
        db_session.query(Patient).delete(synchronize_session=False)
        db_session.commit()

    with unscoped(db_session):
        after = db_session.execute(
            text("SELECT COUNT(*), MIN(first_name) FROM patients WHERE pharmacy_id = :p"), {"p": PHARMACY_A}
        ).one()
        hacked = db_session.execute(text("SELECT COUNT(*) FROM patients WHERE first_name = 'HACKED'")).scalar_one()
    assert tuple(after) == tuple(before)
    assert hacked == 0


def test_same_business_number_is_allowed_in_different_pharmacies(db_session, pharmacy_b):
    shared = f"PT-SHARED-{uuid.uuid4().hex[:8]}"
    for pid in (PHARMACY_A, PHARMACY_B):
        with pharmacy_scope(db_session, pid):
            db_session.add(Patient(first_name="Same", last_name="Number", patient_identifier=shared))
            db_session.commit()
    with unscoped(db_session):
        owners = db_session.execute(
            text("SELECT pharmacy_id FROM patients WHERE patient_identifier = :n"), {"n": shared}
        ).scalars().all()
    assert sorted(owners) == sorted([PHARMACY_A, PHARMACY_B])


def test_audit_events_are_confined_and_platform_events_are_hidden(db_session, pharmacy_b):
    with unscoped(db_session):
        db_session.add(AuditEvent(actor_username="platform", actor_role="platform", action="X", entity_type="T", entity_id="1", details="{}"))
        db_session.commit()
    for pid in (PHARMACY_A, PHARMACY_B):
        with pharmacy_scope(db_session, pid):
            events = db_session.query(AuditEvent).all()
            assert all(e.pharmacy_id == pid for e in events)


# -------------------------------------------------------------------- API-level guarantees


def test_chief_sees_and_manages_only_their_own_staff(client, db_session, pharmacy_b):
    b_chief = _headers(client, "chief_b", B_PASSWORD)
    usernames = {u["username"] for u in client.get("/api/v1/staff", headers=b_chief).json()}
    assert usernames == {"chief_b", "staff_b"}

    a_chief = _headers(client, *A_CHIEF)
    a_usernames = {u["username"] for u in client.get("/api/v1/staff", headers=a_chief).json()}
    assert "chief_b" not in a_usernames and "staff_b" not in a_usernames

    with unscoped(db_session):
        a_user_id = db_session.query(User).filter_by(username="pharmacist_demo").one().id
        b_user_id = db_session.query(User).filter_by(username="staff_b").one().id

    # B's chief cannot find, edit or reset A's users, and vice versa.
    assert client.patch(f"/api/v1/staff/{a_user_id}", headers=b_chief, json={"is_active": False}).status_code == 404
    assert client.post(
        f"/api/v1/staff/{a_user_id}/reset-password", headers=b_chief, json={"temporary_password": "ResetByOtherPharmacy1!"}
    ).status_code == 404
    assert client.post(
        f"/api/v1/staff/{b_user_id}/reset-password", headers=a_chief, json={"temporary_password": "ResetByOtherPharmacy1!"}
    ).status_code == 404
    assert client.patch(f"/api/v1/staff/{b_user_id}", headers=a_chief, json={"is_active": False}).status_code == 404

    # Neither account was changed.
    assert client.post("/api/v1/auth/login", json={"username": "pharmacist_demo", "password": A_STAFF[1]}).status_code == 200
    assert client.post("/api/v1/auth/login", json={"username": "staff_b", "password": B_PASSWORD}).status_code == 200


def test_patients_are_private_to_each_pharmacy(client, db_session, pharmacy_b):
    a = _headers(client, *A_STAFF)
    b = _headers(client, "staff_b", B_PASSWORD)

    a_patients = client.get("/api/v1/patients", headers=a).json()
    assert len(a_patients) >= 3
    assert client.get("/api/v1/patients", headers=b).json() == [] or all(
        p["id"] not in {x["id"] for x in a_patients} for p in client.get("/api/v1/patients", headers=b).json()
    )

    created = client.post(
        "/api/v1/patients",
        headers=b,
        json={"first_name": "Bea", "last_name": "Only", "recorded_age_years": 30, "gender": "FEMALE", "phone_number": "0200000001"},
    )
    assert created.status_code == 201, created.text
    b_patient_id = created.json()["id"]

    assert b_patient_id not in {p["id"] for p in client.get("/api/v1/patients", headers=a).json()}
    assert client.get(f"/api/v1/patients/{b_patient_id}", headers=a).status_code == 404
    assert client.get(f"/api/v1/patients/{b_patient_id}/timeline", headers=a).status_code == 404
    assert client.put(f"/api/v1/patients/{b_patient_id}", headers=a, json={"first_name": "Hijack"}).status_code == 404

    a_patient_id = a_patients[0]["id"]
    assert client.get(f"/api/v1/patients/{a_patient_id}", headers=b).status_code == 404
    assert client.get(f"/api/v1/patients/{a_patient_id}/timeline", headers=b).status_code == 404
    assert client.put(f"/api/v1/patients/{a_patient_id}", headers=b, json={"first_name": "Hijack"}).status_code == 404
    assert client.post(
        f"/api/v1/patients/{a_patient_id}/clinical-facts",
        headers=b,
        json={"category": "ALLERGY", "fact_key": "x", "fact_display": "X", "epistemic_status": "REPORTED_UNVERIFIED"},
    ).status_code in (404, 422)


def test_inventory_is_private_to_each_pharmacy(client, db_session, pharmacy_b):
    a = _headers(client, *A_STAFF)
    b = _headers(client, "chief_b", B_PASSWORD)

    a_meds = client.get("/api/v1/inventory-v2/medicines", headers=a).json()
    assert len(a_meds) >= 7
    assert client.get("/api/v1/inventory-v2/medicines", headers=b).json() == []
    assert client.get("/api/v1/inventory-v2/suppliers", headers=b).json() == []
    assert client.get("/api/v1/inventory-v2/batches", headers=b).json() == []
    assert client.get(f"/api/v1/inventory-v2/medicines/{a_meds[0]['id']}", headers=b).status_code == 404


def test_clinical_and_oversight_views_do_not_leak(client, db_session, pharmacy_b):
    a_chief = _headers(client, *A_CHIEF)
    b_chief = _headers(client, "chief_b", B_PASSWORD)

    queue_a = client.get("/api/v1/prescriptions/queue", headers=a_chief)
    assert queue_a.status_code == 200
    b_queue = client.get("/api/v1/prescriptions/queue", headers=b_chief).json()
    a_rx = queue_a.json()
    a_rx_list = a_rx if isinstance(a_rx, list) else a_rx.get("items", [])
    if a_rx_list:
        rx_id = a_rx_list[0]["id"]
        assert client.get(f"/api/v1/prescriptions/{rx_id}", headers=b_chief).status_code == 404
        assert client.get(f"/api/v1/prescriptions/{rx_id}/reviews", headers=b_chief).status_code == 404
    b_text = str(b_queue)
    assert "RX-2026-0001" not in b_text

    for path in (
        "/api/v1/community/consultations",
        "/api/v1/community/prescriptions",
        "/api/v1/dispensing",
        "/api/v1/oversight/audit-log",
        "/api/v1/oversight/override-ledger",
        "/api/v1/oversight/escalations",
        "/api/v1/oversight/inventory-exceptions",
        "/api/v1/inventory",
    ):
        res = client.get(path, headers=b_chief)
        assert res.status_code == 200, f"{path}: {res.status_code} {res.text[:200]}"
        body = res.text
        for marker in ("chief_demo", "pharmacist_demo", "student_demo", "RX-2026-000", "Kwame Mensah", "Abena Osei"):
            assert marker not in body, f"{path} leaked '{marker}' to another pharmacy"


def test_operations_report_is_scoped(client, db_session, pharmacy_b):
    res = client.get("/api/v1/reports/operations", headers=_headers(client, "chief_b", B_PASSWORD))
    assert res.status_code == 200, res.text
    assert "Kwame Mensah" not in res.text and "pharmacist_demo" not in res.text


def test_suspended_pharmacy_is_locked_out_and_others_are_unaffected(client, db_session, pharmacy_b):
    b = _headers(client, "chief_b", B_PASSWORD)
    with unscoped(db_session):
        db_session.get(PharmacyProfile, PHARMACY_B).is_active = False
        db_session.commit()
    try:
        res = client.get("/api/v1/staff", headers=b)
        assert res.status_code == 403
        assert "suspended" in res.json()["detail"]
        assert client.get("/api/v1/staff", headers=_headers(client, *A_CHIEF)).status_code == 200
    finally:
        with unscoped(db_session):
            db_session.get(PharmacyProfile, PHARMACY_B).is_active = True
            db_session.commit()


def test_token_cannot_be_used_to_reach_another_pharmacy_via_client_input(client, db_session, pharmacy_b):
    """Pharmacy comes from the server-side user record; client-supplied ids or params are ignored."""
    b = _headers(client, "staff_b", B_PASSWORD)
    for params in ({"pharmacy_id": PHARMACY_A}, {"tenant": PHARMACY_A}):
        res = client.get("/api/v1/patients", headers={**b, "X-Pharmacy-Id": PHARMACY_A}, params=params)
        assert res.status_code == 200
        assert all(p.get("first_name") not in ("Kwame", "Abena", "Kofi") for p in res.json())
