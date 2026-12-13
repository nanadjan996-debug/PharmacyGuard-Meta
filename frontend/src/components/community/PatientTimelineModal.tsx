import React, { useState, useEffect } from 'react';
import { X, Clock, AlertTriangle, ShieldAlert, Pill, RefreshCw } from 'lucide-react';
import { api } from '../../services/api';
import { PatientDetail, PatientTimelineItem } from '../../types/patient';
import { humanizeLabel } from '../../utils/display';

interface PatientTimelineModalProps {
  isOpen: boolean;
  onClose: () => void;
  patientId: string;
  onFactRefuted?: () => void;
}

export const PatientTimelineModal: React.FC<PatientTimelineModalProps> = ({
  isOpen,
  onClose,
  patientId,
  onFactRefuted,
}) => {
  const [patient, setPatient] = useState<PatientDetail | null>(null);
  const [timeline, setTimeline] = useState<PatientTimelineItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Refutation inline state
  const [refutingFactId, setRefutingFactId] = useState<string | null>(null);
  const [refutationRationale, setRefutationRationale] = useState('');
  const [refuteLoading, setRefuteLoading] = useState(false);

  const fetchPatientData = async () => {
    if (!patientId) return;
    setLoading(true);
    setError(null);
    try {
      const [pat, tim] = await Promise.all([
        api.patients.get(patientId),
        api.patients.getTimeline(patientId),
      ]);
      setPatient(pat);
      setTimeline(tim);
    } catch (err: any) {
      setError(err?.message || 'Failed to load patient history');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (isOpen && patientId) {
      fetchPatientData();
    }
  }, [isOpen, patientId]);

  if (!isOpen) return null;

  const handleRefute = async (factId: string) => {
    if (!refutationRationale.trim() || refutationRationale.trim().length < 5) {
      alert('Please provide a clinical rationale (at least 5 characters) for refuting this fact.');
      return;
    }
    setRefuteLoading(true);
    try {
      await api.patients.refuteClinicalFact(patientId, factId, refutationRationale.trim());
      setRefutingFactId(null);
      setRefutationRationale('');
      await fetchPatientData();
      if (onFactRefuted) onFactRefuted();
    } catch (err: any) {
      alert(err?.message || 'Failed to refute clinical fact');
    } finally {
      setRefuteLoading(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/60 backdrop-blur-xs p-4 overflow-y-auto">
      <div className="bg-white rounded-xl shadow-2xl border border-slate-200 w-full max-w-4xl max-h-[92vh] flex flex-col overflow-hidden animate-in fade-in zoom-in-95 duration-150">
        {/* Header */}
        <div className="px-6 py-4 bg-slate-900 text-white flex items-center justify-between border-b border-slate-800">
          <div className="flex items-center gap-3">
            <div className="p-2 bg-indigo-600/30 text-indigo-400 rounded-lg border border-indigo-500/40">
              <Clock className="w-5 h-5" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <h3 className="font-semibold text-lg text-white">
                  {patient ? `${patient.full_name}` : 'Patient profile'}
                </h3>
                {patient && (
                  <span className="px-2 py-0.5 rounded-full text-xs font-mono bg-slate-800 text-indigo-300 border border-indigo-500/30">
                    {patient.patient_identifier}
                  </span>
                )}
              </div>
              <p className="text-xs text-slate-300">
                Patient history and health information
              </p>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <button
              onClick={fetchPatientData}
              title="Refresh timeline"
              className="text-slate-400 hover:text-white p-1.5 rounded-md hover:bg-slate-800 transition-colors"
            >
              <RefreshCw className="w-4 h-4" />
            </button>
            <button
              onClick={onClose}
              className="text-slate-400 hover:text-white p-1.5 rounded-md hover:bg-slate-800 transition-colors"
            >
              <X className="w-5 h-5" />
            </button>
          </div>
        </div>

        {/* Modal Body */}
        <div className="flex-1 overflow-y-auto p-6 space-y-6 text-sm">
          {loading ? (
            <div className="py-16 text-center text-slate-500 flex flex-col items-center justify-center gap-2">
              <div className="w-8 h-8 border-3 border-emerald-500 border-t-transparent rounded-full animate-spin"></div>
              <span>Loading patient history...</span>
            </div>
          ) : error ? (
            <div className="p-4 bg-rose-50 border border-rose-200 text-rose-800 rounded-lg">
              {error}
            </div>
          ) : patient ? (
            <>
              {/* Summary Demographics Strip */}
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 p-4 bg-slate-50 border border-slate-200 rounded-lg text-xs">
                <div>
                  <span className="text-slate-500 block">Age / Gender:</span>
                  <span className="font-semibold text-slate-800">
                    {patient.age_display} • {patient.gender}
                  </span>
                </div>
                <div>
                  <span className="text-slate-500 block">Contact Phone:</span>
                  <span className="font-semibold text-slate-800">{patient.phone_number || 'None'}</span>
                </div>
                <div>
                  <span className="text-slate-500 block">Locality / Address:</span>
                  <span className="font-semibold text-slate-800 truncate block">{patient.address_locality || 'None'}</span>
                </div>
                <div>
                  <span className="text-slate-500 block">Pharmacy visits:</span>
                  <span className="font-semibold text-slate-800">{timeline.length} recorded</span>
                </div>
              </div>

              {/* Active Clinical Facts & Regimen */}
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                {/* Allergies & Comorbidities */}
                <div className="p-4 border border-slate-200 rounded-xl bg-white space-y-3">
                  <h4 className="font-semibold text-xs text-slate-700 uppercase tracking-wider flex items-center gap-2">
                    <ShieldAlert className="w-4 h-4 text-rose-500" />
                    Allergies and health conditions
                  </h4>

                  {patient.clinical_facts.length === 0 ? (
                    <p className="text-xs text-slate-400 italic">No allergies or comorbidities documented.</p>
                  ) : (
                    <div className="space-y-2">
                      {patient.clinical_facts.map((fact) => (
                        <div
                          key={fact.id}
                          className="p-2.5 rounded-lg border border-slate-100 bg-slate-50 text-xs flex flex-col gap-1"
                        >
                          <div className="flex items-center justify-between">
                            <span className="font-semibold text-slate-800 flex items-center gap-1.5">
                              {fact.category === 'ALLERGY' ? (
                                <span className="w-2 h-2 rounded-full bg-rose-500"></span>
                              ) : (
                                <span className="w-2 h-2 rounded-full bg-blue-500"></span>
                              )}
                              {fact.fact_display}
                            </span>
                            <span
                              className={`px-2 py-0.5 rounded-full text-[10px] font-medium border ${
                                fact.epistemic_status === 'CONFIRMED_OBJECTIVE'
                                  ? 'bg-emerald-50 text-emerald-700 border-emerald-200'
                                  : 'bg-amber-50 text-amber-700 border-amber-200'
                              }`}
                            >
                              {humanizeLabel(fact.epistemic_status)}
                            </span>
                          </div>

                          {fact.reaction_details && (
                            <p className="text-[11px] text-slate-600 pl-3.5">
                              Reaction: {fact.reaction_details}
                            </p>
                          )}

                          <div className="flex items-center justify-between text-[10px] text-slate-400 pt-1 border-t border-slate-100">
                            <span>Documented by: {fact.recorded_by_name}</span>
                            {refutingFactId !== fact.id ? (
                              <button
                                type="button"
                                onClick={() => setRefutingFactId(fact.id)}
                                className="text-rose-600 hover:text-rose-800 font-medium hover:underline"
                              >
                                Refute Fact
                              </button>
                            ) : null}
                          </div>

                          {/* Refutation form */}
                          {refutingFactId === fact.id && (
                            <div className="mt-2 p-2 bg-rose-50 border border-rose-200 rounded-md space-y-2">
                              <p className="text-[11px] text-rose-800 font-medium">
                                Clinical Rationale for Refutation (audited):
                              </p>
                              <input
                                type="text"
                                value={refutationRationale}
                                onChange={(e) => setRefutationRationale(e.target.value)}
                                placeholder="e.g. Formal allergy panel negative / diagnosis resolved"
                                className="w-full px-2 py-1 bg-white border border-rose-300 rounded text-xs"
                              />
                              <div className="flex justify-end gap-2">
                                <button
                                  type="button"
                                  onClick={() => {
                                    setRefutingFactId(null);
                                    setRefutationRationale('');
                                  }}
                                  className="px-2 py-0.5 text-xs text-slate-600 hover:text-slate-800"
                                >
                                  Cancel
                                </button>
                                <button
                                  type="button"
                                  disabled={refuteLoading}
                                  onClick={() => handleRefute(fact.id)}
                                  className="px-2 py-0.5 text-xs bg-rose-600 text-white rounded font-medium hover:bg-rose-700"
                                >
                                  {refuteLoading ? 'Saving...' : 'Confirm Refutation'}
                                </button>
                              </div>
                            </div>
                          )}
                        </div>
                      ))}
                    </div>
                  )}
                </div>

                {/* Chronic Medications */}
                <div className="p-4 border border-slate-200 rounded-xl bg-white space-y-3">
                  <h4 className="font-semibold text-xs text-slate-700 uppercase tracking-wider flex items-center gap-2">
                    <Pill className="w-4 h-4 text-emerald-500" />
                    Chronic Regimen / Active Home Medications
                  </h4>

                  {patient.medications.length === 0 ? (
                    <p className="text-xs text-slate-400 italic">No chronic medications documented.</p>
                  ) : (
                    <div className="space-y-2">
                      {patient.medications.map((med) => (
                        <div
                          key={med.id}
                          className="p-2.5 rounded-lg border border-slate-100 bg-slate-50 text-xs flex flex-col gap-1"
                        >
                          <div className="flex items-center justify-between">
                            <span className="font-semibold text-slate-800">
                              {med.drug_name} {med.strength || ''}
                            </span>
                            <span className="text-[10px] text-slate-500 font-mono">
                              {med.frequency || 'Daily'}
                            </span>
                          </div>
                          {med.indication && (
                            <p className="text-[11px] text-slate-600">
                              Indication: {med.indication}
                            </p>
                          )}
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </div>

              {/* Longitudinal Consultations Timeline */}
              <div className="space-y-3">
                <h4 className="font-semibold text-xs text-slate-700 uppercase tracking-wider flex items-center gap-2">
                  <Clock className="w-4 h-4 text-indigo-500" />
                  Chronological Counter Visits &amp; Encounters
                </h4>

                {timeline.length === 0 ? (
                  <div className="p-8 text-center border border-dashed border-slate-200 rounded-xl text-slate-400 text-xs">
                    No prior consultations recorded for this patient.
                  </div>
                ) : (
                  <div className="relative pl-6 space-y-4 before:absolute before:left-2 before:top-2 before:bottom-2 before:w-0.5 before:bg-slate-200">
                    {timeline.map((enc) => (
                      <div key={enc.encounter_id} className="relative group">
                        {/* Dot indicator */}
                        <div
                          className={`absolute -left-[23px] top-1.5 w-3.5 h-3.5 rounded-full border-2 border-white shadow-xs ${
                            enc.has_red_flag
                              ? 'bg-rose-500'
                              : enc.status === 'COMPLETED_DISPENSED'
                              ? 'bg-emerald-500'
                              : 'bg-indigo-500'
                          }`}
                        ></div>

                        {/* Card */}
                        <div className="p-4 rounded-xl border border-slate-200 bg-white hover:border-indigo-300 transition-colors shadow-2xs">
                          <div className="flex items-center justify-between gap-2 mb-1.5 flex-wrap">
                            <div className="flex items-center gap-2">
                              <span className="font-mono text-xs font-bold text-slate-800">
                                {enc.encounter_number}
                              </span>
                              <span
                                className={`px-2 py-0.5 rounded-full text-[10px] font-medium border ${
                                  enc.has_red_flag
                                    ? 'bg-rose-50 text-rose-700 border-rose-200'
                                    : 'bg-slate-100 text-slate-700 border-slate-200'
                                }`}
                              >
                                {enc.status}
                              </span>
                              {enc.referral_urgency && (
                                <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-rose-600 text-white flex items-center gap-1">
                                  <AlertTriangle className="w-3 h-3" />
                                  {enc.referral_urgency}
                                </span>
                              )}
                            </div>
                            <span className="text-[11px] text-slate-400">
                              {new Date(enc.timestamp).toLocaleDateString(undefined, {
                                year: 'numeric',
                                month: 'short',
                                day: 'numeric',
                                hour: '2-digit',
                                minute: '2-digit',
                              })}
                            </span>
                          </div>

                          <p className="text-xs text-slate-700 mb-2">
                            <span className="font-medium text-slate-900">Encounter Narrative:</span> {enc.summary}
                          </p>

                          <div className="flex items-center justify-between text-[11px] text-slate-500 pt-2 border-t border-slate-100">
                            <span>Clinician: {enc.prescriber_or_clinician}</span>
                            <span>{enc.items_count} item{enc.items_count === 1 ? '' : 's'} dispensed / advised</span>
                          </div>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </>
          ) : null}
        </div>

        {/* Footer */}
        <div className="px-6 py-3 bg-slate-50 border-t border-slate-200 flex justify-end">
          <button
            onClick={onClose}
            className="px-4 py-2 bg-slate-800 text-white rounded-lg text-xs font-medium hover:bg-slate-700"
          >
            Close Profile
          </button>
        </div>
      </div>
    </div>
  );
};
