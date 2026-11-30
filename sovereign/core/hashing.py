
"""Cryptographic hashing primitives for Sovereign Engine.

Uses SHA-256 with explicit namespace separation.

Hashing establishes content identity and tamper evidence. It does not
establish authenticity, authorship, correctness, or truth.

No third-party dependencies.
"""

from __future__ import annotations

import hashlib
import hmac
from typing import Final

from sovereign.core.canonical import canonical_json_bytes
from sovereign.core.errors import Error, ErrorCode
from sovereign.core.result import Err, Ok, Result


HASH_ALGORITHM: Final[str] = "sha256"
HASH_SIZE_BYTES: Final[int] = 32
HASH_HEX_LENGTH: Final[int] = HASH_SIZE_BYTES * 2

HASH_FORMAT_VERSION: Final[str] = "sovereign-hash-v1"


def hash_bytes(data: bytes) -> str:
    """Return SHA-256 hexadecimal digest of bytes."""
    if not isinstance(data, bytes):
        raise TypeError("data must be bytes")

    return hashlib.sha256(data).hexdigest()


def validate_hash(value: str) -> bool:
    """Check whether a value is a valid lowercase SHA-256 digest."""

    if not isinstance(value, str):
        return False

    if len(value) != HASH_HEX_LENGTH:
        return False

    if value != value.lower():
        return False

    try:
        decoded = bytes.fromhex(value)
    except ValueError:
        return False

    return len(decoded) == HASH_SIZE_BYTES


def hash_canonical(
    value: object,
) -> Result[str, Error]:
    """Hash a canonical JSON-compatible object."""

    serialized = canonical_json_bytes(value)

    if isinstance(serialized, Err):
        return serialized

    return Ok(hash_bytes(serialized.value))


def hash_namespaced(
    namespace: str,
    data: bytes,
) -> str:
    """Hash bytes using explicit namespace separation.

    The namespace must be a non-empty ASCII identifier.

    Formula:
        SHA256(namespace || 0x00 || data)
    """

    if not namespace:
        raise ValueError("namespace must not be empty")

    try:
        namespace_bytes = namespace.encode("ascii")
    except UnicodeEncodeError as exc:
        raise ValueError("namespace must be ASCII") from exc

    if b"\x00" in namespace_bytes:
        raise ValueError("namespace must not contain NUL")

    return hash_bytes(
        namespace_bytes
        + b"\x00"
        + data
    )


def hash_object(
    namespace: str,
    value: object,
) -> Result[str, Error]:
    """Hash a canonical object under a namespace."""

    serialized = canonical_json_bytes(value)

    if isinstance(serialized, Err):
        return serialized

    try:
        digest = hash_namespaced(
            namespace,
            serialized.value,
        )

    except ValueError as exc:
        return Err(
            Error(
                code=ErrorCode.INVALID_INPUT,
                message=str(exc),
            )
        )

    return Ok(digest)


def chain_hash(
    *,
    namespace: str,
    previous_hash: str | None,
    payload: object,
) -> Result[str, Error]:
    """Construct a deterministic chained hash.

    The payload is canonicalized.

    The previous hash must either be None (genesis) or a valid lowercase
    SHA-256 hexadecimal digest.

    Chain structure:
        namespace-separated hash(
            canonical({
                "format": HASH_FORMAT_VERSION,
                "previous": previous_hash,
                "payload": payload
            })
        )
    """

    if previous_hash is not None and not validate_hash(previous_hash):
        return Err(
            Error(
                code=ErrorCode.INVALID_INPUT,
                message="previous_hash is invalid",
            )
        )

    envelope = {
        "format": HASH_FORMAT_VERSION,
        "previous": previous_hash,
        "payload": payload,
    }

    return hash_object(
        namespace,
        envelope,
    )


def verify_hash(
    *,
    expected: str,
    actual: str,
) -> bool:
    """Compare valid hashes using constant-time comparison."""

    if not validate_hash(expected):
        return False

    if not validate_hash(actual):
        return False

    return hmac.compare_digest(
        expected,
        actual,
    )


def verify_chain_link(
    *,
    namespace: str,
    previous_hash: str | None,
    payload: object,
    expected_hash: str,
) -> Result[bool, Error]:
    """Recompute and verify one chain link."""

    computed = chain_hash(
        namespace=namespace,
        previous_hash=previous_hash,
        payload=payload,
    )

    if isinstance(computed, Err):
        return computed

    return Ok(
        verify_hash(
            expected=expected_hash,
            actual=computed.value,
        )
    )
