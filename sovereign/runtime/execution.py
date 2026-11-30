
"""Execution orchestration with durable intent and idempotency checks."""

from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import Protocol

from sovereign.harness.planning import ExecutionPlan, PlanStatus
from sovereign.runtime.dispatcher import ActionContext, ActionDispatcher
from sovereign.runtime.persistence.execution_journal import (
    FINAL_RUN_STATUSES,
    JournalRun,
    SQLiteExecutionJournal,
)
from sovereign.runtime.reservation_protocol import ReservationManager
from sovereign.runtime.reservations import plan_digest


class StateFreshnessGuard(Protocol):
    def is_current(
        self,
        execution_id: str,
        expected_revision: int,
        expected_hash: str,
    ) -> bool:
        ...


class ExecutionRecorder(Protocol):
    """Trusted append-only execution record sink."""

    def record(self, record: ExecutionRecord) -> None:
        ...


@dataclass(frozen=True, slots=True)
class ActionExecution:
    ordinal: int
    action_type: str
    success: bool
    output: object = None
    error_code: str | None = None
    error_message: str | None = None


@dataclass(frozen=True, slots=True)
class ExecutionRecord:
    execution_id: str
    plan_id: str
    plan_digest: str
    reservation_id: str
    status: str
    actions: tuple[ActionExecution, ...]
    reason: str


@dataclass(frozen=True, slots=True)
class RuntimeResult:
    accepted: bool
    record: ExecutionRecord | None
    reason: str


class ExecutionRuntime:
    """Serial execution coordinator.

    When a journal is configured, execution intent and action transitions
    are persisted before and after dispatch. An action left unresolved by
    a process interruption is not automatically replayed.

    The journal does not make arbitrary external effects exactly-once.
    Action handlers must implement idempotency or authoritative lookup
    before an unresolved action can safely be reconciled.
    """

    def __init__(
        self,
        *,
        dispatcher: ActionDispatcher,
        reservations: ReservationManager,
        freshness_guard: StateFreshnessGuard,
        recorder: ExecutionRecorder,
        journal: SQLiteExecutionJournal | None = None,
    ) -> None:
        self._dispatcher = dispatcher
        self._reservations = reservations
        self._freshness_guard = freshness_guard
        self._recorder = recorder
        self._journal = journal
        self._lock = threading.RLock()
        self._completed: dict[str, ExecutionRecord] = {}

    @staticmethod
    def _record_from_journal(run: JournalRun) -> ExecutionRecord:
        actions = tuple(
            ActionExecution(
                ordinal=action.ordinal,
                action_type=action.action_type,
                success=action.status == "succeeded",
                output=action.output,
                error_code=(
                    action.error_code
                    or (
                        "ACTION_SKIPPED"
                        if action.status == "skipped"
                        else "ACTION_OUTCOME_UNKNOWN"
                        if action.status == "outcome_unknown"
                        else None
                    )
                ),
                error_message=action.error_message,
            )
            for action in run.actions
            if action.status != "pending"
        )
        return ExecutionRecord(
            execution_id=run.execution_id,
            plan_id=run.plan_id,
            plan_digest=run.plan_digest,
            reservation_id=run.reservation_id,
            status=run.status,
            actions=actions,
            reason=run.reason,
        )

    def _existing_journal_result(
        self,
        plan: ExecutionPlan,
        *,
        idempotency_key: str,
        digest: str,
    ) -> RuntimeResult | None:
        if self._journal is None:
            return None

        existing = self._journal.get_by_idempotency_key(
            plan.execution_id,
            idempotency_key,
        )
        if existing is None:
            return None

        if existing.plan_digest != digest:
            return RuntimeResult(
                False,
                None,
                "idempotency key reused for another plan",
            )

        if existing.status in FINAL_RUN_STATUSES:
            record = self._record_from_journal(existing)
            self._completed[
                f"{plan.execution_id}:{idempotency_key}"
            ] = record
            return RuntimeResult(
                existing.status == "succeeded",
                record,
                "previous execution returned",
            )

        return RuntimeResult(
            False,
            self._record_from_journal(existing),
            "execution requires recovery or outcome reconciliation",
        )

    def execute(
        self,
        plan: ExecutionPlan,
        reservation_id: str,
        *,
        idempotency_key: str,
    ) -> RuntimeResult:
        if (
            not isinstance(idempotency_key, str)
            or not idempotency_key.strip()
        ):
            raise ValueError("idempotency_key must be non-empty")

        digest = plan_digest(plan)
        key = f"{plan.execution_id}:{idempotency_key}"

        with self._lock:
            existing = self._completed.get(key)
            if existing is not None:
                if existing.plan_digest != digest:
                    return RuntimeResult(
                        False,
                        existing,
                        "idempotency key reused for another plan",
                    )
                return RuntimeResult(
                    existing.status == "succeeded",
                    existing,
                    "previous execution returned",
                )

            journal_result = self._existing_journal_result(
                plan,
                idempotency_key=idempotency_key,
                digest=digest,
            )
            if journal_result is not None:
                return journal_result

            if plan.status is not PlanStatus.READY_FOR_AUTHORIZATION:
                return RuntimeResult(False, None, "plan is not executable")

            reservation_check = self._reservations.validate(
                reservation_id,
                plan,
            )
            if not reservation_check.reserved:
                return RuntimeResult(
                    False,
                    None,
                    reservation_check.reason,
                )

            if not self._freshness_guard.is_current(
                plan.execution_id,
                plan.expected_state_revision,
                plan.expected_state_hash,
            ):
                self._reservations.release(reservation_id)
                return RuntimeResult(False, None, "plan state is stale")

            run_id: str | None = None

            if self._journal is not None:
                started = self._journal.begin_run(
                    execution_id=plan.execution_id,
                    idempotency_key=idempotency_key,
                    plan_id=plan.plan_id,
                    plan_digest=digest,
                    reservation_id=reservation_id,
                    actions=tuple(
                        (
                            action.ordinal,
                            action.action_type,
                            f"{idempotency_key}:{action.ordinal}",
                        )
                        for action in plan.actions
                    ),
                )

                if not started.created:
                    return RuntimeResult(
                        False,
                        self._record_from_journal(started.run),
                        "existing execution requires recovery or reconciliation",
                    )

                run_id = started.run.run_id
                self._journal.mark_run_started(run_id)

            action_results: list[ActionExecution] = []

            for action in plan.actions:
                action_key = f"{idempotency_key}:{action.ordinal}"

                if self._journal is not None and run_id is not None:
                    self._journal.mark_action_started(
                        run_id,
                        action.ordinal,
                    )

                context = ActionContext(
                    execution_id=plan.execution_id,
                    task_id=plan.task_id,
                    plan_id=plan.plan_id,
                    action_ordinal=action.ordinal,
                    idempotency_key=action_key,
                )

                result = self._dispatcher.dispatch(action, context)

                action_execution = ActionExecution(
                    ordinal=action.ordinal,
                    action_type=action.action_type,
                    success=result.success,
                    output=result.output,
                    error_code=result.error_code,
                    error_message=result.error_message,
                )
                action_results.append(action_execution)

                if self._journal is not None and run_id is not None:
                    self._journal.complete_action(
                        run_id,
                        action.ordinal,
                        success=result.success,
                        output=result.output,
                        error_code=result.error_code,
                        error_message=result.error_message,
                    )

                if not result.success:
                    break

            succeeded = sum(
                1 for item in action_results if item.success
            )
            failed = any(
                not item.success for item in action_results
            )

            if failed and succeeded:
                status = "partial_failure"
                reason = "Execution stopped after an action failure."
            elif failed:
                status = "failed"
                reason = "The first action failed."
            else:
                status = "succeeded"
                reason = "All planned actions completed."

            if self._journal is not None and run_id is not None:
                self._journal.skip_pending_actions(
                    run_id,
                    reason="Execution stopped before this action was dispatched.",
                )

            # Resources are consumed even on partial failure because
            # earlier actions may have incurred costs or effects.
            try:
                consumed = self._reservations.consume(reservation_id)
            except Exception:
                consumed = None

            if consumed is None or not consumed.reserved:
                status = "accounting_failure"
                reason = (
                    "Execution completed but resource consumption failed."
                )

            record = ExecutionRecord(
                execution_id=plan.execution_id,
                plan_id=plan.plan_id,
                plan_digest=digest,
                reservation_id=reservation_id,
                status=status,
                actions=tuple(action_results),
                reason=reason,
            )

            if self._journal is not None and run_id is not None:
                self._journal.finish_run(
                    run_id,
                    status=status,
                    reason=reason,
                )

            self._recorder.record(record)
            self._completed[key] = record

            return RuntimeResult(
                accepted=status == "succeeded",
                record=record,
                reason=reason,
            )
