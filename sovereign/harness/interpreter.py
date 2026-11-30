
"""Interpreter protocol and deterministic mock implementation."""

from __future__ import annotations

from typing import Any, Protocol

from sovereign.harness.context import ContextInput, SkillInput, TaskInput
from sovereign.harness.output import PROPOSAL_SCHEMA_VERSION


class Interpreter(Protocol):
    """An interpreter proposes structured data; it does not execute actions."""

    def interpret(
        self,
        skill: SkillInput,
        context: ContextInput,
        task: TaskInput,
    ) -> Any:
        """Return untrusted structured output.

        Implementations may raise an exception. The harness converts failures
        into explicit rejected execution results.
        """
        ...


class MockInterpreter:
    """Deterministic interpreter for tests and the initial runtime."""

    def __init__(self, response: Any | None = None) -> None:
        self._response = response

    def interpret(
        self,
        skill: SkillInput,
        context: ContextInput,
        task: TaskInput,
    ) -> Any:
        if self._response is not None:
            return self._response

        return {
            "schema_version": PROPOSAL_SCHEMA_VERSION,
            "disposition": "needs_information",
            "summary": "Mock interpreter received the task.",
            "actions": [],
            "claims": [],
            "capability_requests": [],
            "rationale": (
                f"Mock response for task {task.task_id}; "
                f"skill {skill.skill_id} v{skill.version}."
            ),
        }
