"""Evaluation records and routing thresholds for multilingual models."""

from __future__ import annotations

from dataclasses import dataclass
from statistics import mean

from sovereign.languages.metadata import canonicalize_language
from sovereign.languages.profiles import LanguageTask


@dataclass(frozen=True, slots=True)
class EvaluationResult:
    model_id: str
    language: str
    task: LanguageTask
    dataset_id: str
    dataset_version: str
    sample_count: int
    score: float
    evaluated_at: str

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "language",
            canonicalize_language(self.language),
        )

        if self.sample_count <= 0:
            raise ValueError("Evaluation requires at least one sample.")

        if not 0.0 <= self.score <= 1.0:
            raise ValueError("Evaluation score must be between 0 and 1.")

        for field_name in (
            "model_id",
            "dataset_id",
            "dataset_version",
            "evaluated_at",
        ):
            if not getattr(self, field_name).strip():
                raise ValueError(f"{field_name} cannot be empty.")


@dataclass(frozen=True, slots=True)
class EvaluationSummary:
    model_id: str
    language: str
    task: LanguageTask
    score: float
    sample_count: int
    dataset_versions: tuple[str, ...]


def summarize_evaluations(
    results: list[EvaluationResult],
) -> tuple[EvaluationSummary, ...]:
    """Aggregate results by model, language, and task.

    Each evaluation contributes equally. Production routing should use a
    controlled evaluation protocol with representative datasets.
    """

    groups: dict[
        tuple[str, str, LanguageTask],
        list[EvaluationResult],
    ] = {}

    for result in results:
        key = (
            result.model_id,
            result.language,
            result.task,
        )
        groups.setdefault(key, []).append(result)

    summaries = []

    for (model_id, language, task), group in sorted(
        groups.items(),
        key=lambda item: (
            item[0][0],
            item[0][1],
            item[0][2].value,
        ),
    ):
        summaries.append(
            EvaluationSummary(
                model_id=model_id,
                language=language,
                task=task,
                score=mean(item.score for item in group),
                sample_count=sum(item.sample_count for item in group),
                dataset_versions=tuple(
                    sorted({
                        f"{item.dataset_id}:{item.dataset_version}"
                        for item in group
                    })
                ),
            )
        )

    return tuple(summaries)


def meets_routing_threshold(
    summary: EvaluationSummary,
    *,
    minimum_score: float,
    minimum_samples: int,
) -> bool:
    """Check whether measured capability qualifies a model for routing."""

    if not 0.0 <= minimum_score <= 1.0:
        raise ValueError("minimum_score must be between 0 and 1.")

    if minimum_samples < 1:
        raise ValueError("minimum_samples must be positive.")

    return (
        summary.score >= minimum_score
        and summary.sample_count >= minimum_samples
    )