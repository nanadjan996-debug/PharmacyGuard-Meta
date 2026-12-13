"""
Connected Community Dispensing API Endpoints.
Provides FEFO batch allocation, pending transaction initialization,
and atomic physical dispensing execution with synchronized stock decrement.
"""
from datetime import datetime, timezone, date
import json
import logging
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session
from sqlalchemy import or_, desc, asc, update, case, func
from sqlalchemy.exc import IntegrityError

from app.api.deps import (
    get_db,
    require_any_pharmacist,
    require_inventory_operator,
    require_dispensing_view,
)
from app.core.sequences import next_sequence_number
from app.models.user import User
from app.models.multi_batch_inventory import (
    InventoryMedicine,
    InventoryBatch,
    InventoryMovement,
)
from app.models.dispensing import (
    DispensingTransaction,
    DispensingItem,
    DispensingReturn,
    DispensingReturnItem,
)
from app.models.community import CommunityConsultation, CommunityPrescriptionScan
from app.models.patient_registry import Patient
from app.models.pharmacy_profile import PharmacyProfile
from app.models.audit import AuditEvent
from app.schemas.dispensing import (
    FEFOAllocationResponse,
    FEFOBatchAllocationItem,
    DispensingCompletionRequest,
    DispensingTransactionResponse,
    DispensingItemResponse,
    DispensingListItem,
    DispensingReturnRequest,
    DispensingReturnResponse,
    DispensingReturnItemResponse,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/dispensing", tags=["Connected Dispensing"])


def _generate_transaction_number(db: Session) -> str:
    """Generate concurrency-safe sequential dispensing transaction identifier DSP-YYYY-NNNN."""
    current_year = datetime.now(timezone.utc).year
    prefix = f"DSP-{current_year}-"
    return next_sequence_number(
        db,
        prefix=prefix,
        model_cls=DispensingTransaction,
        column_attr=DispensingTransaction.transaction_number,
        padding=4,
    )


def _to_transaction_response(tx: DispensingTransaction) -> DispensingTransactionResponse:
    items_list: list[DispensingItemResponse] = []
    for it in tx.items:
        items_list.append(
            DispensingItemResponse(
                id=it.id,
                batch_id=it.batch_id,
                batch_number=it.batch.batch_number if it.batch else "UNKNOWN",
                expiry_date=it.batch.expiry_date if it.batch else date.today(),
                medicine_name=it.medicine_name,
                dosage_form=it.dosage_form,
                quantity_authorized=it.quantity_authorized,
                quantity_dispensed=it.quantity_dispensed,
                unit_price_cents=it.unit_price_cents,
                instructions=it.instructions,
            )
        )

    return DispensingTransactionResponse(
        id=tx.id,
        transaction_number=tx.transaction_number,
        patient_id=tx.patient_id,
        patient_name=tx.patient_name,
        consultation_id=tx.consultation_id,
        prescription_scan_id=tx.prescription_scan_id,
        status=tx.status,
        authorized_by_name=tx.authorized_by_name,
        supervising_pharmacist_pin=tx.supervising_pharmacist_pin,
        authorized_at=tx.authorized_at,
        dispensed_by_name=tx.dispensed_by_name,
        dispensed_at=tx.dispensed_at,
        total_amount_cents=tx.total_amount_cents,
        payment_status=tx.payment_status,
        counseling_notes=tx.counseling_notes,
        items=items_list,
        created_at=tx.created_at,
        updated_at=tx.updated_at,
    )


# ============================================================================
# 1. FEFO BATCH ALLOCATION
# ============================================================================

@router.get("/fefo-allocation", response_model=FEFOAllocationResponse)
def get_fefo_allocation(
    medicine_name: str = Query(..., min_length=2, description="Drug name from proposed prescription/intake"),
    quantity: int = Query(..., ge=1, description="Total units required for treatment duration"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_inventory_operator),
) -> FEFOAllocationResponse:
    """
    Compute First-Expiry-First-Out (FEFO) batch allocation for a prescribed drug.
    Selects from active, unexpired lots with available quantity remaining.
    """
    clean_name = medicine_name.strip()
    today = datetime.now(timezone.utc).date()

    # Search for matching medicines
    s = f"%{clean_name.split()[0]}%"  # First token (e.g. "Artemether", "Paracetamol", "Amoxicillin")
    matching_meds = (
        db.query(InventoryMedicine)
        .filter(
            InventoryMedicine.is_active.is_(True),
            or_(
                InventoryMedicine.generic_name.ilike(f"%{clean_name}%"),
                InventoryMedicine.brand_name.ilike(f"%{clean_name}%"),
                InventoryMedicine.generic_name.ilike(s),
            ),
        )
        .all()
    )

    if not matching_meds:
        return FEFOAllocationResponse(
            medicine_name=clean_name,
            requested_quantity=quantity,
            allocated_quantity=0,
            is_fully_allocated=False,
            allocations=[],
        )

    med_ids = [m.id for m in matching_meds]

    # Query active batches ordered strictly by expiration date (FEFO)
    batches = (
        db.query(InventoryBatch)
        .filter(
            InventoryBatch.medicine_id.in_(med_ids),
            InventoryBatch.batch_status == "ACTIVE",
            InventoryBatch.expiry_date >= today,
            InventoryBatch.quantity_remaining > 0,
        )
        .order_by(asc(InventoryBatch.expiry_date))
        .all()
    )

    allocations: list[FEFOBatchAllocationItem] = []
    remaining_needed = quantity

    for b in batches:
        if remaining_needed <= 0:
            break
        take = min(b.quantity_remaining, remaining_needed)
        allocations.append(
            FEFOBatchAllocationItem(
                batch_id=b.id,
                batch_number=b.batch_number,
                expiry_date=b.expiry_date,
                quantity_available_in_batch=b.quantity_remaining,
                quantity_allocated=take,
                unit_selling_price_cents=b.unit_selling_price_cents,
                storage_location=b.storage_location,
            )
        )
        remaining_needed -= take

    allocated_sum = sum(a.quantity_allocated for a in allocations)
    return FEFOAllocationResponse(
        medicine_name=clean_name,
        requested_quantity=quantity,
        allocated_quantity=allocated_sum,
        is_fully_allocated=(remaining_needed == 0),
        allocations=allocations,
    )


# ============================================================================
# 2. CREATE DISPENSING TRANSACTION FROM CONSULTATION OR SCAN
# ============================================================================

@router.post("/create-from-consultation/{consultation_id}", response_model=DispensingTransactionResponse)
def create_dispensing_from_consultation(
    consultation_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_any_pharmacist),
) -> DispensingTransactionResponse:
    """Initialize a pending dispensing transaction from an approved counter consultation."""
    consultation = db.query(CommunityConsultation).filter_by(id=consultation_id).first()
    if not consultation:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Consultation {consultation_id} not found",
        )

    # Check if existing pending or completed dispensing transaction exists
    existing_tx = (
        db.query(DispensingTransaction)
        .filter_by(consultation_id=consultation_id)
        .first()
    )
    if existing_tx:
        return _to_transaction_response(existing_tx)

    if consultation.status != "APPROVED_FOR_DISPENSING":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Consultation must be approved for dispensing before a transaction can be created.",
        )

    # Disallow dispensing if consultation triggered an unresolved emergency referral without override
    if consultation.referral_triggered and consultation.status not in ["APPROVED_FOR_DISPENSING", "COMPLETED"]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cannot dispense an encounter with active emergency hospital referral.",
        )

    tx_number = _generate_transaction_number(db)
    pin = current_user.professional_pin or "PHARM-PCGH-88219"  # Statutory practitioner/facility PIN under Act 857

    tx = DispensingTransaction(
        transaction_number=tx_number,
        patient_id=consultation.patient_id,
        patient_name=consultation.patient_name or consultation.patient_identifier,
        consultation_id=consultation.id,
        status="APPROVED_FOR_DISPENSING",
        authorized_by_id=current_user.id,
        authorized_by_name=current_user.full_name,
        supervising_pharmacist_pin=pin,
        authorized_at=datetime.now(timezone.utc),
        payment_status="PAID",
    )
    db.add(tx)
    db.commit()
    db.refresh(tx)

    return _to_transaction_response(tx)


@router.post("/create-from-scan/{scan_id}", response_model=DispensingTransactionResponse)
def create_dispensing_from_scan(
    scan_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_any_pharmacist),
) -> DispensingTransactionResponse:
    """Create or resume a connected dispensing transaction after the human confirmation gate."""
    is_postgres = db.bind is not None and db.bind.dialect.name == "postgresql"
    scan_query = db.query(CommunityPrescriptionScan).filter_by(id=scan_id)
    if is_postgres:
        scan_query = scan_query.with_for_update()
    scan = scan_query.first()
    if not scan:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Prescription scan not found.")

    tx_query = db.query(DispensingTransaction).filter_by(prescription_scan_id=scan_id)
    if is_postgres:
        tx_query = tx_query.with_for_update()
    existing_tx = tx_query.first()
    if existing_tx:
        if existing_tx.status == "CANCELLED":
            if scan.status != "HUMAN_CONFIRMED":
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Prescription must remain human-confirmed before a cancelled handover can be resumed.",
                )
            existing_tx.status = "APPROVED_FOR_DISPENSING"
            existing_tx.authorized_by_id = current_user.id
            existing_tx.authorized_by_name = current_user.full_name
            existing_tx.supervising_pharmacist_pin = current_user.professional_pin or "PHARM-PCGH-88219"
            existing_tx.authorized_at = datetime.now(timezone.utc)
            existing_tx.counseling_notes = None
            db.add(
                AuditEvent(
                    actor_id=current_user.id,
                    actor_username=current_user.username,
                    actor_role=",".join(role.role_id for role in current_user.roles),
                    action="SCAN_DISPENSING_RESUMED",
                    entity_type="DispensingTransaction",
                    entity_id=existing_tx.id,
                    details=json.dumps({"transaction_number": existing_tx.transaction_number, "scan_number": scan.scan_number}),
                )
            )
            db.commit()
            db.refresh(existing_tx)
        return _to_transaction_response(existing_tx)

    if scan.status != "HUMAN_CONFIRMED":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Prescription must pass the complete 7-field human confirmation gate before dispensing.",
        )
    if not scan.items:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Confirmed prescription has no items.")
    if any(
        not item.is_pharmacist_confirmed
        or not all((
            item.is_drug_name_confirmed,
            item.is_strength_confirmed,
            item.is_dosage_form_confirmed,
            item.is_dose_confirmed,
            item.is_route_confirmed,
            item.is_frequency_confirmed,
            item.is_duration_confirmed,
        ))
        for item in scan.items
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Every prescription item must have all seven fields affirmatively confirmed.",
        )

    patient = (
        db.query(Patient)
        .filter_by(patient_identifier=scan.patient_identifier, is_active=True)
        .first()
    )
    tx = DispensingTransaction(
        transaction_number=_generate_transaction_number(db),
        patient_id=patient.id if patient else None,
        patient_name=scan.patient_name or (patient.full_name if patient else scan.patient_identifier),
        prescription_scan_id=scan.id,
        status="APPROVED_FOR_DISPENSING",
        authorized_by_id=current_user.id,
        authorized_by_name=current_user.full_name,
        supervising_pharmacist_pin=current_user.professional_pin or "PHARM-PCGH-88219",
        authorized_at=datetime.now(timezone.utc),
        payment_status="PAID",
    )
    db.add(tx)
    try:
        db.flush()
        db.add(
            AuditEvent(
                actor_id=current_user.id,
                actor_username=current_user.username,
                actor_role=",".join(role.role_id for role in current_user.roles),
                action="SCAN_DISPENSING_AUTHORIZED",
                entity_type="DispensingTransaction",
                entity_id=tx.id,
                details=json.dumps({"transaction_number": tx.transaction_number, "scan_number": scan.scan_number}),
            )
        )
        db.commit()
    except IntegrityError:
        db.rollback()
        existing_tx = db.query(DispensingTransaction).filter_by(prescription_scan_id=scan_id).first()
        if existing_tx:
            return _to_transaction_response(existing_tx)
        raise
    except Exception:
        db.rollback()
        raise
    db.refresh(tx)
    return _to_transaction_response(tx)


# ============================================================================
# 3. ATOMIC DISPENSING EXECUTION & STOCK DEDUCTION
# ============================================================================

@router.post("/{transaction_id}/complete", response_model=DispensingTransactionResponse)
def complete_dispensing_transaction(
    transaction_id: str,
    payload: DispensingCompletionRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_any_pharmacist),
) -> DispensingTransactionResponse:
    """
    ATOMIC EXECUTION:
    1. Validates pharmacist authority and locks transaction & batch rows.
    2. Verifies batch ACTIVE status, non-expiry, stock availability, and server-side FEFO compliance.
    3. Atomically transitions transaction and decrements remaining inventory batch stock.
    4. Creates immutable DISPENSING_DEDUCTION ledger movements.
    5. Records line items, completes parent consultation, and records AuditEvent in one commit.
    """
    is_postgres = db.bind is not None and db.bind.dialect.name == "postgresql"
    today = datetime.now(timezone.utc).date()

    tx_query = db.query(DispensingTransaction).filter_by(id=transaction_id)
    if is_postgres:
        tx_query = tx_query.with_for_update()
    tx = tx_query.first()
    if not tx:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Dispensing transaction {transaction_id} not found",
        )

    if tx.status in ("DISPENSED", "PARTIALLY_DISPENSED"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Transaction {tx.transaction_number} has already been completed and dispensed.",
        )

    if tx.status in ("CANCELLED", "REVERSED"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Transaction {tx.transaction_number} is {tx.status.lower()} and cannot be dispensed.",
        )
    if tx.status != "APPROVED_FOR_DISPENSING":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Transaction is not ready for dispensing.")
    scan = None
    if tx.prescription_scan_id:
        if not payload.prescription_directions_confirmed:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Pharmacist must explicitly confirm each entered quantity against the human-confirmed prescription directions.",
            )
        scan = db.query(CommunityPrescriptionScan).filter_by(id=tx.prescription_scan_id).first()
        if not scan or scan.status != "HUMAN_CONFIRMED":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Scanned prescription must remain human-confirmed at the moment of handover.",
            )

    # Validate per-line quantities and aggregate total requested per batch
    requested_by_batch: dict[str, int] = {}
    item_label_by_batch: dict[str, str] = {}
    for item in payload.items:
        if item.quantity_dispensed > item.quantity_authorized:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Quantity dispensed ({item.quantity_dispensed}) cannot exceed "
                    f"authorized quantity ({item.quantity_authorized}) for {item.medicine_name}."
                ),
            )
        requested_by_batch[item.batch_id] = requested_by_batch.get(item.batch_id, 0) + item.quantity_dispensed
        item_label_by_batch[item.batch_id] = item.medicine_name

    # Lock & validate all referenced batches in deterministic ID order to avoid deadlocks
    batch_map: dict[str, InventoryBatch] = {}
    for batch_id in sorted(requested_by_batch.keys()):
        bq = db.query(InventoryBatch).filter_by(id=batch_id)
        if is_postgres:
            bq = bq.with_for_update()
        batch = bq.first()
        if not batch:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Batch {batch_id} not found",
            )
        label = item_label_by_batch[batch_id]
        if batch.batch_status != "ACTIVE":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Batch '{batch.batch_number}' for {label} is {batch.batch_status} and cannot be dispensed.",
            )
        if batch.expiry_date < today:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Batch '{batch.batch_number}' for {label} expired on {batch.expiry_date} and cannot be dispensed.",
            )
        req_qty = requested_by_batch[batch_id]
        if batch.quantity_remaining < req_qty:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Insufficient inventory in batch '{batch.batch_number}' for {label}. "
                    f"Requested: {req_qty}, Available: {batch.quantity_remaining}"
                ),
            )
        batch_map[batch_id] = batch

    # Server-side FEFO enforcement: ensure no earlier-expiring ACTIVE unexpired batch
    # for the same medicine retains unallocated stock when dispensing from a later batch.
    medicine_ids = sorted({b.medicine_id for b in batch_map.values()})
    for med_id in medicine_ids:
        med_batches_q = (
            db.query(InventoryBatch)
            .filter(
                InventoryBatch.medicine_id == med_id,
                InventoryBatch.batch_status == "ACTIVE",
                InventoryBatch.expiry_date >= today,
                InventoryBatch.quantity_remaining > 0,
            )
            .order_by(asc(InventoryBatch.expiry_date), asc(InventoryBatch.id))
        )
        if is_postgres:
            med_batches_q = med_batches_q.with_for_update()
        eligible_batches = med_batches_q.all()

        dispensed_for_med = [b for b in batch_map.values() if b.medicine_id == med_id]
        for target_batch in dispensed_for_med:
            for earlier in eligible_batches:
                if earlier.expiry_date < target_batch.expiry_date:
                    leftover = earlier.quantity_remaining - requested_by_batch.get(earlier.id, 0)
                    if leftover > 0:
                        raise HTTPException(
                            status_code=status.HTTP_409_CONFLICT,
                            detail=(
                                f"FEFO policy violation for {item_label_by_batch[target_batch.id]}: "
                                f"earlier-expiring batch '{earlier.batch_number}' (exp {earlier.expiry_date}) "
                                f"still has {leftover} unit(s) remaining and must be allocated before "
                                f"batch '{target_batch.batch_number}' (exp {target_batch.expiry_date})."
                            ),
                        )

    # Atomically claim transaction transition to prevent duplicate concurrent dispensing
    final_status = (
        "PARTIALLY_DISPENSED"
        if any(it.quantity_dispensed < it.quantity_authorized for it in payload.items)
        else "DISPENSED"
    )
    now = datetime.now(timezone.utc)
    tx_claim = db.execute(
        update(DispensingTransaction)
        .where(
            DispensingTransaction.id == transaction_id,
            DispensingTransaction.status == "APPROVED_FOR_DISPENSING",
        )
        .values(status=final_status, updated_at=now)
    )
    if tx_claim.rowcount != 1:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Transaction {tx.transaction_number} was already completed or modified concurrently.",
        )

    total_amount = 0

    # Perform atomic conditional stock deductions and movement logging
    for item in payload.items:
        batch = batch_map[item.batch_id]
        remaining_expr = InventoryBatch.quantity_remaining - item.quantity_dispensed
        batch_upd = db.execute(
            update(InventoryBatch)
            .where(
                InventoryBatch.id == batch.id,
                InventoryBatch.batch_status == "ACTIVE",
                InventoryBatch.expiry_date >= today,
                InventoryBatch.quantity_remaining >= item.quantity_dispensed,
            )
            .values(
                quantity_remaining=remaining_expr,
                batch_status=case((remaining_expr == 0, "DEPLETED"), else_="ACTIVE"),
                updated_at=now,
            )
        )
        if batch_upd.rowcount != 1:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Insufficient or unavailable stock in batch '{batch.batch_number}' "
                    f"for {item.medicine_name} due to concurrent update."
                ),
            )
        db.expire(batch)
        db.refresh(batch)

        unit_price = item.unit_price_cents or batch.unit_selling_price_cents
        total_amount += item.quantity_dispensed * unit_price

        # Record immutable stock movement
        movement = InventoryMovement(
            batch_id=batch.id,
            actor_id=current_user.id,
            actor_name=current_user.full_name,
            actor_role=",".join([r.role_id for r in current_user.roles]),
            movement_type="DISPENSING_DEDUCTION",
            quantity_delta=-item.quantity_dispensed,
            quantity_after=batch.quantity_remaining,
            reference_type="DISPENSING",
            reference_id=tx.transaction_number,
            reason=f"Dispensed to patient {tx.patient_name}",
        )
        db.add(movement)

        # Record dispensing line item
        disp_item = DispensingItem(
            dispensing_transaction_id=tx.id,
            batch_id=batch.id,
            medicine_name=item.medicine_name.strip(),
            dosage_form=item.dosage_form,
            quantity_authorized=item.quantity_authorized,
            quantity_dispensed=item.quantity_dispensed,
            unit_price_cents=unit_price,
            instructions=item.instructions,
        )
        db.add(disp_item)

    # Finalize transaction metadata
    db.expire(tx)
    db.refresh(tx)
    tx.status = final_status
    tx.dispensed_by_id = current_user.id
    tx.dispensed_by_name = current_user.full_name
    tx.dispensed_at = now
    tx.total_amount_cents = total_amount
    tx.payment_status = payload.payment_status
    tx.counseling_notes = payload.counseling_notes.strip() if payload.counseling_notes else None

    # Update parent consultation lifecycle state to COMPLETED
    if tx.consultation_id:
        consultation = db.query(CommunityConsultation).filter_by(id=tx.consultation_id).first()
        if consultation:
            consultation.status = "COMPLETED"
            consultation.updated_at = now
    if scan:
        scan.status = "DISPENSED" if final_status == "DISPENSED" else "VERIFICATION_COMPLETED"
        scan.updated_at = now

    # Audit event
    audit_event = AuditEvent(
        actor_id=current_user.id,
        actor_username=current_user.username,
        actor_role=",".join([r.role_id for r in current_user.roles]),
        action="DISPENSING_COMPLETED",
        entity_type="DispensingTransaction",
        entity_id=tx.id,
        details=json.dumps({
            "transaction_number": tx.transaction_number,
            "patient_name": tx.patient_name,
            "status": final_status,
            "items_count": len(payload.items),
            "prescription_directions_confirmed": payload.prescription_directions_confirmed if scan else None,
            "total_cents": total_amount,
        }),
    )
    db.add(audit_event)

    db.commit()
    db.refresh(tx)

    logger.info("Dispensing completed successfully: %s", tx.transaction_number)
    return _to_transaction_response(tx)


# ============================================================================
# 4. CANCEL DISPENSING ENCOUNTER (Zero Stock Deducted)
# ============================================================================

@router.post("/{transaction_id}/cancel", response_model=DispensingTransactionResponse)
def cancel_dispensing_transaction(
    transaction_id: str,
    reason: str = Query("Patient declined or prescriber amended", min_length=3),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_any_pharmacist),
) -> DispensingTransactionResponse:
    """Cancel a pending dispensing order prior to handover; guarantees zero inventory deduction."""
    tx_query = db.query(DispensingTransaction).filter_by(id=transaction_id)
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        tx_query = tx_query.with_for_update()
    tx = tx_query.first()
    if not tx:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transaction not found")

    if tx.status != "APPROVED_FOR_DISPENSING":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only a pending, undispensed transaction can be cancelled. Use the return or reversal workflow after handover.",
        )

    tx.status = "CANCELLED"
    tx.counseling_notes = f"Cancelled: {reason.strip()}"

    audit_event = AuditEvent(
        actor_id=current_user.id,
        actor_username=current_user.username,
        actor_role=",".join([r.role_id for r in current_user.roles]),
        action="DISPENSING_CANCELLED",
        entity_type="DispensingTransaction",
        entity_id=tx.id,
        details=json.dumps({"transaction_number": tx.transaction_number, "reason": reason}),
    )
    db.add(audit_event)
    db.commit()
    db.refresh(tx)

    return _to_transaction_response(tx)


def _create_return_event(
    db: Session,
    tx: DispensingTransaction,
    current_user: User,
    reason: str,
    idempotency_key: str,
    requested_items: list[tuple[DispensingItem, int]],
    is_reversal: bool,
) -> DispensingReturn:
    """Record returned quantities, apply the Chief Pharmacist policy, and keep the ledger consistent."""
    profile = db.query(PharmacyProfile).first()
    policy = profile.customer_return_policy if profile else "QUARANTINE"
    if policy not in {"QUARANTINE", "RESTOCK_IF_UNEXPIRED"}:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Pharmacy return policy is invalid.")

    event = DispensingReturn(
        dispensing_transaction_id=tx.id,
        idempotency_key=idempotency_key,
        reason=reason.strip(),
        policy_at_return=policy,
        is_reversal=is_reversal,
        actor_id=current_user.id,
        actor_name=current_user.full_name,
    )
    db.add(event)
    db.flush()

    for dispense_item, quantity in requested_items:
        already_returned = (
            db.query(func.coalesce(func.sum(DispensingReturnItem.quantity_returned), 0))
            .join(DispensingReturn, DispensingReturn.id == DispensingReturnItem.dispensing_return_id)
            .filter(
                DispensingReturn.dispensing_transaction_id == tx.id,
                DispensingReturnItem.dispensing_item_id == dispense_item.id,
            )
            .scalar()
        )
        outstanding = dispense_item.quantity_dispensed - int(already_returned or 0)
        if quantity < 1 or quantity > outstanding:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Return quantity for {dispense_item.medicine_name} exceeds outstanding dispensed quantity ({outstanding}).",
            )

        batch_query = db.query(InventoryBatch).filter_by(id=dispense_item.batch_id)
        if db.bind is not None and db.bind.dialect.name == "postgresql":
            batch_query = batch_query.with_for_update()
        batch = batch_query.first()
        if not batch:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Original inventory batch no longer exists.")

        can_restock = (
            policy == "RESTOCK_IF_UNEXPIRED"
            and batch.batch_status in {"ACTIVE", "DEPLETED"}
            and batch.expiry_date >= datetime.now(timezone.utc).date()
        )
        now = datetime.now(timezone.utc)
        if can_restock:
            updated = db.execute(
                update(InventoryBatch)
                .where(
                    InventoryBatch.id == batch.id,
                    InventoryBatch.batch_status.in_(["ACTIVE", "DEPLETED"]),
                    InventoryBatch.expiry_date >= now.date(),
                )
                .values(
                    quantity_remaining=InventoryBatch.quantity_remaining + quantity,
                    batch_status="ACTIVE",
                    updated_at=now,
                )
            )
            if updated.rowcount != 1:
                db.rollback()
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Batch state changed during return processing; no return was recorded.",
                )
            db.refresh(batch)
            disposition = "RESTOCKED"
            movement_type = "CUSTOMER_RETURN_RESTOCKED"
            quantity_delta = quantity
        else:
            disposition = "QUARANTINED"
            movement_type = "CUSTOMER_RETURN_QUARANTINED"
            quantity_delta = 0

        db.add(
            DispensingReturnItem(
                dispensing_return_id=event.id,
                dispensing_item_id=dispense_item.id,
                quantity_returned=quantity,
                disposition=disposition,
            )
        )
        db.add(
            InventoryMovement(
                batch_id=batch.id,
                actor_id=current_user.id,
                actor_name=current_user.full_name,
                actor_role=",".join(role.role_id for role in current_user.roles),
                movement_type=movement_type,
                quantity_delta=quantity_delta,
                quantity_after=batch.quantity_remaining,
                reference_type="DISPENSING_RETURN",
                reference_id=event.id,
                reason=f"{quantity} unit(s) from {tx.transaction_number}: {reason.strip()}",
            )
        )
    if is_reversal:
        tx.status = "REVERSED"
    else:
        all_items = db.query(DispensingItem).filter_by(dispensing_transaction_id=tx.id).all()
        remaining_after_request = 0
        for dispense_item in all_items:
            previous_qty = (
                db.query(func.coalesce(func.sum(DispensingReturnItem.quantity_returned), 0))
                .join(DispensingReturn, DispensingReturn.id == DispensingReturnItem.dispensing_return_id)
                .filter(
                    DispensingReturn.dispensing_transaction_id == tx.id,
                    DispensingReturnItem.dispensing_item_id == dispense_item.id,
                )
                .scalar()
            )
            remaining_after_request += max(
                0,
                dispense_item.quantity_dispensed - int(previous_qty or 0),
            )
        tx.status = "RETURNED" if remaining_after_request == 0 else "PARTIALLY_RETURNED"

    db.add(
        AuditEvent(
            actor_id=current_user.id,
            actor_username=current_user.username,
            actor_role=",".join(role.role_id for role in current_user.roles),
            action="DISPENSING_REVERSED" if is_reversal else "DISPENSING_CUSTOMER_RETURNED",
            entity_type="DispensingTransaction",
            entity_id=tx.id,
            details=json.dumps({
                "transaction_number": tx.transaction_number,
                "reason": reason.strip(),
                "policy": policy,
                "items": [
                    {"dispensing_item_id": item.id, "quantity_returned": quantity}
                    for item, quantity in requested_items
                ],
            }),
        )
    )
    return event


def _to_return_response(event: DispensingReturn) -> DispensingReturnResponse:
    return DispensingReturnResponse(
        id=event.id,
        transaction_id=event.dispensing_transaction_id,
        reason=event.reason,
        policy_at_return=event.policy_at_return,
        is_reversal=event.is_reversal,
        items=[
            DispensingReturnItemResponse(
                dispensing_item_id=item.dispensing_item_id,
                quantity_returned=item.quantity_returned,
                disposition=item.disposition,
            )
            for item in event.items
        ],
        created_at=event.created_at,
    )


def _commit_return_event(
    db: Session,
    event: DispensingReturn,
    transaction_id: str,
    idempotency_key: str,
    is_reversal: bool,
) -> DispensingReturn:
    try:
        db.commit()
        db.refresh(event)
        return event
    except IntegrityError:
        db.rollback()
        existing = db.query(DispensingReturn).filter_by(idempotency_key=idempotency_key).first()
        if (
            existing
            and existing.dispensing_transaction_id == transaction_id
            and existing.is_reversal == is_reversal
        ):
            return existing
        raise


@router.post("/{transaction_id}/returns", response_model=DispensingReturnResponse, status_code=status.HTTP_201_CREATED)
def record_customer_return(
    transaction_id: str,
    payload: DispensingReturnRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_any_pharmacist),
) -> DispensingReturnResponse:
    """Record a partial customer return using the Chief Pharmacist's configured disposition policy."""
    tx_query = db.query(DispensingTransaction).filter_by(id=transaction_id)
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        tx_query = tx_query.with_for_update()
    tx = tx_query.first()
    if not tx:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dispensing transaction not found.")
    previous_event = db.query(DispensingReturn).filter_by(idempotency_key=payload.idempotency_key).first()
    if previous_event:
        if previous_event.dispensing_transaction_id != tx.id:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Idempotency key was already used for another transaction.")
        return _to_return_response(previous_event)
    if tx.status not in {"DISPENSED", "PARTIALLY_DISPENSED", "PARTIALLY_RETURNED"}:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Only dispensed transactions can be returned.")

    ids = [item.dispensing_item_id for item in payload.items]
    if len(set(ids)) != len(ids):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Return items must be unique.")
    line_items = (
        db.query(DispensingItem)
        .filter(
            DispensingItem.dispensing_transaction_id == tx.id,
            DispensingItem.id.in_(ids),
        )
        .all()
    )
    if len(line_items) != len(ids):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="One or more dispensing lines were not found.")
    item_map = {item.id: item for item in line_items}
    event = _create_return_event(
        db,
        tx,
        current_user,
        payload.reason,
        payload.idempotency_key,
        [(item_map[request.dispensing_item_id], request.quantity_returned) for request in payload.items],
        is_reversal=False,
    )
    event = _commit_return_event(db, event, tx.id, payload.idempotency_key, is_reversal=False)
    return _to_return_response(event)


@router.post("/{transaction_id}/reverse", response_model=DispensingReturnResponse, status_code=status.HTTP_201_CREATED)
def reverse_dispensing_transaction(
    transaction_id: str,
    reason: str = Query(..., min_length=5, max_length=1000),
    idempotency_key: str = Query(..., min_length=16, max_length=80),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_any_pharmacist),
) -> DispensingReturnResponse:
    """Fully reverse a dispensed transaction and disposition all unreturned units."""
    tx_query = db.query(DispensingTransaction).filter_by(id=transaction_id)
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        tx_query = tx_query.with_for_update()
    tx = tx_query.first()
    if not tx:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dispensing transaction not found.")
    previous_event = db.query(DispensingReturn).filter_by(idempotency_key=idempotency_key).first()
    if previous_event:
        if previous_event.dispensing_transaction_id != tx.id or not previous_event.is_reversal:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Idempotency key was already used for another operation.")
        return _to_return_response(previous_event)
    if tx.status not in {"DISPENSED", "PARTIALLY_DISPENSED", "PARTIALLY_RETURNED"}:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Only dispensed transactions can be reversed.")

    items = db.query(DispensingItem).filter_by(dispensing_transaction_id=tx.id).all()
    outstanding: list[tuple[DispensingItem, int]] = []
    for item in items:
        already_returned = (
            db.query(func.coalesce(func.sum(DispensingReturnItem.quantity_returned), 0))
            .join(DispensingReturn, DispensingReturn.id == DispensingReturnItem.dispensing_return_id)
            .filter(
                DispensingReturn.dispensing_transaction_id == tx.id,
                DispensingReturnItem.dispensing_item_id == item.id,
            )
            .scalar()
        )
        remaining = item.quantity_dispensed - int(already_returned or 0)
        if remaining > 0:
            outstanding.append((item, remaining))
    if not outstanding:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="All dispensed quantities have already been returned; this transaction is already fully returned.",
        )
    event = _create_return_event(db, tx, current_user, reason, idempotency_key, outstanding, is_reversal=True)
    event = _commit_return_event(db, event, tx.id, idempotency_key, is_reversal=True)
    return _to_return_response(event)


# ============================================================================
# 5. RETRIEVAL & LISTING
# ============================================================================

@router.get("/{transaction_id}", response_model=DispensingTransactionResponse)
def get_dispensing_detail(
    transaction_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_dispensing_view),
) -> DispensingTransactionResponse:
    """Retrieve full dispensing transaction record with line items and allocated batches."""
    tx = db.query(DispensingTransaction).filter_by(id=transaction_id).first()
    if not tx:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transaction not found")
    return _to_transaction_response(tx)


@router.get("", response_model=list[DispensingListItem])
def list_dispensing_transactions(
    limit: int = Query(50, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_dispensing_view),
) -> list[DispensingListItem]:
    """List recent community dispensing transactions."""
    txs = db.query(DispensingTransaction).order_by(desc(DispensingTransaction.created_at)).limit(limit).all()
    results: list[DispensingListItem] = []
    for tx in txs:
        results.append(
            DispensingListItem(
                id=tx.id,
                transaction_number=tx.transaction_number,
                patient_name=tx.patient_name,
                status=tx.status,
                items_count=len(tx.items),
                total_amount_cents=tx.total_amount_cents,
                authorized_by_name=tx.authorized_by_name,
                dispensed_by_name=tx.dispensed_by_name,
                authorized_at=tx.authorized_at,
                dispensed_at=tx.dispensed_at,
            )
        )
    return results
