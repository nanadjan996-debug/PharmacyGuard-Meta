import React, { useState } from 'react';
import { AlertTriangle, CheckCircle2, PackageCheck, X } from 'lucide-react';
import { api } from '../../services/api';
import { CommunityPrescriptionScan } from '../../types/community';
import { DispensingTransaction } from '../../types/inventory_v2';
import { Button } from '../common/Button';

interface Props {
  scan: CommunityPrescriptionScan;
  transaction: DispensingTransaction;
  onClose: () => void;
  onCompleted: (transaction: DispensingTransaction) => void;
}

interface HandoverLine {
  quantity: string;
  allocations: import('../../types/inventory_v2').FEFOBatchAllocationItem[];
  directionsConfirmed: boolean;
}

const fieldClassName =
  'w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 px-3 py-2 text-sm text-slate-900 dark:text-slate-100';

export const PrescriptionScanHandoverModal: React.FC<Props> = ({
  scan,
  transaction,
  onClose,
  onCompleted,
}) => {
  const [lines, setLines] = useState<Record<string, HandoverLine>>(
    Object.fromEntries(scan.items.map((item) => [item.id, { quantity: '', allocations: [], directionsConfirmed: false }]))
  );
  const [isProcessing, setIsProcessing] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const updateLine = (itemId: string, quantity: string) => {
    setLines((previous) => ({
      ...previous,
      [itemId]: { quantity, allocations: [], directionsConfirmed: false },
    }));
  };

  const confirmDirections = (itemId: string, confirmed: boolean) => {
    setLines((previous) => ({
      ...previous,
      [itemId]: { ...previous[itemId], directionsConfirmed: confirmed },
    }));
  };

  const allocateFefo = async (itemId: string) => {
    const scanItem = scan.items.find((item) => item.id === itemId);
    const line = lines[itemId];
    const quantity = Number(line?.quantity);
    if (!scanItem?.confirmed_drug_name || !Number.isInteger(quantity) || quantity < 1) {
      setErrorMessage('Enter a whole-number quantity greater than zero before requesting FEFO allocation.');
      return;
    }

    setIsProcessing(true);
    setErrorMessage(null);
    try {
      const result = await api.dispensing.getFefoAllocation(scanItem.confirmed_drug_name, quantity);
      if (!result.is_fully_allocated) {
        setErrorMessage(
          `Insufficient eligible stock for ${scanItem.confirmed_drug_name}: requested ${quantity}, available ${result.allocated_quantity}.`
        );
        setLines((previous) => ({
          ...previous,
          [itemId]: { ...previous[itemId], allocations: [] },
        }));
        return;
      }
      setLines((previous) => ({
        ...previous,
        [itemId]: { ...previous[itemId], allocations: result.allocations },
      }));
    } catch (error) {
      setErrorMessage(error instanceof Error ? error.message : 'FEFO allocation failed.');
    } finally {
      setIsProcessing(false);
    }
  };

  const completeHandover = async () => {
    const unconfirmed = scan.items.find((item) => !lines[item.id]?.directionsConfirmed);
    if (unconfirmed) {
      setErrorMessage(`Confirm the actual quantity against the directions for ${unconfirmed.confirmed_drug_name}.`);
      return;
    }
    const missingAllocation = scan.items.find((item) => !lines[item.id]?.allocations.length);
    if (missingAllocation) {
      setErrorMessage(`Allocate FEFO stock for ${missingAllocation.confirmed_drug_name || 'every prescription item'} first.`);
      return;
    }

    setIsProcessing(true);
    setErrorMessage(null);
    try {
      const items = scan.items.flatMap((scanItem) => {
        const line = lines[scanItem.id];
        return line.allocations.map((allocation) => ({
          batch_id: allocation.batch_id,
          medicine_name: scanItem.confirmed_drug_name || '',
          dosage_form: scanItem.confirmed_dosage_form || 'Tablet',
          quantity_authorized: allocation.quantity_allocated,
          quantity_dispensed: allocation.quantity_allocated,
          unit_price_cents: allocation.unit_selling_price_cents,
          instructions: scanItem.confirmed_instructions || null,
        }));
      });
      const completed = await api.dispensing.complete(transaction.id, {
        items,
        prescription_directions_confirmed: true,
        counseling_notes: scan.pharmacist_review_notes || undefined,
        payment_status: 'PAID',
      });
      onCompleted(completed);
      onClose();
    } catch (error) {
      setErrorMessage(error instanceof Error ? error.message : 'Connected dispensing handover failed.');
    } finally {
      setIsProcessing(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/70 p-4" role="dialog" aria-modal="true" aria-labelledby="scan-handover-title">
      <div className="max-h-[90vh] w-full max-w-3xl overflow-y-auto rounded-2xl border border-slate-200 bg-white p-5 shadow-2xl dark:border-slate-700 dark:bg-slate-900">
        <div className="flex items-start justify-between gap-4">
          <div>
            <h2 id="scan-handover-title" className="text-lg font-bold text-slate-900 dark:text-white">
              Connected FEFO Dispensing
            </h2>
            <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
              {transaction.transaction_number} · {scan.scan_number}. Enter the quantity the pharmacist is actually handing over; no quantity is inferred from directions.
            </p>
          </div>
          <button type="button" aria-label="Close handover" onClick={onClose} className="rounded-lg p-2 text-slate-500 hover:bg-slate-100 dark:hover:bg-slate-800">
            <X className="h-4 w-4" />
          </button>
        </div>

        {errorMessage && (
          <div role="alert" className="mt-4 flex items-center gap-2 rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900 dark:border-amber-800 dark:bg-amber-950/40 dark:text-amber-200">
            <AlertTriangle className="h-4 w-4 shrink-0" />
            {errorMessage}
          </div>
        )}

        <div className="mt-5 space-y-4">
          {scan.items.map((item) => {
            const line = lines[item.id];
            return (
              <section key={item.id} className="rounded-xl border border-slate-200 p-4 dark:border-slate-700">
                <h3 className="font-semibold text-slate-900 dark:text-white">
                  {item.confirmed_drug_name} · {item.confirmed_strength} · {item.confirmed_dosage_form}
                </h3>
                <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
                  Confirmed directions: {item.confirmed_dose_amount} {item.confirmed_dose_unit || ''} · {item.confirmed_route} · {item.confirmed_frequency} · {item.confirmed_duration_days} day(s)
                </p>
                <div className="mt-3 flex flex-wrap items-end gap-3">
                  <label className="min-w-40 flex-1">
                    <span className="mb-1 block text-xs font-semibold text-slate-600 dark:text-slate-300">Quantity actually dispensed</span>
                    <input
                      className={fieldClassName}
                      type="number"
                      min="1"
                      step="1"
                      value={line.quantity}
                      onChange={(event) => updateLine(item.id, event.target.value)}
                      aria-label={`Quantity actually dispensed for ${item.confirmed_drug_name}`}
                    />
                  </label>
                  <Button type="button" variant="secondary" onClick={() => void allocateFefo(item.id)} disabled={isProcessing}>
                    Allocate FEFO
                  </Button>
                </div>
                <label className="mt-3 flex items-start gap-2 text-xs text-slate-700 dark:text-slate-300">
                  <input
                    type="checkbox"
                    checked={line.directionsConfirmed}
                    onChange={(event) => confirmDirections(item.id, event.target.checked)}
                    disabled={isProcessing}
                    className="mt-0.5"
                  />
                  <span>I checked this quantity against the confirmed prescription directions and am authorizing this handover.</span>
                </label>
                {line.allocations.length > 0 && (
                  <ul className="mt-3 space-y-1 text-xs text-emerald-800 dark:text-emerald-300">
                    {line.allocations.map((allocation) => (
                      <li key={allocation.batch_id} className="flex items-center gap-2">
                        <CheckCircle2 className="h-3.5 w-3.5" />
                        {allocation.quantity_allocated} unit(s) from batch {allocation.batch_number} (expires {allocation.expiry_date})
                      </li>
                    ))}
                  </ul>
                )}
              </section>
            );
          })}
        </div>

        <div className="mt-5 flex flex-wrap justify-end gap-2">
          <Button type="button" variant="outline" onClick={onClose} disabled={isProcessing}>Close</Button>
          <Button type="button" onClick={() => void completeHandover()} disabled={isProcessing} isLoading={isProcessing} icon={<PackageCheck className="h-4 w-4" />}>
            Complete Handover & Deduct Stock
          </Button>
        </div>
      </div>
    </div>
  );
};
