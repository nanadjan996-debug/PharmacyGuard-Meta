import { afterEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { api } from '../../services/api';
import { OperationsReport } from './OperationsReport';
import { OperationsReport as OperationsReportData } from '../../types/reports';

const reportFixture: OperationsReportData = {
  start_date: '2026-02-01',
  end_date: '2026-02-28',
  consultations: { total: 4, counts: { COMPLETED: 3, REFERRED: 1 } },
  prescription_scans: { total: 2, counts: { DISPENSED: 2 } },
  legacy_prescriptions: { total: 0, counts: {} },
  referrals: 1,
  dispensing: { total: 3, counts: { DISPENSED: 3 } },
  completed_dispensing_transactions: 3,
  units_dispensed: 24,
  customer_returns: { total: 1, counts: { customer_return: 1 } },
  returned_units: 2,
  return_dispositions: { QUARANTINE: 2 },
  inventory_movements: { total: 2, counts: { DISPENSING_DEDUCTION: 2 } },
  inventory_quantity_delta_by_type: { DISPENSING_DEDUCTION: -24 },
  pharmacist_reviews: { total: 2, counts: { ACCEPT: 2 } },
  audit_events: { total: 5, counts: { LOGIN_SUCCESS: 5 } },
};

const originalCreateObjectURL = Object.getOwnPropertyDescriptor(URL, 'createObjectURL');

afterEach(() => {
  vi.restoreAllMocks();
  if (originalCreateObjectURL) {
    Object.defineProperty(URL, 'createObjectURL', originalCreateObjectURL);
  } else {
    Reflect.deleteProperty(URL, 'createObjectURL');
  }
});

describe('OperationsReport', () => {
  it('renders aggregate results and offers a CSV export', async () => {
    vi.spyOn(api.reports, 'getOperationsReport').mockResolvedValue(reportFixture);
    Object.defineProperty(URL, 'createObjectURL', {
      configurable: true,
      value: vi.fn(() => 'blob:operations-report'),
    });
    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined);

    render(<OperationsReport />);

    expect(await screen.findByText('Pharmacy Operational Report')).toBeInTheDocument();
    expect(screen.getByText('Consultations by status')).toBeInTheDocument();
    expect(screen.getByText('Units dispensed')).toBeInTheDocument();
    expect(screen.getByText(/No patient names, identifiers, or clinical notes/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /export csv/i }));
    await waitFor(() => expect(clickSpy).toHaveBeenCalledOnce());
    expect(URL.createObjectURL).toHaveBeenCalledOnce();
  });
});
