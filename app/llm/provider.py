"""Abstract LLM provider interface.

Concrete providers (mock, Anthropic, OpenAI, etc.) implement `normalize` and
must return an LLMResponse. Anything else - malformed JSON, missing fields,
timeouts - should raise LLMProviderError so the pipeline can route the record
to `needs_review`.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import List

from ..models import LLMResponse, PSALIRecord


class LLMProviderError(RuntimeError):
    """Raised when an LLM provider fails to return a valid LLMResponse."""


class LLMProvider(ABC):
    """Interface for all LLM providers."""

    name: str = "abstract"

    @abstractmethod
    def normalize(
        self,
        record: PSALIRecord,
        ambiguity_flags: List[str],
    ) -> LLMResponse:
        """Normalize a record and return a structured response.

        Implementations must:
        - Build the prompt (usually via `app.llm.prompts`)
        - Call the underlying model
        - Parse and validate the response into LLMResponse
        - Raise LLMProviderError on any unrecoverable failure
        """
        raise NotImplementedError
