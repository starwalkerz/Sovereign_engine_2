
"""Versioned catalog for domains, skills, and integrations."""

from __future__ import annotations

import re
import threading
from dataclasses import dataclass
from typing import Final

from sovereign.harness.context import SkillInput
from sovereign.harness.contracts import CapabilityRequirement


_IDENTIFIER: Final[re.Pattern[str]] = re.compile(
    r"^[a-z][a-z0-9]*(?:[._-][a-z0-9]+)*$"
)


def _require_text(name: str, value: str, limit: int = 32_000) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be non-empty text")
    if len(value) > limit:
        raise ValueError(f"{name} exceeds {limit} characters")


def _require_identifier(name: str, value: str) -> None:
    _require_text(name, value, 256)
    if not _IDENTIFIER.fullmatch(value):
        raise ValueError(f"{name} must be a normalized identifier")


def _unique_strings(name: str, values: tuple[str, ...]) -> tuple[str, ...]:
    result = tuple(values)
    for value in result:
        _require_identifier(name, value)
    if len(set(result)) != len(result):
        raise ValueError(f"{name} must not contain duplicates")
    return result


@dataclass(frozen=True, slots=True)
class SkillDefinition:
    """Trusted, versioned instructions and action limits for one skill."""

    skill_id: str
    version: str
    description: str
    instructions: str
    allowed_action_types: tuple[str, ...]
    max_actions: int = 16
    max_claims: int = 32

    def __post_init__(self) -> None:
        _require_identifier("skill_id", self.skill_id)
        _require_text("version", self.version, 128)
        _require_text("description", self.description)
        _require_text("instructions", self.instructions)
        object.__setattr__(
            self,
            "allowed_action_types",
            _unique_strings("allowed_action_types", self.allowed_action_types),
        )

        for name, value in (
            ("max_actions", self.max_actions),
            ("max_claims", self.max_claims),
        ):
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValueError(f"{name} must be a non-negative integer")

    def to_input(self) -> SkillInput:
        """Create the trusted skill projection consumed by the harness."""
        return SkillInput(
            skill_id=self.skill_id,
            version=self.version,
            instructions=self.instructions,
            allowed_action_types=self.allowed_action_types,
            max_actions=self.max_actions,
            max_claims=self.max_claims,
        )


@dataclass(frozen=True, slots=True)
class IntegrationDefinition:
    """Declarative description of a trusted integration adapter.

    This manifest does not install code, grant permissions, or connect
    to an external service. Those operations require explicit startup
    configuration and authorization.
    """

    integration_id: str
    version: str
    description: str
    action_types: tuple[str, ...]
    required_capabilities: tuple[CapabilityRequirement, ...] = ()

    def __post_init__(self) -> None:
        _require_identifier("integration_id", self.integration_id)
        _require_text("version", self.version, 128)
        _require_text("description", self.description)

        object.__setattr__(
            self,
            "action_types",
            _unique_strings("action_types", self.action_types),
        )

        capabilities = tuple(self.required_capabilities)
        if any(
            not isinstance(item, CapabilityRequirement)
            for item in capabilities
        ):
            raise ValueError("required_capabilities contains an invalid entry")

        keys = [item.key for item in capabilities]
        if len(set(keys)) != len(keys):
            raise ValueError("required_capabilities contains duplicates")

        object.__setattr__(self, "required_capabilities", capabilities)


@dataclass(frozen=True, slots=True)
class DomainDefinition:
    """A bounded operating domain composed from registered skills."""

    domain_id: str
    version: str
    description: str
    skill_ids: tuple[str, ...]
    integration_ids: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        _require_identifier("domain_id", self.domain_id)
        _require_text("version", self.version, 128)
        _require_text("description", self.description)

        object.__setattr__(
            self,
            "skill_ids",
            _unique_strings("skill_ids", self.skill_ids),
        )
        object.__setattr__(
            self,
            "integration_ids",
            _unique_strings("integration_ids", self.integration_ids),
        )


class CapabilityCatalog:
    """Thread-safe catalog sealed before runtime use."""

    def __init__(self) -> None:
        self._domains: dict[str, DomainDefinition] = {}
        self._skills: dict[str, SkillDefinition] = {}
        self._integrations: dict[str, IntegrationDefinition] = {}
        self._sealed = False
        self._lock = threading.RLock()

    def _ensure_open(self) -> None:
        if self._sealed:
            raise RuntimeError("capability catalog is sealed")

    def register_domain(self, domain: DomainDefinition) -> None:
        with self._lock:
            self._ensure_open()
            if domain.domain_id in self._domains:
                raise ValueError(f"duplicate domain: {domain.domain_id}")
            self._domains[domain.domain_id] = domain

    def register_skill(self, skill: SkillDefinition) -> None:
        with self._lock:
            self._ensure_open()
            if skill.skill_id in self._skills:
                raise ValueError(f"duplicate skill: {skill.skill_id}")
            self._skills[skill.skill_id] = skill

    def register_integration(
        self,
        integration: IntegrationDefinition,
    ) -> None:
        with self._lock:
            self._ensure_open()
            if integration.integration_id in self._integrations:
                raise ValueError(
                    f"duplicate integration: {integration.integration_id}"
                )
            self._integrations[integration.integration_id] = integration

    def seal(self) -> None:
        """Validate all references and make the catalog immutable."""
        with self._lock:
            self._ensure_open()

            for domain in self._domains.values():
                missing_skills = set(domain.skill_ids) - self._skills.keys()
                missing_integrations = (
                    set(domain.integration_ids) - self._integrations.keys()
                )

                if missing_skills:
                    raise ValueError(
                        f"domain {domain.domain_id} references unknown skills: "
                        f"{sorted(missing_skills)}"
                    )

                if missing_integrations:
                    raise ValueError(
                        f"domain {domain.domain_id} references unknown "
                        f"integrations: {sorted(missing_integrations)}"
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
        with self._lock:
            return self._sealed

    def resolve_domain(self, domain_id: str) -> DomainDefinition | None:
        with self._lock:
            return self._domains.get(domain_id)

    def resolve_skill(self, skill_id: str) -> SkillDefinition | None:
        with self._lock:
            return self._skills.get(skill_id)

    def resolve_integration(
        self,
        integration_id: str,
    ) -> IntegrationDefinition | None:
        with self._lock:
            return self._integrations.get(integration_id)

    def skills_for_domain(
        self,
        domain_id: str,
    ) -> tuple[SkillDefinition, ...]:
        with self._lock:
            domain = self._domains.get(domain_id)
            if domain is None:
                raise KeyError(f"unknown domain: {domain_id}")
            return tuple(self._skills[item] for item in domain.skill_ids)

    def integrations_for_domain(
        self,
        domain_id: str,
    ) -> tuple[IntegrationDefinition, ...]:
        with self._lock:
            domain = self._domains.get(domain_id)
            if domain is None:
                raise KeyError(f"unknown domain: {domain_id}")
            return tuple(
                self._integrations[item] for item in domain.integration_ids
            )
