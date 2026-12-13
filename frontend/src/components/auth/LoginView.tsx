import React, { useEffect, useState } from 'react';
import { AlertCircle, Eye, EyeOff, Lock, User as UserIcon } from 'lucide-react';
import { useAuth } from '../../context/AuthContext';
import { api } from '../../services/api';
import { Button } from '../common/Button';

export const LoginView: React.FC = () => {
  const { login, isLoading, error, clearError } = useAuth();
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [isPasswordVisible, setIsPasswordVisible] = useState(false);
  const [pharmacyName, setPharmacyName] = useState('PharmacyGuard');
  const [brandingError, setBrandingError] = useState<string | null>(null);

  useEffect(() => {
    let isMounted = true;
    api.pharmacy.getBranding()
      .then((branding) => {
        if (isMounted) setPharmacyName(branding.name);
      })
      .catch(() => {
        if (isMounted) setBrandingError('Pharmacy details could not be loaded.');
      });

    return () => {
      isMounted = false;
    };
  }, []);

  const handleSubmit = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!username.trim() || !password) return;
    try {
      const url = new URL(window.location.href);
      url.searchParams.delete('workspace');
      url.searchParams.delete('autologin');
      window.history.replaceState({}, '', url.toString());
      await login({ username: username.trim(), password });
    } catch {
      // The authentication context displays the sign-in error.
    }
  };

  return (
    <div className="flex w-full flex-1 items-center justify-center px-4 py-10 sm:px-6">
      <div className="w-full max-w-md rounded-2xl border border-slate-200 bg-white p-6 shadow-sm dark:border-slate-800 dark:bg-slate-900 sm:p-8">
        <div className="mb-7 text-center">
          <img
            src="/logo.png"
            alt=""
            className="mx-auto mb-4 h-16 w-16 object-contain"
          />
          <h2 className="text-2xl font-bold tracking-tight text-slate-900 dark:text-white">
            {pharmacyName}
          </h2>
          <p className="mt-1 text-sm text-slate-600 dark:text-slate-400">
            Sign in with the account provided by your pharmacy.
          </p>
          {brandingError && (
            <p className="mt-2 text-xs text-amber-700 dark:text-amber-300">{brandingError}</p>
          )}
        </div>

        {error && (
          <div
            role="alert"
            className="mb-5 flex items-start gap-2.5 rounded-xl border border-red-200 bg-red-50 p-3.5 text-sm text-red-700 dark:border-red-800 dark:bg-red-950/40 dark:text-red-300"
          >
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
            <span>{error}</span>
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-4">
          <label className="block">
            <span className="mb-1 block text-sm font-medium text-slate-700 dark:text-slate-300">
              Username
            </span>
            <span className="relative block">
              <UserIcon className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
              <input
                name="username"
                type="text"
                required
                autoComplete="username"
                value={username}
                onChange={(event) => {
                  clearError();
                  setUsername(event.target.value);
                }}
                disabled={isLoading}
                className="w-full rounded-lg border border-slate-300 bg-white py-2.5 pl-10 pr-3 text-sm text-slate-900 outline-none transition focus:border-sky-500 focus:ring-2 focus:ring-sky-500/20 dark:border-slate-700 dark:bg-slate-950 dark:text-white"
              />
            </span>
          </label>

          <label className="block">
            <span className="mb-1 block text-sm font-medium text-slate-700 dark:text-slate-300">
              Password
            </span>
            <span className="relative block">
              <Lock className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
              <input
                name="password"
                type={isPasswordVisible ? 'text' : 'password'}
                required
                autoComplete="current-password"
                value={password}
                onChange={(event) => {
                  clearError();
                  setPassword(event.target.value);
                }}
                disabled={isLoading}
                className="w-full rounded-lg border border-slate-300 bg-white py-2.5 pl-10 pr-12 text-sm text-slate-900 outline-none transition focus:border-sky-500 focus:ring-2 focus:ring-sky-500/20 dark:border-slate-700 dark:bg-slate-950 dark:text-white"
              />
              <button
                type="button"
                aria-label={isPasswordVisible ? 'Hide password' : 'Show password'}
                aria-pressed={isPasswordVisible}
                onClick={() => setIsPasswordVisible((visible) => !visible)}
                disabled={isLoading}
                className="absolute right-2 top-1/2 -translate-y-1/2 rounded-md p-1.5 text-slate-600 hover:bg-slate-100 hover:text-slate-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-600 dark:text-slate-300 dark:hover:bg-slate-800 dark:hover:text-white dark:focus-visible:ring-sky-400"
              >
                {isPasswordVisible
                  ? <EyeOff className="h-4 w-4" aria-hidden="true" />
                  : <Eye className="h-4 w-4" aria-hidden="true" />}
              </button>
            </span>
          </label>

          <Button
            type="submit"
            size="md"
            isLoading={isLoading}
            disabled={!username.trim() || !password}
            className="mt-2 w-full"
          >
            Sign in
          </Button>
        </form>
      </div>
    </div>
  );
};
