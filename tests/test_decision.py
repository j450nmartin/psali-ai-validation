from app.decision_engine import decide
from app.models import (
    AmbiguityResult,
    AuthoritativeResult,
    Confidence,
    Decision,
    DeterministicResult,
    LLMResponse,
    MatchStatus,
    PSALIRecord,
    Severity,
    ValidationIssue,
)


def _passing_det():
    return DeterministicResult(passed=True, issues=[])


def _failing_det():
    return DeterministicResult(
        passed=False,
        issues=[
            ValidationIssue(
                field="ZipCode", code="pattern", message="bad",
                severity=Severity.ERROR,
            )
        ],
    )


def _amb(flags=None):
    return AmbiguityResult(
        ambiguity_flags=flags or [], requires_ai_review=bool(flags),
    )


def _auth(gis=MatchStatus.MATCHED, msag=MatchStatus.MATCHED):
    return AuthoritativeResult(gis=gis, msag=msag)


def _llm(applied=False, conf=Confidence.HIGH, review=False):
    return LLMResponse(
        normalized_record=PSALIRecord(),
        confidence=conf,
        summary="",
        findings=[],
        normalization_applied=applied,
        manual_review_recommended=review,
    )


def test_deterministic_fail_rejects():
    d, _ = decide(_failing_det(), _amb(), None, None)
    assert d == Decision.REJECT


def test_no_authoritative_match_rejects():
    d, _ = decide(
        _passing_det(),
        _amb(),
        None,
        _auth(gis=MatchStatus.NO_MATCH, msag=MatchStatus.NO_MATCH),
    )
    assert d == Decision.REJECT


def test_clean_match_accepts():
    d, _ = decide(_passing_det(), _amb(), None, _auth())
    assert d == Decision.ACCEPT


def test_normalization_applied_accept_with_normalization():
    d, _ = decide(
        _passing_det(),
        _amb(["nonstandard_street_suffix"]),
        _llm(applied=True, conf=Confidence.HIGH, review=False),
        _auth(),
    )
    assert d == Decision.ACCEPT_WITH_NORMALIZATION


def test_low_confidence_triggers_review():
    d, _ = decide(
        _passing_det(),
        _amb(["zip_community_mismatch"]),
        _llm(applied=True, conf=Confidence.LOW, review=True),
        _auth(gis=MatchStatus.PARTIAL_MATCH, msag=MatchStatus.MATCHED),
    )
    assert d == Decision.NEEDS_REVIEW


def test_partial_match_triggers_review():
    d, _ = decide(
        _passing_det(),
        _amb(),
        None,
        _auth(gis=MatchStatus.PARTIAL_MATCH, msag=MatchStatus.MATCHED),
    )
    assert d == Decision.NEEDS_REVIEW


def test_applied_but_llm_wants_review():
    d, _ = decide(
        _passing_det(),
        _amb(["casing_anomaly"]),
        _llm(applied=True, conf=Confidence.MEDIUM, review=True),
        _auth(),
    )
    assert d == Decision.NEEDS_REVIEW
