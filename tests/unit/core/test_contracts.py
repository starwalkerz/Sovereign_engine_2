
from sovereign.core.contracts import (
    ValidationIssue,
    ValidationReport,
)
from sovereign.core.errors import ErrorCode


def test_success_report() -> None:
    report = ValidationReport.success()

    assert report.valid is True
    assert report.issues == ()


def test_failure_report() -> None:
    issue = ValidationIssue(
        code=ErrorCode.INVALID_INPUT,
        message="input is invalid",
        path="payload.name",
    )

    report = ValidationReport.failure(issue)

    assert report.valid is False
    assert report.issues == (issue,)


def test_extend_failure_reports() -> None:
    first = ValidationReport.failure(
        ValidationIssue(
            code=ErrorCode.INVALID_INPUT,
            message="first",
        )
    )

    second = ValidationReport.failure(
        ValidationIssue(
            code=ErrorCode.INVALID_VALUE,
            message="second",
        )
    )

    combined = first.extend(second)

    assert combined.valid is False
    assert len(combined.issues) == 2


def test_extend_success_report() -> None:
    report = ValidationReport.success().extend(
        ValidationReport.success()
    )

    assert report.valid is True
    assert report.issues == ()
