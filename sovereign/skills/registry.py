
"""Deterministic registry for validated Agent Skills."""

from __future__ import annotations

import threading
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Mapping

from sovereign.skills.manifest import (
    SkillManifest,
    SkillManifestError,
    load_manifest,
)


class SkillRegistryError(ValueError):
    """Raised when skill registration or discovery fails."""


@dataclass(frozen=True, slots=True)
class SkillRegistrySnapshot:
    """Immutable view of the registered skills."""

    version: int
    skills: Mapping[str, SkillManifest]

    def get(self, name: str) -> SkillManifest | None:
        return self.skills.get(name)

    def names(self) -> tuple[str, ...]:
        return tuple(sorted(self.skills))


class SkillRegistry:
    """Thread-safe registry of validated skill manifests."""

    def __init__(self) -> None:
        self._skills: dict[str, SkillManifest] = {}
        self._version = 0
        self._lock = threading.RLock()

    @staticmethod
    def _validate_manifest_path(
        manifest: SkillManifest,
    ) -> None:
        path = manifest.skill_path

        if not path.is_dir():
            raise SkillRegistryError(
                f"Skill directory does not exist: {path}"
            )

        if path.is_symlink():
            raise SkillRegistryError(
                "Symlinked skill directories are not permitted."
            )

        instructions = path / "SKILL.md"

        if instructions.is_symlink():
            raise SkillRegistryError(
                "Symlinked skill instructions are not permitted."
            )

        if not instructions.is_file():
            raise SkillRegistryError(
                f"Missing skill instructions: {instructions}"
            )

    def register(
        self,
        manifest: SkillManifest,
        *,
        replace: bool = False,
    ) -> SkillManifest:
        """Register a validated manifest."""

        if not isinstance(manifest, SkillManifest):
            raise SkillRegistryError(
                "Only validated SkillManifest objects can be registered."
            )

        self._validate_manifest_path(manifest)

        with self._lock:
            existing = self._skills.get(manifest.name)

            if existing is not None and not replace:
                raise SkillRegistryError(
                    f"Duplicate skill name: {manifest.name}"
                )

            if existing != manifest:
                self._skills[manifest.name] = manifest
                self._version += 1

        return manifest

    def unregister(self, name: str) -> bool:
        """Remove a registered skill."""

        with self._lock:
            if name not in self._skills:
                return False

            del self._skills[name]
            self._version += 1
            return True

    def discover(
        self,
        root: Path,
        *,
        recursive: bool = False,
    ) -> tuple[SkillManifest, ...]:
        """Discover and register skills in deterministic order.

        Discovery is non-recursive by default. Each skill must occupy
        a directory containing its own SKILL.md file.
        """

        root = Path(root).resolve()

        if not root.is_dir():
            raise SkillRegistryError(
                f"Skill root does not exist: {root}"
            )

        if recursive:
            candidates = sorted(
                (
                    path.parent
                    for path in root.rglob("SKILL.md")
                    if path.is_file()
                    and not path.is_symlink()
                    and not any(
                        parent.is_symlink()
                        for parent in path.parents
                        if parent != root.parent
                    )
                ),
                key=lambda path: path.as_posix(),
            )
        else:
            candidates = sorted(
                (
                    path
                    for path in root.iterdir()
                    if path.is_dir()
                    and not path.is_symlink()
                    and (path / "SKILL.md").is_file()
                    and not (path / "SKILL.md").is_symlink()
                ),
                key=lambda path: path.name,
            )

        discovered: list[SkillManifest] = []

        for candidate in candidates:
            try:
                manifest = load_manifest(candidate)
                self.register(manifest)
            except SkillManifestError as exc:
                raise SkillRegistryError(
                    f"Invalid skill in {candidate}: {exc}"
                ) from exc

            discovered.append(manifest)

        return tuple(discovered)

    def get(self, name: str) -> SkillManifest | None:
        """Retrieve a registered skill."""

        with self._lock:
            return self._skills.get(name)

    def require(self, name: str) -> SkillManifest:
        """Retrieve a skill or raise an explicit error."""

        manifest = self.get(name)

        if manifest is None:
            raise SkillRegistryError(
                f"Unknown skill: {name}"
            )

        return manifest

    def names(self) -> tuple[str, ...]:
        """Return registered skill names in sorted order."""

        with self._lock:
            return tuple(sorted(self._skills))

    def snapshot(self) -> SkillRegistrySnapshot:
        """Return an immutable registry snapshot."""

        with self._lock:
            return SkillRegistrySnapshot(
                version=self._version,
                skills=MappingProxyType(dict(self._skills)),
            )

    def __len__(self) -> int:
        with self._lock:
            return len(self._skills)

    def __contains__(self, name: str) -> bool:
        with self._lock:
            return name in self._skills
