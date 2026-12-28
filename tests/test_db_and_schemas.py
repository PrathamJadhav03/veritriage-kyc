"""Phase 2 tests for configuration, Pydantic v2 schemas, SQL DDL, and repository layer."""

from __future__ import annotations

import os
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from backend.app.config import Settings
from backend.app.db.repository import (
    SCHEMA_SQL_PATH,
    CaseNotFoundError,
    InMemoryCaseRepository,
    OverridePermissionError,
    OverrideValidationError,
    PostgresCaseRepository,
)
from backend.app.schemas.kyc import (
    CaseStatus,
    DecisionTier,
    ExifForensicsResult,
    MRZResult,
    OCRExtractionResult,
    OverrideAction,
    OverrideRequest,
    ReviewerRole,
    SanctionsResult,
    SubmissionPayload,
    TriageResult,
)


def _sample_submission(case_id: str = "VT-TEST-01") -> SubmissionPayload:
    return SubmissionPayload(
        case_id=case_id,
        document_type="PASSPORT",
        issuing_country="VER",
        surname="Mercer",
        given_names="Claire",
        full_name="Claire Mercer",
        birth_date=date(1992, 4, 15),
        sex="F",
        nationality="VER",
        document_number="VT884422",
        issue_date=date(2024, 1, 10),
        expiry_date=date(2034, 1, 9),
        email="claire.mercer@veritriage.invalid",
        mrz_lines=[],
    )


def _sample_triage(case_id: str, tier: DecisionTier, risk: int) -> TriageResult:
    return TriageResult(
        case_id=case_id,
        decision_tier=tier,
        risk_score=risk,
        llm_overridden_by_policy=tier == DecisionTier.ESCALATE_L2,
        triggered_rules=["DET-MRZ-01"] if tier == DecisionTier.ESCALATE_L2 else [],
        signals=[],
        mrz=MRZResult(present=True, format="TD3", checksums_valid=tier != DecisionTier.ESCALATE_L2),
        exif=ExifForensicsResult(exif_present=True),
        sanctions=SanctionsResult(screened_name="Claire Mercer"),
        ocr_llm=OCRExtractionResult(provider="unavailable", status="skipped"),
        deterministic_latency_ms=1.2,
        total_latency_ms=1.5,
        evaluated_at=datetime.now(UTC),
    )


def test_settings_reference_date_env_and_empty_string(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VERITRIAGE_REFERENCE_DATE", "")
    settings_empty = Settings()
    assert settings_empty.reference_date is None
    assert isinstance(settings_empty.effective_reference_date(), date)

    monkeypatch.setenv("VERITRIAGE_REFERENCE_DATE", "2026-12-28")
    settings_set = Settings()
    assert settings_set.effective_reference_date() == date(2026, 12, 28)


def test_schema_sql_contains_expected_tables_and_constraints() -> None:
    sql = SCHEMA_SQL_PATH.read_text(encoding="utf-8")
    for table in ("cases", "triage_runs", "analyst_overrides", "audit_events"):
        assert f"CREATE TABLE IF NOT EXISTS {table}" in sql
    assert "AUTO_CLEAR" in sql
    assert "ESCALATE_L2" in sql
    assert "L2_SUPERVISOR" in sql


def test_repository_upsert_override_rbac_and_audit(tmp_path: Path) -> None:
    case_dir = tmp_path / "cases" / "VT-TEST-01"
    case_dir.mkdir(parents=True)
    front_file = case_dir / "front.jpg"
    front_file.write_bytes(b"fake-jpg")

    repo = InMemoryCaseRepository(synthetic_root=tmp_path)
    sub = _sample_submission("VT-TEST-01")
    triage_l2 = _sample_triage("VT-TEST-01", DecisionTier.ESCALATE_L2, 92)

    detail = repo.upsert_case(
        submission=sub,
        triage=triage_l2,
        front_image_path="cases/VT-TEST-01/front.jpg",
        poa_pdf_path=None,
        archetype="MRZ_CHECKSUM_TAMPER",
    )
    assert detail.summary.status == CaseStatus.ESCALATED_L2
    assert len(detail.audit_events) == 1

    # L1 Analyst cannot approve ESCALATE_L2
    with pytest.raises(OverridePermissionError):
        repo.apply_override(
            "VT-TEST-01",
            OverrideRequest(
                action=OverrideAction.APPROVE,
                analyst_id="analyst_jane",
                reviewer_role=ReviewerRole.L1_ANALYST,
                reason_code="FALSE_POSITIVE",
                notes="Looks fine to me",
            ),
        )

    # L2 Supervisor needs >= 10 char justification
    with pytest.raises(OverrideValidationError):
        repo.apply_override(
            "VT-TEST-01",
            OverrideRequest(
                action=OverrideAction.APPROVE,
                analyst_id="sup_alex",
                reviewer_role=ReviewerRole.L2_SUPERVISOR,
                reason_code="FALSE_POSITIVE",
                notes="short",
            ),
        )

    # Valid L2 supervisor override succeeds and records immutable audit trail
    ovr = repo.apply_override(
        "VT-TEST-01",
        OverrideRequest(
            action=OverrideAction.APPROVE,
            analyst_id="sup_alex",
            reviewer_role=ReviewerRole.L2_SUPERVISOR,
            reason_code="VERIFIED_SECONDARY_ID",
            notes="Verified secondary consular document and confirmed MRZ print artifact.",
        ),
    )
    assert ovr.new_status == CaseStatus.APPROVED
    updated = repo.get_case("VT-TEST-01")
    assert updated.summary.status == CaseStatus.APPROVED
    assert len(updated.overrides) == 1
    assert len(updated.audit_events) == 2

    # Artifact path traversal is blocked
    assert repo.get_case_artifact_path("VT-TEST-01", "front.jpg") == front_file.resolve()
    with pytest.raises(CaseNotFoundError):
        repo.get_case_artifact_path("VT-TEST-01", "../../etc/passwd")

    metrics = repo.get_metrics()
    assert metrics.total_cases == 1
    assert metrics.override_count == 1
    assert metrics.llm_override_by_policy_count == 1


def test_postgres_repository_instantiation() -> None:
    repo = PostgresCaseRepository(
        database_url="postgresql://veritriage:pw@localhost:5432/veritriage",
        synthetic_root=Path("data/synthetic"),
    )
    assert repo.backend_name == "postgresql"


def test_postgres_repository_live_roundtrip(tmp_path: Path) -> None:
    if os.getenv("VERITRIAGE_TEST_POSTGRES") != "1":
        pytest.skip("Set VERITRIAGE_TEST_POSTGRES=1 with a live PostgreSQL 16 instance")

    case_dir = tmp_path / "cases" / "VT-PG-01"
    case_dir.mkdir(parents=True)
    (case_dir / "front.jpg").write_bytes(b"fake-jpg")

    db_url = os.environ["DATABASE_URL"]
    repo = PostgresCaseRepository(database_url=db_url, synthetic_root=tmp_path)
    repo.ensure_schema()

    try:
        sub = _sample_submission("VT-PG-01")
        triage = _sample_triage("VT-PG-01", DecisionTier.ANALYST_REVIEW, 42)
        detail = repo.upsert_case(
            submission=sub,
            triage=triage,
            front_image_path="cases/VT-PG-01/front.jpg",
            poa_pdf_path=None,
            archetype="MISSING_EXIF_SCREENSHOT",
        )
        assert detail.summary.status == CaseStatus.OPEN

        ovr = repo.apply_override(
            "VT-PG-01",
            OverrideRequest(
                action=OverrideAction.APPROVE,
                analyst_id="ci_analyst",
                reviewer_role=ReviewerRole.L1_ANALYST,
                reason_code="VERIFIED_GENUINE",
                notes="Verified in live Postgres 16 CI integration test.",
            ),
        )
        assert ovr.new_status == CaseStatus.APPROVED
        assert repo.get_case("VT-PG-01").summary.status == CaseStatus.APPROVED
    finally:
        with repo._connect() as conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM cases WHERE case_id = %s", ("VT-PG-01",))
            conn.commit()
