"""
RevokedToken model for persistent JWT invalidation upon user logout.
"""
from datetime import datetime, timezone
from sqlalchemy import Column, String, DateTime, Index
from app.core.database import Base


class RevokedToken(Base):
    __tablename__ = "revoked_tokens"

    token_jti = Column(String(64), primary_key=True)
    revoked_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    expires_at = Column(DateTime, nullable=False)

    __table_args__ = (
        Index("idx_revoked_tokens_expires", "expires_at"),
    )

