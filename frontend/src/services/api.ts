/**
 * PharmacyGuard — Typed API Client
 * Built against verified FastAPI routes with Bearer token injection,
 * typed error handling, and automatic session cleanup on HTTP 401.
 */
import {
  LoginRequest,
  TokenResponse,
  UserProfileResponse,
  LogoutResponse,
  ApiErrorResponse,
  PrescriptionQueueItemResponse,
  PrescriptionDetailResponse,
  ReviewActionRequest,
  ReviewActionResponse,
  EscalationResolutionRequest,
  EscalationResolutionResponse,
  EscalationQueueItemResponse,
  InventorySummaryResponse,
  InventoryItemResponse,
  InventoryItemDetailResponse,
  InventoryTransactionRequest,
  InventoryTransactionResponse,
  ChiefOversightDashboardResponse,
  InventoryExceptionItem,
  OverrideLedgerItem,
  AuditLogItem,
  WorkflowSummaryResponse,
  EducationalCaseListItem,
  EducationalCaseDetailResponse,
  StudentSubmissionRequest,
  StudentSubmissionResponse,
  StudentSubmissionListItem,
  HealthCheckResponse,
  VerificationResponse,
  AIExplanationResponse,
  PharmacistReviewDetail,
} from '../types/api';
import { OperationsReport } from '../types/reports';

const TOKEN_STORAGE_KEY = 'pharmacyguard_access_token';

/**
 * Returns an absolute API base URL compatible with both standard browser
 * environments and Node.js jsdom test runners.
 */
export const getApiBaseUrl = (): string => {
  if (typeof window !== 'undefined' && window.location?.origin && window.location.origin !== 'null') {
    return `${window.location.origin}/api/v1`;
  }
  return 'http://localhost:8000/api/v1';
};

export class ApiError extends Error {
  public status: number;
  public detail: string | unknown;

  constructor(status: number, message: string, detail?: unknown) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.detail = detail || message;
  }
}

type UnauthorizedHandler = () => void;

class ApiClient {
  private token: string | null = null;
  private unauthorizedHandlers: Set<UnauthorizedHandler> = new Set();
  private isHandling401 = false;

  constructor() {
    // Restore token from localStorage on initialization
    if (typeof window !== 'undefined') {
      try {
        this.token = localStorage.getItem(TOKEN_STORAGE_KEY);
      } catch {
        this.token = null;
      }
    }
  }

  /**
   * Register a callback to be called when any request receives a 401 Unauthorized.
   */
  public onUnauthorized(handler: UnauthorizedHandler): () => void {
    this.unauthorizedHandlers.add(handler);
    return () => this.unauthorizedHandlers.delete(handler);
  }

  /**
   * Idempotent notification for 401 Unauthorized to prevent duplicate flapping
   * when multiple asynchronous requests fail simultaneously.
   */
  public notifyUnauthorized(): void {
    this.setToken(null);
    if (this.isHandling401) {
      return;
    }
    this.isHandling401 = true;

    this.unauthorizedHandlers.forEach((handler) => {
      try {
        handler();
      } catch {
        // ignore handler failures
      }
    });

    setTimeout(() => {
      this.isHandling401 = false;
    }, 250);
  }

  /**
   * Reset the 401 handling lock (used in testing or session resets).
   */
  public reset401State(): void {
    this.isHandling401 = false;
  }

  /**
   * Set or clear the current authentication token.
   */
  public setToken(token: string | null): void {
    this.token = token;
    if (token) {
      this.isHandling401 = false;
    }
    if (typeof window !== 'undefined') {
      try {
        if (token) {
          localStorage.setItem(TOKEN_STORAGE_KEY, token);
        } else {
          localStorage.removeItem(TOKEN_STORAGE_KEY);
        }
      } catch {
        // Handle private browsing or restricted quota
      }
    }
  }

  /**
   * Get the current active token.
   */
  public getToken(): string | null {
    if (!this.token && typeof window !== 'undefined') {
      try {
        this.token = localStorage.getItem(TOKEN_STORAGE_KEY);
      } catch {
        this.token = null;
      }
    }
    return this.token;
  }

  /**
   * Low-level fetch wrapper with typed error extraction and bearer token injection.
   */
  public async request<T>(endpoint: string, options: RequestInit = {}): Promise<T> {
    const baseUrl = getApiBaseUrl();
    const url = endpoint.startsWith('http') ? endpoint : `${baseUrl}${endpoint.startsWith('/') ? '' : '/'}${endpoint}`;
    const headers = new Headers(options.headers || {});

    // Inject Bearer token if present
    const currentToken = this.getToken();
    if (currentToken && !headers.has('Authorization')) {
      headers.set('Authorization', `Bearer ${currentToken}`);
    }

    if (!headers.has('Content-Type') && options.body && typeof options.body === 'string') {
      headers.set('Content-Type', 'application/json');
    }

    let response: Response;
    try {
      response = await fetch(url, {
        ...options,
        headers,
      });
    } catch (err: unknown) {
      const message = err instanceof Error ? err.message : 'Network connection error';
      throw new ApiError(0, `Network failure: ${message}`);
    }

    // Handle 401 Unauthorized with debounced notification
    if (response.status === 401) {
      this.notifyUnauthorized();
    }

    if (!response.ok) {
      let errorMessage = `HTTP Error ${response.status}: ${response.statusText}`;
      let errorDetail: unknown = null;

      try {
        const errorData: ApiErrorResponse = await response.json();
        if (errorData && errorData.detail) {
          if (typeof errorData.detail === 'string') {
            errorMessage = errorData.detail;
          } else if (Array.isArray(errorData.detail)) {
            errorMessage = errorData.detail.map((d) => d.msg || JSON.stringify(d)).join('; ');
          }
          errorDetail = errorData.detail;
        }
      } catch {
        // Non-JSON error body fallback
        try {
          const text = await response.text();
          if (text) errorMessage = text;
        } catch {
          // Ignore
        }
      }

      throw new ApiError(response.status, errorMessage, errorDetail);
    }

    // Return JSON or empty object for 204 No Content
    if (response.status === 204) {
      return {} as T;
    }

    return (await response.json()) as T;
  }

  // -------------------------------------------------------------------------
  // Auth Endpoints
  // -------------------------------------------------------------------------
  public auth = {
    login: async (credentials: LoginRequest): Promise<TokenResponse> => {
      const data = await this.request<TokenResponse>('/auth/login', {
        method: 'POST',
        body: JSON.stringify(credentials),
      });
      if (data && data.access_token) {
        this.setToken(data.access_token);
      }
      return data;
    },

    me: async (): Promise<UserProfileResponse> => {
      return this.request<UserProfileResponse>('/auth/me');
    },

    changePassword: async (currentPassword: string, newPassword: string): Promise<{ status: string }> => {
      return this.request<{ status: string }>('/auth/change-password', {
        method: 'POST',
        body: JSON.stringify({ current_password: currentPassword, new_password: newPassword }),
      });
    },

    logout: async (): Promise<LogoutResponse> => {
      try {
        const res = await this.request<LogoutResponse>('/auth/logout', {
          method: 'POST',
        });
        return res;
      } finally {
        this.setToken(null);
      }
    },
  };

  // -------------------------------------------------------------------------
  // Health Endpoint
  // -------------------------------------------------------------------------
  public health = {
    check: async (): Promise<HealthCheckResponse> => {
      return this.request<HealthCheckResponse>('/health');
    },
  };

  // -------------------------------------------------------------------------
  // Prescriptions & Clinical Review Endpoints (Stage 2)
  // -------------------------------------------------------------------------
  public prescriptions = {
    listQueue: async (params?: {
      status?: string;
      has_high_severity?: boolean;
      scenario_key?: string;
      skip?: number;
      limit?: number;
    }): Promise<PrescriptionQueueItemResponse[]> => {
      const query = new URLSearchParams();
      if (params?.status) query.set('status', params.status);
      if (params?.has_high_severity !== undefined) query.set('has_high_severity', String(params.has_high_severity));
      if (params?.scenario_key) query.set('scenario_key', params.scenario_key);
      if (params?.skip !== undefined) query.set('skip', String(params.skip));
      if (params?.limit !== undefined) query.set('limit', String(params.limit));

      const qs = query.toString();
      return this.request<PrescriptionQueueItemResponse[]>(`/prescriptions/queue${qs ? `?${qs}` : ''}`);
    },

    getDetail: async (id: string): Promise<PrescriptionDetailResponse> => {
      return this.request<PrescriptionDetailResponse>(`/prescriptions/${id}`);
    },

    verify: async (id: string): Promise<VerificationResponse> => {
      return this.request<VerificationResponse>(`/prescriptions/${id}/verify`, {
        method: 'POST',
      });
    },

    getAiExplanation: async (id: string): Promise<AIExplanationResponse> => {
      return this.request<AIExplanationResponse>(`/prescriptions/${id}/ai-explanation`, {
        method: 'POST',
      });
    },

    submitReview: async (id: string, review: ReviewActionRequest): Promise<ReviewActionResponse> => {
      return this.request<ReviewActionResponse>(`/prescriptions/${id}/review`, {
        method: 'POST',
        body: JSON.stringify(review),
      });
    },

    getReviews: async (id: string): Promise<PharmacistReviewDetail[]> => {
      return this.request<PharmacistReviewDetail[]>(`/prescriptions/${id}/reviews`);
    },

    resolveEscalation: async (
      id: string,
      resolution: EscalationResolutionRequest
    ): Promise<EscalationResolutionResponse> => {
      // Backend route is POST /oversight/escalations/{prescription_id}/resolve
      return this.request<EscalationResolutionResponse>(`/oversight/escalations/${id}/resolve`, {
        method: 'POST',
        body: JSON.stringify(resolution),
      });
    },
  };

  // -------------------------------------------------------------------------
  // Inventory Management & Chief Oversight Endpoints (Stage 3)
  // -------------------------------------------------------------------------
  public inventory = {
    list: async (params?: {
      skip?: number;
      limit?: number;
      status?: string;
      low_stock?: boolean;
      out_of_stock?: boolean;
      search?: string;
    }): Promise<InventoryItemResponse[]> => {
      const query = new URLSearchParams();
      if (params?.skip !== undefined) query.set('skip', String(params.skip));
      if (params?.limit !== undefined) query.set('limit', String(params.limit));
      if (params?.status) query.set('status', params.status);
      if (params?.low_stock !== undefined) query.set('low_stock', String(params.low_stock));
      if (params?.out_of_stock !== undefined) query.set('out_of_stock', String(params.out_of_stock));
      if (params?.search) query.set('search', params.search);
      const qs = query.toString();
      return this.request<InventoryItemResponse[]>(`/inventory${qs ? `?${qs}` : ''}`);
    },

    getSummary: async (): Promise<InventorySummaryResponse> => {
      return this.request<InventorySummaryResponse>('/inventory/summary');
    },

    getItemDetail: async (medicationId: string): Promise<InventoryItemDetailResponse> => {
      return this.request<InventoryItemDetailResponse>(`/inventory/${medicationId}`);
    },

    recordTransaction: async (
      payload: InventoryTransactionRequest
    ): Promise<InventoryTransactionResponse> => {
      return this.request<InventoryTransactionResponse>('/inventory/transactions', {
        method: 'POST',
        body: JSON.stringify(payload),
      });
    },
  };

  public oversight = {
    getDashboard: async (): Promise<ChiefOversightDashboardResponse> => {
      return this.request<ChiefOversightDashboardResponse>('/oversight/dashboard');
    },

    getEscalations: async (): Promise<EscalationQueueItemResponse[]> => {
      return this.request<EscalationQueueItemResponse[]>('/oversight/escalations');
    },

    resolveEscalation: async (
      prescriptionId: string,
      resolution: EscalationResolutionRequest
    ): Promise<EscalationResolutionResponse> => {
      return this.request<EscalationResolutionResponse>(`/oversight/escalations/${prescriptionId}/resolve`, {
        method: 'POST',
        body: JSON.stringify(resolution),
      });
    },

    getInventorySummary: async (): Promise<InventorySummaryResponse> => {
      return this.request<InventorySummaryResponse>('/inventory/summary');
    },

    getInventoryExceptions: async (): Promise<InventoryExceptionItem[]> => {
      return this.request<InventoryExceptionItem[]>('/oversight/inventory-exceptions');
    },

    getOverrideLedger: async (): Promise<OverrideLedgerItem[]> => {
      return this.request<OverrideLedgerItem[]>('/oversight/override-ledger');
    },

    getAuditLog: async (limit: number = 50): Promise<AuditLogItem[]> => {
      return this.request<AuditLogItem[]>(`/oversight/audit-log?limit=${limit}`);
    },

    getWorkflowSummary: async (): Promise<WorkflowSummaryResponse> => {
      return this.request<WorkflowSummaryResponse>('/oversight/workflow-summary');
    },
  };

  public reports = {
    getOperationsReport: async (startDate: string, endDate: string): Promise<OperationsReport> => {
      const query = new URLSearchParams({ start_date: startDate, end_date: endDate });
      return this.request<OperationsReport>(`/reports/operations?${query.toString()}`);
    },
  };

  // -------------------------------------------------------------------------
  // Educational Simulation Endpoints (Stage 4)
  // -------------------------------------------------------------------------
  public education = {
    listCases: async (params?: { difficulty_level?: string }): Promise<EducationalCaseListItem[]> => {
      const query = new URLSearchParams();
      if (params?.difficulty_level) query.set('difficulty_level', params.difficulty_level);
      const qs = query.toString();
      return this.request<EducationalCaseListItem[]>(`/education/cases${qs ? `?${qs}` : ''}`);
    },

    getCaseDetail: async (id: string): Promise<EducationalCaseDetailResponse> => {
      return this.request<EducationalCaseDetailResponse>(`/education/cases/${id}`);
    },

    submitAssessment: async (
      id: string,
      payload: StudentSubmissionRequest
    ): Promise<StudentSubmissionResponse> => {
      return this.request<StudentSubmissionResponse>(`/education/cases/${id}/submit`, {
        method: 'POST',
        body: JSON.stringify(payload),
      });
    },

    listSubmissions: async (): Promise<StudentSubmissionListItem[]> => {
      return this.request<StudentSubmissionListItem[]>('/education/submissions');
    },

    getHistory: async (): Promise<StudentSubmissionListItem[]> => {
      return this.request<StudentSubmissionListItem[]>('/education/submissions');
    },

    getSubmissionDetail: async (id: string): Promise<StudentSubmissionResponse> => {
      return this.request<StudentSubmissionResponse>(`/education/submissions/${id}`);
    },
  };

  // -------------------------------------------------------------------------
  // Community Counter Consultation Endpoints (Community Edition)
  // -------------------------------------------------------------------------
  public community = {
    createConsultation: async (
      payload: import('../types/community').ConsultationCreatePayload
    ): Promise<import('../types/community').CommunityConsultation> => {
      return this.request<import('../types/community').CommunityConsultation>('/community/consultations', {
        method: 'POST',
        body: JSON.stringify(payload),
      });
    },

    listConsultations: async (): Promise<import('../types/community').CommunityConsultation[]> => {
      return this.request<import('../types/community').CommunityConsultation[]>('/community/consultations');
    },

    getConsultation: async (id: string): Promise<import('../types/community').CommunityConsultation> => {
      return this.request<import('../types/community').CommunityConsultation>(`/community/consultations/${id}`);
    },

    transitionConsultation: async (
      id: string,
      payload: import('../types/community').ConsultationTransitionPayload
    ): Promise<import('../types/community').CommunityConsultation> => {
      return this.request<import('../types/community').CommunityConsultation>(
        `/community/consultations/${id}/transition`,
        {
          method: 'POST',
          body: JSON.stringify(payload),
        }
      );
    },

    listRules: async (): Promise<import('../types/community').ClinicalRuleMetadata[]> => {
      return this.request<import('../types/community').ClinicalRuleMetadata[]>('/community/rules');
    },

    uploadPrescription: async (
      payload: import('../types/community').PrescriptionUploadPayload
    ): Promise<import('../types/community').CommunityPrescriptionScan> => {
      return this.request<import('../types/community').CommunityPrescriptionScan>('/community/prescriptions/upload', {
        method: 'POST',
        body: JSON.stringify(payload),
      });
    },

    listPrescriptions: async (limit: number = 50): Promise<import('../types/community').CommunityPrescriptionScan[]> => {
      return this.request<import('../types/community').CommunityPrescriptionScan[]>(`/community/prescriptions?limit=${limit}`);
    },

    getPrescription: async (id: string): Promise<import('../types/community').CommunityPrescriptionScan> => {
      return this.request<import('../types/community').CommunityPrescriptionScan>(`/community/prescriptions/${id}`);
    },

    confirmPrescriptionGate: async (
      id: string,
      payload: import('../types/community').PrescriptionConfirmPayload
    ): Promise<import('../types/community').CommunityPrescriptionScan> => {
      return this.request<import('../types/community').CommunityPrescriptionScan>(
        `/community/prescriptions/${id}/confirm-gate`,
        {
          method: 'POST',
          body: JSON.stringify(payload),
        }
      );
    },

  };

  public patients = {
    list: async (search?: string, limit: number = 50): Promise<import('../types/patient').PatientListItem[]> => {
      const q = search ? `?search=${encodeURIComponent(search)}&limit=${limit}` : `?limit=${limit}`;
      return this.request<import('../types/patient').PatientListItem[]>(`/patients${q}`);
    },

    get: async (id: string): Promise<import('../types/patient').PatientDetail> => {
      return this.request<import('../types/patient').PatientDetail>(`/patients/${id}`);
    },

    create: async (payload: import('../types/patient').PatientCreatePayload): Promise<import('../types/patient').PatientDetail> => {
      return this.request<import('../types/patient').PatientDetail>('/patients', {
        method: 'POST',
        body: JSON.stringify(payload),
      });
    },

    update: async (id: string, payload: Partial<import('../types/patient').PatientCreatePayload>): Promise<import('../types/patient').PatientDetail> => {
      return this.request<import('../types/patient').PatientDetail>(`/patients/${id}`, {
        method: 'PUT',
        body: JSON.stringify(payload),
      });
    },

    getTimeline: async (id: string): Promise<import('../types/patient').PatientTimelineItem[]> => {
      return this.request<import('../types/patient').PatientTimelineItem[]>(`/patients/${id}/timeline`);
    },

    addClinicalFact: async (
      patientId: string,
      payload: {
        category: 'ALLERGY' | 'COMORBIDITY' | 'DIAGNOSTIC' | 'WARNING';
        fact_key: string;
        fact_display: string;
        epistemic_status: import('../types/patient').EpistemicFactStatus;
        reaction_details?: string | null;
      }
    ): Promise<import('../types/patient').PatientClinicalFact> => {
      return this.request<import('../types/patient').PatientClinicalFact>(`/patients/${patientId}/clinical-facts`, {
        method: 'POST',
        body: JSON.stringify(payload),
      });
    },

    refuteClinicalFact: async (
      patientId: string,
      factId: string,
      rationale: string
    ): Promise<{ status: string; message: string }> => {
      return this.request<{ status: string; message: string }>(
        `/patients/${patientId}/clinical-facts/${factId}/refute?rationale=${encodeURIComponent(rationale)}`,
        {
          method: 'PUT',
        }
      );
    },

    addMedication: async (
      patientId: string,
      payload: {
        drug_name: string;
        strength?: string | null;
        dosage_form?: string | null;
        frequency?: string | null;
        indication?: string | null;
        notes?: string | null;
      }
    ): Promise<import('../types/patient').PatientMedication> => {
      return this.request<import('../types/patient').PatientMedication>(`/patients/${patientId}/medications`, {
        method: 'POST',
        body: JSON.stringify(payload),
      });
    },
  };

  public pharmacy = {
    getBranding: async (): Promise<import('../types/patient').PharmacyBranding> => {
      return this.request<import('../types/patient').PharmacyBranding>('/pharmacy/branding');
    },

    getProfile: async (): Promise<import('../types/patient').PharmacyProfile> => {
      return this.request<import('../types/patient').PharmacyProfile>('/pharmacy/profile');
    },
    updateProfile: async (payload: Partial<import('../types/patient').PharmacyProfile>): Promise<import('../types/patient').PharmacyProfile> => {
      return this.request<import('../types/patient').PharmacyProfile>('/pharmacy/profile', {
        method: 'PUT',
        body: JSON.stringify(payload),
      });
    },
  };

  public platform = {
    listPharmacies: async (): Promise<import('../types/platform').PlatformPharmacy[]> => {
      return this.request<import('../types/platform').PlatformPharmacy[]>('/platform/pharmacies');
    },
    registerPharmacy: async (
      payload: import('../types/platform').PharmacyRegistrationPayload
    ): Promise<import('../types/platform').PharmacyRegistrationResult> => {
      return this.request<import('../types/platform').PharmacyRegistrationResult>('/platform/pharmacies', {
        method: 'POST',
        body: JSON.stringify(payload),
      });
    },
    setPharmacyActive: async (
      pharmacyId: string,
      isActive: boolean
    ): Promise<import('../types/platform').PlatformPharmacy> => {
      return this.request<import('../types/platform').PlatformPharmacy>(
        `/platform/pharmacies/${encodeURIComponent(pharmacyId)}`,
        { method: 'PATCH', body: JSON.stringify({ is_active: isActive }) }
      );
    },
    resetChiefPassword: async (
      pharmacyId: string,
      userId: string
    ): Promise<import('../types/platform').ChiefPasswordResetResult> => {
      return this.request<import('../types/platform').ChiefPasswordResetResult>(
        `/platform/pharmacies/${encodeURIComponent(pharmacyId)}/reset-chief-password`,
        { method: 'POST', body: JSON.stringify({ user_id: userId }) }
      );
    },
    usage: async (month: string): Promise<import('../types/platform').PlatformUsageReport> => {
      return this.request<import('../types/platform').PlatformUsageReport>(
        `/platform/usage?month=${encodeURIComponent(month)}`
      );
    },
    auditLog: async (limit = 100): Promise<import('../types/platform').PlatformAuditEntry[]> => {
      return this.request<import('../types/platform').PlatformAuditEntry[]>(`/platform/audit-log?limit=${limit}`);
    },
  };

  public staff = {
    list: async (): Promise<import('../types/staff').StaffMember[]> => {
      return this.request<import('../types/staff').StaffMember[]>('/staff');
    },
    create: async (
      payload: import('../types/staff').StaffCreatePayload
    ): Promise<import('../types/staff').StaffMember> => {
      return this.request<import('../types/staff').StaffMember>('/staff', {
        method: 'POST',
        body: JSON.stringify(payload),
      });
    },
    update: async (
      userId: string,
      payload: import('../types/staff').StaffUpdatePayload
    ): Promise<import('../types/staff').StaffMember> => {
      return this.request<import('../types/staff').StaffMember>(`/staff/${userId}`, {
        method: 'PATCH',
        body: JSON.stringify(payload),
      });
    },
    resetPassword: async (
      userId: string,
      temporaryPassword: string
    ): Promise<import('../types/staff').StaffMember> => {
      return this.request<import('../types/staff').StaffMember>(`/staff/${userId}/reset-password`, {
        method: 'POST',
        body: JSON.stringify({ temporary_password: temporaryPassword }),
      });
    },
  };

  public inventoryV2 = {
    listMedicines: async (search?: string, lowStockOnly?: boolean): Promise<import('../types/inventory_v2').InventoryMedicine[]> => {
      const params = new URLSearchParams();
      if (search) params.append('search', search);
      if (lowStockOnly) params.append('low_stock_only', 'true');
      const q = params.toString() ? `?${params.toString()}` : '';
      return this.request<import('../types/inventory_v2').InventoryMedicine[]>(`/inventory-v2/medicines${q}`);
    },

    getMedicine: async (id: string): Promise<import('../types/inventory_v2').InventoryMedicine & { batches: import('../types/inventory_v2').InventoryBatch[] }> => {
      return this.request<import('../types/inventory_v2').InventoryMedicine & { batches: import('../types/inventory_v2').InventoryBatch[] }>(`/inventory-v2/medicines/${id}`);
    },

    listBatches: async (medicineId?: string, statusFilter?: string): Promise<import('../types/inventory_v2').InventoryBatch[]> => {
      const params = new URLSearchParams();
      if (medicineId) params.append('medicine_id', medicineId);
      if (statusFilter) params.append('status_filter', statusFilter);
      const q = params.toString() ? `?${params.toString()}` : '';
      return this.request<import('../types/inventory_v2').InventoryBatch[]>(`/inventory-v2/batches${q}`);
    },

    receiveStock: async (payload: {
      medicine_id: string;
      supplier_id?: string | null;
      batch_number: string;
      expiry_date: string;
      quantity_received: number;
      unit_cost_cents?: number;
      unit_selling_price_cents?: number;
      storage_location?: string;
      notes?: string | null;
    }): Promise<{ batch: import('../types/inventory_v2').InventoryBatch; movement_id: string; reconciled_total_stock: number }> => {
      return this.request('/inventory-v2/receipts', {
        method: 'POST',
        body: JSON.stringify(payload),
      });
    },

    adjustStock: async (payload: {
      batch_id: string;
      adjustment_type: 'PHYSICAL_COUNT_ADJUSTMENT' | 'DAMAGED_EXPIRED' | 'CUSTOMER_RETURN' | 'SUPPLIER_RETURN';
      quantity_delta: number;
      reason: string;
    }): Promise<{ batch_id: string; movement_id: string; quantity_delta: number; quantity_after: number }> => {
      return this.request('/inventory-v2/adjustments', {
        method: 'POST',
        body: JSON.stringify(payload),
      });
    },

    listMovements: async (batchId?: string, limit: number = 50): Promise<import('../types/inventory_v2').InventoryMovement[]> => {
      const q = batchId ? `?batch_id=${encodeURIComponent(batchId)}&limit=${limit}` : `?limit=${limit}`;
      return this.request<import('../types/inventory_v2').InventoryMovement[]>(`/inventory-v2/movements${q}`);
    },

    getAlerts: async (): Promise<import('../types/inventory_v2').InventoryAlertsSummary> => {
      return this.request<import('../types/inventory_v2').InventoryAlertsSummary>('/inventory-v2/alerts');
    },

    listSuppliers: async (): Promise<import('../types/inventory_v2').InventorySupplier[]> => {
      return this.request<import('../types/inventory_v2').InventorySupplier[]>('/inventory-v2/suppliers');
    },
  };

  public dispensing = {
    getFefoAllocation: async (medicineName: string, quantity: number): Promise<import('../types/inventory_v2').FEFOAllocationResponse> => {
      return this.request<import('../types/inventory_v2').FEFOAllocationResponse>(
        `/dispensing/fefo-allocation?medicine_name=${encodeURIComponent(medicineName)}&quantity=${quantity}`
      );
    },

    createFromConsultation: async (consultationId: string): Promise<import('../types/inventory_v2').DispensingTransaction> => {
      return this.request<import('../types/inventory_v2').DispensingTransaction>(
        `/dispensing/create-from-consultation/${consultationId}`,
        { method: 'POST' }
      );
    },

    createFromScan: async (scanId: string): Promise<import('../types/inventory_v2').DispensingTransaction> => {
      return this.request<import('../types/inventory_v2').DispensingTransaction>(
        `/dispensing/create-from-scan/${scanId}`,
        { method: 'POST' }
      );
    },

    complete: async (
      transactionId: string,
      payload: import('../types/inventory_v2').DispensingCompletionPayload
    ): Promise<import('../types/inventory_v2').DispensingTransaction> => {
      return this.request<import('../types/inventory_v2').DispensingTransaction>(
        `/dispensing/${transactionId}/complete`,
        {
          method: 'POST',
          body: JSON.stringify(payload),
        }
      );
    },

    recordReturn: async (
      transactionId: string,
      payload: { idempotency_key: string; reason: string; items: { dispensing_item_id: string; quantity_returned: number }[] }
    ): Promise<{
      id: string;
      transaction_id: string;
      reason: string;
      policy_at_return: 'QUARANTINE' | 'RESTOCK_IF_UNEXPIRED';
      is_reversal: boolean;
      items: { dispensing_item_id: string; quantity_returned: number; disposition: 'QUARANTINED' | 'RESTOCKED' }[];
      created_at: string;
    }> => {
      return this.request(`/dispensing/${transactionId}/returns`, {
        method: 'POST',
        body: JSON.stringify(payload),
      });
    },

    reverse: async (transactionId: string, reason: string, idempotencyKey: string): Promise<unknown> => {
      return this.request(
        `/dispensing/${transactionId}/reverse?reason=${encodeURIComponent(reason)}&idempotency_key=${encodeURIComponent(idempotencyKey)}`,
        {
        method: 'POST',
        }
      );
    },

    cancel: async (transactionId: string, reason?: string): Promise<import('../types/inventory_v2').DispensingTransaction> => {
      const q = reason ? `?reason=${encodeURIComponent(reason)}` : '';
      return this.request<import('../types/inventory_v2').DispensingTransaction>(
        `/dispensing/${transactionId}/cancel${q}`,
        { method: 'POST' }
      );
    },

    get: async (transactionId: string): Promise<import('../types/inventory_v2').DispensingTransaction> => {
      return this.request<import('../types/inventory_v2').DispensingTransaction>(`/dispensing/${transactionId}`);
    },

    list: async (limit: number = 50): Promise<import('../types/inventory_v2').DispensingTransaction[]> => {
      return this.request<import('../types/inventory_v2').DispensingTransaction[]>(`/dispensing?limit=${limit}`);
    },
  };
}

export const api = new ApiClient();
