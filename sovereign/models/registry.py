
"""Explicit capability profiles and model selection."""

from __future__ import annotations

import re
from dataclasses import dataclass

from sovereign.harness.language import validate_language_tag


_IDENTIFIER = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._:/-]{0,127}$")


class ModelRoutingError(RuntimeError):
    """No configured model can satisfy a routing request."""


@dataclass(frozen=True, slots=True)
class ModelProfile:
    """Operator-verified capabilities of one local Ollama model.

    Language entries represent evaluated language capabilities, not
    assumptions inferred from model names or parameter counts.
    """

    name: str
    parameter_count_b: int
    context_window: int
    domains: tuple[str, ...]
    skills: tuple[str, ...]
    languages: tuple[str, ...] = ()
    multilingual: bool = False
    supports_json: bool = True
    enabled: bool = True
    max_output_tokens: int = 4096

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not _IDENTIFIER.fullmatch(self.name):
            raise ValueError("invalid Ollama model name")

        if (
            isinstance(self.parameter_count_b, bool)
            or not isinstance(self.parameter_count_b, int)
            or not 7 <= self.parameter_count_b <= 32
        ):
            raise ValueError("parameter_count_b must be between 7 and 32")

        for field_name, value in (
            ("context_window", self.context_window),
            ("max_output_tokens", self.max_output_tokens),
        ):
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise ValueError(f"{field_name} must be positive")

        for field_name in ("domains", "skills"):
            values = tuple(getattr(self, field_name))
            if not values or any(
                not isinstance(item, str) or not item.strip()
                for item in values
            ):
                raise ValueError(f"{field_name} must contain explicit entries")
            if len(set(values)) != len(values):
                raise ValueError(f"{field_name} contains duplicates")
            object.__setattr__(self, field_name, values)

        languages = tuple(
            validate_language_tag(item) for item in self.languages
        )
        if len(set(item.lower() for item in languages)) != len(languages):
            raise ValueError("languages contains duplicates")
        object.__setattr__(self, "languages", languages)

    def supports_task(self, domain: str, skill: str) -> bool:
        return (
            ("*" in self.domains or domain in self.domains)
            and ("*" in self.skills or skill in self.skills)
        )

    def supports_language(self, language: str) -> bool:
        if language == "und":
            return self.multilingual

        requested = language.lower()
        for supported in self.languages:
            candidate = supported.lower()
            if requested == candidate or requested.startswith(candidate + "-"):
                return True
        return False


@dataclass(frozen=True, slots=True)
class ModelSelection:
    profile: ModelProfile
    language_verified: bool


class ModelRegistry:
    """In-memory registry populated by explicit operator configuration."""

    def __init__(self) -> None:
        self._profiles: dict[str, ModelProfile] = {}
        self._sealed = False

    def register(self, profile: ModelProfile) -> None:
        if self._sealed:
            raise RuntimeError("model registry is sealed")
        if profile.name in self._profiles:
            raise ValueError(f"duplicate model profile: {profile.name}")
        self._profiles[profile.name] = profile

    def seal(self) -> None:
        if not self._profiles:
            raise ValueError("cannot seal an empty model registry")
        self._sealed = True

    @property
    def sealed(self) -> bool:
        return self._sealed

    def profiles(self) -> tuple[ModelProfile, ...]:
        return tuple(self._profiles.values())

    def resolve(self, name: str) -> ModelProfile | None:
        return self._profiles.get(name)


class ModelRouter:
    """Select models using declared capabilities and language evaluation."""

    def __init__(
        self,
        registry: ModelRegistry,
        *,
        allow_unverified_language: bool = True,
    ) -> None:
        if not registry.sealed:
            raise ValueError("model registry must be sealed before routing")
        self._registry = registry
        self._allow_unverified_language = allow_unverified_language

    def route(
        self,
        *,
        domain: str,
        skill: str,
        language: str,
    ) -> tuple[ModelSelection, ...]:
        language = validate_language_tag(language)

        candidates: list[ModelSelection] = []
        for profile in self._registry.profiles():
            if not profile.enabled or not profile.supports_json:
                continue
            if not profile.supports_task(domain, skill):
                continue

            verified = profile.supports_language(language)
            if language != "und" and not verified:
                if not self._allow_unverified_language or not profile.multilingual:
                    continue

            candidates.append(
                ModelSelection(profile=profile, language_verified=verified)
            )

        candidates.sort(
            key=lambda item: (
                not item.language_verified,
                -item.profile.parameter_count_b,
                -item.profile.context_window,
                item.profile.name,
            )
        )

        if not candidates:
            raise ModelRoutingError(
                f"no eligible local model for domain={domain!r}, "
                f"skill={skill!r}, language={language!r}"
            )

        return tuple(candidates)
