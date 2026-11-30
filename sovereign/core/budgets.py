
"""Deterministic resource budgets for bounded execution."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from sovereign.core.errors import Error, ErrorCode
from sovereign.core.result import Err, Ok, Result


class Resource(StrEnum):
    STEPS = "steps"
    MODEL_CALLS = "model_calls"
    INPUT_TOKENS = "input_tokens"
    OUTPUT_TOKENS = "output_tokens"
    TOTAL_TOKENS = "total_tokens"
    BYTES = "bytes"
    DELEGATION_DEPTH = "delegation_depth"
    WALL_TIME_MS = "wall_time_ms"


@dataclass(frozen=True, slots=True)
class BudgetLimits:
    """Maximum resource consumption permitted for an execution."""

    steps: int
    model_calls: int
    input_tokens: int
    output_tokens: int
    total_tokens: int
    bytes: int
    delegation_depth: int
    wall_time_ms: int

    def __post_init__(self) -> None:
        for name, value in self.as_dict().items():
            if isinstance(value, bool) or not isinstance(value, int):
                raise TypeError(f"{name} limit must be an integer")
            if value < 0:
                raise ValueError(f"{name} limit cannot be negative")

        if self.total_tokens > self.input_tokens + self.output_tokens:
            raise ValueError(
                "total_tokens limit cannot exceed the sum of "
                "input_tokens and output_tokens limits"
            )

    def as_dict(self) -> dict[Resource, int]:
        return {
            Resource.STEPS: self.steps,
            Resource.MODEL_CALLS: self.model_calls,
            Resource.INPUT_TOKENS: self.input_tokens,
            Resource.OUTPUT_TOKENS: self.output_tokens,
            Resource.TOTAL_TOKENS: self.total_tokens,
            Resource.BYTES: self.bytes,
            Resource.DELEGATION_DEPTH: self.delegation_depth,
            Resource.WALL_TIME_MS: self.wall_time_ms,
        }


@dataclass(frozen=True, slots=True)
class BudgetUsage:
    """Resources consumed or reserved by an execution."""

    steps: int = 0
    model_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    bytes: int = 0
    delegation_depth: int = 0
    wall_time_ms: int = 0

    def __post_init__(self) -> None:
        for name, value in self.as_dict().items():
            if isinstance(value, bool) or not isinstance(value, int):
                raise TypeError(f"{name} usage must be an integer")
            if value < 0:
                raise ValueError(f"{name} usage cannot be negative")

        if self.total_tokens != self.input_tokens + self.output_tokens:
            raise ValueError(
                "total_tokens must equal input_tokens + output_tokens"
            )

    def as_dict(self) -> dict[Resource, int]:
        return {
            Resource.STEPS: self.steps,
            Resource.MODEL_CALLS: self.model_calls,
            Resource.INPUT_TOKENS: self.input_tokens,
            Resource.OUTPUT_TOKENS: self.output_tokens,
            Resource.TOTAL_TOKENS: self.total_tokens,
            Resource.BYTES: self.bytes,
            Resource.DELEGATION_DEPTH: self.delegation_depth,
            Resource.WALL_TIME_MS: self.wall_time_ms,
        }


@dataclass(frozen=True, slots=True)
class Budget:
    """Immutable budget limits and current usage."""

    limits: BudgetLimits
    usage: BudgetUsage = BudgetUsage()

    def __post_init__(self) -> None:
        violations = self.exceeded()

        if violations:
            resource, used, limit = violations[0]
            raise ValueError(
                f"Initial usage exceeds {resource.value}: "
                f"{used} > {limit}"
            )

    def remaining(self, resource: Resource) -> int:
        return (
            self.limits.as_dict()[resource]
            - self.usage.as_dict()[resource]
        )

    def exceeded(
        self,
    ) -> tuple[tuple[Resource, int, int], ...]:
        limits = self.limits.as_dict()
        usage = self.usage.as_dict()

        return tuple(
            (resource, usage[resource], limits[resource])
            for resource in Resource
            if usage[resource] > limits[resource]
        )

    def consume(
        self,
        resource: Resource,
        amount: int = 1,
    ) -> Result[Budget, Error]:
        """Return a new budget with additional resource consumption."""

        if isinstance(amount, bool) or not isinstance(amount, int):
            return Err(
                Error(
                    code=ErrorCode.INVALID_INPUT,
                    message="Resource amount must be an integer.",
                )
            )

        if amount < 0:
            return Err(
                Error(
                    code=ErrorCode.INVALID_INPUT,
                    message="Resource amount cannot be negative.",
                )
            )

        if resource == Resource.TOTAL_TOKENS:
            return Err(
                Error(
                    code=ErrorCode.INVALID_INPUT,
                    message=(
                        "Consume input_tokens or output_tokens; "
                        "total_tokens is derived."
                    ),
                )
            )

        usage = self.usage.as_dict()
        limits = self.limits.as_dict()

        new_value = usage[resource] + amount

        if new_value > limits[resource]:
            return Err(
                Error(
                    code=ErrorCode.BUDGET_EXCEEDED,
                    message=(
                        f"{resource.value} budget exceeded: "
                        f"requested {amount}, remaining "
                        f"{limits[resource] - usage[resource]}."
                    ),
                )
            )

        usage[resource] = new_value

        if resource in (Resource.INPUT_TOKENS, Resource.OUTPUT_TOKENS):
            total = (
                usage[Resource.INPUT_TOKENS]
                + usage[Resource.OUTPUT_TOKENS]
            )

            if total > limits[Resource.TOTAL_TOKENS]:
                return Err(
                    Error(
                        code=ErrorCode.BUDGET_EXCEEDED,
                        message=(
                            "Total token budget exceeded: "
                            f"{total} > "
                            f"{limits[Resource.TOTAL_TOKENS]}."
                        ),
                    )
                )

        new_usage = BudgetUsage(
            steps=usage[Resource.STEPS],
            model_calls=usage[Resource.MODEL_CALLS],
            input_tokens=usage[Resource.INPUT_TOKENS],
            output_tokens=usage[Resource.OUTPUT_TOKENS],
            total_tokens=(
                usage[Resource.INPUT_TOKENS]
                + usage[Resource.OUTPUT_TOKENS]
            ),
            bytes=usage[Resource.BYTES],
            delegation_depth=usage[Resource.DELEGATION_DEPTH],
            wall_time_ms=usage[Resource.WALL_TIME_MS],
        )

        return Ok(Budget(limits=self.limits, usage=new_usage))

    def consume_many(
        self,
        amounts: dict[Resource, int],
    ) -> Result[Budget, Error]:
        """Atomically consume multiple resource categories."""

        candidate = self

        for resource, amount in amounts.items():
            result = candidate.consume(resource, amount)

            if result.is_err():
                return Err(result.unwrap_err())

            candidate = result.unwrap()

        return Ok(candidate)
