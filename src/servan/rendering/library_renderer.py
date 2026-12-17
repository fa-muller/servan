"""Installs a project's library agents and skills.

Installs are copies, so they are visible in git and can be edited in place. The lockfile
records the hash of what was installed; a mismatch means somebody edited the copy, and sync
leaves it alone unless forced.
"""
from __future__ import annotations

import pathlib
import shutil
from collections.abc import Callable
from typing import Literal

from ..abstractions import Clock
from ..config.global_config import GlobalConfig
from ..config.project_config import ProjectConfig
from ..errors import ConfigError
from ..files import write_text
from ..library.loader import LibraryLoader
from ..library.lockfile import LibraryLock, LockEntry, content_hash, folder_hash
from ..team.resolver import Team
from .base import Artifact, Renderer, has_model, set_model, split_frontmatter

PROVENANCE = "<!-- installed by servan from library:{name} -->"


class LibraryRenderer(Renderer):
    def __init__(self, loader: LibraryLoader, clock: Clock) -> None:
        self._loader = loader
        self._clock = clock

    def plan(self, team: Team, config: GlobalConfig, project: ProjectConfig,
             root: pathlib.Path, *, force: bool = False) -> list[Artifact]:
        lock = LibraryLock.load(root)
        agents = [self._agent(root, lock, name, team[name].qualified_id, force)
                  for name in sorted(project.team.extra_agents)]
        skills = [self._skill(root, lock, name, force)
                  for name in sorted(project.team.skills)]
        return agents + skills

    def _agent(self, root: pathlib.Path, lock: LibraryLock, name: str,
               qualified_id: str, force: bool) -> Artifact:
        path = root / ".opencode/agent" / f"{name}.md"
        content = self._stamped(name, qualified_id)
        current = content_hash(path.read_text(encoding="utf-8")) if path.exists() else None
        return self._install(root, lock, "agent", name, path, current, content_hash(content),
                             force, lambda: write_text(path, content))

    def _skill(self, root: pathlib.Path, lock: LibraryLock, name: str, force: bool) -> Artifact:
        source = self._loader.skill_source_dir(name)
        target = root / ".opencode/skills" / name

        def copy() -> None:
            if target.exists():
                shutil.rmtree(target)
            shutil.copytree(source, target)

        current = folder_hash(target) if target.is_dir() else None
        return self._install(root, lock, "skill", name, target, current, folder_hash(source),
                             force, copy)

    def _install(self, root: pathlib.Path, lock: LibraryLock, kind: Literal["agent", "skill"],
                 name: str, path: pathlib.Path, current: str | None, desired: str,
                 force: bool, copy: Callable[[], None]) -> Artifact:
        label = f"library {kind} {name}"
        if current == desired:
            return Artifact(path, f"{label} up to date")
        entry = lock.installs.get(f"{kind}:{name}")
        if current is not None and not force and (entry is None or entry.sha256 != current):
            reason = "edited locally" if entry else "not installed by servan"
            return Artifact(path, f"{label} kept ({reason})")

        def install() -> None:
            copy()
            lock.installs[f"{kind}:{name}"] = LockEntry(
                kind=kind, source=f"{kind}s/{name}" + (".md" if kind == "agent" else ""),
                date=self._clock.now().date().isoformat(), sha256=desired)
            lock.save(root)

        return Artifact(path, f"{label} installed", install)

    def _stamped(self, name: str, qualified_id: str) -> str:
        frontmatter, body = split_frontmatter(self._loader.agent_source(name))
        if not has_model(frontmatter):
            raise ConfigError(f"library agent '{name}' has no `model:` line in its frontmatter; "
                              "add one and sync will fill in the profile's model")
        return f"{set_model(frontmatter, qualified_id)}\n{PROVENANCE.format(name=name)}\n{body}"
