"""Mock GIS service.

A real GIS integration would hit an authoritative service and return:
- whether the street exists in the jurisdiction
- whether the given house number falls within a valid range
- whether the suffix/directional combination is valid
- whether the ZIP aligns with the community polygon

For the POC we carry a dataset of Washington State (King County / Greater
Seattle) streets with realistic address ranges, drawn from publicly available
sources:
  - King County GIS Street Centerlines (gis-kingcounty.opendata.arcgis.com)
  - City of Seattle Open Data (data.seattle.gov)
  - USPS ZIP Code lookup

The dataset intentionally mirrors the MSAG fixture in msag.py so that
consistent, end-to-end decision paths can be demonstrated. House number ranges
reflect real-world values for each street segment; even/odd parity follows
standard Seattle grid conventions.

Returns one of: MATCHED, PARTIAL_MATCH, NO_MATCH.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Dict, List, Tuple

from ..models import MatchStatus, PSALIRecord


@dataclass(frozen=True)
class _StreetRecord:
    community: str
    state: str
    zip_code: str
    street_name: str
    suffix: str
    pre_dir: str
    post_dir: str
    low: int
    high: int
    even_odd: str   # "even", "odd", "both"


# ---------------------------------------------------------------------------
# Washington State — King County / Greater Seattle
#
# Address ranges are approximate based on publicly available GIS data.
# Directionals follow King County addressing conventions:
#   - Named E-W streets:  pre_dir (e.g. "E Pike St", "S Jackson St")
#   - Named N-S streets:  post_dir (e.g. "Aurora Ave N", "Rainier Ave S")
#   - Numbered streets:   pre_dir (e.g. "NE 45th St", "N 45th St")
#   - Numbered avenues:   post_dir (e.g. "15th Ave NE", "15th Ave NW")
# ---------------------------------------------------------------------------

_DATASET: List[_StreetRecord] = [

    # ---- Seattle — Downtown / Belltown (98101) ---------------------------
    _StreetRecord("Seattle", "WA", "98101", "Pine",        "ST",  "",   "",    1,   1699, "both"),
    _StreetRecord("Seattle", "WA", "98101", "Pike",        "ST",  "",   "",    1,   1699, "both"),
    _StreetRecord("Seattle", "WA", "98101", "1st",         "AVE", "",   "",    1,   1999, "both"),
    _StreetRecord("Seattle", "WA", "98101", "2nd",         "AVE", "",   "",    1,   1999, "both"),
    _StreetRecord("Seattle", "WA", "98101", "3rd",         "AVE", "",   "",    1,   1999, "both"),
    _StreetRecord("Seattle", "WA", "98101", "4th",         "AVE", "",   "",    1,   1999, "both"),
    _StreetRecord("Seattle", "WA", "98101", "5th",         "AVE", "",   "",    1,   1999, "both"),
    _StreetRecord("Seattle", "WA", "98101", "Union",       "ST",  "",   "",    100, 1699, "both"),
    _StreetRecord("Seattle", "WA", "98101", "University",  "ST",  "",   "",    100, 1699, "both"),
    _StreetRecord("Seattle", "WA", "98101", "Seneca",      "ST",  "",   "",    100, 1699, "both"),

    # ---- Seattle — First Hill (98104) ------------------------------------
    _StreetRecord("Seattle", "WA", "98104", "Madison",     "ST",  "",   "",    100, 1999, "both"),
    _StreetRecord("Seattle", "WA", "98104", "Marion",      "ST",  "",   "",    100, 1699, "both"),
    _StreetRecord("Seattle", "WA", "98104", "Spring",      "ST",  "",   "",    100, 1699, "both"),
    _StreetRecord("Seattle", "WA", "98104", "Jackson",     "ST",  "S",  "",    100, 2599, "both"),
    _StreetRecord("Seattle", "WA", "98104", "4th",         "AVE", "",   "S",   100, 2499, "both"),

    # ---- Seattle — Capitol Hill (98102 / 98112) --------------------------
    _StreetRecord("Seattle", "WA", "98102", "Broadway",    "AVE", "",   "E",   100, 3599, "both"),
    _StreetRecord("Seattle", "WA", "98102", "Pike",        "ST",  "E",  "",    100, 2099, "both"),
    _StreetRecord("Seattle", "WA", "98102", "Pine",        "ST",  "E",  "",    100, 2099, "both"),
    _StreetRecord("Seattle", "WA", "98112", "15th",        "AVE", "",   "E",   100, 2799, "both"),
    _StreetRecord("Seattle", "WA", "98112", "10th",        "AVE", "",   "E",   100, 2799, "both"),

    # ---- Seattle — Fremont / Wallingford (98103) -------------------------
    _StreetRecord("Seattle", "WA", "98103", "45th",        "ST",  "N",  "",    100, 8999, "both"),
    _StreetRecord("Seattle", "WA", "98103", "Aurora",      "AVE", "",   "N",   6000,9999, "both"),
    _StreetRecord("Seattle", "WA", "98103", "Fremont",     "AVE", "",   "N",   100, 5099, "both"),
    _StreetRecord("Seattle", "WA", "98103", "Stone",       "WAY", "",   "N",   100, 5099, "both"),

    # ---- Seattle — University District (98105) ---------------------------
    _StreetRecord("Seattle", "WA", "98105", "University",  "WAY", "",   "NE",  4000,5999, "both"),
    _StreetRecord("Seattle", "WA", "98105", "45th",        "ST",  "NE", "",    100, 9999, "both"),
    _StreetRecord("Seattle", "WA", "98105", "15th",        "AVE", "",   "NE",  3500,7999, "both"),
    _StreetRecord("Seattle", "WA", "98105", "Roosevelt",   "WAY", "",   "NE",  4000,7999, "both"),

    # ---- Seattle — Ballard (98107) ---------------------------------------
    _StreetRecord("Seattle", "WA", "98107", "Market",      "ST",  "NW", "",    100, 2899, "both"),
    _StreetRecord("Seattle", "WA", "98107", "15th",        "AVE", "",   "NW",  100, 5499, "both"),
    _StreetRecord("Seattle", "WA", "98107", "Leary",       "WAY", "",   "NW",  100, 1999, "both"),

    # ---- Seattle — Rainier Valley / South Seattle (98118) ---------------
    _StreetRecord("Seattle", "WA", "98118", "Rainier",     "AVE", "",   "S",   100, 9999, "both"),
    _StreetRecord("Seattle", "WA", "98118", "Alaska",      "ST",  "S",  "",    100, 4499, "both"),
    _StreetRecord("Seattle", "WA", "98118", "Graham",      "ST",  "S",  "",    100, 4499, "both"),

    # ---- Bellevue --------------------------------------------------------
    _StreetRecord("Bellevue", "WA", "98004", "Bellevue",   "WAY", "",   "NE",  100, 2499, "both"),
    _StreetRecord("Bellevue", "WA", "98004", "8th",        "ST",  "NE", "",    100, 11999,"both"),
    _StreetRecord("Bellevue", "WA", "98004", "Main",       "ST",  "",   "",    100, 1299, "both"),
    _StreetRecord("Bellevue", "WA", "98007", "116th",      "AVE", "",   "NE",  100, 4999, "both"),
    _StreetRecord("Bellevue", "WA", "98007", "148th",      "AVE", "",   "NE",  1000,18000,"both"),

    # ---- Redmond ---------------------------------------------------------
    _StreetRecord("Redmond",  "WA", "98052", "Redmond",    "WAY", "",   "",    100, 17999,"both"),
    _StreetRecord("Redmond",  "WA", "98052", "Cleveland",  "ST",  "",   "",    100, 1599, "both"),
    _StreetRecord("Redmond",  "WA", "98052", "148th",      "AVE", "",   "NE",  15000,22999,"both"),

    # ---- Kirkland --------------------------------------------------------
    _StreetRecord("Kirkland", "WA", "98033", "Central",    "WAY", "",   "",    100, 2999, "both"),
    _StreetRecord("Kirkland", "WA", "98033", "Market",     "ST",  "",   "",    100, 499,  "both"),
    _StreetRecord("Kirkland", "WA", "98033", "Lake Washington", "BLVD", "", "", 100, 1999,"both"),

    # ---- Renton ----------------------------------------------------------
    _StreetRecord("Renton",   "WA", "98057", "Rainier",    "AVE", "",   "N",   100, 2999, "both"),
    _StreetRecord("Renton",   "WA", "98057", "3rd",        "ST",  "S",  "",    100, 1499, "both"),
    _StreetRecord("Renton",   "WA", "98057", "Grady",      "WAY", "",   "SW",  100, 2999, "both"),

    # ---- Shoreline -------------------------------------------------------
    # MSAG community is SHORELINE. ZIP 98133/98155 postal city is sometimes
    # listed as "Seattle" on legacy records.
    _StreetRecord("Shoreline","WA", "98133", "Aurora",     "AVE", "",   "N",   10000,16999,"both"),
    _StreetRecord("Shoreline","WA", "98133", "15th",       "AVE", "",   "NE",  100, 17999,"both"),
    _StreetRecord("Shoreline","WA", "98155", "Bothell",    "WAY", "",   "NE",  100, 2999, "both"),

    # ---- Burien ----------------------------------------------------------
    _StreetRecord("Burien",   "WA", "98148", "1st",        "AVE", "",   "S",   100, 1999, "both"),
    _StreetRecord("Burien",   "WA", "98166", "152nd",      "ST",  "SW", "",    100, 2999, "both"),

    # ---- Non-Washington entries (retained for backward-compatibility) ----
    _StreetRecord("New York",      "NY", "10001", "Broadway", "",    "",  "",  1,   2500, "both"),
    _StreetRecord("New York",      "NY", "10001", "5th",      "AVE", "",  "",  1,   999,  "both"),
    _StreetRecord("Los Angeles",   "CA", "90001", "Main",     "ST",  "S", "",  1,   9999, "both"),
    _StreetRecord("San Francisco", "CA", "94102", "Market",   "ST",  "",  "",  1,   3000, "both"),
    _StreetRecord("Boston",        "MA", "02108", "Beacon",   "ST",  "",  "",  1,   500,  "both"),
]


# Lookup indexes: (community_upper, street_upper) -> list of records
_INDEX: Dict[Tuple[str, str], List[_StreetRecord]] = {}
for _r in _DATASET:
    _INDEX.setdefault((_r.community.upper(), _r.street_name.upper()), []).append(_r)


class GISService(ABC):
    @abstractmethod
    def check(self, record: PSALIRecord) -> Tuple[MatchStatus, List[str]]:
        """Return a match status and human-readable notes."""


class MockGISService(GISService):
    """Offline mock — enough to drive all four decision paths in tests."""

    name = "mock-gis"

    def check(self, record: PSALIRecord) -> Tuple[MatchStatus, List[str]]:
        notes: List[str] = []

        community = (record.CommunityName or "").upper()
        street = (record.StreetName or "").upper()

        if not community or not street:
            return MatchStatus.NO_MATCH, ["Missing community or street name"]

        candidates = _INDEX.get((community, street), [])
        if not candidates:
            return MatchStatus.NO_MATCH, [
                f"Street '{record.StreetName}' not found in GIS for "
                f"'{record.CommunityName}'"
            ]

        # Narrow by state / zip / suffix / directional
        best_status = MatchStatus.NO_MATCH
        for cand in candidates:
            issues: List[str] = []
            if record.State and record.State.upper() != cand.state:
                issues.append(
                    f"State '{record.State}' does not match GIS '{cand.state}'"
                )
            if record.ZipCode and cand.zip_code and record.ZipCode != cand.zip_code:
                issues.append(
                    f"ZipCode '{record.ZipCode}' does not match GIS '{cand.zip_code}'"
                )
            if (
                record.StreetSuffix
                and cand.suffix
                and record.StreetSuffix.upper().strip(". ") != cand.suffix
            ):
                issues.append(
                    f"StreetSuffix '{record.StreetSuffix}' does not match "
                    f"GIS '{cand.suffix}'"
                )
            if (
                record.PrefixDir
                and cand.pre_dir
                and record.PrefixDir.upper() != cand.pre_dir
            ):
                issues.append(
                    f"PrefixDir '{record.PrefixDir}' does not match "
                    f"GIS '{cand.pre_dir}'"
                )
            if (
                record.PostDir
                and cand.post_dir
                and record.PostDir.upper() != cand.post_dir
            ):
                issues.append(
                    f"PostDir '{record.PostDir}' does not match "
                    f"GIS '{cand.post_dir}'"
                )

            # House number range check
            in_range = True
            if record.HouseNumber and record.HouseNumber.isdigit():
                num = int(record.HouseNumber)
                if not (cand.low <= num <= cand.high):
                    in_range = False
                    issues.append(
                        f"HouseNumber {num} is outside range "
                        f"{cand.low}–{cand.high} for this street"
                    )

            if not issues and in_range:
                notes.append(
                    f"Matched {cand.pre_dir or ''} {cand.street_name} {cand.suffix or ''} "
                    f"{cand.post_dir or ''} in {cand.community}, {cand.state} {cand.zip_code}"
                    .replace("  ", " ").strip()
                )
                return MatchStatus.MATCHED, notes

            if best_status == MatchStatus.NO_MATCH:
                best_status = MatchStatus.PARTIAL_MATCH
                notes = issues

        return best_status, notes or ["No GIS record matched"]
