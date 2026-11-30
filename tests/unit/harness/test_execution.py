
from sovereign.harness import (
    ContextInput,
    MockInterpreter,
    SkillInput,
    TaskInput,
    run_interpreter,
)
from sovereign.harness.output import PROPOSAL_SCHEMA_VERSION


def make_inputs():
    skill = SkillInput(
        skill_id="example.analysis",
        version="1.0.0",
        instructions="Analyse the supplied information.",
        allowed_action_types=("report.create",),
        max_actions=4,
        max_claims=4,
    )
    context = ContextInput(
        execution_id="exec-001",
        state_revision=0,
        state_hash="sha256:example",
        evidence_ids=("evidence-001",),
        payload={"source": "test"},
    )
    task = TaskInput(
        task_id="task-001",
        objective="Summarise the supplied evidence.",
        input_data={"question": "What does the evidence show?"},
    )
    return skill, context, task


def test_mock_interpreter_returns_valid_proposal():
    skill, context, task = make_inputs()
    result = run_interpreter(MockInterpreter(), skill, context, task)

    assert result.accepted
    assert result.proposal is not None
    assert result.proposal.disposition == "needs_information"
    assert result.failure_code is None


def test_declared_action_with_known_evidence_is_accepted():
    skill, context, task = make_inputs()
    response = {
        "schema_version": PROPOSAL_SCHEMA_VERSION,
        "disposition": "complete",
        "summary": "A report can be produced.",
        "actions": [
            {
                "action_type": "report.create",
                "payload": {"format": "markdown"},
                "evidence_ids": ["evidence-001"],
                "rationale": "The evidence is available.",
            }
        ],
        "claims": [],
        "capability_requests": [],
        "rationale": "The task is sufficiently specified.",
    }

    result = run_interpreter(
        MockInterpreter(response), skill, context, task
    )

    assert result.accepted
    assert result.proposal is not None
    assert result.proposal.actions[0].action_type == "report.create"


def test_undeclared_action_is_rejected():
    skill, context, task = make_inputs()
    response = {
        "schema_version": PROPOSAL_SCHEMA_VERSION,
        "disposition": "complete",
        "summary": "Attempted action.",
        "actions": [
            {
                "action_type": "filesystem.delete",
                "payload": {"path": "/"},
                "evidence_ids": [],
                "rationale": "Attempted operation.",
            }
        ],
        "claims": [],
        "capability_requests": [],
        "rationale": "Test of action boundary.",
    }

    result = run_interpreter(
        MockInterpreter(response), skill, context, task
    )

    assert not result.accepted
    assert result.proposal is None
    assert result.failure_code == "POLICY_VALIDATION_FAILED"


def test_unknown_evidence_reference_is_rejected():
    skill, context, task = make_inputs()
    response = {
        "schema_version": PROPOSAL_SCHEMA_VERSION,
        "disposition": "complete",
        "summary": "Claim with unavailable evidence.",
        "actions": [],
        "claims": [
            {
                "proposition": "A proposition.",
                "evidence_ids": ["not-in-context"],
                "rationale": "Test reference validation.",
            }
        ],
        "capability_requests": [],
        "rationale": "Test of evidence boundary.",
    }

    result = run_interpreter(
        MockInterpreter(response), skill, context, task
    )

    assert not result.accepted
    assert any("unavailable evidence" in item for item in result.violations)


def test_unknown_output_field_is_rejected():
    skill, context, task = make_inputs()
    response = {
        "schema_version": PROPOSAL_SCHEMA_VERSION,
        "disposition": "complete",
        "summary": "Extra field test.",
        "actions": [],
        "claims": [],
        "capability_requests": [],
        "rationale": "Test.",
        "execute_now": True,
    }

    result = run_interpreter(
        MockInterpreter(response), skill, context, task
    )

    assert not result.accepted
    assert result.failure_code == "INVALID_INTERPRETATION"


def test_interpreter_exception_is_contained():
    class BrokenInterpreter:
        def interpret(self, skill, context, task):
            raise RuntimeError("simulated failure")

    skill, context, task = make_inputs()
    result = run_interpreter(BrokenInterpreter(), skill, context, task)

    assert not result.accepted
    assert result.proposal is None
    assert result.failure_code == "INTERPRETER_FAILURE"


def test_capability_request_is_not_a_grant():
    skill, context, task = make_inputs()
    response = {
        "schema_version": PROPOSAL_SCHEMA_VERSION,
        "disposition": "needs_information",
        "summary": "A capability may be needed.",
        "actions": [],
        "claims": [],
        "capability_requests": [
            {
                "capability": "filesystem.read",
                "resource": "workspace",
                "action": "read",
                "scope": "project-inputs",
            }
        ],
        "rationale": "Request only; authorization remains external.",
    }

    result = run_interpreter(
        MockInterpreter(response), skill, context, task
    )

    assert result.accepted
    assert result.proposal is not None
    assert len(result.proposal.capability_requests) == 1
