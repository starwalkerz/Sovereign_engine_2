
"""Execution orchestration with durable journaling and idempotency checks."""

from __future__ import annotations

import threading
from dataclasses import dataclass

from sovereign.harness.planning import ExecutionPlan, PlanStatus
from sovereign.runtime.dispatcher import ActionContext, ActionDispatcher
from sovereign.runtime.persistence.execution_journal import (
    FINAL_RUN_STATUSES,
    SQLiteExecutionJournal,
)
from sovereign.runtime.reservation_protocol import ReservationManager
from sovereign.runtime.reservations import plan_digest


class StateFreshnessGuard:
    def is_current(
        self,
        execution_id: str,
        expected_revision: int,
        expected_hash: str,
    ) -> bool:
        raise NotImplementedError


class ExecutionRecorder:
    """Trusted append-only execution record sink."""

    def record(self, record: ExecutionRecord) -> None:
        raise NotImplementedError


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
    """Single-process execution coordinator.

    When a durable journal is supplied, execution intent and individual
    action transitions are persisted before and after external dispatch.

    An interrupted action is never automatically dispatched again.
    Recovery must reconcile its outcome using the handler's idempotency
    contract.

    SQLite provides durable local state, not distributed exactly-once
    execution.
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
    def _record_from_journal(run: object) -> ExecutionRecord:
        actions = tuple(
            ActionExecution(
                ordinal=action.ordinal,
                action_type=action.action_type,
                success=action.status == "succeeded",
                output=action.output,
                error_code=action.error_code,
                error_message=action.error_message,
            )
            for action in run.actions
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

    def execute(
        self,
        plan: ExecutionPlan,
        reservation_id: str,
        *,
        idempotency_key: str,
    ) -> RuntimeResult:
        if not isinstance(idempotency_key, str) or not idempotency_key.strip():
            raise ValueError("idempotency_key must be non-empty")

        if len(idempotency_key) > 512:
            raise ValueError("idempotency_key exceeds 512 characters")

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
                    True,
                    existing,
                    "previous execution returned",
                )

            if self._journal is not None:
                existing_run = self._journal.get_by_idempotency_key(
                    plan.execution_id,
                    idempotency_key,
                )

                if existing_run is not None:
                    if (
                        existing_run.plan_digest != digest
                        or existing_run.plan_id != plan.plan_id
                        or existing_run.reservation_id != reservation_id
                    ):
                        return RuntimeResult(
                            False,
                            None,
                            "idempotency key reused for another execution",
                        )

                    if existing_run.status in FINAL_RUN_STATUSES:
                        record = self._record_from_journal(existing_run)
                        self._completed[key] = record

                        return RuntimeResult(
                            record.status == "succeeded",
                            record,
                            "previous execution returned",
                        )

                    if existing_run.status != "prepared":
                        return RuntimeResult(
                            False,
                            None,
                            "execution requires recovery; automatic "
                            "redispatch is disabled",
                        )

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
                action_specs = tuple(
                    (
                        action.ordinal,
                        action.action_type,
                        f"{idempotency_key}:{action.ordinal}",
                    )
                    for action in plan.actions
                )

                try:
                    started = self._journal.begin_run(
                        execution_id=plan.execution_id,
                        idempotency_key=idempotency_key,
                        plan_id=plan.plan_id,
                        plan_digest=digest,
                        reservation_id=reservation_id,
                        actions=action_specs,
                    )
                except (ValueError, RuntimeError) as exc:
                    return RuntimeResult(False, None, str(exc))

                run_id = started.run.run_id

                if started.run.status != "prepared":
                    return RuntimeResult(
                        False,
                        None,
                        "execution requires recovery; automatic "
                        "redispatch is disabled",
                    )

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

                try:
                    result = self._dispatcher.dispatch(action, context)
                except Exception as exc:
                    if self._journal is not None and run_id is not None:
                        self._journal.mark_action_unknown(
                            run_id,
                            action.ordinal,
                            reason=type(exc).__name__,
                        )

                    return RuntimeResult(
                        False,
                        None,
                        "action outcome unknown; recovery required",
                    )

                execution = ActionExecution(
                    ordinal=action.ordinal,
                    action_type=action.action_type,
                    success=result.success,
                    output=result.output,
                    error_code=result.error_code,
                    error_message=result.error_message,
                )

                action_results.append(execution)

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

            # Resources are consumed even on partial failure because
            # actions may already have incurred costs or irreversible effects.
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
