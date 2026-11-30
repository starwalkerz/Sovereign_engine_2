
"""Deterministic validation of interpreter proposals."""

from __future__ import annotations

from dataclasses import dataclass

from sovereign.harness.context import ContextInput, SkillInput
from sovereign.harness.output import Interpretation, ProposalError


@dataclass(frozen=True, slots=True)
class ValidationReport:
    accepted: bool
    violations: tuple[str, ...]


def validate_interpretation(
    proposal: Interpretation,
    skill: SkillInput,
    context: ContextInput,
) -> ValidationReport:
    violations: list[str] = []

    if len(proposal.actions) > skill.max_actions:
        violations.append("proposal exceeds skill action limit")
    if len(proposal.claims) > skill.max_claims:
        violations.append("proposal exceeds skill claim limit")

    allowed_actions = set(skill.allowed_action_types)
    available_evidence = set(context.evidence_ids)

    for index, action in enumerate(proposal.actions):
        if action.action_type not in allowed_actions:
            violations.append(
                f"actions[{index}] uses undeclared action type "
                f"{action.action_type!r}"
            )
        unknown = set(action.evidence_ids) - available_evidence
        if unknown:
            violations.append(
                f"actions[{index}] references unavailable evidence: "
                f"{sorted(unknown)}"
            )

    for index, claim in enumerate(proposal.claims):
        unknown = set(claim.evidence_ids) - available_evidence
        if unknown:
            violations.append(
                f"claims[{index}] references unavailable evidence: "
                f"{sorted(unknown)}"
            )

    # Capability requests are intentionally not authorized here.
    # They are merely carried forward for a separate policy decision.

    return ValidationReport(
        accepted=not violations,
        violations=tuple(violations),
    )
