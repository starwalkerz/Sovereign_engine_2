
"""Permission-aware registration of trusted integration handlers."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Protocol

from sovereign.capabilities.catalog import IntegrationDefinition
from sovereign.runtime.dispatcher import ActionHandler, ActionRegistry


class IntegrationAdapter(Protocol):
    """Trusted adapter implementation supplied by the operator."""

    def handlers(self) -> Mapping[str, ActionHandler]:
        ...


def install_integration(
    definition: IntegrationDefinition,
    adapter: IntegrationAdapter,
    registry: ActionRegistry,
) -> None:
    """Install a complete, explicitly declared integration.

    This does not grant authorization. Existing task contracts and
    authorization checks remain mandatory for every proposed action.
    """
    if registry.sealed:
        raise RuntimeError("cannot install into a sealed action registry")

    handlers = adapter.handlers()
    if not isinstance(handlers, Mapping):
        raise TypeError("integration handlers must be a mapping")

    expected = set(definition.action_types)
    actual = set(handlers.keys())

    if actual != expected:
        raise ValueError(
            f"integration handler mismatch: "
            f"missing={sorted(expected - actual)}, "
            f"unexpected={sorted(actual - expected)}"
        )

    for action_type, handler in handlers.items():
        if not isinstance(action_type, str) or not action_type.strip():
            raise ValueError("action type must be non-empty text")
        if not callable(getattr(handler, "execute", None)):
            raise TypeError(f"invalid handler for {action_type!r}")
        if registry.resolve(action_type) is not None:
            raise ValueError(f"action handler already registered: {action_type}")

    for action_type in definition.action_types:
        registry.register(action_type, handlers[action_type])
