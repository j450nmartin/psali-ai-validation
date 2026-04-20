"""MSAG (Master Street Address Guide) service.

A real MSAG returns the authoritative canonical street+community combination
and is used by PSAPs to route 911 calls to the correct Emergency Service Zone
(ESZ) via an Emergency Service Number (ESN).

--- MSAG Community vs. Postal Community ---

A common source of PS/ALI data quality issues in King County is that the MSAG
community name does not always match the postal (USPS) community name on the
record. Examples:

  Postal community  │  MSAG community  │  Reason
  ──────────────────┼──────────────────┼─────────────────────────────────────
  Seattle           │  Shoreline       │  Shoreline incorporated in 1995;
                    │                  │  some legacy records still carry
                    │                  │  "Seattle" for ZIP 98133/98155
  Seattle           │  Burien          │  Burien incorporated 1993; ZIPs
                    │                  │  98148/98166 sometimes labelled
                    │                  │  "Seattle" on older mail
  Seattle           │  SeaTac          │  ZIP 98188 may say Seattle on mail
  ──────────────────┼──────────────────┼─────────────────────────────────────

--- Supported data formats ---

FileMSAGService auto-detects the format from the file extension:

  .json   Development / test fixture. One canonical entry per street segment.
          See data/msag_wa_king_county.json for the schema.

  other   Washington State MSAG fixed-width flat file. Each record is one
          address range segment. Field layout (0-indexed, all positions
          inclusive of start, exclusive of end):

          Cols   Len  Field
          ─────────────────────────────────────────────────────────────
          0–1     2   Pre-directional     (e.g. "N ", "SW", "  ")
          2–61   60   Street name         left-justified, space-padded
          62–65   4   Street suffix       (ST, AVE, RD, WAY, BLVD, …)
          66–67   2   Post-directional    (e.g. "NE", "  ")
          68–77  10   Low house number    left-justified
          78–87  10   High house number   left-justified
          88–119 32   MSAG community name left-justified, space-padded
          120–121 2   State               two-letter code
          122–126 5   ESN                 Emergency Service Number
          172     1   Parity              E=even, O=odd, B/I/A=both
          191–198 8   Record date         YYYYMMDD
          ─────────────────────────────────────────────────────────────
          Total record length: 200 characters + optional newline.

--- Data file ---

Set MSAG_DATA_FILE to the path of the MSAG data file. When unset, the bundled
King County JSON fixture is used (data/msag_wa_king_county.json).

--- Note on the bundled fixture ---

True MSAG data is proprietary — maintained by each state's 911 authority and
distributed only under data-use agreements that prohibit redistribution. The
JSON fixture is a hand-curated stand-in sufficient to exercise all four
pipeline decision paths. A production deployment points MSAG_DATA_FILE at the
real MSAG flat file; no code changes are required.
"""

from __future__ import annotations

import json
import logging
import sqlite3
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from ..models import MatchStatus, PSALIRecord

logger = logging.getLogger(__name__)

_DEFAULT_DATA_FILE = Path(__file__).parent.parent.parent / "data" / "msag_wa_king_county.json"

# ---------------------------------------------------------------------------
# Column layout for the Washington State MSAG fixed-width flat file.
# ---------------------------------------------------------------------------
_COL_PRE_DIR      = (0,   2)
_COL_STREET_NAME  = (2,   62)
_COL_SUFFIX       = (62,  66)
_COL_POST_DIR     = (66,  68)
_COL_LOW          = (68,  78)
_COL_HIGH         = (78,  88)
_COL_COMMUNITY    = (88,  120)
_COL_STATE        = (120, 122)
_COL_ESN          = (122, 127)
_COL_PARITY       = (172, 173)   # E / O / B / I / A
_COL_DATE         = (191, 199)


# ---------------------------------------------------------------------------
# Canonical entry — used for both formats; flat-file fields default to
# sentinel values when loading from JSON, and vice-versa.
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class _CanonicalEntry:
    community: str
    state: str
    street_name: str
    suffix: str
    pre_dir: str = ""
    post_dir: str = ""
    # JSON fixture fields (absent in flat file)
    zip_code: str = ""
    # Flat file fields (absent in JSON fixture)
    low_address: int = 0
    high_address: int = 0
    esn: str = ""
    parity: str = ""   # E=even  O=odd  B/I/A=both  ""=unknown


# ---------------------------------------------------------------------------
# Parity helpers
# ---------------------------------------------------------------------------

def _parity_ok(num: int, parity: str) -> bool:
    """Return True if num is compatible with the parity indicator."""
    p = parity.upper()
    if p in ("B", "I", "A", ""):
        return True
    if p == "E":
        return num % 2 == 0
    if p == "O":
        return num % 2 == 1
    return True   # unknown → accept


# ---------------------------------------------------------------------------
# Flat-file loader
# ---------------------------------------------------------------------------

def _parse_flat_line(line: str, line_num: int) -> Optional[_CanonicalEntry]:
    """Parse one record from a fixed-width MSAG flat file.

    Returns None for blank lines, comment lines (starting with #), and lines
    that are too short to contain the required fields.
    """
    stripped = line.rstrip("\r\n")
    if not stripped or stripped.lstrip().startswith("#"):
        return None
    if len(stripped) < _COL_STATE[1]:
        logger.debug("MSAG line %d too short (%d chars), skipping", line_num, len(stripped))
        return None

    def _col(bounds: Tuple[int, int]) -> str:
        s, e = bounds
        return stripped[s:e].strip() if len(stripped) >= e else stripped[s:].strip()

    street_name = _col(_COL_STREET_NAME)
    community   = _col(_COL_COMMUNITY)
    state       = _col(_COL_STATE)

    if not street_name or not community or not state:
        return None

    low_raw  = _col(_COL_LOW)
    high_raw = _col(_COL_HIGH)
    try:
        low  = int(low_raw)  if low_raw  else 0
        high = int(high_raw) if high_raw else 0
    except ValueError:
        logger.warning("MSAG line %d: non-numeric address range ('%s'–'%s'), skipping",
                       line_num, low_raw, high_raw)
        return None

    return _CanonicalEntry(
        community   = community,
        state       = state,
        street_name = street_name,
        suffix      = _col(_COL_SUFFIX),
        pre_dir     = _col(_COL_PRE_DIR),
        post_dir    = _col(_COL_POST_DIR),
        low_address = low,
        high_address= high,
        esn         = _col(_COL_ESN),
        parity      = _col(_COL_PARITY),
    )


def _load_flat_file(path: Path) -> List[_CanonicalEntry]:
    entries: List[_CanonicalEntry] = []
    skipped = 0
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line_num, line in enumerate(fh, 1):
            entry = _parse_flat_line(line, line_num)
            if entry:
                entries.append(entry)
            elif line.strip() and not line.strip().startswith("#"):
                skipped += 1
    if skipped:
        logger.warning("MSAG flat file %s: skipped %d unparseable lines", path.name, skipped)
    logger.info("Loaded %d MSAG entries from flat file %s", len(entries), path.name)
    return entries


# ---------------------------------------------------------------------------
# JSON fixture loader
# ---------------------------------------------------------------------------

def _load_json_file(path: Path) -> List[_CanonicalEntry]:
    with open(path, encoding="utf-8") as fh:
        raw = json.load(fh)

    entries_raw = raw.get("entries")
    if not isinstance(entries_raw, list):
        raise ValueError(f"MSAG JSON file {path} must have a top-level 'entries' list")

    required = {"community", "state", "zip_code", "street_name", "suffix"}
    entries: List[_CanonicalEntry] = []
    for i, item in enumerate(entries_raw):
        missing = required - item.keys()
        if missing:
            raise ValueError(f"MSAG JSON file {path}, entry {i}: missing fields {missing}")
        entries.append(
            _CanonicalEntry(
                community   = item["community"],
                state       = item["state"],
                street_name = item["street_name"],
                suffix      = item["suffix"],
                pre_dir     = item.get("pre_dir",  ""),
                post_dir    = item.get("post_dir", ""),
                zip_code    = item.get("zip_code", ""),
            )
        )

    logger.info("Loaded %d MSAG entries from JSON fixture %s", len(entries), path.name)
    return entries


# ---------------------------------------------------------------------------
# Shared index builder
# ---------------------------------------------------------------------------

def _build_index(
    entries: List[_CanonicalEntry],
) -> Dict[Tuple[str, str], List[_CanonicalEntry]]:
    index: Dict[Tuple[str, str], List[_CanonicalEntry]] = {}
    for e in entries:
        key = (e.community.upper(), e.street_name.upper())
        index.setdefault(key, []).append(e)
    return index


# ---------------------------------------------------------------------------
# Abstract base class
# ---------------------------------------------------------------------------

class MSAGService(ABC):
    @abstractmethod
    def check(
        self, record: PSALIRecord
    ) -> Tuple[MatchStatus, List[str], Optional[PSALIRecord]]:
        """Return (status, notes, optional canonical record)."""


# ---------------------------------------------------------------------------
# File-backed service (auto-detects JSON vs flat file)
# ---------------------------------------------------------------------------

class FileMSAGService(MSAGService):
    """MSAG service backed by a data file.

    Format is detected by file extension:
      .db    → SQLite database produced by scripts/import_msag.py (recommended
               for production — queries on demand, supports multiple workers)
      .json  → JSON fixture (see data/msag_wa_king_county.json for schema)
      other  → Washington State fixed-width flat file (loaded into memory)

    Point MSAG_DATA_FILE at any conforming file; no code changes are needed.
    """

    def __new__(cls, data_file: "Path | str" = _DEFAULT_DATA_FILE) -> "MSAGService":
        # Redirect .db files to the SQLite-backed implementation.
        path = Path(data_file)
        if path.suffix.lower() == ".db":
            instance = object.__new__(SQLiteMSAGService)
            return instance
        return object.__new__(cls)

    def __init__(self, data_file: "Path | str" = _DEFAULT_DATA_FILE) -> None:
        if isinstance(self, SQLiteMSAGService):
            return   # SQLiteMSAGService.__init__ handles its own setup
        self._path = Path(data_file)
        if self._path.suffix.lower() == ".json":
            self._entries = _load_json_file(self._path)
            self._has_ranges = False
        else:
            self._entries = _load_flat_file(self._path)
            self._has_ranges = True
        self._index = _build_index(self._entries)

    @property
    def name(self) -> str:
        return f"file-msag:{self._path.name}"

    # ------------------------------------------------------------------

    def check(
        self, record: PSALIRecord
    ) -> Tuple[MatchStatus, List[str], Optional[PSALIRecord]]:
        community = (record.CommunityName or "").upper()
        street    = (record.StreetName    or "").upper()

        if not community or not street:
            return MatchStatus.NO_MATCH, ["Missing community or street"], None

        candidates = self._index.get((community, street), [])
        if not candidates:
            community_known = any(e.community.upper() == community for e in self._entries)
            if community_known:
                return (
                    MatchStatus.PARTIAL_MATCH,
                    [f"Community '{record.CommunityName}' known but street not found in MSAG"],
                    None,
                )
            return (
                MatchStatus.NO_MATCH,
                [f"No MSAG entry for '{record.CommunityName}' / '{record.StreetName}'"],
                None,
            )

        if self._has_ranges:
            return self._check_flat(record, candidates)
        else:
            return self._check_json(record, candidates)

    # ------------------------------------------------------------------
    # Flat-file matching: filter by directional/suffix then house-number range
    # ------------------------------------------------------------------

    def _check_flat(
        self,
        record: PSALIRecord,
        candidates: List[_CanonicalEntry],
    ) -> Tuple[MatchStatus, List[str], Optional[PSALIRecord]]:

        def suffix_ok(c: _CanonicalEntry) -> bool:
            if not record.StreetSuffix or not c.suffix:
                return True
            return record.StreetSuffix.upper().strip(". ") == c.suffix.upper()

        def predir_ok(c: _CanonicalEntry) -> bool:
            if not record.PrefixDir or not c.pre_dir:
                return True
            return record.PrefixDir.upper() == c.pre_dir.upper()

        def postdir_ok(c: _CanonicalEntry) -> bool:
            if not record.PostDir or not c.post_dir:
                return True
            return record.PostDir.upper() == c.post_dir.upper()

        street_matches = [
            c for c in candidates if suffix_ok(c) and predir_ok(c) and postdir_ok(c)
        ]

        if not street_matches:
            return (
                MatchStatus.PARTIAL_MATCH,
                ["Street found in MSAG but directional or suffix does not match"],
                None,
            )

        # If the record has a house number, validate it against segment ranges.
        if record.HouseNumber and record.HouseNumber.isdigit():
            num = int(record.HouseNumber)
            range_matches = [
                c for c in street_matches
                if c.low_address <= num <= c.high_address and _parity_ok(num, c.parity)
            ]
            if not range_matches:
                # Build a representative range note from the first candidate.
                sample = street_matches[0]
                return (
                    MatchStatus.PARTIAL_MATCH,
                    [
                        f"HouseNumber {num} is outside MSAG range for this street",
                        f"Nearest segment: {sample.low_address}–{sample.high_address} "
                        f"(ESN {sample.esn})",
                    ],
                    None,
                )
            entry = range_matches[0]
        else:
            entry = street_matches[0]

        canonical = self._build_canonical(record, entry)
        notes = [
            f"Matched MSAG: {entry.pre_dir or ''} {entry.street_name} "
            f"{entry.suffix} {entry.post_dir or ''} "
            f"{entry.low_address}–{entry.high_address}, "
            f"{entry.community}, {entry.state} "
            f"(ESN {entry.esn})".replace("  ", " ").strip()
        ]
        return MatchStatus.MATCHED, notes, canonical

    # ------------------------------------------------------------------
    # JSON-fixture matching: ZIP-preference + suffix check
    # ------------------------------------------------------------------

    def _check_json(
        self,
        record: PSALIRecord,
        candidates: List[_CanonicalEntry],
    ) -> Tuple[MatchStatus, List[str], Optional[PSALIRecord]]:
        # Prefer the candidate whose ZIP matches the record's ZIP.
        entry = candidates[0]
        if record.ZipCode:
            for cand in candidates:
                if cand.zip_code == record.ZipCode:
                    entry = cand
                    break

        canonical = self._build_canonical(record, entry)
        notes: List[str] = []
        status = MatchStatus.MATCHED

        if record.State and record.State.upper() != entry.state:
            status = MatchStatus.PARTIAL_MATCH
            notes.append(f"State differs from MSAG canonical ({entry.state})")
        if record.ZipCode and entry.zip_code and record.ZipCode != entry.zip_code:
            status = MatchStatus.PARTIAL_MATCH
            notes.append(f"ZIP differs from MSAG canonical ({entry.zip_code})")
        if (
            record.StreetSuffix
            and entry.suffix
            and record.StreetSuffix.upper().strip(". ") != entry.suffix.upper()
        ):
            status = MatchStatus.PARTIAL_MATCH
            notes.append(f"Suffix differs from MSAG canonical ({entry.suffix})")

        if status == MatchStatus.MATCHED:
            notes.append(
                f"Matched MSAG canonical: {entry.pre_dir or ''} {entry.street_name} "
                f"{entry.suffix} {entry.post_dir or ''}, "
                f"{entry.community}, {entry.state} {entry.zip_code}".replace("  ", " ").strip()
            )

        return status, notes, canonical

    # ------------------------------------------------------------------

    @staticmethod
    def _build_canonical(record: PSALIRecord, entry: _CanonicalEntry) -> PSALIRecord:
        return PSALIRecord(
            **{
                **record.model_dump(),
                "StreetName":  entry.street_name,
                "StreetSuffix": entry.suffix   or None,
                "PrefixDir":   entry.pre_dir   or None,
                "PostDir":     entry.post_dir  or None,
                "CommunityName": entry.community,
                "State":       entry.state,
                **({"ZipCode": entry.zip_code} if entry.zip_code else {}),
            }
        )


# ---------------------------------------------------------------------------
# SQLite-backed service — queries on demand, suitable for production
# ---------------------------------------------------------------------------

class SQLiteMSAGService(FileMSAGService):
    """MSAG service backed by a SQLite database built by scripts/import_msag.py.

    Queries are executed on demand against the indexed database rather than
    loading all records into memory. This supports multiple concurrent workers
    pointing at the same database file, and allows live data updates without
    restarting the service (replace the .db file; connections re-open on the
    next request after the file changes).

    Use check_same_thread=False because FastAPI may call check() from different
    threads; all operations here are read-only so this is safe.
    """

    def __init__(self, data_file: "Path | str" = _DEFAULT_DATA_FILE) -> None:
        self._path = Path(data_file)
        self._conn = sqlite3.connect(
            str(self._path), check_same_thread=False
        )
        self._conn.row_factory = sqlite3.Row
        # Determine whether entries carry address ranges (flat-file import) or
        # ZIP codes (JSON fixture import) so the right matching strategy is used.
        row = self._conn.execute(
            "SELECT MAX(low_address), MAX(length(zip_code)) FROM msag_entries"
        ).fetchone()
        self._has_ranges = bool(row[0] and row[0] > 0)
        logger.info(
            "Opened MSAG SQLite database %s (has_ranges=%s)",
            self._path.name, self._has_ranges,
        )

    @property
    def name(self) -> str:
        return f"sqlite-msag:{self._path.name}"

    def _candidates(self, community: str, street: str) -> List[_CanonicalEntry]:
        rows = self._conn.execute(
            """SELECT community, state, street_name, suffix,
                      pre_dir, post_dir, low_address, high_address,
                      esn, parity, zip_code
               FROM   msag_entries
               WHERE  UPPER(community)   = ?
               AND    UPPER(street_name) = ?""",
            (community, street),
        ).fetchall()
        return [
            _CanonicalEntry(
                community    = r["community"],
                state        = r["state"],
                street_name  = r["street_name"],
                suffix       = r["suffix"]   or "",
                pre_dir      = r["pre_dir"]  or "",
                post_dir     = r["post_dir"] or "",
                low_address  = r["low_address"]  or 0,
                high_address = r["high_address"] or 0,
                esn          = r["esn"]      or "",
                parity       = r["parity"]   or "",
                zip_code     = r["zip_code"] or "",
            )
            for r in rows
        ]

    def _community_known(self, community: str) -> bool:
        row = self._conn.execute(
            "SELECT COUNT(*) FROM msag_entries WHERE UPPER(community) = ?",
            (community,),
        ).fetchone()
        return bool(row[0])

    def check(
        self, record: PSALIRecord
    ) -> Tuple[MatchStatus, List[str], Optional[PSALIRecord]]:
        community = (record.CommunityName or "").upper()
        street    = (record.StreetName    or "").upper()

        if not community or not street:
            return MatchStatus.NO_MATCH, ["Missing community or street"], None

        candidates = self._candidates(community, street)
        if not candidates:
            if self._community_known(community):
                return (
                    MatchStatus.PARTIAL_MATCH,
                    [f"Community '{record.CommunityName}' known but street not found in MSAG"],
                    None,
                )
            return (
                MatchStatus.NO_MATCH,
                [f"No MSAG entry for '{record.CommunityName}' / '{record.StreetName}'"],
                None,
            )

        if self._has_ranges:
            return self._check_flat(record, candidates)
        return self._check_json(record, candidates)


# ---------------------------------------------------------------------------
# Convenience alias — always loads the bundled King County fixture
# ---------------------------------------------------------------------------

class MockMSAGService(FileMSAGService):
    """Loads the bundled King County JSON fixture.

    Used by tests and the default (no env vars) pipeline so callers do not
    need to know the fixture path.
    """

    def __init__(self) -> None:
        super().__init__(_DEFAULT_DATA_FILE)

    @property
    def name(self) -> str:
        return "mock-msag"
