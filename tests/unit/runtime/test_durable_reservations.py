"""Tests for durable reservation persistence and reconciliation."""

from __future__ import annotations

import sqlite3
from dataclasses import replace

from sovereign.harness.planning import ExecutionPlan, PlanStatus
from sovereign.runtime.persistence import (
    BackendReservationState,
    BackendReservationStatus,
    DurableReservationManager,
)


def make_plan(plan_id: str = "plan-001") -> ExecutionPlan:
    return ExecutionPlan(
        plan_id=plan_id,
        task_id="task-001",
        execution_id="execution-001",
        expected_state_revision=1,
        expected_state_hash="sha256:state",
        contract_id="contract-001",
        contract_version="1",
        disposition="execute",
        summary="Test plan",
        actions=(),
        claims=(),
        capability_requirements=(),
        status=PlanStatus.READY_FOR_AUTHORIZATION,
        violations=(),
    )


class FakeBackend:
    def __init__(self) -> None:
        self.states: dict[str, BackendReservationState] = {}
        self.reserve_calls = 0
        self.consume_calls = 0
        self.release_calls = 0
        self.fail_after_reserve = False
        self.fail_after_consume = False
        self.fail_after_release = False

    def reserve(self, idempotency_key, plan):
        self.reserve_calls += 1

        existing = self.states.get(idempotency_key)
        if existing is not None:
            if existing.status is BackendReservationStatus.RESERVED:
                return existing.token
            if existing.status is not BackendReservationStatus.NOT_FOUND:
                return None

        token = f"token-{idempotency_key}"
        self.states[idempotency_key] = BackendReservationState(
            BackendReservationStatus.RESERVED,
            token,
        )

        if self.fail_after_reserve:
            self.fail_after_reserve = False
            raise ConnectionError("simulated lost response")

        return token

    def lookup(self, idempotency_key):
        return self.states.get(
            idempotency_key,
            BackendReservationState(BackendReservationStatus.NOT_FOUND),
        )

    def consume(self, idempotency_key, token):
        self.consume_calls += 1
        self.states[idempotency_key] = BackendReservationState(
            BackendReservationStatus.CONSUMED,
            token,
        )
        if self.fail_after_consume:
            self.fail_after_consume = False
            raise ConnectionError("simulated lost response")

    def release(self, idempotency_key, token):
        self.release_calls += 1
        self.states[idempotency_key] = BackendReservationState(
            BackendReservationStatus.RELEASED,
            token,
        )
        if self.fail_after_release:
            self.fail_after_release = False
            raise ConnectionError("simulated lost response")


def make_manager(database, backend):
    return DurableReservationManager(
        database,
        capability_check=lambda requirement: True,
        resource_backend=backend,
    )


def test_reservation_survives_database_reopen(tmp_path):
    database = tmp_path / "reservations.sqlite3"
    backend = FakeBackend()
    plan = make_plan()

    with make_manager(database, backend) as manager:
        result = manager.reserve(
            plan,
            idempotency_key="reserve-001",
        )
        assert result.reserved
        reservation_id = result.reservation.reservation_id

    with make_manager(database, backend) as manager:
        restored = manager.get(reservation_id)

    assert restored is not None
    assert restored.status == "reserved"
    assert restored.plan_digest == result.reservation.plan_digest


def test_same_key_returns_existing_reservation(tmp_path):
    database = tmp_path / "reservations.sqlite3"
    backend = FakeBackend()
    plan = make_plan()

    with make_manager(database, backend) as manager:
        first = manager.reserve(plan, idempotency_key="reserve-001")
        second = manager.reserve(plan, idempotency_key="reserve-001")

    assert first.reservation is not None
    assert second.reservation is not None
    assert first.reservation.reservation_id == second.reservation.reservation_id
    assert backend.reserve_calls == 1


def test_same_key_with_different_plan_is_rejected(tmp_path):
    database = tmp_path / "reservations.sqlite3"
    backend = FakeBackend()

    with make_manager(database, backend) as manager:
        first = manager.reserve(
            make_plan("plan-001"),
            idempotency_key="reserve-001",
        )
        second = manager.reserve(
            make_plan("plan-002"),
            idempotency_key="reserve-001",
        )

    assert first.reserved
    assert not second.reserved
    assert second.reason == "idempotency key reused for another plan"
    assert backend.reserve_calls == 1


def test_lost_reserve_response_is_reconciled(tmp_path):
    database = tmp_path / "reservations.sqlite3"
    backend = FakeBackend()
    backend.fail_after_reserve = True

    with make_manager(database, backend) as manager:
        first = manager.reserve(
            make_plan(),
            idempotency_key="reserve-uncertain",
        )

        assert not first.reserved
        assert first.reservation is not None
        assert first.reservation.status == "pending"
        reservation_id = first.reservation.reservation_id

    # Simulate application restart by opening a new manager.
    with make_manager(database, backend) as manager:
        reconciled = manager.reconcile(reservation_id)

    assert reconciled.reserved
    assert reconciled.reservation is not None
    assert reconciled.reservation.status == "reserved"


def test_lost_consume_response_is_reconciled(tmp_path):
    database = tmp_path / "reservations.sqlite3"
    backend = FakeBackend()

    with make_manager(database, backend) as manager:
        reserved = manager.reserve(
            make_plan(),
            idempotency_key="consume-uncertain",
        )
        assert reserved.reservation is not None
        reservation_id = reserved.reservation.reservation_id

        backend.fail_after_consume = True
        consume_result = manager.consume(reservation_id)

        assert not consume_result.reserved
        assert consume_result.reservation is not None
        assert consume_result.reservation.status == "consume_pending"

        reconciled = manager.reconcile(reservation_id)

    assert reconciled.reservation is not None
    assert reconciled.reservation.status == "consumed"


def test_lost_release_response_is_reconciled(tmp_path):
    database = tmp_path / "reservations.sqlite3"
    backend = FakeBackend()

    with make_manager(database, backend) as manager:
        reserved = manager.reserve(
            make_plan(),
            idempotency_key="release-uncertain",
        )
        assert reserved.reservation is not None
        reservation_id = reserved.reservation.reservation_id

        backend.fail_after_release = True
        release_result = manager.release(reservation_id)

        assert not release_result.reserved
        assert release_result.reservation is not None
        assert release_result.reservation.status == "release_pending"

        reconciled = manager.reconcile(reservation_id)

    assert reconciled.reservation is not None
    assert reconciled.reservation.status == "released"


def test_schema_migration_advances_to_version_two(tmp_path):
    database = tmp_path / "reservations.sqlite3"

    with make_manager(database, FakeBackend()):
        pass

    connection = sqlite3.connect(database)
    try:
        versions = connection.execute(
            "SELECT version FROM schema_migrations ORDER BY version"
        ).fetchall()
    finally:
        connection.close()

    assert versions == [(1,), (2,)]


def test_reservation_plan_digest_is_stable(tmp_path):
    database = tmp_path / "reservations.sqlite3"
    backend = FakeBackend()
    plan = make_plan()

    with make_manager(database, backend) as manager:
        first = manager.reserve(plan, idempotency_key="stable-digest")
        assert first.reservation is not None

        same_plan = replace(plan)
        second = manager.reserve(
            same_plan,
            idempotency_key="stable-digest",
        )

    assert second.reservation is not None
    assert (
        first.reservation.plan_digest
        == second.reservation.plan_digest
    )