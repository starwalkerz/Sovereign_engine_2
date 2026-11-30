
"""Domain, skill and integration capability manifests."""

from sovereign.capabilities.catalog import (
    CapabilityCatalog,
    DomainDefinition,
    IntegrationDefinition,
    SkillDefinition,
)
from sovereign.capabilities.integrations import (
    IntegrationAdapter,
    install_integration,
)

__all__ = [
    "CapabilityCatalog",
    "DomainDefinition",
    "IntegrationAdapter",
    "IntegrationDefinition",
    "SkillDefinition",
    "install_integration",
]
