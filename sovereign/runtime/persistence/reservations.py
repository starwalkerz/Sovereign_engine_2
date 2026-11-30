"""SQLite-backed reservation ledger with backend reconciliation."""

from __future__ import annotations

import sqlite3
import threading
import uuid
from datetime import datetime, timedelta, timezone
from enum import StrEnum
from pathlib import Path
from typing import Callable, Protocol

from sovereign.harness.planning import ExecutionPlan, PlanStatus
from sovereign.runtime.reservations import (
    Reservation,
    ReservationResult,
    plan_digest,
)
from sovereign.runtime.persistence.schema import apply_schema


class BackendReservationStatus(StrEnum):
    RESERVED = "reserved"
    NOT_FOUND = "not_found"
    RELEASED = "released"
    CONSUMED = "consumed"
    UNKNOWN = "unknown"


class BackendReservationState:
    """Authoritative status returned by the external resource backend."""

    def __init__(
        self,
        status: BackendReservationStatus,
        token: str | None = None,
    ) -> None:
        if status is BackendReservationStatus.RESERVED and not token:
            raise ValueError("reserved backend state requires a token")
        self.status = status
        self.token = token


class IdempotentResourceBackend(Protocol):
    """Backend contract required for durable reservation operations.

    Implementations MUST:
    - treat each operation key as an idempotency key;
    - return the same reservation for repeated reserve calls with that key;
    - make consume and release idempotent;
    - provide an authoritative lookup by reservation key;
    - never report NOT_FOUND while an operation with that key may still
      complete asynchronously.

    A backend that cannot provide these guarantees is not suitable for
    this durable adapter.
    """

    def reserve(
        self,
        idempotency_key: str,
        plan: ExecutionPlan,
    ) -> str | None:
        """Reserve all resources or return None for definite denial."""
        ...

    def lookup(
        self,
        idempotency_key: str,
    ) -> BackendReservationState:
        """Return authoritative backend state for the operation key."""
        ...

    def consume(
        self,
        idempotency_key: str,
        token: str,
    ) -> None:
        """Consume the reservation idempotently."""
        ...

    def release(
        self,
        idempotency_key: str,
        token: str,
    ) -> None:
        """Release the reservation idempotently."""
        ...


class DurableReservationManager:
    """Persistent reservation state machine backed by SQLite.

    External operations are never performed inside a SQLite transaction.
    The database records a pending transition first. The backend operation
    then uses the durable idempotency key. A subsequent transaction records
    the confirmed result.

    Pending transitions must be reconciled after uncertain outcomes.
    """

    def __init__(
        self,
        database: str | Path,
        *,
        capability_check: Callable[[object], bool],
        resource_backend: IdempotentResourceBackend,
        reservation_ttl_seconds: int = 300,
        timeout_seconds: float = 5.0,
    ) -> None:
        if (
            isinstance(reservation_ttl_seconds, bool)
            or not isinstance(reservation_ttl_seconds, int)
            or reservation_ttl_seconds < 1
        ):
            raise ValueError(
                "reservation_ttl_seconds must be a positive integer"
            )
        if (
            isinstance(timeout_seconds, bool)
            or not isinstance(timeout_seconds, (int, float))
            or timeout_seconds <= 0
        ):
            raise ValueError("timeout_seconds must be positive")

        self._capability_check = capability_check
        self._backend = resource_backend
        self._ttl = reservation_ttl_seconds
        self._lock = threading.RLock()
        self._closed = False

        self._connection = sqlite3.connect(
            str(database),
            timeout=float(timeout_seconds),
            isolation_level=None,
            check_same_thread=False,
        )
        self._connection.row_factory = sqlite3.Row

        try:
            self._connection.execute("PRAGMA foreign_keys = ON")
            self._connection.execute(
                f"PRAGMA busy_timeout = {int(timeout_seconds * 1000)}"
            )
            self._connection.execute("PRAGMA journal_mode = WAL")
            self._connection.execute("PRAGMA synchronous = FULL")
            apply_schema(self._connection)
        except BaseException:
            self._connection.close()
            self._closed = True
            raise

    def _ensure_open(self) -> None:
        if self._closed:
            raise RuntimeError("reservation manager is closed")

    @staticmethod
    def _now(value: datetime | None = None) -> datetime:
        current = value or datetime.now(timezone.utc)
        if current.tzinfo is None or current.utcoffset() is None:
            raise ValueError("datetime must be timezone-aware")
        return current.astimezone(timezone.utc)

    def _reservation_from_row(self, row: sqlite3.Row) -> Reservation:
        return Reservation(
            reservation_id=str(row["reservation_id"]),
            plan_id=str(row["plan_id"]),
            plan_digest=str(row["plan_digest"]),
            resource_token=row["resource_token"],
            created_at=str(row["created_at"]),
            expires_at=str(row["expires_at"]),
            status=str(row["status"]),
            idempotency_key=str(row["idempotency_key"]),
        )

    def _get_row(
        self,
        reservation_id: str,
    ) -> sqlite3.Row | None:
        return self._connection.execute(
            """
            SELECT *
            FROM reservations
            WHERE reservation_id = ?
            """,
            (reservation_id,),
        ).fetchone()

    def get(self, reservation_id: str) -> Reservation | None:
        with self._lock:
            self._ensure_open()
            row = self._get_row(reservation_id)
            if row is None:
                return None
            return self._reservation_from_row(row)

    def get_by_key(self, idempotency_key: str) -> Reservation | None:
        with self._lock:
            self._ensure_open()
            row = self._connection.execute(
                """
                SELECT *
                FROM reservations
                WHERE idempotency_key = ?
                """,
                (idempotency_key,),
            ).fetchone()
            if row is None:
                return None
            return self._reservation_from_row(row)

    def _append_event(
        self,
        reservation_id: str,
        previous_status: str | None,
        new_status: str,
        detail: str,
    ) -> None:
        self._connection.execute(
            """
            INSERT INTO reservation_events (
                reservation_id,
                previous_status,
                new_status,
                occurred_at,
                detail
            )
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                reservation_id,
                previous_status,
                new_status,
                datetime.now(timezone.utc).isoformat(),
                detail,
            ),
        )

    def _transition(
        self,
        reservation_id: str,
        *,
        expected_statuses: tuple[str, ...],
        new_status: str,
        detail: str,
        resource_token: str | None = None,
        update_token: bool = False,
    ) -> Reservation | None:
        """Compare-and-set a state transition and append its audit event."""
        with self._lock:
            self._ensure_open()
            self._connection.execute("BEGIN IMMEDIATE")

            try:
                row = self._get_row(reservation_id)
                if row is None:
                    self._connection.rollback()
                    return None

                previous_status = str(row["status"])
                if previous_status not in expected_statuses:
                    self._connection.rollback()
                    return self._reservation_from_row(row)

                if update_token:
                    self._connection.execute(
                        """
                        UPDATE reservations
                        SET status = ?, resource_token = ?, last_error = NULL
                        WHERE reservation_id = ?
                        """,
                        (new_status, resource_token, reservation_id),
                    )
                else:
                    self._connection.execute(
                        """
                        UPDATE reservations
                        SET status = ?, last_error = NULL
                        WHERE reservation_id = ?
                        """,
                        (new_status, reservation_id),
                    )

                self._append_event(
                    reservation_id,
                    previous_status,
                    new_status,
                    detail,
                )
                self._connection.commit()

                updated = self._get_row(reservation_id)
                if updated is None:
                    return None
                return self._reservation_from_row(updated)

            except BaseException:
                self._connection.rollback()
                raise

    def _set_error(
        self,
        reservation_id: str,
        error: Exception,
    ) -> None:
        with self._lock:
            self._ensure_open()
            self._connection.execute(
                """
                UPDATE reservations
                SET last_error = ?
                WHERE reservation_id = ?
                """,
                (type(error).__name__, reservation_id),
            )

    def reserve(
        self,
        plan: ExecutionPlan,
        *,
        idempotency_key: str,
        now: datetime | None = None,
    ) -> ReservationResult:
        """Persist a pending reservation, then call the resource backend."""
        if plan.status is not PlanStatus.READY_FOR_AUTHORIZATION:
            return ReservationResult(False, None, "plan is not eligible")

        if not isinstance(idempotency_key, str) or not idempotency_key.strip():
            raise ValueError("idempotency_key must be non-empty")
        if len(idempotency_key) > 512:
            raise ValueError("idempotency_key exceeds 512 characters")

        current = self._now(now)
        digest = plan_digest(plan)

        for requirement in plan.capability_requirements:
            try:
                allowed = self._capability_check(requirement)
            except Exception:
                return ReservationResult(
                    False,
                    None,
                    "capability policy evaluation failed",
                )
            if not allowed:
                return ReservationResult(
                    False,
                    None,
                    "required capability denied",
                )

        reservation_id = str(uuid.uuid4())
        created_at = current.isoformat()
        expires_at = (
            current + timedelta(seconds=self._ttl)
        ).isoformat()

        with self._lock:
            self._ensure_open()
            self._connection.execute("BEGIN IMMEDIATE")

            try:
                existing = self._connection.execute(
                    """
                    SELECT *
                    FROM reservations
                    WHERE idempotency_key = ?
                    """,
                    (idempotency_key,),
                ).fetchone()

                if existing is not None:
                    reservation = self._reservation_from_row(existing)
                    self._connection.rollback()

                    if reservation.plan_digest != digest:
                        return ReservationResult(
                            False,
                            reservation,
                            "idempotency key reused for another plan",
                        )

                    if reservation.status == "reserved":
                        return ReservationResult(
                            True,
                            reservation,
                            "previous reservation returned",
                        )

                    return ReservationResult(
                        False,
                        reservation,
                        f"reservation is {reservation.status}",
                    )

                self._connection.execute(
                    """
                    INSERT INTO reservations (
                        reservation_id,
                        idempotency_key,
                        plan_id,
                        plan_digest,
                        resource_token,
                        created_at,
                        expires_at,
                        status,
                        last_error
                    )
                    VALUES (?, ?, ?, ?, NULL, ?, ?, 'pending', NULL)
                    """,
                    (
                        reservation_id,
                        idempotency_key,
                        plan.plan_id,
                        digest,
                        created_at,
                        expires_at,
                    ),
                )
                self._append_event(
                    reservation_id,
                    None,
                    "pending",
                    "Reservation intent persisted before backend call.",
                )
                self._connection.commit()

            except BaseException:
                self._connection.rollback()
                raise

        # No SQLite transaction is held while calling an external system.
        try:
            token = self._backend.reserve(idempotency_key, plan)
        except Exception as exc:
            self._set_error(reservation_id, exc)
            pending = self.get(reservation_id)
            return ReservationResult(
                False,
                pending,
                "backend outcome uncertain; reconciliation required",
            )

        if token is None:
            updated = self._transition(
                reservation_id,
                expected_statuses=("pending",),
                new_status="not_reserved",
                detail="Backend definitively declined the reservation.",
            )
            return ReservationResult(
                False,
                updated,
                "resource budget unavailable",
            )

        updated = self._transition(
            reservation_id,
            expected_statuses=("pending",),
            new_status="reserved",
            detail="Backend confirmed resource reservation.",
            resource_token=token,
            update_token=True,
        )

        if updated is not None and updated.status == "reserved":
            return ReservationResult(True, updated, "reserved")

        return ReservationResult(
            False,
            updated,
            "reservation state changed; reconciliation required",
        )

    def validate(
        self,
        reservation_id: str,
        plan: ExecutionPlan,
        *,
        now: datetime | None = None,
    ) -> ReservationResult:
        current = self._now(now)
        reservation = self.get(reservation_id)

        if reservation is None:
            return ReservationResult(False, None, "reservation not found")

        if reservation.status != "reserved":
            return ReservationResult(
                False,
                reservation,
                f"reservation is {reservation.status}",
            )

        if reservation.plan_id != plan.plan_id:
            return ReservationResult(
                False, reservation, "plan ID mismatch"
            )
        if reservation.plan_digest != plan_digest(plan):
            return ReservationResult(
                False, reservation, "plan digest mismatch"
            )

        if current >= datetime.fromisoformat(reservation.expires_at):
            released = self.release(reservation_id)
            return ReservationResult(
                False,
                released.reservation,
                "reservation expired; release reconciliation may be required",
            )

        return ReservationResult(True, reservation, "valid")

    def consume(self, reservation_id: str) -> ReservationResult:
        pending = self._transition(
            reservation_id,
            expected_statuses=("reserved",),
            new_status="consume_pending",
            detail="Consumption intent persisted before backend call.",
        )

        if pending is None:
            return ReservationResult(False, None, "reservation not found")
        if pending.status != "consume_pending":
            return ReservationResult(
                False, pending, "reservation is not consumable"
            )
        if pending.resource_token is None:
            return ReservationResult(
                False, pending, "resource token missing"
            )

        try:
            self._backend.consume(
                pending.idempotency_key,
                pending.resource_token,
            )
        except Exception as exc:
            self._set_error(reservation_id, exc)
            current = self.get(reservation_id)
            return ReservationResult(
                False,
                current,
                "consumption outcome uncertain; reconciliation required",
            )

        updated = self._transition(
            reservation_id,
            expected_statuses=("consume_pending",),
            new_status="consumed",
            detail="Backend confirmed resource consumption.",
        )
        return ReservationResult(
            updated is not None and updated.status == "consumed",
            updated,
            "consumed" if updated and updated.status == "consumed"
            else "consumption state requires reconciliation",
        )

    def release(self, reservation_id: str) -> ReservationResult:
        pending = self._transition(
            reservation_id,
            expected_statuses=("reserved",),
            new_status="release_pending",
            detail="Release intent persisted before backend call.",
        )

        if pending is None:
            return ReservationResult(False, None, "reservation not found")
        if pending.status != "release_pending":
            return ReservationResult(
                False, pending, "reservation is not releasable"
            )
        if pending.resource_token is None:
            return ReservationResult(
                False, pending, "resource token missing"
            )

        try:
            self._backend.release(
                pending.idempotency_key,
                pending.resource_token,
            )
        except Exception as exc:
            self._set_error(reservation_id, exc)
            current = self.get(reservation_id)
            return ReservationResult(
                False,
                current,
                "release outcome uncertain; reconciliation required",
            )

        updated = self._transition(
            reservation_id,
            expected_statuses=("release_pending",),
            new_status="released",
            detail="Backend confirmed resource release.",
        )
        return ReservationResult(
            updated is not None and updated.status == "released",
            updated,
            "released" if updated and updated.status == "released"
            else "release state requires reconciliation",
        )

    def reconcile(self, reservation_id: str) -> ReservationResult:
        """Reconcile a pending transition against authoritative backend state."""
        reservation = self.get(reservation_id)

        if reservation is None:
            return ReservationResult(False, None, "reservation not found")

        if reservation.status not in (
            "pending",
            "consume_pending",
            "release_pending",
        ):
            return ReservationResult(
                reservation.status == "reserved",
                reservation,
                f"reservation is {reservation.status}",
            )

        try:
            backend_state = self._backend.lookup(
                reservation.idempotency_key
            )
        except Exception:
            return ReservationResult(
                False,
                reservation,
                "backend lookup failed; reconciliation remains pending",
            )

        if backend_state.status is BackendReservationStatus.UNKNOWN:
            return ReservationResult(
                False,
                reservation,
                "backend outcome remains unknown",
            )

        if reservation.status == "pending":
            transitions = {
                BackendReservationStatus.RESERVED: (
                    "reserved",
                    "Backend lookup confirmed reservation.",
                ),
                BackendReservationStatus.NOT_FOUND: (
                    "not_reserved",
                    "Backend confirms no reservation exists.",
                ),
                BackendReservationStatus.RELEASED: (
                    "released",
                    "Backend confirms reservation was released.",
                ),
                BackendReservationStatus.CONSUMED: (
                    "consumed",
                    "Backend confirms reservation was consumed.",
                ),
            }
            target = transitions.get(backend_state.status)
            if target is None:
                return ReservationResult(
                    False, reservation, "unhandled backend state"
                )

            updated = self._transition(
                reservation_id,
                expected_statuses=("pending",),
                new_status=target[0],
                detail=target[1],
                resource_token=backend_state.token,
                update_token=(
                    backend_state.status
                    is BackendReservationStatus.RESERVED
                ),
            )
            return ReservationResult(
                updated is not None and updated.status == "reserved",
                updated,
                "reconciled" if updated else "reservation not found",
            )

        if reservation.status == "consume_pending":
            if backend_state.status is BackendReservationStatus.CONSUMED:
                updated = self._transition(
                    reservation_id,
                    expected_statuses=("consume_pending",),
                    new_status="consumed",
                    detail="Reconciliation confirmed consumption.",
                )
                return ReservationResult(
                    False, updated, "consumption reconciled"
                )

            if backend_state.status is BackendReservationStatus.RESERVED:
                if reservation.resource_token is None:
                    return ReservationResult(
                        False, reservation, "resource token missing"
                    )
                try:
                    self._backend.consume(
                        reservation.idempotency_key,
                        reservation.resource_token,
                    )
                except Exception:
                    return ReservationResult(
                        False,
                        self.get(reservation_id),
                        "consume retry remains uncertain",
                    )
                updated = self._transition(
                    reservation_id,
                    expected_statuses=("consume_pending",),
                    new_status="consumed",
                    detail="Idempotent consume retry confirmed.",
                )
                return ReservationResult(
                    False, updated, "consumption reconciled"
                )

        if reservation.status == "release_pending":
            if backend_state.status is BackendReservationStatus.RELEASED:
                updated = self._transition(
                    reservation_id,
                    expected_statuses=("release_pending",),
                    new_status="released",
                    detail="Reconciliation confirmed release.",
                )
                return ReservationResult(
                    False, updated, "release reconciled"
                )

            if backend_state.status is BackendReservationStatus.RESERVED:
                if reservation.resource_token is None:
                    return ReservationResult(
                        False, reservation, "resource token missing"
                    )
                try:
                    self._backend.release(
                        reservation.idempotency_key,
                        reservation.resource_token,
                    )
                except Exception:
                    return ReservationResult(
                        False,
                        self.get(reservation_id),
                        "release retry remains uncertain",
                    )
                updated = self._transition(
                    reservation_id,
                    expected_statuses=("release_pending",),
                    new_status="released",
                    detail="Idempotent release retry confirmed.",
                )
                return ReservationResult(
                    False, updated, "release reconciled"
                )

        return ReservationResult(
            False,
            self.get(reservation_id),
            "backend state does not yet resolve pending transition",
        )

    def close(self) -> None:
        with self._lock:
            if not self._closed:
                self._connection.close()
                self._closed = True

    def __enter__(self) -> DurableReservationManager:
        self._ensure_open()
        return self

    def __exit__(
        self,
        exc_type: object,
        exc_value: object,
        traceback: object,
    ) -> None:
        self.close()
