
from dataclasses import replace

import pytest

from sovereign.harness.authorization import (
    AuthorizationDecision,
    authorize_plan,
)
from sovereign.harness.planning import PlanStatus
from test_planning import inputs, proposal_with_action
from sovereign.harness.planning import build_execution_plan


class AllowAuthorizer:
    def authorize_and_reserve(self, plan):
        return AuthorizationDecision(
            authorized=True,
            plan_id=plan.plan_id,
            reservation_id="reservation-01",
            policy_version="test-policy-1",
            reason="Authorized by test policy.",
        )


class DenyAuthorizer:
    def authorize_and_reserve(self, plan):
        return AuthorizationDecision(
            authorized=False,
            plan_id=plan.plan_id,
            reservation_id=None,
            policy_version="test-policy-1",
            reason="Capability not granted.",
        )


def candidate_plan():
    skill, context, task, contract = inputs()
    return build_execution_plan(
        plan_id="plan-auth-01",
        proposal=proposal_with_action(),
        skill=skill,
        context=context,
        task=task,
        contract=contract,
    )


def test_authorized_plan_requires_reservation():
    decision = authorize_plan(candidate_plan(), AllowAuthorizer())

    assert decision.authorized
    assert decision.reservation_id == "reservation-01"


def test_denied_plan_has_no_reservation():
    decision = authorize_plan(candidate_plan(), DenyAuthorizer())

    assert not decision.authorized
    assert decision.reservation_id is None


def test_rejected_plan_never_reaches_authorizer():
    plan = replace(
        candidate_plan(),
        status=PlanStatus.REJECTED,
        violations=("test rejection",),
    )

    class MustNotBeCalled:
        def authorize_and_reserve(self, plan):
            raise AssertionError("authorizer must not be called")

    decision = authorize_plan(plan, MustNotBeCalled())

    assert not decision.authorized
    assert decision.reservation_id is None


def test_authorizer_cannot_authorize_another_plan():
    class WrongPlanAuthorizer:
        def authorize_and_reserve(self, plan):
            return AuthorizationDecision(
                authorized=True,
                plan_id="different-plan",
                reservation_id="reservation-01",
                policy_version="test-policy-1",
                reason="Wrong plan.",
            )

    with pytest.raises(ValueError):
        authorize_plan(candidate_plan(), WrongPlanAuthorizer())


def test_authorized_decision_without_reservation_is_invalid():
    class MissingReservationAuthorizer:
        def authorize_and_reserve(self, plan):
            return AuthorizationDecision(
                authorized=True,
                plan_id=plan.plan_id,
                reservation_id=None,
                policy_version="test-policy-1",
                reason="Invalid test result.",
            )

    with pytest.raises(ValueError):
        authorize_plan(candidate_plan(), MissingReservationAuthorizer())
