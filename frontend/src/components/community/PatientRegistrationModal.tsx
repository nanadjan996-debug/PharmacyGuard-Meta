import React, { useState } from 'react';
import { createPortal } from 'react-dom';
import { X, UserPlus, AlertCircle, ShieldAlert, HeartPulse, Pill, CheckCircle2 } from 'lucide-react';
import { api } from '../../services/api';
import { PatientCreatePayload, PatientDetail, EpistemicFactStatus } from '../../types/patient';
import { humanizeLabel } from '../../utils/display';

interface PatientRegistrationModalProps {
  isOpen: boolean;
  onClose: () => void;
  onPatientCreated: (patient: PatientDetail) => void;
}

export const PatientRegistrationModal: React.FC<PatientRegistrationModalProps> = ({
  isOpen,
  onClose,
  onPatientCreated,
}) => {
  const [firstName, setFirstName] = useState('');
  const [lastName, setLastName] = useState('');
  const [ageYears, setAgeYears] = useState<string>('');
  const [ageMonths, setAgeMonths] = useState<string>('');
  const [gender, setGender] = useState<'FEMALE' | 'MALE' | 'OTHER' | 'UNKNOWN'>('FEMALE');
  const [phone, setPhone] = useState('');
  const [locality, setLocality] = useState('');
  const [emergencyName, setEmergencyName] = useState('');
  const [emergencyPhone, setEmergencyPhone] = useState('');
  const [emergencyRel, setEmergencyRel] = useState('');
  const [nationalId, setNationalId] = useState('');

  // Initial Allergies
  const [allergyKey, setAllergyKey] = useState('');
  const [allergyDetails, setAllergyDetails] = useState('');
  const [allergyStatus, setAllergyStatus] = useState<EpistemicFactStatus>('REPORTED_UNVERIFIED');
  const [allergiesList, setAllergiesList] = useState<
    { category: 'ALLERGY'; fact_key: string; fact_display: string; epistemic_status: EpistemicFactStatus; reaction_details?: string }[]
  >([]);

  // Initial Comorbidities
  const [comorbidityKey, setComorbidityKey] = useState('');
  const [comorbiditiesList, setComorbiditiesList] = useState<
    { category: 'COMORBIDITY'; fact_key: string; fact_display: string; epistemic_status: EpistemicFactStatus }[]
  >([]);

  // Initial Medications
  const [medDrug, setMedDrug] = useState('');
  const [medStrength, setMedStrength] = useState('');
  const [medFreq, setMedFreq] = useState('');
  const [medIndication, setMedIndication] = useState('');
  const [medicationsList, setMedicationsList] = useState<
    { drug_name: string; strength?: string; dosage_form?: string; frequency?: string; indication?: string }[]
  >([]);

  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (!isOpen) return null;

  const handleAddAllergy = () => {
    if (!allergyKey.trim()) return;
    setAllergiesList([
      ...allergiesList,
      {
        category: 'ALLERGY',
        fact_key: allergyKey.trim().toLowerCase(),
        fact_display: allergyKey.trim(),
        epistemic_status: allergyStatus,
        reaction_details: allergyDetails.trim() || undefined,
      },
    ]);
    setAllergyKey('');
    setAllergyDetails('');
  };

  const handleAddComorbidity = () => {
    if (!comorbidityKey.trim()) return;
    setComorbiditiesList([
      ...comorbiditiesList,
      {
        category: 'COMORBIDITY',
        fact_key: comorbidityKey.trim().toLowerCase(),
        fact_display: comorbidityKey.trim(),
        epistemic_status: 'CONFIRMED_OBJECTIVE',
      },
    ]);
    setComorbidityKey('');
  };

  const handleAddMedication = () => {
    if (!medDrug.trim()) return;
    setMedicationsList([
      ...medicationsList,
      {
        drug_name: medDrug.trim(),
        strength: medStrength.trim() || undefined,
        frequency: medFreq.trim() || undefined,
        indication: medIndication.trim() || undefined,
      },
    ]);
    setMedDrug('');
    setMedStrength('');
    setMedFreq('');
    setMedIndication('');
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!firstName.trim() || !lastName.trim()) {
      setError('First and last name are required');
      return;
    }

    setLoading(true);
    setError(null);

    const payload: PatientCreatePayload = {
      first_name: firstName.trim(),
      last_name: lastName.trim(),
      recorded_age_years: ageYears ? parseInt(ageYears, 10) : null,
      recorded_age_months: ageMonths ? parseInt(ageMonths, 10) : null,
      gender,
      phone_number: phone.trim() || null,
      address_locality: locality.trim() || null,
      emergency_contact_name: emergencyName.trim() || null,
      emergency_contact_phone: emergencyPhone.trim() || null,
      emergency_contact_relationship: emergencyRel.trim() || null,
      national_id_number: nationalId.trim() || null,
      initial_allergies: allergiesList,
      initial_comorbidities: comorbiditiesList,
      initial_medications: medicationsList,
    };

    try {
      const patient = await api.patients.create(payload);
      onPatientCreated(patient);
      onClose();
    } catch (err: any) {
      setError(err?.message || 'Failed to register patient');
    } finally {
      setLoading(false);
    }
  };

  return createPortal(
    <div className="fixed inset-0 z-50 flex items-center justify-center overflow-x-hidden overflow-y-auto bg-slate-900/60 p-2 backdrop-blur-xs sm:p-4">
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="patient-registration-title"
        className="flex min-w-0 w-full max-w-3xl max-h-[92vh] flex-col overflow-hidden rounded-xl border border-slate-200 bg-white shadow-2xl animate-in fade-in zoom-in-95 duration-150"
      >
        {/* Header */}
        <div className="flex items-center justify-between gap-3 border-b border-slate-800 bg-slate-900 px-4 py-4 text-white sm:px-6">
          <div className="flex min-w-0 items-center gap-3">
            <div className="p-2 bg-emerald-600/30 text-emerald-400 rounded-lg border border-emerald-500/40">
              <UserPlus className="w-5 h-5" />
            </div>
            <div>
              <h3 id="patient-registration-title" className="text-base font-semibold text-white sm:text-lg">Register a patient</h3>
              <p className="text-xs text-slate-300">Add patient details and current health information.</p>
            </div>
          </div>
          <button
            onClick={onClose}
            aria-label="Close patient registration"
            className="text-slate-400 hover:text-white p-1 rounded-md transition-colors"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Content Form */}
        <form onSubmit={handleSubmit} className="min-w-0 flex-1 space-y-6 overflow-x-hidden overflow-y-auto p-4 text-sm sm:p-6">
          {error && (
            <div className="p-3 bg-rose-50 border border-rose-200 text-rose-800 rounded-lg flex items-center gap-2">
              <AlertCircle className="w-4 h-4 shrink-0 text-rose-600" />
              <span>{error}</span>
            </div>
          )}

          {/* Core Demographics */}
          <div>
            <h4 className="mb-3 flex items-center gap-2 text-xs font-semibold tracking-wide text-slate-800">
              <span className="w-2 h-2 rounded-full bg-emerald-500"></span>
              Patient details
            </h4>
            <div className="grid min-w-0 grid-cols-1 gap-4 sm:grid-cols-2">
              <div className="min-w-0">
                <label className="block text-xs font-medium text-slate-700 mb-1">First name *</label>
                <input
                  type="text"
                  required
                  value={firstName}
                  onChange={(e) => setFirstName(e.target.value)}
                  placeholder="e.g. Kwame"
                  className="w-full px-3 py-2 bg-white border border-slate-300 rounded-lg text-slate-800 focus:outline-hidden focus:ring-2 focus:ring-emerald-500"
                />
              </div>
              <div className="min-w-0">
                <label className="block text-xs font-medium text-slate-700 mb-1">Last name *</label>
                <input
                  type="text"
                  required
                  value={lastName}
                  onChange={(e) => setLastName(e.target.value)}
                  placeholder="e.g. Mensah"
                  className="w-full px-3 py-2 bg-white border border-slate-300 rounded-lg text-slate-800 focus:outline-hidden focus:ring-2 focus:ring-emerald-500"
                />
              </div>

              <div className="grid min-w-0 grid-cols-3 gap-2">
                <div className="col-span-2">
                  <label className="block text-xs font-medium text-slate-700 mb-1">Age (years)</label>
                  <input
                    type="number"
                    min="0"
                    max="125"
                    value={ageYears}
                    onChange={(e) => setAgeYears(e.target.value)}
                    placeholder="e.g. 35"
                    className="w-full px-3 py-2 bg-white border border-slate-300 rounded-lg text-slate-800 focus:outline-hidden focus:ring-2 focus:ring-emerald-500"
                  />
                </div>
                <div className="min-w-0">
                  <label className="block text-xs font-medium text-slate-700 mb-1">Extra months</label>
                  <input
                    type="number"
                    min="0"
                    max="59"
                    value={ageMonths}
                    onChange={(e) => setAgeMonths(e.target.value)}
                    placeholder="m"
                    className="w-full px-3 py-2 bg-white border border-slate-300 rounded-lg text-slate-800 focus:outline-hidden focus:ring-2 focus:ring-emerald-500"
                  />
                </div>
              </div>

              <div className="min-w-0">
                <label className="block text-xs font-medium text-slate-700 mb-1">Gender *</label>
                <select
                  value={gender}
                  onChange={(e) => setGender(e.target.value as any)}
                  className="w-full px-3 py-2 bg-white border border-slate-300 rounded-lg text-slate-800 focus:outline-hidden focus:ring-2 focus:ring-emerald-500"
                >
                  <option value="FEMALE">Female</option>
                  <option value="MALE">Male</option>
                  <option value="OTHER">Other</option>
                  <option value="UNKNOWN">Unknown</option>
                </select>
              </div>

              <div className="min-w-0">
                <label className="block text-xs font-medium text-slate-700 mb-1">Phone Number (Ghana)</label>
                <input
                  type="text"
                  value={phone}
                  onChange={(e) => setPhone(e.target.value)}
                  placeholder="e.g. 0244 123 456"
                  className="w-full px-3 py-2 bg-white border border-slate-300 rounded-lg text-slate-800 focus:outline-hidden focus:ring-2 focus:ring-emerald-500"
                />
              </div>

              <div>
                <label className="block text-xs font-medium text-slate-700 mb-1">Address / Locality</label>
                <input
                  type="text"
                  value={locality}
                  onChange={(e) => setLocality(e.target.value)}
                  placeholder="e.g. Osu, Accra"
                  className="w-full px-3 py-2 bg-white border border-slate-300 rounded-lg text-slate-800 focus:outline-hidden focus:ring-2 focus:ring-emerald-500"
                />
              </div>
            </div>
          </div>

          {/* Emergency & ID */}
          <div className="pt-2 border-t border-slate-100">
            <h4 className="mb-3 flex items-center gap-2 text-xs font-semibold tracking-wide text-slate-800">
              <span className="w-2 h-2 rounded-full bg-slate-400"></span>
              Emergency contact and identification
            </h4>
            <div className="grid min-w-0 grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
              <div>
                <label className="block text-xs text-slate-600 mb-1">Contact Name</label>
                <input
                  type="text"
                  value={emergencyName}
                  onChange={(e) => setEmergencyName(e.target.value)}
                  placeholder="e.g. Esi Mensah"
                  className="w-full min-w-0 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs"
                />
              </div>
              <div>
                <label className="block text-xs text-slate-600 mb-1">Contact Phone</label>
                <input
                  type="text"
                  value={emergencyPhone}
                  onChange={(e) => setEmergencyPhone(e.target.value)}
                  placeholder="e.g. 0244 987 654"
                  className="w-full min-w-0 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs"
                />
              </div>
              <div>
                <label className="block text-xs text-slate-600 mb-1">Relationship</label>
                <input
                  type="text"
                  value={emergencyRel}
                  onChange={(e) => setEmergencyRel(e.target.value)}
                  placeholder="e.g. Spouse / Sibling"
                  className="w-full min-w-0 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs"
                />
              </div>
              <div>
                <label className="block text-xs text-slate-600 mb-1">National ID (Ghana Card)</label>
                <input
                  type="text"
                  value={nationalId}
                  onChange={(e) => setNationalId(e.target.value)}
                  placeholder="e.g. GHA-123456789-0"
                  className="w-full min-w-0 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs"
                />
              </div>
            </div>
          </div>

          {/* Documented Allergies with Epistemic Status */}
          <div className="pt-2 border-t border-slate-100">
            <h4 className="mb-2 flex items-center gap-2 text-xs font-semibold tracking-wide text-slate-800">
              <ShieldAlert className="w-4 h-4 text-rose-500" />
              Allergies and reactions
            </h4>
            <div className="p-3 bg-slate-50 border border-slate-200 rounded-lg space-y-3">
              <div className="grid min-w-0 grid-cols-1 items-center gap-2 sm:grid-cols-2">
                <input
                  type="text"
                  value={allergyKey}
                  onChange={(e) => setAllergyKey(e.target.value)}
                  placeholder="Allergy (e.g. penicillin)"
                  className="w-full min-w-0 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs"
                />
                <select
                  value={allergyStatus}
                  onChange={(e) => setAllergyStatus(e.target.value as EpistemicFactStatus)}
                  className="w-full min-w-0 rounded-lg border border-slate-300 bg-white px-2 py-1.5 text-xs"
                >
                  <option value="REPORTED_UNVERIFIED">Reported, not confirmed</option>
                  <option value="CONFIRMED_OBJECTIVE">Confirmed</option>
                  <option value="PATIENT_UNKNOWN">Patient unsure</option>
                  <option value="NOT_COLLECTED">Not provided</option>
                  <option value="CLINICALLY_IRRELEVANT">Not relevant</option>
                </select>
                <input
                  type="text"
                  value={allergyDetails}
                  onChange={(e) => setAllergyDetails(e.target.value)}
                  placeholder="Reaction (e.g. rash or swelling)"
                  className="w-full min-w-0 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs"
                />
                <button
                  type="button"
                  onClick={handleAddAllergy}
                  className="w-full rounded-lg bg-slate-800 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-700 sm:col-span-2 sm:w-fit"
                >
                  Add Allergy
                </button>
              </div>

              {allergiesList.length > 0 && (
                <div className="flex flex-wrap gap-2 mt-2">
                  {allergiesList.map((a, i) => (
                    <span
                      key={i}
                      className="inline-flex items-center gap-1.5 px-2.5 py-1 bg-rose-50 border border-rose-200 text-rose-800 rounded-full text-xs font-medium"
                    >
                      <ShieldAlert className="w-3.5 h-3.5 text-rose-600" />
                      {a.fact_display} ({humanizeLabel(a.epistemic_status)})
                      <button
                        type="button"
                        onClick={() => setAllergiesList(allergiesList.filter((_, idx) => idx !== i))}
                        className="text-rose-400 hover:text-rose-600"
                      >
                        <X className="w-3 h-3" />
                      </button>
                    </span>
                  ))}
                </div>
              )}
            </div>
          </div>

          {/* Chronic Comorbidities */}
          <div className="pt-2 border-t border-slate-100">
            <h4 className="mb-2 flex items-center gap-2 text-xs font-semibold tracking-wide text-slate-800">
              <HeartPulse className="w-4 h-4 text-blue-500" />
              Health conditions
            </h4>
            <div className="p-3 bg-slate-50 border border-slate-200 rounded-lg space-y-3">
              <div className="flex min-w-0 flex-col gap-2 sm:flex-row">
                <input
                  type="text"
                  value={comorbidityKey}
                  onChange={(e) => setComorbidityKey(e.target.value)}
                  placeholder="Comorbidity (e.g. Hypertension, Type 2 Diabetes, Asthma, PUD)"
                  className="w-full min-w-0 flex-1 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs"
                />
                <button
                  type="button"
                  onClick={handleAddComorbidity}
                  className="w-full shrink-0 rounded-lg bg-slate-800 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-700 sm:w-auto"
                >
                  Add Condition
                </button>
              </div>

              {comorbiditiesList.length > 0 && (
                <div className="flex flex-wrap gap-2 mt-2">
                  {comorbiditiesList.map((c, i) => (
                    <span
                      key={i}
                      className="inline-flex items-center gap-1.5 px-2.5 py-1 bg-blue-50 border border-blue-200 text-blue-800 rounded-full text-xs font-medium"
                    >
                      <HeartPulse className="w-3.5 h-3.5 text-blue-600" />
                      {c.fact_display}
                      <button
                        type="button"
                        onClick={() => setComorbiditiesList(comorbiditiesList.filter((_, idx) => idx !== i))}
                        className="text-blue-400 hover:text-blue-600"
                      >
                        <X className="w-3 h-3" />
                      </button>
                    </span>
                  ))}
                </div>
              )}
            </div>
          </div>

          {/* Chronic Home Medications */}
          <div className="pt-2 border-t border-slate-100">
            <h4 className="mb-2 flex items-center gap-2 text-xs font-semibold tracking-wide text-slate-800">
              <Pill className="w-4 h-4 text-emerald-500" />
              Current medicines
            </h4>
            <div className="p-3 bg-slate-50 border border-slate-200 rounded-lg space-y-3">
              <div className="grid min-w-0 grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-4">
                <input
                  type="text"
                  value={medDrug}
                  onChange={(e) => setMedDrug(e.target.value)}
                  placeholder="Medicine name (e.g. Amlodipine)"
                  className="w-full min-w-0 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs"
                />
                <input
                  type="text"
                  value={medStrength}
                  onChange={(e) => setMedStrength(e.target.value)}
                  placeholder="Strength (e.g. 10mg)"
                  className="px-3 py-1.5 bg-white border border-slate-300 rounded-lg text-xs"
                />
                <input
                  type="text"
                  value={medFreq}
                  onChange={(e) => setMedFreq(e.target.value)}
                  placeholder="How often (e.g. once daily)"
                  className="w-full min-w-0 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs"
                />
                <div className="flex min-w-0 gap-2">
                  <input
                    type="text"
                    value={medIndication}
                    onChange={(e) => setMedIndication(e.target.value)}
                    placeholder="Indication"
                    className="w-full min-w-0 flex-1 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs"
                  />
                  <button
                    type="button"
                    onClick={handleAddMedication}
                    className="shrink-0 rounded-lg bg-slate-800 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-700"
                  >
                    Add
                  </button>
                </div>
              </div>

              {medicationsList.length > 0 && (
                <div className="flex flex-wrap gap-2 mt-2">
                  {medicationsList.map((m, i) => (
                    <span
                      key={i}
                      className="inline-flex items-center gap-1.5 px-2.5 py-1 bg-emerald-50 border border-emerald-200 text-emerald-800 rounded-full text-xs font-medium"
                    >
                      <Pill className="w-3.5 h-3.5 text-emerald-600" />
                      {m.drug_name} {m.strength || ''} ({m.frequency || 'Daily'})
                      <button
                        type="button"
                        onClick={() => setMedicationsList(medicationsList.filter((_, idx) => idx !== i))}
                        className="text-emerald-400 hover:text-emerald-600"
                      >
                        <X className="w-3 h-3" />
                      </button>
                    </span>
                  ))}
                </div>
              )}
            </div>
          </div>

          {/* Footer Action */}
          <div className="flex items-center justify-end gap-3 border-t border-slate-200 pt-4">
            <button
              type="button"
              onClick={onClose}
              className="px-4 py-2 border border-slate-300 text-slate-700 rounded-lg font-medium hover:bg-slate-50 transition-colors"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={loading}
              className="px-5 py-2 bg-emerald-700 text-white rounded-lg font-medium hover:bg-emerald-800 disabled:bg-slate-600 dark:disabled:bg-slate-700 disabled:cursor-not-allowed transition-colors flex items-center gap-2 shadow-xs"
            >
              {loading ? (
                <>Registering...</>
              ) : (
                <>
                  <CheckCircle2 className="w-4 h-4" />
                  Register patient
                </>
              )}
            </button>
          </div>
        </form>
      </div>
    </div>,
    document.body
  );
};
