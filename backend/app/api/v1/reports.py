from datetime import date, datetime, time, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.api.deps import require_chief_pharmacist
from app.core.database import get_db
from app.models import (
    AuditEvent,
    CommunityConsultation,
    CommunityPrescriptionScan,
    DispensingItem,
    DispensingReturn,
    DispensingReturnItem,
    DispensingTransaction,
    InventoryMovement,
    PharmacistReview,
    Prescription,
    User,
)
from app.schemas.reports import CountBreakdown, OperationsReportResponse

router = APIRouter(prefix="/reports", tags=["Operational Reports"])


def _counts_by(
    db: Session,
    timestamp_column,
    group_column,
    start_at: datetime,
    end_at: datetime,
) -> dict[str, int]:
    rows = (
        db.query(group_column, func.count())
        .filter(timestamp_column >= start_at, timestamp_column < end_at)
        .group_by(group_column)
        .all()
    )
    return {str("UNKNOWN" if value is None else value): int(count) for value, count in rows}


def _count_total(counts: dict[str, int]) -> int:
    return sum(counts.values())


@router.get("/operations", response_model=OperationsReportResponse)
def get_operations_report(
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    current_user: User = Depends(require_chief_pharmacist),
    db: Session = Depends(get_db),
) -> OperationsReportResponse:
    """Return bounded, aggregate-only pharmacy activity for the selected date range."""
    today = datetime.now(timezone.utc).date()
    report_end = end_date or today
    report_start = start_date or report_end - timedelta(days=29)

    if report_end > today:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="end_date cannot be in the future",
        )
    if report_start > report_end:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="start_date must be on or before end_date",
        )
    if (report_end - report_start).days >= 366:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Date range cannot exceed 366 inclusive days",
        )

    start_at = datetime.combine(report_start, time.min, tzinfo=timezone.utc)
    end_at = datetime.combine(report_end + timedelta(days=1), time.min, tzinfo=timezone.utc)

    consultation_counts = _counts_by(
        db, CommunityConsultation.created_at, CommunityConsultation.status, start_at, end_at
    )
    scan_counts = _counts_by(
        db, CommunityPrescriptionScan.created_at, CommunityPrescriptionScan.status, start_at, end_at
    )
    prescription_counts = _counts_by(
        db, Prescription.created_at, Prescription.status, start_at, end_at
    )
    dispensing_counts = _counts_by(
        db, DispensingTransaction.created_at, DispensingTransaction.status, start_at, end_at
    )
    return_rows = (
        db.query(DispensingReturn.is_reversal, func.count(DispensingReturn.id))
        .filter(DispensingReturn.created_at >= start_at, DispensingReturn.created_at < end_at)
        .group_by(DispensingReturn.is_reversal)
        .all()
    )
    return_counts = {
        ("reversal" if is_reversal else "customer_return"): int(count)
        for is_reversal, count in return_rows
    }
    movement_counts = _counts_by(
        db, InventoryMovement.created_at, InventoryMovement.movement_type, start_at, end_at
    )
    review_counts = _counts_by(
        db, PharmacistReview.created_at, PharmacistReview.action, start_at, end_at
    )
    audit_counts = _counts_by(db, AuditEvent.timestamp, AuditEvent.action, start_at, end_at)

    completed_dispensing = int(
        db.query(func.count(DispensingTransaction.id))
        .filter(
            DispensingTransaction.dispensed_at >= start_at,
            DispensingTransaction.dispensed_at < end_at,
        )
        .scalar()
        or 0
    )
    units_dispensed = int(
        db.query(func.coalesce(func.sum(DispensingItem.quantity_dispensed), 0))
        .join(DispensingTransaction)
        .filter(
            DispensingTransaction.dispensed_at >= start_at,
            DispensingTransaction.dispensed_at < end_at,
        )
        .scalar()
        or 0
    )
    returned_units = int(
        db.query(func.coalesce(func.sum(DispensingReturnItem.quantity_returned), 0))
        .join(DispensingReturn)
        .filter(DispensingReturn.created_at >= start_at, DispensingReturn.created_at < end_at)
        .scalar()
        or 0
    )
    disposition_rows = (
        db.query(DispensingReturnItem.disposition, func.sum(DispensingReturnItem.quantity_returned))
        .join(DispensingReturn)
        .filter(DispensingReturn.created_at >= start_at, DispensingReturn.created_at < end_at)
        .group_by(DispensingReturnItem.disposition)
        .all()
    )
    return_dispositions = {
        str(disposition or "UNKNOWN"): int(quantity or 0)
        for disposition, quantity in disposition_rows
    }
    movement_quantity_rows = (
        db.query(InventoryMovement.movement_type, func.sum(InventoryMovement.quantity_delta))
        .filter(InventoryMovement.created_at >= start_at, InventoryMovement.created_at < end_at)
        .group_by(InventoryMovement.movement_type)
        .all()
    )
    movement_quantity_delta = {
        str(movement_type or "UNKNOWN"): int(quantity or 0)
        for movement_type, quantity in movement_quantity_rows
    }
    referral_count = int(
        db.query(func.count(CommunityConsultation.id))
        .filter(
            CommunityConsultation.created_at >= start_at,
            CommunityConsultation.created_at < end_at,
            CommunityConsultation.referral_triggered.is_(True),
        )
        .scalar()
        or 0
    )

    return OperationsReportResponse(
        start_date=report_start,
        end_date=report_end,
        consultations=CountBreakdown(total=_count_total(consultation_counts), counts=consultation_counts),
        prescription_scans=CountBreakdown(total=_count_total(scan_counts), counts=scan_counts),
        legacy_prescriptions=CountBreakdown(total=_count_total(prescription_counts), counts=prescription_counts),
        dispensing=CountBreakdown(total=_count_total(dispensing_counts), counts=dispensing_counts),
        completed_dispensing_transactions=completed_dispensing,
        units_dispensed=units_dispensed,
        customer_returns=CountBreakdown(total=_count_total(return_counts), counts=return_counts),
        referrals=referral_count,
        returned_units=returned_units,
        return_dispositions=return_dispositions,
        inventory_movements=CountBreakdown(total=_count_total(movement_counts), counts=movement_counts),
        inventory_quantity_delta_by_type=movement_quantity_delta,
        pharmacist_reviews=CountBreakdown(total=_count_total(review_counts), counts=review_counts),
        audit_events=CountBreakdown(total=_count_total(audit_counts), counts=audit_counts),
    )
