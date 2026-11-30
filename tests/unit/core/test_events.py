
from dataclasses import replace

from sovereign.core.events import (
    calculate_event_hash,
    create_event,
    verify_event,
    verify_event_sequence,
)
from sovereign.core.result import Ok
from sovereign.core.types import EventId, ExecutionId


EXECUTION = ExecutionId("execution-001")


def make_event(
    sequence: int,
    previous_hash: str | None = None,
    payload: dict | None = None,
):
    return create_event(
        event_id=EventId(f"event-{sequence}"),
        execution_id=EXECUTION,
        event_type="test.event",
        sequence=sequence,
        payload=payload or {"value": sequence},
        occurred_at="2026-11-30T12:00:00Z",
        previous_hash=previous_hash,
    ).unwrap()


def test_event_creation_is_deterministic():
    a = make_event(0)
    b = make_event(0)

    assert a == b
    assert a.event_hash == b.event_hash


def test_event_hash_changes_when_payload_changes():
    a = make_event(0, payload={"value": 1})
    b = make_event(0, payload={"value": 2})

    assert a.event_hash != b.event_hash


def test_event_hash_changes_when_metadata_changes():
    a = make_event(0)

    altered = replace(
        a.envelope,
        event_type="different.event",
    )

    altered_hash = calculate_event_hash(altered).unwrap()

    assert altered_hash != a.event_hash


def test_event_verification_succeeds():
    record = make_event(0)

    assert verify_event(record).unwrap() is True


def test_tampered_record_fails_verification():
    record = make_event(0)

    altered_envelope = replace(
        record.envelope,
        payload={"value": 999},
    )

    altered_record = replace(
        record,
        envelope=altered_envelope,
    )

    assert verify_event(altered_record).unwrap() is False


def test_single_event_sequence_is_valid():
    record = make_event(0)

    result = verify_event_sequence([record])

    assert result.unwrap() is True


def test_multi_event_chain_is_valid():
    first = make_event(0)

    second = make_event(
        1,
        previous_hash=first.event_hash,
    )

    third = make_event(
        2,
        previous_hash=second.event_hash,
    )

    result = verify_event_sequence([first, second, third])

    assert result.unwrap() is True


def test_sequence_gap_fails():
    first = make_event(0)
    third = make_event(2, previous_hash=first.event_hash)

    result = verify_event_sequence([first, third])

    assert result.is_err()


def test_wrong_previous_hash_fails():
    first = make_event(0)
    second = make_event(1, previous_hash="0" * 64)

    result = verify_event_sequence([first, second])

    assert result.is_err()


def test_wrong_execution_id_fails():
    first = make_event(0)

    other = create_event(
        event_id=EventId("other"),
        execution_id=ExecutionId("different-execution"),
        event_type="test.event",
        sequence=1,
        payload={"value": 1},
        occurred_at="2026-11-30T12:00:00Z",
        previous_hash=first.event_hash,
    ).unwrap()

    result = verify_event_sequence([first, other])

    assert result.is_err()


def test_empty_sequence_is_valid():
    assert verify_event_sequence([]).unwrap() is True


def test_event_payload_is_immutable():
    record = make_event(0, payload={"nested": {"value": 1}})

    nested = record.envelope.payload["nested"]

    try:
        nested["value"] = 2
        assert False, "Mutation should have failed"
    except TypeError:
        pass


def test_event_sequence_requires_zero_start_by_default():
    record = make_event(5)

    result = verify_event_sequence([record])

    assert result.is_err()


def test_event_sequence_can_validate_a_segment():
    record = make_event(5)

    result = verify_event_sequence(
        [record],
        expected_first_sequence=5,
    )

    assert result.unwrap() is True
