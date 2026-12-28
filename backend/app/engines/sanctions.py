"""Deterministic fuzzy sanctions & PEP screening against mock_opensanctions.csv."""

from __future__ import annotations

import csv
import re
import unicodedata
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path

from rapidfuzz import fuzz

from backend.app.schemas.kyc import SanctionsMatch, SanctionsResult, SubmissionPayload


@dataclass(frozen=True)
class WatchlistEntry:
    """Normalized watchlist record."""

    entity_id: str
    name: str
    aliases: tuple[str, ...]
    birth_date: str | None
    countries: tuple[str, ...]
    datasets: tuple[str, ...]
    sanction_reason: str
    risk_level: str


def normalize_person_name(name: str) -> str:
    """Normalize Unicode/punctuation into lowercase space-delimited tokens."""
    decomposed = unicodedata.normalize("NFKD", name)
    ascii_text = decomposed.encode("ascii", "ignore").decode("ascii").lower()
    return re.sub(r"[^a-z0-9]+", " ", ascii_text).strip()


@lru_cache(maxsize=8)
def load_watchlist(csv_path_str: str) -> tuple[WatchlistEntry, ...]:
    """Load and cache OpenSanctions-format CSV records."""
    path = Path(csv_path_str)
    entries: list[WatchlistEntry] = []
    with path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            aliases = tuple(
                a.strip() for a in (row.get("aliases") or "").split(";") if a.strip()
            )
            countries = tuple(
                c.strip().upper() for c in (row.get("countries") or "").split(";") if c.strip()
            )
            datasets = tuple(
                d.strip() for d in (row.get("datasets") or "").split(";") if d.strip()
            )
            dob = (row.get("birth_date") or "").strip() or None
            entries.append(
                WatchlistEntry(
                    entity_id=row["id"].strip(),
                    name=row["name"].strip(),
                    aliases=aliases,
                    birth_date=dob,
                    countries=countries,
                    datasets=datasets,
                    sanction_reason=row.get("sanction_reason", "").strip(),
                    risk_level=row.get("risk_level", "HIGH").strip(),
                )
            )
    return tuple(entries)


def _best_name_score(query_norm: str, entry: WatchlistEntry) -> tuple[float, str | None]:
    """Score query name against primary name and all aliases."""
    best_score = 0.0
    best_alias: str | None = None

    candidates = [(entry.name, None), *((alias, alias) for alias in entry.aliases)]
    for candidate_raw, alias_label in candidates:
        cand_norm = normalize_person_name(candidate_raw)
        if not cand_norm:
            continue
        token_sort = float(fuzz.token_sort_ratio(query_norm, cand_norm))
        seq_ratio = float(fuzz.ratio(query_norm, cand_norm))
        score = round(max(token_sort, (token_sort * 0.65) + (seq_ratio * 0.35)), 2)
        if score > best_score:
            best_score = score
            best_alias = alias_label

    return best_score, best_alias


def screen_sanctions(
    submission: SubmissionPayload,
    *,
    sanctions_csv_path: Path,
    high_threshold: float = 88.0,
    review_threshold: float = 75.0,
) -> SanctionsResult:
    """Screen applicant name, DOB, and country against synthetic watchlist."""
    entries = load_watchlist(str(sanctions_csv_path.resolve()))
    query_norm = normalize_person_name(submission.full_name)
    applicant_countries = {
        submission.issuing_country.upper(),
        submission.nationality.upper(),
    }

    matches: list[SanctionsMatch] = []
    confirmed_hit = False
    review_required = False
    highest_score = 0.0

    for entry in entries:
        score, matched_alias = _best_name_score(query_norm, entry)
        if score > highest_score:
            highest_score = score
        if score < review_threshold:
            continue

        dob_match: bool | None = None
        dob_conflict = False
        if entry.birth_date:
            try:
                entity_dob = date.fromisoformat(entry.birth_date)
                dob_match = entity_dob == submission.birth_date
                dob_conflict = abs(entity_dob.year - submission.birth_date.year) > 2
            except ValueError:
                dob_match = None

        country_match = bool(applicant_countries & set(entry.countries))

        if score >= high_threshold:
            if dob_conflict:
                classification = "NAME_COLLISION"
                review_required = True
            elif dob_match or country_match or score >= 95.0:
                classification = "CONFIRMED_HIT"
                confirmed_hit = True
            else:
                classification = "POSSIBLE_MATCH"
                review_required = True
        else:
            classification = "NAME_COLLISION" if dob_conflict else "POSSIBLE_MATCH"
            review_required = True

        matches.append(
            SanctionsMatch(
                entity_id=entry.entity_id,
                matched_name=entry.name,
                matched_alias=matched_alias,
                score=score,
                entity_birth_date=entry.birth_date,
                dob_match=dob_match,
                dob_conflict=dob_conflict,
                entity_countries=list(entry.countries),
                country_match=country_match,
                datasets=list(entry.datasets),
                risk_level=entry.risk_level,
                sanction_reason=entry.sanction_reason,
                classification=classification,
            )
        )

    matches.sort(key=lambda m: m.score, reverse=True)
    return SanctionsResult(
        screened_name=submission.full_name,
        highest_score=round(highest_score, 2),
        confirmed_hit=confirmed_hit,
        review_required=review_required,
        matches=matches,
    )
