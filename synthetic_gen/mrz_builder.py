"""ICAO 9303 Machine-Readable Zone (MRZ) builder and deterministic tamper utilities."""

from __future__ import annotations

import re
import unicodedata
from datetime import date

_WEIGHTS = (7, 3, 1)


def compute_check_digit(value: str) -> str:
    """Compute the ICAO 9303 modulo-10 check digit over digits, A-Z, and '<'."""
    total = 0
    for idx, ch in enumerate(value):
        if "0" <= ch <= "9":
            val = ord(ch) - ord("0")
        elif "A" <= ch <= "Z":
            val = ord(ch) - ord("A") + 10
        elif ch == "<":
            val = 0
        else:
            raise ValueError(f"Unsupported MRZ character {ch!r} in {value!r}")
        total += val * _WEIGHTS[idx % 3]
    return str(total % 10)


def normalize_mrz_token(text: str) -> str:
    """Transliterate Unicode text into uppercase ICAO MRZ tokens separated by '<'."""
    decomposed = unicodedata.normalize("NFKD", text)
    ascii_text = decomposed.encode("ascii", "ignore").decode("ascii").upper()
    cleaned = re.sub(r"[^A-Z0-9]+", "<", ascii_text).strip("<")
    return cleaned


def format_mrz_name(surname: str, given_names: str, max_len: int = 39) -> str:
    """Format SURNAME<<GIVEN<NAMES padded with '<' to exact max_len."""
    norm_surname = normalize_mrz_token(surname)
    norm_given = normalize_mrz_token(given_names)
    combined = f"{norm_surname}<<{norm_given}" if norm_given else norm_surname
    if len(combined) > max_len:
        combined = combined[:max_len].rstrip("<")
    return combined.ljust(max_len, "<")


def build_td3_mrz(
    *,
    issuing_country: str,
    surname: str,
    given_names: str,
    document_number: str,
    nationality: str,
    birth_date: date,
    sex: str,
    expiry_date: date,
    personal_number: str = "",
) -> tuple[str, str]:
    """Build a valid 2x44 ICAO 9303 TD3 passport MRZ."""
    issuer = normalize_mrz_token(issuing_country)[:3].ljust(3, "<")
    nat = normalize_mrz_token(nationality)[:3].ljust(3, "<")
    doc_num = normalize_mrz_token(document_number)[:9].ljust(9, "<")
    doc_cd = compute_check_digit(doc_num)

    dob_str = birth_date.strftime("%y%m%d")
    dob_cd = compute_check_digit(dob_str)

    sex_char = sex.upper() if sex.upper() in {"M", "F", "X"} else "<"
    exp_str = expiry_date.strftime("%y%m%d")
    exp_cd = compute_check_digit(exp_str)

    pers_str = normalize_mrz_token(personal_number)[:14].ljust(14, "<")
    pers_cd = compute_check_digit(pers_str)

    composite_payload = (
        f"{doc_num}{doc_cd}{dob_str}{dob_cd}{exp_str}{exp_cd}{pers_str}{pers_cd}"
    )
    composite_cd = compute_check_digit(composite_payload)

    line1 = f"P<{issuer}{format_mrz_name(surname, given_names, 39)}"
    line2 = (
        f"{doc_num}{doc_cd}{nat}{dob_str}{dob_cd}{sex_char}"
        f"{exp_str}{exp_cd}{pers_str}{pers_cd}{composite_cd}"
    )

    if len(line1) != 44 or len(line2) != 44:
        raise AssertionError(f"Invalid TD3 line lengths: {len(line1)}, {len(line2)}")
    return line1, line2


def build_td1_mrz(
    *,
    issuing_country: str,
    surname: str,
    given_names: str,
    document_number: str,
    nationality: str,
    birth_date: date,
    sex: str,
    expiry_date: date,
    optional_data: str = "",
) -> tuple[str, str, str]:
    """Build a valid 3x30 ICAO 9303 TD1 national ID MRZ."""
    issuer = normalize_mrz_token(issuing_country)[:3].ljust(3, "<")
    nat = normalize_mrz_token(nationality)[:3].ljust(3, "<")
    doc_num = normalize_mrz_token(document_number)[:9].ljust(9, "<")
    doc_cd = compute_check_digit(doc_num)
    opt1 = normalize_mrz_token(optional_data)[:15].ljust(15, "<")

    dob_str = birth_date.strftime("%y%m%d")
    dob_cd = compute_check_digit(dob_str)
    sex_char = sex.upper() if sex.upper() in {"M", "F", "X"} else "<"
    exp_str = expiry_date.strftime("%y%m%d")
    exp_cd = compute_check_digit(exp_str)
    opt2 = "<" * 11

    composite_payload = f"{doc_num}{doc_cd}{opt1}{dob_str}{dob_cd}{exp_str}{exp_cd}{opt2}"
    composite_cd = compute_check_digit(composite_payload)

    line1 = f"ID{issuer}{doc_num}{doc_cd}{opt1}"
    line2 = f"{dob_str}{dob_cd}{sex_char}{exp_str}{exp_cd}{nat}{opt2}{composite_cd}"
    line3 = format_mrz_name(surname, given_names, 30)

    if len(line1) != 30 or len(line2) != 30 or len(line3) != 30:
        raise AssertionError(
            f"Invalid TD1 line lengths: {len(line1)}, {len(line2)}, {len(line3)}"
        )
    return line1, line2, line3


def tamper_td3_check_digit(line2: str, target: str = "composite") -> str:
    """Deterministically corrupt a TD3 check digit so verification fails."""
    if len(line2) != 44:
        raise ValueError(f"Expected 44-char TD3 line 2, got {len(line2)}")
    index_map = {
        "doc_number": 9,
        "dob": 19,
        "expiry": 27,
        "personal": 42,
        "composite": 43,
    }
    if target not in index_map:
        raise ValueError(f"Unknown tamper target {target!r}")
    idx = index_map[target]
    orig = int(line2[idx])
    corrupted = str((orig + 1) % 10)
    return f"{line2[:idx]}{corrupted}{line2[idx + 1:]}"
