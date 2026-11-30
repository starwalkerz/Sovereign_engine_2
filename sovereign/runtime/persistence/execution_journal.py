
"""Durable execution intent and per-action dispatch journal."""

from __future__ import annotations

import sqlite3
import threading
import uuid

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Protocol, Sequence

from sovereign.core.canonical import canonical_json_bytes, parse_json_strict


TERMINAL_STATUSES = frozenset({
    "succeeded",
    "failed",
    "partial_failure",
    "accounting_failure",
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


class ExecutionJournal(Protocol):
    """Execution-facing durable journal contract."""

    def create_run(
        self,
        *,
        execution_id: str,
        idempotency_key: str,
        plan_id: str,
        plan_digest: str,
        reservation_id: str,
        actions: Sequence[tuple[int, str]],
    ) -> tuple[JournalRun, bool]:
        ...

    def get_run(
        self,
        execution_id: str,
        idempotency_key: str,
    ) -> JournalRun | None:
        ...

    def mark_action_dispatching(
        self,
        run_id: str,
        ordinal: int,
    ) -> bool:
        ...

    def record_action_result(
        self,
        run_id: str,
        ordinal: int,
        *,
        success: bool,
        output: object,
        error_code: str | None,
        error_message: str | None,
    ) -> None:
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
    """SQLite implementation of the durable execution journal.

    All journal transitions are committed before returning to the caller.
    External action handlers must never be invoked inside journal
    transactions.

    A persisted 'dispatching' action is deliberately not replayed
    automatically. It represents an uncertain external side effect.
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

            from sovereign.runtime.persistence.schema import apply_schema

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

    def _load_run(self, run_id: str) -> JournalRun | None:
        row = self._connection.execute(
            """
            SELECT *
            FROM execution_runs
            WHERE run_id = ?
            """,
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

        actions = tuple(
            JournalAction(
                ordinal=int(item["ordinal"]),
                action_type=str(item["action_type"]),
                idempotency_key=str(item["action_idempotency_key"]),
                status=str(item["status"]),
                output=(
                    parse_json_strict(str(item["output_json"])).unwrap()
                    if item["output_json"] is not None
                    else None
                ),
                error_code=item["error_code"],
                error_message=item["error_message"],
                started_at=item["started_at"],
                completed_at=item["completed_at"],
            )
            for item in action_rows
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

    def create_run(
        self,
        *,
        execution_id: str,
        idempotency_key: str,
        plan_id: str,
        plan_digest: str,
        reservation_id: str,
        actions: Sequence[tuple[int, str]],
    ) -> tuple[JournalRun, bool]:
        """Create an execution intent or return its existing identity."""
        if not execution_id or not idempotency_key:
            raise ValueError("execution and idempotency keys are required")

        if not actions:
            raise ValueError("an execution must contain at least one action")

        ordinals = [ordinal for ordinal, _ in actions]
        if len(set(ordinals)) != len(ordinals) or any(
            ordinal < 0 for ordinal in ordinals
        ):
            raise ValueError("action ordinals must be unique and non-negative")

        if any(not action_type for _, action_type in actions):
            raise ValueError("action types must be non-empty")

        now = self._timestamp()
        run_id = str(uuid.uuid4())

        with self._lock:
            self._ensure_open()
            self._connection.execute("BEGIN IMMEDIATE")

            try:
                existing = self._connection.execute(
                    """
                    SELECT run_id, plan_digest
                    FROM execution_runs
                    WHERE execution_id = ? AND idempotency_key = ?
                    """,
                    (execution_id, idempotency_key),
                ).fetchone()

                if existing is not None:
                    existing_run_id = str(existing["run_id"])
                    self._connection.commit()

                    run = self._load_run(existing_run_id)
                    if run is None:
                        raise RuntimeError(
                            "execution run disappeared during lookup"
                        )
                    return run, False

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
                        execution_id,
                        idempotency_key,
                        plan_id,
                        plan_digest,
                        reservation_id,
                        now,
                        now,
                    ),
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
                    VALUES (?, ?, ?, ?, 'pending')
                    """,
                    [
                        (
                            run_id,
                            ordinal,
                            action_type,
                            f"{idempotency_key}:{ordinal}",
                        )
                        for ordinal, action_type in actions
                    ],
                )

                self._connection.commit()

            except BaseException:
                self._connection.rollback()
                raise

            run = self._load_run(run_id)
            if run is None:
                raise RuntimeError("new execution run could not be loaded")

            return run, True

    def get_run(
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
                WHERE execution_id = ? AND idempotency_key = ?
                """,
                (execution_id, idempotency_key),
            ).fetchone()

            if row is None:
                return None

            return self._load_run(str(row["run_id"]))

    def mark_action_dispatching(
        self,
        run_id: str,
        ordinal: int,
    ) -> bool:
        """Durably record dispatch intent before external execution."""
        now = self._timestamp()

        with self._lock:
            self._ensure_open()
            self._connection.execute("BEGIN IMMEDIATE")

            try:
                run = self._connection.execute(
                    """
                    SELECT status
                    FROM execution_runs
                    WHERE run_id = ?
                    """,
                    (run_id,),
                ).fetchone()

                if run is None or run["status"] not in (
                    "prepared",
                    "running",
                ):
                    self._connection.rollback()
                    return False

                cursor = self._connection.execute(
                    """
                    UPDATE execution_action_runs
                    SET status = 'dispatching',
                        started_at = ?
                    WHERE run_id = ?
                      AND ordinal = ?
                      AND status = 'pending'
                    """,
                    (now, run_id, ordinal),
                )

                if cursor.rowcount != 1:
                    self._connection.rollback()
                    return False

                self._connection.execute(
                    """
                    UPDATE execution_runs
                    SET status = 'running',
                        updated_at = ?
                    WHERE run_id = ?
                    """,
                    (now, run_id),
                )

                self._connection.commit()
                return True

            except BaseException:
                self._connection.rollback()
                raise

    def record_action_result(
        self,
        run_id: str,
        ordinal: int,
        *,
        success: bool,
        output: object,
        error_code: str | None,
        error_message: str | None,
    ) -> None:
        """Persist the confirmed outcome of one dispatched action."""
        if not isinstance(success, bool):
            raise TypeError("success must be a boolean")

        output_json = canonical_json_bytes(output).unwrap().decode("utf-8")
        now = self._timestamp()
        status = "succeeded" if success else "failed"

        with self._lock:
            self._ensure_open()
            self._connection.execute("BEGIN IMMEDIATE")

            try:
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
                      AND status = 'dispatching'
                    """,
                    (
                        status,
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
                        "action is not in dispatching state"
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

    def finish_run(
        self,
        run_id: str,
        *,
        status: str,
        reason: str,
    ) -> JournalRun:
        """Finalize only after all actions have known outcomes."""
        if status not in TERMINAL_STATUSES:
            raise ValueError("invalid terminal execution status")

        now = self._timestamp()

        with self._lock:
            self._ensure_open()
            self._connection.execute("BEGIN IMMEDIATE")

            try:
                row = self._connection.execute(
                    """
                    SELECT status
                    FROM execution_runs
                    WHERE run_id = ?
                    """,
                    (run_id,),
                ).fetchone()

                if row is None:
                    raise KeyError("execution run not found")

                if row["status"] in TERMINAL_STATUSES:
                    self._connection.rollback()
                    existing = self._load_run(run_id)
                    if existing is None:
                        raise RuntimeError("terminal run disappeared")
                    return existing

                uncertain = self._connection.execute(
                    """
                    SELECT COUNT(*)
                    FROM execution_action_runs
                    WHERE run_id = ?
                      AND status IN ('dispatching', 'outcome_unknown')
                    """,
                    (run_id,),
                ).fetchone()[0]

                if uncertain:
                    raise RuntimeError(
                        "cannot finalize execution with uncertain actions"
                    )

                pending = self._connection.execute(
                    """
                    SELECT COUNT(*)
                    FROM execution_action_runs
                    WHERE run_id = ? AND status = 'pending'
                    """,
                    (run_id,),
                ).fetchone()[0]

                if pending:
                    raise RuntimeError(
                        "cannot finalize execution with pending actions"
                    )

                self._connection.execute(
                    """
                    UPDATE execution_runs
                    SET status = ?,
                        reason = ?,
                        updated_at = ?
                    WHERE run_id = ?
                    """,
                    (status, reason, now, run_id),
                )

                self._connection.commit()

            except BaseException:
                self._connection.rollback()
                raise

            result = self._load_run(run_id)
            if result is None:
                raise RuntimeError("finalized execution could not be loaded")

            return result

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
