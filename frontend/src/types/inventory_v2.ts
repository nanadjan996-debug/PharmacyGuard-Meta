/**
 * Multi-Batch Community Inventory & Connected Dispensing Types
 * Compliant with Ghana Pharmacy Council Act 857 and FEFO rules.
 */

export interface InventorySupplier {
  id: string;
  name: string;
  contact_person?: string | null;
  phone?: string | null;
  email?: string | null;
  address?: string | null;
  payment_terms?: string | null;
  is_active: boolean;
  created_at: string;
}

export interface InventoryBatch {
  id: string;
  medicine_id: string;
  supplier_id?: string | null;
  supplier_name?: string | null;
  batch_number: string;
  expiry_date: string;
  received_date: string;
  quantity_received: number;
  quantity_remaining: number;
  unit_cost_cents: number;
  unit_selling_price_cents: number;
  storage_location: string;
  batch_status: 'ACTIVE' | 'QUARANTINED' | 'EXPIRED' | 'DEPLETED';
  is_expired: boolean;
  is_near_expiry: boolean;
  days_to_expiry: number;
  created_at: string;
}

export interface InventoryMedicine {
  id: string;
  generic_name: string;
  brand_name?: string | null;
  display_name: string;
  drug_class?: string | null;
  strength: string;
  dosage_form: string;
  dispensing_unit: string;
  legal_category: 'OTC' | 'P' | 'POM';
  reorder_threshold: number;
  total_stock_available: number;
  is_low_stock: boolean;
  active_batches_count: number;
  nearest_expiry_date?: string | null;
  is_active: boolean;
}

export interface InventoryMovement {
  id: string;
  batch_id: string;
  batch_number: string;
  medicine_name: string;
  actor_name: string;
  actor_role: string;
  movement_type: string;
  quantity_delta: number;
  quantity_after: number;
  reference_type?: string | null;
  reference_id?: string | null;
  reason: string;
  created_at: string;
}

export interface InventoryAlertsSummary {
  low_stock_medicines: InventoryMedicine[];
  expired_batches: InventoryBatch[];
  near_expiry_batches: InventoryBatch[];
  total_low_stock_count: number;
  total_expired_count: number;
  total_near_expiry_count: number;
}

export interface FEFOBatchAllocationItem {
  batch_id: string;
  batch_number: string;
  expiry_date: string;
  quantity_available_in_batch: number;
  quantity_allocated: number;
  unit_selling_price_cents: number;
  storage_location: string;
}

export interface FEFOAllocationResponse {
  medicine_name: string;
  requested_quantity: number;
  allocated_quantity: number;
  is_fully_allocated: boolean;
  allocations: FEFOBatchAllocationItem[];
}

export interface DispensingItemPayload {
  batch_id: string;
  medicine_name: string;
  dosage_form: string;
  quantity_authorized: number;
  quantity_dispensed: number;
  unit_price_cents: number;
  instructions?: string | null;
}

export interface DispensingItem {
  id: string;
  batch_id: string;
  batch_number: string;
  expiry_date: string;
  medicine_name: string;
  dosage_form: string;
  quantity_authorized: number;
  quantity_dispensed: number;
  unit_price_cents: number;
  instructions?: string | null;
}

export interface DispensingTransaction {
  id: string;
  transaction_number: string;
  patient_id?: string | null;
  patient_name: string;
  consultation_id?: string | null;
  prescription_scan_id?: string | null;
  status:
    | 'APPROVED_FOR_DISPENSING'
    | 'PARTIALLY_DISPENSED'
    | 'DISPENSED'
    | 'PARTIALLY_RETURNED'
    | 'RETURNED'
    | 'CANCELLED'
    | 'REVERSED';
  authorized_by_name: string;
  supervising_pharmacist_pin: string;
  authorized_at: string;
  dispensed_by_name?: string | null;
  dispensed_at?: string | null;
  total_amount_cents: number;
  payment_status: 'PAID' | 'PENDING' | 'EXEMPT';
  counseling_notes?: string | null;
  items: DispensingItem[];
  created_at: string;
  updated_at: string;
}

export interface DispensingCompletionPayload {
  items: DispensingItemPayload[];
  prescription_directions_confirmed?: boolean;
  counseling_notes?: string | null;
  payment_status: 'PAID' | 'PENDING' | 'EXEMPT';
}
