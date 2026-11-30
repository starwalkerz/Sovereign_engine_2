
"""Explicit installation boundary for trusted integration adapters."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Protocol

from sovereign.capabilities.catalog import IntegrationDefinition
from sovereign.runtime.dispatcher import ActionHandler, ActionRegistry


class IntegrationAdapter(Protocol):
    """Trusted implementation of a declared integration."""

    def handlers(self) -> Mapping[str, ActionHandler]:
        """Return handlers keyed by their declared action types."""
        ...


def install_integration(
    definition: IntegrationDefinition,
    adapter: IntegrationAdapter,
    registry: ActionRegistry,
) -> None:
    """Register a complete integration before the action registry is sealed.

    This function does not grant capabilities or establish authorization.
    The normal task contract and authorization flow remain authoritative.
    """
    if registry.sealed:
        raise RuntimeError("cannot install integration into a sealed registry")

    handlers = adapter.handlers()
    if not isinstance(handlers, Mapping):
        raise TypeError("integration handlers must be a mapping")

    expected = set(definition.action_types)
    actual = set(handlers.keys())

    if actual != expected:
        missing = sorted(expected - actual)
        unexpected = sorted(actual - expected)
        raise ValueError(
            f"integration handler mismatch; "
            f"missing={missing}, unexpected={unexpected}"
        )

    for action_type, handler in handlers.items():
        if not isinstance(action_type, str) or not action_type.strip():
            raise ValueError("integration action type must be non-empty text")
        if handler is None or not callable(getattr(handler, "execute", None)):
            raise TypeError(f"invalid handler for action {action_type!r}")
        if registry.resolve(action_type) is not None:
            raise ValueError(f"action handler already registered: {action_type}")

    for action_type in definition.action_types:
        registry.register(action_type, handlers[action_type])
