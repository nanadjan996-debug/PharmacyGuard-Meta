export interface CountBreakdown {
  total: number;
  counts: Record<string, number>;
}

export interface OperationsReport {
  start_date: string;
  end_date: string;
  consultations: CountBreakdown;
  prescription_scans: CountBreakdown;
  legacy_prescriptions: CountBreakdown;
  referrals: number;
  dispensing: CountBreakdown;
  completed_dispensing_transactions: number;
  units_dispensed: number;
  customer_returns: CountBreakdown;
  returned_units: number;
  return_dispositions: Record<string, number>;
  inventory_movements: CountBreakdown;
  inventory_quantity_delta_by_type: Record<string, number>;
  pharmacist_reviews: CountBreakdown;
  audit_events: CountBreakdown;
}
