import React from 'react';
import { Activity, Award, GraduationCap, LogOut, User as UserIcon } from 'lucide-react';
import { useAuth } from '../../context/AuthContext';
import { UserRole } from '../../types/api';

export interface HeaderProps {
  currentWorkspace?: 'staff' | 'chief' | 'student';
  onNavigateWorkspace?: (workspace: 'staff' | 'chief' | 'student') => void;
}

const roleDisplayMap: Record<
  UserRole,
  {
    label: string;
    icon: React.ComponentType<{ className?: string }>;
    workspace: 'staff' | 'chief' | 'student';
  }
> = {
  staff_pharmacist: { label: 'Pharmacy team', icon: Activity, workspace: 'staff' },
  chief_pharmacist: { label: 'Chief pharmacist', icon: Award, workspace: 'chief' },
  pharmacy_student: { label: 'Student learning', icon: GraduationCap, workspace: 'student' },
};

const workspaceLabels = {
  staff: 'Pharmacy team',
  chief: 'Chief pharmacist',
  student: 'Student learning',
};

export const Header: React.FC<HeaderProps> = ({ currentWorkspace, onNavigateWorkspace }) => {
  const { user, logout } = useAuth();
  const authorizedWorkspaces =
    user?.roles.filter((role): role is UserRole => role in roleDisplayMap) ?? [];

  return (
    <header className="border-b border-slate-200 bg-white px-3 py-2.5 shadow-xs transition-colors dark:border-slate-800 dark:bg-slate-900 sm:px-6 sm:py-3">
      <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3 sm:gap-4">
        <div className="flex min-w-0 items-center gap-2.5 sm:gap-3">
          <img
            src="/logo.png"
            alt="PharmacyGuard"
            className="h-7 w-7 shrink-0 object-contain sm:h-9 sm:w-9"
          />
          <div className="min-w-0">
            <h1 className="text-sm font-black leading-none tracking-tight sm:text-lg">
              <span className="text-sky-700 dark:text-sky-400">PHARMACY</span>
              <span className="text-blue-700 dark:text-blue-400">GUARD</span>
            </h1>
            <p className="mt-1 hidden text-[10px] leading-tight text-slate-500 dark:text-slate-400 sm:block">
              Pharmacy care and learning
            </p>
          </div>
        </div>

        {authorizedWorkspaces.length > 1 && onNavigateWorkspace && (
          <nav aria-label="Your workspaces" className="flex flex-wrap items-center gap-1">
            {authorizedWorkspaces.map((role) => {
              const config = roleDisplayMap[role];
              const Icon = config.icon;
              const isActive = currentWorkspace === config.workspace;
              return (
                <button
                  key={role}
                  type="button"
                  aria-pressed={isActive}
                  onClick={() => onNavigateWorkspace(config.workspace)}
                  className={`inline-flex items-center gap-1.5 rounded-md px-2.5 py-1.5 text-xs font-medium transition-colors ${
                    isActive
                      ? 'bg-sky-100 text-sky-900 dark:bg-sky-950 dark:text-sky-200'
                      : 'text-slate-600 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-slate-800'
                  }`}
                >
                  <Icon className="h-3.5 w-3.5" />
                  {config.label}
                </button>
              );
            })}
          </nav>
        )}

        {user && (
          <div className="flex shrink-0 items-center gap-2 sm:gap-3">
            <div className="flex items-center gap-2 text-right">
              <div>
                <p className="text-xs font-medium leading-tight text-slate-900 dark:text-white">
                  {user.full_name}
                </p>
                <p className="text-[11px] leading-tight text-slate-500 dark:text-slate-400">
                  {currentWorkspace ? workspaceLabels[currentWorkspace] : user.username}
                </p>
              </div>
              <div className="flex h-8 w-8 items-center justify-center rounded-full bg-slate-200 text-slate-700 dark:bg-slate-700 dark:text-slate-200">
                <UserIcon className="h-4 w-4" />
              </div>
            </div>
            <button
              type="button"
              onClick={() => void logout()}
              title="Sign out"
              className="rounded-lg p-2 text-slate-500 transition-colors hover:bg-slate-100 hover:text-red-600 dark:text-slate-400 dark:hover:bg-slate-800 dark:hover:text-red-400"
              aria-label="Sign out"
            >
              <LogOut className="h-4 w-4" />
            </button>
          </div>
        )}
      </div>
    </header>
  );
};
