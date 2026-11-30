"""Conservative language detection interfaces and baseline heuristics."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Protocol

from sovereign.languages.metadata import (
    UnsupportedLanguageError,
    canonicalize_language,
)


@dataclass(frozen=True, slots=True)
class LanguageAlternative:
    language: str
    confidence: float


@dataclass(frozen=True, slots=True)
class LanguageDetection:
    language: str | None
    confidence: float
    method: str
    alternatives: tuple[LanguageAlternative, ...] = ()


class LanguageDetector(Protocol):
    def detect(self, text: str) -> LanguageDetection:
        """Detect a supported language, or return an undetermined result."""


def apply_language_preference(
    detection: LanguageDetection,
    preference: str | None,
) -> LanguageDetection:
    """Apply an explicit user preference over probabilistic detection."""

    if preference is None:
        return detection

    language = canonicalize_language(preference)

    return LanguageDetection(
        language=language,
        confidence=1.0,
        method="explicit-preference",
        alternatives=detection.alternatives,
    )


class HeuristicLanguageDetector:
    """Small conservative detector; not a substitute for a trained model."""

    _WORD_PATTERN = re.compile(r"[^\W\d_]+", re.UNICODE)

    _MARKERS = {
        "fi-FI": {
            "ja", "on", "ei", "että", "kun", "mutta", "olen",
            "sinä", "miten", "kiitos", "hyvä", "voiko",
        },
        "sv-SE": {
            "och", "är", "det", "att", "som", "inte", "jag",
            "du", "hur", "tack", "kan", "för",
        },
        "en": {
            "the", "and", "is", "are", "that", "with", "you",
            "how", "what", "please", "can", "for",
        },
        "sw": {
            "na", "ni", "ya", "kwa", "hii", "hiyo", "ndiyo",
            "sana", "tafadhali", "habari", "asante", "una",
        },
    }

    def __init__(self, minimum_confidence: float = 0.60) -> None:
        if not 0.0 <= minimum_confidence <= 1.0:
            raise ValueError("minimum_confidence must be between 0 and 1.")

        self.minimum_confidence = minimum_confidence

    def detect(self, text: str) -> LanguageDetection:
        if not isinstance(text, str):
            raise TypeError("Language detection input must be text.")

        words = [
            word.casefold()
            for word in self._WORD_PATTERN.findall(text)
        ]

        if len(words) < 3:
            return LanguageDetection(
                language=None,
                confidence=0.0,
                method="heuristic",
            )

        word_set = set(words)
        scores = {
            language: sum(
                1 for word in markers if word in word_set
            )
            for language, markers in self._MARKERS.items()
        }

        ranked = sorted(
            scores.items(),
            key=lambda item: (-item[1], item[0]),
        )

        best_language, best_score = ranked[0]
        total = sum(scores.values())

        if best_score == 0 or total == 0:
            return LanguageDetection(
                language=None,
                confidence=0.0,
                method="heuristic",
            )

        confidence = best_score / total
        alternatives = tuple(
            LanguageAlternative(
                language=language,
                confidence=score / total,
            )
            for language, score in ranked[1:]
            if score > 0
        )

        if confidence < self.minimum_confidence:
            return LanguageDetection(
                language=None,
                confidence=confidence,
                method="heuristic",
                alternatives=alternatives,
            )

        return LanguageDetection(
            language=best_language,
            confidence=confidence,
            method="heuristic",
            alternatives=alternatives,
        )