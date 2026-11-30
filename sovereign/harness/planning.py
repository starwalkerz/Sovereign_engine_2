
"""Deterministic construction and validation of execution plans."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from sovereign.core.canonical import canonical_json_bytes
from sovereign.harness.context import ContextInput, SkillInput, TaskInput
from sovereign.harness.contracts import CapabilityRequirement, TaskContract
from sovereign.harness.output import Interpretation
from sovereign.harness.validation import validate_interpretation


class PlanStatus(StrEnum):
    READY_FOR_AUTHORIZATION = "ready_for_authorization"
    REJECTED = "rejected"


@dataclass(frozen=True, slots=True)
class PlannedAction:
    ordinal: int
    action_type: str
    payload: object
    evidence_ids: tuple[str, ...]
    rationale: str
    required_capabilities: tuple[CapabilityRequirement, ...]


@dataclass(frozen=True, slots=True)
class PlannedClaim:
    ordinal: int
    proposition: str
    evidence_ids: tuple[str, ...]
    rationale: str


@dataclass(frozen=True, slots=True)
class ExecutionPlan:
    plan_id: str
    task_id: str
    execution_id: str
    expected_state_revision: int
    expected_state_hash: str
    contract_id: str
    contract_version: str
    disposition: str
    summary: str
    actions: tuple[PlannedAction, ...]
    claims: tuple[PlannedClaim, ...]
    capability_requirements: tuple[CapabilityRequirement, ...]
    status: PlanStatus
    violations: tuple[str, ...]


def _payload_size(value: object) -> int:
    """Return canonical payload size, propagating serialization failures."""
    return len(canonical_json_bytes(value).unwrap())


def _collect_requirements(
    actions: tuple[PlannedAction, ...],
) -> tuple[CapabilityRequirement, ...]:
    unique: dict[tuple[str, str, str, str], CapabilityRequirement] = {}

    for action in actions:
        for requirement in action.required_capabilities:
            unique[requirement.key] = requirement

    return tuple(unique[key] for key in sorted(unique))


def build_execution_plan(
    *,
    plan_id: str,
    proposal: Interpretation,
    skill: SkillInput,
    context: ContextInput,
    task: TaskInput,
    contract: TaskContract,
) -> ExecutionPlan:
    """Build a candidate plan without authorizing or executing it."""

    if not isinstance(plan_id, str) or not plan_id.strip():
        raise ValueError("plan_id must be a non-empty string")

    violations: list[str] = []
    rules = contract.action_rules
    skill_actions = set(skill.allowed_action_types)
    available_evidence = set(context.evidence_ids)

    harness_report = validate_interpretation(
        proposal,
        skill,
        context,
    )
    violations.extend(harness_report.violations)

    if len(proposal.actions) > min(skill.max_actions, contract.max_actions):
        violations.append("action count exceeds effective task limit")

    if len(proposal.claims) > min(skill.max_claims, contract.max_claims):
        violations.append("claim count exceeds effective task limit")

    if proposal.capability_requests and not contract.allow_capability_requests:
        violations.append("contract prohibits capability requests")

    planned_actions: list[PlannedAction] = []
    total_payload_bytes = 0

    for index, action in enumerate(proposal.actions):
        rule = rules.get(action.action_type)

        if action.action_type not in skill_actions:
            violations.append(
                f"actions[{index}] is not declared by the active skill"
            )
            continue

        if rule is None:
            violations.append(
                f"actions[{index}] is not permitted by the task contract"
            )
            continue

        if rule.requires_evidence and not action.evidence_ids:
            violations.append(f"actions[{index}] requires evidence")

        unknown = set(action.evidence_ids) - available_evidence
        if unknown:
            violations.append(
                f"actions[{index}] references unavailable evidence: "
                f"{sorted(unknown)}"
            )

        try:
            size = _payload_size(action.payload)
        except Exception:
            violations.append(f"actions[{index}] payload is not canonical")
            continue

        total_payload_bytes += size

        if size > rule.max_payload_bytes:
            violations.append(f"actions[{index}] payload exceeds action limit")

        planned_actions.append(
            PlannedAction(
                ordinal=index,
                action_type=action.action_type,
                payload=action.payload,
                evidence_ids=action.evidence_ids,
                rationale=action.rationale,
                required_capabilities=rule.required_capabilities,
            )
        )

    if total_payload_bytes > contract.max_total_payload_bytes:
        violations.append("combined action payload exceeds contract limit")

    planned_claims: list[PlannedClaim] = []

    for index, claim in enumerate(proposal.claims):
        unknown = set(claim.evidence_ids) - available_evidence

        if unknown:
            violations.append(
                f"claims[{index}] references unavailable evidence: "
                f"{sorted(unknown)}"
            )

        if contract.require_evidence_for_claims and not claim.evidence_ids:
            violations.append(f"claims[{index}] requires evidence")

        planned_claims.append(
            PlannedClaim(
                ordinal=index,
                proposition=claim.proposition,
                evidence_ids=claim.evidence_ids,
                rationale=claim.rationale,
            )
        )

    requirements = _collect_requirements(tuple(planned_actions))

    # Model requests cannot weaken or replace contract requirements.
    requested = {
        (item.capability, item.resource, item.action, item.scope)
        for item in proposal.capability_requests
    }
    required = {item.key for item in requirements}

    unexpected_requests = requested - required

    if unexpected_requests:
        violations.append(
            "proposal requests capabilities not required by the contract"
        )

    status = (
        PlanStatus.REJECTED
        if violations
        else PlanStatus.READY_FOR_AUTHORIZATION
    )

    return ExecutionPlan(
        plan_id=plan_id,
        task_id=task.task_id,
        execution_id=context.execution_id,
        expected_state_revision=context.state_revision,
        expected_state_hash=context.state_hash,
        contract_id=contract.contract_id,
        contract_version=contract.version,
        disposition=proposal.disposition,
        summary=proposal.summary,
        actions=tuple(planned_actions),
        claims=tuple(planned_claims),
        capability_requirements=requirements,
        status=status,
        violations=tuple(violations),
    )
