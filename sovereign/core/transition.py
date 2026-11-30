
"""Deterministic transition policy definitions."""

from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
from typing import Mapping

from sovereign.core.types import ExecutionStatus


@dataclass(frozen=True, slots=True)
class TransitionPolicy:
    """Explicit allow-list of execution lifecycle transitions."""

    allowed: Mapping[
        ExecutionStatus,
        frozenset[ExecutionStatus],
    ]

    def __post_init__(self) -> None:
        normalized = {
            status: frozenset(targets)
            for status, targets in self.allowed.items()
        }

        object.__setattr__(
            self,
            "allowed",
            MappingProxyType(normalized),
        )

    def permits(
        self,
        current: ExecutionStatus,
        target: ExecutionStatus,
    ) -> bool:
        return target in self.allowed.get(current, frozenset())


DEFAULT_EXECUTION_POLICY = TransitionPolicy(
    allowed={
        ExecutionStatus.CREATED: frozenset(
            {
                ExecutionStatus.RUNNING,
                ExecutionStatus.FAILED,
                ExecutionStatus.CANCELLED,
            }
        ),
        ExecutionStatus.RUNNING: frozenset(
            {
                ExecutionStatus.COMPLETED,
                ExecutionStatus.FAILED,
                ExecutionStatus.CANCELLED,
            }
        ),
        ExecutionStatus.COMPLETED: frozenset(),
        ExecutionStatus.FAILED: frozenset(),
        ExecutionStatus.CANCELLED: frozenset(),
    }
)
