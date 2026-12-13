"""
Pydantic Schemas for Connected Dispensing, FEFO Batch Allocations, and Handover Transactions.
"""
from datetime import datetime, date
from typing import Optional, Literal
from pydantic import BaseModel, Field, ConfigDict


class FEFOBatchAllocationItem(BaseModel):
    batch_id: str
    batch_number: str
    expiry_date: date
    quantity_available_in_batch: int
    quantity_allocated: int
    unit_selling_price_cents: int
    storage_location: str


class FEFOAllocationResponse(BaseModel):
    medicine_name: str
    requested_quantity: int
    allocated_quantity: int
    is_fully_allocated: bool
    allocations: list[FEFOBatchAllocationItem]


class DispensingItemPayload(BaseModel):
    batch_id: str
    medicine_name: str
    dosage_form: str = "Tablet"
    quantity_authorized: int = Field(..., ge=1)
    quantity_dispensed: int = Field(..., ge=1)
    unit_price_cents: int = Field(0, ge=0)
    instructions: Optional[str] = None


class DispensingItemResponse(BaseModel):
    id: str
    batch_id: str
    batch_number: str
    expiry_date: date
    medicine_name: str
    dosage_form: str
    quantity_authorized: int
    quantity_dispensed: int
    unit_price_cents: int
    instructions: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)


class DispensingCompletionRequest(BaseModel):
    items: list[DispensingItemPayload] = Field(..., min_length=1)
    prescription_directions_confirmed: bool = False
    counseling_notes: Optional[str] = Field(None, max_length=1000)
    payment_status: Literal["PAID", "PENDING", "EXEMPT"] = "PAID"


class DispensingReturnItemRequest(BaseModel):
    dispensing_item_id: str
    quantity_returned: int = Field(..., ge=1)


class DispensingReturnRequest(BaseModel):
    idempotency_key: str = Field(..., min_length=16, max_length=80)
    reason: str = Field(..., min_length=5, max_length=1000)
    items: list[DispensingReturnItemRequest] = Field(..., min_length=1)


class DispensingReturnItemResponse(BaseModel):
    dispensing_item_id: str
    quantity_returned: int
    disposition: Literal["QUARANTINED", "RESTOCKED"]


class DispensingReturnResponse(BaseModel):
    id: str
    transaction_id: str
    reason: str
    policy_at_return: Literal["QUARANTINE", "RESTOCK_IF_UNEXPIRED"]
    is_reversal: bool
    items: list[DispensingReturnItemResponse]
    created_at: datetime


class DispensingTransactionResponse(BaseModel):
    id: str
    transaction_number: str
    patient_id: Optional[str] = None
    patient_name: str
    consultation_id: Optional[str] = None
    prescription_scan_id: Optional[str] = None
    status: str
    authorized_by_name: str
    supervising_pharmacist_pin: str
    authorized_at: datetime
    dispensed_by_name: Optional[str] = None
    dispensed_at: Optional[datetime] = None
    total_amount_cents: int
    payment_status: str
    counseling_notes: Optional[str] = None
    items: list[DispensingItemResponse] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class DispensingListItem(BaseModel):
    id: str
    transaction_number: str
    patient_name: str
    status: str
    items_count: int
    total_amount_cents: int
    authorized_by_name: str
    dispensed_by_name: Optional[str] = None
    authorized_at: datetime
    dispensed_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)
