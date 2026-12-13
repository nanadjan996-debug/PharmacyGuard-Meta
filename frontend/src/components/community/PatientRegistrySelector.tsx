import React, { useState, useEffect, useRef } from 'react';
import { Search, UserCheck, UserPlus, Clock, X } from 'lucide-react';
import { api } from '../../services/api';
import { PatientListItem, PatientDetail } from '../../types/patient';
import { PatientRegistrationModal } from './PatientRegistrationModal';
import { PatientTimelineModal } from './PatientTimelineModal';

interface PatientRegistrySelectorProps {
  selectedPatient: PatientDetail | null;
  onSelectPatient: (patient: PatientDetail | null) => void;
  disabled?: boolean;
}

export const PatientRegistrySelector: React.FC<PatientRegistrySelectorProps> = ({
  selectedPatient,
  onSelectPatient,
  disabled = false,
}) => {
  const [searchTerm, setSearchTerm] = useState('');
  const [searchResults, setSearchResults] = useState<PatientListItem[]>([]);
  const [isOpen, setIsOpen] = useState(false);
  const [loading, setLoading] = useState(false);
  const [isRegisterModalOpen, setIsRegisterModalOpen] = useState(false);
  const [isTimelineModalOpen, setIsTimelineModalOpen] = useState(false);

  const containerRef = useRef<HTMLDivElement>(null);

  // Close dropdown on outside click
  useEffect(() => {
    const handleClickOutside = (e: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setIsOpen(false);
      }
    };
    document.addEventListener('mousedown', handleClickOutside);
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, []);

  // Search patients debounced
  useEffect(() => {
    if (!isOpen) return;
    const timer = setTimeout(async () => {
      setLoading(true);
      try {
        const results = await api.patients.list(searchTerm.trim() || undefined, 8);
        setSearchResults(results);
      } catch (err) {
        console.error('Failed to search patients', err);
      } finally {
        setLoading(false);
      }
    }, 200);

    return () => clearTimeout(timer);
  }, [searchTerm, isOpen]);

  const handleSelect = async (patientItem: PatientListItem) => {
    try {
      const fullDetail = await api.patients.get(patientItem.id);
      onSelectPatient(fullDetail);
      setIsOpen(false);
      setSearchTerm('');
    } catch (err) {
      console.error('Failed to get patient detail', err);
    }
  };

  const handleClear = () => {
    onSelectPatient(null);
    setSearchTerm('');
  };

  return (
    <div className="relative w-full" ref={containerRef}>
      {/* Active Selected Patient Banner */}
      {selectedPatient ? (
        <div className="p-3.5 bg-emerald-50/70 border border-emerald-200 rounded-xl flex items-center justify-between gap-3 shadow-2xs">
          <div className="flex items-center gap-3 min-w-0">
            <div className="p-2 bg-emerald-600 text-white rounded-lg shrink-0 shadow-xs">
              <UserCheck className="w-5 h-5" />
            </div>
            <div className="min-w-0">
              <div className="flex items-center gap-2 flex-wrap">
                <span className="font-semibold text-slate-900 text-sm">{selectedPatient.full_name}</span>
                <span className="px-2 py-0.5 rounded-full text-xs font-mono font-medium bg-emerald-100/80 text-emerald-800 border border-emerald-200">
                  {selectedPatient.patient_identifier}
                </span>
                <span className="text-xs text-slate-600">
                  {selectedPatient.age_display} • {selectedPatient.gender}
                </span>
                {selectedPatient.phone_number && (
                  <span className="text-xs text-slate-500 font-mono">
                    ☎ {selectedPatient.phone_number}
                  </span>
                )}
              </div>

              {/* Known Clinical Facts Badges */}
              <div className="flex items-center gap-2 mt-1.5 flex-wrap">
                {selectedPatient.clinical_facts.filter(f => f.is_active && f.category === 'ALLERGY').length > 0 && (
                  <div className="flex items-center gap-1">
                    <span className="text-[10px] uppercase font-bold text-rose-700 tracking-wider">Allergies:</span>
                    {selectedPatient.clinical_facts
                      .filter(f => f.is_active && f.category === 'ALLERGY')
                      .map(a => (
                        <span
                          key={a.id}
                          className="px-2 py-0.5 bg-rose-100 text-rose-800 rounded-full text-[10px] font-medium border border-rose-200"
                        >
                          {a.fact_display}
                        </span>
                      ))}
                  </div>
                )}

                {selectedPatient.clinical_facts.filter(f => f.is_active && f.category === 'COMORBIDITY').length > 0 && (
                  <div className="flex items-center gap-1">
                    <span className="text-[10px] uppercase font-bold text-blue-700 tracking-wider">Conditions:</span>
                    {selectedPatient.clinical_facts
                      .filter(f => f.is_active && f.category === 'COMORBIDITY')
                      .map(c => (
                        <span
                          key={c.id}
                          className="px-2 py-0.5 bg-blue-100 text-blue-800 rounded-full text-[10px] font-medium border border-blue-200"
                        >
                          {c.fact_display}
                        </span>
                      ))}
                  </div>
                )}

                {selectedPatient.medications.filter(m => m.is_active).length > 0 && (
                  <span className="text-[10px] text-emerald-800 font-medium">
                    • {selectedPatient.medications.filter(m => m.is_active).length} chronic med(s) on file
                  </span>
                )}
              </div>
            </div>
          </div>

          <div className="flex items-center gap-2 shrink-0">
            <button
              type="button"
              onClick={() => setIsTimelineModalOpen(true)}
              className="px-2.5 py-1.5 bg-white border border-slate-300 text-slate-700 rounded-lg text-xs font-medium hover:bg-slate-50 transition-colors flex items-center gap-1.5 shadow-2xs"
            >
              <Clock className="w-3.5 h-3.5 text-indigo-600" />
              <span>History</span>
            </button>
            <button
              type="button"
              disabled={disabled}
              onClick={handleClear}
              title="Clear selected patient"
              className="p-1.5 text-slate-400 hover:text-slate-600 rounded-lg hover:bg-slate-100 transition-colors"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>
      ) : (
        /* Patient Search Bar & Walk-in Actions */
        <div className="space-y-2">
          <div className="flex items-center gap-2">
            <div className="relative flex-1">
              <div className="absolute inset-y-0 left-0 pl-3 flex items-center pointer-events-none text-slate-400">
                <Search className="w-4 h-4" />
              </div>
              <input
                type="text"
                disabled={disabled}
                value={searchTerm}
                onFocus={() => setIsOpen(true)}
                onChange={(e) => {
                  setSearchTerm(e.target.value);
                  setIsOpen(true);
                }}
                placeholder="Search patient by Name, Phone (024...), or ID (PT-2026-XXXX)..."
                className="w-full pl-9 pr-8 py-2 bg-white border border-slate-300 rounded-lg text-xs text-slate-800 placeholder-slate-400 focus:outline-hidden focus:ring-2 focus:ring-emerald-500 focus:border-emerald-500"
              />
              {searchTerm && (
                <button
                  type="button"
                  onClick={() => setSearchTerm('')}
                  className="absolute inset-y-0 right-0 pr-2.5 flex items-center text-slate-400 hover:text-slate-600"
                >
                  <X className="w-3.5 h-3.5" />
                </button>
              )}
            </div>

            <button
              type="button"
              disabled={disabled}
              onClick={() => setIsRegisterModalOpen(true)}
              className="px-3 py-2 bg-emerald-700 text-white rounded-lg text-xs font-medium hover:bg-emerald-800 disabled:bg-slate-600 dark:disabled:bg-slate-700 disabled:cursor-not-allowed transition-colors flex items-center gap-1.5 shrink-0 shadow-2xs"
            >
              <UserPlus className="w-3.5 h-3.5" />
              <span>+ Register Walk-In</span>
            </button>
          </div>

          {/* Dropdown Results */}
          {isOpen && (
            <div className="absolute left-0 right-0 top-full mt-1 bg-white border border-slate-200 rounded-xl shadow-xl z-40 max-h-64 overflow-y-auto divide-y divide-slate-100 animate-in fade-in zoom-in-98 duration-100">
              <div className="px-3 py-1.5 bg-slate-50 text-[11px] font-semibold text-slate-500 uppercase tracking-wider flex items-center justify-between">
                <span>Community Patient Registry</span>
                {loading && <span className="text-[10px] text-emerald-600 animate-pulse">Searching...</span>}
              </div>

              {searchResults.length === 0 && !loading ? (
                <div className="p-4 text-center text-xs text-slate-500">
                  <p>No matching patient found in operating pharmacy workspace.</p>
                  <button
                    type="button"
                    onClick={() => {
                      setIsOpen(false);
                      setIsRegisterModalOpen(true);
                    }}
                    className="mt-2 text-emerald-600 hover:text-emerald-700 font-semibold inline-flex items-center gap-1"
                  >
                    <UserPlus className="w-3 h-3" />
                    Register as new community patient
                  </button>
                </div>
              ) : (
                searchResults.map((patient) => (
                  <button
                    key={patient.id}
                    type="button"
                    onClick={() => handleSelect(patient)}
                    className="w-full px-3 py-2 text-left hover:bg-slate-50 flex items-center justify-between gap-3 transition-colors text-xs"
                  >
                    <div className="min-w-0">
                      <div className="flex items-center gap-2">
                        <span className="font-semibold text-slate-900">{patient.full_name}</span>
                        <span className="font-mono text-[11px] text-slate-500">({patient.patient_identifier})</span>
                      </div>
                      <div className="text-[11px] text-slate-500 flex items-center gap-2 mt-0.5">
                        <span>{patient.age_display} • {patient.gender}</span>
                        {patient.phone_number && <span>• ☎ {patient.phone_number}</span>}
                        {patient.address_locality && <span>• {patient.address_locality}</span>}
                      </div>
                    </div>

                    <div className="flex items-center gap-1.5 shrink-0">
                      {patient.allergies_count > 0 && (
                        <span className="px-1.5 py-0.5 bg-rose-50 text-rose-700 border border-rose-200 rounded text-[10px] font-medium">
                          {patient.allergies_count} allergy
                        </span>
                      )}
                      {patient.comorbidities_count > 0 && (
                        <span className="px-1.5 py-0.5 bg-blue-50 text-blue-700 border border-blue-200 rounded text-[10px] font-medium">
                          {patient.comorbidities_count} cond.
                        </span>
                      )}
                      <span className="text-emerald-600 font-medium text-xs">Select &rarr;</span>
                    </div>
                  </button>
                ))
              )}
            </div>
          )}
        </div>
      )}

      {/* Registration Modal */}
      <PatientRegistrationModal
        isOpen={isRegisterModalOpen}
        onClose={() => setIsRegisterModalOpen(false)}
        onPatientCreated={(patient) => {
          onSelectPatient(patient);
        }}
      />

      {/* Timeline Modal */}
      {selectedPatient && (
        <PatientTimelineModal
          isOpen={isTimelineModalOpen}
          onClose={() => setIsTimelineModalOpen(false)}
          patientId={selectedPatient.id}
          onFactRefuted={async () => {
            const updated = await api.patients.get(selectedPatient.id);
            onSelectPatient(updated);
          }}
        />
      )}
    </div>
  );
};
