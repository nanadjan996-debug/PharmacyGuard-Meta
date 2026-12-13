/**
 * PharmacyGuard Patient Registry & Epistemic Clinical Profiles Types
 * Adheres to Ghana Data Protection Act 843 single-pharmacy clinical workspace data model.
 */

export type EpistemicFactStatus =
  | 'CONFIRMED_OBJECTIVE'
  | 'REPORTED_UNVERIFIED'
  | 'PATIENT_UNKNOWN'
  | 'NOT_COLLECTED'
  | 'CLINICALLY_IRRELEVANT'
  | 'REFUTED_INACTIVE';

export interface PatientClinicalFact {
  id: string;
  patient_id: string;
  category: 'ALLERGY' | 'COMORBIDITY' | 'DIAGNOSTIC' | 'WARNING';
  fact_key: string;
  fact_display: string;
  epistemic_status: EpistemicFactStatus;
  reaction_details?: string | null;
  documented_at: string;
  recorded_by_name: string;
  is_active: boolean;
  source_consultation_id?: string | null;
}

export interface PatientMedication {
  id: string;
  patient_id: string;
  drug_name: string;
  strength?: string | null;
  dosage_form?: string | null;
  frequency?: string | null;
  indication?: string | null;
  start_date?: string | null;
  is_active: boolean;
  notes?: string | null;
  epistemic_status: EpistemicFactStatus;
  last_confirmed_at?: string | null;
  recorded_by_name?: string | null;
  created_at: string;
}

export interface PatientListItem {
  id: string;
  patient_identifier: string;
  first_name: string;
  last_name: string;
  full_name: string;
  age_display: string;
  gender: 'FEMALE' | 'MALE' | 'OTHER' | 'UNKNOWN';
  phone_number?: string | null;
  address_locality?: string | null;
  allergies_count: number;
  comorbidities_count: number;
  active_medications_count: number;
  created_at: string;
  last_visit_at?: string | null;
}

export interface PatientDetail {
  id: string;
  patient_identifier: string;
  first_name: string;
  last_name: string;
  full_name: string;
  date_of_birth?: string | null;
  recorded_age_years?: number | null;
  recorded_age_months?: number | null;
  age_display: string;
  gender: 'FEMALE' | 'MALE' | 'OTHER' | 'UNKNOWN';
  phone_number?: string | null;
  address_locality?: string | null;
  emergency_contact_name?: string | null;
  emergency_contact_phone?: string | null;
  emergency_contact_relationship?: string | null;
  national_id_number?: string | null;
  is_active: boolean;
  created_at: string;
  updated_at: string;
  clinical_facts: PatientClinicalFact[];
  medications: PatientMedication[];
  recent_consultations_count: number;
}

export interface PatientTimelineItem {
  encounter_id: string;
  encounter_type: 'CONSULTATION' | 'PRESCRIPTION_SCAN' | 'DISPENSING';
  encounter_number: string;
  timestamp: string;
  summary: string;
  status: string;
  prescriber_or_clinician: string;
  items_count: number;
  has_red_flag: boolean;
  referral_urgency?: string | null;
}

export interface PatientCreatePayload {
  first_name: string;
  last_name: string;
  date_of_birth?: string | null;
  recorded_age_years?: number | null;
  recorded_age_months?: number | null;
  gender: 'FEMALE' | 'MALE' | 'OTHER' | 'UNKNOWN';
  phone_number?: string | null;
  address_locality?: string | null;
  emergency_contact_name?: string | null;
  emergency_contact_phone?: string | null;
  emergency_contact_relationship?: string | null;
  national_id_number?: string | null;
  initial_allergies?: {
    category: 'ALLERGY';
    fact_key: string;
    fact_display: string;
    epistemic_status: EpistemicFactStatus;
    reaction_details?: string | null;
  }[];
  initial_comorbidities?: {
    category: 'COMORBIDITY';
    fact_key: string;
    fact_display: string;
    epistemic_status: EpistemicFactStatus;
  }[];
  initial_medications?: {
    drug_name: string;
    strength?: string | null;
    dosage_form?: string | null;
    frequency?: string | null;
    indication?: string | null;
  }[];
}

export interface PharmacyProfile {
  id: string;
  name: string;
  license_number: string;
  superintendent_pharmacist_name: string;
  superintendent_pharmacist_pin: string;
  address: string;
  locality: string;
  phone: string;
  email: string;
  is_active: boolean;
  customer_return_policy: 'QUARANTINE' | 'RESTOCK_IF_UNEXPIRED';
}

export interface PharmacyBranding {
  name: string;
}

