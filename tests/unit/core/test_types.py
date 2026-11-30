
import pytest

from sovereign.core.types import (
    ExecutionId,
    ExecutionStatus,
    StateSnapshot,
    TaskId,
    TaskSpec,
)


def test_task_spec_rejects_empty_type() -> None:
    with pytest.raises(ValueError):
        TaskSpec(
            task_id=TaskId("task-1"),
            task_type="",
            input_payload={},
        )


def test_task_spec_rejects_self_dependency() -> None:
    with pytest.raises(ValueError):
        TaskSpec(
            task_id=TaskId("task-1"),
            task_type="generic",
            input_payload={},
            dependencies=(TaskId("task-1"),),
        )


def test_task_spec_rejects_duplicate_dependencies() -> None:
    dependency = TaskId("task-2")

    with pytest.raises(ValueError):
        TaskSpec(
            task_id=TaskId("task-1"),
            task_type="generic",
            input_payload={},
            dependencies=(dependency, dependency),
        )


def test_state_revision_must_be_nonnegative() -> None:
    with pytest.raises(ValueError):
        StateSnapshot(
            execution_id=ExecutionId("exec-1"),
            revision=-1,
            status=ExecutionStatus.CREATED,
            payload={},
        )


def test_state_snapshot() -> None:
    state = StateSnapshot(
        execution_id=ExecutionId("exec-1"),
        revision=0,
        status=ExecutionStatus.CREATED,
        payload={},
    )

    assert state.revision == 0
    assert state.status == ExecutionStatus.CREATED


import pytest

from sovereign.core.types import (
    ExecutionContext,
    ExecutionId,
    ModelId,
    StateSnapshot,
    ExecutionStatus,
    TaskId,
    TaskSpec,
)


def test_task_payload_is_deeply_immutable():
    task = TaskSpec(
        task_id=TaskId("t1"),
        task_type="analysis",
        input_payload={"nested": {"items": [1, 2, 3]}},
    )

    assert task.input_payload["nested"]["items"] == (1, 2, 3)

    with pytest.raises(TypeError):
        task.input_payload["new"] = "value"


def test_state_payload_is_deeply_immutable():
    snapshot = StateSnapshot(
        execution_id=ExecutionId("exec-1"),
        revision=0,
        status=ExecutionStatus.CREATED,
        payload={"counter": 1, "nested": {"active": True}},
    )

    with pytest.raises(TypeError):
        snapshot.payload["counter"] = 2

    with pytest.raises(TypeError):
        snapshot.payload["nested"]["active"] = False


def test_execution_context_metadata_is_immutable():
    context = ExecutionContext(
        execution_id=ExecutionId("exec-1"),
        domain_id=None,
        language="en",
        model_id=ModelId("local-model"),
        configuration_hash="a" * 64,
        metadata={"temperature": 0, "tags": ["test"]},
    )

    assert context.metadata["tags"] == ("test",)

    with pytest.raises(TypeError):
        context.metadata["temperature"] = 1


def test_float_payload_rejected():
    with pytest.raises(ValueError):
        TaskSpec(
            task_id=TaskId("t1"),
            task_type="analysis",
            input_payload={"temperature": 0.5},
        )


def test_boolean_priority_rejected():
    with pytest.raises(TypeError):
        TaskSpec(
            task_id=TaskId("t1"),
            task_type="analysis",
            input_payload={},
            priority=True,
        )
