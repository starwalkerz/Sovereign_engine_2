"""Local Ollama integration."""

from sovereign.models.ollama.catalog import (
    CANDIDATES,
    OllamaModelCandidate,
    get_candidate,
)
from sovereign.models.ollama.client import (
    ChatMessage,
    ChatResult,
    LocalModel,
    OllamaClient,
    OllamaConnectionError,
    OllamaError,
    OllamaResponseError,
)
from sovereign.models.ollama.router import (
    ModelRoute,
    ModelRoutingError,
    OllamaModelRouter,
)

__all__ = [
    "CANDIDATES",
    "ChatMessage",
    "ChatResult",
    "LocalModel",
    "ModelRoute",
    "ModelRoutingError",
    "OllamaClient",
    "OllamaConnectionError",
    "OllamaError",
    "OllamaModelCandidate",
    "OllamaModelRouter",
    "OllamaResponseError",
    "get_candidate",
]