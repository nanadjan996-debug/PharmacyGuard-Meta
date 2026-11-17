from datetime import datetime, timedelta, timezone
import hashlib
from typing import Any, Optional
import uuid
import bcrypt
import jwt
from app.config import settings


def hash_password(password: str) -> str:
    """Hash a password using bcrypt."""
    salt = bcrypt.gensalt()
    return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a plain password against a bcrypt hash."""
    return bcrypt.checkpw(plain_password.encode("utf-8"), hashed_password.encode("utf-8"))


def create_access_token(
    subject: str,
    username: Optional[str] = None,
    roles: Optional[list[str]] = None,
    role: Optional[str] = None,
    expires_delta: Optional[timedelta] = None,
) -> str:
    """Create a signed JWT access token containing subject (user_id), username, and trusted server-assigned roles."""
    if expires_delta:
        expire = datetime.now(timezone.utc) + expires_delta
    else:
        expire = datetime.now(timezone.utc) + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    
    role_list = roles or ([role] if role else [])

    to_encode: dict[str, Any] = {
        "sub": subject,
        "username": username or subject,
        "roles": role_list,
        "role": role_list[0] if role_list else "unknown",  # Backwards compatibility
        "exp": expire,
        "iat": datetime.now(timezone.utc),
        "jti": uuid.uuid4().hex,
    }
    return jwt.encode(to_encode, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def decode_access_token(token: str) -> dict[str, Any]:
    """Decode and validate a JWT access token. Raises jwt.PyJWTError on failure."""
    return jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])


def get_token_identifier(token: str, payload: Optional[dict[str, Any]] = None) -> str:
    """
    Extract a unique deterministic identifier for token revocation checking.
    Uses the token's jti claim if present, or SHA-256 hash of the token string.
    """
    if payload and "jti" in payload:
        return str(payload["jti"])
    return hashlib.sha256(token.encode("utf-8")).hexdigest()
