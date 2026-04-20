# Ollama Integration Specification
## PSALI AI Validation — LLM Provider Implementation

---

## Objective

Implement a **real LLM provider using Ollama** to replace (or complement) the existing mock provider.

The goal is to enable:

> **End-to-end LLM-assisted normalization using a local model, while preserving system boundaries and reliability guarantees**

This provider must integrate cleanly into the existing architecture and maintain the project’s core principles:

- deterministic validation remains authoritative
- LLM output is advisory
- structured outputs are enforced
- failures are handled conservatively

---

## Scope

This spec covers:

- Ollama provider implementation
- request/response handling
- prompt integration
- structured output parsing
- configuration
- error handling

It does **not** require:

- advanced prompt optimization
- multi-model orchestration
- streaming responses
- performance tuning

---

## Architecture Integration

### Existing Structure

    app/
      llm/
        provider.py
        mock.py
        prompts.py

### New File

    app/llm/ollama.py

---

## Provider Interface Contract

Assume an existing base interface similar to:

    class LLMProvider:
        def generate(self, prompt: str) -> str:
            pass

### Requirement

The Ollama provider must:

- implement the same interface
- return a **raw string response**
- not perform parsing (handled separately)

---

## Ollama API Overview

Ollama exposes a local HTTP API:

    POST http://localhost:11434/api/generate

### Request Body

    {
      "model": "llama3.1:8b",
      "prompt": "<string>",
      "stream": false
    }

### Response Body

    {
      "response": "<model output>",
      ...
    }

---

## Implementation Requirements

### Class Definition

    class OllamaProvider(LLMProvider):
        def __init__(self, base_url: str, model: str, timeout: int = 30):
            ...

        def generate(self, prompt: str) -> str:
            ...

---

## Configuration

### Environment Variables

    OLLAMA_BASE_URL=http://localhost:11434
    OLLAMA_MODEL=llama3.1:8b

Optional:

    OLLAMA_TIMEOUT=30

---

## HTTP Client

Use:

- `httpx` (preferred)
- synchronous request is sufficient

### Request Example

    response = httpx.post(
        f"{base_url}/api/generate",
        json={
            "model": model,
            "prompt": prompt,
            "stream": False
        },
        timeout=timeout
    )

---

## Response Handling

### Required Behavior

- Extract `response` field from JSON
- Return it as a string

### Validation

- If response is not JSON → raise error
- If `response` field missing → raise error

---

## Error Handling

### Handle These Cases

#### Connection Failure
- Ollama not running
- invalid base URL

Behavior:
- raise a provider-specific exception
- upstream system should convert to `needs_review`

---

#### Timeout
- model too slow

Behavior:
- raise exception
- do not retry automatically

---

#### Malformed Output
- model returns non-JSON or invalid schema

Behavior:
- return raw string
- parsing layer decides failure

---

## Prompt Requirements

Prompts must be:

- deterministic in structure
- explicit about output format
- JSON-only response required

### Example Prompt Structure

    You are processing a PS/ALI-style civic location record.

    Your task is to normalize ambiguous or inconsistent fields.

    Rules:
    - Do not invent data
    - Preserve unknown values
    - Be conservative
    - Output valid JSON only
    - Do not include explanation outside JSON

    Required schema:

    {
      "normalized_record": {},
      "confidence": "low|medium|high",
      "summary": "",
      "findings": [],
      "normalization_applied": true,
      "manual_review_recommended": true
    }

    Input:
    <serialized record>

---

## Parsing Layer (Existing)

Assume parsing is handled elsewhere.

### Requirement

The provider must:

- return raw text only
- not attempt to parse JSON

---

## Integration into Pipeline

### Existing Flow

    ambiguity_detected → prompt → provider.generate() → parser → decision

### Update Required

- Inject Ollama provider where provider is instantiated
- Allow switching between:
    - mock provider (tests)
    - ollama provider (runtime)

---

## Provider Selection

### Recommended Approach

Use configuration-based selection:

    if ENV == "test":
        provider = MockProvider()
    else:
        provider = OllamaProvider(...)

Or explicit dependency injection.

---

## Logging (Optional but Recommended)

Log:

- model name
- request timing
- errors (connection, timeout)

Do NOT log:
- full prompt (optional, but can be verbose)
- sensitive data

---

## Testing Strategy

### Unit Tests

- mock HTTP response
- validate:
    - correct request payload
    - correct response parsing
    - error handling

---

### Integration Test (Optional)

- run against local Ollama
- send real prompt
- verify:
    - response is returned
    - parser handles output

---

## Acceptance Criteria

The implementation is complete when:

1. Ollama is running locally
2. Provider successfully sends request
3. Provider returns model response string
4. Response flows through parser
5. At least one ambiguous record is:
    - normalized by LLM
    - validated by system
    - returns `accept_with_normalization`
6. System handles failures safely
7. Mock provider still works for tests

---

## Non-Goals

Do not implement:

- streaming responses
- prompt tuning optimization
- caching
- retry logic
- multi-provider orchestration

---

## Future Extensions

After initial implementation:

- add support for multiple models
- add provider abstraction for cloud APIs
- implement retry + backoff
- add structured output validation improvements

---

## Summary

This integration turns the system from:

> “architecture for LLM-assisted validation”

into:

> **“working LLM-assisted validation service with real execution path”**

The goal is correctness, clarity, and reliability—not sophistication.

Keep it simple, explicit, and bounded.