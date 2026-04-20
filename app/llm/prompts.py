"""Prompt builders for the LLM normalization step.

We intentionally produce a single structured prompt with:
- a fixed system instruction that forbids the LLM from making authoritative
  claims, and requires strict JSON output
- the raw record as JSON
- the list of ambiguity flags detected by the deterministic layer

The response schema is in schemas.LLMResponse. Any provider we plug in MUST
parse its output into that schema.
"""

from __future__ import annotations

import json
from typing import List

from ..models import PSALIRecord


SYSTEM_PROMPT = """\
You are a careful data-cleaning assistant for Public Safety ALI (Automatic
Location Identification) records. Your job is to propose a normalized version
of a record so that downstream authoritative systems (GIS, MSAG) can validate
it.

Rules:
1. You are NEVER authoritative. A downstream system will decide whether your
   normalization is accepted.
2. Only change a field if you have a clear reason. Prefer leaving data alone
   over guessing.
3. Use canonical USPS-style abbreviations for directionals and street
   suffixes (N, S, E, W, NE, NW, SE, SW; ST, AVE, BLVD, RD, DR, LN, CT,
   PL, TER, WAY, PKWY, HWY, CIR, TRL, SQ, PLZ).
4. Titlecase StreetName and CommunityName unless they are already correct.
5. Preserve original HouseNumber digits exactly. Do not invent digits.
6. Output MUST be strict JSON matching the provided schema. No prose.
"""


RESPONSE_SCHEMA_HINT = """\
{
  "normalized_record": {
    "FunctionCode": "...",
    "NPA": "...",
    "CallingNr": "...",
    "HouseNumber": "...",
    "HouseNumberSuffix": "...",
    "PrefixDir": "...",
    "StreetName": "...",
    "StreetSuffix": "...",
    "PostDir": "...",
    "CommunityName": "...",
    "State": "...",
    "ZipCode": "...",
    "ZipCodeSuffix": "...",
    "Location": "...",
    "CustomerName": "...",
    "Comments": "..."
  },
  "confidence": "low | medium | high",
  "summary": "<one-sentence explanation>",
  "findings": ["<short bullet>", "..."],
  "normalization_applied": true,
  "manual_review_recommended": false
}
"""


def build_user_prompt(record: PSALIRecord, ambiguity_flags: List[str]) -> str:
    payload = {
        "input_record": record.model_dump(),
        "ambiguity_flags": ambiguity_flags,
    }
    return (
        "Normalize this PS/ALI record. Respond with JSON only — no prose, "
        "no markdown, no code fences. Your entire response must be a single "
        "JSON object matching this schema exactly:\n\n"
        f"{RESPONSE_SCHEMA_HINT}\n\n"
        "Input:\n"
        f"{json.dumps(payload, indent=2)}"
    )
