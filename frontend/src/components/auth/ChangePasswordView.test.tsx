import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { api } from '../../services/api';
import { ChangePasswordView } from './ChangePasswordView';

const refreshUser = vi.fn().mockResolvedValue(undefined);
const logout = vi.fn();

vi.mock('../../context/AuthContext', () => ({
  useAuth: () => ({
    user: { id: 'u1', full_name: 'Ama Mensah', roles: ['staff_pharmacist'], must_change_password: true },
    refreshUser,
    logout,
  }),
}));

describe('ChangePasswordView', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    refreshUser.mockClear();
  });

  const fill = (current: string, next: string, confirm: string) => {
    fireEvent.change(screen.getByLabelText(/Temporary password/i), { target: { value: current } });
    fireEvent.change(screen.getByLabelText(/New password \(12\+/i), { target: { value: next } });
    fireEvent.change(screen.getByLabelText(/Confirm new password/i), { target: { value: confirm } });
  };

  it('rejects mismatched confirmation without calling the API', async () => {
    const spy = vi.spyOn(api.auth, 'changePassword');
    render(<ChangePasswordView />);
    fill('TemporaryPass123!', 'BrandNewPassword456!', 'Different456789!!');
    fireEvent.click(screen.getByRole('button', { name: /Save password/i }));
    expect(await screen.findByRole('alert')).toHaveTextContent(/do not match/i);
    expect(spy).not.toHaveBeenCalled();
  });

  it('changes the password and refreshes the session', async () => {
    const spy = vi.spyOn(api.auth, 'changePassword').mockResolvedValue({ status: 'password_changed' });
    render(<ChangePasswordView />);
    fill('TemporaryPass123!', 'BrandNewPassword456!', 'BrandNewPassword456!');
    fireEvent.click(screen.getByRole('button', { name: /Save password/i }));
    await waitFor(() => expect(refreshUser).toHaveBeenCalled());
    expect(spy).toHaveBeenCalledWith('TemporaryPass123!', 'BrandNewPassword456!');
  });
});
