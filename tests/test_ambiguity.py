from app.ambiguity_detector import detect
from app.models import PSALIRecord


def test_no_ambiguity_for_clean_record():
    record = PSALIRecord(
        FunctionCode="I",
        HouseNumber="123",
        StreetName="Pine",
        StreetSuffix="ST",
        CommunityName="Seattle",
        State="WA",
        ZipCode="98101",
    )
    result = detect(record)
    assert result.requires_ai_review is False
    assert result.ambiguity_flags == []


def test_nonstandard_suffix_flagged():
    record = PSALIRecord(
        FunctionCode="I",
        HouseNumber="123",
        StreetName="Pine",
        StreetSuffix="Av",
        CommunityName="Seattle",
        State="WA",
        ZipCode="98101",
    )
    result = detect(record)
    assert "nonstandard_street_suffix" in result.ambiguity_flags
    assert result.requires_ai_review is True


def test_community_typo_flagged():
    record = PSALIRecord(
        FunctionCode="I",
        HouseNumber="123",
        StreetName="Pine",
        StreetSuffix="ST",
        CommunityName="Seatle",
        State="WA",
        ZipCode="98101",
    )
    result = detect(record)
    assert "community_typo" in result.ambiguity_flags


def test_zip_community_mismatch_flagged():
    record = PSALIRecord(
        FunctionCode="I",
        HouseNumber="123",
        StreetName="Pine",
        StreetSuffix="ST",
        CommunityName="Boston",
        State="MA",
        ZipCode="98101",  # Seattle ZIP
    )
    result = detect(record)
    assert "zip_community_mismatch" in result.ambiguity_flags


def test_casing_anomaly_flagged():
    record = PSALIRecord(
        FunctionCode="I",
        HouseNumber="123",
        StreetName="PINE STREET ALLCAPS",
        StreetSuffix="ST",
        CommunityName="SEATTLE",
        State="WA",
        ZipCode="98101",
    )
    result = detect(record)
    assert "casing_anomaly" in result.ambiguity_flags


def test_mixed_content_in_street_flagged():
    record = PSALIRecord(
        FunctionCode="I",
        HouseNumber="123",
        StreetName="123 Pine St, Seattle",
        StreetSuffix="ST",
        CommunityName="Seattle",
        State="WA",
        ZipCode="98101",
    )
    result = detect(record)
    assert "mixed_content_street" in result.ambiguity_flags
