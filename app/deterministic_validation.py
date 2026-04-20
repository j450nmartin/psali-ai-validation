"""Deterministic validation for PS/ALI records.

Required-field, type, pattern, length, and allowed-value checks. These rules
are authoritative in the sense that any ERROR-severity issue causes an
immediate `reject` from the pipeline - the LLM never gets a say.
"""

from __future__ import annotations

import re
from typing import List

from .models import (
    DeterministicResult,
    PSALIRecord,
    Severity,
    ValidationIssue,
)

# ---------------------------------------------------------------------------
# Rules
# ---------------------------------------------------------------------------

ALLOWED_FUNCTION_CODES = {"I", "C", "D", "M"}

# A pragmatic allowlist - real PS/ALI would be configurable per-jurisdiction.
VALID_US_STATES = {
    "AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "FL", "GA", "HI", "ID",
    "IL", "IN", "IA", "KS", "KY", "LA", "ME", "MD", "MA", "MI", "MN", "MS",
    "MO", "MT", "NE", "NV", "NH", "NJ", "NM", "NY", "NC", "ND", "OH", "OK",
    "OR", "PA", "RI", "SC", "SD", "TN", "TX", "UT", "VT", "VA", "WA", "WV",
    "WI", "WY", "DC",
}

REQUIRED_FIELDS = [
    "FunctionCode",
    "HouseNumber",
    "StreetName",
    "CommunityName",
    "State",
    "ZipCode",
]

DIGITS_ONLY_FIELDS = [
    ("NPA", 3, 3),
    ("CallingNr", 7, 10),
    ("ZipCode", 5, 5),
    ("ZipCodeSuffix", 4, 4),
]

MAX_LENGTHS = {
    "StreetName": 60,
    "CommunityName": 32,
    "Location": 60,
    "CustomerName": 60,
    "Comments": 200,
    "HouseNumber": 10,
    "HouseNumberSuffix": 4,
}

DIGITS_RE = re.compile(r"^\d+$")
HOUSE_NUMBER_RE = re.compile(r"^\d+$")  # numeric house numbers only
STATE_RE = re.compile(r"^[A-Z]{2}$")


# ---------------------------------------------------------------------------
# Validator
# ---------------------------------------------------------------------------


def _blank(value) -> bool:
    return value is None or (isinstance(value, str) and value.strip() == "")


def validate(record: PSALIRecord) -> DeterministicResult:
    issues: List[ValidationIssue] = []

    # Required fields
    for field in REQUIRED_FIELDS:
        if _blank(getattr(record, field, None)):
            issues.append(
                ValidationIssue(
                    field=field,
                    code="required",
                    message=f"{field} is required",
                )
            )

    # FunctionCode allowed values
    if not _blank(record.FunctionCode) and record.FunctionCode not in ALLOWED_FUNCTION_CODES:
        issues.append(
            ValidationIssue(
                field="FunctionCode",
                code="allowed_values",
                message=f"FunctionCode must be one of {sorted(ALLOWED_FUNCTION_CODES)}",
            )
        )

    # Digits-only fields with length bounds
    for field, min_len, max_len in DIGITS_ONLY_FIELDS:
        value = getattr(record, field, None)
        if _blank(value):
            continue
        if not DIGITS_RE.match(value):
            issues.append(
                ValidationIssue(
                    field=field,
                    code="pattern",
                    message=f"{field} must contain digits only",
                )
            )
            continue
        if not (min_len <= len(value) <= max_len):
            msg = (
                f"{field} must be exactly {min_len} digits"
                if min_len == max_len
                else f"{field} must be {min_len}-{max_len} digits"
            )
            issues.append(
                ValidationIssue(field=field, code="length", message=msg)
            )

    # HouseNumber is conventionally numeric; alphabetic suffixes live in
    # HouseNumberSuffix ("123A" => HouseNumber=123, HouseNumberSuffix=A).
    if not _blank(record.HouseNumber) and not HOUSE_NUMBER_RE.match(record.HouseNumber):
        issues.append(
            ValidationIssue(
                field="HouseNumber",
                code="pattern",
                message="HouseNumber must be numeric; put letters in HouseNumberSuffix",
            )
        )

    # State must be 2-letter uppercase
    if not _blank(record.State):
        if not STATE_RE.match(record.State):
            issues.append(
                ValidationIssue(
                    field="State",
                    code="pattern",
                    message="State must be 2 uppercase letters",
                )
            )
        elif record.State not in VALID_US_STATES:
            issues.append(
                ValidationIssue(
                    field="State",
                    code="allowed_values",
                    message=f"Unknown US state code '{record.State}'",
                )
            )

    # Max length limits
    for field, limit in MAX_LENGTHS.items():
        value = getattr(record, field, None)
        if value is not None and len(value) > limit:
            issues.append(
                ValidationIssue(
                    field=field,
                    code="length",
                    message=f"{field} exceeds max length {limit}",
                )
            )

    # Directional fields: if present, only a small set of values is valid.
    valid_dirs = {"", "N", "S", "E", "W", "NE", "NW", "SE", "SW"}
    for field in ("PrefixDir", "PostDir"):
        value = getattr(record, field, None)
        if value is None:
            continue
        if value.upper() not in valid_dirs:
            # Not a hard error - directional variants like "North" happen
            # in real ingest streams. Flag as a warning so ambiguity
            # detection can pick it up without rejecting the record.
            issues.append(
                ValidationIssue(
                    field=field,
                    code="directional",
                    message=f"{field}='{value}' is not a standard directional",
                    severity=Severity.WARNING,
                )
            )

    passed = not any(i.severity == Severity.ERROR for i in issues)
    return DeterministicResult(passed=passed, issues=issues)
