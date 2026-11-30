import json

import pytest

from sovereign.models.interpreter import (
    OllamaSkillInterpreter,
    SkillInterpretationError,
)
from sovereign.models.ollama.client import ChatResult
from sovereign.skills.context import SkillContext
from sovereign.skills.loader import SkillLoader
from sovereign.skills.manifest import load_manifest


SKILL_CONTENT = """\
---
name: customer-service
description: Handle general customer service requests.
domain: customer-service
---

# Customer service

Interpret the request and propose a suitable response action.
Do not claim that external actions have been completed.
"""


class FakeOllamaClient:
    def __init__(self, content):
        self.content = content
        self.last_model = None
        self.last_messages = None
        self.last_format_schema = None
        self.last_options = None

    def chat(
        self,
        model,
        messages,
        *,
        format_schema=None,
        options=None,
        keep_alive="5m",
        think=None,
    ):
        self.last_model = model
        self.last_messages = messages
        self.last_format_schema = format_schema
        self.last_options = options

        return ChatResult(
            model=model,
            content=self.content,
            created_at=None,
            done=True,
            total_duration_ns=None,
            prompt_tokens=None,
            completion_tokens=None,
        )


@pytest.fixture
def loaded_skill(tmp_path):
    skill_directory = tmp_path / "customer-service"
    skill_directory.mkdir()

    skill_file = skill_directory / "SKILL.md"
    skill_file.write_text(SKILL_CONTENT, encoding="utf-8")

    manifest = load_manifest(skill_directory)
    return SkillLoader().load(manifest)


@pytest.fixture
def skill_context(loaded_skill):
    return SkillContext.create(
        skill=loaded_skill,
        user_input="Where is my order?",
        language="en",
        domain="customer-service",
        data={"order_reference": "ORDER-123"},
    )


def test_skill_loads_from_frontmatter(loaded_skill):
    assert loaded_skill.manifest.name == "customer-service"
    assert loaded_skill.manifest.metadata["domain"] == (
        "customer-service"
    )
    assert "Interpret the request" in loaded_skill.instructions


def test_interpreter_returns_validated_proposal(
    loaded_skill,
    skill_context,
):
    response = {
        "skill_name": "customer-service",
        "action": "prepare_response",
        "arguments": {
            "order_reference": "ORDER-123",
            "message": "The order status needs to be checked.",
        },
        "rationale": "The user asked for an order update.",
    }

    client = FakeOllamaClient(json.dumps(response))
    interpreter = OllamaSkillInterpreter(client)

    proposal = interpreter.interpret(
        model_id="qwen3.5:9b",
        skill=loaded_skill,
        context=skill_context,
    )

    assert proposal.action == "prepare_response"
    assert proposal.arguments["order_reference"] == "ORDER-123"
    assert client.last_model == "qwen3.5:9b"
    assert client.last_format_schema["type"] == "object"
    assert client.last_options["temperature"] == 0


def test_interpreter_rejects_proposal_for_another_skill(
    loaded_skill,
    skill_context,
):
    response = {
        "skill_name": "e-commerce",
        "action": "issue_refund",
        "arguments": {},
        "rationale": "The model proposed a different domain action.",
    }

    interpreter = OllamaSkillInterpreter(
        FakeOllamaClient(json.dumps(response))
    )

    with pytest.raises(SkillInterpretationError):
        interpreter.interpret(
            model_id="qwen3.5:9b",
            skill=loaded_skill,
            context=skill_context,
        )


def test_interpreter_rejects_context_for_another_skill(
    loaded_skill,
    skill_context,
):
    mismatched_context = SkillContext.create(
        skill=skill_context.skill,
        user_input="Find a hotel.",
        language="en",
        domain="travel",
        data={},
    )

    interpreter = OllamaSkillInterpreter(
        FakeOllamaClient("{}")
    )

    with pytest.raises(SkillInterpretationError):
        interpreter.interpret(
            model_id="qwen3.5:9b",
            skill=loaded_skill,
            context=mismatched_context,
        )


def test_interpreter_does_not_execute_proposal(
    loaded_skill,
    skill_context,
):
    response = {
        "skill_name": "customer-service",
        "action": "prepare_response",
        "arguments": {},
        "rationale": "Prepare a response for review.",
    }

    interpreter = OllamaSkillInterpreter(
        FakeOllamaClient(json.dumps(response))
    )

    proposal = interpreter.interpret(
        model_id="qwen3.5:9b",
        skill=loaded_skill,
        context=skill_context,
    )

    # Interpretation returns a proposal only. The dispatcher is a
    # separate component and is not invoked by this interface.
    assert proposal.action == "prepare_response"
    assert not hasattr(interpreter, "dispatch")
    assert not hasattr(interpreter, "execute")