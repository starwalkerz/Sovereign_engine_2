
"""Structural interface for reservation managers used by the runtime."""

from __future__ import annotations

from typing import Protocol

from sovereign.harness.planning import ExecutionPlan
from sovereign.runtime.reservations import ReservationResult


class ReservationManager(Protocol):
    """Reservation operations required by execution orchestration."""

    def validate(
        self,
        reservation_id: str,
        plan: ExecutionPlan,
    ) -> ReservationResult:
        ...

    def consume(self, reservation_id: str) -> ReservationResult:
        ...

    def release(self, reservation_id: str) -> ReservationResult:
        ...
