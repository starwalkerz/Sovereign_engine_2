
"""Evidence-based claim verification records."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class VerificationOutcome(StrEnum):
    SUPPORTED = "supported"
    CONTRADICTED = "contradicted"
    INDETERMINATE = "indeterminate"
    INVALID = "invalid"


class VerificationMethod(StrEnum):
    DETERMINISTIC_RULE = "deterministic_rule"
    SCHEMA_VALIDATION = "schema_validation"
    SOURCE_COMPARISON = "source_comparison"
    HUMAN_REVIEW = "human_review"
    CROSS_REFERENCE = "cross_reference"
    MODEL_ASSESSMENT = "model_assessment"


@dataclass(frozen=True, slots=True)
class VerificationRecord:
    """An auditable assessment of a claim against evidence."""

    verification_id: str
    claim_id: str
    outcome: VerificationOutcome
    method: VerificationMethod
    evaluator: str
    evaluated_at: str
    evidence_ids: tuple[str, ...]
    rationale: str
    procedure_version: str

    def __post_init__(self) -> None:
        for name, value in (
            ("verification_id", self.verification_id),
            ("claim_id", self.claim_id),
            ("evaluator", self.evaluator),
            ("evaluated_at", self.evaluated_at),
            ("rationale", self.rationale),
            ("procedure_version", self.procedure_version),
        ):
            if not value.strip():
                raise ValueError(f"{name} cannot be empty")

        if not isinstance(self.evidence_ids, tuple):
            object.__setattr__(
                self,
                "evidence_ids",
                tuple(self.evidence_ids),
            )

        if len(set(self.evidence_ids)) != len(self.evidence_ids):
            raise ValueError("evidence_ids must not contain duplicates")

        if (
            self.outcome in (
                VerificationOutcome.SUPPORTED,
                VerificationOutcome.CONTRADICTED,
            )
            and not self.evidence_ids
        ):
            raise ValueError(
                "Supported or contradicted outcomes require evidence"
            )

        if (
            self.method == VerificationMethod.MODEL_ASSESSMENT
            and self.outcome == VerificationOutcome.SUPPORTED
        ):
            raise ValueError(
                "Model assessment alone cannot establish support"
            )
