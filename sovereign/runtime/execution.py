"""Execution orchestration with freshness and idempotency checks."""

from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import Protocol

from sovereign.harness.planning import ExecutionPlan, PlanStatus
from sovereign.runtime.dispatcher import ActionContext, ActionDispatcher
from sovereign.runtime.reservations import ReservationManager, plan_digest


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
    """Single-process execution coordinator.

    The runtime serializes calls within this process. It is not a distributed
    lock and does not provide crash-safe exactly-once execution.
    """

    def __init__(
        self,
        *,
        dispatcher: ActionDispatcher,
        reservations: ReservationManager,
        freshness_guard: StateFreshnessGuard,
        recorder: ExecutionRecorder,
    ) -> None:
        self._dispatcher = dispatcher
        self._reservations = reservations
        self._freshness_guard = freshness_guard
        self._recorder = recorder
        self._lock = threading.RLock()
        self._completed: dict[str, ExecutionRecord] = {}

    def execute(
        self,
        plan: ExecutionPlan,
        reservation_id: str,
        *,
        idempotency_key: str,
    ) -> RuntimeResult:
        if not isinstance(idempotency_key, str) or not idempotency_key.strip():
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
                    True,
                    existing,
                    "previous execution returned",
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

            action_results: list[ActionExecution] = []

            for action in plan.actions:
                context = ActionContext(
                    execution_id=plan.execution_id,
                    task_id=plan.task_id,
                    plan_id=plan.plan_id,
                    action_ordinal=action.ordinal,
                    idempotency_key=f"{idempotency_key}:{action.ordinal}",
                )
                result = self._dispatcher.dispatch(action, context)
                action_results.append(
                    ActionExecution(
                        ordinal=action.ordinal,
                        action_type=action.action_type,
                        success=result.success,
                        output=result.output,
                        error_code=result.error_code,
                        error_message=result.error_message,
                    )
                )

                if not result.success:
                    break

            succeeded = sum(1 for item in action_results if item.success)
            failed = any(not item.success for item in action_results)

            if failed and succeeded:
                status = "partial_failure"
                reason = "Execution stopped after an action failure."
            elif failed:
                status = "failed"
                reason = "The first action failed."
            else:
                status = "succeeded"
                reason = "All planned actions completed."

            # Resources are consumed even on partial failure: actions may
            # already have incurred costs or produced irreversible effects.
            try:
                consumed = self._reservations.consume(reservation_id)
            except Exception:
                consumed = None

            if consumed is None or not consumed.reserved:
                status = "accounting_failure"
                reason = "Execution completed but resource consumption failed."

            record = ExecutionRecord(
                execution_id=plan.execution_id,
                plan_id=plan.plan_id,
                plan_digest=digest,
                reservation_id=reservation_id,
                status=status,
                actions=tuple(action_results),
                reason=reason,
            )

            # Recording still occurs after action execution. The durable
            # reservation ledger does not yet close the dispatch crash window.
            self._recorder.record(record)
            self._completed[key] = record

            return RuntimeResult(
                accepted=status == "succeeded",
                record=record,
                reason=reason,
            )
