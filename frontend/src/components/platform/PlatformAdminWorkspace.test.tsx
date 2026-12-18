import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { api } from '../../services/api';
import { PlatformAdminWorkspace } from './PlatformAdminWorkspace';
import { PlatformPharmacy, PlatformUsageReport } from '../../types/platform';

const pharmacy: PlatformPharmacy = {
  id: 'ph-1',
  name: 'Osu Community Pharmacy',
  license_number: 'LIC-1',
  locality: 'Accra',
  phone: '0200000000',
  email: 'osu@example.test',
  is_active: true,
  is_demo: false,
  created_at: '2026-12-01T00:00:00Z',
  staff_count: 3,
  active_staff_count: 3,
  chief_accounts: [
    { id: 'u-chief', username: 'chief_osu', full_name: 'Ama Owusu', is_active: true, must_change_password: false },
  ],
  last_activity_at: '2026-12-10T00:00:00Z',
};

const usageRow = {
  pharmacy_id: 'ph-1',
  pharmacy_name: 'Osu Community Pharmacy',
  is_active: true,
  patients_registered: 4,
  consultations: 7,
  prescription_scans: 2,
  prescriptions_verified: 5,
  dispensings_completed: 6,
  active_staff: 3,
  ai_requests: 12,
  ai_input_tokens: 14400,
  ai_output_tokens: 3600,
  ai_estimated_cost_usd: 0.0972,
  ai_unpriced_requests: 0,
};

const usage: PlatformUsageReport = {
  month: '2026-12',
  period_start: '2026-12-01T00:00:00Z',
  period_end: '2027-01-01T00:00:00Z',
  pharmacies: [usageRow],
  totals: { ...usageRow, pharmacy_id: 'all', pharmacy_name: 'All pharmacies' },
  pricing_note: 'AI cost is an estimate.',
};

describe('PlatformAdminWorkspace', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(api.platform, 'listPharmacies').mockResolvedValue([pharmacy]);
    vi.spyOn(api.platform, 'usage').mockResolvedValue(usage);
    vi.spyOn(api.platform, 'auditLog').mockResolvedValue([]);
    vi.spyOn(window, 'confirm').mockReturnValue(true);
  });

  it('lists pharmacies with their chief accounts', async () => {
    render(<PlatformAdminWorkspace />);
    const card = await screen.findByTestId('platform-pharmacy');
    expect(card).toHaveTextContent('Osu Community Pharmacy');
    expect(card).toHaveTextContent('@chief_osu');
    expect(card).toHaveTextContent('3 of 3 staff active');
  });

  it('registers a pharmacy and shows the one-time chief password', async () => {
    const register = vi.spyOn(api.platform, 'registerPharmacy').mockResolvedValue({
      pharmacy: { ...pharmacy, id: 'ph-2', name: 'Kumasi Pharmacy' },
      chief_username: 'chief_kumasi',
      temporary_password: 'abcd-efgh-jkmn-pqrs',
    });
    render(<PlatformAdminWorkspace />);
    await screen.findByTestId('platform-pharmacy');

    const labels = [
      'Pharmacy name', 'Licence number', 'Address', 'Town / locality', 'Pharmacy phone', 'Pharmacy email',
      'Superintendent pharmacist', 'Superintendent PIN', 'Chief pharmacist full name', 'Chief username', 'Chief email',
    ];
    for (const label of labels) {
      const value = label.includes('email') ? 'x@example.test' : `${label} value`;
      fireEvent.change(screen.getByLabelText(label), { target: { value } });
    }
    fireEvent.click(screen.getByRole('button', { name: 'Register pharmacy' }));

    await waitFor(() => expect(register).toHaveBeenCalledTimes(1));
    expect(register.mock.calls[0][0].name).toBe('Pharmacy name value');
    expect(await screen.findByTestId('credential-username')).toHaveTextContent('chief_kumasi');
    expect(screen.getByTestId('credential-password')).toHaveTextContent('abcd-efgh-jkmn-pqrs');

    fireEvent.click(screen.getByRole('button', { name: 'I have saved it' }));
    expect(screen.queryByTestId('credential-password')).not.toBeInTheDocument();
  });

  it('suspends a pharmacy after confirmation', async () => {
    const setActive = vi.spyOn(api.platform, 'setPharmacyActive').mockResolvedValue({ ...pharmacy, is_active: false });
    render(<PlatformAdminWorkspace />);
    const card = await screen.findByTestId('platform-pharmacy');
    fireEvent.click(within(card).getByRole('button', { name: 'Suspend' }));
    await waitFor(() => expect(setActive).toHaveBeenCalledWith('ph-1', false));
    expect(await within(card).findByText('Suspended')).toBeInTheDocument();
  });

  it('resets a chief password and shows the new temporary password', async () => {
    vi.spyOn(api.platform, 'resetChiefPassword').mockResolvedValue({
      username: 'chief_osu',
      temporary_password: 'wxyz-2345-6789-abcd',
    });
    render(<PlatformAdminWorkspace />);
    const card = await screen.findByTestId('platform-pharmacy');
    fireEvent.click(within(card).getByRole('button', { name: /Reset password/ }));
    expect(await screen.findByTestId('credential-password')).toHaveTextContent('wxyz-2345-6789-abcd');
  });

  it('shows monthly usage with AI tokens and estimated cost', async () => {
    render(<PlatformAdminWorkspace />);
    await screen.findByTestId('platform-pharmacy');
    fireEvent.click(screen.getByRole('button', { name: /Usage/ }));
    const row = await screen.findByTestId('usage-row');
    expect(row).toHaveTextContent('Osu Community Pharmacy');
    expect(row).toHaveTextContent('14,400 / 3,600');
    expect(row).toHaveTextContent('$0.0972');
    expect(screen.getByTestId('usage-totals')).toHaveTextContent('All pharmacies');
    expect(api.platform.usage).toHaveBeenCalledWith(expect.stringMatching(/^\d{4}-\d{2}$/));
  });
});
