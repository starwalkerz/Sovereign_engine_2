
from sovereign.runtime.execution import (
    ActionExecution,
    ExecutionRecord,
)
from sovereign.runtime.persistence import SQLiteExecutionRecorder


def sample_record() -> ExecutionRecord:
    return ExecutionRecord(
        execution_id="execution-01",
        plan_id="plan-01",
        plan_digest="sha256:test",
        reservation_id="reservation-01",
        status="succeeded",
        actions=(
            ActionExecution(
                ordinal=0,
                action_type="report.create",
                success=True,
                output={
                    "report_id": "report-01",
                    "status": "created",
                },
            ),
            ActionExecution(
                ordinal=1,
                action_type="report.publish",
                success=True,
                output={"published": True},
            ),
        ),
        reason="All planned actions completed.",
    )


def test_execution_record_survives_database_reopen(tmp_path):
    database = tmp_path / "sovereign.db"
    original = sample_record()

    with SQLiteExecutionRecorder(database) as recorder:
        recorder.record(original)

    with SQLiteExecutionRecorder(database) as recorder:
        recovered = recorder.get_latest("execution-01")

    assert recovered == original


def test_latest_record_is_selected(tmp_path):
    database = tmp_path / "sovereign.db"

    first = sample_record()

    second = ExecutionRecord(
        execution_id=first.execution_id,
        plan_id=first.plan_id,
        plan_digest=first.plan_digest,
        reservation_id=first.reservation_id,
        status="partial_failure",
        actions=first.actions[:1],
        reason="Second record.",
    )

    with SQLiteExecutionRecorder(database) as recorder:
        recorder.record(first)
        recorder.record(second)

        recovered = recorder.get_latest("execution-01")

    assert recovered == second


def test_lookup_can_be_scoped_to_plan(tmp_path):
    database = tmp_path / "sovereign.db"

    first = sample_record()

    second = ExecutionRecord(
        execution_id="execution-01",
        plan_id="plan-02",
        plan_digest="sha256:second",
        reservation_id="reservation-02",
        status="failed",
        actions=(),
        reason="Different plan.",
    )

    with SQLiteExecutionRecorder(database) as recorder:
        recorder.record(first)
        recorder.record(second)

        recovered = recorder.get_latest(
            "execution-01",
            plan_id="plan-01",
        )

    assert recovered == first


def test_invalid_output_does_not_create_partial_record(tmp_path):
    database = tmp_path / "sovereign.db"

    invalid = ExecutionRecord(
        execution_id="execution-invalid",
        plan_id="plan-invalid",
        plan_digest="sha256:invalid",
        reservation_id="reservation-invalid",
        status="failed",
        actions=(
            ActionExecution(
                ordinal=0,
                action_type="invalid.output",
                success=False,
                output={"unsupported": 1.5},
            ),
        ),
        reason="Test invalid canonical output.",
    )

    with SQLiteExecutionRecorder(database) as recorder:
        try:
            recorder.record(invalid)
        except Exception:
            pass
        else:
            raise AssertionError("Invalid canonical output was accepted.")

        assert recorder.get_latest("execution-invalid") is None


def test_schema_migrations_are_idempotent(tmp_path):
    database = tmp_path / "sovereign.db"

    with SQLiteExecutionRecorder(database):
        pass

    with SQLiteExecutionRecorder(database) as recorder:
        recorder.record(sample_record())
        assert recorder.get_latest("execution-01") is not None
