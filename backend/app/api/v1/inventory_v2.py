"""
Multi-Batch Community Inventory API Endpoints.
Provides catalogue management, FEFO batch tracking, stock receipts, and audited adjustments.
"""
from datetime import datetime, timezone, date
import json
import logging
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session
from sqlalchemy import or_, desc, asc, update, case

from app.api.deps import get_db, require_inventory_operator
from app.models.user import User
from app.models.multi_batch_inventory import (
    InventorySupplier,
    InventoryMedicine,
    InventoryBatch,
    InventoryMovement,
)
from app.models.audit import AuditEvent
from app.schemas.multi_batch_inventory import (
    SupplierCreate,
    SupplierResponse,
    MedicineCreate,
    MedicineUpdate,
    MedicineListItem,
    MedicineDetailResponse,
    BatchListItem,
    StockReceiptCreate,
    StockReceiptResponse,
    StockAdjustmentCreate,
    StockAdjustmentResponse,
    MovementListItemResponse,
    InventoryAlertsSummaryResponse,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/inventory-v2", tags=["Multi-Batch Community Inventory"])


def _to_batch_item(batch: InventoryBatch) -> BatchListItem:
    return BatchListItem(
        id=batch.id,
        medicine_id=batch.medicine_id,
        supplier_id=batch.supplier_id,
        supplier_name=batch.supplier.name if batch.supplier else None,
        batch_number=batch.batch_number,
        expiry_date=batch.expiry_date,
        received_date=batch.received_date,
        quantity_received=batch.quantity_received,
        quantity_remaining=batch.quantity_remaining,
        unit_cost_cents=batch.unit_cost_cents,
        unit_selling_price_cents=batch.unit_selling_price_cents,
        storage_location=batch.storage_location,
        batch_status=batch.batch_status,
        is_expired=batch.is_expired,
        is_near_expiry=batch.is_near_expiry,
        days_to_expiry=batch.days_to_expiry,
        created_at=batch.created_at,
    )


def _to_medicine_item(med: InventoryMedicine) -> MedicineListItem:
    active_batches = [b for b in med.batches if b.batch_status == "ACTIVE" and not b.is_expired]
    nearest_exp = min((b.expiry_date for b in active_batches), default=None)
    return MedicineListItem(
        id=med.id,
        generic_name=med.generic_name,
        brand_name=med.brand_name,
        display_name=med.display_name,
        drug_class=med.drug_class,
        strength=med.strength,
        dosage_form=med.dosage_form,
        dispensing_unit=med.dispensing_unit,
        legal_category=med.legal_category,
        reorder_threshold=med.reorder_threshold,
        total_stock_available=med.total_stock_available,
        is_low_stock=med.is_low_stock,
        active_batches_count=len(active_batches),
        nearest_expiry_date=nearest_exp,
        is_active=med.is_active,
    )


# ============================================================================
# 1. SUPPLIERS
# ============================================================================

@router.get("/suppliers", response_model=list[SupplierResponse])
def list_suppliers(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_inventory_operator),
) -> list[SupplierResponse]:
    """List registered wholesale pharmaceutical suppliers."""
    suppliers = db.query(InventorySupplier).order_by(InventorySupplier.name).all()
    return [SupplierResponse.model_validate(s) for s in suppliers]


@router.post("/suppliers", response_model=SupplierResponse, status_code=status.HTTP_201_CREATED)
def create_supplier(
    payload: SupplierCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_inventory_operator),
) -> SupplierResponse:
    """Register a new pharmaceutical distributor / supplier."""
    existing = db.query(InventorySupplier).filter_by(name=payload.name.strip()).first()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Supplier '{payload.name}' already registered",
        )

    supplier = InventorySupplier(
        name=payload.name.strip(),
        contact_person=payload.contact_person.strip() if payload.contact_person else None,
        phone=payload.phone.strip() if payload.phone else None,
        email=payload.email.strip() if payload.email else None,
        address=payload.address.strip() if payload.address else None,
        payment_terms=payload.payment_terms.strip() if payload.payment_terms else "Net 30",
        is_active=True,
    )
    db.add(supplier)
    db.commit()
    db.refresh(supplier)
    return SupplierResponse.model_validate(supplier)


# ============================================================================
# 2. MEDICINES CATALOGUE
# ============================================================================

@router.get("/medicines", response_model=list[MedicineListItem])
def list_medicines(
    search: Optional[str] = Query(None, description="Search by generic or brand name"),
    low_stock_only: bool = Query(False),
    category: Optional[str] = Query(None, description="OTC, P, POM"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_inventory_operator),
) -> list[MedicineListItem]:
    """List medicines catalogue with computed stock and expiry indicators."""
    query = db.query(InventoryMedicine).filter(InventoryMedicine.is_active.is_(True))

    if search:
        s = f"%{search.strip()}%"
        query = query.filter(
            or_(
                InventoryMedicine.generic_name.ilike(s),
                InventoryMedicine.brand_name.ilike(s),
                InventoryMedicine.drug_class.ilike(s),
            )
        )

    if category:
        query = query.filter(InventoryMedicine.legal_category == category.upper())

    medicines = query.order_by(InventoryMedicine.generic_name).all()
    results = [_to_medicine_item(m) for m in medicines]

    if low_stock_only:
        results = [r for r in results if r.is_low_stock]

    return results


@router.post("/medicines", response_model=MedicineDetailResponse, status_code=status.HTTP_201_CREATED)
def create_medicine(
    payload: MedicineCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_inventory_operator),
) -> MedicineDetailResponse:
    """Add a new medicine formulation to the pharmacy catalogue."""
    med = InventoryMedicine(
        generic_name=payload.generic_name.strip(),
        brand_name=payload.brand_name.strip() if payload.brand_name else None,
        drug_class=payload.drug_class.strip() if payload.drug_class else None,
        strength=payload.strength.strip(),
        dosage_form=payload.dosage_form.strip(),
        route=payload.route.strip(),
        pack_size=payload.pack_size,
        stock_unit=payload.stock_unit.strip(),
        dispensing_unit=payload.dispensing_unit.strip(),
        reorder_threshold=payload.reorder_threshold,
        legal_category=payload.legal_category,
        is_active=True,
    )
    db.add(med)
    db.commit()
    db.refresh(med)

    return MedicineDetailResponse(
        id=med.id,
        generic_name=med.generic_name,
        brand_name=med.brand_name,
        display_name=med.display_name,
        drug_class=med.drug_class,
        strength=med.strength,
        dosage_form=med.dosage_form,
        route=med.route,
        pack_size=med.pack_size,
        stock_unit=med.stock_unit,
        dispensing_unit=med.dispensing_unit,
        reorder_threshold=med.reorder_threshold,
        legal_category=med.legal_category,
        total_stock_available=0,
        is_low_stock=True,
        is_active=med.is_active,
        created_at=med.created_at,
        updated_at=med.updated_at,
        batches=[],
    )


@router.get("/medicines/{medicine_id}", response_model=MedicineDetailResponse)
def get_medicine_detail(
    medicine_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_inventory_operator),
) -> MedicineDetailResponse:
    """Retrieve full medicine details including all active and historical batches."""
    med = db.query(InventoryMedicine).filter_by(id=medicine_id).first()
    if not med:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Medicine with ID {medicine_id} not found",
        )

    batches_list = [_to_batch_item(b) for b in med.batches]
    return MedicineDetailResponse(
        id=med.id,
        generic_name=med.generic_name,
        brand_name=med.brand_name,
        display_name=med.display_name,
        drug_class=med.drug_class,
        strength=med.strength,
        dosage_form=med.dosage_form,
        route=med.route,
        pack_size=med.pack_size,
        stock_unit=med.stock_unit,
        dispensing_unit=med.dispensing_unit,
        reorder_threshold=med.reorder_threshold,
        legal_category=med.legal_category,
        total_stock_available=med.total_stock_available,
        is_low_stock=med.is_low_stock,
        is_active=med.is_active,
        created_at=med.created_at,
        updated_at=med.updated_at,
        batches=batches_list,
    )


# ============================================================================
# 3. STOCK RECEIPTS & BATCH REGISTRATION
# ============================================================================

@router.get("/batches", response_model=list[BatchListItem])
def list_batches(
    medicine_id: Optional[str] = Query(None),
    status_filter: Optional[str] = Query(None, description="ACTIVE, QUARANTINED, EXPIRED, DEPLETED"),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_inventory_operator),
) -> list[BatchListItem]:
    """List batches ordered by expiration date (FEFO)."""
    query = db.query(InventoryBatch)
    if medicine_id:
        query = query.filter(InventoryBatch.medicine_id == medicine_id)
    if status_filter:
        query = query.filter(InventoryBatch.batch_status == status_filter.upper())

    batches = query.order_by(asc(InventoryBatch.expiry_date)).all()
    return [_to_batch_item(b) for b in batches]


@router.post("/receipts", response_model=StockReceiptResponse, status_code=status.HTTP_201_CREATED)
def receive_stock_batch(
    payload: StockReceiptCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_inventory_operator),
) -> StockReceiptResponse:
    """
    Receive stock into a new manufacturing batch lot.
    Creates the batch and logs an immutable SUPPLIER_RECEIPT movement ledger entry.
    """
    med = db.query(InventoryMedicine).filter_by(id=payload.medicine_id).first()
    if not med:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Medicine not found")

    if payload.expiry_date <= datetime.now(timezone.utc).date():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot receive stock with an expiration date in the past",
        )

    batch = InventoryBatch(
        medicine_id=med.id,
        supplier_id=payload.supplier_id,
        batch_number=payload.batch_number.strip(),
        expiry_date=payload.expiry_date,
        received_date=datetime.now(timezone.utc).date(),
        quantity_received=payload.quantity_received,
        quantity_remaining=payload.quantity_received,
        unit_cost_cents=payload.unit_cost_cents,
        unit_selling_price_cents=payload.unit_selling_price_cents,
        storage_location=payload.storage_location.strip(),
        batch_status="ACTIVE",
    )
    db.add(batch)
    db.flush()

    movement = InventoryMovement(
        batch_id=batch.id,
        actor_id=current_user.id,
        actor_name=current_user.full_name,
        actor_role=",".join([r.role_id for r in current_user.roles]),
        movement_type="SUPPLIER_RECEIPT",
        quantity_delta=payload.quantity_received,
        quantity_after=payload.quantity_received,
        reference_type="RECEIPT",
        reference_id=payload.invoice_or_reference_number or f"REC-{batch.batch_number}",
        reason=payload.notes or f"Stock received for {med.display_name} batch {batch.batch_number}",
    )
    db.add(movement)

    # Audit trail
    audit_event = AuditEvent(
        actor_id=current_user.id,
        actor_username=current_user.username,
        actor_role=",".join([r.role_id for r in current_user.roles]),
        action="INVENTORY_STOCK_RECEIPT",
        entity_type="InventoryBatch",
        entity_id=batch.id,
        details=json.dumps({
            "medicine": med.display_name,
            "batch_number": batch.batch_number,
            "quantity_received": payload.quantity_received,
            "expiry_date": str(batch.expiry_date),
        }),
    )
    db.add(audit_event)
    db.commit()
    db.refresh(batch)

    return StockReceiptResponse(
        batch=_to_batch_item(batch),
        movement_id=movement.id,
        reconciled_total_stock=med.total_stock_available,
        status="SUCCESS",
    )


# ============================================================================
# 4. AUDITED STOCK ADJUSTMENTS & MOVEMENTS
# ============================================================================

@router.post("/adjustments", response_model=StockAdjustmentResponse)
def adjust_batch_stock(
    payload: StockAdjustmentCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_inventory_operator),
) -> StockAdjustmentResponse:
    """
    Record an audited stock adjustment, damage write-off, or return.
    Validates non-negative stock balance atomically and logs immutable movement record.
    """
    batch_query = db.query(InventoryBatch).filter_by(id=payload.batch_id)
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        batch_query = batch_query.with_for_update()
    batch = batch_query.first()
    if not batch:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Batch not found")

    if batch.quantity_remaining + payload.quantity_delta < 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Adjustment of {payload.quantity_delta} would result in negative stock balance "
                f"({batch.quantity_remaining + payload.quantity_delta})"
            ),
        )

    now = datetime.now(timezone.utc)
    updated_qty_expr = InventoryBatch.quantity_remaining + payload.quantity_delta
    new_status_expr = case(
        (updated_qty_expr == 0, "DEPLETED"),
        ((InventoryBatch.batch_status == "DEPLETED") & (updated_qty_expr > 0), "ACTIVE"),
        else_=InventoryBatch.batch_status,
    )
    res = db.execute(
        update(InventoryBatch)
        .where(
            InventoryBatch.id == payload.batch_id,
            updated_qty_expr >= 0,
        )
        .values(
            quantity_remaining=updated_qty_expr,
            batch_status=new_status_expr,
            updated_at=now,
        )
    )
    if res.rowcount != 1:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Concurrent stock update prevented adjustment because resulting balance would be negative.",
        )

    db.expire(batch)
    db.refresh(batch)

    movement = InventoryMovement(
        batch_id=batch.id,
        actor_id=current_user.id,
        actor_name=current_user.full_name,
        actor_role=",".join([r.role_id for r in current_user.roles]),
        movement_type=payload.adjustment_type,
        quantity_delta=payload.quantity_delta,
        quantity_after=batch.quantity_remaining,
        reference_type="ADJUSTMENT",
        reference_id=f"ADJ-{batch.batch_number}",
        reason=payload.reason.strip(),
    )
    db.add(movement)

    audit_event = AuditEvent(
        actor_id=current_user.id,
        actor_username=current_user.username,
        actor_role=",".join([r.role_id for r in current_user.roles]),
        action="INVENTORY_BATCH_ADJUSTED",
        entity_type="InventoryBatch",
        entity_id=batch.id,
        details=json.dumps({
            "batch_number": batch.batch_number,
            "quantity_delta": payload.quantity_delta,
            "quantity_after": batch.quantity_remaining,
            "reason": payload.reason.strip(),
        }),
    )
    db.add(audit_event)
    db.commit()

    return StockAdjustmentResponse(
        batch_id=batch.id,
        movement_id=movement.id,
        quantity_delta=payload.quantity_delta,
        quantity_after=batch.quantity_remaining,
        reason=payload.reason.strip(),
        status="SUCCESS",
    )


@router.get("/movements", response_model=list[MovementListItemResponse])
def list_movements(
    batch_id: Optional[str] = Query(None),
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_inventory_operator),
) -> list[MovementListItemResponse]:
    """Retrieve chronological immutable stock movements ledger."""
    query = db.query(InventoryMovement)
    if batch_id:
        query = query.filter(InventoryMovement.batch_id == batch_id)

    movements = query.order_by(desc(InventoryMovement.created_at)).limit(limit).all()
    results: list[MovementListItemResponse] = []
    for m in movements:
        results.append(
            MovementListItemResponse(
                id=m.id,
                batch_id=m.batch_id,
                batch_number=m.batch.batch_number if m.batch else "UNKNOWN",
                medicine_name=m.batch.medicine.display_name if m.batch and m.batch.medicine else "UNKNOWN",
                actor_name=m.actor_name,
                actor_role=m.actor_role,
                movement_type=m.movement_type,
                quantity_delta=m.quantity_delta,
                quantity_after=m.quantity_after,
                reference_type=m.reference_type,
                reference_id=m.reference_id,
                reason=m.reason,
                created_at=m.created_at,
            )
        )
    return results


# ============================================================================
# 5. INVENTORY ALERTS (Near-Expiry & Low Stock)
# ============================================================================

@router.get("/alerts", response_model=InventoryAlertsSummaryResponse)
def get_inventory_alerts(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_inventory_operator),
) -> InventoryAlertsSummaryResponse:
    """Summary of low stock medicines, near-expiry lots (<=90d), and expired lots."""
    medicines = db.query(InventoryMedicine).filter_by(is_active=True).all()
    low_stock = [_to_medicine_item(m) for m in medicines if m.is_low_stock]

    all_batches = db.query(InventoryBatch).all()
    expired = [_to_batch_item(b) for b in all_batches if b.is_expired and b.quantity_remaining > 0]
    near_expiry = [_to_batch_item(b) for b in all_batches if b.is_near_expiry and b.quantity_remaining > 0]

    return InventoryAlertsSummaryResponse(
        low_stock_medicines=low_stock,
        expired_batches=expired,
        near_expiry_batches=near_expiry,
        total_low_stock_count=len(low_stock),
        total_expired_count=len(expired),
        total_near_expiry_count=len(near_expiry),
    )
