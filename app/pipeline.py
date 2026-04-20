"""Orchestration: raw record -> ValidationDecision.

The pipeline is intentionally linear. Each step either adds to the
`trace` or short-circuits with a decision. The LLM is called only when
ambiguity is detected AND the record has already passed deterministic
validation - that way we never spend a call on a record that's going to be
rejected anyway.
"""

from __future__ import annotations

from typing import Optional

from . import ambiguity_detector as ambiguity_mod
from . import deterministic_validation as deterministic_mod
from .authoritative import GISService, MockGISService, MSAGService, MockMSAGService
from .decision_engine import decide
from .llm import LLMProvider, LLMProviderError, MockProvider
from .models import (
    AuthoritativeResult,
    Decision,
    DeterministicResult,
    LLMResponse,
    PSALIRecord,
    ValidationDecision,
)


class ValidationPipeline:
    def __init__(
        self,
        llm_provider: Optional[LLMProvider] = None,
        gis_service: Optional[GISService] = None,
        msag_service: Optional[MSAGService] = None,
    ) -> None:
        self.llm = llm_provider or MockProvider()
        self.gis = gis_service or MockGISService()
        self.msag = msag_service or MockMSAGService()

    # ------------------------------------------------------------------

    def run(self, record: PSALIRecord) -> ValidationDecision:
        trace: list[str] = []

        # 1. Deterministic validation
        det = deterministic_mod.validate(record)
        trace.append(f"deterministic: passed={det.passed}, issues={len(det.issues)}")
        if not det.passed:
            decision, reason = decide(det, ambiguity_mod.detect(record), None, None)
            return ValidationDecision(
                decision=decision,
                reason=reason,
                input_record=record,
                deterministic=det,
                ambiguity=ambiguity_mod.detect(record),
                trace=trace,
            )

        # 2. Ambiguity detection
        amb = ambiguity_mod.detect(record)
        trace.append(
            f"ambiguity: flags={amb.ambiguity_flags}, "
            f"requires_ai_review={amb.requires_ai_review}"
        )

        # 3. LLM normalization (conditional)
        llm_response: Optional[LLMResponse] = None
        record_to_validate = record
        if amb.requires_ai_review:
            try:
                llm_response = self.llm.normalize(record, amb.ambiguity_flags)
                trace.append(
                    f"llm[{self.llm.name}]: confidence={llm_response.confidence.value}, "
                    f"applied={llm_response.normalization_applied}"
                )
                if llm_response.normalization_applied:
                    record_to_validate = llm_response.normalized_record
            except LLMProviderError as e:
                trace.append(f"llm[{self.llm.name}]: error={e}")
                # Still run authoritative validation on original record so
                # the decision engine can route to needs_review rather than
                # silently dropping.

        # 4. Authoritative validation
        gis_status, gis_notes = self.gis.check(record_to_validate)
        msag_status, msag_notes, canonical = self.msag.check(record_to_validate)
        auth = AuthoritativeResult(
            gis=gis_status,
            msag=msag_status,
            gis_notes=gis_notes,
            msag_notes=msag_notes,
            canonical_record=canonical,
        )
        trace.append(
            f"authoritative: gis={gis_status.value}, msag={msag_status.value}"
        )

        # 5. Decision
        decision, reason = decide(det, amb, llm_response, auth)
        trace.append(f"decision: {decision.value} ({reason})")

        normalized = (
            llm_response.normalized_record
            if llm_response and llm_response.normalization_applied
            else None
        )

        return ValidationDecision(
            decision=decision,
            reason=reason,
            input_record=record,
            normalized_record=normalized,
            deterministic=det,
            ambiguity=amb,
            llm=llm_response,
            authoritative=auth,
            trace=trace,
        )
