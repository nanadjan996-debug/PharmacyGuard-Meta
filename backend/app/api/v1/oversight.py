"""Chief Pharmacist oversight endpoints: escalations, override ledger, inventory adjustments, and audit log."""
import json
import logging
from datetime import datetime, timezone

logger = logging.getLogger(__name__)
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import case, func
from sqlalchemy.orm import Session, joinedload
from app.api.deps import get_db, require_chief_pharmacist
from app.models.user import User
from app.models.prescription import Prescription
from app.models.review import PharmacistReview, ReviewFinding, EscalationResolution
from app.models.inventory import InventoryItem, InventoryTransaction
from app.models.audit import AuditEvent
from app.schemas.review import (
    EscalationResolutionRequest,
    EscalationResolutionResponse,
    EscalationQueueItemResponse,
)
from app.schemas.inventory import (
    InventoryAdjustmentRequest,
    InventorySummaryResponse,
    InventoryExceptionItem,
    ChiefOversightDashboardResponse,
)

router = APIRouter(prefix="/oversight", tags=["Chief Pharmacist Oversight"])


@router.get("/escalations", response_model=list[EscalationQueueItemResponse])
def get_escalated_cases(
    current_user: User = Depends(require_chief_pharmacist),
    db: Session = Depends(get_db),
) -> list[EscalationQueueItemResponse]:
    """
    Retrieve all escalated prescriptions awaiting Chief Pharmacist resolution.
    Strictly protected: Chief Pharmacist ONLY. Staff Pharmacists and Students receive 403 Forbidden.
    """
    escalations = (
        db.query(EscalationResolution)
        .filter(EscalationResolution.resolved_at.is_(None))
        .order_by(EscalationResolution.created_at.asc())
        .all()
    )
    results = []
    for esc in escalations:
        rx = esc.prescription
        has_high_sev = any(f.severity == "HIGH" for f in rx.findings)
        results.append(
            EscalationQueueItemResponse(
                escalation_id=esc.id,
                prescription_id=rx.id,
                prescription_number=rx.prescription_number,
                patient_id=rx.patient_id,
                patient_name=f"{rx.patient.first_name} {rx.patient.last_name}",
                patient_mrn=rx.patient.mrn,
                prescriber_name=rx.prescriber_name,
                prescriber_department=rx.prescriber_department,
                escalated_by_id=esc.escalated_by_id,
                escalated_by_name=esc.escalated_by.full_name,
                escalation_reason=esc.escalation_reason,
                scenario_key=rx.scenario_key,
                created_at=esc.created_at,
                findings_count=len(rx.findings),
                has_high_severity_finding=has_high_sev,
            )
        )
    return results


@router.post("/escalations/{prescription_id}/resolve", response_model=EscalationResolutionResponse)
def resolve_escalated_case(
    prescription_id: str,
    resolution_data: EscalationResolutionRequest,
    current_user: User = Depends(require_chief_pharmacist),
    db: Session = Depends(get_db),
) -> EscalationResolutionResponse:
    """
    Resolve an escalated case. Chief Pharmacist ONLY.
    
    Workflow & Operational Invariants:
    1. Chief Pharmacist ONLY: Staff Pharmacists and Pharmacy Students receive 403 Forbidden.
    2. Concurrency & Double-Resolution Guard: An escalation cannot be resolved twice through repeated
       or concurrent requests. Enforced via atomic database-level conditional update; concurrent
       attempts return HTTP 409 Conflict.
    3. Workflow State Transition: Only prescriptions in 'escalated' status can be resolved.
       - APPROVED_BY_CHIEF -> prescription status becomes 'reviewed' (approved for dispensing as written).
       - APPROVED_AFTER_CLARIFICATION -> prescription status becomes 'reviewed' (approved following prescriber
         clarification documented in resolution_notes; electronic prescription entity itself is not altered).
       - REJECTED_RETURNED_TO_PRESCRIBER -> prescription status becomes 'resolved' (closed/rejected without dispensing).
    4. Mandatory Clinical Rationale: Documented rationale in resolution_notes is strictly required,
       especially when approving cases involving HIGH-severity clinical findings.
    5. Audited Action: Appends ESCALATION_RESOLVED audit event recording actor, action, and timestamps.
    6. Transactional Integrity: All changes commit atomically or roll back cleanly on error.
    """
    # 1. Lookup the escalation record for this prescription
    escalation = (
        db.query(EscalationResolution)
        .filter_by(prescription_id=prescription_id)
        .order_by(EscalationResolution.created_at.desc())
        .first()
    )
    if not escalation:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No escalation record found for prescription {prescription_id}",
        )

    # 2. Sequential duplicate rejection check
    if escalation.resolved_at is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Escalation for prescription {prescription_id} has already been resolved "
                f"on {escalation.resolved_at.isoformat()} with action '{escalation.resolution_action}' "
                f"and cannot be resolved again."
            ),
        )

    rx = escalation.prescription
    if rx.status != "escalated":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Prescription {rx.prescription_number} is in status '{rx.status}', not 'escalated'.",
        )

    # 3. Server-side validation of mandatory clinical rationale
    trimmed_notes = resolution_data.resolution_notes.strip() if resolution_data.resolution_notes else ""
    if not trimmed_notes:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Resolution notes cannot be blank or whitespace-only.",
        )

    # Explicit DB query inspecting HIGH-severity findings attached to this prescription.
    # This explicitly includes findings snapshotted to prior reviews/escalations (where review_id is NOT NULL),
    # ensuring rationale is strictly required regardless of whether findings were already attached to an escalation review.
    has_high_severity = (
        db.query(ReviewFinding)
        .filter(
            ReviewFinding.prescription_id == rx.id,
            ReviewFinding.severity == "HIGH",
        )
        .first()
        is not None
    )

    if has_high_severity and resolution_data.resolution_action in ("APPROVED_BY_CHIEF", "APPROVED_AFTER_CLARIFICATION"):
        if not trimmed_notes:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Documented clinical rationale is mandatory when Chief Pharmacist approves an escalated case with high-severity clinical findings.",
            )

    # 4. Coherent prescription status transition
    if resolution_data.resolution_action in ("APPROVED_BY_CHIEF", "APPROVED_AFTER_CLARIFICATION"):
        target_rx_status = "reviewed"
    elif resolution_data.resolution_action == "REJECTED_RETURNED_TO_PRESCRIBER":
        target_rx_status = "resolved"
    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unknown escalation resolution action: {resolution_data.resolution_action}",
        )

    now = datetime.now(timezone.utc)
    try:
        # 5. Atomic conditional update of escalation record:
        # Guarantees concurrency safety across simultaneous requests.
        # Exactly one transaction can update the row where resolved_at is NULL.
        rows_updated = (
            db.query(EscalationResolution)
            .filter(
                EscalationResolution.id == escalation.id,
                EscalationResolution.resolved_at.is_(None),
            )
            .update(
                {
                    "resolved_by_id": current_user.id,
                    "resolution_action": resolution_data.resolution_action,
                    "resolution_notes": trimmed_notes,
                    "resolved_at": now,
                },
                synchronize_session="fetch",
            )
        )

        if rows_updated == 0:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Conflict: Escalation for prescription {prescription_id} has already been resolved "
                    f"or was resolved concurrently by another request."
                ),
            )

        # 6. Atomic conditional update of prescription status:
        # Only updates if prescription is currently in 'escalated' status.
        rx_rows_updated = (
            db.query(Prescription)
            .filter(
                Prescription.id == rx.id,
                Prescription.status == "escalated",
            )
            .update(
                {
                    "status": target_rx_status,
                    "updated_at": now,
                },
                synchronize_session="fetch",
            )
        )

        if rx_rows_updated == 0:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Conflict: Prescription {rx.prescription_number} is no longer in 'escalated' status "
                    f"and cannot be resolved."
                ),
            )

        # 7. Record append-only audit event
        audit_event = AuditEvent(
            actor_id=current_user.id,
            actor_username=current_user.username,
            actor_role="chief_pharmacist",
            action="ESCALATION_RESOLVED",
            entity_type="Prescription",
            entity_id=rx.id,
            details=json.dumps({
                "prescription_number": rx.prescription_number,
                "escalation_id": escalation.id,
                "resolution_action": resolution_data.resolution_action,
                "resolution_notes": trimmed_notes,
                "resolved_by": current_user.username,
                "new_status": target_rx_status,
            }),
        )
        db.add(audit_event)
        db.commit()
    except HTTPException:
        db.rollback()
        raise
    except Exception as exc:
        db.rollback()
        logger.error("Escalation resolution database transaction failed: %s", str(exc), exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Database transaction failed during escalation resolution. Please try again.",
        )

    return EscalationResolutionResponse(
        status="success",
        prescription_id=rx.id,
        prescription_number=rx.prescription_number,
        escalation_id=escalation.id,
        resolution_action=resolution_data.resolution_action,
        prescription_status=target_rx_status,
        resolved_at=now,
        resolved_by=current_user.username,
    )


@router.get("/override-ledger")
def get_override_ledger(
    current_user: User = Depends(require_chief_pharmacist),
    db: Session = Depends(get_db),
):
    """
    Retrieve audit ledger of all staff pharmacist overrides with written clinical rationales.
    Chief Pharmacist ONLY.
    """
    overrides = (
        db.query(PharmacistReview)
        .filter_by(action="OVERRIDE")
        .order_by(PharmacistReview.created_at.desc())
        .all()
    )
    results = []
    for ov in overrides:
        results.append({
            "review_id": ov.id,
            "prescription_number": ov.prescription.prescription_number,
            "patient_name": f"{ov.prescription.patient.first_name} {ov.prescription.patient.last_name}",
            "reviewer_name": ov.reviewer.full_name,
            "override_rationale": ov.override_rationale,
            "notes": ov.notes,
            "created_at": ov.created_at,
        })
    return results


@router.post("/inventory/adjust")
def adjust_inventory_quantity(
    adjustment: InventoryAdjustmentRequest,
    current_user: User = Depends(require_chief_pharmacist),
    db: Session = Depends(get_db),
):
    """
    Adjust simulated stock levels with mandatory audited rationale and actor attribution.
    Chief Pharmacist ONLY. Students and Staff Pharmacists receive 403 Forbidden.
    """
    item = db.query(InventoryItem).filter_by(id=adjustment.inventory_item_id).first()
    if not item:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Inventory item {adjustment.inventory_item_id} not found",
        )

    new_quantity = item.quantity_on_hand + adjustment.quantity_delta
    if new_quantity < 0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Adjustment delta {adjustment.quantity_delta} would result in negative inventory ({new_quantity}).",
        )

    item.quantity_on_hand = new_quantity
    item.last_updated = datetime.now(timezone.utc)

    # Record inventory transaction
    txn = InventoryTransaction(
        inventory_item_id=item.id,
        actor_id=current_user.id,
        transaction_type="ADJUSTMENT",
        quantity_delta=adjustment.quantity_delta,
        quantity_after=new_quantity,
        reason=adjustment.reason.strip(),
    )
    db.add(txn)

    # Record append-only audit event
    audit_event = AuditEvent(
        actor_id=current_user.id,
        actor_username=current_user.username,
        actor_role="chief_pharmacist",
        action="INVENTORY_ADJUSTED",
        entity_type="InventoryItem",
        entity_id=item.id,
        details=json.dumps({
            "medication_id": item.medication_id,
            "quantity_delta": adjustment.quantity_delta,
            "new_quantity": new_quantity,
            "reason": adjustment.reason,
        }),
    )
    db.add(audit_event)
    db.commit()

    return {
        "status": "success",
        "inventory_item_id": item.id,
        "medication_id": item.medication_id,
        "quantity_on_hand": item.quantity_on_hand,
        "is_low_stock": item.is_low_stock,
    }


@router.get("/audit-log")
def get_audit_log(
    limit: int = Query(default=50, ge=1, le=200),
    current_user: User = Depends(require_chief_pharmacist),
    db: Session = Depends(get_db),
):
    """
    View append-only audit event log. Chief Pharmacist ONLY.
    """
    events = (
        db.query(AuditEvent)
        .order_by(AuditEvent.timestamp.desc())
        .limit(limit)
        .all()
    )
    return [
        {
            "id": e.id,
            "timestamp": e.timestamp,
            "actor_username": e.actor_username,
            "actor_role": e.actor_role,
            "action": e.action,
            "entity_type": e.entity_type,
            "entity_id": e.entity_id,
            "details": _parse_audit_details(e.details),
            "ip_address": e.ip_address,
        }
        for e in events
    ]


def _parse_audit_details(details: str):
    try:
        return json.loads(details)
    except json.JSONDecodeError:
        return details


@router.get("/inventory-exceptions", response_model=list[InventoryExceptionItem])
def get_inventory_exceptions(
    current_user: User = Depends(require_chief_pharmacist),
    db: Session = Depends(get_db),
) -> list[InventoryExceptionItem]:
    """
    Retrieve detailed inventory exception alerts (out-of-stock and low-stock items).
    Chief Pharmacist ONLY. Staff Pharmacists and Students receive 403 Forbidden.
    """
    items = (
        db.query(InventoryItem)
        .filter(InventoryItem.quantity_on_hand <= InventoryItem.reorder_threshold)
        .all()
    )
    # Sort: out-of-stock first, then largest deficit
    sorted_items = sorted(
        items,
        key=lambda i: (
            0 if i.quantity_on_hand == 0 else 1,
            -(i.reorder_threshold - i.quantity_on_hand),
        ),
    )
    results = []
    for item in sorted_items:
        deficit = max(0, item.reorder_threshold - item.quantity_on_hand)
        is_out = item.quantity_on_hand == 0
        results.append(
            InventoryExceptionItem(
                inventory_item_id=item.id,
                medication_id=item.medication_id,
                generic_name=item.medication.generic_name,
                brand_name=item.medication.brand_name,
                location=item.location,
                quantity_on_hand=item.quantity_on_hand,
                reorder_threshold=item.reorder_threshold,
                deficit=deficit,
                stock_status="OUT_OF_STOCK" if is_out else "LOW_STOCK",
                severity="HIGH" if is_out else "MODERATE",
            )
        )
    return results


@router.get("/workflow-summary")
def get_workflow_summary(
    current_user: User = Depends(require_chief_pharmacist),
    db: Session = Depends(get_db),
):
    """
    Retrieve high-level prescription workflow counts and department distribution.
    Chief Pharmacist ONLY.
    """
    status_counts = dict(
        db.query(Prescription.status, func.count(Prescription.id))
        .group_by(Prescription.status)
        .all()
    )
    dept_counts = dict(
        db.query(Prescription.prescriber_department, func.count(Prescription.id))
        .group_by(Prescription.prescriber_department)
        .all()
    )
    total_prescriptions = sum(status_counts.values())

    return {
        "status": "success",
        "total_prescriptions": total_prescriptions,
        "status_distribution": status_counts,
        "department_distribution": dept_counts,
        "unresolved_escalations_count": db.query(EscalationResolution).filter_by(resolved_at=None).count(),
        "total_overrides_count": db.query(PharmacistReview).filter_by(action="OVERRIDE").count(),
    }


@router.get("/dashboard", response_model=ChiefOversightDashboardResponse)
def get_chief_dashboard(
    current_user: User = Depends(require_chief_pharmacist),
    db: Session = Depends(get_db),
) -> ChiefOversightDashboardResponse:
    """
    Executive dashboard aggregating inventory health, exceptions, clinical workflow metrics,
    and recent audit events into a single oversight view for Chief Pharmacists.
    Chief Pharmacist ONLY.
    """
    # 1. Inventory aggregates
    (
        total_items,
        total_units,
        out_of_stock,
        low_stock,
        adequate_stock,
        total_value_cents,
    ) = db.query(
        func.count(InventoryItem.id),
        func.coalesce(func.sum(InventoryItem.quantity_on_hand), 0),
        func.coalesce(func.sum(case((InventoryItem.quantity_on_hand == 0, 1), else_=0)), 0),
        func.coalesce(
            func.sum(
                case(
                    (
                        (InventoryItem.quantity_on_hand > 0)
                        & (InventoryItem.quantity_on_hand <= InventoryItem.reorder_threshold),
                        1,
                    ),
                    else_=0,
                )
            ),
            0,
        ),
        func.coalesce(
            func.sum(
                case((InventoryItem.quantity_on_hand > InventoryItem.reorder_threshold, 1), else_=0)
            ),
            0,
        ),
        func.coalesce(
            func.sum(InventoryItem.quantity_on_hand * InventoryItem.unit_cost_cents), 0
        ),
    ).one()

    inv_summary = InventorySummaryResponse(
        total_items=total_items,
        total_units_on_hand=total_units,
        low_stock_count=low_stock,
        out_of_stock_count=out_of_stock,
        adequate_stock_count=adequate_stock,
        total_inventory_value_cents=total_value_cents,
    )

    # 2. Exceptions
    exceptions_list = []
    exception_items = (
        db.query(InventoryItem)
        .options(joinedload(InventoryItem.medication))
        .filter(InventoryItem.quantity_on_hand <= InventoryItem.reorder_threshold)
        .all()
    )
    for i in exception_items:
        is_out = i.quantity_on_hand == 0
        exceptions_list.append(
            InventoryExceptionItem(
                inventory_item_id=i.id,
                medication_id=i.medication_id,
                generic_name=i.medication.generic_name,
                brand_name=i.medication.brand_name,
                location=i.location,
                quantity_on_hand=i.quantity_on_hand,
                reorder_threshold=i.reorder_threshold,
                deficit=max(0, i.reorder_threshold - i.quantity_on_hand),
                stock_status="OUT_OF_STOCK" if is_out else "LOW_STOCK",
                severity="HIGH" if is_out else "MODERATE",
            )
        )

    # 3. Workflow metrics
    workflow_counts = {"pending": 0, "reviewed": 0, "overridden": 0, "escalated": 0, "resolved": 0}
    workflow_counts.update(
        dict(
            db.query(Prescription.status, func.count(Prescription.id))
            .group_by(Prescription.status)
            .all()
        )
    )

    pending_escalations = db.query(EscalationResolution).filter_by(resolved_at=None).count()
    total_overrides = db.query(PharmacistReview).filter_by(action="OVERRIDE").count()

    # 4. Recent audit events (latest 10)
    recent_events = (
        db.query(AuditEvent)
        .order_by(AuditEvent.timestamp.desc())
        .limit(10)
        .all()
    )
    recent_audit_dicts = [
        {
            "id": e.id,
            "timestamp": e.timestamp.isoformat(),
            "actor_username": e.actor_username,
            "actor_role": e.actor_role,
            "action": e.action,
            "entity_type": e.entity_type,
            "entity_id": e.entity_id,
        }
        for e in recent_events
    ]

    return ChiefOversightDashboardResponse(
        inventory_summary=inv_summary,
        inventory_exceptions=exceptions_list,
        workflow_counts=workflow_counts,
        pending_escalations_count=pending_escalations,
        total_overrides_count=total_overrides,
        recent_audit_events=recent_audit_dicts,
    )
