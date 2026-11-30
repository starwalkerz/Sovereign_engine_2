"""SQLite-backed append-only storage for completed execution records."""

from __future__ import annotations

import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path

from sovereign.core.canonical import canonical_json_bytes, parse_json_strict
from sovereign.runtime.execution import ActionExecution, ExecutionRecord
from sovereign.runtime.persistence.schema import apply_schema


class SQLiteExecutionRecorder:
    """Persist completed execution records in SQLite.

    This adapter stores completed outcomes. It does not provide durable
    reservations, pre-dispatch intent logging, external idempotency, or
    crash-safe exactly-once execution.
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
            raise ValueError("timeout_seconds must be a positive number")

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
            raise RuntimeError("execution recorder is closed")

    def record(self, record: ExecutionRecord) -> None:
        """Append one completed execution record atomically.

        All action outputs are canonicalized before opening the transaction.
        Invalid output therefore cannot leave a partial execution record.
        """
        serialized_actions: list[tuple[str, ActionExecution]] = []

        for action in record.actions:
            output_bytes = canonical_json_bytes(action.output).unwrap()
            output_json = output_bytes.decode("utf-8")
            serialized_actions.append((output_json, action))

        recorded_at = datetime.now(timezone.utc).isoformat()

        with self._lock:
            self._ensure_open()
            self._connection.execute("BEGIN IMMEDIATE")

            try:
                cursor = self._connection.execute(
                    """
                    INSERT INTO executions (
                        execution_id,
                        plan_id,
                        plan_digest,
                        reservation_id,
                        status,
                        reason,
                        recorded_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        record.execution_id,
                        record.plan_id,
                        record.plan_digest,
                        record.reservation_id,
                        record.status,
                        record.reason,
                        recorded_at,
                    ),
                )

                record_id = cursor.lastrowid
                if record_id is None:
                    raise RuntimeError("SQLite did not return a record ID")

                self._connection.executemany(
                    """
                    INSERT INTO execution_actions (
                        record_id,
                        ordinal,
                        action_type,
                        success,
                        output_json,
                        error_code,
                        error_message
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    [
                        (
                            record_id,
                            action.ordinal,
                            action.action_type,
                            int(action.success),
                            output_json,
                            action.error_code,
                            action.error_message,
                        )
                        for output_json, action in serialized_actions
                    ],
                )

                self._connection.commit()

            except BaseException:
                self._connection.rollback()
                raise

    def get_latest(
        self,
        execution_id: str,
        *,
        plan_id: str | None = None,
    ) -> ExecutionRecord | None:
        """Return the latest stored record for an execution.

        If plan_id is provided, only records for that plan are considered.
        """
        with self._lock:
            self._ensure_open()

            if plan_id is None:
                row = self._connection.execute(
                    """
                    SELECT *
                    FROM executions
                    WHERE execution_id = ?
                    ORDER BY record_id DESC
                    LIMIT 1
                    """,
                    (execution_id,),
                ).fetchone()
            else:
                row = self._connection.execute(
                    """
                    SELECT *
                    FROM executions
                    WHERE execution_id = ? AND plan_id = ?
                    ORDER BY record_id DESC
                    LIMIT 1
                    """,
                    (execution_id, plan_id),
                ).fetchone()

            if row is None:
                return None

            action_rows = self._connection.execute(
                """
                SELECT *
                FROM execution_actions
                WHERE record_id = ?
                ORDER BY ordinal
                """,
                (row["record_id"],),
            ).fetchall()

            actions = tuple(
                ActionExecution(
                    ordinal=int(action_row["ordinal"]),
                    action_type=str(action_row["action_type"]),
                    success=bool(action_row["success"]),
                    output=parse_json_strict(
                        str(action_row["output_json"])
                    ).unwrap(),
                    error_code=action_row["error_code"],
                    error_message=action_row["error_message"],
                )
                for action_row in action_rows
            )

            return ExecutionRecord(
                execution_id=str(row["execution_id"]),
                plan_id=str(row["plan_id"]),
                plan_digest=str(row["plan_digest"]),
                reservation_id=str(row["reservation_id"]),
                status=str(row["status"]),
                actions=actions,
                reason=str(row["reason"]),
            )

    def close(self) -> None:
        with self._lock:
            if not self._closed:
                self._connection.close()
                self._closed = True

    def __enter__(self) -> SQLiteExecutionRecorder:
        self._ensure_open()
        return self

    def __exit__(
        self,
        exc_type: object,
        exc_value: object,
        traceback: object,
    ) -> None:
        self.close()
