"""Versioned SQLite schema for durable runtime persistence."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone

SCHEMA_VERSION = 2

MIGRATIONS: tuple[tuple[int, tuple[str, ...]], ...] = (
    (
        1,
        (
            """
            CREATE TABLE executions (
                record_id INTEGER PRIMARY KEY AUTOINCREMENT,
                execution_id TEXT NOT NULL,
                plan_id TEXT NOT NULL,
                plan_digest TEXT NOT NULL,
                reservation_id TEXT NOT NULL,
                status TEXT NOT NULL,
                reason TEXT NOT NULL,
                recorded_at TEXT NOT NULL
            )
            """,
            """
            CREATE INDEX idx_executions_execution_id
            ON executions (execution_id, record_id)
            """,
            """
            CREATE INDEX idx_executions_plan_id
            ON executions (plan_id, record_id)
            """,
            """
            CREATE TABLE execution_actions (
                record_id INTEGER NOT NULL,
                ordinal INTEGER NOT NULL CHECK (ordinal >= 0),
                action_type TEXT NOT NULL,
                success INTEGER NOT NULL CHECK (success IN (0, 1)),
                output_json TEXT NOT NULL,
                error_code TEXT,
                error_message TEXT,
                PRIMARY KEY (record_id, ordinal),
                FOREIGN KEY (record_id)
                    REFERENCES executions(record_id)
                    ON DELETE RESTRICT
            )
            """,
        ),
    ),
    (
        2,
        (
            """
            CREATE TABLE reservations (
                reservation_id TEXT PRIMARY KEY,
                idempotency_key TEXT NOT NULL UNIQUE,
                plan_id TEXT NOT NULL,
                plan_digest TEXT NOT NULL,
                resource_token TEXT,
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                status TEXT NOT NULL CHECK (
                    status IN (
                        'pending',
                        'reserved',
                        'not_reserved',
                        'consume_pending',
                        'consumed',
                        'release_pending',
                        'released'
                    )
                ),
                last_error TEXT
            )
            """,
            """
            CREATE INDEX idx_reservations_plan_id
            ON reservations (plan_id, created_at)
            """,
            """
            CREATE INDEX idx_reservations_status
            ON reservations (status, created_at)
            """,
            """
            CREATE TABLE reservation_events (
                event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                reservation_id TEXT NOT NULL,
                previous_status TEXT,
                new_status TEXT NOT NULL,
                occurred_at TEXT NOT NULL,
                detail TEXT NOT NULL,
                FOREIGN KEY (reservation_id)
                    REFERENCES reservations(reservation_id)
                    ON DELETE RESTRICT
            )
            """,
            """
            CREATE INDEX idx_reservation_events_reservation
            ON reservation_events (reservation_id, event_id)
            """,
        ),
    ),
)


def apply_schema(connection: sqlite3.Connection) -> None:
    """Apply unapplied migrations atomically.

    Newer database versions are rejected rather than modified by an
    older application.
    """
    connection.execute("BEGIN IMMEDIATE")

    try:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version INTEGER PRIMARY KEY,
                applied_at TEXT NOT NULL
            )
            """
        )

        rows = connection.execute(
            "SELECT version FROM schema_migrations ORDER BY version"
        ).fetchall()
        applied_versions = {int(row["version"]) for row in rows}

        if applied_versions and max(applied_versions) > SCHEMA_VERSION:
            raise RuntimeError(
                "database schema is newer than this application supports"
            )

        for version, statements in MIGRATIONS:
            if version in applied_versions:
                continue

            for statement in statements:
                connection.execute(statement)

            connection.execute(
                """
                INSERT INTO schema_migrations (version, applied_at)
                VALUES (?, ?)
                """,
                (version, datetime.now(timezone.utc).isoformat()),
            )

        connection.commit()

    except BaseException:
        connection.rollback()
        raise
