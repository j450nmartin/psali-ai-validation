"""Ollama LLM provider.

Calls a locally-running Ollama instance via its HTTP API and returns a
structured LLMResponse. Configuration is entirely env-driven so no code
changes are needed to point at a different model or host.

Environment variables:
    OLLAMA_BASE_URL   Base URL of the Ollama API  (default: http://localhost:11434)
    OLLAMA_MODEL      Model name to request        (default: llama3.1:8b)
    OLLAMA_TIMEOUT    Request timeout in seconds   (default: 30)
"""

from __future__ import annotations

import json
import logging
import re
import time
from typing import List

import httpx

from ..models import LLMResponse, PSALIRecord
from .prompts import SYSTEM_PROMPT, build_user_prompt
from .provider import LLMProvider, LLMProviderError

logger = logging.getLogger(__name__)

# Matches an optional ```json ... ``` or ``` ... ``` fence around the JSON blob.
_FENCE_RE = re.compile(r"```(?:json)?\s*([\s\S]*?)\s*```", re.IGNORECASE)


def _extract_json(text: str) -> str:
    """Return the JSON string from model output, stripping markdown fences if present.

    Strategy:
    1. Try the raw text as-is (model complied with instructions).
    2. Try the first ```json ... ``` or ``` ... ``` block.
    3. Try a brace-extraction heuristic (first '{' to last '}').

    Raises ValueError if no JSON object can be located.
    """
    # 1. Raw text — only accept if it actually parses cleanly; text that
    #    starts with '{' but has trailing prose will fail here and fall
    #    through to the brace-heuristic, which trims it correctly.
    stripped = text.strip()
    if stripped.startswith("{"):
        try:
            json.loads(stripped)
            return stripped
        except json.JSONDecodeError:
            pass

    # 2. Fenced code block
    match = _FENCE_RE.search(text)
    if match:
        candidate = match.group(1).strip()
        if candidate:
            return candidate

    # 3. Brace heuristic
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        return text[start : end + 1]

    raise ValueError("No JSON object found in model output")


class OllamaProvider(LLMProvider):
    """LLM provider backed by a local Ollama instance."""

    name = "ollama"

    def __init__(
        self,
        base_url: str = "http://localhost:11434",
        model: str = "llama3.1:8b",
        timeout: int = 30,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout

    # ------------------------------------------------------------------

    def normalize(
        self,
        record: PSALIRecord,
        ambiguity_flags: List[str],
    ) -> LLMResponse:
        """Send the record to Ollama and return a validated LLMResponse.

        Raises:
            LLMProviderError: on connection failure, timeout, missing fields,
                              or response that cannot be parsed into LLMResponse.
        """
        prompt = f"{SYSTEM_PROMPT}\n\n{build_user_prompt(record, ambiguity_flags)}"

        logger.debug("ollama request: model=%s", self.model)
        start = time.monotonic()

        try:
            http_response = httpx.post(
                f"{self.base_url}/api/generate",
                json={
                    "model": self.model,
                    "prompt": prompt,
                    "stream": False,
                },
                timeout=self.timeout,
            )
            http_response.raise_for_status()
        except httpx.ConnectError as exc:
            raise LLMProviderError(
                f"Ollama connection failed ({self.base_url}): {exc}"
            ) from exc
        except httpx.TimeoutException as exc:
            raise LLMProviderError(
                f"Ollama request timed out after {self.timeout}s: {exc}"
            ) from exc
        except httpx.HTTPStatusError as exc:
            raise LLMProviderError(
                f"Ollama returned HTTP {exc.response.status_code}: {exc}"
            ) from exc

        elapsed = time.monotonic() - start
        logger.debug("ollama response received in %.2fs", elapsed)

        # --- extract raw text ---
        try:
            body = http_response.json()
        except Exception as exc:
            raise LLMProviderError(
                f"Ollama response is not valid JSON: {exc}"
            ) from exc

        if "response" not in body:
            raise LLMProviderError(
                f"Ollama response missing 'response' field. Keys present: {list(body.keys())}"
            )

        raw_text: str = body["response"]

        # --- parse into LLMResponse ---
        try:
            json_text = _extract_json(raw_text)
        except ValueError as exc:
            raise LLMProviderError(
                f"Ollama model output is not valid JSON: {exc}\nRaw output: {raw_text[:500]}"
            ) from exc

        try:
            parsed = json.loads(json_text)
        except json.JSONDecodeError as exc:
            raise LLMProviderError(
                f"Ollama model output is not valid JSON: {exc}\nExtracted: {json_text[:500]}"
            ) from exc

        try:
            return LLMResponse.model_validate(parsed)
        except Exception as exc:
            raise LLMProviderError(
                f"Ollama model output does not match LLMResponse schema: {exc}"
            ) from exc
