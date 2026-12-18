import React, { FormEvent, useCallback, useEffect, useState } from 'react';
import { BarChart3, Building2, Copy, KeyRound, ScrollText } from 'lucide-react';
import { api } from '../../services/api';
import { Button } from '../common/Button';
import {
  PharmacyRegistrationPayload,
  PlatformAuditEntry,
  PlatformPharmacy,
  PlatformUsageReport,
} from '../../types/platform';

type Tab = 'pharmacies' | 'usage' | 'audit';

const emptyRegistration: PharmacyRegistrationPayload = {
  name: '',
  license_number: '',
  address: '',
  locality: '',
  phone: '',
  email: '',
  superintendent_pharmacist_name: '',
  superintendent_pharmacist_pin: '',
  chief_username: '',
  chief_full_name: '',
  chief_email: '',
};

const registrationFields: { key: keyof PharmacyRegistrationPayload; label: string; type?: string }[] = [
  { key: 'name', label: 'Pharmacy name' },
  { key: 'license_number', label: 'Licence number' },
  { key: 'address', label: 'Address' },
  { key: 'locality', label: 'Town / locality' },
  { key: 'phone', label: 'Pharmacy phone' },
  { key: 'email', label: 'Pharmacy email', type: 'email' },
  { key: 'superintendent_pharmacist_name', label: 'Superintendent pharmacist' },
  { key: 'superintendent_pharmacist_pin', label: 'Superintendent PIN' },
  { key: 'chief_full_name', label: 'Chief pharmacist full name' },
  { key: 'chief_username', label: 'Chief username' },
  { key: 'chief_email', label: 'Chief email', type: 'email' },
];

const inputClass =
  'mt-1 block w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 dark:border-slate-700 dark:bg-slate-950 dark:text-white';
const cardClass = 'rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-slate-800 dark:bg-slate-900';

const currentMonth = () => new Date().toISOString().slice(0, 7);
const formatDate = (value?: string | null) => (value ? new Date(value).toLocaleString() : 'Never');
const formatUsd = (value: number) => `$${value.toFixed(value < 1 ? 4 : 2)}`;

/** One-time credential panel: shown after registration or a reset, never retrievable again. */
const CredentialNotice: React.FC<{ username: string; password: string; onDismiss: () => void }> = ({
  username,
  password,
  onDismiss,
}) => {
  const [copied, setCopied] = useState(false);
  return (
    <div role="status" className="rounded-xl border border-amber-300 bg-amber-50 p-4 text-sm text-amber-900 dark:border-amber-800 dark:bg-amber-950/40 dark:text-amber-100">
      <p className="font-semibold">Give these sign-in details to the chief pharmacist</p>
      <p className="mt-1">
        This password is shown only once. They must choose their own password the first time they sign in.
      </p>
      <dl className="mt-3 grid gap-1 font-mono text-sm sm:grid-cols-[8rem_1fr]">
        <dt className="font-sans text-amber-800 dark:text-amber-300">Username</dt>
        <dd data-testid="credential-username">{username}</dd>
        <dt className="font-sans text-amber-800 dark:text-amber-300">Temporary password</dt>
        <dd data-testid="credential-password">{password}</dd>
      </dl>
      <div className="mt-3 flex gap-2">
        <Button
          size="sm"
          variant="outline"
          onClick={() => {
            void navigator.clipboard?.writeText(`Username: ${username}\nTemporary password: ${password}`);
            setCopied(true);
          }}
        >
          <Copy className="mr-1 h-3.5 w-3.5" /> {copied ? 'Copied' : 'Copy'}
        </Button>
        <Button size="sm" variant="ghost" onClick={onDismiss}>
          I have saved it
        </Button>
      </div>
    </div>
  );
};

export const PlatformAdminWorkspace: React.FC = () => {
  const [tab, setTab] = useState<Tab>('pharmacies');
  const [pharmacies, setPharmacies] = useState<PlatformPharmacy[]>([]);
  const [usage, setUsage] = useState<PlatformUsageReport | null>(null);
  const [month, setMonth] = useState(currentMonth());
  const [audit, setAudit] = useState<PlatformAuditEntry[]>([]);
  const [form, setForm] = useState<PharmacyRegistrationPayload>(emptyRegistration);
  const [credential, setCredential] = useState<{ username: string; password: string } | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [isSaving, setIsSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const fail = (err: unknown, fallback: string) => setError(err instanceof Error ? err.message : fallback);

  const loadPharmacies = useCallback(async () => {
    setPharmacies(await api.platform.listPharmacies());
  }, []);

  useEffect(() => {
    let active = true;
    setIsLoading(true);
    setError(null);
    const load =
      tab === 'pharmacies'
        ? loadPharmacies()
        : tab === 'usage'
          ? api.platform.usage(month).then((report) => active && setUsage(report))
          : api.platform.auditLog(200).then((entries) => active && setAudit(entries));
    load
      .catch((err) => active && fail(err, 'Failed to load data.'))
      .finally(() => active && setIsLoading(false));
    return () => {
      active = false;
    };
  }, [tab, month, loadPharmacies]);

  const register = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setIsSaving(true);
    setError(null);
    setNotice(null);
    try {
      const result = await api.platform.registerPharmacy(form);
      setCredential({ username: result.chief_username, password: result.temporary_password });
      setForm(emptyRegistration);
      await loadPharmacies();
    } catch (err) {
      fail(err, 'Failed to register pharmacy.');
    } finally {
      setIsSaving(false);
    }
  };

  const toggleActive = async (pharmacy: PlatformPharmacy) => {
    const suspending = pharmacy.is_active;
    if (
      suspending &&
      !window.confirm(`Suspend ${pharmacy.name}? Its staff will be signed out and unable to sign in. Data is kept.`)
    ) {
      return;
    }
    setIsSaving(true);
    setError(null);
    try {
      const updated = await api.platform.setPharmacyActive(pharmacy.id, !pharmacy.is_active);
      setPharmacies((list) => list.map((p) => (p.id === updated.id ? updated : p)));
      setNotice(`${updated.name} ${updated.is_active ? 'reactivated' : 'suspended'}.`);
    } catch (err) {
      fail(err, 'Failed to update pharmacy.');
    } finally {
      setIsSaving(false);
    }
  };

  const resetChief = async (pharmacy: PlatformPharmacy, chiefId: string, chiefUsername: string) => {
    if (!window.confirm(`Reset the password for @${chiefUsername}? Their current password stops working.`)) return;
    setIsSaving(true);
    setError(null);
    try {
      const result = await api.platform.resetChiefPassword(pharmacy.id, chiefId);
      setCredential({ username: result.username, password: result.temporary_password });
      await loadPharmacies();
    } catch (err) {
      fail(err, 'Failed to reset password.');
    } finally {
      setIsSaving(false);
    }
  };

  const tabs: { id: Tab; label: string; icon: React.ComponentType<{ className?: string }> }[] = [
    { id: 'pharmacies', label: 'Pharmacies', icon: Building2 },
    { id: 'usage', label: 'Usage', icon: BarChart3 },
    { id: 'audit', label: 'Platform log', icon: ScrollText },
  ];

  return (
    <div className="mx-auto w-full max-w-7xl space-y-5 p-4 sm:p-6">
      <div>
        <h2 className="text-xl font-bold text-slate-900 dark:text-white">Platform administration</h2>
        <p className="text-sm text-slate-500 dark:text-slate-400">
          Manage pharmacies and see their usage. Patient and clinical records are never shown here.
        </p>
      </div>

      <nav aria-label="Platform sections" className="flex gap-2">
        {tabs.map(({ id, label, icon: Icon }) => (
          <button
            key={id}
            type="button"
            aria-pressed={tab === id}
            onClick={() => setTab(id)}
            className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-2 text-sm font-medium ${
              tab === id
                ? 'bg-sky-100 text-sky-900 dark:bg-sky-950 dark:text-sky-200'
                : 'text-slate-600 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-slate-800'
            }`}
          >
            <Icon className="h-4 w-4" /> {label}
          </button>
        ))}
      </nav>

      {error && (
        <div role="alert" className="rounded-lg border border-red-300 bg-red-50 px-4 py-3 text-sm text-red-800 dark:border-red-900 dark:bg-red-950/40 dark:text-red-200">
          {error}
        </div>
      )}
      {notice && !error && (
        <div role="status" className="rounded-lg border border-emerald-300 bg-emerald-50 px-4 py-3 text-sm text-emerald-800 dark:border-emerald-900 dark:bg-emerald-950/40 dark:text-emerald-200">
          {notice}
        </div>
      )}
      {credential && (
        <CredentialNotice username={credential.username} password={credential.password} onDismiss={() => setCredential(null)} />
      )}

      {tab === 'pharmacies' && (
        <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_24rem]">
          <section className={cardClass}>
            <h3 className="mb-4 text-base font-bold text-slate-900 dark:text-white">Pharmacies</h3>
            {isLoading ? (
              <p className="text-sm text-slate-500">Loading…</p>
            ) : pharmacies.length === 0 ? (
              <p className="text-sm text-slate-500">No pharmacies registered yet.</p>
            ) : (
              <div className="space-y-3">
                {pharmacies.map((p) => (
                  <article key={p.id} className="rounded-xl border border-slate-200 p-4 dark:border-slate-800" data-testid="platform-pharmacy">
                    <div className="flex flex-wrap items-start justify-between gap-3">
                      <div>
                        <h4 className="font-semibold text-slate-900 dark:text-white">
                          {p.name}
                          {p.is_demo && <span className="ml-2 rounded bg-slate-100 px-1.5 py-0.5 text-[11px] text-slate-600 dark:bg-slate-800 dark:text-slate-300">Demo</span>}
                        </h4>
                        <p className="text-xs text-slate-500">
                          Licence {p.license_number} · {p.locality} · {p.phone} · {p.email}
                        </p>
                        <p className="mt-1 text-xs text-slate-500">
                          {p.active_staff_count} of {p.staff_count} staff active · Last activity: {formatDate(p.last_activity_at)}
                        </p>
                      </div>
                      <div className="flex items-center gap-2">
                        <span
                          className={`rounded-full px-2 py-0.5 text-xs font-semibold ${
                            p.is_active
                              ? 'bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300'
                              : 'bg-red-100 text-red-800 dark:bg-red-950 dark:text-red-300'
                          }`}
                        >
                          {p.is_active ? 'Active' : 'Suspended'}
                        </span>
                        <Button size="sm" variant={p.is_active ? 'danger' : 'primary'} disabled={isSaving} onClick={() => void toggleActive(p)}>
                          {p.is_active ? 'Suspend' : 'Reactivate'}
                        </Button>
                      </div>
                    </div>
                    {p.chief_accounts.length > 0 && (
                      <ul className="mt-3 space-y-1 border-t border-slate-100 pt-3 dark:border-slate-800">
                        {p.chief_accounts.map((c) => (
                          <li key={c.id} className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-600 dark:text-slate-300">
                            <span>
                              Chief: <span className="font-medium">{c.full_name}</span> (@{c.username}) · Last sign-in: {formatDate(c.last_login_at)}
                              {c.must_change_password && <span className="ml-1 text-amber-700 dark:text-amber-400">· awaiting first sign-in</span>}
                            </span>
                            <Button size="xs" variant="outline" disabled={isSaving} onClick={() => void resetChief(p, c.id, c.username)}>
                              <KeyRound className="mr-1 h-3 w-3" /> Reset password
                            </Button>
                          </li>
                        ))}
                      </ul>
                    )}
                  </article>
                ))}
              </div>
            )}
          </section>

          <form onSubmit={register} className={`${cardClass} h-fit`}>
            <h3 className="text-base font-bold text-slate-900 dark:text-white">Register a pharmacy</h3>
            <p className="mb-4 mt-1 text-xs text-slate-500">
              Creates the pharmacy and its chief pharmacist. A temporary password is generated for the chief.
            </p>
            <div className="space-y-3">
              {registrationFields.map(({ key, label, type }) => (
                <label key={key} className="block text-xs font-semibold text-slate-600 dark:text-slate-300">
                  {label}
                  <input
                    type={type ?? 'text'}
                    required
                    value={form[key]}
                    onChange={(e) => setForm((f) => ({ ...f, [key]: e.target.value }))}
                    className={inputClass}
                    autoComplete="off"
                  />
                </label>
              ))}
            </div>
            <Button type="submit" className="mt-5 w-full" isLoading={isSaving}>
              Register pharmacy
            </Button>
          </form>
        </div>
      )}

      {tab === 'usage' && (
        <section className={cardClass}>
          <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
            <h3 className="text-base font-bold text-slate-900 dark:text-white">Usage by pharmacy</h3>
            <label className="text-xs font-semibold text-slate-600 dark:text-slate-300">
              Month
              <input type="month" value={month} max={currentMonth()} onChange={(e) => e.target.value && setMonth(e.target.value)} className={inputClass} />
            </label>
          </div>
          {isLoading || !usage ? (
            <p className="text-sm text-slate-500">Loading…</p>
          ) : (
            <>
              <div className="overflow-x-auto">
                <table className="w-full min-w-[56rem] text-left text-sm">
                  <thead className="text-xs uppercase text-slate-500">
                    <tr>
                      {['Pharmacy', 'Patients added', 'Consultations', 'Scans', 'Rx verified', 'Dispensed', 'Active staff', 'AI requests', 'AI tokens (in / out)', 'Est. AI cost'].map((h) => (
                        <th key={h} className="border-b border-slate-200 px-2 py-2 dark:border-slate-800">{h}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {[...usage.pharmacies, usage.totals].map((row) => {
                      const isTotal = row.pharmacy_id === 'all';
                      return (
                        <tr key={row.pharmacy_id} data-testid={isTotal ? 'usage-totals' : 'usage-row'} className={isTotal ? 'font-semibold' : ''}>
                          <td className="border-b border-slate-100 px-2 py-2 dark:border-slate-800">
                            {row.pharmacy_name}
                            {!row.is_active && !isTotal && <span className="ml-1 text-xs text-red-600">(suspended)</span>}
                          </td>
                          {[row.patients_registered, row.consultations, row.prescription_scans, row.prescriptions_verified, row.dispensings_completed, row.active_staff, row.ai_requests].map((v, i) => (
                            <td key={i} className="border-b border-slate-100 px-2 py-2 tabular-nums dark:border-slate-800">{v}</td>
                          ))}
                          <td className="border-b border-slate-100 px-2 py-2 tabular-nums dark:border-slate-800">
                            {row.ai_input_tokens.toLocaleString()} / {row.ai_output_tokens.toLocaleString()}
                          </td>
                          <td className="border-b border-slate-100 px-2 py-2 tabular-nums dark:border-slate-800">
                            {formatUsd(row.ai_estimated_cost_usd)}
                            {row.ai_unpriced_requests > 0 && (
                              <span className="ml-1 text-xs text-amber-700" title="Requests to models with no configured price">
                                (+{row.ai_unpriced_requests} unpriced)
                              </span>
                            )}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
              <p className="mt-3 text-xs text-slate-500">{usage.pricing_note} AI usage is recorded from when this page was released.</p>
            </>
          )}
        </section>
      )}

      {tab === 'audit' && (
        <section className={cardClass}>
          <h3 className="mb-1 text-base font-bold text-slate-900 dark:text-white">Platform log</h3>
          <p className="mb-4 text-xs text-slate-500">Your administrator actions and sign-in attempts for unknown usernames.</p>
          {isLoading ? (
            <p className="text-sm text-slate-500">Loading…</p>
          ) : audit.length === 0 ? (
            <p className="text-sm text-slate-500">No platform events yet.</p>
          ) : (
            <ul className="divide-y divide-slate-100 text-sm dark:divide-slate-800">
              {audit.map((e) => (
                <li key={e.id} className="py-2" data-testid="platform-audit-entry">
                  <div className="flex flex-wrap justify-between gap-2">
                    <span className="font-medium text-slate-900 dark:text-white">{e.action}</span>
                    <span className="text-xs text-slate-500">{formatDate(e.timestamp)}</span>
                  </div>
                  <p className="text-xs text-slate-500">
                    by {e.actor_username}
                    {e.ip_address ? ` · ${e.ip_address}` : ''} · {e.details}
                  </p>
                </li>
              ))}
            </ul>
          )}
        </section>
      )}
    </div>
  );
};
