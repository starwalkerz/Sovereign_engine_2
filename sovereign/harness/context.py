
"""Immutable, bounded inputs supplied to an interpreter."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sovereign.core.canonical import normalize_json
from sovereign.harness.language import LanguageContext


def _require_text(name: str, value: str, *, max_length: int = 32_000) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")
    if len(value) > max_length:
        raise ValueError(f"{name} exceeds {max_length} characters")


@dataclass(frozen=True, slots=True)
class SkillInput:
    """Resolved skill instructions; these are trusted runtime inputs."""

    skill_id: str
    version: str
    instructions: str
    allowed_action_types: tuple[str, ...]
    max_actions: int = 16
    max_claims: int = 32
    domain_id: str = "general"
    domain_description: str = ""

    def __post_init__(self) -> None:
        _require_text("skill_id", self.skill_id, max_length=256)
        _require_text("version", self.version, max_length=128)
        _require_text("instructions", self.instructions)
        _require_text("domain_id", self.domain_id, max_length=256)

        if self.domain_description:
            _require_text(
                "domain_description",
                self.domain_description,
                max_length=8_000,
            )

        actions = tuple(self.allowed_action_types)
        if any(not isinstance(item, str) or not item.strip() for item in actions):
            raise ValueError(
                "allowed_action_types must contain non-empty strings"
            )
        if len(set(actions)) != len(actions):
            raise ValueError("allowed_action_types must not contain duplicates")

        for name, value in (
            ("max_actions", self.max_actions),
            ("max_claims", self.max_claims),
        ):
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValueError(f"{name} must be a non-negative integer")

        object.__setattr__(self, "allowed_action_types", actions)


@dataclass(frozen=True, slots=True)
class ContextInput:
    """Read-only context projection; never a live mutable kernel state."""

    execution_id: str
    state_revision: int
    state_hash: str
    evidence_ids: tuple[str, ...]
    payload: Any

    def __post_init__(self) -> None:
        _require_text("execution_id", self.execution_id, max_length=256)
        _require_text("state_hash", self.state_hash, max_length=256)

        if (
            isinstance(self.state_revision, bool)
            or not isinstance(self.state_revision, int)
            or self.state_revision < 0
        ):
            raise ValueError("state_revision must be a non-negative integer")

        evidence_ids = tuple(self.evidence_ids)
        if any(not isinstance(item, str) or not item.strip() for item in evidence_ids):
            raise ValueError("evidence_ids must contain non-empty strings")
        if len(set(evidence_ids)) != len(evidence_ids):
            raise ValueError("evidence_ids must not contain duplicates")

        object.__setattr__(self, "evidence_ids", evidence_ids)
        object.__setattr__(self, "payload", normalize_json(self.payload).unwrap())


@dataclass(frozen=True, slots=True)
class TaskInput:
    """A bounded task description, not an execution authority."""

    task_id: str
    objective: str
    input_data: Any
    language: LanguageContext = LanguageContext()

    def __post_init__(self) -> None:
        _require_text("task_id", self.task_id, max_length=256)
        _require_text("objective", self.objective)

        if not isinstance(self.language, LanguageContext):
            raise TypeError("language must be a LanguageContext")

        object.__setattr__(
            self,
            "input_data",
            normalize_json(self.input_data).unwrap(),
        )
