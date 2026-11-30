
"""Validated metadata parser for Agent Skills."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

import yaml


_NAME_PATTERN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
MAX_SKILL_FILE_SIZE = 256 * 1024


class SkillManifestError(ValueError):
    """Raised when a skill manifest is invalid."""


@dataclass(frozen=True, slots=True)
class SkillManifest:
    name: str
    description: str
    skill_path: Path
    instructions_path: Path
    metadata: Mapping[str, Any]

    @property
    def identifier(self) -> str:
        return self.name


def parse_frontmatter(content: str) -> tuple[dict[str, Any], str]:
    """Parse YAML frontmatter and return metadata plus instructions."""

    if not isinstance(content, str):
        raise SkillManifestError("Skill content must be text.")

    lines = content.splitlines()

    if not lines or lines[0].strip() != "---":
        raise SkillManifestError("Missing YAML frontmatter.")

    closing = next(
        (
            index
            for index in range(1, len(lines))
            if lines[index].strip() == "---"
        ),
        None,
    )

    if closing is None:
        raise SkillManifestError("Unclosed YAML frontmatter.")

    raw_metadata = "\n".join(lines[1:closing])

    try:
        metadata = yaml.safe_load(raw_metadata)
    except yaml.YAMLError as exc:
        raise SkillManifestError(
            f"Invalid YAML frontmatter: {exc}"
        ) from exc

    if not isinstance(metadata, dict):
        raise SkillManifestError(
            "Skill frontmatter must be a YAML mapping."
        )

    instructions = "\n".join(lines[closing + 1:]).lstrip()

    return metadata, instructions


def validate_manifest(
    metadata: Mapping[str, Any],
    skill_path: Path,
) -> SkillManifest:
    """Validate metadata and construct an immutable manifest."""

    if not isinstance(metadata, Mapping):
        raise SkillManifestError("Metadata must be a mapping.")

    name = metadata.get("name")
    description = metadata.get("description")

    if not isinstance(name, str) or not _NAME_PATTERN.fullmatch(name):
        raise SkillManifestError(
            "Skill name must be lowercase kebab-case."
        )

    if not isinstance(description, str):
        raise SkillManifestError(
            "Skill description must be a string."
        )

    description = description.strip()

    if not description or len(description) > 1024:
        raise SkillManifestError(
            "Skill description must contain 1–1024 characters."
        )

    skill_path = Path(skill_path).resolve()
    instructions_path = skill_path / "SKILL.md"

    return SkillManifest(
        name=name,
        description=description,
        skill_path=skill_path,
        instructions_path=instructions_path,
        metadata=dict(metadata),
    )


def load_manifest(skill_path: Path) -> SkillManifest:
    """Load and validate a skill from its directory."""

    skill_path = Path(skill_path).resolve()
    instructions_path = skill_path / "SKILL.md"

    if not instructions_path.is_file():
        raise SkillManifestError(
            f"Missing SKILL.md in {skill_path}"
        )

    if instructions_path.is_symlink():
        raise SkillManifestError(
            "Symlinked SKILL.md files are not permitted."
        )

    if instructions_path.stat().st_size > MAX_SKILL_FILE_SIZE:
        raise SkillManifestError(
            "SKILL.md exceeds the maximum permitted size."
        )

    try:
        content = instructions_path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise SkillManifestError(
            f"Unable to read SKILL.md: {exc}"
        ) from exc

    metadata, instructions = parse_frontmatter(content)

    if not instructions.strip():
        raise SkillManifestError(
            "Skill instructions cannot be empty."
        )

    return validate_manifest(metadata, skill_path)
