import React, { useState, useEffect } from 'react';
import {
  TrendingUp,
  ShieldAlert,
  Boxes,
  ShieldCheck,
  ArrowLeft,
  Building2,
  FileBarChart2,
} from 'lucide-react';
import { ChiefOversightDashboard } from './ChiefOversightDashboard';
import { EscalationQueueTable } from './EscalationQueueTable';
import { InventoryTable } from '../inventory/InventoryTable';
import { AuditAndOverrideLedger } from './AuditAndOverrideLedger';
import { PrescriptionDetailPanel } from '../prescriptions/PrescriptionDetailPanel';
import { Button } from '../common/Button';
import { BatchInventoryView } from './BatchInventoryView';
import { PharmacyAdministrationWorkspace } from '../administration/PharmacyAdministrationWorkspace';
import { useAuth } from '../../context/AuthContext';
import { OperationsReport } from './OperationsReport';

export type ChiefOversightTab = 'overview' | 'escalations' | 'inventory' | 'batches' | 'audit' | 'reports' | 'administration';

export interface ChiefOversightWorkspaceProps {
  initialTab?: ChiefOversightTab;
}

export const ChiefOversightWorkspace: React.FC<ChiefOversightWorkspaceProps> = ({
  initialTab = 'overview',
}) => {
  const { user } = useAuth();
  const [activeTab, setActiveTab] = useState<ChiefOversightTab>(() => {
    if (typeof window !== 'undefined') {
      const tabParam = new URLSearchParams(window.location.search).get('tab') as ChiefOversightTab;
      if (tabParam && ['overview', 'escalations', 'inventory', 'batches', 'audit', 'reports', 'administration'].includes(tabParam)) {
        return tabParam;
      }
    }
    return initialTab;
  });

  const [inspectedPrescriptionId, setInspectedPrescriptionId] = useState<string | null>(null);
  const [restockMedicationId, setRestockMedicationId] = useState<string | null>(null);

  const handleTabChange = (tab: ChiefOversightTab) => {
    setActiveTab(tab);
    setInspectedPrescriptionId(null);
    if (typeof window !== 'undefined') {
      const url = new URL(window.location.href);
      url.searchParams.set('tab', tab);
      url.searchParams.delete('rx');
      window.history.pushState({}, '', url.toString());
    }
  };

  const handleSelectMedicationForRestock = (medicationId: string) => {
    setRestockMedicationId(medicationId);
    handleTabChange('inventory');
  };

  const handleInspectPrescription = (prescriptionId: string) => {
    setInspectedPrescriptionId(prescriptionId);
  };

  const handleBackFromInspection = () => {
    setInspectedPrescriptionId(null);
  };

  // Sync with browser back/forward
  useEffect(() => {
    const handlePopState = () => {
      const tabParam = new URLSearchParams(window.location.search).get('tab') as ChiefOversightTab;
      if (tabParam && ['overview', 'escalations', 'inventory', 'batches', 'audit', 'reports', 'administration'].includes(tabParam)) {
        setActiveTab(tabParam);
      }
    };
    window.addEventListener('popstate', handlePopState);
    return () => window.removeEventListener('popstate', handlePopState);
  }, []);

  return (
    <div className="space-y-6" data-testid="chief-oversight-workspace">
      {/* If a prescription is currently being inspected in clinical detail view */}
      {inspectedPrescriptionId ? (
        <div className="space-y-4">
          <div className="flex items-center justify-between bg-white dark:bg-slate-900 p-3 rounded-xl border border-slate-200/80 dark:border-slate-800 shadow-2xs">
            <Button
              size="sm"
              variant="outline"
              onClick={handleBackFromInspection}
              className="text-xs"
            >
              <ArrowLeft className="w-3.5 h-3.5 mr-1.5" />
              Return to Escalation Queue
            </Button>
            <span className="text-xs text-sky-600 dark:text-sky-400 font-mono">
              Chief Pharmacist Clinical Inspection View
            </span>
          </div>
          <PrescriptionDetailPanel
            prescriptionId={inspectedPrescriptionId}
            onBack={handleBackFromInspection}
          />
        </div>
      ) : (
        <>
          {/* Chief Workspace Main Tab Bar */}
          <div className="flex border-b border-slate-200 dark:border-slate-800 gap-2 sm:gap-6 overflow-x-auto pb-1 text-sm font-medium">
            <button
              onClick={() => handleTabChange('overview')}
              className={`pb-3 px-2 border-b-2 flex items-center gap-2 whitespace-nowrap transition ${
                activeTab === 'overview'
                  ? 'border-sky-600 text-sky-700 dark:text-sky-400 font-semibold'
                  : 'border-transparent text-slate-500 hover:text-slate-900 dark:text-slate-400 dark:hover:text-slate-200'
              }`}
            >
              <TrendingUp className="w-4 h-4" />
              Executive Dashboard
            </button>

            <button
              onClick={() => handleTabChange('escalations')}
              className={`pb-3 px-2 border-b-2 flex items-center gap-2 whitespace-nowrap transition ${
                activeTab === 'escalations'
                  ? 'border-orange-500 text-orange-700 dark:text-orange-400 font-semibold'
                  : 'border-transparent text-slate-500 hover:text-slate-900 dark:text-slate-400 dark:hover:text-slate-200'
              }`}
            >
              <ShieldAlert className="w-4 h-4" />
              Escalations
            </button>

            <button
              onClick={() => handleTabChange('batches')}
              className={`pb-3 px-2 border-b-2 flex items-center gap-2 whitespace-nowrap transition ${
                activeTab === 'batches'
                  ? 'border-emerald-600 text-emerald-700 dark:text-emerald-400 font-semibold'
                  : 'border-transparent text-slate-500 hover:text-slate-900 dark:text-slate-400 dark:hover:text-slate-200'
              }`}
            >
              <Boxes className="w-4 h-4" />
              Batch & Expiry Inventory
            </button>

            <button
              onClick={() => handleTabChange('inventory')}
              className={`pb-3 px-2 border-b-2 flex items-center gap-2 whitespace-nowrap transition ${
                activeTab === 'inventory'
                  ? 'border-blue-600 text-blue-700 dark:text-blue-400 font-semibold'
                  : 'border-transparent text-slate-500 hover:text-slate-900 dark:text-slate-400 dark:hover:text-slate-200'
              }`}
            >
              <Boxes className="w-4 h-4" />
              Central Inventory
            </button>

            <button
              onClick={() => handleTabChange('audit')}
              className={`pb-3 px-2 border-b-2 flex items-center gap-2 whitespace-nowrap transition ${
                activeTab === 'audit'
                  ? 'border-purple-600 text-purple-700 dark:text-purple-400 font-semibold'
                  : 'border-transparent text-slate-500 hover:text-slate-900 dark:text-slate-400 dark:hover:text-slate-200'
              }`}
            >
              <ShieldCheck className="w-4 h-4" />
              Safety and activity
            </button>

            <button
              onClick={() => handleTabChange('reports')}
              className={`pb-3 px-2 border-b-2 flex items-center gap-2 whitespace-nowrap transition ${
                activeTab === 'reports'
                  ? 'border-sky-600 text-sky-700 dark:text-sky-400 font-semibold'
                  : 'border-transparent text-slate-500 hover:text-slate-900 dark:text-slate-400 dark:hover:text-slate-200'
              }`}
            >
              <FileBarChart2 className="w-4 h-4" />
              Operational Reports
            </button>

            {user?.roles.some((role) => role === 'pharmacy_admin' || role === 'chief_pharmacist') && (
              <button
                onClick={() => handleTabChange('administration')}
                className={`pb-3 px-2 border-b-2 flex items-center gap-2 whitespace-nowrap transition ${
                  activeTab === 'administration'
                    ? 'border-sky-600 text-sky-700 dark:text-sky-400 font-semibold'
                    : 'border-transparent text-slate-500 hover:text-slate-900 dark:text-slate-400 dark:hover:text-slate-200'
                }`}
              >
                <Building2 className="w-4 h-4" />
                Pharmacy Administration
              </button>
            )}
          </div>

          {/* Active Tab Content */}
          <div className="pt-2">
            {activeTab === 'overview' && (
              <ChiefOversightDashboard
                onNavigateTab={handleTabChange}
                onSelectMedicationForRestock={handleSelectMedicationForRestock}
              />
            )}

            {activeTab === 'escalations' && (
              <EscalationQueueTable
                onInspectPrescription={handleInspectPrescription}
              />
            )}

            {activeTab === 'batches' && <BatchInventoryView />}

            {activeTab === 'inventory' && (
              <InventoryTable
                initialMedicationIdForRestock={restockMedicationId}
                onClearInitialMedication={() => setRestockMedicationId(null)}
              />
            )}

            {activeTab === 'audit' && <AuditAndOverrideLedger />}

            {activeTab === 'reports' && <OperationsReport />}

            {activeTab === 'administration' && user?.roles.some((role) => role === 'pharmacy_admin' || role === 'chief_pharmacist') && (
              <PharmacyAdministrationWorkspace />
            )}
          </div>
        </>
      )}
    </div>
  );
};
