import React, { useState, useEffect } from 'react';
import {
  X,
  PackageCheck,
  ShieldCheck,
  Calendar,
  CheckCircle2,
  FileText,
  DollarSign,
  AlertCircle,
} from 'lucide-react';
import { api, ApiError } from '../../services/api';
import { CommunityConsultation } from '../../types/community';
import {
  DispensingTransaction,
  DispensingItemPayload,
} from '../../types/inventory_v2';
import { Button } from '../common/Button';
import { DispensingReturnModal } from './DispensingReturnModal';

interface DispensingHandoverModalProps {
  isOpen: boolean;
  onClose: () => void;
  consultation: CommunityConsultation;
  onDispensingCompleted: () => void;
}

interface AllocatedLineItem {
  drug_name: string;
  dosage_form: string;
  quantity_required: number | null;
  quantity_confirmed: boolean;
  is_fully_allocated: boolean;
  allocations: {
    batch_id: string;
    batch_number: string;
    expiry_date: string;
    quantity_to_dispense: number;
    unit_price_cents: number;
    storage_location: string;
    is_near_expiry?: boolean;
  }[];
  instructions: string;
}

export const DispensingHandoverModal: React.FC<DispensingHandoverModalProps> = ({
  isOpen,
  onClose,
  consultation,
  onDispensingCompleted,
}) => {
  const [transaction, setTransaction] = useState<DispensingTransaction | null>(null);
  const [lineItems, setLineItems] = useState<AllocatedLineItem[]>([]);
  const [counselingNotes, setCounselingNotes] = useState(
    'Take with adequate water after meals. Avoid skipping doses. Return to clinic if fever persists beyond 3 days.'
  );
  const [paymentStatus, setPaymentStatus] = useState<'PAID' | 'PENDING' | 'EXEMPT'>('PAID');
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [allocating, setAllocating] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [successTransaction, setSuccessTransaction] = useState<DispensingTransaction | null>(null);
  const [showReturnDialog, setShowReturnDialog] = useState(false);
  const [returnMessage, setReturnMessage] = useState<string | null>(null);

  // Initialize dispensing order & fetch FEFO allocations for items
  useEffect(() => {
    if (!isOpen || !consultation.id) return;

    let isMounted = true;
    const initDispensing = async () => {
      setLoading(true);
      setErrorMessage(null);
      setSuccessTransaction(null);

      try {
        // Step 1: Create or fetch pending dispensing transaction
        const tx = await api.dispensing.createFromConsultation(consultation.id);
        if (!isMounted) return;
        setTransaction(tx);

        if (['DISPENSED', 'PARTIALLY_DISPENSED', 'PARTIALLY_RETURNED', 'RETURNED', 'REVERSED'].includes(tx.status)) {
          setSuccessTransaction(tx);
          setLoading(false);
          return;
        }
        if (tx.status !== 'APPROVED_FOR_DISPENSING') {
          setErrorMessage(`Dispensing transaction is ${tx.status} and cannot accept a handover.`);
          setLoading(false);
          return;
        }

        const lines: AllocatedLineItem[] = consultation.items.map((item) => ({
          drug_name: item.drug_name,
          dosage_form: item.dosage_form,
          quantity_required: null,
          quantity_confirmed: false,
          is_fully_allocated: false,
          allocations: [],
          instructions: item.instructions || `${item.dose_amount} ${item.dose_unit} ${item.frequency} for ${item.duration_days} days`,
        }));
        if (isMounted) setLineItems(lines);
      } catch (err: any) {
        if (isMounted) {
          setErrorMessage(err?.detail || err?.message || 'Failed to initialize dispensing handover.');
        }
      } finally {
        if (isMounted) setLoading(false);
      }
    };

    initDispensing();

    return () => {
      isMounted = false;
    };
  }, [isOpen, consultation.id]);

  if (!isOpen) return null;

  const totalCalculatedCostPesewas = lineItems.reduce((acc, line) => {
    const lineTotal = line.allocations.reduce(
      (sub, a) => sub + a.quantity_to_dispense * a.unit_price_cents,
      0
    );
    return acc + lineTotal;
  }, 0);

  const updateQuantity = (lineIndex: number, value: string) => {
    const quantity = value === '' ? null : Number(value);
    setLineItems((previous) =>
      previous.map((line, index) =>
        index === lineIndex
          ? {
              ...line,
              quantity_required: quantity !== null && Number.isInteger(quantity) && quantity > 0 ? quantity : null,
              quantity_confirmed: false,
              is_fully_allocated: false,
              allocations: [],
            }
          : line
      )
    );
  };

  const allocateLine = async (lineIndex: number) => {
    const line = lineItems[lineIndex];
    if (!line || !line.quantity_required) {
      setErrorMessage(`Enter a whole-number quantity greater than zero for ${line?.drug_name || 'this item'}.`);
      return;
    }

    setAllocating(true);
    setErrorMessage(null);
    try {
      const allocation = await api.dispensing.getFefoAllocation(line.drug_name, line.quantity_required);
      if (!allocation.is_fully_allocated) {
        setLineItems((previous) =>
          previous.map((entry, index) =>
            index === lineIndex ? { ...entry, allocations: [], is_fully_allocated: false } : entry
          )
        );
        setErrorMessage(
          `Insufficient eligible stock for ${line.drug_name}: requested ${line.quantity_required}, available ${allocation.allocated_quantity}.`
        );
        return;
      }
      const allocations = allocation.allocations.map((alloc) => {
        const expDate = new Date(alloc.expiry_date);
        const daysLeft = Math.ceil((expDate.getTime() - Date.now()) / (1000 * 3600 * 24));
        return {
          batch_id: alloc.batch_id,
          batch_number: alloc.batch_number,
          expiry_date: alloc.expiry_date,
          quantity_to_dispense: alloc.quantity_allocated,
          unit_price_cents: alloc.unit_selling_price_cents,
          storage_location: alloc.storage_location,
          is_near_expiry: daysLeft <= 90 && daysLeft >= 0,
        };
      });
      setLineItems((previous) =>
        previous.map((entry, index) =>
          index === lineIndex ? { ...entry, allocations, is_fully_allocated: true } : entry
        )
      );
    } catch (error) {
      setErrorMessage(error instanceof ApiError ? String(error.detail || error.message) : 'FEFO allocation failed.');
      setLineItems((previous) =>
        previous.map((entry, index) =>
          index === lineIndex ? { ...entry, allocations: [], is_fully_allocated: false } : entry
        )
      );
    } finally {
      setAllocating(false);
    }
  };

  const confirmQuantity = (lineIndex: number, confirmed: boolean) => {
    setLineItems((previous) =>
      previous.map((line, index) => (index === lineIndex ? { ...line, quantity_confirmed: confirmed } : line))
    );
  };

  const handleCompleteHandover = async () => {
    if (!transaction) return;
    const unconfirmed = lineItems.find((line) => !line.quantity_confirmed || !line.is_fully_allocated);
    if (unconfirmed) {
      setErrorMessage(`Confirm the actual quantity against the prescription and allocate eligible stock for ${unconfirmed.drug_name}.`);
      return;
    }

    // Build payload of allocated items
    const payloadItems: DispensingItemPayload[] = [];
    for (const line of lineItems) {
      for (const a of line.allocations) {
        if (a.quantity_to_dispense > 0) {
          payloadItems.push({
            batch_id: a.batch_id,
            medicine_name: line.drug_name,
            dosage_form: line.dosage_form,
            quantity_authorized: a.quantity_to_dispense,
            quantity_dispensed: a.quantity_to_dispense,
            unit_price_cents: a.unit_price_cents,
            instructions: line.instructions,
          });
        }
      }
    }

    if (payloadItems.length === 0) {
      setErrorMessage('No medicine batches are allocated for dispensing.');
      return;
    }

    setSubmitting(true);
    setErrorMessage(null);

    try {
      const completedTx = await api.dispensing.complete(transaction.id, {
        items: payloadItems,
        counseling_notes: counselingNotes,
        payment_status: paymentStatus,
      });
      setSuccessTransaction(completedTx);
      onDispensingCompleted();
    } catch (err: any) {
      if (err instanceof ApiError) {
        setErrorMessage(String(err.detail || err.message));
      } else {
        setErrorMessage(err?.message || 'Failed to complete physical dispensing deduction.');
      }
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/60 backdrop-blur-xs p-4 overflow-y-auto">
      <div className="bg-white dark:bg-slate-900 rounded-xl shadow-2xl border border-slate-200 dark:border-slate-800 w-full max-w-3xl max-h-[92vh] flex flex-col overflow-hidden animate-in fade-in zoom-in-95 duration-150 text-slate-900 dark:text-slate-100">
        {/* Header */}
        <div className="px-6 py-4 bg-slate-900 text-white flex items-center justify-between border-b border-slate-800">
          <div className="flex items-center gap-3">
            <div className="p-2 bg-emerald-600/30 text-emerald-400 rounded-lg border border-emerald-500/40">
              <PackageCheck className="w-5 h-5" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <h3 className="font-semibold text-lg text-white">Physical Handover &amp; Connected Dispensing</h3>
                {transaction && (
                  <span className="px-2 py-0.5 rounded-full text-xs font-mono font-medium bg-slate-800 text-emerald-300 border border-emerald-500/30">
                    {transaction.transaction_number}
                  </span>
                )}
              </div>
              <p className="text-xs text-slate-300">
                FEFO Batch Allocation &amp; Synchronized Inventory Decrement (Act 857 Gate)
              </p>
            </div>
          </div>
          <button
            onClick={onClose}
            className="text-slate-400 hover:text-white p-1 rounded-md transition-colors"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Body Content */}
        <div className="p-6 overflow-y-auto flex-1 space-y-5 text-sm">
          {loading ? (
            <div className="py-16 text-center text-slate-500 flex flex-col items-center justify-center gap-2">
              <div className="w-8 h-8 border-3 border-emerald-500 border-t-transparent rounded-full animate-spin"></div>
              <span>Preparing the dispensing transaction...</span>
            </div>
          ) : errorMessage ? (
            <div className="p-4 bg-rose-50 dark:bg-rose-950/80 border border-rose-200 dark:border-rose-800 text-rose-900 dark:text-rose-200 rounded-lg flex items-start gap-3">
              <AlertCircle className="w-5 h-5 text-rose-600 dark:text-rose-400 shrink-0 mt-0.5" />
              <div>
                <div className="font-semibold">Dispensing Invariant Notice:</div>
                <div className="text-xs mt-0.5">{errorMessage}</div>
              </div>
            </div>
          ) : successTransaction ? (
            /* Successful Completed Receipt View */
            <div className="text-center py-6 space-y-4">
              <div className="w-16 h-16 bg-emerald-100 dark:bg-emerald-950 text-emerald-600 dark:text-emerald-400 rounded-full flex items-center justify-center mx-auto border-2 border-emerald-300 dark:border-emerald-700">
                <CheckCircle2 className="w-8 h-8" />
              </div>
              <div>
                <h4 className="text-xl font-bold text-slate-900 dark:text-white">
                  {successTransaction.status === 'PARTIALLY_DISPENSED'
                    ? 'Partial Dispensing Handover Recorded'
                    : successTransaction.status === 'REVERSED'
                      ? 'Dispensing Transaction Reversed'
                      : successTransaction.status === 'RETURNED'
                        ? 'Dispensed Items Fully Returned'
                        : successTransaction.status === 'PARTIALLY_RETURNED'
                          ? 'Partial Customer Return Recorded'
                          : 'Dispensing Handover Successfully Completed'}
                </h4>
                <p className="text-xs text-slate-500 dark:text-slate-400 mt-1">
                  Inventory stock decremented atomically. Statutory movement ledger updated.
                </p>
              </div>

              {/* Receipt Summary Card */}
              <div className="max-w-md mx-auto p-4 bg-slate-50 dark:bg-slate-800/80 border border-slate-200 dark:border-slate-700 rounded-xl text-left text-xs space-y-2">
                <div className="flex justify-between border-b border-slate-200 dark:border-slate-700 pb-2">
                  <span className="text-slate-500">Transaction ID:</span>
                  <span className="font-mono font-bold">{successTransaction.transaction_number}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-500">Patient:</span>
                  <span className="font-semibold">{successTransaction.patient_name}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-500">Authorized Clinician:</span>
                  <span>{successTransaction.authorized_by_name}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-500">Statutory License PIN:</span>
                  <span className="font-mono font-semibold">{successTransaction.supervising_pharmacist_pin}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate-500">Total Items Dispensed:</span>
                  <span>{successTransaction.items.length} item(s)</span>
                </div>
                <div className="flex justify-between border-t border-slate-200 dark:border-slate-700 pt-2 font-bold text-slate-900 dark:text-white">
                  <span>Total Amount:</span>
                  <span>GH₵ {(successTransaction.total_amount_cents / 100).toFixed(2)}</span>
                </div>
              </div>

              <div className="pt-4 flex justify-center gap-3">
                {['DISPENSED', 'PARTIALLY_DISPENSED', 'PARTIALLY_RETURNED'].includes(successTransaction.status) && (
                  <Button variant="secondary" onClick={() => setShowReturnDialog(true)}>
                    Return / Reverse
                  </Button>
                )}
                <Button variant="primary" onClick={onClose} icon={<CheckCircle2 className="w-4 h-4" />}>
                  Close &amp; Return to Studio
                </Button>
              </div>
              {returnMessage && (
                <p role="status" className="mx-auto max-w-lg text-xs text-emerald-700 dark:text-emerald-300">
                  {returnMessage} Current status: {successTransaction.status}.
                </p>
              )}
            </div>
          ) : (
            <>
              {/* Encounter & Patient Demographic Strip */}
              <div className="p-3 bg-slate-50 dark:bg-slate-800/60 border border-slate-200 dark:border-slate-700 rounded-lg flex items-center justify-between text-xs flex-wrap gap-2">
                <div>
                  <span className="text-slate-500 block">Patient Name &amp; ID:</span>
                  <span className="font-bold text-slate-900 dark:text-white">
                    {consultation.patient_name || consultation.patient_identifier}
                  </span>
                </div>
                <div>
                  <span className="text-slate-500 block">Consultation Number:</span>
                  <span className="font-mono font-semibold text-slate-800 dark:text-slate-200">
                    {consultation.consultation_number}
                  </span>
                </div>
                <div>
                  <span className="text-slate-500 block">Statutory PIN (Act 857):</span>
                  <span className="font-mono font-semibold text-emerald-700 dark:text-emerald-400">
                    PHARM-PCGH-88219
                  </span>
                </div>
              </div>

              {/* FEFO Batch Allocation Cards */}
              <div className="space-y-3">
                <div className="flex items-center justify-between">
                  <h4 className="text-xs font-bold uppercase tracking-wider text-slate-700 dark:text-slate-300 flex items-center gap-1.5">
                    <ShieldCheck className="w-4 h-4 text-emerald-600" />
                    First-Expiry-First-Out (FEFO) Batch Deductions
                  </h4>
                  <span className="text-[11px] text-slate-500">
                    {lineItems.length} Prescribed Formulation(s)
                  </span>
                </div>

                <div className="space-y-3">
                  {lineItems.map((line, idx) => (
                    <div
                      key={idx}
                      className="p-3.5 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800/80 shadow-2xs space-y-2.5"
                    >
                      <div className="flex items-center justify-between flex-wrap gap-2">
                        <div className="flex items-center gap-2">
                          <span className="font-bold text-slate-950 dark:text-white">
                            {line.drug_name}
                          </span>
                          <span className="px-2 py-0.5 rounded text-[10px] font-semibold bg-slate-100 dark:bg-slate-700 text-slate-700 dark:text-slate-300">
                            {line.dosage_form}
                          </span>
                        </div>
                        <label className="flex items-center gap-2 text-xs font-semibold text-slate-600 dark:text-slate-400">
                          Quantity to dispense
                          <input
                            type="number"
                            min="1"
                            step="1"
                            value={line.quantity_required ?? ''}
                            onChange={(event) => updateQuantity(idx, event.target.value)}
                            className="w-24 rounded border border-slate-300 bg-white px-2 py-1 text-slate-900 dark:border-slate-600 dark:bg-slate-900 dark:text-white"
                            aria-label={`Quantity to dispense for ${line.drug_name}`}
                          />
                          <Button type="button" variant="secondary" size="sm" onClick={() => void allocateLine(idx)} disabled={allocating}>
                            Allocate FEFO
                          </Button>
                        </label>
                      </div>

                      {/* Allocated Batches list */}
                      {line.allocations.length === 0 ? (
                        <div className="p-2.5 rounded-lg bg-slate-50 dark:bg-slate-950/40 border border-slate-200 dark:border-slate-800 text-xs text-slate-700 dark:text-slate-300">
                          Enter the pharmacist-verified quantity, then request eligible FEFO batch allocation.
                        </div>
                      ) : (
                        <div className="space-y-2">
                          {line.allocations.map((alloc, aIdx) => (
                            <div
                              key={aIdx}
                              className="p-2.5 rounded-lg border border-emerald-100 dark:border-emerald-900/60 bg-emerald-50/50 dark:bg-emerald-950/20 text-xs flex items-center justify-between flex-wrap gap-3"
                            >
                              <div className="space-y-0.5">
                                <div className="flex items-center gap-2">
                                  <span className="font-mono font-bold text-slate-900 dark:text-white">
                                    Lot #{alloc.batch_number}
                                  </span>
                                  <span className="px-1.5 py-0.5 rounded text-[10px] font-bold bg-emerald-100 text-emerald-800 dark:bg-emerald-900 dark:text-emerald-200">
                                    FEFO Pick #{aIdx + 1}
                                  </span>
                                  {alloc.is_near_expiry && (
                                    <span className="px-1.5 py-0.5 rounded text-[10px] font-bold bg-amber-100 text-amber-800 dark:bg-amber-900 dark:text-amber-200 flex items-center gap-1">
                                      <Calendar className="w-3 h-3" />
                                      Near Expiry
                                    </span>
                                  )}
                                </div>
                                <div className="text-[11px] text-slate-500 flex items-center gap-2">
                                  <span>Expires: {alloc.expiry_date}</span>
                                  <span>• Loc: {alloc.storage_location}</span>
                                </div>
                              </div>

                              <div className="flex items-center gap-3">
                                <div className="text-right">
                                  <span className="block font-bold text-slate-900 dark:text-white">
                                    {alloc.quantity_to_dispense} units
                                  </span>
                                  <span className="text-[10px] text-slate-500">
                                    @ GH₵ {(alloc.unit_price_cents / 100).toFixed(2)}/unit
                                  </span>
                                </div>
                              </div>
                            </div>
                          ))}
                        </div>
                      )}

                      <label className="flex items-start gap-2 text-xs text-slate-700 dark:text-slate-300">
                        <input
                          type="checkbox"
                          checked={line.quantity_confirmed}
                          onChange={(event) => confirmQuantity(idx, event.target.checked)}
                          disabled={!line.quantity_required || !line.is_fully_allocated}
                          className="mt-0.5"
                        />
                        <span>I verified this quantity against the prescribed dose, frequency, duration, and directions.</span>
                      </label>

                      <div className="text-[11px] text-slate-500 italic pt-1 border-t border-slate-100 dark:border-slate-700/60">
                        Label Instructions: {line.instructions}
                      </div>
                    </div>
                  ))}
                </div>
              </div>

              {/* Patient Counseling Notes & Payment */}
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 pt-2 border-t border-slate-200 dark:border-slate-800">
                <div className="sm:col-span-2">
                  <label className="block text-xs font-bold text-slate-800 dark:text-slate-200 mb-1 flex items-center gap-1">
                    <FileText className="w-3.5 h-3.5 text-indigo-500" />
                    Pharmacist Counseling &amp; Patient Advisory Notes
                  </label>
                  <textarea
                    rows={2}
                    value={counselingNotes}
                    onChange={(e) => setCounselingNotes(e.target.value)}
                    className="w-full px-3 py-2 bg-white dark:bg-slate-800 border border-slate-300 dark:border-slate-700 rounded-lg text-xs text-slate-900 dark:text-white focus:outline-hidden focus:ring-2 focus:ring-emerald-500"
                    placeholder="Document mandatory verbal counseling given to patient..."
                  />
                </div>

                <div>
                  <label className="block text-xs font-bold text-slate-800 dark:text-slate-200 mb-1 flex items-center gap-1">
                    <DollarSign className="w-3.5 h-3.5 text-emerald-500" />
                    Payment Status
                  </label>
                  <select
                    value={paymentStatus}
                    onChange={(e) => setPaymentStatus(e.target.value as any)}
                    className="w-full px-3 py-2 bg-white dark:bg-slate-800 border border-slate-300 dark:border-slate-700 rounded-lg text-xs text-slate-900 dark:text-white focus:outline-hidden focus:ring-2 focus:ring-emerald-500 font-semibold"
                  >
                    <option value="PAID">Paid (Cash / MoMo)</option>
                    <option value="PENDING">Pending Payment</option>
                    <option value="EXEMPT">Exempt / NHIS Covered</option>
                  </select>

                  <div className="mt-2 text-right">
                    <span className="text-[11px] text-slate-500 block">Total Due:</span>
                    <span className="text-base font-bold text-slate-900 dark:text-white">
                      GH₵ {(totalCalculatedCostPesewas / 100).toFixed(2)}
                    </span>
                  </div>
                </div>
              </div>
            </>
          )}
        </div>

        {/* Footer Actions */}
        {!successTransaction && (
          <div className="px-6 py-3.5 bg-slate-50 dark:bg-slate-800/80 border-t border-slate-200 dark:border-slate-800 flex items-center justify-between gap-3">
            <button
              type="button"
              onClick={onClose}
              disabled={submitting}
              className="px-4 py-2 text-xs font-medium text-slate-700 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-700 rounded-lg transition-colors"
            >
              Cancel Handover
            </button>

            <Button
              variant="primary"
              onClick={handleCompleteHandover}
              disabled={submitting || allocating || lineItems.length === 0 || lineItems.some((line) => !line.quantity_confirmed || !line.is_fully_allocated)}
              icon={<CheckCircle2 className="w-4 h-4" />}
            >
              {submitting ? 'Executing Atomic Deduction...' : 'Authorize & Deduct Inventory'}
            </Button>
          </div>
        )}
      </div>
      {showReturnDialog && successTransaction && (
        <DispensingReturnModal
          transaction={successTransaction}
          onClose={() => setShowReturnDialog(false)}
          onCompleted={(updated, message) => {
            setSuccessTransaction(updated);
            setShowReturnDialog(false);
            setErrorMessage(null);
            setReturnMessage(message);
            onDispensingCompleted();
          }}
        />
      )}
    </div>
  );
};
