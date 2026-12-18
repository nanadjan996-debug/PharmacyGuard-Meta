"""FastAPI dependencies for database sessions, authentication, and role-based access control."""
from typing import Callable, Optional
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
import jwt
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.core.security import decode_access_token, get_token_identifier
from app.core.tenancy import UNSCOPED_KEY, set_pharmacy, unscoped
from app.models.pharmacy_profile import PharmacyProfile
from app.models.user import User
from app.models.revoked_token import RevokedToken

security_scheme = HTTPBearer(auto_error=False)


def get_current_user_allow_password_change(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security_scheme),
    db: Session = Depends(get_db),
) -> User:
    """
    Validate the incoming JWT access token, ensure the user exists and is active,
    and load user roles strictly from trusted server-side database records.
    """
    if not credentials or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication credentials were not provided",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token = credentials.credentials
    try:
        payload = decode_access_token(token)
    except jwt.ExpiredSignatureError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Access token has expired",
            headers={"WWW-Authenticate": "Bearer"},
        )
    except jwt.PyJWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or malformed access token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user_id: Optional[str] = payload.get("sub")
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Access token subject missing",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Verify token has not been revoked on logout
    token_id = get_token_identifier(token, payload)
    if db.query(RevokedToken).filter_by(token_jti=token_id).first():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Access token has been revoked",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Trust ONLY the server-side database record for user existence, active status, and assigned roles
    # The user record is what establishes the pharmacy, so it is looked up across pharmacies.
    with unscoped(db):
        user = db.query(User).filter_by(id=user_id).first()
        pharmacy = (
            db.query(PharmacyProfile).filter_by(id=user.pharmacy_id).first()
            if user is not None and user.pharmacy_id
            else None
        )
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User associated with token not found",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is inactive",
        )

    # The platform owner belongs to no pharmacy. Its session is explicitly cross-pharmacy
    # (mirrored into Postgres as app.unscoped) but every pharmacy workspace endpoint
    # rejects it via get_current_user, and platform endpoints return aggregates only.
    if user.is_platform_owner:
        if user.pharmacy_id is not None:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid platform account")
        db.info[UNSCOPED_KEY] = True
        return user

    # Every other account must belong to an active pharmacy; anything else is refused (fail closed).
    if pharmacy is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is not linked to a pharmacy",
        )
    if not pharmacy.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This pharmacy account is suspended",
        )

    # From here on every query on this session is confined to the user's own pharmacy.
    set_pharmacy(db, pharmacy.id)
    return user


def get_current_user(user: User = Depends(get_current_user_allow_password_change)) -> User:
    """
    Authenticated, active user whose password is not a temporary one.
    Accounts flagged must_change_password may only reach the password-change,
    profile and logout endpoints until they choose their own password.
    """
    if user.must_change_password:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="PASSWORD_CHANGE_REQUIRED",
        )
    if user.is_platform_owner:
        # The platform owner never enters a pharmacy workspace or sees patient data.
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Platform accounts cannot access pharmacy workspaces",
        )
    return user


def require_platform_owner(user: User = Depends(get_current_user_allow_password_change)) -> User:
    """Platform administration: only the platform owner, after choosing their own password."""
    if not user.is_platform_owner:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Platform owner access required")
    if user.must_change_password:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="PASSWORD_CHANGE_REQUIRED")
    return user


def role_ids(user: User) -> list[str]:
    """Roles shown to the client. The platform owner has the single virtual role platform_owner."""
    if user.is_platform_owner:
        return ["platform_owner"]
    return [ur.role_id for ur in user.roles]


def require_roles(*allowed_roles: str) -> Callable[[User], User]:
    """
    Role-based authorization dependency factory.
    Denies access by default (403 Forbidden) if the authenticated user does not have
    at least one of the specified server-assigned roles.
    """
    def role_verifier(current_user: User = Depends(get_current_user)) -> User:
        user_roles = {ur.role_id for ur in current_user.roles}
        if not any(role in user_roles for role in allowed_roles):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Forbidden: action requires one of the following roles: {', '.join(allowed_roles)}",
            )
        return current_user

    return role_verifier


# Reusable permission dependencies for route guards
require_staff_pharmacist = require_roles("staff_pharmacist")
require_chief_pharmacist = require_roles("chief_pharmacist")
require_pharmacy_student = require_roles("pharmacy_student")
require_pharmacy_admin = require_roles("pharmacy_admin", "chief_pharmacist")
require_any_pharmacist = require_roles("staff_pharmacist", "chief_pharmacist")
require_patient_registry_search = require_roles(
    "staff_pharmacist", "chief_pharmacist", "pharmacy_admin", "pharmacy_technician"
)
require_patient_clinical_access = require_roles(
    "staff_pharmacist", "chief_pharmacist", "pharmacy_admin", "pharmacy_technician"
)
require_inventory_operator = require_roles(
    "staff_pharmacist", "chief_pharmacist", "pharmacy_admin", "pharmacy_technician"
)
require_dispensing_view = require_roles(
    "staff_pharmacist", "chief_pharmacist", "pharmacy_admin", "pharmacy_technician", "cashier"
)
