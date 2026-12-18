"""Per-pharmacy record of every AI request, for usage reporting and billing."""
from datetime import datetime, timezone
import uuid

from sqlalchemy import DateTime, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.tenancy import TenantMixin


class AiUsageEvent(TenantMixin, Base):
    """One AI provider call. Holds token counts only, never prompt or patient content."""

    __tablename__ = "ai_usage_events"
    __table_args__ = (Index("ix_ai_usage_events_pharmacy_created", "pharmacy_id", "created_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False, index=True
    )
    feature: Mapped[str] = mapped_column(String(60), nullable=False)
    provider: Mapped[str] = mapped_column(String(30), nullable=False)
    model_id: Mapped[str] = mapped_column(String(120), nullable=False)
    ai_status: Mapped[str] = mapped_column(String(30), nullable=False)
    input_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    actor_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
