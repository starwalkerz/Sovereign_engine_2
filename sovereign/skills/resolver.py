
"""Deterministic skill resolution."""

from __future__ import annotations

from dataclasses import dataclass

from sovereign.skills.manifest import SkillManifest
from sovereign.skills.registry import (
    SkillRegistry,
    SkillRegistryError,
)


class SkillResolutionError(ValueError):
    """Raised when a skill cannot be resolved."""


@dataclass(frozen=True, slots=True)
class SkillResolution:
    manifest: SkillManifest
    requested_domain: str | None
    matched_by: str


class SkillResolver:
    """Resolve skills using registered metadata only."""

    def __init__(self, registry: SkillRegistry) -> None:
        self.registry = registry

    def resolve(
        self,
        *,
        skill_name: str | None = None,
        domain: str | None = None,
    ) -> SkillResolution:
        """Resolve an explicit skill or a unique domain match."""

        if skill_name is not None:
            if not isinstance(skill_name, str) or not skill_name.strip():
                raise SkillResolutionError(
                    "Skill name cannot be empty."
                )

            try:
                manifest = self.registry.require(skill_name.strip())
            except SkillRegistryError as exc:
                raise SkillResolutionError(str(exc)) from exc

            return SkillResolution(
                manifest=manifest,
                requested_domain=domain,
                matched_by="explicit_name",
            )

        if domain is None or not isinstance(domain, str):
            raise SkillResolutionError(
                "An explicit skill name or domain is required."
            )

        normalized_domain = domain.strip().lower()

        if not normalized_domain:
            raise SkillResolutionError(
                "Domain cannot be empty."
            )

        snapshot = self.registry.snapshot()

        matches = [
            manifest
            for manifest in snapshot.skills.values()
            if manifest.metadata.get("domain") == normalized_domain
        ]

        if not matches:
            raise SkillResolutionError(
                f"No registered skill for domain: {normalized_domain}"
            )

        if len(matches) > 1:
            raise SkillResolutionError(
                f"Ambiguous domain: {normalized_domain}. "
                "An explicit skill name is required."
            )

        return SkillResolution(
            manifest=matches[0],
            requested_domain=normalized_domain,
            matched_by="domain",
        )
