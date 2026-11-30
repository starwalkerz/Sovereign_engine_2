
"""Recovery inspection for interrupted execution runs."""

from __future__ import annotations

from dataclasses import dataclass

from sovereign.runtime.persistence.execution_journal import (
    SQLiteExecutionJournal,
    UNCERTAIN_ACTION_STATUSES,
)


@dataclass(frozen=True, slots=True)
class RecoveryAction:
    ordinal: int
    action_type: str
    idempotency_key: str
    status: str
    requires_reconciliation: bool


@dataclass(frozen=True, slots=True)
class RecoveryRun:
    run_id: str
    execution_id: str
    idempotency_key: str
    plan_id: str
    plan_digest: str
    reservation_id: str
    status: str
    reason: str
    actions: tuple[RecoveryAction, ...]
    requires_reconciliation: bool

    @property
    def pending_actions(self) -> tuple[RecoveryAction, ...]:
        return tuple(
            action
            for action in self.actions
            if action.status == "pending"
        )

    @property
    def uncertain_actions(self) -> tuple[RecoveryAction, ...]:
        return tuple(
            action
            for action in self.actions
            if action.requires_reconciliation
        )


class ExecutionRecovery:
    """Read-only inspection of interrupted execution runs.

    This component never retries or dispatches external operations.
    Reconciliation must be performed by an authoritative adapter,
    followed by SQLiteExecutionJournal.reconcile_action_outcome().
    """

    def __init__(self, journal: SQLiteExecutionJournal) -> None:
        self._journal = journal

    def inspect(self) -> tuple[RecoveryRun, ...]:
        """Return a snapshot of all unfinished execution runs."""

        results: list[RecoveryRun] = []

        for run in self._journal.list_unfinished():
            actions = tuple(
                RecoveryAction(
                    ordinal=action.ordinal,
                    action_type=action.action_type,
                    idempotency_key=action.idempotency_key,
                    status=action.status,
                    requires_reconciliation=(
                        action.status in UNCERTAIN_ACTION_STATUSES
                    ),
                )
                for action in run.actions
            )

            requires_reconciliation = (
                run.status == "outcome_unknown"
                or any(
                    action.requires_reconciliation
                    for action in actions
                )
            )

            results.append(
                RecoveryRun(
                    run_id=run.run_id,
                    execution_id=run.execution_id,
                    idempotency_key=run.idempotency_key,
                    plan_id=run.plan_id,
                    plan_digest=run.plan_digest,
                    reservation_id=run.reservation_id,
                    status=run.status,
                    reason=run.reason,
                    actions=actions,
                    requires_reconciliation=requires_reconciliation,
                )
            )

        return tuple(results)

    def inspect_run(self, run_id: str) -> RecoveryRun | None:
        """Inspect one execution without changing its state."""

        run = self._journal.get_run(run_id)

        if run is None:
            return None

        actions = tuple(
            RecoveryAction(
                ordinal=action.ordinal,
                action_type=action.action_type,
                idempotency_key=action.idempotency_key,
                status=action.status,
                requires_reconciliation=(
                    action.status in UNCERTAIN_ACTION_STATUSES
                ),
            )
            for action in run.actions
        )

        return RecoveryRun(
            run_id=run.run_id,
            execution_id=run.execution_id,
            idempotency_key=run.idempotency_key,
            plan_id=run.plan_id,
            plan_digest=run.plan_digest,
            reservation_id=run.reservation_id,
            status=run.status,
            reason=run.reason,
            actions=actions,
            requires_reconciliation=(
                run.status == "outcome_unknown"
                or any(
                    action.requires_reconciliation
                    for action in actions
                )
            ),
        )
