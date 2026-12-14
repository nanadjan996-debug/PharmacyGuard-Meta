import React, { FormEvent, useCallback, useEffect, useMemo, useState } from 'react';
import { Building2, RefreshCw, ShieldCheck, UserPlus, Users } from 'lucide-react';
import { api } from '../../services/api';
import { useAuth } from '../../context/AuthContext';
import { PharmacyProfile } from '../../types/patient';
import { StaffCreatePayload, StaffMember, StaffRoleId } from '../../types/staff';
import { Button } from '../common/Button';

const roleOptions: { id: StaffRoleId; label: string }[] = [
  { id: 'staff_pharmacist', label: 'Staff Pharmacist' },
  { id: 'pharmacy_technician', label: 'Pharmacy Technician' },
  { id: 'cashier', label: 'Cashier' },
  { id: 'pharmacy_student', label: 'Pharmacy Student' },
  { id: 'pharmacy_admin', label: 'Pharmacy Administrator' },
  { id: 'chief_pharmacist', label: 'Chief Pharmacist' },
];

const profileFields: { key: keyof PharmacyProfile; label: string }[] = [
  { key: 'name', label: 'Pharmacy name' },
  { key: 'license_number', label: 'Pharmacy license number' },
  { key: 'superintendent_pharmacist_name', label: 'Superintendent pharmacist' },
  { key: 'superintendent_pharmacist_pin', label: 'Superintendent pharmacist PIN' },
  { key: 'phone', label: 'Phone' },
  { key: 'email', label: 'Email' },
  { key: 'address', label: 'Street address' },
  { key: 'locality', label: 'Locality' },
];

const emptyCreateForm: StaffCreatePayload = {
  username: '',
  email: '',
  full_name: '',
  password: '',
  phone_number: '',
  professional_pin: '',
  qualification: '',
  role_ids: ['staff_pharmacist'],
};

const fieldClassName =
  'w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 px-3 py-2 text-sm text-slate-900 dark:text-slate-100 focus:border-sky-500 focus:outline-none focus:ring-2 focus:ring-sky-500/20';

const labelClassName = 'block text-xs font-semibold text-slate-600 dark:text-slate-300 mb-1';

export const PharmacyAdministrationWorkspace: React.FC = () => {
  const { user } = useAuth();
  const isChief = user?.roles.includes('chief_pharmacist') ?? false;
  const [activeTab, setActiveTab] = useState<'profile' | 'staff'>('profile');
  const [profile, setProfile] = useState<PharmacyProfile | null>(null);
  const [profileDraft, setProfileDraft] = useState<PharmacyProfile | null>(null);
  const [staff, setStaff] = useState<StaffMember[]>([]);
  const [roleDrafts, setRoleDrafts] = useState<Record<string, StaffRoleId[]>>({});
  const [activeDrafts, setActiveDrafts] = useState<Record<string, boolean>>({});
  const [createForm, setCreateForm] = useState<StaffCreatePayload>(emptyCreateForm);
  const [resetTargetId, setResetTargetId] = useState<string | null>(null);
  const [resetPasswordDraft, setResetPasswordDraft] = useState('');
  const [isLoading, setIsLoading] = useState(true);
  const [isSaving, setIsSaving] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [successMessage, setSuccessMessage] = useState<string | null>(null);

  const availableRoles = useMemo(
    () => roleOptions.filter((role) => isChief || !['pharmacy_admin', 'chief_pharmacist'].includes(role.id)),
    [isChief]
  );

  const loadData = useCallback(async () => {
    setIsLoading(true);
    setErrorMessage(null);
    try {
      const [profileData, staffData] = await Promise.all([
        api.pharmacy.getProfile(),
        api.staff.list(),
      ]);
      setProfile(profileData);
      setProfileDraft(profileData);
      setStaff(staffData);
      setRoleDrafts(Object.fromEntries(staffData.map((member) => [member.id, member.roles])));
      setActiveDrafts(Object.fromEntries(staffData.map((member) => [member.id, member.is_active])));
    } catch (error) {
      setErrorMessage(error instanceof Error ? error.message : 'Failed to load pharmacy administration data.');
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const saveProfile = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!profileDraft) return;
    setIsSaving(true);
    setErrorMessage(null);
    setSuccessMessage(null);
    try {
      const profilePayload: Partial<PharmacyProfile> = { ...profileDraft };
      if (!isChief) delete profilePayload.customer_return_policy;
      const updated = await api.pharmacy.updateProfile(profilePayload);
      setProfile(updated);
      setProfileDraft(updated);
      setSuccessMessage('Pharmacy profile saved.');
    } catch (error) {
      setErrorMessage(error instanceof Error ? error.message : 'Failed to save pharmacy profile.');
    } finally {
      setIsSaving(false);
    }
  };

  const createStaff = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setIsSaving(true);
    setErrorMessage(null);
    setSuccessMessage(null);
    try {
      await api.staff.create(createForm);
      setCreateForm(emptyCreateForm);
      await loadData();
      setSuccessMessage('Staff account created. Share the temporary password securely; the team member will choose their own at first sign-in.');
    } catch (error) {
      setErrorMessage(error instanceof Error ? error.message : 'Failed to create staff account.');
    } finally {
      setIsSaving(false);
    }
  };

  const saveStaff = async (member: StaffMember) => {
    setIsSaving(true);
    setErrorMessage(null);
    setSuccessMessage(null);
    try {
      const updated = await api.staff.update(member.id, {
        role_ids: roleDrafts[member.id],
        is_active: activeDrafts[member.id],
      });
      setStaff((previous) => previous.map((entry) => (entry.id === member.id ? updated : entry)));
      setRoleDrafts((previous) => ({ ...previous, [member.id]: updated.roles }));
      setActiveDrafts((previous) => ({ ...previous, [member.id]: updated.is_active }));
      setSuccessMessage(`Staff account @${updated.username} updated.`);
    } catch (error) {
      setErrorMessage(error instanceof Error ? error.message : 'Failed to update staff account.');
    } finally {
      setIsSaving(false);
    }
  };

  const resetPassword = async (member: StaffMember) => {
    setIsSaving(true);
    setErrorMessage(null);
    setSuccessMessage(null);
    try {
      const updated = await api.staff.resetPassword(member.id, resetPasswordDraft);
      setStaff((previous) => previous.map((entry) => (entry.id === member.id ? updated : entry)));
      setResetTargetId(null);
      setResetPasswordDraft('');
      setSuccessMessage(`Temporary password set for @${updated.username}. They must choose a new password at next sign-in.`);
    } catch (error) {
      setErrorMessage(error instanceof Error ? error.message : 'Failed to reset password.');
    } finally {
      setIsSaving(false);
    }
  };

  const toggleRole = (role: StaffRoleId) => {
    setCreateForm((previous) => ({
      ...previous,
      role_ids: previous.role_ids.includes(role)
        ? previous.role_ids.filter((current) => current !== role)
        : [...previous.role_ids, role],
    }));
  };

  const canEditStaff = (member: StaffMember) => {
    const isPrivileged = member.roles.some((role) => role === 'pharmacy_admin' || role === 'chief_pharmacist');
    return member.id !== user?.id && (isChief || !isPrivileged);
  };

  return (
    <div className="flex-1 max-w-7xl mx-auto w-full px-4 sm:px-6 py-6 space-y-6">
      <header className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-5 shadow-sm">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex items-start gap-3">
            <div className="rounded-xl bg-sky-50 dark:bg-sky-950/50 p-2.5 text-sky-700 dark:text-sky-300">
              <ShieldCheck className="h-5 w-5" />
            </div>
            <div>
              <h2 className="text-xl font-bold text-slate-900 dark:text-white">Pharmacy Administration</h2>
              <p className="mt-1 text-sm text-slate-500 dark:text-slate-400">
                Manage pharmacy details and staff access. Changes are recorded in the audit log.
              </p>
            </div>
          </div>
          <Button variant="outline" size="sm" onClick={() => void loadData()} isLoading={isLoading} icon={<RefreshCw className="h-4 w-4" />}>
            Refresh
          </Button>
        </div>
        <div className="mt-5 flex gap-2 border-b border-slate-200 dark:border-slate-800">
          <button
            type="button"
            onClick={() => setActiveTab('profile')}
            className={`flex items-center gap-2 border-b-2 px-3 py-2 text-sm font-semibold ${
              activeTab === 'profile'
                ? 'border-sky-600 text-sky-700 dark:text-sky-300'
                : 'border-transparent text-slate-500 hover:text-slate-800 dark:hover:text-slate-200'
            }`}
          >
            <Building2 className="h-4 w-4" /> Pharmacy Profile
          </button>
          <button
            type="button"
            onClick={() => setActiveTab('staff')}
            className={`flex items-center gap-2 border-b-2 px-3 py-2 text-sm font-semibold ${
              activeTab === 'staff'
                ? 'border-sky-600 text-sky-700 dark:text-sky-300'
                : 'border-transparent text-slate-500 hover:text-slate-800 dark:hover:text-slate-200'
            }`}
          >
            <Users className="h-4 w-4" /> Staff Accounts
          </button>
        </div>
      </header>

      {errorMessage && (
        <div role="alert" className="rounded-lg border border-red-300 bg-red-50 px-4 py-3 text-sm text-red-800 dark:border-red-900 dark:bg-red-950/40 dark:text-red-200">
          {errorMessage}
        </div>
      )}
      {successMessage && (
        <div role="status" className="rounded-lg border border-emerald-300 bg-emerald-50 px-4 py-3 text-sm text-emerald-800 dark:border-emerald-900 dark:bg-emerald-950/40 dark:text-emerald-200">
          {successMessage}
        </div>
      )}

      {isLoading ? (
        <div role="status" className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-6 text-sm text-slate-500">
          Loading pharmacy administration…
        </div>
      ) : activeTab === 'profile' ? (
        <form onSubmit={saveProfile} className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-5 shadow-sm">
          <h3 className="mb-4 text-base font-bold text-slate-900 dark:text-white">Operating Pharmacy Details</h3>
          {profileDraft && (
            <div className="grid gap-4 sm:grid-cols-2">
              {profileFields.map(({ key, label }) => (
                <label key={key}>
                  <span className={labelClassName}>{label}</span>
                  <input
                    className={fieldClassName}
                    value={String(profileDraft[key] ?? '')}
                    onChange={(event) => setProfileDraft((previous) => previous ? { ...previous, [key]: event.target.value } : previous)}
                    required
                    maxLength={255}
                  />
                </label>
              ))}
              <label className="sm:col-span-2">
                <span className={labelClassName}>Customer-return stock disposition (Chief Pharmacist only)</span>
                <select
                  className={fieldClassName}
                  value={profileDraft.customer_return_policy || 'QUARANTINE'}
                  onChange={(event) =>
                    setProfileDraft((previous) =>
                      previous
                        ? {
                            ...previous,
                            customer_return_policy: event.target.value as PharmacyProfile['customer_return_policy'],
                          }
                        : previous
                    )
                  }
                  disabled={!isChief}
                >
                  <option value="QUARANTINE">Quarantine all returned medicine (default)</option>
                  <option value="RESTOCK_IF_UNEXPIRED">Restock only when original batch is active and unexpired</option>
                </select>
                <span className="mt-1 block text-xs text-slate-500 dark:text-slate-400">
                  Staff pharmacists cannot override this policy when recording a return. Expired or quarantined batches stay quarantined.
                </span>
              </label>
            </div>
          )}
          <div className="mt-5 flex justify-end">
            <Button type="submit" isLoading={isSaving} disabled={!profile || !profileDraft}>
              Save Pharmacy Profile
            </Button>
          </div>
        </form>
      ) : (
        <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.15fr)]">
          <form onSubmit={createStaff} className="h-fit rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-5 shadow-sm">
            <div className="mb-4 flex items-center gap-2">
              <UserPlus className="h-5 w-5 text-sky-600 dark:text-sky-400" />
              <h3 className="text-base font-bold text-slate-900 dark:text-white">Provision Staff Account</h3>
            </div>
            <p className="mb-4 text-xs text-slate-500 dark:text-slate-400">
              Set the initial password and share it with the team member through a secure, separate channel.
            </p>
            <div className="grid gap-3 sm:grid-cols-2">
              {([
                ['username', 'Username', 'text'],
                ['email', 'Email', 'email'],
                ['full_name', 'Full name', 'text'],
                ['password', 'Initial password (12+ characters)', 'password'],
                ['phone_number', 'Phone (optional)', 'tel'],
                ['professional_pin', 'Professional PIN (optional)', 'text'],
                ['qualification', 'Qualification (optional)', 'text'],
              ] as const).map(([key, label, type]) => (
                <label key={key} className={key === 'password' ? 'sm:col-span-2' : ''}>
                  <span className={labelClassName}>{label}</span>
                  <input
                    className={fieldClassName}
                    type={type}
                    value={createForm[key] ?? ''}
                    onChange={(event) => setCreateForm((previous) => ({ ...previous, [key]: event.target.value }))}
                    required={!['phone_number', 'professional_pin', 'qualification'].includes(key)}
                    minLength={key === 'password' ? 12 : undefined}
                    autoComplete={key === 'password' ? 'new-password' : undefined}
                  />
                </label>
              ))}
            </div>
            <fieldset className="mt-4">
              <legend className={labelClassName}>Assigned roles</legend>
              <div className="grid gap-2 sm:grid-cols-2">
                {availableRoles.map((role) => (
                  <label key={role.id} className="flex items-center gap-2 text-sm text-slate-700 dark:text-slate-300">
                    <input
                      type="checkbox"
                      checked={createForm.role_ids.includes(role.id)}
                      onChange={() => toggleRole(role.id)}
                    />
                    {role.label}
                  </label>
                ))}
              </div>
            </fieldset>
            {!isChief && (
              <p className="mt-3 rounded-lg bg-amber-50 p-2.5 text-xs text-amber-900 dark:bg-amber-950/40 dark:text-amber-200">
                Only the Chief Pharmacist can assign pharmacy administrator or chief pharmacist access.
              </p>
            )}
            <Button type="submit" className="mt-5 w-full" isLoading={isSaving} disabled={createForm.role_ids.length === 0}>
              Create Staff Account
            </Button>
          </form>

          <section className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-5 shadow-sm">
            <h3 className="mb-4 text-base font-bold text-slate-900 dark:text-white">Staff Directory</h3>
            {staff.length === 0 ? (
              <p className="text-sm text-slate-500">No staff accounts found.</p>
            ) : (
              <div className="space-y-4">
                {staff.map((member) => {
                  const editable = canEditStaff(member);
                  const selectedRoles = roleDrafts[member.id] ?? member.roles;
                  return (
                    <article key={member.id} className="rounded-xl border border-slate-200 dark:border-slate-800 p-4">
                      <div className="flex flex-wrap items-start justify-between gap-3">
                        <div>
                          <h4 className="font-semibold text-slate-900 dark:text-white">{member.full_name}</h4>
                          <p className="text-xs text-slate-500">@{member.username} · {member.email}</p>
                          <p className="mt-1 text-xs text-slate-500">
                            Last login: {member.last_login_at ? new Date(member.last_login_at).toLocaleString() : 'Never'}
                          </p>
                          {member.must_change_password && (
                            <p className="mt-1 text-xs font-semibold text-amber-700 dark:text-amber-400">
                              Temporary password: awaiting password change
                            </p>
                          )}
                        </div>
                        <label className="flex items-center gap-2 text-xs font-semibold text-slate-600 dark:text-slate-300">
                          <input
                            type="checkbox"
                            checked={activeDrafts[member.id] ?? member.is_active}
                            disabled={!editable || isSaving}
                            onChange={(event) => setActiveDrafts((previous) => ({ ...previous, [member.id]: event.target.checked }))}
                          />
                          Active
                        </label>
                      </div>
                      <div className="mt-3 grid gap-2 sm:grid-cols-2">
                        {roleOptions
                          .filter((role) => isChief || !['pharmacy_admin', 'chief_pharmacist'].includes(role.id) || member.roles.includes(role.id))
                          .map((role) => (
                            <label key={role.id} className={`flex items-center gap-2 text-xs ${editable ? 'text-slate-700 dark:text-slate-300' : 'text-slate-400'}`}>
                              <input
                                type="checkbox"
                                checked={selectedRoles.includes(role.id)}
                                disabled={!editable || isSaving || (!isChief && ['pharmacy_admin', 'chief_pharmacist'].includes(role.id))}
                                onChange={() => setRoleDrafts((previous) => ({
                                  ...previous,
                                  [member.id]: selectedRoles.includes(role.id)
                                    ? selectedRoles.filter((current) => current !== role.id)
                                    : [...selectedRoles, role.id],
                                }))}
                              />
                              {role.label}
                            </label>
                          ))}
                      </div>
                      {editable && (
                        <div className="mt-3">
                          {resetTargetId === member.id ? (
                            <div className="flex flex-wrap items-end gap-2">
                              <label className="text-xs font-semibold text-slate-600 dark:text-slate-300">
                                Temporary password (12+ characters)
                                <input
                                  type="password"
                                  autoComplete="new-password"
                                  minLength={12}
                                  value={resetPasswordDraft}
                                  onChange={(event) => setResetPasswordDraft(event.target.value)}
                                  className="mt-1 block w-64 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm dark:border-slate-700 dark:bg-slate-950"
                                />
                              </label>
                              <Button
                                size="sm"
                                disabled={isSaving || resetPasswordDraft.length < 12}
                                onClick={() => void resetPassword(member)}
                              >
                                Set temporary password
                              </Button>
                              <Button
                                size="sm"
                                variant="outline"
                                disabled={isSaving}
                                onClick={() => {
                                  setResetTargetId(null);
                                  setResetPasswordDraft('');
                                }}
                              >
                                Cancel
                              </Button>
                            </div>
                          ) : (
                            <Button
                              size="sm"
                              variant="outline"
                              disabled={isSaving}
                              onClick={() => {
                                setResetTargetId(member.id);
                                setResetPasswordDraft('');
                              }}
                            >
                              Reset password
                            </Button>
                          )}
                        </div>
                      )}
                      <div className="mt-3 flex items-center justify-between gap-3">
                        {!editable && (
                          <p className="text-xs text-slate-500">
                            {member.id === user?.id ? 'Your own account cannot be changed here.' : 'Only the Chief Pharmacist can manage privileged accounts.'}
                          </p>
                        )}
                        <Button
                          size="sm"
                          variant="outline"
                          className="ml-auto"
                          disabled={!editable || isSaving || selectedRoles.length === 0}
                          isLoading={isSaving}
                          onClick={() => void saveStaff(member)}
                        >
                          Save Changes
                        </Button>
                      </div>
                    </article>
                  );
                })}
              </div>
            )}
          </section>
        </div>
      )}
    </div>
  );
};
