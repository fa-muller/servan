"""Gives a golden bead to a coding agent and runs its check.

A golden bead is a markdown task. Optional YAML frontmatter names the shell command that
decides whether the task succeeded: `check: npm test`.
"""
from __future__ import annotations

from pathlib import Path

import yaml

from ..abstractions import ProcessRunner
from ..agents import AgentError, CodingAgent
from ..errors import ConfigError, MissingToolError, ProcessError
from ..logging_setup import get_logger
from ..team.resolved_model import ResolvedModel
from .trial import BeadTrial

_log = get_logger("canary.trial")

DEFAULT_CHECK = "uv run pytest -q"


class AgentTrial(BeadTrial):
    def __init__(self, agent: CodingAgent, runner: ProcessRunner) -> None:
        self._agent = agent
        self._runner = runner

    def trial(self, worktree: Path, bead: Path, model: ResolvedModel, role: str) -> bool:
        instructions, check = parse_bead(bead)
        try:
            self._agent.work(instructions, worktree, model, role)
            self._runner.run("sh", "-c", check, cwd=worktree)
        except MissingToolError:
            raise
        except (AgentError, ProcessError) as exc:
            _log.info("%s failed %s: %s", model.alias, bead.name, exc)
            return False
        return True


def parse_bead(bead: Path) -> tuple[str, str]:
    """The task text and its check command."""
    text = bead.read_text(encoding="utf-8")
    if not text.startswith("---\n"):
        return text.strip(), DEFAULT_CHECK
    frontmatter, separator, body = text[4:].partition("\n---\n")
    if not separator:
        raise ConfigError(f"{bead}: unterminated frontmatter")
    try:
        data = yaml.safe_load(frontmatter)
    except yaml.YAMLError as exc:
        raise ConfigError(f"{bead}: invalid frontmatter: {exc}") from exc
    if not isinstance(data, dict):
        raise ConfigError(f"{bead}: frontmatter must be a mapping")
    return body.strip(), str(data.get("check", DEFAULT_CHECK))
