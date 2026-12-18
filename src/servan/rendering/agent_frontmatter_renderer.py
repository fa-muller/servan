"""Keeps the `model:` line of each role's agent file in step with the profile."""
from __future__ import annotations

import pathlib

from ..config.project_config import ProjectConfig
from ..library.layout import agent_files
from ..logging_setup import get_logger
from ..team.resolver import Team
from .base import Artifact, Renderer, text_artifact, with_model

_log = get_logger("rendering.agent_frontmatter")


class AgentFrontmatterRenderer(Renderer):
    def plan(self, team: Team, project: ProjectConfig, root: pathlib.Path, *,
             force: bool = False) -> list[Artifact]:
        artifacts = []
        for role, model in sorted(team.items()):
            paths = agent_files(root, role)
            if not paths:
                _log.info("no agent file for role '%s' in %s", role, root)
            for path in paths:
                frontmatter, body = with_model(path.read_text(encoding="utf-8"),
                                               model.qualified_id, str(path))
                artifacts.append(text_artifact(path, frontmatter + body,
                                               f"{role} -> {model.qualified_id}"))
        return artifacts
