import json

import pytest

from sovereign.skills.validation import (
    SkillProposalError,
    validate_proposal,
)


def valid_payload():
    return {
        "skill_name": "customer-service",
        "action": "prepare_response",
        "arguments": {
            "message": "The order is being processed."
        },
        "rationale": "The user requested an order update.",
    }


def test_valid_proposal_is_accepted():
    proposal = validate_proposal(
        valid_payload(),
        expected_skill="customer-service",
    )

    assert proposal.skill_name == "customer-service"
    assert proposal.action == "prepare_response"
    assert proposal.arguments["message"] == (
        "The order is being processed."
    )


def test_json_proposal_is_accepted():
    proposal = validate_proposal(
        json.dumps(valid_payload()),
        expected_skill="customer-service",
    )

    assert proposal.action == "prepare_response"


def test_wrong_skill_is_rejected():
    payload = valid_payload()
    payload["skill_name"] = "e-commerce"

    with pytest.raises(SkillProposalError):
        validate_proposal(
            payload,
            expected_skill="customer-service",
        )


def test_additional_top_level_fields_are_rejected():
    payload = valid_payload()
    payload["execute_now"] = True

    with pytest.raises(SkillProposalError):
        validate_proposal(
            payload,
            expected_skill="customer-service",
        )


def test_non_object_arguments_are_rejected():
    payload = valid_payload()
    payload["arguments"] = ["unexpected"]

    with pytest.raises(SkillProposalError):
        validate_proposal(
            payload,
            expected_skill="customer-service",
        )


def test_non_finite_numbers_are_rejected():
    payload = valid_payload()
    payload["arguments"]["amount"] = float("nan")

    with pytest.raises(SkillProposalError):
        validate_proposal(
            payload,
            expected_skill="customer-service",
        )


def test_invalid_json_is_rejected():
    with pytest.raises(SkillProposalError):
        validate_proposal(
            '{"skill_name":',
            expected_skill="customer-service",
        )