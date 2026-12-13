"""
Pydantic Schemas for Multi-Batch Community Inventory, Receipts, Adjustments, and Audited Movements.
"""
from datetime import datetime, date
from typing import Optional, Literal
from pydantic import BaseModel, Field, ConfigDict


class SupplierCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=150)
    contact_person: Optional[str] = Field(None, max_length=100)
    phone: Optional[str] = Field(None, max_length=50)
    email: Optional[str] = Field(None, max_length=100)
    address: Optional[str] = Field(None, max_length=255)
    payment_terms: Optional[str] = Field("Net 30", max_length=100)


class SupplierResponse(BaseModel):
    id: str
    name: str
    contact_person: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[str] = None
    address: Optional[str] = None
    payment_terms: Optional[str] = None
    is_active: bool
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class MedicineCreate(BaseModel):
    generic_name: str = Field(..., min_length=1, max_length=150)
    brand_name: Optional[str] = Field(None, max_length=150)
    drug_class: Optional[str] = Field(None, max_length=100)
    strength: str = Field(..., min_length=1, max_length=50)
    dosage_form: str = Field(..., min_length=1, max_length=50)
    route: str = Field("Oral", max_length=50)
    pack_size: int = Field(1, ge=1)
    stock_unit: str = Field("pack", max_length=30)
    dispensing_unit: str = Field("tablet", max_length=30)
    reorder_threshold: int = Field(10, ge=0)
    legal_category: Literal["OTC", "P", "POM"] = "OTC"


class MedicineUpdate(BaseModel):
    generic_name: Optional[str] = Field(None, min_length=1, max_length=150)
    brand_name: Optional[str] = Field(None, max_length=150)
    drug_class: Optional[str] = Field(None, max_length=100)
    strength: Optional[str] = Field(None, min_length=1, max_length=50)
    dosage_form: Optional[str] = Field(None, min_length=1, max_length=50)
    reorder_threshold: Optional[int] = Field(None, ge=0)
    legal_category: Optional[Literal["OTC", "P", "POM"]] = None
    is_active: Optional[bool] = None


class BatchListItem(BaseModel):
    id: str
    medicine_id: str
    supplier_id: Optional[str] = None
    supplier_name: Optional[str] = None
    batch_number: str
    expiry_date: date
    received_date: date
    quantity_received: int
    quantity_remaining: int
    unit_cost_cents: int
    unit_selling_price_cents: int
    storage_location: str
    batch_status: str
    is_expired: bool
    is_near_expiry: bool
    days_to_expiry: int
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class MedicineListItem(BaseModel):
    id: str
    generic_name: str
    brand_name: Optional[str] = None
    display_name: str
    drug_class: Optional[str] = None
    strength: str
    dosage_form: str
    dispensing_unit: str
    legal_category: str
    reorder_threshold: int
    total_stock_available: int
    is_low_stock: bool
    active_batches_count: int
    nearest_expiry_date: Optional[date] = None
    is_active: bool

    model_config = ConfigDict(from_attributes=True)


class MedicineDetailResponse(BaseModel):
    id: str
    generic_name: str
    brand_name: Optional[str] = None
    display_name: str
    drug_class: Optional[str] = None
    strength: str
    dosage_form: str
    route: str
    pack_size: int
    stock_unit: str
    dispensing_unit: str
    reorder_threshold: int
    legal_category: str
    total_stock_available: int
    is_low_stock: bool
    is_active: bool
    created_at: datetime
    updated_at: datetime
    batches: list[BatchListItem] = Field(default_factory=list)

    model_config = ConfigDict(from_attributes=True)


class StockReceiptCreate(BaseModel):
    medicine_id: str
    supplier_id: Optional[str] = None
    batch_number: str = Field(..., min_length=1, max_length=50)
    expiry_date: date
    quantity_received: int = Field(..., ge=1)
    unit_cost_cents: int = Field(0, ge=0)
    unit_selling_price_cents: int = Field(0, ge=0)
    storage_location: str = Field("Main Dispensary Shelf", max_length=100)
    invoice_or_reference_number: Optional[str] = Field(None, max_length=50)
    notes: Optional[str] = Field(None, max_length=255)


class StockReceiptResponse(BaseModel):
    batch: BatchListItem
    movement_id: str
    reconciled_total_stock: int
    status: str = "SUCCESS"


class StockAdjustmentCreate(BaseModel):
    batch_id: str
    adjustment_type: Literal[
        "PHYSICAL_COUNT_ADJUSTMENT",
        "DAMAGED_EXPIRED",
        "CUSTOMER_RETURN",
        "SUPPLIER_RETURN",
    ]
    quantity_delta: int = Field(..., description="Positive for addition, negative for deduction")
    reason: str = Field(..., min_length=4, max_length=255, description="Mandatory audited clinical/stock reason")


class StockAdjustmentResponse(BaseModel):
    batch_id: str
    movement_id: str
    quantity_delta: int
    quantity_after: int
    reason: str
    status: str = "SUCCESS"


class MovementListItemResponse(BaseModel):
    id: str
    batch_id: str
    batch_number: str
    medicine_name: str
    actor_name: str
    actor_role: str
    movement_type: str
    quantity_delta: int
    quantity_after: int
    reference_type: Optional[str] = None
    reference_id: Optional[str] = None
    reason: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class InventoryAlertsSummaryResponse(BaseModel):
    low_stock_medicines: list[MedicineListItem]
    expired_batches: list[BatchListItem]
    near_expiry_batches: list[BatchListItem]  # Expiring within 90 days
    total_low_stock_count: int
    total_expired_count: int
    total_near_expiry_count: int
