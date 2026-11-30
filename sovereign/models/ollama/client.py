"""Minimal standard-library client for a local Ollama instance.

This client deliberately exposes chat generation only. It does not expose
model-generated tool calls or execute actions on the model's behalf.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Mapping, Sequence
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


class OllamaError(RuntimeError):
    """Base exception for Ollama communication failures."""


class OllamaConnectionError(OllamaError):
    """Raised when the local Ollama service cannot be reached."""


class OllamaResponseError(OllamaError):
    """Raised when Ollama returns an invalid or unexpected response."""


@dataclass(frozen=True, slots=True)
class ChatMessage:
    role: str
    content: str

    def __post_init__(self) -> None:
        if self.role not in {"system", "user", "assistant"}:
            raise ValueError(f"Unsupported message role: {self.role}")

        if not isinstance(self.content, str):
            raise TypeError("Message content must be text.")


@dataclass(frozen=True, slots=True)
class ChatResult:
    model: str
    content: str
    created_at: str | None
    done: bool
    total_duration_ns: int | None
    prompt_tokens: int | None
    completion_tokens: int | None


@dataclass(frozen=True, slots=True)
class LocalModel:
    name: str
    digest: str | None
    size_bytes: int | None
    modified_at: str | None


class OllamaClient:
    """HTTP client for Ollama's local API."""

    def __init__(
        self,
        base_url: str = "http://127.0.0.1:11434",
        *,
        timeout: float = 120.0,
    ) -> None:
        if not isinstance(base_url, str) or not base_url.strip():
            raise ValueError("Ollama base URL is required.")

        if timeout <= 0:
            raise ValueError("Timeout must be positive.")

        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    def _post(
        self,
        path: str,
        payload: Mapping[str, Any],
    ) -> dict[str, Any]:
        body = json.dumps(
            payload,
            ensure_ascii=False,
            allow_nan=False,
        ).encode("utf-8")

        request = Request(
            f"{self.base_url}{path}",
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )

        try:
            with urlopen(request, timeout=self.timeout) as response:
                raw = response.read()

        except HTTPError as exc:
            detail = exc.read(4096).decode("utf-8", errors="replace")
            raise OllamaResponseError(
                f"Ollama returned HTTP {exc.code}: {detail}"
            ) from exc

        except (URLError, TimeoutError, OSError) as exc:
            raise OllamaConnectionError(
                f"Unable to reach Ollama at {self.base_url}: {exc}"
            ) from exc

        try:
            result = json.loads(raw.decode("utf-8"))
        except (UnicodeError, json.JSONDecodeError) as exc:
            raise OllamaResponseError(
                "Ollama returned invalid JSON."
            ) from exc

        if not isinstance(result, dict):
            raise OllamaResponseError(
                "Ollama response must be a JSON object."
            )

        return result

    def chat(
        self,
        model: str,
        messages: Sequence[ChatMessage],
        *,
        format_schema: Mapping[str, Any] | None = None,
        options: Mapping[str, Any] | None = None,
        keep_alive: str | int = "5m",
        think: bool | str | None = None,
    ) -> ChatResult:
        """Generate one non-streaming response from a local model."""

        if not isinstance(model, str) or not model.strip():
            raise ValueError("A model identifier is required.")

        if not messages:
            raise ValueError("At least one message is required.")

        payload: dict[str, Any] = {
            "model": model,
            "messages": [
                {"role": item.role, "content": item.content}
                for item in messages
            ],
            "stream": False,
            "keep_alive": keep_alive,
        }

        if format_schema is not None:
            payload["format"] = dict(format_schema)

        if options is not None:
            payload["options"] = dict(options)

        if think is not None:
            if not isinstance(think, (bool, str)):
                raise TypeError("think must be a boolean or string.")
            payload["think"] = think

        result = self._post("/api/chat", payload)

        message = result.get("message")
        if not isinstance(message, dict):
            raise OllamaResponseError(
                "Ollama response is missing its message object."
            )

        content = message.get("content")
        response_model = result.get("model")
        done = result.get("done")

        if not isinstance(content, str):
            raise OllamaResponseError(
                "Ollama response content must be text."
            )

        if not isinstance(response_model, str):
            raise OllamaResponseError(
                "Ollama response is missing its model identifier."
            )

        if done is not True:
            raise OllamaResponseError(
                "Ollama did not complete the non-streaming response."
            )

        return ChatResult(
            model=response_model,
            content=content,
            created_at=result.get("created_at"),
            done=True,
            total_duration_ns=_optional_int(
                result.get("total_duration")
            ),
            prompt_tokens=_optional_int(
                result.get("prompt_eval_count")
            ),
            completion_tokens=_optional_int(
                result.get("eval_count")
            ),
        )

    def list_models(self) -> tuple[LocalModel, ...]:
        """Return models currently installed in the local Ollama instance."""

        request = Request(
            f"{self.base_url}/api/tags",
            headers={"Accept": "application/json"},
            method="GET",
        )

        try:
            with urlopen(request, timeout=self.timeout) as response:
                raw = response.read()

        except (HTTPError, URLError, TimeoutError, OSError) as exc:
            raise OllamaConnectionError(
                f"Unable to list local Ollama models: {exc}"
            ) from exc

        try:
            result = json.loads(raw.decode("utf-8"))
        except (UnicodeError, json.JSONDecodeError) as exc:
            raise OllamaResponseError(
                "Ollama model listing returned invalid JSON."
            ) from exc

        if not isinstance(result, dict):
            raise OllamaResponseError(
                "Ollama model listing must be a JSON object."
            )

        entries = result.get("models")
        if not isinstance(entries, list):
            raise OllamaResponseError(
                "Ollama model listing has no models array."
            )

        models = []

        for entry in entries:
            if not isinstance(entry, dict):
                continue

            name = entry.get("name")
            if not isinstance(name, str) or not name:
                continue

            models.append(
                LocalModel(
                    name=name,
                    digest=entry.get("digest"),
                    size_bytes=_optional_int(entry.get("size")),
                    modified_at=entry.get("modified_at"),
                )
            )

        return tuple(sorted(models, key=lambda item: item.name))


def _optional_int(value: Any) -> int | None:
    if isinstance(value, bool):
        return None

    return value if isinstance(value, int) else None