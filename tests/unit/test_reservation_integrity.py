
"""Regression tests for in-memory and durable reservation integrity."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

from sovereign.harness.planning import ExecutionPlan, PlanStatus
from sovereign.runtime.persistence.reservations import (
    BackendReservationState,
    BackendReservationStatus,
    DurableReservationManager,
)
from sovereign.runtime.persistence.schema import (
    MIGRATIONS,
    SCHEMA_VERSION,
    apply_schema,
)
from sovereign.runtime.reservations import (
    InMemoryReservationManager,
    Reservation,
)


def make_plan(*, summary: str = "test plan") -> ExecutionPlan:
    return ExecutionPlan(
        plan_id="plan-001",
        task_id="task-001",
        execution_id="execution-001",
        expected_state_revision=1,
        expected_state_hash="sha256:test-state",
        contract_id="contract-001",
        contract_version="1",
        disposition="complete",
        summary=summary,
        actions=(),
        claims=(),
        capability_requirements=(),
        status=PlanStatus.READY_FOR_AUTHORIZATION,
        violations=(),
    )


class FakeResourceBackend:
    """Deterministic backend supporting uncertain operation outcomes."""

    def __init__(self) -> None:
        self.states: dict[str, BackendReservationStatus] = {}
        self.tokens: dict[str, str] = {}
        self.reserve_calls: list[str] = []
        self.consume_calls: list[str] = []
        self.release_calls: list[str] = []

        self.fail_after_reserve = False
        self.fail_after_consume = False
        self.fail_after_release = False

    def reserve(
        self,
        idempotency_key: str,
        plan: ExecutionPlan,
    ) -> str | None:
        self.reserve_calls.append(idempotency_key)

        existing = self.states.get(idempotency_key)
        if existing is BackendReservationStatus.RESERVED:
            return self.tokens[idempotency_key]

        self.states[idempotency_key] = BackendReservationStatus.RESERVED
        token = f"token-{idempotency_key}"
        self.tokens[idempotency_key] = token

        if self.fail_after_reserve:
            raise RuntimeError("simulated lost reserve response")

        return token

    def lookup(self, idempotency_key: str) -> BackendReservationState:
        status = self.states.get(
            idempotency_key,
            BackendReservationStatus.NOT_FOUND,
        )
        return BackendReservationState(
            status,
            self.tokens.get(idempotency_key),
        )

    def consume(self, idempotency_key: str, token: str) -> None:
        assert self.tokens[idempotency_key] == token
        self.consume_calls.append(idempotency_key)
        self.states[idempotency_key] = BackendReservationStatus.CONSUMED

        if self.fail_after_consume:
            raise RuntimeError("simulated lost consume response")

    def release(self, idempotency_key: str, token: str) -> None:
        assert self.tokens[idempotency_key] == token
        self.release_calls.append(idempotency_key)
        self.states[idempotency_key] = BackendReservationStatus.RELEASED

        if self.fail_after_release:
            raise RuntimeError("simulated lost release response")


class FakeInMemoryBackend:
    def __init__(self) -> None:
        self.released: list[str] = []
        self.consumed: list[str] = []

    def reserve(self, plan: ExecutionPlan) -> str:
        return f"memory-{plan.plan_id}"

    def release(self, token: str) -> None:
        self.released.append(token)

    def consume(self, token: str) -> None:
        self.consumed.append(token)


def make_manager(
    database: object,
    backend: FakeResourceBackend,
) -> DurableReservationManager:
    return DurableReservationManager(
        database,  # type: ignore[arg-type]
        capability_check=lambda requirement: True,
        resource_backend=backend,
    )


def test_fresh_database_applies_all_schema_migrations() -> None:
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row

    try:
        apply_schema(connection)

        tables = {
            row["name"]
            for row in connection.execute(
                """
                SELECT name
                FROM sqlite_master
                WHERE type = 'table'
                """
            )
        }

        assert "schema_migrations" in tables
        assert "executions" in tables
        assert "execution_actions" in tables
        assert "reservations" in tables
        assert "reservation_events" in tables

        versions = {
            row["version"]
            for row in connection.execute(
                "SELECT version FROM schema_migrations"
            )
        }
        assert versions == set(range(1, SCHEMA_VERSION + 1))
    finally:
        connection.close()


def test_existing_v1_database_migrates_to_current_version() -> None:
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row

    try:
        connection.execute(
            """
            CREATE TABLE schema_migrations (
                version INTEGER PRIMARY KEY,
                applied_at TEXT NOT NULL
            )
            """
        )

        version_one_statements = dict(MIGRATIONS)[1]
        for statement in version_one_statements:
            connection.execute(statement)

        connection.execute(
            """
            INSERT INTO schema_migrations (version, applied_at)
            VALUES (1, ?)
            """,
            ("2026-01-01T00:00:00+00:00",),
        )
        connection.commit()

        apply_schema(connection)

        versions = {
            row["version"]
            for row in connection.execute(
                "SELECT version FROM schema_migrations"
            )
        }

        assert versions == set(range(1, SCHEMA_VERSION + 1))
        assert connection.execute(
            """
            SELECT name
            FROM sqlite_master
            WHERE type = 'table' AND name = 'reservations'
            """
        ).fetchone() is not None
    finally:
        connection.close()


def test_schema_migration_is_idempotent() -> None:
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row

    try:
        apply_schema(connection)
        apply_schema(connection)

        versions = [
            row["version"]
            for row in connection.execute(
                "SELECT version FROM schema_migrations ORDER BY version"
            )
        ]

        assert versions == list(range(1, SCHEMA_VERSION + 1))
    finally:
        connection.close()


def test_reservation_supports_slots_and_pending_durable_state() -> None:
    reservation = Reservation(
        reservation_id="reservation-001",
        plan_id="plan-001",
        plan_digest="sha256:test",
        resource_token=None,
        created_at="2026-01-01T00:00:00+00:00",
        expires_at="2026-01-01T00:05:00+00:00",
        status="pending",
        idempotency_key="key-001",
    )

    assert reservation.resource_token is None
    assert reservation.idempotency_key == "key-001"
    assert not hasattr(reservation, "__dict__")


def test_in_memory_expiry_releases_token_without_dict_access() -> None:
    backend = FakeInMemoryBackend()
    manager = InMemoryReservationManager(
        capability_check=lambda requirement: True,
        resource_backend=backend,
        reservation_ttl_seconds=60,
    )

    created = datetime(2026, 1, 1, tzinfo=timezone.utc)
    result = manager.reserve(make_plan(), now=created)

    assert result.reserved
    assert result.reservation is not None

    expired = manager.validate(
        result.reservation.reservation_id,
        make_plan(),
        now=created + timedelta(seconds=60),
    )

    assert not expired.reserved
    assert expired.reservation is not None
    assert expired.reservation.status == "expired"
    assert backend.released == ["memory-plan-001"]


def test_idempotency_key_cannot_be_reused_for_another_plan(
    tmp_path: object,
) -> None:
    backend = FakeResourceBackend()
    database = tmp_path / "reservations.sqlite"  # type: ignore[operator]
    manager = make_manager(database, backend)

    try:
        first = manager.reserve(
            make_plan(),
            idempotency_key="same-key",
        )
        assert first.reserved

        second = manager.reserve(
            make_plan(summary="altered plan"),
            idempotency_key="same-key",
        )

        assert not second.reserved
        assert second.reason == "idempotency key reused for another plan"
        assert len(backend.reserve_calls) == 1
    finally:
        manager.close()


def test_uncertain_reserve_recovers_after_manager_restart(
    tmp_path: object,
) -> None:
    database = tmp_path / "reservations.sqlite"  # type: ignore[operator]
    backend = FakeResourceBackend()
    backend.fail_after_reserve = True

    manager = make_manager(database, backend)
    first = manager.reserve(
        make_plan(),
        idempotency_key="restart-key",
    )

    assert not first.reserved
    assert first.reservation is not None
    assert first.reservation.status == "pending"
    reservation_id = first.reservation.reservation_id

    manager.close()
    backend.fail_after_reserve = False

    restarted = make_manager(database, backend)
    try:
        recovered = restarted.reconcile(reservation_id)

        assert recovered.reservation is not None
        assert recovered.reservation.status == "reserved"
        assert recovered.reservation.resource_token == "token-restart-key"
        assert len(backend.reserve_calls) == 1
    finally:
        restarted.close()


def test_uncertain_consume_is_reconciled_without_duplicate_consumption(
    tmp_path: object,
) -> None:
    database = tmp_path / "reservations.sqlite"  # type: ignore[operator]
    backend = FakeResourceBackend()
    manager = make_manager(database, backend)

    reserved = manager.reserve(
        make_plan(),
        idempotency_key="consume-key",
    )
    assert reserved.reserved
    assert reserved.reservation is not None

    backend.fail_after_consume = True
    consumed = manager.consume(reserved.reservation.reservation_id)

    assert not consumed.reserved
    assert consumed.reservation is not None
    assert consumed.reservation.status == "consume_pending"

    backend.fail_after_consume = False
    reconciled = manager.reconcile(reserved.reservation.reservation_id)

    assert reconciled.reservation is not None
    assert reconciled.reservation.status == "consumed"
    assert len(backend.consume_calls) == 1

    manager.close()


def test_uncertain_release_is_reconciled_without_duplicate_release(
    tmp_path: object,
) -> None:
    database = tmp_path / "reservations.sqlite"  # type: ignore[operator]
    backend = FakeResourceBackend()
    manager = make_manager(database, backend)

    reserved = manager.reserve(
        make_plan(),
        idempotency_key="release-key",
    )
    assert reserved.reserved
    assert reserved.reservation is not None

    backend.fail_after_release = True
    released = manager.release(reserved.reservation.reservation_id)

    assert not released.reserved
    assert released.reservation is not None
    assert released.reservation.status == "release_pending"

    backend.fail_after_release = False
    reconciled = manager.reconcile(reserved.reservation.reservation_id)

    assert reconciled.reservation is not None
    assert reconciled.reservation.status == "released"
    assert len(backend.release_calls) == 1

    manager.close()
