
"""Durable execution intent and action journal backed by SQLite."""

from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Sequence

from sovereign.core.canonical import canonical_json_bytes
from sovereign.runtime.persistence.schema import apply_schema


FINAL_RUN_STATUSES = frozenset({
    "succeeded",
    "failed",
    "partial_failure",
    "accounting_failure",
})

ACTIVE_RUN_STATUSES = frozenset({
    "prepared",
    "running",
    "outcome_unknown",
})

FINAL_ACTION_STATUSES = frozenset({
    "succeeded",
    "failed",
})

UNCERTAIN_ACTION_STATUSES = frozenset({
    "running",
    "outcome_unknown",
})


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


@dataclass(frozen=True, slots=True)
class JournalStartResult:
    created: bool
    run: JournalRun


class SQLiteExecutionJournal:
    """Durably records execution intent before external dispatch.

    An interrupted action is never assumed to have succeeded or failed.
    Its outcome must be established through an authoritative external
    reconciliation operation.

    SQLite provides durable local state, not distributed exactly-once
    execution.
    """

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
    def _now() -> str:
        return datetime.now(timezone.utc).isoformat()

    @staticmethod
    def _action_from_row(row: sqlite3.Row) -> JournalAction:
        output_json = row["output_json"]
        return JournalAction(
            ordinal=int(row["ordinal"]),
            action_type=str(row["action_type"]),
            idempotency_key=str(row["action_idempotency_key"]),
            status=str(row["status"]),
            output=(
                json.loads(output_json)
                if output_json is not None
                else None
            ),
            error_code=row["error_code"],
            error_message=row["error_message"],
            started_at=row["started_at"],
            completed_at=row["completed_at"],
        )

    def _get_run_locked(self, run_id: str) -> JournalRun | None:
        row = self._connection.execute(
            "SELECT * FROM execution_runs WHERE run_id = ?",
            (run_id,),
        ).fetchone()

        if row is None:
            return None

        action_rows = self._connection.execute(
            """
            SELECT *
            FROM execution_action_runs
            WHERE run_id = ?
            ORDER BY ordinal
            """,
            (run_id,),
        ).fetchall()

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
            actions=tuple(
                self._action_from_row(item)
                for item in action_rows
            ),
        )

    def begin_run(
        self,
        *,
        execution_id: str,
        idempotency_key: str,
        plan_id: str,
        plan_digest: str,
        reservation_id: str,
        actions: Sequence[tuple[int, str, str]],
    ) -> JournalStartResult:
        """Persist a run and all pending action records atomically."""

        for name, value in (
            ("execution_id", execution_id),
            ("idempotency_key", idempotency_key),
            ("plan_id", plan_id),
            ("plan_digest", plan_digest),
            ("reservation_id", reservation_id),
        ):
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{name} must be non-empty")

        normalized = tuple(actions)

        if any(
            not isinstance(item, tuple) or len(item) != 3
            for item in normalized
        ):
            raise ValueError("each action must be a three-item tuple")

        ordinals = [item[0] for item in normalized]

        if len(set(ordinals)) != len(ordinals):
            raise ValueError("action ordinals must be unique")

        if any(
            isinstance(ordinal, bool)
            or not isinstance(ordinal, int)
            or ordinal < 0
            or not isinstance(action_type, str)
            or not action_type.strip()
            or not isinstance(action_key, str)
            or not action_key.strip()
            for ordinal, action_type, action_key in normalized
        ):
            raise ValueError("invalid action journal specification")

        if len({item[2] for item in normalized}) != len(normalized):
            raise ValueError("action idempotency keys must be unique")

        now = self._now()

        with self._lock:
            self._ensure_open()
            self._connection.execute("BEGIN IMMEDIATE")

            try:
                self._connection.execute(
                    """
                    INSERT OR IGNORE INTO execution_runs (
                        run_id, execution_id, idempotency_key,
                        plan_id, plan_digest, reservation_id,
                        status, reason, created_at, updated_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, 'prepared', '', ?, ?)
                    """,
                    (
                        str(uuid.uuid4()),
                        execution_id,
                        idempotency_key,
                        plan_id,
                        plan_digest,
                        reservation_id,
                        now,
                        now,
                    ),
                )

                row = self._connection.execute(
                    """
                    SELECT *
                    FROM execution_runs
                    WHERE execution_id = ?
                      AND idempotency_key = ?
                    """,
                    (execution_id, idempotency_key),
                ).fetchone()

                if row is None:
                    raise RuntimeError("execution run creation failed")

                if (
                    row["plan_digest"] != plan_digest
                    or row["plan_id"] != plan_id
                    or row["reservation_id"] != reservation_id
                ):
                    raise ValueError(
                        "idempotency key conflicts with an existing run"
                    )

                run_id = str(row["run_id"])

                existing_actions = self._connection.execute(
                    """
                    SELECT ordinal, action_type, action_idempotency_key
                    FROM execution_action_runs
                    WHERE run_id = ?
                    ORDER BY ordinal
                    """,
                    (run_id,),
                ).fetchall()

                if existing_actions:
                    actual = tuple(
                        (
                            int(item["ordinal"]),
                            str(item["action_type"]),
                            str(item["action_idempotency_key"]),
                        )
                        for item in existing_actions
                    )
                    expected = tuple(
                        sorted(normalized, key=lambda item: item[0])
                    )

                    if actual != expected:
                        raise ValueError(
                            "existing run has a different action sequence"
                        )

                    created = False
                else:
                    if row["status"] != "prepared":
                        raise RuntimeError(
                            "existing run has no action journal"
                        )

                    self._connection.executemany(
                        """
                        INSERT INTO execution_action_runs (
                            run_id, ordinal, action_type,
                            action_idempotency_key, status
                        )
                        VALUES (?, ?, ?, ?, 'pending')
                        """,
                        [
                            (run_id, ordinal, action_type, action_key)
                            for ordinal, action_type, action_key
                            in normalized
                        ],
                    )
                    created = True

                self._connection.commit()
                run = self._get_run_locked(run_id)

                if run is None:
                    raise RuntimeError("execution run disappeared")

                return JournalStartResult(created, run)

            except BaseException:
                self._connection.rollback()
                raise

    def mark_run_started(self, run_id: str) -> JournalRun:
        now = self._now()

        with self._lock:
            self._ensure_open()
            cursor = self._connection.execute(
                """
                UPDATE execution_runs
                SET status = 'running', updated_at = ?
                WHERE run_id = ? AND status = 'prepared'
                """,
                (now, run_id),
            )

            if cursor.rowcount != 1:
                raise RuntimeError("execution run cannot enter running state")

            run = self._get_run_locked(run_id)
            if run is None:
                raise RuntimeError("execution run not found")
            return run

    def mark_action_started(
        self,
        run_id: str,
        ordinal: int,
    ) -> JournalAction:
        now = self._now()

        with self._lock:
            self._ensure_open()
            cursor = self._connection.execute(
                """
                UPDATE execution_action_runs
                SET status = 'running', started_at = ?
                WHERE run_id = ?
                  AND ordinal = ?
                  AND status = 'pending'
                  AND EXISTS (
                      SELECT 1 FROM execution_runs
                      WHERE execution_runs.run_id = ?
                        AND execution_runs.status = 'running'
                  )
                """,
                (now, run_id, ordinal, run_id),
            )

            if cursor.rowcount != 1:
                raise RuntimeError(
                    "action cannot enter running state; "
                    "it may already have been dispatched"
                )

            row = self._connection.execute(
                """
                SELECT *
                FROM execution_action_runs
                WHERE run_id = ? AND ordinal = ?
                """,
                (run_id, ordinal),
            ).fetchone()

            if row is None:
                raise RuntimeError("action journal entry not found")

            return self._action_from_row(row)

    def complete_action(
        self,
        run_id: str,
        ordinal: int,
        *,
        success: bool,
        output: object = None,
        error_code: str | None = None,
        error_message: str | None = None,
    ) -> JournalAction:
        """Record the normal result of an actively dispatched action."""

        if not isinstance(success, bool):
            raise ValueError("success must be a boolean")

        output_json = canonical_json_bytes(output).unwrap().decode("utf-8")
        now = self._now()
        target_status = "succeeded" if success else "failed"

        with self._lock:
            self._ensure_open()
            cursor = self._connection.execute(
                """
                UPDATE execution_action_runs
                SET status = ?,
                    output_json = ?,
                    error_code = ?,
                    error_message = ?,
                    completed_at = ?
                WHERE run_id = ?
                  AND ordinal = ?
                  AND status = 'running'
                """,
                (
                    target_status,
                    output_json,
                    error_code,
                    error_message,
                    now,
                    run_id,
                    ordinal,
                ),
            )

            if cursor.rowcount != 1:
                raise RuntimeError(
                    "action outcome cannot be recorded from current state"
                )

            self._connection.execute(
                """
                UPDATE execution_runs
                SET updated_at = ?
                WHERE run_id = ?
                """,
                (now, run_id),
            )

            row = self._connection.execute(
                """
                SELECT *
                FROM execution_action_runs
                WHERE run_id = ? AND ordinal = ?
                """,
                (run_id, ordinal),
            ).fetchone()

            if row is None:
                raise RuntimeError("action journal entry not found")

            return self._action_from_row(row)

    def reconcile_action_outcome(
        self,
        run_id: str,
        ordinal: int,
        *,
        success: bool,
        output: object = None,
        error_code: str | None = None,
        error_message: str | None = None,
    ) -> JournalRun:
        """Resolve an interrupted action using an authoritative outcome.

        The caller must first query the authoritative external system.
        An inconclusive lookup must not call this method.

        This method never dispatches or retries an external action.
        """

        if not isinstance(success, bool):
            raise ValueError("success must be a boolean")

        output_json = canonical_json_bytes(output).unwrap().decode("utf-8")
        now = self._now()
        target_status = "succeeded" if success else "failed"

        with self._lock:
            self._ensure_open()
            self._connection.execute("BEGIN IMMEDIATE")

            try:
                run_row = self._connection.execute(
                    """
                    SELECT status
                    FROM execution_runs
                    WHERE run_id = ?
                    """,
                    (run_id,),
                ).fetchone()

                if run_row is None:
                    raise ValueError("execution run not found")

                if run_row["status"] not in {
                    "running",
                    "outcome_unknown",
                }:
                    raise RuntimeError(
                        "execution run is not eligible for reconciliation"
                    )

                cursor = self._connection.execute(
                    """
                    UPDATE execution_action_runs
                    SET status = ?,
                        output_json = ?,
                        error_code = ?,
                        error_message = ?,
                        completed_at = ?
                    WHERE run_id = ?
                      AND ordinal = ?
                      AND status IN ('running', 'outcome_unknown')
                    """,
                    (
                        target_status,
                        output_json,
                        error_code,
                        error_message,
                        now,
                        run_id,
                        ordinal,
                    ),
                )

                if cursor.rowcount != 1:
                    raise RuntimeError(
                        "action is not in an uncertain state "
                        "or has already been reconciled"
                    )

                unresolved = self._connection.execute(
                    """
                    SELECT COUNT(*)
                    FROM execution_action_runs
                    WHERE run_id = ?
                      AND status IN ('running', 'outcome_unknown')
                    """,
                    (run_id,),
                ).fetchone()[0]

                if unresolved:
                    self._connection.execute(
                        """
                        UPDATE execution_runs
                        SET status = 'outcome_unknown',
                            reason = ?,
                            updated_at = ?
                        WHERE run_id = ?
                        """,
                        (
                            "Other actions still require reconciliation.",
                            now,
                            run_id,
                        ),
                    )
                else:
                    self._connection.execute(
                        """
                        UPDATE execution_runs
                        SET status = 'running',
                            reason = '',
                            updated_at = ?
                        WHERE run_id = ?
                        """,
                        (now, run_id),
                    )

                run = self._get_run_locked(run_id)

                if run is None:
                    raise RuntimeError("execution run disappeared")

                self._connection.commit()
                return run

            except BaseException:
                self._connection.rollback()
                raise

    def mark_action_unknown(
        self,
        run_id: str,
        ordinal: int,
        *,
        reason: str,
    ) -> None:
        if not isinstance(reason, str) or not reason.strip():
            raise ValueError("reason must be non-empty")

        now = self._now()

        with self._lock:
            self._ensure_open()
            self._connection.execute("BEGIN IMMEDIATE")

            try:
                cursor = self._connection.execute(
                    """
                    UPDATE execution_action_runs
                    SET status = 'outcome_unknown',
                        error_message = ?,
                        completed_at = ?
                    WHERE run_id = ?
                      AND ordinal = ?
                      AND status = 'running'
                    """,
                    (reason, now, run_id, ordinal),
                )

                if cursor.rowcount != 1:
                    raise RuntimeError(
                        "action cannot be marked outcome_unknown"
                    )

                parent = self._connection.execute(
                    """
                    UPDATE execution_runs
                    SET status = 'outcome_unknown',
                        reason = ?,
                        updated_at = ?
                    WHERE run_id = ?
                      AND status IN ('running', 'outcome_unknown')
                    """,
                    (reason, now, run_id),
                )

                if parent.rowcount != 1:
                    raise RuntimeError(
                        "parent execution is not eligible "
                        "for outcome reconciliation"
                    )

                self._connection.commit()

            except BaseException:
                self._connection.rollback()
                raise

    def finish_run(
        self,
        run_id: str,
        *,
        status: str,
        reason: str,
    ) -> JournalRun:
        if status not in FINAL_RUN_STATUSES:
            raise ValueError("invalid terminal execution status")

        now = self._now()

        with self._lock:
            self._ensure_open()
            self._connection.execute("BEGIN IMMEDIATE")

            try:
                unfinished = self._connection.execute(
                    """
                    SELECT COUNT(*)
                    FROM execution_action_runs
                    WHERE run_id = ?
                      AND status NOT IN ('succeeded', 'failed')
                    """,
                    (run_id,),
                ).fetchone()[0]

                if unfinished:
                    raise RuntimeError(
                        "cannot finish run with unresolved actions"
                    )

                cursor = self._connection.execute(
                    """
                    UPDATE execution_runs
                    SET status = ?, reason = ?, updated_at = ?
                    WHERE run_id = ?
                      AND status IN ('prepared', 'running')
                    """,
                    (status, reason, now, run_id),
                )

                if cursor.rowcount != 1:
                    raise RuntimeError(
                        "execution run cannot enter terminal state"
                    )

                run = self._get_run_locked(run_id)

                if run is None:
                    raise RuntimeError("execution run not found")

                self._connection.commit()
                return run

            except BaseException:
                self._connection.rollback()
                raise

    def get_run(self, run_id: str) -> JournalRun | None:
        with self._lock:
            self._ensure_open()
            return self._get_run_locked(run_id)

    def get_by_idempotency_key(
        self,
        execution_id: str,
        idempotency_key: str,
    ) -> JournalRun | None:
        with self._lock:
            self._ensure_open()
            row = self._connection.execute(
                """
                SELECT run_id
                FROM execution_runs
                WHERE execution_id = ?
                  AND idempotency_key = ?
                """,
                (execution_id, idempotency_key),
            ).fetchone()

            if row is None:
                return None

            return self._get_run_locked(str(row["run_id"]))

    def list_unfinished(self) -> tuple[JournalRun, ...]:
        """Return runs that require recovery or reconciliation."""

        with self._lock:
            self._ensure_open()
            rows = self._connection.execute(
                """
                SELECT run_id
                FROM execution_runs
                WHERE status IN (
                    'prepared',
                    'running',
                    'outcome_unknown'
                )
                ORDER BY created_at, run_id
                """
            ).fetchall()

            return tuple(
                run
                for row in rows
                if (
                    run := self._get_run_locked(str(row["run_id"]))
                ) is not None
            )

    def close(self) -> None:
        with self._lock:
            if not self._closed:
                self._connection.close()
                self._closed = True

    def __enter__(self) -> SQLiteExecutionJournal:
        self._ensure_open()
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> None:
        self.close()
