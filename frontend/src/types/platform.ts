export interface PlatformChiefAccount {
  id: string;
  username: string;
  full_name: string;
  is_active: boolean;
  must_change_password: boolean;
  last_login_at?: string | null;
}

export interface PlatformPharmacy {
  id: string;
  name: string;
  license_number: string;
  locality: string;
  phone: string;
  email: string;
  is_active: boolean;
  is_demo: boolean;
  created_at: string;
  staff_count: number;
  active_staff_count: number;
  chief_accounts: PlatformChiefAccount[];
  last_activity_at?: string | null;
}

export interface PharmacyRegistrationPayload {
  name: string;
  license_number: string;
  address: string;
  locality: string;
  phone: string;
  email: string;
  superintendent_pharmacist_name: string;
  superintendent_pharmacist_pin: string;
  chief_username: string;
  chief_full_name: string;
  chief_email: string;
}

export interface PharmacyRegistrationResult {
  pharmacy: PlatformPharmacy;
  chief_username: string;
  temporary_password: string;
}

export interface ChiefPasswordResetResult {
  username: string;
  temporary_password: string;
}

export interface PharmacyUsage {
  pharmacy_id: string;
  pharmacy_name: string;
  is_active: boolean;
  patients_registered: number;
  consultations: number;
  prescription_scans: number;
  prescriptions_verified: number;
  dispensings_completed: number;
  active_staff: number;
  ai_requests: number;
  ai_input_tokens: number;
  ai_output_tokens: number;
  ai_estimated_cost_usd: number;
  ai_unpriced_requests: number;
}

export interface PlatformUsageReport {
  month: string;
  period_start: string;
  period_end: string;
  pharmacies: PharmacyUsage[];
  totals: PharmacyUsage;
  pricing_note: string;
}

export interface PlatformAuditEntry {
  id: string;
  timestamp: string;
  actor_username: string;
  action: string;
  entity_type: string;
  entity_id: string;
  details: string;
  ip_address?: string | null;
}
