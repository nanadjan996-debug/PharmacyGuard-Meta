import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { api } from '../../services/api';
import { CommunityConsultation } from '../../types/community';
import { DispensingTransaction } from '../../types/inventory_v2';
import { DispensingHandoverModal } from './DispensingHandoverModal';

const consultation: CommunityConsultation = {
  id: 'consultation-001',
  consultation_number: 'CC-2026-001',
  patient_identifier: 'PT-2026-001',
  status: 'APPROVED_FOR_DISPENSING',
  mrdt_status: 'NOT_DONE',
  g6pd_status: 'REPORTED_UNKNOWN',
  chief_complaint: 'Headache',
  symptoms: [],
  allergies: [],
  current_medications: [],
  referral_triggered: false,
  version: 1,
  created_at: '2026-11-12T02:00:00Z',
  updated_at: '2026-11-12T02:00:00Z',
  items: [{
    id: 'item-001',
    drug_name: 'Paracetamol',
    strength: '500mg',
    dosage_form: 'Tablet',
    dose_amount: 1,
    dose_unit: 'tablet',
    frequency: 'BID',
    duration_days: 3,
    route: 'Oral',
    legal_category: 'OTC',
  }],
  findings: [],
};

const transaction: DispensingTransaction = {
  id: 'tx-001',
  transaction_number: 'DSP-2026-001',
  patient_name: 'PT-2026-001',
  consultation_id: consultation.id,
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

describe('DispensingHandoverModal', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('does not infer quantities and blocks handover when FEFO stock is insufficient', async () => {
    vi.spyOn(api.dispensing, 'createFromConsultation').mockResolvedValue(transaction);
    const allocation = vi.spyOn(api.dispensing, 'getFefoAllocation').mockResolvedValue({
      medicine_name: 'Paracetamol',
      requested_quantity: 3,
      allocated_quantity: 2,
      is_fully_allocated: false,
      allocations: [],
    });

    render(
      <DispensingHandoverModal
        isOpen
        onClose={vi.fn()}
        consultation={consultation}
        onDispensingCompleted={vi.fn()}
      />
    );

    const quantity = await screen.findByLabelText('Quantity to dispense for Paracetamol');
    expect(quantity).toHaveValue(null);
    expect(allocation).not.toHaveBeenCalled();

    fireEvent.change(quantity, { target: { value: '3' } });
    fireEvent.click(screen.getByRole('button', { name: /Allocate FEFO/i }));
    await waitFor(() => expect(allocation).toHaveBeenCalledWith('Paracetamol', 3));
    expect(await screen.findByText(/Insufficient eligible stock for Paracetamol/i)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Authorize & Deduct Inventory/i })).toBeDisabled();
  });
});
