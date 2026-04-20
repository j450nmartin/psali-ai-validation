"""Pydantic schemas for PS/ALI AI validation.

These models define the structured inputs and outputs for the whole pipeline.
The LLM is only ever asked to produce data that fits `LLMResponse`; everything
else in the system is deterministic.
"""

from __future__ import annotations

from enum import Enum
from typing import List, Optional

from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# Input record
# ---------------------------------------------------------------------------


class PSALIRecord(BaseModel):
    """Raw PS/ALI-style civic location record.

    All fields are optional at the schema level so that we can run deterministic
    validation against them and report every issue, rather than failing on the
    first missing field. Required-field semantics live in `deterministic.py`.
    """

    FunctionCode: Optional[str] = None
    NPA: Optional[str] = None
    CallingNr: Optional[str] = None
    HouseNumber: Optional[str] = None
    HouseNumberSuffix: Optional[str] = None
    PrefixDir: Optional[str] = None
    StreetName: Optional[str] = None
    StreetSuffix: Optional[str] = None
    PostDir: Optional[str] = None
    CommunityName: Optional[str] = None
    State: Optional[str] = None
    ZipCode: Optional[str] = None
    ZipCodeSuffix: Optional[str] = None
    Location: Optional[str] = None
    CustomerName: Optional[str] = None
    Comments: Optional[str] = None

    model_config = {"extra": "ignore"}


# ---------------------------------------------------------------------------
# Enums and shared types
# ---------------------------------------------------------------------------


class Decision(str, Enum):
    ACCEPT = "accept"
    ACCEPT_WITH_NORMALIZATION = "accept_with_normalization"
    NEEDS_REVIEW = "needs_review"
    REJECT = "reject"


class Confidence(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class MatchStatus(str, Enum):
    MATCHED = "matched"
    PARTIAL_MATCH = "partial_match"
    NO_MATCH = "no_match"


class Severity(str, Enum):
    ERROR = "error"
    WARNING = "warning"


# ---------------------------------------------------------------------------
# Validation sub-results
# ---------------------------------------------------------------------------


class ValidationIssue(BaseModel):
    field: str
    code: str
    message: str
    severity: Severity = Severity.ERROR


class DeterministicResult(BaseModel):
    passed: bool
    issues: List[ValidationIssue] = Field(default_factory=list)

    @property
    def hard_failures(self) -> List[ValidationIssue]:
        return [i for i in self.issues if i.severity == Severity.ERROR]


class AmbiguityResult(BaseModel):
    ambiguity_flags: List[str] = Field(default_factory=list)
    requires_ai_review: bool = False
    notes: List[str] = Field(default_factory=list)


class LLMResponse(BaseModel):
    """Strictly-validated LLM output.

    Any provider (mock or real) MUST return data that parses into this shape.
    Anything that doesn't parse is treated as a provider failure and the
    pipeline falls back to `needs_review`.
    """

    normalized_record: PSALIRecord
    confidence: Confidence
    summary: str
    findings: List[str] = Field(default_factory=list)
    normalization_applied: bool = False
    manual_review_recommended: bool = False


class AuthoritativeResult(BaseModel):
    gis: MatchStatus
    msag: MatchStatus
    gis_notes: List[str] = Field(default_factory=list)
    msag_notes: List[str] = Field(default_factory=list)
    canonical_record: Optional[PSALIRecord] = None


# ---------------------------------------------------------------------------
# Final envelope returned by the pipeline / API
# ---------------------------------------------------------------------------


class ValidationDecision(BaseModel):
    decision: Decision
    reason: str
    input_record: PSALIRecord
    normalized_record: Optional[PSALIRecord] = None
    deterministic: DeterministicResult
    ambiguity: AmbiguityResult
    llm: Optional[LLMResponse] = None
    authoritative: Optional[AuthoritativeResult] = None
    trace: List[str] = Field(default_factory=list)
