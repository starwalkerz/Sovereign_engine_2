"""Curated Ollama model candidates for multilingual evaluation.

Candidate metadata is descriptive only. It does not imply that a model has
passed Sovereign's language, domain, or structured-output evaluations.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class OllamaModelCandidate:
    model_id: str
    family: str
    parameter_class: str
    approximate_download_size: str
    context_window: int
    modalities: tuple[str, ...]
    intended_role: str
    source_url: str


CANDIDATES = (
    OllamaModelCandidate(
        model_id="qwen3.5:9b",
        family="Qwen 3.5",
        parameter_class="9B",
        approximate_download_size="6.6–7.6 GB",
        context_window=256_000,
        modalities=("text", "image-input"),
        intended_role="smaller multilingual baseline",
        source_url="https://ollama.com/library/qwen3.5",
    ),
    OllamaModelCandidate(
        model_id="qwen3.5:27b",
        family="Qwen 3.5",
        parameter_class="27B",
        approximate_download_size="17–20 GB",
        context_window=256_000,
        modalities=("text", "image-input"),
        intended_role="primary general-purpose candidate",
        source_url="https://ollama.com/library/qwen3.5",
    ),
    OllamaModelCandidate(
        model_id="gemma4:12b",
        family="Gemma 4",
        parameter_class="12B",
        approximate_download_size="7.7–8.0 GB",
        context_window=256_000,
        modalities=("text", "image-input"),
        intended_role="alternative general-purpose candidate",
        source_url="https://ollama.com/library/gemma4",
    ),
    OllamaModelCandidate(
        model_id="gemma4:26b",
        family="Gemma 4",
        parameter_class="26B MoE",
        approximate_download_size="16–19 GB",
        context_window=256_000,
        modalities=("text", "image-input"),
        intended_role="efficient higher-capacity alternative",
        source_url="https://ollama.com/library/gemma4",
    ),
    OllamaModelCandidate(
        model_id="gemma4:31b",
        family="Gemma 4",
        parameter_class="31B",
        approximate_download_size="19–20 GB",
        context_window=256_000,
        modalities=("text", "image-input"),
        intended_role="high-capacity general-purpose candidate",
        source_url="https://ollama.com/library/gemma4",
    ),
)


def get_candidate(model_id: str) -> OllamaModelCandidate | None:
    """Find a candidate by exact Ollama model tag."""

    return next(
        (
            candidate
            for candidate in CANDIDATES
            if candidate.model_id == model_id
        ),
        None,
    )