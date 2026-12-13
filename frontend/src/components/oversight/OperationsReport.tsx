import React, { useCallback, useEffect, useState } from 'react';
import { Download, FileBarChart2, RefreshCw, AlertCircle } from 'lucide-react';
import { api, ApiError } from '../../services/api';
import { OperationsReport as OperationsReportData, CountBreakdown } from '../../types/reports';
import { Button } from '../common/Button';
import { humanizeLabel } from '../../utils/display';

const utcDateString = (date: Date): string => date.toISOString().slice(0, 10);

const initialEndDate = utcDateString(new Date());
const initialStartDate = utcDateString(new Date(Date.now() - 29 * 24 * 60 * 60 * 1000));

const csvCell = (value: string | number): string => {
  const text = String(value);
  const safeText = /^[=+\-@]/.test(text) ? `'${text}` : text;
  return `"${safeText.replace(/"/g, '""')}"`;
};

interface BreakdownListProps {
  title: string;
  breakdown: CountBreakdown;
}

const BreakdownList: React.FC<BreakdownListProps> = ({ title, breakdown }) => (
  <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-2xs dark:border-slate-800 dark:bg-slate-900">
    <div className="mb-3 flex items-center justify-between gap-3">
      <h3 className="font-semibold text-slate-900 dark:text-white">{title}</h3>
      <span className="font-mono text-lg font-bold text-sky-700 dark:text-sky-400">{breakdown.total}</span>
    </div>
    {Object.keys(breakdown.counts).length === 0 ? (
      <p className="text-sm text-slate-500 dark:text-slate-400">No activity in this period.</p>
    ) : (
      <ul className="space-y-2 text-sm">
        {Object.entries(breakdown.counts).sort(([a], [b]) => a.localeCompare(b)).map(([label, count]) => (
          <li key={label} className="flex justify-between gap-4 text-slate-600 dark:text-slate-300">
            <span>{humanizeLabel(label)}</span>
            <span className="font-mono font-semibold">{count}</span>
          </li>
        ))}
      </ul>
    )}
  </section>
);

export const OperationsReport: React.FC = () => {
  const [startDate, setStartDate] = useState(initialStartDate);
  const [endDate, setEndDate] = useState(initialEndDate);
  const [report, setReport] = useState<OperationsReportData | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const fetchReport = useCallback(async () => {
    setIsLoading(true);
    setError(null);
    setReport(null);
    try {
      setReport(await api.reports.getOperationsReport(startDate, endDate));
    } catch (err) {
      if (err instanceof ApiError) {
        setError(typeof err.detail === 'string' ? err.detail : err.message);
      } else {
        setError('Failed to load the operational report.');
      }
    } finally {
      setIsLoading(false);
    }
  }, [startDate, endDate]);

  useEffect(() => {
    void fetchReport();
  }, [fetchReport]);

  const downloadCsv = () => {
    if (!report) return;
    const rows: Array<Array<string | number>> = [
      ['Metric', 'Category', 'Count'],
      ['Period', 'Start date', report.start_date],
      ['Period', 'End date', report.end_date],
    ];
    const addBreakdown = (name: string, data: CountBreakdown) => {
      rows.push([name, 'Total', data.total]);
      Object.entries(data.counts).forEach(([category, count]) => rows.push([name, category, count]));
    };

    addBreakdown('Consultations', report.consultations);
    rows.push(['Consultations', 'Referrals', report.referrals]);
    addBreakdown('Prescription scans', report.prescription_scans);
    addBreakdown('Legacy prescriptions', report.legacy_prescriptions);
    addBreakdown('Dispensing transactions', report.dispensing);
    rows.push(['Dispensing', 'Completed transactions', report.completed_dispensing_transactions]);
    rows.push(['Dispensing', 'Units dispensed', report.units_dispensed]);
    addBreakdown('Customer returns', report.customer_returns);
    rows.push(['Customer returns', 'Units returned', report.returned_units]);
    Object.entries(report.return_dispositions).forEach(([category, count]) => {
      rows.push(['Return dispositions', category, count]);
    });
    addBreakdown('Inventory movements', report.inventory_movements);
    Object.entries(report.inventory_quantity_delta_by_type).forEach(([category, count]) => {
      rows.push(['Inventory quantity delta', category, count]);
    });
    addBreakdown('Pharmacist reviews', report.pharmacist_reviews);
    addBreakdown('Audit events', report.audit_events);

    const csv = rows.map((row) => row.map(csvCell).join(',')).join('\r\n');
    const url = URL.createObjectURL(new Blob([csv], { type: 'text/csv;charset=utf-8' }));
    const link = document.createElement('a');
    link.href = url;
    link.download = `pharmacyguard-operations-${report.start_date}-to-${report.end_date}.csv`;
    link.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  };

  return (
    <div className="space-y-6" data-testid="operations-report">
      <header className="flex flex-col gap-4 rounded-2xl border border-slate-200 bg-gradient-to-r from-sky-50 via-white to-indigo-50 p-5 dark:border-slate-800 dark:from-slate-900 dark:via-slate-900 dark:to-indigo-950 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h2 className="flex items-center gap-2 text-xl font-bold text-slate-900 dark:text-white">
            <FileBarChart2 className="h-5 w-5 text-sky-600 dark:text-sky-400" />
            Pharmacy Operational Report
          </h2>
          <p className="mt-1 text-sm text-slate-600 dark:text-slate-400">
            Date-bounded aggregate activity. No patient names, identifiers, or clinical notes are included.
          </p>
        </div>
        <div className="flex flex-wrap items-end gap-3">
          <label className="space-y-1 text-xs font-semibold text-slate-600 dark:text-slate-300">
            Start date (UTC)
            <input
              aria-label="Start date"
              type="date"
              value={startDate}
              onChange={(event) => setStartDate(event.target.value)}
              className="block rounded-lg border border-slate-300 bg-white px-2 py-2 text-sm dark:border-slate-700 dark:bg-slate-950"
            />
          </label>
          <label className="space-y-1 text-xs font-semibold text-slate-600 dark:text-slate-300">
            End date (UTC)
            <input
              aria-label="End date"
              type="date"
              value={endDate}
              onChange={(event) => setEndDate(event.target.value)}
              className="block rounded-lg border border-slate-300 bg-white px-2 py-2 text-sm dark:border-slate-700 dark:bg-slate-950"
            />
          </label>
          <Button size="sm" variant="outline" onClick={fetchReport} isLoading={isLoading}>
            <RefreshCw className="h-3.5 w-3.5" />
            Run report
          </Button>
          <Button size="sm" onClick={downloadCsv} disabled={!report || isLoading}>
            <Download className="h-3.5 w-3.5" />
            Export CSV
          </Button>
        </div>
      </header>

      {error && (
        <div role="alert" className="flex items-start gap-3 rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-800 dark:border-rose-900/50 dark:bg-rose-950/30 dark:text-rose-200">
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {isLoading && !report ? (
        <p role="status" className="text-sm text-slate-500">Loading operational report…</p>
      ) : report ? (
        <>
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            {[
              ['Consultations', report.consultations.total],
              ['Prescription scans', report.prescription_scans.total],
              ['Dispensing transactions', report.dispensing.total],
              ['Customer returns', report.customer_returns.total],
            ].map(([label, value]) => (
              <div key={label} className="rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
                <p className="text-sm text-slate-500 dark:text-slate-400">{label}</p>
                <p className="mt-1 font-mono text-2xl font-bold text-slate-900 dark:text-white">{value}</p>
              </div>
            ))}
          </div>
          <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
            <BreakdownList title="Consultations by status" breakdown={report.consultations} />
            <BreakdownList title="Prescription scans by status" breakdown={report.prescription_scans} />
            <BreakdownList title="Legacy prescriptions by status" breakdown={report.legacy_prescriptions} />
            <BreakdownList title="Dispensing by status" breakdown={report.dispensing} />
            <BreakdownList title="Customer returns by type" breakdown={report.customer_returns} />
            <BreakdownList title="Inventory movements by type" breakdown={report.inventory_movements} />
            <BreakdownList title="Pharmacist reviews by action" breakdown={report.pharmacist_reviews} />
            <BreakdownList title="Audit events by action" breakdown={report.audit_events} />
            <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-2xs dark:border-slate-800 dark:bg-slate-900">
              <h3 className="mb-3 font-semibold text-slate-900 dark:text-white">Additional activity</h3>
              <ul className="space-y-2 text-sm text-slate-600 dark:text-slate-300">
                <li className="flex justify-between gap-4"><span>Referrals</span><strong>{report.referrals}</strong></li>
                <li className="flex justify-between gap-4"><span>Completed dispensing</span><strong>{report.completed_dispensing_transactions}</strong></li>
                <li className="flex justify-between gap-4"><span>Units dispensed</span><strong>{report.units_dispensed}</strong></li>
                <li className="flex justify-between gap-4"><span>Units returned</span><strong>{report.returned_units}</strong></li>
                {Object.entries(report.return_dispositions).map(([label, count]) => (
                  <li key={label} className="flex justify-between gap-4"><span>Returned: {label}</span><strong>{count}</strong></li>
                ))}
                {Object.entries(report.inventory_quantity_delta_by_type).map(([label, count]) => (
                  <li key={label} className="flex justify-between gap-4"><span>Inventory delta: {label}</span><strong>{count}</strong></li>
                ))}
              </ul>
            </section>
          </div>
        </>
      ) : null}
    </div>
  );
};
