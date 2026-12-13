import React, { useState } from 'react';
import { AlertTriangle, RotateCcw, X } from 'lucide-react';
import { api } from '../../services/api';
import { DispensingTransaction } from '../../types/inventory_v2';
import { Button } from '../common/Button';

interface Props {
  transaction: DispensingTransaction;
  onClose: () => void;
  onCompleted: (transaction: DispensingTransaction, message: string) => void;
}

const fieldClassName =
  'w-full rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 px-3 py-2 text-sm text-slate-900 dark:text-slate-100';

export const DispensingReturnModal: React.FC<Props> = ({ transaction, onClose, onCompleted }) => {
  const [quantities, setQuantities] = useState<Record<string, string>>({});
  const [reason, setReason] = useState('');
  const [isProcessing, setIsProcessing] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [idempotencyKey] = useState(() => crypto.randomUUID());

  const submitReturn = async () => {
    const items = transaction.items
      .filter((item) => Number(quantities[item.id]) > 0)
      .map((item) => ({ dispensing_item_id: item.id, quantity_returned: Number(quantities[item.id]) }));
    if (!reason.trim() || reason.trim().length < 5 || items.length === 0) {
      setErrorMessage('Provide a reason of at least five characters and a positive return quantity.');
      return;
    }

    setIsProcessing(true);
    setErrorMessage(null);
    try {
      await api.dispensing.recordReturn(transaction.id, {
        idempotency_key: idempotencyKey,
        reason: reason.trim(),
        items,
      });
      const updated = await api.dispensing.get(transaction.id);
      onCompleted(updated, 'Return recorded under the Chief Pharmacist policy. Review each returned unit’s recorded disposition.');
    } catch (error) {
      setErrorMessage(error instanceof Error ? error.message : 'Return could not be recorded.');
    } finally {
      setIsProcessing(false);
    }
  };

  const submitReversal = async () => {
    if (!reason.trim() || reason.trim().length < 5) {
      setErrorMessage('Provide a reversal reason of at least five characters.');
      return;
    }

    setIsProcessing(true);
    setErrorMessage(null);
    try {
      await api.dispensing.reverse(transaction.id, reason.trim(), idempotencyKey);
      const updated = await api.dispensing.get(transaction.id);
      onCompleted(updated, 'Dispensing transaction reversed. Remaining returned units were dispositioned under the Chief Pharmacist policy.');
    } catch (error) {
      setErrorMessage(error instanceof Error ? error.message : 'Transaction could not be reversed.');
    } finally {
      setIsProcessing(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/70 p-4" role="dialog" aria-modal="true" aria-labelledby="return-title">
      <div className="max-h-[90vh] w-full max-w-2xl overflow-y-auto rounded-2xl border border-slate-200 bg-white p-5 shadow-2xl dark:border-slate-700 dark:bg-slate-900">
        <div className="flex items-start justify-between gap-4">
          <div>
            <h2 id="return-title" className="text-lg font-bold text-slate-900 dark:text-white">Return / Reverse Dispensing</h2>
            <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">{transaction.transaction_number} · Return policy is set by the Chief Pharmacist.</p>
          </div>
          <button type="button" aria-label="Close return form" onClick={onClose} className="rounded-lg p-2 text-slate-500 hover:bg-slate-100 dark:hover:bg-slate-800">
            <X className="h-4 w-4" />
          </button>
        </div>

        {errorMessage && (
          <div role="alert" className="mt-4 flex items-center gap-2 rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900 dark:border-amber-800 dark:bg-amber-950/40 dark:text-amber-200">
            <AlertTriangle className="h-4 w-4 shrink-0" />
            {errorMessage}
          </div>
        )}

        <label className="mt-4 block">
          <span className="mb-1 block text-xs font-semibold text-slate-600 dark:text-slate-300">Reason</span>
          <textarea className={fieldClassName} rows={3} value={reason} onChange={(event) => setReason(event.target.value)} />
        </label>

        <div className="mt-4 space-y-3">
          {transaction.items.map((item) => (
            <label key={item.id} className="grid grid-cols-[1fr_8rem] items-center gap-3 rounded-lg border border-slate-200 p-3 dark:border-slate-700">
              <span className="text-sm text-slate-800 dark:text-slate-200">
                {item.medicine_name} · batch {item.batch_number} · dispensed {item.quantity_dispensed}
              </span>
              <input
                className={fieldClassName}
                aria-label={`Return quantity for ${item.medicine_name} batch ${item.batch_number}`}
                type="number"
                min="0"
                max={item.quantity_dispensed}
                step="1"
                value={quantities[item.id] || ''}
                onChange={(event) => setQuantities((previous) => ({ ...previous, [item.id]: event.target.value }))}
              />
            </label>
          ))}
        </div>

        <p className="mt-3 text-xs text-slate-500 dark:text-slate-400">
          Returned stock is never restocked if the batch is expired or quarantined. No refund is performed by this stock workflow.
        </p>
        <div className="mt-5 flex flex-wrap justify-end gap-2">
          <Button type="button" variant="outline" onClick={onClose} disabled={isProcessing}>Close</Button>
          <Button type="button" variant="secondary" onClick={() => void submitReturn()} disabled={isProcessing} isLoading={isProcessing}>
            Record Selected Return
          </Button>
          <Button type="button" onClick={() => void submitReversal()} disabled={isProcessing} isLoading={isProcessing} icon={<RotateCcw className="h-4 w-4" />}>
            Reverse Remaining Dispense
          </Button>
        </div>
      </div>
    </div>
  );
};
