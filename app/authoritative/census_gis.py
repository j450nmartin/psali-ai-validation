"""US Census Bureau Geocoding API — GIS provider.

Validates a PS/ALI record by geocoding the address against the Census
Bureau's authoritative address database. No API key is required.

Endpoint:
    GET https://geocoding.geo.census.gov/geocoder/locations/address

Docs:
    https://geocoding.geo.census.gov/geocoder/Geocoding_Services_API.html

Environment variables:
    CENSUS_GIS_BASE_URL    Base URL  (default: https://geocoding.geo.census.gov)
    CENSUS_GIS_BENCHMARK   Benchmark (default: Public_AR_Current)
    CENSUS_GIS_TIMEOUT     Timeout in seconds (default: 15)

Match logic:
    MATCHED       — Census returned an address match and all key fields
                    (street, community, state, ZIP, house-number range) align
                    with the input record.
    PARTIAL_MATCH — Census returned a match but one or more fields differ
                    (suffix, directional, ZIP, house number out of range),
                    OR the Census API was unreachable (conservative fallback
                    so the decision engine routes to needs_review rather than
                    reject).
    NO_MATCH      — Census returned no address matches.
"""

from __future__ import annotations

import logging
from typing import List, Tuple

import httpx

from ..models import MatchStatus, PSALIRecord
from .gis import GISService

logger = logging.getLogger(__name__)


class CensusGISService(GISService):
    """GIS provider backed by the US Census Bureau Geocoding API."""

    name = "census-gis"

    def __init__(
        self,
        base_url: str = "https://geocoding.geo.census.gov",
        benchmark: str = "Public_AR_Current",
        timeout: int = 15,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.benchmark = benchmark
        self.timeout = timeout

    # ------------------------------------------------------------------

    def check(self, record: PSALIRecord) -> Tuple[MatchStatus, List[str]]:
        """Geocode the record and return a match status with notes.

        Never raises — API failures are returned as PARTIAL_MATCH so the
        pipeline can route the record to needs_review rather than crashing.
        """
        if not record.StreetName:
            return MatchStatus.NO_MATCH, ["Cannot geocode: street name is missing"]

        street = _build_street(record)

        params = {
            "street": street,
            "benchmark": self.benchmark,
            "format": "json",
        }
        if record.CommunityName:
            params["city"] = record.CommunityName
        if record.State:
            params["state"] = record.State
        if record.ZipCode:
            params["zip"] = record.ZipCode

        try:
            response = httpx.get(
                f"{self.base_url}/geocoder/locations/address",
                params=params,
                timeout=self.timeout,
            )
            response.raise_for_status()
        except httpx.ConnectError as exc:
            logger.warning("Census GIS connection failed: %s", exc)
            return MatchStatus.PARTIAL_MATCH, [
                f"Census Geocoder unreachable ({self.base_url}); "
                "address could not be validated"
            ]
        except httpx.TimeoutException as exc:
            logger.warning("Census GIS request timed out: %s", exc)
            return MatchStatus.PARTIAL_MATCH, [
                f"Census Geocoder timed out after {self.timeout}s; "
                "address could not be validated"
            ]
        except httpx.HTTPStatusError as exc:
            logger.warning("Census GIS HTTP error %s: %s", exc.response.status_code, exc)
            return MatchStatus.PARTIAL_MATCH, [
                f"Census Geocoder returned HTTP {exc.response.status_code}; "
                "address could not be validated"
            ]

        try:
            body = response.json()
            matches = body["result"]["addressMatches"]
        except Exception as exc:
            logger.warning("Census GIS unexpected response format: %s", exc)
            return MatchStatus.PARTIAL_MATCH, [
                "Census Geocoder returned an unexpected response format"
            ]

        if not matches:
            return MatchStatus.NO_MATCH, [
                f"Census Geocoder: no match for '{street}'"
                + (f", {record.CommunityName}" if record.CommunityName else "")
                + (f", {record.State}" if record.State else "")
            ]

        # Use the first (best) match the Census API returned.
        best = matches[0]
        matched_address = best.get("matchedAddress", "unknown")
        components = best.get("addressComponents", {})

        return _assess_match(record, matched_address, components)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _build_street(record: PSALIRecord) -> str:
    """Compose the street portion of the geocoding query."""
    parts = []
    if record.HouseNumber:
        parts.append(record.HouseNumber)
        if record.HouseNumberSuffix:
            parts.append(record.HouseNumberSuffix)
    if record.PrefixDir:
        parts.append(record.PrefixDir)
    if record.StreetName:
        parts.append(record.StreetName)
    if record.StreetSuffix:
        parts.append(record.StreetSuffix)
    if record.PostDir:
        parts.append(record.PostDir)
    return " ".join(parts)


def _assess_match(
    record: PSALIRecord,
    matched_address: str,
    components: dict,
) -> Tuple[MatchStatus, List[str]]:
    """Compare Census address components against the input record.

    Returns MATCHED when all present fields align, PARTIAL_MATCH when there
    are discrepancies worth flagging.
    """
    discrepancies: List[str] = []

    # Street name
    census_street = components.get("streetName", "").upper()
    input_street = (record.StreetName or "").upper()
    if census_street and input_street and census_street != input_street:
        discrepancies.append(
            f"StreetName: input='{record.StreetName}' census='{components['streetName']}'"
        )

    # Street suffix
    census_suffix = components.get("suffixType", "").upper()
    input_suffix = (record.StreetSuffix or "").upper().strip(". ")
    if census_suffix and input_suffix and census_suffix != input_suffix:
        discrepancies.append(
            f"StreetSuffix: input='{record.StreetSuffix}' census='{components['suffixType']}'"
        )

    # Prefix directional
    census_predir = components.get("preDirection", "").upper()
    input_predir = (record.PrefixDir or "").upper()
    if census_predir and input_predir and census_predir != input_predir:
        discrepancies.append(
            f"PrefixDir: input='{record.PrefixDir}' census='{components['preDirection']}'"
        )

    # Post directional (Census calls this suffixDirection)
    census_postdir = components.get("suffixDirection", "").upper()
    input_postdir = (record.PostDir or "").upper()
    if census_postdir and input_postdir and census_postdir != input_postdir:
        discrepancies.append(
            f"PostDir: input='{record.PostDir}' census='{components['suffixDirection']}'"
        )

    # Community / city
    census_city = components.get("city", "").upper()
    input_city = (record.CommunityName or "").upper()
    if census_city and input_city and census_city != input_city:
        discrepancies.append(
            f"CommunityName: input='{record.CommunityName}' census='{components['city']}'"
        )

    # State
    census_state = components.get("state", "").upper()
    input_state = (record.State or "").upper()
    if census_state and input_state and census_state != input_state:
        discrepancies.append(
            f"State: input='{record.State}' census='{components['state']}'"
        )

    # ZIP code
    census_zip = components.get("zip", "")
    input_zip = record.ZipCode or ""
    if census_zip and input_zip and census_zip != input_zip:
        discrepancies.append(
            f"ZipCode: input='{record.ZipCode}' census='{components['zip']}'"
        )

    # House number range
    if record.HouseNumber and record.HouseNumber.isdigit():
        try:
            num = int(record.HouseNumber)
            from_addr = int(components.get("fromAddress") or 0)
            to_addr = int(components.get("toAddress") or 0)
            if from_addr and to_addr and not (from_addr <= num <= to_addr):
                discrepancies.append(
                    f"HouseNumber {num} is outside Census range "
                    f"{from_addr}-{to_addr}"
                )
        except (ValueError, TypeError):
            pass  # Unparseable range; skip the check

    if discrepancies:
        return MatchStatus.PARTIAL_MATCH, [
            f"Census Geocoder matched '{matched_address}' with discrepancies:"
        ] + discrepancies

    return MatchStatus.MATCHED, [
        f"Census Geocoder matched: {matched_address}"
    ]
