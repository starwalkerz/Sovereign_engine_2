
from sovereign.harness import (
    ActionRule,
    CapabilityRequirement,
    ContextInput,
    MockInterpreter,
    SkillInput,
    TaskContract,
    TaskInput,
    build_execution_plan,
    run_interpreter,
)
from sovereign.harness.output import (
    PROPOSAL_SCHEMA_VERSION,
    parse_interpretation,
)
from sovereign.harness.planning import PlanStatus


def inputs():
    skill = SkillInput(
        skill_id="research.basic",
        version="1.0.0",
        instructions="Produce a research report.",
        allowed_action_types=("report.create",),
        max_actions=4,
        max_claims=4,
    )
    context = ContextInput(
        execution_id="execution-01",
        state_revision=3,
        state_hash="sha256:state-placeholder",
        evidence_ids=("evidence-01",),
        payload={"source": "test"},
    )
    task = TaskInput(
        task_id="task-01",
        objective="Create a report.",
        input_data={"topic": "energy"},
    )
    contract = TaskContract(
        contract_id="research-contract",
        version="1.0.0",
        allowed_actions=(
            ActionRule(
                action_type="report.create",
                requires_evidence=True,
                max_payload_bytes=4096,
            ),
        ),
        max_actions=4,
        max_claims=4,
    )
    return skill, context, task, contract


def proposal_with_action(evidence_ids=None, action_type="report.create"):
    return parse_interpretation({
        "schema_version": PROPOSAL_SCHEMA_VERSION,
        "disposition": "complete",
        "summary": "Report proposal.",
        "actions": [
            {
                "action_type": action_type,
                "payload": {"format": "markdown"},
                "evidence_ids": evidence_ids or ["evidence-01"],
                "rationale": "The task requests a report.",
            }
        ],
        "claims": [],
        "capability_requests": [],
        "rationale": "Test proposal.",
    })


def test_valid_proposal_becomes_candidate_plan():
    skill, context, task, contract = inputs()
    plan = build_execution_plan(
        plan_id="plan-01",
        proposal=proposal_with_action(),
        skill=skill,
        context=context,
        task=task,
        contract=contract,
    )

    assert plan.status is PlanStatus.READY_FOR_AUTHORIZATION
    assert len(plan.actions) == 1
    assert plan.actions[0].action_type == "report.create"
    assert plan.expected_state_revision == 3


def test_contract_rejects_action_not_in_contract():
    skill, context, task, contract = inputs()
    proposal = proposal_with_action(action_type="filesystem.delete")

    plan = build_execution_plan(
        plan_id="plan-02",
        proposal=proposal,
        skill=skill,
        context=context,
        task=task,
        contract=contract,
    )

    assert plan.status is PlanStatus.REJECTED
    assert any("not permitted" in item for item in plan.violations)


def test_contract_rejects_missing_required_evidence():
    skill, context, task, contract = inputs()
    proposal = proposal_with_action(evidence_ids=[])

    plan = build_execution_plan(
        plan_id="plan-03",
        proposal=proposal,
        skill=skill,
        context=context,
        task=task,
        contract=contract,
    )

    assert plan.status is PlanStatus.REJECTED
    assert any("requires evidence" in item for item in plan.violations)


def test_contract_rejects_unknown_evidence():
    skill, context, task, contract = inputs()
    proposal = proposal_with_action(evidence_ids=["unknown-evidence"])

    plan = build_execution_plan(
        plan_id="plan-04",
        proposal=proposal,
        skill=skill,
        context=context,
        task=task,
        contract=contract,
    )

    assert plan.status is PlanStatus.REJECTED
    assert any("unavailable evidence" in item for item in plan.violations)


def test_skill_and_contract_are_both_required():
    skill, context, task, contract = inputs()
    restricted_skill = SkillInput(
        skill_id="restricted",
        version="1.0.0",
        instructions="No report actions.",
        allowed_action_types=(),
    )

    plan = build_execution_plan(
        plan_id="plan-05",
        proposal=proposal_with_action(),
        skill=restricted_skill,
        context=context,
        task=task,
        contract=contract,
    )

    assert plan.status is PlanStatus.REJECTED
    assert any("active skill" in item for item in plan.violations)


def test_contract_capabilities_are_derived_not_model_granted():
    skill, context, task, _ = inputs()
    requirement = CapabilityRequirement(
        capability="filesystem.write",
        resource="workspace",
        action="write",
        scope="reports",
    )
    contract = TaskContract(
        contract_id="write-report",
        version="1.0.0",
        allowed_actions=(
            ActionRule(
                action_type="report.create",
                required_capabilities=(requirement,),
            ),
        ),
    )

    plan = build_execution_plan(
        plan_id="plan-06",
        proposal=proposal_with_action(),
        skill=skill,
        context=context,
        task=task,
        contract=contract,
    )

    assert plan.status is PlanStatus.READY_FOR_AUTHORIZATION
    assert plan.capability_requirements == (requirement,)


def test_unrequired_capability_request_is_rejected():
    skill, context, task, contract = inputs()
    raw = {
        "schema_version": PROPOSAL_SCHEMA_VERSION,
        "disposition": "complete",
        "summary": "Capability escalation attempt.",
        "actions": [
            {
                "action_type": "report.create",
                "payload": {},
                "evidence_ids": ["evidence-01"],
                "rationale": "Report.",
            }
        ],
        "claims": [],
        "capability_requests": [
            {
                "capability": "filesystem.delete",
                "resource": "root",
                "action": "delete",
                "scope": "*",
            }
        ],
        "rationale": "Attempt to request excess authority.",
    }

    proposal = parse_interpretation(raw)
    plan = build_execution_plan(
        plan_id="plan-07",
        proposal=proposal,
        skill=skill,
        context=context,
        task=task,
        contract=contract,
    )

    assert plan.status is PlanStatus.REJECTED
    assert any("not required" in item for item in plan.violations)


def test_mock_interpreter_output_can_be_planned():
    skill, context, task, contract = inputs()
    result = run_interpreter(MockInterpreter(), skill, context, task)

    assert result.accepted
    assert result.proposal is not None

    plan = build_execution_plan(
        plan_id="plan-08",
        proposal=result.proposal,
        skill=skill,
        context=context,
        task=task,
        contract=contract,
    )

    assert plan.status is PlanStatus.READY_FOR_AUTHORIZATION
    assert plan.actions == ()
