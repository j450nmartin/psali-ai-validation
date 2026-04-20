"""Deterministic mock LLM provider.

Runs end-to-end with no API key so the whole pipeline is testable. It applies
the same kinds of cleanups we'd ask a real LLM to perform:

- expand/abbreviate directionals to canonical two-letter codes
- collapse common non-canonical street suffix variants
- fix a short list of known community typos
- titlecase StreetName and CommunityName
- uppercase State

It reports confidence based on how aggressive the normalization had to be,
and recommends manual review when it couldn't resolve everything.
"""

from __future__ import annotations

from typing import Dict, List

from ..ambiguity_detector import KNOWN_COMMUNITY_TYPOS, NONSTANDARD_DIRS, CANONICAL_DIRS
from ..models import Confidence, LLMResponse, PSALIRecord
from .provider import LLMProvider

DIR_LONG_TO_SHORT: Dict[str, str] = {
    "NORTH": "N",
    "SOUTH": "S",
    "EAST": "E",
    "WEST": "W",
    "NORTHEAST": "NE",
    "NORTHWEST": "NW",
    "SOUTHEAST": "SE",
    "SOUTHWEST": "SW",
}

SUFFIX_CANONICALIZATION: Dict[str, str] = {
    "AV": "AVE",
    "AVEN": "AVE",
    "AVENUE": "AVE",
    "STREET": "ST",
    "STR": "ST",
    "BOULEVARD": "BLVD",
    "ROAD": "RD",
    "DRIVE": "DR",
    "LANE": "LN",
    "COURT": "CT",
    "PLACE": "PL",
    "TERRACE": "TER",
    "PARKWAY": "PKWY",
    "HIGHWAY": "HWY",
    "CIRCLE": "CIR",
    "TRAIL": "TRL",
    "SQUARE": "SQ",
    "PLAZA": "PLZ",
}


def _titlecase(value: str | None) -> str | None:
    if value is None:
        return None
    # Preserve existing correct casing when possible; only touch ALL-CAPS
    # or all-lowercase inputs. This makes the mock less destructive.
    if not value:
        return value
    letters = [c for c in value if c.isalpha()]
    if not letters:
        return value
    if all(c.isupper() for c in letters) or all(c.islower() for c in letters):
        return value.title()
    return value


class MockProvider(LLMProvider):
    """Deterministic, offline provider used for tests and POC runs."""

    name = "mock"

    def normalize(
        self,
        record: PSALIRecord,
        ambiguity_flags: List[str],
    ) -> LLMResponse:
        findings: List[str] = []
        data = record.model_dump()
        applied = False

        # Directionals
        for field in ("PrefixDir", "PostDir"):
            value = data.get(field)
            if not value:
                continue
            upper = value.upper().strip()
            if upper in DIR_LONG_TO_SHORT:
                new_val = DIR_LONG_TO_SHORT[upper]
                if new_val != value:
                    findings.append(f"{field}: '{value}' -> '{new_val}'")
                    data[field] = new_val
                    applied = True
            elif upper in CANONICAL_DIRS and upper != value:
                data[field] = upper
                applied = True

        # Street suffix
        if data.get("StreetSuffix"):
            key = data["StreetSuffix"].upper().strip(". ")
            canonical = SUFFIX_CANONICALIZATION.get(key)
            if canonical and canonical != data["StreetSuffix"]:
                findings.append(
                    f"StreetSuffix: '{data['StreetSuffix']}' -> '{canonical}'"
                )
                data["StreetSuffix"] = canonical
                applied = True

        # Community typos
        if data.get("CommunityName"):
            # Use the same normalization rule the detector uses
            import re as _re

            key = _re.sub(r"[^A-Z0-9]", "", data["CommunityName"].upper())
            corrected = KNOWN_COMMUNITY_TYPOS.get(key)
            if corrected and corrected.upper() != data["CommunityName"].upper():
                findings.append(
                    f"CommunityName: '{data['CommunityName']}' -> '{corrected.title()}'"
                )
                data["CommunityName"] = corrected.title()
                applied = True

        # Casing cleanup
        for field in ("StreetName", "CommunityName"):
            original = data.get(field)
            fixed = _titlecase(original)
            if original and fixed and fixed != original:
                findings.append(f"{field}: case normalized")
                data[field] = fixed
                applied = True

        # State - always uppercase if it looks like a 2-letter code
        state = data.get("State")
        if state and len(state) == 2 and state.upper() != state:
            findings.append(f"State: '{state}' -> '{state.upper()}'")
            data["State"] = state.upper()
            applied = True

        normalized = PSALIRecord(**data)

        # Confidence heuristic:
        # - no flags handled at all -> low, manual review
        # - all flags handled cleanly -> high
        # - some unresolved flags -> medium + manual review
        unresolved = [
            f
            for f in ambiguity_flags
            if f
            not in {
                "nonstandard_street_suffix",
                "nonstandard_directional",
                "community_typo",
                "casing_anomaly",
            }
        ]
        if not ambiguity_flags:
            confidence = Confidence.HIGH
            manual_review = False
            summary = "No ambiguities detected; record returned unchanged."
        elif not unresolved and applied:
            confidence = Confidence.HIGH
            manual_review = False
            summary = "All ambiguities resolved deterministically."
        elif applied:
            confidence = Confidence.MEDIUM
            manual_review = True
            summary = "Partial normalization applied; unresolved flags remain."
        else:
            confidence = Confidence.LOW
            manual_review = True
            summary = "Could not confidently resolve flagged ambiguities."

        return LLMResponse(
            normalized_record=normalized,
            confidence=confidence,
            summary=summary,
            findings=findings,
            normalization_applied=applied,
            manual_review_recommended=manual_review,
        )
