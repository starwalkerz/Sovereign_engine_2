
from sovereign.harness import (
    ActionRule,
    ContextInput,
    SkillInput,
    TaskContract,
    TaskInput,
    build_execution_plan,
)
from sovereign.harness.output import (
    PROPOSAL_SCHEMA_VERSION,
    parse_interpretation,
)
from sovereign.runtime import (
    ActionDispatcher,
    ActionRegistry,
    ActionResult,
    ExecutionRuntime,
    InMemoryReservationManager,
)


class ResourceBackend:
    def __init__(self):
        self.reserved = set()
        self.consumed = set()
        self.released = set()

    def reserve(self, plan):
        token = f"resource-{plan.plan_id}"
        self.reserved.add(token)
        return token

    def release(self, token):
        self.released.add(token)
        self.reserved.discard(token)

    def consume(self, token):
        if token not in self.reserved:
            raise ValueError("unknown resource reservation")
        self.consumed.add(token)
        self.reserved.remove(token)


class FreshState:
    def is_current(self, execution_id, expected_revision, expected_hash):
        return True


class StaleState:
    def is_current(self, execution_id, expected_revision, expected_hash):
        return False


class Recorder:
    def __init__(self):
        self.records = []

    def record(self, record):
        self.records.append(record)


class ReportHandler:
    def execute(self, payload, context):
        return ActionResult(
            success=True,
            output={
                "format": payload["format"],
                "action_key": context.idempotency_key,
            },
        )


class FailingHandler:
    def execute(self, payload, context):
        return ActionResult(
            success=False,
            error_code="SIMULATED_FAILURE",
            error_message="Test failure.",
        )


def make_plan(*, two_actions=False):
    skill = SkillInput(
        skill_id="reporting",
        version="1.0.0",
        instructions="Create a report.",
        allowed_action_types=("report.create", "report.publish"),
    )
    context = ContextInput(
        execution_id="exec-runtime-01",
        state_revision=4,
        state_hash="sha256:state-4",
        evidence_ids=(),
        payload={},
    )
    task = TaskInput(
        task_id="task-runtime-01",
        objective="Create a report.",
        input_data={},
    )
    actions = [
        {
            "action_type": "report.create",
            "payload": {"format": "markdown"},
            "evidence_ids": [],
            "rationale": "Create the requested report.",
        }
    ]
    rules = [
        ActionRule(
            action_type="report.create",
            max_payload_bytes=4096,
        )
    ]

    if two_actions:
        actions.append({
            "action_type": "report.publish",
            "payload": {"destination": "workspace"},
            "evidence_ids": [],
            "rationale": "Publish after creation.",
        })
        rules.append(
            ActionRule(
                action_type="report.publish",
                max_payload_bytes=4096,
            )
        )

    proposal = parse_interpretation({
        "schema_version": PROPOSAL_SCHEMA_VERSION,
        "disposition": "complete",
        "summary": "Runtime test.",
        "actions": actions,
        "claims": [],
        "capability_requests": [],
        "rationale": "Runtime test.",
    })
    contract = TaskContract(
        contract_id="runtime-test",
        version="1.0.0",
        allowed_actions=tuple(rules),
    )
    plan = build_execution_plan(
        plan_id="plan-runtime-01",
        proposal=proposal,
        skill=skill,
        context=context,
        task=task,
        contract=contract,
    )
    return plan


def make_runtime(handler, *, freshness=None):
    registry = ActionRegistry()
    registry.register("report.create", handler)
    registry.register("report.publish", handler)
    registry.seal()

    backend = ResourceBackend()
    reservations = InMemoryReservationManager(
        capability_check=lambda requirement: True,
        resource_backend=backend,
    )
    recorder = Recorder()
    runtime = ExecutionRuntime(
        dispatcher=ActionDispatcher(registry),
        reservations=reservations,
        freshness_guard=freshness or FreshState(),
        recorder=recorder,
    )
    return runtime, reservations, backend, recorder


def make_reservation(plan, reservations):
    result = reservations.reserve(plan)
    assert result.reserved
    return result.reservation.reservation_id


def test_successful_execution():
    plan = make_plan()
    runtime, reservations, backend, recorder = make_runtime(ReportHandler())
    reservation_id = make_reservation(plan, reservations)

    result = runtime.execute(
        plan,
        reservation_id,
        idempotency_key="request-001",
    )

    assert result.accepted
    assert result.record.status == "succeeded"
    assert len(result.record.actions) == 1
    assert len(recorder.records) == 1
    assert backend.consumed


def test_stale_plan_is_rejected_and_reservation_released():
    plan = make_plan()
    runtime, reservations, backend, recorder = make_runtime(
        ReportHandler(),
        freshness=StaleState(),
    )
    reservation_id = make_reservation(plan, reservations)

    result = runtime.execute(
        plan,
        reservation_id,
        idempotency_key="request-002",
    )

    assert not result.accepted
    assert result.record is None
    assert backend.released
    assert recorder.records == []


def test_action_failure_is_recorded():
    plan = make_plan()
    runtime, reservations, backend, recorder = make_runtime(FailingHandler())
    reservation_id = make_reservation(plan, reservations)

    result = runtime.execute(
        plan,
        reservation_id,
        idempotency_key="request-003",
    )

    assert not result.accepted
    assert result.record.status == "failed"
    assert result.record.actions[0].error_code == "SIMULATED_FAILURE"
    assert backend.consumed


def test_duplicate_idempotency_key_does_not_execute_twice():
    plan = make_plan()
    runtime, reservations, backend, recorder = make_runtime(ReportHandler())
    reservation_id = make_reservation(plan, reservations)

    first = runtime.execute(
        plan, reservation_id, idempotency_key="request-004"
    )
    second = runtime.execute(
        plan, reservation_id, idempotency_key="request-004"
    )

    assert first.record == second.record
    assert len(recorder.records) == 1


def test_idempotency_key_cannot_be_reused_for_another_plan():
    plan = make_plan()
    other_plan = make_plan(two_actions=True)
    runtime, reservations, _, _ = make_runtime(ReportHandler())
    reservation_id = make_reservation(plan, reservations)

    runtime.execute(plan, reservation_id, idempotency_key="same-key")
    result = runtime.execute(
        other_plan,
        reservation_id,
        idempotency_key="same-key",
    )

    assert not result.accepted
    assert "another plan" in result.reason


def test_unregistered_action_is_rejected():
    from sovereign.harness.planning import PlannedAction

    registry = ActionRegistry()
    registry.seal()
    dispatcher = ActionDispatcher(registry)

    result = dispatcher.dispatch(
        PlannedAction(
            ordinal=0,
            action_type="unregistered.action",
            payload={},
            evidence_ids=(),
            rationale="Test.",
            required_capabilities=(),
        ),
        context=__import__(
            "sovereign.runtime.dispatcher",
            fromlist=["ActionContext"],
        ).ActionContext(
            execution_id="exec",
            task_id="task",
            plan_id="plan",
            action_ordinal=0,
            idempotency_key="key",
        ),
    )

    assert not result.success
    assert result.error_code == "ACTION_HANDLER_NOT_FOUND"
