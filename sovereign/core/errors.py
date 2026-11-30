
"""Structured error types for the Sovereign Engine kernel.

Errors are data. They are intended to be machine-readable, deterministic,
and safe to propagate between kernel components.

This module deliberately has no third-party dependencies.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Final


class ErrorCode(StrEnum):
    """Stable identifiers for machine-readable failures."""

    INVALID_INPUT = "invalid_input"
    INVALID_TYPE = "invalid_type"
    INVALID_VALUE = "invalid_value"

    CONTRACT_VIOLATION = "contract_violation"
    SCHEMA_VIOLATION = "schema_violation"

    UNAUTHORIZED = "unauthorized"
    CAPABILITY_DENIED = "capability_denied"
    POLICY_DENIED = "policy_denied"

    RESOURCE_EXHAUSTED = "resource_exhausted"
    BUDGET_EXCEEDED = "budget_exceeded"
    TIMEOUT = "timeout"

    PLUGIN_NOT_FOUND = "plugin_not_found"
    PLUGIN_INVALID = "plugin_invalid"
    PLUGIN_INCOMPATIBLE = "plugin_incompatible"
    PLUGIN_FAILURE = "plugin_failure"

    MODEL_UNAVAILABLE = "model_unavailable"
    MODEL_FAILURE = "model_failure"
    MODEL_INVALID_OUTPUT = "model_invalid_output"

    EVIDENCE_NOT_FOUND = "evidence_not_found"
    EVIDENCE_INVALID = "evidence_invalid"
    VERIFICATION_FAILED = "verification_failed"
    VERIFICATION_INDETERMINATE = "verification_indeterminate"

    STATE_CONFLICT = "state_conflict"
    INVALID_TRANSITION = "invalid_transition"

    EXECUTION_FAILED = "execution_failed"
    INTERNAL_ERROR = "internal_error"


@dataclass(frozen=True, slots=True)
class ErrorDetail:
    """A structured diagnostic detail.

    `path` identifies the location of the error when applicable.
    `message` must not contain secrets, credentials, or raw sensitive inputs.
    """

    code: ErrorCode
    message: str
    path: str | None = None


@dataclass(frozen=True, slots=True)
class Error:
    """A stable error value suitable for Result objects and audit events."""

    code: ErrorCode
    message: str
    details: tuple[ErrorDetail, ...] = ()
    retryable: bool = False

    def __post_init__(self) -> None:
        if not self.message.strip():
            raise ValueError("Error.message must not be empty")

        if not isinstance(self.details, tuple):
            raise TypeError("Error.details must be a tuple")

    @classmethod
    def from_detail(
        cls,
        detail: ErrorDetail,
        *,
        retryable: bool = False,
    ) -> Error:
        """Construct an Error from one detail."""
        return cls(
            code=detail.code,
            message=detail.message,
            details=(detail,),
            retryable=retryable,
        )


class SovereignError(Exception):
    """Exception wrapper for errors crossing imperative boundaries.

    Exceptions are used for exceptional control flow only. Routine operations
    should return Result values.

    The wrapper preserves the structured error for callers that must cross
    an exception-based API boundary.
    """

    __slots__ = ("error",)

    def __init__(self, error: Error) -> None:
        self.error: Final[Error] = error
        super().__init__(f"{error.code}: {error.message}")

    @property
    def code(self) -> ErrorCode:
        return self.error.code

    @property
    def retryable(self) -> bool:
        return self.error.retryable
