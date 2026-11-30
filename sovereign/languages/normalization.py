"""Unicode-safe text normalization without destructive compatibility folding."""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass

from sovereign.languages.metadata import canonicalize_language


@dataclass(frozen=True, slots=True)
class NormalizedText:
    original: str
    normalized: str
    language: str | None


class TextNormalizationError(ValueError):
    """Raised when input cannot be safely normalized."""


def normalize_text(
    text: str,
    language: str | None = None,
) -> NormalizedText:
    """Return NFC-normalized text while retaining the exact original input.

    NFC is used instead of NFKC so that compatibility characters, identifiers,
    names, and other potentially meaningful distinctions are not folded.
    """

    if not isinstance(text, str):
        raise TextNormalizationError("Input must be a string.")

    if "\x00" in text:
        raise TextNormalizationError("NUL characters are not permitted.")

    try:
        normalized = unicodedata.normalize("NFC", text)
    except (TypeError, ValueError) as exc:
        raise TextNormalizationError(
            "Input could not be Unicode-normalized."
        ) from exc

    canonical_language = (
        canonicalize_language(language) if language is not None else None
    )

    return NormalizedText(
        original=text,
        normalized=normalized,
        language=canonical_language,
    )