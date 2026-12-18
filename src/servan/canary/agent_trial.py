"""Gives a golden bead to a coding agent and runs its check.

A golden bead is a task file. Its frontmatter can name the shell command that decides whether
the task succeeded: `check: npm test`. A `role` in it is ignored, because the role under test
comes from the command line.
"""
from __future__ import annotations

from pathlib import Path

from ..abstractions import ProcessRunner
from ..agents import AgentError, CodingAgent
from ..errors import MissingToolError, ProcessError
from ..logging_setup import get_logger
from ..tasks import Task
from ..team.resolved_model import ResolvedModel
from .trial import BeadTrial

_log = get_logger("canary.trial")

DEFAULT_CHECK = "uv run pytest -q"


class AgentTrial(BeadTrial):
    def __init__(self, agent: CodingAgent, runner: ProcessRunner) -> None:
        self._agent = agent
        self._runner = runner

    def trial(self, worktree: Path, bead: Path, model: ResolvedModel, role: str,
              timeout: float) -> bool:
        instructions, check = parse_bead(bead)
        try:
            self._agent.work(instructions, worktree, model, role, timeout)
            self._runner.run("sh", "-c", check, cwd=worktree, timeout=timeout)
        except MissingToolError:
            raise
        except (AgentError, ProcessError) as exc:
            _log.info("%s failed %s: %s", model.alias, bead.name, exc)
            return False
        return True


def parse_bead(bead: Path) -> tuple[str, str]:
    """The task text and its check command."""
    task = Task.from_file(bead)
    return task.body, task.check or DEFAULT_CHECK
