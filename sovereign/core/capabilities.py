
"""Capability-based authorization primitives."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class CapabilityAction(StrEnum):
    READ = "read"
    WRITE = "write"
    EXECUTE = "execute"
    INVOKE = "invoke"
    FETCH = "fetch"
    DELEGATE = "delegate"


@dataclass(frozen=True, slots=True)
class CapabilityRequest:
    """A request to perform one operation on one resource."""

    subject: str
    capability: str
    resource: str
    action: CapabilityAction
    scope: str

    def __post_init__(self) -> None:
        for name, value in (
            ("subject", self.subject),
            ("capability", self.capability),
            ("resource", self.resource),
            ("scope", self.scope),
        ):
            if not value.strip():
                raise ValueError(f"{name} cannot be empty")


@dataclass(frozen=True, slots=True)
class CapabilityGrant:
    """A trusted, explicitly issued capability grant."""

    grant_id: str
    issuer: str
    subject: str
    capability: str
    resource: str
    actions: frozenset[CapabilityAction]
    scopes: frozenset[str]
    expires_at: str | None = None

    def __post_init__(self) -> None:
        for name, value in (
            ("grant_id", self.grant_id),
            ("issuer", self.issuer),
            ("subject", self.subject),
            ("capability", self.capability),
            ("resource", self.resource),
        ):
            if not value.strip():
                raise ValueError(f"{name} cannot be empty")

        if not self.actions:
            raise ValueError("A grant must contain at least one action")

        if not self.scopes:
            raise ValueError("A grant must contain at least one scope")

        if not isinstance(self.actions, frozenset):
            object.__setattr__(self, "actions", frozenset(self.actions))

        if not isinstance(self.scopes, frozenset):
            object.__setattr__(self, "scopes", frozenset(self.scopes))

    def matches(self, request: CapabilityRequest) -> bool:
        """Check exact grant coverage for a capability request."""

        if self.subject != request.subject:
            return False

        if self.capability != request.capability:
            return False

        if self.resource != request.resource:
            return False

        if request.action not in self.actions:
            return False

        return request.scope in self.scopes


@dataclass(frozen=True, slots=True)
class CapabilitySet:
    """Immutable collection of grants supplied by a trusted issuer."""

    grants: tuple[CapabilityGrant, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.grants, tuple):
            object.__setattr__(self, "grants", tuple(self.grants))

        grant_ids = [grant.grant_id for grant in self.grants]

        if len(grant_ids) != len(set(grant_ids)):
            raise ValueError("Capability grant IDs must be unique")

    def authorizes(self, request: CapabilityRequest) -> bool:
        return any(grant.matches(request) for grant in self.grants)

    def for_subject(self, subject: str) -> tuple[CapabilityGrant, ...]:
        return tuple(
            grant for grant in self.grants
            if grant.subject == subject
        )
