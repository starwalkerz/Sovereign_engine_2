
"""Evidence registration and append-only in-memory ledger."""

from __future__ import annotations

from dataclasses import dataclass, field
from threading import RLock
from typing import Protocol

from sovereign.core.canonical import normalize_json
from sovereign.core.errors import Error, ErrorCode
from sovereign.core.hashing import hash_object
from sovereign.core.provenance import Provenance
from sovereign.core.result import Err, Ok, Result
from sovereign.evidence.models import (
    EvidenceClass,
    EvidenceRecord,
)


EVIDENCE_HASH_NAMESPACE = "sovereign:evidence:v1"


def provenance_payload(provenance: Provenance) -> dict[str, object]:
    """Convert provenance into canonical hashable data."""
    return {
        "kind": provenance.kind.value,
        "source_id": provenance.source_id,
        "source_name": provenance.source_name,
        "collected_at": provenance.collected_at,
        "collector": provenance.collector,
        "trust_level": provenance.trust_level.value,
        "parent_evidence_ids": list(provenance.parent_evidence_ids),
        "source_uri": provenance.source_uri,
        "transformations": [
            {
                "operation": item.operation,
                "actor": item.actor,
                "occurred_at": item.occurred_at,
                "implementation": item.implementation,
                "input_hashes": list(item.input_hashes),
                "output_hash": item.output_hash,
            }
            for item in provenance.transformations
        ],
    }


def create_evidence(
    *,
    evidence_id: str,
    evidence_class: EvidenceClass,
    content: object,
    provenance: Provenance,
    media_type: str,
    description: str,
) -> Result[EvidenceRecord, Error]:
    """Normalize and create a content-addressed evidence record."""

    normalized = normalize_json(content)

    if normalized.is_err():
        return Err(normalized.unwrap_err())

    content_value = normalized.unwrap()

    content_digest = hash_object(
        EVIDENCE_HASH_NAMESPACE,
        {
            "content": content_value,
            "media_type": media_type,
        },
    )

    if content_digest.is_err():
        return Err(content_digest.unwrap_err())

        record_digest = calculate_evidence_record_hash(
        evidence_id=evidence_id,
        evidence_class=evidence_class,
        content_hash=content_digest.unwrap(),
        provenance=provenance,
        media_type=media_type,
        description=description,
    )

    if record_digest.is_err():
        return Err(record_digest.unwrap_err())

    try:
        return Ok(
            EvidenceRecord(
                evidence_id=evidence_id,
                evidence_class=evidence_class,
                content=content_value,
                content_hash=content_digest.unwrap(),
                provenance=provenance,
                media_type=media_type,
                description=description,
                record_hash=record_digest.unwrap(),
            )
        )
    except (TypeError, ValueError) as exc:
        return Err(
            Error(
                code=ErrorCode.EVIDENCE_INVALID,
                message=f"Invalid evidence record: {exc}",
            )
        )


class EvidenceStore(Protocol):
    """Storage contract for append-only evidence records."""

    def add(
        self,
        record: EvidenceRecord,
    ) -> Result[EvidenceRecord, Error]:
        ...

    def get(
        self,
        evidence_id: str,
    ) -> Result[EvidenceRecord, Error]:
        ...

    def list_ids(self) -> tuple[str, ...]:
        ...


@dataclass(slots=True)
class InMemoryEvidenceLedger:
    """Thread-safe in-memory append-only evidence ledger."""

    _records: dict[str, EvidenceRecord] = field(default_factory=dict)
    _lock: RLock = field(default_factory=RLock, repr=False)

verified = verify_evidence_record(record)

if verified.is_err():
    return Err(verified.unwrap_err())

if not verified.unwrap():
    return Err(
        Error(
            code=ErrorCode.VERIFICATION_FAILED,
            message="Evidence content hash does not match its content.",
        )
    )

    def add(
        self,
        record: EvidenceRecord,
    ) -> Result[EvidenceRecord, Error]:
        with self._lock:
            if record.evidence_id in self._records:
                existing = self._records[record.evidence_id]

                if existing == record:
                    return Ok(existing)

                return Err(
                    Error(
                        code=ErrorCode.STATE_CONFLICT,
                        message=(
                            "Evidence ID already exists with "
                            "different content."
                        ),
                    )
                )

            self._records[record.evidence_id] = record
            return Ok(record)

    def get(
        self,
        evidence_id: str,
    ) -> Result[EvidenceRecord, Error]:
        with self._lock:
            record = self._records.get(evidence_id)

            if record is None:
                return Err(
                    Error(
                        code=ErrorCode.EVIDENCE_MISSING,
                        message=f"Evidence not found: {evidence_id}",
                    )
                )

            return Ok(record)

    def list_ids(self) -> tuple[str, ...]:
        with self._lock:
            return tuple(sorted(self._records))

    EVIDENCE_RECORD_NAMESPACE = "sovereign:evidence-record:v1"


def calculate_evidence_record_hash(
    *,
    evidence_id: str,
    evidence_class: EvidenceClass,
    content_hash: str,
    provenance: Provenance,
    media_type: str,
    description: str,
) -> Result[str, Error]:
    return hash_object(
        EVIDENCE_RECORD_NAMESPACE,
        {
            "evidence_id": evidence_id,
            "evidence_class": evidence_class.value,
            "content_hash": content_hash,
            "provenance": provenance_payload(provenance),
            "media_type": media_type,
            "description": description,
        },
    )


def verify_evidence_record(
    record: EvidenceRecord,
) -> Result[bool, Error]:
    """Recalculate the content digest of a stored evidence record."""

    calculated = hash_object(
        EVIDENCE_HASH_NAMESPACE,
        {
            "content": record.content,
            "media_type": record.media_type,
        },
    )

    if calculated.is_err():
        return Err(calculated.unwrap_err())

    return Ok(calculated.unwrap() == record.content_hash)

def verify_evidence_record(
    record: EvidenceRecord,
) -> Result[bool, Error]:
    """Verify both evidence content and its metadata envelope."""

    content_digest = hash_object(
        EVIDENCE_HASH_NAMESPACE,
        {
            "content": record.content,
            "media_type": record.media_type,
        },
    )

    if content_digest.is_err():
        return Err(content_digest.unwrap_err())

    if content_digest.unwrap() != record.content_hash:
        return Ok(False)

    record_digest = calculate_evidence_record_hash(
        evidence_id=record.evidence_id,
        evidence_class=record.evidence_class,
        content_hash=record.content_hash,
        provenance=record.provenance,
        media_type=record.media_type,
        description=record.description,
    )

    if record_digest.is_err():
        return Err(record_digest.unwrap_err())

    return Ok(record_digest.unwrap() == record.record_hash)
