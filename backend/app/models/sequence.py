"""Database-backed atomic sequence counter model for concurrency-safe identifiers."""
from datetime import datetime, timezone
from sqlalchemy import String, Integer, DateTime
from sqlalchemy.orm import Mapped, mapped_column
from app.core.database import Base
from app.core.tenancy import PHARMACY_TABLE
from sqlalchemy import ForeignKey


class SequenceCounter(Base):
    """Atomic sequence counter keyed by prefix (e.g., PT-2026-, DSP-2026-, CC-202611-)."""
    __tablename__ = "id_sequences"

    pharmacy_id: Mapped[str] = mapped_column(
        String(36), ForeignKey(f"{PHARMACY_TABLE}.id", ondelete="CASCADE"), primary_key=True
    )
    prefix: Mapped[str] = mapped_column(String(64), primary_key=True)
    last_value: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

