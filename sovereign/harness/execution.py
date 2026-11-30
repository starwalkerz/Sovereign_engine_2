
"""Bounded interpreter invocation; no state mutation or side effects."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sovereign.harness.context import ContextInput, SkillInput, TaskInput
from sovereign.harness.interpreter import Interpreter
from sovereign.harness.output import Interpretation, ProposalError, parse_interpretation
from sovereign.harness.validation import validate_interpretation


@dataclass(frozen=True, slots=True)
class HarnessResult:
    accepted: bool
    proposal: Interpretation | None
    violations: tuple[str, ...]
    failure_code: str | None = None


def run_interpreter(
    interpreter: Interpreter,
    skill: SkillInput,
    context: ContextInput,
    task: TaskInput,
) -> HarnessResult:
    """Invoke an interpreter and validate its proposal.

    This function deliberately stops before policy authorization and state
    transitions. The caller must not treat acceptance as execution approval.
    """

    try:
        raw = interpreter.interpret(skill, context, task)
    except Exception as exc:
        return HarnessResult(
            accepted=False,
            proposal=None,
            violations=(f"interpreter raised {type(exc).__name__}",),
            failure_code="INTERPRETER_FAILURE",
        )

    try:
        proposal = parse_interpretation(raw)
    except ProposalError as exc:
        return HarnessResult(
            accepted=False,
            proposal=None,
            violations=(str(exc),),
            failure_code="INVALID_INTERPRETATION",
        )
    except Exception as exc:
        return HarnessResult(
            accepted=False,
            proposal=None,
            violations=(f"unexpected parser failure: {type(exc).__name__}",),
            failure_code="PARSER_FAILURE",
        )

    report = validate_interpretation(proposal, skill, context)
    return HarnessResult(
        accepted=report.accepted,
        proposal=proposal if report.accepted else None,
        violations=report.violations,
        failure_code=None if report.accepted else "POLICY_VALIDATION_FAILED",
    )
