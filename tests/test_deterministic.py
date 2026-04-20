from app.deterministic_validation import validate
from app.models import PSALIRecord, Severity


def _base_record(**overrides):
    data = {
        "FunctionCode": "I",
        "NPA": "206",
        "CallingNr": "5551234",
        "HouseNumber": "123",
        "StreetName": "Pine",
        "StreetSuffix": "ST",
        "CommunityName": "Seattle",
        "State": "WA",
        "ZipCode": "98101",
    }
    data.update(overrides)
    return PSALIRecord(**data)


def test_valid_record_passes():
    result = validate(_base_record())
    assert result.passed is True
    assert result.hard_failures == []


def test_missing_required_fields_rejects():
    record = PSALIRecord(FunctionCode="I")  # most fields missing
    result = validate(record)
    assert result.passed is False
    missing = {i.field for i in result.hard_failures}
    assert {"HouseNumber", "StreetName", "CommunityName", "State", "ZipCode"} <= missing


def test_invalid_function_code_rejects():
    result = validate(_base_record(FunctionCode="X"))
    assert result.passed is False
    assert any(i.field == "FunctionCode" for i in result.hard_failures)


def test_non_digit_zip_rejects():
    result = validate(_base_record(ZipCode="9810A"))
    assert result.passed is False
    assert any(i.field == "ZipCode" for i in result.hard_failures)


def test_state_must_be_uppercase_two_letters():
    result = validate(_base_record(State="wa"))
    assert result.passed is False
    assert any(i.field == "State" for i in result.hard_failures)


def test_comments_max_length():
    result = validate(_base_record(Comments="x" * 201))
    assert result.passed is False
    assert any(i.field == "Comments" for i in result.hard_failures)


def test_nonstandard_directional_is_warning_not_error():
    result = validate(_base_record(PrefixDir="North"))
    # should still pass because PrefixDir problems are warnings
    assert result.passed is True
    assert any(
        i.field == "PrefixDir" and i.severity == Severity.WARNING for i in result.issues
    )


def test_alpha_house_number_rejects():
    result = validate(_base_record(HouseNumber="123A"))
    assert result.passed is False
    assert any(i.field == "HouseNumber" for i in result.hard_failures)
