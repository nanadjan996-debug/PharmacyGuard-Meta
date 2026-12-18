"""
Platform owner administration: register, suspend and support pharmacies; see usage.

Every query here runs explicitly across pharmacies (the platform owner's session is
unscoped). To keep the owner away from clinical data, endpoints return counts, staff
identities and pharmacy contact details only; no patient, prescription or clinical content
is ever selected.
"""
import calendar
import json
import re
import secrets
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_platform_owner
from app.core.http import get_client_ip
from app.core.security import hash_password
from app.models.ai_usage import AiUsageEvent
from app.models.audit import AuditEvent
from app.models.community import CommunityConsultation, CommunityPrescriptionScan
from app.models.dispensing import DispensingTransaction
from app.models.patient_registry import Patient
from app.models.pharmacy_profile import PharmacyProfile
from app.models.user import Role, User, UserRole
from app.schemas.platform import (
    ChiefPasswordResetRequest,
    ChiefPasswordResetResponse,
    PharmacyRegistrationRequest,
    PharmacyRegistrationResponse,
    PharmacyStatusUpdate,
    PharmacyUsage,
    PlatformAuditEntry,
    PlatformChiefAccount,
    PlatformPharmacySummary,
    PlatformUsageReport,
)
from app.services.ai_metering import estimate_cost_usd

router = APIRouter(prefix="/platform", tags=["Platform Administration"])

_PASSWORD_ALPHABET = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKMNPQRSTUVWXYZ23456789"


def _temporary_password() -> str:
    """16 unambiguous characters in four groups, e.g. 'k7Pm-xQ2r-...' (about 92 bits)."""
    return "-".join("".join(secrets.choice(_PASSWORD_ALPHABET) for _ in range(4)) for _ in range(4))


def _audit(db: Session, owner: User, request: Request, action: str, entity_id: str,
           details: dict, pharmacy_id: str | None = None) -> None:
    """Record in the platform log; also in the affected pharmacy's own log when given."""
    for target in {None, pharmacy_id}:
        db.add(
            AuditEvent(
                actor_id=owner.id,
                actor_username=owner.username,
                actor_role="platform_owner",
                action=action,
                entity_type="Pharmacy",
                entity_id=entity_id,
                details=json.dumps(details),
                ip_address=get_client_ip(request),
                pharmacy_id=target,
            )
        )


def _summaries(db: Session, pharmacies: list[PharmacyProfile]) -> list[PlatformPharmacySummary]:
    ids = [p.id for p in pharmacies]
    if not ids:
        return []
    staff = dict(
        db.query(User.pharmacy_id, func.count(User.id)).filter(User.pharmacy_id.in_(ids)).group_by(User.pharmacy_id)
    )
    active = dict(
        db.query(User.pharmacy_id, func.count(User.id))
        .filter(User.pharmacy_id.in_(ids), User.is_active.is_(True))
        .group_by(User.pharmacy_id)
    )
    last = dict(
        db.query(AuditEvent.pharmacy_id, func.max(AuditEvent.timestamp))
        .filter(AuditEvent.pharmacy_id.in_(ids))
        .group_by(AuditEvent.pharmacy_id)
    )
    chiefs: dict[str, list[PlatformChiefAccount]] = {pid: [] for pid in ids}
    rows = (
        db.query(User)
        .join(UserRole, UserRole.user_id == User.id)
        .filter(UserRole.role_id == "chief_pharmacist", User.pharmacy_id.in_(ids))
        .order_by(User.created_at)
        .all()
    )
    for u in rows:
        chiefs[u.pharmacy_id].append(
            PlatformChiefAccount(
                id=u.id, username=u.username, full_name=u.full_name, is_active=u.is_active,
                must_change_password=u.must_change_password, last_login_at=u.last_login_at,
            )
        )
    return [
        PlatformPharmacySummary(
            id=p.id, name=p.name, license_number=p.license_number, locality=p.locality, phone=p.phone,
            email=p.email, is_active=p.is_active, is_demo=p.is_demo, created_at=p.created_at,
            staff_count=staff.get(p.id, 0), active_staff_count=active.get(p.id, 0),
            chief_accounts=chiefs[p.id], last_activity_at=last.get(p.id),
        )
        for p in pharmacies
    ]


def _get_pharmacy(db: Session, pharmacy_id: str) -> PharmacyProfile:
    pharmacy = db.get(PharmacyProfile, pharmacy_id)
    if pharmacy is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pharmacy not found.")
    return pharmacy


@router.get("/pharmacies", response_model=list[PlatformPharmacySummary])
def list_pharmacies(
    db: Session = Depends(get_db), owner: User = Depends(require_platform_owner)
) -> list[PlatformPharmacySummary]:
    pharmacies = db.query(PharmacyProfile).order_by(PharmacyProfile.created_at).all()
    return _summaries(db, pharmacies)


@router.post("/pharmacies", response_model=PharmacyRegistrationResponse, status_code=status.HTTP_201_CREATED)
def register_pharmacy(
    payload: PharmacyRegistrationRequest,
    request: Request,
    db: Session = Depends(get_db),
    owner: User = Depends(require_platform_owner),
) -> PharmacyRegistrationResponse:
    """Create a pharmacy and its first Chief Pharmacist with a one-time temporary password."""
    username = payload.chief_username.lower()
    chief_email = payload.chief_email.lower()
    if db.query(User.id).filter(func.lower(User.username) == username).first():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="That username is already taken.")
    if db.query(User.id).filter(func.lower(User.email) == chief_email).first():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="That email is already used by an account.")
    if db.query(PharmacyProfile.id).filter(
        func.lower(PharmacyProfile.license_number) == payload.license_number.lower()
    ).first():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="A pharmacy with that licence is already registered.")
    chief_role = db.get(Role, "chief_pharmacist")
    if chief_role is None:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Roles are not initialised.")

    pharmacy = PharmacyProfile(
        name=payload.name, license_number=payload.license_number, address=payload.address,
        locality=payload.locality, phone=payload.phone, email=payload.email.lower(),
        superintendent_pharmacist_name=payload.superintendent_pharmacist_name,
        superintendent_pharmacist_pin=payload.superintendent_pharmacist_pin,
        is_active=True, is_demo=False,
    )
    db.add(pharmacy)
    db.flush()
    temporary = _temporary_password()
    chief = User(
        username=username, email=chief_email, full_name=payload.chief_full_name,
        hashed_password=hash_password(temporary), pharmacy_id=pharmacy.id,
        is_active=True, is_demo=False, must_change_password=True,
        roles=[UserRole(role=chief_role, pharmacy_id=pharmacy.id)],
    )
    db.add(chief)
    db.flush()
    _audit(db, owner, request, "PLATFORM_PHARMACY_REGISTERED", pharmacy.id,
           {"pharmacy_name": pharmacy.name, "chief_username": username}, pharmacy_id=pharmacy.id)
    db.commit()
    db.refresh(pharmacy)
    return PharmacyRegistrationResponse(
        pharmacy=_summaries(db, [pharmacy])[0], chief_username=username, temporary_password=temporary
    )


@router.patch("/pharmacies/{pharmacy_id}", response_model=PlatformPharmacySummary)
def update_pharmacy_status(
    pharmacy_id: str,
    payload: PharmacyStatusUpdate,
    request: Request,
    db: Session = Depends(get_db),
    owner: User = Depends(require_platform_owner),
) -> PlatformPharmacySummary:
    """Suspend or reactivate a pharmacy. Its data is kept; only sign-in and access change."""
    pharmacy = _get_pharmacy(db, pharmacy_id)
    if pharmacy.is_active != payload.is_active:
        pharmacy.is_active = payload.is_active
        action = "PLATFORM_PHARMACY_REACTIVATED" if payload.is_active else "PLATFORM_PHARMACY_SUSPENDED"
        _audit(db, owner, request, action, pharmacy.id, {"pharmacy_name": pharmacy.name}, pharmacy_id=pharmacy.id)
        db.commit()
        db.refresh(pharmacy)
    return _summaries(db, [pharmacy])[0]


@router.post("/pharmacies/{pharmacy_id}/reset-chief-password", response_model=ChiefPasswordResetResponse)
def reset_chief_password(
    pharmacy_id: str,
    payload: ChiefPasswordResetRequest,
    request: Request,
    db: Session = Depends(get_db),
    owner: User = Depends(require_platform_owner),
) -> ChiefPasswordResetResponse:
    """Give a locked-out chief a new temporary password (shown once)."""
    pharmacy = _get_pharmacy(db, pharmacy_id)
    chief = (
        db.query(User)
        .join(UserRole, UserRole.user_id == User.id)
        .filter(User.id == payload.user_id, User.pharmacy_id == pharmacy.id, UserRole.role_id == "chief_pharmacist")
        .first()
    )
    if chief is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Chief account not found in this pharmacy.")
    temporary = _temporary_password()
    chief.hashed_password = hash_password(temporary)
    chief.must_change_password = True
    _audit(db, owner, request, "PLATFORM_CHIEF_PASSWORD_RESET", pharmacy.id,
           {"chief_username": chief.username}, pharmacy_id=pharmacy.id)
    db.commit()
    return ChiefPasswordResetResponse(username=chief.username, temporary_password=temporary)


def _month_bounds(month: str) -> tuple[datetime, datetime]:
    if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", month):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Month must be YYYY-MM.")
    year, mon = int(month[:4]), int(month[5:])
    start = datetime(year, mon, 1, tzinfo=timezone.utc)
    end = datetime(year + (mon == 12), 1 if mon == 12 else mon + 1, 1, tzinfo=timezone.utc)
    return start, end


def _count_by_pharmacy(db: Session, column, pharmacy_col, start: datetime, end: datetime, *extra) -> dict:
    query = db.query(pharmacy_col, func.count()).filter(column >= start, column < end, *extra)
    return dict(query.group_by(pharmacy_col).all())


@router.get("/usage", response_model=PlatformUsageReport)
def usage_report(
    month: str = Query(default_factory=lambda: datetime.now(timezone.utc).strftime("%Y-%m")),
    db: Session = Depends(get_db),
    owner: User = Depends(require_platform_owner),
) -> PlatformUsageReport:
    """Per-pharmacy activity and AI usage for one calendar month (UTC)."""
    start, end = _month_bounds(month)
    pharmacies = db.query(PharmacyProfile).order_by(PharmacyProfile.created_at).all()

    patients = _count_by_pharmacy(db, Patient.created_at, Patient.pharmacy_id, start, end)
    consultations = _count_by_pharmacy(
        db, CommunityConsultation.created_at, CommunityConsultation.pharmacy_id, start, end)
    scans = _count_by_pharmacy(
        db, CommunityPrescriptionScan.created_at, CommunityPrescriptionScan.pharmacy_id, start, end)
    verified = _count_by_pharmacy(
        db, AuditEvent.timestamp, AuditEvent.pharmacy_id, start, end, AuditEvent.action == "PRESCRIPTION_VERIFIED")
    dispensed = _count_by_pharmacy(
        db, DispensingTransaction.dispensed_at, DispensingTransaction.pharmacy_id, start, end)
    active_staff = dict(
        db.query(AuditEvent.pharmacy_id, func.count(func.distinct(AuditEvent.actor_id)))
        .filter(AuditEvent.timestamp >= start, AuditEvent.timestamp < end,
                AuditEvent.action == "LOGIN_SUCCESS", AuditEvent.pharmacy_id.isnot(None))
        .group_by(AuditEvent.pharmacy_id)
        .all()
    )
    ai_rows = (
        db.query(AiUsageEvent.pharmacy_id, AiUsageEvent.model_id, func.count(),
                 func.coalesce(func.sum(AiUsageEvent.input_tokens), 0),
                 func.coalesce(func.sum(AiUsageEvent.output_tokens), 0))
        .filter(AiUsageEvent.created_at >= start, AiUsageEvent.created_at < end)
        .group_by(AiUsageEvent.pharmacy_id, AiUsageEvent.model_id)
        .all()
    )
    ai: dict[str, dict] = {}
    for pid, model_id, n, tin, tout in ai_rows:
        entry = ai.setdefault(pid, {"n": 0, "in": 0, "out": 0, "cost": 0.0, "unpriced": 0})
        entry["n"] += n
        entry["in"] += int(tin)
        entry["out"] += int(tout)
        cost = estimate_cost_usd(model_id, int(tin), int(tout))
        if cost is None:
            entry["unpriced"] += n
        else:
            entry["cost"] += cost

    rows: list[PharmacyUsage] = []
    for p in pharmacies:
        a = ai.get(p.id, {"n": 0, "in": 0, "out": 0, "cost": 0.0, "unpriced": 0})
        rows.append(PharmacyUsage(
            pharmacy_id=p.id, pharmacy_name=p.name, is_active=p.is_active,
            patients_registered=patients.get(p.id, 0), consultations=consultations.get(p.id, 0),
            prescription_scans=scans.get(p.id, 0), prescriptions_verified=verified.get(p.id, 0),
            dispensings_completed=dispensed.get(p.id, 0), active_staff=active_staff.get(p.id, 0),
            ai_requests=a["n"], ai_input_tokens=a["in"], ai_output_tokens=a["out"],
            ai_estimated_cost_usd=round(a["cost"], 4), ai_unpriced_requests=a["unpriced"],
        ))
    numeric = [f for f in PharmacyUsage.model_fields if f not in ("pharmacy_id", "pharmacy_name", "is_active")]
    totals = PharmacyUsage(
        pharmacy_id="all", pharmacy_name="All pharmacies", is_active=True,
        **{f: (round(sum(getattr(r, f) for r in rows), 4) if f == "ai_estimated_cost_usd"
               else sum(getattr(r, f) for r in rows)) for f in numeric},
    )
    return PlatformUsageReport(
        month=month, period_start=start, period_end=end, pharmacies=rows, totals=totals,
        pricing_note=(
            "AI cost is an estimate from the configured price table (AI_PRICES_USD_PER_MTOK). "
            "Your provider invoice is authoritative. Hosting cost is not included."
        ),
    )


@router.get("/audit-log", response_model=list[PlatformAuditEntry])
def platform_audit_log(
    limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db),
    owner: User = Depends(require_platform_owner),
) -> list[PlatformAuditEntry]:
    """Platform-level events: your admin actions and sign-in attempts for unknown usernames."""
    events = (
        db.query(AuditEvent)
        .filter(AuditEvent.pharmacy_id.is_(None))
        .order_by(AuditEvent.timestamp.desc())
        .limit(limit)
        .all()
    )
    return [
        PlatformAuditEntry(
            id=e.id, timestamp=e.timestamp, actor_username=e.actor_username, action=e.action,
            entity_type=e.entity_type, entity_id=e.entity_id, details=e.details, ip_address=e.ip_address,
        )
        for e in events
    ]
