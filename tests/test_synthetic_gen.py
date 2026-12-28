"""Phase 1 tests for ICAO 9303 MRZ builder, synthetic archetypes, and dataset generator."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from PIL import Image, ImageFilter, ImageStat

from synthetic_gen.archetypes import CaseArchetype, build_synthetic_case_specs
from synthetic_gen.generate_dataset import generate_dataset
from synthetic_gen.mrz_builder import (
    build_td1_mrz,
    build_td3_mrz,
    compute_check_digit,
    tamper_td3_check_digit,
)


def test_icao_9303_check_digit_known_vector() -> None:
    """Verify check digit matches official ICAO 9303 Doc 9303 test vector."""
    # ICAO Doc 9303 Part 4 example: L898902C< -> check digit 3; 740812 -> 2; 120415 -> 9
    assert compute_check_digit("L898902C<") == "3"
    assert compute_check_digit("740812") == "2"
    assert compute_check_digit("120415") == "9"


def test_build_td3_mrz_lengths_and_tamper() -> None:
    line1, line2 = build_td3_mrz(
        issuing_country="VER",
        surname="Mercer-Vane",
        given_names="Aurelia Rose",
        document_number="VT123456",
        nationality="VER",
        birth_date=date(1990, 5, 14),
        sex="F",
        expiry_date=date(2031, 8, 22),
        personal_number="SYN00001",
    )
    assert len(line1) == 44
    assert len(line2) == 44
    assert line1.startswith("P<VERMERCER<VANE<<AURELIA<ROSE")

    tampered = tamper_td3_check_digit(line2, "composite")
    assert len(tampered) == 44
    assert tampered[-1] != line2[-1]
    assert tampered[:-1] == line2[:-1]


def test_build_td1_mrz_lengths() -> None:
    l1, l2, l3 = build_td1_mrz(
        issuing_country="AUR",
        surname="Lindholm",
        given_names="Soren",
        document_number="ID998877",
        nationality="AUR",
        birth_date=date(1988, 11, 3),
        sex="M",
        expiry_date=date(2030, 1, 15),
    )
    assert len(l1) == 30
    assert len(l2) == 30
    assert len(l3) == 30


def test_archetype_generation_is_deterministic_and_synthetic() -> None:
    csv_path = Path("data/sanctions/mock_opensanctions.csv")
    specs_a = build_synthetic_case_specs(count=36, seed=42, sanctions_csv=csv_path)
    specs_b = build_synthetic_case_specs(count=36, seed=42, sanctions_csv=csv_path)
    assert specs_a == specs_b
    assert len(specs_a) == 36

    archetypes_seen = {s.archetype for s in specs_a}
    assert archetypes_seen == set(CaseArchetype)

    for spec in specs_a:
        assert spec.email.endswith("@veritriage.invalid")
        assert spec.issuing_country_code in {"VER", "AUR", "NVR", "SLV", "KLD"}


def test_generate_dataset_creates_valid_images_exif_and_pdfs(tmp_path: Path) -> None:
    manifest_path = generate_dataset(
        count=18,
        seed=99,
        output_dir=tmp_path,
        sanctions_csv=Path("data/sanctions/mock_opensanctions.csv"),
    )
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["total_cases"] == 18

    clean_sharpness: list[float] = []
    blur_sharpness: list[float] = []

    for item in manifest["cases"]:
        img_path = tmp_path / item["front_image_path"]
        pdf_path = tmp_path / item["poa_pdf_path"]
        sub_path = tmp_path / item["submission_path"]

        assert img_path.exists()
        assert pdf_path.exists() and pdf_path.read_bytes().startswith(b"%PDF")
        assert sub_path.exists()

        with Image.open(img_path) as img:
            assert img.size == (1000, 640)
            exif = img.getexif()
            arch = item["archetype"]
            if arch == CaseArchetype.EXIF_PHOTOSHOP_TAMPER.value:
                sw = str(exif.get(0x0131, ""))
                assert any(tok in sw for tok in ("Photoshop", "GIMP", "Lightroom"))
            elif arch == CaseArchetype.MISSING_EXIF_SCREENSHOT.value:
                assert len(exif) == 0
            else:
                assert exif.get(0x010F) is not None  # Make
                assert exif.get(0x0110) is not None  # Model

            edges = img.convert("L").filter(ImageFilter.FIND_EDGES)
            edge_std = ImageStat.Stat(edges).stddev[0]
            if arch == CaseArchetype.LOW_QUALITY_BLUR_OCR.value:
                blur_sharpness.append(edge_std)
            elif arch == CaseArchetype.CLEAN_PASS.value:
                clean_sharpness.append(edge_std)

    if clean_sharpness and blur_sharpness:
        assert max(blur_sharpness) < min(clean_sharpness)
