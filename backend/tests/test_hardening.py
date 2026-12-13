"""Tests for login throttling, client IP handling, token purge, and upload limits."""
from datetime import datetime, timedelta, timezone

from starlette.requests import Request

from app.config import settings
from app.core.http import get_client_ip
from app.models.audit import AuditEvent
from app.models.revoked_token import RevokedToken
from app.schemas.community import PrescriptionUploadRequest
import pytest
from pydantic import ValidationError


def _request(headers: dict[str, str], client_host: str = "10.0.0.9") -> Request:
    return Request(
        {
            "type": "http",
            "headers": [(k.lower().encode(), v.encode()) for k, v in headers.items()],
            "client": (client_host, 1234),
        }
    )


def test_forwarded_header_ignored_without_trusted_proxy(monkeypatch):
    monkeypatch.setattr(settings, "TRUSTED_PROXY_COUNT", 0)
    req = _request({"X-Forwarded-For": "6.6.6.6"})
    assert get_client_ip(req) == "10.0.0.9"


def test_forwarded_header_uses_hop_added_by_trusted_proxy(monkeypatch):
    monkeypatch.setattr(settings, "TRUSTED_PROXY_COUNT", 1)
    req = _request({"X-Forwarded-For": "6.6.6.6, 203.0.113.7"})
    assert get_client_ip(req) == "203.0.113.7"


def test_login_locks_out_after_repeated_failures(client, db_session, monkeypatch):
    monkeypatch.setattr(settings, "LOGIN_MAX_FAILED_ATTEMPTS", 3)
    username = "lockout_target_user"
    for _ in range(3):
        res = client.post("/api/v1/auth/login", json={"username": username, "password": "wrong"})
        assert res.status_code == 401
    res = client.post("/api/v1/auth/login", json={"username": username, "password": "wrong"})
    assert res.status_code == 429
    assert "Retry-After" in res.headers


def test_successful_login_resets_failure_count(client, monkeypatch):
    monkeypatch.setattr(settings, "LOGIN_MAX_FAILED_ATTEMPTS", 3)
    creds = {"username": "chief_demo", "password": "ChiefDemoPassword2026!"}
    for _ in range(2):
        assert client.post("/api/v1/auth/login", json={**creds, "password": "bad"}).status_code == 401
    assert client.post("/api/v1/auth/login", json=creds).status_code == 200
    for _ in range(2):
        assert client.post("/api/v1/auth/login", json={**creds, "password": "bad"}).status_code == 401
    assert client.post("/api/v1/auth/login", json=creds).status_code == 200


def test_logout_purges_expired_revoked_tokens(client, db_session):
    db_session.add(
        RevokedToken(
            token_jti="expired-jti-for-purge-test",
            expires_at=datetime.now(timezone.utc) - timedelta(days=1),
        )
    )
    db_session.commit()
    res = client.post(
        "/api/v1/auth/login",
        json={"username": "student_demo", "password": "StudentDemoPassword2026!"},
    )
    token = res.json()["access_token"]
    out = client.post("/api/v1/auth/logout", headers={"Authorization": f"Bearer {token}"})
    assert out.status_code == 200
    db_session.expire_all()
    assert db_session.query(RevokedToken).filter_by(token_jti="expired-jti-for-purge-test").first() is None


def test_prescription_upload_rejects_oversized_image_and_bad_type():
    with pytest.raises(ValidationError):
        PrescriptionUploadRequest(image_base64="A" * (settings.MAX_PRESCRIPTION_IMAGE_BASE64_CHARS + 1))
    with pytest.raises(ValidationError):
        PrescriptionUploadRequest(image_base64="AAAA", content_type="application/x-msdownload")
    assert PrescriptionUploadRequest(image_base64="AAAA").content_type == "image/jpeg"
