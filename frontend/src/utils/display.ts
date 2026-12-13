const friendlyLabels: Record<string, string> = {
  APPROVED_FOR_DISPENSING: 'Ready to dispense',
  CLINICALLY_IRRELEVANT: 'Not relevant',
  COMPLETED_DISPENSED: 'Dispensed',
  CONFIRMED_OBJECTIVE: 'Confirmed',
  FINDINGS_REVIEWED: 'Findings reviewed',
  HUMAN_CONFIRMED: 'Confirmed by pharmacist',
  NOT_COLLECTED: 'Not provided',
  NOT_TESTED: 'Not tested',
  PARTIALLY_DISPENSED: 'Partially dispensed',
  PARTIALLY_RETURNED: 'Partially returned',
  PATIENT_UNKNOWN: 'Patient unsure',
  PENDING_REVIEW: 'Waiting for review',
  PRESCRIBER_CLARIFICATION_PENDING: 'Waiting for prescriber',
  REPORTED_UNKNOWN: 'Patient unsure',
  REFUTED_INACTIVE: 'No longer active',
  REPORTED_UNVERIFIED: 'Reported, not confirmed',
  VERIFICATION_COMPLETED: 'Review complete',
};

export const humanizeLabel = (value: string): string => {
  const normalized = value.trim().toUpperCase();
  if (friendlyLabels[normalized]) return friendlyLabels[normalized];

  return value
    .trim()
    .replace(/[_-]+/g, ' ')
    .replace(/\s+/g, ' ')
    .toLowerCase()
    .replace(/\b[a-z]/g, (letter) => letter.toUpperCase());
};
