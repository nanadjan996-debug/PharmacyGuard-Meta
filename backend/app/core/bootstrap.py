"""First-run provisioning of the Chief Pharmacist (superintendent) account."""
import json
import logging

from sqlalchemy.orm import Session

from app.config import settings
from app.core.security import hash_password
from app.models.audit import AuditEvent
from app.models.user import Role, User, UserRole

logger = logging.getLogger(__name__)

MIN_PASSWORD_LENGTH = 12


def bootstrap_chief_account(db: Session) -> bool:
    """
    Create the first Chief Pharmacist from BOOTSTRAP_CHIEF_* settings.

    Does nothing when the settings are unset or when any chief_pharmacist account
    already exists, so it is safe to run on every startup and never overwrites an
    account whose password the chief has already changed.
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
    if db.query(UserRole.id).filter(UserRole.role_id == "chief_pharmacist").first():
        return False
    if db.query(User.id).filter(User.username == username).first():
        logger.error("Bootstrap username %r already exists without chief role; skipping.", username)
        return False
    role = db.query(Role).filter_by(id="chief_pharmacist").first()
    if role is None:
        return False

    user = User(
        username=username,
        email=settings.BOOTSTRAP_CHIEF_EMAIL.strip().lower(),
        full_name=settings.BOOTSTRAP_CHIEF_FULL_NAME.strip() or "Chief Pharmacist",
        hashed_password=hash_password(password),
        is_active=True,
        is_demo=False,
        must_change_password=True,
        roles=[UserRole(role=role)],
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
        )
    )
    db.commit()
    logger.info("Bootstrapped Chief Pharmacist account %r (password change required).", username)
    return True
