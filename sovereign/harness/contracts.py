
"""Trusted task contracts governing interpreter proposals."""

from __future__ import annotations

from dataclasses import dataclass


def _required_text(name: str, value: str, limit: int = 512) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")
    if len(value) > limit:
        raise ValueError(f"{name} exceeds {limit} characters")


@dataclass(frozen=True, slots=True)
class CapabilityRequirement:
    capability: str
    resource: str
    action: str
    scope: str

    def __post_init__(self) -> None:
        _required_text("capability", self.capability)
        _required_text("resource", self.resource)
        _required_text("action", self.action)
        _required_text("scope", self.scope)

    @property
    def key(self) -> tuple[str, str, str, str]:
        return (self.capability, self.resource, self.action, self.scope)


@dataclass(frozen=True, slots=True)
class ActionRule:
    action_type: str
    requires_evidence: bool = False
    max_payload_bytes: int = 32_000
    required_capabilities: tuple[CapabilityRequirement, ...] = ()

    def __post_init__(self) -> None:
        _required_text("action_type", self.action_type)
        if (
            isinstance(self.max_payload_bytes, bool)
            or not isinstance(self.max_payload_bytes, int)
            or self.max_payload_bytes < 1
        ):
            raise ValueError("max_payload_bytes must be a positive integer")

        requirements = tuple(self.required_capabilities)
        keys = [item.key for item in requirements]
        if len(set(keys)) != len(keys):
            raise ValueError("duplicate capability requirements")
        object.__setattr__(self, "required_capabilities", requirements)


@dataclass(frozen=True, slots=True)
class TaskContract:
    contract_id: str
    version: str
    allowed_actions: tuple[ActionRule, ...]
    max_actions: int = 16
    max_claims: int = 32
    max_total_payload_bytes: int = 128_000
    allow_capability_requests: bool = True
    require_evidence_for_claims: bool = False

    def __post_init__(self) -> None:
        _required_text("contract_id", self.contract_id)
        _required_text("version", self.version)

        actions = tuple(self.allowed_actions)
        names = [item.action_type for item in actions]
        if len(set(names)) != len(names):
            raise ValueError("action rules must have unique action types")
        object.__setattr__(self, "allowed_actions", actions)

        for name, value in (
            ("max_actions", self.max_actions),
            ("max_claims", self.max_claims),
            ("max_total_payload_bytes", self.max_total_payload_bytes),
        ):
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValueError(f"{name} must be a non-negative integer")

    @property
    def action_rules(self) -> dict[str, ActionRule]:
        return {rule.action_type: rule for rule in self.allowed_actions}
