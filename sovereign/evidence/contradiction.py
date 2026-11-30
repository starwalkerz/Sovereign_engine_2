
"""Explicit relationships between claims."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class ClaimRelation(StrEnum):
    SUPPORTS = "supports"
    CONTRADICTS = "contradicts"
    QUALIFIES = "qualifies"
    DUPLICATES = "duplicates"


class RelationOrigin(StrEnum):
    DETERMINISTIC_RULE = "deterministic_rule"
    DOMAIN_VERIFIER = "domain_verifier"
    HUMAN_REVIEW = "human_review"
    MODEL_PROPOSAL = "model_proposal"


@dataclass(frozen=True, slots=True)
class ClaimRelationship:
    """A declared relationship between two claims."""

    relationship_id: str
    source_claim_id: str
    target_claim_id: str
    relation: ClaimRelation
    origin: RelationOrigin
    created_at: str
    evidence_ids: tuple[str, ...]
    rationale: str

    def __post_init__(self) -> None:
        for name, value in (
            ("relationship_id", self.relationship_id),
            ("source_claim_id", self.source_claim_id),
            ("target_claim_id", self.target_claim_id),
            ("created_at", self.created_at),
            ("rationale", self.rationale),
        ):
            if not value.strip():
                raise ValueError(f"{name} cannot be empty")

        if self.source_claim_id == self.target_claim_id:
            raise ValueError("A claim cannot relate to itself")

        if not isinstance(self.evidence_ids, tuple):
            object.__setattr__(
                self,
                "evidence_ids",
                tuple(self.evidence_ids),
            )

        if len(set(self.evidence_ids)) != len(self.evidence_ids):
            raise ValueError("evidence_ids must not contain duplicates")
