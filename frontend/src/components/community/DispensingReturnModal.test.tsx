import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { api } from '../../services/api';
import { DispensingTransaction } from '../../types/inventory_v2';
import { DispensingReturnModal } from './DispensingReturnModal';

const transaction: DispensingTransaction = {
  id: 'tx-001',
  transaction_number: 'DSP-2026-001',
  patient_name: 'Registry patient',
  status: 'DISPENSED',
  authorized_by_name: 'Pharmacist',
  supervising_pharmacist_pin: 'PHARM-001',
  authorized_at: '2026-11-12T02:00:00Z',
  total_amount_cents: 500,
  payment_status: 'PAID',
  items: [{
    id: 'line-001',
    batch_id: 'batch-001',
    batch_number: 'LOT-001',
    expiry_date: '2027-01-01',
    medicine_name: 'Paracetamol',
    dosage_form: 'Tablet',
    quantity_authorized: 5,
    quantity_dispensed: 5,
    unit_price_cents: 100,
  }],
  created_at: '2026-11-12T02:00:00Z',
  updated_at: '2026-11-12T02:00:00Z',
};

describe('DispensingReturnModal', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('submits explicit return quantities with a stable idempotency key', async () => {
    vi.spyOn(api.dispensing, 'recordReturn').mockResolvedValue({
      id: 'return-001',
      transaction_id: transaction.id,
      reason: 'Sealed unused units',
      policy_at_return: 'QUARANTINE',
      is_reversal: false,
      items: [{ dispensing_item_id: 'line-001', quantity_returned: 2, disposition: 'QUARANTINED' }],
      created_at: '2026-11-12T03:00:00Z',
    });
    vi.spyOn(api.dispensing, 'get').mockResolvedValue({
      ...transaction,
      status: 'PARTIALLY_RETURNED',
    });
    const onCompleted = vi.fn();

    render(<DispensingReturnModal transaction={transaction} onClose={vi.fn()} onCompleted={onCompleted} />);
    fireEvent.change(screen.getByLabelText('Reason'), { target: { value: 'Sealed unused units' } });
    fireEvent.change(screen.getByLabelText(/Return quantity for Paracetamol/), { target: { value: '2' } });
    fireEvent.click(screen.getByRole('button', { name: /Record Selected Return/i }));

    await waitFor(() => {
      expect(api.dispensing.recordReturn).toHaveBeenCalledWith(
        transaction.id,
        expect.objectContaining({
          reason: 'Sealed unused units',
          items: [{ dispensing_item_id: 'line-001', quantity_returned: 2 }],
          idempotency_key: expect.any(String),
        })
      );
      expect(onCompleted).toHaveBeenCalledWith(
        expect.objectContaining({ status: 'PARTIALLY_RETURNED' }),
        expect.stringContaining('Chief Pharmacist policy')
      );
    });
  });
});
