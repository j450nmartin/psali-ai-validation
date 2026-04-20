# PSALI AI Validation

LLM-assisted normalization and authoritative validation for PS/ALI-style
civic location data.

A production-minded proof-of-concept for integrating an LLM into PS/ALI / LIS / NENA-style location validation workflows. The core design
principle is that **deterministic validation and authoritative data are the
source of truth**; the LLM is used only to clean up messy inputs, interpret
ambiguity, and propose candidate normalizations. The LLM is never
authoritative.

## What it does  


Given a raw PS/ALI-style record, the service produces one of four explicit decisions:

- `accept` — clean record, authoritative match, no normalization required.
- `accept_with_normalization` — the LLM resolved the ambiguity and the
  normalized record validates against authoritative data.
- `needs_review` — partial validation, conflicting signals, or low LLM
  confidence. Route to a human operator.
- `reject` — hard deterministic failure or no authoritative match.

## Example

Input (ambiguous record):

    {
      "StreetName": "broadway",
      "StreetSuffix": "Av",
      "PostDir": "East",
      "CommunityName": "seattle"
    }

Normalized output:

    {
      "StreetName": "Broadway",
      "StreetSuffix": "AVE",
      "PostDir": "E",
      "CommunityName": "Seattle"
    }

Result:

    decision: accept_with_normalization

## Pipeline

```
Raw input
   -> Deterministic validation  (required / type / pattern / length / allowed values)
   -> Ambiguity detection       (flags only; does not change data)
   -> LLM normalization         (conditional, via provider abstraction)
   -> Authoritative validation  (GIS + MSAG, return matched/partial/no_match)
   -> Decision engine           (combines all signals into one decision)
   -> Structured response
```

Every request returns a structured `ValidationDecision` including the input
record, any normalized record, all intermediate results, and a human-readable
trace for audit.

## Project layout

```
psali-ai-validation/
  app/
    main.py                       FastAPI service; env-var provider wiring
    models.py                     Pydantic models for all inputs and outputs
    pipeline.py                   Orchestrates the full validation flow
    deterministic_validation.py   Required / type / pattern / allowed-value checks
    ambiguity_detector.py         Flag-only ambiguity detection (never mutates data)
    decision_engine.py            Pure decision engine (combines all signals)
    llm/
      provider.py                 LLMProvider ABC + LLMProviderError
      mock.py                     MockProvider — deterministic, offline
      ollama.py                   OllamaProvider — local Ollama HTTP API
      prompts.py                  Prompt builder and response schema hint
    authoritative/
      gis.py                      GISService ABC + MockGISService
      census_gis.py               CensusGISService — US Census Bureau geocoder
      msag.py                     MSAGService ABC, FileMSAGService,
                                  SQLiteMSAGService, MockMSAGService
  data/
    msag_wa_king_county.json      Bundled King County MSAG fixture (dev/test)
  scripts/
    import_msag.py                Imports MSAG flat file or JSON into SQLite
  tests/
    test_deterministic.py
    test_ambiguity.py
    test_mock_provider.py
    test_ollama_provider.py
    test_extract_json.py          Unit tests for LLM JSON extraction strategies
    test_census_gis.py
    test_decision.py
    test_pipeline.py              End-to-end tests covering all 4 decision paths
  examples/
    request_response_examples.md  Curl commands + full responses for all decisions
    sample_records.json
  docs/
    spec.md
    ollama-integration.md
    local-llm-setup.md
  pyproject.toml
  requirements.txt
```

## Quickstart

The default configuration uses mock providers for the LLM, GIS, and MSAG and
runs end-to-end with no external services or API keys.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Run the service
uvicorn app.main:app --reload

# Run the test suite
pytest -v
```

## API

### `GET /healthz`

Liveness probe. Returns the active provider for each layer:

```json
{
  "status": "ok",
  "llm_provider": "mock",
  "gis_provider": "mock-gis",
  "msag_provider": "mock-msag"
}
```

With real providers active:

```json
{
  "status": "ok",
  "llm_provider": "ollama",
  "gis_provider": "census-gis",
  "msag_provider": "sqlite-msag:msag_wa.db"
}
```

### `POST /validate`

Validate a single record. Body is a JSON `PSALIRecord`; response is a
`ValidationDecision`. See `examples/request_response_examples.md` for full
curl commands and responses for all four decision outcomes.

```bash
curl -X POST http://localhost:8000/validate \
  -H 'Content-Type: application/json' \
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

Produces `decision: accept_with_normalization` with a `normalized_record`
showing `StreetSuffix: "AVE"`, `PostDir: "E"`, and titlecased community /
street.

### `POST /validate/batch`

Same semantics, but takes `{"records": [...]}` and returns
`{"results": [...]}`.

## Security Note

This example service omits authentication, authorization, and endpoint access controls for simplicity.

In a production deployment, these concerns would typically be handled at the API gateway or service layer, along with rate limiting, auditing, and appropriate access controls.

## Input schema (PSALIRecord)

All fields are optional at the schema level so that deterministic validation
can report every issue rather than short-circuiting on the first missing
field. Required-field semantics live in `app/deterministic_validation.py`.

| Field | Notes |
| --- | --- |
| FunctionCode | One of `I`, `C`, `D`, `M` |
| NPA | 3 digits |
| CallingNr | 7-10 digits |
| HouseNumber | Digits only; alphabetic suffixes go in `HouseNumberSuffix` |
| HouseNumberSuffix | Up to 4 chars |
| PrefixDir / PostDir | `N`, `S`, `E`, `W`, `NE`, `NW`, `SE`, `SW` |
| StreetName | Up to 60 chars |
| StreetSuffix | Canonical USPS abbreviation (`ST`, `AVE`, `BLVD`, ...) |
| CommunityName | Up to 32 chars |
| State | 2-letter uppercase US code |
| ZipCode | 5 digits |
| ZipCodeSuffix | 4 digits |
| Location / CustomerName / Comments | Free text (with length caps) |

Required for authoritative validation: `FunctionCode`, `HouseNumber`,
`StreetName`, `CommunityName`, `State`, `ZipCode`. Missing any is a hard
`reject`.

## Environment variables

All provider selection and configuration is environment-variable driven; no
code changes are needed to switch between mock, real, and production backends.

| Variable | Default | Description |
| --- | --- | --- |
| `LLM_PROVIDER` | `mock` | `mock` or `ollama` |
| `OLLAMA_BASE_URL` | `http://localhost:11434` | Ollama API base URL |
| `OLLAMA_MODEL` | `llama3.1:8b` | Model name to request |
| `OLLAMA_TIMEOUT` | `30` | Request timeout in seconds |
| `GIS_PROVIDER` | `mock` | `mock` or `census` |
| `CENSUS_GIS_BASE_URL` | `https://geocoding.geo.census.gov` | Census API base URL |
| `CENSUS_GIS_BENCHMARK` | `Public_AR_Current` | Census geocoding benchmark |
| `CENSUS_GIS_TIMEOUT` | `15` | Request timeout in seconds |
| `MSAG_DATA_FILE` | `data/msag_wa_king_county.json` | Path to MSAG data file (see below) |

### Running with real providers

```bash
# Ollama LLM + Census GIS + SQLite MSAG
LLM_PROVIDER=ollama \
GIS_PROVIDER=census \
MSAG_DATA_FILE=data/msag_wa.db \
uvicorn app.main:app --reload
```

## MSAG data

The MSAG layer accepts three file formats, detected by extension:

| Extension | Format | Use case |
| --- | --- | --- |
| `.db` | SQLite database | **Recommended for production.** Queries on demand; supports multiple workers; enables live data updates. |
| `.json` | JSON fixture | Development and testing. One entry per street segment. |
| other | WA State fixed-width flat file | Loaded into memory at startup. Suitable for single-process deployments. |

### Building the SQLite database

Use `scripts/import_msag.py` to convert either a flat file or the JSON
fixture into a SQLite database:

```bash
# From the Washington State MSAG flat file (production)
python scripts/import_msag.py \
    --input  /path/to/msag_wa.dat \
    --output data/msag_wa.db

# Validate source file without writing (useful in CI)
python scripts/import_msag.py --input /path/to/msag_wa.dat --check

# From the bundled JSON fixture (development)
python scripts/import_msag.py \
    --input  data/msag_wa_king_county.json \
    --output data/msag_fixture.db
```

The database can be regenerated at any time. A MSAG data update is:
receive new flat file → re-run import script → restart workers.

### Flat file column layout

The Washington State MSAG flat file is fixed-width, 200 characters per record:

| Cols | Len | Field |
| --- | --- | --- |
| 0–1 | 2 | Pre-directional (`N `, `SW`, `  `) |
| 2–61 | 60 | Street name |
| 62–65 | 4 | Street suffix (`ST`, `AVE`, `RD`, …) |
| 66–67 | 2 | Post-directional |
| 68–77 | 10 | Low house number |
| 78–87 | 10 | High house number |
| 88–119 | 32 | MSAG community name |
| 120–121 | 2 | State |
| 122–126 | 5 | ESN (Emergency Service Number) |
| 172 | 1 | Parity (`E`=even, `O`=odd, `B`/`I`/`A`=both) |
| 191–198 | 8 | Record date (YYYYMMDD) |

### A note on the bundled fixture

True MSAG data is proprietary — maintained by each state's 911 authority and
distributed only under data-use agreements that prohibit redistribution.
`data/msag_wa_king_county.json` is a hand-curated stand-in covering King
County / Greater Seattle (50+ entries across Seattle, Bellevue, Redmond,
Kirkland, Renton, Shoreline, and Burien), derived from publicly available GIS
and USPS sources. It is sufficient to exercise all four decision paths and the
MSAG-community-vs-postal-community correction scenario that motivates the LLM
layer. A production deployment would point `MSAG_DATA_FILE` at the real dataset —
no code changes are required.

## Extending the system

### Adding a new LLM provider

An `OllamaProvider` is included and activated with `LLM_PROVIDER=ollama`. To
add another (e.g. Claude, GPT-4), implement `LLMProvider` from
`app/llm/provider.py` and register it in `app/main.py`:

```python
class AnthropicProvider(LLMProvider):
    name = "anthropic-claude"

    def normalize(self, record, ambiguity_flags):
        # 1. Build prompt from app.llm.prompts
        # 2. Call the Anthropic SDK
        # 3. Parse the JSON response into LLMResponse
        # 4. Raise LLMProviderError on any failure
        ...
```

The pipeline catches `LLMProviderError` and routes the record to
`needs_review` rather than failing silently.

### Adding a new GIS provider

`GISService` in `app/authoritative/gis.py` is an abstract base class. A
`CensusGISService` backed by the US Census Bureau Geocoding API is included
and activated with `GIS_PROVIDER=census`. Implement the ABC to integrate any
other authoritative GIS endpoint.

## Tests

```
tests/test_deterministic.py    Required fields, patterns, allowed values
tests/test_ambiguity.py        Suffix, directional, typo, ZIP/community mismatch, casing
tests/test_mock_provider.py    Full/partial normalization, unresolved flags → manual review
tests/test_ollama_provider.py  OllamaProvider happy path, connection errors, malformed output
tests/test_extract_json.py     _extract_json: raw JSON, fenced blocks, brace heuristic
tests/test_census_gis.py       CensusGISService match outcomes, API failure modes
tests/test_decision.py         All four decision paths with fabricated signals
tests/test_pipeline.py         End-to-end: accept, accept_with_normalization,
                               needs_review, reject + FastAPI smoke test
```

Run with `pytest -v` from the project root.

## Design notes

- **LLM is never authoritative.** Every record goes through deterministic
  validation and authoritative GIS/MSAG checks regardless of what the LLM
  says.
- **LLM is only called when needed.** Records with no ambiguity flags skip
  the LLM entirely, saving latency and API cost.
- **Strict response schema.** The LLM response is validated via Pydantic;
  malformed responses raise `LLMProviderError` and route to `needs_review`.
- **Conservative error handling.** GIS and LLM failures produce
  `needs_review`, not `reject` — a 911 system should never silently discard
  a record it cannot confidently validate.
- **Every decision is traceable.** `ValidationDecision.trace` records which
  stages ran and what they produced, which is essential for operator review
  and post-incident analysis.
- **All I/O is abstracted.** The pipeline never calls a concrete
  LLM/GIS/MSAG endpoint directly — it goes through `LLMProvider`,
  `GISService`, and `MSAGService` interfaces, making it straightforward to
  swap in real integrations, add retries, or insert a cache layer.
