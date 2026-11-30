
import pytest

from sovereign.core.budgets import (
    Budget,
    BudgetLimits,
    BudgetUsage,
    Resource,
)


def make_budget():
    return Budget(
        limits=BudgetLimits(
            steps=100,
            model_calls=5,
            input_tokens=1000,
            output_tokens=500,
            total_tokens=1200,
            bytes=10000,
            delegation_depth=3,
            wall_time_ms=60000,
        )
    )


def test_initial_usage_is_zero():
    budget = make_budget()

    assert budget.usage.steps == 0
    assert budget.usage.total_tokens == 0


def test_consumption_returns_new_budget():
    budget = make_budget()

    updated = budget.consume(Resource.STEPS, 3).unwrap()

    assert budget.usage.steps == 0
    assert updated.usage.steps == 3


def test_budget_limit_is_enforced():
    budget = make_budget()

    result = budget.consume(Resource.MODEL_CALLS, 6)

    assert result.is_err()


def test_zero_consumption_is_valid():
    budget = make_budget()

    updated = budget.consume(Resource.STEPS, 0).unwrap()

    assert updated == budget


def test_negative_consumption_rejected():
    budget = make_budget()

    assert budget.consume(Resource.STEPS, -1).is_err()


def test_boolean_amount_rejected():
    budget = make_budget()

    assert budget.consume(Resource.STEPS, True).is_err()


def test_total_tokens_are_derived():
    budget = make_budget()

    updated = budget.consume(Resource.INPUT_TOKENS, 100).unwrap()
    updated = updated.consume(Resource.OUTPUT_TOKENS, 50).unwrap()

    assert updated.usage.total_tokens == 150


def test_total_token_limit_enforced():
    budget = Budget(
        limits=BudgetLimits(
            steps=10,
            model_calls=2,
            input_tokens=100,
            output_tokens=100,
            total_tokens=100,
            bytes=1000,
            delegation_depth=2,
            wall_time_ms=1000,
        )
    )

    updated = budget.consume(Resource.INPUT_TOKENS, 80).unwrap()

    assert updated.consume(Resource.OUTPUT_TOKENS, 21).is_err()


def test_direct_total_token_consumption_rejected():
    budget = make_budget()

    assert budget.consume(Resource.TOTAL_TOKENS, 10).is_err()


def test_consume_many_is_atomic():
    budget = make_budget()

    result = budget.consume_many(
        {
            Resource.STEPS: 10,
            Resource.MODEL_CALLS: 100,
        }
    )

    assert result.is_err()
    assert budget.usage.steps == 0
    assert budget.usage.model_calls == 0


def test_consume_many_success():
    budget = make_budget()

    updated = budget.consume_many(
        {
            Resource.STEPS: 10,
            Resource.MODEL_CALLS: 2,
            Resource.INPUT_TOKENS: 100,
            Resource.OUTPUT_TOKENS: 50,
        }
    ).unwrap()

    assert updated.usage.steps == 10
    assert updated.usage.model_calls == 2
    assert updated.usage.total_tokens == 150


def test_invalid_limit_rejected():
    with pytest.raises(ValueError):
        BudgetLimits(
            steps=-1,
            model_calls=1,
            input_tokens=1,
            output_tokens=1,
            total_tokens=2,
            bytes=1,
            delegation_depth=1,
            wall_time_ms=1,
        )


def test_initial_usage_cannot_exceed_limit():
    with pytest.raises(ValueError):
        Budget(
            limits=BudgetLimits(
                steps=1,
                model_calls=1,
                input_tokens=1,
                output_tokens=1,
                total_tokens=2,
                bytes=1,
                delegation_depth=1,
                wall_time_ms=1,
            ),
            usage=BudgetUsage(steps=2),
        )
