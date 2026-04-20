from app.llm.mock import MockProvider
from app.models import Confidence, PSALIRecord


def test_mock_normalizes_suffix_and_directional():
    record = PSALIRecord(
        FunctionCode="I",
        HouseNumber="123",
        PrefixDir="North",
        StreetName="pine",
        StreetSuffix="Av",
        CommunityName="seatle",
        State="WA",
        ZipCode="98101",
    )
    resp = MockProvider().normalize(
        record,
        ["nonstandard_street_suffix", "nonstandard_directional", "community_typo", "casing_anomaly"],
    )
    assert resp.normalization_applied is True
    assert resp.normalized_record.StreetSuffix == "AVE"
    assert resp.normalized_record.PrefixDir == "N"
    assert resp.normalized_record.CommunityName.lower() == "seattle"
    assert resp.normalized_record.StreetName == "Pine"
    assert resp.confidence == Confidence.HIGH


def test_mock_no_flags_returns_high_confidence_no_change():
    record = PSALIRecord(
        FunctionCode="I",
        HouseNumber="123",
        StreetName="Pine",
        StreetSuffix="ST",
        CommunityName="Seattle",
        State="WA",
        ZipCode="98101",
    )
    resp = MockProvider().normalize(record, [])
    assert resp.normalization_applied is False
    assert resp.confidence == Confidence.HIGH
    assert resp.manual_review_recommended is False


def test_mock_unresolved_flags_trigger_manual_review():
    record = PSALIRecord(
        FunctionCode="I",
        HouseNumber="123",
        StreetName="Pine",
        StreetSuffix="ST",
        CommunityName="Boston",
        State="MA",
        ZipCode="98101",  # Seattle ZIP vs Boston community
    )
    resp = MockProvider().normalize(record, ["zip_community_mismatch"])
    # Mock can't resolve ZIP/community mismatch - should flag manual review
    assert resp.manual_review_recommended is True
    assert resp.confidence != Confidence.HIGH
