"""Platform owner administration: access boundaries, pharmacy lifecycle, usage metering."""
import uuid
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.config import settings
from app.core.bootstrap import bootstrap_platform_owner
from app.core.database import Base
from app.core.security import hash_password
from app.core.seed_data import DEMO_PHARMACY_ID, seed_system_roles
from app.core.tenancy import pharmacy_scope, unscoped
from app.models.ai_usage import AiUsageEvent
from app.models.audit import AuditEvent
from app.models.prescription import Prescription
from app.models.user import User
from app.schemas.ai import AIExplanationResponse

OWNER_USERNAME = "nana"
OWNER_PASSWORD = "PlatformOwnerPass123!"
A_CHIEF = ("chief_demo", "ChiefDemoPassword2026!")
A_STAFF = ("pharmacist_demo", "StaffDemoPassword2026!")
PATIENT_MARKERS = ("Kwame", "Abena", "Kofi", "Mensah", "SYNTH-MRN", "RX-2026-")


@pytest.fixture
def owner(db_session):
    with unscoped(db_session):
        if not db_session.query(User).filter_by(username=OWNER_USERNAME).first():
            db_session.add(User(
                username=OWNER_USERNAME, email="nana@example.test", full_name="Nana",
                hashed_password=hash_password(OWNER_PASSWORD), pharmacy_id=None,
                is_platform_owner=True, must_change_password=False,
            ))
            db_session.commit()
    return OWNER_USERNAME


def _login(client: TestClient, username: str, password: str):
    return client.post("/api/v1/auth/login", json={"username": username, "password": password})


def _headers(client: TestClient, username: str, password: str) -> dict[str, str]:
    res = _login(client, username, password)
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def _register(client: TestClient, owner_headers, suffix: str | None = None):
    suffix = suffix or uuid.uuid4().hex[:6]
    return client.post("/api/v1/platform/pharmacies", headers=owner_headers, json={
        "name": f"Test Pharmacy {suffix}", "license_number": f"LIC-{suffix}", "address": "1 Road",
        "locality": "Accra", "phone": "0200000000", "email": f"pharm{suffix}@example.test",
        "superintendent_pharmacist_name": "Ama Chief", "superintendent_pharmacist_pin": "PIN-1",
        "chief_username": f"chief_{suffix}", "chief_full_name": "Ama Chief",
        "chief_email": f"chief{suffix}@example.test",
    })


def _assert_no_patient_data(text: str) -> None:
    for marker in PATIENT_MARKERS:
        assert marker not in text, f"platform response leaked '{marker}'"


# ------------------------------------------------------------------------ bootstrap


def test_bootstrap_creates_platform_owner_without_a_pharmacy(monkeypatch):
    engine = create_engine("sqlite://")
    Base.metadata.create_all(bind=engine)
    db = sessionmaker(bind=engine)()
    seed_system_roles(db)
    monkeypatch.setattr(settings, "BOOTSTRAP_PLATFORM_OWNER_USERNAME", "Nana")
    monkeypatch.setattr(settings, "BOOTSTRAP_PLATFORM_OWNER_PASSWORD", "FirstRunOwnerPass1!")
    assert bootstrap_platform_owner(db) is True
    with unscoped(db):
        user = db.query(User).filter_by(username="nana").one()
        assert user.is_platform_owner and user.pharmacy_id is None and user.must_change_password
        assert user.roles == []
    assert bootstrap_platform_owner(db) is False  # never recreated or overwritten


# --------------------------------------------------------------------- access rules


def test_owner_signs_in_with_any_capitalisation_and_has_only_the_platform_role(client, owner):
    res = _login(client, "Nana", OWNER_PASSWORD)
    assert res.status_code == 200, res.text
    assert res.json()["user"]["roles"] == ["platform_owner"]


def test_owner_cannot_open_any_pharmacy_workspace(client, owner):
    h = _headers(client, OWNER_USERNAME, OWNER_PASSWORD)
    for path in ("/api/v1/patients", "/api/v1/staff", "/api/v1/pharmacy/profile",
                 "/api/v1/prescriptions/queue", "/api/v1/inventory-v2/medicines",
                 "/api/v1/oversight/audit-log", "/api/v1/community/consultations"):
        res = client.get(path, headers=h)
        assert res.status_code == 403, f"{path} returned {res.status_code}"
        _assert_no_patient_data(res.text)


def test_pharmacy_staff_cannot_reach_platform_endpoints(client):
    for creds in (A_CHIEF, A_STAFF):
        h = _headers(client, *creds)
        for path in ("/api/v1/platform/pharmacies", "/api/v1/platform/usage", "/api/v1/platform/audit-log"):
            assert client.get(path, headers=h).status_code == 403
        assert _register(client, h).status_code == 403
    assert client.get("/api/v1/platform/pharmacies").status_code == 401


# ------------------------------------------------------------------ pharmacy lifecycle


def test_register_pharmacy_creates_chief_with_one_time_password(client, db_session, owner):
    h = _headers(client, OWNER_USERNAME, OWNER_PASSWORD)
    res = _register(client, h)
    assert res.status_code == 201, res.text
    body = res.json()
    temp, chief = body["temporary_password"], body["chief_username"]
    assert len(temp) == 19 and body["pharmacy"]["staff_count"] == 1
    assert body["pharmacy"]["chief_accounts"][0]["must_change_password"] is True

    login = _login(client, chief, temp)
    assert login.status_code == 200 and login.json()["user"]["must_change_password"] is True
    ch = {"Authorization": f"Bearer {login.json()['access_token']}"}
    assert client.post("/api/v1/auth/change-password", headers=ch,
                       json={"current_password": temp, "new_password": "ChiefChosenPass123!"}).status_code == 200
    staff = client.get("/api/v1/staff", headers=ch).json()
    assert [s["username"] for s in staff] == [chief]  # a brand-new, empty pharmacy
    assert client.get("/api/v1/patients", headers=ch).json() == []

    listed = {p["id"]: p for p in client.get("/api/v1/platform/pharmacies", headers=h).json()}
    assert body["pharmacy"]["id"] in listed and DEMO_PHARMACY_ID in listed

    # Registering the same chief username / licence again is refused.
    again = _register(client, h, suffix=chief.removeprefix("chief_"))
    assert again.status_code == 409

    # Both the platform log and the new pharmacy's own log record the registration.
    with unscoped(db_session):
        events = db_session.query(AuditEvent).filter_by(
            action="PLATFORM_PHARMACY_REGISTERED", entity_id=body["pharmacy"]["id"]).all()
    assert sorted(str(e.pharmacy_id) for e in events) == sorted(["None", body["pharmacy"]["id"]])


def test_suspend_blocks_only_that_pharmacy_and_reactivate_restores_it(client, owner):
    h = _headers(client, OWNER_USERNAME, OWNER_PASSWORD)
    reg = _register(client, h).json()
    pid, chief, temp = reg["pharmacy"]["id"], reg["chief_username"], reg["temporary_password"]
    chief_session = _headers(client, chief, temp)

    res = client.patch(f"/api/v1/platform/pharmacies/{pid}", headers=h, json={"is_active": False})
    assert res.status_code == 200 and res.json()["is_active"] is False
    blocked = _login(client, chief, temp)
    assert blocked.status_code == 403 and "suspended" in blocked.json()["detail"]
    assert client.get("/api/v1/auth/me", headers=chief_session).status_code == 403  # existing session too
    assert _login(client, *A_CHIEF).status_code == 200  # other pharmacies unaffected

    client.patch(f"/api/v1/platform/pharmacies/{pid}", headers=h, json={"is_active": True})
    assert _login(client, chief, temp).status_code == 200


def test_reset_chief_password_issues_new_temporary_password(client, owner):
    h = _headers(client, OWNER_USERNAME, OWNER_PASSWORD)
    reg = _register(client, h).json()
    pid, chief, first = reg["pharmacy"]["id"], reg["chief_username"], reg["temporary_password"]
    chief_id = reg["pharmacy"]["chief_accounts"][0]["id"]

    res = client.post(f"/api/v1/platform/pharmacies/{pid}/reset-chief-password", headers=h, json={"user_id": chief_id})
    assert res.status_code == 200
    second = res.json()["temporary_password"]
    assert second != first
    assert _login(client, chief, first).status_code == 401
    assert _login(client, chief, second).json()["user"]["must_change_password"] is True

    # Cannot be used to reset someone in a different pharmacy.
    other = client.post(f"/api/v1/platform/pharmacies/{DEMO_PHARMACY_ID}/reset-chief-password",
                        headers=h, json={"user_id": chief_id})
    assert other.status_code == 404


# ---------------------------------------------------------------------- usage & AI


class _FakeAI:
    async def generate_explanation(self, prescription, findings):
        result = AIExplanationResponse(
            summary="ok", clinical_context="ok", ai_status="available",
            model_name="us.anthropic.claude-sonnet-4-6",
        )
        result._input_tokens = 1200
        result._output_tokens = 300
        return result


def test_ai_calls_are_metered_per_pharmacy_and_priced(client, db_session, owner, monkeypatch):
    import app.api.v1.prescriptions as rx_module

    monkeypatch.setattr(rx_module, "get_ai_service", lambda: _FakeAI())
    with pharmacy_scope(db_session, DEMO_PHARMACY_ID):
        rx_id = db_session.query(Prescription.id).first()[0]
        before = db_session.query(AiUsageEvent).count()

    staff = _headers(client, *A_STAFF)
    res = client.post(f"/api/v1/prescriptions/{rx_id}/ai-explanation", headers=staff)
    assert res.status_code == 200, res.text
    assert "1200" not in res.text  # token counts are never sent to pharmacy staff

    with pharmacy_scope(db_session, DEMO_PHARMACY_ID):
        rows = db_session.query(AiUsageEvent).order_by(AiUsageEvent.created_at.desc()).all()
    assert len(rows) == before + 1
    assert (rows[0].input_tokens, rows[0].output_tokens, rows[0].provider) == (1200, 300, "_fakeai")

    month = datetime.now(timezone.utc).strftime("%Y-%m")
    report = client.get(f"/api/v1/platform/usage?month={month}",
                        headers=_headers(client, OWNER_USERNAME, OWNER_PASSWORD))
    assert report.status_code == 200, report.text
    demo = next(p for p in report.json()["pharmacies"] if p["pharmacy_id"] == DEMO_PHARMACY_ID)
    assert demo["ai_requests"] >= 1 and demo["ai_input_tokens"] >= 1200
    # 1200 input at $3/M + 300 output at $15/M = $0.0081 per call
    assert demo["ai_estimated_cost_usd"] >= 0.0081
    assert report.json()["totals"]["ai_requests"] >= demo["ai_requests"]
    _assert_no_patient_data(report.text)


def test_usage_rejects_bad_month(client, owner):
    h = _headers(client, OWNER_USERNAME, OWNER_PASSWORD)
    assert client.get("/api/v1/platform/usage?month=2026-13", headers=h).status_code == 422
    assert client.get("/api/v1/platform/usage?month=Dec", headers=h).status_code == 422


def test_platform_responses_never_contain_patient_data(client, owner):
    h = _headers(client, OWNER_USERNAME, OWNER_PASSWORD)
    for path in ("/api/v1/platform/pharmacies", "/api/v1/platform/usage", "/api/v1/platform/audit-log"):
        res = client.get(path, headers=h)
        assert res.status_code == 200, f"{path}: {res.text[:200]}"
        _assert_no_patient_data(res.text)
