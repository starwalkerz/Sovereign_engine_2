
from sovereign.core.events import create_event
from sovereign.core.result import Ok
from sovereign.core.state import (
    create_initial_state,
    state_hash,
    transition_state,
    validate_state_integrity,
)
from sovereign.core.types import EventId, ExecutionId, ExecutionStatus


EXECUTION = ExecutionId("execution-state-test")


def initial_state():
    return create_initial_state(
        execution_id=EXECUTION,
        payload={"counter": 0},
    ).unwrap()


def make_transition(
    sequence: int,
    *,
    old_revision: int,
    new_status: str,
    new_payload: dict,
):
    return create_event(
        event_id=EventId(f"transition-{sequence}"),
        execution_id=EXECUTION,
        event_type="state.transition",
        sequence=sequence,
        payload={
            "expected_revision": old_revision,
            "new_revision": old_revision + 1,
            "new_status": new_status,
            "new_payload": new_payload,
        },
        occurred_at="2026-11-30T12:00:00Z",
    ).unwrap()


def test_initial_state():
    state = initial_state()

    assert state.revision == 0
    assert state.status == ExecutionStatus.CREATED
    assert state.parent_hash is None


def test_initial_state_is_deterministic():
    a = initial_state()
    b = initial_state()

    assert a == b
    assert state_hash(a).unwrap() == state_hash(b).unwrap()


def test_created_to_running():
    state = initial_state()

    event = make_transition(
        0,
        old_revision=0,
        new_status="running",
        new_payload={"counter": 1},
    )

    next_state = transition_state(state, event).unwrap()

    assert next_state.revision == 1
    assert next_state.status == ExecutionStatus.RUNNING
    assert next_state.payload["counter"] == 1
    assert next_state.parent_hash == state_hash(state).unwrap()


def test_running_to_completed():
    state = initial_state()

    start = make_transition(
        0,
        old_revision=0,
        new_status="running",
        new_payload={"phase": "work"},
    )

    state = transition_state(state, start).unwrap()

    finish = make_transition(
        1,
        old_revision=1,
        new_status="completed",
        new_payload={"result": "success"},
    )

    state = transition_state(state, finish).unwrap()

    assert state.status == ExecutionStatus.COMPLETED
    assert state.revision == 2


def test_terminal_state_cannot_restart():
    state = initial_state()

    start = make_transition(
        0,
        old_revision=0,
        new_status="running",
        new_payload={},
    )

    state = transition_state(state, start).unwrap()

    finish = make_transition(
        1,
        old_revision=1,
        new_status="completed",
        new_payload={},
    )

    state = transition_state(state, finish).unwrap()

    restart = make_transition(
        2,
        old_revision=2,
        new_status="running",
        new_payload={},
    )

    result = transition_state(state, restart)

    assert result.is_err()


def test_revision_mismatch_rejected():
    state = initial_state()

    event = make_transition(
        0,
        old_revision=5,
        new_status="running",
        new_payload={},
    )

    result = transition_state(state, event)

    assert result.is_err()


def test_sequence_mismatch_rejected():
    state = initial_state()

    event = make_transition(
        1,
        old_revision=0,
        new_status="running",
        new_payload={},
    )

    result = transition_state(state, event)

    assert result.is_err()


def test_wrong_execution_rejected():
    state = initial_state()

    event = create_event(
        event_id=EventId("wrong"),
        execution_id=ExecutionId("other"),
        event_type="state.transition",
        sequence=0,
        payload={
            "expected_revision": 0,
            "new_revision": 1,
            "new_status": "running",
            "new_payload": {},
        },
        occurred_at="2026-11-30T12:00:00Z",
    ).unwrap()

    result = transition_state(state, event)

    assert result.is_err()


def test_wrong_event_type_rejected():
    state = initial_state()

    event = create_event(
        event_id=EventId("wrong-type"),
        execution_id=EXECUTION,
        event_type="task.completed",
        sequence=0,
        payload={},
        occurred_at="2026-11-30T12:00:00Z",
    ).unwrap()

    result = transition_state(state, event)

    assert result.is_err()


def test_state_integrity():
    state = initial_state()

    assert validate_state_integrity(state).unwrap() is True


def test_state_hash_changes_with_payload():
    a = create_initial_state(
        execution_id=EXECUTION,
        payload={"value": 1},
    ).unwrap()

    b = create_initial_state(
        execution_id=EXECUTION,
        payload={"value": 2},
    ).unwrap()

    assert state_hash(a).unwrap() != state_hash(b).unwrap()


def test_failed_transition_does_not_mutate_original():
    state = initial_state()

    event = make_transition(
        0,
        old_revision=0,
        new_status="completed",
        new_payload={},
    )

    result = transition_state(state, event)

    assert result.is_err()
    assert state.revision == 0
    assert state.status == ExecutionStatus.CREATED
