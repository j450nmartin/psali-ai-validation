"""Unit tests for CensusGISService.

All HTTP calls are mocked — no network access required. Tests cover:

  1. Full match — Census returns a match, all fields align
  2. Partial match — Census returns a match, fields diverge
  3. No match — Census returns empty addressMatches
  4. Missing street — record has no StreetName, skips API call
  5. Connection failure — returns PARTIAL_MATCH (conservative)
  6. Timeout — returns PARTIAL_MATCH (conservative)
  7. HTTP error — returns PARTIAL_MATCH (conservative)
  8. Malformed response — returns PARTIAL_MATCH (conservative)
  9. House number range — in-range vs. out-of-range
 10. _build_street helper — correct query string construction
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import httpx
import pytest

from app.authoritative.census_gis import CensusGISService, _build_street
from app.models import MatchStatus, PSALIRecord


# ---------------------------------------------------------------------------
# Shared fixtures
# ---------------------------------------------------------------------------

def _make_service(**kwargs) -> CensusGISService:
    return CensusGISService(
        base_url="https://geocoding.geo.census.gov",
        benchmark="Public_AR_Current",
        timeout=15,
        **kwargs,
    )


def _record(**kwargs) -> PSALIRecord:
    defaults = dict(
        FunctionCode="I",
        HouseNumber="123",
        StreetName="Pine",
        StreetSuffix="ST",
        CommunityName="Seattle",
        State="WA",
        ZipCode="98101",
    )
    defaults.update(kwargs)
    return PSALIRecord(**defaults)


def _census_response(matches: list) -> MagicMock:
    """Build a mock httpx response wrapping the Census API envelope."""
    mock_resp = MagicMock()
    mock_resp.json.return_value = {"result": {"addressMatches": matches}}
    mock_resp.raise_for_status = MagicMock()
    return mock_resp


def _address_components(
    street="PINE",
    suffix="ST",
    predir="",
    postdir="",
    city="SEATTLE",
    state="WA",
    zip_code="98101",
    from_addr="1",
    to_addr="2000",
) -> dict:
    return {
        "streetName": street,
        "suffixType": suffix,
        "preDirection": predir,
        "suffixDirection": postdir,
        "city": city,
        "state": state,
        "zip": zip_code,
        "fromAddress": from_addr,
        "toAddress": to_addr,
    }


def _full_match_response() -> MagicMock:
    return _census_response([
        {
            "matchedAddress": "123 PINE ST, SEATTLE, WA, 98101",
            "addressComponents": _address_components(),
        }
    ])


# ---------------------------------------------------------------------------
# Match outcomes
# ---------------------------------------------------------------------------

class TestMatchOutcomes:
    def test_matched_when_all_fields_align(self):
        service = _make_service()
        record = _record()
        with patch("httpx.get", return_value=_full_match_response()):
            status, notes = service.check(record)
        assert status == MatchStatus.MATCHED
        assert any("123 PINE ST" in n for n in notes)

    def test_no_match_when_census_returns_empty(self):
        service = _make_service()
        record = _record()
        with patch("httpx.get", return_value=_census_response([])):
            status, notes = service.check(record)
        assert status == MatchStatus.NO_MATCH
        assert any("no match" in n.lower() for n in notes)

    def test_partial_match_when_suffix_differs(self):
        service = _make_service()
        record = _record(StreetSuffix="AVE")
        components = _address_components(suffix="ST")  # Census says ST, record says AVE
        resp = _census_response([{
            "matchedAddress": "123 PINE ST, SEATTLE, WA, 98101",
            "addressComponents": components,
        }])
        with patch("httpx.get", return_value=resp):
            status, notes = service.check(record)
        assert status == MatchStatus.PARTIAL_MATCH
        assert any("StreetSuffix" in n for n in notes)

    def test_partial_match_when_zip_differs(self):
        service = _make_service()
        record = _record(ZipCode="98199")
        components = _address_components(zip_code="98101")
        resp = _census_response([{
            "matchedAddress": "123 PINE ST, SEATTLE, WA, 98101",
            "addressComponents": components,
        }])
        with patch("httpx.get", return_value=resp):
            status, notes = service.check(record)
        assert status == MatchStatus.PARTIAL_MATCH
        assert any("ZipCode" in n for n in notes)

    def test_partial_match_when_community_differs(self):
        service = _make_service()
        record = _record(CommunityName="Bellevue")
        components = _address_components(city="SEATTLE")
        resp = _census_response([{
            "matchedAddress": "123 PINE ST, SEATTLE, WA, 98101",
            "addressComponents": components,
        }])
        with patch("httpx.get", return_value=resp):
            status, notes = service.check(record)
        assert status == MatchStatus.PARTIAL_MATCH
        assert any("CommunityName" in n for n in notes)

    def test_partial_match_when_state_differs(self):
        service = _make_service()
        record = _record(State="OR")
        components = _address_components(state="WA")
        resp = _census_response([{
            "matchedAddress": "123 PINE ST, SEATTLE, WA, 98101",
            "addressComponents": components,
        }])
        with patch("httpx.get", return_value=resp):
            status, notes = service.check(record)
        assert status == MatchStatus.PARTIAL_MATCH
        assert any("State" in n for n in notes)

    def test_partial_match_when_predir_differs(self):
        service = _make_service()
        record = _record(PrefixDir="S")
        components = _address_components(predir="N")
        resp = _census_response([{
            "matchedAddress": "123 N PINE ST, SEATTLE, WA, 98101",
            "addressComponents": components,
        }])
        with patch("httpx.get", return_value=resp):
            status, notes = service.check(record)
        assert status == MatchStatus.PARTIAL_MATCH
        assert any("PrefixDir" in n for n in notes)


# ---------------------------------------------------------------------------
# House number range
# ---------------------------------------------------------------------------

class TestHouseNumberRange:
    def test_matched_when_house_number_in_range(self):
        service = _make_service()
        record = _record(HouseNumber="500")
        components = _address_components(from_addr="100", to_addr="900")
        resp = _census_response([{
            "matchedAddress": "500 PINE ST, SEATTLE, WA, 98101",
            "addressComponents": components,
        }])
        with patch("httpx.get", return_value=resp):
            status, _ = service.check(record)
        assert status == MatchStatus.MATCHED

    def test_partial_match_when_house_number_out_of_range(self):
        service = _make_service()
        record = _record(HouseNumber="9999")
        components = _address_components(from_addr="1", to_addr="2000")
        resp = _census_response([{
            "matchedAddress": "9999 PINE ST, SEATTLE, WA, 98101",
            "addressComponents": components,
        }])
        with patch("httpx.get", return_value=resp):
            status, notes = service.check(record)
        assert status == MatchStatus.PARTIAL_MATCH
        assert any("HouseNumber" in n for n in notes)

    def test_range_check_skipped_for_non_numeric_house_number(self):
        service = _make_service()
        record = _record(HouseNumber="12A")  # non-digit
        components = _address_components(from_addr="1", to_addr="100")
        resp = _census_response([{
            "matchedAddress": "12A PINE ST, SEATTLE, WA, 98101",
            "addressComponents": components,
        }])
        with patch("httpx.get", return_value=resp):
            status, _ = service.check(record)
        # Can't check range, other fields match → MATCHED
        assert status == MatchStatus.MATCHED


# ---------------------------------------------------------------------------
# API failure handling (conservative: PARTIAL_MATCH, not NO_MATCH)
# ---------------------------------------------------------------------------

class TestAPIFailures:
    def test_connect_error_returns_partial_match(self):
        service = _make_service()
        with patch("httpx.get", side_effect=httpx.ConnectError("refused")):
            status, notes = service.check(_record())
        assert status == MatchStatus.PARTIAL_MATCH
        assert any("unreachable" in n.lower() for n in notes)

    def test_timeout_returns_partial_match(self):
        service = _make_service()
        with patch("httpx.get", side_effect=httpx.TimeoutException("timeout")):
            status, notes = service.check(_record())
        assert status == MatchStatus.PARTIAL_MATCH
        assert any("timed out" in n.lower() for n in notes)

    def test_http_error_returns_partial_match(self):
        service = _make_service()
        mock_resp = MagicMock()
        mock_resp.status_code = 503
        mock_resp.raise_for_status.side_effect = httpx.HTTPStatusError(
            message="Service Unavailable",
            request=MagicMock(),
            response=mock_resp,
        )
        with patch("httpx.get", return_value=mock_resp):
            status, notes = service.check(_record())
        assert status == MatchStatus.PARTIAL_MATCH
        assert any("503" in n for n in notes)

    def test_malformed_response_returns_partial_match(self):
        service = _make_service()
        mock_resp = MagicMock()
        mock_resp.raise_for_status = MagicMock()
        mock_resp.json.return_value = {"unexpected": "structure"}
        with patch("httpx.get", return_value=mock_resp):
            status, notes = service.check(_record())
        assert status == MatchStatus.PARTIAL_MATCH
        assert any("unexpected" in n.lower() for n in notes)


# ---------------------------------------------------------------------------
# Edge cases
# ---------------------------------------------------------------------------

class TestEdgeCases:
    def test_no_match_returned_when_street_name_missing(self):
        service = _make_service()
        record = _record(StreetName=None, HouseNumber=None)
        # Should not call the API at all
        with patch("httpx.get") as mock_get:
            status, notes = service.check(record)
        mock_get.assert_not_called()
        assert status == MatchStatus.NO_MATCH

    def test_correct_params_sent_to_census_api(self):
        service = _make_service()
        record = _record()
        with patch("httpx.get", return_value=_full_match_response()) as mock_get:
            service.check(record)
        call_kwargs = mock_get.call_args
        params = call_kwargs.kwargs.get("params") or call_kwargs.args[1]
        assert "Pine" in params["street"] or "123" in params["street"]
        assert params["benchmark"] == "Public_AR_Current"
        assert params["format"] == "json"
        assert params.get("state") == "WA"
        assert params.get("zip") == "98101"

    def test_provider_name(self):
        assert CensusGISService().name == "census-gis"

    def test_custom_base_url_used_in_request(self):
        service = CensusGISService(base_url="http://internal-gis:8080")
        with patch("httpx.get", return_value=_full_match_response()) as mock_get:
            service.check(_record())
        url = mock_get.call_args.args[0]
        assert "internal-gis:8080" in url


# ---------------------------------------------------------------------------
# _build_street helper
# ---------------------------------------------------------------------------

class TestBuildStreet:
    def test_basic_address(self):
        r = PSALIRecord(HouseNumber="123", StreetName="Pine", StreetSuffix="ST")
        assert _build_street(r) == "123 Pine ST"

    def test_with_prefix_dir(self):
        r = PSALIRecord(HouseNumber="100", PrefixDir="N", StreetName="Broadway")
        assert _build_street(r) == "100 N Broadway"

    def test_with_post_dir(self):
        r = PSALIRecord(HouseNumber="100", StreetName="Broadway", StreetSuffix="AVE", PostDir="E")
        assert _build_street(r) == "100 Broadway AVE E"

    def test_with_house_number_suffix(self):
        r = PSALIRecord(HouseNumber="100", HouseNumberSuffix="A", StreetName="Main", StreetSuffix="ST")
        assert _build_street(r) == "100 A Main ST"

    def test_missing_house_number(self):
        r = PSALIRecord(StreetName="Pine", StreetSuffix="ST")
        assert _build_street(r) == "Pine ST"

    def test_no_street_name_returns_empty(self):
        r = PSALIRecord(HouseNumber="123")
        assert _build_street(r) == "123"
