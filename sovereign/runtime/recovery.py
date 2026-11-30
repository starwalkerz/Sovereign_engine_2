
"""Startup recovery and reconciliation for durable executions."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from sovereign.runtime.persistence.execution_journal import (
    JournalRun,
    SQLiteExecutionJournal,
)
from sovereign.runtime.reservations import ReservationResult


class ReservationReconciler(Protocol):
    def reconcile(self, reservation_id: str) -> ReservationResult:
        ...


@dataclass(frozen=True, slots=True)
class ActionRecovery:
    ordinal: int
    action_type: str
    previous_status: str
    resolved: bool
    reason: str


@dataclass(frozen=True, slots=True)
class RunRecovery:
    run_id: str
    execution_id: str
    reservation_id: str
    previous_status: str
    reservation_status: str
    actions: tuple[ActionRecovery, ...]
    resolved: bool
    reason: str


@dataclass(frozen=True, slots=True)
class RecoveryReport:
    inspected: int
    resolved: int
    unresolved: int
    runs: tuple[RunRecovery, ...]


class ExecutionRecovery:
    """Reconcile unfinished executions without blindly replaying actions."""

    def __init__(
        self,
        *,
        journal: SQLiteExecutionJournal,
        reservations: ReservationReconciler,
    ) -> None:
        self._journal = journal
        self._reservations = reservations

    def recover(self) -> RecoveryReport:
        runs = tuple(
            self._recover_run(run)
            for run in self._journal.list_unfinished()
        )
        resolved = sum(run.resolved for run in runs)

        return RecoveryReport(
            inspected=len(runs),
            resolved=resolved,
            unresolved=len(runs) - resolved,
            runs=runs,
        )

    def _recover_run(self, run: JournalRun) -> RunRecovery:
        try:
            result = self._reservations.reconcile(
                run.reservation_id
            )
        except Exception as exc:
            return self._unresolved(
                run,
                "unknown",
                (),
                f"Reservation reconciliation failed: {type(exc).__name__}",
            )

        reservation = result.reservation
        reservation_status = (
            reservation.status if reservation is not None else "unknown"
        )

        actions = tuple(
            ActionRecovery(
                ordinal=action.ordinal,
                action_type=action.action_type,
                previous_status=action.status,
                resolved=action.status in ("succeeded", "failed"),
                reason=(
                    "Terminal outcome already recorded."
                    if action.status in ("succeeded", "failed")
                    else "Requires authoritative action-handler reconciliation."
                ),
            )
            for action in run.actions
        )

        unresolved_actions = any(
            not action.resolved for action in actions
        )

        reservation_terminal = reservation_status in (
            "consumed",
            "released",
            "not_reserved",
        )

        reservation_known = reservation_status == "reserved" or (
            reservation_terminal
        )

        resolved = reservation_known and not unresolved_actions

        if resolved:
            reason = "Reservation and all action outcomes are known."
        elif unresolved_actions:
            reason = (
                "Action outcomes remain unresolved. "
                "No automatic redispatch was performed."
            )
        else:
            reason = (
                "Reservation backend state remains unresolved."
            )

        return RunRecovery(
            run_id=run.run_id,
            execution_id=run.execution_id,
            reservation_id=run.reservation_id,
            previous_status=run.status,
            reservation_status=reservation_status,
            actions=actions,
            resolved=resolved,
            reason=reason,
        )

    @staticmethod
    def _unresolved(
        run: JournalRun,
        reservation_status: str,
        actions: tuple[ActionRecovery, ...],
        reason: str,
    ) -> RunRecovery:
        return RunRecovery(
            run_id=run.run_id,
            execution_id=run.execution_id,
            reservation_id=run.reservation_id,
            previous_status=run.status,
            reservation_status=reservation_status,
            actions=actions,
            resolved=False,
            reason=reason,
        )
