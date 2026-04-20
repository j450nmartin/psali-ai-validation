# Local LLM Setup — Ollama Provider

## Overview

This guide covers the local LLM setup required to run PSALI AI Validation with a real Ollama-backed provider.

Project installation, API startup, and usage examples are documented in the main README.

---

## 1. Install Ollama

On macOS:

    brew install ollama

Verify installation:

    ollama --version

---

## 2. Start Ollama

Start the local Ollama service:

    ollama serve

By default, Ollama runs at:

    http://localhost:11434

---

## 3. Pull a Model

Pull a local model suitable for development:

    ollama pull llama3.1:8b

You can substitute another model if desired, but this is a good default for local testing.

---

## 4. Configure Environment Variables

Set the following environment variables before running the application:

    export OLLAMA_BASE_URL=http://localhost:11434
    export OLLAMA_MODEL=llama3.1:8b

Optional:

    export OLLAMA_TIMEOUT=30

---

## 5. Troubleshooting

### Ollama Not Running

Symptoms:
- connection refused
- timeout
- provider initialization failure

Fix:

    ollama serve

---

### Model Not Found

Symptoms:
- model not available
- generate request fails

Fix:

    ollama pull llama3.1:8b

---

### Slow First Response

The first request may take longer while the model is loaded into memory.

Subsequent requests should be faster.

---

### Invalid LLM Output

If the model returns malformed JSON:

- the parsing layer will reject it
- the system should fail conservatively
- ambiguous cases should default to `needs_review`

This is expected behavior and part of the system design.

---

## Notes

- The LLM is used only for normalization and interpretation
- Deterministic and authoritative validation remain the source of truth
- This setup is intended for local development and testing