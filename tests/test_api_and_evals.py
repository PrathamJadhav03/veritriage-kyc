"""Phase 4 integration tests for FastAPI endpoints and evaluation harness."""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image

from backend.app.config import Settings
from backend.app.db.repository import InMemoryCaseRepository
from backend.app.main import create_app
from evals.run_eval import run_evaluation
from synthetic_gen.generate_dataset import generate_dataset
from synthetic_gen.mrz_builder import build_td3_mrz


def _build_test_client(tmp_path: Path) -> TestClient:
    synth_dir = tmp_path / "synthetic"
    generate_dataset(
        count=18,
        seed=42,
        output_dir=synth_dir,
        sanctions_csv=Path("data/sanctions/mock_opensanctions.csv"),
        reference_date=date(2026, 12, 28),
    )
    settings = Settings(
        reference_date=date(2026, 12, 28),
        synthetic_data_dir=synth_dir,
        sanctions_csv_path=Path("data/sanctions/mock_opensanctions.csv"),
        kyc_policy_path=Path("data/policies/kyc_policy_v1.md"),
        llm_provider="disabled",
        auto_seed_on_startup=True,
    )
    repo = InMemoryCaseRepository(synthetic_root=synth_dir)
    app = create_app(settings=settings, repository=repo, auto_seed=True)
    return TestClient(app)


def test_api_health_cases_artifacts_and_policy(tmp_path: Path) -> None:
    with _build_test_client(tmp_path) as client:
        health = client.get("/health")
        assert health.status_code == 200
        assert health.json()["cases_loaded"] == 18

        cases_resp = client.get("/api/cases")
        assert cases_resp.status_code == 200
        cases = cases_resp.json()
        assert len(cases) == 18

        # Priority ordering: ESCALATE_L2 first
        assert cases[0]["decision_tier"] == "ESCALATE_L2"

        first_id = cases[0]["case_id"]
        detail_resp = client.get(f"/api/cases/{first_id}")
        assert detail_resp.status_code == 200
        detail = detail_resp.json()
        assert detail["summary"]["case_id"] == first_id

        img_resp = client.get(detail["artifact_urls"]["front_image"])
        assert img_resp.status_code == 200
        assert img_resp.headers["content-type"].startswith("image/jpeg")

        pdf_resp = client.get(detail["artifact_urls"]["poa_pdf"])
        assert pdf_resp.status_code == 200
        assert pdf_resp.headers["content-type"] == "application/pdf"

        bad_artifact = client.get(f"/api/artifacts/{first_id}/..%2F..%2Fpyproject.toml")
        assert bad_artifact.status_code == 404

        policy_resp = client.get("/api/policy")
        assert policy_resp.status_code == 200
        assert "DET-MRZ-01" in policy_resp.json()["content"]


def test_api_override_workflow_and_rbac(tmp_path: Path) -> None:
    with _build_test_client(tmp_path) as client:
        l2_cases = client.get("/api/cases", params={"decision_tier": "ESCALATE_L2"}).json()
        review_cases = client.get("/api/cases", params={"decision_tier": "ANALYST_REVIEW"}).json()
        assert l2_cases and review_cases

        l2_id = l2_cases[0]["case_id"]
        rev_id = review_cases[0]["case_id"]

        # L1 Analyst blocked from approving ESCALATE_L2
        forbidden = client.post(
            f"/api/cases/{l2_id}/override",
            json={
                "action": "APPROVE",
                "analyst_id": "analyst_1",
                "reviewer_role": "L1_ANALYST",
                "reason_code": "MANUAL_CLEAR",
                "notes": "Attempting L1 approve on L2",
            },
        )
        assert forbidden.status_code == 403

        # L1 Analyst can approve ANALYST_REVIEW
        ok_l1 = client.post(
            f"/api/cases/{rev_id}/override",
            json={
                "action": "APPROVE",
                "analyst_id": "analyst_1",
                "reviewer_role": "L1_ANALYST",
                "reason_code": "DOB_MISMATCH_CLEARED",
                "notes": "Confirmed applicant DOB differs by 20+ years from watchlist entity.",
            },
        )
        assert ok_l1.status_code == 200
        assert ok_l1.json()["case"]["summary"]["status"] == "APPROVED"

        # L2 Supervisor can approve ESCALATE_L2 with detailed justification
        ok_l2 = client.post(
            f"/api/cases/{l2_id}/override",
            json={
                "action": "APPROVE",
                "analyst_id": "sup_1",
                "reviewer_role": "L2_SUPERVISOR",
                "reason_code": "VERIFIED_CONSULAR_EXCEPTION",
                "notes": "Verified original passport physical inspection record with embassy.",
            },
        )
        assert ok_l2.status_code == 200
        assert ok_l2.json()["case"]["summary"]["status"] == "APPROVED"

        audit_resp = client.get("/api/audit", params={"case_id": l2_id})
        assert audit_resp.status_code == 200
        assert len(audit_resp.json()) >= 2

        metrics_resp = client.get("/api/metrics")
        assert metrics_resp.status_code == 200
        assert metrics_resp.json()["override_count"] == 2


def test_api_live_ingest_and_rerun_triage(tmp_path: Path) -> None:
    with _build_test_client(tmp_path) as client:
        ref = date(2026, 12, 28)
        dob = date(1989, 8, 20)
        expiry = ref + timedelta(days=2000)
        l1, l2 = build_td3_mrz(
            issuing_country="VER",
            surname="Sterling",
            given_names="Clara",
            document_number="VT771122",
            nationality="VER",
            birth_date=dob,
            sex="F",
            expiry_date=expiry,
        )
        sub_payload = {
            "case_id": "VT-LIVE-999",
            "document_type": "PASSPORT",
            "issuing_country": "VER",
            "surname": "Sterling",
            "given_names": "Clara",
            "full_name": "Clara Sterling",
            "birth_date": dob.isoformat(),
            "sex": "F",
            "nationality": "VER",
            "document_number": "VT771122",
            "issue_date": (ref - timedelta(days=400)).isoformat(),
            "expiry_date": expiry.isoformat(),
            "email": "clara.sterling@veritriage.invalid",
            "mrz_lines": [l1, l2],
        }

        img_file = tmp_path / "upload.jpg"
        exif = Image.Exif()
        exif[0x0131] = "Adobe Photoshop 25.4"
        Image.new("RGB", (600, 400), (235, 238, 242)).save(
            img_file, format="JPEG", exif=exif.tobytes()
        )

        with img_file.open("rb") as f:
            ingest_resp = client.post(
                "/api/cases/ingest",
                data={"submission_json": json.dumps(sub_payload), "use_llm": "false"},
                files={"front_image": ("front.jpg", f, "image/jpeg")},
            )
        assert ingest_resp.status_code == 201
        data = ingest_resp.json()
        assert data["summary"]["decision_tier"] == "ESCALATE_L2"
        assert "DET-EXIF-01" in data["latest_triage"]["triggered_rules"]

        rerun_resp = client.post(
            "/api/cases/VT-LIVE-999/triage",
            json={"use_llm": False, "actor": "ANALYST_RERUN"},
        )
        assert rerun_resp.status_code == 200
        assert rerun_resp.json()["summary"]["decision_tier"] == "ESCALATE_L2"


def test_eval_runner_zero_false_auto_clear(tmp_path: Path) -> None:
    manifest_path = Path("data/synthetic/manifest.json")
    if not manifest_path.exists():
        manifest_path = generate_dataset(
            count=36,
            seed=42,
            output_dir=tmp_path / "synth",
            sanctions_csv=Path("data/sanctions/mock_opensanctions.csv"),
        )
    out_json = tmp_path / "eval_report.json"
    report = run_evaluation(manifest_path=manifest_path, live_llm=False, output_json=out_json)
    assert out_json.exists()
    assert report["false_auto_clear_count"] == 0
    assert report["critical_miss_count"] == 0
    assert report["accuracy"] == 1.0
