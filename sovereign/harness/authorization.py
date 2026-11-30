
"""Authorization boundary for deterministic execution plans."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from sovereign.harness.planning import ExecutionPlan, PlanStatus


@dataclass(frozen=True, slots=True)
class AuthorizationDecision:
    authorized: bool
    plan_id: str
    reservation_id: str | None
    policy_version: str
    reason: str


class PlanAuthorizer(Protocol):
    """Trusted runtime policy adapter.

    Implementations must not execute actions. Authorization and resource
    reservation must be atomic from the caller's perspective.
    """

    def authorize_and_reserve(
        self,
        plan: ExecutionPlan,
    ) -> AuthorizationDecision:
        ...


def authorize_plan(
    plan: ExecutionPlan,
    authorizer: PlanAuthorizer,
) -> AuthorizationDecision:
    """Authorize a candidate plan through a trusted policy adapter."""

    if plan.status is not PlanStatus.READY_FOR_AUTHORIZATION:
        return AuthorizationDecision(
            authorized=False,
            plan_id=plan.plan_id,
            reservation_id=None,
            policy_version="not-evaluated",
            reason="plan is not eligible for authorization",
        )

    decision = authorizer.authorize_and_reserve(plan)

    if decision.plan_id != plan.plan_id:
        raise ValueError("authorizer returned a decision for another plan")

    if decision.authorized and not decision.reservation_id:
        raise ValueError(
            "authorized decision must include a resource reservation"
        )

    if not decision.authorized and decision.reservation_id is not None:
        raise ValueError(
            "denied decision must not retain a resource reservation"
        )

    return decision
