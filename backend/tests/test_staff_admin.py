"""Tests for pharmacy staff administration and privilege boundaries."""
import uuid

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models.user import Role, User, UserRole


def _login(client: TestClient, username: str, password: str) -> dict[str, str]:
    response = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": password},
    )
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def _create_admin(db_session: Session) -> tuple[str, str]:
    suffix = uuid.uuid4().hex[:8]
    username = f"admin_{suffix}"
    admin = User(
        username=username,
        email=f"{username}@example.test",
        full_name="Pharmacy Administrator",
        hashed_password=hash_password("AdminTestPassword123!"),
        roles=[UserRole(role=db_session.query(Role).filter_by(id="pharmacy_admin").one())],
    )
    db_session.add(admin)
    db_session.commit()
    return username, "AdminTestPassword123!"


def test_chief_can_create_staff_with_hashed_password_and_audit_event(
    client: TestClient, db_session: Session
):
    from app.models.audit import AuditEvent

    headers = _login(client, "chief_demo", "ChiefDemoPassword2026!")
    payload = {
        "username": "new_pharmacist",
        "email": "new.pharmacist@example.test",
        "full_name": "New Pharmacist",
        "password": "InitialStaffPassword123!",
        "phone_number": "+233240001234",
        "professional_pin": "PC-GH-TEST-100",
        "qualification": "BPharm",
        "role_ids": ["staff_pharmacist"],
    }

    response = client.post("/api/v1/staff", json=payload, headers=headers)
    assert response.status_code == 201
    data = response.json()
    assert data["username"] == "new_pharmacist"
    assert data["roles"] == ["staff_pharmacist"]
    assert "password" not in data
    assert "hashed_password" not in data

    created = db_session.query(User).filter_by(username="new_pharmacist").one()
    assert created.hashed_password != payload["password"]
    assert created.is_demo is False
    assert (
        db_session.query(AuditEvent)
        .filter_by(action="STAFF_ACCOUNT_CREATED", entity_id=created.id)
        .count()
        == 1
    )


def test_admin_can_manage_nonprivileged_staff_but_cannot_assign_admin_roles(
    client: TestClient, db_session: Session
):
    from app.models.audit import AuditEvent

    admin_username, password = _create_admin(db_session)
    headers = _login(client, admin_username, password)

    rejected = client.post(
        "/api/v1/staff",
        json={
            "username": "attempted_chief",
            "email": "attempted.chief@example.test",
            "full_name": "Attempted Chief",
            "password": "InitialStaffPassword123!",
            "role_ids": ["chief_pharmacist"],
        },
        headers=headers,
    )
    assert rejected.status_code == 403

    created = client.post(
        "/api/v1/staff",
        json={
            "username": "new_technician",
            "email": "new.technician@example.test",
            "full_name": "New Technician",
            "password": "InitialStaffPassword123!",
            "role_ids": ["pharmacy_technician"],
        },
        headers=headers,
    )
    assert created.status_code == 201
    updated = client.patch(
        f"/api/v1/staff/{created.json()['id']}",
        json={"role_ids": ["cashier"]},
        headers=headers,
    )
    assert updated.status_code == 200
    assert updated.json()["roles"] == ["cashier"]

    deactivated = client.patch(
        f"/api/v1/staff/{created.json()['id']}",
        json={"is_active": False},
        headers=headers,
    )
    assert deactivated.status_code == 200
    assert deactivated.json()["is_active"] is False
    assert (
        db_session.query(AuditEvent)
        .filter_by(action="STAFF_ACCOUNT_UPDATED", entity_id=created.json()["id"])
        .count()
        == 2
    )
    inactive_login = client.post(
        "/api/v1/auth/login",
        json={"username": "new_technician", "password": "InitialStaffPassword123!"},
    )
    assert inactive_login.status_code == 403

    chief = db_session.query(User).filter_by(username="chief_demo").one()
    denied = client.patch(
        f"/api/v1/staff/{chief.id}",
        json={"is_active": False},
        headers=headers,
    )
    assert denied.status_code == 403


def test_staff_update_prevents_self_change_and_locking_out_last_chief(
    client: TestClient, db_session: Session
):
    headers = _login(client, "chief_demo", "ChiefDemoPassword2026!")
    chief = db_session.query(User).filter_by(username="chief_demo").one()

    self_update = client.patch(
        f"/api/v1/staff/{chief.id}",
        json={"is_active": False},
        headers=headers,
    )
    assert self_update.status_code == 409

    another_staff = User(
        username="last_chief_test_staff",
        email="last.chief.test.staff@example.test",
        full_name="Last Chief Test Staff",
        hashed_password=hash_password("StaffTestPassword123!"),
        roles=[UserRole(role=db_session.query(Role).filter_by(id="staff_pharmacist").one())],
    )
    db_session.add(another_staff)
    db_session.commit()
    last_chief = client.patch(
        f"/api/v1/staff/{chief.id}",
        json={"role_ids": ["staff_pharmacist"]},
        headers=headers,
    )
    assert last_chief.status_code == 409


def test_staff_endpoints_require_pharmacy_admin(client: TestClient):
    headers = _login(client, "pharmacist_demo", "StaffDemoPassword2026!")
    assert client.get("/api/v1/staff", headers=headers).status_code == 403
    assert client.post("/api/v1/staff", json={}, headers=headers).status_code == 403
