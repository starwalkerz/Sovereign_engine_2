"""Canonical metadata and aliases for supported interface languages."""

from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
from typing import Mapping


@dataclass(frozen=True, slots=True)
class LanguageProfile:
    code: str
    name: str
    native_name: str
    script: str
    aliases: tuple[str, ...]


_PROFILES = (
    LanguageProfile(
        code="fi-FI",
        name="Finnish",
        native_name="suomi",
        script="Latn",
        aliases=("fi", "finnish", "suomi", "fi-fi"),
    ),
    LanguageProfile(
        code="sv-SE",
        name="Swedish",
        native_name="svenska",
        script="Latn",
        aliases=("sv", "swedish", "svenska", "sv-se"),
    ),
    LanguageProfile(
        code="en",
        name="English",
        native_name="English",
        script="Latn",
        aliases=("en", "english", "en-us", "en-gb"),
    ),
    LanguageProfile(
        code="sw",
        name="Kiswahili",
        native_name="Kiswahili",
        script="Latn",
        aliases=("sw", "swahili", "kiswahili", "sw-ke", "sw-tz"),
    ),
)

LANGUAGES: Mapping[str, LanguageProfile] = MappingProxyType(
    {profile.code: profile for profile in _PROFILES}
)

_ALIAS_INDEX: Mapping[str, str] = MappingProxyType(
    {
        alias.casefold(): profile.code
        for profile in _PROFILES
        for alias in profile.aliases
    }
)


class UnsupportedLanguageError(ValueError):
    """Raised when a language is not supported by this installation."""


def canonicalize_language(value: str) -> str:
    """Resolve a language name, alias, or tag to its canonical identifier."""

    if not isinstance(value, str) or not value.strip():
        raise UnsupportedLanguageError("A language identifier is required.")

    key = value.strip().replace("_", "-").casefold()

    try:
        return _ALIAS_INDEX[key]
    except KeyError as exc:
        raise UnsupportedLanguageError(
            f"Unsupported language: {value!r}"
        ) from exc


def get_language(value: str) -> LanguageProfile:
    """Return the immutable profile for a supported language."""

    return LANGUAGES[canonicalize_language(value)]


def supported_languages() -> tuple[str, ...]:
    """Return canonical identifiers in stable order."""

    return tuple(LANGUAGES)