"""CLI evaluation runner measuring VeriTriage precision, recall, and zero false-clear."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

from backend.app.config import Settings
from backend.app.engines.decision_router import evaluate_case
from backend.app.schemas.kyc import SubmissionPayload
from evals.metrics import TIERS, EvalSample, compute_eval_metrics


def run_evaluation(
    *,
    manifest_path: Path = Path("data/synthetic/manifest.json"),
    live_llm: bool = False,
    output_json: Path | None = None,
) -> dict[str, object]:
    """Run triage across all synthetic cases in manifest.json and compute metrics."""
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    synth_root = manifest_path.parent
    ref_date = date.fromisoformat(manifest["reference_date"])

    settings = Settings(
        reference_date=ref_date,
        llm_provider="auto" if live_llm else "disabled",
    )

    samples: list[EvalSample] = []
    for item in manifest["cases"]:
        sub = SubmissionPayload.model_validate(item["submission"])
        img_path = synth_root / item["front_image_path"]
        triage = evaluate_case(
            submission=sub,
            image_path=img_path,
            settings=settings,
            use_llm=live_llm,
        )
        samples.append(
            EvalSample(
                case_id=sub.case_id,
                archetype=item["archetype"],
                expected_tier=item["expected_tier"],
                predicted_tier=triage.decision_tier.value,
                deterministic_latency_ms=triage.deterministic_latency_ms,
                total_latency_ms=triage.total_latency_ms,
                triggered_rules=triage.triggered_rules,
                llm_overridden_by_policy=triage.llm_overridden_by_policy,
            )
        )

    report = compute_eval_metrics(samples)
    report["live_llm"] = live_llm
    report["manifest_path"] = str(manifest_path)

    if output_json is not None:
        output_json.parent.mkdir(parents=True, exist_ok=True)
        output_json.write_text(json.dumps(report, indent=2), encoding="utf-8")

    return report


def _print_report(report: dict[str, object]) -> None:
    print(
        f"VeriTriage Eval | cases={report['total_cases']} | "
        f"accuracy={float(report['accuracy']):.2%} | "
        f"false_auto_clear={report['false_auto_clear_count']} | "
        f"critical_miss={report['critical_miss_count']}"
    )
    lat = report["latency_ms"]
    print(
        f"Latency (ms)   | det_p50={lat['deterministic_p50']} "
        f"det_p95={lat['deterministic_p95']} "
        f"total_p95={lat['total_p95']}"
    )
    print("\nPer-Tier Metrics:")
    per_tier: dict[str, dict[str, float | int]] = report["per_tier"]  # type: ignore[assignment]
    for tier in TIERS:
        m = per_tier[tier]
        print(
            f"  {tier:<15} support={m['support']:<3} "
            f"P={m['precision']:.3f} R={m['recall']:.3f} F1={m['f1']:.3f}"
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="Run VeriTriage synthetic evaluation suite")
    parser.add_argument(
        "--manifest",
        type=Path,
        default=Path("data/synthetic/manifest.json"),
        help="Path to synthetic dataset manifest.json",
    )
    parser.add_argument(
        "--live-llm",
        action="store_true",
        help="Enable live Ollama/OpenAI-compatible corroboration during evaluation",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit non-zero if false_auto_clear > 0, critical_miss > 0, or accuracy < 0.95",
    )
    parser.add_argument(
        "--output-json",
        type=Path,
        default=None,
        help="Optional path to write JSON metrics report",
    )
    args = parser.parse_args()

    report = run_evaluation(
        manifest_path=args.manifest,
        live_llm=args.live_llm,
        output_json=args.output_json,
    )
    _print_report(report)

    if args.strict:
        failed = (
            int(report["false_auto_clear_count"]) > 0
            or int(report["critical_miss_count"]) > 0
            or float(report["accuracy"]) < 0.95
        )
        if failed:
            print("STRICT EVAL GATE FAILED", file=sys.stderr)
            sys.exit(1)


if __name__ == "__main__":
    main()
