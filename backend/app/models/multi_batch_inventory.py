"""
Multi-Batch Community Pharmacy Inventory Models.
Provides supplier tracking, medicine catalogue definitions, lot/batch tracking with expiry dates,
and an immutable stock movement audit ledger under Ghana Pharmacy Council & Act 857 standards.
"""
from datetime import datetime, date, timezone
import uuid
from sqlalchemy import String, Integer, DateTime, Date, ForeignKey, Index, Boolean, event
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.core.database import Base
from sqlalchemy import UniqueConstraint
from app.core.tenancy import TenantMixin


class InventorySupplier(TenantMixin, Base):
    """
    Wholesale suppliers and distributors for community pharmacy procurement.
    """
    __tablename__ = "inventory_suppliers"
    __table_args__ = (UniqueConstraint("pharmacy_id", "name", name="uq_suppliers_pharmacy_name"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    name: Mapped[str] = mapped_column(String(150), index=True, nullable=False)
    contact_person: Mapped[str | None] = mapped_column(String(100), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(50), nullable=True)
    email: Mapped[str | None] = mapped_column(String(100), nullable=True)
    address: Mapped[str | None] = mapped_column(String(255), nullable=True)
    payment_terms: Mapped[str | None] = mapped_column(String(100), default="Net 30", nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False
    )

    batches: Mapped[list["InventoryBatch"]] = relationship("InventoryBatch", back_populates="supplier")


class InventoryMedicine(TenantMixin, Base):
    """
    Catalogue definition of pharmaceutical products stocked by the community pharmacy.
    Separates general drug formulation specifications from individual manufacturing lots/batches.
    """
    __tablename__ = "inventory_medicines"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    generic_name: Mapped[str] = mapped_column(String(150), index=True, nullable=False)
    brand_name: Mapped[str | None] = mapped_column(String(150), index=True, nullable=True)
    drug_class: Mapped[str | None] = mapped_column(String(100), nullable=True)
    strength: Mapped[str] = mapped_column(String(50), nullable=False)  # e.g. "20/120mg", "500mg"
    dosage_form: Mapped[str] = mapped_column(String(50), nullable=False)  # Tablet, Suspension, Capsule
    route: Mapped[str] = mapped_column(String(50), default="Oral", nullable=False)
    pack_size: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    stock_unit: Mapped[str] = mapped_column(String(30), default="pack", nullable=False)
    dispensing_unit: Mapped[str] = mapped_column(String(30), default="tablet", nullable=False)
    reorder_threshold: Mapped[int] = mapped_column(Integer, default=10, nullable=False)
    legal_category: Mapped[str] = mapped_column(String(20), default="OTC", nullable=False)  # OTC, P, POM
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    batches: Mapped[list["InventoryBatch"]] = relationship(
        "InventoryBatch", back_populates="medicine", cascade="all, delete-orphan", order_by="InventoryBatch.expiry_date"
    )

    @property
    def display_name(self) -> str:
        brand = f" ({self.brand_name})" if self.brand_name else ""
        return f"{self.generic_name}{brand} {self.strength}"

    @property
    def total_stock_available(self) -> int:
        return sum(b.quantity_remaining for b in self.batches if b.batch_status == "ACTIVE" and b.is_usable)

    @property
    def is_low_stock(self) -> bool:
        return self.total_stock_available <= self.reorder_threshold


class InventoryBatch(TenantMixin, Base):
    """
    Physical lot/batch tracking with manufacturing batch number, expiration date,
    unit acquisition cost, unit selling price, and real-time remaining units.
    """
    __tablename__ = "inventory_batches"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    medicine_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("inventory_medicines.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    supplier_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("inventory_suppliers.id", ondelete="SET NULL"), nullable=True, index=True
    )
    batch_number: Mapped[str] = mapped_column(String(50), nullable=False)
    expiry_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    received_date: Mapped[date] = mapped_column(Date, default=lambda: datetime.now(timezone.utc).date(), nullable=False)
    quantity_received: Mapped[int] = mapped_column(Integer, nullable=False)
    quantity_remaining: Mapped[int] = mapped_column(Integer, nullable=False)
    unit_cost_cents: Mapped[int] = mapped_column(Integer, default=0, nullable=False)  # in pesewas
    unit_selling_price_cents: Mapped[int] = mapped_column(Integer, default=0, nullable=False)  # in pesewas
    storage_location: Mapped[str] = mapped_column(String(100), default="Main Dispensary Shelf", nullable=False)
    batch_status: Mapped[str] = mapped_column(String(30), default="ACTIVE", nullable=False)  # ACTIVE, QUARANTINED, EXPIRED, DEPLETED
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    medicine: Mapped["InventoryMedicine"] = relationship("InventoryMedicine", back_populates="batches")
    supplier: Mapped["InventorySupplier | None"] = relationship("InventorySupplier", back_populates="batches")
    movements: Mapped[list["InventoryMovement"]] = relationship(
        "InventoryMovement", back_populates="batch", cascade="all, delete-orphan", order_by="desc(InventoryMovement.created_at)"
    )
    dispensing_items: Mapped[list["DispensingItem"]] = relationship("DispensingItem", back_populates="batch")

    __table_args__ = (
        Index("ix_inventory_batches_med_expiry", "medicine_id", "expiry_date"),
        Index("ix_inventory_batches_status", "batch_status"),
    )

    @property
    def is_expired(self) -> bool:
        return self.expiry_date < datetime.now(timezone.utc).date()

    @property
    def is_near_expiry(self) -> bool:
        """Returns True if batch expires within 90 days and is not yet expired."""
        today = datetime.now(timezone.utc).date()
        days_left = (self.expiry_date - today).days
        return 0 <= days_left <= 90

    @property
    def days_to_expiry(self) -> int:
        today = datetime.now(timezone.utc).date()
        return (self.expiry_date - today).days

    @property
    def is_usable(self) -> bool:
        return self.batch_status == "ACTIVE" and not self.is_expired and self.quantity_remaining > 0


class InventoryMovement(TenantMixin, Base):
    """
    Immutable ledger of all stock additions, deductions, adjustments, and returns.
    Enforces complete auditability under statutory pharmacy regulations.
    """
    __tablename__ = "inventory_movements"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    batch_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("inventory_batches.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    actor_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    actor_name: Mapped[str] = mapped_column(String(100), nullable=False)
    actor_role: Mapped[str] = mapped_column(String(50), nullable=False)
    movement_type: Mapped[str] = mapped_column(
        String(50), nullable=False
    )  # OPENING_STOCK, SUPPLIER_RECEIPT, DISPENSING_DEDUCTION, CUSTOMER_RETURN, SUPPLIER_RETURN, DAMAGED_EXPIRED, PHYSICAL_COUNT_ADJUSTMENT, REVERSAL
    quantity_delta: Mapped[int] = mapped_column(Integer, nullable=False)  # Positive for addition, negative for deduction
    quantity_after: Mapped[int] = mapped_column(Integer, nullable=False)
    reference_type: Mapped[str | None] = mapped_column(String(50), nullable=True)  # CONSULTATION, PRESCRIPTION_SCAN, RECEIPT, ADJUSTMENT
    reference_id: Mapped[str | None] = mapped_column(String(50), nullable=True)
    reason: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False
    )

    batch: Mapped["InventoryBatch"] = relationship("InventoryBatch", back_populates="movements")


# Immutability ORM listeners for stock movements
@event.listens_for(InventoryMovement, "before_update")
def prevent_movement_update(mapper, connection, target):
    raise PermissionError("Inventory stock movements are immutable historical audit records and cannot be updated.")


@event.listens_for(InventoryMovement, "before_delete")
def prevent_movement_delete(mapper, connection, target):
    raise PermissionError("Inventory stock movements are immutable historical audit records and cannot be deleted.")
