"""Pydantic schemas for Operating Pharmacy Profile."""
from typing import Optional, Literal
from pydantic import BaseModel, ConfigDict


class PharmacyProfileResponse(BaseModel):
    id: str
    name: str
    license_number: str
    superintendent_pharmacist_name: str
    superintendent_pharmacist_pin: str
    phone: str
    email: str
    address: str
    locality: str
    is_active: bool = True
    customer_return_policy: Literal["QUARANTINE", "RESTOCK_IF_UNEXPIRED"] = "QUARANTINE"

    model_config = ConfigDict(from_attributes=True)


class PharmacyProfileUpdate(BaseModel):
    name: Optional[str] = None
    license_number: Optional[str] = None
    superintendent_pharmacist_name: Optional[str] = None
    superintendent_pharmacist_pin: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[str] = None
    address: Optional[str] = None
    locality: Optional[str] = None
    customer_return_policy: Optional[Literal["QUARANTINE", "RESTOCK_IF_UNEXPIRED"]] = None


class PharmacyBrandingResponse(BaseModel):
    name: str
