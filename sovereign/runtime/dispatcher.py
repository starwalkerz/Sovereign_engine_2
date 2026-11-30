
"""Exact-match dispatch to trusted, registered action handlers."""

from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import Any, Protocol

from sovereign.core.canonical import normalize_json
from sovereign.harness.planning import PlannedAction


@dataclass(frozen=True, slots=True)
class ActionContext:
    execution_id: str
    task_id: str
    plan_id: str
    action_ordinal: int
    idempotency_key: str


@dataclass(frozen=True, slots=True)
class ActionResult:
    success: bool
    output: Any
    error_code: str | None = None
    error_message: str | None = None


class ActionHandler(Protocol):
    """Trusted code implementing one registered action type."""

    def execute(
        self,
        payload: Any,
        context: ActionContext,
    ) -> ActionResult:
        ...


class ActionRegistry:
    """Immutable-after-startup exact action-type registry."""

    def __init__(self) -> None:
        self._handlers: dict[str, ActionHandler] = {}
        self._sealed = False
        self._lock = threading.RLock()

    def register(self, action_type: str, handler: ActionHandler) -> None:
        if not isinstance(action_type, str) or not action_type.strip():
            raise ValueError("action_type must be a non-empty string")

        with self._lock:
            if self._sealed:
                raise RuntimeError("action registry is sealed")

            if action_type in self._handlers:
                raise ValueError(f"duplicate action handler: {action_type}")

            self._handlers[action_type] = handler

    def seal(self) -> None:
        with self._lock:
            self._sealed = True

    def resolve(self, action_type: str) -> ActionHandler | None:
        with self._lock:
            return self._handlers.get(action_type)

    @property
    def sealed(self) -> bool:
        with self._lock:
            return self._sealed


@dataclass(frozen=True, slots=True)
class DispatchResult:
    success: bool
    output: Any = None
    error_code: str | None = None
    error_message: str | None = None


class ActionDispatcher:
    """Dispatch canonical payloads to explicitly registered handlers."""

    def __init__(self, registry: ActionRegistry) -> None:
        if not registry.sealed:
            raise ValueError("action registry must be sealed before dispatch")

        self._registry = registry

    def dispatch(
        self,
        action: PlannedAction,
        context: ActionContext,
    ) -> DispatchResult:
        handler = self._registry.resolve(action.action_type)

        if handler is None:
            return DispatchResult(
                success=False,
                error_code="ACTION_HANDLER_NOT_FOUND",
                error_message="No trusted handler is registered for this action.",
            )

        try:
            # Re-normalize at the execution boundary. The handler receives
            # immutable canonical data, not planner-owned mutable references.
            payload = normalize_json(action.payload).unwrap()
            result = handler.execute(payload, context)
        except Exception as exc:
            return DispatchResult(
                success=False,
                error_code="ACTION_HANDLER_FAILURE",
                error_message=type(exc).__name__,
            )

        if not isinstance(result, ActionResult):
            return DispatchResult(
                success=False,
                error_code="INVALID_HANDLER_RESULT",
                error_message="Handler returned an invalid result type.",
            )

        if result.success:
            try:
                output = normalize_json(result.output).unwrap()
            except Exception:
                return DispatchResult(
                    success=False,
                    error_code="INVALID_HANDLER_OUTPUT",
                    error_message="Handler output is not canonical JSON data.",
                )

            return DispatchResult(
                success=True,
                output=output,
            )

        return DispatchResult(
            success=False,
            output=None,
            error_code=result.error_code or "ACTION_FAILED",
            error_message=result.error_message or "Action handler reported failure.",
        )
