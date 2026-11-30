
"""Untrusted interpreter output and strict proposal parsing."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from sovereign.core.canonical import canonical_json_bytes, normalize_json


PROPOSAL_SCHEMA_VERSION = "sovereign-proposal-v1"


class ProposalError(ValueError):
    """Raised when interpreter output violates the proposal schema."""


def _text(value: Any, field: str, limit: int = 8_000) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ProposalError(f"{field} must be a non-empty string")
    if len(value) > limit:
        raise ProposalError(f"{field} exceeds its character limit")
    return value


def _string_tuple(value: Any, field: str, limit: int = 128) -> tuple[str, ...]:
    if not isinstance(value, (list, tuple)):
        raise ProposalError(f"{field} must be an array")
    if len(value) > limit:
        raise ProposalError(f"{field} contains too many entries")
    result = tuple(_text(item, field, 512) for item in value)
    if len(set(result)) != len(result):
        raise ProposalError(f"{field} must not contain duplicates")
    return result


def _exact_keys(value: Any, expected: set[str], field: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise ProposalError(f"{field} must be an object")
    actual = set(value.keys())
    if actual != expected:
        missing = expected - actual
        extra = actual - expected
        raise ProposalError(
            f"{field} has invalid fields; missing={sorted(missing)}, "
            f"extra={sorted(extra)}"
        )
    return value


@dataclass(frozen=True, slots=True)
class ProposedAction:
    action_type: str
    payload: Any
    evidence_ids: tuple[str, ...]
    rationale: str


@dataclass(frozen=True, slots=True)
class ProposedClaim:
    proposition: str
    evidence_ids: tuple[str, ...]
    rationale: str


@dataclass(frozen=True, slots=True)
class CapabilityIntent:
    """A request for later authorization, never a capability grant."""

    capability: str
    resource: str
    action: str
    scope: str


@dataclass(frozen=True, slots=True)
class Interpretation:
    schema_version: str
    disposition: str
    summary: str
    actions: tuple[ProposedAction, ...]
    claims: tuple[ProposedClaim, ...]
    capability_requests: tuple[CapabilityIntent, ...]
    rationale: str


def parse_interpretation(
    raw: Any,
    *,
    max_output_bytes: int = 256_000,
    max_actions: int = 64,
    max_claims: int = 128,
    max_capability_requests: int = 32,
) -> Interpretation:
    """Parse untrusted structured output into a bounded proposal."""

    try:
        frozen = normalize_json(raw)
        encoded = canonical_json_bytes(frozen)
    except Exception as exc:
        raise ProposalError(f"output is not canonical JSON data: {exc}") from exc

    if len(encoded) > max_output_bytes:
        raise ProposalError("interpreter output exceeds byte limit")

    root = _exact_keys(
        frozen,
        {
            "schema_version",
            "disposition",
            "summary",
            "actions",
            "claims",
            "capability_requests",
            "rationale",
        },
        "proposal",
    )

    if root["schema_version"] != PROPOSAL_SCHEMA_VERSION:
        raise ProposalError("unsupported proposal schema version")

    disposition = _text(root["disposition"], "disposition", 32)
    if disposition not in {"complete", "needs_information", "cannot_proceed"}:
        raise ProposalError("invalid disposition")

    raw_actions = root["actions"]
    raw_claims = root["claims"]
    raw_requests = root["capability_requests"]

    if not isinstance(raw_actions, (list, tuple)) or len(raw_actions) > max_actions:
        raise ProposalError("actions must be an array within the configured limit")
    if not isinstance(raw_claims, (list, tuple)) or len(raw_claims) > max_claims:
        raise ProposalError("claims must be an array within the configured limit")
    if (
        not isinstance(raw_requests, (list, tuple))
        or len(raw_requests) > max_capability_requests
    ):
        raise ProposalError("capability_requests exceeds the configured limit")

    actions: list[ProposedAction] = []
    for index, item in enumerate(raw_actions):
        action = _exact_keys(
            item,
            {"action_type", "payload", "evidence_ids", "rationale"},
            f"actions[{index}]",
        )
        actions.append(
            ProposedAction(
                action_type=_text(action["action_type"], "action_type", 256),
                payload=normalize_json(action["payload"]),
                evidence_ids=_string_tuple(action["evidence_ids"], "action evidence_ids"),
                rationale=_text(action["rationale"], "action rationale"),
            )
        )

    claims: list[ProposedClaim] = []
    for index, item in enumerate(raw_claims):
        claim = _exact_keys(
            item,
            {"proposition", "evidence_ids", "rationale"},
            f"claims[{index}]",
        )
        claims.append(
            ProposedClaim(
                proposition=_text(claim["proposition"], "proposition"),
                evidence_ids=_string_tuple(claim["evidence_ids"], "claim evidence_ids"),
                rationale=_text(claim["rationale"], "claim rationale"),
            )
        )

    requests: list[CapabilityIntent] = []
    for index, item in enumerate(raw_requests):
        request = _exact_keys(
            item,
            {"capability", "resource", "action", "scope"},
            f"capability_requests[{index}]",
        )
        requests.append(
            CapabilityIntent(
                capability=_text(request["capability"], "capability", 256),
                resource=_text(request["resource"], "resource", 512),
                action=_text(request["action"], "action", 128),
                scope=_text(request["scope"], "scope", 512),
            )
        )

    return Interpretation(
        schema_version=PROPOSAL_SCHEMA_VERSION,
        disposition=disposition,
        summary=_text(root["summary"], "summary"),
        actions=tuple(actions),
        claims=tuple(claims),
        capability_requests=tuple(requests),
        rationale=_text(root["rationale"], "rationale"),
    )
