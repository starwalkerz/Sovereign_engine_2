
"""Deny-by-default policy evaluation."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from sovereign.core.budgets import Budget, Resource
from sovereign.core.capabilities import (
    CapabilityRequest,
    CapabilitySet,
)
from sovereign.core.errors import Error, ErrorCode
from sovereign.core.result import Err, Ok, Result


@dataclass(frozen=True, slots=True)
class PolicyDecision:
    """Result of evaluating an authorization request."""

    allowed: bool
    reason_code: str
    message: str
    grant_id: str | None = None


@dataclass(frozen=True, slots=True)
class AuthorizationResult:
    """Authorization decision and budget after any reservation."""

    decision: PolicyDecision
    budget: Budget

    @property
    def allowed(self) -> bool:
        return self.decision.allowed


def _parse_aware_timestamp(value: str) -> datetime | None:
    """Parse an ISO-8601 timestamp that includes a timezone."""
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None

    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None

    return parsed


def evaluate_capability(
    request: CapabilityRequest,
    capability_set: CapabilitySet,
    *,
    now: str,
) -> PolicyDecision:
    """Evaluate one request using trusted grants and runtime time."""

    current_time = _parse_aware_timestamp(now)

    if current_time is None:
        return PolicyDecision(
            allowed=False,
            reason_code="INVALID_RUNTIME_TIME",
            message="Runtime supplied an invalid or timezone-naive time.",
        )

    matching = [
        grant
        for grant in capability_set.grants
        if (
            grant.subject == request.subject
            and grant.capability == request.capability
            and grant.resource == request.resource
            and request.action in grant.actions
            and request.scope in grant.scopes
        )
    ]

    if not matching:
        return PolicyDecision(
            allowed=False,
            reason_code="NO_MATCHING_GRANT",
            message="No trusted grant authorizes this operation.",
        )

    for grant in matching:
        if grant.expires_at is None:
            return PolicyDecision(
                allowed=True,
                reason_code="AUTHORIZED",
                message="A matching trusted capability grant was found.",
                grant_id=grant.grant_id,
            )

        expiry = _parse_aware_timestamp(grant.expires_at)

        if expiry is None:
            continue

        if current_time < expiry:
            return PolicyDecision(
                allowed=True,
                reason_code="AUTHORIZED",
                message="A matching unexpired capability grant was found.",
                grant_id=grant.grant_id,
            )

    return PolicyDecision(
        allowed=False,
        reason_code="GRANT_EXPIRED_OR_INVALID",
        message="Matching grants are expired or have invalid expiry times.",
    )


def authorize_and_reserve(
    request: CapabilityRequest,
    capability_set: CapabilitySet,
    budget: Budget,
    *,
    now: str,
    reservation: dict[Resource, int] | None = None,
) -> Result[AuthorizationResult, Error]:
    """Authorize an operation and atomically reserve its resources."""

    decision = evaluate_capability(
        request,
        capability_set,
        now=now,
    )

    if not decision.allowed:
        return Ok(
            AuthorizationResult(
                decision=decision,
                budget=budget,
            )
        )

    if not reservation:
        return Ok(
            AuthorizationResult(
                decision=decision,
                budget=budget,
            )
        )

    reserved = budget.consume_many(reservation)

    if reserved.is_err():
        return Err(reserved.unwrap_err())

    return Ok(
        AuthorizationResult(
            decision=decision,
            budget=reserved.unwrap(),
        )
    )
