"""Deterministic ICAO 9303 MRZ parser, check-digit validator, and expiry engine."""

from __future__ import annotations

import re
import unicodedata
from datetime import date

from backend.app.schemas.kyc import (
    MRZCheckDigits,
    MRZFieldComparison,
    MRZResult,
    SubmissionPayload,
)

_WEIGHTS = (7, 3, 1)
_VALID_MRZ_RE = re.compile(r"^[A-Z0-9<]+$")


def compute_check_digit(value: str) -> str:
    """Compute ICAO 9303 modulo-10 check digit."""
    total = 0
    for idx, ch in enumerate(value):
        if "0" <= ch <= "9":
            val = ord(ch) - ord("0")
        elif "A" <= ch <= "Z":
            val = ord(ch) - ord("A") + 10
        elif ch == "<":
            val = 0
        else:
            raise ValueError(f"Invalid MRZ character {ch!r}")
        total += val * _WEIGHTS[idx % 3]
    return str(total % 10)


def _normalize_alpha(text: str) -> str:
    """Normalize names/identifiers for accent-insensitive comparison."""
    decomposed = unicodedata.normalize("NFKD", text)
    ascii_text = decomposed.encode("ascii", "ignore").decode("ascii").upper()
    return re.sub(r"[^A-Z0-9]+", " ", ascii_text).strip()


def _parse_yymmdd(raw: str, reference_date: date, *, is_expiry: bool) -> date:
    """Resolve 6-digit YYMMDD into a calendar date relative to reference_date."""
    if not raw.isdigit() or len(raw) != 6:
        raise ValueError(f"Invalid MRZ date token {raw!r}")
    yy = int(raw[0:2])
    mm = int(raw[2:4])
    dd = int(raw[4:6])

    if is_expiry:
        # Travel documents expire within roughly [-40, +30] years of reference_date.
        year_2000 = 2000 + yy
        if year_2000 <= reference_date.year + 35:
            year = year_2000
        else:
            year = 1900 + yy
    else:
        current_yy = reference_date.year % 100
        year = 1900 + yy if yy > current_yy else 2000 + yy

    return date(year, mm, dd)


def _check_digit_matches(field: str, check_char: str, *, allow_filler_zero: bool = False) -> bool:
    expected = compute_check_digit(field)
    if allow_filler_zero and set(field) <= {"<"} and check_char in {"0", "<"}:
        return True
    return check_char == expected


def _parse_td3(lines: list[str], reference_date: date) -> MRZResult:
    line1, line2 = lines[0], lines[1]
    if len(line1) != 44 or len(line2) != 44:
        return MRZResult(
            present=True,
            format="TD3",
            raw_lines=lines,
            checksums_valid=False,
            parse_error=f"Expected 2x44 TD3 MRZ lines, got lengths ({len(line1)}, {len(line2)})",
        )
    if not (_VALID_MRZ_RE.match(line1) and _VALID_MRZ_RE.match(line2)):
        return MRZResult(
            present=True,
            format="TD3",
            raw_lines=lines,
            checksums_valid=False,
            parse_error="MRZ contains invalid non-ICAO characters",
        )

    doc_field = line2[0:9]
    doc_cd = line2[9]
    nationality = line2[10:13].replace("<", "")
    dob_raw = line2[13:19]
    dob_cd = line2[19]
    sex = line2[20]
    exp_raw = line2[21:27]
    exp_cd = line2[27]
    pers_field = line2[28:42]
    pers_cd = line2[42]
    composite_cd = line2[43]

    composite_payload = (
        f"{doc_field}{doc_cd}{dob_raw}{dob_cd}{exp_raw}{exp_cd}{pers_field}{pers_cd}"
    )

    doc_valid = _check_digit_matches(doc_field, doc_cd)
    dob_valid = _check_digit_matches(dob_raw, dob_cd)
    exp_valid = _check_digit_matches(exp_raw, exp_cd)
    pers_valid = _check_digit_matches(pers_field, pers_cd, allow_filler_zero=True)
    comp_valid = _check_digit_matches(composite_payload, composite_cd)

    check_digits = MRZCheckDigits(
        document_number_valid=doc_valid,
        birth_date_valid=dob_valid,
        expiry_date_valid=exp_valid,
        personal_number_valid=pers_valid,
        composite_valid=comp_valid,
    )
    checksums_valid = all([doc_valid, dob_valid, exp_valid, pers_valid, comp_valid])

    issuing_country = line1[2:5].replace("<", "")
    name_section = line1[5:44]
    if "<<" in name_section:
        raw_surname, raw_given = name_section.split("<<", 1)
    else:
        raw_surname, raw_given = name_section, ""

    parsed_surname = raw_surname.replace("<", " ").strip()
    parsed_given = raw_given.replace("<", " ").strip()
    parsed_doc_number = doc_field.replace("<", "")

    parse_error: str | None = None
    parsed_dob_iso = dob_raw
    parsed_exp_iso = exp_raw
    is_expired = False
    days_until_expiry: int | None = None

    try:
        dob_date = _parse_yymmdd(dob_raw, reference_date, is_expiry=False)
        parsed_dob_iso = dob_date.isoformat()
    except ValueError as exc:
        parse_error = f"Invalid MRZ birth date: {exc}"
        checksums_valid = False

    try:
        exp_date = _parse_yymmdd(exp_raw, reference_date, is_expiry=True)
        parsed_exp_iso = exp_date.isoformat()
        days_until_expiry = (exp_date - reference_date).days
        is_expired = days_until_expiry < 0
    except ValueError as exc:
        parse_error = f"Invalid MRZ expiry date: {exc}"
        checksums_valid = False

    return MRZResult(
        present=True,
        format="TD3",
        raw_lines=lines,
        checksums_valid=checksums_valid,
        check_digits=check_digits,
        parsed_fields={
            "issuing_country": issuing_country,
            "surname": parsed_surname,
            "given_names": parsed_given,
            "document_number": parsed_doc_number,
            "nationality": nationality,
            "birth_date": parsed_dob_iso,
            "sex": sex,
            "expiry_date": parsed_exp_iso,
        },
        is_expired=is_expired,
        days_until_expiry=days_until_expiry,
        parse_error=parse_error,
    )


def _parse_td1(lines: list[str], reference_date: date) -> MRZResult:
    line1, line2, line3 = lines[0], lines[1], lines[2]
    if len(line1) != 30 or len(line2) != 30 or len(line3) != 30:
        return MRZResult(
            present=True,
            format="TD1",
            raw_lines=lines,
            checksums_valid=False,
            parse_error="Expected 3x30 TD1 MRZ lines",
        )
    if not all(_VALID_MRZ_RE.match(ln) for ln in lines):
        return MRZResult(
            present=True,
            format="TD1",
            raw_lines=lines,
            checksums_valid=False,
            parse_error="TD1 MRZ contains invalid non-ICAO characters",
        )

    doc_field = line1[5:14]
    doc_cd = line1[14]
    opt1 = line1[15:30]
    dob_raw = line2[0:6]
    dob_cd = line2[6]
    sex = line2[7]
    exp_raw = line2[8:14]
    exp_cd = line2[14]
    nationality = line2[15:18].replace("<", "")
    opt2 = line2[18:29]
    composite_cd = line2[29]

    composite_payload = f"{doc_field}{doc_cd}{opt1}{dob_raw}{dob_cd}{exp_raw}{exp_cd}{opt2}"
    doc_valid = _check_digit_matches(doc_field, doc_cd)
    dob_valid = _check_digit_matches(dob_raw, dob_cd)
    exp_valid = _check_digit_matches(exp_raw, exp_cd)
    comp_valid = _check_digit_matches(composite_payload, composite_cd)

    check_digits = MRZCheckDigits(
        document_number_valid=doc_valid,
        birth_date_valid=dob_valid,
        expiry_date_valid=exp_valid,
        personal_number_valid=None,
        composite_valid=comp_valid,
    )
    checksums_valid = all([doc_valid, dob_valid, exp_valid, comp_valid])

    if "<<" in line3:
        raw_surname, raw_given = line3.split("<<", 1)
    else:
        raw_surname, raw_given = line3, ""

    parse_error: str | None = None
    parsed_dob_iso = dob_raw
    parsed_exp_iso = exp_raw
    is_expired = False
    days_until_expiry: int | None = None

    try:
        parsed_dob_iso = _parse_yymmdd(dob_raw, reference_date, is_expiry=False).isoformat()
    except ValueError as exc:
        parse_error = f"Invalid TD1 birth date: {exc}"
        checksums_valid = False

    try:
        exp_date = _parse_yymmdd(exp_raw, reference_date, is_expiry=True)
        parsed_exp_iso = exp_date.isoformat()
        days_until_expiry = (exp_date - reference_date).days
        is_expired = days_until_expiry < 0
    except ValueError as exc:
        parse_error = f"Invalid TD1 expiry date: {exc}"
        checksums_valid = False

    return MRZResult(
        present=True,
        format="TD1",
        raw_lines=lines,
        checksums_valid=checksums_valid,
        check_digits=check_digits,
        parsed_fields={
            "issuing_country": line1[2:5].replace("<", ""),
            "surname": raw_surname.replace("<", " ").strip(),
            "given_names": raw_given.replace("<", " ").strip(),
            "document_number": doc_field.replace("<", ""),
            "nationality": nationality,
            "birth_date": parsed_dob_iso,
            "sex": sex,
            "expiry_date": parsed_exp_iso,
        },
        is_expired=is_expired,
        days_until_expiry=days_until_expiry,
        parse_error=parse_error,
    )


def validate_mrz(submission: SubmissionPayload, reference_date: date) -> MRZResult:
    """Validate ICAO 9303 MRZ check digits, expiry, and submission field consistency."""
    lines = [ln.strip().upper() for ln in submission.mrz_lines if ln.strip()]
    if not lines:
        days_left = (submission.expiry_date - reference_date).days
        return MRZResult(
            present=False,
            format="UNKNOWN",
            raw_lines=[],
            checksums_valid=False,
            is_expired=days_left < 0,
            days_until_expiry=days_left,
            parse_error="No MRZ lines supplied for deterministic verification",
        )

    if len(lines) == 2:
        result = _parse_td3(lines, reference_date)
    elif len(lines) == 3:
        result = _parse_td1(lines, reference_date)
    else:
        return MRZResult(
            present=True,
            format="UNKNOWN",
            raw_lines=lines,
            checksums_valid=False,
            parse_error=f"Unsupported MRZ line count: {len(lines)}",
        )

    # Fallback expiry check against submission if MRZ date failed to parse
    if result.days_until_expiry is None:
        days_left = (submission.expiry_date - reference_date).days
        result.days_until_expiry = days_left
        result.is_expired = days_left < 0

    parsed = result.parsed_fields
    if parsed:
        expected_pairs: list[tuple[str, str, str, bool]] = [
            ("surname", submission.surname, parsed.get("surname", ""), True),
            ("given_names", submission.given_names, parsed.get("given_names", ""), True),
            (
                "document_number",
                submission.document_number,
                parsed.get("document_number", ""),
                True,
            ),
            ("nationality", submission.nationality, parsed.get("nationality", ""), True),
            (
                "birth_date",
                submission.birth_date.isoformat(),
                parsed.get("birth_date", ""),
                False,
            ),
            (
                "expiry_date",
                submission.expiry_date.isoformat(),
                parsed.get("expiry_date", ""),
                False,
            ),
        ]
        comparisons: list[MRZFieldComparison] = []
        mismatches: list[str] = []
        for field_name, sub_val, mrz_val, normalize in expected_pairs:
            if normalize:
                matches = _normalize_alpha(sub_val) == _normalize_alpha(mrz_val)
            else:
                matches = sub_val == mrz_val
            comparisons.append(
                MRZFieldComparison(
                    field_name=field_name,
                    submitted_value=sub_val,
                    mrz_value=mrz_val,
                    matches=matches,
                )
            )
            if not matches:
                mismatches.append(f"{field_name}: submitted={sub_val!r} vs mrz={mrz_val!r}")
        result.field_comparisons = comparisons
        result.mismatches = mismatches

    return result
