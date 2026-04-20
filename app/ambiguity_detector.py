"""Ambiguity detection.

We look at records that passed deterministic validation (or passed with
warnings) and decide whether LLM normalization is worth the cost. The output
is a list of flag strings and a boolean requires_ai_review.

Detections:
- non-standard street suffix (e.g., "Av" instead of "Ave")
- non-standard directionals (e.g., "North" instead of "N")
- likely community typos (Seatle -> Seattle)
- mixed free text in structured fields (digits in StreetName, etc.)
- ZIP/community mismatch against a small mock table
- casing anomalies (ALL CAPS, lowercase)
"""

from __future__ import annotations

import re
from typing import List

from .models import AmbiguityResult, PSALIRecord

# Canonical USPS-style suffix abbreviations we'll accept.
CANONICAL_SUFFIXES = {
    "ST", "AVE", "BLVD", "RD", "DR", "LN", "CT", "PL", "TER", "WAY",
    "PKWY", "HWY", "CIR", "TRL", "SQ", "PLZ",
}

# Common non-canonical variants that an LLM should be able to fix.
NONSTANDARD_SUFFIXES = {
    "AV", "AVEN", "AVENUE", "STREET", "STR", "BOULEVARD", "ROAD",
    "DRIVE", "LANE", "COURT", "PLACE", "TERRACE", "PARKWAY", "HIGHWAY",
    "CIRCLE", "TRAIL", "SQUARE", "PLAZA",
}

CANONICAL_DIRS = {"N", "S", "E", "W", "NE", "NW", "SE", "SW"}
NONSTANDARD_DIRS = {
    "NORTH", "SOUTH", "EAST", "WEST",
    "NORTHEAST", "NORTHWEST", "SOUTHEAST", "SOUTHWEST",
}

# Small set of community typos we know about. A real system would call the
# LLM or a fuzzy-match service - this exists so the mock works end-to-end
# without an API key.
KNOWN_COMMUNITY_TYPOS = {
    "SEATLE": "SEATTLE",
    "SEATTEL": "SEATTLE",
    "NEWYORK": "NEW YORK",
    "LOSANGELOS": "LOS ANGELES",
    "LOSANGELES": "LOS ANGELES",
    "SANFRANSISCO": "SAN FRANCISCO",
}

# Crude ZIP -> community mapping for mismatch detection. Real systems use
# USPS / GIS lookups; this keeps the POC self-contained.
ZIP_TO_COMMUNITY = {
    "98101": "SEATTLE",
    "98102": "SEATTLE",
    "98104": "SEATTLE",
    "10001": "NEW YORK",
    "10002": "NEW YORK",
    "90001": "LOS ANGELES",
    "94102": "SAN FRANCISCO",
    "02108": "BOSTON",
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


_NON_ALPHANUM = re.compile(r"[^A-Z0-9]")


def _norm(value: str | None) -> str:
    if not value:
        return ""
    return _NON_ALPHANUM.sub("", value.upper())


def _is_all_upper(value: str) -> bool:
    letters = [c for c in value if c.isalpha()]
    return bool(letters) and all(c.isupper() for c in letters)


def _is_all_lower(value: str) -> bool:
    letters = [c for c in value if c.isalpha()]
    return bool(letters) and all(c.islower() for c in letters)


# ---------------------------------------------------------------------------
# Detector
# ---------------------------------------------------------------------------


def detect(record: PSALIRecord) -> AmbiguityResult:
    flags: List[str] = []
    notes: List[str] = []

    # Street suffix
    if record.StreetSuffix:
        suffix_upper = record.StreetSuffix.upper().strip(". ")
        if suffix_upper not in CANONICAL_SUFFIXES:
            if suffix_upper in NONSTANDARD_SUFFIXES or len(suffix_upper) <= 5:
                flags.append("nonstandard_street_suffix")
                notes.append(
                    f"StreetSuffix='{record.StreetSuffix}' is not a canonical abbreviation"
                )

    # Directionals
    for field in ("PrefixDir", "PostDir"):
        value = getattr(record, field, None)
        if not value:
            continue
        value_upper = value.upper().strip()
        if value_upper not in CANONICAL_DIRS:
            if value_upper in NONSTANDARD_DIRS:
                flags.append("nonstandard_directional")
                notes.append(f"{field}='{value}' should be abbreviated")
            else:
                flags.append("unknown_directional")
                notes.append(f"{field}='{value}' is not a recognized directional")

    # Community typos
    if record.CommunityName:
        key = _norm(record.CommunityName)
        if key in KNOWN_COMMUNITY_TYPOS:
            flags.append("community_typo")
            notes.append(
                f"CommunityName='{record.CommunityName}' looks like a typo for "
                f"'{KNOWN_COMMUNITY_TYPOS[key]}'"
            )

    # Mixed free text in structured fields
    if record.StreetName:
        # StreetName shouldn't start with a house number
        if re.match(r"^\d+\s", record.StreetName):
            flags.append("mixed_content_street")
            notes.append("StreetName starts with a number - possible concatenated address")
        # StreetName shouldn't contain a comma followed by city/state
        if "," in record.StreetName:
            flags.append("mixed_content_street")
            notes.append("StreetName contains a comma - possibly concatenated with city/state")

    # ZIP / community mismatch
    if record.ZipCode and record.CommunityName:
        expected = ZIP_TO_COMMUNITY.get(record.ZipCode)
        community_norm = record.CommunityName.upper().strip()
        if expected and expected != community_norm:
            # Only flag as mismatch if the community isn't a known typo of the
            # expected value (that's a typo, not a mismatch).
            typo_target = KNOWN_COMMUNITY_TYPOS.get(_norm(record.CommunityName))
            if typo_target != expected:
                flags.append("zip_community_mismatch")
                notes.append(
                    f"ZIP {record.ZipCode} maps to '{expected}' but CommunityName "
                    f"is '{record.CommunityName}'"
                )

    # Casing anomalies on StreetName / CommunityName
    for field in ("StreetName", "CommunityName"):
        value = getattr(record, field, None)
        if not value:
            continue
        if _is_all_upper(value) and len(value) > 3:
            flags.append("casing_anomaly")
            notes.append(f"{field} is all uppercase")
        elif _is_all_lower(value) and len(value) > 3:
            flags.append("casing_anomaly")
            notes.append(f"{field} is all lowercase")

    # De-dupe flags while preserving order
    seen = set()
    unique_flags: List[str] = []
    for f in flags:
        if f not in seen:
            seen.add(f)
            unique_flags.append(f)

    requires_ai_review = bool(unique_flags)
    return AmbiguityResult(
        ambiguity_flags=unique_flags,
        requires_ai_review=requires_ai_review,
        notes=notes,
    )
