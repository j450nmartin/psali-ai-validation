"""End-to-end pipeline tests covering all four decision paths."""

from app.pipeline import ValidationPipeline
from app.models import Decision, PSALIRecord


def test_accept_clean_record():
    record = PSALIRecord(
        FunctionCode="I",
        NPA="206",
        CallingNr="5551234",
        HouseNumber="1500",
        StreetName="Pine",
        StreetSuffix="ST",
        CommunityName="Seattle",
        State="WA",
        ZipCode="98101",
    )
    result = ValidationPipeline().run(record)
    assert result.decision == Decision.ACCEPT
    assert result.deterministic.passed is True
    assert result.ambiguity.requires_ai_review is False


def test_accept_with_normalization():
    # Nonstandard suffix + long directional + casing issues that the mock
    # LLM can fully resolve; authoritative data will match the normalized
    # form.
    record = PSALIRecord(
        FunctionCode="I",
        HouseNumber="100",
        PrefixDir="",
        StreetName="broadway",
        StreetSuffix="Av",
        PostDir="East",
        CommunityName="seattle",
        State="WA",
        ZipCode="98102",
    )
    result = ValidationPipeline().run(record)
    assert result.decision == Decision.ACCEPT_WITH_NORMALIZATION
    assert result.normalized_record is not None
    assert result.normalized_record.StreetSuffix == "AVE"
    assert result.normalized_record.PostDir == "E"


def test_needs_review_partial_authoritative_match():
    # Street exists in the mock GIS/MSAG dataset but the house number is
    # outside the known range -> GIS partial match, MSAG matched, so the
    # decision engine should route to needs_review.
    record = PSALIRecord(
        FunctionCode="I",
        HouseNumber="99999",  # way outside range 1-2000
        StreetName="Pine",
        StreetSuffix="ST",
        CommunityName="Seattle",
        State="WA",
        ZipCode="98101",
    )
    result = ValidationPipeline().run(record)
    assert result.decision == Decision.NEEDS_REVIEW


def test_reject_deterministic_failure():
    record = PSALIRecord(
        FunctionCode="Z",  # invalid
        HouseNumber="123",
        StreetName="Pine",
        StreetSuffix="ST",
        CommunityName="Seattle",
        State="WA",
        ZipCode="98101",
    )
    result = ValidationPipeline().run(record)
    assert result.decision == Decision.REJECT
    assert any(
        i.field == "FunctionCode" for i in result.deterministic.hard_failures
    )


def test_reject_no_authoritative_match():
    # Street doesn't exist anywhere in the mock datasets.
    record = PSALIRecord(
        FunctionCode="I",
        HouseNumber="123",
        StreetName="Nonexistent",
        StreetSuffix="ST",
        CommunityName="Nowhere",
        State="WA",
        ZipCode="98101",
    )
    result = ValidationPipeline().run(record)
    assert result.decision == Decision.REJECT


def test_trace_is_populated():
    record = PSALIRecord(
        FunctionCode="I",
        HouseNumber="1500",
        StreetName="Pine",
        StreetSuffix="ST",
        CommunityName="Seattle",
        State="WA",
        ZipCode="98101",
    )
    result = ValidationPipeline().run(record)
    assert any("deterministic" in t for t in result.trace)
    assert any("authoritative" in t for t in result.trace)
    assert any("decision" in t for t in result.trace)


def test_api_endpoint_smoke():
    from fastapi.testclient import TestClient
    from app.main import app

    client = TestClient(app)

    # healthz
    r = client.get("/healthz")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"

    # validate
    r = client.post(
        "/validate",
        json={
            "FunctionCode": "I",
            "HouseNumber": "1500",
            "StreetName": "Pine",
            "StreetSuffix": "ST",
            "CommunityName": "Seattle",
            "State": "WA",
            "ZipCode": "98101",
        },
    )
    assert r.status_code == 200
    assert r.json()["decision"] == "accept"
