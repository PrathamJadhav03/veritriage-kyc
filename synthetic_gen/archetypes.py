"""Deterministic synthetic KYC case archetypes (100% fictional, zero real PII)."""

from __future__ import annotations

import csv
import random
from dataclasses import dataclass, field
from datetime import date, timedelta
from enum import StrEnum
from pathlib import Path

from faker import Faker
from rapidfuzz import fuzz

from synthetic_gen.mrz_builder import build_td3_mrz, tamper_td3_check_digit

FICTIONAL_COUNTRIES: list[tuple[str, str]] = [
    ("VER", "Republic of Veridia"),
    ("AUR", "Commonwealth of Aurelia"),
    ("NVR", "Federation of Novaria"),
    ("SLV", "Principality of Solvania"),
    ("KLD", "Grand Duchy of Kaldoria"),
]

CAMERA_PROFILES: list[tuple[str, str, str]] = [
    ("Apple", "iPhone 15 Pro", "17.4.1"),
    ("Apple", "iPhone 14", "17.2.0"),
    ("Samsung", "SM-S921U", "S921USQU1AXB7"),
    ("Google", "Pixel 8 Pro", "AP1A.240305.019"),
    ("Canon", "Canon EOS R6", "Firmware 1.8.3"),
]

TAMPER_SOFTWARES: list[str] = [
    "Adobe Photoshop 25.4 (Macintosh)",
    "GIMP 2.10.36",
    "Adobe Lightroom Classic 13.2 (Windows)",
]


class CaseArchetype(StrEnum):
    """Supported synthetic fraud and clean KYC test archetypes."""

    CLEAN_PASS = "CLEAN_PASS"
    MRZ_CHECKSUM_TAMPER = "MRZ_CHECKSUM_TAMPER"
    MRZ_VISUAL_MISMATCH = "MRZ_VISUAL_MISMATCH"
    EXIF_PHOTOSHOP_TAMPER = "EXIF_PHOTOSHOP_TAMPER"
    EXPIRED_DOCUMENT = "EXPIRED_DOCUMENT"
    SANCTIONS_FUZZY_HIT = "SANCTIONS_FUZZY_HIT"
    SANCTIONS_NAME_COLLISION = "SANCTIONS_NAME_COLLISION"
    MISSING_EXIF_SCREENSHOT = "MISSING_EXIF_SCREENSHOT"
    LOW_QUALITY_BLUR_OCR = "LOW_QUALITY_BLUR_OCR"


@dataclass(frozen=True)
class SanctionsRow:
    """Parsed row from mock_opensanctions.csv."""

    entity_id: str
    name: str
    aliases: list[str]
    birth_date: str
    countries: list[str]
    risk_level: str


@dataclass(frozen=True)
class SyntheticCaseSpec:
    """Complete deterministic specification for one generated synthetic KYC case."""

    case_id: str
    archetype: CaseArchetype
    expected_tier: str
    expected_rules: list[str]
    document_type: str
    issuing_country_code: str
    issuing_country_name: str
    surname: str
    given_names: str
    full_name: str
    birth_date: date
    sex: str
    nationality: str
    document_number: str
    issue_date: date
    expiry_date: date
    email: str
    phone: str
    address: str
    mrz_line1: str
    mrz_line2: str
    exif_mode: str  # "camera" | "photoshop" | "stripped"
    camera_make: str | None = None
    camera_model: str | None = None
    software_tag: str | None = None
    blur_radius: float = 0.0
    rotation_deg: float = 0.0
    notes: str = ""
    sanctions_target_id: str | None = None
    extra_tags: list[str] = field(default_factory=list)


def load_sanctions_rows(sanctions_csv: Path) -> list[SanctionsRow]:
    """Load synthetic OpenSanctions records from CSV."""
    rows: list[SanctionsRow] = []
    with sanctions_csv.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            aliases = [a.strip() for a in (row.get("aliases") or "").split(";") if a.strip()]
            countries = [c.strip() for c in (row.get("countries") or "").split(";") if c.strip()]
            rows.append(
                SanctionsRow(
                    entity_id=row["id"].strip(),
                    name=row["name"].strip(),
                    aliases=aliases,
                    birth_date=row["birth_date"].strip(),
                    countries=countries,
                    risk_level=row["risk_level"].strip(),
                )
            )
    return rows


def _is_close_to_sanctions(full_name: str, sanctions: list[SanctionsRow]) -> bool:
    """Guard against accidental Faker collisions with the synthetic watchlist."""
    candidate = full_name.lower()
    for row in sanctions:
        for alias in [row.name, *row.aliases]:
            if fuzz.token_sort_ratio(candidate, alias.lower()) >= 68.0:
                return True
    return False


def _generate_clean_identity(
    rng: random.Random,
    fake: Faker,
    sanctions: list[SanctionsRow],
) -> tuple[str, str, str, date, str]:
    """Generate a non-sanctioned fictional identity."""
    for _ in range(50):
        sex = rng.choice(["M", "F"])
        given = fake.first_name_male() if sex == "M" else fake.first_name_female()
        surname = fake.last_name()
        full_name = f"{given} {surname}"
        if not _is_close_to_sanctions(full_name, sanctions):
            dob = date(rng.randint(1964, 2002), rng.randint(1, 12), rng.randint(1, 28))
            return surname, given, full_name, dob, sex
    raise RuntimeError("Unable to generate non-colliding synthetic identity")


def _default_archetype_plan(count: int) -> list[CaseArchetype]:
    """Build a balanced, interleaved deterministic sequence covering all archetypes."""
    base_weights: list[tuple[CaseArchetype, int]] = [
        (CaseArchetype.CLEAN_PASS, 12),
        (CaseArchetype.MRZ_CHECKSUM_TAMPER, 3),
        (CaseArchetype.MRZ_VISUAL_MISMATCH, 3),
        (CaseArchetype.EXIF_PHOTOSHOP_TAMPER, 3),
        (CaseArchetype.EXPIRED_DOCUMENT, 3),
        (CaseArchetype.SANCTIONS_FUZZY_HIT, 4),
        (CaseArchetype.SANCTIONS_NAME_COLLISION, 3),
        (CaseArchetype.MISSING_EXIF_SCREENSHOT, 3),
        (CaseArchetype.LOW_QUALITY_BLUR_OCR, 2),
    ]
    # Interleave archetypes round-by-round so any prefix >= 9 covers all 9 archetypes.
    remaining = {arch: weight for arch, weight in base_weights}
    interleaved: list[CaseArchetype] = []
    while any(remaining.values()):
        for arch, _ in base_weights:
            if remaining[arch] > 0:
                interleaved.append(arch)
                remaining[arch] -= 1
    return [interleaved[i % len(interleaved)] for i in range(count)]


def _split_name(full_name: str) -> tuple[str, str]:
    """Split a person name into (surname, given_names)."""
    parts = full_name.strip().split()
    if len(parts) == 1:
        return parts[0], "Alex"
    return parts[-1], " ".join(parts[:-1])


def _perturb_spelling(name: str, rng: random.Random) -> str:
    """Create a realistic transliteration/typo variant while staying strongly matched."""
    replacements = [
        ("Viktor", "Victor"),
        ("Tariq", "Tarek"),
        ("Elena", "Yelena"),
        ("Al-Mansoor", "Al Mansoor"),
        ("Anastasia", "Anastasiya"),
        ("Oskar", "Oscar"),
        ("Lukas", "Lucas"),
        ("Ibrahim", "Ibraheem"),
        ("Kovalenko", "Kovalienko"),
    ]
    for src, dst in replacements:
        if src in name:
            return name.replace(src, dst, 1)
    if len(name) > 6:
        idx = rng.randint(1, len(name) - 2)
        if name[idx].isalpha():
            return f"{name[:idx]}{name[idx]}{name[idx:]}"
    return name


def build_synthetic_case_specs(
    *,
    count: int = 36,
    seed: int = 42,
    sanctions_csv: Path,
    reference_date: date | None = None,
) -> list[SyntheticCaseSpec]:
    """Generate deterministic synthetic case specifications for all archetypes."""
    ref_date = reference_date or date(2026, 12, 28)
    rng = random.Random(seed)
    fake = Faker("en_US")
    fake.seed_instance(seed)
    sanctions = load_sanctions_rows(sanctions_csv)
    plan = _default_archetype_plan(count)

    specs: list[SyntheticCaseSpec] = []
    sanctions_hit_idx = 0
    collision_idx = 0

    for i, archetype in enumerate(plan, start=1):
        case_id = f"VT-{i:04d}"
        country_code, country_name = FICTIONAL_COUNTRIES[(i - 1) % len(FICTIONAL_COUNTRIES)]
        camera_make, camera_model, camera_sw = CAMERA_PROFILES[(i - 1) % len(CAMERA_PROFILES)]
        surname, given, full_name, dob, sex = _generate_clean_identity(rng, fake, sanctions)

        doc_num = f"VT{100000 + i * 7919 % 899999:06d}"
        issue_date = ref_date - timedelta(days=rng.randint(180, 1400))
        expiry_date = issue_date + timedelta(days=3650)

        exif_mode = "camera"
        software_tag: str | None = camera_sw
        blur_radius = 0.0
        rotation_deg = 0.0
        sanctions_target_id: str | None = None
        expected_tier = "AUTO_CLEAR"
        expected_rules: list[str] = ["CLEAR-01"]
        notes = "Standard verified synthetic passport submission."

        # Default clean MRZ
        mrz_surname, mrz_given = surname, given
        mrz_dob = dob
        mrz_doc_num = doc_num
        mrz_expiry = expiry_date

        if archetype == CaseArchetype.MRZ_CHECKSUM_TAMPER:
            expected_tier = "ESCALATE_L2"
            expected_rules = ["DET-MRZ-01"]
            notes = "Composite or field ICAO 9303 MRZ check digit intentionally tampered."

        elif archetype == CaseArchetype.MRZ_VISUAL_MISMATCH:
            expected_tier = "ESCALATE_L2"
            expected_rules = ["DET-MRZ-02"]
            # Valid MRZ checksums, but MRZ encodes altered DOB & document number vs submission/VIZ
            mrz_dob = dob - timedelta(days=365 * 4)
            mrz_doc_num = f"VT{900000 + i * 13:06d}"
            notes = "Visual/submitted DOB and doc number contradict cryptographically valid MRZ."

        elif archetype == CaseArchetype.EXIF_PHOTOSHOP_TAMPER:
            expected_tier = "ESCALATE_L2"
            expected_rules = ["DET-EXIF-01"]
            exif_mode = "photoshop"
            camera_make = None
            camera_model = None
            software_tag = TAMPER_SOFTWARES[i % len(TAMPER_SOFTWARES)]
            notes = f"EXIF Software tag indicates image manipulation ({software_tag})."

        elif archetype == CaseArchetype.EXPIRED_DOCUMENT:
            expected_tier = "ESCALATE_L2"
            expected_rules = ["DET-EXP-01"]
            expiry_date = ref_date - timedelta(days=rng.randint(15, 420))
            issue_date = expiry_date - timedelta(days=3650)
            mrz_expiry = expiry_date
            notes = f"Document expired on {expiry_date.isoformat()} prior to reference date."

        elif archetype == CaseArchetype.SANCTIONS_FUZZY_HIT:
            expected_tier = "ESCALATE_L2"
            expected_rules = ["DET-SANC-01"]
            target = sanctions[sanctions_hit_idx % len(sanctions)]
            sanctions_hit_idx += 1
            sanctions_target_id = target.entity_id
            variant_name = _perturb_spelling(target.name, rng)
            surname, given = _split_name(variant_name)
            full_name = f"{given} {surname}"
            mrz_surname, mrz_given = surname, given
            dob = date.fromisoformat(target.birth_date)
            mrz_dob = dob
            country_code = target.countries[0]
            country_name = dict(FICTIONAL_COUNTRIES).get(country_code, "Federation of Novaria")
            notes = (
                f"Fuzzy/transliterated name match to {target.entity_id} ({target.name}) "
                "with matching DOB and nationality."
            )

        elif archetype == CaseArchetype.SANCTIONS_NAME_COLLISION:
            expected_tier = "ANALYST_REVIEW"
            expected_rules = ["DET-SANC-02"]
            # Choose an entity and keep name identical/close while changing DOB by >= 18 years
            # and issuing country so human analyst can safely resolve the collision.
            target = sanctions[(collision_idx * 3 + 3) % len(sanctions)]
            collision_idx += 1
            sanctions_target_id = target.entity_id
            surname, given = _split_name(target.name)
            full_name = f"{given} {surname}"
            mrz_surname, mrz_given = surname, given
            target_dob = date.fromisoformat(target.birth_date)
            shifted_year = min(2003, target_dob.year + 22) if target_dob.year < 1980 else 1961
            dob = date(shifted_year, ((target_dob.month + 4) % 12) + 1, 15)
            mrz_dob = dob
            other_countries = [c for c, _ in FICTIONAL_COUNTRIES if c not in target.countries]
            country_code = other_countries[0]
            country_name = dict(FICTIONAL_COUNTRIES)[country_code]
            notes = (
                f"Common/identical name collision with {target.entity_id}, "
                "but DOB and nationality diverge cleanly."
            )

        elif archetype == CaseArchetype.MISSING_EXIF_SCREENSHOT:
            expected_tier = "ANALYST_REVIEW"
            expected_rules = ["DET-EXIF-02"]
            exif_mode = "stripped"
            camera_make = None
            camera_model = None
            software_tag = None
            notes = "Camera EXIF metadata stripped (screenshot or messenger re-encode)."

        elif archetype == CaseArchetype.LOW_QUALITY_BLUR_OCR:
            expected_tier = "ANALYST_REVIEW"
            expected_rules = ["LLM-QUAL-01"]
            blur_radius = 2.9
            rotation_deg = 2.2
            notes = "Degraded scan sharpness and skewed alignment requiring analyst visual check."

        mrz_line1, mrz_line2 = build_td3_mrz(
            issuing_country=country_code,
            surname=mrz_surname,
            given_names=mrz_given,
            document_number=mrz_doc_num,
            nationality=country_code,
            birth_date=mrz_dob,
            sex=sex,
            expiry_date=mrz_expiry,
            personal_number=f"SYN{i:05d}",
        )

        if archetype == CaseArchetype.MRZ_CHECKSUM_TAMPER:
            tamper_target = ["composite", "doc_number", "dob", "expiry"][i % 4]
            mrz_line2 = tamper_td3_check_digit(mrz_line2, target=tamper_target)

        email_slug = f"{given}.{surname}.{i}".lower().replace(" ", "")
        email_slug = "".join(ch for ch in email_slug if ch.isalnum() or ch == ".")
        email = f"{email_slug}@veritriage.invalid"
        phone = f"+1-555-01{i:02d}"
        street_num = 100 + (i * 17)
        address = f"{street_num} Meridian Way, Suite {i}, {country_name}"

        specs.append(
            SyntheticCaseSpec(
                case_id=case_id,
                archetype=archetype,
                expected_tier=expected_tier,
                expected_rules=expected_rules,
                document_type="PASSPORT",
                issuing_country_code=country_code,
                issuing_country_name=country_name,
                surname=surname,
                given_names=given,
                full_name=full_name,
                birth_date=dob,
                sex=sex,
                nationality=country_code,
                document_number=doc_num,
                issue_date=issue_date,
                expiry_date=expiry_date,
                email=email,
                phone=phone,
                address=address,
                mrz_line1=mrz_line1,
                mrz_line2=mrz_line2,
                exif_mode=exif_mode,
                camera_make=camera_make,
                camera_model=camera_model,
                software_tag=software_tag,
                blur_radius=blur_radius,
                rotation_deg=rotation_deg,
                notes=notes,
                sanctions_target_id=sanctions_target_id,
            )
        )

    return specs
