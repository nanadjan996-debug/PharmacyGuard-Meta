"""First-run chief bootstrap, forced password change, self-service change, and chief reset."""
import uuid

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.config import settings
from app.core.bootstrap import bootstrap_chief_account
from app.core.database import Base
from app.core.http import get_client_ip  # noqa: F401
from app.core.security import verify_password
from app.core.seed_data import seed_system_roles
from app.core.tenancy import unscoped
from app.models.audit import AuditEvent
from app.models.user import User

CHIEF = ("chief_demo", "ChiefDemoPassword2026!")


def _login(client: TestClient, username: str, password: str):
    return client.post("/api/v1/auth/login", json={"username": username, "password": password})


def _auth(client: TestClient, username: str, password: str) -> dict[str, str]:
    res = _login(client, username, password)
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def _create_staff(client: TestClient, username: str, password: str, roles=("staff_pharmacist",)):
    res = client.post(
        "/api/v1/staff",
        headers=_auth(client, *CHIEF),
        json={
            "username": username,
            "email": f"{username}@example.com",
            "full_name": "Test Member",
            "password": password,
            "role_ids": list(roles),
        },
    )
    assert res.status_code == 201, res.text
    return res.json()


def _fresh_session():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(bind=engine)
    session = sessionmaker(bind=engine)()
    seed_system_roles(session)
    return session


def test_bootstrap_creates_chief_who_must_change_password(monkeypatch):
    monkeypatch.setattr(settings, "BOOTSTRAP_CHIEF_USERNAME", "Superintendent")
    monkeypatch.setattr(settings, "BOOTSTRAP_CHIEF_PASSWORD", "FirstRunPassword123!")
    db = _fresh_session()
    assert bootstrap_chief_account(db) is True
    with unscoped(db):
        user = db.query(User).filter_by(username="superintendent").one()
        assert user.must_change_password is True
        assert [r.role_id for r in user.roles] == ["chief_pharmacist"]
        assert verify_password("FirstRunPassword123!", user.hashed_password)
        assert user.pharmacy_id is not None
        assert db.query(AuditEvent).filter_by(action="CHIEF_ACCOUNT_BOOTSTRAPPED").count() == 1
    # Idempotent: a chief now exists, so nothing else is created or overwritten.
    assert bootstrap_chief_account(db) is False
    with unscoped(db):
        assert db.query(User).count() == 1


def test_bootstrap_skips_when_unset_or_password_weak(monkeypatch):
    db = _fresh_session()
    monkeypatch.setattr(settings, "BOOTSTRAP_CHIEF_USERNAME", None)
    monkeypatch.setattr(settings, "BOOTSTRAP_CHIEF_PASSWORD", None)
    assert bootstrap_chief_account(db) is False
    monkeypatch.setattr(settings, "BOOTSTRAP_CHIEF_USERNAME", "chief")
    monkeypatch.setattr(settings, "BOOTSTRAP_CHIEF_PASSWORD", "short")
    assert bootstrap_chief_account(db) is False
    with unscoped(db):
        assert db.query(User).count() == 0


def test_new_staff_must_change_password_before_using_the_app(client):
    username = f"newhire_{uuid.uuid4().hex[:6]}"
    created = _create_staff(client, username, "TemporaryPass123!")
    assert created["must_change_password"] is True

    res = _login(client, username, "TemporaryPass123!")
    assert res.status_code == 200
    assert res.json()["user"]["must_change_password"] is True
    headers = {"Authorization": f"Bearer {res.json()['access_token']}"}

    # Profile is reachable, business endpoints are not.
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 200
    blocked = client.get("/api/v1/staff", headers=headers)
    assert blocked.status_code == 403
    blocked = client.get("/api/v1/patients", headers=headers)
    assert blocked.status_code == 403
    assert blocked.json()["detail"] == "PASSWORD_CHANGE_REQUIRED"

    # Wrong current password is rejected; a weak or identical new one is rejected.
    path = "/api/v1/auth/change-password"
    assert client.post(path, headers=headers, json={"current_password": "nope", "new_password": "BrandNewPassword456!"}).status_code == 400
    assert client.post(path, headers=headers, json={"current_password": "TemporaryPass123!", "new_password": "short"}).status_code == 422
    assert client.post(path, headers=headers, json={"current_password": "TemporaryPass123!", "new_password": "TemporaryPass123!"}).status_code == 422

    ok = client.post(path, headers=headers, json={"current_password": "TemporaryPass123!", "new_password": "BrandNewPassword456!"})
    assert ok.status_code == 200
    assert client.get("/api/v1/auth/me", headers=headers).json()["must_change_password"] is False

    assert _login(client, username, "TemporaryPass123!").status_code == 401
    assert _login(client, username, "BrandNewPassword456!").status_code == 200


def test_chief_can_reset_password_and_user_must_choose_a_new_one(client):
    username = f"reset_{uuid.uuid4().hex[:6]}"
    created = _create_staff(client, username, "TemporaryPass123!")
    user_headers = _auth(client, username, "TemporaryPass123!")
    client.post(
        "/api/v1/auth/change-password",
        headers=user_headers,
        json={"current_password": "TemporaryPass123!", "new_password": "ChosenByUser12345!"},
    )

    chief = _auth(client, *CHIEF)
    res = client.post(
        f"/api/v1/staff/{created['id']}/reset-password",
        headers=chief,
        json={"temporary_password": "ResetByChief12345!"},
    )
    assert res.status_code == 200
    assert res.json()["must_change_password"] is True

    # The user's earlier session is now gated, and the old password no longer works.
    assert client.get("/api/v1/patients", headers=user_headers).json()["detail"] == "PASSWORD_CHANGE_REQUIRED"
    assert _login(client, username, "ChosenByUser12345!").status_code == 401
    assert _login(client, username, "ResetByChief12345!").json()["user"]["must_change_password"] is True


def test_reset_password_guards(client):
    chief = _auth(client, *CHIEF)
    me = client.get("/api/v1/auth/me", headers=chief).json()
    assert client.post(f"/api/v1/staff/{me['id']}/reset-password", headers=chief, json={"temporary_password": "ResetByChief12345!"}).status_code == 409
    assert client.post("/api/v1/staff/does-not-exist/reset-password", headers=chief, json={"temporary_password": "ResetByChief12345!"}).status_code == 404
    assert client.post("/api/v1/staff/x/reset-password", headers=chief, json={"temporary_password": "short"}).status_code == 422
    staff = _auth(client, "pharmacist_demo", "StaffDemoPassword2026!")
    assert client.post(f"/api/v1/staff/{me['id']}/reset-password", headers=staff, json={"temporary_password": "ResetByChief12345!"}).status_code == 403
