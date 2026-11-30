
"""Safe instruction loader for registered Agent Skills."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from sovereign.skills.manifest import (
    MAX_SKILL_FILE_SIZE,
    SkillManifest,
    SkillManifestError,
    load_manifest,
)


class SkillLoadError(ValueError):
    """Raised when a skill cannot be safely loaded."""


@dataclass(frozen=True, slots=True)
class LoadedSkill:
    manifest: SkillManifest
    instructions: str


class SkillLoader:
    """Load instructions from validated skill directories."""

    def load(self, manifest: SkillManifest) -> LoadedSkill:
        if not isinstance(manifest, SkillManifest):
            raise SkillLoadError("A validated manifest is required.")

        directory = manifest.skill_path.resolve()
        instructions_path = directory / "SKILL.md"

        if directory.is_symlink() or not directory.is_dir():
            raise SkillLoadError("Invalid skill directory.")

        if instructions_path.is_symlink():
            raise SkillLoadError("Symlinked instructions are forbidden.")

        try:
            resolved = instructions_path.resolve(strict=True)
            resolved.relative_to(directory)
        except (OSError, ValueError) as exc:
            raise SkillLoadError(
                "Skill instructions escape their registered directory."
            ) from exc

        if not resolved.is_file():
            raise SkillLoadError("SKILL.md is not a regular file.")

        if resolved.stat().st_size > MAX_SKILL_FILE_SIZE:
            raise SkillLoadError("Skill instructions exceed size limit.")

        try:
            current = load_manifest(directory)
        except SkillManifestError as exc:
            raise SkillLoadError(str(exc)) from exc

        if current.name != manifest.name:
            raise SkillLoadError("Skill identity changed after registration.")

        if current.description != manifest.description:
            raise SkillLoadError("Skill description changed after registration.")

        try:
            content = resolved.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            raise SkillLoadError(
                f"Unable to read skill instructions: {exc}"
            ) from exc

        from sovereign.skills.manifest import parse_frontmatter

        _, instructions = parse_frontmatter(content)

        if not instructions.strip():
            raise SkillLoadError("Skill instructions are empty.")

        return LoadedSkill(
            manifest=current,
            instructions=instructions,
        )
