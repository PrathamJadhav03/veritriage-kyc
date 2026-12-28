"""Deterministic EXIF, container header, and image sharpness forensic engine."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PIL import ExifTags, Image, ImageFilter, ImageStat

from backend.app.schemas.kyc import ExifForensicsResult

_TAMPER_SIGNATURES: tuple[str, ...] = (
    "photoshop",
    "gimp",
    "lightroom",
    "affinity",
    "canva",
    "pixelmator",
    "illustrator",
    "snapseed",
    "paint.net",
    "corel",
    "8bim",
)

_EXIF_DATETIME_FORMATS: tuple[str, ...] = (
    "%Y:%m:%d %H:%M:%S",
    "%Y-%m-%d %H:%M:%S",
    "%Y:%m:%d %H:%M",
)


def _parse_exif_dt(raw: str | None) -> datetime | None:
    if not raw:
        return None
    cleaned = raw.strip().split(".")[0]
    for fmt in _EXIF_DATETIME_FORMATS:
        try:
            return datetime.strptime(cleaned, fmt)
        except ValueError:
            continue
    return None


def _scan_raw_container_markers(image_path: Path) -> list[str]:
    """Scan JPEG/PNG header bytes for stripped Photoshop/XMP editing traces."""
    try:
        head = image_path.read_bytes()[:131072].lower()
    except OSError:
        return []
    hits: list[str] = []
    for sig in (b"photoshop 3.0", b"8bim", b"adobe photoshop", b"gimp"):
        if sig in head:
            hits.append(sig.decode("ascii", errors="ignore"))
    return hits


def analyze_image_exif(
    image_path: Path,
    *,
    blur_sharpness_threshold: float = 28.0,
) -> ExifForensicsResult:
    """Inspect EXIF IFD tags, raw headers, timestamp consistency, and edge sharpness."""
    raw_hits = _scan_raw_container_markers(image_path)

    with Image.open(image_path) as img:
        width, height = img.size
        exif = img.getexif()
        raw_tags: dict[str, str] = {}

        for tag_id, value in exif.items():
            tag_name = str(ExifTags.TAGS.get(tag_id, f"Tag_{tag_id}"))
            raw_tags[tag_name] = str(value)

        exif_ifd = exif.get_ifd(0x8769)
        for tag_id, value in exif_ifd.items():
            tag_name = str(ExifTags.TAGS.get(tag_id, f"ExifTag_{tag_id}"))
            raw_tags[tag_name] = str(value)

        edges = img.convert("L").filter(ImageFilter.FIND_EDGES)
        sharpness_score = round(float(ImageStat.Stat(edges).stddev[0]), 3)

    camera_make = raw_tags.get("Make")
    camera_model = raw_tags.get("Model")
    software_tag = raw_tags.get("Software")
    dt_original = raw_tags.get("DateTimeOriginal") or raw_tags.get("DateTimeDigitized")
    dt_modified = raw_tags.get("DateTime")

    matched_sigs: list[str] = list(raw_hits)
    if software_tag:
        sw_lower = software_tag.lower()
        for sig in _TAMPER_SIGNATURES:
            if sig in sw_lower and sig not in matched_sigs:
                matched_sigs.append(sig)

    tamper_detected = len(matched_sigs) > 0

    timestamp_anomaly = False
    parsed_orig = _parse_exif_dt(dt_original)
    parsed_mod = _parse_exif_dt(dt_modified)
    if parsed_orig and parsed_mod:
        delta_seconds = (parsed_mod - parsed_orig).total_seconds()
        if delta_seconds < -60 or delta_seconds > 86400:
            timestamp_anomaly = True

    exif_present = len(raw_tags) > 0
    missing_camera = not bool(camera_make or camera_model)
    low_sharpness = sharpness_score < blur_sharpness_threshold

    return ExifForensicsResult(
        exif_present=exif_present,
        camera_make=camera_make,
        camera_model=camera_model,
        software_tag=software_tag,
        datetime_original=dt_original,
        datetime_modified=dt_modified,
        tamper_software_detected=tamper_detected,
        matched_tamper_signatures=matched_sigs,
        timestamp_anomaly=timestamp_anomaly,
        missing_camera_metadata=missing_camera,
        image_width=width,
        image_height=height,
        sharpness_score=sharpness_score,
        low_sharpness_detected=low_sharpness,
        raw_tags=raw_tags,
    )
