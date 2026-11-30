"""Tests for SQLite-backed execution record persistence."""

from __future__ import annotations

import sqlite3

import pytest

from sovereign.core.errors import SovereignError
from sovereign.runtime.execution import ActionExecution, ExecutionRecord
from sovereign.runtime.persistence import SQLiteExecutionRecorder


def sample_record(
    *,
    execution_id: str = "execution-001",
    plan_id: str = "plan-001",
    status: str = "succeeded",
) -> ExecutionRecord:
    return ExecutionRecord(
        execution_id=execution_id,
        plan_id=plan_id,
        plan_digest="sha256:example-digest",
        reservation_id="reservation-001",
        status=status,
        actions=(
            ActionExecution(
                ordinal=0,
                action_type="example.action",
                success=True,
                output={"accepted": True, "count": 3},
            ),
            ActionExecution(
                ordinal=1,
                action_type="example.second_action",
                success=True,
                output={"completed": True},
            ),
        ),
        reason="All planned actions completed.",
    )


def test_execution_record_survives_database_reopen(tmp_path) -> None:
    database = tmp_path / "execution.sqlite3"
    expected = sample_record()

    with SQLiteExecutionRecorder(database) as recorder:
        recorder.record(expected)

    with SQLiteExecutionRecorder(database) as recorder:
        actual = recorder.get_latest("execution-001")

    assert actual == expected


def test_latest_record_is_selected(tmp_path) -> None:
    database = tmp_path / "execution.sqlite3"

    first = sample_record(status="partial_failure")
    second = sample_record(status="succeeded")

    with SQLiteExecutionRecorder(database) as recorder:
        recorder.record(first)
        recorder.record(second)

        actual = recorder.get_latest("execution-001")

    assert actual == second


def test_lookup_can_be_scoped_to_plan(tmp_path) -> None:
    database = tmp_path / "execution.sqlite3"

    first = sample_record(plan_id="plan-001")
    second = sample_record(plan_id="plan-002")

    with SQLiteExecutionRecorder(database) as recorder:
        recorder.record(first)
        recorder.record(second)

        actual = recorder.get_latest(
            "execution-001",
            plan_id="plan-001",
        )

    assert actual == first


def test_invalid_output_does_not_create_partial_record(tmp_path) -> None:
    database = tmp_path / "execution.sqlite3"

    invalid = ExecutionRecord(
        execution_id="execution-invalid",
        plan_id="plan-invalid",
        plan_digest="sha256:invalid",
        reservation_id="reservation-invalid",
        status="succeeded",
        actions=(
            ActionExecution(
                ordinal=0,
                action_type="example.invalid",
                success=True,
                output=object(),
            ),
        ),
        reason="This record must not be persisted.",
    )

    with SQLiteExecutionRecorder(database) as recorder:
        with pytest.raises(SovereignError):
            recorder.record(invalid)

        assert recorder.get_latest("execution-invalid") is None


def test_schema_migrations_are_idempotent(tmp_path) -> None:
    database = tmp_path / "execution.sqlite3"

    with SQLiteExecutionRecorder(database):
        pass

    with SQLiteExecutionRecorder(database):
        pass

    connection = sqlite3.connect(database)
    try:
        rows = connection.execute(
            "SELECT version FROM schema_migrations ORDER BY version"
        ).fetchall()
    finally:
        connection.close()

    assert rows == [(1,)]


def test_recorder_rejects_use_after_close(tmp_path) -> None:
    database = tmp_path / "execution.sqlite3"
    recorder = SQLiteExecutionRecorder(database)
    recorder.close()

    with pytest.raises(RuntimeError, match="closed"):
        recorder.get_latest("execution-001")
