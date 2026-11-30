
"""Append-only, hash-chained audit records."""

from __future__ import annotations

from dataclasses import dataclass, field
from threading import RLock

from sovereign.core.canonical import normalize_json
from sovereign.core.errors import Error, ErrorCode
from sovereign.core.hashing import hash_object, validate_hash
from sovereign.core.result import Err, Ok, Result


AUDIT_HASH_NAMESPACE = "sovereign:audit:v1"


@dataclass(frozen=True, slots=True)
class AuditEntry:
    """One immutable audit event."""

    sequence: int
    audit_id: str
    occurred_at: str
    actor: str
    action: str
    outcome: str
    references: tuple[str, ...]
    details: object
    previous_hash: str | None
    entry_hash: str

    def __post_init__(self) -> None:
        if self.sequence < 0:
            raise ValueError("Audit sequence cannot be negative")

        for name, value in (
            ("audit_id", self.audit_id),
            ("occurred_at", self.occurred_at),
            ("actor", self.actor),
            ("action", self.action),
            ("outcome", self.outcome),
        ):
            if not value.strip():
                raise ValueError(f"{name} cannot be empty")

        if not validate_hash(self.entry_hash):
            raise ValueError("entry_hash must be a valid SHA-256 digest")

        if self.previous_hash is not None and not validate_hash(
            self.previous_hash
        ):
            raise ValueError("previous_hash must be a valid SHA-256 digest")

        if not isinstance(self.references, tuple):
            object.__setattr__(self, "references", tuple(self.references))


def audit_payload(
    *,
    sequence: int,
    audit_id: str,
    occurred_at: str,
    actor: str,
    action: str,
    outcome: str,
    references: tuple[str, ...],
    details: object,
    previous_hash: str | None,
) -> dict[str, object]:
    """Return the exact data covered by the audit digest."""
    return {
        "sequence": sequence,
        "audit_id": audit_id,
        "occurred_at": occurred_at,
        "actor": actor,
        "action": action,
        "outcome": outcome,
        "references": list(references),
        "details": details,
        "previous_hash": previous_hash,
    }


def calculate_audit_hash(payload: dict[str, object]) -> Result[str, Error]:
    return hash_object(AUDIT_HASH_NAMESPACE, payload)


@dataclass(slots=True)
class InMemoryAuditLog:
    """Thread-safe append-only audit log for one process."""

    _entries: list[AuditEntry] = field(default_factory=list)
    _lock: RLock = field(default_factory=RLock, repr=False)

    def append(
        self,
        *,
        audit_id: str,
        occurred_at: str,
        actor: str,
        action: str,
        outcome: str,
        references: tuple[str, ...] = (),
        details: object = None,
    ) -> Result[AuditEntry, Error]:
        """Append an entry using the current log head."""

        normalized = normalize_json(details)

        if normalized.is_err():
            return Err(normalized.unwrap_err())

        with self._lock:
            sequence = len(self._entries)
            previous_hash = (
                self._entries[-1].entry_hash
                if self._entries
                else None
            )

            payload = audit_payload(
                sequence=sequence,
                audit_id=audit_id,
                occurred_at=occurred_at,
                actor=actor,
                action=action,
                outcome=outcome,
                references=references,
                details=normalized.unwrap(),
                previous_hash=previous_hash,
            )

            digest = calculate_audit_hash(payload)

            if digest.is_err():
                return Err(digest.unwrap_err())

            try:
                entry = AuditEntry(
                    sequence=sequence,
                    audit_id=audit_id,
                    occurred_at=occurred_at,
                    actor=actor,
                    action=action,
                    outcome=outcome,
                    references=references,
                    details=normalized.unwrap(),
                    previous_hash=previous_hash,
                    entry_hash=digest.unwrap(),
                )
            except (TypeError, ValueError) as exc:
                return Err(
                    Error(
                        code=ErrorCode.INVALID_INPUT,
                        message=f"Invalid audit entry: {exc}",
                    )
                )

            if any(item.audit_id == audit_id for item in self._entries):
                return Err(
                    Error(
                        code=ErrorCode.STATE_CONFLICT,
                        message="Audit ID already exists.",
                    )
                )

            self._entries.append(entry)
            return Ok(entry)

    def entries(self) -> tuple[AuditEntry, ...]:
        with self._lock:
            return tuple(self._entries)

    def head_hash(self) -> str | None:
        with self._lock:
            if not self._entries:
                return None
            return self._entries[-1].entry_hash


def verify_audit_chain(
    entries: tuple[AuditEntry, ...],
) -> Result[bool, Error]:
    """Verify audit sequence, linkage, and record digests."""

    previous_hash: str | None = None

    for expected_sequence, entry in enumerate(entries):
        if entry.sequence != expected_sequence:
            return Err(
                Error(
                    code=ErrorCode.VERIFICATION_FAILED,
                    message="Audit sequence discontinuity.",
                )
            )

        if entry.previous_hash != previous_hash:
            return Err(
                Error(
                    code=ErrorCode.VERIFICATION_FAILED,
                    message=(
                        f"Audit chain link mismatch at "
                        f"sequence {entry.sequence}."
                    ),
                )
            )

        payload = audit_payload(
            sequence=entry.sequence,
            audit_id=entry.audit_id,
            occurred_at=entry.occurred_at,
            actor=entry.actor,
            action=entry.action,
            outcome=entry.outcome,
            references=entry.references,
            details=entry.details,
            previous_hash=entry.previous_hash,
        )

        calculated = calculate_audit_hash(payload)

        if calculated.is_err():
            return Err(calculated.unwrap_err())

        if calculated.unwrap() != entry.entry_hash:
            return Err(
                Error(
                    code=ErrorCode.VERIFICATION_FAILED,
                    message=(
                        f"Audit digest mismatch at "
                        f"sequence {entry.sequence}."
                    ),
                )
            )

        previous_hash = entry.entry_hash




    return Ok(True)
