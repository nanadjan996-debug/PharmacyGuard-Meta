import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { api } from '../../services/api';
import { CommunityPrescriptionScan } from '../../types/community';
import { DispensingTransaction } from '../../types/inventory_v2';
import { PrescriptionScanHandoverModal } from './PrescriptionScanHandoverModal';

const scan: CommunityPrescriptionScan = {
  id: 'scan-001',
  scan_number: 'CRX-20261112-0001',
  patient_identifier: 'PT-2026-0001',
  original_filename: 'prescription.jpg',
  content_type: 'image/jpeg',
  file_size_bytes: 100,
  overall_confidence: 0.9,
  low_confidence_flag: false,
  status: 'HUMAN_CONFIRMED',
  pharmacist_confirmed_by: 'pharmacist',
  is_synthetic: true,
  created_at: '2026-11-12T02:00:00Z',
  updated_at: '2026-11-12T02:00:00Z',
  items: [{
    id: 'scan-item-001',
    scan_id: 'scan-001',
    item_index: 1,
    ocr_drug_name: 'Paracetamol',
    confidence_drug_name: 0.9,
    confidence_strength: 0.9,
    confidence_dosage_form: 0.9,
    confidence_dose: 0.9,
    confidence_route: 0.9,
    confidence_frequency: 0.9,
    confidence_duration: 0.9,
    confirmed_drug_name: 'Paracetamol',
    confirmed_strength: '500mg',
    confirmed_dosage_form: 'Tablet',
    confirmed_dose_amount: 1,
    confirmed_dose_unit: 'tablet',
    confirmed_route: 'Oral',
    confirmed_frequency: 'BID',
    confirmed_duration_days: 3,
    confirmed_instructions: 'Take one tablet twice daily for three days',
    legal_category: 'OTC',
    is_pharmacist_confirmed: true,
  }],
};

const transaction: DispensingTransaction = {
  id: 'tx-001',
  transaction_number: 'DSP-2026-001',
  patient_name: 'PT-2026-0001',
  prescription_scan_id: 'scan-001',
  status: 'APPROVED_FOR_DISPENSING',
  authorized_by_name: 'Pharmacist',
  supervising_pharmacist_pin: 'PHARM-001',
  authorized_at: '2026-11-12T02:00:00Z',
  total_amount_cents: 0,
  payment_status: 'PAID',
  items: [],
  created_at: '2026-11-12T02:00:00Z',
  updated_at: '2026-11-12T02:00:00Z',
};

describe('PrescriptionScanHandoverModal', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('requires explicit quantity-direction confirmation and sends FEFO lines', async () => {
    vi.spyOn(api.dispensing, 'getFefoAllocation').mockResolvedValue({
      medicine_name: 'Paracetamol',
      requested_quantity: 6,
      allocated_quantity: 6,
      is_fully_allocated: true,
      allocations: [{
        batch_id: 'batch-001',
        batch_number: 'LOT-001',
        expiry_date: '2027-01-01',
        quantity_available_in_batch: 20,
        quantity_allocated: 6,
        unit_selling_price_cents: 50,
        storage_location: 'A1',
      }],
    });
    const completedTransaction = { ...transaction, status: 'DISPENSED' as const };
    vi.spyOn(api.dispensing, 'complete').mockResolvedValue(completedTransaction);
    const onCompleted = vi.fn();
    const onClose = vi.fn();

    render(
      <PrescriptionScanHandoverModal
        scan={scan}
        transaction={transaction}
        onClose={onClose}
        onCompleted={onCompleted}
      />
    );
    fireEvent.change(screen.getByLabelText(/Quantity actually dispensed for Paracetamol/i), { target: { value: '6' } });
    fireEvent.click(screen.getByRole('button', { name: /Allocate FEFO/i }));
    await screen.findByText(/6 unit\(s\) from batch LOT-001/i);
    fireEvent.click(screen.getByRole('button', { name: /Complete Handover & Deduct Stock/i }));
    expect(await screen.findByRole('alert')).toHaveTextContent(/Confirm the actual quantity against the directions/i);
    expect(api.dispensing.complete).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole('checkbox', { name: /checked this quantity against the confirmed prescription directions/i }));
    fireEvent.click(screen.getByRole('button', { name: /Complete Handover & Deduct Stock/i }));
    await waitFor(() => {
      expect(api.dispensing.complete).toHaveBeenCalledWith(
        transaction.id,
        expect.objectContaining({
          prescription_directions_confirmed: true,
          items: [expect.objectContaining({
            batch_id: 'batch-001',
            quantity_authorized: 6,
            quantity_dispensed: 6,
          })],
        })
      );
      expect(onCompleted).toHaveBeenCalledWith(completedTransaction);
      expect(onClose).toHaveBeenCalled();
    });
  });
});
