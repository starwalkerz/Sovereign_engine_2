
"""Shared identifiers and immutable core data types."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Mapping, NewType, TypeAlias, cast

from sovereign.core.canonical import FrozenJSON, normalize_json


Identifier = NewType("Identifier", str)
TaskId = NewType("TaskId", str)
EventId = NewType("EventId", str)
ExecutionId = NewType("ExecutionId", str)
PluginId = NewType("PluginId", str)
SkillId = NewType("SkillId", str)
DomainId = NewType("DomainId", str)
ModelId = NewType("ModelId", str)
IntegrationId = NewType("IntegrationId", str)
EvidenceId = NewType("EvidenceId", str)
ClaimId = NewType("ClaimId", str)

Version = NewType("Version", str)
SchemaVersion = NewType("SchemaVersion", int)


JSONScalar: TypeAlias = str | int | bool | None
JSONValue: TypeAlias = (
    JSONScalar
    | list["JSONValue"]
    | dict[str, "JSONValue"]
)
JSONMapping: TypeAlias = dict[str, JSONValue]

FrozenJSONScalar: TypeAlias = str | int | bool | None
FrozenJSONValue: TypeAlias = FrozenJSON
FrozenJSONMapping: TypeAlias = Mapping[str, FrozenJSONValue]


class TaskStatus(StrEnum):
    PENDING = "pending"
    READY = "ready"
    RUNNING = "running"
    BLOCKED = "blocked"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


class ExecutionStatus(StrEnum):
    CREATED = "created"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class TrustLevel(StrEnum):
    UNTRUSTED = "untrusted"
    EXTERNAL = "external"
    OBSERVED = "observed"
    VERIFIED = "verified"
    SYSTEM = "system"


def _freeze_mapping(
    value: Mapping[str, object],
    *,
    field_name: str,
) -> FrozenJSONMapping:
    """Validate and recursively freeze a JSON-compatible mapping."""
    normalized = normalize_json(value)

    if normalized.is_err():
        raise ValueError(
            f"{field_name} is not valid canonical JSON: "
            f"{normalized.unwrap_err().message}"
        )

    frozen = normalized.unwrap()

    if not isinstance(frozen, Mapping):
        raise ValueError(f"{field_name} must be a JSON object")

    return cast(FrozenJSONMapping, frozen)


@dataclass(frozen=True, slots=True)
class TaskSpec:
    """Immutable description of a task."""

    task_id: TaskId
    task_type: str
    input_payload: FrozenJSONMapping
    skill_id: SkillId | None = None
    domain_id: DomainId | None = None
    dependencies: tuple[TaskId, ...] = ()
    priority: int = 0

    def __post_init__(self) -> None:
        if not str(self.task_id).strip():
            raise ValueError("task_id cannot be empty")

        if not self.task_type.strip():
            raise ValueError("task_type cannot be empty")

        if not isinstance(self.dependencies, tuple):
            raise TypeError("dependencies must be a tuple")

        if len(set(self.dependencies)) != len(self.dependencies):
            raise ValueError("dependencies must not contain duplicates")

        if self.task_id in self.dependencies:
            raise ValueError("task cannot depend on itself")

        if isinstance(self.priority, bool) or not isinstance(
            self.priority, int
        ):
            raise TypeError("priority must be an integer")

        object.__setattr__(
            self,
            "input_payload",
            _freeze_mapping(
                self.input_payload,
                field_name="input_payload",
            ),
        )


@dataclass(frozen=True, slots=True)
class StateSnapshot:
    """Immutable execution state at a particular revision."""

    execution_id: ExecutionId
    revision: int
    status: ExecutionStatus
    payload: FrozenJSONMapping
    parent_hash: str | None = None

    def __post_init__(self) -> None:
        if self.revision < 0:
            raise ValueError("revision cannot be negative")

        object.__setattr__(
            self,
            "payload",
            _freeze_mapping(self.payload, field_name="payload"),
        )


@dataclass(frozen=True, slots=True)
class EventEnvelope:
    """Immutable event metadata and payload."""

    event_id: EventId
    execution_id: ExecutionId
    event_type: str
    sequence: int
    payload: FrozenJSONMapping
    occurred_at: str
    schema_version: SchemaVersion = SchemaVersion(1)
    previous_hash: str | None = None

    def __post_init__(self) -> None:
        if not str(self.event_id).strip():
            raise ValueError("event_id cannot be empty")

        if not str(self.execution_id).strip():
            raise ValueError("execution_id cannot be empty")

        if not self.event_type.strip():
            raise ValueError("event_type cannot be empty")

        if self.sequence < 0:
            raise ValueError("sequence cannot be negative")

        if self.schema_version < 1:
            raise ValueError("schema_version must be positive")

        if not self.occurred_at.strip():
            raise ValueError("occurred_at cannot be empty")

        object.__setattr__(
            self,
            "payload",
            _freeze_mapping(self.payload, field_name="payload"),
        )


@dataclass(frozen=True, slots=True)
class ExecutionContext:
    """Immutable context supplied to a model interpreter."""

    execution_id: ExecutionId
    domain_id: DomainId | None
    language: str
    model_id: ModelId
    configuration_hash: str
    metadata: FrozenJSONMapping

    def __post_init__(self) -> None:
        if not self.language.strip():
            raise ValueError("language cannot be empty")

        if not self.configuration_hash.strip():
            raise ValueError("configuration_hash cannot be empty")

        object.__setattr__(
            self,
            "metadata",
            _freeze_mapping(self.metadata, field_name="metadata"),
        )
