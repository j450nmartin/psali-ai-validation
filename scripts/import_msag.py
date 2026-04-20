#!/usr/bin/env python3
"""Import an MSAG data file into a SQLite database.

Accepts either the Washington State fixed-width flat file format or the JSON
fixture used for development/testing. Auto-detects format by file extension.

Usage:
    python scripts/import_msag.py \\
        --input  /path/to/msag_wa.dat \\
        --output data/msag_wa.db

    python scripts/import_msag.py \\
        --input  data/msag_wa_king_county.json \\
        --output data/msag_fixture.db

The output database can then be used in place of the flat file:
    MSAG_DATA_FILE=data/msag_wa.db uvicorn app.main:app

Run with --check to validate the source file without writing anything.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
import time
from pathlib import Path

# ---------------------------------------------------------------------------
# Schema
# ---------------------------------------------------------------------------

_DDL = """
CREATE TABLE IF NOT EXISTS msag_entries (
    id           INTEGER PRIMARY KEY,
    community    TEXT    NOT NULL,
    state        TEXT    NOT NULL,
    street_name  TEXT    NOT NULL,
    suffix       TEXT    NOT NULL DEFAULT '',
    pre_dir      TEXT    NOT NULL DEFAULT '',
    post_dir     TEXT    NOT NULL DEFAULT '',
    low_address  INTEGER NOT NULL DEFAULT 0,
    high_address INTEGER NOT NULL DEFAULT 0,
    esn          TEXT    NOT NULL DEFAULT '',
    parity       TEXT    NOT NULL DEFAULT '',
    zip_code     TEXT    NOT NULL DEFAULT ''
);

CREATE INDEX IF NOT EXISTS idx_community_street
    ON msag_entries (UPPER(community), UPPER(street_name));
"""

_INSERT = """
INSERT INTO msag_entries
    (community, state, street_name, suffix, pre_dir, post_dir,
     low_address, high_address, esn, parity, zip_code)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""

# ---------------------------------------------------------------------------
# Fixed-width flat file column positions (0-indexed, end exclusive)
# ---------------------------------------------------------------------------
_COL_PRE_DIR     = (0,   2)
_COL_STREET_NAME = (2,   62)
_COL_SUFFIX      = (62,  66)
_COL_POST_DIR    = (66,  68)
_COL_LOW         = (68,  78)
_COL_HIGH        = (78,  88)
_COL_COMMUNITY   = (88,  120)
_COL_STATE       = (120, 122)
_COL_ESN         = (122, 127)
_COL_PARITY      = (172, 173)


def _col(line: str, bounds: tuple[int, int]) -> str:
    s, e = bounds
    return line[s:e].strip() if len(line) >= e else line[s:].strip()


# ---------------------------------------------------------------------------
# Parsers — both return an iterator of row tuples
# ---------------------------------------------------------------------------

def _parse_flat(path: Path):
    """Yield (community, state, street, suffix, pre, post, low, high, esn, parity, zip)."""
    skipped = 0
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line_num, raw in enumerate(fh, 1):
            line = raw.rstrip("\r\n")
            if not line or line.lstrip().startswith("#"):
                continue
            if len(line) < 122:
                skipped += 1
                continue
            street = _col(line, _COL_STREET_NAME)
            community = _col(line, _COL_COMMUNITY)
            state = _col(line, _COL_STATE)
            if not street or not community or not state:
                skipped += 1
                continue
            low_raw  = _col(line, _COL_LOW)
            high_raw = _col(line, _COL_HIGH)
            try:
                low  = int(low_raw)  if low_raw  else 0
                high = int(high_raw) if high_raw else 0
            except ValueError:
                skipped += 1
                continue
            yield (
                community, state, street,
                _col(line, _COL_SUFFIX),
                _col(line, _COL_PRE_DIR),
                _col(line, _COL_POST_DIR),
                low, high,
                _col(line, _COL_ESN),
                _col(line, _COL_PARITY),
                "",   # zip_code not in flat file
            )
    if skipped:
        print(f"  warning: skipped {skipped} unparseable lines", file=sys.stderr)


def _parse_json(path: Path):
    """Yield rows from the JSON fixture format."""
    with open(path, encoding="utf-8") as fh:
        raw = json.load(fh)
    entries = raw.get("entries")
    if not isinstance(entries, list):
        raise ValueError(f"{path}: missing top-level 'entries' list")
    required = {"community", "state", "zip_code", "street_name", "suffix"}
    for i, e in enumerate(entries):
        missing = required - e.keys()
        if missing:
            raise ValueError(f"{path}, entry {i}: missing fields {missing}")
        yield (
            e["community"], e["state"], e["street_name"],
            e["suffix"],
            e.get("pre_dir",  ""),
            e.get("post_dir", ""),
            0, 0, "", "",   # no ranges in JSON fixture
            e.get("zip_code", ""),
        )


# ---------------------------------------------------------------------------
# Main import logic
# ---------------------------------------------------------------------------

def _import(input_path: Path, output_path: Path, check_only: bool) -> int:
    is_json = input_path.suffix.lower() == ".json"
    parser  = _parse_json if is_json else _parse_flat
    fmt     = "JSON fixture" if is_json else "fixed-width flat file"

    print(f"Source : {input_path}  ({fmt})")
    if not check_only:
        print(f"Output : {output_path}")

    rows = list(parser(input_path))
    print(f"Records: {len(rows):,}")

    communities = len({r[0].upper() for r in rows})
    print(f"Communities: {communities}")

    if check_only:
        print("Check complete — no database written.")
        return 0

    t0 = time.monotonic()
    con = sqlite3.connect(str(output_path))
    try:
        con.executescript(_DDL)
        con.execute("DELETE FROM msag_entries")   # replace on re-import
        con.executemany(_INSERT, rows)
        con.commit()
    finally:
        con.close()
    elapsed = time.monotonic() - t0

    size_mb = output_path.stat().st_size / 1_048_576
    print(f"Imported {len(rows):,} rows in {elapsed:.2f}s → {output_path} ({size_mb:.1f} MB)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--input",  required=True,  type=Path, metavar="FILE",
                    help="MSAG flat file (.dat/.txt) or JSON fixture (.json)")
    ap.add_argument("--output", required=False, type=Path, metavar="FILE",
                    default=None,
                    help="Output SQLite database path (default: <input stem>.db)")
    ap.add_argument("--check",  action="store_true",
                    help="Validate source file without writing the database")
    args = ap.parse_args()

    if not args.input.exists():
        print(f"error: input file not found: {args.input}", file=sys.stderr)
        return 1

    output = args.output or args.input.with_suffix(".db")
    return _import(args.input, output, args.check)


if __name__ == "__main__":
    sys.exit(main())
