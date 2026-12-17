"""Brings a project's generated files in line with the configuration."""
from __future__ import annotations

import pathlib

from ..abstractions import Clock
from ..config.loader import ConfigLoader
from ..config.standards_loader import StandardsLoader
from ..governance import AccessPolicy
from ..infrastructure import SystemClock
from ..library.loader import LibraryLoader
from ..logging_setup import get_logger
from ..team.resolver import TeamResolver
from .agent_frontmatter_renderer import AgentFrontmatterRenderer
from .base import Artifact, Renderer
from .library_renderer import LibraryRenderer
from .opencode_json_renderer import OpencodeJsonRenderer
from .standards_renderer import StandardsRenderer

_log = get_logger("rendering.sync")


class SyncService:
    def __init__(self, loader: ConfigLoader | None = None, clock: Clock | None = None) -> None:
        self._loader = loader or ConfigLoader()
        # The library comes last: a fresh install supersedes the model line rewritten in the
        # old copy of the same file.
        self._renderers: tuple[Renderer, ...] = (
            OpencodeJsonRenderer(),
            AgentFrontmatterRenderer(),
            StandardsRenderer(StandardsLoader(self._loader.standards_dir)),
            LibraryRenderer(LibraryLoader(self._loader.config_dir), clock or SystemClock()),
        )

    def sync(self, root: pathlib.Path, *, check: bool = False,
             force: bool = False) -> list[Artifact]:
        """Return every managed artifact. With `check`, report drift and write nothing."""
        config = self._loader.load_global()
        project = self._loader.load_project(root)
        team = TeamResolver(config).resolve(project)
        AccessPolicy(project, team)  # a wrong clearance should surface here, not during a run
        artifacts = [artifact for renderer in self._renderers
                     for artifact in renderer.plan(team, config, project, root, force=force)]
        if not check:
            for artifact in artifacts:
                if artifact.write is not None:
                    artifact.write()
        _log.info("%s %s: %d of %d artifacts differ", "checked" if check else "synced",
                  root, sum(a.changed for a in artifacts), len(artifacts))
        return artifacts
