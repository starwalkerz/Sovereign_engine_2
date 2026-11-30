
"""Immutable execution state and deterministic state evolution."""

from sovereign.core.types import (
    ExecutionId,
    ExecutionStatus,
    StateSnapshot,
)

from __future__ import annotations

from sovereign.core.errors import Error, ErrorCode
from sovereign.core.events import EventRecord, verify_event
from sovereign.core.hashing import hash_object, validate_hash
from sovereign.core.result import Err, Ok, Result
from sovereign.core.transition import DEFAULT_EXECUTION_POLICY, TransitionPolicy
from sovereign.core.types import ExecutionId, StateSnapshot


STATE_HASH_NAMESPACE = "sovereign:state:v1"


def state_hash(
    snapshot: StateSnapshot,
) -> Result[str, Error]:
    """Calculate the canonical hash of a state snapshot."""
    return hash_object(
        STATE_HASH_NAMESPACE,
        {
            "execution_id": str(snapshot.execution_id),
            "revision": snapshot.revision,
            "status": snapshot.status.value,
            "payload": snapshot.payload,
            "parent_hash": snapshot.parent_hash,
        },
    )


def create_initial_state(
    *,
    execution_id: ExecutionId,
    payload: dict,
) -> Result[StateSnapshot, Error]:
    """Create a deterministic initial execution state."""
    try:
        snapshot = StateSnapshot(
            execution_id=execution_id,
            revision=0,
            status=__import__(
                "sovereign.core.types",
                fromlist=["ExecutionStatus"],
            ).ExecutionStatus.CREATED,
            payload=payload,
            parent_hash=None,
        )
    except (TypeError, ValueError) as exc:
        return Err(
            Error(
                code=ErrorCode.INVALID_INPUT,
                message=f"Invalid initial state: {exc}",
            )
        )

    return Ok(snapshot)


def validate_state_integrity(
    snapshot: StateSnapshot,
) -> Result[bool, Error]:
    """Validate structural state invariants."""
    if snapshot.revision < 0:
        return Err(
            Error(
                code=ErrorCode.INVALID_INPUT,
                message="State revision cannot be negative.",
            )
        )

    if snapshot.revision == 0 and snapshot.parent_hash is not None:
        return Err(
            Error(
                code=ErrorCode.STATE_INVALID_TRANSITION,
                message="Initial state must not have a parent hash.",
            )
        )

    if snapshot.revision > 0 and not validate_hash(snapshot.parent_hash):
        return Err(
            Error(
                code=ErrorCode.VERIFICATION_FAILED,
                message="Non-initial state must have a valid parent hash.",
            )
        )

    return Ok(True)


def transition_state(
    current: StateSnapshot,
    event: EventRecord,
    *,
    policy: TransitionPolicy = DEFAULT_EXECUTION_POLICY,
) -> Result[StateSnapshot, Error]:
    """Apply a validated transition event without mutating state."""

    integrity = validate_state_integrity(current)

    if integrity.is_err():
        return Err(integrity.unwrap_err())

    verified = verify_event(event)

    if verified.is_err():
        return Err(verified.unwrap_err())

    if not verified.unwrap():
        return Err(
            Error(
                code=ErrorCode.VERIFICATION_FAILED,
                message="Event integrity verification failed.",
            )
        )

    envelope = event.envelope

    if envelope.execution_id != current.execution_id:
        return Err(
            Error(
                code=ErrorCode.STATE_CONFLICT,
                message="Event belongs to a different execution.",
            )
        )

    if envelope.event_type != "state.transition":
        return Err(
            Error(
                code=ErrorCode.STATE_INVALID_TRANSITION,
                message="Event is not a state.transition event.",
            )
        )

    if envelope.sequence != current.revision:
        return Err(
            Error(
                code=ErrorCode.STATE_CONFLICT,
                message=(
                    "Event sequence does not match state revision. "
                    f"Expected {current.revision}, "
                    f"got {envelope.sequence}."
                ),
            )
        )

    payload = envelope.payload

    if payload.get("expected_revision") != current.revision:
        return Err(
            Error(
                code=ErrorCode.STATE_CONFLICT,
                message="Expected revision does not match current state.",
            )
        )

    if payload.get("new_revision") != current.revision + 1:
        return Err(
            Error(
                code=ErrorCode.STATE_INVALID_TRANSITION,
                message="New revision must increment by exactly one.",
            )
        )

    raw_status = payload.get("new_status")

    if not isinstance(raw_status, str):
        return Err(
            Error(
                code=ErrorCode.INVALID_INPUT,
                message="new_status must be a string.",
            )
        )

    from sovereign.core.types import ExecutionStatus

    try:
        new_status = ExecutionStatus(raw_status)
    except ValueError:
        return Err(
            Error(
                code=ErrorCode.INVALID_INPUT,
                message=f"Unknown execution status: {raw_status}",
            )
        )

    if not policy.permits(current.status, new_status):
        return Err(
            Error(
                code=ErrorCode.STATE_INVALID_TRANSITION,
                message=(
                    f"Transition {current.status.value} -> "
                    f"{new_status.value} is forbidden."
                ),
            )
        )

    raw_payload = payload.get("new_payload")

    if not isinstance(raw_payload, dict) and not hasattr(
        raw_payload,
        "items",
    ):
        return Err(
            Error(
                code=ErrorCode.INVALID_INPUT,
                message="new_payload must be a JSON object.",
            )
        )

    previous_hash = state_hash(current)

    if previous_hash.is_err():
        return Err(previous_hash.unwrap_err())

    try:
        next_state = StateSnapshot(
            execution_id=current.execution_id,
            revision=current.revision + 1,
            status=new_status,
            payload=raw_payload,
            parent_hash=previous_hash.unwrap(),
        )
    except (TypeError, ValueError) as exc:
        return Err(
            Error(
                code=ErrorCode.INVALID_INPUT,
                message=f"Invalid next state: {exc}",
            )
        )

    next_integrity = validate_state_integrity(next_state)

    if next_integrity.is_err():
        return Err(next_integrity.unwrap_err())

    return Ok(next_state)
