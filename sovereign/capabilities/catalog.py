
"""Versioned domain, skill and integration manifests."""

from __future__ import annotations

import re
import threading
from dataclasses import dataclass

from sovereign.harness.context import SkillInput
from sovereign.harness.contracts import CapabilityRequirement


_IDENTIFIER = re.compile(r"^[a-z][a-z0-9]*(?:[._-][a-z0-9]+)*$")


def _identifier(name: str, value: str) -> None:
    if not isinstance(value, str) or not _IDENTIFIER.fullmatch(value):
        raise ValueError(f"{name} must be a normalized identifier")


def _description(name: str, value: str) -> None:
    if not isinstance(value, str) or not value.strip() or len(value) > 32_000:
        raise ValueError(f"{name} must be non-empty text within 32000 characters")


def _unique(name: str, values: tuple[str, ...]) -> tuple[str, ...]:
    result = tuple(values)
    for value in result:
        _identifier(name, value)
    if len(set(result)) != len(result):
        raise ValueError(f"{name} must not contain duplicates")
    return result


@dataclass(frozen=True, slots=True)
class SkillDefinition:
    skill_id: str
    domain_id: str
    version: str
    description: str
    instructions: str
    allowed_action_types: tuple[str, ...]
    max_actions: int = 16
    max_claims: int = 32

    def __post_init__(self) -> None:
        _identifier("skill_id", self.skill_id)
        _identifier("domain_id", self.domain_id)
        _description("version", self.version)
        _description("description", self.description)
        _description("instructions", self.instructions)
        object.__setattr__(
            self,
            "allowed_action_types",
            _unique("allowed_action_types", self.allowed_action_types),
        )

        for name, value in (
            ("max_actions", self.max_actions),
            ("max_claims", self.max_claims),
        ):
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValueError(f"{name} must be a non-negative integer")

    def to_input(self, domain: DomainDefinition) -> SkillInput:
        if domain.domain_id != self.domain_id:
            raise ValueError("skill does not belong to the supplied domain")

        return SkillInput(
            skill_id=self.skill_id,
            version=self.version,
            instructions=self.instructions,
            allowed_action_types=self.allowed_action_types,
            max_actions=self.max_actions,
            max_claims=self.max_claims,
            domain_id=domain.domain_id,
            domain_description=domain.description,
        )


@dataclass(frozen=True, slots=True)
class IntegrationDefinition:
    integration_id: str
    version: str
    description: str
    action_types: tuple[str, ...]
    required_capabilities: tuple[CapabilityRequirement, ...] = ()

    def __post_init__(self) -> None:
        _identifier("integration_id", self.integration_id)
        _description("version", self.version)
        _description("description", self.description)
        object.__setattr__(
            self,
            "action_types",
            _unique("action_types", self.action_types),
        )

        requirements = tuple(self.required_capabilities)
        if any(
            not isinstance(item, CapabilityRequirement)
            for item in requirements
        ):
            raise ValueError("invalid required capability entry")
        if len({item.key for item in requirements}) != len(requirements):
            raise ValueError("duplicate integration capability requirements")
        object.__setattr__(self, "required_capabilities", requirements)


@dataclass(frozen=True, slots=True)
class DomainDefinition:
    domain_id: str
    version: str
    description: str
    skill_ids: tuple[str, ...]
    integration_ids: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        _identifier("domain_id", self.domain_id)
        _description("version", self.version)
        _description("description", self.description)
        object.__setattr__(
            self,
            "skill_ids",
            _unique("skill_ids", self.skill_ids),
        )
        object.__setattr__(
            self,
            "integration_ids",
            _unique("integration_ids", self.integration_ids),
        )


class CapabilityCatalog:
    """Thread-safe manifest registry, immutable after sealing."""

    def __init__(self) -> None:
        self._domains: dict[str, DomainDefinition] = {}
        self._skills: dict[str, SkillDefinition] = {}
        self._integrations: dict[str, IntegrationDefinition] = {}
        self._sealed = False
        self._lock = threading.RLock()

    def _ensure_open(self) -> None:
        if self._sealed:
            raise RuntimeError("capability catalog is sealed")

    def register_domain(self, definition: DomainDefinition) -> None:
        with self._lock:
            self._ensure_open()
            if definition.domain_id in self._domains:
                raise ValueError(f"duplicate domain: {definition.domain_id}")
            self._domains[definition.domain_id] = definition

    def register_skill(self, definition: SkillDefinition) -> None:
        with self._lock:
            self._ensure_open()
            if definition.skill_id in self._skills:
                raise ValueError(f"duplicate skill: {definition.skill_id}")
            self._skills[definition.skill_id] = definition

    def register_integration(
        self,
        definition: IntegrationDefinition,
    ) -> None:
        with self._lock:
            self._ensure_open()
            if definition.integration_id in self._integrations:
                raise ValueError(
                    f"duplicate integration: {definition.integration_id}"
                )
            self._integrations[definition.integration_id] = definition

    def seal(self) -> None:
        with self._lock:
            self._ensure_open()

            for domain in self._domains.values():
                for skill_id in domain.skill_ids:
                    skill = self._skills.get(skill_id)
                    if skill is None or skill.domain_id != domain.domain_id:
                        raise ValueError(
                            f"domain {domain.domain_id} has invalid skill "
                            f"reference {skill_id}"
                        )

                missing = set(domain.integration_ids) - self._integrations.keys()
                if missing:
                    raise ValueError(
                        f"domain {domain.domain_id} references unknown "
                        f"integrations: {sorted(missing)}"
                    )

            action_owners: dict[str, str] = {}
            for integration in self._integrations.values():
                for action_type in integration.action_types:
                    previous = action_owners.get(action_type)
                    if previous is not None:
                        raise ValueError(
                            f"action type {action_type!r} is declared by "
                            f"both {previous!r} and "
                            f"{integration.integration_id!r}"
                        )
                    action_owners[action_type] = integration.integration_id

            self._sealed = True

    @property
    def sealed(self) -> bool:
        return self._sealed

    def resolve_domain(self, domain_id: str) -> DomainDefinition | None:
        return self._domains.get(domain_id)

    def resolve_skill(self, skill_id: str) -> SkillDefinition | None:
        return self._skills.get(skill_id)

    def resolve_integration(
        self,
        integration_id: str,
    ) -> IntegrationDefinition | None:
        return self._integrations.get(integration_id)

    def skills_for_domain(
        self,
        domain_id: str,
    ) -> tuple[SkillDefinition, ...]:
        domain = self._domains.get(domain_id)
        if domain is None:
            raise KeyError(f"unknown domain: {domain_id}")
        return tuple(self._skills[item] for item in domain.skill_ids)

    def integrations_for_domain(
        self,
        domain_id: str,
    ) -> tuple[IntegrationDefinition, ...]:
        domain = self._domains.get(domain_id)
        if domain is None:
            raise KeyError(f"unknown domain: {domain_id}")
        return tuple(
            self._integrations[item] for item in domain.integration_ids
        )
