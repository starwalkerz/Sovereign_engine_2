
"""Tests for durable execution intent and action journaling."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from sovereign.runtime.persistence.execution_journal import (
    SQLiteExecutionJournal,
)
from sovereign.runtime.persistence.schema import apply_schema


def _prepare_database(path: Path) -> None:
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    apply_schema(connection)

    connection.execute(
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
        VALUES (
            'reservation-1',
            'reservation-key-1',
            'plan-1',
            'digest-1',
            'token-1',
            '2026-01-01T00:00:00+00:00',
            '2099-01-01T00:00:00+00:00',
            'reserved',
            NULL
        )
        """
    )
    connection.commit()
    connection.close()


@pytest.fixture
def journal(tmp_path: Path):
    database = tmp_path / "execution.sqlite3"
    _prepare_database(database)

    instance = SQLiteExecutionJournal(database)
    try:
        yield instance
    finally:
        instance.close()


def _begin(journal: SQLiteExecutionJournal):
    return journal.begin_run(
        execution_id="execution-1",
        idempotency_key="request-1",
        plan_id="plan-1",
        plan_digest="digest-1",
        reservation_id="reservation-1",
        actions=(
            (0, "write_record", "request-1:0"),
            (1, "publish_event", "request-1:1"),
        ),
    )


def test_begin_run_persists_intent_and_actions(journal) -> None:
    result = _begin(journal)

    assert result.created is True
    assert result.run.status == "prepared"
    assert len(result.run.actions) == 2
    assert [action.status for action in result.run.actions] == [
        "pending",
        "pending",
    ]


def test_begin_run_is_idempotent(journal) -> None:
    first = _begin(journal)
    second = _begin(journal)

    assert first.created is True
    assert second.created is False
    assert first.run.run_id == second.run.run_id


def test_idempotency_key_cannot_be_reused_for_another_plan(journal) -> None:
    _begin(journal)

    with pytest.raises(ValueError, match="idempotency key conflicts"):
        journal.begin_run(
            execution_id="execution-1",
            idempotency_key="request-1",
            plan_id="plan-1",
            plan_digest="different-digest",
            reservation_id="reservation-1",
            actions=((0, "write_record", "request-1:0"),),
        )


def test_action_lifecycle_and_terminal_run(journal) -> None:
    started = _begin(journal)
    run_id = started.run.run_id

    journal.mark_run_started(run_id)
    journal.mark_action_started(run_id, 0)
    completed = journal.complete_action(
        run_id,
        0,
        success=True,
        output={"record_id": 42},
    )

    assert completed.status == "succeeded"
    assert completed.output == {"record_id": 42}

    journal.mark_action_started(run_id, 1)
    journal.complete_action(
        run_id,
        1,
        success=True,
        output={"published": True},
    )

    finished = journal.finish_run(
        run_id,
        status="succeeded",
        reason="All actions completed.",
    )

    assert finished.status == "succeeded"
    assert [action.status for action in finished.actions] == [
        "succeeded",
        "succeeded",
    ]
    assert journal.list_unfinished() == ()


def test_failed_action_allows_pending_actions_to_be_skipped(journal) -> None:
    started = _begin(journal)
    run_id = started.run.run_id

    journal.mark_run_started(run_id)
    journal.mark_action_started(run_id, 0)
    journal.complete_action(
        run_id,
        0,
        success=False,
        error_code="WRITE_FAILED",
        error_message="Write rejected.",
    )
    journal.skip_pending_actions(
        run_id,
        reason="Stopped after the first action failed.",
    )

    finished = journal.finish_run(
        run_id,
        status="failed",
        reason="The first action failed.",
    )

    assert finished.status == "failed"
    assert [action.status for action in finished.actions] == [
        "failed",
        "skipped",
    ]


def test_interrupted_action_remains_visible_for_reconciliation(journal) -> None:
    started = _begin(journal)
    run_id = started.run.run_id

    journal.mark_run_started(run_id)
    journal.mark_action_started(run_id, 0)

    unfinished = journal.list_unfinished()

    assert len(unfinished) == 1
    assert unfinished[0].run_id == run_id
    assert unfinished[0].actions[0].status == "running"

    journal.mark_action_unknown(
        run_id,
        0,
        reason="Process stopped before recording the external outcome.",
    )

    unresolved = journal.get_run(run_id)

    assert unresolved is not None
    assert unresolved.status == "outcome_unknown"
    assert unresolved.actions[0].status == "outcome_unknown"


def test_action_cannot_be_started_twice(journal) -> None:
    started = _begin(journal)
    run_id = started.run.run_id

    journal.mark_run_started(run_id)
    journal.mark_action_started(run_id, 0)

    with pytest.raises(RuntimeError, match="cannot enter running state"):
        journal.mark_action_started(run_id, 0)


def test_run_cannot_finish_with_unresolved_action(journal) -> None:
    started = _begin(journal)
    run_id = started.run.run_id

    journal.mark_run_started(run_id)
    journal.mark_action_started(run_id, 0)

    with pytest.raises(RuntimeError, match="unresolved actions"):
        journal.finish_run(
            run_id,
            status="failed",
            reason="Premature finish.",
        )


def test_run_survives_journal_reopen(tmp_path: Path) -> None:
    database = tmp_path / "execution.sqlite3"
    _prepare_database(database)

    with SQLiteExecutionJournal(database) as first:
        started = first.begin_run(
            execution_id="execution-1",
            idempotency_key="request-1",
            plan_id="plan-1",
            plan_digest="digest-1",
            reservation_id="reservation-1",
            actions=((0, "write_record", "request-1:0"),),
        )
        run_id = started.run.run_id
        first.mark_run_started(run_id)
        first.mark_action_started(run_id, 0)

    with SQLiteExecutionJournal(database) as reopened:
        run = reopened.get_run(run_id)

        assert run is not None
        assert run.status == "running"
        assert run.actions[0].status == "running"
        assert len(reopened.list_unfinished()) == 1
