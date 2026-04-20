"""FastAPI service exposing the validation pipeline.

Endpoints:
    GET  /healthz          - liveness probe
    POST /validate         - validate a single record
    POST /validate/batch   - validate a list of records

Run locally:
    uvicorn app.main:app --reload

Provider selection:
    Set LLM_PROVIDER=ollama to use a local Ollama instance.
    Set LLM_PROVIDER=mock (or leave unset) for the deterministic mock.

    Ollama options (when LLM_PROVIDER=ollama):
        OLLAMA_BASE_URL   default: http://localhost:11434
        OLLAMA_MODEL      default: llama3.1:8b
        OLLAMA_TIMEOUT    default: 30

    Set GIS_PROVIDER=census to use the US Census Bureau Geocoding API.
    Set GIS_PROVIDER=mock (or leave unset) for the built-in mock dataset.

    Census GIS options (when GIS_PROVIDER=census):
        CENSUS_GIS_BASE_URL    default: https://geocoding.geo.census.gov
        CENSUS_GIS_BENCHMARK   default: Public_AR_Current
        CENSUS_GIS_TIMEOUT     default: 15

    MSAG_DATA_FILE   Path to the MSAG data file. Detected by extension:
                       .db    SQLite database (recommended for production).
                              Build with: python scripts/import_msag.py
                                            --input  msag_wa.dat
                                            --output data/msag_wa.db
                       .json  JSON development fixture.
                       other  Fixed-width flat file (loaded into memory).
                     Defaults to data/msag_wa_king_county.json.
"""

from __future__ import annotations

import os
from typing import List

from fastapi import FastAPI
from pydantic import BaseModel

from .authoritative import CensusGISService, FileMSAGService, MockGISService
from .llm import MockProvider, OllamaProvider
from .pipeline import ValidationPipeline
from .models import PSALIRecord, ValidationDecision


def _build_pipeline() -> ValidationPipeline:
    # --- LLM provider ---
    llm_provider_name = os.environ.get("LLM_PROVIDER", "mock").lower()
    if llm_provider_name == "ollama":
        llm_provider = OllamaProvider(
            base_url=os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434"),
            model=os.environ.get("OLLAMA_MODEL", "llama3.1:8b"),
            timeout=int(os.environ.get("OLLAMA_TIMEOUT", "30")),
        )
    else:
        llm_provider = MockProvider()

    # --- GIS provider ---
    gis_provider_name = os.environ.get("GIS_PROVIDER", "mock").lower()
    if gis_provider_name == "census":
        gis_service = CensusGISService(
            base_url=os.environ.get(
                "CENSUS_GIS_BASE_URL", "https://geocoding.geo.census.gov"
            ),
            benchmark=os.environ.get("CENSUS_GIS_BENCHMARK", "Public_AR_Current"),
            timeout=int(os.environ.get("CENSUS_GIS_TIMEOUT", "15")),
        )
    else:
        gis_service = MockGISService()

    # --- MSAG provider ---
    # Always file-backed. MSAG_DATA_FILE selects the dataset; the bundled
    # King County fixture is the default. Point at real MSAG data in production.
    msag_data_file = os.environ.get("MSAG_DATA_FILE")
    msag_service = FileMSAGService(msag_data_file) if msag_data_file else FileMSAGService()

    return ValidationPipeline(
        llm_provider=llm_provider,
        gis_service=gis_service,
        msag_service=msag_service,
    )


app = FastAPI(
    title="psali-ai-validation",
    description=(
        "LLM-assisted normalization and authoritative validation for "
        "PS/ALI-style civic location data."
    ),
    version="0.1.0",
)

# One shared pipeline per process. Providers are selected via env vars.
pipeline = _build_pipeline()


class BatchRequest(BaseModel):
    records: List[PSALIRecord]


class BatchResponse(BaseModel):
    results: List[ValidationDecision]


@app.get("/healthz")
def healthz() -> dict:
    return {
        "status": "ok",
        "llm_provider": pipeline.llm.name,
        "gis_provider": pipeline.gis.name,
        "msag_provider": pipeline.msag.name,
    }


@app.post("/validate", response_model=ValidationDecision)
def validate(record: PSALIRecord) -> ValidationDecision:
    return pipeline.run(record)


@app.post("/validate/batch", response_model=BatchResponse)
def validate_batch(req: BatchRequest) -> BatchResponse:
    return BatchResponse(results=[pipeline.run(r) for r in req.records])
