import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { api } from '../../services/api';
import { PharmacyAdministrationWorkspace } from './PharmacyAdministrationWorkspace';
import { PharmacyProfile } from '../../types/patient';
import { StaffMember } from '../../types/staff';

vi.mock('../../context/AuthContext', () => ({
  useAuth: () => ({
    user: {
      id: 'chief-001',
      username: 'chief_demo',
      full_name: 'Chief Pharmacist',
      roles: ['chief_pharmacist'],
    },
  }),
}));

const profile: PharmacyProfile = {
  id: 'profile-001',
  name: 'Community Pharmacy',
  license_number: 'PC-GH-001',
  superintendent_pharmacist_name: 'Chief Pharmacist',
  superintendent_pharmacist_pin: 'PHARM-001',
  phone: '+233240000001',
  email: 'pharmacy@example.test',
  address: '1 Main Street',
  locality: 'Accra',
  is_active: true,
  customer_return_policy: 'QUARANTINE',
};

const createdStaff: StaffMember = {
  id: 'staff-001',
  username: 'new_pharmacist',
  email: 'new.pharmacist@example.test',
  full_name: 'New Pharmacist',
  roles: ['staff_pharmacist'],
  is_active: true,
  last_login_at: null,
  created_at: '2026-12-13T00:00:00Z',
};

describe('PharmacyAdministrationWorkspace', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(api.pharmacy, 'getProfile').mockResolvedValue(profile);
    vi.spyOn(api.pharmacy, 'updateProfile').mockResolvedValue(profile);
    vi.spyOn(api.staff, 'list')
      .mockResolvedValueOnce([])
      .mockResolvedValueOnce([createdStaff]);
    vi.spyOn(api.staff, 'create').mockResolvedValue(createdStaff);
  });

  it('creates a staff account and refreshes the directory', async () => {
    render(<PharmacyAdministrationWorkspace />);

    await screen.findByRole('heading', { name: 'Operating Pharmacy Details' });
    fireEvent.click(screen.getByRole('button', { name: /Staff Accounts/i }));

    fireEvent.change(screen.getByLabelText('Username'), { target: { value: 'new_pharmacist' } });
    fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'new.pharmacist@example.test' } });
    fireEvent.change(screen.getByLabelText('Full name'), { target: { value: 'New Pharmacist' } });
    fireEvent.change(screen.getByLabelText('Initial password (12+ characters)'), {
      target: { value: 'InitialStaffPassword123!' },
    });
    fireEvent.click(screen.getByRole('button', { name: 'Create Staff Account' }));

    await waitFor(() => {
      expect(api.staff.create).toHaveBeenCalledWith(
        expect.objectContaining({
          username: 'new_pharmacist',
          email: 'new.pharmacist@example.test',
          full_name: 'New Pharmacist',
          role_ids: ['staff_pharmacist'],
        })
      );
    });
    expect(await screen.findByText(/Staff account created/i)).toBeInTheDocument();
    expect(await screen.findByText('New Pharmacist')).toBeInTheDocument();
  });

  it('saves pharmacy profile changes', async () => {
    const updatedProfile = { ...profile, name: 'Updated Community Pharmacy' };
    const updateProfile = vi.spyOn(api.pharmacy, 'updateProfile').mockResolvedValueOnce(updatedProfile);
    render(<PharmacyAdministrationWorkspace />);
    const nameInput = await screen.findByLabelText('Pharmacy name');
    fireEvent.change(nameInput, { target: { value: 'Updated Community Pharmacy' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save Pharmacy Profile' }));

    await waitFor(() => {
      expect(updateProfile).toHaveBeenCalledWith(
        expect.objectContaining({ name: 'Updated Community Pharmacy' })
      );
    });
    expect(await screen.findByRole('status')).toHaveTextContent('Pharmacy profile saved.');
    expect(nameInput).toHaveValue(updatedProfile.name);
  });

  it('lets the Chief Pharmacist configure the enforced customer-return policy', async () => {
    render(<PharmacyAdministrationWorkspace />);
    const policy = await screen.findByLabelText(/Customer-return stock disposition/i);
    fireEvent.change(policy, { target: { value: 'RESTOCK_IF_UNEXPIRED' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save Pharmacy Profile' }));

    await waitFor(() => {
      expect(api.pharmacy.updateProfile).toHaveBeenCalledWith(
        expect.objectContaining({ customer_return_policy: 'RESTOCK_IF_UNEXPIRED' })
      );
    });
  });
});
