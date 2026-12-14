"""Pharmacy staff provisioning, role assignment, and deactivation endpoints."""
import json
import logging

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_pharmacy_admin
from app.core.security import hash_password
from app.models.audit import AuditEvent
from app.models.user import Role, User, UserRole
from app.schemas.staff import StaffCreate, StaffPasswordReset, StaffResponse, StaffUpdate

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/staff", tags=["Staff Administration"])
PRIVILEGED_ROLES = {"pharmacy_admin", "chief_pharmacist"}


def _role_ids(user: User) -> list[str]:
    return sorted(role.role_id for role in user.roles)


def _staff_response(user: User) -> StaffResponse:
    return StaffResponse(
        id=user.id,
        username=user.username,
        email=user.email,
        full_name=user.full_name,
        phone_number=user.phone_number,
        professional_pin=user.professional_pin,
        qualification=user.qualification,
        roles=_role_ids(user),
        is_active=user.is_active,
        must_change_password=user.must_change_password,
        last_login_at=user.last_login_at,
        created_at=user.created_at,
    )


def _resolve_roles(db: Session, role_ids: list[str], current_user: User) -> list[Role]:
    normalized_ids = sorted(set(role_ids))
    if len(normalized_ids) != len(role_ids):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Role assignments must not contain duplicates.",
        )

    roles = db.query(Role).filter(Role.id.in_(normalized_ids)).all()
    if len(roles) != len(normalized_ids):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="One or more requested roles are not recognized.",
        )

    actor_roles = {user_role.role_id for user_role in current_user.roles}
    if PRIVILEGED_ROLES.intersection(normalized_ids) and "chief_pharmacist" not in actor_roles:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the Chief Pharmacist may assign pharmacy administrator or chief pharmacist roles.",
        )
    return roles


def _ensure_another_active_chief(db: Session, user: User, new_roles: set[str], is_active: bool) -> None:
    if is_active and "chief_pharmacist" in new_roles:
        return
    another_chief_exists = (
        db.query(User.id)
        .join(UserRole, UserRole.user_id == User.id)
        .filter(
            User.is_active.is_(True),
            UserRole.role_id == "chief_pharmacist",
            User.id != user.id,
        )
        .first()
    )
    if not another_chief_exists:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The pharmacy must retain at least one active Chief Pharmacist.",
        )


def _add_audit_event(
    db: Session,
    current_user: User,
    action: str,
    user: User,
    details: dict[str, object],
) -> None:
    db.add(
        AuditEvent(
            actor_id=current_user.id,
            actor_username=current_user.username,
            actor_role=",".join(_role_ids(current_user)),
            action=action,
            entity_type="User",
            entity_id=user.id,
            details=json.dumps(details),
        )
    )


@router.get("", response_model=list[StaffResponse])
def list_staff(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_pharmacy_admin),
) -> list[StaffResponse]:
    """List staff identities and assigned roles without exposing authentication secrets."""
    users = db.query(User).order_by(User.full_name, User.username).all()
    return [_staff_response(user) for user in users]


@router.post("", response_model=StaffResponse, status_code=status.HTTP_201_CREATED)
def create_staff(
    payload: StaffCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_pharmacy_admin),
) -> StaffResponse:
    """Create a staff account with a hashed initial password and audited role assignment."""
    username = payload.username.strip().lower()
    email = str(payload.email).strip().lower()
    if db.query(User.id).filter(func.lower(User.username) == username).first():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Username is already in use.")
    if db.query(User.id).filter(func.lower(User.email) == email).first():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email is already in use.")

    roles = _resolve_roles(db, payload.role_ids, current_user)
    user = User(
        username=username,
        email=email,
        full_name=payload.full_name.strip(),
        hashed_password=hash_password(payload.password),
        phone_number=payload.phone_number.strip() if payload.phone_number else None,
        professional_pin=payload.professional_pin.strip() if payload.professional_pin else None,
        qualification=payload.qualification.strip() if payload.qualification else None,
        is_active=True,
        is_demo=False,
        must_change_password=True,
        roles=[UserRole(role=role) for role in roles],
    )
    db.add(user)
    try:
        db.flush()
        _add_audit_event(
            db,
            current_user,
            "STAFF_ACCOUNT_CREATED",
            user,
            {"username": username, "roles": sorted(payload.role_ids)},
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        logger.info("Staff account creation conflicted with an existing unique value")
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Username or email is already in use.",
        ) from exc

    db.refresh(user)
    return _staff_response(user)


@router.patch("/{user_id}", response_model=StaffResponse)
def update_staff(
    user_id: str,
    payload: StaffUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_pharmacy_admin),
) -> StaffResponse:
    """Update an account's active status or role assignments with privilege safeguards."""
    fields = payload.model_dump(exclude_unset=True)
    if not fields:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Provide at least one staff field to update.",
        )
    if any(fields.get(field) is None for field in ("is_active", "role_ids") if field in fields):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Staff update fields cannot be null.",
        )
    if user_id == current_user.id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="You cannot change your own account through staff administration.",
        )

    user_query = db.query(User).filter(User.id == user_id)
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        user_query = user_query.with_for_update()
    user = user_query.first()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Staff account not found.")

    current_roles = set(_role_ids(user))
    actor_roles = {user_role.role_id for user_role in current_user.roles}
    if "chief_pharmacist" not in actor_roles and current_roles.intersection(PRIVILEGED_ROLES):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the Chief Pharmacist may manage privileged staff accounts.",
        )

    target_roles = current_roles
    resolved_roles: list[Role] | None = None
    if "role_ids" in fields:
        resolved_roles = _resolve_roles(db, fields["role_ids"], current_user)
        target_roles = {role.id for role in resolved_roles}

    target_is_active = fields.get("is_active", user.is_active)
    _ensure_another_active_chief(db, user, target_roles, target_is_active)
    if target_is_active and not target_roles.intersection(PRIVILEGED_ROLES):
        another_admin_exists = (
            db.query(User.id)
            .join(UserRole, UserRole.user_id == User.id)
            .filter(
                User.is_active.is_(True),
                UserRole.role_id.in_(PRIVILEGED_ROLES),
                User.id != user.id,
            )
            .first()
        )
        if not another_admin_exists:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="The pharmacy must retain at least one active administrator.",
            )

    if resolved_roles is not None:
        user.roles = [UserRole(role=role) for role in resolved_roles]
    user.is_active = target_is_active
    audit_details: dict[str, object] = {}
    if "is_active" in fields:
        audit_details["is_active"] = target_is_active
    if "role_ids" in fields:
        audit_details["roles"] = sorted(target_roles)
    _add_audit_event(db, current_user, "STAFF_ACCOUNT_UPDATED", user, audit_details)
    db.commit()
    db.refresh(user)
    return _staff_response(user)


@router.post("/{user_id}/reset-password", response_model=StaffResponse)
def reset_staff_password(
    user_id: str,
    payload: StaffPasswordReset,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_pharmacy_admin),
) -> StaffResponse:
    """Set a temporary password for a team member, who must replace it at next sign-in."""
    if user_id == current_user.id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Use the change-password option to change your own password.",
        )
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Staff account not found.")
    actor_roles = {user_role.role_id for user_role in current_user.roles}
    if "chief_pharmacist" not in actor_roles and set(_role_ids(user)).intersection(PRIVILEGED_ROLES):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the Chief Pharmacist may reset privileged staff accounts.",
        )
    user.hashed_password = hash_password(payload.temporary_password)
    user.must_change_password = True
    _add_audit_event(db, current_user, "STAFF_PASSWORD_RESET", user, {"must_change_password": True})
    db.commit()
    db.refresh(user)
    return _staff_response(user)
