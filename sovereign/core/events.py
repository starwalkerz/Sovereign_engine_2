
"""Deterministic event envelopes and hash-chain verification."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from sovereign.core.canonical import FrozenJSON, normalize_json
from sovereign.core.errors import Error, ErrorCode
from sovereign.core.hashing import hash_object, validate_hash
from sovereign.core.result import Err, Ok, Result
from sovereign.core.types import (
    EventEnvelope,
    EventId,
    ExecutionId,
    FrozenJSONMapping,
    SchemaVersion,
)


EVENT_HASH_NAMESPACE = "sovereign:event:v1"


@dataclass(frozen=True, slots=True)
class EventRecord:
    """An event envelope accompanied by its integrity hash."""

    envelope: EventEnvelope
    event_hash: str

    def __post_init__(self) -> None:
        if not validate_hash(self.event_hash):
            raise ValueError("event_hash must be a valid SHA-256 digest")


def event_hash_payload(
    envelope: EventEnvelope,
) -> dict[str, object]:
    """Build the canonical content hashed for an event."""
    return {
        "event_id": str(envelope.event_id),
        "execution_id": str(envelope.execution_id),
        "event_type": envelope.event_type,
        "sequence": envelope.sequence,
        "payload": envelope.payload,
        "occurred_at": envelope.occurred_at,
        "schema_version": int(envelope.schema_version),
        "previous_hash": envelope.previous_hash,
    }


def calculate_event_hash(
    envelope: EventEnvelope,
) -> Result[str, Error]:
    """Calculate an event's integrity hash."""
    return hash_object(
        EVENT_HASH_NAMESPACE,
        event_hash_payload(envelope),
    )


def create_event(
    *,
    event_id: EventId,
    execution_id: ExecutionId,
    event_type: str,
    sequence: int,
    payload: FrozenJSONMapping,
    occurred_at: str,
    previous_hash: str | None = None,
    schema_version: int = 1,
) -> Result[EventRecord, Error]:
    """Construct and hash an event without generating implicit values."""

    if sequence < 0:
        return Err(
            Error(
                code=ErrorCode.INVALID_INPUT,
                message="Event sequence cannot be negative.",
            )
        )

    if previous_hash is not None and not validate_hash(previous_hash):
        return Err(
            Error(
                code=ErrorCode.INVALID_INPUT,
                message="previous_hash is not a valid SHA-256 digest.",
            )
        )

    normalized = normalize_json(payload)

    if normalized.is_err():
        return Err(normalized.unwrap_err())

    normalized_payload = normalized.unwrap()

    if not isinstance(normalized_payload, dict) and not hasattr(
        normalized_payload,
        "items",
    ):
        return Err(
            Error(
                code=ErrorCode.INVALID_INPUT,
                message="Event payload must be a JSON object.",
            )
        )

    try:
        envelope = EventEnvelope(
            event_id=event_id,
            execution_id=execution_id,
            event_type=event_type,
            sequence=sequence,
            payload=normalized_payload,  # type: ignore[arg-type]
            occurred_at=occurred_at,
            schema_version=SchemaVersion(schema_version),
            previous_hash=previous_hash,
        )
    except (TypeError, ValueError) as exc:
        return Err(
            Error(
                code=ErrorCode.INVALID_INPUT,
                message=f"Invalid event envelope: {exc}",
            )
        )

    hashed = calculate_event_hash(envelope)

    if hashed.is_err():
        return Err(hashed.unwrap_err())

    return Ok(
        EventRecord(
            envelope=envelope,
            event_hash=hashed.unwrap(),
        )
    )


def verify_event(
    record: EventRecord,
) -> Result[bool, Error]:
    """Verify that the event hash matches its envelope."""
    calculated = calculate_event_hash(record.envelope)

    if calculated.is_err():
        return Err(calculated.unwrap_err())

    return Ok(calculated.unwrap() == record.event_hash)


def verify_event_sequence(
    records: Sequence[EventRecord],
    *,
    execution_id: ExecutionId | None = None,
    expected_first_sequence: int = 0,
    initial_previous_hash: str | None = None,
) -> Result[bool, Error]:
    """Verify ordering, identity, and hash-chain continuity."""

    if expected_first_sequence < 0:
        return Err(
            Error(
                code=ErrorCode.INVALID_INPUT,
                message="Expected first sequence cannot be negative.",
            )
        )

    if initial_previous_hash is not None and not validate_hash(
        initial_previous_hash
    ):
        return Err(
            Error(
                code=ErrorCode.INVALID_INPUT,
                message="Initial previous hash is invalid.",
            )
        )

    previous_hash = initial_previous_hash
    expected_sequence = expected_first_sequence
    expected_execution = execution_id

    for record in records:
        envelope = record.envelope

        if expected_execution is None:
            expected_execution = envelope.execution_id

        if envelope.execution_id != expected_execution:
            return Err(
                Error(
                    code=ErrorCode.STATE_CONFLICT,
                    message="Event sequence contains multiple executions.",
                )
            )

        if envelope.sequence != expected_sequence:
            return Err(
                Error(
                    code=ErrorCode.STATE_CONFLICT,
                    message=(
                        "Event sequence discontinuity: "
                        f"expected {expected_sequence}, "
                        f"got {envelope.sequence}."
                    ),
                )
            )

        if envelope.previous_hash != previous_hash:
            return Err(
                Error(
                    code=ErrorCode.VERIFICATION_FAILED,
                    message=(
                        "Previous-hash mismatch at sequence "
                        f"{envelope.sequence}."
                    ),
                )
            )

        verified = verify_event(record)

        if verified.is_err():
            return Err(verified.unwrap_err())

        if not verified.unwrap():
            return Err(
                Error(
                    code=ErrorCode.VERIFICATION_FAILED,
                    message=(
                        "Event hash mismatch at sequence "
                        f"{envelope.sequence}."
                    ),
                )
            )

        previous_hash = record.event_hash
        expected_sequence += 1

    return Ok(True)
