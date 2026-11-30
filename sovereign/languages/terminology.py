"""Domain terminology registry; suggestions never rewrite source text."""

from __future__ import annotations

from dataclasses import dataclass
from threading import RLock
from types import MappingProxyType
from typing import Mapping

from sovereign.languages.metadata import canonicalize_language


@dataclass(frozen=True, slots=True)
class Term:
    key: str
    translations: Mapping[str, str]
    domain: str | None = None
    description: str | None = None

    def __post_init__(self) -> None:
        if not self.key.strip():
            raise ValueError("Term key cannot be empty.")

        normalized = {
            canonicalize_language(language): translation.strip()
            for language, translation in self.translations.items()
            if isinstance(translation, str) and translation.strip()
        }

        object.__setattr__(
            self,
            "translations",
            MappingProxyType(normalized),
        )


class TerminologyRegistry:
    """Thread-safe terminology store keyed by stable term identifiers."""

    def __init__(self) -> None:
        self._terms: dict[str, Term] = {}
        self._lock = RLock()

    def register(self, term: Term, *, replace: bool = False) -> None:
        with self._lock:
            if term.key in self._terms and not replace:
                raise ValueError(f"Term already registered: {term.key}")

            self._terms[term.key] = term

    def get(self, key: str) -> Term | None:
        with self._lock:
            return self._terms.get(key)

    def translate(self, key: str, language: str) -> str | None:
        term = self.get(key)

        if term is None:
            return None

        return term.translations.get(canonicalize_language(language))

    def snapshot(self) -> Mapping[str, Term]:
        with self._lock:
            return MappingProxyType(dict(self._terms))