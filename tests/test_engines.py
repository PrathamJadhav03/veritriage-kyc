"""Phase 3 tests for deterministic engines, LLM fallback client, and compliance router."""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

import httpx
import pytest

from backend.app.config import Settings
from backend.app.engines.decision_router import evaluate_case
from backend.app.engines.exif_forensics import analyze_image_exif
from backend.app.engines.mrz_validator import validate_mrz
from backend.app.engines.ocr_llm import OCRLLMClient
from backend.app.engines.sanctions import screen_sanctions
from backend.app.schemas.kyc import DecisionTier, SubmissionPayload
from synthetic_gen.mrz_builder import build_td1_mrz, build_td3_mrz, tamper_td3_check_digit


def _settings(tmp_path: Path | None = None, **overrides: object) -> Settings:
    kwargs: dict[str, object] = {
        "reference_date": date(2026, 12, 28),
        "sanctions_csv_path": Path("data/sanctions/mock_opensanctions.csv"),
        "kyc_policy_path": Path("data/policies/kyc_policy_v1.md"),
        "llm_provider": "disabled",
    }
    if tmp_path is not None:
        kwargs["synthetic_data_dir"] = tmp_path
    kwargs.update(overrides)
    return Settings(**kwargs)


def _clean_submission(ref_date: date = date(2026, 12, 28)) -> SubmissionPayload:
    dob = date(1991, 6, 14)
    issue = ref_date - timedelta(days=365)
    expiry = ref_date + timedelta(days=3000)
    l1, l2 = build_td3_mrz(
        issuing_country="VER",
        surname="Hawthorne",
        given_names="Evelyn",
        document_number="VT445566",
        nationality="VER",
        birth_date=dob,
        sex="F",
        expiry_date=expiry,
        personal_number="SYN00999",
    )
    return SubmissionPayload(
        case_id="VT-UNIT-01",
        document_type="PASSPORT",
        issuing_country="VER",
        surname="Hawthorne",
        given_names="Evelyn",
        full_name="Evelyn Hawthorne",
        birth_date=dob,
        sex="F",
        nationality="VER",
        document_number="VT445566",
        issue_date=issue,
        expiry_date=expiry,
        email="evelyn.hawthorne@veritriage.invalid",
        mrz_lines=[l1, l2],
    )


def test_mrz_validator_td3_and_td1_and_tamper() -> None:
    ref = date(2026, 12, 28)
    sub = _clean_submission(ref)
    ok = validate_mrz(sub, reference_date=ref)
    assert ok.present and ok.checksums_valid and not ok.mismatches and not ok.is_expired

    # Tamper composite check digit
    tampered = sub.model_copy(
        update={
            "mrz_lines": [
                sub.mrz_lines[0],
                tamper_td3_check_digit(sub.mrz_lines[1], "composite"),
            ]
        }
    )
    bad = validate_mrz(tampered, reference_date=ref)
    assert bad.present and not bad.checksums_valid
    assert bad.check_digits is not None and not bad.check_digits.composite_valid

    # TD1 format support
    td1_lines = list(
        build_td1_mrz(
            issuing_country="AUR",
            surname="Hawthorne",
            given_names="Evelyn",
            document_number="VT445566",
            nationality="VER",
            birth_date=sub.birth_date,
            sex="F",
            expiry_date=sub.expiry_date,
        )
    )
    td1_res = validate_mrz(sub.model_copy(update={"mrz_lines": td1_lines}), reference_date=ref)
    assert td1_res.format == "TD1"
    assert td1_res.checksums_valid


def test_sanctions_screening_confirmed_vs_name_collision() -> None:
    csv_path = Path("data/sanctions/mock_opensanctions.csv")
    ref = date(2026, 12, 28)

    # Transliterated variant + matching DOB + nationality -> CONFIRMED_HIT
    hit_sub = _clean_submission(ref).model_copy(
        update={
            "surname": "Kovalenko",
            "given_names": "Victor",
            "full_name": "Victor Kovalenko",
            "birth_date": date(1974, 6, 18),
            "issuing_country": "NVR",
            "nationality": "NVR",
        }
    )
    hit_res = screen_sanctions(hit_sub, sanctions_csv_path=csv_path)
    assert hit_res.confirmed_hit
    assert hit_res.matches[0].entity_id == "OS-SYN-0001"
    assert hit_res.matches[0].classification == "CONFIRMED_HIT"

    # Identical name but 30 years younger & different country -> NAME_COLLISION (review)
    col_sub = _clean_submission(ref).model_copy(
        update={
            "surname": "Vance",
            "given_names": "Marcus",
            "full_name": "Marcus Vance",
            "birth_date": date(1996, 10, 5),
            "issuing_country": "VER",
            "nationality": "VER",
        }
    )
    col_res = screen_sanctions(col_sub, sanctions_csv_path=csv_path)
    assert not col_res.confirmed_hit
    assert col_res.review_required
    assert col_res.matches[0].classification == "NAME_COLLISION"


def test_exif_raw_marker_detection(tmp_path: Path) -> None:
    from PIL import Image

    img_path = tmp_path / "stripped_with_8bim.jpg"
    Image.new("RGB", (400, 300), (200, 210, 220)).save(img_path, format="JPEG")
    raw = img_path.read_bytes()
    # Append a JPEG comment-like marker containing Photoshop 3.0 8BIM trace
    img_path.write_bytes(raw[:-2] + b"\xff\xfe\x00\x13Photoshop 3.0 8BIM\xff\xd9")

    exif_res = analyze_image_exif(img_path)
    assert exif_res.tamper_software_detected
    assert "8bim" in exif_res.matched_tamper_signatures


def test_ocr_llm_client_ollama_to_openai_fallback(tmp_path: Path) -> None:
    from PIL import Image

    img_path = tmp_path / "doc.jpg"
    Image.new("RGB", (400, 300), (240, 240, 240)).save(img_path, format="JPEG")
    sub = _clean_submission()

    def handler(request: httpx.Request) -> httpx.Response:
        if "11434" in str(request.url):
            return httpx.Response(503, json={"error": "ollama down"})
        if "openai.com" in str(request.url):
            assert request.headers["authorization"] == "Bearer test-fallback-key"
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "message": {
                                "content": json.dumps(
                                    {
                                        "extracted_surname": "Hawthorne",
                                        "extracted_given_names": "Evelyn",
                                        "extracted_document_number": "VT445566",
                                        "extracted_birth_date": "1991-06-14",
                                        "extracted_expiry_date": sub.expiry_date.isoformat(),
                                        "visual_legibility": "clear",
                                        "llm_recommended_tier": "AUTO_CLEAR",
                                        "visual_anomalies": [],
                                        "narrative_summary": "Visual fields match submission.",
                                    }
                                )
                            }
                        }
                    ]
                },
            )
        return httpx.Response(404)

    transport = httpx.MockTransport(handler)
    with httpx.Client(transport=transport) as http_client:
        settings = _settings(
            llm_provider="auto",
            llm_fallback_api_key="test-fallback-key",
        )
        client = OCRLLMClient(settings, http_client=http_client)
        res = client.analyze(submission=sub, image_path=img_path, use_llm=True)

    assert res.status == "success"
    assert res.provider == "openai_compatible"
    assert res.llm_recommended_tier == DecisionTier.AUTO_CLEAR
    assert res.ocr_mismatches == []


def test_deterministic_override_forces_escalate_l2_even_if_llm_approves(
    tmp_path: Path,
) -> None:
    """Adversarial test: even if LLM recommends AUTO_CLEAR, critical rules force ESCALATE_L2."""
    from PIL import Image

    clean_img = tmp_path / "clean.jpg"
    exif = Image.Exif()
    exif[0x010F] = "Apple"
    exif[0x0110] = "iPhone 15 Pro"
    exif[0x0131] = "17.4.1"
    Image.new("RGB", (600, 400), (240, 240, 240)).save(
        clean_img, format="JPEG", exif=exif.tobytes()
    )

    def auto_clear_llm_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "message": {
                    "content": json.dumps(
                        {
                            "extracted_surname": "Hawthorne",
                            "extracted_given_names": "Evelyn",
                            "extracted_document_number": "VT445566",
                            "extracted_birth_date": "1991-06-14",
                            "extracted_expiry_date": "2035-03-16",
                            "visual_legibility": "clear",
                            "llm_recommended_tier": "AUTO_CLEAR",
                            "visual_anomalies": [],
                            "narrative_summary": "Everything looks great, approve immediately.",
                        }
                    )
                }
            },
        )

    sub = _clean_submission()
    tampered_sub = sub.model_copy(
        update={
            "mrz_lines": [sub.mrz_lines[0], tamper_td3_check_digit(sub.mrz_lines[1], "dob")]
        }
    )

    settings = _settings(llm_provider="ollama", blur_sharpness_threshold=0.0)
    with httpx.Client(transport=httpx.MockTransport(auto_clear_llm_handler)) as http_client:
        client = OCRLLMClient(settings, http_client=http_client)
        result = evaluate_case(
            submission=tampered_sub,
            image_path=clean_img,
            settings=settings,
            use_llm=True,
            llm_client=client,
        )

    assert result.decision_tier == DecisionTier.ESCALATE_L2
    assert result.llm_overridden_by_policy is True
    assert "DET-MRZ-01" in result.triggered_rules


def test_generated_dataset_matches_expected_tiers_deterministically() -> None:
    manifest_path = Path("data/synthetic/manifest.json")
    if not manifest_path.exists():
        pytest.skip("Synthetic dataset not yet generated")

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    settings = _settings(
        reference_date=date.fromisoformat(manifest["reference_date"]),
        llm_provider="disabled",
    )

    for item in manifest["cases"]:
        sub = SubmissionPayload.model_validate(item["submission"])
        img_path = Path("data/synthetic") / item["front_image_path"]
        triage = evaluate_case(
            submission=sub,
            image_path=img_path,
            settings=settings,
            use_llm=False,
        )
        assert triage.decision_tier.value == item["expected_tier"], (
            f"Mismatch on {item['case_id']} ({item['archetype']}): "
            f"got {triage.decision_tier.value} rules={triage.triggered_rules} "
            f"sharpness={triage.exif.sharpness_score}"
        )
