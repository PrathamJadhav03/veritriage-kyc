"""Strict Pydantic v2 domain and API contracts for VeriTriage."""

from __future__ import annotations

from datetime import date, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field, field_validator


class DecisionTier(StrEnum):
    """Automated compliance routing decision."""

    AUTO_CLEAR = "AUTO_CLEAR"
    ANALYST_REVIEW = "ANALYST_REVIEW"
    ESCALATE_L2 = "ESCALATE_L2"


class CaseStatus(StrEnum):
    """Operational case resolution state."""

    OPEN = "OPEN"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    ESCALATED_L2 = "ESCALATED_L2"


class OverrideAction(StrEnum):
    """Human-in-the-loop analyst action."""

    APPROVE = "APPROVE"
    REJECT = "REJECT"
    ESCALATE = "ESCALATE"


class ReviewerRole(StrEnum):
    """Analyst authorization role."""

    L1_ANALYST = "L1_ANALYST"
    L2_SUPERVISOR = "L2_SUPERVISOR"


class SignalSeverity(StrEnum):
    """Severity level of an individual verification check."""

    PASS = "PASS"
    WARN = "WARN"
    CRITICAL = "CRITICAL"


class DeterministicSignal(BaseModel):
    """Single explainable audit signal emitted by an engine."""

    rule_id: str
    category: str
    severity: SignalSeverity
    code: str
    title: str
    detail: str
    evidence: dict[str, Any] = Field(default_factory=dict)


class MRZCheckDigits(BaseModel):
    """Individual ICAO 9303 check-digit outcomes."""

    document_number_valid: bool
    birth_date_valid: bool
    expiry_date_valid: bool
    personal_number_valid: bool | None = None
    composite_valid: bool


class MRZFieldComparison(BaseModel):
    """Field-by-field comparison between applicant submission and parsed MRZ."""

    field_name: str
    submitted_value: str | None = None
    mrz_value: str | None = None
    matches: bool


class MRZResult(BaseModel):
    """Complete deterministic MRZ validation and expiry analysis."""

    present: bool
    format: str = "UNKNOWN"
    raw_lines: list[str] = Field(default_factory=list)
    checksums_valid: bool = False
    check_digits: MRZCheckDigits | None = None
    parsed_fields: dict[str, str] = Field(default_factory=dict)
    field_comparisons: list[MRZFieldComparison] = Field(default_factory=list)
    mismatches: list[str] = Field(default_factory=list)
    is_expired: bool = False
    days_until_expiry: int | None = None
    parse_error: str | None = None


class ExifForensicsResult(BaseModel):
    """Deterministic image metadata and quality forensic result."""

    exif_present: bool = False
    camera_make: str | None = None
    camera_model: str | None = None
    software_tag: str | None = None
    datetime_original: str | None = None
    datetime_modified: str | None = None
    tamper_software_detected: bool = False
    matched_tamper_signatures: list[str] = Field(default_factory=list)
    timestamp_anomaly: bool = False
    missing_camera_metadata: bool = False
    image_width: int | None = None
    image_height: int | None = None
    sharpness_score: float | None = None
    low_sharpness_detected: bool = False
    raw_tags: dict[str, str] = Field(default_factory=dict)


class SanctionsMatch(BaseModel):
    """Individual fuzzy match against mock OpenSanctions watchlist."""

    entity_id: str
    matched_name: str
    matched_alias: str | None = None
    score: float
    entity_birth_date: str | None = None
    dob_match: bool | None = None
    dob_conflict: bool = False
    entity_countries: list[str] = Field(default_factory=list)
    country_match: bool = False
    datasets: list[str] = Field(default_factory=list)
    risk_level: str
    sanction_reason: str
    classification: str


class SanctionsResult(BaseModel):
    """Aggregated sanctions/PEP screening outcome."""

    screened_name: str
    highest_score: float = 0.0
    confirmed_hit: bool = False
    review_required: bool = False
    matches: list[SanctionsMatch] = Field(default_factory=list)


class OCRExtractionResult(BaseModel):
    """Structured advisory extraction from local Ollama or OpenAI-compatible fallback."""

    provider: str = "unavailable"
    model: str | None = None
    status: str = "unavailable"
    latency_ms: float = 0.0
    extracted_surname: str | None = None
    extracted_given_names: str | None = None
    extracted_document_number: str | None = None
    extracted_birth_date: str | None = None
    extracted_expiry_date: str | None = None
    visual_legibility: str = "unknown"
    llm_recommended_tier: DecisionTier | None = None
    visual_anomalies: list[str] = Field(default_factory=list)
    ocr_mismatches: list[str] = Field(default_factory=list)
    narrative_summary: str = ""
    raw_error: str | None = None


class TriageResult(BaseModel):
    """Full end-to-end triage payload for a KYC case."""

    case_id: str
    decision_tier: DecisionTier
    risk_score: int = Field(ge=0, le=100)
    llm_overridden_by_policy: bool = False
    triggered_rules: list[str] = Field(default_factory=list)
    signals: list[DeterministicSignal] = Field(default_factory=list)
    mrz: MRZResult
    exif: ExifForensicsResult
    sanctions: SanctionsResult
    ocr_llm: OCRExtractionResult
    deterministic_latency_ms: float = 0.0
    total_latency_ms: float = 0.0
    policy_version: str = "kyc_policy_v1"
    evaluated_at: datetime


class SubmissionPayload(BaseModel):
    """Applicant-facing KYC submission input."""

    case_id: str = Field(min_length=2, max_length=64)
    document_type: str = "PASSPORT"
    issuing_country: str = Field(min_length=2, max_length=3)
    surname: str = Field(min_length=1)
    given_names: str = Field(min_length=1)
    full_name: str = Field(min_length=1)
    birth_date: date
    sex: str = "M"
    nationality: str = Field(min_length=2, max_length=3)
    document_number: str = Field(min_length=3, max_length=32)
    issue_date: date
    expiry_date: date
    email: str
    phone: str = ""
    address: str = ""
    mrz_lines: list[str] = Field(default_factory=list)
    artifacts: dict[str, str] = Field(default_factory=dict)


class OverrideRequest(BaseModel):
    """Analyst HITL override submission."""

    action: OverrideAction
    analyst_id: str = Field(min_length=2, max_length=64)
    reviewer_role: ReviewerRole = ReviewerRole.L1_ANALYST
    reason_code: str = Field(min_length=2, max_length=64)
    notes: str = Field(default="", max_length=2000)

    @field_validator("analyst_id", "reason_code")
    @classmethod
    def _strip_non_empty(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Field cannot be blank")
        return stripped


class OverrideRecord(BaseModel):
    """Persisted analyst override record."""

    override_id: str
    case_id: str
    action: OverrideAction
    previous_status: CaseStatus
    new_status: CaseStatus
    previous_tier: DecisionTier
    analyst_id: str
    reviewer_role: ReviewerRole
    reason_code: str
    notes: str
    created_at: datetime


class AuditEvent(BaseModel):
    """Immutable audit log entry."""

    event_id: str
    case_id: str
    event_type: str
    actor: str
    actor_role: str
    summary: str
    payload: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class CaseSummary(BaseModel):
    """Compact case row for workbench queue table."""

    case_id: str
    full_name: str
    document_type: str
    issuing_country: str
    archetype: str | None = None
    decision_tier: DecisionTier
    status: CaseStatus
    risk_score: int = Field(ge=0, le=100)
    triggered_rules: list[str] = Field(default_factory=list)
    llm_overridden_by_policy: bool = False
    created_at: datetime
    updated_at: datetime


class CaseDetail(BaseModel):
    """Complete investigation workbench detail for one case."""

    summary: CaseSummary
    submission: SubmissionPayload
    latest_triage: TriageResult
    overrides: list[OverrideRecord] = Field(default_factory=list)
    audit_events: list[AuditEvent] = Field(default_factory=list)
    artifact_urls: dict[str, str] = Field(default_factory=dict)


class QueueMetrics(BaseModel):
    """Operational SLA and queue metrics."""

    total_cases: int
    by_tier: dict[str, int]
    by_status: dict[str, int]
    override_count: int
    llm_override_by_policy_count: int
    avg_risk_score: float


class TriageRunRequest(BaseModel):
    """Optional parameters for re-running triage on an existing case."""

    use_llm: bool = True
    actor: str = "SYSTEM_TRIAGE"
