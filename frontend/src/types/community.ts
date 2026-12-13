/**
 * Types for PharmacyGuard Community Edition Walk-In Counter Consultations.
 */

export type MRDTStatus = 'NOT_DONE' | 'CONFIRMED_POSITIVE' | 'CONFIRMED_NEGATIVE' | 'TESTING_UNAVAILABLE';

export type G6PDEpistemicStatus =
  | 'NOT_COLLECTED'
  | 'REPORTED_UNKNOWN'
  | 'CONFIRMED_NORMAL'
  | 'CONFIRMED_DEFICIENT'
  | 'NOT_TESTED';

export type EpistemicStatus =
  | 'CONFIRMED_OBJECTIVE'
  | 'REPORTED_UNVERIFIED'
  | 'PATIENT_UNKNOWN'
  | 'NOT_COLLECTED'
  | 'CLINICALLY_IRRELEVANT';

export type AllergyEpistemicState = EpistemicStatus;

export type ConsultationLifecycleState =
  | 'DRAFT'
  | 'VERIFICATION_COMPLETED'
  | 'FINDINGS_REVIEWED'
  | 'PRESCRIBER_CLARIFICATION_PENDING'
  | 'REFERRED'
  | 'APPROVED_FOR_DISPENSING'
  | 'COMPLETED'
  | 'AMENDED';

export interface AllergyEntry {
  allergen: string;
  state: AllergyEpistemicState;
  reaction?: string;
}

export interface DiagnosticTestEntry {
  test_name: string;
  result: string;
  epistemic_status: EpistemicStatus;
}

export interface ConsultationItem {
  id?: string;
  drug_name: string;
  strength: string;
  dosage_form: string;
  dose_amount: number;
  dose_unit: string;
  frequency: string;
  duration_days: number;
  route: string;
  instructions?: string;
  legal_category: 'OTC' | 'P' | 'POM';
}

export interface CommunityFinding {
  id: string;
  rule_identifier: string;
  category: string;
  severity: 'HIGH' | 'MODERATE' | 'LOW' | 'INFO';
  epistemic_status?: EpistemicStatus;
  title: string;
  description: string;
  action_required: string;
  is_red_flag: boolean;
  requires_referral: boolean;
}

export interface CommunityConsultation {
  id: string;
  consultation_number: string;
  patient_id?: string | null;
  patient_name?: string | null;
  patient_identifier: string;
  status: ConsultationLifecycleState;
  age_years?: number | null;
  age_months?: number | null;
  gender?: string | null;
  weight_kg?: number | null;
  temperature_c?: number | null;
  sbp_mmhg?: number | null;
  dbp_mmhg?: number | null;
  heart_rate_bpm?: number | null;
  respiratory_rate_bpm?: number | null;
  spo2_percent?: number | null;
  mrdt_status: MRDTStatus;
  g6pd_status: G6PDEpistemicStatus;
  chief_complaint: string;
  symptoms: string[];
  allergies: AllergyEntry[];
  current_medications: string[];
  medical_history?: string[];
  diagnostic_tests?: DiagnosticTestEntry[];
  uncovered_clinical_areas?: string[];
  evaluated_rules_count?: number;
  referral_triggered: boolean;
  referral_urgency?: 'EMERGENCY' | 'URGENT' | 'ROUTINE' | null;
  referral_reason?: string | null;
  referral_notes?: string | null;
  pharmacist_notes?: string | null;
  dispense_rationale?: string | null;
  version: number;
  created_at: string;
  updated_at: string;
  items: ConsultationItem[];
  findings: CommunityFinding[];
}

export interface ConsultationCreatePayload {
  patient_id?: string | null;
  patient_name?: string | null;
  patient_identifier: string;
  age_years?: number | null;
  age_months?: number | null;
  gender?: string | null;
  weight_kg?: number | null;
  temperature_c?: number | null;
  sbp_mmhg?: number | null;
  dbp_mmhg?: number | null;
  heart_rate_bpm?: number | null;
  respiratory_rate_bpm?: number | null;
  spo2_percent?: number | null;
  mrdt_status: MRDTStatus;
  g6pd_status: G6PDEpistemicStatus;
  chief_complaint: string;
  symptoms: string[];
  allergies: AllergyEntry[];
  current_medications: string[];
  medical_history?: string[];
  diagnostic_tests?: DiagnosticTestEntry[];
  proposed_items: ConsultationItem[];
}

export interface ConsultationTransitionPayload {
  target_state: ConsultationLifecycleState;
  pharmacist_notes?: string;
  dispense_rationale?: string;
  referral_notes?: string;
}

export interface ClinicalRuleMetadata {
  id: string;
  name: string;
  category: string;
  version: string;
  source_reference: string;
  clinical_trigger: string;
  approval_status: string;
  is_active: boolean;
}

// -----------------------------------------------------------------------------
// Workflow B: Prescription Scanner & 7-Field Human Confirmation Gate Types
// -----------------------------------------------------------------------------

export interface CommunityPrescriptionScanItem {
  id: string;
  scan_id: string;
  item_index: number;
  ocr_drug_name: string;
  ocr_strength?: string | null;
  ocr_dosage_form?: string | null;
  ocr_dose_amount?: number | null;
  ocr_dose_unit?: string | null;
  ocr_route?: string | null;
  ocr_frequency?: string | null;
  ocr_duration_days?: number | null;
  confidence_drug_name: number;
  confidence_strength: number;
  confidence_dosage_form: number;
  confidence_dose: number;
  confidence_route: number;
  confidence_frequency: number;
  confidence_duration: number;
  confirmed_drug_name?: string | null;
  confirmed_strength?: string | null;
  confirmed_dosage_form?: string | null;
  confirmed_dose_amount?: number | null;
  confirmed_dose_unit?: string | null;
  confirmed_route?: string | null;
  confirmed_frequency?: string | null;
  confirmed_duration_days?: number | null;
  confirmed_instructions?: string | null;
  legal_category: 'POM' | 'P' | 'OTC' | 'RESTRICTED';
  is_pharmacist_confirmed: boolean;
  is_drug_name_confirmed?: boolean;
  is_strength_confirmed?: boolean;
  is_dosage_form_confirmed?: boolean;
  is_dose_confirmed?: boolean;
  is_route_confirmed?: boolean;
  is_frequency_confirmed?: boolean;
  is_duration_confirmed?: boolean;
  confirmed_by?: string | null;
  confirmed_at?: string | null;
}

export interface CommunityPrescriptionScan {
  id: string;
  scan_number: string;
  patient_identifier: string;
  patient_name?: string | null;
  patient_age?: string | null;
  prescription_date?: string | null;
  original_filename: string;
  content_type: string;
  file_size_bytes: number;
  image_data_base64?: string | null;
  extracted_raw_text?: string | null;
  overall_confidence: number;
  low_confidence_flag: boolean;
  status: 'PENDING_REVIEW' | 'HUMAN_CONFIRMED' | 'VERIFICATION_COMPLETED' | 'DISPENSED' | 'REJECTED';
  pharmacist_confirmed_by?: string | null;
  pharmacist_confirmed_at?: string | null;
  pharmacist_review_notes?: string | null;
  is_synthetic: boolean;
  created_at: string;
  updated_at: string;
  items: CommunityPrescriptionScanItem[];
}

export interface ItemConfirmPayload {
  item_id: string;
  confirmed_drug_name: string;
  confirm_drug_name: boolean;
  confirmed_strength: string;
  confirm_strength: boolean;
  confirmed_dosage_form: string;
  confirm_dosage_form: boolean;
  confirmed_dose_amount: number;
  confirm_dose: boolean;
  confirmed_dose_unit: string;
  confirmed_route: string;
  confirm_route: boolean;
  confirmed_frequency: string;
  confirm_frequency: boolean;
  confirmed_duration_days: number;
  confirm_duration: boolean;
  confirmed_instructions?: string | null;
  legal_category: 'POM' | 'P' | 'OTC' | 'RESTRICTED';
}

export interface PrescriptionConfirmPayload {
  items: ItemConfirmPayload[];
  pharmacist_review_notes?: string | null;
}

export interface PrescriptionUploadPayload {
  filename: string;
  content_type: string;
  image_base64: string;
  patient_identifier?: string;
  raw_text_override?: string;
}


