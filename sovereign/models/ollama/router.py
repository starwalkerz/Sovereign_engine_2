"""Capability-based routing to locally installed Ollama models."""

from __future__ import annotations

from dataclasses import dataclass

from sovereign.languages.metadata import canonicalize_language
from sovereign.languages.profiles import (
    LanguageTask,
    ModelProfileRegistry,
)
from sovereign.models.ollama.client import OllamaClient


class ModelRoutingError(RuntimeError):
    """Raised when no eligible local model can be selected."""


@dataclass(frozen=True, slots=True)
class ModelRoute:
    model_id: str
    language: str
    task: LanguageTask
    measured_score: float
    evaluation_count: int


class OllamaModelRouter:
    """Select only locally installed models with measured capability."""

    def __init__(
        self,
        client: OllamaClient,
        profiles: ModelProfileRegistry,
        *,
        minimum_score: float = 0.70,
        minimum_evaluations: int = 20,
    ) -> None:
        if not 0.0 <= minimum_score <= 1.0:
            raise ValueError("minimum_score must be between 0 and 1.")

        if minimum_evaluations < 1:
            raise ValueError("minimum_evaluations must be positive.")

        self.client = client
        self.profiles = profiles
        self.minimum_score = minimum_score
        self.minimum_evaluations = minimum_evaluations

    def route(
        self,
        language: str,
        task: LanguageTask,
        *,
        preferred_model: str | None = None,
    ) -> ModelRoute:
        canonical_language = canonicalize_language(language)

        installed = {
            model.name
            for model in self.client.list_models()
        }

        eligible: list[ModelRoute] = []

        for model_id, profile in self.profiles.snapshot().items():
            if profile.provider.casefold() != "ollama":
                continue

            if model_id not in installed:
                continue

            scores = [
                capability
                for capability in profile.capabilities
                if (
                    capability.language == canonical_language
                    and capability.task == task
                    and capability.score >= self.minimum_score
                    and capability.evaluation_count
                    >= self.minimum_evaluations
                )
            ]

            if not scores:
                continue

            best = max(scores, key=lambda item: item.score)

            eligible.append(
                ModelRoute(
                    model_id=model_id,
                    language=canonical_language,
                    task=task,
                    measured_score=best.score,
                    evaluation_count=best.evaluation_count,
                )
            )

        if preferred_model is not None:
            preferred = next(
                (
                    route
                    for route in eligible
                    if route.model_id == preferred_model
                ),
                None,
            )

            if preferred is not None:
                return preferred

            raise ModelRoutingError(
                "The preferred model is not installed or does not meet "
                "the measured capability thresholds."
            )

        if not eligible:
            raise ModelRoutingError(
                f"No qualified local model for {canonical_language} "
                f"and task {task.value!r}."
            )

        return sorted(
            eligible,
            key=lambda route: (
                -route.measured_score,
                -route.evaluation_count,
                route.model_id,
            ),
        )[0]