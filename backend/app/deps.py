"""FastAPI dependency helpers and startup seeding."""

from __future__ import annotations

import json
import logging
from datetime import date

from fastapi import Request

from backend.app.config import Settings
from backend.app.db.repository import CaseRepository
from backend.app.engines.decision_router import evaluate_case
from backend.app.schemas.kyc import SubmissionPayload

logger = logging.getLogger(__name__)


def get_app_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_repo(request: Request) -> CaseRepository:
    return request.app.state.repo


def seed_synthetic_dataset(
    repo: CaseRepository,
    settings: Settings,
    *,
    force: bool = False,
) -> int:
    """Ensure synthetic dataset exists on disk and seed empty repository."""
    if repo.count_cases() > 0 and not force:
        return 0

    synth_dir = settings.synthetic_data_dir
    manifest_path = synth_dir / "manifest.json"
    if not manifest_path.exists():
        from synthetic_gen.generate_dataset import generate_dataset

        logger.info("Generating synthetic dataset in %s", synth_dir)
        generate_dataset(
            count=36,
            seed=42,
            output_dir=synth_dir,
            sanctions_csv=settings.sanctions_csv_path,
            reference_date=settings.effective_reference_date(),
        )

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    eval_settings = settings
    if settings.reference_date is None and manifest.get("reference_date"):
        eval_settings = settings.model_copy(
            update={"reference_date": date.fromisoformat(manifest["reference_date"])}
        )

    seeded = 0
    for item in manifest.get("cases", []):
        submission = SubmissionPayload.model_validate(item["submission"])
        front_rel = str(item["front_image_path"])
        poa_rel = item.get("poa_pdf_path")
        image_path = synth_dir / front_rel
        triage = evaluate_case(
            submission=submission,
            image_path=image_path,
            settings=eval_settings,
            use_llm=False,
        )
        repo.upsert_case(
            submission=submission,
            triage=triage,
            front_image_path=front_rel,
            poa_pdf_path=str(poa_rel) if poa_rel else None,
            archetype=item.get("archetype"),
            actor="STARTUP_SEEDER",
        )
        seeded += 1

    logger.info("Seeded %d synthetic cases into %s", seeded, repo.backend_name)
    return seeded
