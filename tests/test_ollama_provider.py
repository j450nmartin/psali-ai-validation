"""Unit tests for OllamaProvider.

All HTTP calls are mocked via unittest.mock so these tests run offline with
no Ollama instance required. They verify:

  1. Happy path — valid response is parsed into LLMResponse
  2. Connection failure — raises LLMProviderError
  3. Timeout — raises LLMProviderError
  4. HTTP error status — raises LLMProviderError
  5. Missing 'response' field — raises LLMProviderError
  6. Invalid JSON in 'response' — raises LLMProviderError
  7. JSON that doesn't match LLMResponse schema — raises LLMProviderError
"""

from __future__ import annotations

import json
from unittest.mock import MagicMock, patch

import httpx
import pytest

from app.llm.ollama import OllamaProvider
from app.llm.provider import LLMProviderError
from app.models import Confidence, PSALIRecord


# ---------------------------------------------------------------------------
# Shared fixtures
# ---------------------------------------------------------------------------

CLEAN_RECORD = PSALIRecord(
    FunctionCode="I",
    HouseNumber="123",
    StreetName="Pine",
    StreetSuffix="ST",
    CommunityName="Seattle",
    State="WA",
    ZipCode="98101",
)

AMBIGUITY_FLAGS = ["nonstandard_street_suffix"]


def _make_provider() -> OllamaProvider:
    return OllamaProvider(
        base_url="http://localhost:11434",
        model="llama3.1:8b",
        timeout=30,
    )


def _ollama_envelope(llm_json: dict) -> dict:
    """Wrap an LLMResponse-shaped dict in the Ollama API response envelope."""
    return {"response": json.dumps(llm_json)}


VALID_LLM_PAYLOAD = {
    "normalized_record": {
        "FunctionCode": "I",
        "NPA": None,
        "CallingNr": None,
        "HouseNumber": "123",
        "HouseNumberSuffix": None,
        "PrefixDir": None,
        "StreetName": "Pine",
        "StreetSuffix": "ST",
        "PostDir": None,
        "CommunityName": "Seattle",
        "State": "WA",
        "ZipCode": "98101",
        "ZipCodeSuffix": None,
        "Location": None,
        "CustomerName": None,
        "Comments": None,
    },
    "confidence": "high",
    "summary": "No changes required.",
    "findings": [],
    "normalization_applied": False,
    "manual_review_recommended": False,
}


# ---------------------------------------------------------------------------
# Helper: build a mock httpx response
# ---------------------------------------------------------------------------

def _mock_http_response(payload: dict, status_code: int = 200) -> MagicMock:
    mock_resp = MagicMock()
    mock_resp.status_code = status_code
    mock_resp.json.return_value = payload
    mock_resp.raise_for_status = MagicMock()
    if status_code >= 400:
        mock_resp.raise_for_status.side_effect = httpx.HTTPStatusError(
            message=f"HTTP {status_code}",
            request=MagicMock(),
            response=mock_resp,
        )
    return mock_resp


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

class TestOllamaProviderHappyPath:
    def test_returns_llm_response_on_success(self):
        provider = _make_provider()
        mock_resp = _mock_http_response(_ollama_envelope(VALID_LLM_PAYLOAD))

        with patch("httpx.post", return_value=mock_resp) as mock_post:
            result = provider.normalize(CLEAN_RECORD, AMBIGUITY_FLAGS)

        assert result.confidence == Confidence.HIGH
        assert result.normalization_applied is False
        assert result.manual_review_recommended is False
        assert result.normalized_record.StreetSuffix == "ST"

    def test_correct_request_payload_sent(self):
        provider = _make_provider()
        mock_resp = _mock_http_response(_ollama_envelope(VALID_LLM_PAYLOAD))

        with patch("httpx.post", return_value=mock_resp) as mock_post:
            provider.normalize(CLEAN_RECORD, AMBIGUITY_FLAGS)

        call_kwargs = mock_post.call_args
        url = call_kwargs.args[0] if call_kwargs.args else call_kwargs.kwargs.get("url")
        sent_json = call_kwargs.kwargs.get("json") or call_kwargs.args[1]

        assert "api/generate" in url
        assert sent_json["model"] == "llama3.1:8b"
        assert sent_json["stream"] is False
        assert isinstance(sent_json["prompt"], str)
        assert len(sent_json["prompt"]) > 0

    def test_normalization_applied_propagated(self):
        payload = dict(VALID_LLM_PAYLOAD)
        payload = {**VALID_LLM_PAYLOAD, "normalization_applied": True, "confidence": "medium"}
        provider = _make_provider()
        mock_resp = _mock_http_response(_ollama_envelope(payload))

        with patch("httpx.post", return_value=mock_resp):
            result = provider.normalize(CLEAN_RECORD, AMBIGUITY_FLAGS)

        assert result.normalization_applied is True
        assert result.confidence == Confidence.MEDIUM


class TestOllamaProviderConnectionErrors:
    def test_connect_error_raises_provider_error(self):
        provider = _make_provider()

        with patch("httpx.post", side_effect=httpx.ConnectError("refused")):
            with pytest.raises(LLMProviderError, match="connection failed"):
                provider.normalize(CLEAN_RECORD, AMBIGUITY_FLAGS)

    def test_timeout_raises_provider_error(self):
        provider = _make_provider()

        with patch("httpx.post", side_effect=httpx.TimeoutException("timed out")):
            with pytest.raises(LLMProviderError, match="timed out"):
                provider.normalize(CLEAN_RECORD, AMBIGUITY_FLAGS)

    def test_http_error_status_raises_provider_error(self):
        provider = _make_provider()
        mock_resp = _mock_http_response({}, status_code=503)

        with patch("httpx.post", return_value=mock_resp):
            with pytest.raises(LLMProviderError, match="HTTP 503"):
                provider.normalize(CLEAN_RECORD, AMBIGUITY_FLAGS)


class TestOllamaProviderMalformedResponses:
    def test_missing_response_field_raises_provider_error(self):
        provider = _make_provider()
        # Ollama envelope with no 'response' key
        mock_resp = _mock_http_response({"model": "llama3.1:8b", "done": True})

        with patch("httpx.post", return_value=mock_resp):
            with pytest.raises(LLMProviderError, match="missing 'response' field"):
                provider.normalize(CLEAN_RECORD, AMBIGUITY_FLAGS)

    def test_non_json_model_output_raises_provider_error(self):
        provider = _make_provider()
        # The 'response' field contains prose, not JSON
        mock_resp = _mock_http_response({"response": "Sure, here is the normalized record..."})

        with patch("httpx.post", return_value=mock_resp):
            with pytest.raises(LLMProviderError, match="not valid JSON"):
                provider.normalize(CLEAN_RECORD, AMBIGUITY_FLAGS)

    def test_schema_mismatch_raises_provider_error(self):
        provider = _make_provider()
        # Valid JSON but missing required LLMResponse fields
        bad_payload = {"normalized_record": {}, "confidence": "ultramax"}
        mock_resp = _mock_http_response({"response": json.dumps(bad_payload)})

        with patch("httpx.post", return_value=mock_resp):
            with pytest.raises(LLMProviderError, match="schema"):
                provider.normalize(CLEAN_RECORD, AMBIGUITY_FLAGS)


class TestOllamaProviderConfiguration:
    def test_custom_base_url_and_model_used(self):
        provider = OllamaProvider(
            base_url="http://myserver:9999",
            model="mistral:7b",
            timeout=60,
        )
        mock_resp = _mock_http_response(_ollama_envelope(VALID_LLM_PAYLOAD))

        with patch("httpx.post", return_value=mock_resp) as mock_post:
            provider.normalize(CLEAN_RECORD, [])

        call_kwargs = mock_post.call_args
        url = call_kwargs.args[0] if call_kwargs.args else call_kwargs.kwargs.get("url")
        sent_json = call_kwargs.kwargs.get("json") or call_kwargs.args[1]

        assert "myserver:9999" in url
        assert sent_json["model"] == "mistral:7b"
        assert mock_post.call_args.kwargs.get("timeout") == 60

    def test_provider_name_is_ollama(self):
        assert OllamaProvider().name == "ollama"
