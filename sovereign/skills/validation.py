
"""Validation of model-generated skill proposals."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Mapping


MAX_PROPOSAL_SIZE = 64 * 1024
MAX_ARGUMENTS = 64
MAX_ARGUMENT_DEPTH = 8


class SkillProposalError(ValueError):
    """Raised when a skill proposal is invalid."""


@dataclass(frozen=True, slots=True)
class SkillProposal:
    skill_name: str
    action: str
    arguments: Mapping[str, Any]
    rationale: str


def _validate_json_value(value: Any, depth: int = 0) -> Any:
    if depth > MAX_ARGUMENT_DEPTH:
        raise SkillProposalError("Proposal nesting exceeds limit.")

    if value is None or isinstance(value, (bool, int, float, str)):
        if isinstance(value, float) and not __import__("math").isfinite(value):
            raise SkillProposalError("Non-finite numbers are forbidden.")

        if isinstance(value, str) and len(value) > 8_000:
            raise SkillProposalError("Proposal string exceeds limit.")

        return value

    if isinstance(value, list):
        if len(value) > MAX_ARGUMENTS:
            raise SkillProposalError("Proposal array exceeds limit.")

        return [
            _validate_json_value(item, depth + 1)
            for item in value
        ]

    if isinstance(value, dict):
        if len(value) > MAX_ARGUMENTS:
            raise SkillProposalError("Proposal object exceeds limit.")

        if not all(isinstance(key, str) for key in value):
            raise SkillProposalError("Object keys must be strings.")

        return {
            key: _validate_json_value(item, depth + 1)
            for key, item in value.items()
        }

    raise SkillProposalError(
        f"Unsupported proposal value: {type(value).__name__}"
    )


def validate_proposal(
    payload: str | Mapping[str, Any],
    *,
    expected_skill: str,
) -> SkillProposal:
    """Validate a JSON proposal without executing it."""

    if isinstance(payload, str):
        if len(payload.encode("utf-8")) > MAX_PROPOSAL_SIZE:
            raise SkillProposalError("Proposal exceeds size limit.")

        try:
            payload = json.loads(payload)
        except json.JSONDecodeError as exc:
            raise SkillProposalError("Invalid proposal JSON.") from exc

    if not isinstance(payload, Mapping):
        raise SkillProposalError("Proposal must be an object.")

    if set(payload) != {
        "skill_name",
        "action",
        "arguments",
        "rationale",
    }:
        raise SkillProposalError("Unexpected proposal fields.")

    skill_name = payload["skill_name"]
    action = payload["action"]
    arguments = payload["arguments"]
    rationale = payload["rationale"]

    if skill_name != expected_skill:
        raise SkillProposalError("Unexpected skill identity.")

    if not isinstance(action, str) or not action.strip():
        raise SkillProposalError("Action must be a non-empty string.")

    if len(action) > 128:
        raise SkillProposalError("Action name exceeds limit.")

    if not isinstance(arguments, Mapping):
        raise SkillProposalError("Arguments must be an object.")

    if not isinstance(rationale, str) or len(rationale) > 4_000:
        raise SkillProposalError("Invalid rationale.")

    validated_arguments = _validate_json_value(dict(arguments))

    return SkillProposal(
        skill_name=skill_name,
        action=action,
        arguments=validated_arguments,
        rationale=rationale,
    )
