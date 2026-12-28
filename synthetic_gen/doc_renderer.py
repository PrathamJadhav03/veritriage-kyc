"""Synthetic KYC document image (Pillow + EXIF) and PDF (ReportLab) renderer."""

from __future__ import annotations

import hashlib
from datetime import datetime, timedelta
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

from synthetic_gen.archetypes import SyntheticCaseSpec

_FONT_CANDIDATES_SANS = [
    "C:/Windows/Fonts/arial.ttf",
    "C:/Windows/Fonts/segoeui.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
]

_FONT_CANDIDATES_BOLD = [
    "C:/Windows/Fonts/arialbd.ttf",
    "C:/Windows/Fonts/segoeuib.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
]

_FONT_CANDIDATES_MONO = [
    "C:/Windows/Fonts/consola.ttf",
    "C:/Windows/Fonts/cour.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf",
]


def _load_font(candidates: list[str], size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for path in candidates:
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size=size)
            except OSError:
                continue
    return ImageFont.load_default(size=size)


def _draw_geometric_avatar(
    draw: ImageDraw.ImageDraw, box: tuple[int, int, int, int], seed_key: str
) -> None:
    """Draw a deterministic abstract vector avatar (zero real human faces)."""
    x0, y0, x1, y1 = box
    digest = hashlib.sha256(seed_key.encode("utf-8")).digest()
    bg = (225 + (digest[0] % 20), 230 + (digest[1] % 20), 238 + (digest[2] % 15))
    accent = (35 + (digest[3] % 45), 55 + (digest[4] % 55), 85 + (digest[5] % 70))
    tone = (170 + (digest[6] % 40), 155 + (digest[7] % 40), 145 + (digest[8] % 40))

    draw.rectangle(box, fill=bg, outline=(148, 163, 184), width=2)
    cx = (x0 + x1) // 2
    # Shoulders arc/ellipse
    draw.pieslice(
        (x0 + 22, y1 - 85, x1 - 22, y1 + 55),
        start=180,
        end=360,
        fill=accent,
    )
    # Head circle
    head_r = 42
    head_cy = y0 + 98
    draw.ellipse(
        (cx - head_r, head_cy - head_r, cx + head_r, head_cy + head_r),
        fill=tone,
        outline=accent,
        width=2,
    )
    # Geometric specimen overlay badge
    draw.rectangle((x0 + 8, y0 + 8, x1 - 8, y0 + 28), fill=(15, 23, 42))
    badge_font = _load_font(_FONT_CANDIDATES_MONO, 12)
    draw.text((x0 + 14, y0 + 12), "SYNTHETIC PORTRAIT", fill=(226, 232, 240), font=badge_font)


def _build_exif_bytes(spec: SyntheticCaseSpec) -> bytes:
    """Build authentic EXIF bytes matching the case's forensic archetype."""
    if spec.exif_mode == "stripped":
        return b""

    exif = Image.Exif()
    capture_dt = datetime(2026, 12, 10, 14, 22, 11)
    capture_str = capture_dt.strftime("%Y:%m:%d %H:%M:%S")

    if spec.exif_mode == "photoshop":
        modify_str = (capture_dt + timedelta(days=48, hours=3)).strftime("%Y:%m:%d %H:%M:%S")
        exif[0x0131] = spec.software_tag or "Adobe Photoshop 25.4 (Macintosh)"  # Software
        exif[0x0132] = modify_str  # DateTime (modified)
        exif_ifd = exif.get_ifd(0x8769)
        exif_ifd[0x9003] = capture_str  # DateTimeOriginal
        exif_ifd[0x9004] = capture_str  # DateTimeDigitized
    else:
        exif[0x010F] = spec.camera_make or "Apple"  # Make
        exif[0x0110] = spec.camera_model or "iPhone 15 Pro"  # Model
        exif[0x0131] = spec.software_tag or "17.4.1"  # Software
        exif[0x0132] = capture_str  # DateTime
        exif_ifd = exif.get_ifd(0x8769)
        exif_ifd[0x9003] = capture_str  # DateTimeOriginal
        exif_ifd[0x9004] = capture_str  # DateTimeDigitized

    return exif.tobytes()


def render_identity_document(spec: SyntheticCaseSpec, output_path: Path) -> Path:
    """Render a crisp 1000x640 synthetic passport data page JPEG with controlled EXIF."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    width, height = 1000, 640
    img = Image.new("RGB", (width, height), (241, 245, 249))
    draw = ImageDraw.Draw(img)

    # Subtle security guilloche line pattern
    for x in range(-height, width, 24):
        draw.line([(x, 0), (x + height, height)], fill=(228, 234, 242), width=1)
    for y in range(90, 470, 28):
        draw.line([(20, y), (width - 20, y)], fill=(231, 237, 245), width=1)

    # Outer border & header bar
    draw.rectangle((14, 14, width - 14, height - 14), outline=(51, 65, 85), width=2)
    draw.rectangle((16, 16, width - 16, 86), fill=(15, 23, 42))

    font_header = _load_font(_FONT_CANDIDATES_BOLD, 24)
    font_sub = _load_font(_FONT_CANDIDATES_MONO, 13)
    font_label = _load_font(_FONT_CANDIDATES_BOLD, 12)
    font_value = _load_font(_FONT_CANDIDATES_MONO, 21)
    font_mrz = _load_font(_FONT_CANDIDATES_MONO, 22)

    draw.text(
        (36, 28),
        f"{spec.issuing_country_name.upper()}  //  PASSPORT",
        fill=(248, 250, 252),
        font=font_header,
    )
    draw.text(
        (36, 60),
        f"SYNTHETIC SPECIMEN · ZERO REAL PII · CASE {spec.case_id}",
        fill=(148, 163, 184),
        font=font_sub,
    )
    draw.text(
        (870, 32),
        f"TYPE P · {spec.issuing_country_code}",
        fill=(52, 211, 153),
        font=font_sub,
    )

    # Synthetic portrait box
    _draw_geometric_avatar(draw, (38, 114, 248, 392), spec.case_id + spec.full_name)

    # Visual Inspection Zone (VIZ) fields
    fields = [
        ("SURNAME / NOM", spec.surname.upper(), 282, 112),
        ("GIVEN NAMES / PRENOMS", spec.given_names.upper(), 282, 174),
        ("DOCUMENT NO.", spec.document_number, 680, 112),
        ("NATIONALITY", spec.nationality, 680, 174),
        ("DATE OF BIRTH", spec.birth_date.strftime("%Y-%m-%d"), 282, 238),
        ("SEX", spec.sex, 530, 238),
        ("ISSUE DATE", spec.issue_date.strftime("%Y-%m-%d"), 680, 238),
        ("EXPIRY DATE", spec.expiry_date.strftime("%Y-%m-%d"), 282, 302),
        ("AUTHORITY", f"{spec.issuing_country_code} CENTRAL REGISTRY", 530, 302),
        ("HOLDER REF", spec.case_id, 282, 364),
    ]
    for label, value, fx, fy in fields:
        draw.text((fx, fy), label, fill=(100, 116, 139), font=font_label)
        draw.text((fx, fy + 16), value, fill=(15, 23, 42), font=font_value)

    # MRZ bottom strip
    draw.rectangle((16, 468, width - 16, height - 16), fill=(248, 250, 252))
    draw.line([(16, 468), (width - 16, 468)], fill=(148, 163, 184), width=2)
    draw.text((38, 496), spec.mrz_line1, fill=(15, 23, 42), font=font_mrz)
    draw.text((38, 544), spec.mrz_line2, fill=(15, 23, 42), font=font_mrz)

    if spec.rotation_deg:
        img = img.rotate(
            spec.rotation_deg,
            resample=Image.Resampling.BICUBIC,
            fillcolor=(226, 232, 240),
        )
    if spec.blur_radius > 0:
        img = img.filter(ImageFilter.GaussianBlur(radius=spec.blur_radius))

    exif_bytes = _build_exif_bytes(spec)
    save_kwargs: dict[str, object] = {"format": "JPEG", "quality": 92}
    if exif_bytes:
        save_kwargs["exif"] = exif_bytes
    img.save(output_path, **save_kwargs)
    return output_path


def render_proof_of_address_pdf(spec: SyntheticCaseSpec, output_path: Path) -> Path:
    """Render a synthetic single-page proof-of-address utility PDF via ReportLab."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    pdf = canvas.Canvas(str(output_path), pagesize=letter)
    page_w, page_h = letter

    pdf.setTitle(f"VeriTriage Synthetic POA - {spec.case_id}")
    pdf.setFillColorRGB(0.06, 0.09, 0.16)
    pdf.rect(0, page_h - 84, page_w, 84, fill=1, stroke=0)

    pdf.setFillColorRGB(0.97, 0.98, 0.99)
    pdf.setFont("Helvetica-Bold", 16)
    pdf.drawString(48, page_h - 42, f"{spec.issuing_country_name} Municipal Power & Fiber")
    pdf.setFont("Courier", 10)
    pdf.drawString(48, page_h - 62, "SYNTHETIC UTILITY STATEMENT · ZERO REAL PII")

    y = page_h - 130
    pdf.setFillColorRGB(0.1, 0.15, 0.22)
    pdf.setFont("Helvetica-Bold", 12)
    pdf.drawString(48, y, "Account Holder & Service Address")

    pdf.setFont("Courier", 11)
    lines = [
        f"Case Reference : {spec.case_id}",
        f"Account Holder : {spec.full_name}",
        f"Service Address: {spec.address}",
        f"Contact Email  : {spec.email}",
        f"Statement Date : {spec.issue_date.isoformat()}",
        f"Document Ref   : POA-{spec.document_number}",
        "Billing Status : PAID IN FULL ($84.20 SYNTHETIC)",
    ]
    for idx, line in enumerate(lines):
        pdf.drawString(48, y - 28 - (idx * 20), line)

    pdf.setStrokeColorRGB(0.75, 0.8, 0.88)
    pdf.line(48, 96, page_w - 48, 96)
    pdf.setFont("Courier", 9)
    pdf.setFillColorRGB(0.35, 0.42, 0.52)
    pdf.drawString(48, 76, "Generated solely for automated KYC verification testing (VeriTriage).")
    pdf.save()
    return output_path
