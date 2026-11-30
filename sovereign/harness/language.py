
"""Language metadata for multilingual model orchestration."""

from __future__ import annotations

import re
from dataclasses import dataclass


_LANGUAGE_TAG = re.compile(
    r"^(?:[A-Za-z]{2,8}|x(?:-[A-Za-z0-9]{1,8})+)"
    r"(?:-[A-Za-z0-9]{1,8})*$"
)


def validate_language_tag(value: str) -> str:
    """Validate a BCP-47-style tag without restricting supported languages."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError("language tag must be non-empty text")

    tag = value.strip()
    if tag.lower() == "und":
        return "und"

    if len(tag) > 128 or not _LANGUAGE_TAG.fullmatch(tag):
        raise ValueError(f"invalid language tag: {value!r}")

    return tag


@dataclass(frozen=True, slots=True)
class LanguageContext:
    """Input and output language preferences for one task."""

    input_language: str = "und"
    response_language: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "input_language",
            validate_language_tag(self.input_language),
        )
        if self.response_language is not None:
            object.__setattr__(
                self,
                "response_language",
                validate_language_tag(self.response_language),
            )

    @property
    def target_language(self) -> str:
        return self.response_language or self.input_language

    def prompt_instruction(self) -> str:
        """Generate model-facing language instructions.

        The model is asked to identify an unknown input language itself.
        This is not treated as verified language detection.
        """
        if self.response_language:
            return (
                f"Write all human-readable response text in language "
                f"{self.response_language}. Preserve the required JSON "
                "structure, schema keys, action identifiers, technical "
                "identifiers, units and code exactly."
            )

        if self.input_language != "und":
            return (
                f"The input language is {self.input_language}. Respond in "
                "that language unless explicitly asked otherwise. Preserve "
                "the required JSON structure, schema keys, action identifiers, "
                "technical identifiers, units and code exactly."
            )

        return (
            "Identify the human language used in the original task and "
            "respond in that language. Do not assume English. Preserve the "
            "required JSON structure, schema keys, action identifiers, "
            "technical identifiers, units and code exactly."
        )
