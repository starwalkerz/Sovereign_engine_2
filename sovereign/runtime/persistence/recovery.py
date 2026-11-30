
"""Conservative recovery coordinator for interrupted executions."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from sovereign.runtime.persistence.execution_journal import (
    JournalRun,
    SQLiteExecutionJournal,
)


class RecoverableReservationManager(Protocol):
    """Durable reservation operations required during recovery."""

    def get(self, reservation_id: str):
        ...

    def reconcile(self, reservation_id: str):
        ...

    def consume(self, reservation_id: str):
        ...

    def release(self, reservation_id: str):
        ...


@dataclass(frozen=True, slots=True)
class RecoveryItem:
    run_id: str
    execution_id: str
    status: str
    reason: str


@dataclass(frozen=True, slots=True)
class RecoveryReport:
    examined: int
    recovered: int
    unresolved: int
    items: tuple[RecoveryItem, ...]


class ExecutionRecoveryCoordinator:
    """Recover interrupted runs without blindly repeating external effects.

    Recovery rules:

    - A running action becomes outcome_unknown.
    - An already unknown action remains unresolved.
    - A run with no dispatched actions can release its reservation and
      terminate as failed.
    - A run with recorded action outcomes consumes its reservation and
      is finalized from those outcomes.
    - Reservation transitions are reconciled against the authoritative
      backend before any further transition is attempted.
    """

    def __init__(
        self,
        *,
        journal: SQLiteExecutionJournal,
        reservations: RecoverableReservationManager,
    ) -> None:
        self._journal = journal
        self._reservations = reservations

    def _reconcile_reservation(self, reservation_id: str):
        reservation = self._reservations.get(reservation_id)
        if reservation is None:
            return None

        if reservation.status in {
            "pending",
            "consume_pending",
            "release_pending",
        }:
            self._reservations.reconcile(reservation_id)
            reservation = self._reservations.get(reservation_id)

        return reservation

    def _recover_run(self, run: JournalRun) -> RecoveryItem:
        running_actions = [
            action for action in run.actions
            if action.status == "running"
        ]
        unknown_actions = [
            action for action in run.actions
            if action.status == "outcome_unknown"
        ]

        if running_actions:
            action = running_actions[0]
            self._journal.mark_action_unknown(
                run.run_id,
                action.ordinal,
                reason=(
                    "Process interruption left the external action outcome "
                    "unresolved; automatic replay is prohibited."
                ),
            )
            return RecoveryItem(
                run_id=run.run_id,
                execution_id=run.execution_id,
                status="unresolved",
                reason="An action may have completed externally.",
            )

        if unknown_actions or run.status == "outcome_unknown":
            return RecoveryItem(
                run_id=run.run_id,
                execution_id=run.execution_id,
                status="unresolved",
                reason="An action outcome requires external reconciliation.",
            )

        executed_actions = [
            action for action in run.actions
            if action.status in {"succeeded", "failed"}
        ]

        if any(
            action.status not in {
                "pending", "succeeded", "failed", "skipped"
            }
            for action in run.actions
        ):
            return RecoveryItem(
                run_id=run.run_id,
                execution_id=run.execution_id,
                status="unresolved",
                reason="The run contains an unrecognized action state.",
            )

        try:
            reservation = self._reconcile_reservation(
                run.reservation_id
            )
            if reservation is None:
                return RecoveryItem(
                    run_id=run.run_id,
                    execution_id=run.execution_id,
                    status="unresolved",
                    reason="The associated reservation no longer exists.",
                )

            if executed_actions:
                # A dispatched action may have incurred an external cost
                # even if its recorded result was failure.
                if reservation.status == "reserved":
                    result = self._reservations.consume(
                        run.reservation_id
                    )
                    if not result.reserved:
                        reservation = self._reconcile_reservation(
                            run.reservation_id
                        )
                    else:
                        reservation = self._reservations.get(
                            run.reservation_id
                        )

                if reservation is None or reservation.status != "consumed":
                    self._journal.skip_pending_actions(
                        run.run_id,
                        reason=(
                            "Not dispatched before recovery; "
                            "execution accounting remains unresolved."
                        ),
                    )
                    self._journal.finish_run(
                        run.run_id,
                        status="accounting_failure",
                        reason=(
                            "Action outcomes were recorded, but resource "
                            "consumption could not be confirmed."
                        ),
                    )
                    return RecoveryItem(
                        run_id=run.run_id,
                        execution_id=run.execution_id,
                        status="recovered",
                        reason="Run finalized with accounting failure.",
                    )

                self._journal.skip_pending_actions(
                    run.run_id,
                    reason="Not dispatched before process interruption.",
                )

                succeeded = sum(
                    action.status == "succeeded"
                    for action in executed_actions
                )
                failed = sum(
                    action.status == "failed"
                    for action in executed_actions
                )

                if failed and succeeded:
                    status = "partial_failure"
                    reason = "Recovered run contains successful and failed actions."
                elif failed:
                    status = "failed"
                    reason = "Recovered run contains failed actions."
                else:
                    status = "succeeded"
                    reason = "All dispatched actions were recorded as successful."

            else:
                self._journal.skip_pending_actions(
                    run.run_id,
                    reason="Run had not dispatched any actions before interruption.",
                )

                if reservation.status == "reserved":
                    self._reservations.release(run.reservation_id)
                    reservation = self._reconcile_reservation(
                        run.reservation_id
                    )

                if reservation is None or reservation.status != "released":
                    return RecoveryItem(
                        run_id=run.run_id,
                        execution_id=run.execution_id,
                        status="unresolved",
                        reason="Undispatched run reservation could not be released.",
                    )

                status = "failed"
                reason = "Run interrupted before any action was dispatched."

            self._journal.finish_run(
                run.run_id,
                status=status,
                reason=reason,
            )
            return RecoveryItem(
                run_id=run.run_id,
                execution_id=run.execution_id,
                status="recovered",
                reason=reason,
            )

        except Exception as exc:
            return RecoveryItem(
                run_id=run.run_id,
                execution_id=run.execution_id,
                status="unresolved",
                reason=f"Recovery operation failed: {type(exc).__name__}.",
            )

    def recover(self) -> RecoveryReport:
        """Inspect and conservatively recover every unfinished run."""

        runs = self._journal.list_unfinished()
        items = tuple(self._recover_run(run) for run in runs)

        recovered = sum(item.status == "recovered" for item in items)
        unresolved = sum(item.status == "unresolved" for item in items)

        return RecoveryReport(
            examined=len(runs),
            recovered=recovered,
            unresolved=unresolved,
            items=items,
        )
