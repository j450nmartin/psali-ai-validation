"""Decision engine.

Given the outputs of the deterministic, ambiguity, LLM, and authoritative
layers, produce a single operational decision:

- accept: deterministic valid, authoritative match, no normalization
- accept_with_normalization: ambiguity resolved, normalized record validates
- needs_review: partial validation, conflicting signals, low confidence
- reject: validation failure, no authoritative match

The engine is pure - it only reads the result objects. All side-effecting
work (calling the LLM, hitting GIS/MSAG) is done by the pipeline.
"""

from __future__ import annotations

from typing import Optional

from .models import (
    AmbiguityResult,
    AuthoritativeResult,
    Confidence,
    Decision,
    DeterministicResult,
    LLMResponse,
    MatchStatus,
)


def decide(
    deterministic: DeterministicResult,
    ambiguity: AmbiguityResult,
    llm: Optional[LLMResponse],
    authoritative: Optional[AuthoritativeResult],
) -> tuple[Decision, str]:
    # 1. Deterministic hard-failure => reject immediately.
    if not deterministic.passed:
        bad_fields = sorted({i.field for i in deterministic.hard_failures})
        return (
            Decision.REJECT,
            f"Deterministic validation failed: {', '.join(bad_fields)}",
        )

    # If we somehow got here with no authoritative result, we can't decide.
    if authoritative is None:
        return (
            Decision.NEEDS_REVIEW,
            "No authoritative validation result available",
        )

    gis = authoritative.gis
    msag = authoritative.msag

    # 2. Authoritative complete no-match on both => reject.
    if gis == MatchStatus.NO_MATCH and msag == MatchStatus.NO_MATCH:
        return (
            Decision.REJECT,
            "No authoritative match (GIS and MSAG both no_match)",
        )

    # 3. Both authoritative systems fully match.
    if gis == MatchStatus.MATCHED and msag == MatchStatus.MATCHED:
        if llm is None or not llm.normalization_applied:
            return (Decision.ACCEPT, "Deterministic valid and authoritative matched")

        if llm.confidence == Confidence.HIGH and not llm.manual_review_recommended:
            return (
                Decision.ACCEPT_WITH_NORMALIZATION,
                "Normalization applied and authoritative validated",
            )

        # Normalization applied but LLM itself wants review.
        return (
            Decision.NEEDS_REVIEW,
            "Normalization applied but LLM recommends manual review",
        )

    # 4. Partial matches / one-sided matches => needs_review.
    if MatchStatus.PARTIAL_MATCH in (gis, msag) or MatchStatus.MATCHED in (gis, msag):
        reasons = []
        if gis != MatchStatus.MATCHED:
            reasons.append(f"GIS={gis.value}")
        if msag != MatchStatus.MATCHED:
            reasons.append(f"MSAG={msag.value}")
        if llm and llm.confidence == Confidence.LOW:
            reasons.append("LLM confidence=low")
        if llm and llm.manual_review_recommended:
            reasons.append("LLM flagged for review")
        if ambiguity.requires_ai_review and not llm:
            reasons.append("ambiguity flagged but no LLM result available")
        return (
            Decision.NEEDS_REVIEW,
            "Conflicting signals: " + ", ".join(reasons) if reasons else "Conflicting signals",
        )

    # Safety net - shouldn't hit this, but don't silently accept.
    return (Decision.NEEDS_REVIEW, "Unhandled combination of signals")
