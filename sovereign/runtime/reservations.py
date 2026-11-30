
"""Atomic in-memory authorization and resource reservations."""

from __future__ import annotations

import hashlib
import threading
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from typing import Callable, Protocol

from sovereign.core.canonical import canonical_json_bytes
from sovereign.harness.planning import ExecutionPlan, PlanStatus


def plan_digest(plan: ExecutionPlan) -> str:
    """Return a stable digest for the complete plan envelope."""
    payload = {
        "plan_id": plan.plan_id,
        "task_id": plan.task_id,
        "execution_id": plan.execution_id,
        "expected_state_revision": plan.expected_state_revision,
        "expected_state_hash": plan.expected_state_hash,
        "contract_id": plan.contract_id,
        "contract_version": plan.contract_version,
        "disposition": plan.disposition,
        "summary": plan.summary,
        "actions": [
            {
                "ordinal": action.ordinal,
                "action_type": action.action_type,
                "payload": action.payload,
                "evidence_ids": list(action.evidence_ids),
                "rationale": action.rationale,
                "required_capabilities": [
                    {
                        "capability": item.capability,
                        "resource": item.resource,
                        "action": item.action,
                        "scope": item.scope,
                    }
                    for item in action.required_capabilities
                ],
            }
            for action in plan.actions
        ],
        "claims": [
            {
                "ordinal": claim.ordinal,
                "proposition": claim.proposition,
                "evidence_ids": list(claim.evidence_ids),
                "rationale": claim.rationale,
            }
            for claim in plan.claims
        ],
        "capability_requirements": [
            {
                "capability": item.capability,
                "resource": item.resource,
                "action": item.action,
                "scope": item.scope,
            }
            for item in plan.capability_requirements
        ],
        "status": plan.status.value,
        "violations": list(plan.violations),
    }
    digest = hashlib.sha256(canonical_json_bytes(payload)).hexdigest()
    return f"sha256:{digest}"


class ResourceReservationBackend(Protocol):
    """Trusted resource-accounting adapter.

    reserve() must be atomic. It must either reserve the complete request
    or reserve nothing. The token must identify the reservation.
    """

    def reserve(self, plan: ExecutionPlan) -> str | None:
        ...

    def release(self, token: str) -> None:
        ...

    def consume(self, token: str) -> None:
        ...


@dataclass(frozen=True, slots=True)
class Reservation:
    reservation_id: str
    plan_id: str
    plan_digest: str
    resource_token: str | None
    created_at: str
    expires_at: str
    status: str
    idempotency_key: str = ""


@dataclass(frozen=True, slots=True)
class ReservationResult:
    reserved: bool
    reservation: Reservation | None
    reason: str


class ReservationManager(Protocol):
    """Execution-facing contract shared by reservation implementations.

    The protocol deliberately excludes reservation creation because the
    in-memory and durable managers have different creation requirements.

    ExecutionRuntime depends only on these three lifecycle operations.
    """

    def validate(
        self,
        reservation_id: str,
        plan: ExecutionPlan,
        *,
        now: datetime | None = None,
    ) -> ReservationResult:
        ...

    def consume(self, reservation_id: str) -> ReservationResult:
        ...

    def release(self, reservation_id: str) -> ReservationResult:
        ...


class InMemoryReservationManager:
    """Thread-safe reservation manager for the initial runtime.

    Capability evaluation is a pure check. Resource reservation is delegated
    to an atomic backend. This manager does not itself execute actions.
    """

    def __init__(
        self,
        *,
        capability_check: Callable[[object], bool],
        resource_backend: ResourceReservationBackend,
        reservation_ttl_seconds: int = 300,
    ) -> None:
        if (
            isinstance(reservation_ttl_seconds, bool)
            or not isinstance(reservation_ttl_seconds, int)
            or reservation_ttl_seconds < 1
        ):
            raise ValueError(
                "reservation_ttl_seconds must be a positive integer"
            )
        self._capability_check = capability_check
        self._resource_backend = resource_backend
        self._ttl = reservation_ttl_seconds
        self._lock = threading.RLock()
        self._counter = 0
        self._reservations: dict[str, Reservation] = {}

    def reserve(
        self,
        plan: ExecutionPlan,
        *,
        now: datetime | None = None,
    ) -> ReservationResult:
        if plan.status is not PlanStatus.READY_FOR_AUTHORIZATION:
            return ReservationResult(False, None, "plan is not eligible")

        current = now or datetime.now(timezone.utc)
        if current.tzinfo is None or current.utcoffset() is None:
            raise ValueError("now must be timezone-aware")

        digest = plan_digest(plan)

        with self._lock:
            for requirement in plan.capability_requirements:
                try:
                    allowed = self._capability_check(requirement)
                except Exception:
                    return ReservationResult(
                        False, None, "capability policy evaluation failed"
                    )
                if not allowed:
                    return ReservationResult(
                        False, None, "required capability denied"
                    )

            try:
                resource_token = self._resource_backend.reserve(plan)
            except Exception:
                return ReservationResult(
                    False, None, "resource reservation failed"
                )

            if not resource_token:
                return ReservationResult(
                    False, None, "resource budget unavailable"
                )

            self._counter += 1
            reservation_id = f"reservation-{self._counter:016d}"
            expires = current.astimezone(timezone.utc) + timedelta(
                seconds=self._ttl
            )

            reservation = Reservation(
                reservation_id=reservation_id,
                plan_id=plan.plan_id,
                plan_digest=digest,
                resource_token=resource_token,
                created_at=current.astimezone(timezone.utc).isoformat(),
                expires_at=expires.isoformat(),
                status="reserved",
            )
            self._reservations[reservation_id] = reservation
            return ReservationResult(True, reservation, "reserved")

    def get(self, reservation_id: str) -> Reservation | None:
        with self._lock:
            return self._reservations.get(reservation_id)

    def validate(
        self,
        reservation_id: str,
        plan: ExecutionPlan,
        *,
        now: datetime | None = None,
    ) -> ReservationResult:
        current = now or datetime.now(timezone.utc)
        if current.tzinfo is None or current.utcoffset() is None:
            raise ValueError("now must be timezone-aware")

        with self._lock:
            reservation = self._reservations.get(reservation_id)
            if reservation is None:
                return ReservationResult(False, None, "reservation not found")

            if reservation.status != "reserved":
                return ReservationResult(
                    False, reservation, "reservation inactive"
                )

            if reservation.plan_id != plan.plan_id:
                return ReservationResult(
                    False, reservation, "plan ID mismatch"
                )
            if reservation.plan_digest != plan_digest(plan):
                return ReservationResult(
                    False, reservation, "plan digest mismatch"
                )

            expires = datetime.fromisoformat(reservation.expires_at)
            if current.astimezone(timezone.utc) >= expires:
                if reservation.resource_token is None:
                    return ReservationResult(
                        False,
                        reservation,
                        "resource token missing during expiry",
                    )

                self._resource_backend.release(reservation.resource_token)
                expired = replace(reservation, status="expired")
                self._reservations[reservation_id] = expired
                return ReservationResult(
                    False, expired, "reservation expired"
                )

            return ReservationResult(True, reservation, "valid")

    def consume(self, reservation_id: str) -> ReservationResult:
        with self._lock:
            reservation = self._reservations.get(reservation_id)
            if reservation is None:
                return ReservationResult(False, None, "reservation not found")
            if reservation.status != "reserved":
                return ReservationResult(
                    False, reservation, "reservation inactive"
                )
            if reservation.resource_token is None:
                return ReservationResult(
                    False, reservation, "resource token missing"
                )

            self._resource_backend.consume(reservation.resource_token)
            consumed = replace(reservation, status="consumed")
            self._reservations[reservation_id] = consumed
            return ReservationResult(True, consumed, "consumed")

    def release(self, reservation_id: str) -> ReservationResult:
        with self._lock:
            reservation = self._reservations.get(reservation_id)
            if reservation is None:
                return ReservationResult(False, None, "reservation not found")
            if reservation.status != "reserved":
                return ReservationResult(
                    False, reservation, "reservation inactive"
                )
            if reservation.resource_token is None:
                return ReservationResult(
                    False, reservation, "resource token missing"
                )

            self._resource_backend.release(reservation.resource_token)
            released = replace(reservation, status="released")
            self._reservations[reservation_id] = released
            return ReservationResult(True, released, "released")
