"""Language capability declarations for model evaluation and routing."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType
from typing import Mapping

from sovereign.languages.metadata import canonicalize_language


class LanguageTask(StrEnum):
    UNDERSTANDING = "understanding"
    GENERATION = "generation"
    TRANSLATION = "translation"
    SUMMARIZATION = "summarization"
    CLASSIFICATION = "classification"
    STRUCTURED_EXTRACTION = "structured-extraction"


@dataclass(frozen=True, slots=True)
class LanguageCapability:
    language: str
    task: LanguageTask
    score: float
    evaluation_count: int
    evaluation_version: str

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "language",
            canonicalize_language(self.language),
        )

        if not 0.0 <= self.score <= 1.0:
            raise ValueError("Capability score must be between 0 and 1.")

        if self.evaluation_count < 0:
            raise ValueError("Evaluation count cannot be negative.")

        if not self.evaluation_version.strip():
            raise ValueError("An evaluation version is required.")


@dataclass(frozen=True, slots=True)
class ModelLanguageProfile:
    model_id: str
    provider: str
    capabilities: tuple[LanguageCapability, ...]
    licence: str | None = None
    source: str | None = None

    def score_for(
        self,
        language: str,
        task: LanguageTask,
    ) -> float | None:
        canonical = canonicalize_language(language)

        matches = [
            item.score
            for item in self.capabilities
            if item.language == canonical and item.task == task
        ]

        return max(matches) if matches else None


class ModelProfileRegistry:
    """In-memory registry of measured model-language capabilities."""

    def __init__(self) -> None:
        self._profiles: dict[str, ModelLanguageProfile] = {}

    def register(
        self,
        profile: ModelLanguageProfile,
        *,
        replace: bool = False,
    ) -> None:
        key = profile.model_id.strip()

        if not key:
            raise ValueError("Model identifier cannot be empty.")

        if key in self._profiles and not replace:
            raise ValueError(f"Model already registered: {key}")

        self._profiles[key] = profile

    def get(self, model_id: str) -> ModelLanguageProfile | None:
        return self._profiles.get(model_id)

    def snapshot(self) -> Mapping[str, ModelLanguageProfile]:
        return MappingProxyType(dict(self._profiles))

    def remove(self, model_id: str) -> bool:
        return self._profiles.pop(model_id, None) is not None