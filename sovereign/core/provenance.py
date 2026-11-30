
"""Immutable provenance records for evidence and derived material."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from sovereign.core.types import TrustLevel


class ProvenanceKind(StrEnum):
    USER_INPUT = "user_input"
    FILE = "file"
    INTEGRATION = "integration"
    EXTERNAL_SOURCE = "external_source"
    MODEL_OUTPUT = "model_output"
    DERIVED = "derived"
    SYSTEM = "system"


@dataclass(frozen=True, slots=True)
class Transformation:
    """A recorded transformation applied to source material."""

    operation: str
    actor: str
    occurred_at: str
    implementation: str
    input_hashes: tuple[str, ...]
    output_hash: str

    def __post_init__(self) -> None:
        for name, value in (
            ("operation", self.operation),
            ("actor", self.actor),
            ("occurred_at", self.occurred_at),
            ("implementation", self.implementation),
            ("output_hash", self.output_hash),
        ):
            if not value.strip():
                raise ValueError(f"{name} cannot be empty")

        if not isinstance(self.input_hashes, tuple):
            object.__setattr__(
                self,
                "input_hashes",
                tuple(self.input_hashes),
            )

        if any(not item.strip() for item in self.input_hashes):
            raise ValueError("input hashes cannot contain empty values")


@dataclass(frozen=True, slots=True)
class Provenance:
    """Origin and transformation history of a piece of material."""

    kind: ProvenanceKind
    source_id: str
    source_name: str
    collected_at: str
    collector: str
    trust_level: TrustLevel
    transformations: tuple[Transformation, ...] = ()
    parent_evidence_ids: tuple[str, ...] = ()
    source_uri: str | None = None

    def __post_init__(self) -> None:
        for name, value in (
            ("source_id", self.source_id),
            ("source_name", self.source_name),
            ("collected_at", self.collected_at),
            ("collector", self.collector),
        ):
            if not value.strip():
                raise ValueError(f"{name} cannot be empty")

        if not isinstance(self.transformations, tuple):
            object.__setattr__(
                self,
                "transformations",
                tuple(self.transformations),
            )

        if not isinstance(self.parent_evidence_ids, tuple):
            object.__setattr__(
                self,
                "parent_evidence_ids",
                tuple(self.parent_evidence_ids),
            )

        if any(not item.strip() for item in self.parent_evidence_ids):
            raise ValueError("parent evidence IDs cannot be empty")

        if self.source_uri is not None and not self.source_uri.strip():
            raise ValueError("source_uri cannot be an empty string")
