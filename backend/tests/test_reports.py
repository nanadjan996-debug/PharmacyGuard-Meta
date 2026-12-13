from datetime import date, datetime, time, timedelta, timezone
import uuid

from app.models.audit import AuditEvent
from app.models.community import CommunityConsultation


def _headers(client, username: str, password: str) -> dict[str, str]:
    response = client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_operations_report_is_chief_only_and_aggregate_only(client, db_session):
    today = datetime.now(timezone.utc).date()
    consultation = CommunityConsultation(
        consultation_number=f"RPT-{uuid.uuid4()}",
        patient_identifier="REPORT-PRIVATE-ID",
        patient_name="Report Private Name",
        chief_complaint="Report private clinical detail",
        status="REPORT_COMPLETED",
        referral_triggered=True,
        created_at=datetime.combine(today, time(hour=12), tzinfo=timezone.utc),
    )
    next_day_consultation = CommunityConsultation(
        consultation_number=f"RPT-{uuid.uuid4()}",
        patient_identifier="OUTSIDE-REPORT-PERIOD",
        patient_name="Report Boundary Name",
        chief_complaint="Outside the selected period",
        status="REPORT_COMPLETED",
        created_at=datetime.combine(today + timedelta(days=1), time.min, tzinfo=timezone.utc),
    )
    db_session.add_all([consultation, next_day_consultation])
    db_session.commit()

    staff_headers = _headers(client, "pharmacist_demo", "StaffDemoPassword2026!")
    assert client.get(
        f"/api/v1/reports/operations?start_date={today}&end_date={today}",
        headers=staff_headers,
    ).status_code == 403

    chief_headers = _headers(client, "chief_demo", "ChiefDemoPassword2026!")
    response = client.get(
        f"/api/v1/reports/operations?start_date={today}&end_date={today}",
        headers=chief_headers,
    )
    assert response.status_code == 200
    data = response.json()
    assert data["consultations"]["counts"]["REPORT_COMPLETED"] == 1
    assert data["referrals"] >= 1
    assert "patient_name" not in data
    assert "patient_identifier" not in data
    assert "Report Private Name" not in response.text
    assert "REPORT-PRIVATE-ID" not in response.text
    assert "Report private clinical detail" not in response.text


def test_operations_report_rejects_invalid_and_oversized_periods(client):
    headers = _headers(client, "chief_demo", "ChiefDemoPassword2026!")
    today = datetime.now(timezone.utc).date()

    reversed_dates = client.get(
        f"/api/v1/reports/operations?start_date={today}&end_date={today - timedelta(days=1)}",
        headers=headers,
    )
    assert reversed_dates.status_code == 422

    oversized = client.get(
        f"/api/v1/reports/operations?start_date={today - timedelta(days=366)}&end_date={today}",
        headers=headers,
    )
    assert oversized.status_code == 422

    future_date = today + timedelta(days=1)
    assert client.get(
        f"/api/v1/reports/operations?start_date={today}&end_date={future_date}",
        headers=headers,
    ).status_code == 422

    max_valid_range = client.get(
        f"/api/v1/reports/operations?start_date={today - timedelta(days=365)}&end_date={today}",
        headers=headers,
    )
    assert max_valid_range.status_code == 200


def test_audit_log_bounds_limit_and_preserves_non_json_details(client, db_session):
    event = AuditEvent(
        actor_username="report_test",
        actor_role="chief_pharmacist",
        action=f"REPORT_AUDIT_{uuid.uuid4()}",
        entity_type="ReportTest",
        entity_id="report-test",
        details="legacy plain-text audit detail",
        timestamp=datetime.now(timezone.utc),
    )
    db_session.add(event)
    db_session.commit()

    headers = _headers(client, "chief_demo", "ChiefDemoPassword2026!")
    assert client.get("/api/v1/oversight/audit-log?limit=0", headers=headers).status_code == 422
    assert client.get("/api/v1/oversight/audit-log?limit=201", headers=headers).status_code == 422

    response = client.get("/api/v1/oversight/audit-log?limit=200", headers=headers)
    assert response.status_code == 200
    audit_event = next(item for item in response.json() if item["id"] == event.id)
    assert audit_event["details"] == "legacy plain-text audit detail"
