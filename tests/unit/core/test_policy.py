
from sovereign.core.budgets import Budget, BudgetLimits, Resource
from sovereign.core.capabilities import (
    CapabilityAction,
    CapabilityGrant,
    CapabilityRequest,
    CapabilitySet,
)
from sovereign.core.policy import (
    authorize_and_reserve,
    evaluate_capability,
)


NOW = "2026-11-30T12:00:00+00:00"


def make_request():
    return CapabilityRequest(
        subject="skill:research",
        capability="filesystem.read",
        resource="workspace",
        action=CapabilityAction.READ,
        scope="documents/report.txt",
    )


def make_grant(
    *,
    expires_at=None,
    scopes=None,
):
    return CapabilityGrant(
        grant_id="grant-001",
        issuer="administrator",
        subject="skill:research",
        capability="filesystem.read",
        resource="workspace",
        actions=frozenset({CapabilityAction.READ}),
        scopes=frozenset(
            scopes or {"documents/report.txt"}
        ),
        expires_at=expires_at,
    )


def make_budget():
    return Budget(
        limits=BudgetLimits(
            steps=10,
            model_calls=2,
            input_tokens=1000,
            output_tokens=1000,
            total_tokens=2000,
            bytes=10000,
            delegation_depth=2,
            wall_time_ms=10000,
        )
    )


def test_matching_grant_authorizes():
    decision = evaluate_capability(
        make_request(),
        CapabilitySet((make_grant(),)),
        now=NOW,
    )

    assert decision.allowed is True
    assert decision.reason_code == "AUTHORIZED"
    assert decision.grant_id == "grant-001"


def test_missing_grant_denies():
    decision = evaluate_capability(
        make_request(),
        CapabilitySet(),
        now=NOW,
    )

    assert decision.allowed is False
    assert decision.reason_code == "NO_MATCHING_GRANT"


def test_wrong_subject_denies():
    grant = CapabilityGrant(
        grant_id="grant-002",
        issuer="administrator",
        subject="skill:other",
        capability="filesystem.read",
        resource="workspace",
        actions=frozenset({CapabilityAction.READ}),
        scopes=frozenset({"documents/report.txt"}),
    )

    decision = evaluate_capability(
        make_request(),
        CapabilitySet((grant,)),
        now=NOW,
    )

    assert decision.allowed is False


def test_wrong_scope_denies():
    decision = evaluate_capability(
        make_request(),
        CapabilitySet(
            (make_grant(scopes={"documents/other.txt"}),)
        ),
        now=NOW,
    )

    assert decision.allowed is False


def test_wrong_action_denies():
    grant = CapabilityGrant(
        grant_id="grant-write",
        issuer="administrator",
        subject="skill:research",
        capability="filesystem.read",
        resource="workspace",
        actions=frozenset({CapabilityAction.WRITE}),
        scopes=frozenset({"documents/report.txt"}),
    )

    decision = evaluate_capability(
        make_request(),
        CapabilitySet((grant,)),
        now=NOW,
    )

    assert decision.allowed is False


def test_unexpired_grant_authorizes():
    grant = make_grant(expires_at="2026-12-01T12:00:00+00:00")

    decision = evaluate_capability(
        make_request(),
        CapabilitySet((grant,)),
        now=NOW,
    )

    assert decision.allowed is True


def test_expired_grant_denies():
    grant = make_grant(expires_at="2026-11-29T12:00:00+00:00")

    decision = evaluate_capability(
        make_request(),
        CapabilitySet((grant,)),
        now=NOW,
    )

    assert decision.allowed is False
    assert decision.reason_code == "GRANT_EXPIRED_OR_INVALID"


def test_timezone_naive_runtime_time_denies():
    decision = evaluate_capability(
        make_request(),
        CapabilitySet((make_grant(),)),
        now="2026-11-30T12:00:00",
    )

    assert decision.allowed is False
    assert decision.reason_code == "INVALID_RUNTIME_TIME"


def test_invalid_grant_expiry_does_not_authorize():
    grant = make_grant(expires_at="not-a-timestamp")

    decision = evaluate_capability(
        make_request(),
        CapabilitySet((grant,)),
        now=NOW,
    )

    assert decision.allowed is False


def test_authorization_and_reservation():
    result = authorize_and_reserve(
        make_request(),
        CapabilitySet((make_grant(),)),
        make_budget(),
        now=NOW,
        reservation={
            Resource.STEPS: 1,
            Resource.BYTES: 500,
        },
    ).unwrap()

    assert result.allowed is True
    assert result.budget.usage.steps == 1
    assert result.budget.usage.bytes == 500


def test_denial_does_not_consume_budget():
    budget = make_budget()

    result = authorize_and_reserve(
        make_request(),
        CapabilitySet(),
        budget,
        now=NOW,
        reservation={Resource.STEPS: 1},
    ).unwrap()

    assert result.allowed is False
    assert result.budget == budget


def test_budget_failure_does_not_partially_consume():
    budget = make_budget()

    result = authorize_and_reserve(
        make_request(),
        CapabilitySet((make_grant(),)),
        budget,
        now=NOW,
        reservation={
            Resource.STEPS: 1,
            Resource.MODEL_CALLS: 10,
        },
    )

    assert result.is_err()
    assert budget.usage.steps == 0
