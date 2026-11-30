
"""Canonical JSON representation for Sovereign Engine.

Format: sovereign-json-v1

The canonical format deliberately excludes floating-point numbers.
Exact numerical quantities must be represented by integers or strings
whose interpretation is defined by a versioned external contract.

This module defines:
    - strict validation
    - Unicode NFC normalization
    - deep immutability
    - canonical serialization
    - strict JSON parsing

No third-party dependencies.
"""

from __future__ import annotations

import json
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Final, TypeAlias

from sovereign.core.errors import Error, ErrorCode
from sovereign.core.result import Err, Ok, Result


CANONICAL_FORMAT: Final[str] = "sovereign-json-v1"

MIN_INTEGER: Final[int] = -(2**63)
MAX_INTEGER: Final[int] = (2**63) - 1

DEFAULT_MAX_DEPTH: Final[int] = 64
DEFAULT_MAX_BYTES: Final[int] = 16 * 1024 * 1024

FrozenJSONScalar: TypeAlias = str | int | bool | None

FrozenJSON: TypeAlias = (
    FrozenJSONScalar
    | tuple["FrozenJSON", ...]
    | Mapping[str, "FrozenJSON"]
)


@dataclass(frozen=True, slots=True)
class CanonicalLimits:
    """Resource limits for canonical data processing."""

    max_depth: int = DEFAULT_MAX_DEPTH
    max_bytes: int = DEFAULT_MAX_BYTES

    def __post_init__(self) -> None:
        if self.max_depth < 1:
            raise ValueError("max_depth must be positive")

        if self.max_bytes < 1:
            raise ValueError("max_bytes must be positive")


DEFAULT_LIMITS: Final[CanonicalLimits] = CanonicalLimits()


def _normalize_string(value: str) -> str:
    """Normalize strings to Unicode NFC."""
    return unicodedata.normalize("NFC", value)


def normalize_json(
    value: object,
    *,
    limits: CanonicalLimits = DEFAULT_LIMITS,
) -> Result[FrozenJSON, Error]:
    """Validate, normalize and freeze JSON-compatible data.

    Floating-point values are prohibited.

    Supported:
        None
        bool
        signed 64-bit int
        str
        list / tuple
        dict / Mapping with string keys

    Unsupported or ambiguous values are rejected.
    """

    try:
        normalized = _normalize_recursive(
            value,
            depth=0,
            limits=limits,
        )

        encoded = _serialize_normalized(normalized)

        if len(encoded) > limits.max_bytes:
            return Err(
                Error(
                    code=ErrorCode.RESOURCE_EXHAUSTED,
                    message="canonical data exceeds maximum byte size",
                )
            )

        return Ok(normalized)

    except (TypeError, ValueError, RecursionError) as exc:
        return Err(
            Error(
                code=ErrorCode.INVALID_INPUT,
                message=str(exc),
            )
        )


def _normalize_recursive(
    value: object,
    *,
    depth: int,
    limits: CanonicalLimits,
) -> FrozenJSON:
    """Normalize a value recursively."""

    if depth > limits.max_depth:
        raise ValueError("maximum canonical nesting depth exceeded")

    if value is None:
        return None

    # bool must be checked before int because bool subclasses int.
    if isinstance(value, bool):
        return value

    if isinstance(value, int):
        if not MIN_INTEGER <= value <= MAX_INTEGER:
            raise ValueError("integer outside signed 64-bit range")

        return value

    if isinstance(value, float):
        raise TypeError(
            "floating-point values are prohibited in canonical data; "
            "use integers or schema-defined decimal strings"
        )

    if isinstance(value, str):
        return _normalize_string(value)

    if isinstance(value, Mapping):
        normalized_items: dict[str, FrozenJSON] = {}

        for key, child in value.items():
            if not isinstance(key, str):
                raise TypeError("JSON object keys must be strings")

            normalized_key = _normalize_string(key)

            if normalized_key in normalized_items:
                raise ValueError(
                    "object key collision after Unicode normalization"
                )

            normalized_items[normalized_key] = _normalize_recursive(
                child,
                depth=depth + 1,
                limits=limits,
            )

        ordered = dict(
            sorted(
                normalized_items.items(),
                key=lambda item: item[0],
            )
        )

        return MappingProxyType(ordered)

    if isinstance(value, (list, tuple)):
        return tuple(
            _normalize_recursive(
                child,
                depth=depth + 1,
                limits=limits,
            )
            for child in value
        )

    raise TypeError(
        f"unsupported canonical JSON type: {type(value).__name__}"
    )


def thaw_json(value: FrozenJSON) -> object:
    """Convert frozen canonical data into mutable JSON-compatible values."""

    if isinstance(value, Mapping):
        return {
            key: thaw_json(child)
            for key, child in value.items()
        }

    if isinstance(value, tuple):
        return [
            thaw_json(child)
            for child in value
        ]

    return value


def _serialize_normalized(value: FrozenJSON) -> bytes:
    """Serialize normalized values to canonical UTF-8 bytes."""

    thawed = thaw_json(value)

    text = json.dumps(
        thawed,
        ensure_ascii=False,
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    )

    return text.encode("utf-8")


def canonical_json_bytes(
    value: object,
    *,
    limits: CanonicalLimits = DEFAULT_LIMITS,
) -> Result[bytes, Error]:
    """Return canonical UTF-8 JSON bytes."""

    normalized_result = normalize_json(
        value,
        limits=limits,
    )

    if isinstance(normalized_result, Err):
        return normalized_result

    return Ok(
        _serialize_normalized(normalized_result.value)
    )


def canonical_json_text(
    value: object,
    *,
    limits: CanonicalLimits = DEFAULT_LIMITS,
) -> Result[str, Error]:
    """Return canonical JSON as text."""

    byte_result = canonical_json_bytes(
        value,
        limits=limits,
    )

    if isinstance(byte_result, Err):
        return byte_result

    return Ok(
        byte_result.value.decode("utf-8")
    )


def _reject_duplicate_keys(
    pairs: list[tuple[str, object]],
) -> dict[str, object]:
    """Reject duplicate keys in parsed JSON objects."""

    result: dict[str, object] = {}

    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key!r}")

        result[key] = value

    return result


def _reject_float(value: str) -> object:
    """Reject JSON floating-point syntax."""
    raise ValueError(
        f"floating-point JSON number prohibited: {value}"
    )


def _reject_constant(value: str) -> object:
    """Reject non-standard JSON constants."""
    raise ValueError(
        f"invalid JSON constant: {value}"
    )


def parse_json_strict(
    text: str,
    *,
    limits: CanonicalLimits = DEFAULT_LIMITS,
) -> Result[FrozenJSON, Error]:
    """Parse strict JSON into normalized, frozen canonical data.

    Duplicate keys, floating-point numbers and non-standard constants
    are rejected.
    """

    if not isinstance(text, str):
        return Err(
            Error(
                code=ErrorCode.INVALID_TYPE,
                message="JSON input must be text",
            )
        )

    try:
        encoded = text.encode("utf-8")

        if len(encoded) > limits.max_bytes:
            return Err(
                Error(
                    code=ErrorCode.RESOURCE_EXHAUSTED,
                    message="JSON input exceeds maximum byte size",
                )
            )

        parsed = json.loads(
            text,
            object_pairs_hook=_reject_duplicate_keys,
            parse_float=_reject_float,
            parse_constant=_reject_constant,
        )

    except (
        json.JSONDecodeError,
        UnicodeEncodeError,
        ValueError,
        RecursionError,
    ) as exc:
        return Err(
            Error(
                code=ErrorCode.INVALID_INPUT,
                message=f"invalid JSON: {exc}",
            )
        )

    return normalize_json(
        parsed,
        limits=limits,
    )
