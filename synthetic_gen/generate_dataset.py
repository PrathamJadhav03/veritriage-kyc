"""CLI generator producing deterministic synthetic KYC cases and manifest."""

from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path

from synthetic_gen.archetypes import SyntheticCaseSpec, build_synthetic_case_specs
from synthetic_gen.doc_renderer import render_identity_document, render_proof_of_address_pdf


def _submission_payload(spec: SyntheticCaseSpec) -> dict[str, object]:
    """Build applicant-facing submission JSON without ground-truth labels."""
    return {
        "case_id": spec.case_id,
        "document_type": spec.document_type,
        "issuing_country": spec.issuing_country_code,
        "surname": spec.surname,
        "given_names": spec.given_names,
        "full_name": spec.full_name,
        "birth_date": spec.birth_date.isoformat(),
        "sex": spec.sex,
        "nationality": spec.nationality,
        "document_number": spec.document_number,
        "issue_date": spec.issue_date.isoformat(),
        "expiry_date": spec.expiry_date.isoformat(),
        "email": spec.email,
        "phone": spec.phone,
        "address": spec.address,
        "mrz_lines": [spec.mrz_line1, spec.mrz_line2],
        "artifacts": {
            "front_image": "front.jpg",
            "proof_of_address_pdf": "poa.pdf",
        },
    }


def generate_dataset(
    *,
    count: int = 36,
    seed: int = 42,
    output_dir: Path = Path("data/synthetic"),
    sanctions_csv: Path = Path("data/sanctions/mock_opensanctions.csv"),
    reference_date: date | None = None,
) -> Path:
    """Generate synthetic dataset artifacts and manifest.json."""
    output_dir.mkdir(parents=True, exist_ok=True)
    specs = build_synthetic_case_specs(
        count=count,
        seed=seed,
        sanctions_csv=sanctions_csv,
        reference_date=reference_date,
    )

    manifest_cases: list[dict[str, object]] = []
    tier_counts: dict[str, int] = {}

    for spec in specs:
        case_dir = output_dir / "cases" / spec.case_id
        case_dir.mkdir(parents=True, exist_ok=True)

        front_path = render_identity_document(spec, case_dir / "front.jpg")
        poa_path = render_proof_of_address_pdf(spec, case_dir / "poa.pdf")

        submission = _submission_payload(spec)
        (case_dir / "submission.json").write_text(
            json.dumps(submission, indent=2), encoding="utf-8"
        )

        tier_counts[spec.expected_tier] = tier_counts.get(spec.expected_tier, 0) + 1
        manifest_cases.append(
            {
                "case_id": spec.case_id,
                "archetype": spec.archetype.value,
                "expected_tier": spec.expected_tier,
                "expected_rules": spec.expected_rules,
                "notes": spec.notes,
                "sanctions_target_id": spec.sanctions_target_id,
                "submission_path": f"cases/{spec.case_id}/submission.json",
                "front_image_path": f"cases/{spec.case_id}/{front_path.name}",
                "poa_pdf_path": f"cases/{spec.case_id}/{poa_path.name}",
                "submission": submission,
            }
        )

    manifest = {
        "schema_version": "1.0",
        "seed": seed,
        "reference_date": (reference_date or date(2026, 12, 28)).isoformat(),
        "total_cases": len(manifest_cases),
        "tier_distribution": tier_counts,
        "cases": manifest_cases,
    }
    manifest_path = output_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate VeriTriage synthetic KYC dataset")
    parser.add_argument("--count", type=int, default=36, help="Number of cases to generate")
    parser.add_argument("--seed", type=int, default=42, help="Deterministic RNG seed")
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("data/synthetic"),
        help="Output directory for generated dataset",
    )
    parser.add_argument(
        "--sanctions-csv",
        type=Path,
        default=Path("data/sanctions/mock_opensanctions.csv"),
        help="Path to mock_opensanctions.csv",
    )
    args = parser.parse_args()

    manifest_path = generate_dataset(
        count=args.count,
        seed=args.seed,
        output_dir=args.output_dir,
        sanctions_csv=args.sanctions_csv,
    )
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    print(
        f"Generated {manifest['total_cases']} synthetic cases at {manifest_path} "
        f"({manifest['tier_distribution']})"
    )


if __name__ == "__main__":
    main()
