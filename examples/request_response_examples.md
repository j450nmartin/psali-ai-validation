# Request / Response Examples

These examples demonstrate all four decision paths the pipeline can return.
Each uses the mock LLM and mock GIS/MSAG providers (the default when running
without environment variables set), so they are fully reproducible offline.

Start the service:

```bash
uvicorn app.main:app --reload
```

Or with real providers:

```bash
LLM_PROVIDER=ollama GIS_PROVIDER=census uvicorn app.main:app --reload
```

---

## 1. `accept` — Clean record, no normalization needed

A well-formed record where all fields pass deterministic validation, no
ambiguity is detected, and both GIS and MSAG return a full match.

```bash
curl -s -X POST http://localhost:8000/validate \
  -H "Content-Type: application/json" \
  -d '{
    "FunctionCode": "I",
    "NPA": "206",
    "CallingNr": "5551234",
    "HouseNumber": "1500",
    "StreetName": "Pine",
    "StreetSuffix": "ST",
    "CommunityName": "Seattle",
    "State": "WA",
    "ZipCode": "98101"
  }'
```

**Response:**

```json
{
  "decision": "accept",
  "reason": "Deterministic valid and authoritative matched",
  "input_record": {
    "FunctionCode": "I",
    "NPA": "206",
    "CallingNr": "5551234",
    "HouseNumber": "1500",
    "HouseNumberSuffix": null,
    "PrefixDir": null,
    "StreetName": "Pine",
    "StreetSuffix": "ST",
    "PostDir": null,
    "CommunityName": "Seattle",
    "State": "WA",
    "ZipCode": "98101",
    "ZipCodeSuffix": null,
    "Location": null,
    "CustomerName": null,
    "Comments": null
  },
  "normalized_record": null,
  "deterministic": {
    "passed": true,
    "issues": []
  },
  "ambiguity": {
    "ambiguity_flags": [],
    "requires_ai_review": false,
    "notes": []
  },
  "llm": null,
  "authoritative": {
    "gis": "matched",
    "msag": "matched",
    "gis_notes": ["Matched Pine ST in Seattle, WA 98101"],
    "msag_notes": ["Matched MSAG canonical: Pine ST, Seattle, WA 98101"],
    "canonical_record": {
      "FunctionCode": "I",
      "NPA": "206",
      "CallingNr": "5551234",
      "HouseNumber": "1500",
      "HouseNumberSuffix": null,
      "PrefixDir": null,
      "StreetName": "Pine",
      "StreetSuffix": "ST",
      "PostDir": null,
      "CommunityName": "Seattle",
      "State": "WA",
      "ZipCode": "98101",
      "ZipCodeSuffix": null,
      "Location": null,
      "CustomerName": null,
      "Comments": null
    }
  },
  "trace": [
    "deterministic: passed=True, issues=0",
    "ambiguity: flags=[], requires_ai_review=False",
    "authoritative: gis=matched, msag=matched",
    "decision: accept (Deterministic valid and authoritative matched)"
  ]
}
```

**What happened:** The record needed no changes. The LLM was not called.
GIS confirmed Pine ST at house number 1500 falls within the valid range
(1–1699) for ZIP 98101. MSAG confirmed the canonical entry matches.

---

## 2. `accept_with_normalization` — Ambiguous record resolved by LLM

Common data-entry issues: non-standard suffix (`Av`), long-form directional
(`East`), and lowercase community and street name. The LLM normalizes all of
them; the corrected record then passes authoritative validation.

```bash
curl -s -X POST http://localhost:8000/validate \
  -H "Content-Type: application/json" \
  -d '{
    "FunctionCode": "I",
    "HouseNumber": "100",
    "StreetName": "broadway",
    "StreetSuffix": "Av",
    "PostDir": "East",
    "CommunityName": "seattle",
    "State": "WA",
    "ZipCode": "98102"
  }'
```

**Response:**

```json
{
  "decision": "accept_with_normalization",
  "reason": "Normalization applied and authoritative validated",
  "input_record": {
    "FunctionCode": "I",
    "NPA": null,
    "CallingNr": null,
    "HouseNumber": "100",
    "HouseNumberSuffix": null,
    "PrefixDir": null,
    "StreetName": "broadway",
    "StreetSuffix": "Av",
    "PostDir": "East",
    "CommunityName": "seattle",
    "State": "WA",
    "ZipCode": "98102",
    "ZipCodeSuffix": null,
    "Location": null,
    "CustomerName": null,
    "Comments": null
  },
  "normalized_record": {
    "FunctionCode": "I",
    "NPA": null,
    "CallingNr": null,
    "HouseNumber": "100",
    "HouseNumberSuffix": null,
    "PrefixDir": null,
    "StreetName": "Broadway",
    "StreetSuffix": "AVE",
    "PostDir": "E",
    "CommunityName": "Seattle",
    "State": "WA",
    "ZipCode": "98102",
    "ZipCodeSuffix": null,
    "Location": null,
    "CustomerName": null,
    "Comments": null
  },
  "deterministic": {
    "passed": true,
    "issues": []
  },
  "ambiguity": {
    "ambiguity_flags": [
      "nonstandard_street_suffix",
      "nonstandard_directional",
      "casing_anomaly"
    ],
    "requires_ai_review": true,
    "notes": [
      "StreetSuffix 'Av' is not a canonical USPS abbreviation",
      "PostDir 'East' is a long-form directional",
      "CommunityName 'seattle' has unexpected casing"
    ]
  },
  "llm": {
    "normalized_record": {
      "FunctionCode": "I",
      "NPA": null,
      "CallingNr": null,
      "HouseNumber": "100",
      "HouseNumberSuffix": null,
      "PrefixDir": null,
      "StreetName": "Broadway",
      "StreetSuffix": "AVE",
      "PostDir": "E",
      "CommunityName": "Seattle",
      "State": "WA",
      "ZipCode": "98102",
      "ZipCodeSuffix": null,
      "Location": null,
      "CustomerName": null,
      "Comments": null
    },
    "confidence": "high",
    "summary": "All ambiguities resolved deterministically.",
    "findings": [
      "StreetSuffix: 'Av' -> 'AVE'",
      "PostDir: 'East' -> 'E'",
      "StreetName: case normalized",
      "CommunityName: case normalized"
    ],
    "normalization_applied": true,
    "manual_review_recommended": false
  },
  "authoritative": {
    "gis": "matched",
    "msag": "matched",
    "gis_notes": ["Matched Broadway AVE E in Seattle, WA 98102"],
    "msag_notes": ["Matched MSAG canonical: Broadway AVE E, Seattle, WA 98102"],
    "canonical_record": { "...": "same as normalized_record" }
  },
  "trace": [
    "deterministic: passed=True, issues=0",
    "ambiguity: flags=['nonstandard_street_suffix', 'nonstandard_directional', 'casing_anomaly'], requires_ai_review=True",
    "llm[mock]: confidence=high, applied=True",
    "authoritative: gis=matched, msag=matched",
    "decision: accept_with_normalization (Normalization applied and authoritative validated)"
  ]
}
```

**What happened:** Three ambiguity flags were raised. The mock LLM (or Ollama
in production) resolved all of them: `Av` → `AVE`, `East` → `E`, casing
corrected. The normalized record — `100 Broadway AVE E, Seattle, WA 98102` —
matched both GIS (house number 100 is within range 100–3599) and MSAG.

---

## 3. `needs_review` — Partial authoritative match

The record is well-formed and unambiguous, but the house number falls outside
the GIS-validated range for that street. The system cannot safely accept or
reject — it routes to manual review.

```bash
curl -s -X POST http://localhost:8000/validate \
  -H "Content-Type: application/json" \
  -d '{
    "FunctionCode": "I",
    "HouseNumber": "99999",
    "StreetName": "Pine",
    "StreetSuffix": "ST",
    "CommunityName": "Seattle",
    "State": "WA",
    "ZipCode": "98101"
  }'
```

**Response:**

```json
{
  "decision": "needs_review",
  "reason": "Conflicting signals: GIS=partial_match",
  "input_record": { "...": "as submitted" },
  "normalized_record": null,
  "deterministic": { "passed": true, "issues": [] },
  "ambiguity": { "ambiguity_flags": [], "requires_ai_review": false, "notes": [] },
  "llm": null,
  "authoritative": {
    "gis": "partial_match",
    "msag": "matched",
    "gis_notes": [
      "HouseNumber 99999 is outside range 1–1699 for this street"
    ],
    "msag_notes": ["Matched MSAG canonical: Pine ST, Seattle, WA 98101"],
    "canonical_record": { "...": "canonical Pine ST entry" }
  },
  "trace": [
    "deterministic: passed=True, issues=0",
    "ambiguity: flags=[], requires_ai_review=False",
    "authoritative: gis=partial_match, msag=matched",
    "decision: needs_review (Conflicting signals: GIS=partial_match)"
  ]
}
```

**What happened:** Pine ST exists and the MSAG entry matched cleanly, but GIS
flagged the house number as outside the valid block range for that street
segment. This could indicate a data entry error or a legitimate address in a
segment not covered by the mock dataset.

---

## 4a. `reject` — Deterministic validation failure

A record with an invalid `FunctionCode` and a malformed ZIP code is rejected
immediately before any authoritative lookup.

```bash
curl -s -X POST http://localhost:8000/validate \
  -H "Content-Type: application/json" \
  -d '{
    "FunctionCode": "Z",
    "HouseNumber": "123",
    "StreetName": "Pine",
    "StreetSuffix": "ST",
    "CommunityName": "Seattle",
    "State": "wa",
    "ZipCode": "9810A"
  }'
```

**Response:**

```json
{
  "decision": "reject",
  "reason": "Deterministic validation failed: FunctionCode, ZipCode",
  "input_record": { "...": "as submitted" },
  "normalized_record": null,
  "deterministic": {
    "passed": false,
    "issues": [
      {
        "field": "FunctionCode",
        "code": "invalid_value",
        "message": "FunctionCode must be one of: I, C, D, M",
        "severity": "error"
      },
      {
        "field": "ZipCode",
        "code": "invalid_format",
        "message": "ZipCode must contain digits only",
        "severity": "error"
      }
    ]
  },
  "ambiguity": { "ambiguity_flags": [], "requires_ai_review": false, "notes": [] },
  "llm": null,
  "authoritative": null,
  "trace": [
    "deterministic: passed=False, issues=2",
    "decision: reject (Deterministic validation failed: FunctionCode, ZipCode)"
  ]
}
```

**What happened:** Hard validation failures short-circuit the pipeline. No GIS
or MSAG lookup was performed, and the LLM was never called.

---

## 4b. `reject` — No authoritative match

The record passes all deterministic checks but refers to a street and
community that do not exist in either GIS or MSAG.

```bash
curl -s -X POST http://localhost:8000/validate \
  -H "Content-Type: application/json" \
  -d '{
    "FunctionCode": "I",
    "HouseNumber": "123",
    "StreetName": "Nonexistent",
    "StreetSuffix": "ST",
    "CommunityName": "Nowhere",
    "State": "WA",
    "ZipCode": "98101"
  }'
```

**Response:**

```json
{
  "decision": "reject",
  "reason": "No authoritative match (GIS and MSAG both no_match)",
  "input_record": { "...": "as submitted" },
  "normalized_record": null,
  "deterministic": { "passed": true, "issues": [] },
  "ambiguity": {
    "ambiguity_flags": ["zip_community_mismatch"],
    "requires_ai_review": true,
    "notes": ["ZIP 98101 is associated with Seattle, not Nowhere"]
  },
  "llm": {
    "confidence": "low",
    "summary": "Could not confidently resolve flagged ambiguities.",
    "normalization_applied": false,
    "manual_review_recommended": true
  },
  "authoritative": {
    "gis": "no_match",
    "msag": "no_match",
    "gis_notes": ["Street 'Nonexistent' not found in GIS for 'Nowhere'"],
    "msag_notes": ["No MSAG entry for 'Nowhere' / 'Nonexistent'"],
    "canonical_record": null
  },
  "trace": [
    "deterministic: passed=True, issues=0",
    "ambiguity: flags=['zip_community_mismatch'], requires_ai_review=True",
    "llm[mock]: confidence=low, applied=False",
    "authoritative: gis=no_match, msag=no_match",
    "decision: reject (No authoritative match (GIS and MSAG both no_match))"
  ]
}
```

**What happened:** The ZIP/community mismatch flag triggered LLM review, but
with an unrecognised community and street the mock LLM could not apply
normalization (confidence=low). Both authoritative systems returned no_match,
so the record is rejected.

---

## 5. MSAG community vs. postal community — a real-world scenario

This example demonstrates one of the most important use cases: a record where
the postal community name (`Seattle`) differs from the correct MSAG community
(`Shoreline`). Shoreline incorporated in 1995; legacy records and some data
entry systems still use "Seattle" for ZIP 98133.

With the mock LLM this won't auto-correct (the mock doesn't know the
Shoreline postal/MSAG mapping). With Ollama running and a capable model, the
LLM should recognize `ZIP 98133 → Shoreline, WA` and propose the correction.

```bash
curl -s -X POST http://localhost:8000/validate \
  -H "Content-Type: application/json" \
  -d '{
    "FunctionCode": "I",
    "HouseNumber": "14500",
    "StreetName": "Aurora",
    "StreetSuffix": "AVE",
    "PostDir": "N",
    "CommunityName": "Seattle",
    "State": "WA",
    "ZipCode": "98133"
  }'
```

**Expected outcome (mock providers):** `needs_review`
- GIS: `no_match` (Aurora AVE N in Seattle only covers 6000–9999; 98133 is
  the Shoreline segment 10000–16999, indexed under community=Shoreline)
- MSAG: `no_match` (no entry for Seattle / Aurora)
- Decision: `reject` → highlights that the record needs MSAG community
  correction

**Expected outcome (Ollama + Census):** `accept_with_normalization` (if the
model correctly infers CommunityName=Shoreline from ZIP 98133, and the Census
geocoder confirms the address).

This is the scenario that illustrates why combining LLM normalization with
authoritative validation matters — the LLM can propose the community name
correction, and the downstream MSAG/GIS check confirms whether the proposal
is valid before any accept decision is made.

---

## Batch validation

```bash
curl -s -X POST http://localhost:8000/validate/batch \
  -H "Content-Type: application/json" \
  -d '{
    "records": [
      {
        "FunctionCode": "I",
        "HouseNumber": "1500",
        "StreetName": "Pine",
        "StreetSuffix": "ST",
        "CommunityName": "Seattle",
        "State": "WA",
        "ZipCode": "98101"
      },
      {
        "FunctionCode": "I",
        "HouseNumber": "500",
        "StreetName": "Redmond",
        "StreetSuffix": "WAY",
        "CommunityName": "Redmond",
        "State": "WA",
        "ZipCode": "98052"
      }
    ]
  }'
```

Returns `{ "results": [ ... ] }` with a `ValidationDecision` object for each
record.

---

## Healthcheck

```bash
curl -s http://localhost:8000/healthz
```

```json
{
  "status": "ok",
  "llm_provider": "mock",
  "gis_provider": "mock-gis"
}
```

With real providers active:

```json
{
  "status": "ok",
  "llm_provider": "ollama",
  "gis_provider": "census-gis"
}
```
