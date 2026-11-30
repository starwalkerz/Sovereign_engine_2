
"""Immutable evidence records and evidence classifications."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from sovereign.core.canonical import FrozenJSON
from sovereign.core.hashing import validate_hash
from sovereign.core.provenance import Provenance, ProvenanceKind


class EvidenceClass(StrEnum):
    RAW = "raw"
    DERIVED = "derived"
    MODEL_GENERATED = "model_generated"
    OBSERVATION = "observation"
    REFERENCE = "reference"


@dataclass(frozen=True, slots=True)
class EvidenceRecord:
    """Immutable material registered in the evidence ledger."""

    evidence_id: str
    evidence_class: EvidenceClass
    content: FrozenJSON
    content_hash: str
    provenance: Provenance
    media_type: str
    description: str
    record_hash: str

    def __post_init__(self) -> None:
        for name, value in (
            ("evidence_id", self.evidence_id),
            ("media_type", self.media_type),
            ("description", self.description),
        ):
            if not value.strip():
                raise ValueError(f"{name} cannot be empty")

        if not validate_hash(self.content_hash):
            raise ValueError("content_hash must be a SHA-256 digest")

        if (
            self.evidence_class == EvidenceClass.DERIVED
            and not self.provenance.parent_evidence_ids
        ):
            raise ValueError(
                "Derived evidence must reference parent evidence"
            )

        if (
            self.evidence_class == EvidenceClass.MODEL_GENERATED
            and self.provenance.kind != ProvenanceKind.MODEL_OUTPUT
        ):
            raise ValueError(
                "Model-generated evidence requires model-output provenance"
            )
        if not validate_hash(self.record_hash):
            raise ValueError("record_hash must be a SHA-256 digest")
