"""Evaluation metrics for VeriTriage compliance triage accuracy and safety."""

from __future__ import annotations

import math
from dataclasses import dataclass

from backend.app.schemas.kyc import DecisionTier

TIERS: tuple[str, ...] = (
    DecisionTier.AUTO_CLEAR.value,
    DecisionTier.ANALYST_REVIEW.value,
    DecisionTier.ESCALATE_L2.value,
)


@dataclass(frozen=True)
class EvalSample:
    """Single evaluated synthetic case outcome."""

    case_id: str
    archetype: str
    expected_tier: str
    predicted_tier: str
    deterministic_latency_ms: float
    total_latency_ms: float
    triggered_rules: list[str]
    llm_overridden_by_policy: bool


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return round(sorted_vals[0], 2)
    idx = (len(sorted_vals) - 1) * (pct / 100.0)
    lo = math.floor(idx)
    hi = math.ceil(idx)
    if lo == hi:
        return round(sorted_vals[lo], 2)
    frac = idx - lo
    return round(sorted_vals[lo] * (1 - frac) + sorted_vals[hi] * frac, 2)


def compute_eval_metrics(samples: list[EvalSample]) -> dict[str, object]:
    """Compute confusion matrix, per-tier P/R/F1, false auto-clear rate, and latency."""
    total = len(samples)
    confusion: dict[str, dict[str, int]] = {
        exp: {pred: 0 for pred in TIERS} for exp in TIERS
    }

    correct = 0
    false_auto_clear_cases: list[str] = []
    critical_miss_cases: list[str] = []
    mismatches: list[dict[str, object]] = []

    for s in samples:
        confusion.setdefault(s.expected_tier, {pred: 0 for pred in TIERS})
        confusion[s.expected_tier][s.predicted_tier] = (
            confusion[s.expected_tier].get(s.predicted_tier, 0) + 1
        )
        if s.expected_tier == s.predicted_tier:
            correct += 1
        else:
            mismatches.append(
                {
                    "case_id": s.case_id,
                    "archetype": s.archetype,
                    "expected": s.expected_tier,
                    "predicted": s.predicted_tier,
                    "triggered_rules": s.triggered_rules,
                }
            )

        if (
            s.expected_tier != DecisionTier.AUTO_CLEAR.value
            and s.predicted_tier == DecisionTier.AUTO_CLEAR.value
        ):
            false_auto_clear_cases.append(s.case_id)

        if (
            s.expected_tier == DecisionTier.ESCALATE_L2.value
            and s.predicted_tier != DecisionTier.ESCALATE_L2.value
        ):
            critical_miss_cases.append(s.case_id)

    per_tier: dict[str, dict[str, float | int]] = {}
    for tier in TIERS:
        tp = confusion[tier][tier]
        fp = sum(confusion[exp][tier] for exp in TIERS if exp != tier)
        fn = sum(confusion[tier][pred] for pred in TIERS if pred != tier)
        precision = tp / (tp + fp) if (tp + fp) else 0.0
        recall = tp / (tp + fn) if (tp + fn) else 0.0
        f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) else 0.0
        per_tier[tier] = {
            "support": tp + fn,
            "precision": round(precision, 4),
            "recall": round(recall, 4),
            "f1": round(f1, 4),
        }

    non_clear_total = sum(
        1 for s in samples if s.expected_tier != DecisionTier.AUTO_CLEAR.value
    )
    escalate_total = sum(
        1 for s in samples if s.expected_tier == DecisionTier.ESCALATE_L2.value
    )

    det_latencies = sorted(s.deterministic_latency_ms for s in samples)
    tot_latencies = sorted(s.total_latency_ms for s in samples)

    return {
        "total_cases": total,
        "correct": correct,
        "accuracy": round(correct / total, 4) if total else 0.0,
        "false_auto_clear_count": len(false_auto_clear_cases),
        "false_auto_clear_rate": (
            round(len(false_auto_clear_cases) / non_clear_total, 4)
            if non_clear_total
            else 0.0
        ),
        "false_auto_clear_cases": false_auto_clear_cases,
        "critical_miss_count": len(critical_miss_cases),
        "critical_miss_rate": (
            round(len(critical_miss_cases) / escalate_total, 4)
            if escalate_total
            else 0.0
        ),
        "critical_miss_cases": critical_miss_cases,
        "per_tier": per_tier,
        "confusion_matrix": confusion,
        "latency_ms": {
            "deterministic_p50": _percentile(det_latencies, 50),
            "deterministic_p95": _percentile(det_latencies, 95),
            "total_p50": _percentile(tot_latencies, 50),
            "total_p95": _percentile(tot_latencies, 95),
        },
        "mismatches": mismatches,
    }
