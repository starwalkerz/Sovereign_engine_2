
"""Startup recovery and reconciliation for durable runtime executions."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from sovereign.runtime.persistence.execution_journal import (
    SQLiteExecutionJournal,
    JournalRun,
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
    status: str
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
    """Inspect interrupted executions and reconcile their reservations.

    Action execution is deliberately not replayed during recovery.

    Actions whose outcomes are uncertain require an authoritative
    handler-level reconciliation before the execution can continue.
    """

    def __init__(
        self,
        *,
        journal: SQLiteExecutionJournal,
        reservations: ReservationReconciler,
    ) -> None:
        self._journal = journal
        self._reservations = reservations

    def recover(self) -> RecoveryReport:
        recovered: list[RunRecovery] = []

        for run in self._journal.list_unfinished():
            recovered.append(self._recover_run(run))

        resolved = sum(item.resolved for item in recovered)

        return RecoveryReport(
            inspected=len(recovered),
            resolved=resolved,
            unresolved=len(recovered) - resolved,
            runs=tuple(recovered),
        )

    def _recover_run(self, run: JournalRun) -> RunRecovery:
        try:
            reservation_result = self._reservations.reconcile(
                run.reservation_id
            )
        except Exception as exc:
            return RunRecovery(
                run_id=run.run_id,
                execution_id=run.execution_id,
                reservation_id=run.reservation_id,
                previous_status=run.status,
                reservation_status="unknown",
                actions=(),
                resolved=False,
                reason=f"Reservation reconciliation failed: "
                f"{type(exc).__name__}",
            )

        reservation = reservation_result.reservation
        reservation_status = (
            reservation.status if reservation is not None else "unknown"
        )

        actions: list[ActionRecovery] = []

        for action in run.actions:
            if action.status in ("succeeded", "failed"):
                status = action.status
                reason = "Previously recorded terminal outcome."
            elif action.status == "pending":
                status = "pending"
                reason = "Action was not confirmed dispatched."
            elif action.status in ("running", "outcome_unknown"):
                status = "outcome_unknown"
                reason = (
                    "External outcome requires authoritative "
                    "handler reconciliation."
                )
            else:
                status = "unknown"
                reason = "Unrecognized journal action state."

            actions.append(
                ActionRecovery(
                    ordinal=action.ordinal,
                    action_type=action.action_type,
                    previous_status=action.status,
                    status=status,
                    reason=reason,
                )
            )

        unresolved_actions = any(
            action.status not in ("succeeded", "failed")
            for action in actions
        )

        reservation_resolved = (
            reservation is not None
            and reservation.status in (
                "reserved",
                "consumed",
                "released",
                "not_reserved",
            )
        )

        resolved = reservation_resolved and not unresolved_actions

        if resolved:
            reason = "Reservation and action journal are reconciled."
        elif unresolved_actions:
            reason = (
                "Action outcomes require handler-level reconciliation; "
                "no actions were replayed."
            )
        else:
            reason = (
                "Reservation remains unresolved against backend state."
            )

        return RunRecovery(
            run_id=run.run_id,
            execution_id=run.execution_id,
            reservation_id=run.reservation_id,
            previous_status=run.status,
            reservation_status=reservation_status,
            actions=tuple(actions),
            resolved=resolved,
            reason=reason,
        )
