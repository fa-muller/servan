"""Keeps the `model:` line of each role's agent file in step with the profile."""
from __future__ import annotations

import pathlib

from ..config.global_config import GlobalConfig
from ..config.project_config import ProjectConfig
from ..logging_setup import get_logger
from ..team.resolver import Team
from .base import Artifact, Renderer, set_model, split_frontmatter, text_artifact

_log = get_logger("rendering.agent_frontmatter")


class AgentFrontmatterRenderer(Renderer):
    def plan(self, team: Team, config: GlobalConfig, project: ProjectConfig,
             root: pathlib.Path, *, force: bool = False) -> list[Artifact]:
        agent_dir = root / ".opencode/agent"
        if not agent_dir.is_dir():
            agent_dir = root / ".opencode/agents"  # older OpenCode layout
        artifacts = []
        for role, model in sorted(team.items()):
            path = agent_dir / f"{role}.md"
            if not path.exists():
                _log.info("no agent file for role '%s' in %s", role, agent_dir)
                continue
            frontmatter, body = split_frontmatter(path.read_text(encoding="utf-8"))
            artifacts.append(text_artifact(
                path, set_model(frontmatter, model.qualified_id) + body,
                f"{role} -> {model.qualified_id}"))
        return artifacts
