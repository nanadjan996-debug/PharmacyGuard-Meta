"""
Connected Community Pharmacy Dispensing Models.
Provides atomic dispensing transaction tracking, First-Expiry-First-Out (FEFO) batch allocation,
and automated inventory decrement under Ghana Health Service & Pharmacy Council Act 857 rules.
"""
from datetime import datetime, timezone
import uuid
from sqlalchemy import String, Integer, DateTime, ForeignKey, Text, Boolean, Index, text
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.core.database import Base
from sqlalchemy import UniqueConstraint
from app.core.tenancy import TenantMixin


class DispensingTransaction(TenantMixin, Base):
    """
    Physical dispensing encounter linked to an approved clinical consultation or verified prescription scan.
    Deducts stock atomically upon transition to DISPENSED.
    """
    __tablename__ = "dispensing_transactions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    transaction_number: Mapped[str] = mapped_column(String(50), index=True, nullable=False)
    patient_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("patients.id", ondelete="SET NULL"), nullable=True, index=True
    )
    patient_name: Mapped[str] = mapped_column(String(100), nullable=False)
    consultation_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("community_consultations.id", ondelete="SET NULL"), nullable=True, index=True
    )
    prescription_scan_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("community_prescription_scans.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[str] = mapped_column(
        String(40), default="APPROVED_FOR_DISPENSING", nullable=False, index=True
    )  # APPROVED_FOR_DISPENSING, PARTIALLY_DISPENSED, DISPENSED, CANCELLED, REVERSED
    authorized_by_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    authorized_by_name: Mapped[str] = mapped_column(String(100), nullable=False)
    supervising_pharmacist_pin: Mapped[str] = mapped_column(String(50), nullable=False)  # Mandatory statutory PIN under Act 857
    authorized_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False
    )
    dispensed_by_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    dispensed_by_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    dispensed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    total_amount_cents: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    payment_status: Mapped[str] = mapped_column(String(30), default="PAID", nullable=False)  # PAID, PENDING, EXEMPT
    counseling_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    items: Mapped[list["DispensingItem"]] = relationship(
        "DispensingItem", back_populates="transaction", cascade="all, delete-orphan"
    )
    consultation: Mapped["CommunityConsultation | None"] = relationship(
        "CommunityConsultation", back_populates="dispensing_transactions", foreign_keys=[consultation_id]
    )
    patient: Mapped["Patient | None"] = relationship("Patient", foreign_keys=[patient_id])
    returns: Mapped[list["DispensingReturn"]] = relationship(
        "DispensingReturn", back_populates="transaction", cascade="all, delete-orphan"
    )

    __table_args__ = (
        UniqueConstraint("pharmacy_id", "transaction_number", name="uq_dispensing_pharmacy_number"),
        Index(
            "uq_dispensing_transactions_scan_id",
            "prescription_scan_id",
            unique=True,
            postgresql_where=text("prescription_scan_id IS NOT NULL"),
            sqlite_where=text("prescription_scan_id IS NOT NULL"),
        ),
    )


class DispensingItem(TenantMixin, Base):
    """
    Individual medication item in a dispensing encounter, allocated to a specific inventory batch.
    """
    __tablename__ = "dispensing_items"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    dispensing_transaction_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("dispensing_transactions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    batch_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("inventory_batches.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    medicine_name: Mapped[str] = mapped_column(String(150), nullable=False)
    dosage_form: Mapped[str] = mapped_column(String(50), default="Tablet", nullable=False)
    quantity_authorized: Mapped[int] = mapped_column(Integer, nullable=False)
    quantity_dispensed: Mapped[int] = mapped_column(Integer, nullable=False)
    unit_price_cents: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    instructions: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False
    )

    transaction: Mapped["DispensingTransaction"] = relationship("DispensingTransaction", back_populates="items")
    batch: Mapped["InventoryBatch"] = relationship("InventoryBatch", back_populates="dispensing_items")


class DispensingReturn(TenantMixin, Base):
    """Audited customer-return or full-reversal event; returned products are dispositioned explicitly."""
    __tablename__ = "dispensing_returns"
    __table_args__ = (UniqueConstraint("pharmacy_id", "idempotency_key", name="uq_returns_pharmacy_idempotency"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    dispensing_transaction_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("dispensing_transactions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    idempotency_key: Mapped[str] = mapped_column(String(80), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    policy_at_return: Mapped[str] = mapped_column(String(30), nullable=False)
    is_reversal: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    actor_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id", ondelete="SET NULL"))
    actor_name: Mapped[str] = mapped_column(String(100), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False
    )

    transaction: Mapped["DispensingTransaction"] = relationship("DispensingTransaction", back_populates="returns")
    items: Mapped[list["DispensingReturnItem"]] = relationship(
        "DispensingReturnItem", back_populates="dispensing_return", cascade="all, delete-orphan"
    )


class DispensingReturnItem(TenantMixin, Base):
    """Quantity returned from a dispensed line and its final inventory disposition."""
    __tablename__ = "dispensing_return_items"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    dispensing_return_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("dispensing_returns.id", ondelete="CASCADE"), nullable=False, index=True
    )
    dispensing_item_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("dispensing_items.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    quantity_returned: Mapped[int] = mapped_column(Integer, nullable=False)
    disposition: Mapped[str] = mapped_column(String(20), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False
    )

    dispensing_return: Mapped["DispensingReturn"] = relationship("DispensingReturn", back_populates="items")
