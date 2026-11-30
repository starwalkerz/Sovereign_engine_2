
"""Generic contracts and validation primitives.

Contracts define admissibility at component boundaries.
They do not contain domain-specific business logic.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Generic, Protocol, TypeVar, runtime_checkable

from sovereign.core.errors import ErrorCode, ErrorDetail
from sovereign.core.types import SchemaVersion


T = TypeVar("T")
U = TypeVar("U")


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ValidationIssue:
    """One deterministic validation finding."""

    code: ErrorCode
    message: str
    path: str | None = None

    def __post_init__(self) -> None:
        if not self.message.strip():
            raise ValueError("ValidationIssue.message must not be empty")


@dataclass(frozen=True, slots=True)
class ValidationReport:
    """Immutable result of a validation operation."""

    valid: bool
    issues: tuple[ValidationIssue, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.issues, tuple):
            raise TypeError("issues must be a tuple")

        if self.valid and self.issues:
            raise ValueError(
                "a valid report cannot contain validation issues"
            )

        if not self.valid and not self.issues:
            raise ValueError(
                "an invalid report must contain at least one issue"
            )

    @classmethod
    def success(cls) -> ValidationReport:
        """Construct a successful validation report."""
        return cls(valid=True)

    @classmethod
    def failure(
        cls,
        *issues: ValidationIssue,
    ) -> ValidationReport:
        """Construct a failed validation report."""
        if not issues:
            raise ValueError("failure requires at least one issue")

        return cls(valid=False, issues=tuple(issues))

    def extend(
        self,
        other: ValidationReport,
    ) -> ValidationReport:
        """Combine reports without losing existing issues."""
        combined = self.issues + other.issues

        if not combined:
            return ValidationReport.success()

        return ValidationReport(
            valid=False,
            issues=combined,
        )


# ---------------------------------------------------------------------------
# Validator protocol
# ---------------------------------------------------------------------------


@runtime_checkable
class Validator(Protocol[T]):
    """Pure validator interface.

    Validators must not mutate inputs, perform network operations,
    access ambient state, or depend on wall-clock time.

    A validator evaluates admissibility and returns a report.
    """

    def validate(self, value: T) -> ValidationReport:
        ...


# ---------------------------------------------------------------------------
# Generic contract
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Contract(Generic[T]):
    """Versioned contract declaration.

    The validator is supplied explicitly.

    The kernel can identify and version contracts without understanding
    the semantics of the payload.
    """

    contract_id: str
    version: SchemaVersion
    description: str
    validator: Validator[T]

    deterministic: bool = True
    allows_external_effects: bool = False

    def __post_init__(self) -> None:
        if not self.contract_id.strip():
            raise ValueError("contract_id must not be empty")

        if not self.description.strip():
            raise ValueError("description must not be empty")

        if self.deterministic and self.allows_external_effects:
            raise ValueError(
                "deterministic contracts cannot declare external effects"
            )

    def validate(self, value: T) -> ValidationReport:
        """Validate an input against this contract."""
        return self.validator.validate(value)


# ---------------------------------------------------------------------------
# Boundary compatibility
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ContractRequirement:
    """A component's required contract identity and version."""

    contract_id: str
    minimum_version: SchemaVersion
    maximum_version: SchemaVersion | None = None

    def __post_init__(self) -> None:
        if not self.contract_id.strip():
            raise ValueError("contract_id must not be empty")


@dataclass(frozen=True, slots=True)
class ContractCompatibility:
    """Compatibility decision for a contract pair."""

    compatible: bool
    reason: str

    def __post_init__(self) -> None:
        if not self.reason.strip():
            raise ValueError("reason must not be empty")


def issue_to_error_detail(
    issue: ValidationIssue,
) -> ErrorDetail:
    """Convert a validation issue into a structured error detail."""
    return ErrorDetail(
        code=issue.code,
        message=issue.message,
        path=issue.path,
    )
