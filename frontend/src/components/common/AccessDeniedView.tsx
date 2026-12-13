import React from 'react';
import { ArrowLeft, ShieldAlert } from 'lucide-react';
import { Button } from './Button';
import { useAuth } from '../../context/AuthContext';
import { UserRole } from '../../types/api';

export interface AccessDeniedViewProps {
  requestedWorkspace: string;
  requiredRole: UserRole | string;
  onNavigateHome: () => void;
}

const roleNames: Record<string, string> = {
  staff_pharmacist: 'a pharmacy team member',
  chief_pharmacist: 'the Chief Pharmacist',
  pharmacy_student: 'a pharmacy student',
  staff: 'the pharmacy team',
  chief: 'the Chief Pharmacist',
  student: 'student learning',
};

export const AccessDeniedView: React.FC<AccessDeniedViewProps> = ({
  requestedWorkspace,
  requiredRole,
  onNavigateHome,
}) => {
  const { user } = useAuth();
  const requiredRoleLabel = roleNames[requiredRole] || 'an authorized team member';
  const workspaceLabel = roleNames[requestedWorkspace] || 'this area';

  return (
    <div
      role="region"
      aria-label="Access restricted"
      className="flex w-full max-w-4xl flex-1 flex-col items-center justify-center px-4 py-12 text-center sm:px-6"
    >
      <div className="mb-5 rounded-2xl border border-amber-200 bg-amber-50 p-4 text-amber-700 dark:border-amber-900 dark:bg-amber-950/40 dark:text-amber-300">
        <ShieldAlert className="h-12 w-12" aria-hidden="true" />
      </div>
      <h2 className="mb-2 text-2xl font-bold tracking-tight text-slate-900 dark:text-white">
        This area is not available for your sign-in
      </h2>
      <p className="mb-6 max-w-lg text-sm leading-relaxed text-slate-600 dark:text-slate-400">
        {user?.full_name ? `You’re signed in as ${user.full_name}. ` : ''}
        {workspaceLabel} is available to {requiredRoleLabel}. You can return to an area available to you.
      </p>
      <Button
        variant="primary"
        size="md"
        icon={<ArrowLeft className="h-4 w-4" />}
        onClick={onNavigateHome}
      >
        Return to my workspace
      </Button>
    </div>
  );
};
