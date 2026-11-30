
"""Read-only recovery inspection for interrupted execution runs."""

from __future__ import annotations

from dataclasses import dataclass

from sovereign.runtime.persistence.execution_journal import (
    SQLiteExecutionJournal,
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


class ExecutionRecovery:
    """Inspect interrupted executions without performing external actions.

    Recovery inspection is intentionally separate from execution.
    An interrupted action must be reconciled against its authoritative
    external system before any further execution is considered.
    """

    UNCERTAIN_ACTION_STATUSES = frozenset({
        "running",
        "outcome_unknown",
    })

    def __init__(self, journal: SQLiteExecutionJournal) -> None:
        self._journal = journal

    def inspect(self) -> tuple[RecoveryRun, ...]:
        """Return a stable snapshot of all unfinished execution runs."""

        runs = self._journal.list_unfinished()
        results: list[RecoveryRun] = []

        for run in runs:
            actions = tuple(
                RecoveryAction(
                    ordinal=action.ordinal,
                    action_type=action.action_type,
                    idempotency_key=action.idempotency_key,
                    status=action.status,
                    requires_reconciliation=(
                        action.status in self.UNCERTAIN_ACTION_STATUSES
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
