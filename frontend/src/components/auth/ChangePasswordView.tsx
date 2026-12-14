import React, { useState } from 'react';
import { AlertCircle, Lock } from 'lucide-react';
import { useAuth } from '../../context/AuthContext';
import { api } from '../../services/api';
import { Button } from '../common/Button';

const MIN_LENGTH = 12;

/** Shown after sign-in when the account still has a temporary password. */
export const ChangePasswordView: React.FC = () => {
  const { user, logout, refreshUser } = useAuth();
  const [currentPassword, setCurrentPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [isSaving, setIsSaving] = useState(false);

  const handleSubmit = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError(null);
    if (newPassword.length < MIN_LENGTH) {
      setError(`New password must be at least ${MIN_LENGTH} characters.`);
      return;
    }
    if (newPassword !== confirmPassword) {
      setError('New password and confirmation do not match.');
      return;
    }
    setIsSaving(true);
    try {
      await api.auth.changePassword(currentPassword, newPassword);
      await refreshUser();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Password could not be changed.');
    } finally {
      setIsSaving(false);
    }
  };

  const inputClass =
    'mt-1 block w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 dark:border-slate-700 dark:bg-slate-950 dark:text-white';

  return (
    <div className="flex flex-1 items-center justify-center p-6">
      <form
        onSubmit={handleSubmit}
        className="w-full max-w-md rounded-2xl border border-slate-200 bg-white p-6 shadow-sm dark:border-slate-800 dark:bg-slate-900"
      >
        <div className="mb-4 flex items-center gap-2">
          <Lock className="h-5 w-5 text-emerald-600" aria-hidden="true" />
          <h1 className="text-lg font-bold text-slate-900 dark:text-white">Choose your password</h1>
        </div>
        <p className="mb-4 text-sm text-slate-600 dark:text-slate-300">
          {user?.full_name ? `${user.full_name}, y` : 'Y'}ou signed in with a temporary password. Choose your own
          password to continue.
        </p>

        {error && (
          <div role="alert" className="mb-4 flex items-start gap-2 rounded-lg border border-red-300 bg-red-50 px-3 py-2 text-sm text-red-800 dark:border-red-900 dark:bg-red-950/40 dark:text-red-200">
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
            <span>{error}</span>
          </div>
        )}

        <label className="mb-3 block text-sm font-semibold text-slate-700 dark:text-slate-200">
          Temporary password
          <input type="password" autoComplete="current-password" required value={currentPassword}
            onChange={(e) => setCurrentPassword(e.target.value)} className={inputClass} />
        </label>
        <label className="mb-3 block text-sm font-semibold text-slate-700 dark:text-slate-200">
          New password (12+ characters)
          <input type="password" autoComplete="new-password" required minLength={MIN_LENGTH} value={newPassword}
            onChange={(e) => setNewPassword(e.target.value)} className={inputClass} />
        </label>
        <label className="mb-5 block text-sm font-semibold text-slate-700 dark:text-slate-200">
          Confirm new password
          <input type="password" autoComplete="new-password" required value={confirmPassword}
            onChange={(e) => setConfirmPassword(e.target.value)} className={inputClass} />
        </label>

        <Button type="submit" className="w-full" isLoading={isSaving}>
          Save password and continue
        </Button>
        <button
          type="button"
          onClick={() => void logout()}
          className="mt-3 w-full text-center text-xs text-slate-500 underline hover:text-slate-700 dark:text-slate-400"
        >
          Sign out
        </button>
      </form>
    </div>
  );
};
