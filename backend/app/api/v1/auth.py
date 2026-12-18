"""Authentication API router with secure login, audit tracking, and role loading."""
from datetime import datetime, timezone, timedelta
import json
import logging
import os
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import func
from sqlalchemy.orm import Session
from app.api.deps import get_db, get_current_user_allow_password_change, role_ids, security_scheme
from app.config import settings
from app.core.http import get_client_ip
from app.core.tenancy import unscoped
from app.core.security import verify_password, create_access_token, decode_access_token, get_token_identifier
from app.models.user import User
from app.models.pharmacy_profile import PharmacyProfile
from app.models.audit import AuditEvent
from app.models.revoked_token import RevokedToken
from app.core.security import hash_password
from app.schemas.auth import (
    ChangePasswordRequest,
    ChangePasswordResponse,
    LoginRequest,
    LogoutResponse,
    TokenResponse,
    UserProfileResponse,
)

router = APIRouter(prefix="/auth", tags=["Authentication"])


logger = logging.getLogger(__name__)


def _is_login_locked_out(db: Session, username: str) -> bool:
    """
    True when the username has reached the failed-login limit within the lockout window.
    Only failures after the most recent successful login are counted. Backed by the
    audit log so the limit holds across worker processes and restarts.
    """
    window_start = datetime.now(timezone.utc) - timedelta(minutes=settings.LOGIN_LOCKOUT_MINUTES)
    last_success = (
        db.query(func.max(AuditEvent.timestamp))
        .filter(AuditEvent.actor_username == username, AuditEvent.action == "LOGIN_SUCCESS")
        .scalar()
    )
    since = window_start
    if last_success is not None:
        last_success = last_success.replace(tzinfo=timezone.utc) if last_success.tzinfo is None else last_success
        since = max(window_start, last_success)
    failures = (
        db.query(func.count(AuditEvent.id))
        .filter(
            AuditEvent.actor_username == username,
            AuditEvent.action == "LOGIN_FAILED",
            AuditEvent.timestamp > since,
        )
        .scalar()
    )
    return (failures or 0) >= settings.LOGIN_MAX_FAILED_ATTEMPTS


def _purge_expired_revoked_tokens(db: Session) -> None:
    """Delete revoked-token rows whose JWTs have already expired (they can no longer be replayed)."""
    db.query(RevokedToken).filter(RevokedToken.expires_at < datetime.now(timezone.utc)).delete(
        synchronize_session=False
    )


@router.post("/login", response_model=TokenResponse)
def login(
    login_data: LoginRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> TokenResponse:
    # Login is the one place that must find a user before any pharmacy is known.
    with unscoped(db):
        return _perform_login(login_data, request, db)


def _perform_login(
    login_data: LoginRequest,
    request: Request,
    db: Session,
) -> TokenResponse:
    """
    Authenticate a user with username and password.
    Returns signed JWT access token and user profile with server-verified roles.
    Records all successful and failed login attempts in the audit log without sensitive credentials.
    """
    client_ip = get_client_ip(request)
    if _is_login_locked_out(db, login_data.username):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many failed login attempts. Try again later.",
            headers={"Retry-After": str(settings.LOGIN_LOCKOUT_MINUTES * 60)},
        )

    # Usernames are stored lowercase; accept any capitalisation at sign-in (e.g. "Nana").
    user = db.query(User).filter(func.lower(User.username) == login_data.username.strip().lower()).first()

    # Generic rejection for unknown user or incorrect password (prevents username enumeration)
    if not user or not verify_password(login_data.password, user.hashed_password):
        audit_event = AuditEvent(
            actor_id=None,
            actor_username=login_data.username,
            actor_role="unauthenticated",
            action="LOGIN_FAILED",
            entity_type="User",
            entity_id=login_data.username,
            details=json.dumps({"reason": "invalid_credentials", "attempted_username": login_data.username}),
            pharmacy_id=user.pharmacy_id if user else None,
            ip_address=client_ip,
        )
        db.add(audit_event)
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    is_deployed_environment = (
        settings.ENVIRONMENT.lower() in ("production", "prod", "staging")
        or bool(os.getenv("RENDER"))
    )
    if user.is_demo and is_deployed_environment:
        db.add(
            AuditEvent(
                actor_id=None,
                actor_username=user.username,
                actor_role="unauthenticated",
                action="LOGIN_FAILED",
                entity_type="User",
                entity_id=user.id,
                details=json.dumps({"reason": "demo_account_disabled"}),
                pharmacy_id=user.pharmacy_id,
                ip_address=client_ip,
            )
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Check active status
    if not user.is_active:
        audit_event = AuditEvent(
            actor_id=user.id,
            actor_username=user.username,
            actor_role="inactive",
            action="LOGIN_FAILED",
            entity_type="User",
            entity_id=user.id,
            details=json.dumps({"reason": "account_inactive"}),
            pharmacy_id=user.pharmacy_id,
            ip_address=client_ip,
        )
        db.add(audit_event)
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is inactive",
        )

    # Staff of a suspended pharmacy cannot sign in (the platform owner belongs to no pharmacy).
    if not user.is_platform_owner:
        pharmacy = db.get(PharmacyProfile, user.pharmacy_id) if user.pharmacy_id else None
        if pharmacy is None or not pharmacy.is_active:
            db.add(
                AuditEvent(
                    actor_id=user.id,
                    actor_username=user.username,
                    actor_role="suspended",
                    action="LOGIN_FAILED",
                    entity_type="User",
                    entity_id=user.id,
                    details=json.dumps({"reason": "pharmacy_suspended"}),
                    pharmacy_id=user.pharmacy_id,
                    ip_address=client_ip,
                )
            )
            db.commit()
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="This pharmacy account is suspended. Contact the PharmacyGuard administrator.",
            )

    # Load roles strictly from database
    roles = role_ids(user)

    # Create signed token
    access_token = create_access_token(
        subject=user.id,
        username=user.username,
        roles=roles,
    )

    user.last_login_at = datetime.now(timezone.utc)

    # Record successful login in audit log (never store password or token!)
    audit_event = AuditEvent(
        actor_id=user.id,
        actor_username=user.username,
        actor_role=",".join(roles),
        action="LOGIN_SUCCESS",
        pharmacy_id=user.pharmacy_id,
        entity_type="User",
        entity_id=user.id,
        details=json.dumps({"roles": roles}),
        ip_address=client_ip,
    )
    db.add(audit_event)
    db.commit()

    return TokenResponse(
        access_token=access_token,
        token_type="bearer",
        expires_in_minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES,
        user=UserProfileResponse(
            id=user.id,
            username=user.username,
            email=user.email,
            full_name=user.full_name,
            roles=roles,
            is_active=user.is_active,
            must_change_password=user.must_change_password,
        ),
    )


@router.get("/me", response_model=UserProfileResponse)
def get_current_user_profile(
    current_user: User = Depends(get_current_user_allow_password_change),
) -> UserProfileResponse:
    """Retrieve the current authenticated user's profile and server-verified roles."""
    roles = role_ids(current_user)
    return UserProfileResponse(
        id=current_user.id,
        username=current_user.username,
        email=current_user.email,
        full_name=current_user.full_name,
        roles=roles,
        is_active=current_user.is_active,
        must_change_password=current_user.must_change_password,
    )


@router.post("/logout", response_model=LogoutResponse)
def logout(
    request: Request,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security_scheme),
    current_user: User = Depends(get_current_user_allow_password_change),
    db: Session = Depends(get_db),
) -> LogoutResponse:
    """
    Log out the current user session, persist token revocation, and record audit event.
    Revoked tokens are invalidated immediately on the server and cannot be reused.
    """
    client_ip = get_client_ip(request)
    roles = role_ids(current_user)

    # Invalidate active JWT token on server
    if credentials and credentials.credentials:
        token = credentials.credentials
        try:
            payload = decode_access_token(token)
            token_id = get_token_identifier(token, payload)
            exp_ts = payload.get("exp")
            if exp_ts:
                exp_dt = datetime.fromtimestamp(exp_ts, tz=timezone.utc)
            else:
                exp_dt = datetime.now(timezone.utc) + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
            
            existing = db.query(RevokedToken).filter_by(token_jti=token_id).first()
            if not existing:
                db.add(RevokedToken(token_jti=token_id, expires_at=exp_dt))
        except Exception:
            # Fail closed: do not report a successful logout if the token could not be revoked.
            logger.error("Failed to revoke access token on logout", exc_info=True)
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Logout could not be completed. Please try again.",
            )
    _purge_expired_revoked_tokens(db)

    audit_event = AuditEvent(
        actor_id=current_user.id,
        actor_username=current_user.username,
        actor_role=",".join(roles),
        action="LOGOUT",
        entity_type="User",
        entity_id=current_user.id,
        details=json.dumps({"message": "User initiated logout and token was revoked"}),
        ip_address=client_ip,
    )
    db.add(audit_event)
    db.commit()

    return LogoutResponse()


@router.post("/change-password", response_model=ChangePasswordResponse)
def change_password(
    payload: ChangePasswordRequest,
    request: Request,
    current_user: User = Depends(get_current_user_allow_password_change),
    db: Session = Depends(get_db),
) -> ChangePasswordResponse:
    """Let a signed-in user choose their own password. Clears any temporary-password flag."""
    client_ip = get_client_ip(request)
    roles = role_ids(current_user)

    if _is_login_locked_out(db, current_user.username):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many failed attempts. Try again later.",
        )
    if not verify_password(payload.current_password, current_user.hashed_password):
        db.add(
            AuditEvent(
                actor_id=current_user.id,
                actor_username=current_user.username,
                actor_role=",".join(roles),
                action="LOGIN_FAILED",
                entity_type="User",
                entity_id=current_user.id,
                details=json.dumps({"reason": "change_password_wrong_current"}),
                ip_address=client_ip,
            )
        )
        db.commit()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Current password is incorrect.")
    if payload.new_password == payload.current_password:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="New password must be different from the current password.",
        )

    current_user.hashed_password = hash_password(payload.new_password)
    current_user.must_change_password = False
    db.add(
        AuditEvent(
            actor_id=current_user.id,
            actor_username=current_user.username,
            actor_role=",".join(roles),
            action="PASSWORD_CHANGED",
            entity_type="User",
            entity_id=current_user.id,
            details=json.dumps({"self_service": True}),
            ip_address=client_ip,
        )
    )
    db.commit()
    return ChangePasswordResponse()
