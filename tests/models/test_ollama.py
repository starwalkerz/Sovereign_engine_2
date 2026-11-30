import json
from unittest.mock import patch

import pytest

from sovereign.languages.profiles import (
    LanguageCapability,
    LanguageTask,
    ModelLanguageProfile,
    ModelProfileRegistry,
)
from sovereign.models.ollama.client import (
    ChatMessage,
    OllamaClient,
    OllamaResponseError,
)
from sovereign.models.ollama.router import (
    ModelRoutingError,
    OllamaModelRouter,
)


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        return False

    def read(self):
        return json.dumps(self.payload).encode("utf-8")


def test_chat_sends_non_streaming_request():
    payload = {
        "model": "qwen3.5:9b",
        "message": {
            "role": "assistant",
            "content": '{"action": "reply"}',
        },
        "done": True,
        "created_at": "2026-11-30T12:00:00Z",
        "total_duration": 1000,
        "prompt_eval_count": 10,
        "eval_count": 5,
    }

    client = OllamaClient()

    with patch(
        "sovereign.models.ollama.client.urlopen",
        return_value=FakeResponse(payload),
    ) as mocked:
        result = client.chat(
            "qwen3.5:9b",
            [ChatMessage("user", "Hello")],
        )

    request = mocked.call_args.args[0]
    sent_payload = json.loads(request.data.decode("utf-8"))

    assert sent_payload["stream"] is False
    assert sent_payload["model"] == "qwen3.5:9b"
    assert result.content == '{"action": "reply"}'
    assert result.done is True
    assert result.prompt_tokens == 10
    assert result.completion_tokens == 5


def test_chat_rejects_missing_message_object():
    client = OllamaClient()

    with patch(
        "sovereign.models.ollama.client.urlopen",
        return_value=FakeResponse({"model": "test", "done": True}),
    ):
        with pytest.raises(OllamaResponseError):
            client.chat(
                "test",
                [ChatMessage("user", "Hello")],
            )


def test_chat_rejects_incomplete_response():
    client = OllamaClient()

    payload = {
        "model": "test",
        "message": {"role": "assistant", "content": "partial"},
        "done": False,
    }

    with patch(
        "sovereign.models.ollama.client.urlopen",
        return_value=FakeResponse(payload),
    ):
        with pytest.raises(OllamaResponseError):
            client.chat(
                "test",
                [ChatMessage("user", "Hello")],
            )


def test_router_selects_best_qualified_installed_model():
    client = OllamaClient()
    client.list_models = lambda: (
        type("Model", (), {"name": "model-a"})(),
        type("Model", (), {"name": "model-b"})(),
    )

    registry = ModelProfileRegistry()

    registry.register(
        ModelLanguageProfile(
            model_id="model-a",
            provider="ollama",
            capabilities=(
                LanguageCapability(
                    language="fi",
                    task=LanguageTask.GENERATION,
                    score=0.80,
                    evaluation_count=50,
                    evaluation_version="1",
                ),
            ),
        )
    )

    registry.register(
        ModelLanguageProfile(
            model_id="model-b",
            provider="ollama",
            capabilities=(
                LanguageCapability(
                    language="fi-FI",
                    task=LanguageTask.GENERATION,
                    score=0.90,
                    evaluation_count=60,
                    evaluation_version="1",
                ),
            ),
        )
    )

    router = OllamaModelRouter(
        client,
        registry,
        minimum_score=0.75,
        minimum_evaluations=20,
    )

    route = router.route("fi", LanguageTask.GENERATION)

    assert route.model_id == "model-b"
    assert route.language == "fi-FI"
    assert route.measured_score == 0.90


def test_router_rejects_unqualified_preferred_model():
    client = OllamaClient()
    client.list_models = lambda: (
        type("Model", (), {"name": "model-a"})(),
    )

    router = OllamaModelRouter(
        client,
        ModelProfileRegistry(),
    )

    with pytest.raises(ModelRoutingError):
        router.route(
            "en",
            LanguageTask.GENERATION,
            preferred_model="model-a",
        )