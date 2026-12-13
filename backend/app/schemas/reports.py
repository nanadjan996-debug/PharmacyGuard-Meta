from datetime import date
from pydantic import BaseModel


class CountBreakdown(BaseModel):
    total: int
    counts: dict[str, int]


class OperationsReportResponse(BaseModel):
    start_date: date
    end_date: date
    consultations: CountBreakdown
    prescription_scans: CountBreakdown
    legacy_prescriptions: CountBreakdown
    referrals: int
    dispensing: CountBreakdown
    completed_dispensing_transactions: int
    units_dispensed: int
    customer_returns: CountBreakdown
    returned_units: int
    return_dispositions: dict[str, int]
    inventory_movements: CountBreakdown
    inventory_quantity_delta_by_type: dict[str, int]
    pharmacist_reviews: CountBreakdown
    audit_events: CountBreakdown
