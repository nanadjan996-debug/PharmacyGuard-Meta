import React, { useState, useEffect } from 'react';
import {
  Boxes,
  AlertTriangle,
  Calendar,
  Plus,
  RefreshCw,
  Search,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  TrendingDown,
  History,
  Building,
  AlertCircle,
  X,
} from 'lucide-react';
import { api } from '../../services/api';
import {
  InventoryMedicine,
  InventoryBatch,
  InventoryMovement,
  InventoryAlertsSummary,
  InventorySupplier,
} from '../../types/inventory_v2';
import { Button } from '../common/Button';

export const BatchInventoryView: React.FC = () => {
  const [subTab, setSubTab] = useState<'catalogue' | 'alerts' | 'movements'>('catalogue');
  const [medicines, setMedicines] = useState<InventoryMedicine[]>([]);
  const [batches, setBatches] = useState<InventoryBatch[]>([]);
  const [movements, setMovements] = useState<InventoryMovement[]>([]);
  const [alerts, setAlerts] = useState<InventoryAlertsSummary | null>(null);
  const [suppliers, setSuppliers] = useState<InventorySupplier[]>([]);

  const [searchQuery, setSearchQuery] = useState('');
  const [expandedMedicineId, setExpandedMedicineId] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [successMessage, setSuccessMessage] = useState<string | null>(null);

  // Modals
  const [showReceiptModal, setShowReceiptModal] = useState(false);
  const [showAdjustmentModal, setShowAdjustmentModal] = useState(false);

  // Form states for stock receipt
  const [receiptForm, setReceiptForm] = useState({
    medicine_id: '',
    supplier_id: '',
    batch_number: '',
    expiry_date: '',
    quantity_received: 100,
    unit_cost_cents: 350,
    unit_selling_price_cents: 500,
    storage_location: 'Shelf A1 - Main Dispensary',
    notes: 'Standard stock replenishment',
  });

  // Form states for stock adjustment
  const [adjForm, setAdjForm] = useState<{
    batch_id: string;
    adjustment_type: 'PHYSICAL_COUNT_ADJUSTMENT' | 'DAMAGED_EXPIRED' | 'CUSTOMER_RETURN' | 'SUPPLIER_RETURN';
    quantity_delta: number;
    reason: string;
  }>({
    batch_id: '',
    adjustment_type: 'DAMAGED_EXPIRED',
    quantity_delta: -5,
    reason: 'Routine damaged unit write-off during quality check',
  });

  const loadData = async () => {
    setIsLoading(true);
    setErrorMessage(null);
    try {
      const [medsData, batchesData, alertsData, movementsData, suppliersData] = await Promise.all([
        api.inventoryV2.listMedicines(searchQuery.trim() || undefined),
        api.inventoryV2.listBatches(),
        api.inventoryV2.getAlerts(),
        api.inventoryV2.listMovements(undefined, 40),
        api.inventoryV2.listSuppliers(),
      ]);
      setMedicines(medsData);
      setBatches(batchesData);
      setAlerts(alertsData);
      setMovements(movementsData);
      setSuppliers(suppliersData);

      if (medsData.length > 0 && !receiptForm.medicine_id) {
        setReceiptForm((prev) => ({ ...prev, medicine_id: medsData[0].id }));
      }
      if (batchesData.length > 0 && !adjForm.batch_id) {
        setAdjForm((prev) => ({ ...prev, batch_id: batchesData[0].id }));
      }
    } catch (err: any) {
      setErrorMessage(err.message || 'Failed to load inventory data');
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    loadData();
  }, [searchQuery]);

  const handleStockReceipt = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!receiptForm.medicine_id || !receiptForm.batch_number || !receiptForm.expiry_date) {
      setErrorMessage('Please fill in all required receipt fields (Medicine, Batch #, Expiry Date).');
      return;
    }
    try {
      await api.inventoryV2.receiveStock({
        medicine_id: receiptForm.medicine_id,
        supplier_id: receiptForm.supplier_id || null,
        batch_number: receiptForm.batch_number.trim(),
        expiry_date: receiptForm.expiry_date,
        quantity_received: Number(receiptForm.quantity_received),
        unit_cost_cents: Number(receiptForm.unit_cost_cents),
        unit_selling_price_cents: Number(receiptForm.unit_selling_price_cents),
        storage_location: receiptForm.storage_location,
        notes: receiptForm.notes,
      });
      setShowReceiptModal(false);
      setSuccessMessage(`Stock receipt logged for batch ${receiptForm.batch_number}. Total stock updated.`);
      await loadData();
    } catch (err: any) {
      setErrorMessage(err.message || 'Failed to record stock receipt');
    }
  };

  const handleStockAdjustment = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!adjForm.batch_id || !adjForm.reason.trim()) {
      setErrorMessage('Please specify a batch and a clinical reason for adjustment.');
      return;
    }
    try {
      await api.inventoryV2.adjustStock({
        batch_id: adjForm.batch_id,
        adjustment_type: adjForm.adjustment_type,
        quantity_delta: Number(adjForm.quantity_delta),
        reason: adjForm.reason.trim(),
      });
      setShowAdjustmentModal(false);
      setSuccessMessage('Stock adjustment executed and logged in immutable movement ledger.');
      await loadData();
    } catch (err: any) {
      setErrorMessage(err.message || 'Failed to record stock adjustment');
    }
  };

  return (
    <div className="space-y-6" data-testid="batch-inventory-view">
      {/* Top Banner & Action Controls */}
      <div className="bg-white dark:bg-slate-900 border border-slate-200/80 dark:border-slate-800 rounded-2xl p-5 shadow-2xs flex flex-col md:flex-row md:items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-2">
            <span className="p-2 bg-emerald-50 dark:bg-emerald-950/60 border border-emerald-200 dark:border-emerald-800 rounded-xl text-emerald-600 dark:text-emerald-400">
              <Boxes className="w-5 h-5" />
            </span>
            <div>
              <h2 className="text-lg font-bold tracking-tight text-slate-900 dark:text-white">
                Multi-Batch Medicine Inventory & Expiry Control
              </h2>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                FEFO-prioritized lot management, batch expiry tracking, and append-only stock movement audits.
              </p>
            </div>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button
            variant="outline"
            size="sm"
            onClick={loadData}
            icon={<RefreshCw className={`w-3.5 h-3.5 ${isLoading ? 'animate-spin' : ''}`} />}
          >
            Refresh
          </Button>
          <Button
            variant="secondary"
            size="sm"
            onClick={() => setShowAdjustmentModal(true)}
            icon={<TrendingDown className="w-3.5 h-3.5" />}
          >
            Stock Adjustment
          </Button>
          <Button
            variant="primary"
            size="sm"
            onClick={() => setShowReceiptModal(true)}
            icon={<Plus className="w-3.5 h-3.5" />}
          >
            Receive New Stock / Batch
          </Button>
        </div>
      </div>

      {/* Notifications */}
      {errorMessage && (
        <div className="p-3 rounded-xl bg-rose-50 dark:bg-rose-950/60 border border-rose-300 dark:border-rose-800 text-rose-800 dark:text-rose-200 text-xs flex items-center justify-between">
          <div className="flex items-center gap-2">
            <AlertCircle className="w-4 h-4 shrink-0" />
            <span>{errorMessage}</span>
          </div>
          <button type="button" onClick={() => setErrorMessage(null)} className="font-bold">
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      )}
      {successMessage && (
        <div className="p-3 rounded-xl bg-emerald-50 dark:bg-emerald-950/60 border border-emerald-300 dark:border-emerald-800 text-emerald-800 dark:text-emerald-200 text-xs flex items-center justify-between">
          <div className="flex items-center gap-2">
            <CheckCircle2 className="w-4 h-4 shrink-0" />
            <span>{successMessage}</span>
          </div>
          <button type="button" onClick={() => setSuccessMessage(null)} className="font-bold">
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      )}

      {/* KPI Cards */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="bg-white dark:bg-slate-900 border border-slate-200/80 dark:border-slate-800 rounded-xl p-4 shadow-2xs">
          <div className="text-[11px] font-semibold text-slate-500 uppercase tracking-wider">Catalogue Items</div>
          <div className="text-2xl font-bold text-slate-900 dark:text-white mt-1">{medicines.length}</div>
          <div className="text-xs text-slate-500 mt-1 flex items-center gap-1">
            <span>{batches.length} active lots</span>
          </div>
        </div>

        <div className="bg-white dark:bg-slate-900 border border-slate-200/80 dark:border-slate-800 rounded-xl p-4 shadow-2xs">
          <div className="text-[11px] font-semibold text-amber-800 dark:text-amber-300 uppercase tracking-wider">
            Near-Expiry Batches (&le;90d)
          </div>
          <div className="text-2xl font-bold text-amber-600 dark:text-amber-400 mt-1">
            {alerts?.total_near_expiry_count ?? 0}
          </div>
          <div className="text-xs text-slate-500 mt-1">First-Expiry First-Out Priority</div>
        </div>

        <div className="bg-white dark:bg-slate-900 border border-slate-200/80 dark:border-slate-800 rounded-xl p-4 shadow-2xs">
          <div className="text-[11px] font-semibold text-rose-600 dark:text-rose-400 uppercase tracking-wider">
            Expired Batches
          </div>
          <div className="text-2xl font-bold text-rose-600 dark:text-rose-400 mt-1">
            {alerts?.total_expired_count ?? 0}
          </div>
          <div className="text-xs text-slate-500 mt-1">Quarantined / Non-dispensable</div>
        </div>

        <div className="bg-white dark:bg-slate-900 border border-slate-200/80 dark:border-slate-800 rounded-xl p-4 shadow-2xs">
          <div className="text-[11px] font-semibold text-sky-800 dark:text-sky-300 uppercase tracking-wider">
            Low Stock Alerts
          </div>
          <div className="text-2xl font-bold text-sky-600 dark:text-sky-400 mt-1">
            {alerts?.total_low_stock_count ?? 0}
          </div>
          <div className="text-xs text-slate-500 mt-1">Below reorder threshold</div>
        </div>
      </div>

      {/* Navigation Sub-Tabs */}
      <div className="flex items-center justify-between border-b border-slate-200 dark:border-slate-800 pb-2">
        <div className="flex items-center gap-1 bg-slate-100 dark:bg-slate-800 p-1 rounded-xl">
          <button
            type="button"
            onClick={() => setSubTab('catalogue')}
            className={`px-3 py-1.5 rounded-lg text-xs font-semibold transition ${
              subTab === 'catalogue'
                ? 'bg-white dark:bg-slate-900 text-slate-900 dark:text-white shadow-2xs font-bold'
                : 'text-slate-600 dark:text-slate-400 hover:text-slate-900'
            }`}
          >
            Medicine Catalogue & Batches ({medicines.length})
          </button>
          <button
            type="button"
            onClick={() => setSubTab('alerts')}
            className={`px-3 py-1.5 rounded-lg text-xs font-semibold transition flex items-center gap-1.5 ${
              subTab === 'alerts'
                ? 'bg-white dark:bg-slate-900 text-amber-600 dark:text-amber-400 shadow-2xs font-bold'
                : 'text-slate-600 dark:text-slate-400 hover:text-slate-900'
            }`}
          >
            <AlertTriangle className="w-3.5 h-3.5" />
            <span>Expiry & Stock Alerts ({(alerts?.total_near_expiry_count || 0) + (alerts?.total_low_stock_count || 0)})</span>
          </button>
          <button
            type="button"
            onClick={() => setSubTab('movements')}
            className={`px-3 py-1.5 rounded-lg text-xs font-semibold transition flex items-center gap-1.5 ${
              subTab === 'movements'
                ? 'bg-white dark:bg-slate-900 text-sky-600 dark:text-sky-400 shadow-2xs font-bold'
                : 'text-slate-600 dark:text-slate-400 hover:text-slate-900'
            }`}
          >
            <History className="w-3.5 h-3.5" />
            <span>Movement Audit Ledger ({movements.length})</span>
          </button>
        </div>

        {subTab === 'catalogue' && (
          <div className="relative w-64">
            <Search className="w-3.5 h-3.5 absolute left-3 top-2.5 text-slate-400" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Search medicines..."
              className="w-full pl-8 pr-3 py-1.5 text-xs bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-lg text-slate-900 dark:text-white placeholder-slate-400 focus:outline-none focus:ring-1 focus:ring-emerald-500"
            />
          </div>
        )}
      </div>

      {/* SUB-TAB 1: Catalogue & Batches */}
      {subTab === 'catalogue' && (
        <div className="space-y-3">
          {medicines.map((med) => {
            const medBatches = batches.filter((b) => b.medicine_id === med.id);
            const isExpanded = expandedMedicineId === med.id;

            return (
              <div
                key={med.id}
                className="bg-white dark:bg-slate-900 border border-slate-200/80 dark:border-slate-800 rounded-xl overflow-hidden shadow-2xs transition"
              >
                <div
                  onClick={() => setExpandedMedicineId(isExpanded ? null : med.id)}
                  className="p-4 flex items-center justify-between cursor-pointer hover:bg-slate-50 dark:hover:bg-slate-800/40"
                >
                  <div className="flex items-center gap-3">
                    <div className="text-slate-400">
                      {isExpanded ? <ChevronDown className="w-4 h-4" /> : <ChevronRight className="w-4 h-4" />}
                    </div>
                    <div>
                      <div className="flex items-center gap-2">
                        <span className="font-bold text-slate-900 dark:text-white text-sm">
                          {med.display_name}
                        </span>
                        <span className="text-[10px] font-mono px-2 py-0.5 rounded font-semibold bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 border border-slate-200 dark:border-slate-700">
                          {med.legal_category}
                        </span>
                        {med.is_low_stock && (
                          <span className="text-[10px] px-2 py-0.5 rounded font-semibold bg-rose-50 text-rose-700 dark:bg-rose-950 dark:text-rose-300 border border-rose-200 dark:border-rose-800">
                            Low Stock
                          </span>
                        )}
                      </div>
                      <div className="text-xs text-slate-500 mt-0.5">
                        {med.dosage_form} • Dispensing unit: {med.dispensing_unit} • Reorder threshold: {med.reorder_threshold}
                      </div>
                    </div>
                  </div>

                  <div className="flex items-center gap-6 text-right">
                    <div>
                      <div className="text-xs font-semibold text-slate-500">Available Stock</div>
                      <div className="text-base font-bold text-slate-900 dark:text-white font-mono">
                        {med.total_stock_available} {med.dispensing_unit}s
                      </div>
                    </div>
                    <div>
                      <div className="text-xs font-semibold text-slate-500">Active Batches</div>
                      <div className="text-base font-bold text-sky-600 dark:text-sky-400">
                        {medBatches.length} lots
                      </div>
                    </div>
                  </div>
                </div>

                {/* Expanded Batch Lots */}
                {isExpanded && (
                  <div className="bg-slate-50 dark:bg-slate-950/50 p-4 border-t border-slate-200 dark:border-slate-800 space-y-3">
                    <div className="flex items-center justify-between text-xs font-bold text-slate-700 dark:text-slate-300 uppercase tracking-wider">
                      <span>FEFO-Prioritized Manufacturing Lots</span>
                      <span className="text-slate-500 text-[11px] font-normal lowercase">
                        Earliest expiring lots are allocated first
                      </span>
                    </div>

                    {medBatches.length === 0 ? (
                      <p className="text-xs text-slate-500 italic py-2">
                        No active stock batches found for this product. Click "Receive New Stock / Batch" to log inventory.
                      </p>
                    ) : (
                      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
                        {medBatches.map((b) => (
                          <div
                            key={b.id}
                            className={`p-3.5 rounded-xl border text-xs space-y-2 bg-white dark:bg-slate-900 ${
                              b.is_expired
                                ? 'border-rose-400 bg-rose-50/30 dark:border-rose-800'
                                : b.is_near_expiry
                                ? 'border-amber-400 bg-amber-50/20 dark:border-amber-700'
                                : 'border-slate-200 dark:border-slate-800'
                            }`}
                          >
                            <div className="flex items-center justify-between">
                              <span className="font-mono font-bold text-slate-900 dark:text-white">
                                Lot #{b.batch_number}
                              </span>
                              <span
                                className={`text-[10px] px-2 py-0.5 rounded font-bold uppercase tracking-wider border ${
                                  b.is_expired
                                    ? 'bg-rose-100 text-rose-800 border-rose-300 dark:bg-rose-950 dark:text-rose-200'
                                    : b.is_near_expiry
                                    ? 'bg-amber-100 text-amber-800 border-amber-300 dark:bg-amber-950 dark:text-amber-200'
                                    : 'bg-emerald-100 text-emerald-800 border-emerald-300 dark:bg-emerald-950 dark:text-emerald-200'
                                }`}
                              >
                                {b.batch_status}
                              </span>
                            </div>

                            <div className="space-y-1 text-slate-600 dark:text-slate-300">
                              <div className="flex items-center justify-between">
                                <span className="text-slate-500">Expiry Date:</span>
                                <span className="font-semibold flex items-center gap-1 font-mono">
                                  <Calendar className="w-3 h-3 text-slate-400" />
                                  {b.expiry_date}
                                  {b.is_near_expiry && (
                                    <span className="text-amber-600 dark:text-amber-400 font-bold">
                                      ({b.days_to_expiry}d left)
                                    </span>
                                  )}
                                </span>
                              </div>

                              <div className="flex items-center justify-between">
                                <span className="text-slate-500">Remaining Units:</span>
                                <span className="font-bold text-slate-900 dark:text-white font-mono">
                                  {b.quantity_remaining} / {b.quantity_received}
                                </span>
                              </div>

                              <div className="flex items-center justify-between">
                                <span className="text-slate-500">Selling Price:</span>
                                <span className="font-mono font-medium text-emerald-600 dark:text-emerald-400">
                                  ${(b.unit_selling_price_cents / 100).toFixed(2)}
                                </span>
                              </div>

                              <div className="flex items-center justify-between">
                                <span className="text-slate-500">Storage:</span>
                                <span className="text-[11px] font-medium">{b.storage_location}</span>
                              </div>

                              {b.supplier_name && (
                                <div className="flex items-center justify-between text-[11px] pt-1 border-t border-slate-100 dark:border-slate-800">
                                  <span className="text-slate-500 flex items-center gap-1">
                                    <Building className="w-3 h-3" /> Supplier:
                                  </span>
                                  <span className="truncate max-w-[140px] font-medium">{b.supplier_name}</span>
                                </div>
                              )}
                            </div>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}

      {/* SUB-TAB 2: Expiry & Stock Alerts */}
      {subTab === 'alerts' && (
        <div className="space-y-5">
          {/* Near Expiry Alert Section */}
          <div className="bg-white dark:bg-slate-900 border border-slate-200/80 dark:border-slate-800 rounded-xl p-5 shadow-2xs space-y-3">
            <div className="flex items-center gap-2 text-sm font-bold text-amber-700 dark:text-amber-400">
              <AlertTriangle className="w-4 h-4" />
              <span>Near-Expiry Manufacturing Batches (&le; 90 Days)</span>
            </div>
            <p className="text-xs text-slate-500">
              These batches require accelerated dispensing under FEFO rules or supplier return notice.
            </p>

            {(!alerts || alerts.near_expiry_batches.length === 0) ? (
              <p className="text-xs text-emerald-700 dark:text-emerald-400 italic">
                ✓ No manufacturing batches expiring within the next 90 days.
              </p>
            ) : (
              <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 gap-3 pt-2">
                {alerts.near_expiry_batches.map((b) => (
                  <div
                    key={b.id}
                    className="p-3 rounded-lg border border-amber-300 dark:border-amber-800/70 bg-amber-50/30 dark:bg-amber-950/30 text-xs space-y-1.5"
                  >
                    <div className="flex items-center justify-between">
                      <span className="font-bold text-slate-900 dark:text-white font-mono">Lot #{b.batch_number}</span>
                      <span className="text-amber-700 dark:text-amber-400 font-bold">{b.days_to_expiry} days left</span>
                    </div>
                    <div className="text-slate-600 dark:text-slate-300">
                      Expires: <strong>{b.expiry_date}</strong> • Available: <strong>{b.quantity_remaining} units</strong>
                    </div>
                    <div className="text-[11px] text-slate-500">Location: {b.storage_location}</div>
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* Expired Batches Section */}
          <div className="bg-white dark:bg-slate-900 border border-slate-200/80 dark:border-slate-800 rounded-xl p-5 shadow-2xs space-y-3">
            <div className="flex items-center gap-2 text-sm font-bold text-rose-700 dark:text-rose-400">
              <AlertCircle className="w-4 h-4" />
              <span>Expired Batches Requiring Quarantine or Write-Off</span>
            </div>
            <p className="text-xs text-slate-500">
              Dispensary safety invariant: Expired lots are completely blocked from automated FEFO dispensing deduction.
            </p>

            {(!alerts || alerts.expired_batches.length === 0) ? (
              <p className="text-xs text-emerald-700 dark:text-emerald-400 italic">
                ✓ No expired batches in active inventory.
              </p>
            ) : (
              <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 gap-3 pt-2">
                {alerts.expired_batches.map((b) => (
                  <div
                    key={b.id}
                    className="p-3 rounded-lg border border-rose-300 dark:border-rose-800/70 bg-rose-50/30 dark:bg-rose-950/30 text-xs space-y-1.5"
                  >
                    <div className="flex items-center justify-between">
                      <span className="font-bold text-rose-800 dark:text-rose-200 font-mono">Lot #{b.batch_number}</span>
                      <span className="text-rose-700 dark:text-rose-400 font-bold font-mono">EXPIRED</span>
                    </div>
                    <div className="text-slate-600 dark:text-slate-300">
                      Expired on: <strong>{b.expiry_date}</strong> • Trapped Units: <strong>{b.quantity_remaining}</strong>
                    </div>
                    <Button
                      variant="danger"
                      size="xs"
                      onClick={() => {
                        setAdjForm({
                          batch_id: b.id,
                          adjustment_type: 'DAMAGED_EXPIRED',
                          quantity_delta: -b.quantity_remaining,
                          reason: `Statutory write-off of expired stock (${b.batch_number})`,
                        });
                        setShowAdjustmentModal(true);
                      }}
                      className="w-full mt-2 justify-center"
                    >
                      Write-Off Expired Stock
                    </Button>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}

      {/* SUB-TAB 3: Movement Audit Ledger */}
      {subTab === 'movements' && (
        <div className="bg-white dark:bg-slate-900 border border-slate-200/80 dark:border-slate-800 rounded-xl overflow-hidden shadow-2xs">
          <div className="p-4 border-b border-slate-200 dark:border-slate-800 flex items-center justify-between">
            <div>
              <h3 className="text-sm font-bold text-slate-900 dark:text-white">
                Immutable Stock Movement Ledger
              </h3>
              <p className="text-xs text-slate-500">
                Append-only regulatory audit log. Cannot be modified or deleted.
              </p>
            </div>
            <span className="text-xs text-slate-500 font-mono">{movements.length} logged events</span>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left">
              <thead className="bg-slate-50 dark:bg-slate-800/60 text-slate-600 dark:text-slate-300 uppercase tracking-wider text-[10px] border-b border-slate-200 dark:border-slate-800">
                <tr>
                  <th className="px-4 py-3">Timestamp</th>
                  <th className="px-4 py-3">Type</th>
                  <th className="px-4 py-3">Medicine & Lot</th>
                  <th className="px-4 py-3 text-right">Delta</th>
                  <th className="px-4 py-3 text-right">Balance</th>
                  <th className="px-4 py-3">Actor</th>
                  <th className="px-4 py-3">Reason / Reference</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                {movements.map((m) => (
                  <tr key={m.id} className="hover:bg-slate-50 dark:hover:bg-slate-800/30">
                    <td className="px-4 py-3 text-slate-500 whitespace-nowrap font-mono text-[11px]">
                      {new Date(m.created_at).toLocaleString()}
                    </td>
                    <td className="px-4 py-3 whitespace-nowrap">
                      <span
                        className={`text-[10px] font-mono px-2 py-0.5 rounded font-bold border ${
                          m.movement_type === 'DISPENSING_DEDUCTION'
                            ? 'bg-rose-50 text-rose-700 border-rose-200 dark:bg-rose-950 dark:text-rose-300'
                            : m.movement_type === 'PURCHASE_RECEIPT' || m.movement_type === 'OPENING_STOCK'
                            ? 'bg-emerald-50 text-emerald-700 border-emerald-200 dark:bg-emerald-950 dark:text-emerald-300'
                            : 'bg-amber-50 text-amber-700 border-amber-200 dark:bg-amber-950 dark:text-amber-300'
                        }`}
                      >
                        {m.movement_type}
                      </span>
                    </td>
                    <td className="px-4 py-3">
                      <div className="font-semibold text-slate-900 dark:text-white">{m.medicine_name}</div>
                      <div className="text-[11px] text-slate-500 font-mono">Lot: {m.batch_number}</div>
                    </td>
                    <td
                      className={`px-4 py-3 text-right font-mono font-bold ${
                        m.quantity_delta > 0
                          ? 'text-emerald-600 dark:text-emerald-400'
                          : 'text-rose-600 dark:text-rose-400'
                      }`}
                    >
                      {m.quantity_delta > 0 ? `+${m.quantity_delta}` : m.quantity_delta}
                    </td>
                    <td className="px-4 py-3 text-right font-mono font-semibold text-slate-900 dark:text-white">
                      {m.quantity_after}
                    </td>
                    <td className="px-4 py-3 whitespace-nowrap">
                      <div className="font-medium text-slate-800 dark:text-slate-200">{m.actor_name}</div>
                      <div className="text-[10px] text-slate-500 font-mono">{m.actor_role}</div>
                    </td>
                    <td className="px-4 py-3 text-slate-600 dark:text-slate-400 max-w-xs truncate">
                      {m.reason}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* MODAL 1: Stock Receipt Modal */}
      {showReceiptModal && (
        <div className="fixed inset-0 z-50 bg-slate-950/70 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl max-w-lg w-full p-6 space-y-4 shadow-2xl">
            <div className="flex items-center justify-between border-b border-slate-100 dark:border-slate-800 pb-3">
              <h3 className="text-base font-bold text-slate-900 dark:text-white flex items-center gap-2">
                <Plus className="w-5 h-5 text-emerald-600" />
                Receive New Stock / Manufacturing Lot
              </h3>
              <button
                type="button"
                onClick={() => setShowReceiptModal(false)}
                className="text-slate-400 hover:text-slate-700 dark:hover:text-white"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <form onSubmit={handleStockReceipt} className="space-y-4 text-xs">
              <div>
                <label className="block font-semibold text-slate-700 dark:text-slate-300 mb-1">
                  Medicine *
                </label>
                <select
                  value={receiptForm.medicine_id}
                  onChange={(e) => setReceiptForm({ ...receiptForm, medicine_id: e.target.value })}
                  className="w-full px-3 py-2 bg-white dark:bg-slate-800 border border-slate-300 dark:border-slate-700 rounded-lg text-slate-900 dark:text-white"
                  required
                >
                  {medicines.map((m) => (
                    <option key={m.id} value={m.id}>
                      {m.display_name} ({m.dosage_form})
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label className="block font-semibold text-slate-700 dark:text-slate-300 mb-1">
                  Wholesale Supplier
                </label>
                <select
                  value={receiptForm.supplier_id}
                  onChange={(e) => setReceiptForm({ ...receiptForm, supplier_id: e.target.value })}
                  className="w-full px-3 py-2 bg-white dark:bg-slate-800 border border-slate-300 dark:border-slate-700 rounded-lg text-slate-900 dark:text-white"
                >
                  <option value="">-- Independent / Direct Transfer --</option>
                  {suppliers.map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.name}
                    </option>
                  ))}
                </select>
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block font-semibold text-slate-700 dark:text-slate-300 mb-1">
                    Batch / Lot Number *
                  </label>
                  <input
                    type="text"
                    value={receiptForm.batch_number}
                    onChange={(e) => setReceiptForm({ ...receiptForm, batch_number: e.target.value })}
                    placeholder="e.g. AMX250101"
                    className="w-full px-3 py-2 bg-white dark:bg-slate-800 border border-slate-300 dark:border-slate-700 rounded-lg text-slate-900 dark:text-white font-mono"
                    required
                  />
                </div>
                <div>
                  <label className="block font-semibold text-slate-700 dark:text-slate-300 mb-1">
                    Expiry Date *
                  </label>
                  <input
                    type="date"
                    value={receiptForm.expiry_date}
                    onChange={(e) => setReceiptForm({ ...receiptForm, expiry_date: e.target.value })}
                    className="w-full px-3 py-2 bg-white dark:bg-slate-800 border border-slate-300 dark:border-slate-700 rounded-lg text-slate-900 dark:text-white font-mono"
                    required
                  />
                </div>
              </div>

              <div className="grid grid-cols-3 gap-3">
                <div>
                  <label className="block font-semibold text-slate-700 dark:text-slate-300 mb-1">
                    Quantity Received *
                  </label>
                  <input
                    type="number"
                    min="1"
                    value={receiptForm.quantity_received}
                    onChange={(e) => setReceiptForm({ ...receiptForm, quantity_received: parseInt(e.target.value, 10) || 0 })}
                    className="w-full px-3 py-2 bg-white dark:bg-slate-800 border border-slate-300 dark:border-slate-700 rounded-lg text-slate-900 dark:text-white font-mono"
                    required
                  />
                </div>
                <div>
                  <label className="block font-semibold text-slate-700 dark:text-slate-300 mb-1">
                    Unit Cost ($)
                  </label>
                  <input
                    type="number"
                    step="0.01"
                    min="0"
                    value={(receiptForm.unit_cost_cents / 100).toFixed(2)}
                    onChange={(e) => setReceiptForm({ ...receiptForm, unit_cost_cents: Math.round(parseFloat(e.target.value || '0') * 100) })}
                    className="w-full px-3 py-2 bg-white dark:bg-slate-800 border border-slate-300 dark:border-slate-700 rounded-lg text-slate-900 dark:text-white font-mono"
                  />
                </div>
                <div>
                  <label className="block font-semibold text-slate-700 dark:text-slate-300 mb-1">
                    Selling Price ($)
                  </label>
                  <input
                    type="number"
                    step="0.01"
                    min="0"
                    value={(receiptForm.unit_selling_price_cents / 100).toFixed(2)}
                    onChange={(e) => setReceiptForm({ ...receiptForm, unit_selling_price_cents: Math.round(parseFloat(e.target.value || '0') * 100) })}
                    className="w-full px-3 py-2 bg-white dark:bg-slate-800 border border-slate-300 dark:border-slate-700 rounded-lg text-slate-900 dark:text-white font-mono"
                  />
                </div>
              </div>

              <div>
                <label className="block font-semibold text-slate-700 dark:text-slate-300 mb-1">
                  Dispensary Storage Location
                </label>
                <input
                  type="text"
                  value={receiptForm.storage_location}
                  onChange={(e) => setReceiptForm({ ...receiptForm, storage_location: e.target.value })}
                  placeholder="e.g. Shelf B2 - Antibiotics Section"
                  className="w-full px-3 py-2 bg-white dark:bg-slate-800 border border-slate-300 dark:border-slate-700 rounded-lg text-slate-900 dark:text-white"
                />
              </div>

              <div className="flex justify-end gap-3 pt-3 border-t border-slate-100 dark:border-slate-800">
                <Button variant="secondary" size="sm" type="button" onClick={() => setShowReceiptModal(false)}>
                  Cancel
                </Button>
                <Button variant="primary" size="sm" type="submit">
                  Record Stock Receipt
                </Button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* MODAL 2: Stock Adjustment Modal */}
      {showAdjustmentModal && (
        <div className="fixed inset-0 z-50 bg-slate-950/70 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl max-w-md w-full p-6 space-y-4 shadow-2xl">
            <div className="flex items-center justify-between border-b border-slate-100 dark:border-slate-800 pb-3">
              <h3 className="text-base font-bold text-slate-900 dark:text-white flex items-center gap-2">
                <TrendingDown className="w-5 h-5 text-amber-500" />
                Physical Stock Adjustment / Write-Off
              </h3>
              <button
                type="button"
                onClick={() => setShowAdjustmentModal(false)}
                className="text-slate-400 hover:text-slate-700 dark:hover:text-white"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <form onSubmit={handleStockAdjustment} className="space-y-4 text-xs">
              <div>
                <label className="block font-semibold text-slate-700 dark:text-slate-300 mb-1">
                  Select Lot / Batch *
                </label>
                <select
                  value={adjForm.batch_id}
                  onChange={(e) => setAdjForm({ ...adjForm, batch_id: e.target.value })}
                  className="w-full px-3 py-2 bg-white dark:bg-slate-800 border border-slate-300 dark:border-slate-700 rounded-lg text-slate-900 dark:text-white"
                  required
                >
                  {batches.map((b) => (
                    <option key={b.id} value={b.id}>
                      Lot #{b.batch_number} (Remaining: {b.quantity_remaining}) - Exp: {b.expiry_date}
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label className="block font-semibold text-slate-700 dark:text-slate-300 mb-1">
                  Adjustment Type *
                </label>
                <select
                  value={adjForm.adjustment_type}
                  onChange={(e) => setAdjForm({ ...adjForm, adjustment_type: e.target.value as any })}
                  className="w-full px-3 py-2 bg-white dark:bg-slate-800 border border-slate-300 dark:border-slate-700 rounded-lg text-slate-900 dark:text-white"
                  required
                >
                  <option value="DAMAGED_EXPIRED">Damaged / Expired Lot Write-Off</option>
                  <option value="PHYSICAL_COUNT_ADJUSTMENT">Physical Discrepancy Correction</option>
                  <option value="CUSTOMER_RETURN">Customer Return</option>
                  <option value="SUPPLIER_RETURN">Supplier Lot Return</option>
                </select>
              </div>

              <div>
                <label className="block font-semibold text-slate-700 dark:text-slate-300 mb-1">
                  Quantity Delta (Negative for deduction, positive for addition) *
                </label>
                <input
                  type="number"
                  value={adjForm.quantity_delta}
                  onChange={(e) => setAdjForm({ ...adjForm, quantity_delta: parseInt(e.target.value, 10) || 0 })}
                  className="w-full px-3 py-2 bg-white dark:bg-slate-800 border border-slate-300 dark:border-slate-700 rounded-lg text-slate-900 dark:text-white font-mono"
                  required
                />
              </div>

              <div>
                <label className="block font-semibold text-slate-700 dark:text-slate-300 mb-1">
                  Clinical & Regulatory Rationale *
                </label>
                <textarea
                  rows={3}
                  value={adjForm.reason}
                  onChange={(e) => setAdjForm({ ...adjForm, reason: e.target.value })}
                  placeholder="Document specific reason for audit trail..."
                  className="w-full px-3 py-2 bg-white dark:bg-slate-800 border border-slate-300 dark:border-slate-700 rounded-lg text-slate-900 dark:text-white"
                  required
                />
              </div>

              <div className="flex justify-end gap-3 pt-3 border-t border-slate-100 dark:border-slate-800">
                <Button variant="secondary" size="sm" type="button" onClick={() => setShowAdjustmentModal(false)}>
                  Cancel
                </Button>
                <Button variant="danger" size="sm" type="submit">
                  Execute Adjustment
                </Button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
};
