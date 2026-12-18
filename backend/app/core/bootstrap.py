"""First-run provisioning of the first pharmacy and its Chief Pharmacist (superintendent)."""
import json
import logging

from sqlalchemy.orm import Session

from app.config import settings
from app.core.security import hash_password
from app.core.tenancy import unscoped
from app.models.audit import AuditEvent
from app.models.pharmacy_profile import PharmacyProfile
from app.models.user import Role, User, UserRole

logger = logging.getLogger(__name__)

MIN_PASSWORD_LENGTH = 12


def _first_real_pharmacy(db: Session) -> PharmacyProfile | None:
    return (
        db.query(PharmacyProfile)
        .filter(PharmacyProfile.is_demo.is_(False))
        .order_by(PharmacyProfile.created_at)
        .first()
    )


def bootstrap_chief_account(db: Session) -> bool:
    """
    Create the first pharmacy and its Chief Pharmacist from BOOTSTRAP_CHIEF_* settings.

    Does nothing when the settings are unset or when any chief_pharmacist account already
    exists in the first pharmacy, so it is safe to run on every startup and never
    overwrites an account whose password the chief has already changed. Further
    pharmacies are registered by the platform owner, not through this path.
    """
    username = (settings.BOOTSTRAP_CHIEF_USERNAME or "").strip().lower()
    password = settings.BOOTSTRAP_CHIEF_PASSWORD
    if not username or not password:
        return False
    if len(password) < MIN_PASSWORD_LENGTH or len(password.encode("utf-8")) > 72:
        logger.error(
            "BOOTSTRAP_CHIEF_PASSWORD must be %d-72 bytes long; skipping chief bootstrap.",
            MIN_PASSWORD_LENGTH,
        )
        return False

    with unscoped(db):
        role = db.query(Role).filter_by(id="chief_pharmacist").first()
        if role is None:
            return False
        if db.query(User.id).filter(User.username == username).first():
            logger.error("Bootstrap username %r already exists; skipping.", username)
            return False

        pharmacy = _first_real_pharmacy(db)
        if pharmacy is None:
            pharmacy = PharmacyProfile(
                name=settings.BOOTSTRAP_PHARMACY_NAME.strip() or "My Pharmacy",
                license_number="PENDING",
                superintendent_pharmacist_name=settings.BOOTSTRAP_CHIEF_FULL_NAME.strip() or "Chief Pharmacist",
                superintendent_pharmacist_pin="PENDING",
                address="PENDING",
                locality="PENDING",
                phone="PENDING",
                email=settings.BOOTSTRAP_CHIEF_EMAIL.strip().lower(),
                is_active=True,
                is_demo=False,
            )
            db.add(pharmacy)
            db.flush()
        elif (
            db.query(UserRole.id)
            .filter(UserRole.role_id == "chief_pharmacist", UserRole.pharmacy_id == pharmacy.id)
            .first()
        ):
            return False

        user = User(
            username=username,
            email=settings.BOOTSTRAP_CHIEF_EMAIL.strip().lower(),
            full_name=settings.BOOTSTRAP_CHIEF_FULL_NAME.strip() or "Chief Pharmacist",
            hashed_password=hash_password(password),
            pharmacy_id=pharmacy.id,
            is_active=True,
            is_demo=False,
            must_change_password=True,
            roles=[UserRole(role=role, pharmacy_id=pharmacy.id)],
        )
        db.add(user)
        db.flush()
        db.add(
            AuditEvent(
                actor_id=None,
                actor_username="system",
                actor_role="system",
                action="CHIEF_ACCOUNT_BOOTSTRAPPED",
                entity_type="User",
                entity_id=user.id,
                details=json.dumps({"username": username}),
                pharmacy_id=pharmacy.id,
            )
        )
        db.commit()
    logger.info("Bootstrapped Chief Pharmacist account %r (password change required).", username)
    return True


def bootstrap_platform_owner(db: Session) -> bool:
    """
    Create the platform owner (admin page) account from BOOTSTRAP_PLATFORM_OWNER_* settings.

    Belongs to no pharmacy. Created only when no platform owner exists, so a password the
    owner has already changed is never overwritten. Must change the password at first sign-in.
    """
    username = (settings.BOOTSTRAP_PLATFORM_OWNER_USERNAME or "").strip().lower()
    password = settings.BOOTSTRAP_PLATFORM_OWNER_PASSWORD
    if not username or not password:
        return False
    if len(password) < MIN_PASSWORD_LENGTH or len(password.encode("utf-8")) > 72:
        logger.error(
            "BOOTSTRAP_PLATFORM_OWNER_PASSWORD must be %d-72 bytes long; skipping.", MIN_PASSWORD_LENGTH
        )
        return False
    with unscoped(db):
        if db.query(User.id).filter(User.is_platform_owner.is_(True)).first():
            return False
        if db.query(User.id).filter(User.username == username).first():
            logger.error("Platform owner username %r is already taken; skipping.", username)
            return False
        user = User(
            username=username,
            email=settings.BOOTSTRAP_PLATFORM_OWNER_EMAIL.strip().lower(),
            full_name=username.capitalize(),
            hashed_password=hash_password(password),
            pharmacy_id=None,
            is_platform_owner=True,
            is_active=True,
            is_demo=False,
            must_change_password=True,
        )
        db.add(user)
        db.flush()
        db.add(
            AuditEvent(
                actor_id=None,
                actor_username="system",
                actor_role="system",
                action="PLATFORM_OWNER_BOOTSTRAPPED",
                entity_type="User",
                entity_id=user.id,
                details=json.dumps({"username": username}),
                pharmacy_id=None,
            )
        )
        db.commit()
    logger.info("Bootstrapped platform owner account %r (password change required).", username)
    return True
