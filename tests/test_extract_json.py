"""Unit tests for the _extract_json helper in app.llm.ollama.

_extract_json is a pure function with three extraction strategies:
  1. Raw text (starts with '{')
  2. Fenced code block (```json ... ``` or ``` ... ```)
  3. Brace heuristic (first '{' to last '}')

Each strategy and its edge cases are tested in isolation. The result of
_extract_json is always a string; callers are responsible for json.loads().
"""

from __future__ import annotations

import json
import pytest

from app.llm.ollama import _extract_json

# ---------------------------------------------------------------------------
# A minimal JSON payload to embed in various wrapper formats
# ---------------------------------------------------------------------------

PAYLOAD = {"key": "value", "nested": {"a": 1}}
PAYLOAD_STR = json.dumps(PAYLOAD)


# ---------------------------------------------------------------------------
# Strategy 1: raw JSON (model complied with instructions)
# ---------------------------------------------------------------------------

class TestRawJson:
    def test_plain_json_returned_as_is(self):
        result = _extract_json(PAYLOAD_STR)
        assert json.loads(result) == PAYLOAD

    def test_leading_and_trailing_whitespace_stripped(self):
        result = _extract_json(f"  \n{PAYLOAD_STR}\n  ")
        assert json.loads(result) == PAYLOAD

    def test_nested_objects(self):
        deep = {"a": {"b": {"c": 42}}}
        result = _extract_json(json.dumps(deep))
        assert json.loads(result) == deep

    def test_array_values_preserved(self):
        with_list = {"items": [1, 2, 3], "flag": True}
        result = _extract_json(json.dumps(with_list))
        assert json.loads(result) == with_list


# ---------------------------------------------------------------------------
# Strategy 2: fenced code block
# ---------------------------------------------------------------------------

class TestFencedCodeBlock:
    def test_json_fence_with_language_tag(self):
        text = f"```json\n{PAYLOAD_STR}\n```"
        result = _extract_json(text)
        assert json.loads(result) == PAYLOAD

    def test_plain_fence_without_language_tag(self):
        text = f"```\n{PAYLOAD_STR}\n```"
        result = _extract_json(text)
        assert json.loads(result) == PAYLOAD

    def test_fence_language_tag_case_insensitive(self):
        text = f"```JSON\n{PAYLOAD_STR}\n```"
        result = _extract_json(text)
        assert json.loads(result) == PAYLOAD

    def test_prose_before_fence(self):
        text = f"Sure, here is the normalized record:\n\n```json\n{PAYLOAD_STR}\n```"
        result = _extract_json(text)
        assert json.loads(result) == PAYLOAD

    def test_prose_after_fence(self):
        text = f"```json\n{PAYLOAD_STR}\n```\n\nLet me know if you need changes."
        result = _extract_json(text)
        assert json.loads(result) == PAYLOAD

    def test_prose_before_and_after_fence(self):
        text = (
            "Here is my output:\n\n"
            f"```json\n{PAYLOAD_STR}\n```\n\n"
            "I hope that helps!"
        )
        result = _extract_json(text)
        assert json.loads(result) == PAYLOAD

    def test_first_fence_wins_when_multiple_present(self):
        other = json.dumps({"other": True})
        text = f"```json\n{PAYLOAD_STR}\n```\n\nAlternatively:\n```json\n{other}\n```"
        result = _extract_json(text)
        assert json.loads(result) == PAYLOAD

    def test_fence_with_extra_internal_whitespace(self):
        text = f"```json\n\n  {PAYLOAD_STR}  \n\n```"
        result = _extract_json(text)
        assert json.loads(result) == PAYLOAD


# ---------------------------------------------------------------------------
# Strategy 3: brace heuristic
# ---------------------------------------------------------------------------

class TestBraceHeuristic:
    def test_json_embedded_in_prose_no_fence(self):
        text = f"The answer is {PAYLOAD_STR} as requested."
        result = _extract_json(text)
        assert json.loads(result) == PAYLOAD

    def test_leading_prose_only(self):
        text = f"Here you go: {PAYLOAD_STR}"
        result = _extract_json(text)
        assert json.loads(result) == PAYLOAD

    def test_trailing_prose_only(self):
        text = f"{PAYLOAD_STR} — that is the normalized record."
        result = _extract_json(text)
        assert json.loads(result) == PAYLOAD


# ---------------------------------------------------------------------------
# Failure cases — no JSON object recoverable
# ---------------------------------------------------------------------------

class TestNoJsonFound:
    def test_pure_prose_raises(self):
        with pytest.raises(ValueError, match="No JSON object found"):
            _extract_json("Sure, here is the normalized record for you.")

    def test_empty_string_raises(self):
        with pytest.raises(ValueError, match="No JSON object found"):
            _extract_json("")

    def test_whitespace_only_raises(self):
        with pytest.raises(ValueError, match="No JSON object found"):
            _extract_json("   \n\t  ")

    def test_json_array_not_matched(self):
        # _extract_json looks for objects ({}), not arrays ([])
        with pytest.raises(ValueError, match="No JSON object found"):
            _extract_json("[1, 2, 3]")

    def test_empty_fence_raises(self):
        with pytest.raises(ValueError):
            _extract_json("```json\n\n```")
