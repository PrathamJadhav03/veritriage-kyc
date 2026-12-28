"""Compliance decision router enforcing deterministic override authority over LLM."""

from __future__ import annotations

import time
from datetime import UTC, datetime
from pathlib import Path

from backend.app.config import Settings
from backend.app.engines.exif_forensics import analyze_image_exif
from backend.app.engines.mrz_validator import validate_mrz
from backend.app.engines.ocr_llm import OCRLLMClient
from backend.app.engines.sanctions import screen_sanctions
from backend.app.schemas.kyc import (
    DecisionTier,
    DeterministicSignal,
    SignalSeverity,
    SubmissionPayload,
    TriageResult,
)


def evaluate_case(
    *,
    submission: SubmissionPayload,
    image_path: Path,
    settings: Settings,
    use_llm: bool = True,
    llm_client: OCRLLMClient | None = None,
) -> TriageResult:
    """Execute deterministic forensic checks first, then advisory LLM, then policy router."""
    ref_date = settings.effective_reference_date()
    total_start = time.perf_counter()

    # 1. Deterministic Compliance & Forensic Pipeline (runs first & independently of LLM)
    det_start = time.perf_counter()
    mrz = validate_mrz(submission, reference_date=ref_date)
    exif = analyze_image_exif(
        image_path,
        blur_sharpness_threshold=settings.blur_sharpness_threshold,
    )
    sanctions = screen_sanctions(
        submission,
        sanctions_csv_path=settings.sanctions_csv_path,
        high_threshold=settings.sanctions_high_threshold,
        review_threshold=settings.sanctions_review_threshold,
    )
    det_latency_ms = round((time.perf_counter() - det_start) * 1000, 2)

    # 2. Advisory AI / Vision OCR Layer
    client = llm_client or OCRLLMClient(settings)
    ocr_llm = client.analyze(submission=submission, image_path=image_path, use_llm=use_llm)

    # 3. Policy Rule Evaluation (kyc_policy_v1)
    signals: list[DeterministicSignal] = []
    triggered_rules: list[str] = []
    risk_points = 4

    # --- MRZ Checks ---
    if not mrz.present or not mrz.checksums_valid:
        triggered_rules.append("DET-MRZ-01")
        risk_points += 55
        signals.append(
            DeterministicSignal(
                rule_id="DET-MRZ-01",
                category="MRZ",
                severity=SignalSeverity.CRITICAL,
                code="MRZ_CHECKSUM_INVALID",
                title="ICAO 9303 MRZ Checksum Failure",
                detail=mrz.parse_error or "One or more ICAO 9303 check digits failed validation.",
                evidence={
                    "format": mrz.format,
                    "check_digits": mrz.check_digits.model_dump() if mrz.check_digits else None,
                },
            )
        )
    else:
        signals.append(
            DeterministicSignal(
                rule_id="DET-MRZ-01",
                category="MRZ",
                severity=SignalSeverity.PASS,
                code="MRZ_CHECKSUM_VALID",
                title="ICAO 9303 MRZ Checksums Verified",
                detail=f"All {mrz.format} check digits verified cleanly.",
            )
        )

    if mrz.mismatches:
        triggered_rules.append("DET-MRZ-02")
        risk_points += 50
        signals.append(
            DeterministicSignal(
                rule_id="DET-MRZ-02",
                category="MRZ",
                severity=SignalSeverity.CRITICAL,
                code="MRZ_VISUAL_MISMATCH",
                title="MRZ vs Submission Identity Mismatch",
                detail="; ".join(mrz.mismatches),
                evidence={"mismatches": mrz.mismatches},
            )
        )
    elif mrz.present and mrz.checksums_valid:
        signals.append(
            DeterministicSignal(
                rule_id="DET-MRZ-02",
                category="MRZ",
                severity=SignalSeverity.PASS,
                code="MRZ_FIELDS_CONSISTENT",
                title="MRZ & Submission Fields Consistent",
                detail="All parsed MRZ fields match applicant submission.",
            )
        )

    # --- Expiry Checks ---
    days_left = mrz.days_until_expiry
    if days_left is None:
        days_left = (submission.expiry_date - ref_date).days
    if mrz.is_expired or days_left < 0:
        triggered_rules.append("DET-EXP-01")
        risk_points += 45
        signals.append(
            DeterministicSignal(
                rule_id="DET-EXP-01",
                category="EXPIRY",
                severity=SignalSeverity.CRITICAL,
                code="DOCUMENT_EXPIRED",
                title="Identity Document Expired",
                detail=f"Document expired {abs(days_left)} day(s) before {ref_date.isoformat()}.",
                evidence={"days_until_expiry": days_left},
            )
        )
    elif days_left <= settings.expiry_warning_days:
        triggered_rules.append("DET-EXP-02")
        risk_points += 24
        signals.append(
            DeterministicSignal(
                rule_id="DET-EXP-02",
                category="EXPIRY",
                severity=SignalSeverity.WARN,
                code="DOCUMENT_EXPIRING_SOON",
                title="Document Expiring Within 30 Days",
                detail=f"Document expires in {days_left} day(s).",
                evidence={"days_until_expiry": days_left},
            )
        )
    else:
        signals.append(
            DeterministicSignal(
                rule_id="DET-EXP-01",
                category="EXPIRY",
                severity=SignalSeverity.PASS,
                code="DOCUMENT_VALID_TERM",
                title="Document Validity Active",
                detail=f"Document valid for {days_left} more day(s).",
            )
        )

    # --- EXIF Forensics & Image Sharpness ---
    if exif.tamper_software_detected:
        triggered_rules.append("DET-EXIF-01")
        risk_points += 55
        signals.append(
            DeterministicSignal(
                rule_id="DET-EXIF-01",
                category="EXIF",
                severity=SignalSeverity.CRITICAL,
                code="EXIF_TAMPER_SOFTWARE_DETECTED",
                title="Image Editing Software Signature Detected",
                detail=(
                    f"Detected editing signature(s): {', '.join(exif.matched_tamper_signatures)} "
                    f"(Software tag: {exif.software_tag!r})."
                ),
                evidence={
                    "software_tag": exif.software_tag,
                    "signatures": exif.matched_tamper_signatures,
                },
            )
        )
    elif exif.missing_camera_metadata or exif.timestamp_anomaly:
        triggered_rules.append("DET-EXIF-02")
        risk_points += 28
        reasons: list[str] = []
        if exif.missing_camera_metadata:
            reasons.append("Camera Make/Model EXIF absent (possible screenshot/re-encode)")
        if exif.timestamp_anomaly:
            reasons.append("EXIF DateTimeOriginal vs DateTime anomaly")
        signals.append(
            DeterministicSignal(
                rule_id="DET-EXIF-02",
                category="EXIF",
                severity=SignalSeverity.WARN,
                code="EXIF_METADATA_INCOMPLETE",
                title="Missing Camera EXIF / Metadata Anomaly",
                detail="; ".join(reasons),
                evidence={
                    "exif_present": exif.exif_present,
                    "timestamp_anomaly": exif.timestamp_anomaly,
                },
            )
        )
    else:
        signals.append(
            DeterministicSignal(
                rule_id="DET-EXIF-01",
                category="EXIF",
                severity=SignalSeverity.PASS,
                code="EXIF_CAMERA_VERIFIED",
                title="Camera EXIF Metadata Authentic",
                detail=f"Captured by {exif.camera_make} {exif.camera_model} ({exif.software_tag}).",
            )
        )

    # --- Sanctions Screening ---
    if sanctions.confirmed_hit:
        triggered_rules.append("DET-SANC-01")
        risk_points += 60
        top = sanctions.matches[0]
        signals.append(
            DeterministicSignal(
                rule_id="DET-SANC-01",
                category="SANCTIONS",
                severity=SignalSeverity.CRITICAL,
                code="SANCTIONS_CONFIRMED_HIT",
                title="High-Confidence Sanctions / PEP Match",
                detail=(
                    f"Matched {top.entity_id} ({top.matched_name}) at {top.score:.1f}% "
                    f"[{top.risk_level}; DOB match={top.dob_match}; "
                    f"country match={top.country_match}]."
                ),
                evidence={"entity_id": top.entity_id, "score": top.score},
            )
        )
    elif sanctions.review_required:
        triggered_rules.append("DET-SANC-02")
        risk_points += 32
        top = sanctions.matches[0]
        signals.append(
            DeterministicSignal(
                rule_id="DET-SANC-02",
                category="SANCTIONS",
                severity=SignalSeverity.WARN,
                code="SANCTIONS_POSSIBLE_OR_COLLISION",
                title="Sanctions Name Match Requires Disambiguation",
                detail=(
                    f"Candidate {top.entity_id} ({top.matched_name}) scored {top.score:.1f}% "
                    f"({top.classification}; DOB conflict={top.dob_conflict})."
                ),
                evidence={"entity_id": top.entity_id, "score": top.score},
            )
        )
    else:
        signals.append(
            DeterministicSignal(
                rule_id="DET-SANC-01",
                category="SANCTIONS",
                severity=SignalSeverity.PASS,
                code="SANCTIONS_CLEAR",
                title="Sanctions & PEP Screening Clear",
                detail=(
                    f"Max watchlist similarity {sanctions.highest_score:.1f}% "
                    f"(< {settings.sanctions_review_threshold:.0f}%)."
                ),
            )
        )

    # --- Image Quality & Advisory LLM Signals ---
    if exif.low_sharpness_detected or ocr_llm.visual_legibility in {"degraded", "unreadable"}:
        triggered_rules.append("LLM-QUAL-01")
        risk_points += 26
        signals.append(
            DeterministicSignal(
                rule_id="LLM-QUAL-01",
                category="QUALITY",
                severity=SignalSeverity.WARN,
                code="LOW_IMAGE_QUALITY",
                title="Low Document Sharpness / Legibility",
                detail=(
                    f"Edge sharpness score {exif.sharpness_score} "
                    f"(threshold {settings.blur_sharpness_threshold}); "
                    f"LLM legibility={ocr_llm.visual_legibility}."
                ),
                evidence={"sharpness_score": exif.sharpness_score},
            )
        )

    if ocr_llm.ocr_mismatches:
        triggered_rules.append("LLM-OCR-01")
        risk_points += 30
        signals.append(
            DeterministicSignal(
                rule_id="LLM-OCR-01",
                category="LLM",
                severity=SignalSeverity.WARN,
                code="LLM_OCR_MISMATCH",
                title="LLM Visual OCR Discrepancy",
                detail="; ".join(ocr_llm.ocr_mismatches),
                evidence={"ocr_mismatches": ocr_llm.ocr_mismatches},
            )
        )

    if (
        use_llm
        and settings.llm_provider != "disabled"
        and ocr_llm.status in {"unavailable", "error"}
    ):
        triggered_rules.append("LLM-SYS-01")
        risk_points += 20
        signals.append(
            DeterministicSignal(
                rule_id="LLM-SYS-01",
                category="LLM",
                severity=SignalSeverity.WARN,
                code="LLM_CORROBORATION_UNAVAILABLE",
                title="AI Visual Corroboration Unavailable",
                detail=ocr_llm.raw_error or "LLM endpoint unreachable or unconfigured.",
            )
        )

    # 4. Deterministic Routing Gate (CRITICAL rules unconditionally force ESCALATE_L2)
    has_critical = any(s.severity == SignalSeverity.CRITICAL for s in signals)
    has_warn = any(s.severity == SignalSeverity.WARN for s in signals)

    if has_critical:
        decision_tier = DecisionTier.ESCALATE_L2
        risk_score = min(100, max(78, risk_points))
    elif has_warn:
        decision_tier = DecisionTier.ANALYST_REVIEW
        risk_score = min(74, max(32, risk_points))
    else:
        decision_tier = DecisionTier.AUTO_CLEAR
        triggered_rules.append("CLEAR-01")
        risk_score = min(20, risk_points)

    llm_overridden_by_policy = bool(
        has_critical
        and ocr_llm.llm_recommended_tier in {DecisionTier.AUTO_CLEAR, DecisionTier.ANALYST_REVIEW}
    )

    total_latency_ms = round((time.perf_counter() - total_start) * 1000, 2)
    return TriageResult(
        case_id=submission.case_id,
        decision_tier=decision_tier,
        risk_score=risk_score,
        llm_overridden_by_policy=llm_overridden_by_policy,
        triggered_rules=triggered_rules,
        signals=signals,
        mrz=mrz,
        exif=exif,
        sanctions=sanctions,
        ocr_llm=ocr_llm,
        deterministic_latency_ms=det_latency_ms,
        total_latency_ms=total_latency_ms,
        evaluated_at=datetime.now(UTC),
    )
