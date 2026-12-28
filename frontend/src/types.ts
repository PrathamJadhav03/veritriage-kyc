export type DecisionTier = "AUTO_CLEAR" | "ANALYST_REVIEW" | "ESCALATE_L2";
export type CaseStatus = "OPEN" | "APPROVED" | "REJECTED" | "ESCALATED_L2";
export type OverrideAction = "APPROVE" | "REJECT" | "ESCALATE";
export type ReviewerRole = "L1_ANALYST" | "L2_SUPERVISOR";
export type SignalSeverity = "PASS" | "WARN" | "CRITICAL";

export interface DeterministicSignal {
  rule_id: string;
  category: string;
  severity: SignalSeverity;
  code: string;
  title: string;
  detail: string;
  evidence: Record<string, unknown>;
}

export interface MRZCheckDigits {
  document_number_valid: boolean;
  birth_date_valid: boolean;
  expiry_date_valid: boolean;
  personal_number_valid: boolean | null;
  composite_valid: boolean;
}

export interface MRZFieldComparison {
  field_name: string;
  submitted_value: string | null;
  mrz_value: string | null;
  matches: boolean;
}

export interface MRZResult {
  present: boolean;
  format: string;
  raw_lines: string[];
  checksums_valid: boolean;
  check_digits: MRZCheckDigits | null;
  parsed_fields: Record<string, string>;
  field_comparisons: MRZFieldComparison[];
  mismatches: string[];
  is_expired: boolean;
  days_until_expiry: number | null;
  parse_error: string | null;
}

export interface ExifForensicsResult {
  exif_present: boolean;
  camera_make: string | null;
  camera_model: string | null;
  software_tag: string | null;
  datetime_original: string | null;
  datetime_modified: string | null;
  tamper_software_detected: boolean;
  matched_tamper_signatures: string[];
  timestamp_anomaly: boolean;
  missing_camera_metadata: boolean;
  image_width: number | null;
  image_height: number | null;
  sharpness_score: number | null;
  low_sharpness_detected: boolean;
  raw_tags: Record<string, string>;
}

export interface SanctionsMatch {
  entity_id: string;
  matched_name: string;
  matched_alias: string | null;
  score: number;
  entity_birth_date: string | null;
  dob_match: boolean | null;
  dob_conflict: boolean;
  entity_countries: string[];
  country_match: boolean;
  datasets: string[];
  risk_level: string;
  sanction_reason: string;
  classification: string;
}

export interface SanctionsResult {
  screened_name: string;
  highest_score: number;
  confirmed_hit: boolean;
  review_required: boolean;
  matches: SanctionsMatch[];
}

export interface OCRExtractionResult {
  provider: string;
  model: string | null;
  status: string;
  latency_ms: number;
  extracted_surname: string | null;
  extracted_given_names: string | null;
  extracted_document_number: string | null;
  extracted_birth_date: string | null;
  extracted_expiry_date: string | null;
  visual_legibility: string;
  llm_recommended_tier: DecisionTier | null;
  visual_anomalies: string[];
  ocr_mismatches: string[];
  narrative_summary: string;
  raw_error: string | null;
}

export interface TriageResult {
  case_id: string;
  decision_tier: DecisionTier;
  risk_score: number;
  llm_overridden_by_policy: boolean;
  triggered_rules: string[];
  signals: DeterministicSignal[];
  mrz: MRZResult;
  exif: ExifForensicsResult;
  sanctions: SanctionsResult;
  ocr_llm: OCRExtractionResult;
  deterministic_latency_ms: number;
  total_latency_ms: number;
  policy_version: string;
  evaluated_at: string;
}

export interface SubmissionPayload {
  case_id: string;
  document_type: string;
  issuing_country: string;
  surname: string;
  given_names: string;
  full_name: string;
  birth_date: string;
  sex: string;
  nationality: string;
  document_number: string;
  issue_date: string;
  expiry_date: string;
  email: string;
  phone: string;
  address: string;
  mrz_lines: string[];
  artifacts: Record<string, string>;
}

export interface OverrideRequest {
  action: OverrideAction;
  analyst_id: string;
  reviewer_role: ReviewerRole;
  reason_code: string;
  notes: string;
}

export interface OverrideRecord {
  override_id: string;
  case_id: string;
  action: OverrideAction;
  previous_status: CaseStatus;
  new_status: CaseStatus;
  previous_tier: DecisionTier;
  analyst_id: string;
  reviewer_role: ReviewerRole;
  reason_code: string;
  notes: string;
  created_at: string;
}

export interface AuditEvent {
  event_id: string;
  case_id: string;
  event_type: string;
  actor: string;
  actor_role: string;
  summary: string;
  payload: Record<string, unknown>;
  created_at: string;
}

export interface CaseSummary {
  case_id: string;
  full_name: string;
  document_type: string;
  issuing_country: string;
  archetype: string | null;
  decision_tier: DecisionTier;
  status: CaseStatus;
  risk_score: number;
  triggered_rules: string[];
  llm_overridden_by_policy: boolean;
  created_at: string;
  updated_at: string;
}

export interface CaseDetail {
  summary: CaseSummary;
  submission: SubmissionPayload;
  latest_triage: TriageResult;
  overrides: OverrideRecord[];
  audit_events: AuditEvent[];
  artifact_urls: Record<string, string>;
}

export interface QueueMetrics {
  total_cases: number;
  by_tier: Record<string, number>;
  by_status: Record<string, number>;
  override_count: number;
  llm_override_by_policy_count: number;
  avg_risk_score: number;
}

export interface HealthStatus {
  status: string;
  environment: string;
  database: string;
  cases_loaded: number;
  llm_provider: string;
  ollama_online: boolean;
  ollama_models: string[];
  configured_ollama_model: string;
}
