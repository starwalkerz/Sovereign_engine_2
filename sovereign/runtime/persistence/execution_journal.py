
"""Durable execution intent and per-action dispatch journal."""

from __future__ import annotations

import sqlite3
import threading
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Protocol

from sovereign.core.canonical import (
    canonical_json_bytes,
    parse_json_strict,
)
from sovereign.harness.planning import ExecutionPlan
from sovereign.runtime.reservations import plan_digest
from sovereign.runtime.persistence.schema import apply_schema


class IdempotencyConflict(RuntimeError):
    """Raised when an existing idempotency key identifies another request."""


class InvalidJournalTransition(RuntimeError):
    """Raised when a requested journal state transition is invalid."""


@dataclass(frozen=True, slots=True)
class JournalAction:
    ordinal: int
    action_type: str
    idempotency_key: str
    status: str
    output: object = None
    error_code: str | None = None
    error_message: str | None = None
    started_at: str | None = None
    completed_at: str | None = None


@dataclass(frozen=True, slots=True)
class JournalRun:
    run_id: str
    execution_id: str
    idempotency_key: str
    plan_id: str
    plan_digest: str
    reservation_id: str
    status: str
    reason: str
    created_at: str
    updated_at: str
    actions: tuple[JournalAction, ...]


class ExecutionJournal(Protocol):
    """Durable execution journal contract."""

    def create_run(
        self,
        plan: ExecutionPlan,
        reservation_id: str,
        *,
        idempotency_key: str,
    ) -> JournalRun:
        ...

    def get_by_key(
        self,
        execution_id: str,
        idempotency_key: str,
    ) -> JournalRun | None:
        ...

    def mark_action_dispatching(
        self,
        run_id: str,
        ordinal: int,
    ) -> JournalRun:
        ...

    def record_action_result(
        self,
        run_id: str,
        ordinal: int,
        *,
        success: bool,
        output: object = None,
        error_code: str | None = None,
        error_message: str | None = None,
    ) -> JournalRun:
        ...

    def mark_dispatch_unknown(
        self,
        run_id: str,
        ordinal: int,
        *,
        reason: str,
    ) -> JournalRun:
        ...

    def skip_pending_actions(
        self,
        run_id: str,
        *,
        reason: str,
    ) -> JournalRun:
        ...

    def finish_run(
        self,
        run_id: str,
        *,
        status: str,
        reason: str,
    ) -> JournalRun:
        ...


class SQLiteExecutionJournal:
    """SQLite-backed execution intent and action journal.

    A dispatch intent is committed before an external action is invoked.
    A process restart must treat an action left in ``dispatching`` as
    uncertain. This journal deliberately does not replay such actions.

    Exactly-once external effects require the dispatcher or its handlers
    to support idempotency and authoritative reconciliation.
    """

    TERMINAL_RUN_STATUSES = frozenset(
        {
            "succeeded",
            "failed",
            "partial_failure",
            "accounting_failure",
            "outcome_unknown",
        }
    )

    FINALIZABLE_RUN_STATUSES = frozenset(
        {
            "succeeded",
            "failed",
            "partial_failure",
            "accounting_failure",
        }
    )

    TERMINAL_ACTION_STATUSES = frozenset(
        {
            "succeeded",
            "failed",
            "skipped",
            "outcome_unknown",
        }
    )

    def __init__(
        self,
        database: str | Path,
        *,
        timeout_seconds: float = 5.0,
    ) -> None:
        if (
            isinstance(timeout_seconds, bool)
            or not isinstance(timeout_seconds, (int, float))
            or timeout_seconds <= 0
        ):
            raise ValueError("timeout_seconds must be positive")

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
            raise RuntimeError("execution journal is closed")

    @staticmethod
    def _timestamp() -> str:
        return datetime.now(timezone.utc).isoformat()

    def _get_run_row(self, run_id: str) -> sqlite3.Row | None:
        return self._connection.execute(
            """
            SELECT *
            FROM execution_runs
            WHERE run_id = ?
            """,
            (run_id,),
        ).fetchone()

    def _run_from_row(self, row: sqlite3.Row) -> JournalRun:
        action_rows = self._connection.execute(
            """
            SELECT *
            FROM execution_action_runs
            WHERE run_id = ?
            ORDER BY ordinal
            """,
            (row["run_id"],),
        ).fetchall()

        actions = tuple(
            JournalAction(
                ordinal=int(action_row["ordinal"]),
                action_type=str(action_row["action_type"]),
                idempotency_key=str(
                    action_row["action_idempotency_key"]
                ),
                status=str(action_row["status"]),
                output=(
                    parse_json_strict(
                        str(action_row["output_json"])
                    ).unwrap()
                    if action_row["output_json"] is not None
                    else None
                ),
                error_code=action_row["error_code"],
                error_message=action_row["error_message"],
                started_at=action_row["started_at"],
                completed_at=action_row["completed_at"],
            )
            for action_row in action_rows
        )

        return JournalRun(
            run_id=str(row["run_id"]),
            execution_id=str(row["execution_id"]),
            idempotency_key=str(row["idempotency_key"]),
            plan_id=str(row["plan_id"]),
            plan_digest=str(row["plan_digest"]),
            reservation_id=str(row["reservation_id"]),
            status=str(row["status"]),
            reason=str(row["reason"]),
            created_at=str(row["created_at"]),
            updated_at=str(row["updated_at"]),
            actions=actions,
        )

    def get_run(self, run_id: str) -> JournalRun | None:
        with self._lock:
            self._ensure_open()
            row = self._get_run_row(run_id)
            return self._run_from_row(row) if row is not None else None

    def get_by_key(
        self,
        execution_id: str,
        idempotency_key: str,
    ) -> JournalRun | None:
        with self._lock:
            self._ensure_open()
            row = self._connection.execute(
                """
                SELECT *
                FROM execution_runs
                WHERE execution_id = ? AND idempotency_key = ?
                """,
                (execution_id, idempotency_key),
            ).fetchone()

            return self._run_from_row(row) if row is not None else None

    def create_run(
        self,
        plan: ExecutionPlan,
        reservation_id: str,
        *,
        idempotency_key: str,
    ) -> JournalRun:
        """Create durable intent or return the matching existing run."""
        if not isinstance(idempotency_key, str) or not idempotency_key.strip():
            raise ValueError("idempotency_key must be non-empty")
        if len(idempotency_key) > 512:
            raise ValueError("idempotency_key exceeds 512 characters")
        if not isinstance(reservation_id, str) or not reservation_id.strip():
            raise ValueError("reservation_id must be non-empty")

        digest = plan_digest(plan)
        now = self._timestamp()
        run_id = str(uuid.uuid4())

        with self._lock:
            self._ensure_open()
            self._connection.execute("BEGIN IMMEDIATE")

            try:
                existing = self._connection.execute(
                    """
                    SELECT *
                    FROM execution_runs
                    WHERE execution_id = ? AND idempotency_key = ?
                    """,
                    (plan.execution_id, idempotency_key),
                ).fetchone()

                if existing is not None:
                    if str(existing["plan_digest"]) != digest:
                        raise IdempotencyConflict(
                            "idempotency key reused for another plan"
                        )

                    if str(existing["reservation_id"]) != reservation_id:
                        raise IdempotencyConflict(
                            "idempotency key reused with another reservation"
                        )

                    existing_run = self._run_from_row(existing)
                    expected_actions = tuple(
                        (int(action.ordinal), str(action.action_type))
                        for action in plan.actions
                    )
                    persisted_actions = tuple(
                        (item.ordinal, item.action_type)
                        for item in existing_run.actions
                    )

                    if persisted_actions != expected_actions:
                        raise IdempotencyConflict(
                            "persisted action sequence differs from plan"
                        )

                    self._connection.rollback()
                    return existing_run

                self._connection.execute(
                    """
                    INSERT INTO execution_runs (
                        run_id,
                        execution_id,
                        idempotency_key,
                        plan_id,
                        plan_digest,
                        reservation_id,
                        status,
                        reason,
                        created_at,
                        updated_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, 'prepared', '', ?, ?)
                    """,
                    (
                        run_id,
                        plan.execution_id,
                        idempotency_key,
                        plan.plan_id,
                        digest,
                        reservation_id,
                        now,
                        now,
                    ),
                )

                action_rows = []
                for action in plan.actions:
                    action_key = (
                        f"{plan.execution_id}:"
                        f"{idempotency_key}:{action.ordinal}"
                    )
                    action_rows.append(
                        (
                            run_id,
                            action.ordinal,
                            action.action_type,
                            action_key,
                            "pending",
                        )
                    )

                self._connection.executemany(
                    """
                    INSERT INTO execution_action_runs (
                        run_id,
                        ordinal,
                        action_type,
                        action_idempotency_key,
                        status
                    )
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    action_rows,
                )

                self._connection.commit()

            except BaseException:
                self._connection.rollback()
                raise

            created = self._get_run_row(run_id)
            if created is None:
                raise RuntimeError("created execution run disappeared")
            return self._run_from_row(created)

    def mark_action_dispatching(
        self,
        run_id: str,
        ordinal: int,
    ) -> JournalRun:
        """Persist dispatch intent before the external call."""
        now = self._timestamp()

        with self._lock:
            self._ensure_open()
            self._connection.execute("BEGIN IMMEDIATE")

            try:
                run = self._get_run_row(run_id)
                if run is None:
                    raise KeyError(f"execution run not found: {run_id}")

                if str(run["status"]) not in ("prepared", "running"):
                    raise InvalidJournalTransition(
                        f"cannot dispatch action in run state {run['status']}"
                    )

                action = self._connection.execute(
                    """
                    SELECT *
                    FROM execution_action_runs
                    WHERE run_id = ? AND ordinal = ?
                    """,
                    (run_id, ordinal),
                ).fetchone()

                if action is None:
                    raise KeyError(
                        f"action ordinal {ordinal} not found in run {run_id}"
                    )

                if str(action["status"]) != "pending":
                    raise InvalidJournalTransition(
                        f"action {ordinal} is {action['status']}, not pending"
                    )

                earlier = self._connection.execute(
                    """
                    SELECT ordinal, status
                    FROM execution_action_runs
                    WHERE run_id = ? AND ordinal < ?
                    ORDER BY ordinal
                    """,
                    (run_id, ordinal),
                ).fetchall()

                if any(str(item["status"]) != "succeeded" for item in earlier):
                    raise InvalidJournalTransition(
                        "actions must be dispatched sequentially"
                    )

                self._connection.execute(
                    """
                    UPDATE execution_action_runs
                    SET status = 'dispatching', started_at = ?
                    WHERE run_id = ? AND ordinal = ? AND status = 'pending'
                    """,
                    (now, run_id, ordinal),
                )

                self._connection.execute(
                    """
                    UPDATE execution_runs
                    SET status = 'running', updated_at = ?
                    WHERE run_id = ?
                    """,
                    (now, run_id),
                )

                self._connection.commit()

            except BaseException:
                self._connection.rollback()
                raise

            updated = self._get_run_row(run_id)
            if updated is None:
                raise RuntimeError("execution run disappeared")
            return self._run_from_row(updated)

    def record_action_result(
        self,
        run_id: str,
        ordinal: int,
        *,
        success: bool,
        output: object = None,
        error_code: str | None = None,
        error_message: str | None = None,
    ) -> JournalRun:
        """Persist the confirmed result of an external action."""
        if not isinstance(success, bool):
            raise TypeError("success must be a boolean")

        output_json = canonical_json_bytes(output).unwrap().decode("utf-8")
        new_status = "succeeded" if success else "failed"
        now = self._timestamp()

        with self._lock:
            self._ensure_open()
            self._connection.execute("BEGIN IMMEDIATE")

            try:
                run = self._get_run_row(run_id)
                if run is None:
                    raise KeyError(f"execution run not found: {run_id}")

                action = self._connection.execute(
                    """
                    SELECT status
                    FROM execution_action_runs
                    WHERE run_id = ? AND ordinal = ?
                    """,
                    (run_id, ordinal),
                ).fetchone()

                if action is None:
                    raise KeyError(
                        f"action ordinal {ordinal} not found in run {run_id}"
                    )

                if str(action["status"]) != "dispatching":
                    raise InvalidJournalTransition(
                        "only a dispatching action can receive a result"
                    )

                self._connection.execute(
                    """
                    UPDATE execution_action_runs
                    SET status = ?,
                        output_json = ?,
                        error_code = ?,
                        error_message = ?,
                        completed_at = ?
                    WHERE run_id = ? AND ordinal = ?
                    """,
                    (
                        new_status,
                        output_json,
                        error_code,
                        error_message,
                        now,
                        run_id,
                        ordinal,
                    ),
                )

                self._connection.execute(
                    """
                    UPDATE execution_runs
                    SET updated_at = ?
                    WHERE run_id = ?
                    """,
                    (now, run_id),
                )

                self._connection.commit()

            except BaseException:
                self._connection.rollback()
                raise

            updated = self._get_run_row(run_id)
            if updated is None:
                raise RuntimeError("execution run disappeared")
            return self._run_from_row(updated)

    def mark_dispatch_unknown(
        self,
        run_id: str,
        ordinal: int,
        *,
        reason: str,
    ) -> JournalRun:
        """Mark an interrupted or uncertain dispatch as non-replayable."""
        now = self._timestamp()

        with self._lock:
            self._ensure_open()
            self._connection.execute("BEGIN IMMEDIATE")

            try:
                run = self._get_run_row(run_id)
                if run is None:
                    raise KeyError(f"execution run not found: {run_id}")

                action = self._connection.execute(
                    """
                    SELECT status
                    FROM execution_action_runs
                    WHERE run_id = ? AND ordinal = ?
                    """,
                    (run_id, ordinal),
                ).fetchone()

                if action is None:
                    raise KeyError(
                        f"action ordinal {ordinal} not found in run {run_id}"
                    )

                if str(action["status"]) != "dispatching":
                    raise InvalidJournalTransition(
                        "only a dispatching action can become outcome_unknown"
                    )

                self._connection.execute(
                    """
                    UPDATE execution_action_runs
                    SET status = 'outcome_unknown',
                        error_code = 'OUTCOME_UNKNOWN',
                        error_message = ?,
                        completed_at = ?
                    WHERE run_id = ? AND ordinal = ?
                    """,
                    (reason, now, run_id, ordinal),
                )

                self._connection.execute(
                    """
                    UPDATE execution_runs
                    SET status = 'outcome_unknown',
                        reason = ?,
                        updated_at = ?
                    WHERE run_id = ?
                    """,
                    (reason, now, run_id),
                )

                self._connection.commit()

            except BaseException:
                self._connection.rollback()
                raise

            updated = self._get_run_row(run_id)
            if updated is None:
                raise RuntimeError("execution run disappeared")
            return self._run_from_row(updated)

    def mark_interrupted_dispatches_unknown(self) -> int:
        """Mark all persisted in-flight dispatches uncertain.

        Call this during controlled startup recovery, before accepting new
        execution work. Do not call it concurrently with live dispatch.
        """
        now = self._timestamp()

        with self._lock:
            self._ensure_open()
            self._connection.execute("BEGIN IMMEDIATE")

            try:
                rows = self._connection.execute(
                    """
                    SELECT run_id, ordinal
                    FROM execution_action_runs
                    WHERE status = 'dispatching'
                    """
                ).fetchall()

                for row in rows:
                    self._connection.execute(
                        """
                        UPDATE execution_action_runs
                        SET status = 'outcome_unknown',
                            error_code = 'OUTCOME_UNKNOWN',
                            error_message = ?,
                            completed_at = ?
                        WHERE run_id = ? AND ordinal = ?
                        """,
                        (
                            "Process restarted while action outcome was unrecorded.",
                            now,
                            row["run_id"],
                            row["ordinal"],
                        ),
                    )

                    self._connection.execute(
                        """
                        UPDATE execution_runs
                        SET status = 'outcome_unknown',
                            reason = ?,
                            updated_at = ?
                        WHERE run_id = ?
                        """,
                        (
                            "One or more action outcomes require reconciliation.",
                            now,
                            row["run_id"],
                        ),
                    )

                self._connection.commit()
                return len(rows)

            except BaseException:
                self._connection.rollback()
                raise

    def skip_pending_actions(
        self,
        run_id: str,
        *,
        reason: str,
    ) -> JournalRun:
        """Mark actions after a failure as deliberately not dispatched."""
        now = self._timestamp()

        with self._lock:
            self._ensure_open()
            self._connection.execute("BEGIN IMMEDIATE")

            try:
                run = self._get_run_row(run_id)
                if run is None:
                    raise KeyError(f"execution run not found: {run_id}")

                self._connection.execute(
                    """
                    UPDATE execution_action_runs
                    SET status = 'skipped',
                        error_code = 'NOT_DISPATCHED',
                        error_message = ?,
                        completed_at = ?
                    WHERE run_id = ? AND status = 'pending'
                    """,
                    (reason, now, run_id),
                )

                self._connection.execute(
                    """
                    UPDATE execution_runs
                    SET updated_at = ?
                    WHERE run_id = ?
                    """,
                    (now, run_id),
                )

                self._connection.commit()

            except BaseException:
                self._connection.rollback()
                raise

            updated = self._get_run_row(run_id)
            if updated is None:
                raise RuntimeError("execution run disappeared")
            return self._run_from_row(updated)

    def finish_run(
        self,
        run_id: str,
        *,
        status: str,
        reason: str,
    ) -> JournalRun:
        """Finalize a run only after every action has a known terminal state."""
        if status not in self.FINALIZABLE_RUN_STATUSES:
            raise ValueError(f"invalid final execution status: {status}")

        now = self._timestamp()

        with self._lock:
            self._ensure_open()
            self._connection.execute("BEGIN IMMEDIATE")

            try:
                run = self._get_run_row(run_id)
                if run is None:
                    raise KeyError(f"execution run not found: {run_id}")

                if str(run["status"]) in self.TERMINAL_RUN_STATUSES:
                    raise InvalidJournalTransition(
                        f"execution run is already {run['status']}"
                    )

                actions = self._connection.execute(
                    """
                    SELECT status
                    FROM execution_action_runs
                    WHERE run_id = ?
                    """,
                    (run_id,),
                ).fetchall()

                if any(
                    str(action["status"]) not in self.TERMINAL_ACTION_STATUSES
                    for action in actions
                ):
                    raise InvalidJournalTransition(
                        "cannot finalize while actions remain unresolved"
                    )

                if any(
                    str(action["status"]) == "outcome_unknown"
                    for action in actions
                ):
                    raise InvalidJournalTransition(
                        "cannot finalize while an action outcome is unknown"
                    )

                self._connection.execute(
                    """
                    UPDATE execution_runs
                    SET status = ?, reason = ?, updated_at = ?
                    WHERE run_id = ?
                    """,
                    (status, reason, now, run_id),
                )

                self._connection.commit()

            except BaseException:
                self._connection.rollback()
                raise

            updated = self._get_run_row(run_id)
            if updated is None:
                raise RuntimeError("execution run disappeared")
            return self._run_from_row(updated)

    def close(self) -> None:
        with self._lock:
            if not self._closed:
                self._connection.close()
                self._closed = True

    def __enter__(self) -> SQLiteExecutionJournal:
        self._ensure_open()
        return self

    def __exit__(
        self,
        exc_type: object,
        exc_value: object,
        traceback: object,
    ) -> None:
        self.close()
