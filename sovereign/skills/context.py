
"""Bounded, immutable context for skill interpretation."""

from __future__ import annotations

from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, Mapping

from sovereign.skills.loader import LoadedSkill


SUPPORTED_LANGUAGES = frozenset({
    "fi-FI",
    "sv-SE",
    "en",
    "sw",
})

MAX_INPUT_LENGTH = 32_000
MAX_CONTEXT_ITEMS = 64
MAX_CONTEXT_VALUE_LENGTH = 8_000


class SkillContextError(ValueError):
    """Raised when skill context is invalid."""


def _freeze_value(value: Any) -> Any:
    if isinstance(value, Mapping):
        if len(value) > MAX_CONTEXT_ITEMS:
            raise SkillContextError("Too many context fields.")

        return MappingProxyType({
            str(key): _freeze_value(item)
            for key, item in value.items()
        })

    if isinstance(value, (list, tuple)):
        if len(value) > MAX_CONTEXT_ITEMS:
            raise SkillContextError("Context collection too large.")

        return tuple(_freeze_value(item) for item in value)

    if value is None or isinstance(value, (str, int, float, bool)):
        if isinstance(value, str) and len(value) > MAX_CONTEXT_VALUE_LENGTH:
            raise SkillContextError("Context value exceeds size limit.")
        return value

    raise SkillContextError(
        f"Unsupported context value: {type(value).__name__}"
    )


@dataclass(frozen=True, slots=True)
class SkillContext:
    skill: LoadedSkill
    user_input: str
    language: str
    domain: str
    data: Mapping[str, Any] = field(default_factory=dict)

    @classmethod
    def create(
        cls,
        *,
        skill: LoadedSkill,
        user_input: str,
        language: str,
        domain: str,
        data: Mapping[str, Any] | None = None,
    ) -> "SkillContext":
        if not isinstance(user_input, str) or not user_input.strip():
            raise SkillContextError("User input cannot be empty.")

        if len(user_input) > MAX_INPUT_LENGTH:
            raise SkillContextError("User input exceeds size limit.")

        if language not in SUPPORTED_LANGUAGES:
            raise SkillContextError(
                f"Unsupported language: {language}"
            )

        if not isinstance(domain, str) or not domain.strip():
            raise SkillContextError("Domain cannot be empty.")

        if skill.manifest.metadata.get("domain") != domain:
            raise SkillContextError(
                "Skill does not match the requested domain."
            )

        frozen_data = _freeze_value(data or {})

        return cls(
            skill=skill,
            user_input=user_input,
            language=language,
            domain=domain,
            data=frozen_data,
        )
